# ============================================================
# webui.py — 网页管理端：在浏览器里编辑 config.json 并热重载
# ============================================================
# 零新增依赖：用 stdlib http.server 跑在后台守护线程（与 watcher 同模式）。
# ============================================================
from __future__ import annotations

import json
import hmac
import os
from pathlib import Path
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs

from src.audit import record_event
from src.runtime_info import runtime_metadata

from src.webui_modules.config_service import (
    redact_sensitive_config,
    restore_sensitive_config,
    _FORBIDDEN_ENV_KEYS,
    _HISTORY_KEEP,
    _HISTORY_NAME_RE,
    _OPTIONAL_COMMENT,
    _OPTIONAL_ORDER,
    _SECRET_KEY_RE,
    _SECTIONS,
    _cred_status,
    _history_dir,
    _qq_bot_status,
    _quote_env,
    _rotate_account_creds,
    _snapshot_config,
    commit_config_and_secrets,
    config_state_revision,
    config_preview_diff,
    extract_touched_account_ids,
    redact_config_error_messages,
    redact_config_preview,
    _trigger_reload,
    _trigger_reload_report,
    list_config_history,
    save_config,
    serialize_config,
    set_on_reload_callback,
    update_env_file,
    validate_config,
    validate_secret_values,
)
from src.webui_modules.media_service import serve_file_range
from src.webui_modules.social_media_service import serve_signed_social_media
from src.webui_modules.static_handler import (
    ARCHIVE_HTML_PATH,
    INDEX_HTML_PATH,
    LOGIN_HTML_PATH,
    NOT_FOUND_HTML_PATH,  # noqa: F401
    V2_DIST_DIR,
    compress_if_supported,
    send_404,
    send_html,
    send_html_text,
    send_json,
    send_static,
    send_v2_asset,
)
from src.webui_modules.auth_handlers import (
    LOOPBACK_HOSTS,
    REFRESH_COOKIE,
    SESSION_COOKIE,
    api_token_ok,
    check_host,
    check_origin,
    cookie_refresh_token,
    cookie_token,
    current_user,
    get_client_ip,
    guard,
    handle_auth_me,
    handle_api_token_session,
    handle_change_password,
    handle_login,
    handle_logout,
    handle_refresh,
    handle_users_get,
    handle_users_write,
)
from src.webui_modules.system_handlers import (
    env_status as _env_status,
    handle_logs as _sys_handle_logs,
    handle_members as _sys_handle_members,
    handle_route_diagnostics as _sys_handle_route_diagnostics,
    handle_openid_action as _sys_handle_openid_action,
    handle_openid_status as _sys_handle_openid_status,
    handle_proxy_test as _sys_handle_proxy_test,
    handle_status as _sys_handle_status,
    handle_storage as _sys_handle_storage,
    handle_storage_clean as _sys_handle_storage_clean,
    handle_test_push as _sys_handle_test_push,
    smart_parse_credentials_text as _sys_smart_parse,
    tail_file as _tail_file,  # noqa: F401
)
from src.webui_modules.archive_handlers import (
    ARCHIVE_TYPES,
    BLOG_IMAGE_DIR,  # noqa: F401
    get_blog_db as _get_blog_db,  # noqa: F401
    handle_archive as _mod_handle_archive,
    warm_home_cache as _warm_archive_home_cache,
)
from src.webui_modules.social_handlers import (
    handle_ig_session_check as _social_handle_ig_session_check,
    handle_ig_session_clear as _social_handle_ig_session_clear,
    handle_ig_session_save as _social_handle_ig_session_save,
    handle_ig_session_status as _social_handle_ig_session_status,
    handle_subscriptions as _social_handle_subscriptions,
    handle_subscriptions_sync as _social_handle_subscriptions_sync,
)
from src.webui_modules.social_tool_handlers import (
    handle_manual_push as _social_tool_handle_manual_push,
    handle_parse_post as _social_tool_handle_parse_post,
    handle_preview_media as _social_tool_handle_preview_media,
)
from src.webui_modules.health_handlers import handle_health_probe as _handle_health_probe
from src.webui_modules.router import RouteTable
from src.webui_modules.secrets_handlers import handle_secrets_write as _handle_secrets_write
from src.webui_modules.theme_handlers import (
    get_default_frontend as _get_default_frontend,
    handle_blog_card_style_set as _handle_blog_card_style_set,
    handle_frontend_mode_set as _handle_frontend_mode_set,
    handle_theme_activate as _handle_theme_activate,
    handle_theme_delete as _handle_theme_delete,
    handle_theme_settings_set as _handle_theme_settings_set,
    handle_theme_spa_guide as _handle_theme_spa_guide,
    handle_theme_starter_zip as _handle_theme_starter_zip,
    handle_theme_upload as _handle_theme_upload,
    handle_themes_get as _handle_themes_get,
    resolve_spa_theme_entry as _resolve_spa_theme_entry,
    serve_custom_theme_asset as _serve_custom_theme_asset,
    serve_spa_theme_index as _serve_spa_theme_index,
)

__all__ = [
    "CONFIG_PATH",
    "ENV_PATH",
    "PROJECT_ROOT",
    "SCHEMA_PATH",
    "_FORBIDDEN_ENV_KEYS",
    "_HISTORY_KEEP",
    "_HISTORY_NAME_RE",
    "_OPTIONAL_COMMENT",
    "_OPTIONAL_ORDER",
    "_SECRET_KEY_RE",
    "_SECTIONS",
    "_cred_status",
    "_history_dir",
    "_qq_bot_status",
    "_quote_env",
    "_rotate_account_creds",
    "_snapshot_config",
    "commit_config_and_secrets",
    "config_state_revision",
    "config_preview_diff",
    "redact_config_error_messages",
    "redact_config_preview",
    "_trigger_reload",
    "_trigger_reload_report",
    "list_config_history",
    "save_config",
    "serialize_config",
    "set_on_reload_callback",
    "start_webui",
    "start_webui_async",
    "update_env_file",
    "validate_config",
    "validate_secret_values",
]

_BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = _BASE_DIR
CONFIG_PATH = _BASE_DIR / "config" / "config.json"
SCHEMA_PATH = _BASE_DIR / "config" / "config.schema.json"
ENV_PATH = _BASE_DIR / ".env"

_SESSION_COOKIE = SESSION_COOKIE
_REFRESH_COOKIE = REFRESH_COOKIE
_LOOPBACK_HOSTS = LOOPBACK_HOSTS

_on_reload_cb = None
_on_restart_cb = None
_on_poll_cb = None
_on_test_push_cb = None
_on_openid_cb = None
_on_test_push_async_cb = None
_on_openid_async_cb = None
_mutation_lock = threading.Lock()
_enforce_host_check = False
_RUNTIME_METADATA = runtime_metadata()


def _load_raw_config() -> dict:
    """从磁盘读取 config.json（JSONC），返回新格式对象。"""
    import json5
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json5.load(f)


def _read_expected_revision(handler, body: dict) -> str | None:
    """Require an explicit optimistic-concurrency token on config mutations."""
    expected = body.pop("expected_revision", None)
    if isinstance(expected, str) and expected.strip():
        if len(expected) == 64 and all(char in "0123456789abcdef" for char in expected):
            return expected
        handler._send_json({
            "ok": False,
            "error": "expected_revision_invalid",
            "message": "配置版本格式无效，请重新读取配置后再提交。",
        }, 400)
        return None
    handler._send_json({
        "ok": False,
        "error": "expected_revision_required",
        "message": "缺少配置版本，请重新读取配置后再提交。",
    }, 428)
    return None


def _check_expected_revision_locked(handler, expected: str) -> str | None:
    """Check config+env state while the caller holds ``_mutation_lock``."""
    try:
        current = config_state_revision(CONFIG_PATH, ENV_PATH)
    except Exception:
        handler._send_json({
            "ok": False,
            "error": "revision_unavailable",
            "message": "无法读取当前配置版本，请稍后重试。",
        }, 500)
        return None
    if not hmac.compare_digest(expected, current):
        handler._send_json({
            "ok": False,
            "error": "revision_conflict",
            "revision": current,
            "message": "配置或凭据已变化，请重新载入并合并草稿后再保存。",
        }, 409)
        return None
    return current


def _log_saved_reload(action: str, report: dict) -> None:
    from src.logger import log_all

    reload_state = report["reload"]
    if reload_state["config"] == "loaded":
        log_all(
            f"⚙️ 网页端{action}已保存，配置 facade 已加载；组件状态: "
            f"{reload_state['components']}"
        )
    else:
        log_all(
            f"⚠️ 网页端{action}已保存，但配置 facade 重载失败；"
            f"组件状态: {reload_state['components']}",
            is_error=True,
        )


def _validate_secret_commit_operations(body: dict) -> tuple[dict, dict, list[str], list[dict], list[str]]:
    """校验组合配置提交中的凭证操作，不返回任何凭证值到日志之外。"""
    config = body.get("config")
    updates = body.get("secret_updates") or {}
    removes = body.get("secret_removes") or []
    renames = body.get("secret_renames") or []
    errors: list[str] = []
    if not isinstance(config, dict):
        errors.append("缺少 config 对象")
        config = {}
    if not isinstance(updates, dict):
        errors.append("secret_updates 必须是对象")
        updates = {}
    if not isinstance(removes, list):
        errors.append("secret_removes 必须是数组")
        removes = []
    if not isinstance(renames, list):
        errors.append("secret_renames 必须是数组")
        renames = []

    errors.extend(validate_secret_values(updates) if updates else [])
    clean_removes: list[str] = []
    for key in removes:
        if not isinstance(key, str) or key in _FORBIDDEN_ENV_KEYS or not _SECRET_KEY_RE.match(key):
            errors.append(f"不允许删除的变量: {key!r}")
        else:
            clean_removes.append(key)

    clean_renames: list[dict[str, str]] = []
    for item in renames:
        if not isinstance(item, dict):
            errors.append("secret_renames 中每项必须是对象")
            continue
        old = str(item.get("from", "")).strip()
        new = str(item.get("to", "")).strip()
        keys = {old, new}
        if (not old or not new or old == new or
                any(k in _FORBIDDEN_ENV_KEYS or not _SECRET_KEY_RE.match(k) for k in keys)):
            errors.append(f"凭证迁移变量名无效: {old!r} -> {new!r}")
            continue
        clean_renames.append({"from": old, "to": new})

    update_keys = set(updates)
    remove_keys = set(clean_removes)
    rename_keys = {k for item in clean_renames for k in (item["from"], item["to"])}
    if update_keys & remove_keys:
        errors.append("secret_updates 与 secret_removes 不能包含相同变量")
    if (update_keys | remove_keys) & rename_keys:
        errors.append("secret_updates/secret_removes 不能与 secret_renames 交叉")
    if len(clean_renames) != len({(x["from"], x["to"]) for x in clean_renames}):
        errors.append("secret_renames 不能重复")
    if len(clean_removes) != len(removes):
        errors.append("secret_removes 中存在无效项")
    if len(clean_removes) != len(set(clean_removes)):
        errors.append("secret_removes 不能重复")
    rename_sources = [item["from"] for item in clean_renames]
    rename_targets = [item["to"] for item in clean_renames]
    if len(rename_sources) != len(set(rename_sources)):
        errors.append("secret_renames 的来源变量不能重复")
    if len(rename_targets) != len(set(rename_targets)):
        errors.append("secret_renames 的目标变量不能重复")
    if set(rename_sources) & set(rename_targets):
        errors.append("secret_renames 不能形成交叉迁移")
    return config, updates, clean_removes, clean_renames, errors


def _route_member_delivery_intents(handler: Any) -> None:
    if not (handler._current_user() or {}).get("username"):
        handler._send_json({"ok": False, "error": "authenticated_actor_required"}, 403)
        return
    from src.delivery_state import DeliveryStateError
    from src.member_send_intent import list_protected_send_intents

    try:
        intents = list_protected_send_intents()
    except DeliveryStateError:
        handler._send_json({"ok": False, "error": "delivery_state_unavailable"}, 503)
    else:
        handler._send_json({"ok": True, "intents": intents}, 200)


def _route_health_probe(handler: Any) -> None:
    path = handler.path.split("?", 1)[0]
    _handle_health_probe(
        handler,
        path,
        on_poll_cb=_on_poll_cb,
        runtime_metadata=_RUNTIME_METADATA,
    )


def _route_delete_route_diagnostics(handler: Any) -> None:
    handler._pending_headers = [*getattr(handler, "_pending_headers", []), ("Allow", "GET")]
    handler._send_json({"ok": False, "errors": ["请使用 GET 请求"]}, 405)


def _route_delete_archive(handler: Any, sub: str) -> None:
    _mod_handle_archive(handler, sub, handler._guard, handler._read_body_json)


def _route_delete_users(handler: Any, body: dict) -> None:
    handle_users_write(handler, body, "POST")


_GET_ROUTER = RouteTable()
_GET_ROUTER.add("GET", "/api/member-delivery/intents", _route_member_delivery_intents, need_admin=True)
_GET_ROUTER.add("GET", ("/api/health", "/api/health/status", "/api/health/live"), _route_health_probe)
_GET_ROUTER.add("GET", "/api/themes", _handle_themes_get)
_GET_ROUTER.add("GET", "/api/themes/starter.zip", _handle_theme_starter_zip)
_GET_ROUTER.add("GET", "/api/themes/spa-guide.md", _handle_theme_spa_guide)

_DELETE_ROUTER = RouteTable()
_DELETE_ROUTER.add("DELETE", "/api/route-diagnostics", _route_delete_route_diagnostics, need_admin=True)
_DELETE_ROUTER.add_prefix("DELETE", "/api/archive/", _route_delete_archive)
_DELETE_ROUTER.add_prefix("DELETE", "/api/themes/", _handle_theme_delete, need_admin=True)
_DELETE_ROUTER.add("DELETE", ("/api/users", "/api/auth/users"), _route_delete_users, parse_json=True)


def _prefer_v2_frontend() -> bool:
    """检查是否启用 Vue 3 默认入口（优先读取后台路由切换，回退 WEBUI_FRONTEND 环境变量；产物缺失时安全回退旧版）。"""
    if _get_default_frontend() != "v2":
        return False
    return (V2_DIST_DIR / "index.html").is_file()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "SakamichiWebUI/1.0"
    sys_version = ""
    timeout = 30

    def version_string(self) -> str:
        return self.server_version

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()
    _ARCHIVE_TYPES = ARCHIVE_TYPES

    def handle(self) -> None:
        try:
            super().handle()
        except (socket.timeout, TimeoutError):
            pass
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass
        except Exception as exc:
            from src.logger import log_all
            log_all(f"🚨 WebUI 请求未处理异常: {type(exc).__name__}: {exc}", is_error=True)

    # ── 兼容性代理方法 ─────────────────────────────────────
    def _query_params(self) -> dict[str, str]:
        qs = parse_qs(self.path.partition("?")[2])
        return {k: v[0] for k, v in qs.items() if v}

    def _compress_if_supported(self, data: bytes) -> tuple[bytes, dict[str, str]]:
        return compress_if_supported(self, data)

    def _send_json(self, obj: dict, code: int = 200) -> None:
        send_json(self, obj, code)

    def _check_host(self) -> bool:
        return check_host(self, _enforce_host_check)

    def _check_origin(self) -> bool:
        return check_origin(self)

    def _api_token_ok(self) -> bool:
        return api_token_ok(self)

    def _cookie_token(self) -> str:
        return cookie_token(self)

    def _cookie_refresh_token(self) -> str:
        return cookie_refresh_token(self)

    def _current_user(self) -> dict | None:
        return current_user(self)

    def _guard(self, need_admin: bool = True, is_page: bool = False, capability: str | None = None) -> bool:
        return guard(self, need_admin, is_page, capability=capability)

    def _check_auth(self) -> bool:
        return guard(self, need_admin=True)

    def _audit(self, event: str, outcome: str = "success", *, target: str = "", details: dict | None = None) -> None:
        user = self._current_user() or {}
        source_ip = get_client_ip(self)
        record_event(event, outcome=outcome, actor=user.get("username"), source_ip=source_ip,
                     target=target, details=details)

    def _send_static(self, name: str) -> None:
        send_static(self, name)

    def _send_html(self, file_path: Path, code: int = 200) -> None:
        send_html(self, file_path, code)

    def _send_404(self, message: str = "未知路径") -> None:
        send_404(self, message)

    def _send_html_text(self, title: str, message: str, code: int = 200, link: tuple[str, str] | None = None) -> None:
        send_html_text(self, title, message, code)

    def _handle_archive(self, sub: str) -> None:
        _mod_handle_archive(self, sub, self._guard, self._read_body_json)

    async def _smart_parse_credentials_text(self, raw: str, account: str = "", group: str = "") -> dict:
        if group:
            return await _sys_smart_parse(raw, account, group=group)
        return await _sys_smart_parse(raw, account)

    def _serve_file_range(self, path: Path) -> None:
        serve_file_range(self, path)

    def _read_body_json(self, max_bytes: int = 5 * 1024 * 1024):
        raw_length = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_length)
        except (TypeError, ValueError):
            self._send_json({"ok": False, "errors": ["Content-Length 必须是非负整数"]}, 400)
            return None
        if length < 0:
            self._send_json({"ok": False, "errors": ["Content-Length 必须是非负整数"]}, 400)
            return None
        if length == 0:
            return {}
        if length > max_bytes:
            self._send_json({"ok": False, "errors": [f"请求体过大（上限 {max_bytes // (1024 * 1024)}MB）"]}, 413)
            return None
        try:
            body = self.rfile.read(length)
        except (socket.timeout, TimeoutError):
            self._send_json({"ok": False, "errors": ["读取请求体超时"]}, 408)
            return None
        except (ConnectionResetError, BrokenPipeError):
            return None
        try:
            text = body.decode("utf-8")
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                import json5
                return json5.loads(text)
        except Exception as e:
            self._send_json({"ok": False, "errors": [f"JSON 解析失败: {e}"]}, 400)
            return None

    def _redirect(self, location: str) -> None:
        pending_headers = list(getattr(self, "_pending_headers", []))
        pending_cookies = list(getattr(self, "_pending_set_cookies", []))
        self._pending_headers = []
        self._pending_set_cookies = []
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        for key, value in pending_headers:
            self.send_header(key, value)
        for cookie in pending_cookies:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()

    # ── 路由派发 ──────────────────────────────────────────
    def do_GET(self) -> None:  # noqa: N802
        if not self._check_host():
            return
        path = self.path.split("?", 1)[0]

        # 0. 声明式路由（成员投递意图、健康与就绪探针等）
        if _GET_ROUTER.dispatch("GET", path, self):
            return

        # 1. 静态页面与资产
        if path in ("", "/", "/index.html"):
            from src.config.store import get_config
            sec = get_config().security
            user = self._current_user()
            if user is None and sec.auth_enabled and sec.auth_archive_public:
                self._redirect("/v2/archive" if _prefer_v2_frontend() else "/archive")
                return
            if not self._guard(need_admin=True, is_page=True):
                return
            if _prefer_v2_frontend():
                self._redirect("/v2/admin")
                return
            self._send_html(INDEX_HTML_PATH)
            return

        if path in ("/archive", "/archive.html"):
            if not self._guard(need_admin=False, is_page=True):
                return
            if _prefer_v2_frontend():
                self._redirect("/v2/archive")
                return
            self._send_html(ARCHIVE_HTML_PATH)
            return

        if path.startswith("/v2/themes/"):
            _serve_custom_theme_asset(self, path[len("/v2/themes/"):])
            return

        if path == "/v2" or path.startswith("/v2/"):
            sub = path[len("/v2"):].lstrip("/")
            if not sub.startswith("assets/") and sub not in ("login", "404"):
                if not self._guard(need_admin=False, is_page=True):
                    return
            # 仅访客归档站路径（"", "archive", "archive/*"）允许由 type="spa" 自定义主题接管；
            # /v2/admin*、/v2/login*、/v2/404、/v2/assets/* 永远走官方前端，防止第三方主题锁死管理后台。
            is_archive_page = sub in ("", "archive") or sub.startswith("archive/")
            if is_archive_page:
                raw_qs = self.path.split("?", 1)[1] if "?" in self.path else ""
                qs_map = parse_qs(raw_qs)
                preview_tid = (qs_map.get("preview_theme") or [""])[0].strip() or None
                from src.config.store import get_config
                if preview_tid and get_config().security.auth_enabled:
                    cur_u = self._current_user()
                    if not cur_u or cur_u.get("role") != "admin":
                        preview_tid = None
                spa_match = _resolve_spa_theme_entry(preview_theme_id=preview_tid)
                if spa_match is not None:
                    spa_tid, spa_entry = spa_match
                    _serve_spa_theme_index(self, spa_tid, spa_entry, preview=bool(preview_tid))
                    return
            send_v2_asset(self, sub)
            return

        if path == "/favicon.ico":
            self._send_static("admin_icon.svg")
            return

        if path in ("/login", "/login.html"):
            qs = self.path.split("?", 1)[1] if "?" in self.path else ""
            if _prefer_v2_frontend() and "v1=1" not in qs:
                self._redirect("/v2/login" + (f"?{qs}" if qs else ""))
                return
            self._send_html(LOGIN_HTML_PATH)
            return

        if path.startswith("/static/"):
            self._send_static(path[len("/static/"):])
            return

        # 远程 NapCat 使用短时效签名 URL 读取 NAS 上的社媒媒体，不依赖 WebUI 登录 Cookie。
        if path.startswith("/api/social/media/"):
            serve_signed_social_media(self, path)
            return

        if path.startswith("/api/social/preview_media/"):
            if not self._guard(need_admin=True):
                return
            token = path[len("/api/social/preview_media/"):].split("/", 1)[0]
            _social_tool_handle_preview_media(self, token, load_raw_config=_load_raw_config)
            return

        # 2. 鉴权与用户
        if path == "/api/auth/me":
            handle_auth_me(self)
            return
        if path in ("/api/auth/users", "/api/users"):
            handle_users_get(self)
            return

        # 3. 系统监控与运维
        if path in ("/api/status",):
            if not self._guard(need_admin=True):
                return
            _sys_handle_status(self, _on_poll_cb)
            return

        if path == "/api/logs":
            if not self._guard(need_admin=True):
                return
            _sys_handle_logs(self)
            return

        if path in ("/api/storage", "/api/system/storage"):
            if not self._guard(need_admin=True):
                return
            _sys_handle_storage(self)
            return

        if path == "/api/subscriptions":
            if not self._check_auth():
                return
            _social_handle_subscriptions(self)
            return

        if path == "/api/social/ig_session":
            if not self._check_auth():
                return
            _social_handle_ig_session_status(self)
            return

        if path == "/api/members":
            if not self._guard(need_admin=True):
                return
            _sys_handle_members(self, _load_raw_config)
            return

        if path == "/api/route-diagnostics":
            if not self._guard(need_admin=True):
                return
            _sys_handle_route_diagnostics(self)
            return

        if path == "/api/qq_openid/status":
            if not self._guard(need_admin=True):
                return
            _sys_handle_openid_status(self, _on_openid_cb)
            return

        # 4. 配置中心
        if path == "/api/config":
            if not self._guard(need_admin=True):
                return
            try:
                with _mutation_lock:
                    raw = _load_raw_config()
                    revision = config_state_revision(CONFIG_PATH, ENV_PATH)
            except Exception as e:
                self._send_json({"ok": False, "errors": [f"读取 config.json 失败: {type(e).__name__}"]}, 500)
                return
            self._send_json({
                "ok": True, "config": redact_sensitive_config(raw), "revision": revision,
                "cred_status": _cred_status(raw), "qq_bot_status": _qq_bot_status(raw),
                "env_status": _env_status(raw),
                # 只返回稳定的逻辑名称，避免暴露容器内绝对路径。
                "config_path": CONFIG_PATH.name,
                "auth_required": bool(os.getenv("WEB_ADMIN_TOKEN", "")),
                "can_restart": _on_restart_cb is not None,
                "can_poll": _on_poll_cb is not None,
                "can_test_push": _on_test_push_cb is not None,
            })
            return

        if path == "/api/config/schema":
            if not self._guard(need_admin=True):
                return
            try:
                with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
                    self._send_json({"ok": True, "schema": json.load(f)})
            except Exception as e:
                self._send_json({"ok": False, "errors": [f"读取 schema 失败: {e}"]}, 500)
            return

        if path == "/api/config/history":
            if not self._guard(need_admin=True):
                return
            name = self._query_params().get("name")
            if name:
                if not _HISTORY_NAME_RE.match(name):
                    self._send_json({"ok": False, "errors": [f"非法快照文件名: {name!r}"]}, 400)
                    return
                src = _history_dir(CONFIG_PATH) / name
                if not src.is_file():
                    self._send_json({"ok": False, "errors": [f"快照文件不存在: {name!r}"]}, 404)
                    return
                try:
                    import json5
                    with _mutation_lock:
                        snapshot_raw = json5.loads(src.read_text(encoding="utf-8"))
                        current_raw = _load_raw_config()
                    safe_content = json.dumps(
                        redact_config_preview(snapshot_raw), ensure_ascii=False, indent=2,
                    )
                    self._send_json({
                        "ok": True,
                        "name": name,
                        "content": safe_content,
                        "content_redacted": True,
                        "restore_uses_server_snapshot": True,
                        "preview": config_preview_diff(current_raw, snapshot_raw),
                    })
                except Exception as e:
                    self._send_json({"ok": False, "errors": [f"读取快照失败: {type(e).__name__}"]}, 500)
                return
            self._send_json({"ok": True, "history": list_config_history(CONFIG_PATH)})
            return

        if path == "/api/ai/presets":
            if not self._check_auth():
                return
            from src.webui_modules import ai_handlers
            payload, status = ai_handlers.handle_ai_presets()
            self._send_json(payload, status)
            return

        # 5. 归档与媒体
        if path.startswith("/api/archive/"):
            sub = path[len("/api/archive/"):]
            _mod_handle_archive(self, sub, self._guard, self._read_body_json)
            return

        if path.startswith("/avatar/"):
            sub = "avatar"
            _mod_handle_archive(self, sub, self._guard, self._read_body_json)
            return

        if path.startswith("/media/"):
            sub = "media/" + path[len("/media/"):]
            _mod_handle_archive(self, sub, self._guard, self._read_body_json)
            return

        if path.startswith("/blog_media/"):
            sub = "blog_media/" + path[len("/blog_media/"):]
            _mod_handle_archive(self, sub, self._guard, self._read_body_json)
            return

        if (
            _prefer_v2_frontend()
            and not path.startswith(("/api/", "/static/", "/media/", "/blog_media/", "/v2/"))
            and "." not in path.rsplit("/", 1)[-1]
        ):
            self._redirect("/v2/404")
            return

        self._send_404()

    def do_POST(self) -> None:  # noqa: N802
        if not self._check_host():
            return
        if not self._check_origin():
            return
        path = self.path.split("?", 1)[0]

        if path == "/api/route-diagnostics":
            if not self._guard(need_admin=True):
                return
            self._pending_headers = [*getattr(self, "_pending_headers", []), ("Allow", "GET")]
            self._send_json({"ok": False, "errors": ["请使用 GET 请求"]}, 405)
            return

        # 1. 登录认证
        if path == "/api/member-delivery/resolve":
            if not self._guard(need_admin=True):
                return
            actor = (self._current_user() or {}).get("username")
            if not actor:
                self._send_json({"ok": False, "error": "authenticated_actor_required"}, 403)
                return
            body = self._read_body_json()
            if body is None:
                return
            from src.delivery_state import DeliveryStateError
            from src.member_send_intent import resolve_held_intent

            try:
                if not isinstance(body, dict):
                    raise ValueError
                token, action, reason = (body.get(key) for key in ("token", "action", "reason"))
                if not all(isinstance(value, str) for value in (token, action, reason)):
                    raise ValueError
                if action == "authorize_resend" and body.get("acknowledge_duplicate_risk") is not True:
                    raise ValueError
                changed = resolve_held_intent(token, action, actor=actor, reason=reason)
            except ValueError:
                self._send_json({"ok": False, "error": "invalid_resolution"}, 400)
            except DeliveryStateError:
                self._send_json({"ok": False, "error": "delivery_state_unavailable"}, 503)
            else:
                self._send_json({"ok": changed}, 200 if changed else 409)
            return

        if path == "/api/auth/login":
            body = self._read_body_json()
            if body is not None:
                handle_login(self, body)
            return
        if path == "/api/auth/refresh":
            handle_refresh(self)
            return
        if path == "/api/auth/token-session":
            handle_api_token_session(self)
            return
        if path == "/api/auth/logout":
            handle_logout(self)
            return
        if path in ("/api/auth/change_password", "/api/auth/password"):
            body = self._read_body_json()
            if body is not None:
                handle_change_password(self, body)
            return
        if path in ("/api/users", "/api/auth/users"):
            body = self._read_body_json()
            if body is not None:
                handle_users_write(self, body, "POST")
            return

        if path == "/api/subscriptions/sync":
            if not self._check_auth():
                return
            if _social_handle_subscriptions_sync(self):
                self._audit("subscriptions.sync")
            return

        if path == "/api/social/ig_session":
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            expected_revision = _read_expected_revision(self, body)
            if expected_revision is None:
                return
            ok, cookie_count = _social_handle_ig_session_save(
                self, body, load_raw_config=_load_raw_config, trigger_reload=_trigger_reload_report,
                update_env_file=lambda values, **kwargs: update_env_file(values, path=ENV_PATH, **kwargs),
                mutation_lock=_mutation_lock, expected_revision=expected_revision,
                check_revision_locked=_check_expected_revision_locked,
                get_revision=lambda: config_state_revision(CONFIG_PATH, ENV_PATH),
            )
            if ok:
                self._audit("social.ig_session.save", details={"cookie_count": cookie_count})
            return

        if path == "/api/social/ig_session/check":
            if not self._check_auth():
                return
            _social_handle_ig_session_check(self, load_raw_config=_load_raw_config)
            return

        if path == "/api/social/ig_session/clear":
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            expected_revision = _read_expected_revision(self, body)
            if expected_revision is None:
                return
            if _social_handle_ig_session_clear(
                self, trigger_reload=_trigger_reload_report, update_env_file=update_env_file,
                mutation_lock=_mutation_lock, expected_revision=expected_revision,
                check_revision_locked=_check_expected_revision_locked,
                get_revision=lambda: config_state_revision(CONFIG_PATH, ENV_PATH),
                env_path=ENV_PATH,
            ):
                self._audit("social.ig_session.clear")
            return

        if path in ("/api/social/parse_post", "/api/social/manual_push"):
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            if path.endswith("/parse_post"):
                _social_tool_handle_parse_post(self, body, load_raw_config=_load_raw_config)
            else:
                _social_tool_handle_manual_push(self, body, load_raw_config=_load_raw_config)
            return

        # 2. 配置与密钥管理
        if path == "/api/reload":
            if not self._check_auth():
                return
            with _mutation_lock:
                report = _trigger_reload_report()
            from src.logger import log_all
            log_all("⟳ 网页端请求系统配置热重载")
            self._audit("config.reload", details={
                "reloaded": report["reloaded"],
                "components": report["reload"]["components"],
            })
            self._send_json({"ok": True, **report})
            return

        if path == "/api/secrets":
            self._handle_secrets()
            return

        if path == "/api/config/reveal":
            if not self._check_auth():
                return
            try:
                with _mutation_lock:
                    raw = _load_raw_config()
            except Exception as e:
                self._send_json({"ok": False, "errors": [f"读取 config.json 失败: {type(e).__name__}"]}, 500)
                return
            self._audit("config.reveal_sensitive", details={"reason": "admin_requested"})
            self._send_json({"ok": True, "config": raw})
            return

        if path in ("/api/config/rollback", "/api/config/restore"):
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            expected_revision = _read_expected_revision(self, body)
            if expected_revision is None:
                return
            filename = str(body.get("name") or body.get("filename", "")).strip()
            if not _HISTORY_NAME_RE.match(filename):
                self._send_json({"ok": False, "errors": [f"非法快照文件名: {filename!r}"]}, 400)
                return
            src = _history_dir(CONFIG_PATH) / filename
            if not src.is_file():
                self._send_json({"ok": False, "errors": [f"快照文件不存在: {filename!r}"]}, 404)
                return
            import json5
            try:
                with open(src, "r", encoding="utf-8") as f:
                    raw = json5.load(f)
            except Exception as e:
                self._send_json({"ok": False, "errors": [f"解析快照失败: {type(e).__name__}"]}, 500)
                return
            errors = redact_config_error_messages(
                validate_config(raw, schema_path=SCHEMA_PATH), raw,
            )
            if errors:
                self._send_json({"ok": False, "errors": errors}, 400)
                return
            with _mutation_lock:
                if _check_expected_revision_locked(self, expected_revision) is None:
                    return
                try:
                    save_config(raw, path=CONFIG_PATH)
                except Exception as e:
                    self._send_json({"ok": False, "errors": [f"写入 config.json 失败: {type(e).__name__}"]}, 500)
                    return
                revision = config_state_revision(CONFIG_PATH, ENV_PATH)
                report = _trigger_reload_report()
            _log_saved_reload("恢复历史配置", report)
            self._audit("config.restore", target=filename, details={
                "saved": True,
                "reloaded": report["reloaded"],
                "components": report["reload"]["components"],
            })
            self._send_json({
                "ok": True, "saved": True, "revision": revision, **report,
                "restored": filename, "restored_from": filename,
                "cred_status": _cred_status(raw), "qq_bot_status": _qq_bot_status(raw),
            })
            return

        # 3. 运维诊断与工具
        if path in ("/api/ai/providers/models", "/api/ai/providers/test"):
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            if not isinstance(body, dict):
                self._send_json({"ok": False, "errors": ["请求体必须是 JSON 对象"]}, 400)
                return
            import asyncio
            from src.webui_modules import ai_handlers
            if path == "/api/ai/providers/models":
                payload, status = asyncio.run(ai_handlers.handle_ai_providers_models(body))
            else:
                payload, status = asyncio.run(ai_handlers.handle_ai_providers_test(body))
            self._send_json(payload, status)
            return

        if path in ("/api/proxy/test", "/api/system/proxy/test"):
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            _sys_handle_proxy_test(self, body)
            return

        if path == "/api/themes/activate":
            if not self._guard(need_admin=True):
                return
            body = self._read_body_json()
            if body is None:
                return
            _handle_theme_activate(self, body)
            return

        if path == "/api/themes/frontend":
            if not self._guard(need_admin=True):
                return
            body = self._read_body_json()
            if body is None:
                return
            _handle_frontend_mode_set(self, body)
            return

        if path == "/api/themes/upload":
            if not self._guard(need_admin=True):
                return
            body = self._read_body_json(max_bytes=15 * 1024 * 1024)
            if body is None:
                return
            _handle_theme_upload(self, body)
            return

        if path == "/api/themes/settings":
            if not self._guard(need_admin=True):
                return
            body = self._read_body_json()
            if body is None:
                return
            _handle_theme_settings_set(self, body)
            return

        if path == "/api/themes/card-style":
            if not self._guard(need_admin=True):
                return
            body = self._read_body_json()
            if body is None:
                return
            _handle_blog_card_style_set(self, body)
            return

        if path in ("/api/storage/clean", "/api/system/storage/clean"):
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            _sys_handle_storage_clean(self, body)
            return

        if path in ("/api/restart", "/api/system/restart"):
            if not self._check_auth():
                return
            if _on_restart_cb is not None:
                self._audit("system.restart")
                threading.Thread(target=_on_restart_cb, name="restart_trigger", daemon=True).start()
                self._send_json({"ok": True, "message": "已触发系统优雅重启"})
            else:
                self._send_json({"ok": False, "errors": ["独立运行模式不支持通过网页重启"]}, 400)
            return

        if path in ("/api/poll", "/api/system/poll"):
            if not self._check_auth():
                return
            if _on_poll_cb is not None:
                _on_poll_cb()
                self._audit("system.poll")
                self._send_json({"ok": True, "message": "已触发立即巡查"})
            else:
                self._send_json({"ok": False, "errors": ["独立运行模式不支持立即巡查"]}, 400)
            return

        if path in ("/api/test_push", "/api/system/test_push"):
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            _sys_handle_test_push(self, body, _on_test_push_cb)
            return

        if path in ("/api/qq_openid/start", "/api/qq_openid/stop"):
            if not self._check_auth():
                return
            action = path.rsplit("/", 1)[1]
            body = self._read_body_json()
            if body is None:
                return
            _sys_handle_openid_action(self, action, body, _on_openid_cb)
            return

        if path in ("/api/accounts/verify",):
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            account = str(body.get("account", "")).strip()
            if not account:
                self._send_json({"ok": False, "errors": ["缺少 account 参数"]}, 400)
                return
            try:
                from src.config.credentials import verify_and_handshake_account
                import asyncio
                main_loop = None
                try:
                    from src.app import get_main_loop
                    main_loop = get_main_loop()
                except ImportError:
                    pass

                if main_loop is not None and main_loop.is_running():
                    fut = asyncio.run_coroutine_threadsafe(verify_and_handshake_account(account), main_loop)
                    h_ok, h_msg, h_details = fut.result(timeout=30)
                else:
                    h_ok, h_msg, h_details = asyncio.run(verify_and_handshake_account(account))
                self._send_json({"ok": h_ok, "msg": h_msg, "details": h_details})
            except Exception as e:
                self._send_json({"ok": False, "msg": f"验证异常: {e}"}, 500)
            return

        if path in ("/api/accounts/smart_parse",):
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            raw_text = str(body.get("raw", "")).strip()
            account = str(body.get("account", "")).strip()
            group = str(body.get("group", "")).strip()
            if not raw_text:
                self._send_json({"ok": False, "errors": ["缺少 raw 文本"]}, 400)
                return
            try:
                import asyncio
                main_loop = None
                try:
                    from src.app import get_main_loop
                    main_loop = get_main_loop()
                except ImportError:
                    pass

                coro = (
                    self._smart_parse_credentials_text(raw_text, account, group=group)
                    if group
                    else self._smart_parse_credentials_text(raw_text, account)
                )
                if main_loop is not None and main_loop.is_running():
                    fut = asyncio.run_coroutine_threadsafe(coro, main_loop)
                    res = fut.result(timeout=30)
                else:
                    res = asyncio.run(coro)
                self._send_json({"ok": True, **res})
            except Exception as e:
                self._send_json({"ok": False, "errors": [f"智能解析异常: {e}"]}, 500)
            return

        if path in ("/api/accounts/rename",):
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            old_id = str(body.get("old_id", "")).strip()
            new_id = str(body.get("new_id", "")).strip()
            if not old_id or not new_id:
                self._send_json({"ok": False, "errors": ["缺少 old_id 或 new_id 参数"]}, 400)
                return
            try:
                from src.config import credentials
                credentials.rename_account(old_id, new_id)
                from src.logger import log_all
                log_all(f"🔄 账号凭证与状态已同步重命名: {old_id} -> {new_id}")
                self._send_json({"ok": True, "old_id": old_id, "new_id": new_id})
            except Exception as e:
                self._send_json({"ok": False, "errors": [f"重命名账号失败: {e}"]}, 500)
            return

        # 4. 归档子路由 POST
        if path.startswith("/api/archive/"):
            sub = path[len("/api/archive/"):]
            _mod_handle_archive(self, sub, self._guard, self._read_body_json)
            return

        self._send_404()

    def do_PUT(self) -> None:  # noqa: N802
        if not self._check_host():
            return
        if not self._check_origin():
            return
        path = self.path.split("?", 1)[0]

        if path == "/api/route-diagnostics":
            if not self._guard(need_admin=True):
                return
            self._pending_headers = [*getattr(self, "_pending_headers", []), ("Allow", "GET")]
            self._send_json({"ok": False, "errors": ["请使用 GET 请求"]}, 405)
            return

        if path == "/api/config/commit":
            if not self._check_auth():
                return
            body = self._read_body_json()
            if body is None:
                return
            expected_revision = _read_expected_revision(self, body)
            if expected_revision is None:
                return
            raw, updates, removes, renames, op_errors = _validate_secret_commit_operations(body)
            try:
                with _mutation_lock:
                    _curr_raw = _load_raw_config()
                raw = restore_sensitive_config(raw, _curr_raw)
            except Exception:
                pass
            errors = redact_config_error_messages(
                list(op_errors) + validate_config(raw, schema_path=SCHEMA_PATH),
                raw,
                updates,
            )
            if errors:
                self._send_json({"ok": False, "errors": errors}, 400)
                return
            with _mutation_lock:
                if _check_expected_revision_locked(self, expected_revision) is None:
                    return
                try:
                    result = commit_config_and_secrets(
                        raw,
                        secret_updates=updates,
                        secret_removes=removes,
                        secret_renames=renames,
                        config_path=CONFIG_PATH,
                        env_path=ENV_PATH,
                    )
                except ValueError as e:
                    self._send_json({"ok": False, "errors": [f"组合提交失败: {e}"]}, 400)
                    return
                except Exception as e:
                    self._send_json({"ok": False, "errors": [f"组合提交失败: {type(e).__name__}"]}, 500)
                    return
                touched_keys = set(result.get("updated") or []) | set(result.get("removed") or [])
                for acc_id in extract_touched_account_ids(raw, touched_keys):
                    _rotate_account_creds(acc_id)
                revision = config_state_revision(CONFIG_PATH, ENV_PATH)
                report = _trigger_reload_report()
            _log_saved_reload("组合配置与 Bot 凭证", report)
            self._audit(
                "config.commit",
                details={
                    "saved": True,
                    "reloaded": report["reloaded"],
                    "components": report["reload"]["components"],
                    "updated": ",".join(result["updated"]),
                    "removed": ",".join(result["removed"]),
                    "renamed": len(result["renamed"]),
                },
            )
            try:
                latest = _load_raw_config()
            except Exception:
                latest = raw
            self._send_json({
                "ok": True, "saved": True, "revision": revision, **report,
                "updated": result["updated"],
                "removed": result["removed"],
                "renamed": result["renamed"],
                "cred_status": _cred_status(latest),
                "qq_bot_status": _qq_bot_status(latest),
                "env_status": _env_status(latest),
            })
            return

        if path == "/api/config/reveal":
            if not self._check_auth():
                return
            try:
                with _mutation_lock:
                    raw = _load_raw_config()
            except Exception as e:
                self._send_json({"ok": False, "errors": [f"读取 config.json 失败: {type(e).__name__}"]}, 500)
                return
            self._audit("config.reveal_sensitive", details={"reason": "admin_requested"})
            self._send_json({"ok": True, "config": raw})
            return

        if path == "/api/config":
            if not self._check_auth():
                return
            raw = self._read_body_json()
            if raw is None:
                return
            expected_revision = _read_expected_revision(self, raw)
            if expected_revision is None:
                return
            try:
                with _mutation_lock:
                    _curr_raw = _load_raw_config()
                raw = restore_sensitive_config(raw, _curr_raw)
            except Exception:
                pass
            errors = redact_config_error_messages(
                validate_config(raw, schema_path=SCHEMA_PATH), raw,
            )
            if errors:
                self._send_json({"ok": False, "errors": errors}, 400)
                return
            with _mutation_lock:
                if _check_expected_revision_locked(self, expected_revision) is None:
                    return
                try:
                    save_config(raw, path=CONFIG_PATH)
                except Exception as e:
                    self._send_json({"ok": False, "errors": [f"写入 config.json 失败: {type(e).__name__}"]}, 500)
                    return
                revision = config_state_revision(CONFIG_PATH, ENV_PATH)
                report = _trigger_reload_report()
            _log_saved_reload("配置", report)
            self._audit("config.update", details={
                "saved": True,
                "reloaded": report["reloaded"],
                "components": report["reload"]["components"],
            })
            self._send_json({
                "ok": True, "saved": True, "revision": revision, **report,
                "cred_status": _cred_status(raw), "qq_bot_status": _qq_bot_status(raw),
            })
            return

        if path in ("/api/users", "/api/auth/users"):
            body = self._read_body_json()
            if body is not None:
                handle_users_write(self, body, "PUT")
            return

        if path.startswith("/api/archive/"):
            sub = path[len("/api/archive/"):]
            _mod_handle_archive(self, sub, self._guard, self._read_body_json)
            return

        self._send_404()

    def do_DELETE(self) -> None:  # noqa: N802
        if not self._check_host():
            return
        if not self._check_origin():
            return
        path = self.path.split("?", 1)[0]

        if not _DELETE_ROUTER.dispatch("DELETE", path, self):
            self._send_404()

    def _handle_secrets(self) -> None:
        """写入凭证到 .env。"""
        _handle_secrets_write(self)

    def log_message(self, fmt: str, *args) -> None:
        pass


class _ThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    allow_reuse_port = getattr(socket, "SO_REUSEPORT", None) is not None

    def handle_error(self, request, client_address):
        ex_type, _, _ = sys.exc_info()
        if ex_type in (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            return
        super().handle_error(request, client_address)


def _prepare_webui_runtime(
    host: str | None,
    port: int | None,
    *,
    on_reload=None,
    on_restart=None,
    on_poll=None,
    on_test_push=None,
    on_openid=None,
    on_test_push_async=None,
    on_openid_async=None,
) -> tuple[str, int]:
    """初始化回调与监听地址，供 legacy 与 fastapi 两种启动路径共用。"""
    global _on_reload_cb, _on_restart_cb, _on_poll_cb, _on_test_push_cb, _on_openid_cb
    global _on_test_push_async_cb, _on_openid_async_cb, _enforce_host_check
    _on_reload_cb = on_reload
    set_on_reload_callback(on_reload)
    _on_restart_cb = on_restart
    _on_poll_cb = on_poll
    _on_test_push_cb = on_test_push
    _on_openid_cb = on_openid
    _on_test_push_async_cb = on_test_push_async
    _on_openid_async_cb = on_openid_async

    if host is None or port is None:
        from src.config.store import get_config
        runtime = get_config().runtime
        host = host or runtime.web_admin_host
        port = port if port is not None else runtime.web_admin_port

    _enforce_host_check = host in _LOOPBACK_HOSTS
    return host, int(port)


def _finalize_webui_startup(server: Any, host: str, *, prewarm_home: bool, engine_label: str) -> None:
    """触发可选缓存预热并打印统一的安全与监听启动日志。"""
    if prewarm_home:
        def _prewarm_archive_caches() -> None:
            _warm_archive_home_cache()
            try:
                from src.webui_modules.archive.gallery import warm_gallery_stats_cache
                warm_gallery_stats_cache()
            except Exception:
                pass

        threading.Thread(
            target=_prewarm_archive_caches,
            name="archive-home-warmup",
            daemon=True,
        ).start()

    from src.config.store import get_config
    has_auth = False
    if get_config().security.auth_enabled:
        from src import auth as _auth
        if _auth.has_users():
            users = _auth.load_users()
            admins = sum(1 for u in users.values() if u.get("role") == "admin")
            hint = f"账号登录（{len(users)} 个用户 / {admins} 个管理员）"
            has_auth = True
        else:
            hint = "⚠️ 账号系统已启用但无用户，请执行 python tools/manage_users.py add <用户名>"
    elif os.getenv("WEB_ADMIN_TOKEN"):
        hint = "已启用 token 鉴权"
        has_auth = True
    else:
        hint = "无鉴权（仅限本机访问时可接受）"

    from src.logger import log_all
    if host not in _LOOPBACK_HOSTS and not has_auth:
        log_all(f"⚠️ [安全警告] 网页管理端监听非回环地址 ({host}) 且未启用密码或 Token 鉴权！", is_error=True)

    bound_port = server.server_address[1]
    engine_suffix = f" | 引擎: {engine_label}" if engine_label else ""
    try:
        if host in ("0.0.0.0", "::"):
            log_all(
                f"🌐 网页管理端已启动: 绑定 {host}:{bound_port} "
                f"（本地访问可用 http://127.0.0.1:{bound_port}/，远端按部署主机 IP 访问 | {hint}{engine_suffix}）"
            )
        else:
            log_all(f"🌐 网页管理端已启动: http://{host}:{bound_port}/ （{hint}{engine_suffix}）")
    except Exception:
        log_all(f"WebUI started: http://{host}:{bound_port}/ ({engine_label})")


def _resolve_server_mode() -> str:
    raw = os.getenv("WEBUI_SERVER", "fastapi").strip().lower()
    if raw in ("legacy", "fastapi"):
        return raw
    if raw:
        from src.logger import log_all
        log_all(f"⚠️ 无效的 WEBUI_SERVER={raw!r}，已安全回退为 fastapi", is_warning=True)
    return "fastapi"


def start_webui(
    host: str | None = None,
    port: int | None = None,
    on_reload=None,
    on_restart=None,
    on_poll=None,
    on_test_push=None,
    on_openid=None,
    on_test_push_async=None,
    on_openid_async=None,
    prewarm_home: bool = False,
):
    """启动网页管理端（默认 fastapi 同步兼容 Uvicorn 句柄；``WEBUI_SERVER=legacy`` 时应急回退旧线程服务）。"""
    host, port = _prepare_webui_runtime(
        host,
        port,
        on_reload=on_reload,
        on_restart=on_restart,
        on_poll=on_poll,
        on_test_push=on_test_push,
        on_openid=on_openid,
        on_test_push_async=on_test_push_async,
        on_openid_async=on_openid_async,
    )

    if _resolve_server_mode() == "fastapi":
        try:
            from src.webui_modules.asgi_app import start_fastapi_server_sync
        except ImportError as e:
            from src.logger import log_all
            log_all(
                f"⚠️ 未安装 FastAPI/Uvicorn 依赖（{e}），已自动回退 legacy 引擎；"
                "如需启用 FastAPI 请执行 pip install -r requirements.txt",
                is_warning=True,
            )
        else:
            try:
                server = start_fastapi_server_sync(host, port)
            except OSError as e:
                from src.logger import log_all
                log_all(f"🚨 网页管理端启动失败（{host}:{port}）: {e}", is_error=True)
                return None
            _finalize_webui_startup(server, host, prewarm_home=prewarm_home, engine_label="fastapi")
            return server

    try:
        _ThreadingHTTPServer.request_queue_size = 128
        server = _ThreadingHTTPServer((host, port), _Handler)
        server.daemon_threads = True
    except OSError as e:
        from src.logger import log_all
        log_all(f"🚨 网页管理端启动失败（{host}:{port}）: {e}", is_error=True)
        return None

    thread = threading.Thread(target=server.serve_forever, name="webui", daemon=True)
    thread.start()
    _finalize_webui_startup(server, host, prewarm_home=prewarm_home, engine_label="legacy")
    return server


async def start_webui_async(
    host: str | None = None,
    port: int | None = None,
    on_reload=None,
    on_restart=None,
    on_poll=None,
    on_test_push=None,
    on_openid=None,
    on_test_push_async=None,
    on_openid_async=None,
    prewarm_home: bool = False,
):
    """在运行中的 asyncio 主循环内启动网页管理端（默认 fastapi 嵌入式运行；``WEBUI_SERVER=legacy`` 时应急回退旧线程服务）。"""
    if _resolve_server_mode() != "fastapi":
        return start_webui(
            host=host,
            port=port,
            on_reload=on_reload,
            on_restart=on_restart,
            on_poll=on_poll,
            on_test_push=on_test_push,
            on_openid=on_openid,
            on_test_push_async=on_test_push_async,
            on_openid_async=on_openid_async,
            prewarm_home=prewarm_home,
        )

    try:
        from src.webui_modules.asgi_app import start_fastapi_server_async
    except ImportError as e:
        from src.logger import log_all
        log_all(
            f"⚠️ 未安装 FastAPI/Uvicorn 依赖（{e}），已自动回退 legacy 引擎；"
            "如需启用 FastAPI 请执行 pip install -r requirements.txt",
            is_warning=True,
        )
        return start_webui(
            host=host,
            port=port,
            on_reload=on_reload,
            on_restart=on_restart,
            on_poll=on_poll,
            on_test_push=on_test_push,
            on_openid=on_openid,
            prewarm_home=prewarm_home,
        )

    host, port = _prepare_webui_runtime(
        host,
        port,
        on_reload=on_reload,
        on_restart=on_restart,
        on_poll=on_poll,
        on_test_push=on_test_push,
        on_openid=on_openid,
        on_test_push_async=on_test_push_async,
        on_openid_async=on_openid_async,
    )
    try:
        server = await start_fastapi_server_async(host, port)
    except OSError as e:
        from src.logger import log_all
        log_all(f"🚨 网页管理端启动失败（{host}:{port}）: {e}", is_error=True)
        return None
    _finalize_webui_startup(server, host, prewarm_home=prewarm_home, engine_label="fastapi-embedded")
    return server


if __name__ == "__main__":
    from src.config.store import get_config
    from src.logger import log_all

    get_config()

    server = start_webui()
    if server is None:
        raise SystemExit(1)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.shutdown()
        server.server_close()
        log_all("✅ 网页管理端已停止")
