"""tests/test_phase2c_admin_complete.py — 阶段 2C 全部剩余非归档管理端原生路由验证。"""

from __future__ import annotations

import warnings

from fastapi.testclient import TestClient

from src import webui
import src.config.config as cfg
from src.webui_modules import asgi_app


def _make_open_client(monkeypatch) -> tuple[TestClient, object]:
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    app = asgi_app.create_fastapi_app()
    return TestClient(app, base_url="http://127.0.0.1:46046"), app


def test_phase2c_all_non_archive_admin_routes_registered_without_duplicate_warnings(monkeypatch):
    _, app = _make_open_client(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        schema = app.openapi()
    dup_warnings = [w for w in caught if "Duplicate Operation ID" in str(w.message)]
    assert not dup_warnings, f"Unexpected OpenAPI duplicate warnings: {dup_warnings}"

    paths = set(schema["paths"].keys())
    expected = {
        # Auth & Users
        "/api/auth/me",
        "/api/auth/login",
        "/api/auth/refresh",
        "/api/auth/token-session",
        "/api/auth/logout",
        "/api/auth/change_password",
        "/api/auth/password",
        "/api/auth/users",
        "/api/users",
        # Config & Secrets
        "/api/config",
        "/api/config/commit",
        "/api/config/reveal",
        "/api/config/rollback",
        "/api/config/restore",
        "/api/secrets",
        # Themes
        "/api/themes",
        "/api/themes/starter.zip",
        "/api/themes/spa-guide.md",
        "/api/themes/activate",
        "/api/themes/frontend",
        "/api/themes/upload",
        "/api/themes/settings",
        "/api/themes/card-style",
        "/api/themes/{theme_id}",
        # Social tools & signed media
        "/api/social/ig_session",
        "/api/social/ig_session/check",
        "/api/social/ig_session/clear",
        "/api/social/parse_post",
        "/api/social/manual_push",
        "/api/social/media/{token}",
        # Member delivery
        "/api/member-delivery/intents",
        "/api/member-delivery/resolve",
    }
    missing = expected - paths
    assert not missing, f"Missing Phase 2C OpenAPI paths: {missing}"
    assert len(paths) >= 60


def test_phase2c_native_routes_enforce_auth_and_preserve_contracts(monkeypatch):
    client, _ = _make_open_client(monkeypatch)

    # /api/auth/me works natively
    r_me = client.get("/api/auth/me")
    assert r_me.status_code == 200 and r_me.json()["ok"] is True

    # /api/themes works natively
    r_themes = client.get("/api/themes")
    assert r_themes.status_code == 200 and r_themes.json()["ok"] is True

    # /api/config GET + HEAD work natively
    r_cfg = client.get("/api/config")
    assert r_cfg.status_code == 200 and r_cfg.json()["ok"] is True
    r_cfg_head = client.head("/api/config")
    assert r_cfg_head.status_code == 200 and r_cfg_head.content == b""

    # /api/social/parse_post validates input natively
    r_parse = client.post("/api/social/parse_post", json={"url": "http://127.0.0.1/evil"})
    assert r_parse.status_code == 400 and r_parse.json()["ok"] is False

    # /api/member-delivery/intents requires authenticated user actor (403 when anonymous no-auth)
    r_intents = client.get("/api/member-delivery/intents")
    assert r_intents.status_code == 403 and r_intents.json()["error"] == "authenticated_actor_required"

    # Auth enforcement when WEB_ADMIN_TOKEN is active
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "phase2c-token")
    assert client.get("/api/config").status_code == 401
    assert client.post("/api/secrets", json={"values": {}}).status_code == 401
    assert client.post("/api/social/parse_post", json={"url": "https://x.com/a/status/1"}).status_code == 401
    assert client.delete("/api/themes/nonexistent").status_code == 401
    assert client.get("/api/config", headers={"X-Auth-Token": "phase2c-token"}).status_code == 200
