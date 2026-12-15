"""tests/test_phase2a_logging_and_native.py — NapCat 跨循环污染修复、日志体系健全化与阶段 2A 原生路由测试。"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
import threading
import time

from fastapi.testclient import TestClient
import httpx

from src import logger as app_logger
from src import webui
import src.config.config as cfg
from src.platforms import qq_official, qq_official_media
from src.platforms.qq_official_client import QQOfficialClient
from src.webui_modules import asgi_app


def test_qq_official_client_does_not_reuse_main_loop_client_in_different_event_loop(monkeypatch):
    """跨事件循环（如社媒线程 asyncio.run）绝不能复用主循环注入的 qq_client。"""
    main_client_calls: list[str] = []
    temp_client_calls: list[str] = []

    class _FakeMainClient:
        is_closed = False

        async def post(self, url, **kwargs):
            main_client_calls.append(url)
            return httpx.Response(200, json={"ok": True})

    class _FakeTempAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            temp_client_calls.append(url)
            return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(httpx, "AsyncClient", _FakeTempAsyncClient)

    bot = QQOfficialClient(app_id="app1", client_secret="sec1", name="bot1")

    async def _init_and_call_on_main_loop():
        bot.initialize(_FakeMainClient())  # type: ignore[arg-type]
        resp = await bot._safe_post("https://api.sgroup.qq.com/test-main", {"a": 1})
        assert resp.status_code == 200

    asyncio.run(_init_and_call_on_main_loop())
    assert main_client_calls == ["https://api.sgroup.qq.com/test-main"]
    assert temp_client_calls == []

    # Simulate SocialService worker thread calling _safe_post inside a brand-new asyncio.run() loop
    worker_errors: list[Exception] = []

    def _worker():
        try:
            resp = asyncio.run(bot._safe_post("https://api.sgroup.qq.com/test-worker", {"b": 2}))
            assert resp.status_code == 200
        except Exception as exc:
            worker_errors.append(exc)

    t = threading.Thread(target=_worker)
    t.start()
    t.join(timeout=5)
    assert not worker_errors
    # Main loop's client MUST NOT have been touched from the worker's temporary loop!
    assert main_client_calls == ["https://api.sgroup.qq.com/test-main"]
    assert temp_client_calls == ["https://api.sgroup.qq.com/test-worker"]


def test_qq_official_reload_from_webui_thread_preserves_client_loop(monkeypatch):
    """从 WebUI 线程热重载 qq_official 后，新 Bot 必须继承主循环 _client_loop，不得丢失。"""
    monkeypatch.setattr(
        cfg,
        "QQ_OFFICIAL_BOTS",
        [{"name": "b1", "app_id": "id1", "client_secret": "sec1", "target_openid": "u1"}],
    )

    class _DummyClient:
        is_closed = False

    captured_main_loop: list[asyncio.AbstractEventLoop] = []

    async def _init_on_main():
        captured_main_loop.append(asyncio.get_running_loop())
        qq_official.initialize(_DummyClient())  # type: ignore[arg-type]

    asyncio.run(_init_on_main())
    assert len(qq_official.get_bots()) == 1
    assert qq_official.get_bots()[0]._client_loop is captured_main_loop[0]

    # Reload from a plain non-asyncio thread (like WebUI config save)
    t = threading.Thread(target=qq_official.reload)
    t.start()
    t.join(timeout=5)

    reloaded = qq_official.get_bots()
    assert len(reloaded) == 1
    assert reloaded[0]._client_loop is captured_main_loop[0]


def test_qq_official_media_does_not_reuse_main_loop_client_in_different_event_loop():
    """qq_official_media 记录 _client_loop，避免跨 loop 复用主循环 qq_client。"""
    class _DummyClient:
        is_closed = False

    loops: list[asyncio.AbstractEventLoop] = []

    async def _init():
        loops.append(asyncio.get_running_loop())
        qq_official_media.initialize(_DummyClient())  # type: ignore[arg-type]
        assert qq_official_media._is_shared_client_usable() is True

    asyncio.run(_init())

    async def _other_loop():
        assert qq_official_media._is_shared_client_usable() is False

    asyncio.run(_other_loop())


def test_logger_writes_level_tags_mirrors_errors_and_preserves_issues_ring(tmp_path: Path, monkeypatch):
    err_file = tmp_path / "error.log"
    sys_file = tmp_path / "system_info.log"
    resp_file = tmp_path / "response.log"
    monkeypatch.setattr(cfg, "ERROR_LOG_FILE", str(err_file))
    monkeypatch.setattr(cfg, "SYSTEM_LOG_FILE", str(sys_file))
    monkeypatch.setattr(cfg, "RESPONSE_LOG_FILE", str(resp_file))

    # Reset loggers for isolated tmp_path handlers
    for name in ("error", "system", "response"):
        lg = logging.getLogger(name)
        for h in list(lg.handlers):
            h.close()
            lg.removeHandler(h)

    app_logger.init_loggers()
    try:
        assert logging.getLogger("error").propagate is False
        assert logging.getLogger("system").propagate is False
        assert logging.getLogger("response").propagate is False

        app_logger.log_all("phase2a-critical-boom", is_error=True)
        app_logger.log_all("phase2a-soft-warn", is_warning=True)
        app_logger.log_all("phase2a-normal-info")

        # Flood DEBUG entries beyond main ring size to confirm issues ring is protected
        for i in range(1100):
            app_logger.log_all(f"debug-flood-{i}", is_debug=True)

        # Flush handlers
        for name in ("error", "system"):
            for h in logging.getLogger(name).handlers:
                h.flush()

        err_text = err_file.read_text(encoding="utf-8")
        sys_text = sys_file.read_text(encoding="utf-8")
        assert "[ERROR]" in err_text and "phase2a-critical-boom" in err_text
        # Complete timeline: system_info.log MUST contain level tags AND mirrored ERRORs!
        assert "[ERROR]" in sys_text and "phase2a-critical-boom" in sys_text
        assert "[WARNING]" in sys_text and "phase2a-soft-warn" in sys_text
        assert "[INFO]" in sys_text and "phase2a-normal-info" in sys_text

        issues, _ = app_logger.get_recent_issues()
        issue_texts = [item["text"] for item in issues]
        assert any("phase2a-critical-boom" in t for t in issue_texts)
        assert any("phase2a-soft-warn" in t for t in issue_texts)

        stats = app_logger.get_log_stats()
        assert stats["error"] >= 1
        assert stats["warn"] >= 1
        assert stats["issues_buffered"] >= 2
    finally:
        for name in ("error", "system", "response"):
            lg = logging.getLogger(name)
            for h in list(lg.handlers):
                h.close()
                lg.removeHandler(h)


def test_logger_redacts_extra_secrets_and_bridges_stdlib_src_loggers():
    raw = (
        '{"client_secret":"sec_123","password":"pw_456","api_key":"ak_789"} '
        "X-Auth-Token: tok_abc Cookie: sakamichi_session=sess_xyz"
    )
    redacted = app_logger.redact_sensitive(raw)
    for secret in ("sec_123", "pw_456", "ak_789", "tok_abc", "sess_xyz"):
        assert secret not in redacted

    app_logger.install_stdlib_log_bridge()
    marker = f"archive-bridge-probe-{time.time_ns()}"
    logging.getLogger("src.webui_modules.archive_handlers").warning(marker)
    issues, _ = app_logger.get_recent_issues()
    assert any(marker in item["text"] for item in issues)


def test_logger_preserves_bearer_token_phrase_and_dedups_warning_icon(monkeypatch):
    assert "Bearer Token" in app_logger.redact_sensitive("API v2 未配置 Bearer Token")
    assert "Bearer ***HIDDEN***" == app_logger.redact_sensitive("Bearer secret_abc123")
    assert "Bearer ***HIDDEN***" == app_logger.redact_sensitive("Bearer token_999")

    emitted: list[str] = []

    def fake_log_all(msg: str, **_kwargs):
        emitted.append(str(msg))

    monkeypatch.setattr(app_logger, "log_all", fake_log_all)
    social_logger = logging.getLogger("social")
    old_handlers = list(social_logger.handlers)
    old_propagate = social_logger.propagate
    old_level = social_logger.level
    try:
        social_logger.handlers.clear()
        app_logger.install_stdlib_log_bridge()
        social_logger.setLevel(logging.INFO)
        social_logger.warning("[x] ⚠️ @demo 抓取失败")
        social_logger.warning("[x] 异常")
        assert len(emitted) == 2
        assert emitted[0].count("⚠️") == 1
        assert emitted[0] == "[x] ⚠️ @demo 抓取失败"
        assert emitted[1] == "⚠️ [x] 异常"
    finally:
        social_logger.handlers[:] = old_handlers
        social_logger.propagate = old_propagate
        social_logger.setLevel(old_level)


def test_fastapi_native_routes_health_diagnostics_logs_and_sse_stream(monkeypatch):
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(webui, "_on_poll_cb", None)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)

    app = asgi_app.create_fastapi_app()
    openapi_paths = set(app.openapi()["paths"].keys())
    # Native routes MUST be registered explicitly in OpenAPI (not just catch-all fallback)
    assert "/api/health" in openapi_paths
    assert "/api/health/status" in openapi_paths
    assert "/api/health/live" in openapi_paths
    assert "/api/route-diagnostics" in openapi_paths
    assert "/api/logs" in openapi_paths
    assert "/api/logs/stream" in openapi_paths

    client = TestClient(app, base_url="http://127.0.0.1:46046")

    # 1. Native health routes
    h = client.get("/api/health/live")
    assert h.status_code == 200 and h.json()["ok"] is True

    # 2. Native route-diagnostics GET & 405 Allow: GET
    diag_ok = client.get("/api/route-diagnostics")
    assert diag_ok.status_code == 200 and diag_ok.json()["ok"] is True
    diag_405 = client.post("/api/route-diagnostics")
    assert diag_405.status_code == 405
    assert diag_405.headers.get("allow") == "GET"
    assert diag_405.json()["ok"] is False

    # 3. Native /api/logs with source=issues, level, q filters
    needle = f"sse-needle-{time.time_ns()}"
    app_logger.log_all(f"{needle}-err", is_error=True)
    app_logger.log_all(f"{needle}-info")

    res_issues = client.get(f"/api/logs?source=issues&q={needle}")
    assert res_issues.status_code == 200
    body_issues = res_issues.json()
    assert body_issues["ok"] is True and body_issues["source"] == "issues"
    assert len(body_issues["entries"]) == 1
    assert f"{needle}-err" in body_issues["entries"][0]["text"]
    assert body_issues["entries"][0]["level"] == "ERROR"

    res_live_err = client.get(f"/api/logs?source=live&level=ERROR&q={needle}")
    assert res_live_err.status_code == 200
    body_live = res_live_err.json()
    assert len(body_live["entries"]) == 1
    assert "stats" in body_live

    # 4. Native SSE /api/logs/stream real-time delivery + clean unsubscribe
    # Use a real embedded Uvicorn server rather than TestClient.stream():
    # Starlette < 1.0 (installed on Python 3.10) buffers StreamingResponse until EOF
    # inside TestClient, which would deadlock any infinite SSE generator.
    monkeypatch.setenv("WEBUI_SERVER", "fastapi")
    srv = webui.start_webui(host="127.0.0.1", port=0)
    assert srv is not None
    try:
        port = srv.server_address[1]
        sse_marker = f"realtime-sse-{time.time_ns()}"
        before_subs = app_logger.subscriber_count()
        stop_emit = threading.Event()

        def _emit_after_subscribed():
            deadline = time.monotonic() + 4.0
            while not stop_emit.is_set() and time.monotonic() < deadline:
                if app_logger.subscriber_count() > before_subs:
                    app_logger.log_all(sse_marker, is_error=True)
                    return
                time.sleep(0.02)

        emitter = threading.Thread(target=_emit_after_subscribed, daemon=True)
        emitter.start()

        received: list[dict] = []
        with httpx.Client(timeout=5.0) as http_client:
            with http_client.stream(
                "GET",
                f"http://127.0.0.1:{port}/api/logs/stream?level=ERROR&q={sse_marker}",
            ) as resp:
                assert resp.status_code == 200
                assert "text/event-stream" in resp.headers.get("content-type", "")
                for line in resp.iter_lines():
                    if line.startswith("data: "):
                        payload = json.loads(line[len("data: "):])
                        received.append(payload)
                        if sse_marker in payload.get("text", ""):
                            break

        stop_emit.set()
        emitter.join(timeout=2)
        assert any(sse_marker in item.get("text", "") for item in received)

        # Wait briefly for Uvicorn disconnect cleanup and confirm zero leaked subscribers
        cleanup_deadline = time.monotonic() + 2.0
        while app_logger.subscriber_count() > before_subs and time.monotonic() < cleanup_deadline:
            time.sleep(0.02)
        assert app_logger.subscriber_count() == before_subs
    finally:
        srv.shutdown()
        srv.server_close()


def test_dockerfile_separates_playwright_install_from_full_requirements():
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text(encoding="utf-8")
    pw_idx = dockerfile.find("playwright install --with-deps chromium")
    req_idx = dockerfile.find("COPY requirements.txt")
    assert pw_idx != -1 and req_idx != -1
    assert pw_idx < req_idx, "Playwright browser layer should be cached before COPY requirements.txt"
