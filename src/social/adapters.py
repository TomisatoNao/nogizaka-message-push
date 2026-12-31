"""社交投递通道适配器。

适配器只知道如何调用对应平台的发送 API；路由匹配、重试状态和归档均由
``RoutePlanner`` / ``DeliveryService`` 负责。每个适配器同时提供细粒度的
``send_text`` / ``send_media`` 协议方法，以及 ``send_post`` 以保留旧版
NapCat 消息链的一次性发送语义。
"""

from __future__ import annotations

import asyncio
import base64
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from src.config.store import get_config
from src.platforms import napcat
from src.social.contracts import DeliveryTarget
from src.social.errors import SocialDeliveryUnconfirmed
from src.social.models import MediaItem


@dataclass(frozen=True)
class OfficialTarget:
    """QQ 官方 Bot 的私聊/群聊目标描述。"""

    bot: Any
    scope: str | None = None
    target_id: str = ""
    send_private: bool = False
    send_group: bool = False
    allow_missing_media: bool = False
    card_mode: str = ""
    card_path: str = ""
    translation_mode: str = "bilingual"


@dataclass(frozen=True)
class TelegramTarget:
    """Telegram Bot 的社媒目标包装，携带单通道卡片与翻译展示模式。"""

    bot: Any
    card_mode: str = ""
    card_path: str = ""
    translation_mode: str = "bilingual"


def _is_telegram_timeout_error(exc: BaseException) -> bool:
    """Return True when a Telegram send may already have reached the server."""
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return True
    try:
        from telegram.error import TimedOut

        if isinstance(exc, TimedOut):
            return True
    except ImportError:
        pass
    return False


def _is_telegram_retry_or_network_error(exc: BaseException) -> bool:
    """Return True for Telegram rate-limit or transport errors unsafe to fan out."""
    try:
        from telegram.error import NetworkError, RetryAfter

        if isinstance(exc, (RetryAfter, NetworkError)):
            return True
    except ImportError:
        pass
    return False


@runtime_checkable
class ChannelAdapter(Protocol):
    """所有实际发送通道必须实现的最小协议。"""

    async def send_text(self, target: DeliveryTarget, text: str) -> bool:
        ...

    async def send_media(self, target: DeliveryTarget, media: MediaItem) -> bool:
        ...


def _target_value(target: DeliveryTarget) -> Any:
    if isinstance(target, DeliveryTarget):
        return target.runtime if target.runtime is not None else target
    return target


def _media_type(media: MediaItem) -> str:
    if media.type == "image":
        return "image"
    if media.type == "video":
        return "video"
    if media.type == "audio":
        return "record"
    return "image"


class TelegramAdapter:
    """Telegram Bot 发送适配器。"""

    def __init__(self, logger: Callable[..., None] | None = None):
        self._log = logger or (lambda *_args, **_kwargs: None)

    @staticmethod
    def _unwrap_bot(target: DeliveryTarget) -> Any:
        descriptor = _target_value(target)
        if isinstance(descriptor, TelegramTarget):
            return descriptor.bot
        return descriptor

    @staticmethod
    def _format_stream_html(text: str) -> str:
        import html as html_lib
        import re as re_mod

        escaped = html_lib.escape(str(text or ""))
        return re_mod.sub(
            r"(📺 播放流直链（m3u8）：\n)([^\n]+)",
            lambda m: f"{m.group(1)}<code>{m.group(2)}</code>",
            escaped,
        )

    async def send_text(self, target: DeliveryTarget, text: str) -> bool:
        bot = self._unwrap_bot(target)
        if "📺 播放流直链（m3u8）：" in (text or "") and hasattr(bot, "_send_html"):
            return bool(await bot._send_html(bot.target_chat, self._format_stream_html(text)))
        return bool(await bot._post_message(bot.target_chat, text))

    async def send_media(self, target: DeliveryTarget, media: MediaItem) -> bool:
        bot = self._unwrap_bot(target)
        path = media.local_path
        if not path or not os.path.exists(path):
            # 旧版 Telegram 路径对缺少本地文件采取“跳过”，保持兼容。
            return True
        if media.type not in {"image", "video", "audio"}:
            return True

        try:
            with open(path, "rb") as media_file:
                if media.type == "image":
                    await bot._bot.send_photo(
                        chat_id=bot.target_chat,
                        photo=media_file,
                    )
                elif media.type == "video":
                    await bot._bot.send_video(
                        chat_id=bot.target_chat,
                        video=media_file,
                    )
                else:
                    await bot._bot.send_audio(
                        chat_id=bot.target_chat,
                        audio=media_file,
                    )
            return True
        except (OSError, ValueError) as exc:
            self._log(
                f"⚠️ TG Bot 发送{media.type}失败: {type(exc).__name__}",
                is_error=True,
            )
            return False

    async def _send_combined_photo_caption(
        self,
        bot: Any,
        media: MediaItem,
        text: str,
    ) -> bool:
        raw_bot = getattr(bot, "_bot", None)
        if raw_bot is None or not hasattr(raw_bot, "send_photo"):
            return False
        path = media.local_path
        if not path or not os.path.isfile(path):
            return False
        html_caption = self._format_stream_html(text)
        if len(html_caption) > 1000:
            return False
        try:
            with open(path, "rb") as f:
                data = f.read()
            if not data:
                return False
            await raw_bot.send_photo(
                chat_id=bot.target_chat,
                photo=data,
                caption=html_caption,
                parse_mode="HTML",
            )
            return True
        except Exception as exc:
            if _is_telegram_timeout_error(exc):
                raise SocialDeliveryUnconfirmed("Telegram 图文单发超时，送达状态未确认") from exc
            return False

    async def _send_image_album(
        self,
        target: DeliveryTarget,
        bot: Any,
        images: list[MediaItem],
    ) -> bool:
        raw_bot = getattr(bot, "_bot", None)
        if raw_bot is None or not hasattr(raw_bot, "send_media_group"):
            for item in images:
                if not await self.send_media(target, item):
                    return False
            return True
        try:
            from telegram import InputMediaPhoto
        except ImportError:
            for item in images:
                if not await self.send_media(target, item):
                    return False
            return True

        for i in range(0, len(images), 10):
            batch = images[i : i + 10]
            if len(batch) == 1:
                if not await self.send_media(target, batch[0]):
                    return False
                continue
            payloads: list[Any] = []
            try:
                for item in batch:
                    with open(item.local_path, "rb") as f:
                        payloads.append(InputMediaPhoto(media=f.read()))
            except OSError:
                for item in batch:
                    if not await self.send_media(target, item):
                        return False
                continue
            try:
                await raw_bot.send_media_group(chat_id=bot.target_chat, media=payloads)
            except Exception as exc:
                if _is_telegram_timeout_error(exc):
                    raise SocialDeliveryUnconfirmed("Telegram 相册发送超时，送达状态未确认") from exc
                if _is_telegram_retry_or_network_error(exc):
                    return False
                for item in batch:
                    if not await self.send_media(target, item):
                        return False
        return True

    async def send_post(
        self,
        target: DeliveryTarget,
        text: str,
        media: list[MediaItem],
    ) -> bool:
        descriptor = _target_value(target)
        bot = self._unwrap_bot(target)
        card_path = str(getattr(descriptor, "card_path", "") or "").strip()
        if not card_path and isinstance(descriptor, Mapping):
            card_path = str(descriptor.get("card_path") or "").strip()

        header_sent = False
        if card_path and os.path.isfile(card_path):
            send_photo_file = getattr(bot, "send_photo_file", None)
            if callable(send_photo_file):
                header_sent = bool(await send_photo_file(card_path))
            if not header_sent:
                card_media = MediaItem(type="image", url="", local_path=card_path)
                header_sent = await self.send_media(target, card_media)
        elif (
            len(media) == 1
            and media[0].type == "image"
            and media[0].local_path
            and os.path.isfile(media[0].local_path)
            and await self._send_combined_photo_caption(bot, media[0], text)
        ):
            return True

        if not header_sent:
            if not await self.send_text(target, text):
                return False

        local_images = [
            item
            for item in media
            if item.type == "image" and item.local_path and os.path.isfile(item.local_path)
        ]
        if len(local_images) >= 2:
            if not await self._send_image_album(target, bot, local_images):
                return False
            for item in media:
                if item not in local_images:
                    if not await self.send_media(target, item):
                        return False
            return True

        for item in media:
            if not await self.send_media(target, item):
                return False
        return True


class NapCatAdapter:
    """NapCat / OneBot11 群消息适配器。"""

    def __init__(self, logger: Callable[..., None] | None = None):
        self._log = logger or (lambda *_args, **_kwargs: None)

    @staticmethod
    def _group_id(target: DeliveryTarget) -> Any:
        route = _target_value(target)
        return route.get("group_id") if isinstance(route, Mapping) else route

    async def _send_message(self, target: DeliveryTarget, chain: list[dict]) -> bool:
        """Keep the legacy adapter seam while retaining detailed route status."""

        # Service-managed routes already have a progress context. Direct adapter
        # callers get a local one so an unknown receipt cannot collapse to True.
        with napcat.track_delivery_progress() as progress:
            sent = await napcat.send_qq_message(self._group_id(target), chain)
            if progress.last_error_code == "delivery_unconfirmed":
                raise SocialDeliveryUnconfirmed("delivery_unconfirmed")
            return bool(sent)

    @staticmethod
    def _forward_identity(target: DeliveryTarget) -> tuple[int, str] | None:
        """读取合并转发节点所需的机器人身份。

        反向 WebSocket 入站路由会把 NapCat 事件中的 ``self_id`` 绑定到
        ``DeliveryTarget.runtime``，因此这条链路无需额外配置。定时路由
        没有事件上下文时可在路由中设置 ``forward_user_id``，或使用
        ``NAPCAT_FORWARD_USER_ID`` 环境变量；缺少有效 QQ 号就回退普通
        消息链，避免向 NapCat 发送一个会被拒绝的伪节点。
        """

        route = _target_value(target)
        user_id: object = ""
        nickname: object = ""
        if isinstance(route, Mapping):
            user_id = (
                route.get("forward_user_id")
                or route.get("self_id")
                or route.get("bot_id")
            )
            nickname = (
                route.get("forward_nickname")
                or route.get("self_nickname")
                or route.get("nickname")
            )
        else:
            user_id = (
                getattr(route, "forward_user_id", None)
                or getattr(route, "self_id", None)
                or getattr(route, "bot_id", None)
            )
            nickname = (
                getattr(route, "forward_nickname", None)
                or getattr(route, "self_nickname", None)
                or getattr(route, "nickname", None)
            )

        if not user_id:
            user_id = os.getenv("NAPCAT_FORWARD_USER_ID", "")
        if not user_id:
            user_id = get_config().delivery.napcat_forward_user_id
        if not user_id:
            runtime = getattr(target, "runtime", None)
            if isinstance(runtime, Mapping):
                user_id = runtime.get("self_id") or runtime.get("forward_user_id")
        if not nickname:
            nickname = (
                os.getenv("NAPCAT_FORWARD_NICKNAME", "")
                or get_config().delivery.napcat_forward_nickname
            )

        if isinstance(user_id, bool):
            return None
        normalized_id = str(user_id or "").strip()
        if (
            not normalized_id.isdigit()
            or int(normalized_id) <= 0
            or len(normalized_id) > 20
        ):
            return None
        normalized_name = str(nickname or "坂道监控").strip()[:64] or "坂道监控"
        return int(normalized_id), normalized_name

    @classmethod
    def _forward_nodes(
        cls,
        target: DeliveryTarget,
        text: str | None,
        media_items: list[dict],
        *,
        post_time: int | None = None,
        nickname_override: str = "",
    ) -> list[dict] | None:
        """把正文（可选）与媒体包装为彼此独立的 OneBot 自定义转发节点。"""

        identity = cls._forward_identity(target)
        if identity is None or not media_items:
            return None
        user_id, nickname = identity
        if nickname_override.strip():
            nickname = nickname_override.strip()[:64]
        node_time = int(post_time or time.time())
        nodes: list[dict] = []
        if text:
            nodes.append(
                {
                    "type": "node",
                    "data": {
                        "user_id": user_id,
                        "nickname": nickname,
                        "time": node_time,
                        "content": [{"type": "text", "data": {"text": text}}],
                    },
                }
            )
        for item in media_items:
            nodes.append(
                {
                    "type": "node",
                    "data": {
                        "user_id": user_id,
                        "nickname": nickname,
                        "time": node_time,
                        "content": [item],
                    },
                }
            )
        return nodes

    @classmethod
    def build_forward_nodes(
        cls,
        target: Any,
        text: str | None,
        media_items: list[dict],
        *,
        post_time: int | None = None,
        nickname_override: str = "",
    ) -> list[dict] | None:
        """把正文与媒体列表封装为 OneBot 自定义合并转发节点（供社媒与博客共用）。"""
        return cls._forward_nodes(
            target,
            text,
            media_items,
            post_time=post_time,
            nickname_override=nickname_override,
        )

    @classmethod
    async def send_group_bundle(
        cls,
        target: Any,
        media_items: list[dict],
        *,
        group_id: Any = None,
        text: str | None = None,
        post_time: int | None = None,
        nickname_override: str = "",
        fallback_items: list[dict] | None = None,
    ) -> bool | None:
        """发送群合并转发包；缺少转发身份时按 ``fallback_items`` 回退或返回 ``None``。"""
        gid = cls._group_id(target) if group_id is None else group_id
        nodes = cls.build_forward_nodes(
            target,
            text,
            media_items,
            post_time=post_time,
            nickname_override=nickname_override,
        )
        if nodes is not None:
            result = await napcat.send_group_forward_message_detailed(int(gid), nodes)
            if result.error_code == "delivery_unconfirmed":
                raise SocialDeliveryUnconfirmed("delivery_unconfirmed")
            return bool(result.ok)
        if fallback_items is not None:
            with napcat.track_delivery_progress() as progress:
                sent = await napcat.send_qq_message(int(gid), fallback_items)
                if progress.last_error_code == "delivery_unconfirmed":
                    raise SocialDeliveryUnconfirmed("delivery_unconfirmed")
                return bool(sent)
        return None

    @staticmethod
    def _runtime_str(target: DeliveryTarget, key: str) -> str:
        route = _target_value(target)
        if isinstance(route, Mapping):
            val = route.get(key)
            if val:
                return str(val).strip()
        runtime = getattr(target, "runtime", None)
        if isinstance(runtime, Mapping):
            val = runtime.get(key)
            if val:
                return str(val).strip()
        return ""

    @classmethod
    def _reply_prefix(cls, target: DeliveryTarget) -> list[dict]:
        reply_id = cls._runtime_str(target, "reply_message_id")
        if reply_id:
            return [{"type": "reply", "data": {"id": reply_id}}]
        return []

    @staticmethod
    def _bounded_env_int(
        name: str,
        default: int,
        *,
        minimum: int,
        maximum: int,
    ) -> int:
        raw = os.getenv(name, "").strip()
        try:
            value = int(raw) if raw else default
        except (TypeError, ValueError):
            value = default
        return max(minimum, min(maximum, value))

    @classmethod
    def _inline_image_limits(cls) -> tuple[int, int]:
        """Return ``(per_image_bytes, batch_payload_bytes)`` limits.

        Small images are cheaper and more reliable as ``base64://`` segments:
        NapCat does not need a second request back to the NAS and the segment
        cannot expire while a forward card is being assembled.  Large images
        and videos continue to use the signed HTTP media endpoint so the
        OneBot request body stays bounded.
        """

        per_image = cls._bounded_env_int(
            "NAPCAT_INLINE_IMAGE_MAX_BYTES",
            4 * 1024 * 1024,
            minimum=0,
            maximum=15 * 1024 * 1024,
        )
        batch = cls._bounded_env_int(
            "NAPCAT_INLINE_IMAGE_BATCH_MAX_BYTES",
            16 * 1024 * 1024,
            minimum=0,
            maximum=64 * 1024 * 1024,
        )
        return per_image, batch

    @classmethod
    def _new_inline_budget(cls) -> dict[str, int]:
        per_image, batch = cls._inline_image_limits()
        return {"per_image": per_image, "remaining": batch}

    @staticmethod
    def _inline_image_uri(
        path: str,
        budget: dict[str, int] | None,
    ) -> str | None:
        if budget is None or budget.get("per_image", 0) <= 0:
            return None
        try:
            size = os.path.getsize(path)
            if size <= 0 or size > budget["per_image"]:
                return None
            with open(path, "rb") as media_file:
                raw = media_file.read()
            if not raw or len(raw) > budget["per_image"]:
                return None
            encoded = base64.b64encode(raw).decode("ascii")
            if len(encoded) > budget.get("remaining", 0):
                return None
            budget["remaining"] -= len(encoded)
            return f"base64://{encoded}"
        except (OSError, ValueError):
            return None

    @classmethod
    def _chain_item(
        cls,
        media: MediaItem,
        *,
        inline_budget: dict[str, int] | None = None,
    ) -> dict | None:
        path = media.local_path
        if not path or not os.path.isfile(path):
            return None
        kind = {
            "image": "image",
            "video": "video",
            "audio": "record",
        }.get(media.type)
        if not kind:
            return None

        file_uri = cls._inline_image_uri(path, inline_budget) if kind == "image" else None
        if not file_uri:
            from src.webui_modules.social_media_service import build_napcat_media_uri

            file_uri = build_napcat_media_uri(path)
        if not file_uri:
            remote_base = str(
                get_config().delivery.napcat_media_base_url
                or os.getenv("NAPCAT_MEDIA_BASE_URL", "")
            ).strip()
            if remote_base:
                # A file:// URI points at the sender's filesystem and is not
                # readable by a NapCat process on another host.  Returning
                # None lets send_post add an explicit placeholder instead of
                # creating a broken/expired QQ image tile.
                return None
            file_uri = "file:///" + os.path.abspath(path).replace("\\", "/")
        return {"type": kind, "data": {"file": file_uri}}

    async def send_text(self, target: DeliveryTarget, text: str) -> bool:
        try:
            return await self._send_message(
                target,
                [{"type": "text", "data": {"text": text}}],
            )
        except (OSError, ValueError) as exc:
            self._log(
                f"⚠️ NapCat 发送文本失败: {type(exc).__name__}",
                is_error=True,
            )
            return False

    async def send_media(self, target: DeliveryTarget, media: MediaItem) -> bool:
        item = self._chain_item(media, inline_budget=self._new_inline_budget())
        if item is None:
            # 与旧版广播一致：媒体文件尚未落地时仍允许正文路由成功。
            return True
        try:
            return await self._send_message(target, [item])
        except (OSError, ValueError) as exc:
            self._log(
                f"⚠️ NapCat 发送媒体失败: {type(exc).__name__}",
                is_error=True,
            )
            return False

    async def send_post(
        self,
        target: DeliveryTarget,
        text: str,
        media: list[MediaItem],
    ) -> bool:
        message_text = text
        media_items: list[dict] = []
        image_items: list[dict] = []
        video_items: list[dict] = []
        other_items: list[dict] = []
        inline_budget = self._new_inline_budget()
        missing_media = 0
        for item in media:
            chain_item = self._chain_item(item, inline_budget=inline_budget)
            if chain_item:
                media_items.append(chain_item)
                if chain_item["type"] == "image":
                    image_items.append(chain_item)
                elif chain_item["type"] == "video":
                    video_items.append(chain_item)
                else:
                    other_items.append(chain_item)
            else:
                missing_media += 1
        if missing_media:
            # Do not silently construct a forward card with fewer media nodes
            # than the source post.  A visible placeholder is preferable to a
            # later QQ “image expired” tile with no diagnostic context.
            message_text = (
                f"{text}\n\n⚠️ 有 {missing_media} 个媒体文件暂时无法读取，已跳过。"
            )
            self._log(
                f"⚠️ NapCat 社媒转发跳过 {missing_media} 个不可用媒体文件",
                is_error=True,
            )

        reply_prefix = self._reply_prefix(target)
        card_path = self._runtime_str(target, "card_path")
        card_item: dict | None = None
        if card_path and os.path.isfile(card_path):
            card_item = self._chain_item(
                MediaItem(type="image", url="", local_path=card_path),
                inline_budget=self._new_inline_budget(),
            )

        try:
            group_id = self._group_id(target)

            # ── 路径 1：启用社媒信息卡头（高颜值卡片 + 原图/原视频零妥协）────
            if card_item is not None:
                # 1) 发精致卡片头（带 reply 引用原消息；若只有 1 张原图则附带直出或紧跟原图）
                header_chain = [*reply_prefix, card_item]
                if missing_media:
                    header_chain.append(
                        {"type": "text", "data": {"text": f"⚠️ 有 {missing_media} 个媒体文件暂时无法读取，已跳过。"}}
                    )
                if not await self._send_message(target, header_chain):
                    return False

                # 2) 原图部分：1 张直接直出；>=2 张打包进纯原图合并转发包（点开连滑存原图）
                if len(image_items) == 1:
                    if not await self._send_message(target, [image_items[0]]):
                        return False
                elif len(image_items) > 1:
                    photo_nick = self._runtime_str(target, "photo_bundle_nickname")
                    bundled = await self.send_group_bundle(
                        target,
                        image_items,
                        group_id=group_id,
                        nickname_override=photo_nick,
                    )
                    if bundled is not None:
                        if not bundled:
                            return False
                    elif not await self._send_message(target, image_items):
                        return False

                # 3) 原视频部分：1-2 段直接直出（原生播放+长按存原视频）；>=3 段优先独立视频转发包
                if len(video_items) >= 3:
                    video_nick = self._runtime_str(target, "video_bundle_nickname")
                    v_bundled = await self.send_group_bundle(
                        target,
                        video_items,
                        group_id=group_id,
                        nickname_override=video_nick,
                    )
                    if v_bundled is not None:
                        if not v_bundled:
                            return False
                    else:
                        for v_item in video_items:
                            if not await self._send_message(target, [v_item]):
                                return False
                else:
                    for v_item in video_items:
                        if not await self._send_message(target, [v_item]):
                            return False

                for o_item in other_items:
                    if not await self._send_message(target, [o_item]):
                        return False
                return True

            # ── 路径 2：图文+视频混合（或 1-2 段视频）→ 视频直出不锁进合并转发 ─
            if video_items and (image_items or len(video_items) <= 2):
                if len(image_items) > 1:
                    bundled = await self.send_group_bundle(
                        target,
                        image_items,
                        group_id=group_id,
                        text=message_text,
                    )
                    if bundled is not None:
                        if not bundled:
                            return False
                    elif not await self._send_message(
                        target,
                        [*reply_prefix, {"type": "text", "data": {"text": message_text}}, *image_items],
                    ):
                        return False
                else:
                    first_chain = [*reply_prefix, {"type": "text", "data": {"text": message_text}}, *image_items]
                    if not await self._send_message(target, first_chain):
                        return False

                for v_item in video_items:
                    if not await self._send_message(target, [v_item]):
                        return False
                for o_item in other_items:
                    if not await self._send_message(target, [o_item]):
                        return False
                return True

            # ── 路径 3：纯多图/纯多视频(>=3)保持单次合并转发（100% 兼容既有契约）─
            if len(media_items) > 1:
                bundled = await self.send_group_bundle(
                    target,
                    media_items,
                    group_id=group_id,
                    text=message_text,
                )
                if bundled is not None:
                    return bundled
                self._log(
                    "ℹ️ NapCat 多媒体缺少有效转发身份，回退普通消息链",
                    is_debug=True,
                )
            chain = [*reply_prefix, {"type": "text", "data": {"text": message_text}}, *media_items]
            return await self._send_message(target, chain)
        except (OSError, ValueError) as exc:
            self._log(
                f"⚠️ NapCat 发送动态失败: {type(exc).__name__}",
                is_error=True,
            )
            return False


class QQOfficialAdapter:
    """QQ 官方 Bot 私聊/群聊适配器。"""

    def __init__(self, logger: Callable[..., None] | None = None):
        self._log = logger or (lambda *_args, **_kwargs: None)

    @staticmethod
    def _targets(target: DeliveryTarget) -> list[tuple[str, str]]:
        descriptor = _target_value(target)
        if isinstance(descriptor, OfficialTarget):
            if descriptor.scope and descriptor.target_id:
                return [(descriptor.scope, descriptor.target_id)]
            out = []
            if descriptor.send_private and getattr(descriptor.bot, "target_openid", None):
                out.append(("users", descriptor.bot.target_openid))
            if descriptor.send_group and getattr(descriptor.bot, "group_openid", None):
                out.append(("groups", descriptor.bot.group_openid))
            return out

        # 兜底：直接从 target 领域的 scope 与 target_id 读取
        if target.scope and target.target_id:
            return [(target.scope, target.target_id)]

        # 兜底：descriptor 是 Bot 实例
        bot = descriptor
        out = []
        if getattr(bot, "target_openid", None):
            out.append(("users", str(bot.target_openid)))
        if getattr(bot, "group_openid", None):
            out.append(("groups", str(bot.group_openid)))
        return out

    @staticmethod
    def _bot(target: DeliveryTarget) -> Any:
        descriptor = _target_value(target)
        if isinstance(descriptor, OfficialTarget):
            return descriptor.bot
        if descriptor is not None and descriptor is not target:
            return descriptor
        # 从 target.bot_name 查找已配置的 bot
        from src.platforms import qq_official
        bots = qq_official.get_configured_bots()
        if target.bot_name:
            for b in bots:
                if getattr(b, "name", "") == target.bot_name:
                    return b
        return bots[0] if bots else None

    async def _send_text_once(self, bot: Any, scope: str, target_id: str, text: str) -> bool:
        if scope == "groups":
            return bool(await bot.send_group_text(target_id, text))
        return bool(await bot.send_private_text(target_id, text))

    async def send_text(self, target: DeliveryTarget, text: str) -> bool:
        bot = self._bot(target)
        if not bot:
            return False
        targets = self._targets(target)
        if not targets:
            return False
        from src.social.formatter import make_qq_official_link_safe_text

        results = []
        has_url = "http://" in (text or "").lower() or "https://" in (text or "").lower()
        for scope, target_id in targets:
            sent = await self._send_text_once(bot, scope, target_id, text)
            if not sent and has_url:
                safe_text = make_qq_official_link_safe_text(text)
                if safe_text and safe_text != text:
                    self._log(
                        "⚠️ QQ 官方 Bot 文本发送失败（疑似外链拦截），自动去除直链协议后重试",
                        is_warning=True,
                    )
                    sent = await self._send_text_once(bot, scope, target_id, safe_text)
            results.append(sent)
        return all(results)

    async def send_media(self, target: DeliveryTarget, media: MediaItem) -> bool:
        path = media.local_path
        if not path or not os.path.exists(path):
            descriptor = _target_value(target)
            return bool(
                getattr(descriptor, "allow_missing_media", False)
            )
        try:
            with open(path, "rb") as media_file:
                content = media_file.read()
            if not content:
                return False
            bot = self._bot(target)
            if not bot:
                return False
            targets = self._targets(target)
            if not targets:
                return False
            results = []
            for scope, target_id in targets:
                results.append(
                    bool(
                        await bot.send_media_file(
                            scope,
                            target_id,
                            _media_type(media),
                            content,
                            filename=os.path.basename(path),
                        )
                    )
                )
            return all(results)
        except Exception as exc:
            self._log(
                f"⚠️ QQ 官方 Bot 发送媒体失败: {type(exc).__name__}",
                is_error=True,
            )
            return False

    async def send_post(
        self,
        target: DeliveryTarget,
        text: str,
        media: list[MediaItem],
    ) -> bool:
        descriptor = _target_value(target)
        card_path = str(getattr(descriptor, "card_path", "") or "").strip()
        if not card_path and isinstance(descriptor, Mapping):
            card_path = str(descriptor.get("card_path") or "").strip()

        header_sent = False
        if card_path and os.path.isfile(card_path):
            card_media = MediaItem(type="image", url="", local_path=card_path)
            header_sent = await self.send_media(target, card_media)
        if not header_sent:
            if not await self.send_text(target, text):
                return False
        for item in media:
            if not await self.send_media(target, item):
                return False
        return True


__all__ = [
    "ChannelAdapter",
    "DeliveryTarget",
    "NapCatAdapter",
    "OfficialTarget",
    "QQOfficialAdapter",
    "TelegramAdapter",
    "TelegramTarget",
]
