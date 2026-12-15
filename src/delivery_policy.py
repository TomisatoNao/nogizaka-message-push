"""跨模块共享的投递策略、翻译策略与兼容归一化原语。

所有频道/全局展示策略（直播开关拆分、社媒卡片模式、通道翻译模式、
上游翻译总开关继承）集中在本模块定义，避免 ``config``、``RoutePlanner``、
``DeliveryService``、``notifier``、被动解析监听与前端辅助重复实现不一致的分支。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

VALID_SOCIAL_CARD_MODES: tuple[str, ...] = (
    "overview_card_and_media",
    "header_card_and_media",
    "text_and_media",
)
DEFAULT_SOCIAL_CARD_MODE = "overview_card_and_media"

_SOCIAL_CARD_MODE_ALIASES: dict[str, str] = {
    "text": "text_and_media",
    "header": "header_card_and_media",
    "overview": "overview_card_and_media",
}

VALID_TRANSLATION_MODES: tuple[str, ...] = ("bilingual", "original_only")
DEFAULT_TRANSLATION_MODE = "bilingual"


def _field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def resolve_live_flags(raw: Any) -> tuple[bool, bool, bool]:
    """解析拆分的直播订阅开关，兼容旧版单一 ``push_live`` 字段。

    Returns:
        ``(push_live, push_tiktok_live, push_showroom)``
    """
    legacy_raw = _field(raw, "push_live", True)
    legacy_live = True if legacy_raw is None else bool(legacy_raw)
    raw_tt = _field(raw, "push_tiktok_live", None)
    raw_sr = _field(raw, "push_showroom", None)
    push_tiktok_live = legacy_live if raw_tt is None else bool(raw_tt)
    push_showroom = legacy_live if raw_sr is None else bool(raw_sr)
    push_live = push_tiktok_live or push_showroom
    return push_live, push_tiktok_live, push_showroom


def normalize_translation_mode(raw: Any) -> str:
    """归一化单通道翻译展示模式（``bilingual`` / ``original_only``）。"""
    mode = str(raw or "").strip().lower()
    if mode == "original_only":
        return "original_only"
    return DEFAULT_TRANSLATION_MODE


def normalize_social_card_mode(raw: Any, *, default: str = "") -> str:
    """归一化社媒卡片展示模式；空值或非法值返回 ``default``。"""
    mode = str(raw or "").strip().lower()
    if not mode:
        return default
    mode = _SOCIAL_CARD_MODE_ALIASES.get(mode, mode)
    if mode in VALID_SOCIAL_CARD_MODES:
        return mode
    return default


def resolve_channel_translation_mode(channel_obj: Any, *, default: str = DEFAULT_TRANSLATION_MODE) -> str:
    """从路由 dict 或 Bot 对象解析单通道翻译展示模式。"""
    raw = _field(channel_obj, "translation_mode", None)
    if raw is None or str(raw).strip() == "":
        return normalize_translation_mode(default)
    return normalize_translation_mode(raw)


def resolve_channel_social_card_mode(
    channel_obj: Any = None,
    config: Mapping[str, Any] | None = None,
    *,
    default: str = DEFAULT_SOCIAL_CARD_MODE,
) -> str:
    """按「通道显式值 -> 顶层 social_card_mode -> social.card_mode -> default」解析社媒卡片模式。"""
    if channel_obj is not None:
        raw_channel = (
            _field(channel_obj, "social_card_mode", None)
            or _field(channel_obj, "card_mode", None)
        )
        resolved = normalize_social_card_mode(raw_channel)
        if resolved:
            return resolved
    if config:
        resolved = normalize_social_card_mode(config.get("social_card_mode"))
        if resolved:
            return resolved
        social_block = config.get("social")
        if isinstance(social_block, Mapping):
            resolved = normalize_social_card_mode(social_block.get("card_mode"))
            if resolved:
                return resolved
    return normalize_social_card_mode(default, default=DEFAULT_SOCIAL_CARD_MODE)


def _as_bool_flag(value: Any, *, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in {"1", "true", "yes", "on", "y"}:
            return True
        if norm in {"0", "false", "no", "off", "n"}:
            return False
    return default


def resolve_upstream_translation_enabled(
    config: Mapping[str, Any] | None,
    domain: str,
) -> bool:
    """解析上游 AI 自动翻译/转写开关：全局 ``translate`` 为总闸，各域可独立关闭。

    Args:
        config: 运行时配置 dict。
        domain: ``"message"`` / ``"voice"`` / ``"blog"`` / ``"social"``。
    """
    cfg = config if isinstance(config, Mapping) else {}
    global_raw = cfg.get("translate")
    if global_raw is None:
        global_raw = cfg.get("enable_translation")
    if global_raw is not None and not _as_bool_flag(global_raw, default=True):
        return False

    norm_domain = str(domain or "").strip().lower()
    if norm_domain == "message":
        sub = cfg.get("message_monitor")
        if isinstance(sub, Mapping) and "translate" in sub and sub["translate"] is not None:
            return _as_bool_flag(sub["translate"], default=True)
        if cfg.get("enable_message_translation") is not None:
            return _as_bool_flag(cfg.get("enable_message_translation"), default=True)
        return True

    if norm_domain == "voice":
        if cfg.get("enable_voice_transcription") is not None:
            return _as_bool_flag(cfg.get("enable_voice_transcription"), default=True)
        return True

    domain_key = "blog_monitor" if norm_domain == "blog" else "social"
    sub = cfg.get(domain_key)
    if isinstance(sub, Mapping) and "translate" in sub and sub["translate"] is not None:
        return _as_bool_flag(sub["translate"], default=True)
    return True
