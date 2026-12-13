"""Regression tests for stale-resume watermark re-bootstrap and max post age cutoff."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

from src.social.fetchers.instagram_fetcher import InstagramFetcher
from src.social.fetchers.tiktok_fetcher import TikTokFetcher
from src.social.fetchers.x_fetcher import XFetcher, _RawTweet
from src.social.store import SocialStore


def _base_config(**social_overrides) -> dict:
    return {
        "social": {
            "resume_skip_after_hours": 24,
            "max_post_age_hours": 48,
            **social_overrides,
        },
        "platforms": {
            "x": {"enabled": True, "accounts": ["acc"], "first_run_skip": True},
            "instagram": {
                "enabled": True,
                "accounts": ["acc"],
                "first_run_skip": True,
                "anonymous_ssr_enabled": True,
            },
            "tiktok": {"enabled": True, "accounts": ["acc"], "first_run_skip": True},
        },
    }


def test_continuous_polling_touches_watermark_and_delivers_fresh_x_posts(monkeypatch, tmp_path: Path):
    store = SocialStore(str(tmp_path / "social.db"))
    try:
        fetcher = XFetcher(_base_config(), store=store)
        now = time.time()
        store.mark_bootstrapped("x", "acc", "")
        # Simulate recent poll 1 hour ago
        store.touch_polled("x", "acc", "", now=now - 3600)

        tweets = [
            _RawTweet(
                tweet_id="101",
                text="fresh tweet",
                created_ts=now - 600,
                author="Acc",
                screen_name="acc",
            )
        ]
        monkeypatch.setattr(fetcher, "_fetch_timeline", lambda _acc: tweets)

        posts = fetcher._fetch_account("acc")
        assert [p.post_id for p in posts] == ["x_101"]
        assert store.get_last_polled_time("x", "acc", "") >= now - 5

        # Empty poll while bootstrapped also refreshes last_polled_at
        t_before = store.get_last_polled_time("x", "acc", "")
        time.sleep(0.01)
        monkeypatch.setattr(fetcher, "_fetch_timeline", lambda _acc: [])
        assert fetcher._fetch_account("acc") == []
        assert store.get_last_polled_time("x", "acc", "") >= t_before
    finally:
        store.close()


def test_long_paused_account_silently_rebootstraps_on_resume(monkeypatch, tmp_path: Path):
    store = SocialStore(str(tmp_path / "social.db"))
    try:
        fetcher = XFetcher(_base_config(), store=store)
        now = time.time()
        store.mark_bootstrapped("x", "acc", "")
        # Paused for 72h (> 24h default)
        store.touch_polled("x", "acc", "", now=now - 72 * 3600)

        backlogged = [
            _RawTweet(
                tweet_id="201",
                text="backlogged tweet 1",
                created_ts=now - 5 * 3600,
                author="Acc",
                screen_name="acc",
            ),
            _RawTweet(
                tweet_id="202",
                text="backlogged tweet 2",
                created_ts=now - 1 * 3600,
                author="Acc",
                screen_name="acc",
            ),
        ]
        monkeypatch.setattr(fetcher, "_fetch_timeline", lambda _acc: backlogged)

        # First poll after long pause MUST rebuild baseline silently and push 0
        assert fetcher._fetch_account("acc") == []
        assert store.is_sent("x", "x_201")
        assert store.is_sent("x", "x_202")
        assert store.get_last_polled_time("x", "acc", "") >= now - 5

        # Next genuine tweet after resume IS delivered
        next_batch = backlogged + [
            _RawTweet(
                tweet_id="203",
                text="new tweet after resume",
                created_ts=time.time(),
                author="Acc",
                screen_name="acc",
            )
        ]
        monkeypatch.setattr(fetcher, "_fetch_timeline", lambda _acc: next_batch)
        resumed = fetcher._fetch_account("acc")
        assert [p.post_id for p in resumed] == ["x_203"]
    finally:
        store.close()


def test_legacy_db_migration_uses_recent_seen_items_for_active_vs_paused(tmp_path: Path):
    db_path = tmp_path / "legacy_social.db"
    now = time.time()
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE seen_items (platform TEXT, item_id TEXT, account TEXT, kind TEXT, seen_at REAL, sent_at REAL, PRIMARY KEY (platform, item_id))"
    )
    conn.execute(
        "CREATE TABLE account_bootstrap (platform TEXT, account TEXT, kind TEXT DEFAULT '', done_at REAL DEFAULT 0, PRIMARY KEY (platform, account, kind))"
    )
    # Active IG account: done_at months ago, but sent_at 1h ago
    conn.execute(
        "INSERT INTO account_bootstrap (platform, account, kind, done_at) VALUES ('instagram', 'active_ig', 'feed', ?)",
        (now - 90 * 86400,),
    )
    conn.execute(
        "INSERT INTO seen_items (platform, item_id, account, kind, seen_at, sent_at) VALUES ('instagram', 'instagram_1', 'active_ig', 'post', ?, ?)",
        (now - 3600, now - 3600),
    )
    # Paused X account: done_at months ago, last sent_at 7 days ago
    conn.execute(
        "INSERT INTO account_bootstrap (platform, account, kind, done_at) VALUES ('x', 'paused_x', '', ?)",
        (now - 90 * 86400,),
    )
    conn.execute(
        "INSERT INTO seen_items (platform, item_id, account, kind, seen_at, sent_at) VALUES ('x', 'x_1', 'paused_x', 'post', ?, ?)",
        (now - 7 * 86400, now - 7 * 86400),
    )
    conn.commit()
    conn.close()

    store = SocialStore(str(db_path))
    try:
        active_ts = store.get_last_polled_time("instagram", "active_ig", "feed")
        paused_ts = store.get_last_polled_time("x", "paused_x", "")
        assert (now - active_ts) < 4000
        assert (now - paused_ts) > 6 * 86400
    finally:
        store.close()


def test_max_post_age_hours_drops_historical_posts_across_platforms(monkeypatch, tmp_path: Path):
    store = SocialStore(str(tmp_path / "social.db"))
    now = time.time()
    try:
        # 1. X: keep fresh & timestamp-less, drop > 48h
        xf = XFetcher(_base_config(), store=store)
        store.mark_bootstrapped("x", "acc", "")
        store.touch_polled("x", "acc", "", now=now - 60)
        tweets = [
            _RawTweet(tweet_id="old", text="too old", created_ts=now - 72 * 3600, author="Acc", screen_name="acc"),
            _RawTweet(tweet_id="nots", text="no timestamp", created_ts=0.0, author="Acc", screen_name="acc"),
            _RawTweet(tweet_id="fresh", text="recent", created_ts=now - 3600, author="Acc", screen_name="acc"),
        ]
        monkeypatch.setattr(xf, "_fetch_timeline", lambda _a: tweets)
        x_posts = xf._fetch_account("acc")
        assert [p.post_id for p in x_posts] == ["x_nots", "x_fresh"]
        assert store.is_sent("x", "x_old")

        # 2. Instagram Feed: drop > 48h, keep fresh
        dl = SimpleNamespace(timeout=15)
        igf = InstagramFetcher(_base_config(), store=store, downloader=dl)
        store.mark_bootstrapped("instagram", "acc", "feed")
        store.touch_polled("instagram", "acc", "feed", now=now - 60)
        monkeypatch.setattr(
            igf,
            "_list_feed_entries",
            lambda _a: [
                {"id": "old_ig", "url": "https://www.instagram.com/p/old_ig/", "timestamp": now - 96 * 3600, "title": "old", "kind": "post", "media": [{"type": "image", "url": "u"}]},
                {"id": "new_ig", "url": "https://www.instagram.com/p/new_ig/", "timestamp": now - 1800, "title": "new", "kind": "post", "media": [{"type": "image", "url": "u"}]},
            ],
        )
        img_file = tmp_path / "ig.jpg"
        img_file.write_bytes(b"img")
        monkeypatch.setattr(
            igf,
            "_build_feed_post",
            lambda _a, entry: SimpleNamespace(platform="instagram", post_id=f"instagram_{entry['id']}", media=[str(img_file)]),
        )
        ig_posts = igf._fetch_feed("acc")
        assert [p.post_id for p in ig_posts] == ["instagram_new_ig"]
        assert store.is_sent("instagram", "instagram_old_ig")

        # 3. TikTok: bootstrapped 90h ago (recent poll 60s ago) -> _filter_stale_posts drops > 48h, keeps fresh
        ttf = TikTokFetcher(_base_config(), store=store)
        with store._lock:
            store._conn.execute(
                "INSERT INTO account_bootstrap (platform, account, kind, done_at, last_polled_at) VALUES (?, ?, ?, ?, ?)",
                ("tiktok", "acc", "", now - 90 * 3600, now - 60),
            )
            store._conn.commit()
        monkeypatch.setattr(
            ttf,
            "_list_items",
            lambda _a: [
                {"item_id": "1", "post_id": "tiktok_1", "kind": "post", "url": "u1", "text": "old", "timestamp": now - 80 * 3600},
                {"item_id": "2", "post_id": "tiktok_2", "kind": "post", "url": "u2", "text": "new", "timestamp": now - 1200},
            ],
        )
        monkeypatch.setattr(
            ttf,
            "_build_post",
            lambda _a, item: SimpleNamespace(platform="tiktok", post_id=item["post_id"]),
        )
        tt_posts = ttf._fetch_account("acc")
        assert [p.post_id for p in tt_posts] == ["tiktok_2"]
        assert store.is_sent("tiktok", "tiktok_1")
    finally:
        store.close()


def test_disabling_resume_and_age_guards_preserves_old_behavior(monkeypatch, tmp_path: Path):
    store = SocialStore(str(tmp_path / "social.db"))
    try:
        cfg = _base_config(resume_skip_after_hours=0, max_post_age_hours=0)
        fetcher = XFetcher(cfg, store=store)
        now = time.time()
        store.mark_bootstrapped("x", "acc", "")
        store.touch_polled("x", "acc", "", now=now - 72 * 3600)

        tweets = [
            _RawTweet(
                tweet_id="old1",
                text="very old tweet",
                created_ts=now - 100 * 3600,
                author="Acc",
                screen_name="acc",
            )
        ]
        monkeypatch.setattr(fetcher, "_fetch_timeline", lambda _acc: tweets)
        posts = fetcher._fetch_account("acc")
        assert [p.post_id for p in posts] == ["x_old1"]
    finally:
        store.close()
