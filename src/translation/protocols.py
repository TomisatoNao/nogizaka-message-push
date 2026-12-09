"""4-protocol HTTP adapter, model discovery, and connectivity probe for AI providers."""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
import re
import time
from typing import Any
from urllib.parse import quote, urlparse, urlunparse
import weakref

import httpx

import src.config.config as cfg
from src.logger import log_all
from src.translation import providers
from src.translation.presets import (
    PROVIDER_PRESETS,
    SUPPORTED_PROTOCOLS,
    anthropic_thinking_control,
    filter_discovered_models,
    gemini_thinking_config,
    json_schema_mode,
    openai_reasoning_effort,
    resolve_proxy_for_url,
)
from src.translation.prompts import describe_exception

ANTHROPIC_VERSION = "2023-06-01"

_ORIG_POST_JSON = providers._post_json

_VERSION_SEG_RE = re.compile(r"^v\d+(?:alpha|beta)?$", re.IGNORECASE)
_GEMINI_GENERATE_RE = re.compile(r"/models/[^/]+:(?:stream)?generateContent$", re.IGNORECASE)
_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9!#$%&'*+\-.^_`|~]+$")
_FORBIDDEN_EXTRA_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "x-api-key",
        "x-goog-api-key",
        "api-key",
        "cookie",
        "set-cookie",
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "keep-alive",
        "upgrade",
        "te",
        "trailer",
        "proxy-connection",
    }
)

_DEFAULT_CHAT_PATHS: dict[str, str] = {
    "openai_chat": "/v1/chat/completions",
    "openai_responses": "/v1/responses",
    "anthropic_messages": "/v1/messages",
    "gemini": "/v1beta/models/{model}:generateContent",
}

_DEFAULT_MODELS_PATHS: dict[str, str] = {
    "openai_chat": "/v1/models",
    "openai_responses": "/v1/models",
    "anthropic_messages": "/v1/models",
    "gemini": "/v1beta/models?pageSize=1000",
}

# Lightweight in-memory compat cache for models/gateways that reject structured
# JSON schema / json_object params with HTTP 400 (thinking 400s are NOT cached
# here; they bubble up as ProviderHTTPError for TieredTranslation to handle).
_UNSUPPORTED_SCHEMA_MODELS: set[tuple[str, str, str]] = set()
_UNSUPPORTED_JSON_OBJECT_MODELS: set[tuple[str, str, str]] = set()

_PROXY_LOOP_CLIENTS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[str | None, httpx.AsyncClient]
] = weakref.WeakKeyDictionary()


@dataclass
class ResolvedProvider:
    id: str
    name: str
    preset: str
    protocol: str
    base_url: str
    models_endpoint: str = ""
    auth_mode: str = "api_key"
    api_key: str = ""
    api_key_env: str = ""
    use_proxy: str = "auto"
    extra_headers: dict[str, str] = field(default_factory=dict)
    chat_path: str = ""


class ProviderHTTPError(Exception):
    """Non-200 HTTP response raised by a provider call (body already secret-redacted)."""

    def __init__(
        self,
        status_code: int,
        body: str = "",
        provider_id: str = "",
        model: str = "",
    ) -> None:
        self.status_code = int(status_code)
        self.body = body
        self.provider_id = provider_id
        self.model = model
        detail = f"HTTP {self.status_code}"
        if provider_id or model:
            target = ":".join(part for part in (provider_id, model) if part)
            detail = f"{detail} ({target})"
        if body:
            snippet = body if len(body) <= 240 else body[:240] + "..."
            detail = f"{detail}: {snippet}"
        super().__init__(detail)


def _redact_secret(text: str, secret: str) -> str:
    if not text:
        return ""
    out = str(text)
    if not isinstance(secret, str) or not secret:
        return out
    variants: set[str] = {secret}
    stripped = secret.strip()
    if stripped:
        variants.add(stripped)
        encoded = quote(stripped, safe="")
        if encoded:
            variants.add(encoded)
    for candidate in sorted((s for s in variants if s), key=len, reverse=True):
        if candidate in out:
            out = out.replace(candidate, "[REDACTED]")
    return out


def _normalize_protocol(provider: ResolvedProvider) -> str:
    preset_spec = PROVIDER_PRESETS.get((provider.preset or "custom").strip().lower())
    raw = (provider.protocol or (preset_spec.default_protocol if preset_spec else "openai_chat")).strip().lower()
    if raw not in SUPPORTED_PROTOCOLS:
        raise ValueError(f"Unsupported provider protocol: {raw!r}")
    return raw


def _clean_gemini_model(model: str) -> str:
    cleaned = (model or "").strip()
    if cleaned.lower().startswith("models/"):
        cleaned = cleaned[len("models/") :]
    return cleaned


def _split_path_and_query(path_or_rel: str) -> tuple[str, str]:
    raw = (path_or_rel or "").strip()
    if "?" in raw:
        p, q = raw.split("?", 1)
        return p, q
    return raw, ""


def _join_base_and_path(base_url: str, target_path: str) -> str:
    parsed = urlparse(base_url.strip())
    rel_path, rel_query = _split_path_and_query(target_path)

    base_segs = [seg for seg in (parsed.path or "").split("/") if seg]
    rel_segs = [seg for seg in rel_path.split("/") if seg]

    # Deduplicate overlapping path suffix/prefix segments (e.g. /v1 + /v1/chat/completions,
    # /openai/v1 + /v1/responses, /api/paas/v4 + /api/paas/v4/models).
    overlap = 0
    max_k = min(len(base_segs), len(rel_segs))
    for k in range(max_k, 0, -1):
        if [s.lower() for s in base_segs[-k:]] == [s.lower() for s in rel_segs[:k]]:
            overlap = k
            break

    if overlap > 0:
        merged_segs = base_segs + rel_segs[overlap:]
    elif (
        base_segs
        and rel_segs
        and _VERSION_SEG_RE.match(base_segs[-1])
        and _VERSION_SEG_RE.match(rel_segs[0])
    ):
        # Respect caller's explicit version segment (e.g. /api/paas/v4 + /v1/chat/completions
        # or /gemini/v1 + /v1beta/models/...).
        merged_segs = base_segs + rel_segs[1:]
    else:
        merged_segs = base_segs + rel_segs

    merged_path = "/" + "/".join(merged_segs) if merged_segs else ""

    if parsed.query and rel_query:
        query = parsed.query if rel_query in parsed.query else f"{parsed.query}&{rel_query}"
    else:
        query = parsed.query or rel_query

    return urlunparse((parsed.scheme, parsed.netloc, merged_path, "", query, ""))


def _is_full_chat_endpoint(base_url: str, protocol: str) -> bool:
    path = (urlparse(base_url).path or "").rstrip("/")
    low = path.lower()
    if protocol == "openai_chat":
        return low.endswith("/chat/completions")
    if protocol == "openai_responses":
        return low.endswith("/responses")
    if protocol == "anthropic_messages":
        return low.endswith("/messages")
    if protocol == "gemini":
        return bool(_GEMINI_GENERATE_RE.search(path))
    return False


def _strip_chat_leaf_for_models(base_url: str) -> str:
    parsed = urlparse(base_url.strip())
    path = (parsed.path or "").rstrip("/")
    low = path.lower()
    for suffix in ("/chat/completions", "/responses", "/messages"):
        if low.endswith(suffix):
            trimmed = path[: -len(suffix)]
            return urlunparse((parsed.scheme, parsed.netloc, trimmed, "", "", ""))
    if _GEMINI_GENERATE_RE.search(path):
        trimmed = _GEMINI_GENERATE_RE.sub("", path)
        return urlunparse((parsed.scheme, parsed.netloc, trimmed, "", "", ""))
    return base_url.strip()


def build_endpoint_url(provider: ResolvedProvider, model: str = "", *, kind: str = "chat") -> str:
    """Build the full HTTP endpoint URL for *provider* without duplicating path suffixes."""
    req_kind = (kind or "chat").strip().lower()
    if req_kind not in ("chat", "models"):
        raise ValueError(f"Unsupported endpoint kind: {kind!r}")

    preset_key = (provider.preset or "custom").strip().lower()
    preset_spec = PROVIDER_PRESETS.get(preset_key)
    protocol = _normalize_protocol(provider)

    base = (provider.base_url or (preset_spec.default_base_url if preset_spec else "")).strip()
    if not base:
        raise ValueError(f"Provider {provider.id!r} requires a non-empty base_url")

    clean_model = _clean_gemini_model(model) if protocol == "gemini" else (model or "").strip()

    if req_kind == "models":
        override = (provider.models_endpoint or "").strip()
        if override.startswith(("http://", "https://")):
            return override
        if override:
            return _join_base_and_path(_strip_chat_leaf_for_models(base), override)

        models_base = _strip_chat_leaf_for_models(base)
        if urlparse(models_base).path.rstrip("/").lower().endswith("/models"):
            return models_base

        if preset_spec is not None and preset_spec.id != "custom" and preset_spec.default_models_path:
            target_path = preset_spec.default_models_path
        else:
            target_path = _DEFAULT_MODELS_PATHS[protocol]
        return _join_base_and_path(models_base, target_path)

    # kind == "chat"
    chat_override = (provider.chat_path or "").strip()
    if chat_override:
        if "{model}" in chat_override:
            if not clean_model:
                raise ValueError("Endpoint chat_path contains '{model}' placeholder but model is empty")
            chat_override = chat_override.format(model=clean_model)
        if chat_override.startswith(("http://", "https://")):
            return chat_override
        return _join_base_and_path(base, chat_override)

    if _is_full_chat_endpoint(base, protocol):
        if "{model}" in base:
            if not clean_model:
                raise ValueError("Endpoint base_url contains '{model}' placeholder but model is empty")
            return base.format(model=clean_model)
        return base

    if (
        preset_spec is not None
        and preset_spec.id != "custom"
        and preset_spec.default_chat_path
        and protocol == preset_spec.default_protocol
    ):
        target_path = preset_spec.default_chat_path
    else:
        target_path = _DEFAULT_CHAT_PATHS[protocol]

    if "{model}" in target_path:
        if not clean_model:
            raise ValueError(f"Protocol {protocol!r} chat endpoint requires a non-empty model name")
        target_path = target_path.format(model=clean_model)

    return _join_base_and_path(base, target_path)


def _resolve_auth_style(provider: ResolvedProvider, *, for_models: bool) -> str:
    preset_key = (provider.preset or "custom").strip().lower()
    preset_spec = PROVIDER_PRESETS.get(preset_key)
    protocol = _normalize_protocol(provider)

    style = "auto"
    if preset_spec is not None:
        if for_models:
            style = preset_spec.models_auth_header_style
        elif preset_spec.id == "custom" or protocol == preset_spec.default_protocol:
            style = preset_spec.auth_header_style

    if style == "auto":
        if protocol == "gemini":
            return "x-goog-api-key"
        if protocol == "anthropic_messages":
            return "x-api-key-anthropic"
        return "bearer"
    return style


def _merge_safe_extra_headers(headers: dict[str, str], extra: dict[str, str] | None) -> None:
    if not isinstance(extra, dict):
        return
    for raw_k, raw_v in extra.items():
        if not isinstance(raw_k, str) or not isinstance(raw_v, str):
            continue
        key = raw_k.strip()
        val = raw_v.strip()
        if not key or not _HEADER_NAME_RE.match(key):
            continue
        if key.lower() in _FORBIDDEN_EXTRA_HEADERS:
            continue
        if any(ch in val for ch in ("\r", "\n", "\x00")):
            continue
        headers[key] = val


def build_auth_headers(provider: ResolvedProvider, *, for_models: bool = False) -> dict[str, str]:
    """Build authentication and safe custom headers for *provider*."""
    headers: dict[str, str] = {}
    auth_mode = (provider.auth_mode or "api_key").strip().lower()
    api_key = (provider.api_key or "").strip()
    style = _resolve_auth_style(provider, for_models=for_models)

    if auth_mode != "none" and api_key:
        if style == "bearer":
            headers["Authorization"] = f"Bearer {api_key}"
        elif style == "bearer-anthropic":
            headers["Authorization"] = f"Bearer {api_key}"
            headers["anthropic-version"] = ANTHROPIC_VERSION
        elif style == "x-api-key":
            headers["x-api-key"] = api_key
        elif style == "x-api-key-anthropic":
            headers["x-api-key"] = api_key
            headers["anthropic-version"] = ANTHROPIC_VERSION
        elif style == "x-goog-api-key":
            headers["x-goog-api-key"] = api_key
        elif style == "api-key":
            headers["api-key"] = api_key
        else:
            headers["Authorization"] = f"Bearer {api_key}"

    _merge_safe_extra_headers(headers, provider.extra_headers)
    return headers


def _default_make_proxy_client(proxy_url: str | None, timeout: float) -> httpx.AsyncClient:
    httpx_mod = providers._get_httpx()
    return httpx_mod.AsyncClient(
        timeout=timeout,
        proxy=proxy_url,
        follow_redirects=True,
        limits=httpx_mod.Limits(
            max_connections=12,
            max_keepalive_connections=8,
            keepalive_expiry=60.0,
        ),
    )


_make_proxy_client = _default_make_proxy_client


def _get_or_create_proxy_client(proxy_url: str | None, timeout: float) -> tuple[httpx.AsyncClient, bool]:
    """Return ``(client, should_close)`` for a per-provider proxy override."""
    if _make_proxy_client is not _default_make_proxy_client or providers._get_httpx() is not httpx:
        return _make_proxy_client(proxy_url, timeout), True

    try:
        curr_loop = asyncio.get_running_loop()
    except RuntimeError:
        curr_loop = None

    if curr_loop is not None and curr_loop.is_running():
        per_proxy = _PROXY_LOOP_CLIENTS.get(curr_loop)
        if per_proxy is None:
            per_proxy = {}
            _PROXY_LOOP_CLIENTS[curr_loop] = per_proxy
        cached = per_proxy.get(proxy_url)
        if cached is not None and not cached.is_closed:
            return cached, False
        client = _make_proxy_client(proxy_url, timeout)
        per_proxy[proxy_url] = client
        return client, False

    return _make_proxy_client(proxy_url, timeout), True


async def _send_post_json(
    provider: ResolvedProvider,
    url: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str],
    timeout: float,
    custom_client: httpx.AsyncClient | None = None,
) -> httpx.Response:
    """Send JSON POST honoring the ``translator._post_json`` test seam and per-provider proxy."""
    post_fn = providers._get_post_json()
    if post_fn is not _ORIG_POST_JSON:
        return await post_fn(
            url,
            payload,
            headers=headers,
            custom_client=custom_client,
            timeout=timeout,
        )

    if custom_client is not None and not custom_client.is_closed:
        return await post_fn(
            url,
            payload,
            headers=headers,
            custom_client=custom_client,
            timeout=timeout,
        )

    effective_proxy = resolve_proxy_for_url(url, provider.use_proxy)
    global_proxy = str(getattr(cfg, "PROXY", "") or "").strip() or None
    if effective_proxy == global_proxy:
        return await post_fn(
            url,
            payload,
            headers=headers,
            custom_client=None,
            timeout=timeout,
        )

    proxy_client, should_close = _get_or_create_proxy_client(effective_proxy, timeout)
    if should_close:
        async with proxy_client:
            return await post_fn(
                url,
                payload,
                headers=headers,
                custom_client=proxy_client,
                timeout=timeout,
            )
    return await post_fn(
        url,
        payload,
        headers=headers,
        custom_client=proxy_client,
        timeout=timeout,
    )


def _normalize_messages(
    prompt: str,
    messages: list[dict[str, Any]] | None,
    system_prompt: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Split system instructions and dialogue turns cleanly."""
    system_parts: list[str] = []
    if system_prompt and system_prompt.strip():
        system_parts.append(system_prompt.strip())

    turns: list[dict[str, Any]] = []
    if messages:
        for item in messages:
            role = str(item.get("role") or "user").strip().lower()
            content = item.get("content", "")
            if role == "system":
                if isinstance(content, str) and content.strip():
                    system_parts.append(content.strip())
            else:
                turns.append({"role": role, "content": content})
    else:
        turns.append({"role": "user", "content": prompt})

    if not turns:
        turns.append({"role": "user", "content": prompt})

    return "\n\n".join(system_parts), turns


def _unwrap_json_schema(schema: dict[str, Any]) -> tuple[str, bool, dict[str, Any]]:
    """Accept either raw JSON Schema or ``{name, strict, schema}`` wrapper."""
    if (
        isinstance(schema.get("schema"), dict)
        and isinstance(schema.get("name"), str)
        and "type" not in schema
    ):
        return (
            schema["name"] or "structured_output",
            bool(schema.get("strict", True)),
            schema["schema"],
        )
    return "structured_output", True, schema


def _sanitize_gemini_schema(schema: Any) -> Any:
    """Strip JSON Schema keywords unsupported by Gemini ``responseSchema``."""
    if isinstance(schema, list):
        return [_sanitize_gemini_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    cleaned: dict[str, Any] = {}
    for key, val in schema.items():
        if key in ("$schema", "additionalProperties", "strict", "title", "default"):
            continue
        cleaned[key] = _sanitize_gemini_schema(val)
    return cleaned


def _resolve_effective_schema_mode(
    provider: ResolvedProvider,
    protocol: str,
    model: str,
    *,
    has_schema: bool,
    json_mode: bool,
) -> str:
    if not has_schema and not json_mode:
        return "prompt"

    compat_key = (provider.id, protocol, (model or "").strip().lower())
    cap = json_schema_mode(provider.preset, protocol, model)

    if cap == "json_schema" and has_schema:
        if compat_key not in _UNSUPPORTED_SCHEMA_MODELS:
            return "json_schema"
        # Fall back to json_object when protocol supports it and not also rejected
        if protocol in ("openai_chat", "openai_responses", "gemini") and (
            compat_key not in _UNSUPPORTED_JSON_OBJECT_MODELS
        ):
            return "json_object"
        return "prompt"

    if cap in ("json_schema", "json_object") and (json_mode or has_schema):
        if protocol in ("openai_chat", "openai_responses", "gemini") and (
            compat_key not in _UNSUPPORTED_JSON_OBJECT_MODELS
        ):
            return "json_object"
    return "prompt"


def _is_schema_format_400(status_code: int, body: str) -> bool:
    if status_code != 400:
        return False
    low = (body or "").lower()
    # Thinking/reasoning errors MUST bubble up as ProviderHTTPError for TieredTranslation.
    if any(
        tok in low
        for tok in (
            "thinking",
            "thinkingconfig",
            "thinkinglevel",
            "thinkingbudget",
            "budget_tokens",
            "reasoning_effort",
            "reasoning.effort",
            "reasoning",
            "effort",
        )
    ):
        return False
    return any(
        tok in low
        for tok in (
            "response_format",
            "responseschema",
            "responsemimetype",
            "json_schema",
            "json_object",
            "text.format",
            "output_config.format",
            "output_format",
            "structured",
            "schema",
            "mime",
            "json mode",
            "unknown name",
        )
    )


def _build_text_payload(
    provider: ResolvedProvider,
    protocol: str,
    model: str,
    *,
    system_text: str,
    turns: list[dict[str, Any]],
    json_schema: dict[str, Any] | None,
    gemini_schema: dict[str, Any] | None,
    effective_mode: str,
    thinking: str,
    temperature: float,
    max_tokens: int,
) -> dict[str, Any]:
    if protocol == "openai_chat":
        chat_msgs: list[dict[str, Any]] = []
        if system_text:
            chat_msgs.append({"role": "system", "content": system_text})
        chat_msgs.extend(turns)
        payload: dict[str, Any] = {
            "model": model,
            "messages": chat_msgs,
            "max_tokens": max_tokens,
        }
        effort = openai_reasoning_effort(provider.preset, model, thinking)
        if effort is not None:
            payload["reasoning_effort"] = effort
        if effort is None or effort == "none":
            payload["temperature"] = temperature
        if effective_mode == "json_schema" and json_schema:
            name, strict, body_schema = _unwrap_json_schema(json_schema)
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": name,
                    "strict": strict,
                    "schema": body_schema,
                },
            }
        elif effective_mode == "json_object":
            payload["response_format"] = {"type": "json_object"}
        return payload

    if protocol == "openai_responses":
        payload = {
            "model": model,
            "input": turns,
            "max_output_tokens": max_tokens,
        }
        if system_text:
            payload["instructions"] = system_text
        effort = openai_reasoning_effort(provider.preset, model, thinking)
        if effort is not None:
            payload["reasoning"] = {"effort": effort}
        if effort is None or effort == "none":
            payload["temperature"] = temperature
        if effective_mode == "json_schema" and json_schema:
            name, strict, body_schema = _unwrap_json_schema(json_schema)
            payload["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": name,
                    "strict": strict,
                    "schema": body_schema,
                }
            }
        elif effective_mode == "json_object":
            payload["text"] = {"format": {"type": "json_object"}}
        return payload

    if protocol == "anthropic_messages":
        anth_msgs = [
            {
                "role": "assistant" if t["role"] in ("assistant", "model") else "user",
                "content": t["content"],
            }
            for t in turns
        ]
        thinking_ctrl = anthropic_thinking_control(provider.preset, model, thinking)
        effective_max_tokens = max_tokens
        thinking_active = False
        output_config: dict[str, Any] = {}

        if thinking_ctrl:
            t_obj = thinking_ctrl.get("thinking")
            if isinstance(t_obj, dict):
                t_type = t_obj.get("type")
                if t_type in ("enabled", "adaptive"):
                    thinking_active = True
                budget = t_obj.get("budget_tokens")
                if isinstance(budget, int) and effective_max_tokens <= budget:
                    effective_max_tokens = budget + max(max_tokens, 1024)
            oc_obj = thinking_ctrl.get("output_config")
            if isinstance(oc_obj, dict):
                output_config.update(oc_obj)

        payload = {
            "model": model,
            "messages": anth_msgs,
            "max_tokens": effective_max_tokens,
        }
        if system_text:
            payload["system"] = system_text
        if not thinking_active:
            payload["temperature"] = temperature
        if thinking_ctrl and "thinking" in thinking_ctrl:
            payload["thinking"] = thinking_ctrl["thinking"]

        if effective_mode == "json_schema" and json_schema:
            _, _, body_schema = _unwrap_json_schema(json_schema)
            output_config["format"] = {
                "type": "json_schema",
                "schema": body_schema,
            }
        if output_config:
            payload["output_config"] = output_config
        return payload

    # protocol == "gemini"
    contents: list[dict[str, Any]] = []
    for t in turns:
        role = "model" if t["role"] in ("assistant", "model") else "user"
        content = t["content"]
        if isinstance(content, list):
            parts = content
        else:
            parts = [{"text": str(content)}]
        contents.append({"role": role, "parts": parts})

    gen_cfg: dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": max_tokens,
    }
    t_cfg = gemini_thinking_config(model, thinking)
    if t_cfg is not None:
        gen_cfg["thinkingConfig"] = t_cfg

    if effective_mode == "json_schema" and (gemini_schema or json_schema):
        gen_cfg["responseMimeType"] = "application/json"
        if gemini_schema is not None:
            gen_cfg["responseSchema"] = gemini_schema
        elif json_schema is not None:
            _, _, body_schema = _unwrap_json_schema(json_schema)
            gen_cfg["responseSchema"] = _sanitize_gemini_schema(body_schema)
    elif effective_mode == "json_object":
        gen_cfg["responseMimeType"] = "application/json"

    payload = {
        "contents": contents,
        "generationConfig": gen_cfg,
    }
    if system_text:
        payload["systemInstruction"] = {"parts": [{"text": system_text}]}
    return payload


def _extract_text_for_protocol(protocol: str, data: dict[str, Any]) -> str:
    if protocol == "openai_chat":
        choices = data.get("choices") or []
        if not choices:
            return ""
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            chunks = [
                str(block.get("text", ""))
                for block in content
                if isinstance(block, dict)
                and block.get("text")
                and block.get("type") not in ("thinking", "reasoning", "thought", "redacted_thinking")
            ]
            return "".join(chunks).strip()
        return ""

    if protocol == "openai_responses":
        output = data.get("output")
        if isinstance(output, list) and output:
            chunks: list[str] = []
            for item in output:
                if not isinstance(item, dict):
                    continue
                item_type = str(item.get("type") or "").lower()
                if item_type in ("reasoning", "thinking", "thought"):
                    continue
                if item_type in ("output_text", "text") and item.get("text"):
                    chunks.append(str(item["text"]))
                    continue
                for part in item.get("content") or []:
                    if not isinstance(part, dict):
                        continue
                    part_type = str(part.get("type") or "").lower()
                    if part.get("thought") or part_type in (
                        "reasoning",
                        "thinking",
                        "thought",
                        "summary_text",
                    ):
                        continue
                    if part_type in ("output_text", "text") and part.get("text"):
                        chunks.append(str(part["text"]))
            joined = "".join(chunks).strip()
            if joined:
                return joined
        out_text = data.get("output_text")
        if isinstance(out_text, str):
            return out_text.strip()
        return ""

    if protocol == "anthropic_messages":
        content = data.get("content") or []
        chunks = [
            str(block.get("text", ""))
            for block in content
            if isinstance(block, dict)
            and block.get("type") == "text"
            and block.get("text")
        ]
        return "".join(chunks).strip()

    # protocol == "gemini"
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    chunks = [
        str(part.get("text", ""))
        for part in parts
        if isinstance(part, dict) and part.get("text") and not part.get("thought")
    ]
    return "".join(chunks).strip()


def _raise_http_error(provider: ResolvedProvider, model: str, resp: httpx.Response) -> None:
    raw_body = getattr(resp, "text", "") or ""
    safe_body = _redact_secret(raw_body, provider.api_key)
    raise ProviderHTTPError(
        resp.status_code,
        safe_body,
        provider_id=provider.id,
        model=model,
    )


async def invoke_text(
    provider: ResolvedProvider,
    model: str,
    *,
    prompt: str = "",
    messages: list[dict[str, Any]] | None = None,
    system_prompt: str = "",
    json_schema: dict[str, Any] | None = None,
    gemini_schema: dict[str, Any] | None = None,
    json_mode: bool = False,
    thinking: str = "none",
    temperature: float = 0.3,
    max_tokens: int = 4096,
    timeout: float = 30.0,
    custom_client: httpx.AsyncClient | None = None,
) -> str:
    """Invoke a text/chat completion across any of the 4 supported protocols."""
    protocol = _normalize_protocol(provider)
    url = build_endpoint_url(provider, model, kind="chat")
    headers = build_auth_headers(provider, for_models=False)
    if protocol == "anthropic_messages":
        headers.setdefault("anthropic-version", ANTHROPIC_VERSION)

    system_text, turns = _normalize_messages(prompt, messages, system_prompt)
    has_schema = bool(gemini_schema if protocol == "gemini" else json_schema) or bool(
        protocol == "gemini" and json_schema
    )
    effective_mode = _resolve_effective_schema_mode(
        provider,
        protocol,
        model,
        has_schema=has_schema,
        json_mode=json_mode,
    )

    payload = _build_text_payload(
        provider,
        protocol,
        model,
        system_text=system_text,
        turns=turns,
        json_schema=json_schema,
        gemini_schema=gemini_schema,
        effective_mode=effective_mode,
        thinking=thinking,
        temperature=temperature,
        max_tokens=max_tokens,
    )

    resp = await _send_post_json(
        provider,
        url,
        payload,
        headers=headers,
        timeout=timeout,
        custom_client=custom_client,
    )

    compat_key = (provider.id, protocol, (model or "").strip().lower())
    for _ in range(2):
        if resp.status_code != 400 or effective_mode == "prompt":
            break
        err_text = getattr(resp, "text", "") or ""
        if not _is_schema_format_400(resp.status_code, err_text):
            break

        if effective_mode == "json_schema":
            _UNSUPPORTED_SCHEMA_MODELS.add(compat_key)
            if any(
                tok in err_text.lower()
                for tok in ("response_format", "responsemimetype", "text.format")
            ):
                _UNSUPPORTED_JSON_OBJECT_MODELS.add(compat_key)
        else:
            _UNSUPPORTED_JSON_OBJECT_MODELS.add(compat_key)

        fallback_mode = _resolve_effective_schema_mode(
            provider,
            protocol,
            model,
            has_schema=has_schema,
            json_mode=json_mode,
        )
        if fallback_mode == effective_mode:
            break

        log_all(
            f"🔧 渠道 {provider.id}:{model} 不支持 {effective_mode}，降级为 {fallback_mode} 重试",
            is_debug=True,
        )
        effective_mode = fallback_mode
        retry_payload = _build_text_payload(
            provider,
            protocol,
            model,
            system_text=system_text,
            turns=turns,
            json_schema=json_schema,
            gemini_schema=gemini_schema,
            effective_mode=effective_mode,
            thinking=thinking,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        resp = await _send_post_json(
            provider,
            url,
            retry_payload,
            headers=headers,
            timeout=timeout,
            custom_client=custom_client,
        )

    if resp.status_code != 200:
        _raise_http_error(provider, model, resp)

    return _extract_text_for_protocol(protocol, resp.json())


async def invoke_vision(
    provider: ResolvedProvider,
    model: str,
    *,
    prompt: str,
    image_b64: str,
    mime_type: str,
    max_tokens: int = 128,
    temperature: float = 0.2,
    timeout: float = 30.0,
    custom_client: httpx.AsyncClient | None = None,
) -> str:
    """Invoke a multimodal vision request across any of the 4 supported protocols."""
    protocol = _normalize_protocol(provider)
    url = build_endpoint_url(provider, model, kind="chat")
    headers = build_auth_headers(provider, for_models=False)
    if protocol == "anthropic_messages":
        headers.setdefault("anthropic-version", ANTHROPIC_VERSION)

    data_uri = f"data:{mime_type};base64,{image_b64}"

    if protocol == "openai_chat":
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": data_uri}},
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
    elif protocol == "openai_responses":
        payload = {
            "model": model,
            "input": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_image", "image_url": data_uri},
                        {"type": "input_text", "text": prompt},
                    ],
                }
            ],
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        }
    elif protocol == "anthropic_messages":
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": mime_type,
                                "data": image_b64,
                            },
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
    else:
        gen_cfg: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        }
        t_cfg = gemini_thinking_config(model, "none")
        if t_cfg is not None:
            gen_cfg["thinkingConfig"] = t_cfg
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"inlineData": {"mimeType": mime_type, "data": image_b64}},
                        {"text": prompt},
                    ],
                }
            ],
            "generationConfig": gen_cfg,
        }

    resp = await _send_post_json(
        provider,
        url,
        payload,
        headers=headers,
        timeout=timeout,
        custom_client=custom_client,
    )
    if resp.status_code != 200:
        _raise_http_error(provider, model, resp)
    return _extract_text_for_protocol(protocol, resp.json())


async def invoke_audio(
    provider: ResolvedProvider,
    model: str,
    *,
    prompt: str,
    audio_bytes: bytes,
    mime_type: str,
    timeout: float = 60.0,
    custom_client: httpx.AsyncClient | None = None,
) -> str:
    """Invoke native audio understanding (Gemini ``inlineData``)."""
    protocol = _normalize_protocol(provider)
    if protocol != "gemini":
        raise NotImplementedError(
            f"Native audio invocation is not supported for protocol {protocol!r}"
        )

    url = build_endpoint_url(provider, model, kind="chat")
    headers = build_auth_headers(provider, for_models=False)
    audio_b64 = base64.b64encode(audio_bytes).decode("ascii")

    gen_cfg: dict[str, Any] = {
        "temperature": 0.2,
        "maxOutputTokens": 4096,
    }
    t_cfg = gemini_thinking_config(model, "none")
    if t_cfg is not None:
        gen_cfg["thinkingConfig"] = t_cfg

    payload: dict[str, Any] = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"inlineData": {"mimeType": mime_type, "data": audio_b64}},
                    {"text": prompt},
                ],
            }
        ],
        "generationConfig": gen_cfg,
    }

    resp = await _send_post_json(
        provider,
        url,
        payload,
        headers=headers,
        timeout=timeout,
        custom_client=custom_client,
    )
    if resp.status_code != 200:
        _raise_http_error(provider, model, resp)
    return _extract_text_for_protocol(protocol, resp.json())


def _parse_models_payload(payload: Any) -> tuple[list[dict[str, str]], int]:
    """Extract normalized ``[{id, display_name}]`` items and raw count from model-list JSON."""
    raw_items: list[dict[str, str]] = []

    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        entries = payload["data"]
        raw_count = len(entries)
        for item in entries:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id") or "").strip()
            if not mid:
                continue
            display = str(
                item.get("display_name") or item.get("displayName") or item.get("name") or mid
            ).strip()
            raw_items.append({"id": mid, "display_name": display})
        return raw_items, raw_count

    if isinstance(payload, dict) and isinstance(payload.get("models"), list):
        entries = payload["models"]
        raw_count = len(entries)
        for item in entries:
            if not isinstance(item, dict):
                continue
            methods = item.get("supportedGenerationMethods")
            if isinstance(methods, list) and methods and "generateContent" not in methods:
                continue
            raw_name = str(item.get("id") or item.get("name") or "").strip()
            if not raw_name:
                continue
            mid = _clean_gemini_model(raw_name)
            display = str(item.get("displayName") or item.get("display_name") or mid).strip()
            raw_items.append({"id": mid, "display_name": display})
        return raw_items, raw_count

    if isinstance(payload, list):
        raw_count = len(payload)
        for item in payload:
            if isinstance(item, str) and item.strip():
                mid = item.strip()
                raw_items.append({"id": mid, "display_name": mid})
            elif isinstance(item, dict):
                mid = str(item.get("id") or item.get("name") or "").strip()
                if mid:
                    display = str(
                        item.get("display_name") or item.get("displayName") or mid
                    ).strip()
                    raw_items.append({"id": mid, "display_name": display})
        return raw_items, raw_count

    return [], 0


async def fetch_provider_models(
    provider: ResolvedProvider,
    *,
    timeout: float = 15.0,
    client: httpx.AsyncClient | None = None,
) -> tuple[list[dict[str, str]], int]:
    """Fetch and filter available chat models for *provider*; returns ``(models, raw_count)``."""
    url = build_endpoint_url(provider, kind="models")
    headers = build_auth_headers(provider, for_models=True)

    if client is not None and not client.is_closed:
        resp = await client.get(url, headers=headers, timeout=timeout)
    else:
        effective_proxy = resolve_proxy_for_url(url, provider.use_proxy)
        async with _make_proxy_client(effective_proxy, timeout) as tmp_client:
            resp = await tmp_client.get(url, headers=headers, timeout=timeout)

    if resp.status_code != 200:
        _raise_http_error(provider, "", resp)

    raw_items, raw_count = _parse_models_payload(resp.json())
    filtered = filter_discovered_models(provider.preset, raw_items)
    return filtered, raw_count


async def test_provider_connection(
    provider: ResolvedProvider,
    *,
    model: str = "",
    timeout: float = 15.0,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Probe provider connectivity (chat ping if *model* is supplied, else ``/models`` check)."""
    started = time.perf_counter()
    target_model = (model or "").strip()

    try:
        if target_model:
            reply = ""
            last_thinking_err: ProviderHTTPError | None = None
            for probe_thinking in ("none", "low", ""):
                try:
                    reply = await invoke_text(
                        provider,
                        target_model,
                        prompt="Reply with OK.",
                        thinking=probe_thinking,
                        temperature=0.0,
                        max_tokens=16,
                        timeout=timeout,
                        custom_client=client,
                    )
                    last_thinking_err = None
                    break
                except ProviderHTTPError as exc:
                    body_lower = (exc.body or "").lower()
                    is_thinking_400 = exc.status_code == 400 and (
                        "thinking" in body_lower or "reasoning" in body_lower
                    )
                    if is_thinking_400 and probe_thinking != "":
                        last_thinking_err = exc
                        continue
                    raise
            if last_thinking_err is not None:
                raise last_thinking_err
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            preview = _redact_secret((reply or "OK").strip()[:120], provider.api_key)
            return {
                "ok": True,
                "latency_ms": elapsed_ms,
                "model": target_model,
                "message": f"连接成功: {preview}" if preview else "连接成功",
                "error_code": "",
            }

        models, raw_count = await fetch_provider_models(
            provider,
            timeout=timeout,
            client=client,
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": True,
            "latency_ms": elapsed_ms,
            "model": "",
            "message": f"连接成功，发现 {len(models)} 个可用模型（原始 {raw_count} 个）",
            "error_code": "",
        }
    except ProviderHTTPError as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        safe_msg = _redact_secret(str(exc), provider.api_key)
        return {
            "ok": False,
            "latency_ms": elapsed_ms,
            "model": target_model,
            "message": safe_msg,
            "error_code": f"http_{exc.status_code}",
        }
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        safe_msg = _redact_secret(str(exc) or type(exc).__name__, provider.api_key)
        return {
            "ok": False,
            "latency_ms": elapsed_ms,
            "model": target_model,
            "message": safe_msg,
            "error_code": describe_exception(exc),
        }
