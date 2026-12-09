"""Tests for Task 4: SecurityEnforcer rate limiting, scanner auto-ban, and ASGI middleware."""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi import Request
from fastapi.testclient import TestClient
import pytest

import src.auth as auth
import src.config.config as cfg
from src.security import reload_security_config
from src.security import store as sec_store
from src.webui_modules import asgi_app


@pytest.fixture(autouse=True)
def _isolate_security_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate auth/security DB, audit log, config, and enforcer singleton per test."""
    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "auth.db")
    monkeypatch.setattr(sec_store, "SECURITY_DB_PATH", tmp_path / "access_security.db")
    monkeypatch.setattr(cfg, "AUDIT_LOG_FILE", str(tmp_path / "audit.jsonl"))
    monkeypatch.delenv("SECURITY_DISABLE_ENFORCEMENT", raising=False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)

    sec_store.reset_store_for_tests(tmp_path / "access_security.db")
    reload_security_config(None)

    yield

    try:
        from src.security.limiter import reset_enforcer_for_tests

        reset_enforcer_for_tests(None)
    except ImportError:
        pass
    reload_security_config(None)
    sec_store.SECURITY_DB_PATH = None
    if sec_store._store is not None:
        sec_store._store.close()
        sec_store._store = None
        sec_store._last_default_path = None


def _read_audit_events(tmp_path: Path) -> list[dict]:
    audit_file = tmp_path / "audit.jsonl"
    if not audit_file.exists():
        return []
    return [
        json.loads(line)
        for line in audit_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_scanner_auto_ban_and_loopback_immunity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from src.security.limiter import SecurityEnforcer
    from src.security.store import SecurityStore

    enforcer = SecurityEnforcer(store=SecurityStore(tmp_path / "sec.db"))
    for p in ("/.env", "/.git/config", "/wp-login.php", "/phpmyadmin", "/xmlrpc.php"):
        enforcer.record_response("198.51.100.77", p, 404, is_authenticated=False)
    dec = enforcer.check_request("198.51.100.77", "/api/archive/home")
    assert dec.allowed is False and dec.status_code == 403 and dec.reason == "auto_ban"

    for i in range(50):
        enforcer.record_response("127.0.0.1", f"/.env?i={i}", 404, is_authenticated=False)
        enforcer.record_response("::1", f"/.git/HEAD?i={i}", 404, is_authenticated=False)
        enforcer.record_response("::ffff:127.0.0.1", f"/wp-admin?i={i}", 403, is_authenticated=False)
    assert enforcer.check_request("127.0.0.1", "/api/archive/home").allowed is True
    assert enforcer.check_request("::1", "/api/archive/home").allowed is True
    assert enforcer.check_request("::ffff:127.0.0.1", "/api/archive/home").allowed is True

    events = _read_audit_events(tmp_path)
    assert any(e["event"] == "security.auto_ban" and e["source_ip"] == "198.51.100.77" for e in events)
    assert not any(e["source_ip"] in ("127.0.0.1", "::1") for e in events)


def test_rate_limit_and_emergency_disable_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from src.security.limiter import SecurityEnforcer
    from src.security.store import SecurityStore

    enforcer = SecurityEnforcer(store=SecurityStore(tmp_path / "sec2.db"))
    base_ts = 1_700_000_000.0
    for _ in range(20):
        assert enforcer.check_request("198.51.100.88", "/api/auth/login", now=base_ts).allowed is True
    limited = enforcer.check_request("198.51.100.88", "/api/auth/login", now=base_ts + 5.0)
    assert limited.allowed is False and limited.status_code == 429 and limited.retry_after >= 1
    assert limited.reason == "rate_limit"

    events = _read_audit_events(tmp_path)
    assert any(
        e["event"] == "security.rate_limited"
        and e["outcome"] == "blocked"
        and e["source_ip"] == "198.51.100.88"
        for e in events
    )

    # Window recovers after 60s
    assert enforcer.check_request("198.51.100.88", "/api/auth/login", now=base_ts + 61.0).allowed is True

    # Trigger limit again, then bypass via emergency env var
    for _ in range(19):
        assert enforcer.check_request("198.51.100.88", "/api/auth/login", now=base_ts + 61.0).allowed is True
    assert enforcer.check_request("198.51.100.88", "/api/auth/login", now=base_ts + 62.0).allowed is False

    monkeypatch.setenv("SECURITY_DISABLE_ENFORCEMENT", "1")
    assert enforcer.is_enforcement_disabled() is True
    assert enforcer.check_request("198.51.100.88", "/api/auth/login", now=base_ts + 62.0).allowed is True


def test_404_scan_threshold_expiry_and_authenticated_immunity(tmp_path: Path):
    from src.security.limiter import SecurityEnforcer
    from src.security.store import SecurityStore

    store = SecurityStore(tmp_path / "sec3.db")
    enforcer = SecurityEnforcer(store=store)
    t0 = 1_700_000_000.0

    # Authenticated user is never auto-banned
    for i in range(40):
        res = enforcer.record_response(
            "198.51.100.99",
            f"/missing-{i}",
            404,
            is_authenticated=True,
            now=t0 + i,
        )
        assert res is None
    assert enforcer.check_request("198.51.100.99", "/api/archive/home", now=t0 + 41).allowed is True

    # 29 404/401s inside 120s do not ban; 30th triggers auto_ban for 1800s
    for i in range(29):
        status = 401 if i % 2 == 0 else 404
        res = enforcer.record_response(
            "198.51.100.50",
            f"/unknown/{i}",
            status,
            is_authenticated=False,
            user_agent="ScannerBot/1.0",
            now=t0 + i,
        )
        assert res is None
    assert enforcer.check_request("198.51.100.50", "/api/archive/home", now=t0 + 30).allowed is True

    ban_reason = enforcer.record_response(
        "198.51.100.50",
        "/unknown/30",
        404,
        is_authenticated=False,
        user_agent="ScannerBot/1.0",
        now=t0 + 30,
    )
    assert ban_reason
    blocked = enforcer.check_request("198.51.100.50", "/api/archive/home", now=t0 + 31)
    assert blocked.allowed is False and blocked.status_code == 403 and blocked.reason == "auto_ban"

    active_bans = store.list_active_bans(now=t0 + 31)
    assert len(active_bans) == 1 and active_bans[0]["ip"] == "198.51.100.50"

    # Ban expires after 1800s
    after_expiry = enforcer.check_request("198.51.100.50", "/api/archive/home", now=t0 + 30 + 1801)
    assert after_expiry.allowed is True


def test_allowlist_blocklist_cidrs_and_rate_limit_skip_paths(tmp_path: Path):
    from src.security.limiter import SecurityEnforcer
    from src.security.store import SecurityStore

    store = SecurityStore(tmp_path / "sec4.db")
    store.add_rule("198.51.100.0/24", "allow", note="trusted office")
    store.add_rule("203.0.113.0/24", "block", note="abusive subnet")
    enforcer = SecurityEnforcer(store=store)

    assert enforcer.is_allowlisted("198.51.100.42") is True
    assert enforcer.is_allowlisted("203.0.113.9") is False

    # Allowlisted IP bypasses auth rate limit and scanner auto-ban
    t0 = 1_700_000_000.0
    for i in range(30):
        assert enforcer.check_request("198.51.100.42", "/api/auth/login", now=t0).allowed is True
        assert enforcer.record_response("198.51.100.42", "/.env", 404, is_authenticated=False, now=t0 + i) is None
    assert enforcer.check_request("198.51.100.42", "/api/archive/home", now=t0 + 31).allowed is True

    # Blocklisted CIDR returns 403 and writes audit event
    blk = enforcer.check_request("203.0.113.9", "/api/archive/home", now=t0)
    assert blk.allowed is False and blk.status_code == 403 and blk.reason == "blocklist"

    # Skip paths are exempt from rate limiting
    for _ in range(300):
        assert enforcer.check_request("192.0.2.10", "/api/health/live", now=t0).allowed is True
        assert enforcer.check_request("192.0.2.10", "/api/logs/stream", now=t0).allowed is True
        assert enforcer.check_request("192.0.2.10", "/v2/assets/index.js", now=t0).allowed is True
        assert enforcer.check_request("192.0.2.10", "/static/app.js", now=t0).allowed is True
        assert enforcer.check_request("192.0.2.10", "/favicon.ico", now=t0).allowed is True

    # General /api/* limit (240/min) triggers on 241st request
    for _ in range(240):
        assert enforcer.check_request("192.0.2.20", "/api/archive/home", now=t0).allowed is True
    api_limited = enforcer.check_request("192.0.2.20", "/api/archive/home", now=t0 + 1)
    assert api_limited.allowed is False and api_limited.status_code == 429 and api_limited.retry_after >= 1


def test_reload_config_and_store_rebind_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from src.security.limiter import get_enforcer, reset_enforcer_for_tests

    db1 = tmp_path / "db1.db"
    db2 = tmp_path / "db2.db"
    s1 = sec_store.reset_store_for_tests(db1)
    s1.add_rule("203.0.113.55", "block")
    e1 = reset_enforcer_for_tests(None)
    assert e1.check_request("203.0.113.55", "/api/archive/home").allowed is False

    # reload_security_config updates rate limits immediately on loaded enforcer
    reload_security_config({"security": {"rate_limit": {"auth_per_minute": 2}}})
    assert e1.check_request("198.51.100.11", "/api/auth/refresh").allowed is True
    assert e1.check_request("198.51.100.11", "/api/auth/refresh").allowed is True
    assert e1.check_request("198.51.100.11", "/api/auth/refresh").status_code == 429

    # Switching store DB path auto-rebinds get_enforcer() with zero stale rules
    monkeypatch.setattr(sec_store, "SECURITY_DB_PATH", db2)
    e2 = get_enforcer()
    assert e2 is not e1
    assert e2.check_request("203.0.113.55", "/api/archive/home").allowed is True


def test_asgi_middleware_enforcement_headers_and_auth_immunity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src.security.limiter import get_enforcer, reset_enforcer_for_tests

    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    store = sec_store.get_store()
    store.add_rule("203.0.113.99", "block", note="banned test ip")
    reset_enforcer_for_tests(None)

    app = asgi_app.create_fastapi_app()

    @app.get("/api/_test_ip_probe")
    def _ip_probe(request: Request):
        info = getattr(request.state, "client_ip_info", None)
        return {"ok": True, "ip": info.ip if info else None}

    @app.post("/api/auth/login")
    def _dummy_login():
        return {"ok": True}

    # Ensure test routes run before catch-all fallback
    app.router.routes.insert(0, app.router.routes.pop())
    app.router.routes.insert(0, app.router.routes.pop())

    # 1. Resolved IP stored in request.state.client_ip_info
    client_ok = TestClient(app, base_url="http://127.0.0.1:46046", client=("198.51.100.10", 12345))
    r_ok = client_ok.get("/api/_test_ip_probe")
    assert r_ok.status_code == 200
    assert r_ok.json() == {"ok": True, "ip": "198.51.100.10"}

    # 2. Manual blocklist -> 403 JSON with Server + X-Request-Id
    client_blk = TestClient(app, base_url="http://127.0.0.1:46046", client=("203.0.113.99", 12345))
    r_blk = client_blk.get("/api/_test_ip_probe")
    assert r_blk.status_code == 403
    assert r_blk.json() == {"ok": False, "errors": ["访问受限"]}
    assert r_blk.headers.get("server") == "SakamichiWebUI/1.0"
    assert r_blk.headers.get("x-request-id")

    # 3. Auth route rate limit -> 429 JSON with Retry-After + Server + X-Request-Id
    client_rl = TestClient(app, base_url="http://127.0.0.1:46046", client=("198.51.100.20", 12345))
    for _ in range(20):
        resp = client_rl.post("/api/auth/login")
        assert resp.status_code == 200
    r_rl = client_rl.post("/api/auth/login")
    assert r_rl.status_code == 429
    assert r_rl.json() == {"ok": False, "errors": ["请求过于频繁，请稍后再试"]}
    assert int(r_rl.headers.get("retry-after", "0")) >= 1
    assert r_rl.headers.get("server") == "SakamichiWebUI/1.0"
    assert r_rl.headers.get("x-request-id")

    # 4. Unauthenticated probe scanner auto-ban via ASGI middleware
    client_scan = TestClient(app, base_url="http://127.0.0.1:46046", client=("198.51.100.30", 12345))
    for probe_path in ("/.env", "/.git/config", "/wp-login.php", "/phpmyadmin", "/xmlrpc.php"):
        client_scan.get(probe_path)
    r_banned = client_scan.get("/api/_test_ip_probe")
    assert r_banned.status_code == 403
    assert r_banned.json() == {"ok": False, "errors": ["访问受限"]}
    assert r_banned.headers.get("x-request-id")

    # 5. In-memory session cookie immunity (without touching auth.db)
    token = "mem-only-test-session-token"
    with auth._lock:
        auth._sessions[token] = {
            "username": "admin",
            "role": "admin",
            "expires_at": time.time() + 3600,
        }
    try:
        client_sess = TestClient(
            app,
            base_url="http://127.0.0.1:46046",
            client=("198.51.100.31", 12345),
            headers={"Cookie": f"sakamichi_session={token}"},
        )
        for probe_path in ("/.env", "/.git/config", "/wp-login.php", "/phpmyadmin", "/xmlrpc.php"):
            client_sess.get(probe_path)
        assert client_sess.get("/api/_test_ip_probe").status_code == 200
    finally:
        with auth._lock:
            auth._sessions.pop(token, None)

    # 6. WEB_ADMIN_TOKEN header immunity
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "secret-admin-tok")
    client_tok = TestClient(
        app,
        base_url="http://127.0.0.1:46046",
        client=("198.51.100.32", 12345),
        headers={"X-Auth-Token": "secret-admin-tok"},
    )
    for probe_path in ("/.env", "/.git/config", "/wp-login.php", "/phpmyadmin", "/xmlrpc.php"):
        client_tok.get(probe_path)
    assert client_tok.get("/api/_test_ip_probe").status_code == 200

    # 7. Loopback immunity through ASGI middleware
    client_lo = TestClient(app, base_url="http://127.0.0.1:46046", client=("127.0.0.1", 12345))
    for _ in range(10):
        client_lo.get("/.env")
    assert client_lo.get("/api/_test_ip_probe").status_code == 200
    assert get_enforcer().check_request("127.0.0.1", "/api/_test_ip_probe").allowed is True
