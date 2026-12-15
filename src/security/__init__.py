"""
src/security/__init__.py — 访客 IP 安全防护与访问分析运行时配置与生命周期入口

提供线程安全的强类型配置 dataclass、热重载同步接口，以及安全子系统的
初始化/关闭生命周期入口（具体存储、限流、自动封禁与告警模块将在后续任务接入）。
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
import sys
import threading
from typing import Any

from src.config.store import get_config, register_reload_hook

DEFAULT_TRUSTED_PROXIES: tuple[str, ...] = (
    "127.0.0.0/8",
    "::1/128",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "fc00::/7",
    "fe80::/10",
)

VALID_HEADER_MODES: frozenset[str] = frozenset({
    "auto",
    "x_forwarded_for",
    "x_real_ip",
    "cf_connecting_ip",
})

VALID_WAF_MODES: frozenset[str] = frozenset({"block", "observe"})

_SECURITY_TOP_KEYS: frozenset[str] = frozenset({
    "enabled",
    "analytics_enabled",
    "ip_resolution",
    "rate_limit",
    "auto_ban",
    "retention",
    "alerts",
    "waf",
    "geo_block",
    "daily_summary_stats",
})


@dataclass(frozen=True)
class IPResolutionSettings:
    """客户端真实 IP 解析策略配置。"""

    header_mode: str = "auto"
    trusted_proxies: tuple[str, ...] = DEFAULT_TRUSTED_PROXIES
    trusted_hops: int = 1
    proxy_secret_header: str = "X-Proxy-Secret"
    trust_cf_header: bool = False


@dataclass(frozen=True)
class RateLimitSettings:
    """请求速率限制配置。"""

    enabled: bool = True
    api_per_minute: int = 240
    auth_per_minute: int = 20


@dataclass(frozen=True)
class AutoBanSettings:
    """扫描/探测自动封禁阈值配置。"""

    enabled: bool = True
    scan_window_seconds: int = 120
    scan_threshold: int = 30
    probe_window_seconds: int = 300
    probe_threshold: int = 5
    ban_seconds: int = 1800


@dataclass(frozen=True)
class RetentionSettings:
    """访问明细留存策略配置。"""

    detail_days: int = 30
    max_detail_rows: int = 500000


@dataclass(frozen=True)
class AlertSettings:
    """安全事件告警配置。"""

    enabled: bool = True
    on_auto_ban: bool = True
    on_admin_new_ip: bool = True
    cooldown_seconds: int = 1800


@dataclass(frozen=True)
class WafSettings:
    """前置轻量 WAF 规则配置。"""

    enabled: bool = True
    mode: str = "block"
    auto_ban_on_hit: bool = True
    ban_threshold: int = 1
    ban_seconds: int = 1800
    block_scanner_ua: bool = True


@dataclass(frozen=True)
class GeoBlockSettings:
    """按国家 / 地区封禁策略配置（基于离线 GeoIP）。"""

    enabled: bool = False
    blocked_countries: tuple[str, ...] = ()
    exempt_authenticated: bool = True


@dataclass(frozen=True)
class SecuritySettings:
    """访客 IP 安全与访问分析完整运行时配置。"""

    enabled: bool = True
    analytics_enabled: bool = True
    ip_resolution: IPResolutionSettings = field(default_factory=IPResolutionSettings)
    rate_limit: RateLimitSettings = field(default_factory=RateLimitSettings)
    auto_ban: AutoBanSettings = field(default_factory=AutoBanSettings)
    retention: RetentionSettings = field(default_factory=RetentionSettings)
    alerts: AlertSettings = field(default_factory=AlertSettings)
    waf: WafSettings = field(default_factory=WafSettings)
    geo_block: GeoBlockSettings = field(default_factory=GeoBlockSettings)
    daily_summary_stats: bool = True


_lock = threading.RLock()
_settings: SecuritySettings | None = None
_db_path: Path | None = None


def _as_bool(mapping: Mapping[str, Any], key: str, default: bool) -> bool:
    val = mapping.get(key, default)
    return val if isinstance(val, bool) else default


def _as_int(mapping: Mapping[str, Any], key: str, default: int, *, minimum: int = 0) -> int:
    val = mapping.get(key, default)
    if isinstance(val, int) and not isinstance(val, bool) and val >= minimum:
        return val
    return default


def _as_str(mapping: Mapping[str, Any], key: str, default: str) -> str:
    val = mapping.get(key, default)
    if isinstance(val, str) and val.strip():
        return val.strip()
    return default


def _as_dict(mapping: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    val = mapping.get(key)
    return val if isinstance(val, Mapping) else {}


def _build_security_settings(sec: Mapping[str, Any]) -> SecuritySettings:
    ip_raw = _as_dict(sec, "ip_resolution")
    mode = _as_str(ip_raw, "header_mode", "auto")
    if mode not in VALID_HEADER_MODES:
        mode = "auto"

    if "trusted_proxies" in ip_raw and isinstance(ip_raw["trusted_proxies"], (list, tuple)):
        trusted_proxies = tuple(
            str(item).strip() for item in ip_raw["trusted_proxies"] if str(item).strip()
        )
    else:
        trusted_proxies = DEFAULT_TRUSTED_PROXIES

    ip_resolution = IPResolutionSettings(
        header_mode=mode,
        trusted_proxies=trusted_proxies,
        trusted_hops=_as_int(ip_raw, "trusted_hops", 1, minimum=1),
        proxy_secret_header=_as_str(ip_raw, "proxy_secret_header", "X-Proxy-Secret"),
        trust_cf_header=_as_bool(ip_raw, "trust_cf_header", False),
    )

    rl_raw = _as_dict(sec, "rate_limit")
    rate_limit = RateLimitSettings(
        enabled=_as_bool(rl_raw, "enabled", True),
        api_per_minute=_as_int(rl_raw, "api_per_minute", 240, minimum=1),
        auth_per_minute=_as_int(rl_raw, "auth_per_minute", 20, minimum=1),
    )

    ban_raw = _as_dict(sec, "auto_ban")
    auto_ban = AutoBanSettings(
        enabled=_as_bool(ban_raw, "enabled", True),
        scan_window_seconds=_as_int(ban_raw, "scan_window_seconds", 120, minimum=1),
        scan_threshold=_as_int(ban_raw, "scan_threshold", 30, minimum=1),
        probe_window_seconds=_as_int(ban_raw, "probe_window_seconds", 300, minimum=1),
        probe_threshold=_as_int(ban_raw, "probe_threshold", 5, minimum=1),
        ban_seconds=_as_int(ban_raw, "ban_seconds", 1800, minimum=1),
    )

    ret_raw = _as_dict(sec, "retention")
    retention = RetentionSettings(
        detail_days=_as_int(ret_raw, "detail_days", 30, minimum=1),
        max_detail_rows=_as_int(ret_raw, "max_detail_rows", 500000, minimum=1),
    )

    alert_raw = _as_dict(sec, "alerts")
    alerts = AlertSettings(
        enabled=_as_bool(alert_raw, "enabled", True),
        on_auto_ban=_as_bool(alert_raw, "on_auto_ban", True),
        on_admin_new_ip=_as_bool(alert_raw, "on_admin_new_ip", True),
        cooldown_seconds=_as_int(alert_raw, "cooldown_seconds", 1800, minimum=0),
    )

    waf_raw = _as_dict(sec, "waf")
    waf_mode = _as_str(waf_raw, "mode", "block").lower()
    if waf_mode not in VALID_WAF_MODES:
        waf_mode = "block"
    waf = WafSettings(
        enabled=_as_bool(waf_raw, "enabled", True),
        mode=waf_mode,
        auto_ban_on_hit=_as_bool(waf_raw, "auto_ban_on_hit", True),
        ban_threshold=_as_int(waf_raw, "ban_threshold", 1, minimum=1),
        ban_seconds=_as_int(waf_raw, "ban_seconds", 1800, minimum=1),
        block_scanner_ua=_as_bool(waf_raw, "block_scanner_ua", True),
    )

    geo_raw = _as_dict(sec, "geo_block")
    raw_countries = geo_raw.get("blocked_countries")
    countries: list[str] = []
    seen_countries: set[str] = set()
    if isinstance(raw_countries, (list, tuple)):
        for item in raw_countries:
            code = str(item or "").strip().upper()
            if len(code) == 2 and code.isascii() and code.isalpha() and code not in seen_countries:
                seen_countries.add(code)
                countries.append(code)
    geo_block = GeoBlockSettings(
        enabled=_as_bool(geo_raw, "enabled", False),
        blocked_countries=tuple(countries),
        exempt_authenticated=_as_bool(geo_raw, "exempt_authenticated", True),
    )

    return SecuritySettings(
        enabled=_as_bool(sec, "enabled", True),
        analytics_enabled=_as_bool(sec, "analytics_enabled", True),
        ip_resolution=ip_resolution,
        rate_limit=rate_limit,
        auto_ban=auto_ban,
        retention=retention,
        alerts=alerts,
        waf=waf,
        geo_block=geo_block,
        daily_summary_stats=_as_bool(sec, "daily_summary_stats", True),
    )


def _extract_security_dict(raw: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if raw is None:
        sec = get_config().security.security
        return sec if isinstance(sec, Mapping) else {}
    if not isinstance(raw, Mapping):
        return {}
    if "security" in raw:
        nested = raw.get("security")
        return nested if isinstance(nested, Mapping) else {}
    if any(key in raw for key in _SECURITY_TOP_KEYS):
        return raw
    return {}


def get_security_settings() -> SecuritySettings:
    """获取当前访客 IP 安全与访问分析运行时配置快照（线程安全）。"""
    with _lock:
        if _settings is None:
            return reload_security_config(None)
        return _settings


def _notify_limiter_if_loaded() -> None:
    limiter_mod = sys.modules.get("src.security.limiter")
    if limiter_mod is not None:
        cb = getattr(limiter_mod, "on_security_config_reloaded", None)
        if callable(cb):
            cb()


def reload_security_config(raw: Mapping[str, Any] | None = None) -> SecuritySettings:
    """重新加载安全配置（线程安全）；raw 为 None 时从 ConfigStore 同步。"""
    global _settings
    sec = _extract_security_dict(raw)
    built = _build_security_settings(sec)
    with _lock:
        _settings = built
        result = _settings
    _notify_limiter_if_loaded()
    return result


def _on_config_reloaded() -> None:
    reload_security_config(None)


register_reload_hook(_on_config_reloaded)


def init_security(db_path: Path | None = None) -> None:
    """初始化安全子系统：加载配置、预热存储与拦截引擎，并启动异步访问采集器。"""
    global _db_path
    with _lock:
        _db_path = Path(db_path) if db_path is not None else None
        reload_security_config(None)
    from src.security.collector import get_collector
    from src.security.limiter import get_enforcer
    from src.security.store import get_store

    get_store(_db_path)
    get_enforcer()
    get_collector().start()


def shutdown_security(timeout: float = 3.0) -> None:
    """安全关闭安全子系统后台写入任务并排空队列中的访问事件。"""
    if "src.security.collector" in sys.modules:
        from src.security.collector import get_collector

        get_collector().shutdown(timeout=timeout)


__all__ = [
    "AlertSettings",
    "AutoBanSettings",
    "DEFAULT_TRUSTED_PROXIES",
    "IPResolutionSettings",
    "RateLimitSettings",
    "RetentionSettings",
    "SecuritySettings",
    "VALID_HEADER_MODES",
    "get_security_settings",
    "init_security",
    "reload_security_config",
    "shutdown_security",
]
