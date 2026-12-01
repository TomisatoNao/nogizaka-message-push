"""Batch 4 deep-audit regression tests (remaining P1 & P2 remediation)."""

from __future__ import annotations

import asyncio
import random
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest


# ── P2-4: credentials lock helpers outside running event loop ───────────────

def test_credentials_locks_work_outside_event_loop():
    from src.config import credentials

    lock1 = credentials._get_refresh_lock("acc_no_loop_test")
    lock2 = credentials._get_file_lock("file_no_loop_test")
    assert isinstance(lock1, asyncio.Lock)
    assert isinstance(lock2, asyncio.Lock)


# ── P1-C3: credentials persistence failure must not mutate in-memory token ──

def test_credentials_mobile_persistence_failure_keeps_old_token(monkeypatch):
    from src.config import credentials

    acc_id = "_test_p1_c3_mobile"
    monkeypatch.setitem(
        credentials.ACCOUNT_CREDS,
        acc_id,
        {"token": "old_tok", "refresh_token": "old_rt"},
    )
    monkeypatch.setattr(credentials, "is_account_fetch_available", lambda _aid: (True, ""))
    monkeypatch.setattr(credentials, "_save_mobile_cred", lambda *_a, **_k: False)
    monkeypatch.setattr(credentials, "_report_refresh_failure", AsyncMock())
    monkeypatch.setattr(
        credentials,
        "_post",
        AsyncMock(return_value=httpx.Response(200, json={"access_token": "new_tok", "refresh_token": "new_rt"})),
    )

    ok = asyncio.run(
        credentials.refresh_mobile_token(
            acc_id,
            None,
            old_token="old_tok",
            account_cfg={"mobile_group": "nogizaka", "init_refresh_token": "old_rt"},
        )
    )
    assert ok is False
    # Token in memory MUST remain old_tok so waiting coroutines don't treat it as refreshed
    assert credentials.ACCOUNT_CREDS[acc_id]["token"] == "old_tok"
    assert credentials.ACCOUNT_CREDS[acc_id]["refresh_token"] == "old_rt"


# ── P1-C4: CancelledError during refresh records transient cooldown ─────────

def test_credentials_refresh_cancelled_records_cooldown(monkeypatch):
    from src.config import credentials

    acc_id = "_test_p1_c4_cancel"
    monkeypatch.setitem(
        credentials.ACCOUNT_CREDS,
        acc_id,
        {"token": "old_tok", "refresh_token": "old_rt"},
    )
    monkeypatch.setattr(credentials, "is_account_fetch_available", lambda _aid: (True, ""))
    recorded: list[tuple[str, str]] = []
    monkeypatch.setattr(
        credentials,
        "_record_refresh_failure",
        lambda aid, kind, detail="": recorded.append((aid, kind)),
    )

    async def _cancel_post(*_a, **_k):
        raise asyncio.CancelledError()

    monkeypatch.setattr(credentials, "_post", _cancel_post)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            credentials.refresh_mobile_token(
                acc_id,
                None,
                old_token="old_tok",
                account_cfg={"mobile_group": "nogizaka", "init_refresh_token": "old_rt"},
            )
        )

    assert recorded == [(acc_id, "transient_network")]


# ── P1-C5 & P1-R5 sub: tgbot atomic _bots swap & durable album no-resend ───

def test_tgbot_durable_media_group_failure_does_not_resend_individually():
    from src.delivery_receipts import durable_delivery_receipts
    from src.platforms.tgbot import TGBot

    bot = TGBot(name="t1", remark="", token="123456:SECRET_TOK", target_chat="-1001")
    bot._bot = SimpleNamespace(send_media_group=AsyncMock())
    bot._send_with_retry = AsyncMock(return_value=False)
    post_media_mock = AsyncMock(return_value=True)
    bot._post_media = post_media_mock

    with durable_delivery_receipts():
        ok = asyncio.run(
            bot.send_media_group_photos(["https://example.com/1.jpg", "https://example.com/2.jpg"])
        )

    assert ok is False
    assert post_media_mock.await_count == 0


# ── P1-C7: napcat_listener cancel does not mark job completed ───────────────

def test_napcat_listener_cancelled_worker_preserves_pending_job(tmp_path: Path):
    from src.platforms.napcat_listener import (
        NapCatInboundJob,
        NapCatInboundListener,
        init_inbound_db,
        load_pending_inbound_jobs,
        save_inbound_job,
    )

    db_path = tmp_path / "inbound.db"
    conn = init_inbound_db(db_path)
    job = NapCatInboundJob(
        group_id="1001",
        user_id="2002",
        message_id="m1",
        url="https://x.com/user/status/1",
        received_at=1000.0,
        item_key="msg:m1:0",
    )
    save_inbound_job(conn, job.item_key, "msg:m1", job)

    listener = NapCatInboundListener(config_provider=lambda: {})
    listener._db_path = db_path
    listener._db = conn
    listener._queue.put_nowait(job)
    listener._stop_event = asyncio.Event()

    async def _slow_process(_job):
        await asyncio.sleep(10)

    listener._process_job = _slow_process

    async def _run():
        task = asyncio.create_task(listener._worker(0))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(_run())

    pending = load_pending_inbound_jobs(conn, limit=10)
    assert len(pending) == 1
    assert pending[0][0] == "msg:m1:0"
    conn.close()


# ── P2-5: process_lock verifies _is_python_process on recycled PID ──────────

def test_process_lock_ignores_recycled_non_python_pid(tmp_path: Path, monkeypatch):
    from src.app_modules import process_lock

    pid_file = tmp_path / "app.pid"
    pid_file.write_text("99999", encoding="utf-8")

    monkeypatch.setattr(process_lock, "PID_FILE", str(pid_file))
    monkeypatch.setattr(process_lock, "_is_pid_running", lambda pid: True)
    monkeypatch.setattr(process_lock, "_is_python_process", lambda pid: False)

    process_lock._acquire_instance_lock()
    try:
        assert int(pid_file.read_text(encoding="utf-8").strip()) > 0
    finally:
        process_lock._release_instance_lock()


# ── P1-R3: archive voice/audio dir discovery ────────────────────────────────

def test_archive_find_media_bytes_checks_audio_dir(tmp_path: Path, monkeypatch):
    from src import archive

    member_dir = tmp_path / "MemberA" / "2026" / "12" / "audio"
    member_dir.mkdir(parents=True)
    audio_file = member_dir / "20261201_120000_7788.m4a"
    audio_file.write_bytes(b"FAKE_AUDIO_BYTES")

    monkeypatch.setattr(archive, "_member_root", lambda _name: tmp_path / "MemberA")

    found = archive.find_media_bytes_by_url("MemberA", "https://example.com/media/7788.m4a")
    assert found == b"FAKE_AUDIO_BYTES"


# ── P1-L4: qq_official_media enforces streaming size limit & strips cross-origin auth ─

def test_qq_official_media_streams_limit_and_strips_cross_origin_auth(monkeypatch):
    from config import config as cfg
    from src.platforms import qq_official_media

    seen_headers: list[dict[str, str]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        if request.url.host == "api.message.nogizaka46.com":
            return httpx.Response(302, headers={"Location": "https://cdn.other-host.test/pic.jpg"})
        if request.url.path == "/huge.bin":
            return httpx.Response(200, content=b"x" * 2048)
        return httpx.Response(200, content=b"OK_IMAGE")

    transport = httpx.MockTransport(_handler)
    monkeypatch.setattr(cfg, "QQ_OFFICIAL_MEDIA_MAX_BYTES", 512)
    monkeypatch.setattr(cfg, "QQ_OFFICIAL_MEDIA_TIMEOUT", 10)

    async def _run():
        async with httpx.AsyncClient(transport=transport) as client:
            monkeypatch.setattr(qq_official_media, "_client", client)
            data = await qq_official_media._download_media(
                "https://api.message.nogizaka46.com/media/1",
                source_headers={"Authorization": "Bearer secret", "Cookie": "sid=abc"},
            )
            assert data == b"OK_IMAGE"
            assert len(seen_headers) == 2
            assert "authorization" not in {k.lower() for k in seen_headers[1]}
            assert "cookie" not in {k.lower() for k in seen_headers[1]}

            # Oversized payload rejected cleanly
            huge = await qq_official_media._download_media("https://cdn.other-host.test/huge.bin", {})
            assert huge is None

    asyncio.run(_run())


# ── P1-R7 sub: tiktok_live completion delivery skips already notified_end ───

def test_tiktok_live_completion_delivery_skips_when_notified_end_set(tmp_path: Path):
    from src.social.fetchers.tiktok_live_fetcher import TikTokLiveFetcher
    from src.social.store import SocialStore

    store = SocialStore(str(tmp_path / "social.db"))
    skey = "tiktok_live:member_x:room_99"
    store.begin_live_session(
        session_key=skey,
        platform="tiktok_live",
        account="member_x",
        room_id="room_99",
        title="Live",
        output_dir=str(tmp_path),
    )

    deliveries: list[str] = []

    def _on_finished(res):
        deliveries.append(res.session_key)
        res.delivery_succeeded = True

    fetcher = TikTokLiveFetcher(
        config={"social": {"platforms": {"tiktok_live": {"enabled": True, "accounts": []}}}},
        store=store,
        downloader=SimpleNamespace(timeout=10),
        on_recording_finished=_on_finished,
    )
    result = SimpleNamespace(session_key=skey, delivery_succeeded=False)
    fetcher._deliver_recording_finished(result)
    fetcher._deliver_recording_finished(result)

    assert deliveries == [skey]


# ── P2-7: home.py no longer calls global random.seed() or leaks bp ──────────

def test_home_module_has_no_global_random_seed():
    src = Path("src/webui_modules/archive/home.py").read_text(encoding="utf-8")
    assert "random.seed(" not in src
    assert 'int(b["date"][:4]) if len(b["date"]) >= 4 and b["date"][:4].isdigit()' in src
    before = random.getstate()
    assert before is not None
