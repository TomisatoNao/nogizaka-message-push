"""Translation layout skeleton preservation and strict indexed segment validation."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any

_LINE_BREAK_RE = re.compile(r"(\r\n|\n|\r)")
_FENCE_OPEN_RE = re.compile(r"^```(?:[A-Za-z0-9_-]+)?[ \t]*(?:\r?\n)?")
_JSON_FENCE_OPEN_RE = re.compile(r"^```json\b", re.IGNORECASE)


class TranslationValidationError(ValueError):
    """Raised when model output violates strict indexed segment validation."""


def _strip_code_fence(raw_output: str) -> str:
    text = (raw_output or "").strip()
    if text.startswith("```"):
        match = _FENCE_OPEN_RE.match(text)
        if match:
            text = text[match.end() :]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
    return text


def _validate_no_newlines(text: str, index: int) -> None:
    if "\n" in text or "\r" in text:
        raise TranslationValidationError(
            f"Segment {index} contains injected line break"
        )


class IndexedSegmentTranslations:
    """Strict schema, encoder, and validator for indexed segment translations."""

    OPENAI_SCHEMA: dict[str, Any] = {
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

    GEMINI_SCHEMA: dict[str, Any] = {
        "type": "OBJECT",
        "required": ["segments"],
        "properties": {
            "segments": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "required": ["index", "text"],
                    "properties": {
                        "index": {"type": "INTEGER"},
                        "text": {"type": "STRING"},
                    },
                },
            },
        },
    }

    @staticmethod
    def encode(segments: list[str]) -> list[dict[str, Any]]:
        """Encode ordered segment strings into ``[{"index": i, "text": s}, ...]``."""
        return [{"index": idx, "text": text} for idx, text in enumerate(segments)]

    @classmethod
    def parse(cls, raw_output: str, expected_count: int) -> list[str]:
        """Parse and strictly validate model JSON output for *expected_count* segments."""
        if expected_count < 0:
            raise TranslationValidationError(f"Invalid expected_count: {expected_count}")
        if not isinstance(raw_output, str):
            raise TranslationValidationError("Translation output must be a string")

        cleaned = _strip_code_fence(raw_output)
        if not cleaned:
            raise TranslationValidationError("Empty translation output")

        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise TranslationValidationError(f"Invalid JSON in translation output: {exc}") from exc

        if isinstance(data, dict):
            raw_segments = data.get("segments")
            if not isinstance(raw_segments, list):
                raise TranslationValidationError("JSON object must contain a 'segments' list")
        elif isinstance(data, list):
            raw_segments = data
        else:
            raise TranslationValidationError(
                "Translation JSON must be an object with 'segments' or a list"
            )

        if expected_count == 0:
            if raw_segments:
                raise TranslationValidationError(
                    f"Expected 0 segments, got {len(raw_segments)}"
                )
            return []

        if not raw_segments:
            raise TranslationValidationError(
                f"Expected {expected_count} segments, got 0"
            )

        # Positional array fallback: ["seg0", "seg1", ...]
        if all(isinstance(item, str) for item in raw_segments):
            if len(raw_segments) != expected_count:
                raise TranslationValidationError(
                    f"Expected {expected_count} positional segments, got {len(raw_segments)}"
                )
            for idx, text in enumerate(raw_segments):
                _validate_no_newlines(text, idx)
            return list(raw_segments)

        # Strict indexed object list: [{"index": i, "text": "..."}, ...]
        if not all(isinstance(item, dict) for item in raw_segments):
            raise TranslationValidationError(
                "Segments must be indexed objects or strings; found invalid item type"
            )

        by_index: dict[int, str] = {}
        for pos, item in enumerate(raw_segments):
            if "index" not in item:
                raise TranslationValidationError(f"Segment at position {pos} is missing 'index'")
            idx = item["index"]
            if isinstance(idx, bool) or not isinstance(idx, int):
                raise TranslationValidationError(
                    f"Segment index must be an integer, got {idx!r}"
                )
            if idx < 0 or idx >= expected_count:
                raise TranslationValidationError(
                    f"Segment index {idx} out of range 0..{expected_count - 1}"
                )
            if idx in by_index:
                raise TranslationValidationError(f"Duplicate segment index: {idx}")
            if "text" not in item:
                raise TranslationValidationError(f"Segment {idx} is missing 'text'")
            text = item["text"]
            if not isinstance(text, str):
                raise TranslationValidationError(
                    f"Segment {idx} text must be a string, got {type(text).__name__}"
                )
            _validate_no_newlines(text, idx)
            by_index[idx] = text

        missing = [i for i in range(expected_count) if i not in by_index]
        if missing:
            raise TranslationValidationError(f"Missing segment indices: {missing}")

        return [by_index[i] for i in range(expected_count)]


@dataclass(frozen=True)
class TranslationLayout:
    """Lossless line-and-whitespace skeleton for message translation."""

    source: str
    segments: list[str]
    _tokens: tuple[str | int, ...]

    @classmethod
    def from_text(cls, source: str) -> TranslationLayout:
        """Split *source* into translatable line cores while preserving exact skeleton."""
        text = str(source)
        parts = _LINE_BREAK_RE.split(text)
        segments: list[str] = []
        tokens: list[str | int] = []

        for idx, part in enumerate(parts):
            if idx % 2 == 1:
                # Line break token (\r\n, \n, or \r)
                tokens.append(part)
                continue
            if not part:
                continue
            core = part.strip()
            if not core:
                # Whitespace-only line preserved verbatim
                tokens.append(part)
                continue
            start = len(part) - len(part.lstrip())
            end = len(part.rstrip())
            prefix = part[:start]
            suffix = part[end:]
            if prefix:
                tokens.append(prefix)
            seg_index = len(segments)
            segments.append(core)
            tokens.append(seg_index)
            if suffix:
                tokens.append(suffix)

        return cls(source=text, segments=segments, _tokens=tuple(tokens))

    @property
    def request_payload(self) -> str:
        """Return JSON payload containing full context and indexed segments."""
        return json.dumps(
            {
                "full_text": self.source,
                "segments": IndexedSegmentTranslations.encode(self.segments),
            },
            ensure_ascii=False,
        )

    def _assemble(self, translated_segments: list[str]) -> str:
        if len(translated_segments) != len(self.segments):
            raise TranslationValidationError(
                f"Expected {len(self.segments)} translated segments, got {len(translated_segments)}"
            )
        return "".join(
            translated_segments[tok] if isinstance(tok, int) else tok
            for tok in self._tokens
        )

    def restore(self, raw_output: str, *, allow_single_plain_text: bool = True) -> str:
        """Validate model output and restore translated segments into the exact skeleton."""
        if not self.segments:
            return self.source

        if len(self.segments) == 1 and allow_single_plain_text:
            try:
                translated = IndexedSegmentTranslations.parse(raw_output, 1)
                return self._assemble(translated)
            except TranslationValidationError as val_err:
                raw_stripped = raw_output.strip() if isinstance(raw_output, str) else ""
                cleaned = _strip_code_fence(raw_output) if isinstance(raw_output, str) else ""
                if _JSON_FENCE_OPEN_RE.match(raw_stripped):
                    raise val_err from None
                if cleaned:
                    if cleaned[0] == "{" or '"segments"' in cleaned or '"index"' in cleaned:
                        raise val_err from None
                    if cleaned[0] == "[":
                        try:
                            parsed_any = json.loads(cleaned)
                        except json.JSONDecodeError:
                            parsed_any = None
                        if isinstance(parsed_any, (dict, list)):
                            raise val_err from None
                plain = raw_stripped
                if not plain:
                    raise TranslationValidationError("Empty translation output") from None
                return self._assemble([plain])

        translated = IndexedSegmentTranslations.parse(raw_output, len(self.segments))
        return self._assemble(translated)


@dataclass(frozen=True)
class _BlogItemSpan:
    key: str
    layout: TranslationLayout
    start: int
    count: int


@dataclass(frozen=True)
class BlogTranslationLayout:
    """Multi-item blog skeleton preserving exact dict keys and per-item line breaks."""

    segments: list[str]
    _source_items: tuple[tuple[str, str], ...]
    _spans: tuple[_BlogItemSpan, ...]

    @classmethod
    def from_items(cls, items: dict[str, str]) -> BlogTranslationLayout:
        """Build a unified segment skeleton across all keyed blog items (title + paragraphs)."""
        all_segments: list[str] = []
        source_items: list[tuple[str, str]] = []
        spans: list[_BlogItemSpan] = []

        for key, value in items.items():
            key_str = str(key)
            val_str = str(value)
            sub_layout = TranslationLayout.from_text(val_str)
            start = len(all_segments)
            count = len(sub_layout.segments)
            all_segments.extend(sub_layout.segments)
            source_items.append((key_str, val_str))
            spans.append(
                _BlogItemSpan(
                    key=key_str,
                    layout=sub_layout,
                    start=start,
                    count=count,
                )
            )

        return cls(
            segments=all_segments,
            _source_items=tuple(source_items),
            _spans=tuple(spans),
        )

    @property
    def request_payload(self) -> str:
        """Return JSON payload with full blog items context and globally indexed segments."""
        return json.dumps(
            {
                "items": dict(self._source_items),
                "segments": IndexedSegmentTranslations.encode(self.segments),
            },
            ensure_ascii=False,
        )

    def restore_items(self, raw_output: str) -> dict[str, str]:
        """Strictly parse indexed segments and restore every blog item with exact keys & layout."""
        if not self.segments:
            return dict(self._source_items)

        translated = IndexedSegmentTranslations.parse(raw_output, len(self.segments))
        restored: dict[str, str] = {}
        for span in self._spans:
            if span.count == 0:
                restored[span.key] = span.layout.source
            else:
                chunk = translated[span.start : span.start + span.count]
                restored[span.key] = span.layout._assemble(chunk)
        return restored

    def restore_partial_items(self, raw_output: str) -> dict[str, str]:
        """Recover completely closed indexed blog items from truncated JSON output."""
        if not self.segments or not isinstance(raw_output, str):
            return {}
        cleaned = _strip_code_fence(raw_output)
        if not cleaned:
            return {}
        decoder = json.JSONDecoder()
        by_index: dict[int, str] = {}
        pos = 0
        total = len(self.segments)
        while pos < len(cleaned):
            brace = cleaned.find("{", pos)
            if brace == -1:
                break
            try:
                obj, end = decoder.raw_decode(cleaned, brace)
            except json.JSONDecodeError:
                pos = brace + 1
                continue
            if isinstance(obj, dict) and "index" in obj and "text" in obj:
                idx = obj["index"]
                text = obj["text"]
                if (
                    not isinstance(idx, bool)
                    and isinstance(idx, int)
                    and 0 <= idx < total
                    and idx not in by_index
                    and isinstance(text, str)
                ):
                    try:
                        _validate_no_newlines(text, idx)
                        by_index[idx] = text
                    except TranslationValidationError:
                        pass
                pos = end
            else:
                pos = brace + 1

        if not by_index:
            return {}

        restored: dict[str, str] = {}
        recovered_non_empty = 0
        for span in self._spans:
            if span.count == 0:
                continue
            indices = range(span.start, span.start + span.count)
            if all(i in by_index for i in indices):
                chunk = [by_index[i] for i in indices]
                restored[span.key] = span.layout._assemble(chunk)
                recovered_non_empty += 1
        if recovered_non_empty:
            for span in self._spans:
                if span.count == 0:
                    restored[span.key] = span.layout.source
        return restored
