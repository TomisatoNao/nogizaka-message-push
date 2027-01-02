"""4-protocol HTTP adapter, model discovery, and connectivity probe for AI providers."""

from __future__ import annotations

import asyncio
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess  # nosec B404 - controlled local ffmpeg invocation
import tempfile
import time
from typing import Any
from urllib.parse import quote, urlparse, urlunparse
import weakref

import httpx

from src.config.store import get_config
from src.logger import log_all
from src.translation.http_client import (
    _get_httpx,
    _get_post_json,
    _post_json as _ORIG_POST_JSON,
    _post_request,
)
from src.translation.presets import (
    PROVIDER_PRESETS,
    SUPPORTED_PROTOCOLS,
    filter_discovered_models,
    json_schema_mode,
    resolve_proxy_for_url,
)
from src.translation.prompts import describe_exception
from src.translation.protocol_adapters import (
    _clean_gemini_model,
    _sanitize_gemini_schema as _sanitize_gemini_schema,
    _unwrap_json_schema as _unwrap_json_schema,
    get_protocol_adapter,
)
from src.translation.types import (
    ANTHROPIC_VERSION as ANTHROPIC_VERSION,
    ProviderHTTPError as ProviderHTTPError,
    ResolvedProvider as ResolvedProvider,
)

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

_UNSUPPORTED_SCHEMA_MODELS: set[tuple[str, str, str]] = set()
_UNSUPPORTED_JSON_OBJECT_MODELS: set[tuple[str, str, str]] = set()

_PROXY_LOOP_CLIENTS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[str | None, httpx.AsyncClient]
] = weakref.WeakKeyDictionary()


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
    return get_protocol_adapter(protocol).is_full_chat_path(path.lower(), path)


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
    adapter = get_protocol_adapter(protocol)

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
            target_path = _DEFAULT_MODELS_PATHS.get(protocol, adapter.default_models_path)
        return _join_base_and_path(models_base, target_path)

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
        target_path = _DEFAULT_CHAT_PATHS.get(protocol, adapter.default_chat_path)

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
        return get_protocol_adapter(protocol).default_auth_style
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
    httpx_mod = _get_httpx()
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
    if _make_proxy_client is not _default_make_proxy_client or _get_httpx() is not httpx:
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


async def close_proxy_loop_clients(loop: asyncio.AbstractEventLoop | None = None) -> None:
    """Close and evict all per-provider proxy AsyncClients cached for ``loop``."""
    target_loop = loop
    if target_loop is None:
        try:
            target_loop = asyncio.get_running_loop()
        except RuntimeError:
            return
    per_proxy = _PROXY_LOOP_CLIENTS.pop(target_loop, None)
    if not per_proxy:
        return
    for client in list(per_proxy.values()):
        if client is not None and not client.is_closed:
            try:
                await client.aclose()
            except Exception:  # nosec B110
                pass


async def _post_multipart(
    url: str,
    files: dict[str, Any],
    headers: dict[str, str] | None = None,
    custom_client: httpx.AsyncClient | None = None,
    timeout: float | None = None,
) -> httpx.Response:
    """Send multipart/form-data POST via shared pool (without Content-Type override)."""
    return await _post_request(
        url,
        files=files,
        headers=headers,
        default_headers=None,
        custom_client=custom_client,
        timeout=timeout,
    )


_ORIG_POST_MULTIPART = _post_multipart


async def _dispatch_provider_post(
    provider: ResolvedProvider,
    url: str,
    post_fn: Any,
    orig_fn: Any,
    body_arg: Any,
    *,
    headers: dict[str, str],
    timeout: float,
    custom_client: httpx.AsyncClient | None = None,
) -> httpx.Response:
    """Dispatch JSON or multipart POST honoring test seams and per-provider proxy."""
    if post_fn is not orig_fn:
        return await post_fn(
            url,
            body_arg,
            headers=headers,
            custom_client=custom_client,
            timeout=timeout,
        )

    if custom_client is not None and not custom_client.is_closed:
        return await post_fn(
            url,
            body_arg,
            headers=headers,
            custom_client=custom_client,
            timeout=timeout,
        )

    effective_proxy = resolve_proxy_for_url(url, provider.use_proxy)
    global_proxy = get_config().runtime.proxy.strip() or None
    if effective_proxy == global_proxy:
        return await post_fn(
            url,
            body_arg,
            headers=headers,
            custom_client=None,
            timeout=timeout,
        )

    proxy_client, should_close = _get_or_create_proxy_client(effective_proxy, timeout)
    if should_close:
        async with proxy_client:
            return await post_fn(
                url,
                body_arg,
                headers=headers,
                custom_client=proxy_client,
                timeout=timeout,
            )
    return await post_fn(
        url,
        body_arg,
        headers=headers,
        custom_client=proxy_client,
        timeout=timeout,
    )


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
    return await _dispatch_provider_post(
        provider,
        url,
        _get_post_json(),
        _ORIG_POST_JSON,
        payload,
        headers=headers,
        timeout=timeout,
        custom_client=custom_client,
    )


async def _send_post_multipart(
    provider: ResolvedProvider,
    url: str,
    files: dict[str, Any],
    *,
    headers: dict[str, str],
    timeout: float,
    custom_client: httpx.AsyncClient | None = None,
) -> httpx.Response:
    """Send multipart POST honoring ``protocols._post_multipart`` test seam and per-provider proxy."""
    return await _dispatch_provider_post(
        provider,
        url,
        _post_multipart,
        _ORIG_POST_MULTIPART,
        files,
        headers=headers,
        timeout=timeout,
        custom_client=custom_client,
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

    adapter = get_protocol_adapter(protocol)
    compat_key = (provider.id, protocol, (model or "").strip().lower())
    cap = json_schema_mode(provider.preset, protocol, model)

    if cap == "json_schema" and has_schema:
        if compat_key not in _UNSUPPORTED_SCHEMA_MODELS:
            return "json_schema"
        if adapter.supports_json_object and compat_key not in _UNSUPPORTED_JSON_OBJECT_MODELS:
            return "json_object"
        return "prompt"

    if cap in ("json_schema", "json_object") and (json_mode or has_schema):
        if adapter.supports_json_object and compat_key not in _UNSUPPORTED_JSON_OBJECT_MODELS:
            return "json_object"
    return "prompt"


def _is_schema_format_400(status_code: int, body: str) -> bool:
    if status_code != 400:
        return False
    low = (body or "").lower()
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
    return get_protocol_adapter(protocol).build_text_payload(
        provider,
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


def _extract_text_for_protocol(protocol: str, data: dict[str, Any]) -> str:
    return get_protocol_adapter(protocol).extract_text(data)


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
    adapter = get_protocol_adapter(protocol)
    url = build_endpoint_url(provider, model, kind="chat")
    headers = build_auth_headers(provider, for_models=False)
    adapter.prepare_chat_headers(headers)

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

    payload = adapter.build_text_payload(
        provider,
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
        retry_payload = adapter.build_text_payload(
            provider,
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

    return adapter.extract_text(resp.json())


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
    adapter = get_protocol_adapter(protocol)
    url = build_endpoint_url(provider, model, kind="chat")
    headers = build_auth_headers(provider, for_models=False)
    adapter.prepare_chat_headers(headers)

    payload = adapter.build_vision_payload(
        model,
        prompt=prompt,
        image_b64=image_b64,
        mime_type=mime_type,
        max_tokens=max_tokens,
        temperature=temperature,
    )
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
    return adapter.extract_text(resp.json())


_DEEPSEEK_ASR_MAX_BYTES = 8 * 1024 * 1024
_DEEPSEEK_ASR_PASSTHROUGH_MAX_BYTES = 7 * 1024 * 1024
_DEEPSEEK_ASR_SEGMENT_SECONDS = 110


def is_deepseek_asr_provider(provider: ResolvedProvider) -> bool:
    """Return True when *provider* targets DeepSeek official API (supports `/v1/tools/asr`)."""
    if (provider.preset or "").strip().lower() == "deepseek":
        return True
    host = (urlparse((provider.base_url or "").strip()).hostname or "").strip().lower()
    return host == "api.deepseek.com"


def supports_voice_provider(provider: ResolvedProvider) -> bool:
    """Return True if *provider* can execute voice transcription (Gemini native or DeepSeek ASR)."""
    try:
        if _normalize_protocol(provider) == "gemini":
            return True
    except ValueError:
        pass
    return is_deepseek_asr_provider(provider)


def build_deepseek_asr_url(provider: ResolvedProvider) -> str:
    """Build DeepSeek official ``/v1/tools/asr`` URL regardless of chat protocol path."""
    raw_base = (provider.base_url or PROVIDER_PRESETS["deepseek"].default_base_url).strip()
    if not raw_base:
        raw_base = PROVIDER_PRESETS["deepseek"].default_base_url
    parsed = urlparse(raw_base)
    path = (parsed.path or "").rstrip("/")
    low = path.lower()
    for suffix in (
        "/anthropic/v1/messages",
        "/anthropic",
        "/chat/completions",
        "/responses",
        "/messages",
    ):
        if low.endswith(suffix):
            path = path[: -len(suffix)]
            break
    root_url = urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))
    return _join_base_and_path(root_url, "/v1/tools/asr")


def _is_wav_bytes(data: bytes) -> bool:
    return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"


def _is_ogg_opus_bytes(data: bytes) -> bool:
    return len(data) >= 36 and data[:4] == b"OggS" and b"OpusHead" in data[:128]


def _probe_audio_duration_seconds(audio_path: str) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        proc = subprocess.run(  # nosec B603 - local ffprobe check on temp file
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                audio_path,
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            return None
        val = float((proc.stdout or "").strip())
        return val if val >= 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _run_ffmpeg_segment(
    ffmpeg: str,
    in_path: str,
    out_pattern: str,
    codec_args: list[str],
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(  # nosec B603 - controlled local ffmpeg invocation
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            in_path,
            "-vn",
            "-ac",
            "1",
            *codec_args,
            "-f",
            "segment",
            "-segment_time",
            str(_DEEPSEEK_ASR_SEGMENT_SECONDS),
            "-reset_timestamps",
            "1",
            out_pattern,
        ],
        capture_output=True,
        timeout=60,
        check=False,
    )


def _transcode_audio_for_deepseek_asr(
    audio_bytes: bytes,
    mime_type: str = "",
) -> list[tuple[str, bytes, str]]:
    """Prepare Ogg Opus or 16-bit PCM WAV <=120s chunks for DeepSeek ``/v1/tools/asr``."""
    is_ogg_opus = _is_ogg_opus_bytes(audio_bytes)
    is_wav = _is_wav_bytes(audio_bytes)
    ffmpeg = shutil.which("ffmpeg")

    if (is_ogg_opus or is_wav) and len(audio_bytes) <= _DEEPSEEK_ASR_PASSTHROUGH_MAX_BYTES:
        passthrough_name = "voice.ogg" if is_ogg_opus else "voice.wav"
        passthrough_mime = "audio/ogg" if is_ogg_opus else "audio/wav"
        if not ffmpeg:
            return [(passthrough_name, audio_bytes, passthrough_mime)]
        with tempfile.TemporaryDirectory() as tmpdir:
            probe_path = os.path.join(tmpdir, passthrough_name)
            Path(probe_path).write_bytes(audio_bytes)
            dur = _probe_audio_duration_seconds(probe_path)
            if dur is None or dur <= 115.0:
                return [(passthrough_name, audio_bytes, passthrough_mime)]

    if not ffmpeg:
        raise RuntimeError("ffmpeg not found for DeepSeek ASR transcoding")

    with tempfile.TemporaryDirectory() as tmpdir:
        in_path = os.path.join(tmpdir, "input.bin")
        Path(in_path).write_bytes(audio_bytes)

        ogg_pattern = os.path.join(tmpdir, "seg_%03d.ogg")
        res = _run_ffmpeg_segment(ffmpeg, in_path, ogg_pattern, ["-c:a", "libopus", "-b:a", "32k"])
        seg_files = sorted(Path(tmpdir).glob("seg_*.ogg"))
        out_mime = "audio/ogg"

        if res.returncode != 0 or not seg_files:
            for stale in seg_files:
                stale.unlink(missing_ok=True)
            wav_pattern = os.path.join(tmpdir, "seg_%03d.wav")
            res = _run_ffmpeg_segment(
                ffmpeg, in_path, wav_pattern, ["-ar", "16000", "-c:a", "pcm_s16le"]
            )
            seg_files = sorted(Path(tmpdir).glob("seg_*.wav"))
            out_mime = "audio/wav"

        if res.returncode != 0 or not seg_files:
            err = (res.stderr or b"").decode("utf-8", "ignore").strip()
            raise RuntimeError(f"ffmpeg transcode failed for DeepSeek ASR: {err or res.returncode}")

        chunks: list[tuple[str, bytes, str]] = []
        for seg_path in seg_files:
            data = seg_path.read_bytes()
            if not data:
                continue
            if len(data) > _DEEPSEEK_ASR_MAX_BYTES:
                raise RuntimeError(
                    f"DeepSeek ASR segment {seg_path.name} exceeds 8 MiB ({len(data)} bytes)"
                )
            chunks.append((seg_path.name, data, out_mime))

        if not chunks:
            raise RuntimeError("DeepSeek ASR transcode produced empty audio segments")
        return chunks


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
    """Invoke audio transcription/understanding (Gemini native audio or DeepSeek `/v1/tools/asr`)."""
    protocol = _normalize_protocol(provider)
    adapter = get_protocol_adapter(protocol)
    if adapter.supports_native_audio:
        url = build_endpoint_url(provider, model, kind="chat")
        headers = build_auth_headers(provider, for_models=False)
        adapter.prepare_chat_headers(headers)
        audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
        payload = adapter.build_audio_payload(
            model,
            prompt=prompt,
            audio_b64=audio_b64,
            mime_type=mime_type,
        )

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
        return adapter.extract_text(resp.json())

    if is_deepseek_asr_provider(provider):
        asr_url = build_deepseek_asr_url(provider)
        headers: dict[str, str] = {}
        auth_mode = (provider.auth_mode or "api_key").strip().lower()
        api_key = (provider.api_key or "").strip()
        if auth_mode != "none" and api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        _merge_safe_extra_headers(headers, provider.extra_headers)

        chunks = await asyncio.to_thread(_transcode_audio_for_deepseek_asr, audio_bytes, mime_type)
        parts: list[str] = []
        for fname, chunk_bytes, chunk_mime in chunks:
            resp = await _send_post_multipart(
                provider,
                asr_url,
                {"file": (fname, chunk_bytes, chunk_mime)},
                headers=headers,
                timeout=timeout,
                custom_client=custom_client,
            )
            if resp.status_code != 200:
                _raise_http_error(provider, model or "deepseek-asr", resp)
            data = resp.json()
            text = str((data or {}).get("text") or "").strip() if isinstance(data, dict) else ""
            if text:
                parts.append(text)
        full_text = " ".join(parts).strip()
        if not full_text:
            return ""
        return json.dumps({"transcript": full_text, "translation": ""}, ensure_ascii=False)

    raise NotImplementedError(
        f"Native audio invocation is not supported for protocol {protocol!r}"
    )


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
        resp = await client.get(url, headers=headers, timeout=timeout, follow_redirects=False)
    else:
        effective_proxy = resolve_proxy_for_url(url, provider.use_proxy)
        async with _make_proxy_client(effective_proxy, timeout) as tmp_client:
            resp = await tmp_client.get(url, headers=headers, timeout=timeout, follow_redirects=False)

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
