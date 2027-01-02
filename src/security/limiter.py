"""
src/security/limiter.py — 安全拦截引擎（IP 黑白名单、滑动窗口限流与扫描自动封禁）

实现 Spec §5.2.3 & §5.2.4：
  - 基于 ``SecurityStore.load_enforcement_snapshot()`` 的内存 CIDR 白/黑名单与自动封禁缓存；
  - 回环地址（``127.0.0.1`` / ``::1`` / ``127.0.0.0/8``）与白名单短路放行，永不自动封禁；
  - 环境变量 ``SECURITY_DISABLE_ENFORCEMENT=1`` 或 ``security.enabled=False`` 紧急旁路；
  - 路由分级滑动窗口限流（认证路由默认 20/min，通用 ``/api/*`` 默认 240/min，跳过健康检查/SSE/静态资源）；
  - 未认证 404/401 扫描与高危路径探测自动封禁，同步写入 ``auto_bans`` 与 ``logs/audit.jsonl``。
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import ipaddress
import math
import os
from pathlib import Path
import threading
import time
from typing import Any

from src.audit import record_event
from src.security import get_security_settings
from src.security.geoip import lookup_ip
from src.security.store import SecurityStore, get_store
from src.security.waf import inspect_request, is_sensitive_probe_path

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network

_TRUTHY_ENV = frozenset({"1", "true", "yes", "on"})
_RATE_WINDOW_SECONDS = 60.0
_MAX_TRACKED_KEYS = 10000

_AUTH_RATE_LIMIT_PATHS = frozenset({
    "/api/auth/login",
    "/api/auth/refresh",
    "/api/auth/token-session",
})


@dataclass(frozen=True)
class EnforcementDecision:
    """请求准入判定结果。"""

    allowed: bool
    status_code: int = 200
    reason: str = ""
    retry_after: int = 0


def _parse_ip(raw_ip: str) -> tuple[IPAddress | None, str]:
    text = str(raw_ip or "").strip()
    if not text or text == "?":
        return None, "?"
    try:
        ip_obj = ipaddress.ip_address(text)
    except ValueError:
        return None, text
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return ip_obj, str(ip_obj)


def _compile_network(cidr_or_ip: str) -> IPNetwork | None:
    text = str(cidr_or_ip or "").strip()
    if not text:
        return None
    try:
        net = ipaddress.ip_network(text, strict=False)
    except ValueError:
        return None
    if (
        isinstance(net, ipaddress.IPv6Network)
        and net.prefixlen >= 96
        and net.network_address.ipv4_mapped is not None
    ):
        net = ipaddress.IPv4Network(
            (net.network_address.ipv4_mapped, net.prefixlen - 96),
            strict=False,
        )
    return net


def _clean_path(path: str) -> str:
    return str(path or "/").split("?", 1)[0] or "/"


_RATE_LIMIT_SKIP_EXACT_OR_SUBPATH = (
    "/api/health",
    "/api/logs/stream",
    "/api/archive/avatar",
    "/api/archive/blogs/card_file",
)

_RATE_LIMIT_SKIP_PREFIXES = (
    "/api/archive/media/",
    "/api/archive/blog_media/",
    "/api/social/media/",
    "/api/social/preview_media/",
    "/assets/",
    "/themes/",
    "/static/",
    "/favicon",
)


def _is_rate_limit_skipped(clean_path: str) -> bool:
    for base in _RATE_LIMIT_SKIP_EXACT_OR_SUBPATH:
        if clean_path == base or clean_path.startswith(base + "/"):
            return True
    return clean_path.startswith(_RATE_LIMIT_SKIP_PREFIXES)


def _is_private_or_link_local(ip_obj: IPAddress | None) -> bool:
    if ip_obj is None:
        return False
    return bool(ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_private)


def is_probe_path(path: str) -> bool:
    """判断路径是否属于常见扫描器高危探测路径（如 ``/.env``、``/.git/``、``/wp-login.php``）。"""
    return is_sensitive_probe_path(path)


def _evict_expired(dq: deque[float], cutoff: float) -> None:
    while dq and dq[0] <= cutoff:
        dq.popleft()


def _prune_tracker(mapping: dict[Any, deque[float]], cutoff: float) -> None:
    if len(mapping) < _MAX_TRACKED_KEYS:
        return
    stale_keys = []
    for key, dq in mapping.items():
        _evict_expired(dq, cutoff)
        if not dq:
            stale_keys.append(key)
    for key in stale_keys:
        mapping.pop(key, None)
    while len(mapping) >= _MAX_TRACKED_KEYS:
        mapping.pop(next(iter(mapping)))


class SecurityEnforcer:
    """线程安全的请求安全拦截与自动封禁引擎。"""

    def __init__(self, store: SecurityStore | None = None) -> None:
        self._explicit_store = store is not None
        self._bound_store: SecurityStore | None = store
        self._lock = threading.RLock()
        self._allow_rules: list[tuple[IPNetwork, float | None]] = []
        self._block_rules: list[tuple[IPNetwork, float | None]] = []
        self._auto_bans: dict[str, float] = {}
        self._rate_windows: dict[tuple[str, str], deque[float]] = {}
        self._scan_windows: dict[str, deque[float]] = {}
        self._probe_windows: dict[str, deque[float]] = {}
        self._waf_windows: dict[str, deque[float]] = {}
        self.reload_rules()

    def _get_store(self) -> SecurityStore:
        if self._explicit_store and self._bound_store is not None:
            return self._bound_store
        return get_store()

    def reload_rules(self) -> None:
        """从存储底座重新加载有效黑白名单 CIDR 与自动封禁表。"""
        rules, bans = self._get_store().load_enforcement_snapshot()
        allow_list: list[tuple[IPNetwork, float | None]] = []
        block_list: list[tuple[IPNetwork, float | None]] = []
        for rule in rules:
            net = _compile_network(str(rule.get("cidr_or_ip") or ""))
            if net is None:
                continue
            exp_raw = rule.get("expires_at")
            exp = float(exp_raw) if exp_raw is not None else None
            action = str(rule.get("action") or "").strip().lower()
            if action == "allow":
                allow_list.append((net, exp))
            elif action == "block":
                block_list.append((net, exp))

        ban_map: dict[str, float] = {}
        for raw_ip, ban_info in bans.items():
            _, norm_ip = _parse_ip(raw_ip)
            ban_map[norm_ip] = float(ban_info["expires_at"])

        with self._lock:
            self._allow_rules = allow_list
            self._block_rules = block_list
            self._auto_bans = ban_map

    def is_enforcement_disabled(self) -> bool:
        """检查是否启用环境变量旁路或全局关闭安全拦截。"""
        env_raw = os.getenv("SECURITY_DISABLE_ENFORCEMENT", "").strip().lower()
        if env_raw in _TRUTHY_ENV:
            return True
        return not get_security_settings().enabled

    def _matches_rules(
        self,
        rules: list[tuple[IPNetwork, float | None]],
        ip_obj: IPAddress | None,
        now_ts: float,
    ) -> bool:
        if ip_obj is None:
            return False
        for net, exp in rules:
            if exp is not None and exp <= now_ts:
                continue
            if ip_obj in net:
                return True
        return False

    def is_allowlisted(self, ip: str, *, now: float | None = None) -> bool:
        """判断 ``ip`` 是否命中配置中的有效白名单 CIDR。"""
        now_ts = time.time() if now is None else float(now)
        ip_obj, _ = _parse_ip(ip)
        with self._lock:
            return self._matches_rules(self._allow_rules, ip_obj, now_ts)

    def _record_waf_hit_locked(
        self,
        norm_ip: str,
        now_ts: float,
        threshold: int,
        ban_seconds: int,
    ) -> float | None:
        """在持有 ``self._lock`` 时累计 WAF 命中次数，达到阈值则写入内存封禁表并返回过期时间。"""
        window_seconds = 300.0
        cutoff = now_ts - window_seconds
        dq = self._waf_windows.get(norm_ip)
        if dq is None:
            _prune_tracker(self._waf_windows, cutoff)
            dq = deque()
            self._waf_windows[norm_ip] = dq
        else:
            _evict_expired(dq, cutoff)
        dq.append(now_ts)
        if len(dq) >= max(1, int(threshold)):
            expires_at = now_ts + float(max(1, int(ban_seconds)))
            self._auto_bans[norm_ip] = expires_at
            self._waf_windows.pop(norm_ip, None)
            self._probe_windows.pop(norm_ip, None)
            self._scan_windows.pop(norm_ip, None)
            return expires_at
        return None

    def _evaluate_access_gate_locked(
        self,
        ip_obj: IPAddress | None,
        norm_ip: str,
        clean: str,
        now_ts: float,
    ) -> tuple[bool, EnforcementDecision | None, tuple[str, str, str, dict[str, Any]] | None]:
        """在持有 ``self._lock`` 时先评估白名单/黑名单/生效中自动封禁。"""
        if self._matches_rules(self._allow_rules, ip_obj, now_ts):
            return True, EnforcementDecision(allowed=True), None

        if self._matches_rules(self._block_rules, ip_obj, now_ts):
            return (
                False,
                EnforcementDecision(allowed=False, status_code=403, reason="blocklist"),
                ("security.ip_blocked", "blocked", clean, {"reason": "blocklist"}),
            )

        ban_exp = self._auto_bans.get(norm_ip)
        if ban_exp is not None:
            if ban_exp > now_ts:
                return (
                    False,
                    EnforcementDecision(allowed=False, status_code=403, reason="auto_ban"),
                    ("security.ip_blocked", "blocked", clean, {"reason": "auto_ban"}),
                )
            self._auto_bans.pop(norm_ip, None)

        return False, None, None

    def _evaluate_rate_limit_locked(
        self,
        norm_ip: str,
        clean: str,
        now_ts: float,
    ) -> tuple[EnforcementDecision, tuple[str, str, str, dict[str, Any]] | None]:
        """在持有 ``self._lock`` 时评估分级频率限流并返回待落盘审计载荷。"""
        rl_cfg = get_security_settings().rate_limit
        if not rl_cfg.enabled or _is_rate_limit_skipped(clean):
            return EnforcementDecision(allowed=True), None

        if clean in _AUTH_RATE_LIMIT_PATHS:
            bucket = "auth"
            limit = max(1, int(rl_cfg.auth_per_minute))
        elif clean.startswith("/api/"):
            bucket = "api"
            limit = max(1, int(rl_cfg.api_per_minute))
        else:
            return EnforcementDecision(allowed=True), None

        cutoff = now_ts - _RATE_WINDOW_SECONDS
        key = (norm_ip, bucket)
        dq = self._rate_windows.get(key)
        if dq is None:
            _prune_tracker(self._rate_windows, cutoff)
            dq = deque()
            self._rate_windows[key] = dq
        else:
            _evict_expired(dq, cutoff)

        if len(dq) >= limit:
            retry_after = max(1, math.ceil((dq[0] + _RATE_WINDOW_SECONDS) - now_ts))
            return (
                EnforcementDecision(
                    allowed=False,
                    status_code=429,
                    reason="rate_limit",
                    retry_after=retry_after,
                ),
                (
                    "security.rate_limited",
                    "blocked",
                    clean,
                    {"bucket": bucket, "limit": limit, "retry_after": retry_after},
                ),
            )

        dq.append(now_ts)
        return EnforcementDecision(allowed=True), None

    def _emit_audit_event(
        self,
        pending_audit: tuple[str, str, str, dict[str, Any]] | None,
        norm_ip: str,
    ) -> None:
        if pending_audit is None:
            return
        event_name, outcome, target, details = pending_audit
        record_event(
            event_name,
            outcome=outcome,
            source_ip=norm_ip,
            target=target,
            details=details,
        )

    def check_request(
        self,
        ip: str,
        path: str,
        *,
        query_string: str = "",
        user_agent: str = "",
        is_authenticated: bool = False,
        is_allowlisted_override: bool = False,
        now: float | None = None,
        allow_loopback_bypass: bool = True,
    ) -> EnforcementDecision:
        """执行请求准入检查：回环/白名单放行 → 黑名单/自动封禁 403 → GeoIP 封禁 403 → 前置 WAF 403 → 分级限流 429。"""
        if self.is_enforcement_disabled():
            return EnforcementDecision(allowed=True)

        now_ts = time.time() if now is None else float(now)
        clean = _clean_path(path)
        ip_obj, norm_ip = _parse_ip(ip)

        if is_allowlisted_override or (allow_loopback_bypass and ip_obj is not None and ip_obj.is_loopback):
            return EnforcementDecision(allowed=True)

        with self._lock:
            allowlisted, gate_decision, pending_audit = self._evaluate_access_gate_locked(
                ip_obj, norm_ip, clean, now_ts
            )

        if allowlisted:
            return EnforcementDecision(allowed=True)
        if gate_decision is not None:
            self._emit_audit_event(pending_audit, norm_ip)
            return gate_decision

        settings = get_security_settings()
        is_private_ip = _is_private_or_link_local(ip_obj)

        geo_cfg = settings.geo_block
        if (
            geo_cfg.enabled
            and geo_cfg.blocked_countries
            and ip_obj is not None
            and not is_private_ip
            and (not is_authenticated or not geo_cfg.exempt_authenticated)
        ):
            geo = lookup_ip(norm_ip)
            if geo.country_code and geo.country_code in geo_cfg.blocked_countries:
                record_event(
                    "security.geo_blocked",
                    outcome="blocked",
                    source_ip=norm_ip,
                    target=clean,
                    details={
                        "country_code": geo.country_code,
                        "geo_label": geo.label,
                    },
                )
                return EnforcementDecision(
                    allowed=False,
                    status_code=403,
                    reason="geo_block",
                )

        waf_cfg = settings.waf
        if waf_cfg.enabled and not is_authenticated and not is_private_ip:
            waf_hit = inspect_request(
                clean,
                query_string,
                user_agent,
                block_scanner_ua=waf_cfg.block_scanner_ua,
            )
            if waf_hit is not None:
                if waf_cfg.mode == "observe":
                    record_event(
                        "security.waf_observed",
                        outcome="observed",
                        source_ip=norm_ip,
                        target=clean,
                        details={
                            "rule": waf_hit.rule,
                            "detail": waf_hit.detail,
                        },
                    )
                else:
                    ban_expires_at: float | None = None
                    if waf_cfg.auto_ban_on_hit and settings.auto_ban.enabled and ip_obj is not None:
                        with self._lock:
                            ban_expires_at = self._record_waf_hit_locked(
                                norm_ip,
                                now_ts,
                                waf_cfg.ban_threshold,
                                waf_cfg.ban_seconds,
                            )
                    if ban_expires_at is not None:
                        self._get_store().upsert_auto_ban(
                            norm_ip,
                            waf_hit.rule,
                            now_ts,
                            ban_expires_at,
                            clean,
                            str(user_agent or "")[:256],
                        )
                        record_event(
                            "security.auto_ban",
                            outcome="blocked",
                            source_ip=norm_ip,
                            target=clean,
                            details={
                                "reason": waf_hit.rule,
                                "detail": waf_hit.detail,
                                "ban_seconds": int(waf_cfg.ban_seconds),
                            },
                        )
                        try:
                            from src.security.alerts import notify_auto_ban

                            notify_auto_ban(norm_ip, waf_hit.rule, clean, int(waf_cfg.ban_seconds))
                        except Exception:
                            pass

                    record_event(
                        "security.waf_blocked",
                        outcome="blocked",
                        source_ip=norm_ip,
                        target=clean,
                        details={
                            "rule": waf_hit.rule,
                            "detail": waf_hit.detail,
                        },
                    )
                    return EnforcementDecision(
                        allowed=False,
                        status_code=403,
                        reason=waf_hit.rule,
                    )

        with self._lock:
            decision, rate_audit = self._evaluate_rate_limit_locked(norm_ip, clean, now_ts)
        self._emit_audit_event(rate_audit, norm_ip)
        return decision

    def record_response(
        self,
        ip: str,
        path: str,
        status_code: int,
        *,
        is_authenticated: bool,
        user_agent: str = "",
        now: float | None = None,
    ) -> str | None:
        """记录可疑错误响应，达到扫描或高危探测阈值时触发自动封禁并返回封禁原因。"""
        status = int(status_code)
        if status not in (401, 403, 404):
            return None
        if is_authenticated or self.is_enforcement_disabled():
            return None

        settings = get_security_settings()
        ban_cfg = settings.auto_ban
        if not ban_cfg.enabled:
            return None

        ip_obj, norm_ip = _parse_ip(ip)
        if ip_obj is None or ip_obj.is_loopback:
            return None

        now_ts = time.time() if now is None else float(now)
        clean = _clean_path(path)
        ban_reason: str | None = None

        with self._lock:
            if self._matches_rules(self._allow_rules, ip_obj, now_ts):
                return None

            existing_exp = self._auto_bans.get(norm_ip)
            if existing_exp is not None:
                if existing_exp > now_ts:
                    return None
                self._auto_bans.pop(norm_ip, None)

            if is_probe_path(clean) and status in (401, 403, 404):
                probe_cutoff = now_ts - float(ban_cfg.probe_window_seconds)
                probe_dq = self._probe_windows.get(norm_ip)
                if probe_dq is None:
                    _prune_tracker(self._probe_windows, probe_cutoff)
                    probe_dq = deque()
                    self._probe_windows[norm_ip] = probe_dq
                else:
                    _evict_expired(probe_dq, probe_cutoff)
                probe_dq.append(now_ts)
                if len(probe_dq) >= int(ban_cfg.probe_threshold):
                    ban_reason = "probe_path"

            if ban_reason is None and status in (401, 404):
                scan_cutoff = now_ts - float(ban_cfg.scan_window_seconds)
                scan_dq = self._scan_windows.get(norm_ip)
                if scan_dq is None:
                    _prune_tracker(self._scan_windows, scan_cutoff)
                    scan_dq = deque()
                    self._scan_windows[norm_ip] = scan_dq
                else:
                    _evict_expired(scan_dq, scan_cutoff)
                scan_dq.append(now_ts)
                if len(scan_dq) >= int(ban_cfg.scan_threshold):
                    ban_reason = "scan_404"

            if ban_reason is None:
                return None

            expires_at = now_ts + float(ban_cfg.ban_seconds)
            self._auto_bans[norm_ip] = expires_at
            self._probe_windows.pop(norm_ip, None)
            self._scan_windows.pop(norm_ip, None)

        sample_ua = str(user_agent or "")[:256]
        self._get_store().upsert_auto_ban(
            norm_ip,
            ban_reason,
            now_ts,
            expires_at,
            clean,
            sample_ua,
        )
        record_event(
            "security.auto_ban",
            outcome="blocked",
            source_ip=norm_ip,
            target=clean,
            details={
                "reason": ban_reason,
                "status_code": status,
                "ban_seconds": int(ban_cfg.ban_seconds),
            },
        )
        try:
            from src.security.alerts import notify_auto_ban

            notify_auto_ban(norm_ip, ban_reason, clean, int(ban_cfg.ban_seconds))
        except Exception:
            pass
        return ban_reason


_enforcer_lock = threading.RLock()
_enforcer: SecurityEnforcer | None = None
_enforcer_explicit = False
_enforcer_store: SecurityStore | None = None
_enforcer_db_path: Path | None = None


def get_enforcer() -> SecurityEnforcer:
    """获取进程级 ``SecurityEnforcer`` 单例；存储路径切换时自动重建以保持测试隔离。"""
    global _enforcer, _enforcer_store, _enforcer_db_path
    with _enforcer_lock:
        if _enforcer_explicit and _enforcer is not None:
            return _enforcer
        current_store = get_store()
        resolved_db = current_store.db_path.resolve()
        if (
            _enforcer is None
            or _enforcer_store is not current_store
            or _enforcer_db_path != resolved_db
        ):
            _enforcer = SecurityEnforcer(store=None)
            _enforcer_store = current_store
            _enforcer_db_path = resolved_db
        return _enforcer


def reset_enforcer_for_tests(store: SecurityStore | None = None) -> SecurityEnforcer:
    """重置进程级 ``SecurityEnforcer`` 单例供测试隔离使用。"""
    global _enforcer, _enforcer_explicit, _enforcer_store, _enforcer_db_path
    with _enforcer_lock:
        if store is not None:
            _enforcer_explicit = True
            _enforcer = SecurityEnforcer(store=store)
            _enforcer_store = store
            _enforcer_db_path = store.db_path.resolve()
        else:
            _enforcer_explicit = False
            current_store = get_store()
            _enforcer = SecurityEnforcer(store=None)
            _enforcer_store = current_store
            _enforcer_db_path = current_store.db_path.resolve()
        return _enforcer


def on_security_config_reloaded() -> None:
    """配置热重载后刷新已加载 ``SecurityEnforcer`` 的内存规则缓存。"""
    with _enforcer_lock:
        if _enforcer is not None:
            _enforcer.reload_rules()


__all__ = [
    "EnforcementDecision",
    "SecurityEnforcer",
    "get_enforcer",
    "is_probe_path",
    "on_security_config_reloaded",
    "reset_enforcer_for_tests",
]
