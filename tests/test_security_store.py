"""Tests for Task 3: isolated SQLite WAL security store and persistent auth lockout."""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_security_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Ensure every test in this module stays isolated from repo data/."""
    import src.auth as auth

    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "auth.db")
    auth._failures.clear()
    auth._locked_until.clear()
    yield
    try:
        from src.security import store as sec_store

        sec_store.SECURITY_DB_PATH = None
        if sec_store._store is not None:
            sec_store._store.close()
            sec_store._store = None
            sec_store._last_default_path = None
    except ImportError:
        pass


def test_persistent_auth_lockout_survives_store_reopen(tmp_path: Path):
    from src.security.store import SecurityStore

    db = tmp_path / "access_security.db"
    s1 = SecurityStore(db)
    for _ in range(5):
        s1.record_failure(
            "203.0.113.5",
            max_failures=5,
            lock_window=600,
            lock_seconds=900,
            now=1000.0,
        )
    assert s1.is_locked_out("203.0.113.5", now=1010.0) == 890.0
    s1.close()

    s2 = SecurityStore(db)
    assert s2.is_locked_out("203.0.113.5", now=1010.0) == 890.0
    s2.clear_failures("203.0.113.5")
    assert s2.is_locked_out("203.0.113.5", now=1010.0) == 0.0
    s2.close()


def test_batch_write_and_retention_pruning(tmp_path: Path):
    from src.security.store import SecurityStore

    db = tmp_path / "access_security.db"
    s = SecurityStore(db)
    now = 1_700_000_000.0
    old_ts = now - 40 * 86400
    events = [
        {
            "ts": old_ts,
            "ip": "1.1.1.1",
            "method": "GET",
            "path_group": "/archive",
            "raw_path": "/archive",
            "module": "home",
            "member_name": "",
            "status": 200,
            "latency_ms": 10.0,
            "bytes_sent": 100,
            "ua_family": "Chrome",
            "device_type": "desktop",
            "request_id": "r1",
            "blocked_reason": "",
        },
        {
            "ts": now - 10,
            "ip": "1.1.1.2",
            "method": "GET",
            "path_group": "/archive",
            "raw_path": "/archive",
            "module": "home",
            "member_name": "",
            "status": 200,
            "latency_ms": 12.0,
            "bytes_sent": 200,
            "ua_family": "Chrome",
            "device_type": "desktop",
            "request_id": "r2",
            "blocked_reason": "",
        },
        {
            "ts": now - 5,
            "ip": "1.1.1.3",
            "method": "GET",
            "path_group": "/archive",
            "raw_path": "/archive",
            "module": "home",
            "member_name": "",
            "status": 200,
            "latency_ms": 15.0,
            "bytes_sent": 300,
            "ua_family": "Chrome",
            "device_type": "desktop",
            "request_id": "r3",
            "blocked_reason": "",
        },
    ]
    s.write_access_batch(events, [], detail_days=30, max_detail_rows=1)
    page = s.query_visitors(page=1, limit=50)
    assert page["total"] == 1
    assert page["items"][0]["ip"] == "1.1.1.3"
    s.close()


def test_wal_mode_tables_and_indexes(tmp_path: Path):
    from src.security.store import SecurityStore

    db = tmp_path / "access_security.db"
    s = SecurityStore(db)
    try:
        conn = sqlite3.connect(str(db))
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert str(mode).lower() == "wal"

        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
        }
        expected_tables = {
            "ip_rules",
            "auto_bans",
            "auth_failures",
            "access_events",
            "daily_unique_ips",
            "daily_stats",
            "hourly_stats",
            "hourly_unique_ips",
            "module_daily_stats",
            "geo_daily_stats",
            "admin_known_ips",
        }
        assert expected_tables.issubset(tables)

        indexes = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index';"
            ).fetchall()
        }
        assert "idx_access_events_ts" in indexes
        assert "idx_access_events_ip_ts" in indexes
        assert "idx_access_events_blocked_ts" in indexes
        assert "idx_hourly_stats_hour_key" in indexes
        conn.close()
    finally:
        s.close()


def test_ip_rules_crud_and_auto_bans_snapshot(tmp_path: Path):
    from src.security.store import SecurityStore

    s = SecurityStore(tmp_path / "sec.db")
    try:
        with pytest.raises(ValueError):
            s.add_rule("not-an-ip", "block")
        with pytest.raises(ValueError):
            s.add_rule("198.51.100.1", "drop")

        r1 = s.add_rule("198.51.100.10", "block", note="scanner", created_by="admin1")
        r2 = s.add_rule(
            "203.0.113.5/24",
            "allow",
            note="office",
            created_by="admin1",
            expires_at=500.0,
        )
        assert r1["cidr_or_ip"] == "198.51.100.10"
        assert r2["cidr_or_ip"] == "203.0.113.0/24"
        assert len(s.list_rules()) == 2

        s.upsert_auto_ban("192.0.2.50", "probe_path", 100.0, 2000.0, "/.env", "curl/8.0")
        s.upsert_auto_ban("192.0.2.50", "probe_path", 150.0, 2500.0, "/.git/config", "curl/8.0")
        s.upsert_auto_ban("192.0.2.51", "scan_404", 100.0, 900.0, "/missing", "bot")

        active_bans = s.list_active_bans(now=1000.0)
        assert [b["ip"] for b in active_bans] == ["192.0.2.50"]
        assert active_bans[0]["hit_count"] == 2
        assert active_bans[0]["last_path"] == "/.git/config"

        rules, bans_map = s.load_enforcement_snapshot(now=1000.0)
        assert [r["cidr_or_ip"] for r in rules] == ["198.51.100.10"]
        assert set(bans_map.keys()) == {"192.0.2.50"}

        assert s.delete_rule(r1["id"]) is True
        assert s.delete_rule(999999) is False
        assert s.delete_auto_ban("192.0.2.50") is True
        assert s.delete_auto_ban("192.0.2.50") is False
        assert s.list_active_bans(now=1000.0) == []
    finally:
        s.close()


def test_auth_lockout_window_expiry_and_reopen(tmp_path: Path):
    from src.security.store import SecurityStore

    s = SecurityStore(tmp_path / "sec.db")
    try:
        # 2 failures at t=100, then window expires at t=800 (>600s later)
        assert s.record_failure("198.51.100.2", max_failures=3, lock_window=600, lock_seconds=900, now=100.0) == 0.0
        assert s.record_failure("198.51.100.2", max_failures=3, lock_window=600, lock_seconds=900, now=200.0) == 0.0
        assert s.record_failure("198.51.100.2", max_failures=3, lock_window=600, lock_seconds=900, now=800.0) == 0.0
        assert s.is_locked_out("198.51.100.2", now=801.0) == 0.0

        # 2 more failures within window -> locks on 3rd
        assert s.record_failure("198.51.100.2", max_failures=3, lock_window=600, lock_seconds=900, now=850.0) == 0.0
        rem = s.record_failure("198.51.100.2", max_failures=3, lock_window=600, lock_seconds=900, now=900.0)
        assert rem == 900.0
        assert s.is_locked_out("198.51.100.2", now=1000.0) == 800.0
        # Recording while already locked preserves active lock
        assert s.record_failure("198.51.100.2", max_failures=3, lock_window=600, lock_seconds=900, now=1000.0) == 800.0
        # After lock expires, starts fresh
        assert s.is_locked_out("198.51.100.2", now=1801.0) == 0.0
        assert s.record_failure("198.51.100.2", max_failures=3, lock_window=600, lock_seconds=900, now=1801.0) == 0.0
    finally:
        s.close()


def test_agg_deltas_overview_visitors_and_today_summary(tmp_path: Path):
    from src.security.store import SecurityStore

    s = SecurityStore(tmp_path / "sec.db")
    try:
        now = time.time()
        today_key = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
        hour_key = datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:00")

        # 1 sampled blocked event + 1 allowed event, while agg_deltas carries exact counts (no double counting!)
        events = [
            {
                "ts": now - 5,
                "ip": "203.0.113.10",
                "geo_label": "日本 东京",
                "geo_country": "日本",
                "geo_province": "东京",
                "geo_city": "东京",
                "geo_isp": "NTT",
                "actor": "admin1",
                "role": "admin",
                "method": "GET",
                "path_group": "/api/archive/blogs",
                "raw_path": "/api/archive/blogs?member=遠藤さくら",
                "module": "blogs",
                "member_name": "遠藤さくら",
                "status": 200,
                "latency_ms": 20.0,
                "bytes_sent": 1024,
                "ua_family": "Chrome",
                "device_type": "desktop",
                "request_id": "req-1",
                "blocked_reason": "",
            },
            {
                "ts": now - 2,
                "ip": "198.51.100.99",
                "geo_label": "美国",
                "geo_country": "美国",
                "geo_province": "",
                "geo_city": "",
                "geo_isp": "",
                "actor": "",
                "role": "",
                "method": "GET",
                "path_group": "/.env",
                "raw_path": "/.env",
                "module": "other",
                "member_name": "",
                "status": 403,
                "latency_ms": 1.0,
                "bytes_sent": 40,
                "ua_family": "curl",
                "device_type": "bot",
                "request_id": "req-2",
                "blocked_reason": "auto_ban",
            },
        ]
        agg_deltas = [
            {
                "ts": now - 5,
                "date_key": today_key,
                "hour_key": hour_key,
                "ip": "203.0.113.10",
                "pv": 2,
                "bytes_sent": 2048,
                "latency_sum_ms": 40.0,
                "latency_count": 2,
                "module": "blogs",
                "member_name": "遠藤さくら",
                "module_hits": 2,
                "geo_country": "日本",
                "geo_province": "东京",
                "geo_city": "东京",
                "geo_hits": 2,
            },
            {
                "ts": now - 2,
                "date_key": today_key,
                "hour_key": hour_key,
                "ip": "198.51.100.99",
                "pv": 0,
                "blocked_count": 5,
                "error_4xx": 5,
                "bytes_sent": 200,
            },
            # Media-folded traffic: bytes_sent only, pv=0, does not inflate pv/uv
            {
                "ts": now - 1,
                "date_key": today_key,
                "hour_key": hour_key,
                "ip": "203.0.113.11",
                "pv": 0,
                "bytes_sent": 8192,
            },
        ]
        s.upsert_auto_ban("198.51.100.99", "probe_path", now - 2, now + 1800, "/.env", "curl")
        s.write_access_batch(events, agg_deltas, detail_days=30, max_detail_rows=1000)

        summary_today = s.query_today_summary()
        assert summary_today == {"pv": 2, "uv": 1, "blocked": 5}

        overview = s.query_overview(7)
        assert overview["summary"]["pv"] == 2
        assert overview["summary"]["uv"] == 1
        assert overview["summary"]["blocked_count"] == 5
        assert overview["summary"]["active_bans"] == 1
        assert overview["summary"]["unique_regions"] == 1
        assert len(overview["trend"]["daily"]) == 1
        assert overview["trend"]["daily"][0]["bytes_sent"] == 10440
        assert len(overview["trend"]["hourly"]) == 1
        assert overview["modules"][0]["module"] == "blogs"
        assert overview["modules"][0]["hits"] == 2
        assert overview["top_members"][0]["member_name"] == "遠藤さくら"
        assert overview["geo_top"][0]["geo_country"] == "日本"
        assert overview["active_users"][0]["actor"] == "admin1"
        assert len(overview["top_ips"]) == 2
        assert overview["top_blocked_ips"][0]["ip"] == "198.51.100.99"

        # Visitors filters
        blocked_page = s.query_visitors(page=1, limit=20, blocked_only=True)
        assert blocked_page["total"] == 1
        assert blocked_page["items"][0]["blocked_reason"] == "auto_ban"
        assert blocked_page["items"][0]["geo_label"] == "美国"

        mod_page = s.query_visitors(page=1, limit=20, module="blogs", status_class="2xx", actor="admin1")
        assert mod_page["total"] == 1
        assert mod_page["items"][0]["member_name"] == "遠藤さくら"
    finally:
        s.close()


def test_check_and_record_admin_ip(tmp_path: Path):
    from src.security.store import SecurityStore

    s = SecurityStore(tmp_path / "sec.db")
    try:
        assert s.check_and_record_admin_ip("admin1", "203.0.113.10", "日本 东京", now=100.0) is True
        assert s.check_and_record_admin_ip("admin1", "203.0.113.10", "日本 东京", now=200.0) is False
        assert s.check_and_record_admin_ip("admin1", "203.0.113.11", "日本 大阪", now=300.0) is True
        assert s.check_and_record_admin_ip("admin2", "203.0.113.10", "日本 东京", now=400.0) is True
    finally:
        s.close()


def test_auth_lockout_persists_across_store_reset_and_isolates_by_auth_db_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src import auth
    from src.security.store import get_store, reset_store_for_tests

    db_dir_a = tmp_path / "a"
    db_dir_b = tmp_path / "b"
    db_dir_a.mkdir()
    db_dir_b.mkdir()

    monkeypatch.setattr(auth, "AUTH_DB_PATH", db_dir_a / "auth.db")
    store_a = get_store()
    assert store_a.db_path == db_dir_a / "access_security.db"

    now_val = 2_000_000_000.0
    monkeypatch.setattr(auth.time, "time", lambda: now_val)

    for _ in range(auth.MAX_FAILURES):
        auth.record_failure("198.51.100.44")
    assert auth.is_locked_out("198.51.100.44") == float(auth.LOCK_SECONDS)

    # Simulate process restart by resetting the store singleton
    reset_store_for_tests()
    assert auth.is_locked_out("198.51.100.44") == float(auth.LOCK_SECONDS)

    # Switching AUTH_DB_PATH automatically isolates the store
    monkeypatch.setattr(auth, "AUTH_DB_PATH", db_dir_b / "auth.db")
    store_b = get_store()
    assert store_b.db_path == db_dir_b / "access_security.db"
    assert auth.is_locked_out("198.51.100.44") == 0.0

    # Switch back and verify clear_failures clears persisted state
    monkeypatch.setattr(auth, "AUTH_DB_PATH", db_dir_a / "auth.db")
    assert auth.is_locked_out("198.51.100.44") == float(auth.LOCK_SECONDS)
    auth.clear_failures("198.51.100.44")
    reset_store_for_tests()
    assert auth.is_locked_out("198.51.100.44") == 0.0


def test_auth_lockout_falls_back_to_memory_on_db_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src import auth
    from src.security import store as sec_store

    def _boom(*_args, **_kwargs):
        raise sqlite3.OperationalError("simulated read-only db")

    monkeypatch.setattr(sec_store, "get_store", _boom)
    monkeypatch.setattr(auth.time, "time", lambda: 5000.0)

    for _ in range(auth.MAX_FAILURES):
        auth.record_failure("203.0.113.77")
    assert auth.is_locked_out("203.0.113.77") == float(auth.LOCK_SECONDS)
    auth.clear_failures("203.0.113.77")
    assert auth.is_locked_out("203.0.113.77") == 0.0


def test_private_ip_detection_and_geo_normalization():
    from src.security.geoip import format_geo_display, is_private_lan_ip, normalize_geo_fields

    for priv in ("10.0.0.1", "172.20.0.1", "192.168.1.50", "127.0.0.1", "::1", "::ffff:172.18.0.1", "fc00::1", "fe80::1"):
        assert is_private_lan_ip(priv) is True, priv
    for pub in ("198.51.100.77", "203.0.113.50", "192.0.2.1", "8.8.8.8", "", "?"):
        assert is_private_lan_ip(pub) is False, pub

    assert normalize_geo_fields("Japan", "Tokyo", "Tokyo") == ("日本", "东京", "")
    assert format_geo_display("Japan", "Tokyo", "Tokyo") == "日本 · 东京"
    assert format_geo_display("US", "California", "Los Angeles") == "美国 · 加利福尼亚 · 洛杉矶"
    assert normalize_geo_fields("日本", "東京都", "渋谷区") == ("日本", "東京都", "渋谷区")
    assert format_geo_display("HK", "Hong Kong", "") == "中国香港"


def test_overview_and_visitors_scope_private_and_geo_merge(tmp_path: Path):
    from src.security.store import SecurityStore

    s = SecurityStore(tmp_path / "sec_filter.db")
    try:
        now = time.time()
        events = [
            {
                "ts": now - 10,
                "ip": "172.20.0.1",
                "actor": "admin1",
                "role": "admin",
                "method": "GET",
                "path_group": "/api/ai/presets",
                "raw_path": "/api/ai/presets",
                "module": "admin",
                "status": 200,
                "latency_ms": 5.0,
                "bytes_sent": 100,
                "blocked_reason": "",
            },
            {
                "ts": now - 9,
                "ip": "192.168.1.50",
                "actor": "",
                "role": "",
                "method": "GET",
                "path_group": "/api/archive/blogs",
                "raw_path": "/api/archive/blogs",
                "module": "blogs",
                "status": 200,
                "latency_ms": 6.0,
                "bytes_sent": 200,
                "blocked_reason": "",
            },
            {
                "ts": now - 8,
                "ip": "203.0.113.10",
                "geo_country": "Japan",
                "geo_province": "Tokyo",
                "geo_city": "",
                "geo_label": "Japan · Tokyo · JP",
                "actor": "",
                "role": "",
                "method": "GET",
                "path_group": "/api/archive/blogs",
                "raw_path": "/api/archive/blogs",
                "module": "blogs",
                "status": 200,
                "latency_ms": 8.0,
                "bytes_sent": 300,
                "blocked_reason": "",
            },
            {
                "ts": now - 7,
                "ip": "203.0.113.11",
                "geo_country": "日本",
                "geo_province": "东京",
                "geo_city": "东京",
                "geo_label": "日本 · 东京",
                "actor": "viewer1",
                "role": "viewer",
                "method": "GET",
                "path_group": "/api/archive/messages",
                "raw_path": "/api/archive/messages",
                "module": "messages",
                "status": 200,
                "latency_ms": 9.0,
                "bytes_sent": 400,
                "blocked_reason": "",
            },
            {
                "ts": now - 6,
                "ip": "203.0.113.12",
                "actor": "viewer1",
                "role": "viewer",
                "method": "POST",
                "path_group": "/api/auth/login",
                "raw_path": "/api/auth/login",
                "module": "auth",
                "status": 200,
                "latency_ms": 7.0,
                "bytes_sent": 150,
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
                "status": 403,
                "latency_ms": 1.0,
                "bytes_sent": 50,
                "blocked_reason": "waf_probe",
            },
        ]
        s.write_access_batch(events, [], detail_days=30, max_detail_rows=1000)

        ov_ex = s.query_overview(7, scope="exclude_admin", exclude_private=True)
        assert ov_ex["data_source"] == "events"
        assert ov_ex["summary"]["pv"] == 3
        assert ov_ex["summary"]["uv"] == 3
        assert ov_ex["summary"]["blocked_count"] == 1
        assert ov_ex["summary"]["unique_regions"] == 1
        assert len(ov_ex["geo_top"]) == 1
        assert ov_ex["geo_top"][0]["label"] == "日本 · 东京"
        assert ov_ex["geo_top"][0]["hits"] == 2
        assert all(it["ip"] not in {"172.20.0.1", "192.168.1.50"} for it in ov_ex["top_ips"])

        ov_arch = s.query_overview(7, scope="archive_only", exclude_private=True)
        assert ov_arch["summary"]["pv"] == 2
        assert ov_arch["summary"]["blocked_count"] == 0

        vis_ex = s.query_visitors(page=1, limit=50, days=7, scope="exclude_admin", exclude_private=True)
        assert vis_ex["total"] == 4
        assert all(it["ip"] not in {"172.20.0.1", "192.168.1.50"} for it in vis_ex["items"])

        vis_arch = s.query_visitors(page=1, limit=50, days=7, scope="archive_only", exclude_private=True)
        assert vis_arch["total"] == 2
    finally:
        s.close()
