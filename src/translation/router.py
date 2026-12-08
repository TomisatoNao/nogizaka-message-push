"""src/translation/router.py — 翻译与群聊共享的模型优先级路由及冷却状态机。"""

from __future__ import annotations

import sys
import time

import src.config.config as cfg
from src.logger import log_all


def _safe_float_config(name: str, default: float, minimum: float = 0.0) -> float:
    """读取翻译运行参数并提供安全兜底。

    配置文件支持热重载，运行时值可能来自用户编辑，不能假设一定是合法数字。
    """
    try:
        value = float(getattr(cfg, name, default))
    except (TypeError, ValueError):
        return default
    return max(minimum, value)


def _model_timeout() -> float:
    """单次模型 HTTP 请求超时（秒）。"""
    return _safe_float_config("TRANSLATE_TIMEOUT", 90.0, minimum=1.0)


def _blog_total_timeout() -> float:
    """单篇博客翻译的总预算（秒）。

    总预算独立于单模型超时，避免多个模型逐一等待后让 Web 请求无限期阻塞。
    """
    return _safe_float_config("TRANSLATE_TOTAL_TIMEOUT", 180.0, minimum=1.0)


_BLOG_QUALITY_PRIORITY = {
    "gemini-3.5-flash": 10,
    "gemini-3-flash-preview": 20,
    "gemini-2.5-flash": 30,
    "gemini-2.5-flash-lite": 40,
    "gemini-3.5-flash-lite": 50,
    "gemini-3.1-flash-lite": 60,
    "gemini-3.8-flash": 70,
    "gemini-3.7-flash": 80,
    "gemini-3.6-flash": 90,
    "glm-4-flash": 100,
}

_primary_key_cooldown_until: float = 0.0
_primary_key_cooldown_reason: str = ""
_MODEL_404_COOLDOWN_SECONDS: float = 1800.0


def mark_primary_key_cooldown(seconds: float = 600.0, reason: str = "") -> None:
    """主用付费 Gemini Key 鉴权/配额失效时置入冷却，自动回退至原 Key 与原模型序列。"""
    global _primary_key_cooldown_until, _primary_key_cooldown_reason
    _primary_key_cooldown_until = max(_primary_key_cooldown_until, time.monotonic() + max(1.0, float(seconds)))
    _primary_key_cooldown_reason = (reason or "鉴权或配额异常").strip()
    log_all(
        f"⚠️ 主用付费 Gemini Key 失效（{_primary_key_cooldown_reason}），暂停 {int(seconds)}s 并自动回退至原 Gemini Key 及原模型优先级序列",
        is_warning=True,
    )

def is_primary_key_cooling() -> bool:
    return time.monotonic() < _primary_key_cooldown_until


def primary_key_cooldown_remaining() -> float:
    """返回主用付费 Gemini Key 剩余冷却秒数（0.0 表示当前健康可用）。"""
    return max(0.0, _primary_key_cooldown_until - time.monotonic())


def clear_primary_key_cooldown() -> None:
    global _primary_key_cooldown_until, _primary_key_cooldown_reason
    _primary_key_cooldown_until = 0.0
    _primary_key_cooldown_reason = ""


def clear_all_model_cooldowns() -> None:
    """清空全部模型的临时冷却缓存（供热重载配置/更换 Key 时调用）。"""
    _model_cooldowns.clear()
    _model_cooldown_reasons.clear()

def _is_primary_key_invalid_response(status_code: int, body_text: str = "") -> bool:
    if status_code in (401, 403):
        return True
    if status_code == 400:
        upper = (body_text or "").upper()
        return any(tok in upper for tok in ("API_KEY_INVALID", "API KEY NOT VALID", "PERMISSION_DENIED", "BILLING"))
    return False

def _get_active_models(scenario: str = "default") -> list[dict]:
    """获取当前已配置有效 API Key 的可用模型列表（支持主用付费 Gemini Key + 原 Key 自动回退 + 智谱 GLM）。

    支持 scenario 参数区分场景：
      - "blog": 博客长篇翻译场景，质量与语境还原优先（Quality First）；
      - "message" / "default": 消息短文本推送场景，速度与配额保活优先（Speed First）。
    """
    has_primary_gemini = bool(getattr(cfg, "GEMINI_PRIMARY_API_KEY", ""))
    has_gemini = bool(getattr(cfg, "GEMINI_API_KEY", ""))
    has_zhipu = bool(getattr(cfg, "ZHIPU_API_KEY", ""))

    active: list[dict] = []
    if has_primary_gemini and not is_primary_key_cooling():
        if scenario == "blog":
            primary_models = (
                getattr(cfg, "GEMINI_PRIMARY_BLOG_MODELS", [])
                or getattr(cfg, "GEMINI_PRIMARY_MODELS", [])
                or []
            )
        else:
            primary_models = getattr(cfg, "GEMINI_PRIMARY_MODELS", []) or []
        for m in primary_models:
            name = m.get("name", "")
            if not name:
                continue
            active.append({**m, "provider": "gemini", "api_key_tier": "primary", "cooldown_key": f"primary:{name}"})

    if scenario == "blog":
        models = getattr(cfg, "GEMINI_BLOG_MODELS", []) or []
        if not models:
            # 兼容：若用户未显式配置 GEMINI_BLOG_MODELS，从 GEMINI_MODELS 提取并按质量重排
            raw_models = getattr(cfg, "GEMINI_MODELS", []) or []
            models = sorted(
                raw_models,
                key=lambda m: _BLOG_QUALITY_PRIORITY.get(m.get("name", "").lower(), 999),
            )
    else:
        models = getattr(cfg, "GEMINI_MODELS", []) or []

    for m in models:
        name = m.get("name", "")
        url = m.get("url", "")
        provider = m.get("provider", "")
        if not provider:
            if "bigmodel.cn" in url or name.lower().startswith("glm"):
                provider = "zhipu"
            else:
                provider = "gemini"

        if provider == "zhipu" and has_zhipu:
            active.append({**m, "provider": "zhipu", "api_key_tier": "default", "cooldown_key": name})
        elif provider == "gemini" and has_gemini:
            active.append({**m, "provider": "gemini", "api_key_tier": "default", "cooldown_key": name})

    return active


_DEFAULT_CHAT_PRIMARY_MODELS: tuple[dict[str, str], ...] = (
    {"name": "gemini-4-neon", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-neon:generateContent"},
    {"name": "gemini-4-argon", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-argon:generateContent"},
    {"name": "gemini-4-hydrogen", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-hydrogen:generateContent"},
)


def _is_chat_capable_model(name: str) -> bool:
    low = (name or "").strip().lower()
    if not low:
        return False
    return not any(tok in low for tok in ("embedding", "imagen", "veo", "tts"))


def get_chat_candidate_models() -> list[dict]:
    """返回 AI 拟人群聊统一调度候选模型序列：付费 Gemini 旗舰 → 免费 Gemini → 智谱 GLM。

    复用与翻译一致的主备 Key 与冷却状态；若付费主用序列未显式配置，自动兜底内置旗舰序列。
    """
    candidates = [m for m in _get_ordered_models(scenario="message") if _is_chat_capable_model(m.get("name", ""))]
    has_primary_gemini = bool(getattr(cfg, "GEMINI_PRIMARY_API_KEY", ""))
    if has_primary_gemini and not is_primary_key_cooling():
        has_primary_in_list = any(m.get("api_key_tier") == "primary" for m in candidates)
        if not has_primary_in_list:
            fallback_primary = [
                {**m, "provider": "gemini", "api_key_tier": "primary", "cooldown_key": f"primary:{m['name']}"}
                for m in _DEFAULT_CHAT_PRIMARY_MODELS
            ]
            candidates = fallback_primary + candidates
    return candidates

_model_cooldowns: dict[str, float] = {}  # model_name -> cooldown_until_monotonic
_model_cooldown_reasons: dict[str, str] = {}  # model_name -> human-readable reason


def mark_model_cooldown(model_name: str, seconds: float = 60.0, reason: str = "") -> None:
    """将暂时异常（如 HTTP 429 限流、503 过载、404 模型不可用或超时）的模型置入冷却期。"""
    if not model_name:
        return
    effective_seconds = max(1.0, float(seconds))
    reason_text = (reason or "请求受阻").strip()
    if "404" in reason_text and effective_seconds <= 120.0:
        effective_seconds = _MODEL_404_COOLDOWN_SECONDS
    now = time.monotonic()
    _model_cooldowns[model_name] = max(_model_cooldowns.get(model_name, 0.0), now + effective_seconds)
    _model_cooldown_reasons[model_name] = reason_text
    log_all(
        f"⏳ 翻译模型 {model_name} 进入临时冷却 ({int(effective_seconds)}s，原因: {reason_text})，期间优先调用健康模型",
        is_debug=True,
    )


def is_model_cooling(model_name: str) -> bool:
    """检查模型是否在冷却保护中。"""
    until = _model_cooldowns.get(model_name, 0.0)
    return time.monotonic() < until


def clear_model_cooldown(model_name: str) -> None:
    """模型调用成功时清除冷却标记。"""
    _model_cooldowns.pop(model_name, None)
    _model_cooldown_reasons.pop(model_name, None)


def get_translator_cooldown_snapshot() -> dict:
    """返回翻译主 Key 与各模型的当前冷却状态快照（只读、自动剔除已过期项）。"""
    now = time.monotonic()
    primary_rem = max(0.0, _primary_key_cooldown_until - now)
    models: list[dict] = []
    expired: list[str] = []
    for name, until in list(_model_cooldowns.items()):
        rem = until - now
        if rem <= 0.0:
            expired.append(name)
            continue
        models.append({
            "name": name,
            "remaining_seconds": int(rem + 0.999),
            "reason": _model_cooldown_reasons.get(name, "") or "请求受阻",
        })
    for name in expired:
        _model_cooldowns.pop(name, None)
        _model_cooldown_reasons.pop(name, None)
    models.sort(key=lambda item: (-item["remaining_seconds"], item["name"]))
    return {
        "primary_key_cooling": primary_rem > 0.0,
        "primary_key_remaining_seconds": int(primary_rem + 0.999) if primary_rem > 0.0 else 0,
        "primary_key_reason": _primary_key_cooldown_reason if primary_rem > 0.0 else "",
        "models": models,
    }

def _get_ordered_models(scenario: str = "default") -> list[dict]:
    """按「场景诉求（质量优先/速度优先）+ 优先级梯队 + 健康状态 + 动态冷却熔断」选择本次请求的模型尝试序列。

    1. scenario="blog": 博客长篇翻译场景，质量优先（品质天花板 3.5-flash 优先，长篇语境还原最好）；
    2. scenario="message": 消息推送场景，速度优先（极速 2.5-flash-lite 优先，且利用 500 RPD 蓄水池保护限额）；
    3. 优先使用未处于冷却期的健康模型；
    4. 冷却中的模型降级排至队尾兜底（若全部模型皆处于冷却期则全部放行兜底）；
    5. 支持 Failover 逐级降级。
    """
    t_mod = sys.modules.get("src.translator")
    get_active = getattr(t_mod, "_get_active_models", _get_active_models) if t_mod is not None else _get_active_models
    models = get_active(scenario=scenario)
    if not models:
        return []
    healthy = [m for m in models if not is_model_cooling(m.get("cooldown_key") or m.get("name", ""))]
    cooling = [m for m in models if is_model_cooling(m.get("cooldown_key") or m.get("name", ""))]
    if healthy:
        return healthy + cooling
    return models

def _get_round_robin_models(scenario: str = "default") -> list[dict]:
    """向后兼容别名：返回当前经过场景、健康与优先级排序的模型尝试序列。"""
    return _get_ordered_models(scenario=scenario)
