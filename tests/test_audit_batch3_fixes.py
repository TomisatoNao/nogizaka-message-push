"""Batch 3 deep-audit regression tests (social pipeline + platform delivery edge cases)."""

from __future__ import annotations

import asyncio
import gc
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest


# ── P1-R7a: LiveRecorder infinite loop when ffmpeg creates 0 files ──────────

def test_live_recorder_breaks_after_grace_when_ffmpeg_produces_zero_files(tmp_path: Path, monkeypatch):
    from src.social import live_recorder
    from src.social.live_recorder import LiveRecorder
    from src.social.store import SocialStore

    store = SocialStore(str(tmp_path / "social.db"))
    rec = LiveRecorder(
        platform="tiktok_live",
        account="tester",
        display_name="Tester",
        room_id="room_1",
        live_url="https://www.tiktok.com/@tester/live",
        title="Live Title",
        config={"social": {"live_record": {"save_dir": str(tmp_path)}}},
        platform_cfg={"end_grace_seconds": 10, "reconnect_delay_seconds": 5},
        downloader=SimpleNamespace(),
        store=store,
        session_key="tiktok_live:tester:room_1",
        session={"account": "tester", "room_id": "room_1"},
        stream_resolver=lambda: "https://example.com/live.flv",
    )
    calls = {"ffmpeg": 0}
    fake_now = {"t": 1000.0}

    def _fake_time() -> float:
        return fake_now["t"]

    def _fake_wait(timeout: float | None = None) -> bool:
        fake_now["t"] += float(timeout or 0)
        return False

    def _fake_ffmpeg(stream_url: str, start_no: int, container: str) -> int:
        calls["ffmpeg"] += 1
        return 0

    monkeypatch.setattr(live_recorder.time, "time", _fake_time)
    monkeypatch.setattr(rec._stop_evt, "wait", _fake_wait)
    rec._run_ffmpeg = _fake_ffmpeg
    rec.run()

    assert calls["ffmpeg"] >= 3
    assert "未产出有效录制文件" in rec._stop_reason


# ── P1-R7b: SocialForwarder.send_recording checks adapter return values ─────

def test_forwarder_send_recording_tracks_adapter_failures(monkeypatch):
    from config import config as cfg
    from src.social.forwarder import SocialForwarder

    monkeypatch.setattr(cfg, "ENABLE_TG_BOT", False)
    monkeypatch.setattr(cfg, "ENABLE_QQ_OFFICIAL_BOT", False)
    monkeypatch.setattr(cfg, "ENABLE_NAPCAT_QQ", True)
    monkeypatch.setattr(cfg, "NAPCAT_ROUTES", [{"group_id": 123456, "push_live": True}])

    forwarder = SocialForwarder(
        {
            "channels": {"tg": False, "napcat": True, "qq_official": False},
        }
    )

    result = SimpleNamespace(
        delivery_succeeded=False,
        display_name="测试成员",
        account="tester",
        start_str="2026-12-01 20:00",
        end_str="2026-12-01 20:30",
        duration_str="30m",
        size_str="100MB",
        output_dir="/tmp/rec",
        parts=["part1.flv"],
        note="",
    )

    monkeypatch.setattr(
        "src.social.forwarder.napcat.send_qq_message",
        AsyncMock(return_value=False),
    )
    forwarder.send_recording(result)
    assert result.delivery_succeeded is False

    monkeypatch.setattr(
        "src.social.forwarder.napcat.send_qq_message",
        AsyncMock(return_value=True),
    )
    forwarder.send_recording(result)
    assert result.delivery_succeeded is True


# ── P1-R8: Instagram _fetch_stories propagates Blocked / errors to guard ────

def test_instagram_fetch_stories_propagates_blocked_and_does_not_record_ok(tmp_path: Path, monkeypatch):
    from src.social.fetchers.instagram_fetcher import InstagramFetcher, InstagramSessionRejected
    from src.social.ig_safety import Blocked, get_guard
    from src.social.store import SocialStore

    store = SocialStore(str(tmp_path / "social.db"))
    config = {
        "social": {
            "platforms": {
                "instagram": {
                    "enabled": True,
                    "accounts": ["member_a"],
                    "include_feed": False,
                    "include_stories": True,
                }
            }
        }
    }
    fetcher = InstagramFetcher(config, store, downloader=None)
    fetcher._session.cookies.set("sessionid", "valid_token")
    fetcher._warm_session = lambda: None
    # Isolate Story path by disabling feed in resolved cfg
    monkeypatch.setattr(
        InstagramFetcher,
        "cfg",
        property(lambda self: {"enabled": True, "accounts": ["member_a"], "include_feed": False, "include_stories": True}),
    )

    guard = get_guard()
    ok_calls: list[int] = []
    risk_calls: list[Exception] = []
    monkeypatch.setattr(guard, "peek_blocked", lambda _cfg: None)
    monkeypatch.setattr(guard, "record_ok", lambda: ok_calls.append(1))
    monkeypatch.setattr(fetcher, "_note_risk", lambda exc: risk_calls.append(exc))

    # 1) Blocked must propagate out of _fetch_stories and NOT call record_ok
    def _raise_blocked(_acc: str):
        raise Blocked("冷却中")

    fetcher._api_story_entries = _raise_blocked
    with pytest.raises(Blocked):
        fetcher._fetch_stories("member_a")

    fetcher._fetch_account("member_a")
    assert ok_calls == []
    assert "member_a" not in fetcher._story_checked

    # 2) InstagramSessionRejected must propagate and trigger _note_risk (not record_ok)
    def _raise_rejected(_acc: str):
        raise InstagramSessionRejected("401 login_required")

    fetcher._api_story_entries = _raise_rejected
    with pytest.raises(InstagramSessionRejected):
        fetcher._fetch_stories("member_a")

    fetcher._fetch_account("member_a")
    assert ok_calls == []
    assert len(risk_calls) == 1
    assert isinstance(risk_calls[0], InstagramSessionRejected)


# ── P1-C6a: SocialScheduler._poll_once acquires lock around _forward ────────

def test_scheduler_poll_once_acquires_lock_around_forward():
    from src.social.models import Post
    from src.social.scheduler import SocialScheduler

    events: list[str] = []

    class _TrackingLock:
        def __enter__(self):
            events.append("enter")
            return self

        def __exit__(self, exc_type, exc, tb):
            events.append("exit")
            return False

    class _DummyFetcher:
        platform_name = "x"
        marked: list[Post] = []

        def fetch(self):
            return [Post(platform="x", post_id="1", author="a", text="hello")]

        def mark_synced(self, posts):
            self.marked = list(posts)

    def _forward(pname, posts):
        events.append(f"forward:{pname}:{len(posts)}")
        return posts

    sched = SocialScheduler(
        config={},
        fetchers=[],
        forward_cb=_forward,
        forward_lock=_TrackingLock(),
    )
    fetcher = _DummyFetcher()
    sched._poll_once(fetcher)

    assert events == ["enter", "forward:x:1", "exit"]
    assert len(fetcher.marked) == 1


# ── P1-C6b: manager.reload_social_service updates in-place without clear() ──

def test_manager_reload_social_service_avoids_clear(monkeypatch):
    from src.social import manager

    class _NoClearDict(dict):
        def clear(self):
            raise AssertionError("reload_social_service must not call _shared_config.clear()")

    shared = _NoClearDict({"keep": 1, "stale": 2})
    monkeypatch.setattr(manager, "_shared_config", shared)

    manager.reload_social_service({"keep": 10, "added": 3})

    assert dict(shared) == {"keep": 10, "added": 3}


# ── P1-L3a: ig_session closes all SQLite connections ────────────────────────

def test_ig_session_closes_sqlite_connections(tmp_path: Path, monkeypatch):
    from src.social import ig_session, sqlite_utils

    db_file = tmp_path / "social_ig.db"
    monkeypatch.setattr(ig_session, "DB_PATH", str(db_file))
    ig_session._INITIALIZED_DB_PATHS.clear()

    real_connect = sqlite_utils.connect
    opened: list[object] = []
    closed: list[object] = []

    class _TrackedConn:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def __setattr__(self, name, value):
            if name == "_inner":
                super().__setattr__(name, value)
            else:
                setattr(self._inner, name, value)

        def __enter__(self):
            return self._inner.__enter__()

        def __exit__(self, *args):
            return self._inner.__exit__(*args)

        def close(self):
            closed.append(self)
            return self._inner.close()

    def _tracking_connect(path):
        conn = _TrackedConn(real_connect(path))
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite_utils, "connect", _tracking_connect)

    ig_session.write_cookie_file({"sessionid": "abc"})
    assert ig_session.read_cookie_file()["sessionid"] == "abc"
    assert ig_session.cookie_store_version()[0] == "sqlite"
    ig_session.save_state(valid=True)
    assert ig_session.load_state()["valid"] is True
    ig_session.clear()

    assert len(opened) == 6
    assert len(closed) == 6


# ── P1-L3b: contracts weakref registries evict entries on GC ────────────────

def test_contracts_weakref_registries_evict_entries_on_gc():
    from src.social.contracts import (
        DeliveryResult,
        DeliveryTarget,
        _RESULT_OBSERVATIONS,
        _TARGET_RUNTIME,
    )

    target = DeliveryTarget("napcat", "1001").bind_runtime({"client": "dummy"}, route_id="napcat:1001")
    target_id = id(target)
    assert target_id in _TARGET_RUNTIME

    result = DeliveryResult("sent", 1, 1, 1, 0, media_sent=2, media_total=2, route_results=(True,))
    result_id = id(result)
    assert result_id in _RESULT_OBSERVATIONS

    del target
    del result
    gc.collect()

    assert target_id not in _TARGET_RUNTIME
    assert result_id not in _RESULT_OBSERVATIONS


# ── P1-R5: Photo-only blog card failure returns False and skips receipt ─────

def test_notifier_photo_only_blog_card_failure_skips_receipt(tmp_path: Path, monkeypatch):
    from config import config as cfg
    from src import blog_fetcher, notifier
    from src.delivery_receipts import durable_delivery_receipts

    db_path = tmp_path / "blog_receipts.db"
    blog_fetcher.close_blog_db()
    monkeypatch.setattr(blog_fetcher, "BLOG_DB_PATH", db_path)
    blog_fetcher.init_blog_db()

    card_file = tmp_path / "card.png"
    card_file.write_bytes(b"\x89PNG\r\n\x1a\nfake")

    monkeypatch.setattr(cfg, "ENABLE_NAPCAT_QQ", True)
    monkeypatch.setattr(cfg, "ENABLE_QQ_OFFICIAL_BOT", False)
    monkeypatch.setattr(cfg, "ENABLE_TG_BOT", False)
    monkeypatch.setattr(cfg, "NAPCAT_ROUTES", [{"group_id": 555001, "push_blog": True, "blog_card_mode": "card_only"}])

    async def _fake_send_qq_message(group_id: int, segments: list[dict], **_kwargs) -> bool:
        if segments and segments[0].get("type") == "image":
            return False
        return True

    monkeypatch.setattr("src.platforms.napcat.send_qq_message", _fake_send_qq_message)
    monkeypatch.setattr("src.blog_card_renderer.render_blog_card", AsyncMock(return_value=card_file))
    monkeypatch.setattr("src.notifier.asyncio.sleep", AsyncMock())

    blog_url = "https://www.nogizaka46.com/s/n46/diary/detail/99901"
    post = {
        "group_key": "nogizaka",
        "author": "测试成员",
        "title": "照片博客",
        "body": "",
        "url": blog_url,
        "published_at": "2026/12/01",
    }
    with durable_delivery_receipts():
        ok = asyncio.run(notifier.send_blog_post(post))

    assert ok is False
    receipts = blog_fetcher.get_blog_delivery_receipts(blog_url, "napcat:555001")
    assert "header" in receipts
    assert "card_or_body" not in receipts
    blog_fetcher.close_blog_db()


# ── P1-R6: QQ Official _post_json retries once after 401 when max_retries=1 ─

def test_qq_official_post_json_retries_once_after_401_with_max_retries_1():
    from src.platforms.qq_official_client import QQOfficialClient

    client = QQOfficialClient(app_id="123", client_secret="sec", name="test_bot")
    client._access_token = "expired_token"
    client._wait_rate_limit = AsyncMock()
    client.ensure_access_token = AsyncMock(side_effect=lambda **_kw: setattr(client, "_access_token", "fresh_token") or True)

    responses = [
        httpx.Response(401, text="token expired"),
        httpx.Response(200, json={"id": "msg_1"}),
    ]
    call_count = {"n": 0}

    async def _fake_safe_post(url, *, json_body, headers, timeout):
        idx = call_count["n"]
        call_count["n"] += 1
        return responses[idx]

    client._safe_post = _fake_safe_post
    resp = asyncio.run(client._post_json("https://api.sgroup.qq.com/v2/groups/g1/messages", {"content": "hi"}, max_retries=1))

    assert resp is not None
    assert resp.status_code == 200
    assert call_count["n"] == 2
    assert client.ensure_access_token.await_count == 1

    # Consecutive 401s must not infinite-loop
    call_count["n"] = 0
    responses[:] = [httpx.Response(401, text="expired1"), httpx.Response(401, text="expired2")]
    resp2 = asyncio.run(client._post_json("https://api.sgroup.qq.com/v2/groups/g1/messages", {"content": "hi"}, max_retries=1))
    assert resp2 is None
    assert call_count["n"] == 2


# ── P2-1: NapCat circuit breaker "offline" vs "qq_offline" alignment ────────

def test_napcat_circuit_breaker_offline_recovery_and_qq_offline_guard():
    from src.platforms.napcat import NapCatSendGate, NapCatSendOutcome

    cb = NapCatSendGate()

    # 1) set_session_state("offline") -> blocked; set_session_state("online") -> unblocked
    cb.set_session_state("offline")
    assert cb.is_blocked() is True
    assert cb.snapshot()["blocked_reason"] == "offline"

    cb.set_session_state("online")
    assert cb.is_blocked() is False
    assert cb.snapshot()["blocked_reason"] is None

    # 2) qq_offline from delivery outcome must NOT be cleared by a concurrent ok=True
    cb.record(NapCatSendOutcome(ok=False, error_code="qq_offline"))
    assert cb.is_blocked() is True
    assert cb.snapshot()["session_state"] == "qq_offline"

    cb.record(NapCatSendOutcome(ok=True))
    assert cb.is_blocked() is True  # still blocked until probe reports online

    cb.set_session_state("online")
    assert cb.is_blocked() is False
