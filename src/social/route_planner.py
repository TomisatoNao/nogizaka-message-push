"""社交动态路由规划。

RoutePlanner 只负责“这条动态应该投递到哪些目标”，不执行网络请求，也不
写入投递状态。这样路由规则可以在没有真实平台连接的情况下独立测试。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from src.delivery_policy import (
    normalize_social_card_mode,
    normalize_translation_mode,
    resolve_channel_social_card_mode,
    resolve_channel_translation_mode,
    resolve_live_flags,
)
from src.platforms import qq_official, tgbot
from src.social.adapters import (
    ChannelAdapter,
    NapCatAdapter,
    OfficialTarget,
    QQOfficialAdapter,
    TelegramAdapter,
    TelegramTarget,
)
from src.social.contracts import DeliveryTarget
from src.social.models import Post
from src.social.settings import RuntimeConfig
from src.utils import match_member_filter


@dataclass(frozen=True)
class PlannedRoute:
    """一个已经匹配、等待 DeliveryService 执行的路由。"""

    route_id: str
    adapter: ChannelAdapter
    target: DeliveryTarget


class RoutePlanner:
    """按通道开关、平台过滤器和显式目标生成路由计划。"""

    def __init__(
        self,
        config=None,
        *,
        config_view: RuntimeConfig | None = None,
        telegram_provider: Callable[[], Iterable[Any]] | None = None,
        official_provider: Callable[[], Iterable[Any]] | None = None,
        napcat_routes_provider: Callable[[], Iterable[Mapping[str, Any]]] | None = None,
        adapters: Mapping[str, ChannelAdapter] | None = None,
        logger: Callable[..., None] | None = None,
    ):
        self._runtime = config_view or RuntimeConfig(config)
        self._telegram_provider = telegram_provider or tgbot.get_configured_bots
        self._official_provider = official_provider or qq_official.get_configured_bots
        self._napcat_routes_provider = napcat_routes_provider or (
            lambda: self._runtime.list("NAPCAT_ROUTES")
        )
        provided = dict(adapters or {})
        self._adapters: dict[str, ChannelAdapter] = {
            "tg": provided.get("tg") or TelegramAdapter(logger=logger),
            "napcat": provided.get("napcat") or NapCatAdapter(logger=logger),
            "qq_official": provided.get("qq_official")
            or QQOfficialAdapter(logger=logger),
        }

    @property
    def runtime_config(self) -> RuntimeConfig:
        return self._runtime

    @property
    def adapters(self) -> Mapping[str, ChannelAdapter]:
        """只读适配器映射；发送仍由 DeliveryService 编排。"""
        return self._adapters

    @staticmethod
    def _target_matches(
        candidate: DeliveryTarget,
        requested: DeliveryTarget,
    ) -> bool:
        """按领域字段匹配目标；不解析旧字符串。"""
        if requested.channel and candidate.channel != requested.channel:
            return False
        if requested.target_id and candidate.target_id != requested.target_id:
            return False
        if requested.scope and candidate.scope != requested.scope:
            return False
        if requested.bot_name and candidate.bot_name != requested.bot_name:
            return False
        return True

    @classmethod
    def _selected(
        cls,
        requested: list[DeliveryTarget] | None,
        candidate: DeliveryTarget,
    ) -> bool:
        return requested is None or any(
            cls._target_matches(candidate, target) for target in requested
        )

    def _resolve_card_mode(self, route_mode: Any) -> str:
        override = normalize_social_card_mode(route_mode)
        if override:
            return override
        return resolve_channel_social_card_mode(None, dict(self._runtime.raw_config))

    @staticmethod
    def _resolve_translation_mode(target: Any) -> str:
        return resolve_channel_translation_mode(target)

    def plan(
        self,
        post: Post,
        targets: list[DeliveryTarget] | None = None,
    ) -> list[PlannedRoute]:
        if targets is not None:
            # QQ 指令的目标已经绑定了真实 Bot 实例，直接生成一个路由；
            # WebUI 目标没有运行时对象，继续从 provider 中解析配置。
            direct_routes: list[PlannedRoute] = []
            for target in targets:
                if target.runtime is None:
                    continue
                adapter = self._adapters.get(target.channel)
                if adapter is None:
                    continue
                direct_routes.append(
                    PlannedRoute(
                        route_id=target.route_id,
                        adapter=adapter,
                        target=target,
                    )
                )
            if direct_routes:
                return direct_routes

        member_name = post.extra.get("member_name")
        account_name = post.extra.get("account") or post.author
        platform = post.platform.lower()
        routes: list[PlannedRoute] = []

        if self._runtime.channel_enabled("tg"):
            for bot in self._telegram_provider() or ():
                if not getattr(bot, "token", None) or not getattr(
                    bot, "target_chat", None
                ):
                    continue
                candidate = DeliveryTarget(
                    channel="tg",
                    target_id=str(bot.target_chat),
                    bot_name=str(getattr(bot, "name", "") or ""),
                )
                if not self._selected(targets, candidate):
                    continue
                if targets is None and not self._matches_filters(
                    bot,
                    platform,
                    member_name,
                    account_name,
                ):
                    continue
                route_id = f"tg:{getattr(bot, 'name', bot.target_chat)}"
                tg_card_mode = self._resolve_card_mode(getattr(bot, "social_card_mode", ""))
                tg_trans_mode = self._resolve_translation_mode(bot)
                target = DeliveryTarget(
                    channel="tg",
                    target_id=str(bot.target_chat),
                    bot_name=str(getattr(bot, "name", "") or ""),
                ).bind_runtime(
                    TelegramTarget(
                        bot=bot,
                        card_mode=tg_card_mode,
                        translation_mode=tg_trans_mode,
                    ),
                    route_id=route_id,
                )
                routes.append(
                    PlannedRoute(
                        route_id=route_id,
                        adapter=self._adapters["tg"],
                        target=target,
                    )
                )

        if self._runtime.channel_enabled("napcat"):
            for route in self._napcat_routes_provider() or ():
                if not isinstance(route, Mapping):
                    continue
                group_id = route.get("group_id")
                if not group_id:
                    continue
                candidate = DeliveryTarget(
                    channel="napcat",
                    target_id=str(group_id),
                    scope="groups",
                )
                if not self._selected(targets, candidate):
                    continue
                if targets is None and not self._matches_filters(
                    route,
                    platform,
                    member_name,
                    account_name,
                ):
                    continue
                route_id = f"napcat:{group_id}"
                route_runtime = dict(route)
                route_runtime["social_card_mode"] = self._resolve_card_mode(route.get("social_card_mode"))
                route_runtime["translation_mode"] = self._resolve_translation_mode(route)
                target = DeliveryTarget(
                    channel="napcat",
                    target_id=str(group_id),
                    scope="groups",
                ).bind_runtime(route_runtime, route_id=route_id)
                routes.append(
                    PlannedRoute(
                        route_id=route_id,
                        adapter=self._adapters["napcat"],
                        target=target,
                    )
                )

        if self._runtime.channel_enabled("qq_official"):
            for bot in self._official_provider() or ():
                send_private = bool(getattr(bot, "target_openid", None))
                send_group = bool(getattr(bot, "group_openid", None))
                if targets is None and not self._matches_filters(
                    bot,
                    platform,
                    member_name,
                    account_name,
                ):
                    continue
                official_card_mode = self._resolve_card_mode(getattr(bot, "social_card_mode", ""))
                official_trans_mode = self._resolve_translation_mode(bot)
                # 私聊和群聊是两个独立路由，分别持久化成功状态；一个目标
                # 失败时不会阻塞或重复发送另一个目标。
                if send_private:
                    candidate = DeliveryTarget(
                        channel="qq_official",
                        target_id=str(bot.target_openid),
                        scope="users",
                        bot_name=str(getattr(bot, "name", "") or ""),
                    )
                    if not self._selected(targets, candidate):
                        send_private = False
                if send_group:
                    candidate = DeliveryTarget(
                        channel="qq_official",
                        target_id=str(bot.group_openid),
                        scope="groups",
                        bot_name=str(getattr(bot, "name", "") or ""),
                    )
                    if not self._selected(targets, candidate):
                        send_group = False
                if send_private:
                    route_id = f"official:{bot.name}:private"
                    target = DeliveryTarget(
                        channel="qq_official",
                        target_id=str(bot.target_openid),
                        scope="users",
                        bot_name=str(getattr(bot, "name", "") or ""),
                    ).bind_runtime(
                        OfficialTarget(
                            bot,
                            scope="users",
                            target_id=str(bot.target_openid),
                            allow_missing_media=True,
                            card_mode=official_card_mode,
                            translation_mode=official_trans_mode,
                        ),
                        route_id=route_id,
                    )
                    routes.append(
                        PlannedRoute(
                            route_id=route_id,
                            adapter=self._adapters["qq_official"],
                            target=target,
                        )
                    )
                if send_group:
                    route_id = f"official:{bot.name}:group"
                    target = DeliveryTarget(
                        channel="qq_official",
                        target_id=str(bot.group_openid),
                        scope="groups",
                        bot_name=str(getattr(bot, "name", "") or ""),
                    ).bind_runtime(
                        OfficialTarget(
                            bot,
                            scope="groups",
                            target_id=str(bot.group_openid),
                            allow_missing_media=True,
                            card_mode=official_card_mode,
                            translation_mode=official_trans_mode,
                        ),
                        route_id=route_id,
                    )
                    routes.append(
                        PlannedRoute(
                            route_id=route_id,
                            adapter=self._adapters["qq_official"],
                            target=target,
                        )
                    )

        return routes

    @staticmethod
    def _platform_switch_enabled(target: Any, platform: str) -> bool:
        if platform == "tiktok_live":
            return resolve_live_flags(target)[1]
        if platform == "showroom":
            return resolve_live_flags(target)[2]
        key = f"push_{platform}"
        if isinstance(target, Mapping):
            val = target.get(key)
        else:
            val = getattr(target, key, None)
        return True if val is None else bool(val)

    @staticmethod
    def _matches_social_filter(
        social_filter: Iterable[Any] | None,
        account_name: str,
        member_name: str | None,
    ) -> bool:
        filters = [str(f).strip() for f in (social_filter or ()) if str(f).strip()]
        if not filters:
            return True
        account_norm = str(account_name or "").strip().lstrip("@").lower()
        handle_filters = {f.lstrip("@").lower() for f in filters}
        if account_norm and account_norm in handle_filters:
            return True
        if member_name and match_member_filter(member_name, filters):
            return True
        return False

    @staticmethod
    def _matches_filters(
        target: Any,
        platform: str,
        member_name: str | None,
        account_name: str,
    ) -> bool:
        if not RoutePlanner._platform_switch_enabled(target, platform):
            return False

        if isinstance(target, Mapping):
            member_filter = target.get("member_filter") or []
            social_filter = target.get("social_filter") or []
        else:
            member_filter = getattr(target, "member_filter", None) or []
            social_filter = getattr(target, "social_filter", None) or []

        # 显式填写社媒白名单时以社媒白名单为准，避免被消息成员白名单交叉误杀；
        # 仅在社媒白名单留空且配置了成员白名单时，才仅放行该白名单成员绑定的社媒账号（公共账号不穿透）。
        if social_filter:
            return RoutePlanner._matches_social_filter(
                social_filter, account_name, member_name
            )
        if member_filter:
            return bool(member_name and match_member_filter(member_name, member_filter))
        return True


def _match_napcat_route(config: Mapping[str, Any] | None, group_id: str | int) -> Mapping[str, Any] | None:
    if not isinstance(config, Mapping):
        return None
    target_gid = str(group_id).strip()
    from src.social.settings import RuntimeConfig
    routes = RuntimeConfig(dict(config)).list("NAPCAT_ROUTES") or config.get("napcat_routes") or ()
    for route in routes:
        if isinstance(route, Mapping) and str(route.get("group_id") or "").strip() == target_gid:
            return route
    return None


def build_napcat_direct_target(
    config: Mapping[str, Any] | None,
    group_id: str | int,
    *,
    self_id: str | None = None,
    reply_message_id: str | None = None,
    card_mode: str = "",
    translation_mode: str = "",
    route_id: str = "",
) -> DeliveryTarget:
    """构造单次直投 NapCat 群目标（被动解析与主动推流复用同一策略继承链）。"""
    matched_route = _match_napcat_route(config, group_id)
    runtime_cfg: dict[str, Any] = dict(matched_route) if matched_route is not None else {}
    gid_str = str(group_id).strip()
    runtime_cfg["group_id"] = int(gid_str) if gid_str.isdigit() else group_id
    explicit_card = normalize_social_card_mode(card_mode)
    runtime_cfg["social_card_mode"] = explicit_card or resolve_channel_social_card_mode(matched_route, config)
    runtime_cfg["translation_mode"] = (
        normalize_translation_mode(translation_mode)
        if str(translation_mode or "").strip()
        else resolve_channel_translation_mode(matched_route)
    )
    if self_id:
        runtime_cfg["self_id"] = self_id
    if reply_message_id:
        runtime_cfg["reply_message_id"] = reply_message_id
    return DeliveryTarget(
        channel="napcat",
        target_id=gid_str,
        scope="groups",
    ).bind_runtime(
        runtime_cfg,
        route_id=route_id or f"napcat:inbound:{gid_str}",
    )


def build_official_direct_target(
    config: Mapping[str, Any] | None,
    bot: Any,
    *,
    scope: str,
    target_id: str,
    card_mode: str = "",
    translation_mode: str = "",
    allow_missing_media: bool = True,
    route_id: str = "",
) -> DeliveryTarget:
    """构造单次直投 QQ 官方 Bot 目标（继承 Bot 与全局展示策略）。"""
    normalized_scope = "groups" if scope == "groups" else "users"
    explicit_card = normalize_social_card_mode(card_mode)
    resolved_card = explicit_card or resolve_channel_social_card_mode(bot, config)
    resolved_trans = (
        normalize_translation_mode(translation_mode)
        if str(translation_mode or "").strip()
        else resolve_channel_translation_mode(bot)
    )
    return DeliveryTarget(
        channel="qq_official",
        target_id=str(target_id),
        scope=normalized_scope,
        bot_name=str(getattr(bot, "name", "") or ""),
    ).bind_runtime(
        OfficialTarget(
            bot,
            scope=normalized_scope,
            target_id=str(target_id),
            allow_missing_media=allow_missing_media,
            card_mode=resolved_card,
            translation_mode=resolved_trans,
        ),
        route_id=route_id or f"official:direct:{normalized_scope}:{target_id}",
    )


__all__ = [
    "PlannedRoute",
    "RoutePlanner",
    "build_napcat_direct_target",
    "build_official_direct_target",
]
