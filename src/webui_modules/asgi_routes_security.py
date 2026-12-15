"""src/webui_modules/asgi_routes_security.py — 管理端访客安全防护与访问分析 API 路由。

提供：
  - 访问分析总览与趋势（``GET /api/security/overview``）；
  - 访客明细分页检索（``GET /api/security/visitors``）；
  - IP/CIDR 黑白名单规则查询、新增（含防管理员自锁校验）与删除（``/api/security/rules*``）；
  - 自动封禁列表与手动解封（``/api/security/bans*``，解封即时刷新内存拦截器）；
  - 实时反代 IP 解析链路诊断（``GET /api/security/ip-diagnostic``）。
"""

from __future__ import annotations

import ipaddress
import sqlite3
import time
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

from src.audit import record_event
from src.security import get_security_settings
from src.security.ip_resolver import ResolvedClientIP, build_ip_diagnostic, resolve_client_ip
from src.security.limiter import get_enforcer
from src.security.store import get_store
from src.webui_modules import auth_handlers
from src.webui_modules.asgi_deps import json_response, read_json_body, require_guard
from src.webui_modules.asgi_schemas import (
    SecurityBansResponse,
    SecurityIpDiagnosticResponse,
    SecurityOverviewResponse,
    SecurityRulesResponse,
    SecurityVisitorsResponse,
)

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network

_ALLOWED_OVERVIEW_DAYS = frozenset({1, 7, 30, 90})
_ALLOWED_VISITOR_DAYS = frozenset({0, 1, 7, 30, 90})
_ALLOWED_SCOPES = frozenset({"all", "exclude_admin", "archive_only"})
_VALID_RULE_ACTIONS = frozenset({"allow", "block"})
_LOOPBACK_V4 = ipaddress.IPv4Network("127.0.0.0/8")
_LOOPBACK_V6 = ipaddress.IPv6Network("::1/128")
_PRIVATE_WARN_NETWORKS_V4 = (
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
    ipaddress.IPv4Network("169.254.0.0/16"),
)
_PRIVATE_WARN_NETWORKS_V6 = (
    ipaddress.IPv6Network("fc00::/7"),
    ipaddress.IPv6Network("fe80::/10"),
)

router = APIRouter()


def _get_resolved_client_ip(request: Request) -> ResolvedClientIP:
    info = getattr(request.state, "client_ip_info", None)
    if isinstance(info, ResolvedClientIP):
        return info
    client = request.client
    client_addr = (str(client.host or ""), int(client.port or 0)) if client else ("", 0)
    return resolve_client_ip(request.headers.raw, client_addr)


def _actor_name(adapter: Any) -> str:
    user = auth_handlers.current_user(adapter)
    if isinstance(user, dict) and user.get("username"):
        return str(user["username"])
    return ""


def _parse_ip_address(raw: str) -> IPAddress | None:
    text = str(raw or "").strip()
    if not text or text == "?":
        return None
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    return addr


def _parse_network_or_ip(raw: str) -> tuple[IPNetwork, str]:
    text = str(raw or "").strip()
    if not text:
        raise ValueError("cidr_or_ip 不能为空")
    if "/" in text:
        net: IPNetwork = ipaddress.ip_network(text, strict=False)
    else:
        addr = _parse_ip_address(text)
        if addr is None:
            raise ValueError(f"无效的 IP 或 CIDR 网段: {text}")
        net = ipaddress.ip_network(addr, strict=False)

    if (
        isinstance(net, ipaddress.IPv6Network)
        and net.prefixlen >= 96
        and net.network_address.ipv4_mapped is not None
    ):
        net = ipaddress.IPv4Network(
            (net.network_address.ipv4_mapped, net.prefixlen - 96),
            strict=False,
        )

    canonical = str(net.network_address) if net.prefixlen == net.max_prefixlen else str(net)
    return net, canonical


def _is_private_or_trusted_proxy_network(net: IPNetwork) -> bool:
    if net.version == 4:
        if any(net.overlaps(priv) for priv in _PRIVATE_WARN_NETWORKS_V4):
            return True
    else:
        if any(net.overlaps(priv) for priv in _PRIVATE_WARN_NETWORKS_V6):
            return True

    for raw_proxy in get_security_settings().ip_resolution.trusted_proxies:
        try:
            proxy_net, _ = _parse_network_or_ip(str(raw_proxy))
        except ValueError:
            continue
        if proxy_net.version == net.version and net.overlaps(proxy_net):
            return True
    return False


def _check_block_self_lockout(
    net: IPNetwork,
    canonical: str,
    resolved: ResolvedClientIP,
    *,
    confirm_private: bool = False,
) -> str | None:
    if net.version == 4 and net.overlaps(_LOOPBACK_V4):
        return "禁止封禁回环地址段（127.0.0.0/8），否则将导致本机与服务自锁"
    if net.version == 6 and net.overlaps(_LOOPBACK_V6):
        return "禁止封禁回环地址（::1），否则将导致本机与服务自锁"

    admin_ip = resolved.ip
    admin_obj = _parse_ip_address(admin_ip)
    if admin_obj is not None and admin_obj.version == net.version and admin_obj in net:
        return f"禁止封禁包含当前管理员 IP ({admin_ip}) 的规则 ({canonical})，防止管理员自锁"

    peer_ip = resolved.peer_ip
    peer_obj = _parse_ip_address(peer_ip)
    if peer_obj is not None and peer_obj.version == net.version and peer_obj in net:
        return f"禁止封禁包含当前反代/网关连接 IP ({peer_ip}) 的规则 ({canonical})，防止误封网关导致失联"

    if not confirm_private and _is_private_or_trusted_proxy_network(net):
        return (
            f"目标网段 ({canonical}) 属于局域网/Docker 网关或可信代理范围，"
            "封禁可能导致反代或内网访问中断；如确需封禁请勾选强警告确认"
        )
    return None


def _has_duplicate_rule(existing_rules: list[dict[str, Any]], net: IPNetwork, canonical: str) -> bool:
    for rule in existing_rules:
        existing_raw = str(rule.get("cidr_or_ip") or "").strip()
        if existing_raw == canonical:
            return True
        try:
            existing_net, _ = _parse_network_or_ip(existing_raw)
        except ValueError:
            continue
        if existing_net == net:
            return True
    return False


@router.get(
    "/api/security/overview",
    operation_id="get_security_overview",
    response_model=SecurityOverviewResponse,
)
def route_security_overview(
    request: Request,
    days: int = 7,
    scope: str = "all",
    exclude_private: bool = False,
) -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    if days not in _ALLOWED_OVERVIEW_DAYS:
        return json_response({"ok": False, "errors": ["days 参数仅支持 1、7、30 或 90"]}, 400)
    norm_scope = str(scope or "all").strip().lower()
    if norm_scope not in _ALLOWED_SCOPES:
        return json_response({"ok": False, "errors": ["scope 参数仅支持 all、exclude_admin 或 archive_only"]}, 400)
    resolved = _get_resolved_client_ip(request)
    overview = get_store().query_overview(
        days,
        scope=norm_scope,
        exclude_private=exclude_private,
    )
    return json_response(
        {
            "ok": True,
            **overview,
            "session_context": {
                "resolved_ip": resolved.ip,
                "peer_ip": resolved.peer_ip,
            },
        },
        200,
    )


@router.get(
    "/api/security/visitors",
    operation_id="get_security_visitors",
    response_model=SecurityVisitorsResponse,
)
def route_security_visitors(
    request: Request,
    page: int = 1,
    limit: int = 50,
    ip: str = "",
    actor: str = "",
    module: str = "",
    status_class: str = "",
    blocked_only: bool = False,
    days: int = 0,
    scope: str = "all",
    exclude_private: bool = False,
) -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    if days not in _ALLOWED_VISITOR_DAYS:
        return json_response({"ok": False, "errors": ["days 参数仅支持 0、1、7、30 或 90"]}, 400)
    norm_scope = str(scope or "all").strip().lower()
    if norm_scope not in _ALLOWED_SCOPES:
        return json_response({"ok": False, "errors": ["scope 参数仅支持 all、exclude_admin 或 archive_only"]}, 400)
    resolved = _get_resolved_client_ip(request)
    data = get_store().query_visitors(
        page=page,
        limit=limit,
        ip=ip,
        actor=actor,
        module=module,
        status_class=status_class,
        blocked_only=blocked_only,
        days=days,
        scope=norm_scope,
        exclude_private=exclude_private,
    )
    return json_response(
        {
            "ok": True,
            **data,
            "session_context": {
                "resolved_ip": resolved.ip,
                "peer_ip": resolved.peer_ip,
            },
        },
        200,
    )


@router.get(
    "/api/security/rules",
    operation_id="get_security_rules",
    response_model=SecurityRulesResponse,
)
def route_security_rules_get(request: Request) -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    rules = get_store().list_rules()
    return json_response({"ok": True, "rules": rules}, 200)


@router.post("/api/security/rules", operation_id="post_security_rules")
async def route_security_rules_post(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected

    body, err_resp = await read_json_body(request, allow_empty=False)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)

    raw_cidr = body.get("cidr_or_ip")
    if not isinstance(raw_cidr, str) or not raw_cidr.strip():
        return json_response({"ok": False, "errors": ["cidr_or_ip 不能为空"]}, 400)

    try:
        net, canonical = _parse_network_or_ip(raw_cidr)
    except ValueError:
        return json_response({"ok": False, "errors": [f"无效的 IP 或 CIDR 网段: {raw_cidr.strip()}"]}, 400)

    raw_action = body.get("action")
    action = str(raw_action).strip().lower() if isinstance(raw_action, str) else ""
    if action not in _VALID_RULE_ACTIONS:
        return json_response({"ok": False, "errors": ["action 仅支持 allow 或 block"]}, 400)

    raw_note = body.get("note", "")
    if raw_note is None:
        note = ""
    elif isinstance(raw_note, str):
        note = raw_note.strip()[:512]
    else:
        return json_response({"ok": False, "errors": ["note 必须是字符串"]}, 400)

    expires_raw = body.get("expires_seconds")
    expires_at: float | None = None
    if expires_raw is not None:
        if isinstance(expires_raw, bool) or not isinstance(expires_raw, int) or expires_raw <= 0:
            return json_response({"ok": False, "errors": ["expires_seconds 必须是正整数（秒）或 null"]}, 400)
        expires_at = time.time() + float(expires_raw)

    confirm_private = bool(body.get("confirm_private", False))
    resolved = _get_resolved_client_ip(request)
    if action == "block":
        lockout_err = _check_block_self_lockout(
            net,
            canonical,
            resolved,
            confirm_private=confirm_private,
        )
        if lockout_err is not None:
            return json_response({"ok": False, "errors": [lockout_err]}, 400)

    store = get_store()
    if _has_duplicate_rule(store.list_rules(), net, canonical):
        return json_response({"ok": False, "errors": [f"规则 {canonical} 已存在，请勿重复添加"]}, 409)

    actor = _actor_name(adapter)
    try:
        rule = store.add_rule(
            canonical,
            action,
            note=note,
            created_by=actor,
            expires_at=expires_at,
        )
    except sqlite3.IntegrityError:
        return json_response({"ok": False, "errors": [f"规则 {canonical} 已存在，请勿重复添加"]}, 409)

    get_enforcer().reload_rules()
    record_event(
        "security.rule_add",
        outcome="success",
        actor=actor or None,
        source_ip=resolved.ip,
        target=rule["cidr_or_ip"],
        details={
            "rule_id": rule["id"],
            "action": rule["action"],
            "note": rule["note"],
            "expires_at": rule["expires_at"],
        },
    )
    return json_response({"ok": True, "rule": rule}, 200)


@router.delete("/api/security/rules/{rule_id}", operation_id="delete_security_rule")
def route_security_rule_delete(request: Request, rule_id: int) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected

    store = get_store()
    existing = next((r for r in store.list_rules() if int(r["id"]) == rule_id), None)
    if existing is None or not store.delete_rule(rule_id):
        return json_response({"ok": False, "errors": [f"规则 #{rule_id} 不存在"]}, 404)

    get_enforcer().reload_rules()
    resolved = _get_resolved_client_ip(request)
    actor = _actor_name(adapter)
    target_cidr = str(existing.get("cidr_or_ip") or rule_id)
    record_event(
        "security.rule_delete",
        outcome="success",
        actor=actor or None,
        source_ip=resolved.ip,
        target=target_cidr,
        details={"rule_id": rule_id, "cidr_or_ip": target_cidr},
    )
    return json_response({"ok": True, "deleted": True, "rule_id": rule_id}, 200)


@router.get(
    "/api/security/bans",
    operation_id="get_security_bans",
    response_model=SecurityBansResponse,
)
def route_security_bans_get(request: Request) -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    bans = get_store().list_active_bans()
    return json_response({"ok": True, "bans": bans}, 200)


@router.delete("/api/security/bans/{ip}", operation_id="delete_security_ban")
def route_security_ban_delete(request: Request, ip: str) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected

    addr = _parse_ip_address(ip)
    if addr is None:
        return json_response({"ok": False, "errors": [f"无效的 IP 地址: {ip}"]}, 400)
    norm_ip = str(addr)

    store = get_store()
    deleted = store.delete_auto_ban(norm_ip)
    if not deleted and norm_ip != ip.strip():
        deleted = store.delete_auto_ban(ip.strip())
    if not deleted:
        return json_response({"ok": False, "errors": [f"未找到 IP {norm_ip} 的自动封禁记录"]}, 404)

    get_enforcer().reload_rules()
    resolved = _get_resolved_client_ip(request)
    actor = _actor_name(adapter)
    record_event(
        "security.ban_release",
        outcome="success",
        actor=actor or None,
        source_ip=resolved.ip,
        target=norm_ip,
        details={"ip": norm_ip},
    )
    return json_response({"ok": True, "released": True, "ip": norm_ip}, 200)


@router.get(
    "/api/security/ip-diagnostic",
    operation_id="get_security_ip_diagnostic",
    response_model=SecurityIpDiagnosticResponse,
)
def route_security_ip_diagnostic(request: Request) -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    resolved = _get_resolved_client_ip(request)
    diag = build_ip_diagnostic(resolved)
    geo_label = ""
    try:
        from src.security.geoip import lookup_ip

        geo_label = str(lookup_ip(resolved.ip).label or "")
    except Exception:
        geo_label = ""
    return json_response({"ok": True, **diag, "geo_label": geo_label}, 200)


__all__ = ["router"]
