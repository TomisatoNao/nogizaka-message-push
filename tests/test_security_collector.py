"""Tests for Task 6: Async batched access collector, noise suppression, and ASGI integration."""
from __future__ import annotations

import sys
import time
import types
from pathlib import Path

from fastapi import Request
from fastapi.testclient import TestClient
import pytest

import src.auth as auth
import src.config.config as cfg
from src import webui
from src.security import reload_security_config
from src.security import store as sec_store
from src.security.limiter import reset_enforcer_for_tests
from src.webui_modules import asgi_app


@pytest.fixture(autouse=True)
def _isolate_security_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate auth/security DB, audit log, config, enforcer, and collector per test."""
    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "auth.db")
    monkeypatch.setattr(auth, "_auth_conn", None)
    monkeypatch.setattr(auth, "_sessions", {})
    monkeypatch.setattr(auth, "_sessions_loaded_from_db", False)
    auth._failures.clear()
    auth._locked_until.clear()

    try:
        from src.security.collector import reset_collector_for_tests

        reset_collector_for_tests(None)
    except ImportError:
        pass

    monkeypatch.setattr(sec_store, "SECURITY_DB_PATH", tmp_path / "access_security.db")
    monkeypatch.setattr(cfg, "AUDIT_LOG_FILE", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(cfg, "AUTH_ENABLED", True)
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.delenv("SECURITY_DISABLE_ENFORCEMENT", raising=False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)

    sec_store.reset_store_for_tests(tmp_path / "access_security.db")
    reload_security_config(None)
    reset_enforcer_for_tests(None)

    yield

    try:
        from src.security.collector import reset_collector_for_tests

        reset_collector_for_tests(None)
    except ImportError:
        pass
    reset_enforcer_for_tests(None)
    reload_security_config(None)
    sec_store.SECURITY_DB_PATH = None
    if sec_store._store is not None:
        sec_store._store.close()
        sec_store._store = None
        sec_store._last_default_path = None
    if auth._auth_conn is not None:
        auth._auth_conn.close()
        auth._auth_conn = None


def test_noise_skip_and_media_folding(tmp_path: Path):
    from src.security.collector import AccessCollector
    from src.security.store import SecurityStore

    store = SecurityStore(tmp_path / "sec.db")
    c = AccessCollector(store=store)

    # Completely ignored endpoints / methods
    assert c.enqueue({"raw_path": "/api/health/status", "method": "GET", "status": 200}) is False
    assert c.enqueue({"raw_path": "/api/health", "method": "GET", "status": 200}) is False
    assert c.enqueue({"raw_path": "/api/logs/stream", "method": "GET", "status": 200}) is False
    assert c.enqueue({"raw_path": "/v2/assets/app.js", "method": "GET", "status": 200}) is False
    assert c.enqueue({"raw_path": "/static/main.css", "method": "GET", "status": 200}) is False
    assert c.enqueue({"raw_path": "/favicon.ico", "method": "GET", "status": 200}) is False
    assert c.enqueue({"raw_path": "/robots.txt", "method": "GET", "status": 200}) is False
    assert c.enqueue({"raw_path": "/api/archive/home", "method": "OPTIONS", "status": 204}) is False

    # Media stream requests are folded: no access_events detail, pv=0, bytes_sent accumulated
    for media_path in (
        "/api/archive/media/123",
        "/api/archive/blog_media/456",
        "/media/video.mp4",
        "/blog_media/pic.jpg",
        "/avatar/1.png",
        "/api/archive/avatar/2.png",
        "/api/social/media/3.jpg",
    ):
        assert c.enqueue(
            {
                "raw_path": media_path,
                "method": "GET",
                "status": 206,
                "ip": "198.51.100.1",
                "bytes_sent": 1024,
                "latency_ms": 5.0,
            }
        ) is True

    flushed = c.flush_now()
    assert flushed == 7
    assert store.query_visitors(page=1, limit=50)["total"] == 0
    assert store.query_today_summary()["pv"] == 0
    assert store.query_today_summary()["uv"] == 0
    overview = store.query_overview(1)
    assert overview["summary"]["bytes_sent"] == 7 * 1024
    store.close()


def test_queue_overflow_and_blocked_sampling(tmp_path: Path):
    from src.security.collector import AccessCollector
    from src.security.store import SecurityStore

    store = SecurityStore(tmp_path / "sec2.db")
    c = AccessCollector(store=store)
    for i in range(4200):
        c.enqueue(
            {
                "raw_path": f"/p/{i}",
                "method": "GET",
                "status": 200,
                "ip": f"198.51.100.{i % 200}",
                "bytes_sent": 10,
                "latency_ms": 1.0,
            }
        )
    stats_before = c.stats()
    assert stats_before["queue_size"] == 4096
    assert stats_before["dropped_events_total"] == 4200 - 4096
    flushed = c.flush_now()
    assert flushed == 4096
    assert c.stats()["flushed_events_total"] == 4096
    assert c.stats()["queue_size"] == 0

    t0 = time.time()
    for i in range(10):
        c.enqueue(
            {
                "ts": t0 + i * 0.1,
                "raw_path": "/.env",
                "method": "GET",
                "status": 403,
                "ip": "198.51.100.9",
                "blocked_reason": "auto_ban",
                "bytes_sent": 40,
                "latency_ms": 0.5,
            }
        )
    c.flush_now()
    assert store.query_visitors(page=1, limit=50, ip="198.51.100.9", blocked_only=True)["total"] == 1
    assert store.query_today_summary()["blocked"] == 10

    # Rate-limited events increment both blocked_count and rate_limited_count, and emit new sample after 60s
    for i in range(3):
        c.enqueue(
            {
                "ts": t0 + i,
                "raw_path": "/api/auth/login",
                "method": "POST",
                "status": 429,
                "ip": "198.51.100.9",
                "blocked_reason": "rate_limit",
                "bytes_sent": 50,
                "latency_ms": 0.3,
            }
        )
    c.enqueue(
        {
            "ts": t0 + 65.0,
            "raw_path": "/api/auth/login",
            "method": "POST",
            "status": 429,
            "ip": "198.51.100.9",
            "blocked_reason": "rate_limit",
            "bytes_sent": 50,
            "latency_ms": 0.3,
        }
    )
    c.flush_now()
    assert store.query_visitors(page=1, limit=50, ip="198.51.100.9", blocked_only=True)["total"] == 3
    ov = store.query_overview(1)
    assert ov["summary"]["blocked_count"] == 14
    assert ov["summary"]["rate_limited_count"] == 4
    store.close()


def test_query_param_redaction_preserves_member():
    from src.security.collector import classify_path, parse_user_agent, sanitize_raw_path

    sanitized = sanitize_raw_path(
        "/api/archive/search?token=secret123&api_key=xyz&access_token=at99&refresh_token=rt88"
        "&key=k77&secret=s66&password=pw55&auth=a44&member=%E5%86%A8%E9%87%8C%E5%A5%88%E5%A4%AE"
    )
    for leaked in ("secret123", "xyz", "at99", "rt88", "k77", "s66", "pw55", "a44"):
        assert leaked not in sanitized
    assert "token=%2A%2A%2A" in sanitized or "token=***" in sanitized
    assert "api_key=%2A%2A%2A" in sanitized or "api_key=***" in sanitized

    group, module, member = classify_path("/api/archive/messages?member=冨里奈央")
    assert group == "/api/archive/messages"
    assert module == "messages"
    assert member == "冨里奈央"

    # Author param & 64-char truncation
    long_name = "  " + ("あ" * 80) + "  "
    _, mod_b, mem_b = classify_path(f"/api/archive/blogs?author={long_name}")
    assert mod_b == "blogs"
    assert len(mem_b) == 64

    # All module classifications
    assert classify_path("/")[1] == "home"
    assert classify_path("/index.html")[1] == "home"
    assert classify_path("/v2/archive")[1] == "home"
    assert classify_path("/archive")[1] == "home"
    assert classify_path("/api/archive/home")[1] == "home"
    assert classify_path("/api/archive/members")[1] == "home"
    assert classify_path("/api/archive/months")[1] == "home"
    assert classify_path("/api/archive/calendar")[1] == "messages"
    assert classify_path("/api/archive/message/star")[1] == "messages"
    assert classify_path("/v2/archive/messages")[1] == "messages"
    assert classify_path("/api/archive/blog_detail")[1] == "blogs"
    assert classify_path("/v2/archive/blogs")[1] == "blogs"
    assert classify_path("/api/archive/gallery/items")[1] == "gallery"
    assert classify_path("/v2/archive/gallery")[1] == "gallery"
    assert classify_path("/api/archive/letters")[1] == "letters"
    assert classify_path("/api/archive/search?q=test")[1] == "search"
    assert classify_path("/v2/admin/security")[1] == "admin"
    assert classify_path("/api/config")[1] == "admin"
    assert classify_path("/api/security/overview")[1] == "admin"
    assert classify_path("/api/ai/presets")[1] == "admin"
    assert classify_path("/api/ai/providers/models")[1] == "admin"
    assert classify_path("/api/users")[1] == "admin"
    assert classify_path("/api/reload")[1] == "admin"
    assert classify_path("/api/archive/tasks/t1")[1] == "admin"
    assert classify_path("/api/archive/integrity")[1] == "admin"
    assert classify_path("/api/archive/blogs/purge_local_images")[1] == "admin"
    assert classify_path("/api/auth/login")[1] == "auth"
    assert classify_path("/v2/login")[1] == "auth"
    assert classify_path("/unknown/route")[1] == "other"

    from src.security.collector import _is_ignored_path

    assert _is_ignored_path("/v2/themes/hinata-sky/tokens.css") is True

    # UA parsing
    assert parse_user_agent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0 Safari/537.36") == (
        "Chrome",
        "desktop",
    )
    assert parse_user_agent("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1") == (
        "Safari",
        "mobile",
    )
    assert parse_user_agent("Mozilla/5.0 (Windows NT 10.0) Edg/124.0.0.0 Chrome/124.0.0.0 Safari/537.36") == (
        "Edge",
        "desktop",
    )
    assert parse_user_agent("Mozilla/5.0 Firefox/125.0") == ("Firefox", "desktop")
    assert parse_user_agent("curl/8.6.0") == ("Curl", "bot")
    assert parse_user_agent("Googlebot/2.1 (+http://www.google.com/bot.html)") == ("Bot", "bot")


def test_analytics_disabled_skips_collection(tmp_path: Path):
    from src.security.collector import AccessCollector
    from src.security.store import SecurityStore

    store = SecurityStore(tmp_path / "sec_off.db")
    c = AccessCollector(store=store)
    reload_security_config({"analytics_enabled": False})

    assert c.enqueue({"raw_path": "/api/archive/home", "method": "GET", "status": 200, "ip": "198.51.100.2"}) is False
    assert c.flush_now() == 0
    assert store.query_visitors(page=1, limit=50)["total"] == 0
    store.close()


def test_background_writer_lifecycle_start_and_shutdown(tmp_path: Path):
    from src.security.collector import AccessCollector
    from src.security.store import SecurityStore

    store = SecurityStore(tmp_path / "sec_bg.db")
    c = AccessCollector(store=store, flush_interval=30.0, batch_size=100)
    c.start()
    for i in range(5):
        assert c.enqueue(
            {
                "raw_path": f"/api/archive/messages?member=中西アルノ&p={i}",
                "method": "GET",
                "status": 200,
                "ip": "198.51.100.50",
                "bytes_sent": 120,
                "latency_ms": 3.0,
            }
        ) is True

    # Shutdown drains queue immediately without waiting 30s
    c.shutdown(timeout=2.0)
    assert c.stats()["queue_size"] == 0
    assert c.stats()["flushed_events_total"] == 5
    assert store.query_visitors(page=1, limit=50)["total"] == 5
    assert store.query_today_summary()["pv"] == 5
    assert store.query_today_summary()["uv"] == 1
    store.close()


def test_optional_lazy_geoip_hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from src.security.collector import AccessCollector
    from src.security.store import SecurityStore

    store = SecurityStore(tmp_path / "sec_geo.db")
    c = AccessCollector(store=store)

    # Without src.security.geoip -> safe empty fallback
    c.enqueue({"raw_path": "/api/archive/home", "method": "GET", "status": 200, "ip": "198.51.100.60", "bytes_sent": 64, "latency_ms": 2.0})
    c.flush_now()
    row0 = store.query_visitors(page=1, limit=10, ip="198.51.100.60")["items"][0]
    assert row0["geo_label"] == ""

    # With stub src.security.geoip -> populates geo fields & geo_daily_stats
    stub_geoip = types.ModuleType("src.security.geoip")
    setattr(
        stub_geoip,
        "lookup_ip",
        lambda ip: {
            "country": "日本",
            "province": "東京都",
            "city": "渋谷区",
            "isp": "KDDI",
            "label": "日本 東京都 渋谷区",
        },
    )
    monkeypatch.setitem(sys.modules, "src.security.geoip", stub_geoip)

    c.enqueue({"raw_path": "/api/archive/home", "method": "GET", "status": 200, "ip": "198.51.100.61", "bytes_sent": 64, "latency_ms": 2.0})
    c.flush_now()
    row1 = store.query_visitors(page=1, limit=10, ip="198.51.100.61")["items"][0]
    assert row1["geo_label"] == "日本 東京都 渋谷区"
    assert row1["geo_country"] == "日本"
    ov = store.query_overview(1)
    assert ov["summary"]["unique_regions"] == 1
    assert ov["geo_top"][0]["geo_city"] == "渋谷区"
    store.close()


def test_asgi_middleware_lifespan_and_security_api_integration(tmp_path: Path):
    from src.security.collector import get_collector
    from src.security.limiter import get_enforcer

    store = sec_store.get_store()
    store.add_rule("203.0.113.99", "block", note="blocked visitor")
    get_enforcer().reload_rules()

    app = asgi_app.create_fastapi_app()

    @app.get("/api/archive/messages")
    def _probe_messages(request: Request):
        return {"ok": True, "member": request.query_params.get("member", "")}

    @app.get("/api/archive/media/clip.mp4")
    def _probe_media():
        return b"0123456789"

    # Insert test routes ahead of SPA catch-all
    app.router.routes.insert(0, app.router.routes.pop())
    app.router.routes.insert(0, app.router.routes.pop())

    # Pre-populate in-memory sessions ONLY (do NOT create auth.db)
    admin_tok = "mem-admin-tok"
    viewer_tok = "mem-viewer-tok"
    with auth._lock:
        auth._sessions[admin_tok] = {
            "username": "admin_mem",
            "role": "admin",
            "expires_at": time.time() + 3600,
        }
        auth._sessions[viewer_tok] = {
            "username": "viewer_mem",
            "role": "viewer",
            "expires_at": time.time() + 3600,
        }

    try:
        with TestClient(app, base_url="http://127.0.0.1:46046", client=("198.51.100.10", 50000)) as anon_client:
            # 1. Normal archive request with sensitive token + member
            r1 = anon_client.get(
                "/api/archive/messages?token=secret_val&member=%E5%86%A8%E9%87%8C%E5%A5%88%E5%A4%AE",
                headers={"User-Agent": "Mozilla/5.0 Chrome/124.0.0.0 Safari/537.36"},
            )
            assert r1.status_code == 200

            # 2. Media request (folded, bytes_sent counted, not in access_events)
            r_media = anon_client.get("/api/archive/media/clip.mp4")
            assert r_media.status_code == 200

            # 3. Authenticated viewer via in-memory session (zero auth.db touch)
            r_viewer = anon_client.get(
                "/api/archive/messages?member=井上和",
                headers={"Cookie": f"sakamichi_session={viewer_tok}"},
            )
            assert r_viewer.status_code == 200
            assert not auth.AUTH_DB_PATH.exists()

            # 4. Blocked IP -> 403 blocklist
            blk_client = TestClient(app, base_url="http://127.0.0.1:46046", client=("203.0.113.99", 50001))
            r_blk = blk_client.get("/api/archive/messages")
            assert r_blk.status_code == 403

            # 5. Host rejected -> 403 host_rejected
            bad_host_client = TestClient(
                app,
                base_url="http://evil.example.com:46046",
                client=("198.51.100.77", 50002),
            )
            r_host = bad_host_client.get("/api/archive/messages")
            assert r_host.status_code == 403

            # Flush collector synchronously, then inspect via /api/security/* as in-memory admin
            collector = get_collector()
            assert collector.flush_now() >= 5

            admin_client = TestClient(
                app,
                base_url="http://127.0.0.1:46046",
                client=("127.0.0.1", 50003),
                headers={"Cookie": f"sakamichi_session={admin_tok}"},
            )
            ov_resp = admin_client.get("/api/security/overview?days=1")
            assert ov_resp.status_code == 200, ov_resp.text
            ov = ov_resp.json()
            assert ov["ok"] is True
            assert ov["summary"]["pv"] == 2
            assert ov["summary"]["uv"] == 1
            assert ov["summary"]["blocked_count"] == 2
            assert ov["summary"]["bytes_sent"] > 0

            vis_resp = admin_client.get("/api/security/visitors?page=1&limit=50")
            assert vis_resp.status_code == 200, vis_resp.text
            items = vis_resp.json()["items"]
            assert any(
                it["actor"] == "viewer_mem" and it["role"] == "viewer" and it["member_name"] == "井上和"
                for it in items
            )
            assert any(
                "secret_val" not in it["raw_path"] and it["member_name"] == "冨里奈央"
                for it in items
            )
            assert any(it["ip"] == "203.0.113.99" and it["blocked_reason"] == "blocklist" for it in items)
            assert any(it["ip"] == "198.51.100.77" and it["blocked_reason"] == "host_rejected" for it in items)
            assert not any("/api/archive/media/" in it["raw_path"] for it in items)
    finally:
        with auth._lock:
            auth._sessions.pop(admin_tok, None)
            auth._sessions.pop(viewer_tok, None)
