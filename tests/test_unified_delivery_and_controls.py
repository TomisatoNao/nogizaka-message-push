"""验证全链路推送策略统一、直播拆分开关、两层翻译控制与多平台产物一致性。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.constants import ROLE_KEY, ROLE_TRANSLATION
from src.delivery_policy import (
    DEFAULT_SOCIAL_CARD_MODE,
    normalize_social_card_mode,
    normalize_translation_mode,
    resolve_channel_social_card_mode,
    resolve_channel_translation_mode,
    resolve_live_flags,
    resolve_upstream_translation_enabled,
)
from src.social.adapters import OfficialTarget, QQOfficialAdapter, TelegramAdapter, TelegramTarget
from src.social.contracts import DeliveryTarget
from src.social.delivery_service import DeliveryService
from src.social.formatter import (
    build_live_end_message,
    build_live_start_message,
    make_qq_official_link_safe_text,
)
from src.social.forwarder import SocialForwarder
from src.social.models import MediaItem, Post
from src.social.preparation import TranslationService
from src.social.route_planner import (
    RoutePlanner,
    build_napcat_direct_target,
    build_official_direct_target,
)


def _make_social_post(
    *,
    platform: str = "x",
    account: str = "nogizaka46",
    member_name: str = "遠藤さくら",
    kind: str = "post",
    extra: dict | None = None,
    media: list[MediaItem] | None = None,
) -> Post:
    merged_extra = {
        "account": account,
        "member_name": member_name,
        "kind": kind,
        "url": f"https://example.com/{platform}/p_test_001",
    }
    if extra:
        merged_extra.update(extra)
    return Post(
        platform=platform,
        post_id="p_test_001",
        author=f"@{account}",
        text="おはよう\n今日も頑張ろう",
        timestamp="2026-12-14 08:00:00 JST",
        media=media or [],
        extra=merged_extra,
    )


def test_delivery_policy_live_flags_and_normalizers():
    assert resolve_live_flags({}) == (True, True, True)
    assert resolve_live_flags({"push_live": False}) == (False, False, False)
    assert resolve_live_flags({"push_live": False, "push_showroom": True}) == (True, False, True)
    assert resolve_live_flags({"push_live": True, "push_tiktok_live": False}) == (True, False, True)

    assert normalize_social_card_mode("") == ""
    assert normalize_social_card_mode("overview") == "overview_card_and_media"
    assert normalize_social_card_mode("header") == "header_card_and_media"
    assert normalize_social_card_mode("text") == "text_and_media"
    assert normalize_social_card_mode("invalid_mode") == ""

    assert normalize_translation_mode(None) == "bilingual"
    assert normalize_translation_mode("original_only") == "original_only"
    assert normalize_translation_mode("OTHER") == "bilingual"

    cfg = {"social_card_mode": "header_card_and_media", "social": {"card_mode": "text_and_media"}}
    assert resolve_channel_social_card_mode({"social_card_mode": "text"}, cfg) == "text_and_media"
    assert resolve_channel_social_card_mode({}, cfg) == "header_card_and_media"
    assert resolve_channel_social_card_mode({}, {}) == DEFAULT_SOCIAL_CARD_MODE
    assert resolve_channel_translation_mode({"translation_mode": "original_only"}) == "original_only"


def test_upstream_translation_inheritance_for_social_and_blog(monkeypatch):
    from src.social.preparation import MessagePreparationService

    # 1. Master switch kill-switch semantics across all 4 background domains
    killed_cfg = {
        "translate": False,
        "message_monitor": {"translate": True},
        "enable_voice_transcription": True,
        "blog_monitor": {"translate": True},
        "social": {"translate": True},
    }
    for domain in ("message", "voice", "blog", "social"):
        assert resolve_upstream_translation_enabled(killed_cfg, domain) is False

    # 2. Per-domain toggles act independently when master switch is on
    partial_cfg = {
        "translate": True,
        "message_monitor": {"translate": False},
        "enable_voice_transcription": False,
        "blog_monitor": {"translate": True},
        "social": {"translate": False},
    }
    assert resolve_upstream_translation_enabled(partial_cfg, "message") is False
    assert resolve_upstream_translation_enabled(partial_cfg, "voice") is False
    assert resolve_upstream_translation_enabled(partial_cfg, "blog") is True
    assert resolve_upstream_translation_enabled(partial_cfg, "social") is False
    assert resolve_upstream_translation_enabled({}, "message") is True
    assert resolve_upstream_translation_enabled({}, "voice") is True
    assert resolve_upstream_translation_enabled({}, "blog") is True
    assert resolve_upstream_translation_enabled({}, "social") is True

    svc = TranslationService({"translate": False, "social": {"translate": True}})
    assert svc.enabled is False

    # 3. Passive/manual explicit translate=True bypasses social.translate=False,
    #    whereas active scheduled monitor (translate=None) respects social.translate=False
    prep_cfg = {"translate": True, "social": {"translate": False}}
    prep = MessagePreparationService(prep_cfg)
    calls: list[str] = []

    def fake_run_trans(text: str) -> str:
        calls.append(text)
        return f"译:{text}"

    monkeypatch.setattr(prep.translation, "_run_translation", fake_run_trans)

    post_auto = _make_social_post()
    res_auto = prep.prepare(post_auto, translate=None)
    assert res_auto.translated is None
    assert calls == []

    post_explicit = _make_social_post()
    res_explicit = prep.prepare(post_explicit, translate=True)
    assert res_explicit.translated == "译:おはよう\n今日も頑張ろう"
    assert len(calls) == 1

    post_off = _make_social_post()
    res_off = prep.prepare(post_off, translate=False)
    assert res_off.translated is None
    assert len(calls) == 1


def test_config_schema_and_modern_napcat_route_normalization():
    import jsonschema
    import src.config.config as cfg

    schema_path = Path(__file__).resolve().parent.parent / "config" / "config.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    sample_cfg = {
        "accounts": {},
        "monitor": [],
        "social_card_mode": "overview_card_and_media",
        "message_monitor": {"enabled": True, "translate": False},
        "blog_monitor": {"enabled": True, "translate": False},
        "napcat_routes": [
            {
                "group_id": 888001,
                "push_tiktok_live": False,
                "push_showroom": True,
                "social_card_mode": "header_card_and_media",
                "translation_mode": "original_only",
                "forward_user_id": "10001",
                "forward_nickname": "测试号",
            }
        ],
        "platforms": {
            "showroom": {
                "enabled": True,
                "push_stream_url": True,
                "download_url_base": "https://dl.example.com/sr/",
            }
        },
    }
    jsonschema.validate(instance=sample_cfg, schema=schema)

    normalized = cfg._normalize_config(sample_cfg)
    assert normalized["enable_message_translation"] is False
    route = normalized["napcat_routes"][0]
    assert route["push_live"] is True
    assert route["push_tiktok_live"] is False
    assert route["push_showroom"] is True
    assert route["social_card_mode"] == "header_card_and_media"
    assert route["translation_mode"] == "original_only"
    assert route["forward_user_id"] == "10001"


def test_route_planner_splits_tiktok_live_and_showroom_and_unifies_direct_targets():
    tt_only_route = {"group_id": 101, "push_live": True, "push_tiktok_live": True, "push_showroom": False}
    sr_only_route = {"group_id": 102, "push_live": False, "push_tiktok_live": False, "push_showroom": True}
    legacy_on_route = {"group_id": 103, "push_live": True}
    legacy_off_route = {"group_id": 104, "push_live": False}

    raw_cfg = {
        "enable_napcat_qq": True,
        "social_card_mode": "header_card_and_media",
        "napcat_routes": [tt_only_route, sr_only_route, legacy_on_route, legacy_off_route],
    }
    planner = RoutePlanner(config=raw_cfg, telegram_provider=lambda: [], official_provider=lambda: [])

    tt_post = _make_social_post(platform="tiktok_live", kind="live_start")
    sr_post = _make_social_post(platform="showroom", kind="live_start")

    tt_ids = [r.route_id for r in planner.plan(tt_post)]
    sr_ids = [r.route_id for r in planner.plan(sr_post)]
    assert tt_ids == ["napcat:101", "napcat:103"]
    assert sr_ids == ["napcat:102", "napcat:103"]

    direct_napcat = build_napcat_direct_target(
        {
            "social_card_mode": "overview_card_and_media",
            "napcat_routes": [
                {
                    "group_id": 102,
                    "social_card_mode": "text_and_media",
                    "translation_mode": "original_only",
                    "forward_user_id": "999888",
                    "forward_nickname": "奶糖",
                }
            ],
        },
        102,
        self_id="777",
        reply_message_id="42",
    )
    assert direct_napcat.runtime["group_id"] == 102
    assert direct_napcat.runtime["social_card_mode"] == "text_and_media"
    assert direct_napcat.runtime["translation_mode"] == "original_only"
    assert direct_napcat.runtime["forward_user_id"] == "999888"
    assert direct_napcat.runtime["self_id"] == "777"
    assert direct_napcat.runtime["reply_message_id"] == "42"

    bot_obj = SimpleNamespace(name="b1", social_card_mode="header_card_and_media", translation_mode="original_only")
    direct_official = build_official_direct_target(raw_cfg, bot_obj, scope="groups", target_id="G_1")
    assert isinstance(direct_official.runtime, OfficialTarget)
    assert direct_official.runtime.card_mode == "header_card_and_media"
    assert direct_official.runtime.translation_mode == "original_only"


@pytest.mark.asyncio
async def test_showroom_live_dual_links_qq_fallback_and_send_recording_filtering():
    msg = build_live_start_message(
        author="遠藤さくら",
        start_time="2026-12-14 08:00:00 JST",
        live_url="https://www.showroom-live.com/r/46_endosakura",
        platform="SHOWROOM",
        recording=True,
        stream_url="https://hls.showroom-live.com/live/room.m3u8?token=abc",
    )
    assert "https://www.showroom-live.com/r/46_endosakura" in msg
    assert "https://hls.showroom-live.com/live/room.m3u8?token=abc" in msg

    safe_msg = make_qq_official_link_safe_text(msg)
    assert "https://" not in safe_msg
    assert ".m3u8" not in safe_msg
    assert "www.showroom-live.com/r/46_endosakura" in safe_msg

    end_msg = build_live_end_message(
        author="遠藤さくら",
        start_time="08:00:00",
        end_time="08:02:05",
        duration="2分5秒",
        size="42.5 MB",
        platform="showroom",
        download_url="https://dl.example.com/sr/endosakura_live.mp4",
    )
    assert "https://dl.example.com/sr/endosakura_live.mp4" in end_msg

    # QQ Official external URL rejection (11254) triggers sanitized fallback retry
    mock_bot = AsyncMock()
    mock_bot.send_private_text = AsyncMock(side_effect=[False, True])
    adapter = QQOfficialAdapter()
    ot = OfficialTarget(mock_bot, scope="users", target_id="U_1")
    target = DeliveryTarget(channel="qq_official", target_id="U_1", scope="users").bind_runtime(ot)
    assert await adapter.send_text(target, msg) is True
    assert mock_bot.send_private_text.await_count == 2
    retry_text = mock_bot.send_private_text.await_args_list[1].args[1]
    assert "https://" not in retry_text
    assert ".m3u8" not in retry_text

    # send_recording respects split push_showroom flag
    sr_bot = SimpleNamespace(name="sr_bot", target_chat="C_SR", push_tiktok_live=False, push_showroom=True)
    tt_only_bot = SimpleNamespace(name="tt_bot", target_chat="C_TT", push_tiktok_live=True, push_showroom=False)
    sent_tg: list[str] = []

    async def fake_tg_post(chat_id: str, text: str) -> bool:
        sent_tg.append(text)
        return True

    sr_bot._post_message = fake_tg_post
    tt_only_bot._post_message = AsyncMock(return_value=True)

    forwarder = SocialForwarder(
        config={
            "enable_tg_bot": True,
            "platforms": {"showroom": {"download_url_base": "https://dl.example.com/recordings"}},
        },
    )
    import asyncio
    import src.platforms.tgbot as tg_mod

    rec_result = SimpleNamespace(
        platform="showroom",
        display_name="遠藤さくら",
        account="46_endosakura",
        member_name="遠藤さくら",
        start_str="08:00",
        end_str="08:01",
        duration_str="1m",
        size_str="10 MB",
        parts=["recordings/showroom/20261214/sakura.mp4"],
        output_dir="recordings/showroom/20261214",
        note="",
        delivery_succeeded=False,
    )
    orig_get_bots = tg_mod.get_configured_bots
    tg_mod.get_configured_bots = lambda: [sr_bot, tt_only_bot]
    try:
        await asyncio.to_thread(forwarder.send_recording, rec_result)
    finally:
        tg_mod.get_configured_bots = orig_get_bots

    assert rec_result.delivery_succeeded is True
    assert len(sent_tg) == 1
    assert "https://dl.example.com/recordings/sakura.mp4" in sent_tg[0]
    tt_only_bot._post_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_per_channel_translation_mode_and_live_skip_cards(monkeypatch, tmp_path):
    captured_calls: list[tuple[str, str, str]] = []
    render_calls = 0

    async def fake_render(post, **kwargs):
        nonlocal render_calls
        render_calls += 1
        card = tmp_path / f"card_{render_calls}.png"
        card.write_bytes(b"\x89PNG\r\n\x1a\n")
        return card

    import src.social.card_renderer as card_mod

    monkeypatch.setattr(card_mod, "render_social_card_png_async", fake_render)

    class CaptureAdapter:
        async def send_post(self, target: DeliveryTarget, text: str, media: list[MediaItem]) -> bool:
            rt = target.runtime
            card_p = rt.get("card_path", "") if isinstance(rt, dict) else getattr(rt, "card_path", "")
            captured_calls.append((target.route_id, text, str(card_p)))
            return True

        async def send_text(self, target: DeliveryTarget, text: str) -> bool:
            captured_calls.append((target.route_id, text, ""))
            return True

        async def send_media(self, target: DeliveryTarget, item: MediaItem) -> bool:
            return True

    post = _make_social_post(
        platform="x",
        extra={"_translated": "早上好\n今天也加油吧", "_alt_translated": {}},
    )
    bilingual_target = DeliveryTarget(channel="napcat", target_id="101", scope="groups").bind_runtime(
        {"group_id": 101, "social_card_mode": "overview_card_and_media", "translation_mode": "bilingual"},
        route_id="napcat:101",
    )
    orig_target = DeliveryTarget(channel="napcat", target_id="102", scope="groups").bind_runtime(
        {"group_id": 102, "social_card_mode": "overview_card_and_media", "translation_mode": "original_only"},
        route_id="napcat:102",
    )
    adapter = CaptureAdapter()
    svc = DeliveryService(config={}, adapters={"napcat": adapter})
    routes = [
        SimpleNamespace(route_id="napcat:101", adapter=adapter, target=bilingual_target),
        SimpleNamespace(route_id="napcat:102", adapter=adapter, target=orig_target),
    ]
    await svc._deliver_routes(post, "【原文】\nおはよう\n\n【译文】\n早上好", routes, set(), persist=False)

    assert render_calls == 2  # bilingual + original_only cache keys separated
    by_id = {rid: (txt, cp) for rid, txt, cp in captured_calls}
    assert "早上好" in by_id["napcat:101"][0]
    assert "早上好" not in by_id["napcat:102"][0]
    assert "おはよう" in by_id["napcat:102"][0]
    assert by_id["napcat:101"][1] and by_id["napcat:102"][1]

    # live_start must skip card rendering completely
    render_calls = 0
    captured_calls.clear()
    live_post = _make_social_post(platform="showroom", kind="live_start")
    await svc._deliver_routes(live_post, "直播开始", [routes[0]], set(), persist=False)
    assert render_calls == 0
    assert captured_calls[0][2] == ""


@pytest.mark.asyncio
async def test_telegram_social_cards_combined_photo_and_media_group(tmp_path):
    img1 = tmp_path / "1.jpg"
    img2 = tmp_path / "2.jpg"
    card = tmp_path / "card.png"
    for p in (img1, img2, card):
        p.write_bytes(b"fakejpeg")

    # 1. With card_path + 2 images -> card photo + send_media_group album
    inner_bot = AsyncMock()
    inner_bot.send_media_group = AsyncMock(return_value=[True, True])
    tg_bot = SimpleNamespace(
        target_chat="-100123",
        _bot=inner_bot,
        send_text=AsyncMock(return_value=True),
        send_photo_file=AsyncMock(return_value=True),
        send_photo=AsyncMock(return_value=True),
        send_video=AsyncMock(return_value=True),
        send_audio=AsyncMock(return_value=True),
        send_media_url=AsyncMock(return_value=True),
    )
    adapter = TelegramAdapter()
    target = DeliveryTarget(channel="tg", target_id="-100123").bind_runtime(
        TelegramTarget(bot=tg_bot, card_mode="overview_card_and_media", card_path=str(card)),
        route_id="tg:b1",
    )
    ok = await adapter.send_post(
        target,
        "动态正文",
        [
            MediaItem(type="image", url="https://a/1.jpg", local_path=str(img1)),
            MediaItem(type="image", url="https://a/2.jpg", local_path=str(img2)),
        ],
    )
    assert ok is True
    tg_bot.send_photo_file.assert_awaited_once_with(str(card))
    inner_bot.send_media_group.assert_awaited_once()
    tg_bot.send_text.assert_not_awaited()

    # 2. Text-only single image -> combined photo + caption
    inner_bot2 = AsyncMock()
    inner_bot2.send_photo = AsyncMock(return_value=True)
    tg_bot2 = SimpleNamespace(
        target_chat="-100456",
        _bot=inner_bot2,
        send_text=AsyncMock(return_value=True),
        send_photo_file=AsyncMock(return_value=True),
        _send_html=AsyncMock(return_value=True),
        _post_message=AsyncMock(return_value=True),
    )
    target2 = DeliveryTarget(channel="tg", target_id="-100456").bind_runtime(
        TelegramTarget(bot=tg_bot2, card_mode="text_and_media"),
        route_id="tg:b2",
    )
    ok2 = await adapter.send_post(
        target2,
        "单图短文",
        [MediaItem(type="image", url="https://a/1.jpg", local_path=str(img1))],
    )
    assert ok2 is True
    inner_bot2.send_photo.assert_awaited_once()
    tg_bot2.send_text.assert_not_awaited()

    # 3. m3u8 URL wrapped in <code> HTML
    target_bot_raw = DeliveryTarget(channel="tg", target_id="-100789").bind_runtime(tg_bot2)
    await adapter.send_text(
        target_bot_raw,
        "📺 播放流直链（m3u8）：\nhttps://hls.showroom-live.com/live/s.m3u8?x=1",
    )
    tg_bot2._send_html.assert_awaited_once()
    sent_html = tg_bot2._send_html.await_args.args[1]
    assert "<code>https://hls.showroom-live.com/live/s.m3u8?x=1</code>" in sent_html


@pytest.mark.asyncio
async def test_notifier_message_translation_filter_and_blog_dual_targets(monkeypatch, tmp_path):
    from src import notifier
    import src.config.config as cfg

    # 1. Message ROLE_TRANSLATION per-channel filtering
    sent_napcat: list[tuple[int, list[dict]]] = []

    async def fake_send_qq(gid, chain):
        sent_napcat.append((gid, chain))
        return True

    monkeypatch.setattr(notifier, "send_qq_message", fake_send_qq)
    monkeypatch.setattr(cfg, "ENABLE_NAPCAT_QQ", True, raising=False)
    monkeypatch.setattr(cfg, "ENABLE_QQ_OFFICIAL_BOT", False, raising=False)
    monkeypatch.setattr(cfg, "ENABLE_TG_BOT", False, raising=False)
    monkeypatch.setattr(
        cfg,
        "NAPCAT_ROUTES",
        [
            {"group_id": 1001, "push_message": True, "translation_mode": "bilingual"},
            {"group_id": 1002, "push_message": True, "translation_mode": "original_only"},
        ],
        raising=False,
    )
    chain = [
        {"type": "text", "data": {"text": "こんにちは"}},
        {"type": "text", "data": {"text": "\n译文：你好"}, ROLE_KEY: ROLE_TRANSLATION},
    ]
    await notifier.send_member_message_detailed({"m_id": "55", "m_name": "遠藤さくら", "group_type": "nogizaka46"}, chain)
    by_gid = {gid: ch for gid, ch in sent_napcat}
    assert len(by_gid[1001]) == 2
    assert len(by_gid[1002]) == 1
    assert by_gid[1002][0]["data"]["text"] == "こんにちは"

    # 2. _strip_blog_post_translation leaves source unchanged
    post = {
        "title": "秋",
        "title_zh": "秋天",
        "translation": "译文",
        "translated_html": "<p>译文</p>",
        "content_json": json.dumps([{"type": "text", "jp": "本文", "zh": "正文"}]),
    }
    stripped = notifier._strip_blog_post_translation(post)
    assert stripped["title_zh"] == ""
    assert stripped["translation"] == ""
    assert json.loads(stripped["content_json"]) == [{"type": "text", "jp": "本文", "zh": ""}]
    assert post["title_zh"] == "秋天"

    # 3. QQ Official dual-target + NapCat blog multi-image forward bundle
    monkeypatch.setattr(cfg, "ENABLE_QQ_OFFICIAL_BOT", True, raising=False)
    monkeypatch.setattr(
        cfg,
        "NAPCAT_ROUTES",
        [
            {
                "group_id": 2001,
                "push_blog": True,
                "blog_card_mode": "text_and_images",
                "forward_user_id": "10086",
            }
        ],
        raising=False,
    )
    official_bot = SimpleNamespace(
        name="dual_bot",
        push_blog=True,
        blog_filter=[],
        target_openid="U_PRIV",
        group_openid="G_GRP",
        blog_card_mode="text_and_images",
        translation_mode="original_only",
        send_private_text=AsyncMock(return_value=True),
        send_group_text=AsyncMock(return_value=True),
        send_translation_qq=AsyncMock(return_value=True),
        send_media_url=AsyncMock(return_value=(True, True)),
        send_media_file=AsyncMock(return_value=True),
    )
    import src.platforms.qq_official as qq_off_mod

    monkeypatch.setattr(qq_off_mod, "get_configured_bots", lambda: [official_bot])

    import asyncio
    import src.platforms.napcat as napcat_mod

    forward_calls: list[tuple[int, list[dict]]] = []

    async def fake_forward_send(gid, nodes):
        forward_calls.append((gid, nodes))
        return SimpleNamespace(ok=True, error_code="")

    monkeypatch.setattr(napcat_mod, "send_qq_message", fake_send_qq)
    monkeypatch.setattr(napcat_mod, "send_group_forward_message_detailed", fake_forward_send)
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())

    import src.blog_card_renderer as card_mod

    monkeypatch.setattr(card_mod, "render_blog_cards", AsyncMock(return_value=[]))

    blog_post = {
        "group_key": "nogizaka",
        "group_name": "乃木坂46",
        "author": "遠藤さくら",
        "title": "テスト",
        "title_zh": "测试",
        "date": "2026.12.14",
        "url": "https://example.com/blog/1",
        "images": ["https://img.example.com/1.jpg", "https://img.example.com/2.jpg"],
        "image_paths": [],
        "content_json": json.dumps([{"type": "text", "jp": "本文です", "zh": "是正文"}]),
    }
    sent_napcat.clear()
    await notifier.send_blog_post(blog_post)

    # Both QQ Official private & group targets delivered, and original_only excluded "测试"/"是正文"
    official_bot.send_private_text.assert_awaited()
    official_bot.send_group_text.assert_awaited()
    assert "测试" not in official_bot.send_private_text.await_args_list[0].args[1]
    assert official_bot.send_translation_qq.await_count >= 2
    sent_pairs = official_bot.send_translation_qq.await_args_list[0].args[2]
    assert sent_pairs == [("本文です", "")]

    # NapCat bundled the 2 blog images into one forward message
    assert len(forward_calls) == 1
    assert forward_calls[0][0] == 2001
    assert len(forward_calls[0][1]) == 2


@pytest.mark.asyncio
async def test_fetcher_message_translation_switch_independent(monkeypatch):
    import asyncio
    from src import fetcher

    monkeypatch.setenv("MEMBER_DELIVERY_INTENTS_ENABLED", "0")
    monkeypatch.setattr("src.config.config.ENABLE_TRANSLATION", True, raising=False)
    monkeypatch.setattr("src.config.config.ENABLE_MESSAGE_TRANSLATION", False, raising=False)
    monkeypatch.setattr("src.config.config.QQ_SEND_INTERVAL", 0, raising=False)
    monkeypatch.setattr(fetcher.archive, "archive_message", AsyncMock())
    monkeypatch.setattr(fetcher, "build_message_chain", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(fetcher, "successful_routes", lambda *_args, **_kwargs: set())
    monkeypatch.setattr(fetcher, "mark_successful_routes", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(fetcher, "save_sent_id", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        fetcher,
        "send_member_message_detailed",
        AsyncMock(return_value=SimpleNamespace(attempts=[], failure_count=0, matched_route_ids=set())),
    )
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())

    mock_translate = AsyncMock(return_value=("译文", "gemini-flash"))
    monkeypatch.setattr(fetcher, "translate_text_with_model", mock_translate)

    member = {"m_name": "遠藤さくら", "m_id": "55", "group_type": "nogizaka46"}
    msg = {"id": "msg_100", "text": "おはよう", "updated_at": "2026-12-14T08:00:00+09:00", "type": "text"}
    id_list: list = []
    id_set: set = set()
    l_time_ref = [""]

    ok = await fetcher._handle_message(member, msg, id_list, id_set, l_time_ref)
    assert ok is True
    mock_translate.assert_not_awaited()

    # Now enable message translation while master is True -> translator is invoked
    monkeypatch.setattr("src.config.config.ENABLE_MESSAGE_TRANSLATION", True, raising=False)
    msg2 = {"id": "msg_101", "text": "こんばんは", "updated_at": "2026-12-14T20:00:00+09:00", "type": "text"}
    ok2 = await fetcher._handle_message(member, msg2, id_list, id_set, l_time_ref)
    assert ok2 is True
    mock_translate.assert_awaited_once_with("こんばんは", "遠藤さくら", "nogizaka46")


def test_douyin_urls_ignored_silently_while_supported_platforms_preserved():
    from src import qq_commands
    from src.social.url_utils import (
        SocialUrlValidationError,
        extract_social_urls,
        validate_social_url,
    )

    sample = "番外篇 | 猫猫 https://v.douyin.com/c3K-IaQ97Hc/ 复制此链接打开搜索"
    assert extract_social_urls(sample) == ()
    assert qq_commands._SOCIAL_URL_RE.search(sample) is None
    with pytest.raises(SocialUrlValidationError):
        validate_social_url("https://www.douyin.com/video/7718080996289154354")

    assert extract_social_urls("看这个 https://vt.tiktok.com/ZS123abc/") == ("https://vt.tiktok.com/ZS123abc/",)
    assert extract_social_urls("看看 https://x.com/nogizaka46/status/123456") == ("https://x.com/nogizaka46/status/123456",)
    assert extract_social_urls("图 https://www.instagram.com/p/C9abc123/") == ("https://www.instagram.com/p/C9abc123/",)
