"""Tests for Task 5: Admin security & analytics API routes and OpenAPI schemas."""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

import src.auth as auth
import src.config.config as cfg
from src import webui
from src.security import reload_security_config
from src.security import store as sec_store
from src.security.limiter import get_enforcer, reset_enforcer_for_tests
from src.webui_modules import asgi_app
from src.webui_modules.asgi_schemas import (
    SecurityBansResponse,
    SecurityIpDiagnosticResponse,
    SecurityOverviewResponse,
    SecurityRulesResponse,
    SecurityVisitorsResponse,
)


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate auth DB, security DB, audit log, config, and enforcer per test."""
    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "auth.db")
    monkeypatch.setattr(auth, "_auth_conn", None)
    monkeypatch.setattr(auth, "_sessions", {})
    monkeypatch.setattr(auth, "_sessions_loaded_from_db", False)
    auth._failures.clear()
    auth._locked_until.clear()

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


def _read_audit_events(tmp_path: Path) -> list[dict]:
    audit_file = tmp_path / "audit.jsonl"
    if not audit_file.exists():
        return []
    return [
        json.loads(line)
        for line in audit_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _setup_users() -> None:
    ok_a, msg_a = auth.add_user("admin_sec", "AdminPass123!", "admin")
    ok_v, msg_v = auth.add_user("viewer_sec", "ViewerPass123!", "viewer")
    assert ok_a, msg_a
    assert ok_v, msg_v


def _login_client(app, username: str, password: str, *, headers: dict[str, str] | None = None) -> TestClient:
    client = TestClient(app, base_url="http://127.0.0.1:46046", client=("127.0.0.1", 50000))
    resp = client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
        headers=headers or {},
    )
    assert resp.status_code == 200, resp.text
    return client


def test_security_api_requires_admin_and_blocks_self_lockout(tmp_path: Path):
    _setup_users()
    app = asgi_app.create_fastapi_app()

    # 1. Unauthenticated -> 401 on all security endpoints
    with TestClient(app, base_url="http://127.0.0.1:46046", client=("127.0.0.1", 50000)) as anon:
        for method, path in (
            ("GET", "/api/security/overview"),
            ("GET", "/api/security/visitors"),
            ("GET", "/api/security/rules"),
            ("POST", "/api/security/rules"),
            ("DELETE", "/api/security/rules/1"),
            ("GET", "/api/security/bans"),
            ("DELETE", "/api/security/bans/198.51.100.1"),
            ("GET", "/api/security/ip-diagnostic"),
        ):
            r = anon.request(method, path, json={"cidr_or_ip": "198.51.100.1", "action": "block"} if method == "POST" else None)
            assert r.status_code == 401, f"Expected 401 for anon {method} {path}, got {r.status_code}"

    # 2. Viewer role -> 403 on all security endpoints
    with _login_client(app, "viewer_sec", "ViewerPass123!") as viewer:
        for method, path in (
            ("GET", "/api/security/overview"),
            ("GET", "/api/security/visitors"),
            ("GET", "/api/security/rules"),
            ("POST", "/api/security/rules"),
            ("DELETE", "/api/security/rules/1"),
            ("GET", "/api/security/bans"),
            ("DELETE", "/api/security/bans/198.51.100.1"),
            ("GET", "/api/security/ip-diagnostic"),
        ):
            r = viewer.request(method, path, json={"cidr_or_ip": "198.51.100.1", "action": "block"} if method == "POST" else None)
            assert r.status_code == 403, f"Expected 403 for viewer {method} {path}, got {r.status_code}"

    # 3. Admin IP = 203.0.113.50 via trusted proxy headers -> anti-self-lockout & CRUD
    proxy_headers = {"X-Forwarded-For": "203.0.113.50"}
    with _login_client(app, "admin_sec", "AdminPass123!", headers=proxy_headers) as admin:
        for dangerous_cidr in (
            "203.0.113.0/24",
            "203.0.113.50",
            "0.0.0.0/0",
            "::/0",
            "127.0.0.1",
            "127.0.0.0/8",
            "::1",
        ):
            r_bad = admin.post(
                "/api/security/rules",
                json={"cidr_or_ip": dangerous_cidr, "action": "block"},
                headers=proxy_headers,
            )
            assert r_bad.status_code == 400, f"Expected 400 for blocking {dangerous_cidr}, got {r_bad.status_code}: {r_bad.text}"
            payload = r_bad.json()
            assert payload["ok"] is False and payload["errors"]

        # Valid block rule succeeds & refreshes enforcer
        r_ok = admin.post(
            "/api/security/rules",
            json={"cidr_or_ip": "198.51.100.99", "action": "block", "note": "scanner"},
            headers=proxy_headers,
        )
        assert r_ok.status_code == 200 and r_ok.json()["ok"] is True
        rule = r_ok.json()["rule"]
        assert rule["cidr_or_ip"] == "198.51.100.99"
        assert rule["action"] == "block"
        assert rule["created_by"] == "admin_sec"
        rule_id = rule["id"]

        assert get_enforcer().check_request("198.51.100.99", "/api/archive/home").allowed is False

        r_list = admin.get("/api/security/rules", headers=proxy_headers)
        assert r_list.status_code == 200
        SecurityRulesResponse.model_validate(r_list.json())
        assert len(r_list.json()["rules"]) == 1

        # Delete rule -> 200 & enforcer immediately unblocks
        r_del = admin.delete(f"/api/security/rules/{rule_id}", headers=proxy_headers)
        assert r_del.status_code == 200 and r_del.json()["ok"] is True
        assert get_enforcer().check_request("198.51.100.99", "/api/archive/home").allowed is True
        assert admin.delete(f"/api/security/rules/{rule_id}", headers=proxy_headers).status_code == 404

        # Live proxy IP diagnostic
        r_diag = admin.get("/api/security/ip-diagnostic", headers=proxy_headers)
        assert r_diag.status_code == 200
        diag = r_diag.json()
        SecurityIpDiagnosticResponse.model_validate(diag)
        assert diag["ok"] is True
        assert diag["resolved_ip"] == "203.0.113.50"
        assert diag["peer_ip"] == "127.0.0.1"
        assert diag["peer_trusted"] is True
        assert diag["geo_label"] == ""
        assert "warnings" in diag

    events = _read_audit_events(tmp_path)
    assert any(e["event"] == "security.rule_add" and e["target"] == "198.51.100.99" and e["actor"] == "admin_sec" for e in events)
    assert any(e["event"] == "security.rule_delete" and e["target"] == "198.51.100.99" and e["actor"] == "admin_sec" for e in events)


def test_security_rules_validation_duplicates_and_ttl():
    _setup_users()
    app = asgi_app.create_fastapi_app()

    with _login_client(app, "admin_sec", "AdminPass123!") as admin:
        # Invalid inputs -> 400
        assert admin.post("/api/security/rules", json={"cidr_or_ip": "", "action": "block"}).status_code == 400
        assert admin.post("/api/security/rules", json={"cidr_or_ip": "not-an-ip", "action": "block"}).status_code == 400
        assert admin.post("/api/security/rules", json={"cidr_or_ip": "198.51.100.1", "action": "drop"}).status_code == 400
        assert admin.post("/api/security/rules", json={"cidr_or_ip": "198.51.100.1", "action": "block", "expires_seconds": 0}).status_code == 400
        assert admin.post("/api/security/rules", json={"cidr_or_ip": "198.51.100.1", "action": "block", "expires_seconds": "bad"}).status_code == 400

        # Allow rule on loopback/self is permitted (only block triggers self-lockout guard)
        r_allow = admin.post(
            "/api/security/rules",
            json={"cidr_or_ip": "198.51.100.50", "action": "allow", "expires_seconds": 600},
        )
        assert r_allow.status_code == 200
        rule = r_allow.json()["rule"]
        assert rule["expires_at"] is not None and rule["expires_at"] > rule["created_at"]

        # Duplicate CIDR (exact and /32 equivalence) -> 409/400 without 500 IntegrityError
        r_dup1 = admin.post("/api/security/rules", json={"cidr_or_ip": "198.51.100.50", "action": "block"})
        assert r_dup1.status_code in (400, 409) and r_dup1.json()["ok"] is False
        r_dup2 = admin.post("/api/security/rules", json={"cidr_or_ip": "198.51.100.50/32", "action": "allow"})
        assert r_dup2.status_code in (400, 409) and r_dup2.json()["ok"] is False


def test_security_overview_and_visitors_queries():
    _setup_users()
    store = sec_store.get_store()
    now = time.time()
    from datetime import datetime

    today_key = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
    hour_key = datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:00")
    store.write_access_batch(
        events=[
            {
                "ts": now - 10,
                "ip": "203.0.113.10",
                "actor": "admin_sec",
                "role": "admin",
                "method": "GET",
                "path_group": "/api/archive/blogs",
                "raw_path": "/api/archive/blogs",
                "module": "blogs",
                "member_name": "",
                "status": 200,
                "latency_ms": 12.5,
                "bytes_sent": 512,
                "ua_family": "Chrome",
                "device_type": "desktop",
                "request_id": "req-a",
                "blocked_reason": "",
            },
            {
                "ts": now - 5,
                "ip": "198.51.100.77",
                "actor": "",
                "role": "",
                "method": "GET",
                "path_group": "/.env",
                "raw_path": "/.env",
                "module": "other",
                "member_name": "",
                "status": 403,
                "latency_ms": 1.2,
                "bytes_sent": 64,
                "ua_family": "curl",
                "device_type": "bot",
                "request_id": "req-b",
                "blocked_reason": "auto_ban",
            },
        ],
        agg_deltas=[
            {
                "ts": now - 10,
                "date_key": today_key,
                "hour_key": hour_key,
                "ip": "203.0.113.10",
                "pv": 1,
                "bytes_sent": 512,
                "latency_sum_ms": 12.5,
                "latency_count": 1,
                "module": "blogs",
                "module_hits": 1,
            },
            {
                "ts": now - 5,
                "date_key": today_key,
                "hour_key": hour_key,
                "ip": "198.51.100.77",
                "pv": 0,
                "blocked_count": 1,
                "error_4xx": 1,
                "bytes_sent": 64,
            },
        ],
        detail_days=30,
        max_detail_rows=1000,
    )

    app = asgi_app.create_fastapi_app()
    with _login_client(app, "admin_sec", "AdminPass123!") as admin:
        for days in (1, 7, 30, 90):
            r = admin.get(f"/api/security/overview?days={days}")
            assert r.status_code == 200
            data = r.json()
            SecurityOverviewResponse.model_validate(data)
            assert data["ok"] is True
            assert data["days"] == days
            assert data["summary"]["pv"] == 1
            assert data["summary"]["blocked_count"] == 1
            assert data["geo_top"] == []

        for bad_days in ("0", "14", "-7", "abc"):
            r_bad = admin.get(f"/api/security/overview?days={bad_days}")
            assert r_bad.status_code == 400 and r_bad.json()["ok"] is False

        r_vis = admin.get("/api/security/visitors?page=1&limit=1")
        assert r_vis.status_code == 200
        vis = r_vis.json()
        SecurityVisitorsResponse.model_validate(vis)
        assert vis["total"] == 2 and vis["page"] == 1 and vis["limit"] == 1
        assert len(vis["items"]) == 1
        assert vis["items"][0]["geo_label"] == ""

        r_blocked = admin.get("/api/security/visitors?blocked_only=true&status_class=4xx")
        assert r_blocked.status_code == 200
        assert r_blocked.json()["total"] == 1
        assert r_blocked.json()["items"][0]["ip"] == "198.51.100.77"

        r_mod = admin.get("/api/security/visitors?module=blogs&actor=admin_sec")
        assert r_mod.status_code == 200
        assert r_mod.json()["total"] == 1
        assert r_mod.json()["items"][0]["ip"] == "203.0.113.10"


def test_security_bans_list_and_release_refreshes_enforcer(tmp_path: Path):
    _setup_users()
    enforcer = get_enforcer()
    for path in ("/.env", "/.git/config", "/wp-login.php", "/phpmyadmin", "/xmlrpc.php"):
        enforcer.record_response("198.51.100.77", path, 404, is_authenticated=False)
    assert enforcer.check_request("198.51.100.77", "/api/archive/home").allowed is False

    app = asgi_app.create_fastapi_app()
    with _login_client(app, "admin_sec", "AdminPass123!") as admin:
        r_bans = admin.get("/api/security/bans")
        assert r_bans.status_code == 200
        bans_payload = r_bans.json()
        SecurityBansResponse.model_validate(bans_payload)
        assert len(bans_payload["bans"]) == 1
        assert bans_payload["bans"][0]["ip"] == "198.51.100.77"

        r_rel = admin.delete("/api/security/bans/198.51.100.77")
        assert r_rel.status_code == 200 and r_rel.json()["ok"] is True

        # Enforcer cache is immediately refreshed
        assert enforcer.check_request("198.51.100.77", "/api/archive/home").allowed is True
        assert admin.get("/api/security/bans").json()["bans"] == []
        assert admin.delete("/api/security/bans/198.51.100.77").status_code == 404
        assert admin.delete("/api/security/bans/not-an-ip").status_code == 400

    events = _read_audit_events(tmp_path)
    assert any(e["event"] == "security.ban_release" and e["target"] == "198.51.100.77" and e["actor"] == "admin_sec" for e in events)


def test_security_openapi_schemas_and_operation_ids():
    app = asgi_app.create_fastapi_app()
    schema = app.openapi()
    paths = schema.get("paths", {})
    schemas = schema.get("components", {}).get("schemas", {})

    expected_ops = {
        ("/api/security/overview", "get"): "get_security_overview",
        ("/api/security/visitors", "get"): "get_security_visitors",
        ("/api/security/rules", "get"): "get_security_rules",
        ("/api/security/rules", "post"): "post_security_rules",
        ("/api/security/rules/{rule_id}", "delete"): "delete_security_rule",
        ("/api/security/bans", "get"): "get_security_bans",
        ("/api/security/bans/{ip}", "delete"): "delete_security_ban",
        ("/api/security/ip-diagnostic", "get"): "get_security_ip_diagnostic",
    }
    for (path, method), op_id in expected_ops.items():
        assert path in paths, f"Missing OpenAPI path {path}"
        assert method in paths[path], f"Missing method {method} for {path}"
        assert paths[path][method].get("operationId") == op_id

    for model_name in (
        "SecurityOverviewResponse",
        "SecurityVisitorsResponse",
        "SecurityRulesResponse",
        "SecurityBansResponse",
        "SecurityIpDiagnosticResponse",
    ):
        assert model_name in schemas, f"Missing OpenAPI schema {model_name}"


def test_security_overview_visitors_filters_and_peer_lan_lockout_guard():
    _setup_users()
    store = sec_store.get_store()
    now = time.time()
    store.write_access_batch(
        events=[
            {
                "ts": now - 20,
                "ip": "172.20.0.1",
                "actor": "admin_sec",
                "role": "admin",
                "method": "GET",
                "path_group": "/api/ai/presets",
                "raw_path": "/api/ai/presets",
                "module": "admin",
                "status": 200,
                "latency_ms": 2.0,
                "bytes_sent": 100,
                "blocked_reason": "",
            },
            {
                "ts": now - 10,
                "ip": "203.0.113.55",
                "actor": "",
                "role": "",
                "method": "GET",
                "path_group": "/api/archive/blogs",
                "raw_path": "/api/archive/blogs",
                "module": "blogs",
                "status": 200,
                "latency_ms": 5.0,
                "bytes_sent": 300,
                "blocked_reason": "",
            },
        ],
        agg_deltas=[],
        detail_days=30,
        max_detail_rows=1000,
    )

    app = asgi_app.create_fastapi_app()
    proxy_headers = {"X-Forwarded-For": "203.0.113.50"}
    with TestClient(app, base_url="http://127.0.0.1:46046", client=("172.20.0.1", 50000)) as admin:
        r_login = admin.post(
            "/api/auth/login",
            json={"username": "admin_sec", "password": "AdminPass123!"},
            headers=proxy_headers,
        )
        assert r_login.status_code == 200

        r_ov = admin.get(
            "/api/security/overview?days=7&scope=exclude_admin&exclude_private=true",
            headers=proxy_headers,
        )
        assert r_ov.status_code == 200
        ov = r_ov.json()
        SecurityOverviewResponse.model_validate(ov)
        assert ov["filters"] == {"scope": "exclude_admin", "exclude_private": True}
        assert ov["session_context"] == {"resolved_ip": "203.0.113.50", "peer_ip": "172.20.0.1"}
        assert ov["summary"]["pv"] == 1

        assert admin.get("/api/security/overview?days=7&scope=invalid", headers=proxy_headers).status_code == 400

        r_vis = admin.get(
            "/api/security/visitors?days=7&scope=archive_only&exclude_private=true",
            headers=proxy_headers,
        )
        assert r_vis.status_code == 200
        vis = r_vis.json()
        SecurityVisitorsResponse.model_validate(vis)
        assert vis["total"] == 1
        assert vis["items"][0]["ip"] == "203.0.113.55"
        assert vis["session_context"] == {"resolved_ip": "203.0.113.50", "peer_ip": "172.20.0.1"}

        assert admin.get("/api/security/visitors?days=14", headers=proxy_headers).status_code == 400
        assert admin.get("/api/security/visitors?scope=bad", headers=proxy_headers).status_code == 400

        # Hard reject blocking current proxy/gateway peer_ip (even with confirm_private=True)
        r_peer_blk = admin.post(
            "/api/security/rules",
            json={"cidr_or_ip": "172.20.0.1", "action": "block", "confirm_private": True},
            headers=proxy_headers,
        )
        assert r_peer_blk.status_code == 400
        assert "反代/网关" in r_peer_blk.json()["errors"][0]

        # Private LAN IP requires confirm_private=True
        r_lan_warn = admin.post(
            "/api/security/rules",
            json={"cidr_or_ip": "10.10.0.5", "action": "block"},
            headers=proxy_headers,
        )
        assert r_lan_warn.status_code == 400
        assert "强警告确认" in r_lan_warn.json()["errors"][0]

        r_lan_ok = admin.post(
            "/api/security/rules",
            json={"cidr_or_ip": "10.10.0.5", "action": "block", "confirm_private": True},
            headers=proxy_headers,
        )
        assert r_lan_ok.status_code == 200
