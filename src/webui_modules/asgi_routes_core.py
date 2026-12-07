"""src/webui_modules/asgi_routes_core.py — 阶段 2A 首批原生 FastAPI 路由与 SSE 实时日志流。

包含：
  - 统一鉴权守卫（复用 ``auth_handlers.guard`` 完整语义）；
  - 原生健康探针（``/api/health``、``/api/health/status``、``/api/health/live``）；
  - 原生路由诊断（``/api/route-diagnostics``，含 405 ``Allow: GET`` 契约）；
  - 原生日志查询（``/api/logs``，支持 ``source=live|issues|system|error|audit|response`` 及 ``level`` / ``q`` 筛选）；
  - 原生 SSE 实时日志推流（``GET /api/logs/stream``，背压有界、断连自动退订）。
"""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse

from src import webui
from src.logger import (
    get_recent,
    get_recent_issues,
    redact_for_export,
    subscribe_logs,
    unsubscribe_logs,
)
from src.route_diagnostics import diagnose_monitored_members
from src.webui_modules import auth_handlers
from src.webui_modules.health_handlers import handle_health_probe
from src.webui_modules.system_handlers import build_logs_payload

_SERVER_HEADER_VALUE = "SakamichiWebUI/1.0"
_SSE_HEARTBEAT_SECONDS = 15.0

router = APIRouter()


def _make_request_adapter(request: Request):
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
        body=b"",
    )


def _guard_or_reject(
    request: Request,
    *,
    need_admin: bool = True,
    is_page: bool = False,
    capability: str | None = None,
) -> Response | None:
    """执行与旧版 100% 等价的路由守卫；通过返回 None，否则返回已构造的拒绝响应。"""
    adapter = _make_request_adapter(request)
    if auth_handlers.guard(adapter, need_admin=need_admin, is_page=is_page, capability=capability):
        return None
    return adapter.to_starlette_response()


def _json_response(payload: dict, status_code: int = 200, *, extra_headers: dict[str, str] | None = None) -> Response:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    raw_headers: list[tuple[bytes, bytes]] = [
        (b"Content-Type", b"application/json; charset=utf-8"),
        (b"Content-Length", str(len(body)).encode("latin-1")),
        (b"Cache-Control", b"no-store"),
        (b"Server", _SERVER_HEADER_VALUE.encode("latin-1")),
    ]
    if extra_headers:
        for k, v in extra_headers.items():
            raw_headers.append((k.encode("latin-1"), str(v).encode("latin-1")))
    resp = Response(content=body, status_code=status_code)
    resp.raw_headers = raw_headers
    return resp


# ── 1. 健康与就绪探针（普通 def，自动入线程池不阻塞主循环）──────────────────
def _serve_health(request: Request) -> Response:
    adapter = _make_request_adapter(request)
    handle_health_probe(
        adapter,
        request.url.path,
        on_poll_cb=webui._on_poll_cb,
        runtime_metadata=webui._RUNTIME_METADATA,
    )
    return adapter.to_starlette_response()


@router.get("/api/health", operation_id="get_health")
def route_health(request: Request) -> Response:
    return _serve_health(request)


@router.get("/api/health/status", operation_id="get_health_status")
def route_health_status(request: Request) -> Response:
    return _serve_health(request)


@router.get("/api/health/live", operation_id="get_health_live")
def route_health_live(request: Request) -> Response:
    return _serve_health(request)


@router.head("/api/health", include_in_schema=False)
@router.head("/api/health/status", include_in_schema=False)
@router.head("/api/health/live", include_in_schema=False)
def route_health_head(request: Request) -> Response:
    return _serve_health(request)


# ── 2. 路由诊断（GET 只读 + 显式 405 Allow: GET）────────────────────────────
def _serve_route_diagnostics(request: Request) -> Response:
    rejected = _guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    if request.method.upper() == "HEAD":
        return Response(
            content=b"",
            status_code=200,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Cache-Control": "no-store",
                "Server": _SERVER_HEADER_VALUE,
            },
        )
    return _json_response({"ok": True, "diagnostics": diagnose_monitored_members()}, 200)


@router.get("/api/route-diagnostics", operation_id="get_route_diagnostics")
def route_diagnostics_get(request: Request) -> Response:
    return _serve_route_diagnostics(request)


@router.head("/api/route-diagnostics", include_in_schema=False)
def route_diagnostics_head(request: Request) -> Response:
    return _serve_route_diagnostics(request)


@router.api_route(
    "/api/route-diagnostics",
    methods=["POST", "PUT", "DELETE", "PATCH"],
    include_in_schema=False,
)
def route_diagnostics_method_not_allowed(request: Request) -> Response:
    rejected = _guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    return _json_response(
        {"ok": False, "errors": ["请使用 GET 请求"]},
        405,
        extra_headers={"Allow": "GET"},
    )


# ── 3. 日志查询（内存环 / 异常环 / 滚动文件 + 级别与关键词过滤）────────────────
def _serve_logs(
    request: Request,
    *,
    source: str,
    after: int,
    tail: int,
    level: str,
    q: str,
    redact_pii: str,
    export: str,
) -> Response:
    rejected = _guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    should_redact = redact_pii in ("1", "true", "True") or export in ("1", "true", "True")
    payload, status = build_logs_payload(
        source=source,
        after=after,
        tail=tail,
        level=level,
        keyword=q,
        redact_pii=should_redact,
    )
    if request.method.upper() == "HEAD":
        body_len = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        return Response(
            content=b"",
            status_code=status,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Content-Length": str(body_len),
                "Cache-Control": "no-store",
                "Server": _SERVER_HEADER_VALUE,
            },
        )
    return _json_response(payload, status)


@router.get("/api/logs", operation_id="get_logs")
def route_logs_get(
    request: Request,
    source: str = "live",
    after: int = 0,
    tail: int = 200,
    level: str = "",
    q: str = "",
    redact_pii: str = "0",
    export: str = "0",
) -> Response:
    return _serve_logs(
        request,
        source=source,
        after=after,
        tail=tail,
        level=level,
        q=q,
        redact_pii=redact_pii,
        export=export,
    )


@router.head("/api/logs", include_in_schema=False)
def route_logs_head(
    request: Request,
    source: str = "live",
    after: int = 0,
    tail: int = 200,
    level: str = "",
    q: str = "",
    redact_pii: str = "0",
    export: str = "0",
) -> Response:
    return _serve_logs(
        request,
        source=source,
        after=after,
        tail=tail,
        level=level,
        q=q,
        redact_pii=redact_pii,
        export=export,
    )


# ── 4. SSE 实时日志流（原生 async FastAPI 特性）──────────────────────────────
def _matches_sse_filter(entry: dict, *, norm_level: str, kw: str, issues_only: bool) -> bool:
    entry_level = str(entry.get("level", "")).upper()
    if issues_only and entry_level not in ("WARN", "ERROR"):
        return False
    if norm_level and norm_level != "ALL" and entry_level != norm_level:
        return False
    if kw and kw not in str(entry.get("text", "")).lower():
        return False
    return True


def _format_sse_event(entry: dict, *, redact_pii: bool) -> str:
    payload = {**entry, "text": redact_for_export(str(entry.get("text", "")))} if redact_pii else entry
    seq = payload.get("seq", "")
    data = json.dumps(payload, ensure_ascii=False)
    return f"event: log\nid: {seq}\ndata: {data}\n\n"


@router.get("/api/logs/stream")
async def route_logs_sse_stream(
    request: Request,
    source: str = "live",
    after: int = 0,
    level: str = "",
    q: str = "",
    redact_pii: str = "0",
) -> Response:
    rejected = _guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected

    norm_level = level.strip().upper()
    if norm_level == "WARNING":
        norm_level = "WARN"
    kw = q.strip().lower()
    should_redact = redact_pii in ("1", "true", "True")
    issues_only = source == "issues"

    # 先订阅再补历史积压，确保订阅切换窗口内零丢日志；再用 last_seq 去重。
    sub = subscribe_logs(asyncio.get_running_loop())
    _, queue = sub

    async def _event_generator():
        last_seq = max(0, int(after))
        try:
            if after > 0:
                backlog, _ = get_recent_issues(after) if issues_only else get_recent(after)
                for entry in backlog:
                    seq = int(entry.get("seq", 0))
                    if seq <= last_seq:
                        continue
                    last_seq = seq
                    if _matches_sse_filter(entry, norm_level=norm_level, kw=kw, issues_only=issues_only):
                        yield _format_sse_event(entry, redact_pii=should_redact)

            while True:
                if await request.is_disconnected():
                    break
                try:
                    entry = await asyncio.wait_for(queue.get(), timeout=_SSE_HEARTBEAT_SECONDS)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                seq = int(entry.get("seq", 0))
                if seq <= last_seq:
                    continue
                last_seq = seq
                if _matches_sse_filter(entry, norm_level=norm_level, kw=kw, issues_only=issues_only):
                    yield _format_sse_event(entry, redact_pii=should_redact)
        except asyncio.CancelledError:
            raise
        finally:
            unsubscribe_logs(sub)

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-store",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "Server": _SERVER_HEADER_VALUE,
        },
    )


__all__ = ["router"]
