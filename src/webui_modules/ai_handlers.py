"""src/webui_modules/ai_handlers.py — 管理端多渠道 AI 预设、模型发现与连通性探测处理器。

安全与校验约束：
  - 所有端点均由路由层通过 ``require_guard(request, need_admin=True)`` 强制鉴权；
  - 绝不回传或记录任何明文 ``api_key``（无论是来自 ``.env`` 还是未保存表单），
    对所有错误文本、异常与响应字段执行严格脱敏剥离；
  - 未保存渠道表单与已保存渠道覆盖参数均复用 ``config_service.validate_ai_config``
    相同的 URL/协议/鉴权模式/自定义请求头校验规则。
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from typing import Any
from urllib.parse import quote, urlsplit

from src import webui
from src.translation.presets import PROVIDER_PRESETS, list_presets_payload
from src.translation.prompts import describe_exception
from src.translation.protocols import (
    ProviderHTTPError,
    ResolvedProvider,
    fetch_provider_models,
    test_provider_connection,
)
from src.translation.router import resolve_providers
from src.webui_modules.config_service import (
    _FORBIDDEN_ENV_KEYS,
    _SECRET_KEY_RE,
    default_provider_api_key_env,
    validate_ai_config,
)

_SYNTHETIC_PROBE_ID = "unsaved_probe"
_VALID_PROVIDER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


def _collect_secrets(*raw_values: Any) -> list[str]:
    """收集需严格脱敏的密钥明文及其常见 URL 编码变体（按长度降序）。"""
    variants: set[str] = set()
    for val in raw_values:
        if not isinstance(val, str):
            continue
        if val:
            variants.add(val)
        stripped = val.strip()
        if stripped:
            variants.add(stripped)
            encoded = quote(stripped, safe="")
            if encoded:
                variants.add(encoded)
    return sorted((s for s in variants if s), key=len, reverse=True)


def _redact_text(text: str, secrets: list[str]) -> str:
    if not text:
        return ""
    out = str(text)
    for secret in secrets:
        if secret in out:
            out = out.replace(secret, "[REDACTED]")
    return out


def _redact_errors(errors: list[str], secrets: list[str]) -> list[str]:
    return [_redact_text(str(err), secrets) for err in errors]


def _load_raw_config_safe() -> dict[str, Any]:
    try:
        with webui._mutation_lock:
            raw = webui._load_raw_config()
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _find_saved_provider(provider_id: str, raw_config: dict[str, Any]) -> ResolvedProvider | None:
    """按 ``provider_id`` 查找已保存渠道（优先从 ``resolve_providers`` 命中，兼容禁用/未填密钥渠道）。"""
    active_providers, _is_legacy = resolve_providers(raw_config)
    for prov in active_providers:
        if prov.id == provider_id:
            return prov

    raw_list = raw_config.get("ai_providers")
    if not isinstance(raw_list, list):
        return None

    for item in raw_list:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("id") or "").strip()
        if pid != provider_id:
            continue
        preset = str(item.get("preset") or "custom").strip().lower() or "custom"
        preset_spec = PROVIDER_PRESETS.get(preset)
        protocol = str(
            item.get("protocol") or (preset_spec.default_protocol if preset_spec else "openai_chat")
        ).strip().lower()
        base_url = str(
            item.get("base_url") or (preset_spec.default_base_url if preset_spec else "")
        ).strip()
        auth_mode = str(item.get("auth_mode") or "api_key").strip().lower() or "api_key"
        if auth_mode == "none":
            api_key_env = ""
            api_key = ""
        else:
            api_key_env = str(item.get("api_key_env") or "").strip() or default_provider_api_key_env(pid)
            if (
                api_key_env
                and api_key_env not in _FORBIDDEN_ENV_KEYS
                and _SECRET_KEY_RE.match(api_key_env)
            ):
                api_key = os.getenv(api_key_env, "").strip()
            else:
                api_key = ""
        name = str(item.get("name") or (preset_spec.name if preset_spec else pid)).strip() or pid
        models_endpoint = str(item.get("models_endpoint") or "").strip()
        chat_path = str(item.get("chat_path") or "").strip()
        raw_proxy = item.get("use_proxy")
        use_proxy = (
            ("true" if raw_proxy else "false")
            if isinstance(raw_proxy, bool)
            else (str(raw_proxy or "auto").strip().lower() or "auto")
        )
        raw_headers = item.get("extra_headers")
        extra_headers = (
            {
                str(k): str(v)
                for k, v in raw_headers.items()
                if isinstance(k, str) and isinstance(v, str)
            }
            if isinstance(raw_headers, dict)
            else {}
        )
        return ResolvedProvider(
            id=pid,
            name=name,
            preset=preset,
            protocol=protocol,
            base_url=base_url,
            models_endpoint=models_endpoint,
            auth_mode=auth_mode,
            api_key=api_key,
            api_key_env=api_key_env,
            use_proxy=use_proxy,
            extra_headers=extra_headers,
            chat_path=chat_path,
        )
    return None


def _url_origin(raw: Any) -> tuple[str, str, int] | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = urlsplit(raw.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return (parsed.scheme.lower(), parsed.hostname.lower(), port)
    except ValueError:
        return None


def _is_metadata_host(raw: Any) -> bool:
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        host = (urlsplit(raw.strip()).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return host in {
        "169.254.169.254",
        "fd00:ec2::254",
        "metadata.google.internal",
        "metadata.goog",
    }


def _resolve_provider_from_body(
    body: dict[str, Any],
) -> tuple[ResolvedProvider | None, list[str], list[str]]:
    """解析并校验请求体中的已保存渠道引用或未保存表单，返回 ``(provider, errors, secrets)``。"""
    raw_api_key = body.get("api_key")
    secrets = _collect_secrets(raw_api_key)
    errors: list[str] = []

    raw_pid = body.get("provider_id")
    if raw_pid is not None and not isinstance(raw_pid, str):
        return None, _redact_errors(["provider_id 必须是字符串"], secrets), secrets
    provider_id = (raw_pid or "").strip()

    saved: ResolvedProvider | None = None
    if provider_id:
        raw_config = _load_raw_config_safe()
        saved = _find_saved_provider(provider_id, raw_config)
        if saved is not None:
            secrets = _collect_secrets(raw_api_key, saved.api_key)
        else:
            has_unsaved_fields = any(
                k in body and body.get(k) not in (None, "")
                for k in ("preset", "protocol", "base_url")
            )
            if not has_unsaved_fields:
                return (
                    None,
                    _redact_errors([f"未找到已保存的 AI 渠道: {provider_id!r}"], secrets),
                    secrets,
                )

    # 1. preset
    raw_preset = body.get("preset")
    if raw_preset is not None and raw_preset != "":
        if not isinstance(raw_preset, str):
            preset: Any = raw_preset
        else:
            preset = raw_preset.strip().lower()
    elif saved is not None:
        preset = saved.preset
    else:
        preset = "custom"

    preset_spec = PROVIDER_PRESETS.get(preset) if isinstance(preset, str) else None

    # 2. protocol
    raw_protocol = body.get("protocol")
    if raw_protocol is not None and raw_protocol != "":
        if not isinstance(raw_protocol, str):
            protocol: Any = raw_protocol
        else:
            protocol = raw_protocol.strip().lower()
    elif saved is not None:
        if preset != saved.preset and preset_spec is not None:
            protocol = preset_spec.default_protocol
        else:
            protocol = saved.protocol
    else:
        protocol = preset_spec.default_protocol if preset_spec is not None else ""

    # 3. base_url
    raw_base_url = body.get("base_url")
    if raw_base_url is not None:
        if not isinstance(raw_base_url, str):
            base_url: Any = raw_base_url
        elif raw_base_url.strip():
            base_url = raw_base_url
        elif saved is not None:
            base_url = saved.base_url
        else:
            base_url = preset_spec.default_base_url if preset_spec is not None else ""
    elif saved is not None:
        base_url = saved.base_url
    else:
        base_url = preset_spec.default_base_url if preset_spec is not None else ""

    # 4. models_endpoint & chat_path
    models_endpoint = body["models_endpoint"] if ("models_endpoint" in body and body["models_endpoint"] is not None) else (
        saved.models_endpoint if saved is not None else ""
    )
    chat_path = body["chat_path"] if ("chat_path" in body and body["chat_path"] is not None) else (
        saved.chat_path if saved is not None else ""
    )

    # 5. auth_mode
    raw_auth_mode = body.get("auth_mode")
    if raw_auth_mode is not None and raw_auth_mode != "":
        if not isinstance(raw_auth_mode, str):
            auth_mode: Any = raw_auth_mode
        else:
            auth_mode = raw_auth_mode.strip().lower()
    elif saved is not None:
        auth_mode = saved.auth_mode
    else:
        auth_mode = "api_key"

    # 6. use_proxy
    raw_use_proxy = body.get("use_proxy")
    if raw_use_proxy is not None and raw_use_proxy != "":
        if isinstance(raw_use_proxy, bool):
            use_proxy: Any = "true" if raw_use_proxy else "false"
        elif isinstance(raw_use_proxy, str):
            use_proxy = raw_use_proxy.strip().lower()
        else:
            use_proxy = raw_use_proxy
    elif saved is not None:
        use_proxy = saved.use_proxy
    else:
        use_proxy = "auto"

    # 7. extra_headers
    if "extra_headers" in body and body["extra_headers"] is not None:
        extra_headers: Any = body["extra_headers"]
    elif saved is not None:
        extra_headers = dict(saved.extra_headers)
    else:
        extra_headers = {}

    # 8. api_key (form override takes precedence when non-empty; empty string keeps saved .env key
    #    ONLY when target origin matches saved provider — prevents exfiltrating write-only .env keys)
    origin_changed = False
    if saved is not None:
        saved_base_origin = _url_origin(saved.base_url)
        new_base_origin = _url_origin(base_url)
        if new_base_origin is not None and new_base_origin != saved_base_origin:
            origin_changed = True
        new_models_origin = _url_origin(models_endpoint)
        if new_models_origin is not None:
            saved_models_origin = _url_origin(saved.models_endpoint) or saved_base_origin
            if new_models_origin != saved_models_origin:
                origin_changed = True
        new_chat_origin = _url_origin(chat_path)
        if new_chat_origin is not None:
            saved_chat_origin = _url_origin(saved.chat_path) or saved_base_origin
            if new_chat_origin != saved_chat_origin:
                origin_changed = True

    effective_api_key = ""
    if raw_api_key is not None:
        if not isinstance(raw_api_key, str):
            errors.append("api_key 必须是字符串")
        elif any(ch in raw_api_key for ch in "\r\n\x00"):
            errors.append("api_key 包含非法控制字符")
        elif raw_api_key.strip():
            effective_api_key = raw_api_key.strip()
        elif saved is not None and not origin_changed:
            effective_api_key = saved.api_key
    elif saved is not None and not origin_changed:
        effective_api_key = saved.api_key

    if saved is not None and origin_changed and auth_mode == "api_key" and not (isinstance(raw_api_key, str) and raw_api_key.strip()):
        errors.append("修改目标地址时必须重新提供 api_key，禁止复用已保存密钥")

    if _is_metadata_host(base_url) or _is_metadata_host(models_endpoint) or _is_metadata_host(chat_path):
        errors.append("禁止访问云元数据地址")

    # Reuse config_service.validate_ai_config for URL/scheme/preset/protocol/auth_mode/extra_headers
    candidate_id = provider_id if _VALID_PROVIDER_ID_RE.fullmatch(provider_id) else _SYNTHETIC_PROBE_ID
    label = provider_id or candidate_id
    candidate_api_key_env = ""
    if auth_mode == "api_key":
        candidate_api_key_env = (
            (saved.api_key_env if saved is not None and saved.api_key_env else "")
            or default_provider_api_key_env(candidate_id)
            or default_provider_api_key_env(_SYNTHETIC_PROBE_ID)
        )

    candidate: dict[str, Any] = {
        "id": candidate_id,
        "preset": preset,
        "protocol": protocol,
        "base_url": base_url,
        "models_endpoint": models_endpoint,
        "chat_path": chat_path,
        "auth_mode": auth_mode,
        "api_key_env": candidate_api_key_env,
        "use_proxy": use_proxy,
        "extra_headers": extra_headers,
    }
    errors.extend(validate_ai_config({"ai_providers": [candidate]}))

    if auth_mode == "api_key" and not effective_api_key and (
        raw_api_key is None
        or (isinstance(raw_api_key, str) and not any(ch in raw_api_key for ch in "\r\n\x00"))
    ):
        errors.append("该 AI 渠道需要配置 API Key（请填写 api_key 或先在 .env 中设置对应密钥）")

    if errors:
        return None, _redact_errors(errors, secrets), secrets

    clean_headers = (
        {k.strip(): v.strip() for k, v in extra_headers.items()}
        if isinstance(extra_headers, dict)
        else {}
    )
    name = str(
        body.get("name")
        or (saved.name if saved is not None else "")
        or (preset_spec.name if preset_spec is not None else "")
        or label
    ).strip() or label

    resolved = ResolvedProvider(
        id=provider_id or _SYNTHETIC_PROBE_ID,
        name=name,
        preset=str(preset),
        protocol=str(protocol),
        base_url=str(base_url).strip(),
        models_endpoint=str(models_endpoint).strip() if isinstance(models_endpoint, str) else "",
        auth_mode=str(auth_mode),
        api_key="" if auth_mode == "none" else effective_api_key,
        api_key_env="" if auth_mode == "none" else (saved.api_key_env if saved is not None else ""),
        use_proxy=str(use_proxy),
        extra_headers=clean_headers,
        chat_path=str(chat_path).strip() if isinstance(chat_path, str) else "",
    )
    return resolved, [], secrets


def handle_ai_presets() -> tuple[dict[str, Any], int]:
    """GET /api/ai/presets — 返回全部内置官方渠道预设及自定义预设元数据。"""
    return {"ok": True, "presets": list_presets_payload()}, 200


async def handle_ai_providers_models(body: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """POST /api/ai/providers/models — 拉取指定已保存渠道或未保存表单的可用模型列表。"""
    provider, errors, secrets = await asyncio.to_thread(_resolve_provider_from_body, body)
    if errors or provider is None:
        return {"ok": False, "errors": errors or ["AI 渠道参数无效"]}, 400

    try:
        models, total_raw = await fetch_provider_models(provider)
    except ProviderHTTPError as exc:
        safe_msg = _redact_text(str(exc), secrets)
        return {
            "ok": False,
            "errors": [safe_msg],
            "error_code": f"http_{exc.status_code}",
        }, 502
    except Exception as exc:
        safe_msg = _redact_text(str(exc) or type(exc).__name__, secrets)
        return {
            "ok": False,
            "errors": [safe_msg],
            "error_code": describe_exception(exc),
        }, 502

    safe_models = [
        {
            "id": _redact_text(str(item.get("id") or ""), secrets),
            "display_name": _redact_text(str(item.get("display_name") or item.get("id") or ""), secrets),
        }
        for item in (models or [])
        if isinstance(item, dict) and item.get("id")
    ]
    return {
        "ok": True,
        "models": safe_models,
        "total_raw": int(total_raw),
    }, 200


async def handle_ai_providers_test(body: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """POST /api/ai/providers/test — 探测渠道（或指定模型）连通性与延迟，并严格剥离密钥。"""
    raw_model = body.get("model")
    secrets = _collect_secrets(body.get("api_key"))
    if raw_model is not None and not isinstance(raw_model, str):
        err_msg = "model 必须是字符串"
        return {
            "ok": False,
            "latency_ms": 0,
            "model": "",
            "message": err_msg,
            "error_code": "invalid_config",
            "errors": [err_msg],
        }, 400
    model = (raw_model or "").strip()

    provider, errors, secrets = await asyncio.to_thread(_resolve_provider_from_body, body)
    if errors or provider is None:
        safe_errors = errors or ["AI 渠道参数无效"]
        return {
            "ok": False,
            "latency_ms": 0,
            "model": _redact_text(model, secrets),
            "message": safe_errors[0],
            "error_code": "invalid_config",
            "errors": safe_errors,
        }, 400

    started = time.perf_counter()
    try:
        result = await test_provider_connection(provider, model=model)
    except ProviderHTTPError as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": False,
            "latency_ms": max(0, elapsed_ms),
            "model": _redact_text(model, secrets),
            "message": _redact_text(str(exc), secrets),
            "error_code": f"http_{exc.status_code}",
        }, 200
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": False,
            "latency_ms": max(0, elapsed_ms),
            "model": _redact_text(model, secrets),
            "message": _redact_text(str(exc) or type(exc).__name__, secrets),
            "error_code": describe_exception(exc),
        }, 200

    return {
        "ok": bool(result.get("ok")),
        "latency_ms": max(0, int(result.get("latency_ms", 0))),
        "model": _redact_text(str(result.get("model", model) or ""), secrets),
        "message": _redact_text(str(result.get("message", "") or ""), secrets),
        "error_code": _redact_text(str(result.get("error_code", "") or ""), secrets),
    }, 200


__all__ = [
    "handle_ai_presets",
    "handle_ai_providers_models",
    "handle_ai_providers_test",
]
