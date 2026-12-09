"""
tests/test_security_geoip_alerts.py — 离线 GeoIP、私聊安全告警与每日摘要计数回归测试
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import types
from typing import Any

from fastapi.testclient import TestClient
import pytest

import src.auth as _auth
import src.config.config as cfg
from src.security import reload_security_config
from src.security import store as sec_store
from src.security.limiter import reset_enforcer_for_tests
from src.security.store import reset_store_for_tests


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(_auth, "AUTH_DB_PATH", tmp_path / "auth.db")
    monkeypatch.setattr(_auth, "_auth_conn", None)
    monkeypatch.setattr(_auth, "_sessions", {})
    monkeypatch.setattr(_auth, "_sessions_loaded_from_db", False)
    _auth._failures.clear()
    _auth._locked_until.clear()

    monkeypatch.setattr(sec_store, "SECURITY_DB_PATH", tmp_path / "access_security.db")
    monkeypatch.setattr(cfg, "AUDIT_LOG_FILE", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(cfg, "ENABLE_NAPCAT_QQ", False, raising=False)
    monkeypatch.setattr(cfg, "ENABLE_TG_BOT", False, raising=False)
    monkeypatch.setattr(cfg, "ENABLE_QQ_OFFICIAL_BOT", False, raising=False)

    yield

    if "src.security.limiter" in __import__("sys").modules:
        from src.security.limiter import reset_enforcer_for_tests

        reset_enforcer_for_tests(None)
    reload_security_config(None)
    sec_store.SECURITY_DB_PATH = None
    if sec_store._store is not None:
        sec_store._store.close()
        sec_store._store = None
        sec_store._last_default_path = None
    if _auth._auth_conn is not None:
        _auth._auth_conn.close()
        _auth._auth_conn = None


def test_missing_xdb_graceful_degrade(tmp_path: Path):
    from src.security.geoip import GeoInfo, lookup_ip, reset_geoip_cache

    reset_geoip_cache()
    try:
        assert lookup_ip("192.168.1.10", db_dir=tmp_path).label == "内网 / 局域网"
        assert lookup_ip("10.0.0.5", db_dir=tmp_path).label == "内网 / 局域网"
        assert lookup_ip("172.16.5.4", db_dir=tmp_path).label == "内网 / 局域网"
        assert lookup_ip("127.0.0.1", db_dir=tmp_path).label == "内网 / 局域网"
        assert lookup_ip("::1", db_dir=tmp_path).label == "内网 / 局域网"
        assert lookup_ip("fe80::1", db_dir=tmp_path).label == "内网 / 局域网"
        assert lookup_ip("::ffff:192.168.1.10", db_dir=tmp_path).label == "内网 / 局域网"

        missing = lookup_ip("8.8.8.8", db_dir=tmp_path)
        assert isinstance(missing, GeoInfo)
        assert missing.label == "" and missing.country == ""
        assert lookup_ip("", db_dir=tmp_path) == GeoInfo()
        assert lookup_ip("not-an-ip", db_dir=tmp_path) == GeoInfo()
    finally:
        reset_geoip_cache()


def test_geoip_pipe_format_parsing_and_xdb_search(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    import ip2region.searcher as ip2_searcher
    import ip2region.util as ip2_util

    from src.security.geoip import lookup_ip, parse_region_string, reset_geoip_cache

    parsed_dup = parse_region_string("中国|0|上海市|上海市|电信")
    assert parsed_dup.country == "中国"
    assert parsed_dup.province == "上海市"
    assert parsed_dup.city == "上海市"
    assert parsed_dup.isp == "电信"
    assert parsed_dup.label == "中国 · 上海市 · 电信"

    parsed_full = parse_region_string("中国|0|广东省|深圳市|电信")
    assert parsed_full.label == "中国 · 广东省 · 深圳市 · 电信"

    parsed_sparse = parse_region_string("美国|0|0|0|亚马逊")
    assert parsed_sparse.country == "美国"
    assert parsed_sparse.province == ""
    assert parsed_sparse.city == ""
    assert parsed_sparse.isp == "亚马逊"
    assert parsed_sparse.label == "美国 · 亚马逊"

    assert parse_region_string("0|0|0|0|0").label == ""

    xdb_file = tmp_path / "ip2region_v4.xdb"
    xdb_file.write_bytes(b"fake-xdb")

    search_calls: list[str] = []

    class FakeSearcher:
        def __init__(self) -> None:
            self.closed = False

        def search(self, ip: str) -> str:
            search_calls.append(ip)
            if ip == "1.2.4.8":
                return "中国|0|上海市|上海市|电信"
            return "0|0|0|0|0"

        def close(self) -> None:
            self.closed = True

    fake_searcher = FakeSearcher()
    monkeypatch.setattr(ip2_util, "load_vector_index_from_file", lambda path: b"vec")
    monkeypatch.setattr(
        ip2_searcher,
        "new_with_vector_index",
        lambda version, db_path, v_idx: fake_searcher,
    )

    reset_geoip_cache()
    try:
        info1 = lookup_ip("1.2.4.8", db_dir=tmp_path)
        assert info1.country == "中国"
        assert info1.province == "上海市"
        assert info1.city == "上海市"
        assert info1.isp == "电信"
        assert info1.label == "中国 · 上海市 · 电信"

        # Second call hits LRU cache -> no extra searcher.search call
        info2 = lookup_ip("1.2.4.8", db_dir=tmp_path)
        assert info2 == info1
        assert search_calls == ["1.2.4.8"]
    finally:
        reset_geoip_cache()
        assert fake_searcher.closed is True


@pytest.mark.asyncio
async def test_tg_group_blocked_without_opt_in_and_napcat_never_called(
    monkeypatch: pytest.MonkeyPatch,
):
    import src.notifier as notifier
    import src.platforms.napcat as napcat
    import src.platforms.qq_official as qq_official
    import src.platforms.tgbot as tgbot
    from src.security.alerts import reset_alert_cooldowns_for_tests, send_security_alert

    reload_security_config({
        "enabled": True,
        "alerts": {
            "enabled": True,
            "on_auto_ban": True,
            "on_admin_new_ip": True,
            "cooldown_seconds": 1800,
        },
    })
    reset_alert_cooldowns_for_tests()

    napcat_calls: list[Any] = []
    tg_calls: list[tuple[str, str, str]] = []
    qq_private_calls: list[tuple[str, str]] = []
    qq_group_calls: list[tuple[str, str]] = []

    async def fake_send_qq_message(*args, **kwargs):
        napcat_calls.append((args, kwargs))
        return True

    async def fake_send_alert_message(*args, **kwargs):
        napcat_calls.append(("send_alert_message", args, kwargs))
        return True

    class FakeTGBot:
        def __init__(
            self,
            name: str,
            target_chat: str,
            *,
            push_alert: bool = True,
            push_security_alert: bool = False,
        ) -> None:
            self.name = name
            self.target_chat = target_chat
            self.push_alert = push_alert
            self.push_security_alert = push_security_alert

        async def send_text(self, text: str, title: str = "") -> bool:
            tg_calls.append((self.target_chat, title, text))
            return True

    class FakeQQOfficialBot:
        def __init__(
            self,
            name: str,
            target_openid: str,
            *,
            group_openid: str = "",
            push_alert: bool = True,
        ) -> None:
            self.name = name
            self.target_openid = target_openid
            self.group_openid = group_openid
            self.push_alert = push_alert

        async def send_text(self, text: str, max_retries: int = 3) -> bool:
            qq_private_calls.append((self.target_openid, text))
            return True

        async def send_group_text(self, group_openid: str, text: str, max_retries: int = 3) -> bool:
            qq_group_calls.append((group_openid, text))
            return True

    monkeypatch.setattr(cfg, "ENABLE_NAPCAT_QQ", True, raising=False)
    monkeypatch.setattr(
        cfg,
        "NAPCAT_ROUTES",
        [{"group_id": 123456, "push_alert": True, "remark": "grp"}],
        raising=False,
    )
    monkeypatch.setattr(cfg, "ENABLE_TG_BOT", True, raising=False)
    monkeypatch.setattr(cfg, "ENABLE_QQ_OFFICIAL_BOT", True, raising=False)
    monkeypatch.setattr(napcat, "send_qq_message", fake_send_qq_message)
    monkeypatch.setattr(notifier, "send_alert_message", fake_send_alert_message)

    tg_bots = [
        FakeTGBot("tg_grp", "-1001234567890", push_alert=True, push_security_alert=False),
        FakeTGBot("tg_ch", "@sec_channel", push_alert=True, push_security_alert=False),
        FakeTGBot("tg_dm", "987654321", push_alert=True, push_security_alert=False),
        FakeTGBot("tg_optin", "-100999", push_alert=False, push_security_alert=True),
    ]
    qq_bots = [
        FakeQQOfficialBot("qq1", "op1", group_openid="grp_open_1", push_alert=True),
    ]
    monkeypatch.setattr(tgbot, "get_configured_bots", lambda: tg_bots)
    monkeypatch.setattr(qq_official, "get_configured_bots", lambda: qq_bots)

    try:
        ok1 = await send_security_alert(
            "auto_ban",
            "203.0.113.10",
            "自动封禁告警",
            "IP 203.0.113.10 已封禁",
            now=1000.0,
        )
        assert ok1 is True
        assert napcat_calls == []
        assert qq_group_calls == []
        assert [c[0] for c in tg_calls] == ["987654321", "-100999"]
        assert [c[0] for c in qq_private_calls] == ["op1"]

        # Same (event_type, ip) within cooldown -> False & 0 extra calls
        ok2 = await send_security_alert(
            "auto_ban",
            "203.0.113.10",
            "自动封禁告警",
            "IP 203.0.113.10 已封禁",
            now=1500.0,
        )
        assert ok2 is False
        assert len(tg_calls) == 2
        assert len(qq_private_calls) == 1

        # Different IP within cooldown -> allowed
        ok3 = await send_security_alert(
            "auto_ban",
            "203.0.113.11",
            "自动封禁告警",
            "IP 203.0.113.11 已封禁",
            now=1500.0,
        )
        assert ok3 is True
        assert len(tg_calls) == 4
        assert len(qq_private_calls) == 2

        # Same IP after cooldown -> allowed
        ok4 = await send_security_alert(
            "auto_ban",
            "203.0.113.10",
            "自动封禁告警",
            "IP 203.0.113.10 已封禁",
            now=2800.0,
        )
        assert ok4 is True
        assert len(tg_calls) == 6
        assert len(qq_private_calls) == 3
    finally:
        reset_alert_cooldowns_for_tests()
        reload_security_config(None)


def test_config_and_tgbot_forward_push_security_alert():
    from src.config.config import _build_tg_bots
    from src.platforms.tgbot import TGBot

    built = _build_tg_bots({
        "enable_tg_bot": True,
        "tg_bots": [
            {"name": "default_bot", "target_chat": "12345", "push_alert": True},
            {
                "name": "sec_bot",
                "target_chat": "-100999",
                "push_alert": True,
                "push_security_alert": True,
            },
        ],
    })
    assert built["tg_bots"][0]["push_security_alert"] is False
    assert built["tg_bots"][1]["push_security_alert"] is True

    bot = TGBot(
        name="sec_bot",
        token="dummy",
        target_chat="-100999",
        push_alert=True,
        push_security_alert=True,
    )
    assert bot.push_security_alert is True
    bot_default = TGBot(name="default_bot", token="dummy", target_chat="12345")
    assert bot_default.push_security_alert is False


@pytest.mark.asyncio
async def test_notify_admin_login_if_new_ip_first_vs_repeat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    import src.security.alerts as alerts
    from src.security.alerts import notify_admin_login_if_new_ip, reset_alert_cooldowns_for_tests

    store = reset_store_for_tests(tmp_path / "sec_admin_ip.db")
    reload_security_config({
        "enabled": True,
        "alerts": {
            "enabled": True,
            "on_auto_ban": True,
            "on_admin_new_ip": True,
            "cooldown_seconds": 1800,
        },
    })
    reset_alert_cooldowns_for_tests()

    sent: list[tuple[str, str, str, str]] = []

    async def fake_send_security_alert(
        event_type: str,
        ip: str,
        title: str,
        text: str,
        *,
        now: float | None = None,
    ) -> bool:
        sent.append((event_type, ip, title, text))
        return True

    monkeypatch.setattr(alerts, "send_security_alert", fake_send_security_alert)

    try:
        notify_admin_login_if_new_ip("admin_one", "203.0.113.45")
        await asyncio.sleep(0)
        assert len(sent) == 1
        assert sent[0][0] == "admin_new_ip"
        assert sent[0][1] == "203.0.113.45"
        assert "admin_one" in sent[0][3]

        # Repeat login from same (username, ip) -> NOT new -> 0 extra alerts
        notify_admin_login_if_new_ip("admin_one", "203.0.113.45")
        await asyncio.sleep(0)
        assert len(sent) == 1

        # Different IP -> new -> triggers alert
        notify_admin_login_if_new_ip("admin_one", "203.0.113.46")
        await asyncio.sleep(0)
        assert len(sent) == 2
    finally:
        store.close()
        reset_alert_cooldowns_for_tests()
        reload_security_config(None)


def test_auth_handlers_login_triggers_admin_new_ip_only_for_admin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    import src.security.alerts as alerts
    import src.webui_modules.auth_handlers as auth_handlers

    monkeypatch.setattr(cfg, "AUTH_ENABLED", True, raising=False)
    monkeypatch.setattr(cfg, "AUTH_SESSION_HOURS", 2, raising=False)
    monkeypatch.setattr(cfg, "AUTH_REFRESH_DAYS", 30, raising=False)
    ok_a, msg_a = _auth.add_user("admin_u", "StrongPass123!", role="admin")
    ok_v, msg_v = _auth.add_user("viewer_u", "StrongPass123!", role="viewer")
    assert ok_a, msg_a
    assert ok_v, msg_v

    triggered: list[tuple[str, str]] = []
    monkeypatch.setattr(
        alerts,
        "notify_admin_login_if_new_ip",
        lambda username, ip: triggered.append((username, ip)),
    )

    class DummyHandler:
        def __init__(self, ip: str) -> None:
            self.client_address = (ip, 50000)
            self.headers: dict[str, str] = {}
            self.path = "/api/auth/login"
            self.command = "POST"
            self._last_response_code = 200
            self._response: tuple[int, dict[str, Any]] | None = None

        def send_response(self, code: int) -> None:
            self._last_response_code = code

        def send_header(self, k: str, v: str) -> None:
            pass

        def end_headers(self) -> None:
            pass

        class _Buf:
            def write(self, data: bytes) -> None:
                pass

        wfile = _Buf()

    monkeypatch.setattr(
        auth_handlers,
        "send_json",
        lambda h, data, status=200: setattr(h, "_response", (status, data)),
    )

    h_viewer = DummyHandler("203.0.113.88")
    auth_handlers.handle_login(h_viewer, {"username": "viewer_u", "password": "StrongPass123!"})
    assert h_viewer._response and h_viewer._response[0] == 200
    assert triggered == []

    h_admin = DummyHandler("203.0.113.89")
    auth_handlers.handle_login(h_admin, {"username": "admin_u", "password": "StrongPass123!"})
    assert h_admin._response and h_admin._response[0] == 200
    assert triggered == [("admin_u", "203.0.113.89")]


def test_limiter_auto_ban_triggers_notify_auto_ban(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    import src.security.alerts as alerts
    from src.security.limiter import reset_enforcer_for_tests

    store = reset_store_for_tests(tmp_path / "sec_limiter_alert.db")
    reload_security_config({
        "enabled": True,
        "auto_ban": {
            "enabled": True,
            "probe_window_seconds": 300,
            "probe_threshold": 2,
            "ban_seconds": 900,
        },
    })
    enforcer = reset_enforcer_for_tests(store=store)

    ban_calls: list[tuple[str, str, str, int]] = []
    monkeypatch.setattr(
        alerts,
        "notify_auto_ban",
        lambda ip, reason, path, ban_seconds: ban_calls.append((ip, reason, path, ban_seconds)),
    )

    try:
        assert (
            enforcer.record_response("203.0.113.66", "/.env", 404, is_authenticated=False, now=100.0)
            is None
        )
        assert ban_calls == []
        reason = enforcer.record_response(
            "203.0.113.66", "/.git/config", 404, is_authenticated=False, now=101.0
        )
        assert reason == "probe_path"
        assert ban_calls == [("203.0.113.66", "probe_path", "/.git/config", 900)]
    finally:
        reset_enforcer_for_tests(None)
        store.close()
        reload_security_config(None)


def test_daily_summary_includes_counts_only_no_raw_ips(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    import time
    from src.app_modules.daily_summary import _build_daily_summary

    store = reset_store_for_tests(tmp_path / "sec_daily.db")
    reload_security_config({"enabled": True, "daily_summary_stats": True})

    now_ts = time.time()
    events = [
        {
            "ts": now_ts,
            "ip": "203.0.113.77",
            "raw_path": "/secret-probe-path",
            "path_group": "/secret-probe-path",
            "module": "other",
            "status": 403,
            "blocked_reason": "auto_ban",
        }
    ]
    agg_deltas = []
    for i in range(7):
        agg_deltas.append({
            "ts": now_ts,
            "ip": f"203.0.113.{10 + i}",
            "count_uv": True,
            "pv": 6,
            "blocked_count": 1 if i < 3 else 0,
            "rate_limited_count": 0,
            "error_4xx": 0,
            "error_5xx": 0,
            "bytes_sent": 100,
            "latency_sum_ms": 5.0,
            "latency_count": 1,
            "module": "home",
            "member_name": "",
            "module_hits": 1,
            "geo_hits": 0,
        })
    store.write_access_batch(events, agg_deltas, detail_days=30, max_detail_rows=500000)

    monkeypatch.setattr(cfg, "ARCHIVE_DIR", str(tmp_path / "archive"), raising=False)
    monkeypatch.setattr(cfg, "MONITOR_LIST", [], raising=False)
    monkeypatch.setattr(cfg, "ACCOUNTS", [], raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)

    try:
        text = _build_daily_summary()
        assert "🌐 WebUI 访问: 今日 UV 7 · PV 42 · 安全拦截 3 次" in text
        assert "203.0.113.77" not in text
        assert "/secret-probe-path" not in text

        reload_security_config({"enabled": True, "daily_summary_stats": False})
        text_disabled = _build_daily_summary()
        assert "WebUI 访问:" not in text_disabled
    finally:
        reset_enforcer_for_tests(None)
        store.close()
        reload_security_config(None)


def test_ip_diagnostic_returns_geo_label(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from src import webui
    from src.security.collector import reset_collector_for_tests
    from src.security.limiter import reset_enforcer_for_tests
    from src.webui_modules import asgi_app

    monkeypatch.setattr(cfg, "AUTH_ENABLED", True, raising=False)
    monkeypatch.setattr(cfg, "WEB_ADMIN_TOKEN", "", raising=False)
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    store = reset_store_for_tests(tmp_path / "sec_diag.db")
    reset_enforcer_for_tests(store=store)
    reset_collector_for_tests(store=store)

    ok_a, msg_a = _auth.add_user("admin_diag", "StrongPass123!", role="admin")
    assert ok_a, msg_a
    token, _ = _auth.issue_login_tokens("admin_diag", "admin", 3600, 7)

    monkeypatch.setitem(
        __import__("sys").modules,
        "src.security.geoip",
        types.SimpleNamespace(
            lookup_ip=lambda ip: types.SimpleNamespace(
                country="日本",
                province="東京都",
                city="渋谷区",
                isp="KDDI",
                label="日本 · 東京都 · 渋谷区 · KDDI",
            )
        ),
    )

    try:
        app = asgi_app.create_fastapi_app()
        with TestClient(app, base_url="http://127.0.0.1:46046", client=("127.0.0.1", 50000)) as client:
            client.cookies.set("sakamichi_session", token)
            r = client.get(
                "/api/security/ip-diagnostic",
                headers={"X-Forwarded-For": "203.0.113.50"},
            )
            assert r.status_code == 200
            data = r.json()
            assert data["resolved_ip"] == "203.0.113.50"
            assert data["geo_label"] == "日本 · 東京都 · 渋谷区 · KDDI"
    finally:
        reset_collector_for_tests(store=None)
        reset_enforcer_for_tests(None)
        store.close()
