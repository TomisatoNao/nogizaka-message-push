"""FastAPI admin API tests for OneBot VNC status and snapshot endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src import health, webui
import src.config.config as cfg
from src.platforms import onebot_vnc
from src.webui_modules import asgi_app


def _make_client(monkeypatch, *, open_mode: bool = True) -> TestClient:
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", not open_mode)
    if open_mode:
        monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    else:
        monkeypatch.setenv("WEB_ADMIN_TOKEN", "admin-secret-token")
    app = asgi_app.create_fastapi_app()
    return TestClient(app, base_url="http://127.0.0.1:46046")


def test_vnc_endpoints_require_admin_auth(monkeypatch):
    client = _make_client(monkeypatch, open_mode=True)
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "admin-secret-token")

    r_status = client.get("/api/onebot/vnc/status")
    assert r_status.status_code == 401

    r_snap = client.post("/api/onebot/vnc/snapshot")
    assert r_snap.status_code == 401

    r_ok = client.get("/api/onebot/vnc/status", headers={"X-Auth-Token": "admin-secret-token"})
    assert r_ok.status_code == 200


def test_vnc_status_never_leaks_password(monkeypatch):
    client = _make_client(monkeypatch, open_mode=True)
    monkeypatch.setattr(
        cfg,
        "ONEBOT_VNC",
        {"enabled": True, "host": "snowluma-production", "port": 5900},
        raising=False,
    )
    monkeypatch.setenv("ONEBOT_VNC_PASSWORD", "super-secret-vnc-password")
    health.get_tracker().record_napcat_session("offline", api_reachable=False, online=False, reason="unreachable")

    res = client.get("/api/onebot/vnc/status")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["enabled"] is True
    assert body["password_set"] is True
    assert "password" not in body
    assert "super-secret-vnc-password" not in res.text
    assert body["session"]["state"] == "offline"


def test_vnc_snapshot_returns_png_and_maps_errors(monkeypatch):
    client = _make_client(monkeypatch, open_mode=True)

    async def ok_capture(_conf=None):
        return b"\x89PNG\r\n\x1a\nFAKEPNG"

    monkeypatch.setattr(onebot_vnc, "capture_vnc_png", ok_capture)
    res = client.post("/api/onebot/vnc/snapshot")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("image/png")
    assert res.headers.get("cache-control") == "no-store"
    assert res.content == b"\x89PNG\r\n\x1a\nFAKEPNG"

    async def disabled_capture(_conf=None):
        raise onebot_vnc.OneBotVncError("disabled", "OneBot VNC 画面抓取未启用")

    monkeypatch.setattr(onebot_vnc, "capture_vnc_png", disabled_capture)
    res_dis = client.post("/api/onebot/vnc/snapshot")
    assert res_dis.status_code == 400
    assert res_dis.json()["error"] == "disabled"

    async def timeout_capture(_conf=None):
        raise onebot_vnc.OneBotVncError("timeout", "timeout")

    monkeypatch.setattr(onebot_vnc, "capture_vnc_png", timeout_capture)
    res_to = client.post("/api/onebot/vnc/snapshot")
    assert res_to.status_code == 504
    assert res_to.json()["error"] == "timeout"

    async def unreachable_capture(_conf=None):
        raise onebot_vnc.OneBotVncError("unreachable", "refused")

    monkeypatch.setattr(onebot_vnc, "capture_vnc_png", unreachable_capture)
    res_un = client.post("/api/onebot/vnc/snapshot")
    assert res_un.status_code == 502
    assert res_un.json()["error"] == "unreachable"
