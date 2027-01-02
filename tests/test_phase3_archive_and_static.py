"""tests/test_phase3_archive_and_static.py — 阶段 3 归档与静态/SPA 原生路由验证。"""

from __future__ import annotations

import asyncio
import warnings

from fastapi.testclient import TestClient

from src import webui
import src.config.config as cfg
from src.webui_modules import asgi_app


def _make_open_client(monkeypatch) -> tuple[TestClient, object]:
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(webui, "_on_poll_cb", None)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    app = asgi_app.create_fastapi_app()
    return TestClient(app, base_url="http://127.0.0.1:46046"), app


def test_phase3_all_archive_routes_registered_in_openapi_without_duplicate_warnings(monkeypatch):
    _, app = _make_open_client(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        schema = app.openapi()
    dup_warnings = [w for w in caught if "Duplicate Operation ID" in str(w.message)]
    assert not dup_warnings, f"Unexpected OpenAPI duplicate warnings: {dup_warnings}"

    paths = set(schema["paths"].keys())
    expected = {
        "/api/archive/home",
        "/api/archive/members",
        "/api/archive/months",
        "/api/archive/messages",
        "/api/archive/calendar",
        "/api/archive/search",
        "/api/archive/blogs",
        "/api/archive/blogs/card",
        "/api/archive/blogs/card_status",
        "/api/archive/blogs/card_file",
        "/api/archive/blogs/translate",
        "/api/archive/blogs/furigana",
        "/api/archive/blogs/local_images_summary",
        "/api/archive/blogs/purge_local_images",
        "/api/archive/gallery",
        "/api/archive/gallery_members",
        "/api/archive/gallery_years",
        "/api/archive/recap",
        "/api/archive/report",
        "/api/archive/letters",
        "/api/archive/letters_sync",
        "/api/archive/letters/favorite",
        "/api/archive/integrity",
        "/api/archive/integrity/check",
        "/api/archive/tasks",
        "/api/archive/tasks/{task_id}",
        "/api/archive/tasks/{task_id}/retry",
        "/api/archive/media/{sub}",
        "/api/archive/blog_media/{sub}",
    }
    missing = expected - paths
    assert not missing, f"Missing Phase 3 archive OpenAPI paths: {missing}"
    assert len(paths) >= 100


def test_phase3_archive_and_static_routes_bypass_legacy_fallback_bridge(monkeypatch):
    """全部归档路由与静态/SPA 入口均由原生路由处理，旧版 _dispatch_legacy_sync 兜底桥已彻底退场。"""
    client, _ = _make_open_client(monkeypatch)
    assert not hasattr(asgi_app, "_dispatch_legacy_sync")

    # Static & SPA routes
    assert client.get("/login").status_code == 200
    assert client.get("/recap").status_code == 200
    assert client.head("/recap").status_code == 200
    r_redirect = client.get("/report?period=week", follow_redirects=False)
    assert r_redirect.status_code == 302
    assert r_redirect.headers.get("location") == "/recap?period=week"
    assert client.get("/favicon.ico").status_code == 200
    assert client.get("/static/archive_icon.svg").status_code == 200
    assert client.head("/static/archive_icon.svg").status_code == 200
    assert client.get("/v2/login").status_code == 404

    # Archive GET routes
    assert client.get("/api/archive/members").status_code == 200
    assert client.get("/api/archive/blog_groups").status_code == 200
    assert client.get("/api/archive/gallery_years").status_code == 200
    assert client.get("/api/archive/recap").status_code == 200
    assert client.get("/api/archive/report").status_code == 200
    assert client.get("/api/archive/tasks").status_code == 200

    # Archive 405 & 404 exact contracts
    r_405_get = client.post("/api/archive/home")
    assert r_405_get.status_code == 405
    assert r_405_get.headers.get("allow") == "GET"

    r_405_recap = client.post("/api/archive/recap")
    assert r_405_recap.status_code == 405
    assert r_405_recap.headers.get("allow") == "GET"

    r_405_post = client.get("/api/archive/letters_sync")
    assert r_405_post.status_code == 405
    assert r_405_post.headers.get("allow") == "POST"

    r_404 = client.get("/api/archive/does_not_exist_xyz")
    assert r_404.status_code == 404


def test_phase3_letters_sync_uses_native_async_without_asyncio_run(monkeypatch):
    """POST /api/archive/letters_sync 必须直接 await，禁止触发 asyncio.run 或 run_coroutine_threadsafe。"""
    client, _ = _make_open_client(monkeypatch)

    def _forbid(*_args, **_kwargs):
        raise AssertionError("letters_sync must NOT call asyncio.run / run_coroutine_threadsafe!")

    monkeypatch.setattr(asyncio, "run", _forbid)
    monkeypatch.setattr(asyncio, "run_coroutine_threadsafe", _forbid)

    async def _fake_sync(raw_m: str):
        return {"ok": True, "member": raw_m, "total": 5, "new": 1, "count": 5, "media_failed": 0}, 200

    monkeypatch.setattr("src.webui_modules.asgi_routes_archive.sync_letters_payload_async", _fake_sync)

    resp = client.post("/api/archive/letters_sync", json={"member": "冨里奈央"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True and body["member"] == "冨里奈央" and body["new"] == 1


def test_phase3_recap_and_report_require_admin_when_auth_enabled(monkeypatch):
    """启用鉴权后，/recap、/report 及其 API 路由均仅允许管理员访问。"""
    from src.webui_modules import auth_handlers

    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(webui, "_on_poll_cb", None)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", True)
    monkeypatch.setattr(cfg, "AUTH_ARCHIVE_PUBLIC", True)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    monkeypatch.setattr(auth_handlers._auth, "has_users", lambda: True)

    current = {"user": None}
    monkeypatch.setattr(auth_handlers, "current_user", lambda _h: current["user"])

    app = asgi_app.create_fastapi_app()
    client = TestClient(app, base_url="http://127.0.0.1:46046")

    # Anonymous guest (even when archive is public)
    assert client.get("/recap", follow_redirects=False).status_code == 302
    assert client.get("/report?period=week", follow_redirects=False).status_code == 302
    assert client.get("/api/archive/recap").status_code == 401
    assert client.get("/api/archive/report").status_code == 401

    # Logged-in viewer
    current["user"] = {"username": "viewer1", "role": "viewer"}
    assert client.get("/recap", follow_redirects=False).status_code == 403
    assert client.get("/report", follow_redirects=False).status_code == 403
    assert client.get("/api/archive/recap").status_code == 403
    assert client.get("/api/archive/report").status_code == 403

    # Logged-in admin
    current["user"] = {"username": "admin1", "role": "admin"}
    assert client.get("/recap", follow_redirects=False).status_code == 200
    r_rep = client.get("/report?period=week", follow_redirects=False)
    assert r_rep.status_code == 302
    assert r_rep.headers.get("location") == "/recap?period=week"
    assert client.get("/api/archive/recap").status_code == 200
    assert client.get("/api/archive/report").status_code == 200
