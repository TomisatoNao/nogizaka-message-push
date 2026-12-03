"""tests/test_webui_v2_mount.py — Vue 3 (/v2/*) 灰度静态托管与路径穿越防护测试。"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import MagicMock

from src.webui_modules import static_handler


def _make_handler():
    h = MagicMock()
    h.command = "GET"
    h.headers = {}
    h.wfile = io.BytesIO()
    h._pending_headers = []
    h._pending_cookies = []
    return h


def test_send_v2_asset_serves_spa_and_hashed_assets_and_blocks_traversal(tmp_path: Path, monkeypatch):
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>v2-ok</body></html>", encoding="utf-8")
    (assets / "app-abc123.js").write_text("console.log('v2');", encoding="utf-8")
    monkeypatch.setattr(static_handler, "V2_DIST_DIR", dist)

    # 1. SPA route fallback (/v2/archive -> index.html)
    h1 = _make_handler()
    static_handler.send_v2_asset(h1, "archive")
    h1.send_response.assert_called_with(200)
    assert b"v2-ok" in h1.wfile.getvalue()

    # 2. Hashed asset (/v2/assets/app-abc123.js -> 200 JS + immutable cache)
    h2 = _make_handler()
    static_handler.send_v2_asset(h2, "assets/app-abc123.js")
    h2.send_response.assert_called_with(200)
    assert b"console.log('v2');" in h2.wfile.getvalue()

    # 3. Path traversal blocked -> 404
    h3 = _make_handler()
    static_handler.send_v2_asset(h3, "../../config/config.json")
    h3.send_response.assert_called_with(404)


def test_prefer_v2_frontend_switch_defaults_to_legacy_and_falls_back_safely(tmp_path: Path, monkeypatch):
    from src import webui

    dist = tmp_path / "dist"
    monkeypatch.setattr(webui, "V2_DIST_DIR", dist)

    # Default (unset / legacy) -> False
    monkeypatch.delenv("WEBUI_FRONTEND", raising=False)
    assert webui._prefer_v2_frontend() is False

    # WEBUI_FRONTEND=v2 without built dist/index.html -> safely falls back to legacy
    monkeypatch.setenv("WEBUI_FRONTEND", "v2")
    assert webui._prefer_v2_frontend() is False

    # WEBUI_FRONTEND=v2 with dist/index.html present -> True
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html>v2</html>", encoding="utf-8")
    assert webui._prefer_v2_frontend() is True

    # Instant rollback via WEBUI_FRONTEND=legacy
    monkeypatch.setenv("WEBUI_FRONTEND", "legacy")
    assert webui._prefer_v2_frontend() is False
