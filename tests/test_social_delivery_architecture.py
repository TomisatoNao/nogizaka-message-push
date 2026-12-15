"""第三阶段投递架构契约测试。"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import pytest

from src.social.adapters import DeliveryTarget
from src.social.delivery_service import ArchiveService, DeliveryService
from src.social.models import MediaItem, Post
from src.social.route_planner import PlannedRoute, RoutePlanner


class _Adapter:
    def __init__(self, outcomes: dict[str, bool]):
        self.outcomes = outcomes
        self.calls: list[str] = []

    async def send_post(self, target, _text, _media):
        self.calls.append(target.route_id)
        return self.outcomes.get(target.route_id, False)


class _Planner:
    def __init__(self, routes):
        self.routes = routes

    def plan(self, _post, _target_channels=None):
        return list(self.routes)


class _State:
    def __init__(self):
        self.success: set[str] = set()
        self.records: list[tuple[str, bool, str]] = []

    def delivered_routes(self, _platform, _item_id):
        return set(self.success)

    def mark_route_result(self, _platform, _item_id, route_id, ok, error=""):
        self.records.append((route_id, ok, error))
        if ok:
            self.success.add(route_id)


@dataclass
class _Archive:
    calls: int = 0

    def archive(self, _post):
        self.calls += 1
        return True


def _post():
    return Post(
        platform="instagram",
        post_id="post-1",
        author="account",
        text="正文",
        media=[MediaItem(type="image", url="https://example.test/a.jpg")],
    )


def test_delivery_service_persists_each_route_and_skips_successful_route():
    adapter = _Adapter({"route:ok": True, "route:retry": False})
    routes = [
        PlannedRoute("route:ok", adapter, DeliveryTarget("route:ok", "test", {})),
        PlannedRoute("route:retry", adapter, DeliveryTarget("route:retry", "test", {})),
    ]
    state = _State()
    archive = _Archive()
    service = DeliveryService(
        {},
        planner=_Planner(routes),
        state=state,
        archive_service=ArchiveService(archive.archive),
    )

    first = service.deliver_post(_post(), "统一正文")
    assert first.outcome == "partial"
    assert first.success_routes == 1 and first.failed_routes == 1
    assert adapter.calls == ["route:ok", "route:retry"]
    assert state.success == {"route:ok"}
    assert archive.calls == 1

    # 失败路由恢复后，已成功路由不会再次调用；结果包含跳过计数。
    adapter.outcomes["route:retry"] = True
    second = service.deliver_post(_post(), "统一正文", archive=False)
    assert second.outcome == "success"
    assert second.skipped_routes == 1
    assert second.attempted_routes == 1
    assert adapter.calls == ["route:ok", "route:retry", "route:retry"]


def test_delivery_service_returns_no_route_without_invoking_adapter():
    adapter = _Adapter({})
    service = DeliveryService(
        {},
        planner=_Planner([]),
        adapters={},
    )

    result = service.deliver_post(_post(), "统一正文", archive=False)
    assert result.outcome == "no_route"
    assert result.matched_routes == 0
    assert result.route_results == ()
    assert adapter.calls == []


def test_social_napcat_route_timeout_is_bounded(monkeypatch):
    timed_out_targets = []

    class _HangingAdapter:
        async def send_post(self, _target, _text, _media):
            await asyncio.sleep(1)
            return True

    route = PlannedRoute(
        "napcat:123",
        _HangingAdapter(),
        DeliveryTarget("napcat", "123", "groups"),
    )
    monkeypatch.setattr(
        "src.platforms.napcat.record_send_timeout",
        timed_out_targets.append,
    )
    service = DeliveryService(
        {"napcat_send_timeout_seconds": 0.01},
        planner=_Planner([route]),
        logger=lambda *_a, **_k: None,
    )

    result = service.deliver_post(_post(), "统一正文", archive=False)

    assert result.outcome == "failed"
    assert result.errors == ("napcat:123: timeout",)
    assert timed_out_targets == ["123"]


@pytest.mark.parametrize("platform", ["x", "instagram", "tiktok", "tiktok_live", "showroom"])
def test_route_planner_respects_per_platform_subscription_switch(platform):
    """自动社媒路由必须由对应的 push_* 开关控制，不能把关闭误当成全量订阅。"""
    target = {f"push_{platform}": False}
    assert not RoutePlanner._matches_filters(target, platform, "成员", "账号")

    # 未配置过滤器代表该内容类型下接收全部成员/账号。
    assert RoutePlanner._matches_filters(
        {f"push_{platform}": True}, platform, "成员", "账号"
    )


def test_route_planner_empty_filters_match_all_and_nonmatching_filters_are_skipped():
    assert RoutePlanner._matches_filters(
        {"push_instagram": True, "member_filter": [], "social_filter": []},
        "instagram",
        "成员",
        "账号",
    )
    assert not RoutePlanner._matches_filters(
        {"push_instagram": True, "social_filter": ["other_account"]},
        "instagram",
        "成员",
        "账号",
    )


def test_route_planner_push_live_and_explicit_social_filter_precedence():
    # push_live=False 必须拦截 tiktok_live 和 showroom，同时兼容旧字段
    assert not RoutePlanner._matches_filters(
        {"push_live": False},
        "tiktok_live",
        "冨里 奈央",
        "nao_tt",
    )
    assert not RoutePlanner._matches_filters(
        {"push_live": False},
        "showroom",
        "冨里 奈央",
        "46_tomisatonao",
    )
    assert RoutePlanner._matches_filters(
        {"push_live": True},
        "showroom",
        "冨里 奈央",
        "46_tomisatonao",
    )
    assert RoutePlanner._matches_filters(
        {"push_live": True},
        "tiktok_live",
        "冨里 奈央",
        "nao_tt",
    )

    # 显式 social_filter 存在时，不因 member_filter 只选了另一位成员而交叉误杀，且忽略 @ 与大小写
    target = {
        "push_x": True,
        "member_filter": ["遠藤さくら"],
        "social_filter": ["@Sakura_Demo", "nogizaka46"],
    }
    assert RoutePlanner._matches_filters(target, "x", "冨里 奈央", "sakura_demo")
    assert RoutePlanner._matches_filters(target, "x", None, "NOGIZAKA46")
    assert not RoutePlanner._matches_filters(target, "x", "遠藤さくら", "other_x")

    # social_filter 留空且配置了 member_filter 时，仅推送白名单成员名下的社媒账号，公共账号不穿透
    member_scoped = {
        "push_instagram": True,
        "member_filter": ["冨里 奈央"],
        "social_filter": [],
    }
    assert RoutePlanner._matches_filters(member_scoped, "instagram", "冨里 奈央", "nao.tomisato_official")
    assert not RoutePlanner._matches_filters(member_scoped, "instagram", None, "rei_inoue.official")
    assert not RoutePlanner._matches_filters(member_scoped, "instagram", "池田 瑛紗", "teresa.official")


def test_tiktok_live_start_post_attaches_member_name():
    from src.social.fetchers.tiktok_live_fetcher import TikTokLiveFetcher

    fetcher = TikTokLiveFetcher(
        config={
            "platforms": {"tiktok_live": {"enabled": True, "accounts": []}},
            "monitor": [{"id": "55", "name": "遠藤さくら", "social": {"tiktok": "@sakura_tt"}}],
        }
    )
    post = fetcher._build_start_post(
        account="sakura_tt",
        display="遠藤さくら",
        live_url="https://www.tiktok.com/@sakura_tt/live",
        session_key="tiktok_live_sakura_tt_1",
        room_id="1",
        started_at=1700000000.0,
    )
    assert post.extra["member_name"] == "遠藤さくら"
    assert post.extra["account"] == "sakura_tt"


def test_normalize_config_preserves_napcat_blog_card_mode(tmp_path):
    from src.config.config import _normalize_config

    raw = {
        "schema_version": 2,
        "accounts": {},
        "monitor": [],
        "channels": {"napcat": True},
        "napcat_routes": [
            {
                "group_id": 123456,
                "push_blog": True,
                "blog_card_mode": "card_only",
            }
        ],
    }
    normalized = _normalize_config(raw)
    assert normalized["napcat_routes"][0]["blog_card_mode"] == "card_only"


@pytest.mark.asyncio
async def test_qq_official_adapter_supports_direct_target_and_official_target():
    from src.social.adapters import OfficialTarget, QQOfficialAdapter

    class _MockBot:
        def __init__(self):
            self.sent_texts = []
            self.sent_media = []

        async def send_private_text(self, openid, text):
            self.sent_texts.append(("users", openid, text))
            return True

        async def send_group_text(self, openid, text):
            self.sent_texts.append(("groups", openid, text))
            return True

        async def send_media_file(self, scope, openid, media_type, content, filename=""):
            self.sent_media.append((scope, openid, media_type, content, filename))
            return True

    adapter = QQOfficialAdapter()
    bot = _MockBot()

    # 1. 验证直接绑定 Bot 实例的 target 能正常解析出 scope 和 target_id 并发送
    t1 = DeliveryTarget(
        channel="qq_official",
        target_id="user123",
        scope="users",
        bot_name="bot1",
    ).bind_runtime(bot, route_id="t1")
    assert await adapter.send_text(t1, "hello user") is True
    assert bot.sent_texts == [("users", "user123", "hello user")]

    # 2. 验证绑定 OfficialTarget 的 target
    t2 = DeliveryTarget(
        channel="qq_official",
        target_id="group456",
        scope="groups",
        bot_name="bot1",
    ).bind_runtime(
        OfficialTarget(bot, scope="groups", target_id="group456"), route_id="t2"
    )
    assert await adapter.send_text(t2, "hello group") is True
    assert bot.sent_texts[-1] == ("groups", "group456", "hello group")
