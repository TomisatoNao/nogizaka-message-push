"""tests/test_webui_fastapi_phase1.py — WebUI FastAPI 阶段 1 底座与兼容桥专项测试。"""

from __future__ import annotations

import asyncio
from http.client import HTTPConnection
import json
from pathlib import Path
import signal
import socket

from fastapi.testclient import TestClient
from pydantic import BaseModel
import pytest

from src import webui
import src.config.config as cfg
from src.webui_modules import asgi_app
from src.webui_modules import social_media_service
from src.webui_modules import static_handler


def _http_request(
    port: int,
    method: str,
    path: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, list[tuple[str, str]], bytes]:
    conn = HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, list(resp.getheaders()), data
    finally:
        conn.close()


def _header_values(headers: list[tuple[str, str]], name: str) -> list[str]:
    target = name.lower()
    return [v for k, v in headers if k.lower() == target]


def test_resolve_webui_server_mode_defaults_to_fastapi_and_handles_invalid(monkeypatch):
    monkeypatch.delenv("WEBUI_SERVER", raising=False)
    assert asgi_app.resolve_webui_server_mode() == "fastapi"

    monkeypatch.setenv("WEBUI_SERVER", "fastapi")
    assert asgi_app.resolve_webui_server_mode() == "fastapi"

    monkeypatch.setenv("WEBUI_SERVER", "FASTAPI ")
    assert asgi_app.resolve_webui_server_mode() == "fastapi"

    monkeypatch.setenv("WEBUI_SERVER", "legacy")
    assert asgi_app.resolve_webui_server_mode() == "legacy"

    monkeypatch.setenv("WEBUI_SERVER", "unknown-engine")
    assert asgi_app.resolve_webui_server_mode() == "fastapi"


def test_fastapi_embedded_uvicorn_does_not_overwrite_signal_handlers(monkeypatch):
    monkeypatch.setenv("WEBUI_SERVER", "fastapi")

    async def _run():
        original = signal.getsignal(signal.SIGINT)
        sentinel = lambda signum, frame: None  # noqa: E731
        signal.signal(signal.SIGINT, sentinel)
        handle = None
        try:
            handle = await webui.start_webui_async(host="127.0.0.1", port=0)
            assert handle is not None
            assert handle.mode == "fastapi"
            port = handle.server_address[1]
            assert port > 0
            # Uvicorn must NOT capture or replace SIGINT registered by src/app.py
            assert signal.getsignal(signal.SIGINT) is sentinel

            status, _, raw = await asyncio.to_thread(
                _http_request, port, "GET", "/api/health/live",
            )
            assert status == 200
            payload = json.loads(raw.decode("utf-8"))
            assert payload["ok"] is True
        finally:
            if handle is not None:
                await handle.ashutdown()
            signal.signal(signal.SIGINT, original)

    asyncio.run(_run())


def test_fastapi_sync_start_webui_compat_shell_supports_port_zero_and_shutdown(monkeypatch):
    monkeypatch.setenv("WEBUI_SERVER", "fastapi")
    server = webui.start_webui(host="127.0.0.1", port=0)
    assert server is not None
    assert getattr(server, "mode", None) == "fastapi"
    port = server.server_address[1]
    assert port > 0
    try:
        status, headers, raw = _http_request(port, "GET", "/api/health/status")
        assert status == 200
        payload = json.loads(raw.decode("utf-8"))
        assert payload["ok"] is True
        assert _header_values(headers, "server") == ["SakamichiWebUI/1.0"]
    finally:
        server.shutdown()
        server.server_close()

    with pytest.raises(OSError):
        _http_request(port, "GET", "/api/health/live")


def test_fastapi_port_conflict_returns_none_gracefully(monkeypatch):
    monkeypatch.setenv("WEBUI_SERVER", "fastapi")
    busy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    busy.bind(("127.0.0.1", 0))
    busy.listen(1)
    busy_port = busy.getsockname()[1]
    try:
        assert webui.start_webui(host="127.0.0.1", port=busy_port) is None

        async def _try_async():
            return await webui.start_webui_async(host="127.0.0.1", port=busy_port)

        assert asyncio.run(_try_async()) is None
    finally:
        busy.close()


class _Phase1SampleBody(BaseModel):
    count: int


def test_fastapi_global_security_host_origin_and_validation_envelope(monkeypatch):
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    app = asgi_app.create_fastapi_app()

    @app.post("/api/_phase1_probe_native")
    def _probe_native(body: _Phase1SampleBody):
        return {"ok": True, "count": body.count}

    # Ensure native route precedes catch-all fallback
    app.router.routes.insert(0, app.router.routes.pop())

    client = TestClient(app, base_url="http://127.0.0.1:46046")

    # 1. Host header DNS rebinding protection applies to native routes too
    bad_host = client.get("/api/health/live", headers={"Host": "evil.example.com"})
    assert bad_host.status_code == 403
    assert bad_host.json()["ok"] is False

    # 2. Cross-site Origin rejected on mutating native route
    bad_origin = client.post(
        "/api/_phase1_probe_native",
        json={"count": 1},
        headers={"Host": "127.0.0.1:46046", "Origin": "https://evil.example.com"},
    )
    assert bad_origin.status_code == 403
    assert bad_origin.json()["ok"] is False

    # 3. Pydantic validation error normalized from 422 -> 400 {"ok": False, "errors": [...]}
    bad_payload = client.post(
        "/api/_phase1_probe_native",
        json={"count": "not-an-int"},
        headers={"Host": "127.0.0.1:46046", "Origin": "http://127.0.0.1:46046"},
    )
    assert bad_payload.status_code == 400
    data = bad_payload.json()
    assert data["ok"] is False
    assert isinstance(data["errors"], list) and data["errors"]

    # 4. Valid native route works
    good_payload = client.post(
        "/api/_phase1_probe_native",
        json={"count": 42},
        headers={"Host": "127.0.0.1:46046", "Origin": "http://127.0.0.1:46046"},
    )
    assert good_payload.status_code == 200
    assert good_payload.json() == {"ok": True, "count": 42}


def test_fastapi_404_html_vs_json_and_405_allow_header(monkeypatch):
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    monkeypatch.setattr(webui, "_prefer_v2_frontend", lambda: False)

    app = asgi_app.create_fastapi_app()
    client = TestClient(app, base_url="http://127.0.0.1:46046")

    # API 404 returns JSON envelope
    api_404 = client.get("/api/nonexistent-phase1-endpoint")
    assert api_404.status_code == 404
    assert api_404.json()["ok"] is False

    # Browser page 404 returns HTML when V1 is active
    page_404 = client.get("/does-not-exist-page", headers={"Accept": "text/html"})
    assert page_404.status_code == 404
    assert "text/html" in page_404.headers.get("content-type", "")

    # 405 preserves Allow header and JSON envelope
    resp_405 = client.post("/api/route-diagnostics")
    assert resp_405.status_code == 405
    assert resp_405.headers.get("allow") == "GET"
    assert resp_405.json()["ok"] is False

    # V2 active mode redirects unknown browser paths to /v2/404 just like legacy
    monkeypatch.setattr(webui, "_prefer_v2_frontend", lambda: True)
    v2_404 = client.get("/does-not-exist-page", headers={"Accept": "text/html"}, follow_redirects=False)
    assert v2_404.status_code == 302
    assert v2_404.headers.get("location") == "/v2/404"


def test_fastapi_body_size_limits_and_json5_and_multi_set_cookie(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WEBUI_SERVER", "fastapi")
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)

    server = webui.start_webui(host="127.0.0.1", port=0)
    assert server is not None
    port = server.server_address[1]
    try:
        # 1. Oversized payload (>5MB) rejected with 413 on regular routes
        oversized = b" " * (5 * 1024 * 1024 + 128)
        status_big, _, raw_big = _http_request(
            port,
            "POST",
            "/api/storage/clean",
            body=oversized,
            headers={"Content-Type": "application/json"},
        )
        assert status_big == 413
        assert json.loads(raw_big.decode("utf-8"))["ok"] is False

        # 1b. /api/themes/upload allows >5MB (up to 15MB) and does not hit 413 at 6MB
        theme_body = b'{"zip_base64": "' + (b"A" * (6 * 1024 * 1024)) + b'"}'
        status_theme, _, _ = _http_request(
            port,
            "POST",
            "/api/themes/upload",
            body=theme_body,
            headers={"Content-Type": "application/json"},
        )
        assert status_theme == 400

        # 2. JSON5 request body (comment + trailing comma) still accepted
        json5_body = b'{ /* comment */ "confirm": false, }'
        status_j5, _, raw_j5 = _http_request(
            port,
            "POST",
            "/api/storage/clean",
            body=json5_body,
            headers={"Content-Type": "application/json"},
        )
        assert status_j5 in (200, 400)
        assert "JSON 解析失败" not in raw_j5.decode("utf-8", errors="ignore")

        # 3. Multiple Set-Cookie headers preserved on logout
        status_lo, headers_lo, _ = _http_request(port, "POST", "/api/auth/logout", body=b"{}")
        assert status_lo == 200
        set_cookies = _header_values(headers_lo, "set-cookie")
        assert len(set_cookies) >= 2
        assert any("sakamichi_session=" in c for c in set_cookies)
        assert any("sakamichi_refresh_token=" in c for c in set_cookies)
    finally:
        server.shutdown()
        server.server_close()


def test_fastapi_native_streaming_range_head_304_without_memory_buffering(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WEBUI_SERVER", "fastapi")
    monkeypatch.setenv("NAPCAT_MEDIA_SIGNING_SECRET", "phase1-test-secret")
    monkeypatch.setenv("NAPCAT_MEDIA_BASE_URL", "http://127.0.0.1:46046")

    media_root = tmp_path / "social_media"
    media_root.mkdir(parents=True)
    video_file = media_root / "clip.mp4"
    payload = bytes(range(256)) * 2048  # 512 KB deterministic pattern
    video_file.write_bytes(payload)

    monkeypatch.setattr(social_media_service, "_root", lambda: media_root.resolve())

    # Unit check: adapter captures stream spec without buffering payload into wfile
    signed_url = social_media_service.build_napcat_media_uri(str(video_file))
    assert signed_url is not None
    req_path = signed_url.split("46046", 1)[1]

    adapter = asgi_app.ASGIHandlerAdapter(
        method="GET",
        raw_path=req_path,
        headers={"Host": "127.0.0.1:46046", "Range": "bytes=1024-2047"},
        client_address=("127.0.0.1", 55555),
        body=b"",
    )
    assert social_media_service.serve_signed_social_media(adapter, req_path.split("?", 1)[0]) is True
    assert adapter.file_stream is not None
    assert adapter.file_stream.path == video_file.resolve()
    assert adapter.file_stream.start == 1024
    assert adapter.file_stream.length == 1024
    assert adapter.wfile.tell() == 0  # Zero bytes buffered in memory!

    # End-to-end HTTP check over real Uvicorn server
    server = webui.start_webui(host="127.0.0.1", port=0)
    assert server is not None
    port = server.server_address[1]
    try:
        # 1. Range 206
        st206, h206, body206 = _http_request(
            port, "GET", req_path, headers={"Range": "bytes=1024-2047"},
        )
        assert st206 == 206
        assert body206 == payload[1024:2048]
        assert _header_values(h206, "content-range") == [f"bytes 1024-2047/{len(payload)}"]
        assert _header_values(h206, "accept-ranges") == ["bytes"]
        cache_ctrl = _header_values(h206, "cache-control")[0]
        assert "private" in cache_ctrl
        etag = _header_values(h206, "etag")[0]

        # 2. HEAD preserves full Content-Length with empty body
        st_head, h_head, body_head = _http_request(port, "HEAD", req_path)
        assert st_head == 200
        assert body_head == b""
        assert _header_values(h_head, "content-length") == [str(len(payload))]

        # 3. Weak ETag 304
        st304, _, body304 = _http_request(
            port, "GET", req_path, headers={"If-None-Match": f"W/{etag}"},
        )
        assert st304 == 304
        assert body304 == b""

        # 4. Out-of-range 416
        st416, h416, _ = _http_request(
            port, "GET", req_path, headers={"Range": f"bytes={len(payload) + 10}-"},
        )
        assert st416 == 416
        assert _header_values(h416, "content-range") == [f"bytes */{len(payload)}"]

        # 5. Tampered signature rejected with 403
        st403, _, _ = _http_request(port, "GET", req_path + "tampered")
        assert st403 == 403
    finally:
        server.shutdown()
        server.server_close()


def test_fastapi_v2_assets_spa_fallback_and_gzip(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WEBUI_SERVER", "fastapi")
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)

    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    html_text = "<html><body>" + ("sakamichi-v2-ok-" * 100) + "</body></html>"
    js_text = "console.log('" + ("v2-asset-" * 200) + "');"
    (dist / "index.html").write_text(html_text, encoding="utf-8")
    (assets / "app-abc123.js").write_text(js_text, encoding="utf-8")
    monkeypatch.setattr(static_handler, "V2_DIST_DIR", dist)
    monkeypatch.setattr(webui, "V2_DIST_DIR", dist)

    server = webui.start_webui(host="127.0.0.1", port=0)
    assert server is not None
    port = server.server_address[1]
    try:
        # 1. SPA fallback + gzip compression
        st, hdrs, body = _http_request(
            port, "GET", "/v2/archive", headers={"Accept-Encoding": "gzip"},
        )
        assert st == 200
        assert _header_values(hdrs, "content-encoding") == ["gzip"]
        assert "Accept-Encoding" in _header_values(hdrs, "vary")[0]
        import gzip
        assert "sakamichi-v2-ok" in gzip.decompress(body).decode("utf-8")

        # 2. Hashed asset immutable cache
        st_js, hdrs_js, _ = _http_request(port, "GET", "/v2/assets/app-abc123.js")
        assert st_js == 200
        assert "immutable" in _header_values(hdrs_js, "cache-control")[0]

        # 3. Path traversal blocked
        st_bad, _, _ = _http_request(port, "GET", "/v2/../../config/config.json")
        assert st_bad == 404
    finally:
        server.shutdown()
        server.server_close()


def test_fastapi_trusted_proxy_ip_does_not_trust_public_spoofed_xff(monkeypatch):
    monkeypatch.setattr(webui, "_enforce_host_check", False)
    from src.webui_modules import auth_handlers

    public_adapter = asgi_app.ASGIHandlerAdapter(
        method="GET",
        raw_path="/api/health/live",
        headers={"X-Forwarded-For": "1.2.3.4", "X-Real-IP": "5.6.7.8"},
        client_address=("8.8.8.8", 40000),
        body=b"",
    )
    assert auth_handlers.get_client_ip(public_adapter) == "8.8.8.8"

    proxy_adapter = asgi_app.ASGIHandlerAdapter(
        method="GET",
        raw_path="/api/health/live",
        headers={"X-Forwarded-For": "198.51.100.77, 172.17.0.1"},
        client_address=("172.17.0.1", 40000),
        body=b"",
    )
    assert auth_handlers.get_client_ip(proxy_adapter) == "198.51.100.77"


def test_fastapi_missing_dependency_falls_back_gracefully_to_legacy(monkeypatch):
    import builtins

    monkeypatch.setenv("WEBUI_SERVER", "fastapi")
    real_import = builtins.__import__

    def _block_asgi(name, *args, **kwargs):
        if name == "src.webui_modules.asgi_app" or (
            name == "src.webui_modules" and args and len(args) >= 3 and "asgi_app" in (args[2] or ())
        ):
            raise ModuleNotFoundError("No module named 'fastapi'", name="fastapi")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_asgi)
    srv_sync = webui.start_webui(host="127.0.0.1", port=0)
    assert srv_sync is not None
    assert getattr(srv_sync, "mode", "legacy") == "legacy"
    try:
        status, _, raw = _http_request(srv_sync.server_address[1], "GET", "/api/health/live")
        assert status == 200 and json.loads(raw.decode("utf-8"))["ok"] is True
    finally:
        srv_sync.shutdown()
        srv_sync.server_close()

    async def _try_async():
        srv = await webui.start_webui_async(host="127.0.0.1", port=0)
        assert srv is not None
        assert getattr(srv, "mode", "legacy") == "legacy"
        try:
            st, _, body = await asyncio.to_thread(
                _http_request, srv.server_address[1], "GET", "/api/health/live",
            )
            assert st == 200 and json.loads(body.decode("utf-8"))["ok"] is True
        finally:
            srv.shutdown()
            srv.server_close()

    asyncio.run(_try_async())
