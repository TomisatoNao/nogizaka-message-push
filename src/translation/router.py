"""src/translation/router.py — 统一多渠道 AI 模型优先级路由、场景回退及冷却状态机。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import os
import re
import sys
import time
from typing import Any

from src.config.store import get_config, register_reload_hook
from src.logger import log_all
from src.translation.presets import PROVIDER_PRESETS
from src.translation.types import ResolvedProvider

_LEGACY_GEMINI_PRIMARY_ID = "legacy_gemini_primary"
_LEGACY_GEMINI_ID = "legacy_gemini"
_LEGACY_ZHIPU_ID = "legacy_zhipu"
_LEGACY_ZHIPU_BASE_URL = "https://open.bigmodel.cn/api/paas/v4"
_LEGACY_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com"

_VALID_SCENARIOS = frozenset({"message", "blog", "chat", "tagging", "voice"})
_VALID_THINKING_MODES = frozenset({"auto", "none", "low", "high"})


@dataclass
class RouteCandidate:
    """统一场景路由候选项，封装解析后的渠道实例、模型、思考级别及兼容字典。"""

    provider: ResolvedProvider
    model: str
    thinking: str
    cooldown_key: str
    label: str
    legacy_dict: dict[str, Any]


def _default_provider_api_key_env(provider_id: str) -> str:
    slug = re.sub(r"[^A-Z0-9]+", "_", str(provider_id or "").upper()).strip("_")
    return f"AI_PROVIDER_{slug}_API_KEY" if slug else ""


def _safe_float_config(name: str, default: float, minimum: float = 0.0) -> float:
    """读取翻译运行参数并提供安全兜底。

    配置文件支持热重载，运行时值可能来自用户编辑，不能假设一定是合法数字。
    """
    cfg_snap = get_config()
    typed_values = {
        "TRANSLATE_TIMEOUT": cfg_snap.translation.translate_timeout,
        "TRANSLATE_TOTAL_TIMEOUT": cfg_snap.translation.translate_total_timeout,
        "TRANSLATE_VOICE_TIMEOUT": cfg_snap.translation.translate_voice_timeout,
    }
    raw = typed_values.get(name, cfg_snap.get_extra(name, default))
    try:
        value = float(raw)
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

_provider_auth_cooldowns: dict[str, float] = {}  # provider_id -> cooldown_until_monotonic
_provider_auth_cooldown_reasons: dict[str, str] = {}  # provider_id -> human-readable reason
_provider_auth_strikes: dict[str, int] = {}  # provider_id -> consecutive auth/billing failure count
_PROVIDER_AUTH_COOLDOWN_CAP_SECONDS: float = 3600.0
_primary_key_cooldown_until: float = 0.0
_primary_key_cooldown_reason: str = ""
_MODEL_404_COOLDOWN_SECONDS: float = 1800.0
_MODEL_ZERO_QUOTA_COOLDOWN_SECONDS: float = 21600.0
_MODEL_TRANSIENT_COOLDOWN_CAP_SECONDS: float = 600.0
_ZERO_QUOTA_RE = re.compile(r"\blimit\s*:\s*0\b|free_tier[^\n]*limit[^\n]*0", re.IGNORECASE)


def is_zero_quota_error(status_code: int, body: str = "") -> bool:
    """Return True when HTTP 429 explicitly reports a zero quota limit (e.g., Gemini free tier ``limit: 0``)."""
    return int(status_code) == 429 and bool(_ZERO_QUOTA_RE.search(str(body or "")))


def mark_provider_auth_cooldown(provider_id: str, seconds: float = 600.0, reason: str = "") -> None:
    """渠道鉴权/账单异常时冷却整个渠道，自动跳过该渠道下全部同源模型（连续失败阶梯退避）。"""
    global _primary_key_cooldown_until, _primary_key_cooldown_reason
    pid = (provider_id or "").strip()
    if not pid:
        return
    base_dur = max(1.0, float(seconds))
    strikes = _provider_auth_strikes.get(pid, 0) + 1
    _provider_auth_strikes[pid] = strikes
    cap = max(base_dur, _PROVIDER_AUTH_COOLDOWN_CAP_SECONDS)
    dur = min(base_dur * (2 ** (strikes - 1)), cap)
    reason_text = (reason or "鉴权或配额异常").strip()
    until = max(_provider_auth_cooldowns.get(pid, 0.0), time.monotonic() + dur)
    _provider_auth_cooldowns[pid] = until
    _provider_auth_cooldown_reasons[pid] = reason_text
    if pid == _LEGACY_GEMINI_PRIMARY_ID:
        _primary_key_cooldown_until = max(_primary_key_cooldown_until, until)
        _primary_key_cooldown_reason = reason_text
    log_all(
        f"⚠️ AI 渠道 {pid} 鉴权/配额失效（{reason_text}），暂停 {int(dur)}s 并跳过该渠道下全部模型",
        is_warning=True,
    )


def provider_auth_cooldown_remaining(provider_id: str) -> float:
    """返回指定 AI 渠道剩余鉴权冷却秒数（0.0 表示当前健康可用）。"""
    pid = (provider_id or "").strip()
    if not pid:
        return 0.0
    until = _provider_auth_cooldowns.get(pid, 0.0)
    if pid == _LEGACY_GEMINI_PRIMARY_ID:
        until = max(until, _primary_key_cooldown_until)
    remaining = until - time.monotonic()
    return remaining if remaining > 0.0 else 0.0


def is_provider_auth_cooling(provider_id: str) -> bool:
    """检查指定 AI 渠道是否处于鉴权冷却期。"""
    return provider_auth_cooldown_remaining(provider_id) > 0.0


def clear_provider_auth_cooldown(provider_id: str | None = None) -> None:
    """清除指定 AI 渠道（或全部渠道）的鉴权冷却状态。"""
    global _primary_key_cooldown_until, _primary_key_cooldown_reason
    if provider_id is None:
        _provider_auth_cooldowns.clear()
        _provider_auth_cooldown_reasons.clear()
        _provider_auth_strikes.clear()
        _primary_key_cooldown_until = 0.0
        _primary_key_cooldown_reason = ""
        return
    pid = (provider_id or "").strip()
    _provider_auth_cooldowns.pop(pid, None)
    _provider_auth_cooldown_reasons.pop(pid, None)
    _provider_auth_strikes.pop(pid, None)
    if pid == _LEGACY_GEMINI_PRIMARY_ID:
        _primary_key_cooldown_until = 0.0
        _primary_key_cooldown_reason = ""


def mark_primary_key_cooldown(seconds: float = 600.0, reason: str = "") -> None:
    """主用付费 Gemini Key 鉴权/配额失效时置入冷却，自动回退至原 Key 与原模型序列。"""
    global _primary_key_cooldown_until, _primary_key_cooldown_reason
    dur = max(1.0, float(seconds))
    reason_text = (reason or "鉴权或配额异常").strip()
    until = max(
        _primary_key_cooldown_until,
        _provider_auth_cooldowns.get(_LEGACY_GEMINI_PRIMARY_ID, 0.0),
        time.monotonic() + dur,
    )
    _primary_key_cooldown_until = until
    _primary_key_cooldown_reason = reason_text
    _provider_auth_cooldowns[_LEGACY_GEMINI_PRIMARY_ID] = until
    _provider_auth_cooldown_reasons[_LEGACY_GEMINI_PRIMARY_ID] = reason_text
    log_all(
        f"⚠️ 主用付费 Gemini Key 失效（{reason_text}），暂停 {int(dur)}s 并自动回退至原 Gemini Key 及原模型优先级序列",
        is_warning=True,
    )


def is_primary_key_cooling() -> bool:
    return primary_key_cooldown_remaining() > 0.0


def primary_key_cooldown_remaining() -> float:
    """返回主用付费 Gemini Key 剩余冷却秒数（0.0 表示当前健康可用）。"""
    return provider_auth_cooldown_remaining(_LEGACY_GEMINI_PRIMARY_ID)


def clear_primary_key_cooldown() -> None:
    clear_provider_auth_cooldown(_LEGACY_GEMINI_PRIMARY_ID)


def clear_all_model_cooldowns() -> None:
    """清空全部模型的临时冷却缓存（供热重载配置/更换 Key 时调用）。"""
    _model_cooldowns.clear()
    _model_cooldown_reasons.clear()
    _model_failure_strikes.clear()


def _is_primary_key_invalid_response(status_code: int, body_text: str = "") -> bool:
    if status_code in (401, 402, 403):
        return True
    if status_code == 400:
        upper = (body_text or "").upper()
        return any(
            tok in upper
            for tok in (
                "API_KEY_INVALID",
                "API KEY NOT VALID",
                "INVALID_API_KEY",
                "INVALID API KEY",
                "PERMISSION_DENIED",
                "BILLING",
                "INSUFFICIENT_QUOTA",
                "CREDIT BALANCE",
            )
        )
    return False


def _read_legacy_secret(raw_config: Mapping[str, Any] | None, json_key: str, cfg_attr: str) -> str:
    if isinstance(raw_config, Mapping) and json_key in raw_config:
        return str(raw_config.get(json_key) or "").strip()
    t_cfg = get_config().translation
    secret_map = {
        "GEMINI_PRIMARY_API_KEY": t_cfg.gemini_primary_api_key,
        "GEMINI_API_KEY": t_cfg.gemini_api_key,
        "ZHIPU_API_KEY": t_cfg.zhipu_api_key,
    }
    return str(secret_map.get(cfg_attr, "") or "").strip()


def resolve_providers(raw_config: Mapping[str, Any] | None = None) -> tuple[list[ResolvedProvider], bool]:
    """解析当前有效 AI 渠道列表，返回 ``(active_providers, is_legacy_mode)``。

    - 显式模式（``ai_providers`` 非空）：
      - ``auth_mode == "none"`` 且 ``preset == "custom"`` 的本地/中转渠道无需 ``.env`` 密钥即可激活；
      - ``auth_mode == "api_key"`` 的渠道必须已在环境变量中配置非空密钥才视为激活。
    - 兼容模式（``ai_providers`` 为空或缺失）：
      - 严格仅为仍在使用的旧版渠道合成虚拟渠道：``legacy_gemini_primary``、``legacy_gemini``、``legacy_zhipu``；
      - 绝不将废弃未使用的 ``napcat_ai_chat.cpa_*`` 复活为虚拟渠道。
    """
    if isinstance(raw_config, Mapping):
        raw_providers = raw_config.get("ai_providers")
    else:
        raw_providers = get_config().translation.ai_providers

    if isinstance(raw_providers, (list, tuple)) and len(raw_providers) > 0:
        resolved: list[ResolvedProvider] = []
        seen_ids: set[str] = set()
        for item in raw_providers:
            if not isinstance(item, Mapping):
                continue
            if item.get("enabled", True) is False:
                continue
            pid = str(item.get("id") or "").strip()
            if not pid or pid in seen_ids:
                continue
            preset = str(item.get("preset") or "custom").strip().lower() or "custom"
            preset_spec = PROVIDER_PRESETS.get(preset)
            protocol = str(
                item.get("protocol") or (preset_spec.default_protocol if preset_spec else "openai_chat")
            ).strip().lower()
            base_url = str(
                item.get("base_url") or (preset_spec.default_base_url if preset_spec else "")
            ).strip()
            if not base_url:
                continue

            auth_mode = str(item.get("auth_mode") or "api_key").strip().lower() or "api_key"
            if auth_mode == "none":
                if preset != "custom":
                    continue
                api_key = ""
                api_key_env = ""
            else:
                api_key_env = str(item.get("api_key_env") or "").strip() or _default_provider_api_key_env(pid)
                api_key = os.getenv(api_key_env, "").strip() if api_key_env else ""
                if not api_key:
                    continue

            name = str(item.get("name") or (preset_spec.name if preset_spec else pid)).strip() or pid
            models_endpoint = str(item.get("models_endpoint") or "").strip()
            chat_path = str(item.get("chat_path") or "").strip()
            raw_proxy = item.get("use_proxy")
            use_proxy = (
                ("true" if raw_proxy else "false")
                if isinstance(raw_proxy, bool)
                else (str(raw_proxy or "auto").strip().lower() or "auto")
            )
            raw_headers = item.get("extra_headers")
            extra_headers = (
                {
                    str(k): str(v)
                    for k, v in raw_headers.items()
                    if isinstance(k, str) and isinstance(v, str)
                }
                if isinstance(raw_headers, Mapping)
                else {}
            )

            seen_ids.add(pid)
            resolved.append(
                ResolvedProvider(
                    id=pid,
                    name=name,
                    preset=preset,
                    protocol=protocol,
                    base_url=base_url,
                    models_endpoint=models_endpoint,
                    auth_mode=auth_mode,
                    api_key=api_key,
                    api_key_env=api_key_env,
                    use_proxy=use_proxy,
                    extra_headers=extra_headers,
                    chat_path=chat_path,
                )
            )
        return resolved, False

    # Legacy virtual synthesis: strictly live legacy channels only (never legacy_cpa).
    legacy_providers: list[ResolvedProvider] = []
    primary_key = _read_legacy_secret(raw_config, "gemini_primary_api_key", "GEMINI_PRIMARY_API_KEY")
    if primary_key:
        legacy_providers.append(
            ResolvedProvider(
                id=_LEGACY_GEMINI_PRIMARY_ID,
                name="Google Gemini (Primary)",
                preset="gemini",
                protocol="gemini",
                base_url=_LEGACY_GEMINI_BASE_URL,
                models_endpoint="",
                auth_mode="api_key",
                api_key=primary_key,
                api_key_env="GEMINI_PRIMARY_API_KEY",
                use_proxy="auto",
                extra_headers={},
                chat_path="",
            )
        )

    gemini_key = _read_legacy_secret(raw_config, "gemini_api_key", "GEMINI_API_KEY")
    if gemini_key:
        legacy_providers.append(
            ResolvedProvider(
                id=_LEGACY_GEMINI_ID,
                name="Google Gemini",
                preset="gemini",
                protocol="gemini",
                base_url=_LEGACY_GEMINI_BASE_URL,
                models_endpoint="",
                auth_mode="api_key",
                api_key=gemini_key,
                api_key_env="GEMINI_API_KEY",
                use_proxy="auto",
                extra_headers={},
                chat_path="",
            )
        )

    zhipu_key = _read_legacy_secret(raw_config, "zhipu_api_key", "ZHIPU_API_KEY")
    if zhipu_key:
        legacy_providers.append(
            ResolvedProvider(
                id=_LEGACY_ZHIPU_ID,
                name="智谱 GLM (Legacy)",
                preset="glm",
                protocol="openai_chat",
                base_url=_LEGACY_ZHIPU_BASE_URL,
                models_endpoint="",
                auth_mode="api_key",
                api_key=zhipu_key,
                api_key_env="ZHIPU_API_KEY",
                use_proxy="auto",
                extra_headers={},
                chat_path="",
            )
        )

    return legacy_providers, True


def _enabled_route_entries(raw_entries: Any) -> list[Mapping[str, Any]]:
    if not isinstance(raw_entries, (list, tuple)):
        return []
    return [
        entry
        for entry in raw_entries
        if isinstance(entry, Mapping) and entry.get("enabled", True) is not False
    ]


def _build_explicit_candidates(
    entries: list[Mapping[str, Any]],
    provider_map: dict[str, ResolvedProvider],
    *,
    filter_fn: Any = None,
) -> list[RouteCandidate]:
    from src.translation.protocols import build_endpoint_url

    candidates: list[RouteCandidate] = []
    for entry in entries:
        pid = str(entry.get("provider_id") or "").strip()
        model = str(entry.get("model") or "").strip()
        if not pid or not model:
            continue
        prov = provider_map.get(pid)
        if prov is None or is_provider_auth_cooling(prov.id):
            continue
        if filter_fn is not None and not filter_fn(prov, model):
            continue
        thinking_raw = str(entry.get("thinking") or "auto").strip().lower()
        thinking = thinking_raw if thinking_raw in _VALID_THINKING_MODES else "auto"
        try:
            url = build_endpoint_url(prov, model, kind="chat")
        except ValueError:
            url = prov.base_url
        cooldown_key = f"{prov.id}:{model}"
        label = f"{prov.name}/{model}" if prov.name else cooldown_key
        legacy_dict = {
            "name": model,
            "url": url,
            "provider": prov.preset,
            "provider_id": prov.id,
            "protocol": prov.protocol,
            "api_key_tier": "default",
            "cooldown_key": cooldown_key,
            "thinking": thinking,
        }
        candidates.append(
            RouteCandidate(
                provider=prov,
                model=model,
                thinking=thinking,
                cooldown_key=cooldown_key,
                label=label,
                legacy_dict=legacy_dict,
            )
        )
    return candidates


def _make_legacy_candidate(
    prov: ResolvedProvider,
    raw_model: Mapping[str, Any],
    *,
    legacy_provider_tag: str,
    api_key_tier: str,
    legacy_cooldown_key: str,
) -> RouteCandidate:
    name = str(raw_model.get("name") or "").strip()
    cooldown_key = f"{prov.id}:{name}"
    label = f"{prov.name}/{name}" if prov.name else cooldown_key
    legacy_dict = {
        **raw_model,
        "name": name,
        "provider": legacy_provider_tag,
        "provider_id": prov.id,
        "protocol": prov.protocol,
        "api_key_tier": api_key_tier,
        "cooldown_key": legacy_cooldown_key,
        "thinking": "auto",
    }
    return RouteCandidate(
        provider=prov,
        model=name,
        thinking="auto",
        cooldown_key=cooldown_key,
        label=label,
        legacy_dict=legacy_dict,
    )


def _build_legacy_translation_candidates(
    provider_map: dict[str, ResolvedProvider],
    *,
    for_blog: bool,
) -> list[RouteCandidate]:
    candidates: list[RouteCandidate] = []

    t_cfg = get_config().translation
    primary_prov = provider_map.get(_LEGACY_GEMINI_PRIMARY_ID)
    if primary_prov is not None and not is_provider_auth_cooling(_LEGACY_GEMINI_PRIMARY_ID):
        if for_blog:
            primary_models = (
                t_cfg.gemini_primary_blog_models
                or t_cfg.gemini_primary_models
                or ()
            )
        else:
            primary_models = t_cfg.gemini_primary_models or ()
        for m in primary_models:
            if not isinstance(m, Mapping):
                continue
            name = str(m.get("name") or "").strip()
            if not name:
                continue
            candidates.append(
                _make_legacy_candidate(
                    primary_prov,
                    m,
                    legacy_provider_tag="gemini",
                    api_key_tier="primary",
                    legacy_cooldown_key=f"primary:{name}",
                )
            )

    if for_blog:
        models = t_cfg.gemini_blog_models or ()
        if not models:
            # 兼容：若用户未显式配置 GEMINI_BLOG_MODELS，从 GEMINI_MODELS 提取并按质量重排
            raw_models = t_cfg.gemini_models or ()
            models = tuple(sorted(
                raw_models,
                key=lambda m: _BLOG_QUALITY_PRIORITY.get(str(m.get("name", "")).lower(), 999),
            ))
    else:
        models = t_cfg.gemini_models or ()

    gemini_prov = provider_map.get(_LEGACY_GEMINI_ID)
    zhipu_prov = provider_map.get(_LEGACY_ZHIPU_ID)
    gemini_cooling = is_provider_auth_cooling(_LEGACY_GEMINI_ID)
    zhipu_cooling = is_provider_auth_cooling(_LEGACY_ZHIPU_ID)

    for m in models:
        if not isinstance(m, Mapping):
            continue
        name = str(m.get("name") or "").strip()
        if not name:
            continue
        url = str(m.get("url") or "")
        provider_tag = str(m.get("provider") or "")
        if not provider_tag:
            if "bigmodel.cn" in url or name.lower().startswith("glm"):
                provider_tag = "zhipu"
            else:
                provider_tag = "gemini"

        if provider_tag == "zhipu" and zhipu_prov is not None and not zhipu_cooling:
            candidates.append(
                _make_legacy_candidate(
                    zhipu_prov,
                    m,
                    legacy_provider_tag="zhipu",
                    api_key_tier="default",
                    legacy_cooldown_key=name,
                )
            )
        elif provider_tag == "gemini" and gemini_prov is not None and not gemini_cooling:
            candidates.append(
                _make_legacy_candidate(
                    gemini_prov,
                    m,
                    legacy_provider_tag="gemini",
                    api_key_tier="default",
                    legacy_cooldown_key=name,
                )
            )

    return candidates


def _dedupe_candidates(candidates: list[RouteCandidate]) -> list[RouteCandidate]:
    seen: set[tuple[str, str]] = set()
    out: list[RouteCandidate] = []
    for cand in candidates:
        key = (cand.provider.id, cand.model)
        if key in seen:
            continue
        seen.add(key)
        out.append(cand)
    return out


def _is_candidate_cooling(cand: RouteCandidate) -> bool:
    if is_model_cooling(cand.cooldown_key):
        return True
    legacy_ck = str(cand.legacy_dict.get("cooldown_key") or "")
    if legacy_ck and legacy_ck != cand.cooldown_key and is_model_cooling(legacy_ck):
        return True
    return False


def _resolve_scenario_candidates_unsorted(scenario: str) -> list[RouteCandidate]:
    norm = "message" if scenario == "default" else str(scenario or "message").strip().lower()
    if norm not in _VALID_SCENARIOS:
        return []

    active_providers, is_legacy = resolve_providers()
    provider_map = {p.id: p for p in active_providers}

    if not is_legacy:
        raw_routes = get_config().translation.ai_routes
        routes_cfg = raw_routes if isinstance(raw_routes, Mapping) else {}

        if norm == "message":
            return _build_explicit_candidates(_enabled_route_entries(routes_cfg.get("message")), provider_map)

        if norm == "blog":
            entries = _enabled_route_entries(routes_cfg.get("blog")) or _enabled_route_entries(
                routes_cfg.get("message")
            )
            return _build_explicit_candidates(entries, provider_map)

        if norm == "chat":
            chat_entries = _enabled_route_entries(routes_cfg.get("chat"))
            if chat_entries:
                return _build_explicit_candidates(chat_entries, provider_map)
            return _build_explicit_candidates(
                _enabled_route_entries(routes_cfg.get("message")),
                provider_map,
                filter_fn=lambda _p, m: _is_chat_capable_model(m),
            )

        if norm == "voice":
            from src.translation.protocols import supports_voice_provider

            voice_entries = _enabled_route_entries(routes_cfg.get("voice"))
            if voice_entries:
                explicit_voice = _build_explicit_candidates(
                    voice_entries,
                    provider_map,
                    filter_fn=lambda p, _m: supports_voice_provider(p),
                )
                if explicit_voice:
                    return explicit_voice
            from_msg = _build_explicit_candidates(
                _enabled_route_entries(routes_cfg.get("message")),
                provider_map,
                filter_fn=lambda p, _m: supports_voice_provider(p),
            )
            from_blog = _build_explicit_candidates(
                _enabled_route_entries(routes_cfg.get("blog")),
                provider_map,
                filter_fn=lambda p, _m: supports_voice_provider(p),
            )
            return _dedupe_candidates(from_msg + from_blog)

        # norm == "tagging": explicit mode requires explicit tagging routes
        tag_entries = _enabled_route_entries(routes_cfg.get("tagging"))
        return _build_explicit_candidates(tag_entries, provider_map)

    # Legacy mode
    if norm == "message":
        return _build_legacy_translation_candidates(provider_map, for_blog=False)

    if norm == "blog":
        return _build_legacy_translation_candidates(provider_map, for_blog=True)

    if norm == "chat":
        cands = [
            c
            for c in _build_legacy_translation_candidates(provider_map, for_blog=False)
            if _is_chat_capable_model(c.model)
        ]
        primary_prov = provider_map.get(_LEGACY_GEMINI_PRIMARY_ID)
        if primary_prov is not None and not is_provider_auth_cooling(_LEGACY_GEMINI_PRIMARY_ID):
            if not any(c.provider.id == _LEGACY_GEMINI_PRIMARY_ID for c in cands):
                fallback_primary = [
                    _make_legacy_candidate(
                        primary_prov,
                        m,
                        legacy_provider_tag="gemini",
                        api_key_tier="primary",
                        legacy_cooldown_key=f"primary:{m['name']}",
                    )
                    for m in _DEFAULT_CHAT_PRIMARY_MODELS
                ]
                cands = fallback_primary + cands
        return cands

    if norm == "voice":
        msg_gemini = [
            c
            for c in _build_legacy_translation_candidates(provider_map, for_blog=False)
            if c.provider.protocol == "gemini"
        ]
        blog_gemini = [
            c
            for c in _build_legacy_translation_candidates(provider_map, for_blog=True)
            if c.provider.protocol == "gemini"
        ]
        return _dedupe_candidates(msg_gemini + blog_gemini)

    # norm == "tagging" in legacy mode
    tag_prov: ResolvedProvider | None = None
    tier = "default"
    if _LEGACY_GEMINI_ID in provider_map and not is_provider_auth_cooling(_LEGACY_GEMINI_ID):
        tag_prov = provider_map[_LEGACY_GEMINI_ID]
    elif _LEGACY_GEMINI_PRIMARY_ID in provider_map and not is_provider_auth_cooling(_LEGACY_GEMINI_PRIMARY_ID):
        tag_prov = provider_map[_LEGACY_GEMINI_PRIMARY_ID]
        tier = "primary"
    if tag_prov is None:
        return []
    tag_models = get_config().translation.gemini_tag_models or ()
    cands = []
    for m in tag_models:
        if not isinstance(m, Mapping):
            continue
        name = str(m.get("name") or "").strip()
        if not name:
            continue
        legacy_ck = f"primary:{name}" if tier == "primary" else name
        cands.append(
            _make_legacy_candidate(
                tag_prov,
                m,
                legacy_provider_tag="gemini",
                api_key_tier=tier,
                legacy_cooldown_key=legacy_ck,
            )
        )
    return cands


def resolve_scenario_routes(scenario: str) -> list[RouteCandidate]:
    """解析指定场景（``message``/``blog``/``chat``/``tagging``/``voice``）的有序健康优先候选路由。

    - 处于鉴权冷却期的渠道会被完全过滤（跳过其下全部模型）；
    - 处于临时模型冷却期（429/5xx/超时）的模型会降级至健康模型之后；
    - 若剩余候选全部处于临时模型冷却期，仍按原优先级放行兜底。
    """
    candidates = _resolve_scenario_candidates_unsorted(scenario)
    if not candidates:
        return []
    healthy = [c for c in candidates if not _is_candidate_cooling(c)]
    cooling = [c for c in candidates if _is_candidate_cooling(c)]
    if healthy:
        return healthy + cooling
    return candidates


def _get_active_models(scenario: str = "default") -> list[dict]:
    """获取当前已配置有效 API Key 的可用模型列表（支持多渠道统一路由与旧版 Gemini/智谱自动兼容）。

    支持 scenario 参数区分场景：
      - "blog": 博客长篇翻译场景，质量与语境还原优先（Quality First）；
      - "message" / "default": 消息短文本推送场景，速度与配额保活优先（Speed First）。
    """
    return [c.legacy_dict for c in _resolve_scenario_candidates_unsorted(scenario)]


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
    """返回 AI 拟人群聊统一调度候选模型序列（支持显式多渠道路由与旧版主备回退）。"""
    _, is_legacy = resolve_providers()
    if not is_legacy:
        return [c.legacy_dict for c in resolve_scenario_routes("chat")]

    candidates = [m for m in _get_ordered_models(scenario="message") if _is_chat_capable_model(m.get("name", ""))]
    has_primary_gemini = bool(get_config().translation.gemini_primary_api_key)
    if has_primary_gemini and not is_primary_key_cooling():
        has_primary_in_list = any(m.get("api_key_tier") == "primary" for m in candidates)
        if not has_primary_in_list:
            fallback_primary = [
                {
                    **m,
                    "provider": "gemini",
                    "provider_id": _LEGACY_GEMINI_PRIMARY_ID,
                    "protocol": "gemini",
                    "api_key_tier": "primary",
                    "cooldown_key": f"primary:{m['name']}",
                }
                for m in _DEFAULT_CHAT_PRIMARY_MODELS
            ]
            candidates = fallback_primary + candidates
    return candidates


_model_cooldowns: dict[str, float] = {}  # model_name or provider_id:model -> cooldown_until_monotonic
_model_cooldown_reasons: dict[str, str] = {}  # model_name or provider_id:model -> human-readable reason
_model_failure_strikes: dict[str, int] = {}  # model_name or provider_id:model -> consecutive transient failure count


def mark_model_cooldown(model_name: str, seconds: float = 60.0, reason: str = "") -> None:
    """将暂时异常（如 HTTP 429 限流、503 过载、404 模型不可用或超时）的模型置入冷却期（连续瞬态失败阶梯退避）。"""
    if not model_name:
        return
    effective_seconds = max(1.0, float(seconds))
    reason_text = (reason or "请求受阻").strip()
    if "404" in reason_text and effective_seconds <= 120.0:
        effective_seconds = _MODEL_404_COOLDOWN_SECONDS
    elif ("零配额" in reason_text or "limit: 0" in reason_text.lower()) and effective_seconds <= 120.0:
        effective_seconds = _MODEL_ZERO_QUOTA_COOLDOWN_SECONDS
    else:
        strikes = _model_failure_strikes.get(model_name, 0) + 1
        _model_failure_strikes[model_name] = strikes
        cap = max(effective_seconds, _MODEL_TRANSIENT_COOLDOWN_CAP_SECONDS)
        effective_seconds = min(effective_seconds * (2 ** (strikes - 1)), cap)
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
    _model_failure_strikes.pop(model_name, None)


def get_translator_cooldown_snapshot() -> dict:
    """返回翻译主 Key 与各模型的当前冷却状态快照（只读、自动剔除已过期项）。"""
    now = time.monotonic()
    primary_rem = primary_key_cooldown_remaining()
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
    primary_reason = (
        _primary_key_cooldown_reason
        or _provider_auth_cooldown_reasons.get(_LEGACY_GEMINI_PRIMARY_ID, "")
    )
    return {
        "primary_key_cooling": primary_rem > 0.0,
        "primary_key_remaining_seconds": int(primary_rem + 0.999) if primary_rem > 0.0 else 0,
        "primary_key_reason": primary_reason if primary_rem > 0.0 else "",
        "models": models,
    }


def _is_model_dict_cooling(model: dict[str, Any]) -> bool:
    primary_key = str(model.get("cooldown_key") or model.get("name", ""))
    if primary_key and is_model_cooling(primary_key):
        return True
    pid = str(model.get("provider_id") or "")
    name = str(model.get("name") or "")
    if pid and name:
        scoped = f"{pid}:{name}"
        if scoped != primary_key and is_model_cooling(scoped):
            return True
    return False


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
    healthy = [m for m in models if not _is_model_dict_cooling(m)]
    cooling = [m for m in models if _is_model_dict_cooling(m)]
    if healthy:
        return healthy + cooling
    return models


def _get_round_robin_models(scenario: str = "default") -> list[dict]:
    """向后兼容别名：返回当前经过场景、健康与优先级排序的模型尝试序列。"""
    return _get_ordered_models(scenario=scenario)


def _on_config_reloaded() -> None:
    """配置热重载后清零主 Key、模型与渠道冷却状态。"""
    t_mod = sys.modules.get("src.translator")
    target = t_mod if t_mod is not None else sys.modules[__name__]
    for fn_name in (
        "clear_primary_key_cooldown",
        "clear_all_model_cooldowns",
        "clear_provider_auth_cooldown",
    ):
        fn = getattr(target, fn_name, None)
        if callable(fn):
            fn()


register_reload_hook(_on_config_reloaded)
