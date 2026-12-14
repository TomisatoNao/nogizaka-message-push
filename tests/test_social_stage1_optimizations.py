"""Stage 1 social monitoring optimizations tests (no external network, no long sleeps)."""

from __future__ import annotations

import logging
import threading
import time
from types import SimpleNamespace

import httpx

from src.social.fetchers.instagram_fetcher import InstagramFetcher
from src.social.fetchers.social_base import SocialFetcher
from src.social.fetchers.x_fetcher import XFetcher, _RawTweet
from src.social.http_client import new_social_http_client
from src.social.manager import _setup_social_logger, get_instagram_monitor_status
from src.social.scheduler import SocialScheduler


def test_social_http_client_retries_transient_connect_error_on_get(monkeypatch):
    client = new_social_http_client(retries=2, retry_backoff=0.0)
    calls = 0

    def fake_super_request(self_client, method, url, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("SSL: UNEXPECTED_EOF_WHILE_READING")
        return httpx.Response(200, request=httpx.Request(method, str(url)), text="ok")

    monkeypatch.setattr(httpx.Client, "request", fake_super_request)
    try:
        resp = client.get("https://example.test/data")
        assert resp.status_code == 200
        assert calls == 2
    finally:
        client.close()


def test_social_http_client_does_not_retry_post_or_http_status(monkeypatch):
    client = new_social_http_client(retries=2, retry_backoff=0.0)
    calls = 0

    def fake_post_request(self_client, method, url, **kwargs):
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("EOF")

    monkeypatch.setattr(httpx.Client, "request", fake_post_request)
    try:
        try:
            client.post("https://example.test/submit")
            raise AssertionError("expected ConnectError")
        except httpx.ConnectError:
            pass
        assert calls == 1
    finally:
        client.close()


def test_scheduler_notify_config_reload_wakes_idle_worker(monkeypatch):
    monkeypatch.setattr("src.social.scheduler.random.uniform", lambda _a, _b: 0.0)

    class _DummyFetcher(SocialFetcher):
        platform_name = "x"

        def __init__(self, cfg):
            super().__init__(cfg)
            self.fetch_calls = 0

        def _fetch_account(self, account):
            return []

        def fetch(self):
            self.fetch_calls += 1
            return []

    cfg: dict = {
        "social": {"idle_sleep_seconds": 60},
        "monitor_schedule": {"pause_content_monitors": False},
        "platforms": {"x": {"enabled": False, "interval_seconds": 60, "accounts": []}},
    }
    fetcher = _DummyFetcher(cfg)
    sched = SocialScheduler(cfg, [fetcher], lambda _p, _posts: [], threading.Lock())
    try:
        sched.start()
        deadline = time.monotonic() + 2.0
        while not sched._threads and time.monotonic() < deadline:
            time.sleep(0.01)

        # Hot-enable X and wake immediately (would wait 60s without notify_config_reload)
        cfg["platforms"]["x"]["enabled"] = True
        sched.notify_config_reload()

        deadline = time.monotonic() + 2.0
        while fetcher.fetch_calls == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert fetcher.fetch_calls >= 1
    finally:
        sched.stop()
        sched.join(timeout=2)


def test_setup_social_logger_does_not_duplicate_collink_logs(monkeypatch):
    recorded: list[str] = []

    def fake_log_all(msg, **_kwargs):
        recorded.append(str(msg))

    monkeypatch.setattr("src.logger.log_all", fake_log_all)
    collink_logger = logging.getLogger("collink")
    old_handlers = list(collink_logger.handlers)
    old_propagate = collink_logger.propagate
    old_level = collink_logger.level
    try:
        collink_logger.handlers.clear()
        _setup_social_logger()
        collink_logger.setLevel(logging.INFO)
        collink_logger.info("single emission check")
        assert sum("single emission check" in m for m in recorded) == 1
    finally:
        collink_logger.handlers[:] = old_handlers
        collink_logger.propagate = old_propagate
        collink_logger.setLevel(old_level)


def test_instagram_dual_interval_isolates_anonymous_and_cookie_modes(monkeypatch, tmp_path):
    monkeypatch.setattr("src.social.fetchers.instagram_fetcher.random.randint", lambda a, _b: a)
    monkeypatch.setattr("src.social.fetchers.social_base.random.randint", lambda a, _b: a)

    cfg = {
        "monitor_schedule": {"timezone": "Asia/Tokyo", "day_start_hour": 7, "night_start_hour": 0},
        "platforms": {
            "instagram": {
                "enabled": True,
                "anonymous_ssr_enabled": True,
                "anonymous_interval_range_seconds": [300, 600],
                "anonymous_night_interval_range_seconds": [900, 1200],
                "interval_range_seconds": [1800, 3600],
                "night_interval_range_seconds": [5400, 10800],
            }
        },
    }
    monkeypatch.setattr(
        "src.social.fetchers.instagram_fetcher.MonitorSchedule.interval_phase",
        lambda _self, _now: "day",
    )
    monkeypatch.setattr(
        "src.social.fetchers.social_base.MonitorSchedule.interval_phase",
        lambda _self, _now: "day",
    )

    anon_fetcher = InstagramFetcher(cfg, store=SimpleNamespace())
    monkeypatch.setattr("src.social.ig_session.resolve_cookies", lambda *_a: {})
    assert 300 <= anon_fetcher.get_interval() <= 600

    # When cookies exist, interval MUST return to the conservative logged-in range
    anon_fetcher._session.cookies.set("sessionid", "real-session")
    assert 1800 <= anon_fetcher.get_interval() <= 3600


def test_x_fetcher_only_queries_alts_for_fresh_unsent_tweets(monkeypatch, tmp_path):
    from src.social.store import SocialStore

    store = SocialStore(str(tmp_path / "social.db"))
    try:
        fetcher = XFetcher(
            {"platforms": {"x": {"enabled": True, "accounts": ["demo"], "first_run_skip": False}}},
            store=store,
        )
        store.mark_sent("x", "x_1", "demo", "post")
        recent_ts = time.time()
        tweets = [
            _RawTweet(
                tweet_id="1",
                text="already sent",
                created_ts=recent_ts - 120.0,
                author="Demo",
                screen_name="demo",
                media=[{"type": "image", "url": "https://pbs.twimg.com/media/1.jpg", "alt": ""}],
            ),
            _RawTweet(
                tweet_id="2",
                text="brand new",
                created_ts=recent_ts - 60.0,
                author="Demo",
                screen_name="demo",
                media=[{"type": "image", "url": "https://pbs.twimg.com/media/2.jpg", "alt": ""}],
            ),
        ]
        monkeypatch.setattr(fetcher, "_fetch_timeline", lambda _acc: tweets)
        alt_queried: list[str] = []
        monkeypatch.setattr(
            fetcher,
            "_tweet_alts",
            lambda tid: alt_queried.append(tid) or ["alt description"],
        )
        monkeypatch.setattr(fetcher, "_download_media", lambda _acc, t: [])
        # Return built media via simple bypass on _build_post media requirement
        monkeypatch.setattr(
            "src.social.fetchers.x_fetcher.XFetcher._download_media",
            lambda _self, _acc, _t: fetcher.build_media_items(["fake_file.jpg"]),
        )
        # Ensure MediaItem path exists so build_media_items produces non-empty
        img_file = tmp_path / "fake.jpg"
        img_file.write_bytes(b"img")
        monkeypatch.setattr(
            fetcher,
            "_download_media",
            lambda _acc, t: [SimpleNamespace(type="image", url="u", local_path=str(img_file), alt_text=t.media[0].get("alt", ""))],
        )

        posts = fetcher._fetch_account("demo")
        assert [p.post_id for p in posts] == ["x_2"]
        assert alt_queried == ["2"]
    finally:
        store.close()


def test_get_instagram_monitor_status_reports_mode_and_safety(monkeypatch):
    from src.social.ig_safety import get_guard
    import src.social.manager as mgr

    guard = get_guard()
    guard.reset()
    try:
        status = get_instagram_monitor_status()
        assert "running" in status
        assert "mode" in status
        assert "safety" in status
        assert "ssr_health" in status

        fake_ig = SimpleNamespace(
            platform_name="instagram",
            is_enabled=True,
            has_cookies=False,
            cfg={"anonymous_ssr_enabled": True},
            discovery_status=lambda: {"member_a": {"state": "ok"}},
        )
        monkeypatch.setattr(mgr, "_scheduler", SimpleNamespace(_fetchers=[fake_ig]))
        monkeypatch.setattr(mgr, "_shared_config", {})
        status2 = get_instagram_monitor_status()
        assert status2["running"] is True
        assert status2["mode"] == "anonymous_ssr"
        assert status2["accounts"] == {"member_a": {"state": "ok"}}
    finally:
        guard.reset()
