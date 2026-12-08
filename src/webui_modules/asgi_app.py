"""src/webui_modules/asgi_app.py — FastAPI + Uvicorn 嵌入式底座与安全/压缩中间件。

职责：
  1. 解析 ``WEBUI_SERVER=fastapi|legacy`` 开关（默认 ``fastapi``，非法值安全回退 ``fastapi``）；
  2. 提供全局安全中间件（Host 防 DNS Rebinding、Origin 防 CSRF、保留真实 TCP peer IP、注入 ``X-Request-Id``）；
  3. 提供条件 GZip 压缩中间件（大 JSON/文本自动压缩，严格跳过 SSE 与媒体/Range 流）；
  4. 统一异常与错误信封（422→400 ``{"ok": False, "errors": [...]}``、404 HTML/JSON 分流、405 Allow 头）；
  5. 提供不抢占信号的嵌入式 ``uvicorn.Server``（支持 ``src/app.py`` 异步嵌入与 ``start_webui`` 同步兼容壳）。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
import contextlib
from dataclasses import dataclass
import io
import os
from pathlib import Path
import socket
import threading
import time
from typing import Any
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
import uvicorn

from src import webui
from src.webui_modules import auth_handlers
from src.webui_modules.static_handler import NOT_FOUND_HTML_PATH

DEFAULT_MAX_BODY_BYTES = 5 * 1024 * 1024
THEME_UPLOAD_MAX_BODY_BYTES = 15 * 1024 * 1024
_STREAM_CHUNK_BYTES = 65536
_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_FALLBACK_METHODS = ["GET", "HEAD", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"]
_SERVER_HEADER_VALUE = "SakamichiWebUI/1.0"
_SLOW_REQUEST_THRESHOLD_MS = 3000.0
_SLOW_REQUEST_SKIP_PREFIXES = (
    "/api/logs/stream",
    "/api/archive/media/",
    "/api/archive/blogs/card_file",
    "/api/system/storage",
    "/api/storage",
    "/api/poll",
    "/api/test_push",
    "/api/members",
    "/api/archive/backfill",
    "/api/archive/letters_sync",
    "/api/archive/blogs/sync",
    "/api/credentials/smart_parse",
    "/api/accounts/smart_parse",
    "/api/proxy/test",
)
_GZIP_SKIP_PREFIXES = (
    "/api/logs/stream",
    "/api/archive/media/",
    "/api/archive/blogs/card_file",
    "/api/archive/avatar/",
    "/api/social/media/",
)


def resolve_webui_server_mode() -> str:
    """读取 ``WEBUI_SERVER`` 引擎开关；默认与非法值均安全使用 ``fastapi``，支持显式 ``legacy`` 应急回退。"""
    raw = os.getenv("WEBUI_SERVER", "fastapi").strip().lower()
    if raw in ("legacy", "fastapi"):
        return raw
    if raw:
        from src.logger import log_all
        log_all(
            f"⚠️ 无效的 WEBUI_SERVER={raw!r}，已安全回退为 fastapi",
            is_warning=True,
        )
    return "fastapi"


_GZIP_MUTATED_HEADERS = frozenset({"content-length", "content-encoding", "vary"})


def _asgi_header_key(key: str) -> bytes:
    """对 GZipMiddleware 会删除/改写的传输头强制全小写，其余保留规范大小写兼容旧测试。"""
    kl = key.lower()
    return (kl if kl in _GZIP_MUTATED_HEADERS else key).encode("latin-1")
def _max_body_bytes_for_path(path: str) -> int:
    clean = path.split("?", 1)[0]
    if clean == "/api/themes/upload":
        return THEME_UPLOAD_MAX_BODY_BYTES
    return DEFAULT_MAX_BODY_BYTES


class _CaseInsensitiveHeaders:
    """兼容 ``http.client.HTTPMessage`` / ``BaseHTTPRequestHandler.headers`` 的大小写无关请求头容器。"""

    def __init__(
        self,
        raw_headers: Mapping[str, str] | Sequence[tuple[str, str]] | Sequence[tuple[bytes, bytes]],
        *,
        body_len: int = 0,
    ) -> None:
        self._entries: list[tuple[str, str]] = []
        self._by_lower: dict[str, list[str]] = {}
        if isinstance(raw_headers, Mapping):
            items = list(raw_headers.items())
        else:
            items = list(raw_headers)
        for k, v in items:
            key = k.decode("latin-1") if isinstance(k, bytes) else str(k)
            val = v.decode("latin-1") if isinstance(v, bytes) else str(v)
            self._entries.append((key, val))
            self._by_lower.setdefault(key.lower(), []).append(val)
        if "content-length" not in self._by_lower and body_len > 0:
            self._entries.append(("Content-Length", str(body_len)))
            self._by_lower["content-length"] = [str(body_len)]

    def get(self, key: str, default: str | None = None) -> str | None:
        values = self._by_lower.get(key.lower())
        if not values:
            return default
        if key.lower() == "cookie" and len(values) > 1:
            return "; ".join(values)
        return ", ".join(values) if len(values) > 1 else values[0]

    def get_all(self, key: str, default: list[str] | None = None) -> list[str] | None:
        values = self._by_lower.get(key.lower())
        return list(values) if values is not None else default

    def __getitem__(self, key: str) -> str:
        val = self.get(key)
        if val is None:
            raise KeyError(key)
        return val

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key.lower() in self._by_lower

    def items(self) -> list[tuple[str, str]]:
        return list(self._entries)


@dataclass(frozen=True)
class _FileStreamSpec:
    """描述一个待由 Starlette StreamingResponse 原生分片输出的文件响应。"""

    path: Path
    status: int
    headers: list[tuple[str, str]]
    start: int = 0
    length: int | None = None


class ASGIHandlerAdapter(webui._Handler):
    """将 ASGI Request 适配为旧 ``_Handler`` 接口的薄兼容桥（不绑定真实 socket）。"""

    _supports_file_stream: bool = True

    def __init__(
        self,
        *,
        method: str,
        raw_path: str,
        headers: Mapping[str, str] | Sequence[tuple[str, str]] | Sequence[tuple[bytes, bytes]],
        client_address: tuple[str, int] = ("", 0),
        body: bytes = b"",
    ) -> None:
        # 刻意不调用 BaseHTTPRequestHandler.__init__()，避免触发 socket/rfile 初始化
        self.command = method.upper()
        self.path = raw_path
        self.request_version = "HTTP/1.1"
        self.headers: Any = _CaseInsensitiveHeaders(headers, body_len=len(body))
        self.client_address = client_address
        self.rfile = io.BytesIO(body)
        self._body_buf = io.BytesIO()
        self.wfile = self._body_buf
        self._status_code: int = 200
        self._response_headers: list[tuple[str, str]] = []
        self._headers_sent: bool = False
        self._pending_headers: list[tuple[str, str]] = []
        self._pending_set_cookies: list[str] = []
        self.file_stream: _FileStreamSpec | None = None

    def send_response(self, code: int, message: str | None = None) -> None:
        self._status_code = int(code)
        self._response_headers = []
        self._headers_sent = False

    def send_header(self, keyword: str, value: str) -> None:
        self._response_headers.append((str(keyword), str(value)))

    def end_headers(self) -> None:
        self._headers_sent = True

    def send_error(
        self,
        code: int,
        message: str | None = None,
        explain: str | None = None,
    ) -> None:
        text = str(message or f"HTTP {code}")
        payload = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def _send_file_stream(
        self,
        path: Path,
        *,
        status: int,
        headers: list[tuple[str, str]],
        start: int = 0,
        length: int | None = None,
    ) -> None:
        """拦截大文件分片流式响应，交由 Starlette StreamingResponse 原生发送，避免内存缓冲 OOM。"""
        self._status_code = int(status)
        self._response_headers = list(headers)
        self._headers_sent = True
        self.file_stream = _FileStreamSpec(
            path=path,
            status=int(status),
            headers=list(headers),
            start=max(0, int(start)),
            length=length,
        )

    def to_starlette_response(self) -> Response:
        """将已记录的状态码、响应头和响应体/文件流转换为 Starlette Response。"""
        if self.file_stream is not None:
            return _build_file_streaming_response(self.file_stream)

        body = b"" if self.command == "HEAD" else self._body_buf.getvalue()
        resp = Response(content=body, status_code=self._status_code)
        raw_headers: list[tuple[bytes, bytes]] = []
        has_server = False
        has_content_length = False
        for key, value in self._response_headers:
            kl = key.lower()
            if kl == "server":
                has_server = True
            elif kl == "content-length":
                has_content_length = True
            raw_headers.append((_asgi_header_key(key), str(value).encode("latin-1")))
        if not has_content_length and self._status_code not in (204, 304) and self.command != "HEAD":
            raw_headers.append((b"content-length", str(len(body)).encode("latin-1")))
        if not has_server:
            raw_headers.append((b"Server", _SERVER_HEADER_VALUE.encode("latin-1")))
        resp.raw_headers = raw_headers
        return resp


def _build_file_streaming_response(spec: _FileStreamSpec) -> StreamingResponse:
    """按 64KB 恒定内存块流式输出文件指定区间，客户端断开时自动关闭文件句柄。"""
    def _iter_chunks():
        with open(spec.path, "rb") as f:
            if spec.start > 0:
                f.seek(spec.start)
            remaining = spec.length
            while remaining is None or remaining > 0:
                size = _STREAM_CHUNK_BYTES if remaining is None else min(_STREAM_CHUNK_BYTES, remaining)
                chunk = f.read(size)
                if not chunk:
                    break
                yield chunk
                if remaining is not None:
                    remaining -= len(chunk)

    resp = StreamingResponse(_iter_chunks(), status_code=spec.status)
    raw_headers: list[tuple[bytes, bytes]] = []
    has_server = False
    for key, value in spec.headers:
        kl = key.lower()
        if kl == "server":
            has_server = True
        raw_headers.append((_asgi_header_key(key), str(value).encode("latin-1")))
    if not has_server:
        raw_headers.append((b"Server", _SERVER_HEADER_VALUE.encode("latin-1")))
    resp.raw_headers = raw_headers
    return resp


def _raw_path_with_query(request: Request) -> str:
    raw_path_bytes = request.scope.get("raw_path")
    if isinstance(raw_path_bytes, (bytes, bytearray)) and raw_path_bytes:
        path_part = raw_path_bytes.decode("latin-1").split("?", 1)[0]
    else:
        path_part = request.url.path
    qs_bytes = request.scope.get("query_string") or b""
    if qs_bytes:
        return f"{path_part}?{qs_bytes.decode('latin-1')}"
    return path_part


def _client_address_from_request(request: Request) -> tuple[str, int]:
    client = request.client
    if client is None:
        return ("", 0)
    return (str(client.host or ""), int(client.port or 0))


async def _read_bounded_body(request: Request, max_bytes: int) -> tuple[bytes | None, Response | None]:
    """带硬上限读取请求体，拒绝超大 Content-Length 或 chunked 内存膨胀攻击。"""
    raw_cl = request.headers.get("content-length")
    if raw_cl is not None:
        try:
            length = int(raw_cl)
        except (TypeError, ValueError):
            return None, JSONResponse(
                {"ok": False, "errors": ["Content-Length 必须是非负整数"]},
                status_code=400,
                headers={"Server": _SERVER_HEADER_VALUE},
            )
        if length < 0:
            return None, JSONResponse(
                {"ok": False, "errors": ["Content-Length 必须是非负整数"]},
                status_code=400,
                headers={"Server": _SERVER_HEADER_VALUE},
            )
        if length > max_bytes:
            return None, JSONResponse(
                {"ok": False, "errors": [f"请求体过大（上限 {max_bytes // (1024 * 1024)}MB）"]},
                status_code=413,
                headers={"Server": _SERVER_HEADER_VALUE},
            )

    buf = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        buf.extend(chunk)
        if len(buf) > max_bytes:
            return None, JSONResponse(
                {"ok": False, "errors": [f"请求体过大（上限 {max_bytes // (1024 * 1024)}MB）"]},
                status_code=413,
                headers={"Server": _SERVER_HEADER_VALUE},
            )
    return bytes(buf), None


def _dispatch_legacy_sync(adapter: ASGIHandlerAdapter) -> Response:
    method = adapter.command
    if method == "GET":
        adapter.do_GET()
    elif method == "HEAD":
        adapter.do_HEAD()
    elif method == "POST":
        adapter.do_POST()
    elif method == "PUT":
        adapter.do_PUT()
    elif method == "DELETE":
        adapter.do_DELETE()
    else:
        adapter._send_json({"ok": False, "errors": [f"不支持的 HTTP 方法: {method}"]}, 405)
    return adapter.to_starlette_response()


def _render_404_response(request: Request, message: str = "未知路径") -> Response:
    accept = request.headers.get("accept", "")
    path = request.url.path
    if not path.startswith("/api/") and ("text/html" in accept or "*/*" in accept or not accept):
        if NOT_FOUND_HTML_PATH.is_file():
            return Response(
                content=NOT_FOUND_HTML_PATH.read_bytes(),
                status_code=404,
                media_type="text/html; charset=utf-8",
                headers={"Server": _SERVER_HEADER_VALUE},
            )
    return JSONResponse(
        {"ok": False, "errors": [message]},
        status_code=404,
        headers={"Server": _SERVER_HEADER_VALUE},
    )


class _SecurityAndLimitsMiddleware:
    """纯 ASGI 全局安全与请求体上限中间件（避免 BaseHTTPMiddleware 的任务组与流式开销）。"""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        raw_path_bytes = scope.get("raw_path")
        if isinstance(raw_path_bytes, (bytes, bytearray)) and raw_path_bytes:
            path_part = raw_path_bytes.decode("latin-1").split("?", 1)[0]
        else:
            path_part = str(scope.get("path", "/"))
        qs_bytes = scope.get("query_string") or b""
        full_path = f"{path_part}?{qs_bytes.decode('latin-1')}" if qs_bytes else path_part
        client = scope.get("client")
        client_addr = (str(client[0] or ""), int(client[1] or 0)) if client else ("", 0)
        raw_headers: list[tuple[bytes, bytes]] = list(scope.get("headers") or ())

        probe = ASGIHandlerAdapter(
            method=method,
            raw_path=full_path,
            headers=raw_headers,
            client_address=client_addr,
            body=b"",
        )
        if not auth_handlers.check_host(probe, webui._enforce_host_check):
            resp = probe.to_starlette_response()
            await resp(scope, receive, send)
            return
        if method in _MUTATING_METHODS:
            if not auth_handlers.check_origin(probe):
                resp = probe.to_starlette_response()
                await resp(scope, receive, send)
                return
            max_bytes = _max_body_bytes_for_path(path_part)
            raw_cl = probe.headers.get("content-length")
            if raw_cl is not None:
                try:
                    cl_val = int(raw_cl)
                except (TypeError, ValueError):
                    resp = JSONResponse(
                        {"ok": False, "errors": ["Content-Length 必须是非负整数"]},
                        status_code=400,
                        headers={"Server": _SERVER_HEADER_VALUE},
                    )
                    await resp(scope, receive, send)
                    return
                if cl_val < 0:
                    resp = JSONResponse(
                        {"ok": False, "errors": ["Content-Length 必须是非负整数"]},
                        status_code=400,
                        headers={"Server": _SERVER_HEADER_VALUE},
                    )
                    await resp(scope, receive, send)
                    return
                if cl_val > max_bytes:
                    resp = JSONResponse(
                        {"ok": False, "errors": [f"请求体过大（上限 {max_bytes // (1024 * 1024)}MB）"]},
                        status_code=413,
                        headers={"Server": _SERVER_HEADER_VALUE},
                    )
                    await resp(scope, receive, send)
                    return

        started_at = time.monotonic()
        req_id = uuid.uuid4().hex[:12]
        state = scope.setdefault("state", {})
        state["request_id"] = req_id
        state["unhandled_logged"] = False
        response_status = 0

        async def _send_with_standard_headers(message) -> None:
            nonlocal response_status
            if message.get("type") == "http.response.start":
                response_status = int(message.get("status", 0) or 0)
                headers: list[tuple[bytes, bytes]] = list(message.get("headers") or ())
                if not any(k.lower() == b"server" for k, _ in headers):
                    headers.append((b"Server", _SERVER_HEADER_VALUE.encode("latin-1")))
                if not any(k.lower() == b"x-request-id" for k, _ in headers):
                    headers.append((b"X-Request-Id", req_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, _send_with_standard_headers)

        elapsed_ms = round((time.monotonic() - started_at) * 1000.0, 1)
        is_expected_health_503 = response_status == 503 and path_part in (
            "/api/health",
            "/api/health/status",
            "/api/health/live",
        )
        if response_status >= 500 and not state.get("unhandled_logged") and not is_expected_health_503:
            from src.logger import log_all
            log_all(
                f"🚨 HTTP {response_status} | {method} {path_part} | elapsed_ms={elapsed_ms} | req={req_id}",
                is_error=True,
                module="webui",
            )
        elif (
            path_part.startswith("/api/")
            and elapsed_ms >= _SLOW_REQUEST_THRESHOLD_MS
            and not path_part.startswith(_SLOW_REQUEST_SKIP_PREFIXES)
        ):
            from src.logger import log_all
            log_all(
                f"⚠️ 慢请求 | {method} {path_part} | status={response_status} | elapsed_ms={elapsed_ms} | req={req_id}",
                is_warning=True,
                module="webui",
            )


class _ConditionalGZipMiddleware:
    """条件 GZip 压缩中间件：压缩大 JSON/文本响应，严格跳过 SSE 流、二进制媒体流与 Range 请求。"""

    def __init__(self, app, *, minimum_size: int = 1024) -> None:
        self.app = app
        self._gzip = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path") or "/")
        if path.startswith(_GZIP_SKIP_PREFIXES):
            await self.app(scope, receive, send)
            return

        raw_headers = scope.get("headers") or ()
        if any(k.lower() == b"range" for k, _ in raw_headers):
            await self.app(scope, receive, send)
            return

        await self._gzip(scope, receive, send)


def create_fastapi_app() -> FastAPI:
    """构建带全局安全中间件、条件 GZip、统一错误信封、原生路由与兼容兜底路由的 FastAPI 应用。"""
    app = FastAPI(
        title="Sakamichi WebUI",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    # Starlette 中间件后注册的在外层：外层先做安全检查/计时/X-Request-Id，内层按条件 GZip
    app.add_middleware(_ConditionalGZipMiddleware, minimum_size=1024)
    app.add_middleware(_SecurityAndLimitsMiddleware)

    from src.webui_modules.asgi_routes_core import router as core_router
    app.include_router(core_router)

    from src.webui_modules.asgi_routes_admin import router as admin_router
    app.include_router(admin_router)

    from src.webui_modules.asgi_routes_auth import router as auth_router
    app.include_router(auth_router)

    from src.webui_modules.asgi_routes_management import router as management_router
    app.include_router(management_router)

    from src.webui_modules.asgi_routes_archive import router as archive_router
    app.include_router(archive_router)

    from src.webui_modules.asgi_routes_static import router as static_router
    app.include_router(static_router)

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(_request: Request, exc: RequestValidationError):
        errors: list[str] = []
        for item in exc.errors():
            loc = ".".join(str(part) for part in item.get("loc", ()) if part != "body")
            msg = str(item.get("msg", "参数校验失败"))
            errors.append(f"{loc}: {msg}" if loc else msg)
        return JSONResponse(
            {"ok": False, "errors": errors or ["请求参数校验失败"]},
            status_code=400,
            headers={"Server": _SERVER_HEADER_VALUE},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception_handler(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            detail = exc.detail if isinstance(exc.detail, str) and exc.detail != "Not Found" else "未知路径"
            return _render_404_response(request, detail)
        headers = dict(exc.headers or {})
        headers.setdefault("Server", _SERVER_HEADER_VALUE)
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(
            {"ok": False, "errors": [detail]},
            status_code=exc.status_code,
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception):
        from src.logger import log_all
        req_id = str(request.scope.get("state", {}).get("request_id", "") or "-")
        request.scope.setdefault("state", {})["unhandled_logged"] = True
        log_all(
            f"🚨 请求未处理异常 | {request.method} {request.url.path} | req={req_id} | {type(exc).__name__}: {exc}",
            is_error=True,
            exc=exc,
            module="webui",
        )
        return JSONResponse(
            {"ok": False, "errors": ["服务器内部错误"]},
            status_code=500,
            headers={"Server": _SERVER_HEADER_VALUE},
        )

    @app.api_route("/{full_path:path}", methods=_FALLBACK_METHODS, include_in_schema=False)
    async def _legacy_fallback_bridge(request: Request, full_path: str = "") -> Response:  # noqa: ARG001
        max_bytes = _max_body_bytes_for_path(request.url.path)
        body = b""
        if request.method.upper() in _MUTATING_METHODS:
            read_body, err_resp = await _read_bounded_body(request, max_bytes)
            if err_resp is not None:
                return err_resp
            body = read_body or b""

        adapter = ASGIHandlerAdapter(
            method=request.method,
            raw_path=_raw_path_with_query(request),
            headers=request.headers.raw,
            client_address=_client_address_from_request(request),
            body=body,
        )
        return await run_in_threadpool(_dispatch_legacy_sync, adapter)

    return app


def _bind_listen_socket(host: str, port: int, *, backlog: int = 128) -> socket.socket:
    """预绑定监听套接字，确保端口冲突立即暴露并支持 ``port=0`` 随机端口。"""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        reuse_port = getattr(socket, "SO_REUSEPORT", None)
        if reuse_port is not None:
            with contextlib.suppress(OSError):
                sock.setsockopt(socket.SOL_SOCKET, reuse_port, 1)
        sock.bind((host, port))
        sock.listen(backlog)
        sock.setblocking(False)
        return sock
    except Exception:
        with contextlib.suppress(OSError):
            sock.close()
        raise


class _EmbeddedUvicornServer(uvicorn.Server):
    """嵌入式 Uvicorn 服务器：严禁接管进程信号，并在 startup 完成后即时通知就绪。"""

    def __init__(
        self,
        config: uvicorn.Config,
        *,
        on_started: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(config)
        self._on_started = on_started

    def install_signal_handlers(self) -> None:  # uvicorn < 0.30 兼容
        return None

    @contextlib.contextmanager
    def capture_signals(self):  # uvicorn >= 0.30
        yield

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if self.started and self._on_started is not None:
            self._on_started()


def _make_uvicorn_config(app: FastAPI, host: str, port: int) -> uvicorn.Config:
    return uvicorn.Config(
        app=app,
        host=host,
        port=port,
        loop="none",
        http="h11",
        ws="auto",
        lifespan="on",
        log_config=None,
        access_log=False,
        proxy_headers=False,
        server_header=False,
        timeout_graceful_shutdown=5,
        backlog=128,
    )


class FastAPIWebUIServer:
    """兼容旧 ``_ThreadingHTTPServer`` 接口的 FastAPI/Uvicorn 运行句柄。

    同时支持：
      - 异步嵌入模式（``src/app.py`` 主事件循环内作为 ``asyncio.Task`` 运行，``await handle.ashutdown()`` 收尾）；
      - 同步兼容壳模式（``python -m src.webui`` 与现有同步 HTTP 测试，通过 ``shutdown()`` / ``server_close()`` 收尾）。
    """

    mode = "fastapi"

    def __init__(
        self,
        *,
        app: FastAPI,
        server: _EmbeddedUvicornServer,
        sock: socket.socket,
        server_address: tuple[str, int],
        task: asyncio.Task[None] | None = None,
        thread: threading.Thread | None = None,
        thread_loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self.app = app
        self._server = server
        self._sock: socket.socket | None = sock
        self.server_address = server_address
        self._task = task
        self._thread = thread
        self._thread_loop = thread_loop
        self._closed = False

    async def ashutdown(self, timeout: float = 8.0) -> None:
        """异步优雅关闭嵌入式 Uvicorn 任务并释放监听端口。"""
        if self._closed:
            return
        self._closed = True
        self._server.should_exit = True
        if self._task is not None and not self._task.done():
            try:
                await asyncio.wait_for(asyncio.shield(self._task), timeout=timeout)
            except asyncio.TimeoutError:
                self._server.force_exit = True
                self._task.cancel()
                with contextlib.suppress(BaseException):
                    await self._task
            except BaseException:
                pass
        self.server_close()

    def shutdown(self) -> None:
        """同步优雅关闭（供旧测试、``python -m src.webui`` 或降级清理路径调用）。"""
        if self._closed:
            return
        self._closed = True
        self._server.should_exit = True
        if self._thread_loop is not None and self._thread_loop.is_running():
            with contextlib.suppress(RuntimeError):
                # 唤醒后台线程循环尽快感知 should_exit
                self._thread_loop.call_soon_threadsafe(lambda: None)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=8.0)
            if self._thread.is_alive():
                self._server.force_exit = True
                self._thread.join(timeout=2.0)

    def server_close(self) -> None:
        """幂等关闭底层监听套接字。"""
        sock = self._sock
        self._sock = None
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.close()


async def start_fastapi_server_async(host: str, port: int) -> FastAPIWebUIServer:
    """在当前运行中的 asyncio 主事件循环内启动嵌入式 Uvicorn 服务，等待就绪后返回。"""
    sock = _bind_listen_socket(host, port)
    bound_addr = sock.getsockname()
    server_address = (str(bound_addr[0]), int(bound_addr[1]))
    app = create_fastapi_app()
    config = _make_uvicorn_config(app, server_address[0], server_address[1])

    ready = asyncio.Event()
    server = _EmbeddedUvicornServer(config, on_started=ready.set)
    task = asyncio.create_task(server.serve(sockets=[sock]), name="webui-uvicorn")
    task.add_done_callback(lambda _: ready.set())

    try:
        await asyncio.wait_for(ready.wait(), timeout=10.0)
        if task.done():
            exc = task.exception()
            if exc is not None:
                raise exc
            if not server.started:
                raise RuntimeError("Uvicorn server exited before startup completed")
    except BaseException:
        server.should_exit = True
        if not task.done():
            task.cancel()
            with contextlib.suppress(BaseException):
                await task
        with contextlib.suppress(OSError):
            sock.close()
        raise

    return FastAPIWebUIServer(
        app=app,
        server=server,
        sock=sock,
        server_address=server_address,
        task=task,
    )


def start_fastapi_server_sync(host: str, port: int) -> FastAPIWebUIServer:
    """在后台守护线程的私有事件循环中启动 Uvicorn，并暴露与旧版等价的同步句柄。"""
    sock = _bind_listen_socket(host, port)
    bound_addr = sock.getsockname()
    server_address = (str(bound_addr[0]), int(bound_addr[1]))
    app = create_fastapi_app()
    config = _make_uvicorn_config(app, server_address[0], server_address[1])

    ready = threading.Event()
    startup_error: list[BaseException] = []
    loop_holder: list[asyncio.AbstractEventLoop] = []
    server = _EmbeddedUvicornServer(config, on_started=ready.set)

    def _run_thread() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop_holder.append(loop)
        try:
            loop.run_until_complete(server.serve(sockets=[sock]))
        except BaseException as exc:  # pragma: no cover - defensive
            startup_error.append(exc)
        finally:
            ready.set()
            with contextlib.suppress(Exception):
                loop.run_until_complete(loop.shutdown_asyncgens())
            with contextlib.suppress(Exception):
                loop.close()

    thread = threading.Thread(target=_run_thread, name="webui-fastapi", daemon=True)
    thread.start()

    if not ready.wait(timeout=10.0):
        server.should_exit = True
        server.force_exit = True
        with contextlib.suppress(OSError):
            sock.close()
        raise TimeoutError(f"FastAPI WebUI 启动超时（{host}:{port}）")

    if startup_error:
        with contextlib.suppress(OSError):
            sock.close()
        raise startup_error[0]

    if not server.started:
        with contextlib.suppress(OSError):
            sock.close()
        raise RuntimeError(f"FastAPI WebUI 未能完成启动（{host}:{port}）")

    return FastAPIWebUIServer(
        app=app,
        server=server,
        sock=sock,
        server_address=server_address,
        thread=thread,
        thread_loop=loop_holder[0] if loop_holder else None,
    )


__all__ = [
    "ASGIHandlerAdapter",
    "DEFAULT_MAX_BODY_BYTES",
    "FastAPIWebUIServer",
    "THEME_UPLOAD_MAX_BODY_BYTES",
    "create_fastapi_app",
    "resolve_webui_server_mode",
    "start_fastapi_server_async",
    "start_fastapi_server_sync",
]
