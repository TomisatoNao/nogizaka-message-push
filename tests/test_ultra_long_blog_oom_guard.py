"""Regression tests for 2026-12-02 ultra-long blog OOM / multi-bot compression storm incident."""

from __future__ import annotations

import asyncio
import io
import json
import time
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
from PIL import Image

from src import blog_card_renderer, notifier
from src.platforms import qq_official_client, qq_official_media


def _make_sample_jpeg(width: int = 1200, height: int = 1200, *, target_min_bytes: int = 0) -> bytes:
    img = Image.new("RGB", (width, height), color=(180, 120, 200))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    img.close()
    raw = buf.getvalue()
    if target_min_bytes and len(raw) < target_min_bytes:
        # Append JPEG comment padding after EOI so PIL still decodes cleanly while exceeding threshold
        raw = raw + (b"\x00" * (target_min_bytes - len(raw)))
    return raw


# ── 1. 4 concurrent official bots failing chunked upload compress ONLY ONCE ──

def test_four_concurrent_bots_compress_same_large_card_only_once(monkeypatch):
    qq_official_media._COMPRESS_CACHE.clear()
    qq_official_media._COMPRESS_CACHE_BYTES = 0
    qq_official_media._ASYNC_COMPRESS_LOOPS.clear()

    # Create a payload larger than _DIRECT_FILE_DATA_MAX_BYTES
    limit = qq_official_client._DIRECT_FILE_DATA_MAX_BYTES
    raw_card = _make_sample_jpeg(800, 1200, target_min_bytes=limit + 128 * 1024)
    assert len(raw_card) > limit

    compress_calls = {"count": 0, "active": 0, "max_active": 0}
    real_compress = qq_official_media._compress_image_if_needed

    def _counting_compress(content: bytes, max_bytes: int = limit) -> bytes:
        compress_calls["count"] += 1
        compress_calls["active"] += 1
        compress_calls["max_active"] = max(compress_calls["max_active"], compress_calls["active"])
        time.sleep(0.08)  # Hold lock long enough for all 4 concurrent bots to contend
        try:
            return real_compress(content, max_bytes=max_bytes)
        finally:
            compress_calls["active"] -= 1

    monkeypatch.setattr(qq_official_media, "_compress_image_if_needed", _counting_compress)

    bots = [
        qq_official_client.QQOfficialClient(app_id=f"app{i}", client_secret=f"sec{i}", name=f"official_bot{n}")
        for i, n in enumerate((9, 6, 2, 3))
    ]
    uploaded_payload_sizes: list[int] = []

    for bot in bots:
        bot._access_token = "tok"
        bot.ensure_access_token = AsyncMock(return_value=True)
        bot._upload_media_chunked = AsyncMock(return_value=None)  # Simulate chunked merge failure

        async def _fake_post_json(url, payload, max_retries=1, timeout=None):
            b64_data = payload.get("file_data", "")
            uploaded_payload_sizes.append(len(b64_data))
            return httpx.Response(200, json={"file_info": f"fi_{len(uploaded_payload_sizes)}"})

        bot._post_json = _fake_post_json

    async def _run():
        results = await asyncio.gather(
            *[
                bot._upload_media(
                    "image",
                    raw_card,
                    scope="groups",
                    target_openid=f"grp_{idx}",
                    filename="card.jpg",
                )
                for idx, bot in enumerate(bots)
            ]
        )
        return results

    file_infos = asyncio.run(_run())
    assert all(fi is not None for fi in file_infos)
    assert len(uploaded_payload_sizes) == 4
    # All 4 bots must receive identical compressed output while underlying compression ran ONCE
    assert len(set(uploaded_payload_sizes)) == 1
    assert compress_calls["count"] == 1
    assert compress_calls["max_active"] == 1


# ── 2. 25-image + 59-paragraph ultra-long blog auto-paginates cleanly ───────

def test_ultra_long_25_image_blog_auto_paginates_into_multiple_safe_cards():
    blocks = []
    img_b64_list = []
    for i in range(59):
        blocks.append({"type": "text", "jp": f"谷口愛季 段落 {i + 1} の本文テキストです。", "zh": f"谷口爱季 第 {i + 1} 段中文翻译。"})
        if i < 25:
            blocks.append({"type": "img"})
            img_b64_list.append(f"data:image/jpeg;base64,FAKEIMG{i}")

    post = {
        "group_key": "sakurazaka",
        "author": "谷口 愛季",
        "title": "6歳",
        "date": "2026-12-02 18:00",
        "content_json": json.dumps({"blocks": blocks}, ensure_ascii=False),
    }

    pages = blog_card_renderer._generate_html_pages(post, img_b64_list, paginate=True)
    assert len(pages) >= 4  # 25 images with max 8 per card -> at least 4 cards
    assert f"第 1/{len(pages)} 页" in pages[0]
    for idx, page_html in enumerate(pages, 1):
        img_count = page_html.count('class="blog-img"')
        assert img_count <= blog_card_renderer.MAX_IMAGES_PER_CARD
        assert f"第 {idx}/{len(pages)} 页" in page_html
    # All 25 images must be preserved across pages without loss
    assert sum(p.count('class="blog-img"') for p in pages) == 25


# ── 3. Runtime tall-DOM slicing + context close + Chromium recycle ──────────

def test_render_blog_cards_slices_tall_dom_and_recycles_chromium(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(blog_card_renderer, "is_playwright_available", lambda: True)

    events = {"clips": [], "page_closed": 0, "ctx_closed": 0, "released_broken": []}

    class _FakeElement:
        async def bounding_box(self):
            return {"x": 0.0, "y": 0.0, "width": 900.0, "height": 28000.0}

        async def screenshot(self, path: str, type: str = "png"):
            Image.new("RGB", (900, 1000), color=(20, 20, 40)).save(path, "PNG")

    class _FakePage:
        async def route(self, _pattern: str, _handler):
            return None

        async def goto(self, _url: str, **_kw):
            return None

        async def wait_for_load_state(self, _state: str, **_kw):
            return None

        async def query_selector(self, _sel: str):
            return _FakeElement()

        async def screenshot(self, path: str, type: str = "png", clip: dict | None = None, **_kw):
            events["clips"].append(clip)
            h = int((clip or {}).get("height", 1000))
            Image.new("RGB", (900, min(h, 400)), color=(20, 20, 40)).save(path, "PNG")

        async def close(self):
            events["page_closed"] += 1

    class _FakeContext:
        async def new_page(self):
            return _FakePage()

        async def close(self):
            events["ctx_closed"] += 1

    class _FakeBrowser:
        def is_connected(self) -> bool:
            return True

        async def new_context(self, **_kw):
            return _FakeContext()

    async def _fake_acquire(_pw_fn):
        return _FakeBrowser()

    async def _fake_release(*, broken: bool = False):
        events["released_broken"].append(broken)

    monkeypatch.setattr(blog_card_renderer._chromium_pool, "acquire", _fake_acquire)
    monkeypatch.setattr(blog_card_renderer._chromium_pool, "release", _fake_release)

    post = {
        "group_key": "sakurazaka",
        "author": "谷口 愛季",
        "title": "6歳",
        "date": "2026-12-02 18:00",
        "body": "超长单页测试正文",
    }

    cards = asyncio.run(blog_card_renderer.render_blog_cards(post))
    # 28000px / 12000px slice -> 3 cards
    assert len(cards) == 3
    assert all(p.exists() and p.suffix == ".jpg" for p in cards)
    assert len(events["clips"]) == 3
    assert all(c["height"] <= blog_card_renderer.MAX_SLICE_HEIGHT_PX for c in events["clips"])
    assert events["page_closed"] == 1
    assert events["ctx_closed"] == 1
    assert events["released_broken"] == [True]


# ── 4. Ultra-tall image compression caps height/pixels safely ───────────────

def test_large_tall_image_compression_enforces_height_cap(monkeypatch):
    qq_official_media._COMPRESS_CACHE.clear()
    qq_official_media._COMPRESS_CACHE_BYTES = 0
    monkeypatch.setattr(qq_official_media, "_MAX_COMPRESS_HEIGHT", 2000)

    tall_raw = _make_sample_jpeg(400, 4000, target_min_bytes=120 * 1024)
    compressed = qq_official_media._compress_image_if_needed(tall_raw, max_bytes=60 * 1024)

    assert len(compressed) <= 60 * 1024
    with Image.open(io.BytesIO(compressed)) as out_img:
        assert out_img.height <= 2000


# ── 5. Card send failure across 4 bots cleanly falls back to text translation ─

def test_blog_card_send_failure_falls_back_to_text_translation_for_all_4_bots(tmp_path: Path, monkeypatch):
    from config import config as cfg
    from src import blog_fetcher

    db_path = tmp_path / "blogs.db"
    blog_fetcher.close_blog_db()
    monkeypatch.setattr(blog_fetcher, "BLOG_DB_PATH", db_path)
    monkeypatch.setattr(blog_fetcher, "_blog_images_healed", True)
    blog_fetcher._blog_db_schema_ready.clear()
    blog_fetcher.init_blog_db()

    card1 = tmp_path / "card_p1.jpg"
    card2 = tmp_path / "card_p2.jpg"
    card1.write_bytes(_make_sample_jpeg(200, 200))
    card2.write_bytes(_make_sample_jpeg(200, 200))

    monkeypatch.setattr(cfg, "ENABLE_QQ_OFFICIAL_BOT", True)
    monkeypatch.setattr(cfg, "ENABLE_NAPCAT_QQ", False)
    monkeypatch.setattr(cfg, "ENABLE_TG_BOT", False)
    monkeypatch.setattr(blog_card_renderer, "render_blog_cards", AsyncMock(return_value=[card1, card2]))
    monkeypatch.setattr("src.notifier.asyncio.sleep", AsyncMock())

    fallback_calls: list[str] = []

    class _FakeOfficialBot:
        def __init__(self, name: str):
            self.name = name
            self.remark = name
            self.target_openid = ""
            self.group_openid = f"grp_{name}"
            self.push_blog = True
            self.blog_filter = []
            self.blog_card_mode = "card_only"

        async def send_group_text(self, _target: str, _text: str) -> bool:
            return True

        async def send_media_file(self, _scope: str, _target: str, _mtype: str, _data: bytes) -> bool:
            return False  # Simulate card upload failure

        async def send_translation_qq(self, _scope: str, _target: str, pairs) -> bool:
            assert len(pairs) >= 1
            fallback_calls.append(self.name)
            return True

    fake_bots = [_FakeOfficialBot(f"official_bot{n}") for n in (9, 6, 2, 3)]
    monkeypatch.setattr("src.platforms.qq_official.get_configured_bots", lambda: fake_bots)

    post = {
        "group_key": "sakurazaka",
        "group_name": "樱坂46",
        "author": "谷口 愛季",
        "title": "6歳",
        "date": "2026-12-02 18:00",
        "url": "https://sakurazaka46.com/s/s46/diary/detail/66666",
        "body": "6歳になりました！",
        "translation": "<i>6歳になりました！</i><br><span>6岁啦！</span>",
    }

    ok = asyncio.run(notifier.send_blog_post(post))
    assert ok is True
    assert sorted(fallback_calls) == ["official_bot2", "official_bot3", "official_bot6", "official_bot9"]
    blog_fetcher.close_blog_db()
