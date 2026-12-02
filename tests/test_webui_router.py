"""tests/test_webui_router.py — WebUI 声明式路由表与健康探针单元测试。"""

from __future__ import annotations

import types

from src.webui_modules.health_handlers import handle_health_probe
from src.webui_modules.router import RouteTable


class _FakeHandler:
    def __init__(self, *, auth_ok=True, guard_ok=True, json_body=None):
        self.auth_ok = auth_ok
        self.guard_ok = guard_ok
        self.json_body = json_body
        self.auth_calls = 0
        self.guard_calls = []
        self.json_calls = 0
        self.responses = []

    def _check_auth(self) -> bool:
        self.auth_calls += 1
        if not self.auth_ok:
            self._send_json({"ok": False, "error": "unauthorized"}, 401)
        return self.auth_ok

    def _guard(self, *, need_admin: bool = False) -> bool:
        self.guard_calls.append(need_admin)
        if not self.guard_ok:
            self._send_json({"ok": False, "error": "forbidden"}, 403)
        return self.guard_ok

    def _read_body_json(self):
        self.json_calls += 1
        if self.json_body is None:
            self._send_json({"ok": False, "error": "bad_json"}, 400)
            return None
        return self.json_body

    def _send_json(self, data: dict, status: int = 200) -> None:
        self.responses.append((status, data))


def test_route_table_exact_and_prefix_priority():
    router = RouteTable()
    seen = []

    router.add("GET", ("/api/ping", "/api/pong"), lambda h: seen.append(("exact", h)))
    router.add_prefix("GET", "/api/", lambda h, sub: seen.append(("prefix", sub)))

    h = _FakeHandler()
    assert router.dispatch("GET", "/api/ping", h) is True
    assert router.dispatch("GET", "/api/pong", h) is True
    assert router.dispatch("GET", "/api/archive/list", h) is True
    assert router.dispatch("POST", "/api/ping", h) is False

    assert seen == [
        ("exact", h),
        ("exact", h),
        ("prefix", "archive/list"),
    ]


def test_route_table_auth_and_admin_short_circuit():
    router = RouteTable()
    called = []

    router.add("POST", "/api/auth-only", lambda h: called.append("auth"), need_auth=True)
    router.add("DELETE", "/api/admin-only", lambda h: called.append("admin"), need_admin=True)

    h_unauth = _FakeHandler(auth_ok=False)
    assert router.dispatch("POST", "/api/auth-only", h_unauth) is True
    assert called == []
    assert h_unauth.auth_calls == 1
    assert h_unauth.responses == [(401, {"ok": False, "error": "unauthorized"})]

    h_non_admin = _FakeHandler(guard_ok=False)
    assert router.dispatch("DELETE", "/api/admin-only", h_non_admin) is True
    assert called == []
    assert h_non_admin.guard_calls == [True]
    assert h_non_admin.responses == [(403, {"ok": False, "error": "forbidden"})]


def test_route_table_parse_json_short_circuits_without_double_response():
    router = RouteTable()
    received = []

    router.add("POST", "/api/items", lambda h, body: received.append(("exact", body)), parse_json=True)
    router.add_prefix("PUT", "/api/ns/", lambda h, sub, body: received.append(("prefix", sub, body)), parse_json=True)

    h_bad = _FakeHandler(json_body=None)
    assert router.dispatch("POST", "/api/items", h_bad) is True
    assert received == []
    # _read_body_json sent 400 once; handler was never invoked -> no double response
    assert len(h_bad.responses) == 1
    assert h_bad.responses[0][0] == 400

    h_ok = _FakeHandler(json_body={"k": "v"})
    assert router.dispatch("POST", "/api/items", h_ok) is True
    assert router.dispatch("PUT", "/api/ns/abc", h_ok) is True
    assert received == [
        ("exact", {"k": "v"}),
        ("prefix", "abc", {"k": "v"}),
    ]


def test_health_probe_standalone_mode():
    h = _FakeHandler()
    handle_health_probe(
        h,
        "/api/health",
        on_poll_cb=None,
        runtime_metadata={"version": "test"},
    )
    assert len(h.responses) == 1
    status, payload = h.responses[0]
    assert status == 200
    assert payload["ok"] is True
    assert payload["startup_state"] == "STANDALONE"
    assert payload["version"] == "test"


def test_health_probe_states_and_live_monitor(monkeypatch):
    class _Tracker:
        def __init__(self, snap):
            self._snap = snap

        def snapshot(self):
            return self._snap

    # STARTING -> 503
    monkeypatch.setattr(
        "src.health.get_tracker",
        lambda: _Tracker({"startup": {"state": "STARTING", "reasons": ["booting"]}, "monitor": {"monitor_healthy": True, "monitor_reason": "ok"}}),
    )
    h1 = _FakeHandler()
    handle_health_probe(h1, "/api/health", on_poll_cb=lambda: None, runtime_metadata={})
    assert h1.responses[0][0] == 503
    assert h1.responses[0][1]["status"] == "starting"

    # READY + monitor unhealthy: /api/health is 200, /api/health/live is 503
    monkeypatch.setattr(
        "src.health.get_tracker",
        lambda: _Tracker({"startup": {"state": "READY", "reasons": []}, "monitor": {"monitor_healthy": False, "monitor_reason": "stalled"}}),
    )
    h2 = _FakeHandler()
    handle_health_probe(h2, "/api/health", on_poll_cb=lambda: None, runtime_metadata={})
    assert h2.responses[0][0] == 200
    assert h2.responses[0][1]["ok"] is True

    h3 = _FakeHandler()
    handle_health_probe(h3, "/api/health/live", on_poll_cb=lambda: None, runtime_metadata={})
    assert h3.responses[0][0] == 503
    assert h3.responses[0][1]["status"] == "degraded"
    assert any("stalled" in r for r in h3.responses[0][1]["reasons"])

    # Snapshot failure: /api/health/live -> 503 unavailable, /api/health -> 200 fallback
    def _boom():
        raise RuntimeError("broken")

    monkeypatch.setattr("src.health.get_tracker", lambda: types.SimpleNamespace(snapshot=_boom))
    h4 = _FakeHandler()
    handle_health_probe(h4, "/api/health/live", on_poll_cb=lambda: None, runtime_metadata={})
    assert h4.responses[0][0] == 503
    assert h4.responses[0][1]["status"] == "unavailable"

    h5 = _FakeHandler()
    handle_health_probe(h5, "/api/health", on_poll_cb=lambda: None, runtime_metadata={})
    assert h5.responses[0][0] == 200
    assert h5.responses[0][1]["monitor_reason"] == "snapshot_unavailable"
