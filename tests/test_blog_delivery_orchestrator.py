"""Unit tests for unified blog delivery orchestrator (Phase 1 refactor)."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

from src.blog_delivery import BlogDeliveryContext, deliver_blog_to_channel


def test_deliver_blog_multi_card_and_breakpoint_resume():
    sent_events: list[str] = []
    receipts_store: set[str] = set()

    ctx = BlogDeliveryContext(
        blog_url="https://example.test/blog/1",
        route_id="qq_official:bot1:grp1",
        mode="card_and_images",
        header_text="HEADER",
        pairs=[("jp", "zh")],
        media_urls=["https://img/1.jpg", "https://img/2.jpg"],
        cards=[b"card1", b"card2"],
        durable_enabled=True,
    )

    fail_images = {"fail": True}

    async def _send_header(txt: str) -> bool:
        sent_events.append(f"header:{txt}")
        return True

    async def _send_card(card: bytes) -> bool:
        sent_events.append(f"card:{card.decode()}")
        return True

    async def _send_text(pairs) -> bool:
        sent_events.append(f"text:{len(pairs)}")
        return True

    async def _send_images(urls, cap: str) -> bool:
        sent_events.append(f"images:{len(urls)}:{cap}")
        return not fail_images["fail"]

    # Round 1: header + 2 cards succeed, images fail
    ok1 = asyncio.run(
        deliver_blog_to_channel(
            ctx,
            send_header=_send_header,
            send_card=_send_card,
            send_text=_send_text,
            send_images=_send_images,
            get_receipts=lambda _u, _r: set(receipts_store),
            record_receipt=lambda _u, _r, seg: receipts_store.add(seg),
            sleep_fn=AsyncMock(),
        )
    )
    assert ok1 is False
    assert sent_events == ["header:HEADER", "card:card1", "card:card2", "images:2:"]
    assert receipts_store == {"header", "card_or_body"}

    # Round 2: images succeed; header & cards must be skipped
    sent_events.clear()
    fail_images["fail"] = False
    ok2 = asyncio.run(
        deliver_blog_to_channel(
            ctx,
            send_header=_send_header,
            send_card=_send_card,
            send_text=_send_text,
            send_images=_send_images,
            get_receipts=lambda _u, _r: set(receipts_store),
            record_receipt=lambda _u, _r, seg: receipts_store.add(seg),
            sleep_fn=AsyncMock(),
        )
    )
    assert ok2 is True
    assert sent_events == ["images:2:"]
    assert receipts_store == {"header", "card_or_body", "images"}


def test_deliver_blog_card_failure_falls_back_to_text_or_fails_photo_only():
    receipts: set[str] = set()
    events: list[str] = []

    # Case A: with text pairs -> falls back to text and records card_or_body
    ctx_with_text = BlogDeliveryContext(
        blog_url="https://example.test/blog/2",
        route_id="napcat:1001",
        mode="card_only",
        header_text="H",
        pairs=[("jp1", "zh1")],
        media_urls=[],
        cards=[b"c1"],
        durable_enabled=True,
    )
    ok_a = asyncio.run(
        deliver_blog_to_channel(
            ctx_with_text,
            send_header=AsyncMock(return_value=True),
            send_card=AsyncMock(return_value=False),
            send_text=lambda p: events.append(f"fallback:{len(p)}") or asyncio.sleep(0, result=True),
            send_images=AsyncMock(return_value=True),
            get_receipts=lambda _u, _r: set(receipts),
            record_receipt=lambda _u, _r, seg: receipts.add(seg),
            sleep_fn=AsyncMock(),
        )
    )
    assert ok_a is True
    assert events == ["fallback:1"]
    assert "card_or_body" in receipts

    # Case B: photo-only (no pairs) -> card failure returns False and skips card_or_body receipt
    receipts_b: set[str] = set()
    ctx_photo_only = BlogDeliveryContext(
        blog_url="https://example.test/blog/3",
        route_id="napcat:1001",
        mode="card_only",
        header_text="H",
        pairs=[],
        media_urls=["https://img/1.jpg"],
        cards=[b"c1"],
        durable_enabled=True,
    )
    ok_b = asyncio.run(
        deliver_blog_to_channel(
            ctx_photo_only,
            send_header=AsyncMock(return_value=True),
            send_card=AsyncMock(return_value=False),
            send_text=AsyncMock(return_value=True),
            send_images=AsyncMock(return_value=True),
            get_receipts=lambda _u, _r: set(receipts_b),
            record_receipt=lambda _u, _r, seg: receipts_b.add(seg),
            sleep_fn=AsyncMock(),
        )
    )
    assert ok_b is False
    assert receipts_b == {"header"}


def test_deliver_blog_tg_text_and_images_inline_header_order():
    events: list[str] = []
    receipts: set[str] = set()

    ctx = BlogDeliveryContext(
        blog_url="https://example.test/blog/4",
        route_id="telegram:bot2:-1001",
        mode="text_and_images",
        header_text="SHORT_HEADER",
        pairs=[("jp", "zh")],
        media_urls=["https://img/1.jpg"],
        cards=[],
        durable_enabled=True,
        inline_header_on_images=True,
        images_before_text=True,
    )

    async def _send_header(txt: str) -> bool:
        events.append(f"header:{txt}")
        return True

    async def _send_images(urls, cap: str) -> bool:
        events.append(f"images:{len(urls)}:{cap}")
        return True

    async def _send_text(pairs) -> bool:
        events.append(f"text:{len(pairs)}")
        return True

    ok = asyncio.run(
        deliver_blog_to_channel(
            ctx,
            send_header=_send_header,
            send_card=AsyncMock(return_value=True),
            send_text=_send_text,
            send_images=_send_images,
            get_receipts=lambda _u, _r: set(receipts),
            record_receipt=lambda _u, _r, seg: receipts.add(seg),
            sleep_fn=AsyncMock(),
        )
    )
    assert ok is True
    assert events == ["images:1:SHORT_HEADER", "text:1"]
    assert receipts == {"images", "header", "card_or_body"}
