"""Tests for translation layout skeleton, strict segment validator, and tiered thinking escalation."""

from __future__ import annotations

import json

import httpx
import pytest

from src.translation import prompts
from src.translation.layout import (
    BlogTranslationLayout,
    IndexedSegmentTranslations,
    TranslationLayout,
    TranslationValidationError,
)
from src.translation.protocols import ProviderHTTPError
from src.translation.tiered import (
    execute_tiered,
    is_auth_or_billing_error,
    is_thinking_param_400,
)


# ---------------------------------------------------------------------------
# IndexedSegmentTranslations schema, encode, and strict parse
# ---------------------------------------------------------------------------


def test_indexed_segment_schemas_and_encode():
    assert IndexedSegmentTranslations.OPENAI_SCHEMA == {
        "type": "object",
        "additionalProperties": False,
        "required": ["segments"],
        "properties": {
            "segments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["index", "text"],
                    "properties": {
                        "index": {"type": "integer"},
                        "text": {"type": "string"},
                    },
                },
            },
        },
    }

    gemini = IndexedSegmentTranslations.GEMINI_SCHEMA
    assert gemini["type"] == "OBJECT"
    assert gemini["required"] == ["segments"]
    assert "additionalProperties" not in gemini
    seg_schema = gemini["properties"]["segments"]
    assert seg_schema["type"] == "ARRAY"
    item_schema = seg_schema["items"]
    assert item_schema["type"] == "OBJECT"
    assert item_schema["required"] == ["index", "text"]
    assert "additionalProperties" not in item_schema
    assert item_schema["properties"]["index"]["type"] == "INTEGER"
    assert item_schema["properties"]["text"]["type"] == "STRING"

    assert IndexedSegmentTranslations.encode(["おはよう", "またね"]) == [
        {"index": 0, "text": "おはよう"},
        {"index": 1, "text": "またね"},
    ]


def test_indexed_segment_parse_valid_fenced_reordered_and_positional():
    # Out-of-order indices are reordered by index
    raw_reordered = json.dumps(
        {
            "segments": [
                {"index": 1, "text": "回头见"},
                {"index": 0, "text": "早上好"},
            ]
        },
        ensure_ascii=False,
    )
    assert IndexedSegmentTranslations.parse(raw_reordered, 2) == ["早上好", "回头见"]

    # Fenced ```json block
    raw_fenced = (
        "```json\n"
        '{"segments": [{"index": 0, "text": "第一行"}, {"index": 1, "text": "第二行"}]}\n'
        "```"
    )
    assert IndexedSegmentTranslations.parse(raw_fenced, 2) == ["第一行", "第二行"]

    # Plain fenced ``` block with positional array fallback
    raw_positional_list = '```\n["第一行", "第二行"]\n```'
    assert IndexedSegmentTranslations.parse(raw_positional_list, 2) == ["第一行", "第二行"]

    # Positional array inside {"segments": [...]}
    raw_positional_obj = json.dumps({"segments": ["甲", "乙"]}, ensure_ascii=False)
    assert IndexedSegmentTranslations.parse(raw_positional_obj, 2) == ["甲", "乙"]

    # Bare list of indexed dicts
    raw_bare_indexed = json.dumps(
        [{"index": 1, "text": "B"}, {"index": 0, "text": "A"}],
        ensure_ascii=False,
    )
    assert IndexedSegmentTranslations.parse(raw_bare_indexed, 2) == ["A", "B"]


@pytest.mark.parametrize(
    "raw_output,expected_count",
    [
        # Missing index (count too short)
        ('{"segments": [{"index": 0, "text": "a"}]}', 2),
        # Object missing 'index' key
        ('{"segments": [{"text": "a"}]}', 1),
        # Duplicate index
        ('{"segments": [{"index": 0, "text": "a"}, {"index": 0, "text": "b"}]}', 2),
        # Out-of-range positive index
        ('{"segments": [{"index": 0, "text": "a"}, {"index": 2, "text": "b"}]}', 2),
        # Out-of-range negative index
        ('{"segments": [{"index": -1, "text": "a"}]}', 1),
        # Boolean index must not be accepted as int
        ('{"segments": [{"index": true, "text": "a"}]}', 1),
        # Non-string text (int, null, list)
        ('{"segments": [{"index": 0, "text": 123}]}', 1),
        ('{"segments": [{"index": 0, "text": null}]}', 1),
        ('{"segments": [{"index": 0, "text": ["a"]}]}', 1),
        # Missing 'text' key
        ('{"segments": [{"index": 0}]}', 1),
        # Mixed positional list with non-string
        ('["ok", 42]', 2),
        # Injected \n or \r in indexed segment
        ('{"segments": [{"index": 0, "text": "line1\\nline2"}]}', 1),
        ('{"segments": [{"index": 0, "text": "line1\\rline2"}]}', 1),
        # Injected \n or \r in positional fallback
        ('["ok", "bad\\nline"]', 2),
        ('["ok", "bad\\rline"]', 2),
        # Positional array wrong length
        ('["only_one"]', 2),
        ('["one", "two", "three"]', 2),
        # Invalid JSON / empty / wrong root type
        ("plain text response", 2),
        ("", 1),
        ("   ", 1),
        ('"just a json string"', 1),
        ('{"other": []}', 1),
    ],
)
def test_indexed_segment_parse_rejects_invalid_outputs(raw_output, expected_count):
    with pytest.raises(TranslationValidationError):
        IndexedSegmentTranslations.parse(raw_output, expected_count)


# ---------------------------------------------------------------------------
# TranslationLayout
# ---------------------------------------------------------------------------


def test_translation_layout_preserves_crlf_blank_lines_spaces_tabs_and_placeholder():
    source = "  %%% おはよう！  \r\n\r\n   \r\n\t元気にしてる？\t\r\n  またね  \r\n"
    layout = TranslationLayout.from_text(source)

    assert layout.segments == ["%%% おはよう！", "元気にしてる？", "またね"]

    payload = json.loads(layout.request_payload)
    assert payload["full_text"] == source
    assert payload["segments"] == [
        {"index": 0, "text": "%%% おはよう！"},
        {"index": 1, "text": "元気にしてる？"},
        {"index": 2, "text": "またね"},
    ]

    model_output = json.dumps(
        {
            "segments": [
                {"index": 0, "text": "%%% 早上好！"},
                {"index": 1, "text": "过得还好吗？"},
                {"index": 2, "text": "回头见"},
            ]
        },
        ensure_ascii=False,
    )
    restored = layout.restore(model_output)
    assert restored == "  %%% 早上好！  \r\n\r\n   \r\n\t过得还好吗？\t\r\n  回头见  \r\n"


def test_translation_layout_single_segment_plain_text_vs_multi_segment_strict():
    # Single segment with surrounding whitespace and newlines
    single_src = "\r\n  \t%%% おはよう！  \r\n\r\n"
    single_layout = TranslationLayout.from_text(single_src)
    assert single_layout.segments == ["%%% おはよう！"]

    # allow_single_plain_text=True accepts plain text while restoring exact skeleton
    assert single_layout.restore("%%% 早上好！", allow_single_plain_text=True) == (
        "\r\n  \t%%% 早上好！  \r\n\r\n"
    )
    # Still accepts valid structured JSON when returned
    assert single_layout.restore(
        '{"segments": [{"index": 0, "text": "%%% 早上好！"}]}',
        allow_single_plain_text=True,
    ) == "\r\n  \t%%% 早上好！  \r\n\r\n"
    # Malformed or truncated structured JSON must NOT leak through as plain text
    with pytest.raises(TranslationValidationError):
        single_layout.restore(
            '{"segments": [{"index": 9, "text": "bad"}]}',
            allow_single_plain_text=True,
        )
    with pytest.raises(TranslationValidationError):
        single_layout.restore(
            '{"segments": [{"index": 0, "text": "截断',
            allow_single_plain_text=True,
        )
    # Truncated fenced JSON (no closing ```) must NOT leak through as plain text
    with pytest.raises(TranslationValidationError):
        single_layout.restore(
            '```json\n{"segments":[{"index":0,"text":"截断',
            allow_single_plain_text=True,
        )
    with pytest.raises(TranslationValidationError):
        single_layout.restore(
            '```\n{"segments":[{"index":0,"text":"截断',
            allow_single_plain_text=True,
        )
    # Truncated un-fenced JSON object prefix (even before "segments" completes) must raise
    with pytest.raises(TranslationValidationError):
        single_layout.restore(
            '{"seg',
            allow_single_plain_text=True,
        )
    with pytest.raises(TranslationValidationError):
        single_layout.restore(
            '[{"index": 0, "text": "截断',
            allow_single_plain_text=True,
        )
    # Valid fenced JSON missing only the closing ``` still parses cleanly
    assert single_layout.restore(
        '```json\n{"segments":[{"index":0,"text":"%%% 早上好！"}]}',
        allow_single_plain_text=True,
    ) == "\r\n  \t%%% 早上好！  \r\n\r\n"
    # Bracketed plain text that is not JSON still works cleanly
    assert single_layout.restore("[通知] %%% 早上好！", allow_single_plain_text=True) == (
        "\r\n  \t[通知] %%% 早上好！  \r\n\r\n"
    )
    # Empty plain text rejected
    with pytest.raises(TranslationValidationError):
        single_layout.restore("   ", allow_single_plain_text=True)

    # allow_single_plain_text=False enforces JSON strictly
    with pytest.raises(TranslationValidationError):
        single_layout.restore("%%% 早上好！", allow_single_plain_text=False)

    # Multi-segment strictly raises TranslationValidationError on plain text even with default flag
    multi_layout = TranslationLayout.from_text("おはよう\nまたね")
    assert multi_layout.segments == ["おはよう", "またね"]
    with pytest.raises(TranslationValidationError):
        multi_layout.restore("早上好\n回头见", allow_single_plain_text=True)


def test_translation_layout_whitespace_only_source():
    ws_source = "  \r\n\t \n"
    layout = TranslationLayout.from_text(ws_source)
    assert layout.segments == []
    assert layout.restore("") == ws_source


# ---------------------------------------------------------------------------
# BlogTranslationLayout
# ---------------------------------------------------------------------------


def test_blog_translation_layout_preserves_title_multiline_items_and_keys():
    items = {
        "title": "  春の思い出  ",
        "0": "こんにちは！\n今日はいい天気ですね。",
        "1": "  \tまたね\r\n\r\nバイバイ  ",
        "2": "   ",
    }
    blog_layout = BlogTranslationLayout.from_items(items)
    assert blog_layout.segments == [
        "春の思い出",
        "こんにちは！",
        "今日はいい天気ですね。",
        "またね",
        "バイバイ",
    ]

    payload = json.loads(blog_layout.request_payload)
    assert payload["segments"] == IndexedSegmentTranslations.encode(blog_layout.segments)
    assert payload["items"] == items

    raw_output = json.dumps(
        {
            "segments": [
                {"index": 0, "text": "春天的回忆"},
                {"index": 1, "text": "你好！"},
                {"index": 2, "text": "今天天气真好呢。"},
                {"index": 3, "text": "回头见"},
                {"index": 4, "text": "拜拜"},
            ]
        },
        ensure_ascii=False,
    )
    restored = blog_layout.restore_items(raw_output)
    assert list(restored.keys()) == ["title", "0", "1", "2"]
    assert restored == {
        "title": "  春天的回忆  ",
        "0": "你好！\n今天天气真好呢。",
        "1": "  \t回头见\r\n\r\n拜拜  ",
        "2": "   ",
    }


def test_blog_translation_layout_strictly_rejects_plain_text_even_single_segment():
    blog_layout = BlogTranslationLayout.from_items({"title": "おはよう"})
    assert blog_layout.segments == ["おはよう"]
    with pytest.raises(TranslationValidationError):
        blog_layout.restore_items("早上好")


# ---------------------------------------------------------------------------
# Prompts templates & backwards compatibility
# ---------------------------------------------------------------------------


def test_segment_prompts_preserve_placeholder_and_existing_exports():
    # Existing exports untouched
    assert "{text}" in prompts._PROMPT_TEMPLATE
    assert "{json_payload}" in prompts._BLOG_JSON_PROMPT_TEMPLATE
    assert "transcript" in prompts._VOICE_PROMPT_TEMPLATE
    assert "nogizaka46" in prompts._GROUP_DISPLAY

    msg_prompt = prompts._SEGMENT_MESSAGE_PROMPT_TEMPLATE.format(
        group_name="乃木坂46",
        member_name="遠藤さくら",
        json_payload='{"full_text": "%%% おはよう", "segments": [{"index": 0, "text": "%%% おはよう"}]}',
    )
    assert "%%%" in msg_prompt
    assert "segments" in msg_prompt
    assert "index" in msg_prompt
    assert "遠藤さくら" in msg_prompt

    blog_prompt = prompts._SEGMENT_BLOG_PROMPT_TEMPLATE.format(
        group_name="乃木坂46",
        member_name="遠藤さくら",
        json_payload='{"items": {"title": "春"}, "segments": [{"index": 0, "text": "春"}]}',
    )
    assert "%%%" in blog_prompt
    assert "segments" in blog_prompt
    assert "index" in blog_prompt
    assert "遠藤さくら" in blog_prompt


# ---------------------------------------------------------------------------
# Tiered thinking escalation & HTTP error classifiers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "status_code,body,expected",
    [
        (400, "thinkingBudget cannot be 0 for this model", True),
        (400, "Thinking is mandatory and cannot be disabled", True),
        (400, "Unsupported parameter: 'reasoning_effort'", True),
        (400, "Invalid value for reasoning.effort: 'none'", True),
        (400, 'Unknown name "thinkingConfig" in generationConfig', True),
        (400, "thinkingLevel is not supported", True),
        (400, "thinking.budget_tokens must be >= 1024", True),
        (400, "API_KEY_INVALID", False),
        (400, "BILLING is disabled for this account", False),
        (400, "Invalid model specified", False),
        (401, "thinkingBudget", False),
        (403, "thinkingBudget", False),
        (429, "thinkingBudget", False),
        (500, "thinkingBudget", False),
    ],
)
def test_is_thinking_param_400_classifier(status_code, body, expected):
    assert is_thinking_param_400(status_code, body) is expected


@pytest.mark.parametrize(
    "status_code,body,expected",
    [
        (401, "Unauthorized", True),
        (402, "Payment required", True),
        (403, "Forbidden", True),
        (400, "API_KEY_INVALID: API key not valid", True),
        (400, "BILLING_DISABLED: billing must be enabled", True),
        (400, "insufficient_quota for organization", True),
        (400, "thinkingBudget cannot be 0", False),
        (200, "API_KEY_INVALID", False),
    ],
)
def test_is_auth_or_billing_error_classifier(status_code, body, expected):
    assert is_auth_or_billing_error(status_code, body) is expected


@pytest.mark.asyncio
async def test_execute_tiered_escalates_on_validation_error():
    called: list[str] = []
    escalations: list[tuple[str, str, str]] = []

    async def call_fn(level: str) -> str:
        called.append(level)
        if level == "none":
            return '{"segments": []}'
        if level == "low":
            return '{"segments": [{"index": 99, "text": "bad"}]}'
        return '{"segments": [{"index": 0, "text": "成功"}]}'

    def parse_fn(raw: str) -> list[str]:
        return IndexedSegmentTranslations.parse(raw, 1)

    result = await execute_tiered(
        ["none", "low", "high"],
        call_fn,
        parse_fn,
        on_escalate=lambda src, dst, exc: escalations.append((src, dst, type(exc).__name__)),
    )
    assert result == ["成功"]
    assert called == ["none", "low", "high"]
    assert escalations == [
        ("none", "low", "TranslationValidationError"),
        ("low", "high", "TranslationValidationError"),
    ]


@pytest.mark.asyncio
async def test_execute_tiered_escalates_on_json_decode_error():
    called: list[str] = []

    async def call_fn(level: str) -> str:
        called.append(level)
        if level != "high":
            return "not-json"
        return '{"ok": true}'

    result = await execute_tiered(["none", "low", "high"], call_fn, json.loads)
    assert result == {"ok": True}
    assert called == ["none", "low", "high"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        "thinkingBudget must be > 0",
        "Thinking cannot be disabled for this model",
        "Unsupported parameter: reasoning",
        "Invalid value for effort",
    ],
)
async def test_execute_tiered_escalates_on_thinking_param_400(body):
    called: list[str] = []
    escalations: list[tuple[str, str]] = []

    async def call_fn(level: str) -> str:
        called.append(level)
        if level == "none":
            raise ProviderHTTPError(400, body, provider_id="p1", model="m1")
        return '{"segments": [{"index": 0, "text": "通过"}]}'

    result = await execute_tiered(
        ["none", "low", "high"],
        call_fn,
        lambda raw: IndexedSegmentTranslations.parse(raw, 1),
        on_escalate=lambda src, dst, _exc: escalations.append((src, dst)),
    )
    assert result == ["通过"]
    assert called == ["none", "low"]
    assert escalations == [("none", "low")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc",
    [
        ProviderHTTPError(401, "Unauthorized", provider_id="p1", model="m1"),
        ProviderHTTPError(403, "Forbidden", provider_id="p1", model="m1"),
        ProviderHTTPError(429, "Rate limited", provider_id="p1", model="m1"),
        ProviderHTTPError(500, "Internal error", provider_id="p1", model="m1"),
        ProviderHTTPError(503, "Service unavailable", provider_id="p1", model="m1"),
        ProviderHTTPError(400, "API_KEY_INVALID", provider_id="p1", model="m1"),
        ProviderHTTPError(400, "BILLING account suspended", provider_id="p1", model="m1"),
        ProviderHTTPError(400, "Unknown model name", provider_id="p1", model="m1"),
        httpx.ReadTimeout("request timed out"),
        OSError("connection reset by peer"),
    ],
)
async def test_execute_tiered_stops_immediately_on_non_escalatable_errors(exc):
    called: list[str] = []
    escalated: list[tuple[str, str]] = []

    async def call_fn(level: str) -> str:
        called.append(level)
        raise exc

    with pytest.raises(type(exc)):
        await execute_tiered(
            ["none", "low", "high"],
            call_fn,
            lambda raw: raw,
            on_escalate=lambda src, dst, _e: escalated.append((src, dst)),
        )

    assert called == ["none"]
    assert escalated == []


@pytest.mark.asyncio
async def test_execute_tiered_exhausts_levels_and_rejects_empty_levels():
    with pytest.raises(ValueError):
        await execute_tiered([], lambda _lvl: None, lambda x: x)  # type: ignore[arg-type]

    called: list[str] = []

    async def always_bad(level: str) -> str:
        called.append(level)
        return "not json"

    with pytest.raises(TranslationValidationError):
        await execute_tiered(
            ["none", "low", "high"],
            always_bad,
            lambda raw: IndexedSegmentTranslations.parse(raw, 1),
        )
    assert called == ["none", "low", "high"]
