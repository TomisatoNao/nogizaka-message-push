"""
src/security/ip_resolver.py — 防伪造真实客户端 IP 解析器与诊断工具

实现 Spec §5.2.1 真实 IP 解析算法：
  1. 规范化底层套接字对端 IP（去除端口、转换 IPv4-mapped IPv6 ``::ffff:x.x.x.x``）。
  2. 仅当 ``peer_ip`` 命中 ``trusted_proxies`` CIDR 时才可能采信转发头。
  3. 若配置了 ``WEBUI_PROXY_SECRET``，必须通过常时 ``hmac.compare_digest`` 校验代理密钥头。
  4. 按 ``header_mode``（``auto`` / ``cf_connecting_ip`` / ``x_real_ip`` / ``x_forwarded_for``）
     解析客户端 IP，其中 ``X-Forwarded-For`` 严格自右向左跳过 ``max(0, trusted_hops - 1)``
     跳及全部 ``trusted_proxies`` 内部代理，取第一个合法非可信客户端 IP；失败时安全回退 ``peer_ip``。
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
import hmac
import ipaddress
import os
from typing import Any

from src.security import SecuritySettings, get_security_settings

_DIAGNOSTIC_HEADER_NAMES: tuple[str, ...] = (
    "X-Real-IP",
    "X-Forwarded-For",
    "CF-Connecting-IP",
    "X-Forwarded-Proto",
)

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True)
class ResolvedClientIP:
    """客户端真实 IP 解析结果及诊断上下文。"""

    ip: str
    peer_ip: str
    source: str
    peer_trusted: bool
    secret_configured: bool
    secret_matched: bool
    raw_headers: dict[str, str]


def _normalize_ip(raw: str) -> str:
    """规范化单个 IP 字符串（剥离端口、展开 IPv4 映射 IPv6），非法时返回空串。"""
    if not isinstance(raw, str):
        raw = str(raw or "")
    text = raw.strip()
    if not text or text == "?":
        return ""

    if text.startswith("["):
        end = text.find("]")
        if end == -1:
            return ""
        host = text[1:end].strip()
        rest = text[end + 1 :].strip()
        if rest and not (rest.startswith(":") and len(rest) > 1 and rest[1:].isdigit()):
            return ""
        text = host
    elif text.count(":") == 1:
        host, port = text.split(":", 1)
        if not (port.isdigit() and host.strip()):
            return ""
        text = host.strip()

    try:
        ip_obj = ipaddress.ip_address(text)
    except ValueError:
        return ""

    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return str(ip_obj)


def _extract_peer_raw(client_address: Any) -> str:
    if isinstance(client_address, (tuple, list)):
        return str(client_address[0]) if client_address else ""
    if isinstance(client_address, str):
        return client_address
    return ""


def _decode_header_part(part: Any) -> str:
    if isinstance(part, bytes):
        return part.decode("latin-1")
    return str(part)


def _normalize_headers(headers: Any, *, extra_keys: Iterable[str] = ()) -> dict[str, str]:
    """统一抽取 Mapping、_CaseInsensitiveHeaders、HTTPMessage 或 ASGI raw_headers。"""
    if headers is None:
        return {}

    grouped: dict[str, list[str]] = {}
    entries: Iterable[Any] = ()
    items_fn = getattr(headers, "items", None)
    if callable(items_fn):
        raw_entries = items_fn()
        if isinstance(raw_entries, Iterable) and not isinstance(raw_entries, (bytes, str)):
            entries = raw_entries
    elif not isinstance(headers, (bytes, str)) and isinstance(headers, Iterable):
        entries = headers

    consumed_iterable = False
    for pair in entries:
        consumed_iterable = True
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            continue
        key = _decode_header_part(pair[0]).strip().lower()
        val = _decode_header_part(pair[1]).strip()
        if key and val:
            grouped.setdefault(key, []).append(val)

    if not consumed_iterable:
        get_fn = getattr(headers, "get", None)
        if callable(get_fn):
            for probe in extra_keys:
                key_l = str(probe).strip().lower()
                if not key_l or key_l in grouped:
                    continue
                val = get_fn(probe, None)
                if val is None:
                    val = get_fn(key_l, None)
                if val is not None:
                    val_s = _decode_header_part(val).strip()
                    if val_s:
                        grouped[key_l] = [val_s]

    return {k: ", ".join(vals) for k, vals in grouped.items() if vals}


@lru_cache(maxsize=32)
def _compile_trusted_networks(trusted_proxies: tuple[str, ...]) -> tuple[IPNetwork, ...]:
    networks: list[IPNetwork] = []
    for raw_entry in trusted_proxies:
        entry = str(raw_entry or "").strip()
        if not entry:
            continue
        try:
            net = ipaddress.ip_network(entry, strict=False)
        except ValueError:
            continue
        if (
            isinstance(net, ipaddress.IPv6Network)
            and net.prefixlen >= 96
            and net.network_address.ipv4_mapped is not None
        ):
            net = ipaddress.IPv4Network(
                (net.network_address.ipv4_mapped, net.prefixlen - 96),
                strict=False,
            )
        networks.append(net)
    return tuple(networks)


def _is_trusted_ip(ip_str: str, networks: tuple[IPNetwork, ...]) -> bool:
    if not ip_str:
        return False
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(ip_obj in net for net in networks)


def _resolve_from_xff(raw_xff: str, trusted_hops: int, networks: tuple[IPNetwork, ...]) -> str:
    """自右向左解析 X-Forwarded-For：先跳过 trusted_hops - 1 跳，再跳过全部可信代理。"""
    if not raw_xff:
        return ""
    valid_ips: list[str] = []
    for part in raw_xff.split(","):
        normalized = _normalize_ip(part)
        if normalized:
            valid_ips.append(normalized)

    skip = max(0, int(trusted_hops) - 1)
    if skip >= len(valid_ips):
        return ""

    remaining = valid_ips[: len(valid_ips) - skip]
    for candidate in reversed(remaining):
        if not _is_trusted_ip(candidate, networks):
            return candidate
    return ""


def resolve_client_ip(
    headers: Any,
    client_address: Any,
    *,
    settings: SecuritySettings | None = None,
    proxy_secret: str | None = None,
) -> ResolvedClientIP:
    """按 Spec §5.2.1 解析防伪造真实客户端 IP 及诊断上下文。"""
    cfg = settings if settings is not None else get_security_settings()
    ip_cfg = cfg.ip_resolution

    secret_header_name = ip_cfg.proxy_secret_header.strip().lower() or "x-proxy-secret"
    header_map = _normalize_headers(
        headers,
        extra_keys=(*_DIAGNOSTIC_HEADER_NAMES, ip_cfg.proxy_secret_header, secret_header_name),
    )
    raw_headers = {
        name: header_map[name.lower()]
        for name in _DIAGNOSTIC_HEADER_NAMES
        if name.lower() in header_map
    }

    raw_secret = proxy_secret if proxy_secret is not None else os.environ.get("WEBUI_PROXY_SECRET", "")
    effective_secret = str(raw_secret or "").strip()
    secret_configured = bool(effective_secret)

    # Step 1: 规范化底层连接对端 IP
    peer_ip = _normalize_ip(_extract_peer_raw(client_address))
    if not peer_ip:
        return ResolvedClientIP(
            ip="?",
            peer_ip="?",
            source="peer",
            peer_trusted=False,
            secret_configured=secret_configured,
            secret_matched=False,
            raw_headers=raw_headers,
        )

    # Step 2: 可信代理前置校验
    networks = _compile_trusted_networks(tuple(ip_cfg.trusted_proxies))
    peer_trusted = _is_trusted_ip(peer_ip, networks)
    if not peer_trusted:
        return ResolvedClientIP(
            ip=peer_ip,
            peer_ip=peer_ip,
            source="peer",
            peer_trusted=False,
            secret_configured=secret_configured,
            secret_matched=False,
            raw_headers=raw_headers,
        )

    # Step 3: 代理密钥校验（若配置则必须常时匹配）
    secret_matched = False
    if secret_configured:
        provided_secret = header_map.get(secret_header_name, "")
        secret_matched = bool(provided_secret) and hmac.compare_digest(
            provided_secret.encode("utf-8"),
            effective_secret.encode("utf-8"),
        )
        if not secret_matched:
            return ResolvedClientIP(
                ip=peer_ip,
                peer_ip=peer_ip,
                source="peer",
                peer_trusted=True,
                secret_configured=True,
                secret_matched=False,
                raw_headers=raw_headers,
            )

    # Step 4: 按 header_mode 提取并校验转发头 IP
    mode = ip_cfg.header_mode
    resolved_ip = ""
    source = "peer"

    if mode == "cf_connecting_ip":
        cf_ip = _normalize_ip(header_map.get("cf-connecting-ip", ""))
        if cf_ip and not ipaddress.ip_address(cf_ip).is_loopback:
            resolved_ip, source = cf_ip, "cf_connecting_ip"
    elif mode == "x_real_ip":
        real_ip = _normalize_ip(header_map.get("x-real-ip", ""))
        if real_ip and not ipaddress.ip_address(real_ip).is_loopback:
            resolved_ip, source = real_ip, "x_real_ip"
    elif mode == "x_forwarded_for":
        xff_ip = _resolve_from_xff(
            header_map.get("x-forwarded-for", ""),
            ip_cfg.trusted_hops,
            networks,
        )
        if xff_ip and not ipaddress.ip_address(xff_ip).is_loopback:
            resolved_ip, source = xff_ip, "x_forwarded_for"
    else:
        if ip_cfg.trust_cf_header:
            cf_ip = _normalize_ip(header_map.get("cf-connecting-ip", ""))
            if cf_ip and not ipaddress.ip_address(cf_ip).is_loopback:
                resolved_ip, source = cf_ip, "cf_connecting_ip"
        if not resolved_ip:
            xff_ip = _resolve_from_xff(
                header_map.get("x-forwarded-for", ""),
                ip_cfg.trusted_hops,
                networks,
            )
            if xff_ip and not ipaddress.ip_address(xff_ip).is_loopback:
                resolved_ip, source = xff_ip, "x_forwarded_for"
        if not resolved_ip:
            real_ip = _normalize_ip(header_map.get("x-real-ip", ""))
            if real_ip and not ipaddress.ip_address(real_ip).is_loopback:
                resolved_ip, source = real_ip, "x_real_ip"

    return ResolvedClientIP(
        ip=resolved_ip or peer_ip,
        peer_ip=peer_ip,
        source=source if resolved_ip else "peer",
        peer_trusted=True,
        secret_configured=secret_configured,
        secret_matched=secret_matched,
        raw_headers=raw_headers,
    )


def build_ip_diagnostic(resolved: ResolvedClientIP) -> dict[str, Any]:
    """构造管理端 `/api/security/ip-diagnostic` 使用的安全诊断字典（不含任何密钥值）。"""
    warnings: list[str] = []
    has_ip_forward_headers = any(
        key in resolved.raw_headers
        for key in ("X-Real-IP", "X-Forwarded-For", "CF-Connecting-IP")
    )

    if resolved.peer_ip == "?":
        warnings.append("无法从连接中提取合法的 peer_ip，客户端地址不可用。")
    elif not resolved.peer_trusted:
        warnings.append(
            f"直连对端 IP ({resolved.peer_ip}) 不在 trusted_proxies 可信代理网段内，已忽略所有转发头。"
        )
    elif resolved.secret_configured and not resolved.secret_matched:
        warnings.append(
            "已配置 WEBUI_PROXY_SECRET 但代理密钥请求头缺失或不匹配，已拒绝转发头并回退为 peer_ip。"
        )
    elif resolved.source == "peer" and has_ip_forward_headers:
        warnings.append(
            "请求携带转发头但未解析出合法的非可信客户端 IP，已安全回退为 peer_ip。"
        )

    return {
        "peer_ip": resolved.peer_ip,
        "peer_trusted": resolved.peer_trusted,
        "secret_configured": resolved.secret_configured,
        "secret_matched": resolved.secret_matched,
        "raw_headers": dict(resolved.raw_headers),
        "resolved_ip": resolved.ip,
        "resolution_source": resolved.source,
        "warnings": warnings,
    }


__all__ = [
    "ResolvedClientIP",
    "build_ip_diagnostic",
    "resolve_client_ip",
]
