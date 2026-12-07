"""tests/test_logging_observability.py — 日志可定位性加固专项测试。"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
import time

from fastapi.testclient import TestClient
import httpx

from src import logger as app_logger
from src import webui
import src.config.config as cfg
from src.platforms.qq_official_client import QQOfficialClient
from src.webui_modules import asgi_app


def _reset_file_loggers() -> None:
    for name in ("error", "system", "response"):
        lg = logging.getLogger(name)
        for h in list(lg.handlers):
            h.close()
            lg.removeHandler(h)


def test_log_all_exc_origin_redacted_traceback_and_total_stats(tmp_path: Path, monkeypatch):
    err_file = tmp_path / "error_debug.log"
    sys_file = tmp_path / "system_info.log"
    resp_file = tmp_path / "response_debug.log"
    monkeypatch.setattr(cfg, "ERROR_LOG_FILE", str(err_file))
    monkeypatch.setattr(cfg, "SYSTEM_LOG_FILE", str(sys_file))
    monkeypatch.setattr(cfg, "RESPONSE_LOG_FILE", str(resp_file))

    _reset_file_loggers()
    app_logger.init_loggers()
    try:
        before_stats = app_logger.get_log_stats()
        assert "total" in before_stats
        assert before_stats["total"] == before_stats["seq"]

        marker = f"obs-exc-{time.time_ns()}"
        try:
            raise RuntimeError(f"{marker} Bearer secret_tok_999")
        except RuntimeError as exc:
            app_logger.log_exception(f"boom {marker}", exc, module="napcat")

        for name in ("error", "system"):
            for h in logging.getLogger(name).handlers:
                h.flush()

        after_stats = app_logger.get_log_stats()
        assert after_stats["total"] >= before_stats["total"] + 1

        issues, _ = app_logger.get_recent_issues()
        matched = [e for e in issues if marker in e["text"]]
        assert len(matched) == 1
        assert "[napcat]" in matched[0]["text"]
        assert "at " in matched[0]["text"] and "test_logging_observability.py" in matched[0]["text"]
        assert "secret_tok_999" not in matched[0]["text"]

        err_text = err_file.read_text(encoding="utf-8")
        assert "Traceback (most recent call last):" in err_text
        assert marker in err_text
        assert "secret_tok_999" not in err_text
        assert "Bearer ***HIDDEN***" in err_text
    finally:
        _reset_file_loggers()


def test_stdlib_bridge_preserves_module_name_and_exc_traceback(tmp_path: Path, monkeypatch):
    err_file = tmp_path / "error_debug.log"
    sys_file = tmp_path / "system_info.log"
    resp_file = tmp_path / "response_debug.log"
    monkeypatch.setattr(cfg, "ERROR_LOG_FILE", str(err_file))
    monkeypatch.setattr(cfg, "SYSTEM_LOG_FILE", str(sys_file))
    monkeypatch.setattr(cfg, "RESPONSE_LOG_FILE", str(resp_file))

    _reset_file_loggers()
    app_logger.init_loggers()
    try:
        marker = f"stdlib-exc-{time.time_ns()}"
        lg = logging.getLogger("src.webui_modules.archive_handlers")
        try:
            raise ValueError(marker)
        except ValueError:
            lg.exception("archive failed %s", marker)

        for h in logging.getLogger("error").handlers:
            h.flush()

        issues, _ = app_logger.get_recent_issues()
        matched = [e for e in issues if marker in e["text"]]
        assert matched
        assert "[archive_handlers]" in matched[-1]["text"]
        assert "at " in matched[-1]["text"]

        err_text = err_file.read_text(encoding="utf-8")
        assert "Traceback (most recent call last):" in err_text
        assert f"ValueError: {marker}" in err_text
    finally:
        _reset_file_loggers()


def test_consecutive_duplicate_issues_fold_in_issues_ring():
    distinct = f"distinct-root-cause-{time.time_ns()}"
    repeated = f"repeated-storm-warn-{time.time_ns()}"

    app_logger.log_all(distinct, is_error=True)
    for _ in range(5):
        app_logger.log_all(repeated, is_warning=True)

    issues, _ = app_logger.get_recent_issues()
    rep_items = [e for e in issues if e["text"] == repeated]
    assert len(rep_items) == 1
    assert rep_items[0].get("count") == 5
    # Distinct root cause must remain preserved
    assert any(distinct in e["text"] for e in issues)


def test_asgi_unhandled_exception_logs_method_path_req_id_and_origin(monkeypatch):
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)

    app = asgi_app.create_fastapi_app()
    marker = f"asgi-500-probe-{time.time_ns()}"

    @app.get("/api/_test_boom_obs")
    def _boom():
        raise KeyError(marker)

    # Move newly added test route before catch-all fallback route
    app.router.routes.insert(0, app.router.routes.pop())

    client = TestClient(app, base_url="http://127.0.0.1:46046", raise_server_exceptions=False)
    resp = client.get("/api/_test_boom_obs")
    assert resp.status_code == 500
    assert resp.json()["ok"] is False

    issues, _ = app_logger.get_recent_issues()
    matched = [e for e in issues if marker in e["text"]]
    assert len(matched) == 1
    line = matched[0]["text"]
    assert "[webui]" in line
    assert "GET /api/_test_boom_obs" in line
    assert "req=" in line
    assert "KeyError" in line
    assert "at " in line


def test_asgi_logs_slow_api_requests_and_explicit_500(monkeypatch):
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    monkeypatch.setattr(asgi_app, "_SLOW_REQUEST_THRESHOLD_MS", 20.0)

    app = asgi_app.create_fastapi_app()

    @app.get("/api/_test_slow_obs")
    def _slow():
        time.sleep(0.05)
        return {"ok": True}

    app.router.routes.insert(0, app.router.routes.pop())

    client = TestClient(app, base_url="http://127.0.0.1:46046")
    resp = client.get("/api/_test_slow_obs")
    assert resp.status_code == 200

    issues, _ = app_logger.get_recent_issues()
    assert any("慢请求" in e["text"] and "GET /api/_test_slow_obs" in e["text"] for e in issues)


def test_qq_official_url_upload_fallback_level_is_debug_not_error(monkeypatch):
    bot = QQOfficialClient(app_id="app1", client_secret="sec1", name="bot_obs")

    async def _fake_post_400(url, payload, **kwargs):
        return httpx.Response(400, json={"code": 850027, "message": "url fetch rejected"})

    async def _fake_post_200_empty(url, payload, **kwargs):
        return httpx.Response(200, json={"code": 0})

    recorded: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        "src.platforms.qq_official_client.log_all",
        lambda msg, **kw: recorded.append((msg, kw)),
    )

    monkeypatch.setattr(bot, "_post_json", _fake_post_400)
    fi, safe_fb = asyncio.run(
        bot._upload_media_via_url(
            "image", "https://example.com/a.jpg", scope="users", target_openid="u1", filename="a.jpg",
        )
    )
    assert fi is None and safe_fb is True
    assert recorded[-1][1].get("is_debug") is True
    assert recorded[-1][1].get("is_error") is False

    monkeypatch.setattr(bot, "_post_json", _fake_post_200_empty)
    fi2, safe_fb2 = asyncio.run(
        bot._upload_media_via_url(
            "image", "https://example.com/b.jpg", scope="users", target_openid="u1", filename="b.jpg",
        )
    )
    assert fi2 is None and safe_fb2 is False
    assert recorded[-1][1].get("is_error") is True
    assert recorded[-1][1].get("is_debug") is False
