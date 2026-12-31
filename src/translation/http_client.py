"""src/translation/http_client.py — 翻译与多协议共用异步 HTTP 客户端与测试桩代理层。"""

from __future__ import annotations

import asyncio
import sys
from typing import Any
import weakref

import httpx

from src.config.store import get_config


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


_LOOP_CLIENTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, tuple[str | None, httpx.AsyncClient]] = (
    weakref.WeakKeyDictionary()
)


def create_client(timeout: float | None = None) -> Any:
    """创建与主循环一致的翻译 HTTP 客户端。"""
    cfg_snap = get_config()
    req_timeout = timeout if timeout is not None else max(1.0, float(cfg_snap.translation.translate_timeout))
    proxy_url = cfg_snap.runtime.proxy or None
    httpx_mod = _get_httpx()
    return httpx_mod.AsyncClient(
        timeout=req_timeout,
        proxy=proxy_url,
        follow_redirects=True,
        limits=httpx_mod.Limits(max_connections=12, max_keepalive_connections=8, keepalive_expiry=60.0),
    )


async def _post_request(
    url: str,
    *,
    json_payload: dict | None = None,
    files: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    default_headers: dict[str, str] | None = None,
    custom_client: Any = None,
    timeout: float | None = None,
) -> Any:
    """共享底层 POST 发送器：复用保活连接池，支持 JSON 与 multipart/form-data。"""
    cfg_snap = get_config()
    req_headers: dict[str, str] = dict(default_headers or {})
    if headers:
        req_headers.update(headers)
    req_timeout = timeout if timeout is not None else max(1.0, float(cfg_snap.translation.translate_timeout))

    kwargs: dict[str, Any] = {"headers": req_headers}
    if files is not None:
        kwargs["files"] = files
    elif json_payload is not None:
        kwargs["json"] = json_payload

    if custom_client is not None and not custom_client.is_closed:
        return await custom_client.post(url, timeout=req_timeout, **kwargs)

    try:
        curr_loop = asyncio.get_running_loop()
    except RuntimeError:
        curr_loop = None

    shared_client = _get_http_client()
    if shared_client is not None and not shared_client.is_closed and curr_loop is not None and curr_loop.is_running():
        transport = getattr(shared_client, "_transport", None)
        t_loop = getattr(transport, "_loop", None)
        if t_loop is None or t_loop is curr_loop:
            try:
                return await shared_client.post(url, timeout=req_timeout, **kwargs)
            except RuntimeError as ex:
                if "Event loop" not in str(ex):
                    raise

    proxy_url = cfg_snap.runtime.proxy or None
    httpx_mod = _get_httpx()
    if curr_loop is not None and curr_loop.is_running() and httpx_mod is httpx:
        cached = _LOOP_CLIENTS.get(curr_loop)
        if cached is not None:
            cached_proxy, cached_client = cached
            if cached_proxy == proxy_url and not cached_client.is_closed:
                return await cached_client.post(url, timeout=req_timeout, **kwargs)
            if not cached_client.is_closed:
                try:
                    await cached_client.aclose()
                except Exception:  # nosec B110
                    pass
        warm_client = create_client(timeout=req_timeout)
        _LOOP_CLIENTS[curr_loop] = (proxy_url, warm_client)
        return await warm_client.post(url, timeout=req_timeout, **kwargs)

    async with httpx_mod.AsyncClient(timeout=req_timeout, proxy=proxy_url) as client:
        return await client.post(url, **kwargs)


async def close_loop_clients(loop: asyncio.AbstractEventLoop | None = None) -> None:
    """Close and evict the cached translation AsyncClient for ``loop``."""
    target_loop = loop
    if target_loop is None:
        try:
            target_loop = asyncio.get_running_loop()
        except RuntimeError:
            return
    cached = _LOOP_CLIENTS.pop(target_loop, None)
    if cached is None:
        return
    _, client = cached
    if client is not None and not client.is_closed:
        try:
            await client.aclose()
        except Exception:  # nosec B110
            pass


async def _post_json(
    url: str,
    payload: dict,
    headers: dict | None = None,
    custom_client: Any = None,
    timeout: float | None = None,
) -> Any:
    """发送 AI 请求。优先复用当前事件循环内可用的共享保活连接池，避免重复 TCP/TLS 握手。"""
    return await _post_request(
        url,
        json_payload=payload,
        headers=headers,
        default_headers={"Content-Type": "application/json"},
        custom_client=custom_client,
        timeout=timeout,
    )
