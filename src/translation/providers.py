"""src/translation/providers.py — Gemini 与智谱 GLM 模型 HTTP 客户端与推理调用层。"""

from __future__ import annotations

import asyncio
import base64
import sys
import weakref

import httpx

import src.config.config as cfg
from src.logger import log_all
from src.translation.presets import gemini_thinking_config
from src.translation.prompts import (
    _extract_text_gemini,
    _parse_json_response,
    _parse_voice_json_response,
)
from src.translation.router import (
    _is_primary_key_invalid_response,
    _model_timeout,
    _safe_float_config,
    clear_model_cooldown,
    clear_primary_key_cooldown,
    mark_model_cooldown,
    mark_primary_key_cooldown,
)


def _translator_mod():
    return sys.modules.get("src.translator")


def _get_httpx():
    mod = _translator_mod()
    return getattr(mod, "httpx", httpx) if mod is not None else httpx


def _get_limiter():
    mod = _translator_mod()
    return getattr(mod, "_limiter", None) if mod is not None else None


def _get_http_client():
    mod = _translator_mod()
    return getattr(mod, "_http_client", None) if mod is not None else None


def _get_post_json():
    mod = _translator_mod()
    return getattr(mod, "_post_json", _post_json) if mod is not None else _post_json


_LOOP_CLIENTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, tuple[str | None, httpx.AsyncClient]] = weakref.WeakKeyDictionary()


def create_client(timeout: float | None = None) -> _get_httpx().AsyncClient:
    """创建与主循环一致的翻译 HTTP 客户端。

    WebUI 手动翻译运行在独立线程/事件循环中，不能直接复用主循环的
    ``AsyncClient``。该工厂保证它仍使用相同的代理、重定向和连接池策略。
    """
    req_timeout = timeout if timeout is not None else _model_timeout()
    proxy_url = getattr(cfg, "PROXY", "") or None
    return _get_httpx().AsyncClient(
        timeout=req_timeout,
        proxy=proxy_url,
        follow_redirects=True,
        limits=_get_httpx().Limits(max_connections=12, max_keepalive_connections=8, keepalive_expiry=60.0),
    )


async def _post_json(url: str, payload: dict, headers: dict | None = None, custom_client: _get_httpx().AsyncClient = None, timeout: float | None = None) -> _get_httpx().Response:
    """发送 AI 请求。优先复用当前事件循环内可用的共享保活连接池，避免重复 TCP/TLS 握手。"""
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req_timeout = timeout if timeout is not None else _model_timeout()

    if custom_client is not None and not custom_client.is_closed:
        return await custom_client.post(url, json=payload, headers=req_headers, timeout=req_timeout)

    try:
        curr_loop = asyncio.get_running_loop()
    except RuntimeError:
        curr_loop = None

    if _get_http_client() is not None and not _get_http_client().is_closed and curr_loop is not None and curr_loop.is_running():
        transport = getattr(_get_http_client(), "_transport", None)
        t_loop = getattr(transport, "_loop", None)
        if t_loop is None or t_loop is curr_loop:
            try:
                return await _get_http_client().post(url, json=payload, headers=req_headers, timeout=req_timeout)
            except RuntimeError as ex:
                if "Event loop" in str(ex):
                    pass
                else:
                    raise

    proxy_url = getattr(cfg, "PROXY", "") or None
    httpx_mod = _get_httpx()
    if curr_loop is not None and curr_loop.is_running() and httpx_mod is httpx:
        cached = _LOOP_CLIENTS.get(curr_loop)
        if cached is not None:
            cached_proxy, cached_client = cached
            if cached_proxy == proxy_url and not cached_client.is_closed:
                return await cached_client.post(url, json=payload, headers=req_headers, timeout=req_timeout)
        warm_client = create_client(timeout=req_timeout)
        _LOOP_CLIENTS[curr_loop] = (proxy_url, warm_client)
        return await warm_client.post(url, json=payload, headers=req_headers, timeout=req_timeout)

    async with httpx_mod.AsyncClient(timeout=req_timeout, proxy=proxy_url) as client:
        return await client.post(url, json=payload, headers=req_headers)


async def _call_model_text(model: dict, prompt: str, custom_client: httpx.AsyncClient = None) -> str:
    """按 provider 规范请求单条文本翻译（带 15s 快速超时以保障多模型快速 Failover）。"""
    provider = model.get("provider", "gemini")
    text_timeout = getattr(cfg, "TRANSLATE_TEXT_TIMEOUT", 15.0)
    if provider == "zhipu":
        url = model.get("url") or "https://open.bigmodel.cn/api/paas/v4/chat/completions"
        headers = {"Authorization": f"Bearer {cfg.ZHIPU_API_KEY}"}
        payload = {
            "model": model["name"],
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 4096,
        }
        resp = await _get_post_json()(url, payload, headers=headers, custom_client=custom_client, timeout=text_timeout)
        if resp.status_code == 200:
            data = resp.json()
            choices = data.get("choices") or []
            if choices:
                txt = (choices[0].get("message", {}).get("content") or "").strip()
                if txt:
                    clear_model_cooldown(model.get("name", ""))
                return txt
        elif resp.status_code in (429, 500, 502, 503, 504):
            mark_model_cooldown(model.get("name", ""), 60.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        else:
            log_all(f"⚠️ 智谱模型 {model['name']} 返回 HTTP {resp.status_code}", is_debug=True)
            return ""
    else:
        url = model["url"]
        tier = model.get("api_key_tier", "default")
        cooldown_key = model.get("cooldown_key") or model.get("name", "")
        api_key = getattr(cfg, "GEMINI_PRIMARY_API_KEY", "") if tier == "primary" else getattr(cfg, "GEMINI_API_KEY", "")
        headers = {}
        if "key=" not in url and api_key:
            headers["x-goog-api-key"] = api_key
        resp = await _post_gemini_with_compat(
            url,
            prompt,
            model.get("name", ""),
            headers=headers if headers else None,
            custom_client=custom_client,
            timeout=text_timeout,
            max_output_tokens=4096,
            json_mode=False,
        )
        if resp.status_code == 200:
            res_txt = _extract_text_gemini(resp.json(), model["name"])
            if res_txt:
                clear_model_cooldown(cooldown_key)
                if tier == "primary":
                    clear_primary_key_cooldown()
            return res_txt
        elif tier == "primary" and _is_primary_key_invalid_response(resp.status_code, getattr(resp, "text", "")):
            mark_primary_key_cooldown(600.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        elif resp.status_code in (429, 500, 502, 503, 504):
            mark_model_cooldown(cooldown_key, 60.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        else:
            log_all(f"⚠️ Gemini 模型 {model['name']} 返回 HTTP {resp.status_code}", is_debug=True)
            return ""
    return ""

_UNSUPPORTED_THINKING_MODELS: set[str] = set()
_UNSUPPORTED_JSON_MODE_MODELS: set[str] = set()


def _default_thinking_budget(model_name: str) -> int | None:
    """为支持思考模式的 Gemini 模型返回低延迟翻译思考预算。

    - Flash 系列支持 0（完全关闭隐式思考链，最快响应）
    - Pro / 3.x / 4.x 推理模型使用最小思考预算 128（保留 Pro 级语感同时砍掉 15~25s 冗余思考耗时）
    - 1.5 / 2.0 等旧模型不传 thinkingConfig
    """
    low = (model_name or "").strip().lower()
    if not low or "gemini-1." in low or "gemini-2.0" in low:
        return None
    if "flash" in low:
        return 0
    if any(tag in low for tag in ("2.5-pro", "gemini-3", "gemini-4", "pro-latest", "pro-preview")):
        return 128
    return None


def _build_gemini_generation_config(
    model_name: str,
    *,
    max_output_tokens: int,
    temperature: float = 0.3,
    json_mode: bool = False,
    thinking: str = "none",
) -> dict:
    gen_cfg: dict = {
        "temperature": temperature,
        "maxOutputTokens": max_output_tokens,
    }
    key = (model_name or "").strip().lower()
    if json_mode and key not in _UNSUPPORTED_JSON_MODE_MODELS:
        gen_cfg["responseMimeType"] = "application/json"
    thinking_cfg = gemini_thinking_config(model_name, thinking)
    if thinking_cfg is not None and key not in _UNSUPPORTED_THINKING_MODELS:
        gen_cfg["thinkingConfig"] = thinking_cfg
    return gen_cfg


async def _post_gemini_payload_with_compat(
    url: str,
    base_payload: dict,
    model_name: str,
    *,
    headers: dict | None,
    custom_client: httpx.AsyncClient | None,
    timeout: float,
    max_output_tokens: int,
    temperature: float = 0.3,
    json_mode: bool = False,
):
    """统一发送 Gemini 请求（文本/博客/语音/识图/群聊共用）：自动附加低思考预算与原生 JSON 模式，并在 400 时平滑降级记忆。"""
    key = (model_name or "").strip().lower()
    gen_cfg = _build_gemini_generation_config(
        model_name,
        max_output_tokens=max_output_tokens,
        temperature=temperature,
        json_mode=json_mode,
    )
    payload = dict(base_payload)
    payload["generationConfig"] = gen_cfg
    resp = await _get_post_json()(
        url,
        payload,
        headers=headers if headers else None,
        custom_client=custom_client,
        timeout=timeout,
    )
    if resp.status_code == 400 and ("thinkingConfig" in gen_cfg or "responseMimeType" in gen_cfg):
        err_text = (getattr(resp, "text", "") or "").lower()
        stripped = False
        if "thinkingConfig" in gen_cfg and (
            "thinking" in err_text or "unknown name" in err_text or "invalid" in err_text
        ):
            _UNSUPPORTED_THINKING_MODELS.add(key)
            gen_cfg.pop("thinkingConfig", None)
            stripped = True
        if "responseMimeType" in gen_cfg and (
            "responsemimetype" in err_text or "mime" in err_text or "json" in err_text
        ):
            _UNSUPPORTED_JSON_MODE_MODELS.add(key)
            gen_cfg.pop("responseMimeType", None)
            stripped = True
        if stripped:
            log_all(
                f"🔧 模型 {model_name} 不支持高级 generationConfig 参数，已自动兼容降级重试",
                is_debug=True,
            )
            payload["generationConfig"] = gen_cfg
            resp = await _get_post_json()(
                url,
                payload,
                headers=headers if headers else None,
                custom_client=custom_client,
                timeout=timeout,
            )
    return resp


async def _post_gemini_with_compat(
    url: str,
    prompt: str,
    model_name: str,
    *,
    headers: dict | None,
    custom_client: httpx.AsyncClient | None,
    timeout: float,
    max_output_tokens: int,
    temperature: float = 0.3,
    json_mode: bool = False,
):
    return await _post_gemini_payload_with_compat(
        url,
        {"contents": [{"parts": [{"text": prompt}]}]},
        model_name,
        headers=headers,
        custom_client=custom_client,
        timeout=timeout,
        max_output_tokens=max_output_tokens,
        temperature=temperature,
        json_mode=json_mode,
    )


async def _call_model_json(
    model: dict,
    prompt: str,
    custom_client: httpx.AsyncClient = None,
    *,
    request_id: str = "",
    batch_index: int = 0,
    attempt: int = 1,
) -> dict[str, str]:
    """按 provider 规范请求结构化 JSON 字典/列表翻译。"""
    provider = model.get("provider", "gemini")
    if provider == "zhipu":
        url = model.get("url") or "https://open.bigmodel.cn/api/paas/v4/chat/completions"
        headers = {"Authorization": f"Bearer {cfg.ZHIPU_API_KEY}"}
        payload = {
            "model": model["name"],
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 4096,
        }
        resp = await _get_post_json()(
            url,
            payload,
            headers=headers,
            custom_client=custom_client,
            timeout=_model_timeout(),
        )
        if resp.status_code == 200:
            data = resp.json()
            choices = data.get("choices") or []
            if choices:
                raw_text = choices[0].get("message", {}).get("content") or ""
                parsed = _parse_json_response(raw_text)
                if parsed:
                    clear_model_cooldown(model.get("name", ""))
                return parsed
        elif resp.status_code in (429, 500, 502, 503, 504):
            mark_model_cooldown(model.get("name", ""), 60.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        else:
            raise httpx.HTTPStatusError(
                f"HTTP {resp.status_code}", request=resp.request, response=resp
            )
    else:
        url = model["url"]
        tier = model.get("api_key_tier", "default")
        cooldown_key = model.get("cooldown_key") or model.get("name", "")
        api_key = getattr(cfg, "GEMINI_PRIMARY_API_KEY", "") if tier == "primary" else getattr(cfg, "GEMINI_API_KEY", "")
        headers = {}
        if "key=" not in url and api_key:
            headers["x-goog-api-key"] = api_key
        resp = await _post_gemini_with_compat(
            url,
            prompt,
            model.get("name", ""),
            headers=headers if headers else None,
            custom_client=custom_client,
            timeout=_model_timeout(),
            max_output_tokens=8192,
            json_mode=True,
        )
        if resp.status_code == 200:
            raw_text = _extract_text_gemini(resp.json(), model["name"])
            if raw_text:
                parsed = _parse_json_response(raw_text)
                if parsed:
                    clear_model_cooldown(cooldown_key)
                    if tier == "primary":
                        clear_primary_key_cooldown()
                return parsed
        elif tier == "primary" and _is_primary_key_invalid_response(resp.status_code, getattr(resp, "text", "")):
            mark_primary_key_cooldown(600.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        elif resp.status_code in (429, 500, 502, 503, 504):
            mark_model_cooldown(cooldown_key, 60.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        else:
            raise httpx.HTTPStatusError(
                f"HTTP {resp.status_code}", request=resp.request, response=resp
            )
    return {}


async def _call_model_audio_json(
    model: dict,
    audio_bytes: bytes,
    mime_type: str,
    prompt: str,
    custom_client: httpx.AsyncClient = None,
) -> tuple[str, str]:
    """调用单个 Gemini 原生多模态模型对音频执行识别与翻译。"""
    url = model["url"]
    tier = model.get("api_key_tier", "default")
    cooldown_key = model.get("cooldown_key") or model.get("name", "")
    api_key = getattr(cfg, "GEMINI_PRIMARY_API_KEY", "") if tier == "primary" else getattr(cfg, "GEMINI_API_KEY", "")
    headers: dict[str, str] = {}
    if "key=" not in url and api_key:
        headers["x-goog-api-key"] = api_key

    voice_timeout = _safe_float_config("TRANSLATE_VOICE_TIMEOUT", 60.0, minimum=10.0)
    base_payload = {
        "contents": [
            {
                "parts": [
                    {
                        "inlineData": {
                            "mimeType": mime_type,
                            "data": base64.b64encode(audio_bytes).decode("ascii"),
                        }
                    },
                    {"text": prompt},
                ]
            }
        ],
    }
    resp = await _post_gemini_payload_with_compat(
        url,
        base_payload,
        model.get("name", ""),
        headers=headers if headers else None,
        custom_client=custom_client,
        timeout=voice_timeout,
        max_output_tokens=4096,
        temperature=0.2,
        json_mode=True,
    )
    if resp.status_code == 200:
        res_txt = _extract_text_gemini(resp.json(), model["name"])
        if res_txt:
            transcript, translation = _parse_voice_json_response(res_txt)
            if transcript or translation:
                clear_model_cooldown(cooldown_key)
                if tier == "primary":
                    clear_primary_key_cooldown()
                return transcript, translation
        return "", ""
    if tier == "primary" and _is_primary_key_invalid_response(resp.status_code, getattr(resp, "text", "")):
        mark_primary_key_cooldown(600.0, reason=f"语音识别 HTTP {resp.status_code}")
        raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
    if resp.status_code in (429, 500, 502, 503, 504):
        mark_model_cooldown(cooldown_key, 60.0, reason=f"HTTP {resp.status_code}")
        raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
    log_all(f"⚠️ Gemini 语音模型 {model['name']} 返回 HTTP {resp.status_code}", is_debug=True)
    return "", ""
