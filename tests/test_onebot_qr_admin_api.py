"""FastAPI admin API tests for OneBot login QR status and snapshot endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src import health, webui
import src.config.config as cfg
from src.platforms import onebot_qr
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


def test_login_qr_endpoints_require_admin_auth(monkeypatch):
    client = _make_client(monkeypatch, open_mode=True)
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "admin-secret-token")

    assert client.get("/api/onebot/login_qr/status").status_code == 401
    assert client.post("/api/onebot/login_qr/snapshot").status_code == 401
    assert client.post("/api/onebot/login_qr/click").status_code == 401
    assert client.get("/api/onebot/login_qr/status", headers={"X-Auth-Token": "admin-secret-token"}).status_code == 200


def test_login_qr_status_never_leaks_secrets(monkeypatch):
    client = _make_client(monkeypatch, open_mode=True)
    monkeypatch.setattr(
        cfg,
        "ONEBOT_QR",
        {"enabled": True, "provider": "vnc", "vnc_host": "127.0.0.1", "vnc_port": 5900},
        raising=False,
    )
    monkeypatch.setenv("ONEBOT_QR_VNC_PASSWORD", "super-secret-vnc-password")
    monkeypatch.setenv("ONEBOT_QR_HTTP_TOKEN", "super-secret-http-token")
    health.get_tracker().record_napcat_session("offline", api_reachable=False, online=False, reason="unreachable")

    res = client.get("/api/onebot/login_qr/status")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["enabled"] is True
    assert body["provider"] == "vnc"
    assert body["secret_set"] is True
    assert "vnc_password" not in body
    assert "http_token" not in body
    assert "super-secret-vnc-password" not in res.text
    assert "super-secret-http-token" not in res.text
    assert body["session"]["state"] == "offline"


def test_login_qr_snapshot_returns_png_and_maps_errors(monkeypatch):
    client = _make_client(monkeypatch, open_mode=True)

    async def ok_capture(_conf=None):
        return b"\x89PNG\r\n\x1a\nFAKEPNG"

    monkeypatch.setattr(onebot_qr, "capture_login_qr_png", ok_capture)
    res = client.post("/api/onebot/login_qr/snapshot")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("image/png")
    assert res.headers.get("cache-control") == "no-store"
    assert res.content == b"\x89PNG\r\n\x1a\nFAKEPNG"

    async def disabled_capture(_conf=None):
        raise onebot_qr.OneBotQrError("disabled", "OneBot 登录画面抓取未启用")

    monkeypatch.setattr(onebot_qr, "capture_login_qr_png", disabled_capture)
    res_dis = client.post("/api/onebot/login_qr/snapshot")
    assert res_dis.status_code == 400
    assert res_dis.json()["error"] == "disabled"

    async def timeout_capture(_conf=None):
        raise onebot_qr.OneBotQrError("timeout", "timeout")

    monkeypatch.setattr(onebot_qr, "capture_login_qr_png", timeout_capture)
    res_to = client.post("/api/onebot/login_qr/snapshot")
    assert res_to.status_code == 504
    assert res_to.json()["error"] == "timeout"

    async def unreachable_capture(_conf=None):
        raise onebot_qr.OneBotQrError("unreachable", "refused")

    monkeypatch.setattr(onebot_qr, "capture_login_qr_png", unreachable_capture)
    res_un = client.post("/api/onebot/login_qr/snapshot")
    assert res_un.status_code == 502
    assert res_un.json()["error"] == "unreachable"


def test_login_qr_click_forwards_payload_and_maps_errors(monkeypatch):
    client = _make_client(monkeypatch, open_mode=True)
    calls: list[dict[str, object]] = []

    async def ok_click(**kwargs):
        calls.append(kwargs)
        return b"\x89PNG\r\n\x1a\nCLICKED"

    monkeypatch.setattr(onebot_qr, "click_and_capture_login_qr_png", ok_click)

    res_empty = client.post("/api/onebot/login_qr/click")
    assert res_empty.status_code == 200
    assert res_empty.content == b"\x89PNG\r\n\x1a\nCLICKED"
    assert calls[-1]["use_refresh_point"] is True

    res_ratio = client.post("/api/onebot/login_qr/click", json={"x_ratio": 0.6, "y_ratio": 0.46})
    assert res_ratio.status_code == 200
    assert calls[-1]["x_ratio"] == 0.6
    assert calls[-1]["y_ratio"] == 0.46
    assert calls[-1]["use_refresh_point"] is False

    res_bad = client.post("/api/onebot/login_qr/click", content=b"{bad", headers={"Content-Type": "application/json"})
    assert res_bad.status_code == 400
    assert res_bad.json()["error"] == "invalid_json"

    async def disabled_click(**_kwargs):
        raise onebot_qr.OneBotQrError("click_disabled", "未启用 VNC 点击操作")

    monkeypatch.setattr(onebot_qr, "click_and_capture_login_qr_png", disabled_click)
    res_dis = client.post("/api/onebot/login_qr/click", json={"use_refresh_point": True})
    assert res_dis.status_code == 400
    assert res_dis.json()["error"] == "click_disabled"
