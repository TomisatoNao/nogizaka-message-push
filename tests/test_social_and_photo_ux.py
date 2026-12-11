"""社媒解析视觉升级（NapCat / QQ 官方 Bot）与 /美图 回复美化回归测试。"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

import src.config.config as cfg
from src.platforms import napcat
from src.platforms.napcat_commands import NapCatCommandHandler
from src.social.adapters import NapCatAdapter, OfficialTarget, QQOfficialAdapter
from src.social.card_renderer import build_social_card_html, render_social_card_png_async
from src.social.contracts import DeliveryTarget
from src.social.formatter import build_post_message, clean_social_url
from src.social.models import MediaItem, Post


class _FakeHttpResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"status": "ok", "retcode": 0}
        self.text = json.dumps(self._payload)

    def json(self):
        return self._payload


class _FakeNapCatClient:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    async def post(self, url: str, **kwargs):
        self.calls.append((url, kwargs))
        return _FakeHttpResponse()


def test_formatter_cleans_tracking_url_and_separates_translation_and_quote():
    assert (
        clean_social_url("https://www.instagram.com/p/DDx8Nao/?igsh=MzRlODBi&utm_source=ig_web")
        == "https://www.instagram.com/p/DDx8Nao/"
    )
    post = Post(
        platform="x",
        post_id="12345",
        author="@nao_official",
        text="ライブありがとう💜\n\n楽しかった！",
        timestamp="2026-12-08 21:30:00 JST",
        extra={
            "member_name": "冨里奈央",
            "url": "https://x.com/nao_official/status/12345?s=20&t=abc",
            "quoted_author": "nogizaka46",
            "quoted_text": "本日開催！\nお楽しみに",
        },
    )
    msg = build_post_message(post, translated="谢谢大家来看演唱会💜\n\n太开心了！")
    assert "── 译文 ──" in msg
    assert "▎ 本日開催！" in msg
    assert "▎ お楽しみに" in msg
    assert "🔗 https://x.com/nao_official/status/12345" in msg
    assert "s=20" not in msg


def test_social_card_html_builds_bilingual_header_and_media_badges():
    post = Post(
        platform="instagram",
        post_id="ins_card_1",
        author="@nao.tomisato_official",
        text="ライブありがとうございました💜",
        timestamp="2026-12-08 21:30:00 JST",
        media=[
            MediaItem(type="image", url="https://example/1.jpg"),
            MediaItem(type="image", url="https://example/2.jpg"),
            MediaItem(type="video", url="https://example/v1.mp4"),
        ],
        extra={
            "member_name": "冨里奈央",
            "url": "https://www.instagram.com/p/DDx8Nao/?igsh=abc&bqrl=NTc4MTIwNjQ2YQ==",
        },
    )
    html = build_social_card_html(
        post,
        translated="非常感谢今天的演唱会💜",
        mode="header",
    )
    assert "冨里奈央" in html
    assert "乃木坂46" in html
    assert "非常感谢今天的演唱会💜" in html
    assert "📷 2 张原图 · 🎬 1 段原视频" in html
    assert "igsh=" not in html
    assert "bqrl=" not in html

    # 无 member_name 时不应出现重复的 @handle 或头像 '@'
    no_member_post = Post(
        platform="instagram",
        post_id="ins_card_2",
        author="@riko.endo_official",
        text="",
        timestamp="2026-12-08 18:40:58 JST",
        media=[],
        extra={"url": "https://www.instagram.com/p/DgpE13wkskr/?bqrl=NTc4"},
    )
    html2 = build_social_card_html(no_member_post, mode="overview")
    assert html2.count("@riko.endo_official") == 1
    assert '<div class="avatar">R</div>' in html2
    assert "bqrl=" not in html2


@pytest.mark.asyncio
async def test_napcat_mixed_media_with_card_sends_reply_card_photo_bundle_and_direct_videos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    card = tmp_path / "card.png"
    card.write_bytes(b"\x89PNG\r\n\x1a\ncard-bytes")
    imgs = []
    for i in range(4):
        p = tmp_path / f"img_{i}.jpg"
        p.write_bytes(f"img-{i}".encode())
        imgs.append(MediaItem(type="image", url="", local_path=str(p)))
    vids = []
    for i in range(2):
        p = tmp_path / f"vid_{i}.mp4"
        p.write_bytes(f"vid-{i}".encode())
        vids.append(MediaItem(type="video", url="", local_path=str(p)))

    monkeypatch.setenv("NAPCAT_INLINE_IMAGE_MAX_BYTES", "4096")
    monkeypatch.setenv("NAPCAT_INLINE_IMAGE_BATCH_MAX_BYTES", "65536")
    monkeypatch.setattr(cfg, "QQ_BOT_API", "http://napcat:36036/send_group_msg", raising=False)
    monkeypatch.setattr(cfg, "QQ_SEND_INTERVAL", 0, raising=False)
    monkeypatch.delenv("NAPCAT_MEDIA_BASE_URL", raising=False)

    client = _FakeNapCatClient()
    napcat.initialize(client)

    target = DeliveryTarget("napcat", "123456", "groups").bind_runtime(
        {
            "group_id": 123456,
            "self_id": "2272248496",
            "reply_message_id": "998877",
            "card_path": str(card),
            "photo_bundle_nickname": "冨里奈央 · 无损原图",
        }
    )

    ok = await NapCatAdapter().send_post(target, "fallback text", [*imgs, *vids])
    assert ok is True
    # 1: reply + card image, 2: 4-photo forward bundle, 3: direct video #1, 4: direct video #2
    assert len(client.calls) == 4

    # Call 1: reply + card
    url0, kw0 = client.calls[0]
    assert url0.endswith("/send_group_msg")
    p0 = json.loads(kw0["content"])
    assert p0["message"][0] == {"type": "reply", "data": {"id": "998877"}}
    assert p0["message"][1]["type"] == "image"

    # Call 2: pure 4-photo forward bundle with readable nickname
    url1, kw1 = client.calls[1]
    assert url1.endswith("/send_group_forward_msg")
    p1 = json.loads(kw1["content"])
    assert len(p1["messages"]) == 4
    assert all(n["data"]["nickname"] == "冨里奈央 · 无损原图" for n in p1["messages"])
    assert all(n["data"]["content"][0]["type"] == "image" for n in p1["messages"])

    # Calls 3 & 4: direct lossless videos
    for idx in (2, 3):
        u_v, kw_v = client.calls[idx]
        assert u_v.endswith("/send_group_msg")
        pv = json.loads(kw_v["content"])
        assert pv["message"][0]["type"] == "video"


@pytest.mark.asyncio
async def test_qq_official_adapter_sends_header_card_then_all_original_media(tmp_path: Path):
    card = tmp_path / "card.png"
    card.write_bytes(b"card-png")
    img = tmp_path / "orig.jpg"
    img.write_bytes(b"orig-jpg")
    vid = tmp_path / "orig.mp4"
    vid.write_bytes(b"orig-mp4")

    bot = type("FakeBot", (), {})()
    bot.send_private_text = AsyncMock(return_value=True)
    bot.send_group_text = AsyncMock(return_value=True)
    bot.send_media_file = AsyncMock(return_value=True)

    target = DeliveryTarget("qq_official", "OPENID1", "users").bind_runtime(
        OfficialTarget(bot, scope="users", target_id="OPENID1", card_path=str(card))
    )

    ok = await QQOfficialAdapter().send_post(
        target,
        "fallback text",
        [
            MediaItem(type="image", url="", local_path=str(img)),
            MediaItem(type="video", url="", local_path=str(vid)),
        ],
    )
    assert ok is True
    # Card replaced plain text, and both original image & original video were delivered untouched
    bot.send_private_text.assert_not_awaited()
    assert bot.send_media_file.await_count == 3
    sent_types = [call.args[2] for call in bot.send_media_file.await_args_list]
    assert sent_types == ["image", "image", "video"]


@pytest.mark.asyncio
async def test_napcat_set_msg_emoji_like_graceful(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(cfg, "QQ_BOT_API", "http://napcat:36036/send_group_msg", raising=False)
    client = _FakeNapCatClient()
    napcat.initialize(client)

    ok = await napcat.set_msg_emoji_like("12345678", "76", is_set=True)
    assert ok is True
    assert client.calls[0][0].endswith("/set_msg_emoji_like")
    assert client.calls[0][1]["json"] == {
        "message_id": 12345678,
        "emoji_id": "76",
        "set": True,
    }


def test_napcat_photo_command_formats_jst_badge_source_and_reply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    img = tmp_path / "nao.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg")

    fake_photo = {
        "id": "msg_1",
        "source": "message",
        "member_name": "冨里 奈央",
        "member_dir": "冨里奈央",
        "published_at": "2026-10-12T03:20:00Z",
        "text": "今日はすごく楽しかったよ💜",
        "translation": "今天超级开心呢💜",
        "abs_path": img,
    }
    monkeypatch.setattr("src.archive.list_members", lambda: ["冨里奈央"])
    monkeypatch.setattr("src.archive.get_random_photo", lambda member_dir=None: fake_photo)

    sent: list[tuple[int, list[dict]]] = []

    async def fake_send(gid: int, chain: list[dict]):
        sent.append((gid, chain))
        return True

    handler = NapCatCommandHandler(sender=fake_send)
    handled, status = handler.try_handle_command(
        group_id="123456",
        user_id="99999",
        raw_text="/美图 冨里奈央",
        message_id="556677",
    )
    assert handled is True and status == "command_executed"
    assert len(sent) == 1
    chain = sent[0][1]
    assert chain[0] == {"type": "reply", "data": {"id": "556677"}}
    caption = chain[1]["data"]["text"]
    assert "🟣 冨里 奈央 · 💌 Message" in caption
    assert "2026-10-12 12:20 JST" in caption
    assert "「今天超级开心呢💜」" in caption
    assert chain[2]["type"] == "image"
    assert chain[2]["data"]["file"].startswith("base64://")


@pytest.mark.browser
@pytest.mark.asyncio
async def test_playwright_social_card_png_smoke_if_available():
    post = Post(
        platform="instagram",
        post_id="smoke_png",
        author="@nao.tomisato_official",
        text="ライブありがとう💜",
        timestamp="2026-12-08 21:30:00 JST",
        media=[MediaItem(type="image", url="https://example/1.jpg")],
        extra={"member_name": "冨里奈央", "url": "https://www.instagram.com/p/smoke/"},
    )
    out = await render_social_card_png_async(post, translated="谢谢大家💜", mode="header")
    if out is not None:
        try:
            assert out.is_file() and out.stat().st_size > 1000
        finally:
            out.unlink(missing_ok=True)


def test_extract_video_preview_uses_ffmpeg_pipe_fallback_and_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src.social import card_renderer

    card_renderer._VIDEO_PREVIEW_CACHE.clear()
    vid = tmp_path / "sample.mp4"
    vid.write_bytes(b"fake-mp4-bytes")

    calls: list[list[str]] = []

    def fake_which(name: str):
        return f"/usr/bin/{name}" if name in {"ffmpeg", "ffprobe"} else None

    class _Proc:
        def __init__(self, returncode: int, stdout):
            self.returncode = returncode
            self.stdout = stdout

    def fake_run(cmd, **_kwargs):
        calls.append(cmd)
        if cmd[0].endswith("ffprobe"):
            return _Proc(0, "24.2\n")
        # 第一次 -ss 0.5 模拟无输出，回退到 -ss 0 成功产出 JPEG
        ss_idx = cmd.index("-ss") + 1
        if cmd[ss_idx] == "0.5":
            return _Proc(0, b"")
        return _Proc(0, b"\xff\xd8\xff\xe0" + b"J" * 300)

    monkeypatch.setattr(card_renderer.shutil, "which", fake_which)
    monkeypatch.setattr(card_renderer.subprocess, "run", fake_run)

    uri1, dur1 = card_renderer._extract_video_preview(str(vid))
    assert uri1 is not None and uri1.startswith("data:image/jpeg;base64,")
    assert dur1 == "00:24"
    assert len(calls) == 3  # 1 ffprobe + 2 ffmpeg (-ss 0.5 then -ss 0)

    # 第二次命中缓存，不再触发 ffprobe/ffmpeg
    uri2, dur2 = card_renderer._extract_video_preview(str(vid))
    assert uri2 == uri1 and dur2 == "00:24"
    assert len(calls) == 3

    assert card_renderer._format_video_duration(3723.0) == "1:02:03"


def test_social_card_html_renders_video_poster_duration_and_fixes_x_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src.social import card_renderer

    vid = tmp_path / "x_clip.mp4"
    vid.write_bytes(b"fake-video")
    monkeypatch.setattr(
        card_renderer,
        "_extract_video_preview",
        lambda path: ("data:image/jpeg;base64,ZmFrZQ==", "00:24") if path == str(vid) else (None, ""),
    )

    post = Post(
        platform="x",
        post_id="2130904550731391206",
        author="Jezus 🇪🇺🇵🇱🇪🇺",
        text="Dzień Dobry 😁 https://t.co/xmgNmNao7z",
        timestamp="2026-12-10T05:56:49.000Z",
        media=[MediaItem(type="video", url="https://video.twimg.com/clip.mp4", local_path=str(vid))],
        extra={
            "screen_name": "TweeetyJezusa",
            "url": "https://x.com/TweeetyJezusa/status/2130904550731391206",
        },
    )
    html = build_social_card_html(post, mode="overview")
    assert "tile-video-poster" in html
    assert "data:image/jpeg;base64,ZmFrZQ==" in html
    assert '<span class="tile-duration">00:24</span>' in html
    assert "2026-12-10 14:56:49 JST" in html
    assert '<span class="display-name">Jezus 🇪🇺🇵🇱🇪🇺</span>' in html
    assert '<span class="handle">@TweeetyJezusa</span>' in html
    assert "https://t.co/xmgNmNao7z" not in html


def test_social_card_html_video_only_without_poster_uses_compact_strip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src.social import card_renderer

    vid = tmp_path / "no_poster.mp4"
    vid.write_bytes(b"fake-video")
    monkeypatch.setattr(card_renderer, "_extract_video_preview", lambda _path: (None, "01:15"))

    post = Post(
        platform="x",
        post_id="no_poster_1",
        author="tester",
        text="video post",
        timestamp="2026-12-10T00:00:00Z",
        media=[MediaItem(type="video", url="", local_path=str(vid))],
        extra={"screen_name": "tester", "url": "https://x.com/tester/status/1"},
    )
    html = build_social_card_html(post, mode="overview")
    assert '<div class="video-strip">' in html
    assert "原视频文件附在下方" in html
    assert '<span class="video-strip-dur">01:15</span>' in html
    assert '<div class="media-grid' not in html


@pytest.mark.asyncio
async def test_delivery_service_reuses_rendered_card_across_multiple_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src.social import card_renderer
    from src.social.delivery_service import DeliveryService
    from src.social.route_planner import PlannedRoute

    card_dir = tmp_path / "sakamichi_social_cards"
    card_dir.mkdir(parents=True, exist_ok=True)
    rendered_card = card_dir / "shared_card.png"
    rendered_card.write_bytes(b"\x89PNG\r\n\x1a\nshared")

    render_calls = 0

    async def fake_render(*_args, **_kwargs):
        nonlocal render_calls
        render_calls += 1
        return rendered_card

    monkeypatch.setattr(card_renderer, "render_social_card_png_async", fake_render)

    seen_card_paths: list[str] = []
    seen_exists_during_send: list[bool] = []

    class _FakeAdapter:
        async def send_post(self, target, _text, _media):
            card_path = str(target.runtime.get("card_path") or "")
            seen_card_paths.append(card_path)
            seen_exists_during_send.append(Path(card_path).is_file())
            return True

    adapter = _FakeAdapter()
    t1 = DeliveryTarget("napcat", "111", "groups").bind_runtime(
        {"group_id": 111, "social_card_mode": "overview_card_and_media"},
        route_id="napcat:111",
    )
    t2 = DeliveryTarget("napcat", "222", "groups").bind_runtime(
        {"group_id": 222, "social_card_mode": "overview_card_and_media"},
        route_id="napcat:222",
    )
    routes = [
        PlannedRoute("napcat:111", adapter, t1),  # type: ignore[arg-type]
        PlannedRoute("napcat:222", adapter, t2),  # type: ignore[arg-type]
    ]
    service = DeliveryService({"channels": {"napcat": True}})
    post = Post(platform="x", post_id="shared_1", author="tester", text="hi")

    res = await service._deliver_routes(post, "hi", routes, set(), persist=False)
    assert res.success_routes == 2
    assert render_calls == 1
    assert seen_card_paths == [str(rendered_card), str(rendered_card)]
    assert seen_exists_during_send == [True, True]
    assert not rendered_card.exists()
