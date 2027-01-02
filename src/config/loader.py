"""src/config/loader.py — 纯配置加载、三层合并、规范化与环境变量覆盖（无导入期 I/O 副作用）。"""

from __future__ import annotations

import copy as _copy
import json as _json
import os as _os
from pathlib import Path as _Path
import re as _re
import sys as _sys
from typing import Any as _Any
import uuid as _uuid

from src.delivery_policy import (
    normalize_social_card_mode as _normalize_social_card_mode,
    normalize_translation_mode as _normalize_translation_mode,
    resolve_live_flags as _resolve_live_flags,
)


def _atomic_copy_file(src: _Path, dst: _Path) -> None:
    """Atomically copy ``src`` to ``dst`` with fsync and temp-file replacement."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.{_os.getpid()}.{_uuid.uuid4().hex[:8]}.tmp")
    data = src.read_bytes()
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            _os.fsync(f.fileno())
        _os.replace(tmp, dst)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise

# ── 路径常量（运行时推导，不触发文件读取）─────────────────────────
_BASE_DIR = _Path(__file__).resolve().parent.parent.parent

try:
    from dotenv import load_dotenv as _load_dotenv

    _load_dotenv(_BASE_DIR / ".env")
except ImportError:
    pass


def resolve_config_paths(base_dir: _Path = _BASE_DIR) -> tuple[_Path, _Path, _Path]:
    """解析 config.json / config.example.json / config.schema.json 路径。"""
    env_cfg_path = _os.getenv("CONFIG_PATH")
    if env_cfg_path:
        cfg_path = _Path(env_cfg_path).resolve()
    else:
        cand1 = base_dir / "config" / "config.json"
        cand2 = base_dir / "data" / "config.json"
        cfg_path = cand2 if (not cand1.exists() and cand2.exists()) else cand1

    example_path = cfg_path.parent / "config.example.json"
    if not example_path.is_file():
        example_path = base_dir / "config" / "config.example.json"

    schema_path = cfg_path.parent / "config.schema.json"
    if not schema_path.is_file():
        schema_path = base_dir / "config" / "config.schema.json"

    return cfg_path, example_path, schema_path


_CONFIG_PATH, _EXAMPLE_PATH, _SCHEMA_PATH = resolve_config_paths(_BASE_DIR)


# ── 内置默认值（config.json 可覆盖，.env 可覆盖布尔开关）─────────
_DEFAULTS: dict[str, _Any] = {
    # QQ 官方 Bot
    "qq_official_token_url":    "https://bots.qq.com/app/getAppAccessToken",
    "qq_official_api_base":     "https://api.sgroup.qq.com",
    "qq_official_min_interval": 1.2,
    "qq_official_timeout":      15,
    "qq_official_media_timeout": 60,
    "qq_official_media_max_bytes": 26214400,
    "qq_official_bots":         [],
    # AI 翻译
    "gemini_api_key":           "",
    "zhipu_api_key":            "",
    "ai_providers":             [],
    "ai_routes":                {},
    "gemini_models": [
        {"name": "gemini-2.5-flash-lite",  "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent"},
        {"name": "gemini-2.5-flash",       "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"},
        {"name": "gemini-3.5-flash-lite",  "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"},
        {"name": "gemini-3.1-flash-lite",  "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"},
        {"name": "gemini-3.5-flash",       "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent"},
        {"name": "gemini-3-flash-preview", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3-flash-preview:generateContent"},
        {"name": "gemini-3.8-flash",       "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"},
        {"name": "gemini-3.7-flash",       "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.7-flash:generateContent"},
        {"name": "gemini-3.6-flash",       "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent"},
        {"name": "glm-4-flash",            "url": "https://open.bigmodel.cn/api/paas/v4/chat/completions"},
    ],
    "gemini_blog_models":       [],
    "gemini_primary_api_key":    "",
    "gemini_primary_models":     [],
    "gemini_primary_blog_models": [],
    "gemini_min_interval":      7.0,
    "translate_max_length":     2500,
    "translate_timeout":        90,
    "translate_total_timeout":  180,
    "enable_voice_transcription": True,
    "translate_voice_timeout":  60,
    "translate_voice_max_bytes": 18 * 1024 * 1024,
    # 图片打标签
    "enable_image_tagging":     False,
    "gemini_tag_models": [
        {"name": "gemini-3.5-flash-lite", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"},
        {"name": "gemini-3.1-flash-lite", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"},
    ],
    "gemini_tag_min_interval":  5.0,
    # 文件路径
    "cred_dir":                 "data/web_credentials",
    "time_record_dir":          "data/time_records",
    "sent_ids_dir":             "data/sent_ids",
    "error_log_file":           "logs/error_debug.log",
    "system_log_file":          "logs/system_info.log",
    "response_log_file":        "logs/response_debug.log",
    "audit_log_file":           "logs/audit.jsonl",
    "sent_ids_max":             500,
    # 账号与成员
    "accounts":                 {},
    "monitor_list":             [],
    # 并发 / 反爬
    "http_semaphore_limit":     3,
    "member_fetch_timeout_seconds": 60,
    "token_refresh_timeout_seconds": 30,
    "message_cycle_timeout_seconds": 900,
    "monitor_stale_seconds": 1800,
    "monitor_startup_grace_seconds": 300,
    "token_refresh_concurrency":              2,
    "token_refresh_network_cooldown_seconds": 90,
    "token_refresh_max_cooldown_seconds":     600,
    "qq_send_interval":         1.5,
    "napcat_send_timeout_seconds": 45,
    "token_refresh_before_seconds": 300,
    "backtrack_hours":          24,
    # Message 轮询节奏
    "day_start_hour":           7,
    "night_start_hour":         0,
    "sleep_start_hour":         2,
    "sleep_end_hour":           7,
    "day_interval":             [120, 180],
    "night_interval":           [1500, 1800],
    "enable_translation":       True,
    "enable_message_translation": True,
    "message_monitor_enabled":  False,
    "blog_card_mode":           "card_and_images",
    "social_card_mode":         "overview_card_and_media",
    # 消息过滤
    "skip_publish_types":       ["birthday"],
    "media_type_map":           {"video": "video", "voice": "record", "image": "image", "picture": "image"},
    # 调试
    "debug_log_response":       True,
    "debug_log_qq_payload":     False,
    "qq_user_agent":            "Mozilla/5.0 (Windows NT; Windows NT 10.0; en-US) WindowsPowerShell/5.1",
    # 健康追踪
    "health_summary_interval":  10,
    "health_error_buffer":      50,
    "health_token_warn_seconds": 600,
    # 告警
    "alert_cooldown_seconds":   3600,
    # 网页管理端
    "web_admin_enabled":        False,
    "web_admin_host":           "127.0.0.1",
    "web_admin_port":           46046,
    "web_admin_origin":         "",
    # 消息归档
    "archive_enabled":          False,
    "archive_dir":              "data/archive",
    "archive_media":            True,
    # 每日运行摘要
    "daily_summary_enabled":    False,
    "daily_summary_hour":       23,
    # 账号系统
    "auth_enabled":             False,
    "auth_archive_public":      False,
    "auth_session_hours":       12,
    "auth_cookie_secure":       False,
    # 官方 Bot 指令
    "qq_commands_enabled":      False,
    "qq_commands_mode":         "configured",
    "qq_commands_allow":        [],
    "qq_commands_translate_social": True,
    # 通道
    "qq_bot_api":               "http://127.0.0.1:3000",
    "napcat_api_base":          "http://127.0.0.1:3000",
    "napcat_api_token":         "",
    "napcat_forward_user_id":   "",
    "napcat_forward_nickname":  "坂道监控",
    "enable_napcat_qq":         False,
    "enable_qq_official_bot":   False,
    "enable_tg_bot":            False,
    "tg_bots":                  [],
    "napcat_routes":            [],
    "napcat_inbound":           {
        "enabled": False,
        "transport": "http_post",
        "listen_host": "0.0.0.0",
        "listen_port": 46047,
        "event_path": "/api/napcat/events",
        "group_scope": "routes",
        "allowed_groups": [],
        "translate": False,
        "archive": False,
        "max_links_per_message": 1,
        "queue_size": 32,
        "workers": 2,
        "cooldown_seconds": 10,
        "dedupe_ttl_seconds": 900,
        "request_timeout_seconds": 180,
        "max_message_bytes": 65536,
    },
    "napcat_photo":             {
        "enabled": True,
        "group_scope": "routes",
        "allowed_groups": [],
        "cooldown_user_seconds": 8.0,
        "cooldown_group_seconds": 4.0,
    },
    "napcat_ai_chat":           {
        "enabled": False,
        "cpa_base_url": "",
        "cpa_api_key": "",
        "cpa_model": "gpt-5.6-luna",
        "cpa_endpoint": "/v1/chat/completions",
        "allowed_groups": [],
        "require_at": True,
        "trigger_keywords": ["奈央", "奈央酱", "なおなお"],
        "cooldown_user_seconds": 5.0,
        "cooldown_group_seconds": 3.0,
        "max_context_turns": 6,
        "context_ttl_seconds": 600.0,
        "max_query_length": 500,
        "workers": 2,
        "system_prompt": "",
    },
    # OneBot 登录画面 / 二维码只读抓取（默认关闭；密钥仅从 .env 读取）
    "onebot_qr":                {
        "enabled": False,
        "provider": "vnc",
        "vnc_host": "",
        "vnc_port": 5900,
        "http_url": "",
        "timeout_seconds": 10,
        "alert_send_snapshot": True,
        "command_cooldown_seconds": 10,
        "unreachable_alert_threshold": 3,
        "allow_vnc_click": False,
        "vnc_refresh_click": "",
        "click_wait_seconds": 1.5,
    },
    "napcat_media_base_url":    "",
    "napcat_media_signing_secret": "",
    # 访客 IP 安全与访问分析
    "security": {
        "enabled": True,
        "analytics_enabled": True,
        "ip_resolution": {
            "header_mode": "auto",
            "trusted_proxies": [
                "127.0.0.0/8",
                "::1/128",
                "10.0.0.0/8",
                "172.16.0.0/12",
                "192.168.0.0/16",
                "fc00::/7",
                "fe80::/10",
            ],
            "trusted_hops": 1,
            "proxy_secret_header": "X-Proxy-Secret",
            "trust_cf_header": False,
        },
        "rate_limit": {
            "enabled": True,
            "api_per_minute": 240,
            "auth_per_minute": 20,
        },
        "auto_ban": {
            "enabled": True,
            "scan_window_seconds": 120,
            "scan_threshold": 30,
            "probe_window_seconds": 300,
            "probe_threshold": 5,
            "ban_seconds": 1800,
        },
        "retention": {
            "detail_days": 30,
            "max_detail_rows": 500000,
        },
        "alerts": {
            "enabled": True,
            "on_auto_ban": True,
            "on_admin_new_ip": True,
            "cooldown_seconds": 1800,
        },
        "waf": {
            "enabled": True,
            "mode": "block",
            "auto_ban_on_hit": True,
            "ban_threshold": 1,
            "ban_seconds": 1800,
            "block_scanner_ua": True,
        },
        "geo_block": {
            "enabled": False,
            "blocked_countries": [],
            "exempt_authenticated": True,
        },
        "daily_summary_stats": True,
    },
    "proxy":                    "",
}


def _env(key: str, default: str = "") -> str:
    """读取环境变量，不存在时返回 default。"""
    return _os.getenv(key, default)


def _env_bool(key: str, default: bool = False) -> bool:
    """读取布尔环境变量，支持 1/true/yes/on 和 0/false/no/off。"""
    raw = _env(key, "1" if default else "0").strip().lower()
    return raw in {"1", "true", "yes", "y", "on"}


def _deep_merge(base: dict, override: dict) -> None:
    """深度合并 override 到 base（in-place）。"""
    for key, val in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(val, dict):
            _deep_merge(base[key], val)
        else:
            base[key] = val


def _split_napcat_api(raw_url: object) -> tuple[str, str]:
    """拆分旧版 NapCat 完整接口地址，返回 ``(基地址, access_token)``。"""
    raw = str(raw_url or "").strip()
    if not raw:
        return "", ""
    try:
        from urllib.parse import parse_qs, urlsplit, urlunsplit

        parsed = urlsplit(raw)
        query = parse_qs(parsed.query)
        token = (query.get("access_token") or [""])[0] or (query.get("token") or [""])[0]
        path = (parsed.path or "").rstrip("/")
        endpoint = path.rsplit("/", 1)[-1] if path else ""
        if endpoint in {"send_group_msg", "send_group_forward_msg", "get_status"}:
            path = path.rsplit("/", 1)[0] if "/" in path else ""
        base = urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))
        return (base or raw), str(token or "")
    except Exception:
        return raw, ""


def _normalize_config(raw: dict) -> dict:
    """检测旧格式 config.json，转换为新格式内部表示。"""
    is_old = "enable_napcat_qq" in raw or "monitor_list" in raw

    if not is_old:
        cfg = dict(raw)

        if isinstance(cfg.get("monitor_schedule"), dict):
            cfg["monitor_schedule"] = dict(cfg["monitor_schedule"])

        channels = cfg.pop("channels", {})
        cfg["enable_napcat_qq"]       = channels.get("napcat", False)
        cfg["enable_qq_official_bot"] = channels.get("qq_official", False)
        cfg["enable_tg_bot"]          = channels.get("tg", False)

        legacy_napcat_api = cfg.pop("napcat_api", None)
        napcat_base = str(cfg.get("napcat_api_base") or "").strip()
        napcat_token = str(cfg.get("napcat_api_token") or "").strip()
        if legacy_napcat_api and not napcat_base:
            napcat_base, legacy_token = _split_napcat_api(legacy_napcat_api)
            cfg["napcat_api_base"] = napcat_base
            if not napcat_token and legacy_token:
                cfg["napcat_api_token"] = legacy_token
                napcat_token = legacy_token
        elif napcat_base:
            normalized_base, embedded_token = _split_napcat_api(napcat_base)
            cfg["napcat_api_base"] = normalized_base
            if not napcat_token and embedded_token:
                cfg["napcat_api_token"] = embedded_token
        if cfg.get("napcat_api_base"):
            cfg["qq_bot_api"] = cfg["napcat_api_base"]
        elif legacy_napcat_api:
            cfg["qq_bot_api"] = legacy_napcat_api

        if "sleep_hours" in cfg:
            sh = cfg.pop("sleep_hours")
            cfg["sleep_start_hour"] = sh[0]
            cfg["sleep_end_hour"]   = sh[1]

        if "alert_cooldown" in cfg:
            cfg["alert_cooldown_seconds"] = cfg.pop("alert_cooldown")

        if "web_admin" in cfg:
            wa = cfg.pop("web_admin")
            if "enabled" in wa:
                cfg["web_admin_enabled"] = wa["enabled"]
            if "host" in wa:
                cfg["web_admin_host"] = wa["host"]
            if "port" in wa:
                cfg["web_admin_port"] = wa["port"]
            if "origin" in wa:
                cfg["web_admin_origin"] = wa["origin"]

        if "archive" in cfg:
            ar = cfg.pop("archive")
            if "enabled" in ar:
                cfg["archive_enabled"] = ar["enabled"]
            if "dir" in ar:
                cfg["archive_dir"] = ar["dir"]
            if "media" in ar:
                cfg["archive_media"] = ar["media"]

        if "daily_summary" in cfg:
            ds = cfg.pop("daily_summary")
            if "enabled" in ds:
                cfg["daily_summary_enabled"] = ds["enabled"]
            if "hour" in ds:
                cfg["daily_summary_hour"] = ds["hour"]

        if "qq_commands" in cfg:
            qc = cfg.pop("qq_commands")
            if "enabled" in qc:
                cfg["qq_commands_enabled"] = qc["enabled"]
            if "mode" in qc:
                cfg["qq_commands_mode"] = qc["mode"]
            if "allow_openids" in qc:
                cfg["qq_commands_allow"] = qc["allow_openids"]
            if "translate_social" in qc:
                cfg["qq_commands_translate_social"] = qc["translate_social"]

        if "auth" in cfg:
            au = cfg.pop("auth")
            if "enabled" in au:
                cfg["auth_enabled"] = au["enabled"]
            if "archive_public" in au:
                cfg["auth_archive_public"] = au["archive_public"]
            if "session_hours" in au:
                cfg["auth_session_hours"] = au["session_hours"]
            if "cookie_secure" in au:
                cfg["auth_cookie_secure"] = au["cookie_secure"]

        if "translate" in cfg:
            cfg["enable_translation"] = cfg.pop("translate")

        if "message_monitor" in cfg:
            mm = cfg.pop("message_monitor")
            if isinstance(mm, dict):
                if "enabled" in mm:
                    cfg["message_monitor_enabled"] = mm["enabled"]
                if "translate" in mm and mm["translate"] is not None:
                    cfg["enable_message_translation"] = bool(mm["translate"])
            elif isinstance(mm, bool):
                cfg["message_monitor_enabled"] = mm

        if "image_tagging" in cfg:
            cfg["enable_image_tagging"] = cfg.pop("image_tagging")

        if "blog_monitor" in cfg and isinstance(cfg["blog_monitor"], dict):
            if "card_mode" in cfg["blog_monitor"]:
                cfg["blog_card_mode"] = cfg["blog_monitor"]["card_mode"]

        # 社媒卡片推送模式（social.card_mode → social_card_mode）
        if "social" in cfg and isinstance(cfg["social"], dict):
            if "card_mode" in cfg["social"] and not cfg.get("social_card_mode"):
                normalized_sm = _normalize_social_card_mode(cfg["social"]["card_mode"])
                if normalized_sm:
                    cfg["social_card_mode"] = normalized_sm
        if cfg.get("social_card_mode"):
            normalized_top_sm = _normalize_social_card_mode(cfg.get("social_card_mode"))
            if normalized_top_sm:
                cfg["social_card_mode"] = normalized_top_sm

        if "onebot_qr" in cfg and isinstance(cfg["onebot_qr"], dict):
            qr_cfg = dict(cfg["onebot_qr"])
            for secret_key in ("password", "vnc_password", "token", "http_token"):
                qr_cfg.pop(secret_key, None)
            cfg["onebot_qr"] = qr_cfg

        if "monitor" in cfg:
            accounts = cfg.get("accounts", {})
            normalized = []
            legacy_tg_chats: dict[str, list[str]] = {}
            legacy_napcat_groups: dict[int | str, list[str]] = {}

            for m in cfg["monitor"]:
                acc_name = m.get("account") or ""
                acc = accounts.get(acc_name, {}) if acc_name else {}
                normalized.append({
                    "account_id":    acc_name,
                    "group_type":    acc.get("group", ""),
                    "m_id":          str(m.get("id") or ""),
                    "m_name":        m.get("name", ""),
                    "target_groups": m.get("groups", []),
                    "tg_chat_id":    str(m.get("tg", "")).strip(),
                    "social":        m.get("social", {}),
                })

                m_name = m["name"]
                if "tg" in m and m["tg"]:
                    chat_id = str(m["tg"]).strip()
                    if chat_id:
                        legacy_tg_chats.setdefault(chat_id, []).append(m_name)
                if "groups" in m and m["groups"]:
                    for gid in m["groups"]:
                        legacy_napcat_groups.setdefault(gid, []).append(m_name)

            cfg["monitor_list"] = normalized
            del cfg["monitor"]

            if "tg_bots" not in cfg and legacy_tg_chats:
                cfg["tg_bots"] = []
                for i, (chat_id, members) in enumerate(legacy_tg_chats.items()):
                    cfg["tg_bots"].append({
                        "name": f"tg_bot_{i+1}",
                        "target_chat": chat_id,
                        "member_filter": members,
                        "push_blog": True,
                        "push_alert": True if i == 0 else False,
                    })
            if "napcat_routes" not in cfg and legacy_napcat_groups:
                cfg["napcat_routes"] = []
                for gid, members in legacy_napcat_groups.items():
                    cfg["napcat_routes"].append({
                        "group_id":       gid,
                        "push_message":   True,
                        "push_blog":      False,
                        "push_x":         True,
                        "push_instagram": True,
                        "push_tiktok":    True,
                        "push_live":      True,
                        "push_alert":     False,
                        "member_filter":  members,
                        "blog_filter":    [],
                        "social_filter":  [],
                    })

        if "napcat_routes" in cfg and isinstance(cfg["napcat_routes"], list):
            n_routes = []
            for r in cfg["napcat_routes"]:
                push_live, push_tiktok_live, push_showroom = _resolve_live_flags(r)
                n_route = {
                    "group_id":         r.get("group_id"),
                    "remark":           r.get("remark", ""),
                    "push_message":     bool(r.get("push_message", True)),
                    "push_blog":        bool(r.get("push_blog", False)),
                    "push_x":           bool(r.get("push_x", True)),
                    "push_instagram":   bool(r.get("push_instagram", True)),
                    "push_tiktok":      bool(r.get("push_tiktok", True)),
                    "push_live":        push_live,
                    "push_tiktok_live": push_tiktok_live,
                    "push_showroom":    push_showroom,
                    "push_alert":       bool(r.get("push_alert", False)),
                    "member_filter":    r.get("member_filter") or [],
                    "blog_filter":      r.get("blog_filter") or [],
                    "social_filter":    r.get("social_filter") or [],
                    "blog_card_mode":   str(r.get("blog_card_mode") or ""),
                    "social_card_mode": _normalize_social_card_mode(r.get("social_card_mode")),
                    "translation_mode": _normalize_translation_mode(r.get("translation_mode")),
                }
                if r.get("forward_user_id") is not None:
                    n_route["forward_user_id"] = r.get("forward_user_id")
                if r.get("forward_nickname") is not None:
                    n_route["forward_nickname"] = r.get("forward_nickname")
                n_routes.append(n_route)
            cfg["napcat_routes"] = n_routes

        return cfg

    legacy_cfg = dict(raw)
    legacy_endpoint = legacy_cfg.get("napcat_api") or legacy_cfg.get("qq_bot_api")
    if legacy_endpoint:
        base, token = _split_napcat_api(legacy_endpoint)
        legacy_cfg.setdefault("napcat_api_base", base)
        if token:
            legacy_cfg.setdefault("napcat_api_token", token)
        legacy_cfg.setdefault("qq_bot_api", base or legacy_endpoint)

    print(
        "⚠️  检测到旧格式 config.json。\n"
        "   系统将以兼容模式运行，建议迁移到新格式。\n"
        "   新格式示例见: docs/superpowers/specs/2026-07-25-config-simplification-design.md"
    )
    return legacy_cfg


def _match_account_credentials(cfg: dict) -> dict:
    """为每个账号自动从 .env 匹配凭证。"""
    accounts = cfg.get("accounts", {})
    for acc_id, acc in accounts.items():
        prefix = acc_id.upper()
        token = _env(f"{prefix}_TOKEN", "") or _env(f"ACCOUNT_{prefix}_TOKEN", "")
        cookie = _env(f"{prefix}_COOKIE", "") or _env(f"ACCOUNT_{prefix}_COOKIE", "")
        refresh = _env(f"{prefix}_REFRESH_TOKEN", "") or _env(f"ACCOUNT_{prefix}_REFRESH_TOKEN", "")

        if token:
            acc["init_token"] = token
        if cookie:
            acc["init_cookie"] = cookie

        if acc.get("auth") == "mobile":
            if refresh:
                acc["init_refresh_token"] = refresh
            else:
                global_refresh = _env("NOGIZAKA_REFRESH_TOKEN", "")
                if global_refresh:
                    acc["init_refresh_token"] = global_refresh

        if "auth" in acc:
            acc["auth_method"] = acc.pop("auth")
        else:
            acc.setdefault("auth_method", "web")
        if "group" in acc:
            acc["group_type"] = acc.pop("group")

        if str(acc.get("group_type", "")).lower() == "yodel":
            acc.setdefault("api_base", "https://api.service.yodel-app.com")
            acc.setdefault("web_origin", "https://service.yodel-app.com")
            acc.setdefault("app_tag", "yodel")

    return cfg


def _build_qq_official_bots(cfg: dict) -> dict:
    """构建 QQ 官方 Bot 列表。"""
    if not cfg.get("enable_qq_official_bot"):
        cfg["qq_official_bots"] = []
        return cfg

    declared = cfg.get("qq_official_bots") or []
    bots = []
    if declared:
        for b in declared:
            prefix = str(b["name"]).upper()
            push_live, push_tiktok_live, push_showroom = _resolve_live_flags(b)
            bots.append({
                "name":             b["name"],
                "remark":           b.get("remark", ""),
                "app_id":           b.get("app_id") or _env(f"{prefix}_APP_ID", ""),
                "client_secret":    _env(f"{prefix}_CLIENT_SECRET", ""),
                "target_openid":    b.get("target_openid") or _env(f"{prefix}_TARGET_OPENID", ""),
                "group_openid":     b.get("group_openid", ""),
                "push_message":     bool(b.get("push_message", True)),
                "push_blog":        bool(b.get("push_blog", False)),
                "push_x":           bool(b.get("push_x", True)),
                "push_instagram":   bool(b.get("push_instagram", True)),
                "push_tiktok":      bool(b.get("push_tiktok", True)),
                "push_live":        push_live,
                "push_tiktok_live": push_tiktok_live,
                "push_showroom":    push_showroom,
                "push_alert":       bool(b.get("push_alert", False)),
                "member_filter":    b.get("member_filter") or [],
                "blog_filter":      b.get("blog_filter") or [],
                "social_filter":    b.get("social_filter") or [],
                "blog_card_mode":   b.get("blog_card_mode", "card_and_images"),
                "social_card_mode": _normalize_social_card_mode(b.get("social_card_mode")),
                "translation_mode": _normalize_translation_mode(b.get("translation_mode")),
            })
    else:
        for i in range(1, 21):
            app_id = _env(f"QQ_OFFICIAL_BOT{i}_APP_ID", "")
            if not app_id:
                continue
            bots.append({
                "name":             f"bot_{i}",
                "remark":           "",
                "app_id":           app_id,
                "client_secret":    _env(f"QQ_OFFICIAL_BOT{i}_CLIENT_SECRET", ""),
                "target_openid":    _env(f"QQ_OFFICIAL_BOT{i}_TARGET_OPENID", ""),
                "push_message":     True,
                "push_blog":        False,
                "push_x":           True,
                "push_instagram":   True,
                "push_tiktok":      True,
                "push_live":        True,
                "push_tiktok_live": True,
                "push_showroom":    True,
                "push_alert":       False,
                "member_filter":    [],
                "blog_filter":      [],
                "social_filter":    [],
                "blog_card_mode":   "card_and_images",
                "social_card_mode": "",
                "translation_mode": "bilingual",
            })

    cfg["qq_official_bots"] = bots
    return cfg


def tg_token_env_key(name: str) -> str:
    """返回 Bot 名称对应的专属 Token 环境变量名。"""
    normalized = _re.sub(r"[^A-Z0-9_]", "_", str(name or "").strip().upper())
    normalized = _re.sub(r"_+", "_", normalized).strip("_")
    if not normalized:
        return ""
    if not normalized[0].isalpha():
        normalized = f"TG_BOT_{normalized}"
    if normalized == "TG_BOT":
        normalized = "TG_BOT_INSTANCE"
    return f"{normalized}_TOKEN"


def _build_tg_bots(cfg: dict) -> dict:
    """构建多 TG Bot 列表，每个 Bot 只读取自己的专属 Token。"""
    if not cfg.get("enable_tg_bot"):
        cfg["tg_bots"] = []
        return cfg

    declared = cfg.get("tg_bots") or []
    bots = []

    for b in declared:
        name = str(b.get("name", "")).strip()
        token_env = tg_token_env_key(name)
        token = _env(token_env, "") if token_env else ""
        push_live, push_tiktok_live, push_showroom = _resolve_live_flags(b)
        bots.append({
            "name":                b.get("name", ""),
            "remark":              b.get("remark", ""),
            "token":               token,
            "token_env":           token_env,
            "token_configured":    bool(token),
            "target_chat":         str(b.get("target_chat", "")).strip(),
            "push_message":        bool(b.get("push_message", True)),
            "push_blog":           bool(b.get("push_blog", False)),
            "push_x":              bool(b.get("push_x", True)),
            "push_instagram":      bool(b.get("push_instagram", True)),
            "push_tiktok":         bool(b.get("push_tiktok", True)),
            "push_live":           push_live,
            "push_tiktok_live":    push_tiktok_live,
            "push_showroom":       push_showroom,
            "push_alert":          bool(b.get("push_alert", False)),
            "push_security_alert": bool(b.get("push_security_alert", False)),
            "member_filter":       b.get("member_filter") or [],
            "blog_filter":         b.get("blog_filter") or [],
            "social_filter":       b.get("social_filter") or [],
            "blog_card_mode":      b.get("blog_card_mode", "card_and_images"),
            "social_card_mode":    _normalize_social_card_mode(b.get("social_card_mode")),
            "translation_mode":    _normalize_translation_mode(b.get("translation_mode")),
        })

    cfg["tg_bots"] = bots
    return cfg


def _build_paths(cfg: dict) -> dict:
    """将 JSON 中的相对路径字符串拼接为项目根目录下的绝对路径。"""
    _path_keys = {
        "cred_dir", "time_record_dir", "sent_ids_dir",
        "error_log_file", "system_log_file", "response_log_file", "audit_log_file", "archive_dir",
    }
    for key in _path_keys:
        if key in cfg:
            cfg[key] = str(_BASE_DIR / cfg[key])
    return cfg


_KEY_TO_VAR: dict[str, str] = {
    "enable_napcat_qq":             "ENABLE_NAPCAT_QQ",
    "enable_qq_official_bot":       "ENABLE_QQ_OFFICIAL_BOT",
    "enable_tg_bot":                "ENABLE_TG_BOT",
    "qq_bot_api":                   "QQ_BOT_API",
    "napcat_api_base":              "NAPCAT_API_BASE",
    "napcat_api_token":             "NAPCAT_API_TOKEN",
    "napcat_forward_user_id":       "NAPCAT_FORWARD_USER_ID",
    "napcat_forward_nickname":      "NAPCAT_FORWARD_NICKNAME",
    "qq_user_agent":                "QQ_USER_AGENT",
    "qq_official_token_url":        "QQ_OFFICIAL_TOKEN_URL",
    "qq_official_api_base":         "QQ_OFFICIAL_API_BASE",
    "qq_official_min_interval":     "QQ_OFFICIAL_MIN_INTERVAL",
    "qq_official_timeout":          "QQ_OFFICIAL_TIMEOUT",
    "qq_official_media_timeout":    "QQ_OFFICIAL_MEDIA_TIMEOUT",
    "qq_official_media_max_bytes":  "QQ_OFFICIAL_MEDIA_MAX_BYTES",
    "qq_official_bots":             "QQ_OFFICIAL_BOTS",
    "accounts":                     "ACCOUNTS",
    "monitor_list":                 "MONITOR_LIST",
    "enable_translation":           "ENABLE_TRANSLATION",
    "enable_message_translation":   "ENABLE_MESSAGE_TRANSLATION",
    "enable_voice_transcription":   "ENABLE_VOICE_TRANSCRIPTION",
    "translate_voice_timeout":      "TRANSLATE_VOICE_TIMEOUT",
    "translate_voice_max_bytes":    "TRANSLATE_VOICE_MAX_BYTES",
    "skip_publish_types":           "SKIP_PUBLISH_TYPES",
    "media_type_map":               "MEDIA_TYPE_MAP",
    "day_start_hour":               "DAY_START_HOUR",
    "night_start_hour":             "NIGHT_START_HOUR",
    "sleep_start_hour":             "SLEEP_START_HOUR",
    "sleep_end_hour":               "SLEEP_END_HOUR",
    "monitor_schedule":             "MONITOR_SCHEDULE",
    "day_interval":                 "DAY_INTERVAL",
    "night_interval":               "NIGHT_INTERVAL",
    "backtrack_hours":              "BACKTRACK_HOURS",
    "alert_cooldown_seconds":       "ALERT_COOLDOWN_SECONDS",
    "web_admin_enabled":            "WEB_ADMIN_ENABLED",
    "web_admin_host":               "WEB_ADMIN_HOST",
    "web_admin_port":               "WEB_ADMIN_PORT",
    "web_admin_origin":             "WEB_ADMIN_ORIGIN",
    "archive_enabled":              "ARCHIVE_ENABLED",
    "archive_dir":                  "ARCHIVE_DIR",
    "archive_media":                "ARCHIVE_MEDIA",
    "daily_summary_enabled":        "DAILY_SUMMARY_ENABLED",
    "daily_summary_hour":           "DAILY_SUMMARY_HOUR",
    "qq_commands_enabled":          "QQ_COMMANDS_ENABLED",
    "qq_commands_mode":             "QQ_COMMANDS_MODE",
    "qq_commands_allow":            "QQ_COMMANDS_ALLOW",
    "qq_commands_translate_social": "QQ_COMMANDS_TRANSLATE_SOCIAL",
    "auth_enabled":                 "AUTH_ENABLED",
    "auth_archive_public":          "AUTH_ARCHIVE_PUBLIC",
    "auth_session_hours":           "AUTH_SESSION_HOURS",
    "auth_cookie_secure":           "AUTH_COOKIE_SECURE",
    "security":                     "SECURITY",
    "http_semaphore_limit":         "HTTP_SEMAPHORE_LIMIT",
    "member_fetch_timeout_seconds": "MEMBER_FETCH_TIMEOUT_SECONDS",
    "token_refresh_timeout_seconds": "TOKEN_REFRESH_TIMEOUT_SECONDS",
    "message_cycle_timeout_seconds": "MESSAGE_CYCLE_TIMEOUT_SECONDS",
    "monitor_stale_seconds":         "MONITOR_STALE_SECONDS",
    "monitor_startup_grace_seconds": "MONITOR_STARTUP_GRACE_SECONDS",
    "token_refresh_concurrency":              "TOKEN_REFRESH_CONCURRENCY",
    "token_refresh_network_cooldown_seconds": "TOKEN_REFRESH_NETWORK_COOLDOWN_SECONDS",
    "token_refresh_max_cooldown_seconds":     "TOKEN_REFRESH_MAX_COOLDOWN_SECONDS",
    "qq_send_interval":             "QQ_SEND_INTERVAL",
    "napcat_send_timeout_seconds":  "NAPCAT_SEND_TIMEOUT_SECONDS",
    "token_refresh_before_seconds": "TOKEN_REFRESH_BEFORE_SECONDS",
    "cred_dir":                     "CRED_DIR",
    "time_record_dir":              "TIME_RECORD_DIR",
    "sent_ids_dir":                 "SENT_IDS_DIR",
    "error_log_file":               "ERROR_LOG_FILE",
    "system_log_file":              "SYSTEM_LOG_FILE",
    "response_log_file":            "RESPONSE_LOG_FILE",
    "audit_log_file":               "AUDIT_LOG_FILE",
    "sent_ids_max":                 "SENT_IDS_MAX",
    "debug_log_response":           "DEBUG_LOG_RESPONSE",
    "debug_log_qq_payload":         "DEBUG_LOG_QQ_PAYLOAD",
    "gemini_api_key":               "GEMINI_API_KEY",
    "zhipu_api_key":                "ZHIPU_API_KEY",
    "ai_providers":                 "AI_PROVIDERS",
    "ai_routes":                    "AI_ROUTES",
    "gemini_models":                "GEMINI_MODELS",
    "gemini_blog_models":           "GEMINI_BLOG_MODELS",
    "gemini_primary_api_key":       "GEMINI_PRIMARY_API_KEY",
    "gemini_primary_models":        "GEMINI_PRIMARY_MODELS",
    "gemini_primary_blog_models":   "GEMINI_PRIMARY_BLOG_MODELS",
    "gemini_min_interval":          "GEMINI_MIN_INTERVAL",
    "translate_max_length":         "TRANSLATE_MAX_LENGTH",
    "translate_timeout":            "TRANSLATE_TIMEOUT",
    "translate_total_timeout":      "TRANSLATE_TOTAL_TIMEOUT",
    "health_summary_interval":      "HEALTH_SUMMARY_INTERVAL",
    "health_error_buffer":          "HEALTH_ERROR_BUFFER",
    "health_token_warn_seconds":    "HEALTH_TOKEN_WARN_SECONDS",
    "enable_image_tagging":         "ENABLE_IMAGE_TAGGING",
    "gemini_tag_models":            "GEMINI_TAG_MODELS",
    "gemini_tag_min_interval":      "GEMINI_TAG_MIN_INTERVAL",
    "message_monitor_enabled":      "MESSAGE_MONITOR_ENABLED",
    "platforms":                    "PLATFORMS",
    "blog_monitor":                 "BLOG_MONITOR",
    "blog_records":                 "BLOG_RECORDS",
    "blog_card_mode":               "BLOG_CARD_MODE",
    "social_card_mode":             "SOCIAL_CARD_MODE",
    "media":                        "MEDIA",
    "social":                       "SOCIAL",
    "napcat_routes":                "NAPCAT_ROUTES",
    "napcat_inbound":               "NAPCAT_INBOUND",
    "napcat_ai_chat":               "NAPCAT_AI_CHAT",
    "onebot_qr":                    "ONEBOT_QR",
    "napcat_media_base_url":         "NAPCAT_MEDIA_BASE_URL",
    "napcat_media_signing_secret":   "NAPCAT_MEDIA_SIGNING_SECRET",
    "tg_bots":                      "TG_BOTS",
    "proxy":                        "PROXY",
}

_VAR_TO_KEY: dict[str, str] = {var: key for key, var in _KEY_TO_VAR.items()}

_CONTAINER_KEYS = frozenset({
    "accounts", "monitor_list", "qq_official_bots",
    "ai_providers", "ai_routes",
    "gemini_models", "gemini_blog_models", "gemini_primary_models", "gemini_primary_blog_models", "gemini_tag_models",
    "skip_publish_types", "media_type_map",
    "platforms", "blog_monitor", "blog_records",
    "media", "social", "napcat_routes", "napcat_inbound", "napcat_ai_chat", "onebot_qr", "tg_bots",
    "monitor_schedule", "security",
})

_TYPE_CONVERTERS = {
    "skip_publish_types": set,
    "day_interval":       tuple,
    "night_interval":     tuple,
}


def _recursive_merge_dir(src: _Path, dst: _Path) -> None:
    """递归合并两个目录，移动所有文件并清理源目录。"""
    if not src.exists() or not src.is_dir():
        return
    import os
    import shutil
    dst.mkdir(parents=True, exist_ok=True)
    for root, _dirs, files in os.walk(str(src), topdown=False):
        r_path = _Path(root)
        rel = r_path.relative_to(src)
        target_root = dst / rel
        target_root.mkdir(parents=True, exist_ok=True)
        for f in files:
            s_file = r_path / f
            d_file = target_root / f
            if not d_file.exists():
                try:
                    shutil.move(str(s_file), str(d_file))
                except Exception:
                    pass
            else:
                try:
                    s_file.unlink()
                except Exception:
                    pass
        try:
            r_path.rmdir()
        except Exception:
            pass


def _migrate_legacy_data_dirs() -> None:
    """自动将根目录遗留的 state/ 和 messages/ 迁移合并至 data/ 统一管理。"""
    try:
        base = _BASE_DIR
        data_dir = base / "data"
        data_dir.mkdir(parents=True, exist_ok=True)

        state_dir = base / "state"
        if state_dir.exists() and state_dir.is_dir():
            _recursive_merge_dir(state_dir, data_dir)

        msg_dir = base / "messages"
        if msg_dir.exists() and msg_dir.is_dir():
            social_dir = data_dir / "social_media"
            social_dir.mkdir(parents=True, exist_ok=True)
            for item in list(msg_dir.iterdir()):
                norm_name = item.name.replace("_media", "")
                target = social_dir / norm_name
                if item.is_dir():
                    _recursive_merge_dir(item, target)
                else:
                    target_file = target / item.name
                    if not target_file.exists():
                        try:
                            import shutil
                            shutil.move(str(item), str(target_file))
                        except Exception:
                            pass
            try:
                if not any(msg_dir.iterdir()):
                    msg_dir.rmdir()
            except Exception:
                pass
    except Exception:
        pass


def _load_config(
    *,
    config_path: _Path | None = None,
    example_path: _Path | None = None,
    schema_path: _Path | None = None,
) -> dict:
    """三层加载配置：默认 → config.json → .env。"""
    target_cfg_path = config_path or _CONFIG_PATH
    target_example_path = example_path or _EXAMPLE_PATH
    target_schema_path = schema_path or _SCHEMA_PATH

    _migrate_legacy_data_dirs()
    cfg = _copy.deepcopy(_DEFAULTS)

    if not target_cfg_path.exists() and target_example_path.exists():
        try:
            _atomic_copy_file(target_example_path, target_cfg_path)
            print(f"[INFO ] ⚙️ 首次运行：已从 config.example.json 自动创建本地 {target_cfg_path.name}")
        except Exception:
            pass

    if target_cfg_path.exists() and target_cfg_path.stat().st_size == 0:
        _healed = False
        _bak = target_cfg_path.with_name(f"{target_cfg_path.name}.bak")
        if _bak.exists() and _bak.stat().st_size > 0:
            try:
                _atomic_copy_file(_bak, target_cfg_path)
                print(f"[WARN ] ⚠️ 检测到 {target_cfg_path.name} 为空文件（疑似异常掉电），已从备份 {_bak.name} 自动自愈恢复")
                _healed = True
            except Exception:
                pass
        if not _healed:
            _hist = target_cfg_path.parent / "history"
            if _hist.exists():
                for _s in sorted(_hist.glob("config-*.json"), reverse=True):
                    if _s.stat().st_size > 0:
                        try:
                            _atomic_copy_file(_s, target_cfg_path)
                            print(f"[WARN ] ⚠️ 检测到 {target_cfg_path.name} 为空文件，已从配置历史 {_s.name} 自动自愈恢复")
                            _healed = True
                            break
                        except Exception:
                            pass

    try:
        import json5 as _json5
    except ImportError:
        _sys.exit(
            "❌ 缺少依赖 json5，请执行: pip install json5\n"
            "   json5 用于解析 config.json 中的 JSONC 格式（支持注释）。"
        )

    try:
        with open(target_cfg_path, "r", encoding="utf-8") as f:
            raw = _json5.load(f)
    except FileNotFoundError:
        _sys.exit(f"❌ 找不到配置文件: {target_cfg_path}")
    except Exception as e:
        _bak = target_cfg_path.with_name(f"{target_cfg_path.name}.bak")
        _healed_raw = None
        if _bak.exists() and _bak.stat().st_size > 0:
            try:
                with open(_bak, "r", encoding="utf-8") as f:
                    _healed_raw = _json5.load(f)
                _atomic_copy_file(_bak, target_cfg_path)
                print(f"[WARN ] ⚠️ config.json 解析失败 ({e})，已从 {_bak.name} 自动自愈恢复")
            except Exception:
                pass
        if _healed_raw is None:
            _hist = target_cfg_path.parent / "history"
            if _hist.exists():
                for _s in sorted(_hist.glob("config-*.json"), reverse=True):
                    if _s.stat().st_size > 0:
                        try:
                            with open(_s, "r", encoding="utf-8") as f:
                                _healed_raw = _json5.load(f)
                            _atomic_copy_file(_s, target_cfg_path)
                            print(f"[WARN ] ⚠️ config.json 解析失败 ({e})，已从配置历史 {_s.name} 自动自愈恢复")
                            break
                        except Exception:
                            pass
        if _healed_raw is not None:
            raw = _healed_raw
        else:
            _sys.exit(f"❌ config.json 解析失败: {e}")

    try:
        import jsonschema as _jsonschema
    except ImportError:
        _sys.exit(
            "❌ 缺少依赖 jsonschema，请执行: pip install jsonschema\n"
            "   jsonschema 用于校验 config.json 的结构正确性。"
        )

    try:
        with open(target_schema_path, "r", encoding="utf-8") as f:
            schema = _json.load(f)
        _jsonschema.validate(raw, schema)
    except FileNotFoundError:
        _sys.exit(f"❌ 找不到 Schema 文件: {target_schema_path}")
    except _jsonschema.ValidationError as e:
        _sys.exit(
            f"❌ config.json 校验失败:\n"
            f"   错误: {e.message}\n"
            f"   位置: {' → '.join(str(p) for p in e.absolute_path) if e.absolute_path else '(根)'}\n"
            f"   请对照 config.schema.json 修正后重试。"
        )

    normalized = _normalize_config(raw)
    _deep_merge(cfg, normalized)
    cfg = _build_paths(cfg)

    cfg["gemini_api_key"] = _env("GEMINI_API_KEY", "")
    cfg["gemini_primary_api_key"] = _env("GEMINI_PRIMARY_API_KEY", "")
    cfg["zhipu_api_key"] = _env("ZHIPU_API_KEY", "")
    cfg["proxy"] = (
        (cfg.get("proxy") or "").strip()
        or _env("HTTP_PROXY")
        or _env("HTTPS_PROXY")
        or _env("ALL_PROXY")
        or _env("PROXY", "")
    )
    napcat_env_base = _env("NAPCAT_API_BASE").strip()
    napcat_env_token = _env("NAPCAT_API_TOKEN")
    napcat_env_api = _env("QQ_BOT_API") or _env("NAPCAT_API_URL")
    if napcat_env_base:
        cfg["napcat_api_base"] = napcat_env_base
        cfg["qq_bot_api"] = napcat_env_base
    elif napcat_env_api:
        legacy_base, legacy_token = _split_napcat_api(napcat_env_api)
        cfg["napcat_api_base"] = legacy_base
        cfg["qq_bot_api"] = napcat_env_api
        if legacy_token and not napcat_env_token:
            cfg["napcat_api_token"] = legacy_token
    if napcat_env_token:
        cfg["napcat_api_token"] = napcat_env_token

    if "napcat_ai_chat" in cfg and isinstance(cfg["napcat_ai_chat"], dict):
        chat_dict = cfg["napcat_ai_chat"]
        if _env("ENABLE_NAPCAT_AI_CHAT"):
            chat_dict["enabled"] = _env_bool("ENABLE_NAPCAT_AI_CHAT")
        if _env("CPA_BASE_URL"):
            chat_dict["cpa_base_url"] = _env("CPA_BASE_URL")
        if _env("CPA_API_KEY"):
            chat_dict["cpa_api_key"] = _env("CPA_API_KEY")
        if _env("CPA_MODEL"):
            chat_dict["cpa_model"] = _env("CPA_MODEL")
        if _env("CPA_ENDPOINT"):
            chat_dict["cpa_endpoint"] = _env("CPA_ENDPOINT")
        if _env("CPA_ALLOWED_GROUPS"):
            raw_groups = _env("CPA_ALLOWED_GROUPS").replace("，", ",").split(",")
            chat_dict["allowed_groups"] = [g.strip() for g in raw_groups if g.strip()]

    cfg = _match_account_credentials(cfg)
    cfg = _build_qq_official_bots(cfg)
    cfg = _build_tg_bots(cfg)
    return cfg


def apply_env_overrides(cfg: dict[str, _Any], *, include_legacy_qq_bot: bool = False) -> dict[str, _Any]:
    """统一应用环境变量覆盖（初始加载与热重载共用同一实现）。"""
    if include_legacy_qq_bot:
        old_app_id = _env("QQ_OFFICIAL_APP_ID")
        qq_bots = cfg.get("qq_official_bots") or []
        if old_app_id and not any(isinstance(b, dict) and b.get("app_id") for b in qq_bots):
            cfg["qq_official_bots"] = [{
                "name":          "default",
                "app_id":        old_app_id,
                "client_secret": _env("QQ_OFFICIAL_CLIENT_SECRET"),
                "target_openid": _env("QQ_OFFICIAL_TARGET_OPENID"),
            }]

    cfg["enable_napcat_qq"] = _env_bool("ENABLE_NAPCAT_QQ", bool(cfg.get("enable_napcat_qq", False)))
    cfg["enable_qq_official_bot"] = _env_bool(
        "ENABLE_QQ_OFFICIAL_BOT", bool(cfg.get("enable_qq_official_bot", False))
    )
    cfg["enable_tg_bot"] = _env_bool("ENABLE_TG_BOT", bool(cfg.get("enable_tg_bot", False)))
    cfg["debug_log_qq_payload"] = _env_bool(
        "DEBUG_LOG_QQ_PAYLOAD", bool(cfg.get("debug_log_qq_payload", False))
    )

    napcat_base = _env("NAPCAT_API_BASE", str(cfg.get("napcat_api_base") or ""))
    napcat_token = _env("NAPCAT_API_TOKEN", str(cfg.get("napcat_api_token") or ""))
    legacy_napcat_env = _env("QQ_BOT_API") or _env("NAPCAT_API_URL")
    if legacy_napcat_env and not _env("NAPCAT_API_BASE"):
        legacy_base, legacy_token = _split_napcat_api(legacy_napcat_env)
        napcat_base = legacy_base
        if not _env("NAPCAT_API_TOKEN") and legacy_token:
            napcat_token = legacy_token

    cfg["napcat_api_base"] = napcat_base
    cfg["napcat_api_token"] = napcat_token
    cfg["qq_bot_api"] = napcat_base or _env("QQ_BOT_API", _env("NAPCAT_API_URL", str(cfg.get("qq_bot_api") or "")))
    cfg["napcat_forward_user_id"] = _env("NAPCAT_FORWARD_USER_ID", str(cfg.get("napcat_forward_user_id") or ""))
    cfg["napcat_forward_nickname"] = _env("NAPCAT_FORWARD_NICKNAME", str(cfg.get("napcat_forward_nickname") or ""))
    return cfg


def load_resolved_config_dict(
    *,
    config_path: _Path | None = None,
    example_path: _Path | None = None,
    schema_path: _Path | None = None,
    include_legacy_qq_bot: bool = True,
) -> dict[str, _Any]:
    """加载完整配置字典并执行类型转换与环境变量覆盖。"""
    raw_cfg = _load_config(
        config_path=config_path,
        example_path=example_path,
        schema_path=schema_path,
    )
    apply_env_overrides(raw_cfg, include_legacy_qq_bot=include_legacy_qq_bot)
    for key, converter in _TYPE_CONVERTERS.items():
        if key in raw_cfg and raw_cfg[key] is not None:
            raw_cfg[key] = converter(raw_cfg[key])
    return raw_cfg
