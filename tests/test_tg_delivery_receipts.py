"""Telegram uncertainty must not become a confirmed durable receipt."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telegram.error import NetworkError, RetryAfter, TimedOut

from src.platforms.tgbot import TGBot, durable_delivery_receipts


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [TimedOut(), NetworkError("response lost")])
async def test_durable_member_stops_after_unknown_first_media(error):
    bot = TGBot("test", "", "123")
    bot._bot = SimpleNamespace(send_photo=AsyncMock(side_effect=error))
    chain = [{"type": "image", "data": {"file": url}}
             for url in ["https://example.test/1.jpg", "https://example.test/2.jpg"]]
    with durable_delivery_receipts():
        assert await bot.send_member_message(chain) is False
    assert bot._bot.send_photo.await_count == 1


@pytest.mark.asyncio
async def test_receipt_policy_is_task_local_and_legacy_behavior_is_preserved():
    bot = TGBot("test", "", "123")

    async def invoke(strict):
        with durable_delivery_receipts(strict):
            async def send():
                await asyncio.sleep(0)
                raise TimedOut()
            return await bot._send_with_retry("test", send)

    assert await asyncio.gather(invoke(True), invoke(False)) == [False, True]
    assert await bot._send_with_retry("legacy", AsyncMock(side_effect=TimedOut())) is True


@pytest.mark.asyncio
async def test_explicit_flood_rejection_can_retry_safely(monkeypatch):
    monkeypatch.setattr("src.platforms.tgbot.asyncio.sleep", AsyncMock())
    bot = TGBot("test", "", "123")
    send = AsyncMock(side_effect=[RetryAfter(0), None])
    with durable_delivery_receipts():
        assert await bot._send_with_retry("test", send) is True
    assert send.await_count == 2


@pytest.mark.asyncio
async def test_uninitialized_bot_cannot_confirm_durable_delivery():
    bot = TGBot("test", "", "123")
    with durable_delivery_receipts():
        assert await bot.send_member_message([{"type": "text", "data": {"text": "body"}}]) is False
    assert await bot.send_member_message([]) is True


@pytest.mark.asyncio
async def test_tg_reuses_local_archive_bytes_for_member_photo(monkeypatch):
    """成员图片优先复用本地归档二进制上传，彻底绕开 CloudFront 私有签名 URL 拉取失败/过期问题。"""
    from src import archive

    fake_jpg = b"\xff\xd8\xff\xe0FAKEJPEGDATA"
    monkeypatch.setattr(archive, "find_media_bytes_by_url", lambda m, u: fake_jpg if m == "冨里 奈央" else None)

    bot = TGBot("tg_bot1", "secret-token", "-100123")
    bot._bot = SimpleNamespace(send_photo=AsyncMock())
    chain = [
        {"type": "image", "data": {"file": "https://djznowbmqickg.cloudfront.net/private/messages/files/182564.jpg?Expires=1"}}
    ]
    with durable_delivery_receipts():
        assert await bot.send_member_message(chain, member_name="冨里 奈央") is True

    bot._bot.send_photo.assert_awaited_once()
    assert bot._bot.send_photo.call_args.kwargs["photo"] == fake_jpg


@pytest.mark.asyncio
async def test_tg_bad_request_on_remote_url_falls_back_to_binary_upload(monkeypatch):
    """Telegram 对远端 URL 明确返回 BadRequest 时，安全回退至本地下载后二进制直传。"""
    from telegram.error import BadRequest
    from src.platforms import tgbot as tgbot_mod

    downloaded_bytes = b"\xff\xd8\xff\xe0DOWNLOADED"
    monkeypatch.setattr(
        tgbot_mod,
        "_download_remote_media_bytes",
        AsyncMock(return_value=(downloaded_bytes, "pic.jpg")),
    )

    bot = TGBot("tg_bot1", "secret-token", "-100123")
    bot._bot = SimpleNamespace(
        send_photo=AsyncMock(side_effect=[BadRequest("Failed to get HTTP URL content"), None])
    )
    chain = [{"type": "image", "data": {"file": "https://cdn.example.test/signed.jpg"}}]
    with durable_delivery_receipts():
        assert await bot.send_member_message(chain) is True

    assert bot._bot.send_photo.await_count == 2
    assert bot._bot.send_photo.call_args_list[0].kwargs["photo"] == "https://cdn.example.test/signed.jpg"
    assert bot._bot.send_photo.call_args_list[1].kwargs["photo"] == downloaded_bytes


@pytest.mark.asyncio
async def test_tg_media_group_bad_request_falls_back_to_binary_upload(monkeypatch):
    """Telegram 媒体组远端 URL 返回 BadRequest 时，自动下载本地二进制重新发送媒体组。"""
    from telegram.error import BadRequest
    from src.platforms import tgbot as tgbot_mod

    monkeypatch.setattr(
        tgbot_mod,
        "_download_remote_media_bytes",
        AsyncMock(side_effect=[(b"IMG1", "1.jpg"), (b"IMG2", "2.jpg")]),
    )

    bot = TGBot("tg_bot2", "secret-token", "-100456")
    bot._bot = SimpleNamespace(
        send_media_group=AsyncMock(side_effect=[BadRequest("Wrong file identifier/HTTP URL specified"), None])
    )
    with durable_delivery_receipts():
        ok = await bot.send_media_group_photos(
            ["https://cdn.example.test/a.jpg", "https://cdn.example.test/b.jpg"],
            caption="blog photos",
        )
    assert ok is True
    assert bot._bot.send_media_group.await_count == 2
    second_media = bot._bot.send_media_group.call_args_list[1].kwargs["media"]
    assert len(second_media) == 2


def test_napcat_video_timeout_elevated_and_non_video_unchanged(monkeypatch):
    """NapCat 携带视频段时放宽 HTTP 读写与路由预算至 115s/120s，非视频保持 40s/45s。"""
    import src.config.config as cfg
    from src import notifier
    from src.platforms import napcat

    monkeypatch.setattr(cfg, "NAPCAT_SEND_TIMEOUT_SECONDS", 45.0)

    normal_http = napcat._resolve_napcat_http_timeout(has_video=False)
    video_http = napcat._resolve_napcat_http_timeout(has_video=True)
    assert normal_http.read == 40.0
    assert video_http.read == 115.0
    assert video_http.write == 115.0
    assert video_http.connect == 10.0

    assert napcat._payload_has_video({"message": [{"type": "video", "data": {"file": "a.mp4"}}]}) is True
    assert napcat._payload_has_video({"message": [{"type": "text", "data": {"text": "hi"}}]}) is False

    assert notifier._route_timeout_seconds("napcat", has_video=False) == 45.0
    assert notifier._route_timeout_seconds("napcat", has_video=True) == 120.0
    assert notifier._chain_has_video([{"type": "video", "data": {"file": "a.mp4"}}]) is True
    assert notifier._chain_has_video([{"type": "image", "data": {"file": "a.jpg"}}]) is False
