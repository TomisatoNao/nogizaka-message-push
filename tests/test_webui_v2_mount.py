"""tests/test_webui_v2_mount.py — Vue 3 根路径静态托管、路径穿越防护与 /v2 退场 404 测试。"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from src import webui
import src.config.config as cfg
from src.webui_modules import asgi_app, static_handler


def _make_handler():
    h = MagicMock()
    h.command = "GET"
    h.headers = {}
    h.wfile = io.BytesIO()
    h._pending_headers = []
    h._pending_cookies = []
    return h


def test_send_spa_index_and_asset_serves_dist_and_blocks_traversal(tmp_path: Path, monkeypatch):
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>spa-ok</body></html>", encoding="utf-8")
    (assets / "app-abc123.js").write_text("console.log('spa');", encoding="utf-8")
    monkeypatch.setattr(static_handler, "DIST_DIR", dist)
    monkeypatch.setattr(static_handler, "V2_DIST_DIR", dist)

    # 1. SPA entry page -> 200 index.html
    h1 = _make_handler()
    static_handler.send_spa_index(h1)
    h1.send_response.assert_called_with(200)
    assert b"spa-ok" in h1.wfile.getvalue()

    # 2. Hashed asset (/assets/app-abc123.js -> 200 JS)
    h2 = _make_handler()
    static_handler.send_spa_asset(h2, "assets/app-abc123.js")
    h2.send_response.assert_called_with(200)
    assert b"console.log('spa');" in h2.wfile.getvalue()

    # 3. Missing asset or path traversal -> 404 (no blind index.html fallback)
    h3 = _make_handler()
    static_handler.send_spa_asset(h3, "assets/missing.js")
    h3.send_response.assert_called_with(404)

    h4 = _make_handler()
    static_handler.send_spa_asset(h4, "../../config/config.json")
    h4.send_response.assert_called_with(404)


def test_root_routes_redirect_to_archive_and_removed_v2_returns_404(tmp_path: Path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text('<!doctype html><html><body><div id="app"></div></body></html>', encoding="utf-8")
    monkeypatch.setattr(static_handler, "DIST_DIR", dist)
    monkeypatch.setattr(static_handler, "V2_DIST_DIR", dist)
    monkeypatch.setattr(webui, "V2_DIST_DIR", dist)
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)

    app = asgi_app.create_fastapi_app()
    with TestClient(app, base_url="http://127.0.0.1:46046") as client:
        for root_path in ("/", "/index.html"):
            r = client.get(root_path, follow_redirects=False)
            assert r.status_code == 302
            assert r.headers.get("location") == "/archive"

        for page_path in ("/archive", "/admin", "/login"):
            r = client.get(page_path)
            assert r.status_code == 200
            assert 'id="app"' in r.text

        for old_v2 in ("/v2", "/v2/archive", "/v2/admin", "/v2/login"):
            r_html = client.get(old_v2, headers={"Accept": "text/html"}, follow_redirects=False)
            assert r_html.status_code == 404
            assert 'id="app"' in r_html.text

            r_json = client.get(old_v2, headers={"Accept": "application/json"}, follow_redirects=False)
            assert r_json.status_code == 404
