"""src/webui_modules/asgi_deps.py — FastAPI 原生路由共用鉴权、请求体解析与响应封装。"""

from __future__ import annotations

import json
from typing import Any

from fastapi import Request
from fastapi.responses import Response

from src.webui_modules import auth_handlers

SERVER_HEADER_VALUE = "SakamichiWebUI/1.0"
DEFAULT_MAX_BODY_BYTES = 5 * 1024 * 1024


def make_request_adapter(request: Request, *, body: bytes = b""):
    """为复用既有 guard / audit / handler 工具构造薄适配器。"""
    from src.webui_modules.asgi_app import (
        ASGIHandlerAdapter,
        _client_address_from_request,
        _raw_path_with_query,
    )

    return ASGIHandlerAdapter(
        method=request.method,
        raw_path=_raw_path_with_query(request),
        headers=request.headers.raw,
        client_address=_client_address_from_request(request),
        body=body,
    )


def require_guard(
    request: Request,
    *,
    need_admin: bool = True,
    is_page: bool = False,
    capability: str | None = None,
) -> tuple[Any, Response | None]:
    """执行与旧版 100% 等价的守卫检查；返回 ``(adapter, rejected_response)``。"""
    adapter = make_request_adapter(request)
    if auth_handlers.guard(adapter, need_admin=need_admin, is_page=is_page, capability=capability):
        return adapter, None
    return adapter, adapter.to_starlette_response()


def guard_or_reject(
    request: Request,
    *,
    need_admin: bool = True,
    is_page: bool = False,
    capability: str | None = None,
) -> Response | None:
    """守卫通过返回 ``None``，否则返回拒绝响应。"""
    _, rejected = require_guard(
        request,
        need_admin=need_admin,
        is_page=is_page,
        capability=capability,
    )
    return rejected


def json_response(
    payload: dict,
    status_code: int = 200,
    *,
    extra_headers: dict[str, str] | None = None,
) -> Response:
    """构造保留规范大小写响应头与统一 ``Server`` 标识的 JSON 响应。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    raw_headers: list[tuple[bytes, bytes]] = [
        (b"Content-Type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(body)).encode("latin-1")),
        (b"Cache-Control", b"no-store"),
        (b"Server", SERVER_HEADER_VALUE.encode("latin-1")),
    ]
    if extra_headers:
        for key, value in extra_headers.items():
            kl = key.lower()
            hdr_key = kl if kl in ("content-length", "content-encoding", "vary") else key
            raw_headers.append((hdr_key.encode("latin-1"), str(value).encode("latin-1")))
    resp = Response(content=body, status_code=status_code)
    resp.raw_headers = raw_headers
    return resp


def head_json_response(payload: dict, status_code: int = 200) -> Response:
    """构造与 GET JSON 响应一致的 HEAD 空体响应。"""
    body_len = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    raw_headers: list[tuple[bytes, bytes]] = [
        (b"Content-Type", b"application/json; charset=utf-8"),
        (b"content-length", str(body_len).encode("latin-1")),
        (b"Cache-Control", b"no-store"),
        (b"Server", SERVER_HEADER_VALUE.encode("latin-1")),
    ]
    resp = Response(content=b"", status_code=status_code)
    resp.raw_headers = raw_headers
    return resp


async def read_json_body(
    request: Request,
    *,
    max_bytes: int = DEFAULT_MAX_BODY_BYTES,
    allow_empty: bool = True,
) -> tuple[dict | None, Response | None]:
    """带硬上限读取并解析 JSON/JSON5 请求体，失败时返回统一 400/413 错误信封。"""
    from src.webui_modules.asgi_app import _read_bounded_body

    raw, err_resp = await _read_bounded_body(request, max_bytes)
    if err_resp is not None:
        return None, err_resp
    if not raw or not raw.strip():
        if allow_empty:
            return {}, None
        return None, json_response({"ok": False, "errors": ["请求体不能为空"]}, 400)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, json_response({"ok": False, "errors": ["请求体必须是 UTF-8 编码"]}, 400)
    try:
        parsed = json.loads(text)
    except ValueError:
        try:
            import json5
            parsed = json5.loads(text)
        except Exception as exc:
            return None, json_response({"ok": False, "errors": [f"JSON 格式错误: {exc}"]}, 400)
    if not isinstance(parsed, dict):
        return None, json_response({"ok": False, "errors": ["请求体必须是 JSON 对象"]}, 400)
    return parsed, None


__all__ = [
    "DEFAULT_MAX_BODY_BYTES",
    "SERVER_HEADER_VALUE",
    "guard_or_reject",
    "head_json_response",
    "json_response",
    "make_request_adapter",
    "read_json_body",
    "require_guard",
]
