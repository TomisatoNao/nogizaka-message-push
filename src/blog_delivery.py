"""src/blog_delivery.py — 博客三通道（QQ 官方 / NapCat / Telegram）统一分段投递与回执编排器。

将原本在 ``src/notifier.py`` 中按渠道复制三份的 ``header -> card_or_body -> images``
断点回执、多张分页卡片顺序发送与失败自动降级文本翻译逻辑收敛至单一状态机，
各平台只需提供薄回调适配层即可复用。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BlogDeliveryContext:
    """单条博客路由的不可变投递上下文。"""

    blog_url: str
    route_id: str
    mode: str
    header_text: str
    pairs: Sequence[tuple[str, str]]
    media_urls: Sequence[str]
    cards: Sequence[Any]
    durable_enabled: bool = False
    inline_header_on_images: bool = False
    images_before_text: bool = False


async def _send_cards_or_fallback(
    ctx: BlogDeliveryContext,
    *,
    send_card: Callable[[Any], Awaitable[bool]],
    send_text: Callable[[Sequence[tuple[str, str]]], Awaitable[bool]],
    sleep_fn: Callable[[float], Awaitable[Any]],
) -> bool:
    """发送卡片（含分页多图），失败时自动降级发送双语正文；纯图卡片失败返回 False 供重试。"""
    if ctx.mode in ("card_only", "card_and_images"):
        sent_card = False
        has_card = bool(ctx.cards)
        if has_card:
            sent_card = True
            total_cards = len(ctx.cards)
            for idx, card in enumerate(ctx.cards):
                if not await send_card(card):
                    sent_card = False
                    break
                if idx < total_cards - 1 or ctx.mode == "card_and_images":
                    await sleep_fn(0.3)
        if not sent_card:
            if ctx.pairs:
                if not await send_text(ctx.pairs):
                    return False
            elif has_card:
                return False
        return True

    # text_and_images 等纯文本模式
    if ctx.pairs:
        return bool(await send_text(ctx.pairs))
    return True


async def deliver_blog_to_channel(
    ctx: BlogDeliveryContext,
    *,
    send_header: Callable[[str], Awaitable[bool]],
    send_card: Callable[[Any], Awaitable[bool]],
    send_text: Callable[[Sequence[tuple[str, str]]], Awaitable[bool]],
    send_images: Callable[[Sequence[str], str], Awaitable[bool]],
    get_receipts: Callable[[str, str], set[str]],
    record_receipt: Callable[[str, str, str], Any],
    sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> bool:
    """按统一状态机向单个渠道路由投递博客，支持断点回执与失败降级。"""
    receipts = get_receipts(ctx.blog_url, ctx.route_id) if ctx.durable_enabled else set()
    body_delivered = bool(
        "card_or_body" in receipts or "card" in receipts or "body" in receipts
    )

    inline_header = bool(
        ctx.inline_header_on_images
        and ctx.mode == "text_and_images"
        and ctx.media_urls
    )

    # 1. 发送独立提醒头（TG 内联首组相册头模式除外）
    if not inline_header and "header" not in receipts:
        if not await send_header(ctx.header_text):
            return False
        if ctx.durable_enabled:
            record_receipt(ctx.blog_url, ctx.route_id, "header")
        await sleep_fn(0.3)

    # 2. Telegram text_and_images 特有顺序：先原图相册（可附带内联头），再双语正文
    if ctx.mode == "text_and_images" and ctx.images_before_text:
        if ctx.media_urls and "images" not in receipts:
            caption = ctx.header_text if (inline_header and "header" not in receipts) else ""
            if not await send_images(ctx.media_urls, caption):
                return False
            if ctx.durable_enabled:
                record_receipt(ctx.blog_url, ctx.route_id, "images")
                if inline_header:
                    record_receipt(ctx.blog_url, ctx.route_id, "header")
            await sleep_fn(0.3)

        if ctx.pairs and not body_delivered:
            if not await send_text(ctx.pairs):
                return False
            if ctx.durable_enabled:
                record_receipt(ctx.blog_url, ctx.route_id, "card_or_body")
        return True

    # 3. 通用顺序：先卡片/正文（含失败自动降级），再原始写真
    if not body_delivered:
        if not await _send_cards_or_fallback(
            ctx,
            send_card=send_card,
            send_text=send_text,
            sleep_fn=sleep_fn,
        ):
            return False
        if ctx.durable_enabled:
            record_receipt(ctx.blog_url, ctx.route_id, "card_or_body")

    if ctx.mode in ("card_and_images", "text_and_images") and ctx.media_urls:
        if "images" not in receipts:
            if not await send_images(ctx.media_urls, ""):
                return False
            if ctx.durable_enabled:
                record_receipt(ctx.blog_url, ctx.route_id, "images")

    return True
