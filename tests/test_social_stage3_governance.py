"""Stage 3 governance tests: safe cleanup, 24h SSR telemetry/alerting, unrouted short-circuit."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from src.social.fetchers.instagram_fetcher import InstagramFetcher
from src.social.ig_safety import get_guard
from src.social.media_cleanup import cleanup_unarchived_social_media, collect_archived_media_paths
from src.social.models import MediaItem, Post
from src.social.service import SocialService


def test_cleanup_preserves_archived_files_and_deletes_expired_orphans(tmp_path: Path):
    base = tmp_path
    media_root = base / "data" / "social_media" / "instagram" / "acc"
    rec_dir = base / "recordings" / "showroom" / "acc"
    media_root.mkdir(parents=True)
    rec_dir.mkdir(parents=True)

    archived_old = media_root / "archived.jpg"
    orphan_old = media_root / "old_dir" / "orphan_old.jpg"
    orphan_fresh = media_root / "orphan_fresh.jpg"
    recording_old = rec_dir / "part_001.mp4"
    orphan_old.parent.mkdir(parents=True)

    for p in (archived_old, orphan_old, orphan_fresh, recording_old):
        p.write_bytes(b"0123456789")

    now = 2_000_000_000.0
    old_mtime = now - 20 * 86400
    fresh_mtime = now - 2 * 86400
    os.utime(archived_old, (old_mtime, old_mtime))
    os.utime(orphan_old, (old_mtime, old_mtime))
    os.utime(recording_old, (old_mtime, old_mtime))
    os.utime(orphan_fresh, (fresh_mtime, fresh_mtime))

    archive_db = base / "data" / "archive.db"
    conn = sqlite3.connect(archive_db)
    conn.execute("CREATE TABLE posts (post_id TEXT PRIMARY KEY, media TEXT)")
    conn.execute(
        "INSERT INTO posts (post_id, media) VALUES (?, ?)",
        ("p1", json.dumps([{"path": "data/social_media/instagram/acc/archived.jpg"}])),
    )
    conn.commit()
    conn.close()

    audit_log = base / "data" / "instagram_ssr_audit.jsonl"
    audit_log.write_text("\n".join(f'{{"i": {i}}}' for i in range(400)) + "\n", encoding="utf-8")

    cfg = {
        "social": {
            "media_cleanup_enabled": True,
            "media_retention_days": 14,
            "audit_log_max_bytes": 1024,
        },
        "platforms": {
            "instagram": {"download_dir": "data/social_media/instagram"},
            "x": {"download_dir": "data/social_media/x"},
            "tiktok": {"download_dir": "data/social_media/tiktok"},
        },
    }

    protected = collect_archived_media_paths(archive_db, base_dir=base)
    assert archived_old.resolve() in protected

    summary = cleanup_unarchived_social_media(
        cfg,
        archive_db_path=archive_db,
        audit_log_path=audit_log,
        base_dir=base,
        now=now,
    )
    assert summary["aborted"] is False
    assert summary["deleted_files"] == 1
    assert summary["skipped_archived"] == 1
    assert summary["audit_trimmed"] is True
    assert archived_old.exists()
    assert orphan_fresh.exists()
    assert recording_old.exists()
    assert not orphan_old.exists()
    assert not orphan_old.parent.exists()


def test_cleanup_aborts_fail_closed_if_archive_db_corrupt(tmp_path: Path):
    base = tmp_path
    media_root = base / "data" / "social_media" / "instagram"
    media_root.mkdir(parents=True)
    target = media_root / "keep_me.jpg"
    target.write_bytes(b"data")
    now = 2_000_000_000.0
    old_mtime = now - 30 * 86400
    os.utime(target, (old_mtime, old_mtime))

    bad_db = base / "data" / "archive.db"
    bad_db.write_bytes(b"not a sqlite file")

    cfg = {
        "social": {"media_cleanup_enabled": True, "media_retention_days": 14},
        "platforms": {"instagram": {"download_dir": "data/social_media/instagram"}},
    }
    summary = cleanup_unarchived_social_media(cfg, archive_db_path=bad_db, base_dir=base, now=now)
    assert summary["aborted"] is True
    assert summary["deleted_files"] == 0
    assert target.exists()


def test_ssr_health_24h_and_consecutive_failure_alert(monkeypatch):
    guard = get_guard()
    guard.reset()
    try:
        alerts: list[str] = []
        cfg = {
            "platforms": {
                "instagram": {
                    "enabled": True,
                    "anonymous_ssr_enabled": True,
                    "accounts": ["acc1"],
                    "safety": {
                        "ssr_alert_threshold": 3,
                        "ssr_alert_cooldown_seconds": 3600,
                        "quiet_hours": [0, 0],
                    },
                }
            }
        }
        fetcher = InstagramFetcher(cfg, on_session_lost=alerts.append)
        monkeypatch.setattr("src.social.ig_session.resolve_cookies", lambda *_a: {})
        monkeypatch.setattr(
            fetcher._session,
            "get",
            lambda *_a, **_kw: type("_R", (), {"status_code": 200, "url": "https://www.instagram.com/acc1/", "text": "<html>no ssr</html>"})(),
        )

        # 3 consecutive shell rounds should emit 1 alert (and not spam on round 4)
        for _ in range(4):
            fetcher.fetch()

        assert len(alerts) == 1
        assert "连续 3 轮全部失败" in alerts[0]

        health = guard.ssr_health_24h()
        assert health["total"] == 4
        assert health["shell"] == 4
        assert health["ok"] == 0
        assert health["success_rate"] == 0.0
        assert health["consecutive_round_failures"] == 4
    finally:
        guard.reset()


def test_service_process_post_short_circuits_unrouted_when_configured():
    class _SpyDownloader:
        def __init__(self):
            self.called = 0

        def download(self, _post):
            self.called += 1

    class _SpyPrep:
        def __init__(self):
            self.called = 0

        def prepare(self, _post, *, translate=True):
            self.called += 1
            raise AssertionError("should not translate unrouted post")

    class _EmptyPlanner:
        def plan(self, _post, _targets=None):
            return []

    class _SpyDelivery:
        def __init__(self):
            self.planner = _EmptyPlanner()

        def deliver_post(self, *_args, **_kwargs):
            raise AssertionError("should not deliver")

    dl = _SpyDownloader()
    prep = _SpyPrep()
    svc = SocialService(
        {"social": {"skip_unrouted_archive": True}},
        downloader=dl,
        preparation=prep,
        delivery_service=_SpyDelivery(),
    )
    post = Post(
        platform="instagram",
        post_id="p_unrouted",
        author="a",
        text="hello",
        media=[MediaItem(type="image", url="https://example.test/1.jpg")],
    )
    res = svc.process_post(post, translate=True, download=True, archive=True)
    assert res.completed is True
    assert res.archived is False
    assert res.delivery is not None and res.delivery.outcome == "no_route"
    assert dl.called == 0
    assert prep.called == 0
