from __future__ import annotations

import asyncio

from src import blog_card_renderer, translator
from src.config.store import override_config


def test_translate_blog_with_title_batches_title_and_body(monkeypatch):
    calls: list[dict[str, str]] = []

    async def fake_gemini_json(items, member_name="", group_type="", **kwargs):
        calls.append(dict(items))
        out = {}
        for k, v in items.items():
            if k == "title":
                out[k] = "睡不着的时候"
            else:
                out[k] = f"译:{v}"
        return out, "gemini-test"

    monkeypatch.setattr(translator, "_do_translate_gemini_json", fake_gemini_json)
    translator._blog_structured_cache.clear()

    with override_config({"gemini_primary_api_key": "test-key"}):
        blocks, title_zh, model = asyncio.run(
            translator.translate_blog_with_title(
                "<p>みなさん、こんにちは</p>",
                title="眠れない時用",
                member_name="村山 美羽",
                group_type="sakurazaka",
            )
        )

    assert len(calls) == 1
    assert calls[0]["title"] == "眠れない時用"
    assert title_zh == "睡不着的时候"
    assert model == "gemini-test"
    assert blocks == [{"type": "text", "jp": "みなさん、こんにちは", "zh": "译:みなさん、こんにちは"}]


def test_blog_card_renderer_plan_a_bilingual_title_and_dedup():
    html_bilingual = blog_card_renderer._generate_html(
        {
            "group_key": "sakurazaka",
            "author": "村山 美羽",
            "title": "眠れない時用",
            "title_zh": "睡不着的时候",
            "date": "2026-12-04 21:00",
            "body_text": "みなさん、こんにちは",
        },
        [],
        style="editorial",
    )
    assert '<div class="blog-title-jp">眠れない時用</div>' in html_bilingual
    assert '<div class="blog-title">睡不着的时候</div>' in html_bilingual

    # Identical title_zh should NOT duplicate
    html_same = blog_card_renderer._generate_html(
        {
            "group_key": "sakurazaka",
            "author": "森田 ひかる",
            "title": "6周年",
            "title_zh": "6周年",
            "date": "2026-12-04 20:14",
            "body_text": "みなさん、こんにちは",
        },
        [],
        style="editorial",
    )
    assert '<div class="blog-title-jp">' not in html_same
    assert '<div class="blog-title">6周年</div>' in html_same
