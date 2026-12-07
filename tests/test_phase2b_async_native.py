"""tests/test_phase2b_async_native.py — 阶段 2B 原生管理端路由与零桥接异步热点测试。"""

from __future__ import annotations

import asyncio
import warnings

from fastapi.testclient import TestClient

from src import app as app_mod
from src import webui
import src.config.config as cfg
from src.webui_modules import asgi_app


def _make_open_client(monkeypatch) -> tuple[TestClient, object]:
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    app = asgi_app.create_fastapi_app()
    return TestClient(app, base_url="http://127.0.0.1:46046"), app


def test_phase2b_routes_registered_in_openapi_without_duplicate_warnings(monkeypatch):
    _, app = _make_open_client(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        schema = app.openapi()
    dup_warnings = [w for w in caught if "Duplicate Operation ID" in str(w.message)]
    assert not dup_warnings, f"Unexpected OpenAPI duplicate warnings: {dup_warnings}"

    paths = set(schema["paths"].keys())
    expected = {
        "/api/status",
        "/api/storage",
        "/api/system/storage",
        "/api/storage/clean",
        "/api/system/storage/clean",
        "/api/proxy/test",
        "/api/system/proxy/test",
        "/api/members",
        "/api/subscriptions",
        "/api/subscriptions/sync",
        "/api/social/ig_session",
        "/api/accounts/verify",
        "/api/accounts/smart_parse",
        "/api/accounts/rename",
        "/api/test_push",
        "/api/system/test_push",
        "/api/qq_openid/status",
        "/api/qq_openid/start",
        "/api/qq_openid/stop",
        "/api/poll",
        "/api/system/poll",
        "/api/restart",
        "/api/system/restart",
        "/api/reload",
        "/api/config/schema",
        "/api/config/history",
    }
    missing = expected - paths
    assert not missing, f"Missing native OpenAPI paths: {missing}"


def test_async_hotspot_routes_never_call_asyncio_run_or_run_coroutine_threadsafe(monkeypatch):
    """全部异步热点路由在 FastAPI 下必须直接 await，禁止调用 asyncio.run 或 run_coroutine_threadsafe。"""
    client, _ = _make_open_client(monkeypatch)

    def _forbid(*_args, **_kwargs):
        raise AssertionError("Native FastAPI async route must NOT call asyncio.run / run_coroutine_threadsafe!")

    monkeypatch.setattr(asyncio, "run", _forbid)
    monkeypatch.setattr(asyncio, "run_coroutine_threadsafe", _forbid)

    # 1. /api/proxy/test
    async def _fake_probe(proxy_url: str) -> dict:
        return {"ok": True, "proxy": proxy_url or "(直连)", "results": [], "all_ok": True, "any_ok": True, "success_count": 0, "total_count": 0}

    monkeypatch.setattr("src.webui_modules.asgi_routes_admin.probe_proxy_targets_async", _fake_probe)
    r_proxy = client.post("/api/proxy/test", json={"proxy": ""})
    assert r_proxy.status_code == 200 and r_proxy.json()["ok"] is True

    # 2. /api/members
    async def _fake_members(account: str, _loader):
        return {"ok": True, "account": account, "members": []}, 200

    monkeypatch.setattr("src.webui_modules.asgi_routes_admin.fetch_members_payload_async", _fake_members)
    r_members = client.get("/api/members?account=nogi_main")
    assert r_members.status_code == 200 and r_members.json()["account"] == "nogi_main"

    # 3. /api/subscriptions/sync
    async def _fake_sync():
        return {"ok": True, "partial": False, "warnings": {}, "stats": {"nogi": 3}, "subscriptions": {}}, 200

    monkeypatch.setattr("src.webui_modules.asgi_routes_admin.sync_subscriptions_payload_async", _fake_sync)
    r_sync = client.post("/api/subscriptions/sync")
    assert r_sync.status_code == 200 and r_sync.json()["stats"] == {"nogi": 3}

    # 4. /api/accounts/verify
    async def _fake_verify(account: str):
        return True, f"verified:{account}", {"exp": 999}

    monkeypatch.setattr("src.config.credentials.verify_and_handshake_account", _fake_verify)
    r_verify = client.post("/api/accounts/verify", json={"account": "nogi_main"})
    assert r_verify.status_code == 200 and r_verify.json()["ok"] is True
    assert r_verify.json()["msg"] == "verified:nogi_main"

    # 5. /api/accounts/smart_parse
    async def _fake_parse(raw: str, account: str = ""):
        return {"token": "tok_test", "cookie": "", "refresh_token": "", "extracted": ["Token (API)"]}

    monkeypatch.setattr("src.webui_modules.asgi_routes_admin.smart_parse_credentials_text", _fake_parse)
    r_parse = client.post("/api/accounts/smart_parse", json={"raw": "Authorization: Bearer abcdef1234567890"})
    assert r_parse.status_code == 200 and r_parse.json()["token"] == "tok_test"

    # 6. /api/test_push via native async callback
    async def _fake_test_push_async(channel: str, target: str, text: str):
        return True, ""

    monkeypatch.setattr(webui, "_on_test_push_async_cb", _fake_test_push_async)
    r_push = client.post("/api/test_push", json={"channel": "napcat", "target": "123456", "text": "hello"})
    assert r_push.status_code == 200 and r_push.json()["ok"] is True

    # 7. /api/qq_openid/start & /stop via native async callback
    async def _fake_openid_async(action: str, app_id: str, secret: str, mode: str = "user"):
        return True, f"openid:{action}:{mode}"

    monkeypatch.setattr(webui, "_on_openid_async_cb", _fake_openid_async)
    r_oid_start = client.post(
        "/api/qq_openid/start",
        json={"app_id": "1001", "client_secret": "sec", "mode": "group"},
    )
    assert r_oid_start.status_code == 200 and r_oid_start.json()["message"] == "openid:start:group"

    r_oid_stop = client.post("/api/qq_openid/stop")
    assert r_oid_stop.status_code == 200 and r_oid_stop.json()["message"] == "openid:stop:user"


def test_app_sync_callbacks_refuse_same_loop_deadlock_and_async_callbacks_succeed(monkeypatch):
    """同事件循环误调同步回调必须立刻返回错误而非死锁；原生异步入口正常完成。"""
    monkeypatch.setattr(cfg, "ENABLE_TG_BOT", False)

    async def _run():
        curr_loop = asyncio.get_running_loop()
        ok_sync, err_sync = app_mod.handle_test_push("tg", "b1", "hi", loop=curr_loop)
        assert ok_sync is False and "同循环" in err_sync

        ok_oid_sync, err_oid_sync = app_mod.handle_openid_action("stop", "", "", loop=curr_loop)
        assert ok_oid_sync is False and "同循环" in err_oid_sync

        ok_async, err_async = await app_mod.handle_test_push_async("tg", "b1", "hi")
        assert ok_async is False and "TG 通道未启用" in err_async

    asyncio.run(_run())


def test_native_admin_routes_enforce_auth_and_support_head_and_controls(monkeypatch):
    client, _ = _make_open_client(monkeypatch)

    # Status GET + HEAD
    r_st = client.get("/api/status")
    assert r_st.status_code == 200 and r_st.json()["ok"] is True
    r_st_head = client.head("/api/status")
    assert r_st_head.status_code == 200 and r_st_head.content == b""

    # Poll control
    polled = []
    monkeypatch.setattr(webui, "_on_poll_cb", lambda: polled.append(1))
    r_poll = client.post("/api/poll")
    assert r_poll.status_code == 200 and polled == [1]

    # Auth enforcement check
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "phase2b-secret-token")
    assert client.get("/api/status").status_code == 401
    assert client.post("/api/proxy/test", json={"proxy": ""}).status_code == 401
    assert client.get("/api/status", headers={"X-Auth-Token": "phase2b-secret-token"}).status_code == 200
