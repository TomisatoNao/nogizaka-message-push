"""
src/webui_modules/auth_handlers.py — WebUI 身份认证、会话与用户管理处理器

提供：
  1. Host 头校验（防 DNS rebinding）与 Origin 校验（防 CSRF）
  2. 会话 Cookie（短效 Session + 长效 RTR Refresh Token）与 API Token 鉴权
  3. 路由守卫与角色权限验证（_guard, _current_user）
  4. 登录、刷新、退出、当前用户信息与用户 CRUD 接口处理
"""

from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
import time
import uuid
from html import escape as html_escape
from urllib.parse import quote, urlparse

from src import auth as _auth
import src.config.config as cfg
from src.audit import record_event
from src.webui_modules.static_handler import send_json

SESSION_COOKIE = "sakamichi_session"
REFRESH_COOKIE = "sakamichi_refresh_token"
API_TOKEN_SESSION_USER = "(api-token-session)"
API_TOKEN_SESSION_MAX_SECONDS = 2 * 3600
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _login_request_id(handler) -> str:
    """为一次登录 POST 生成短 request_id，并复用到开始/结束日志。"""
    existing = str(getattr(handler, "_login_request_id", "") or "")
    if existing:
        return existing
    request_id = uuid.uuid4().hex[:12]
    handler._login_request_id = request_id
    return request_id


def _ip_fingerprint(ip: str) -> str:
    """仅用于日志定位的不可逆 IP 指纹，不把原始地址写入登录日志。"""
    return hashlib.sha256(str(ip or "?").encode("utf-8")).hexdigest()[:12]


def _audit(handler, event: str, outcome: str, *, actor: str | None = None,
           target: str | None = None, details: dict | None = None) -> None:
    """记录管理端安全事件；绝不传入请求体、密码或 Token。"""
    source_ip = get_client_ip(handler)
    record_event(event, outcome=outcome, actor=actor, source_ip=source_ip,
                 target=target, details=details)


def check_host(handler, enforce_host_check: bool = False) -> bool:
    """绑定回环地址时校验 Host 头（防 DNS rebinding）。"""
    if not enforce_host_check:
        return True
    host = handler.headers.get("Host", "")
    if host.startswith("["):  # IPv6: [::1]:46046
        hostname = host[1:].split("]", 1)[0]
    else:
        hostname = host.rsplit(":", 1)[0] if ":" in host else host
    if hostname in LOOPBACK_HOSTS:
        return True
    send_json(handler, {"ok": False, "errors": [f"拒绝非本机 Host: {host!r}"]}, 403)
    return False


def api_token_ok(handler) -> bool:
    """校验静态管理 Token（WEB_ADMIN_TOKEN）。

    Token 只允许通过请求头提交；将它放在 URL 中会泄露到浏览器历史、
    代理日志和 Referer。浏览器需要访问媒体时，可先调用
    /api/auth/token-session 换取 HttpOnly 会话 Cookie。
    """
    token = os.getenv("WEB_ADMIN_TOKEN", "").strip()
    if not token:
        return False
    headers = getattr(handler, "headers", None)
    if headers is None:
        return False
    supplied = headers.get("X-Auth-Token", "").strip() if hasattr(headers, "get") else ""
    if not supplied:
        authz = headers.get("Authorization", "").strip() if hasattr(headers, "get") else ""
        if authz.startswith("Bearer "):
            supplied = authz[7:].strip()
    return bool(supplied) and hmac.compare_digest(supplied, token)


def cookie_token(handler) -> str:
    """提取当前请求的 Session Token。"""
    headers = getattr(handler, "headers", None)
    if headers is None:
        return ""
    raw = headers.get("Cookie", "") if hasattr(headers, "get") else ""
    for part in raw.split(";"):
        name, _, value = part.strip().partition("=")
        if name == SESSION_COOKIE:
            return value
    return ""


def cookie_refresh_token(handler) -> str:
    """提取当前请求的 Refresh Token。"""
    headers = getattr(handler, "headers", None)
    if headers is None:
        return ""
    raw = headers.get("Cookie", "") if hasattr(headers, "get") else ""
    for part in raw.split(";"):
        name, _, value = part.strip().partition("=")
        if name == REFRESH_COOKIE:
            return value
    return ""


def current_user(handler) -> dict | None:
    """解析当前身份：会话 cookie 优先，其次 API token（视为 admin）。"""
    ttl = max(1, int(getattr(cfg, "AUTH_SESSION_HOURS", 2))) * 3600
    session_token = cookie_token(handler)
    sess = _auth.get_session(session_token)
    if sess:
        # 静态 API Token 换取的 Cookie 不做滑动续期，避免 Token 轮换后仍长期有效。
        if sess["username"] != API_TOKEN_SESSION_USER:
            sess = _auth.get_session(session_token, ttl_seconds=ttl) or sess
        return {"username": sess["username"], "role": sess["role"], "via": "session"}
    if api_token_ok(handler):
        return {"username": "(api-token)", "role": "admin", "via": "token"}
    return None


def _normalise_origin(value: str) -> tuple[str, str, int] | None:
    """返回可比较的 (scheme, hostname, port)，无效 Origin 返回 None。"""
    try:
        parsed = urlparse(value)
        scheme = parsed.scheme.lower()
        hostname = (parsed.hostname or "").lower()
        if scheme not in {"http", "https"} or not hostname or parsed.path not in ("", "/"):
            return None
        port = parsed.port or (443 if scheme == "https" else 80)
        return scheme, hostname, port
    except ValueError:
        return None


def _first_forwarded_value(handler, name: str) -> str:
    """取得逗号分隔代理头中的第一个值。"""
    headers = getattr(handler, "headers", None)
    if not headers:
        return ""
    return headers.get(name, "").split(",", 1)[0].strip()


def _is_trusted_proxy_peer(peer_ip: str) -> bool:
    """仅当直连来源属于本机回环或内网/Docker 反向代理网段时，才信任 X-Forwarded-For / X-Real-IP。"""
    import ipaddress

    raw = str(peer_ip or "").strip()
    if not raw or raw == "?":
        return False
    try:
        ip_obj = ipaddress.ip_address(raw)
        return bool(ip_obj.is_loopback or ip_obj.is_private or ip_obj.is_link_local)
    except ValueError:
        return False


def get_client_ip(handler) -> str:
    """提取客户端真实 IP：仅在来源为可信内网/本机反向代理时读取转发头，防止公网直连伪造绕过爆破锁定。"""
    client_addr = getattr(handler, "client_address", None)
    peer_ip = str(client_addr[0]) if (client_addr and len(client_addr) > 0) else ""

    if _is_trusted_proxy_peer(peer_ip):
        # 1. 优先读取 X-Forwarded-For（最左侧为原始客户端 IP）
        xff = _first_forwarded_value(handler, "X-Forwarded-For")
        if xff:
            if ":" in xff and not xff.startswith("[") and xff.count(":") == 1:
                xff = xff.split(":", 1)[0].strip()
            if xff:
                return xff
        # 2. 读取 X-Real-IP（Nginx / Lucky / Caddy 等反向代理常用）
        headers = getattr(handler, "headers", None)
        if headers:
            x_real = headers.get("X-Real-IP", "").strip()
            if x_real:
                if ":" in x_real and not x_real.startswith("[") and x_real.count(":") == 1:
                    x_real = x_real.split(":", 1)[0].strip()
                if x_real:
                    return x_real
    # 3. 回退到底层 TCP 套接字来源
    return peer_ip or "?"


def _proxy_scheme(handler) -> str | None:
    """读取可信反向代理通常添加的原始协议头。"""
    scheme = _first_forwarded_value(handler, "X-Forwarded-Proto").lower()
    return scheme if scheme in {"http", "https"} else None


def _public_host(handler) -> str:
    """优先使用代理保留的外部 Host，缺失时回退到请求 Host。"""
    return _first_forwarded_value(handler, "X-Forwarded-Host") or handler.headers.get("Host", "").strip()


def _normalise_host(value: str) -> tuple[str, int | None] | None:
    """解析 Host 头，端口为省略时保留 None，便于比较 HTTPS 默认端口。"""
    try:
        parsed = urlparse(f"//{value}")
        if not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("", "/"):
            return None
        return parsed.hostname.lower(), parsed.port
    except ValueError:
        return None


def _configured_origin() -> tuple[str, str, int] | None:
    configured = str(getattr(cfg, "WEB_ADMIN_ORIGIN", "") or "").strip()
    return _normalise_origin(configured) if configured else None


def _expected_origin(handler) -> tuple[str, str, int] | None:
    """取得公开 Origin；代理头存在时保留原始协议，直连默认 HTTP。"""
    configured = _configured_origin()
    if configured is not None:
        return configured
    scheme = _proxy_scheme(handler) or "http"
    return _normalise_origin(f"{scheme}://{_public_host(handler)}")


def check_origin(handler) -> bool:
    """校验写请求 Origin，支持保留 Host 的 HTTPS 反向代理自动部署。"""
    origin = handler.headers.get("Origin", "")
    if not origin:
        # 非浏览器 API 客户端通常不带 Origin；鉴权仍由 Cookie/API Token 完成。
        return True
    actual = _normalise_origin(origin)
    expected = _expected_origin(handler)
    if actual is not None and actual == expected:
        return True

    # 常见反向代理会传 X-Forwarded-Proto，从而走上面的严格完整 Origin
    # 比较。少数代理仅保留 Host 时，协议会在代理到后端的 HTTP 这一跳中丢失；
    # 此时仍可安全比较浏览器目标 Host（跨站请求的 Host 始终是本服务的地址）。
    # 若 Host 未保留端口，则只接受协议的默认端口，避免同域其他端口被放宽。
    # 显式 origin 和已提供协议头的部署始终保持严格的协议/端口比较。
    public_host = _normalise_host(_public_host(handler))
    if (
        actual is not None
        and _configured_origin() is None
        and _proxy_scheme(handler) is None
        and public_host is not None
        and actual[1] == public_host[0]
        and actual[2] == (public_host[1] or (443 if actual[0] == "https" else 80))
    ):
        return True
    send_json(handler, {"ok": False, "errors": [f"拒绝跨站请求 Origin: {origin!r}"]}, 403)
    return False


def _cookie(name: str, value: str, max_age: int) -> str:
    """统一构造会话 Cookie，并按 HTTPS 部署配置添加 Secure。"""
    parts = [f"{name}={value}", "Path=/", f"Max-Age={max(0, int(max_age))}", "HttpOnly", "SameSite=Lax"]
    if bool(getattr(cfg, "AUTH_COOKIE_SECURE", False)):
        parts.append("Secure")
    return "; ".join(parts)


def send_html_prompt(handler, title: str, message: str, code: int = 200, link: tuple[str, str] | None = None) -> None:
    """极简提示页（未登录 / 权限不足 / 未初始化）。"""
    extra = f'<p><a href="{link[0]}">{html_escape(link[1])}</a></p>' if link else ""
    body = (
        "<style>body{font-family:system-ui,sans-serif;background:#f5f6f8;color:#1c2333;"
        "display:flex;align-items:center;justify-content:center;height:100vh;margin:0}"
        "div{background:#fff;padding:32px 38px;border-radius:14px;max-width:520px;"
        "box-shadow:0 2px 12px rgba(0,0,0,.06);line-height:1.8}"
        "code{background:#f0f1f4;padding:2px 6px;border-radius:4px}"
        "a{color:#6d5bd0}</style>"
        f"<div><h2>{html_escape(title)}</h2><p>{html_escape(message)}</p>{extra}</div>"
    ).encode("utf-8")
    pending_headers = list(getattr(handler, "_pending_headers", []))
    pending_cookies = list(getattr(handler, "_pending_set_cookies", []))
    handler._pending_headers = []
    handler._pending_set_cookies = []
    handler.send_response(code)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    for key, value in pending_headers:
        handler.send_header(key, value)
    for cookie in pending_cookies:
        handler.send_header("Set-Cookie", cookie)
    handler.end_headers()
    handler.wfile.write(body)


def redirect(handler, location: str) -> None:
    """发送 302 重定向，并透传待下发的 Set-Cookie / 响应头避免吞掉 RTR 轮换令牌。"""
    pending_headers = list(getattr(handler, "_pending_headers", []))
    pending_cookies = list(getattr(handler, "_pending_set_cookies", []))
    handler._pending_headers = []
    handler._pending_set_cookies = []
    handler.send_response(302)
    handler.send_header("Location", location)
    handler.send_header("Content-Length", "0")
    for key, value in pending_headers:
        handler.send_header(key, value)
    for cookie in pending_cookies:
        handler.send_header("Set-Cookie", cookie)
    handler.end_headers()


def guard(handler, need_admin: bool = True, is_page: bool = False, capability: str | None = None) -> bool:
    """路由守卫。通过返回 True；否则已发送响应（页面 302 / API 401·403）返回 False。"""
    if not getattr(cfg, "AUTH_ENABLED", False):
        if not os.getenv("WEB_ADMIN_TOKEN", ""):
            return True
        if api_token_ok(handler):
            return True
        # 静态 Token 在浏览器中会先换成短效 HttpOnly Cookie，避免放入 localStorage 或 URL。
        user = current_user(handler)
        if user and user["username"] == API_TOKEN_SESSION_USER and user["role"] == "admin":
            return True
        # HTML 本身不含业务数据；放行后由 API 请求触发 Token 输入与换取会话。
        if is_page:
            return True
        send_json(handler, {"ok": False, "errors": ["未授权：X-Auth-Token 缺失或错误"]}, 401)
        return False

    if capability is None and not need_admin and getattr(cfg, "AUTH_ARCHIVE_PUBLIC", False):
        return True

    user = current_user(handler)
    if user is None and is_page:
        refresh_tk = cookie_refresh_token(handler)
        if refresh_tk:
            access_ttl = max(1, int(getattr(cfg, "AUTH_SESSION_HOURS", 2))) * 3600
            refresh_days = max(1, int(getattr(cfg, "AUTH_REFRESH_DAYS", 30)))
            try:
                refresh_days = _auth.refresh_token_ttl_days(refresh_tk, refresh_days)
                rot_user, new_access, new_refresh = _auth.verify_and_rotate_refresh_token(
                    refresh_tk,
                    access_ttl_seconds=access_ttl,
                    refresh_ttl_days=refresh_days,
                )
            except sqlite3.Error:
                send_html_prompt(handler, "认证服务暂时不可用", "请稍后重试。", 503)
                return False
            if rot_user:
                user = {"username": rot_user["username"], "role": rot_user["role"], "via": "refresh"}
                handler._pending_set_cookies = [
                    _cookie(SESSION_COOKIE, new_access, access_ttl),
                    _cookie(REFRESH_COOKIE, new_refresh, refresh_days * 86400),
                ]

    if user is not None:
        if capability is not None:
            if not _auth.has_permission(user, capability):
                if is_page:
                    send_html_prompt(
                        handler,
                        "权限不足",
                        f"当前账号 {user['username']} 未获得 [{capability}] 功能授权。",
                        403,
                        link=("/archive", "前往消息归档"),
                    )
                else:
                    meta = _auth.CAPABILITY_METADATA.get(capability, {})
                    cap_name = meta.get("name", capability)
                    send_json(handler, {"ok": False, "errors": [f"缺少所需权限: {cap_name}"]}, 403)
                return False
            return True

        if need_admin and user["role"] != "admin":
            if is_page:
                send_html_prompt(
                    handler,
                    "权限不足",
                    f"当前账号 {user['username']}（{user['role']}）只能访问归档。",
                    403,
                    link=("/archive", "前往消息归档"),
                )
            else:
                send_json(handler, {"ok": False, "errors": ["需要管理员权限"]}, 403)
            return False
        return True

    if not _auth.has_users():
        msg = "账号系统已启用但还没有任何用户。请在服务器上执行：python tools/manage_users.py add <用户名>"
        if is_page:
            send_html_prompt(handler, "尚未创建账号", msg, 503)
        else:
            send_json(handler, {"ok": False, "errors": [msg]}, 503)
        return False

    if is_page:
        redirect(handler, "/login?next=" + quote(handler.path, safe=""))
    else:
        send_json(handler, {"ok": False, "errors": ["未登录"]}, 401)
    return False


# ================================================================
# 认证路由处理
# ================================================================

def handle_auth_me(handler) -> None:
    """GET /api/auth/me 返回当前登录用户信息。"""
    auth_enabled = bool(getattr(cfg, "AUTH_ENABLED", False))
    archive_public = bool(getattr(cfg, "AUTH_ARCHIVE_PUBLIC", False))
    has_u = _auth.has_users()
    user = current_user(handler) if auth_enabled else None
    refresh_available = bool(cookie_refresh_token(handler)) if auth_enabled else False
    if not user:
        send_json(handler, {
            "ok": True,
            "auth_enabled": auth_enabled,
            "archive_public": archive_public,
            "has_users": has_u,
            "user": None,
            "authenticated": False,
            "refresh_available": refresh_available,
        }, 200)
        return
    capabilities = _auth.get_user_capabilities(user)
    translation_quota = _auth.get_translation_quota(user)
    send_json(handler, {
        "ok": True,
        "auth_enabled": auth_enabled,
        "archive_public": archive_public,
        "has_users": has_u,
        "authenticated": True,
        "user": {
            "username": user["username"],
            "role": user["role"],
            "capabilities": capabilities,
            "translation_quota": translation_quota,
        },
        "username": user["username"],
        "role": user["role"],
        "capabilities": capabilities,
        "translation_quota": translation_quota,
        "via": user.get("via", "session"),
        "refresh_available": refresh_available,
    }, 200)




def handle_login(handler, body: dict) -> None:
    """POST /api/auth/login 的可观测边界与异常兜底。"""
    request_id = _login_request_id(handler)
    ip = get_client_ip(handler)
    started = time.monotonic()
    from src.logger import log_all
    log_all(
        f"🔐 登录请求开始 | request_id={request_id} | ip_hash={_ip_fingerprint(ip)}"
    )
    try:
        _handle_login(handler, body)
    except (sqlite3.Error, TimeoutError) as exc:
        # 数据库锁或底层超时必须让浏览器收到明确响应，不能留下 Pending 请求。
        log_all(
            f"🚨 登录认证服务暂时不可用 | request_id={request_id} | "
            f"error={type(exc).__name__}",
            is_error=True,
        )
        send_json(handler, {
            "ok": False,
            "errors": ["认证服务暂时不可用，请稍后重试"],
            "request_id": request_id,
        }, 503)
    except Exception as exc:
        # 认证边界不能因异常而静默断开连接；详情只进服务端类型日志。
        log_all(
            f"🚨 登录请求异常 | request_id={request_id} | error={type(exc).__name__}: {exc}",
            is_error=True,
        )
        send_json(handler, {
            "ok": False,
            "errors": ["登录服务暂时不可用，请稍后重试"],
            "request_id": request_id,
        }, 500)
    finally:
        status = int(getattr(handler, "_last_response_code", 0) or 0)
        log_all(
            f"🔐 登录请求结束 | request_id={request_id} | status={status or 'no_response'} | "
            f"elapsed_ms={(time.monotonic() - started) * 1000:.0f}"
        )


def _handle_login(handler, body: dict) -> None:
    """实际校验用户名密码并派发会话 Cookie。"""
    if not getattr(cfg, "AUTH_ENABLED", False):
        send_json(handler, {"ok": False, "errors": ["账号系统未启用"]}, 400)
        return
    ip = get_client_ip(handler)
    ip_hash = _ip_fingerprint(ip)
    locked = _auth.is_locked_out(ip)
    if locked > 0:
        _audit(handler, "auth.login", "rate_limited", target="login")
        send_json(handler, {"ok": False, "errors": [f"登录失败次数过多，请 {int(locked // 60) + 1} 分钟后再试"]}, 429)
        return

    if not isinstance(body, dict):
        send_json(handler, {"ok": False, "errors": ["请求体必须是 JSON 对象"]}, 400)
        return

    username = str(body.get("username", ""))[:64]
    password = str(body.get("password", ""))[:256]
    user = _auth.authenticate(username, password)
    if user is None:
        _auth.record_failure(ip)
        _audit(handler, "auth.login", "denied", actor=username, target="login")
        from src.logger import log_all
        request_id = _login_request_id(handler)
        log_all(
            f"🔒 网页登录失败 | request_id={request_id} | username={username!r} | "
            f"ip_hash={ip_hash}",
            is_error=True,
        )
        send_json(handler, {"ok": False, "errors": ["用户名或密码错误"]}, 401)
        return

    _auth.clear_failures(ip)
    remember_raw = body.get("remember", True)
    remember = remember_raw if isinstance(remember_raw, bool) else str(remember_raw).strip().lower() in {"1", "true", "yes", "on"}
    access_ttl = max(1, int(getattr(cfg, "AUTH_SESSION_HOURS", 2))) * 3600
    refresh_days = max(1, int(getattr(cfg, "AUTH_REFRESH_DAYS", 30))) if remember else 1
    token, refresh_token = _auth.issue_login_tokens(
        user["username"], user["role"], access_ttl, refresh_days,
    )
    from src.logger import log_all
    request_id = _login_request_id(handler)
    log_all(
        f"🔓 网页登录成功 | request_id={request_id} | username={user['username']}（{user['role']}） | "
        f"ip_hash={ip_hash}"
    )
    _audit(handler, "auth.login", "success", actor=user["username"], target="login",
           details={"role": user["role"], "remember": remember})

    handler._pending_set_cookies = [
        _cookie(SESSION_COOKIE, token, access_ttl),
        _cookie(REFRESH_COOKIE, refresh_token, refresh_days * 86400),
    ]
    send_json(handler, {
        "ok": True,
        "user": user,
        "username": user["username"],
        "role": user["role"],
        "session_ttl_seconds": access_ttl,
    }, 200)


def handle_refresh(handler) -> None:
    """POST /api/auth/refresh 刷新 Session Token。"""
    body = handler._read_body_json() if hasattr(handler, "_read_body_json") else {}
    body = body if isinstance(body, dict) else {}
    r_token = cookie_refresh_token(handler) or str(body.get("refresh_token", "")).strip()
    if not r_token:
        _audit(handler, "auth.refresh", "denied", target="refresh",
               details={"reason": "missing"})
        send_json(handler, {"ok": False, "errors": ["缺少 Refresh Token"]}, 401)
        return

    access_ttl = max(1, int(getattr(cfg, "AUTH_SESSION_HOURS", 2))) * 3600
    refresh_days = max(1, int(getattr(cfg, "AUTH_REFRESH_DAYS", 30)))

    try:
        refresh_days = _auth.refresh_token_ttl_days(r_token, refresh_days)
        user, new_access, new_refresh = _auth.verify_and_rotate_refresh_token(
            r_token,
            access_ttl_seconds=access_ttl,
            refresh_ttl_days=refresh_days,
        )
    except sqlite3.Error:
        _audit(handler, "auth.refresh", "error", target="refresh",
               details={"reason": "storage_error"})
        send_json(handler, {"ok": False, "errors": ["认证存储暂时不可用，请稍后重试"]}, 503)
        return
    if not user:
        # 另一个标签页可能刚完成轮换。迟到的旧令牌请求不得把新 Cookie 清掉。
        _audit(handler, "auth.refresh", "denied", target="refresh",
               details={"reason": "invalid_or_rotated"})
        send_json(handler, {"ok": False, "errors": ["刷新令牌已失效，请重新登录"]}, 401)
        return

    handler._pending_set_cookies = [
        _cookie(SESSION_COOKIE, new_access, access_ttl),
        _cookie(REFRESH_COOKIE, new_refresh, refresh_days * 86400),
    ]
    _audit(handler, "auth.refresh", "success", actor=user["username"],
           target="refresh")
    send_json(handler, {
        "ok": True,
        "user": user,
        "username": user["username"],
        "role": user["role"],
        "session_ttl_seconds": access_ttl,
    }, 200)


def handle_api_token_session(handler) -> None:
    """将一次性的 WEB_ADMIN_TOKEN 请求头换成最长两小时的 HttpOnly 会话。"""
    if not api_token_ok(handler):
        _audit(handler, "auth.token_session", "denied", target="token-session")
        send_json(handler, {"ok": False, "errors": ["未授权：X-Auth-Token 缺失或错误"]}, 401)
        return
    access_ttl = min(
        API_TOKEN_SESSION_MAX_SECONDS,
        max(1, int(getattr(cfg, "AUTH_SESSION_HOURS", 2))) * 3600,
    )
    try:
        token = _auth.create_session(API_TOKEN_SESSION_USER, "admin", access_ttl)
    except sqlite3.Error:
        _audit(handler, "auth.token_session", "error", target="token-session",
               details={"reason": "session_storage_error"})
        send_json(handler, {"ok": False, "errors": ["认证存储暂时不可用，请稍后重试"]}, 503)
        return
    _audit(handler, "auth.token_session", "success", actor=API_TOKEN_SESSION_USER,
           target="token-session", details={"ttl_seconds": access_ttl})
    handler._pending_set_cookies = [_cookie(SESSION_COOKIE, token, access_ttl)]
    send_json(handler, {"ok": True, "session_ttl_seconds": access_ttl}, 200)


def handle_logout(handler) -> None:
    """POST /api/auth/logout 注销当前会话。"""
    user = current_user(handler) or {}
    s_token = cookie_token(handler)
    if s_token:
        _auth.destroy_session(s_token)
    r_token = cookie_refresh_token(handler)
    if r_token:
        _auth.destroy_refresh_token(r_token)

    handler._pending_set_cookies = [
        _cookie(SESSION_COOKIE, "", 0),
        _cookie(REFRESH_COOKIE, "", 0),
    ]
    handler._pending_headers = [
        ("Clear-Site-Data", '"cache", "cookies"'),
    ]
    _audit(handler, "auth.logout", "success", actor=user.get("username"), target="logout")
    send_json(handler, {"ok": True, "message": "已成功退出登录"}, 200)


def handle_change_password(handler, body: dict | None = None) -> None:
    """POST /api/auth/change_password 用户自主修改密码（任何登录用户均可调用）。"""
    if body is None:
        body = handler._read_body_json() if hasattr(handler, "_read_body_json") else {}
    if not isinstance(body, dict):
        send_json(handler, {"ok": False, "errors": ["请求体必须是 JSON 对象"]}, 400)
        return

    if not guard(handler, need_admin=False):
        return

    user = current_user(handler)
    if not user:
        send_json(handler, {"ok": False, "errors": ["未登录"]}, 401)
        return

    username = user.get("username", "")
    if not username or username in (API_TOKEN_SESSION_USER, "(api-token)"):
        send_json(handler, {"ok": False, "errors": ["静态访问令牌会话不支持修改密码"]}, 400)
        return

    old_pw = str(body.get("old_password", ""))
    new_pw = str(body.get("new_password", ""))
    confirm_pw = str(body.get("confirm_password", ""))

    if not old_pw:
        send_json(handler, {"ok": False, "errors": ["请输入当前原密码"]}, 400)
        return
    if not new_pw:
        send_json(handler, {"ok": False, "errors": ["请输入新密码"]}, 400)
        return
    if confirm_pw and confirm_pw != new_pw:
        send_json(handler, {"ok": False, "errors": ["两次输入的新密码不一致"]}, 400)
        return

    ok, msg = _auth.change_password(username, old_pw, new_pw)
    if not ok:
        _audit(handler, "auth.change_password", "failed", actor=username, target=username, details={"reason": msg})
        send_json(handler, {"ok": False, "errors": [msg]}, 400)
        return

    # 修改成功后为当前浏览器无缝颁发全新 Session Token 和 Refresh Token
    role = user.get("role", "viewer")
    access_ttl = max(1, int(getattr(cfg, "AUTH_SESSION_HOURS", 2))) * 3600
    refresh_days = max(1, int(getattr(cfg, "AUTH_REFRESH_DAYS", 30)))
    try:
        new_access, new_refresh = _auth.issue_login_tokens(
            username, role, access_ttl, refresh_days,
        )
    except sqlite3.Error:
        _audit(handler, "auth.change_password", "error", actor=username,
               target=username, details={"reason": "session_storage_error"})
        send_json(handler, {
            "ok": False,
            "errors": ["密码已修改，但新会话创建失败；请使用新密码重新登录"],
        }, 503)
        return

    handler._pending_set_cookies = [
        _cookie(SESSION_COOKIE, new_access, access_ttl),
        _cookie(REFRESH_COOKIE, new_refresh, refresh_days * 86400),
    ]
    _audit(handler, "auth.change_password", "success", actor=username, target=username)
    from src.logger import log_all
    log_all(f"👤 用户 [{username}] 已自主修改密码并刷新会话")
    send_json(handler, {"ok": True, "message": "密码修改成功", "username": username}, 200)



def handle_users_get(handler) -> None:
    """GET /api/auth/users 返回所有用户列表（仅 admin）。"""
    if not guard(handler, need_admin=True):
        return
    me = current_user(handler) or {}
    all_users = _auth.load_users()
    users = []
    for name, u in sorted(all_users.items()):
        role = u.get("role", "viewer")
        grants_list = _auth.get_user_permission_grants(name)
        grants_map = {g["permission"]: g for g in grants_list}
        caps = _auth.get_user_capabilities({"username": name, "role": role})
        users.append({
            "username": name,
            "role": role,
            "created_at": u.get("created_at", 0),
            "is_me": name == me.get("username"),
            "capabilities": caps,
            "permission_grants": grants_map,
        })
    send_json(handler, {
        "ok": True,
        "users": users,
        "min_password_len": _auth.MIN_PASSWORD_LEN,
        "available_permissions": [
            {
                "permission": _auth.PERM_BLOG_TRANSLATE,
                "name": "博客翻译",
                "description": "可发起单篇翻译及失败重试；不能删除译文或管理系统。",
                "default_daily_limit": 10,
            }
        ],
    }, 200)


def handle_users_write(handler, body: dict, method: str = "POST") -> None:
    """用户管理（仅 admin）：add / passwd / role / delete。"""
    if not guard(handler, need_admin=True):
        return

    action = str(body.get("action", ""))
    username = str(body.get("username", ""))[:64]
    password = str(body.get("password", ""))[:256]
    role = str(body.get("role", "viewer"))
    me = (current_user(handler) or {}).get("username", "?")

    if action == "add":
        ok, msg = _auth.add_user(username, password, role)
    elif action in ("passwd", "set_password"):
        ok, msg = _auth.set_password(username, password)
    elif action in ("role", "set_role"):
        ok, msg = _auth.set_role(username, role)
    elif action in ("set_permissions", "permission", "permissions"):
        perm = str(body.get("permission", _auth.PERM_BLOG_TRANSLATE))
        enabled = bool(body.get("enabled", True))
        try:
            daily_limit = int(body.get("daily_limit", 10))
        except (TypeError, ValueError):
            send_json(handler, {"ok": False, "errors": ["每日配额必须是有效整数"]}, 400)
            return

        expires_at_val = body.get("expires_at")
        if expires_at_val is not None and expires_at_val != "":
            try:
                expires_at = float(expires_at_val)
            except (TypeError, ValueError):
                send_json(handler, {"ok": False, "errors": ["到期时间格式无效"]}, 400)
                return
        else:
            expires_at = None

        expected_rev_val = body.get("expected_revision")
        if expected_rev_val is not None and expected_rev_val != "":
            try:
                expected_revision = int(expected_rev_val)
            except (TypeError, ValueError):
                expected_revision = None
        else:
            expected_revision = None

        ok, msg = _auth.set_user_permission(
            username,
            perm,
            me,
            enabled=enabled,
            daily_limit=daily_limit,
            expires_at=expires_at,
            expected_revision=expected_revision,
        )
    elif action == "delete":
        if username == me:
            ok, msg = False, "不能删除当前登录的账号"
        else:
            ok, msg = _auth.delete_user(username)
    else:
        send_json(handler, {"ok": False, "errors": [f"未知操作: {action!r}"]}, 400)
        return

    if ok:
        from src.logger import log_all
        log_all(f"👤 用户管理[{me}]: {action} {username} — {msg}")
        _audit(handler, "auth.user_manage", "success", actor=me, target=username,
               details={"action": action, "role": role if action in ("add", "role", "set_role") else ""})
        send_json(handler, {"ok": True, "message": msg}, 200)
    else:
        _audit(handler, "auth.user_manage", "denied", actor=me, target=username,
               details={"action": action})
        send_json(handler, {"ok": False, "errors": [msg]}, 400)
