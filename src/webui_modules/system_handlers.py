"""
src/webui_modules/system_handlers.py — WebUI 系统监控、日志流、运维工具与凭证智能导入服务

提供：
  1. 系统运行状态与实时 Token 健康度快照 (/api/status, /api/health)
  2. 实时日志流与滚动文件日志查询 (/api/logs)
  3. 磁盘存储分项统计与清理 (/api/storage, /api/storage/clean)
  4. 成员花名册同步与代理探测 (/api/members, /api/proxy/test)
  5. 测试消息跨渠道推送 (/api/test_push)
  6. QQ OpenID 监听器控制与状态快照 (/api/qq_openid/*)
  7. 浏览器 cURL / HAR / Headers 凭证智能解析导入 (/api/credentials/smart_parse, /api/accounts/smart_parse)
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import re
import time
from urllib.parse import parse_qs

import httpx

from src.logger import get_log_stats, get_recent, get_recent_issues, redact_for_export
from src.utils import format_bytes, get_storage_breakdown, clean_storage_category
from src.webui_modules.static_handler import send_json

_TAIL_READ_BYTES = 262144  # 256KB
_SUPPORTED_MEMBER_GROUPS = frozenset({"nogizaka46", "hinatazaka46", "sakurazaka46", "yodel"})


def tail_file(path: Path, max_lines: int) -> list[str]:
    """读取文件末尾 max_lines 行（长行截断到 2000 字符）。"""
    if not path.exists():
        return []
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - _TAIL_READ_BYTES))
        data = f.read()
    lines = data.decode("utf-8", errors="replace").splitlines()
    if size > _TAIL_READ_BYTES and lines:
        lines = lines[1:]  # 首行可能被截断
    return [ln[:2000] for ln in lines[-max_lines:]]


def env_status(raw_config: dict | None = None) -> dict:
    """返回环境变量配置状态（只报有无，不报值）。

    Telegram 凭证按 ``config.json`` 中的 Bot 名称逐项报告，避免再提供一个
    看似可继承的全局 Token 状态。旧版 ``TG_BOT_TOKEN`` 仅作为迁移提示暴露
    布尔值，运行时不会读取它。
    """
    status = {
        "GEMINI_PRIMARY_API_KEY": bool(os.getenv("GEMINI_PRIMARY_API_KEY")),
        "GEMINI_API_KEY": bool(os.getenv("GEMINI_API_KEY")),
        "ZHIPU_API_KEY": bool(os.getenv("ZHIPU_API_KEY")),
        "INSTAGRAM_SESSIONID": bool(os.getenv("INSTAGRAM_SESSIONID")),
        "X_AUTH_TOKEN": bool(os.getenv("X_AUTH_TOKEN")),
        "TIKTOK_SESSIONID": bool(os.getenv("TIKTOK_SESSIONID")),
        "NAPCAT_EVENT_TOKEN": bool(os.getenv("NAPCAT_EVENT_TOKEN")),
    }

    # 主用付费 Gemini Key 当前冷却状态（只读状态，不暴露任何密钥明文）
    import math

    _translator = None
    try:
        from src import translator as _translator
        remaining = float(_translator.primary_key_cooldown_remaining())
        status["gemini_primary_cooling"] = remaining > 0.0
        status["gemini_primary_cooldown_remaining"] = int(math.ceil(remaining)) if remaining > 0.0 else 0
    except Exception:
        status["gemini_primary_cooling"] = False
        status["gemini_primary_cooldown_remaining"] = 0

    # 多 AI 渠道密钥配置状态与鉴权冷却（只报布尔/秒数，不暴露明文）
    from src.webui_modules.config_service import default_provider_api_key_env

    ai_provider_status: dict[str, dict[str, object]] = {}
    declared_providers = raw_config.get("ai_providers", []) if isinstance(raw_config, dict) else []
    cooldown_fn = getattr(_translator, "provider_auth_cooldown_remaining", None) if _translator is not None else None
    if isinstance(declared_providers, list):
        for provider in declared_providers:
            if not isinstance(provider, dict):
                continue
            pid = str(provider.get("id", "")).strip()
            if not pid:
                continue
            auth_mode = str(provider.get("auth_mode") or "api_key").strip() or "api_key"
            if auth_mode == "none":
                env_key = ""
                configured = True
            else:
                env_key = str(provider.get("api_key_env") or "").strip() or default_provider_api_key_env(pid)
                configured = bool(env_key and os.getenv(env_key, "").strip())
            cooling_remaining = 0
            if callable(cooldown_fn):
                try:
                    rem = float(cooldown_fn(pid))
                    cooling_remaining = int(math.ceil(rem)) if rem > 0.0 else 0
                except Exception:
                    cooling_remaining = 0
            ai_provider_status[pid] = {
                "env_key": env_key,
                "auth_mode": auth_mode,
                "configured": configured,
                "cooling_remaining": cooling_remaining,
            }
    status["ai_providers"] = ai_provider_status

    # 延迟导入，避免 WebUI 模块导入阶段改变配置加载顺序。
    from src.config.loader import tg_token_env_key

    tg_status: dict[str, dict[str, str | bool]] = {}
    declared = raw_config.get("tg_bots", []) if isinstance(raw_config, dict) else []
    if isinstance(declared, list):
        for bot in declared:
            if not isinstance(bot, dict):
                continue
            name = str(bot.get("name", "")).strip()
            env_key = tg_token_env_key(name)
            if not name:
                continue
            tg_status[name] = {
                "env_key": env_key,
                "configured": bool(env_key and os.getenv(env_key, "").strip()),
            }
    status["tg_bots"] = tg_status
    # 仅用于提示旧配置需要迁移，不代表可用凭证，也不允许前端填写它。
    status["legacy_tg_token"] = bool(os.getenv("TG_BOT_TOKEN", "").strip())
    return status


def handle_route_diagnostics(handler) -> None:
    """GET /api/route-diagnostics returns read-only route diagnostics."""
    from src.route_diagnostics import diagnose_monitored_members

    send_json(handler, {"ok": True, "diagnostics": diagnose_monitored_members()})


def build_status_payload(reload_id: str | None = None, on_poll_cb=None) -> dict:
    """构建 /api/status 运行状态快照（供 legacy 与 FastAPI 共用）。"""
    from src.health import get_tracker
    from src.webui_modules.reload_status import get_reload_report

    snap = get_tracker().snapshot()
    snap["config_application"] = get_reload_report(reload_id)
    try:
        from src.social.manager import (
            get_instagram_monitor_status,
            get_showroom_monitor_status,
            get_x_monitor_status,
        )
        snap["instagram_monitor"] = get_instagram_monitor_status()
        snap["x_monitor"] = get_x_monitor_status()
        snap["showroom_monitor"] = get_showroom_monitor_status()
    except Exception:
        snap["instagram_monitor"] = {"running": False, "accounts": {}}
        snap["x_monitor"] = {"running": False, "accounts": {}}
        snap["showroom_monitor"] = {"running": False, "accounts": {}}

    # 路由 lane 的待补偿状态来自持久化投递表，不混入内存通道成功率；
    # 即使服务重启，状态页也能显示仍有多少消息/路由等待恢复。
    try:
        from src.delivery_state import pending_backlog_summary

        snap["delivery_backlog"] = pending_backlog_summary()
    except Exception:
        snap["delivery_backlog"] = {
            "routes": 0,
            "messages": 0,
            "members": 0,
            "suspended_routes": 0,
            "suspended_messages": 0,
            "suspended_members": 0,
            "available": False,
        }

    try:
        from src.config import credentials as creds_mod
        from src.config.store import get_config
        live = {}
        for acc_id in get_config().monitor.accounts:
            token = creds_mod.get_token_health(acc_id)
            # 保持旧版“无法解析过期时间时不造倒计时”的行为，同时让明确
            # 的凭证错误/续期等待状态可见。
            if token.get("remaining") is not None or token.get("status") != "unknown":
                live[acc_id] = token
        if live:
            snap["tokens"] = live
    except Exception:
        pass

    try:
        from src.translation.router import get_translator_cooldown_snapshot

        snap["translator_cooldowns"] = get_translator_cooldown_snapshot()
    except Exception:
        snap["translator_cooldowns"] = {
            "primary_key_cooling": False,
            "primary_key_remaining_seconds": 0,
            "primary_key_reason": "",
            "models": [],
        }

    snap["ok"] = True
    snap["now_epoch"] = time.time()
    snap["embedded"] = on_poll_cb is not None
    return snap


def handle_status(handler, on_poll_cb=None) -> None:
    """GET /api/status 运行状态快照。"""
    reload_ids = parse_qs(handler.path.partition("?")[2]).get("reload_id", [])
    snap = build_status_payload(reload_ids[0] if reload_ids else None, on_poll_cb=on_poll_cb)
    send_json(handler, snap)


def _filter_log_entries(
    entries: list[dict],
    *,
    level: str = "",
    keyword: str = "",
    redact_pii: bool = False,
) -> list[dict]:
    norm_level = level.strip().upper()
    if norm_level == "WARNING":
        norm_level = "WARN"
    kw = keyword.strip().lower()
    out: list[dict] = []
    for entry in entries:
        if norm_level and norm_level != "ALL":
            if str(entry.get("level", "")).upper() != norm_level:
                continue
        text = str(entry.get("text", ""))
        if kw and kw not in text.lower():
            continue
        if redact_pii:
            out.append({**entry, "text": redact_for_export(text)})
        else:
            out.append(entry)
    return out


def build_logs_payload(
    *,
    source: str = "live",
    after: int = 0,
    tail: int = 200,
    level: str = "",
    keyword: str = "",
    redact_pii: bool = False,
) -> tuple[dict, int]:
    """构建 /api/logs 响应体，供 legacy 与 FastAPI 原生路由共用。"""
    if source == "live":
        entries, seq = get_recent(after)
        filtered = _filter_log_entries(entries, level=level, keyword=keyword, redact_pii=redact_pii)
        return {
            "ok": True,
            "source": "live",
            "entries": filtered,
            "seq": seq,
            "stats": get_log_stats(),
        }, 200

    if source == "issues":
        entries, seq = get_recent_issues(after, limit=max(1, min(tail, 200)))
        filtered = _filter_log_entries(entries, level=level, keyword=keyword, redact_pii=redact_pii)
        return {
            "ok": True,
            "source": "issues",
            "entries": filtered,
            "seq": seq,
            "stats": get_log_stats(),
        }, 200

    if source in ("error", "response", "system", "audit"):
        from src.config.store import get_config
        runtime = get_config().runtime
        if source == "error":
            fp = Path(runtime.error_log_file)
        elif source == "system":
            fp = Path(runtime.system_log_file)
        elif source == "audit":
            fp = Path(runtime.audit_log_file)
        else:
            fp = Path(runtime.response_log_file)

        clamped_tail = max(1, min(tail, 1000))
        try:
            lines = tail_file(fp, clamped_tail)
        except OSError as e:
            return {"ok": False, "errors": [f"读取日志文件失败: {e}"]}, 500
        norm_level = level.strip().upper()
        kw = keyword.strip().lower()
        if norm_level and norm_level != "ALL":
            tokens = ("[WARN]", "[WARNING]", "⚠️") if norm_level in ("WARN", "WARNING") else (f"[{norm_level}]",)
            lines = [ln for ln in lines if any(tok in ln.upper() or tok in ln for tok in tokens)]
        if kw:
            lines = [ln for ln in lines if kw in ln.lower()]
        if redact_pii:
            lines = [redact_for_export(line) for line in lines]
        return {"ok": True, "source": source, "lines": lines, "file": str(fp)}, 200

    return {"ok": False, "errors": [f"未知日志源: {source!r}"]}, 400


def handle_logs(handler) -> None:
    """GET /api/logs 查看日志（内存环增量、异常环或文件尾部）。"""
    qs = parse_qs(handler.path.partition("?")[2])

    def qs_int(key: str, default: int) -> int:
        try:
            return int((qs.get(key) or [str(default)])[0])
        except ValueError:
            return default

    source = (qs.get("source") or ["live"])[0]
    redact_pii = bool((qs.get("redact_pii") or qs.get("export") or ["0"])[0] in ("1", "true"))
    level = (qs.get("level") or [""])[0]
    keyword = (qs.get("q") or [""])[0]
    payload, status = build_logs_payload(
        source=source,
        after=qs_int("after", 0),
        tail=qs_int("tail", 200),
        level=level,
        keyword=keyword,
        redact_pii=redact_pii,
    )
    send_json(handler, payload, status)


def build_storage_payload(*, force: bool = False) -> dict:
    data = get_storage_breakdown(force_refresh=force)
    return {"ok": True, "storage": data, **data}


def handle_storage(handler) -> None:
    """GET /api/storage 返回磁盘空间与分项统计。"""
    qs = parse_qs(handler.path.partition("?")[2])
    force = bool((qs.get("refresh") or [""])[0])
    send_json(handler, build_storage_payload(force=force))


def build_storage_clean_payload(body: dict) -> tuple[dict, int]:
    category = str(body.get("category", "")).strip()
    if not category:
        return {"ok": False, "errors": ["缺少清理分类参数 category"]}, 400
    ok, msg, freed_b = clean_storage_category(category)
    return {
        "ok": ok,
        "category": category,
        "msg": msg,
        "message": msg,
        "freed_bytes": freed_b,
        "freed_formatted": format_bytes(freed_b),
        "deleted_bytes": freed_b,
        "deleted_formatted": format_bytes(freed_b),
    }, 200


def handle_storage_clean(handler, body: dict) -> None:
    """POST /api/storage/clean 触发指定分类的磁盘清理。"""
    payload, status = build_storage_clean_payload(body)
    send_json(handler, payload, status)


async def probe_proxy_targets_async(proxy_url: str) -> dict:
    """原生异步探测网络代理对各上游目标的连通性（供 FastAPI 直接 await 与 legacy 复用）。"""
    clean_proxy = str(proxy_url or "").strip()
    if clean_proxy:
        from urllib.parse import urlparse
        if any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in clean_proxy):
            return {"ok": False, "errors": ["代理地址格式无效，不能包含空白或控制字符"]}
        parsed_proxy = urlparse(clean_proxy)
        if parsed_proxy.scheme.lower() not in {"http", "https", "socks5", "socks5h"} or not parsed_proxy.hostname:
            return {"ok": False, "errors": ["代理地址格式无效，仅支持 http/https/socks5/socks5h 协议"]}
    targets = [
        # 根路径固定返回 404；使用真实 API 路径。无 API Key 返回 4xx 仍代表
        # 代理、DNS、TLS 与目标服务均可达。
        ("Google (Gemini)", "https://generativelanguage.googleapis.com/v1beta/models"),
        ("Telegram Bot API", "https://api.telegram.org"),
        ("X (Twitter)", "https://x.com"),
        ("Instagram", "https://www.instagram.com"),
    ]

    async def _probe(name: str, url: str) -> dict:
        t0 = time.time()
        try:
            async with httpx.AsyncClient(proxy=clean_proxy or None, timeout=8.0, follow_redirects=True) as client:
                r = await client.head(url)
                latency = round((time.time() - t0) * 1000)
                reachable = r.status_code < 500
                # name/status_code 是 WebUI 的规范字段；旧字段保留，避免已有
                # 外部脚本或旧前端在升级期间断裂。
                return {
                    "name": name,
                    "target": name,
                    "ok": reachable,
                    "status_code": r.status_code,
                    "status": r.status_code,
                    "latency_ms": latency,
                }
        except httpx.TimeoutException:
            return {"name": name, "target": name, "ok": False, "error_code": "timeout",
                    "error": "连接超时", "latency_ms": None}
        except httpx.RequestError as exc:
            return {"name": name, "target": name, "ok": False, "error_code": "network_error",
                    "error": f"网络请求失败: {type(exc).__name__}", "latency_ms": None}
        except Exception as exc:  # 最终边界：避免单个探测异常终止整批结果。
            from src.logger import log_all
            log_all(f"🚨 代理探测 {name} 未处理异常: {type(exc).__name__}: {exc}", is_error=True, exc=exc)
            return {"name": name, "target": name, "ok": False, "error_code": "internal_error",
                    "error": "探测发生内部错误，请查看系统日志", "latency_ms": None}

    results = await asyncio.gather(*(_probe(name, url) for name, url in targets))
    success_count = sum(1 for result in results if result["ok"])
    return {
        "ok": True,
        "proxy": clean_proxy or "(直连)",
        "results": list(results),
        "all_ok": success_count == len(results),
        "any_ok": success_count > 0,
        "success_count": success_count,
        "total_count": len(results),
    }


def handle_proxy_test(handler, body: dict) -> None:
    """POST /api/proxy/test 测试网络代理连通性。"""
    proxy_url = str(body.get("proxy", "")).strip()
    payload = asyncio.run(probe_proxy_targets_async(proxy_url))
    send_json(handler, payload, 400 if payload.get("ok") is False else 200)


async def fetch_members_payload_async(account: str, load_raw_config_fn) -> tuple[dict, int]:
    """原生异步拉取成员花名册（供 FastAPI 直接 await，零临时 asyncio.run）。"""
    if not account:
        return {"ok": False, "errors": ["缺少 account 参数"]}, 400
    try:
        raw = load_raw_config_fn()
    except Exception as e:
        return {"ok": False, "errors": [f"读取 config.json 失败: {e}"]}, 500
    if account not in raw.get("accounts", {}):
        return {"ok": False, "errors": [f"未知账号: {account!r}"]}, 400
    account_config = raw.get("accounts", {}).get(account) or {}
    group = str(account_config.get("group") or account_config.get("group_type") or "").strip().lower()
    if group not in _SUPPORTED_MEMBER_GROUPS:
        return {
            "ok": False,
            "errors": [
                f"账号 {account!r} 不支持成员目录拉取：请使用乃木坂46、日向坂46、樱坂46或 yodel 账号"
            ],
        }, 400

    try:
        from src.config.credentials import (
            is_account_fetch_available,
            load_all_accounts,
            validate_account_cred,
        )
        load_all_accounts()
        available, reason = is_account_fetch_available(account)
        if not available:
            return {"ok": False, "errors": [f"账号暂不可抓取: {reason}"]}, 400
        valid, reason = validate_account_cred(account)
        if not valid:
            return {"ok": False, "errors": [f"账号凭证不可用: {reason}"]}, 400

        from src.member_directory import fetch_member_directory, is_subscription_active

        async with httpx.AsyncClient(timeout=20) as client:
            members, err = await fetch_member_directory(client, account)
        if err:
            return {"ok": False, "errors": [err]}, 502

        slim = []
        for member in members or []:
            if not isinstance(member, dict):
                continue
            subscription = member.get("subscription")
            sub_state = ""
            sub_start = ""
            sub_end = ""
            sub_type = ""
            auto_renewing = False
            if isinstance(subscription, dict) and subscription:
                sub_state = str(subscription.get("state") or "").lower()
                sub_start = str(subscription.get("start_at") or "")
                sub_end = str(subscription.get("end_at") or "")
                sub_type = str(subscription.get("type") or "")
                auto_renewing = bool(subscription.get("auto_renewing", False))

            is_subscribed = is_subscription_active({
                "state": sub_state,
                "end_at": sub_end,
                "auto_renewing": auto_renewing,
            })
            is_past_subscribed = not is_subscribed and (
                sub_state in ("expired", "cancelled", "canceled") or bool(sub_state)
            )
            slim.append({
                "id": str(member.get("id", "")),
                "name": member.get("name") or "(无名)",
                "state": member.get("state", "?"),
                "tags": [str(tag) for tag in (member.get("tags") or [])],
                "is_subscribed": is_subscribed,
                "is_past_subscribed": is_past_subscribed,
                "sub_state": sub_state,
                "sub_start": sub_start,
                "sub_end": sub_end,
                "sub_type": sub_type,
                "auto_renewing": auto_renewing,
                "thumbnail": member.get("thumbnail") or "",
            })

        subscribed_count = sum(1 for item in slim if item["is_subscribed"])
        past_subscribed_count = sum(1 for item in slim if item["is_past_subscribed"])
        open_count = sum(1 for item in slim if item["state"] == "open")
        return {
            "ok": True,
            "account": account,
            "group": group,
            "total": len(slim),
            "subscribed_count": subscribed_count,
            "past_subscribed_count": past_subscribed_count,
            "open_count": open_count,
            "members": slim,
        }, 200
    except Exception as e:
        return {"ok": False, "errors": [f"拉取花名册失败: {type(e).__name__}: {e}"]}, 500


def handle_members(handler, load_raw_config_fn) -> None:
    """拉取成员花名册（从官方 API 或本地缓存）。query: ?account=..."""
    qs = parse_qs(handler.path.partition("?")[2])
    account = (qs.get("account") or [""])[0]
    payload, status = asyncio.run(fetch_members_payload_async(account, load_raw_config_fn))
    send_json(handler, payload, status)


def validate_test_push_request(body: dict) -> tuple[tuple[str, str, str] | None, tuple[dict, int] | None]:
    channel = str(body.get("channel", "")).strip().lower()
    channel = {"official": "qq_official", "telegram": "tg"}.get(channel, channel)
    target = str(body.get("target", "")).strip()
    text = str(body.get("text", "这是来自 Sakamichi WebUI 的测试推送。")).strip()
    if channel not in ("tg", "napcat", "qq_official"):
        return None, ({"ok": False, "errors": [f"不支持的通道: {channel!r}"]}, 400)
    if not target:
        return None, ({"ok": False, "errors": ["缺少推送目标 target"]}, 400)
    if channel == "napcat" and not target.isdigit():
        return None, ({"ok": False, "errors": ["NapCat 目标群号必须是数字"]}, 400)
    return (channel, target, text), None


def format_test_push_result(ok: bool, err: str, channel: str, target: str) -> tuple[dict, int]:
    if not ok:
        safe_error = str(err or "delivery_failed")[:240]
        error_code = safe_error.split("（", 1)[0].strip() or "delivery_failed"
        return {
            "ok": False,
            "errors": [f"推送失败: {safe_error}"],
            "error_code": error_code,
            "channel": channel,
            "target": target,
            "suggestion": (
                "检查 NapCat QQNT 会话和 OneBot sendMsg 日志"
                if channel == "napcat"
                else "检查目标配置、凭证和上游服务日志"
            ),
        }, 502
    return {
        "ok": True,
        "message": "测试推送成功发送",
        "channel": channel,
        "target": target,
    }, 200


def handle_test_push(handler, body: dict, on_test_push_cb) -> None:
    """POST /api/test_push 测试向各渠道发送测试消息。"""
    if on_test_push_cb is None:
        send_json(handler, {"ok": False, "errors": ["独立运行模式不支持测试推送"]}, 400)
        return
    parsed, err_resp = validate_test_push_request(body)
    if err_resp is not None or parsed is None:
        send_json(handler, err_resp[0], err_resp[1])
        return
    channel, target, text = parsed
    ok, err = on_test_push_cb(channel, target, text)
    payload, status = format_test_push_result(ok, err, channel, target)
    send_json(handler, payload, status)


def build_openid_status_payload(on_openid_cb) -> dict:
    from src import qq_openid
    snap = qq_openid.get_state()
    snap["available"] = on_openid_cb is not None
    return {"ok": True, **snap}


def handle_openid_status(handler, on_openid_cb) -> None:
    """GET /api/qq_openid/status 返回 OpenID 监听状态。"""
    send_json(handler, build_openid_status_payload(on_openid_cb))


def validate_openid_action_request(
    action: str, body: dict,
) -> tuple[tuple[str, str, str, str] | None, tuple[dict, int] | None]:
    if action == "stop":
        return ("stop", "", "", "user"), None
    app_id = str(body.get("app_id", "")).strip()
    secret = str(body.get("client_secret", "")).strip()
    bot_name = str(body.get("bot_name", "")).strip()
    source_bot_name = str(body.get("source_bot_name", "")).strip()
    if not app_id:
        return None, ({"ok": False, "errors": ["缺少 App ID"]}, 400)
    expected_key = ""
    if not secret:
        if source_bot_name:
            expected_key = f"{source_bot_name.upper()}_CLIENT_SECRET"
            secret = os.getenv(expected_key, "").strip()
        if not secret and bot_name:
            sec_key = f"{bot_name.upper()}_CLIENT_SECRET"
            expected_key = expected_key or sec_key
            secret = os.getenv(sec_key, "").strip()
        if not secret:
            secret = os.getenv("QQ_BOT_CLIENT_SECRET", "").strip() or os.getenv("QQ_OFFICIAL_BOT_CLIENT_SECRET", "").strip()
    if not secret:
        msg = (
            f"缺少 Client Secret，且 .env 中未找到 {expected_key}"
            if expected_key
            else "缺少 Client Secret 且 .env 中未找到"
        )
        return None, ({"ok": False, "errors": [msg]}, 400)
    mode = str(body.get("mode", "user")).strip().lower() or "user"
    if mode not in {"user", "group"}:
        return None, ({"ok": False, "errors": ["mode 只能是 user 或 group"]}, 400)
    return ("start", app_id, secret, mode), None


def handle_openid_action(handler, action: str, body: dict, on_openid_cb) -> None:
    """POST /api/qq_openid/start 或 /api/qq_openid/stop 控制 OpenID 监听器。"""
    if on_openid_cb is None:
        send_json(handler, {"ok": False, "errors": ["独立模式下不可用，请通过主程序启动"]}, 400)
        return
    parsed, err_resp = validate_openid_action_request(action, body)
    if err_resp is not None or parsed is None:
        send_json(handler, err_resp[0], err_resp[1])
        return
    act, app_id, secret, mode = parsed
    if act == "stop":
        ok, msg = on_openid_cb("stop", "", "")
        send_json(handler, {"ok": ok, "message": msg})
        return
    ok, msg = on_openid_cb("start", app_id, secret, mode)
    if not ok:
        send_json(handler, {"ok": False, "errors": [msg]}, 400)
        return
    send_json(handler, {"ok": True, "message": msg})


async def smart_parse_credentials_text(raw: str, account: str = "", group: str = "") -> dict:
    """智能解析用户粘贴的 cURL / Headers / Signin Payload 文本。"""
    # 彻底清洗 Windows cmd 特有的所有转义模式 (如 ^\^", ^", ^{, ^}, ^&, ^|, ^$)
    cleaned = (
        raw.replace(r'^\^"', '"')
        .replace(r'\^"', '"')
        .replace(r'^\^', '')
        .replace('^^', '^')
        .replace('^"', '"')
        .replace('^{', '{')
        .replace('^}', '}')
        .replace('^&', '&')
        .replace('^|', '|')
        .replace('^$', '$')
    )
    result = {"token": "", "cookie": "", "refresh_token": "", "extracted": []}

    group_type = (group or "").strip() or "nogizaka"
    acc_api_base = ""
    acc_web_origin = ""
    acc_app_tag = ""
    if account:
        try:
            import json5
            with open("config/config.json", "r", encoding="utf-8") as f:
                raw_cfg = json5.load(f)
            acc_data = raw_cfg.get("accounts", {}).get(account, {})
            cfg_group = acc_data.get("group_type") or acc_data.get("group")
            if cfg_group:
                group_type = cfg_group
            acc_api_base = acc_data.get("api_base") or ""
            acc_web_origin = acc_data.get("web_origin") or ""
            acc_app_tag = acc_data.get("app_tag") or ""
        except Exception:
            pass

    # 1. 检查是否包含 signin 请求体（用户在登录瞬间复制的 cURL）
    signin_match = (
        re.search(r'--data-raw\s+["\']?(\{.+?\})["\']?(?:\s+&|\s*$|\s+-)', cleaned, re.DOTALL)
        or re.search(r'-d\s+["\']?(\{.+?\})["\']?(?:\s+&|\s*$|\s+-)', cleaned, re.DOTALL)
        or re.search(r'--data-raw\s+["\'](\{.+?\})["\']', cleaned)
        or re.search(r'-d\s+["\'](\{.+?\})["\']', cleaned)
    )
    if "signin" in cleaned and signin_match:
        try:
            import json
            json_str = signin_match.group(1).strip()
            try:
                body_json = json.loads(json_str)
            except Exception:
                body_json = json.loads(json_str.replace(r'\"', '"'))

            # 从 cURL 中动态提取目标 URL（严格域名白名单，防止 SSRF 打向内网或任意第三方地址）
            from urllib.parse import urlparse as _urlparse

            _ALLOWED_SIGNIN_HOSTS = (
                "api.message.nogizaka46.com",
                "api.message.sakurazaka46.com",
                "api.message.hinatazaka46.com",
                "api.service.yodel-app.com",
            )
            _ALLOWED_GROUPS = {
                "",
                "nogizaka",
                "nogizaka46",
                "sakurazaka",
                "sakurazaka46",
                "hinatazaka",
                "hinatazaka46",
                "yodel",
            }
            norm_group = str(group_type or "").strip().lower()
            if norm_group not in _ALLOWED_GROUPS:
                return {"ok": False, "errors": [f"不支持的团体类型: {group_type!r}"]}
            url = ""
            url_m = re.search(r'(?:--url\s+["\']?|curl\s+["\']?)(https?://[^\s"\'>]+)', cleaned)
            if url_m and "signin" in url_m.group(1).lower():
                candidate_url = url_m.group(1).strip().strip('"').strip("'")
                parsed_cand = _urlparse(candidate_url)
                cand_host = (parsed_cand.hostname or "").lower()
                if parsed_cand.scheme == "https" and parsed_cand.username is None and parsed_cand.password is None and (
                    cand_host in _ALLOWED_SIGNIN_HOSTS
                    or cand_host.endswith(".nogizaka46.com")
                    or cand_host.endswith(".sakurazaka46.com")
                    or cand_host.endswith(".hinatazaka46.com")
                    or cand_host.endswith(".yodel-app.com")
                ):
                    url = candidate_url
            if not url:
                if acc_api_base:
                    url = f"{acc_api_base.rstrip('/')}/v2/signin"
                elif norm_group == "yodel" or "yodel" in cleaned.lower():
                    url = "https://api.service.yodel-app.com/v2/signin"
                else:
                    eff_group = norm_group or "nogizaka"
                    domain_part = eff_group if eff_group.endswith("46") else f"{eff_group}46"
                    url = f"https://api.message.{domain_part}.com/v2/signin"

            parsed_final = _urlparse(url)
            final_host = (parsed_final.hostname or "").lower()
            if (
                parsed_final.scheme != "https"
                or parsed_final.username is not None
                or parsed_final.password is not None
                or not (
                    final_host in _ALLOWED_SIGNIN_HOSTS
                    or final_host.endswith(".nogizaka46.com")
                    or final_host.endswith(".sakurazaka46.com")
                    or final_host.endswith(".hinatazaka46.com")
                    or final_host.endswith(".yodel-app.com")
                )
            ):
                return {"ok": False, "errors": [f"拒绝请求非官方登录地址: {final_host or url!r}"]}

            # 提取 app-id
            app_id = ""
            app_id_m = re.search(r'x-talk-app-id:\s*([^\r\n"\']+)', cleaned, re.IGNORECASE)
            if app_id_m:
                app_id = app_id_m.group(1).strip()
            if not app_id:
                if acc_app_tag:
                    app_id = f"jp.co.sonymusic.communication.{acc_app_tag} 2.5"
                elif group_type.lower() == "yodel" or "yodel" in url:
                    app_id = "jp.co.sonymusic.communication.yodel 2.5"
                else:
                    default_tag = (
                        "nogizaka"
                        if group_type.lower() in ("nogizaka", "nogizaka46")
                        else "keyakizaka"
                        if group_type.lower() in ("hinatazaka", "hinatazaka46", "sakurazaka", "sakurazaka46")
                        else group_type
                    )
                    app_id = f"jp.co.sonymusic.communication.{default_tag} 2.5"

            # 提取 origin 与 referer
            origin = ""
            origin_m = re.search(r'origin:\s*([^\r\n"\']+)', cleaned, re.IGNORECASE)
            if origin_m:
                origin = origin_m.group(1).strip()
            if not origin:
                if acc_web_origin:
                    origin = acc_web_origin.rstrip("/")
                elif group_type.lower() == "yodel" or "yodel" in url:
                    origin = "https://service.yodel-app.com"
                else:
                    domain_part = group_type if group_type.endswith("46") else f"{group_type}46"
                    origin = f"https://message.{domain_part}.com"

            headers = {
                "accept": "application/json",
                "content-type": "application/json",
                "origin": origin,
                "referer": origin + "/",
                "x-talk-app-id": app_id,
                "x-talk-app-platform": "web",
            }

            # 附带 cURL 中可能包含的前置 Cookie
            req_cookie_m = re.search(r'(?:-b|--cookie)\s+["\']([^"\']+)["\']', cleaned, re.IGNORECASE)
            if req_cookie_m:
                headers["cookie"] = req_cookie_m.group(1).strip()

            async with httpx.AsyncClient(timeout=12) as client:
                r = await client.post(url, headers=headers, json=body_json)
                if r.status_code == 200:
                    data = r.json()
                    if data.get("access_token"):
                        result["token"] = data["access_token"]
                        result["extracted"].append("access_token (由登录接口自动换取)")
                    cookies = []
                    for sc in r.headers.get_list("set-cookie"):
                        sc_part = sc.split(";")[0].strip()
                        if sc_part and "=" in sc_part:
                            cookies.append(sc_part)
                    if req_cookie_m:
                        for part in req_cookie_m.group(1).split(";"):
                            p_trim = part.strip()
                            if p_trim and "=" in p_trim:
                                cookies.append(p_trim)
                    if cookies:
                        from src.config.credentials import _clean_cookie_string
                        merged = {}
                        for c_item in cookies:
                            merged.update(_clean_cookie_string(c_item))
                        if merged:
                            result["cookie"] = "; ".join(f"{k}={v}" for k, v in merged.items())
                            result["extracted"].append("session Cookie (由登录响应下发，可长期自动续期)")
        except Exception as e:
            from src.logger import log_all
            log_all(f"⚠️ smart_parse 模拟登录请求失败: {type(e).__name__}: {e}", is_warning=True, exc=e)

    # 2. 提取所有 Authorization Bearer 或 access_token，并自动优选最新未过期的 Token
    if not result["token"]:
        token_candidates = []
        for m in re.finditer(r'(?:authorization|bearer)\s*[:=]?\s*(?:bearer\s+)?([a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-+/=]+)', cleaned, re.IGNORECASE):
            token_candidates.append(m.group(1).strip())
        for m in re.finditer(r'["\']?access_token["\']?\s*[:=]\s*["\']([a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-+/=]+)["\']', cleaned, re.IGNORECASE):
            token_candidates.append(m.group(1).strip())

        if token_candidates:
            from src.config.credentials import _decode_token_exp
            token_candidates = list(dict.fromkeys(token_candidates))
            token_candidates.sort(key=lambda t: _decode_token_exp(t) or 0, reverse=True)
            result["token"] = token_candidates[0]
            result["extracted"].append("Token (JWT)")

    # 2.1 若未匹配到三段式 JWT，则回退匹配任意通用 API Token (16 位以上)
    if not result["token"]:
        m = re.search(r'(?:authorization|bearer|x-access-token|token)\s*[:=]\s*(?:bearer\s+)?([a-zA-Z0-9_\-\.]{16,})', cleaned, re.IGNORECASE)
        if m:
            result["token"] = m.group(1).strip()
            result["extracted"].append("Token (API)")

    # 3. 提取并智能合并所有 Cookie (-b, --cookie, -H "cookie: ...", cookie: ..., Set-Cookie)
    if not result["cookie"]:
        cookie_candidates = []
        for m in re.finditer(r'(?:-b|--cookie)\s+["\']([^"\']+)["\']', cleaned, re.IGNORECASE):
            cookie_candidates.append(m.group(1).strip())
        for m in re.finditer(r'(?:-H|--header)\s+["\']cookie:\s*([^"\']+)["\']', cleaned, re.IGNORECASE):
            cookie_candidates.append(m.group(1).strip())
        for m in re.finditer(r'^cookie:\s*(.+)$', cleaned, re.IGNORECASE | re.MULTILINE):
            cookie_candidates.append(m.group(1).strip())
        for m in re.finditer(r'set-cookie:\s*([^;\r\n]+)', cleaned, re.IGNORECASE):
            cookie_candidates.append(m.group(1).strip())

        if cookie_candidates:
            from src.config.credentials import _clean_cookie_string
            merged_cookies = {}
            cookie_candidates.sort(key=lambda c: ("session=" in c.lower(), len(c)))
            for cand in cookie_candidates:
                parsed = _clean_cookie_string(cand)
                merged_cookies.update(parsed)

            if merged_cookies:
                result["cookie"] = "; ".join(f"{k}={v}" for k, v in merged_cookies.items())
                result["extracted"].append("Cookie")
                if "session" in merged_cookies:
                    result["extracted"].append("session (长期会话)")

    # 4. 提取 refresh_token
    if not result["refresh_token"]:
        m = re.search(r'["\']?refresh_token["\']?\s*[:=]\s*["\']([a-f0-9\-]{32,36})["\']', cleaned, re.IGNORECASE)
        if m:
            result["refresh_token"] = m.group(1).strip()
            result["extracted"].append("Refresh Token")

    return result
