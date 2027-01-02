"""Phase 4A 回归测试：默认 FastAPI 引擎、OpenAPI 鉴权、X-Request-Id 与条件 GZip。"""

from __future__ import annotations

import asyncio
import gzip
import re

from fastapi.testclient import TestClient

from src import auth, webui
import src.config.config as cfg
from src.webui_modules import asgi_app


def test_default_server_starts_fastapi_and_legacy_override_still_works(monkeypatch):
    monkeypatch.delenv("WEBUI_SERVER", raising=False)
    assert webui._resolve_server_mode() == "fastapi"
    assert asgi_app.resolve_webui_server_mode() == "fastapi"

    async def _run_default():
        handle = await webui.start_webui_async(host="127.0.0.1", port=0)
        assert handle is not None
        try:
            assert getattr(handle, "mode", None) == "fastapi"
        finally:
            await handle.ashutdown()

    asyncio.run(_run_default())

    monkeypatch.setenv("WEBUI_SERVER", "legacy")
    assert webui._resolve_server_mode() == "legacy"
    legacy_server = webui.start_webui(host="127.0.0.1", port=0)
    assert legacy_server is not None
    try:
        assert getattr(legacy_server, "mode", "legacy") == "legacy"
    finally:
        legacy_server.shutdown()
        legacy_server.server_close()


def test_openapi_endpoint_requires_admin_when_auth_enabled(monkeypatch, tmp_path):
    monkeypatch.setattr(webui, "_on_poll_cb", None)
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    app = asgi_app.create_fastapi_app()

    # 1. Auth disabled -> admin guard allows access
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    with TestClient(app, base_url="http://127.0.0.1:46046") as client:
        resp = client.get("/api/openapi.json")
        assert resp.status_code == 200
        data = resp.json()
        assert "paths" in data
        assert "/api/health/status" in data["paths"]
        assert re.fullmatch(r"[0-9a-f]{12}", resp.headers.get("x-request-id", ""))

    # 2. Auth enabled -> anonymous 401, viewer 403, admin 200
    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "auth_phase4a.db")
    monkeypatch.setattr(auth, "_auth_conn", None)
    monkeypatch.setattr(auth, "_sessions", {})
    monkeypatch.setattr(auth, "_sessions_loaded_from_db", False)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", True)

    ok_a, _ = auth.add_user("admin4a", "AdminPass123!", "admin")
    ok_v, _ = auth.add_user("viewer4a", "ViewerPass123!", "viewer")
    assert ok_a and ok_v

    with TestClient(app, base_url="http://127.0.0.1:46046") as client:
        anon_resp = client.get("/api/openapi.json")
        assert anon_resp.status_code == 401
        assert re.fullmatch(r"[0-9a-f]{12}", anon_resp.headers.get("x-request-id", ""))

        login_v = client.post(
            "/api/auth/login",
            json={"username": "viewer4a", "password": "ViewerPass123!"},
        )
        assert login_v.status_code == 200
        viewer_resp = client.get("/api/openapi.json")
        assert viewer_resp.status_code == 403

        client.cookies.clear()
        login_a = client.post(
            "/api/auth/login",
            json={"username": "admin4a", "password": "AdminPass123!"},
        )
        assert login_a.status_code == 200
        admin_resp = client.get("/api/openapi.json")
        assert admin_resp.status_code == 200
        assert "/api/logs/stream" in admin_resp.json()["paths"]


def test_conditional_gzip_compresses_large_json_and_skips_range_and_media(monkeypatch):
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    app = asgi_app.create_fastapi_app()

    with TestClient(app, base_url="http://127.0.0.1:46046") as client:
        # /api/openapi.json is large (> 1KB) and compressible
        resp = client.get("/api/openapi.json", headers={"Accept-Encoding": "gzip"})
        assert resp.status_code == 200
        assert resp.headers.get("content-encoding") == "gzip"
        assert "accept-encoding" in (resp.headers.get("vary") or "").lower()
        assert re.fullmatch(r"[0-9a-f]{12}", resp.headers.get("x-request-id", ""))
        assert "/api/health/status" in resp.json()["paths"]

        # Explicit Range header must bypass GZip middleware
        range_resp = client.get(
            "/api/openapi.json",
            headers={"Accept-Encoding": "gzip", "Range": "bytes=0-99"},
        )
        assert range_resp.status_code == 200
        assert range_resp.headers.get("content-encoding") != "gzip"
        assert not range_resp.content.startswith(b"\x1f\x8b")
        assert gzip.compress(b"ok").startswith(b"\x1f\x8b")


def test_real_uvicorn_h11_gzip_static_v2_assets_no_conflicting_content_length(monkeypatch):
    """回归：真实 Uvicorn+h11 TCP 连接下带 gzip 请求流式 V2 JS/CSS 资产不得出现 conflicting Content-Length。"""
    from pathlib import Path
    import httpx

    monkeypatch.delenv("WEBUI_SERVER", raising=False)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)

    dist_dir = Path(__file__).resolve().parents[1] / "src" / "webui_static" / "dist"
    dist_assets = dist_dir / "assets"
    index_html = (dist_dir / "index.html").read_text(encoding="utf-8")
    js_match = re.search(r'/assets/(index-[^"]+\.js)', index_html)
    css_match = re.search(r'/assets/(index-[^"]+\.css)', index_html)
    assert js_match is not None and css_match is not None
    js_file = dist_assets / js_match.group(1)
    css_file = dist_assets / css_match.group(1)

    server = webui.start_webui(host="127.0.0.1", port=0)
    assert server is not None
    try:
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        with httpx.Client(timeout=10.0, trust_env=False) as client:
            for path, expected_bytes in (
                (f"/assets/{js_file.name}", js_file.read_bytes()),
                (f"/assets/{css_file.name}", css_file.read_bytes()),
            ):
                resp = client.get(base + path, headers={"Accept-Encoding": "gzip"})
                assert resp.status_code == 200, f"failed on {path}: {resp.status_code}"
                assert resp.headers.get("content-encoding") == "gzip"
                assert resp.content == expected_bytes
                assert re.fullmatch(r"[0-9a-f]{12}", resp.headers.get("x-request-id", ""))

            admin_resp = client.get(base + "/admin", headers={"Accept-Encoding": "gzip"})
            assert admin_resp.status_code == 200
            assert js_file.name in admin_resp.text
            assert css_file.name in admin_resp.text
    finally:
        server.shutdown()
        server.server_close()
