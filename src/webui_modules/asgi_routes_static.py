"""src/webui_modules/asgi_routes_static.py — 阶段 3 V1/V2 静态页面、资产与自定义 SPA 主题原生路由。

保留全部既有行为：
  - V1/V2 默认入口切换（``_prefer_v2_frontend``）与 ``?v1=1`` 登录页逃生口；
  - 公开归档访客自动跳转（``AUTH_ENABLED && AUTH_ARCHIVE_PUBLIC``）；
  - 仅访客归档路径允许 ``type="spa"`` 自定义主题接管，``/v2/admin*``/``/v2/login*`` 永远锁定官方前端；
  - Gzip 压缩、``Vary: Accept-Encoding``、``assets/*`` 长效 ``immutable`` 缓存、路径穿越防护与 ``HEAD`` 支持。
"""

from __future__ import annotations

from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import Response

from src import webui
from src.webui_modules.asgi_deps import make_request_adapter
from src.webui_modules.static_handler import (
    ARCHIVE_HTML_PATH,
    INDEX_HTML_PATH,
    LOGIN_HTML_PATH,
    send_v2_asset,
)

router = APIRouter()


def _serve_root_index(request: Request) -> Response:
    from src.config.store import get_config

    adapter = make_request_adapter(request)
    user = adapter._current_user()
    sec = get_config().security
    if user is None and sec.auth_enabled and sec.auth_archive_public:
        adapter._redirect("/v2/archive" if webui._prefer_v2_frontend() else "/archive")
        return adapter.to_starlette_response()
    if not adapter._guard(need_admin=True, is_page=True):
        return adapter.to_starlette_response()
    if webui._prefer_v2_frontend():
        adapter._redirect("/v2/admin")
        return adapter.to_starlette_response()
    adapter._send_html(INDEX_HTML_PATH)
    return adapter.to_starlette_response()


@router.get("/", include_in_schema=False)
@router.head("/", include_in_schema=False)
@router.get("/index.html", include_in_schema=False)
@router.head("/index.html", include_in_schema=False)
def route_root_index(request: Request) -> Response:
    return _serve_root_index(request)


@router.get("/archive", include_in_schema=False)
@router.head("/archive", include_in_schema=False)
@router.get("/archive.html", include_in_schema=False)
@router.head("/archive.html", include_in_schema=False)
def route_archive_page(request: Request) -> Response:
    adapter = make_request_adapter(request)
    if not adapter._guard(need_admin=False, is_page=True):
        return adapter.to_starlette_response()
    if webui._prefer_v2_frontend():
        adapter._redirect("/v2/archive")
        return adapter.to_starlette_response()
    adapter._send_html(ARCHIVE_HTML_PATH)
    return adapter.to_starlette_response()


@router.get("/login", include_in_schema=False)
@router.head("/login", include_in_schema=False)
@router.get("/login.html", include_in_schema=False)
@router.head("/login.html", include_in_schema=False)
def route_login_page(request: Request) -> Response:
    adapter = make_request_adapter(request)
    qs = adapter.path.split("?", 1)[1] if "?" in adapter.path else ""
    if webui._prefer_v2_frontend() and "v1=1" not in qs:
        adapter._redirect("/v2/login" + (f"?{qs}" if qs else ""))
        return adapter.to_starlette_response()
    adapter._send_html(LOGIN_HTML_PATH)
    return adapter.to_starlette_response()


@router.get("/favicon.ico", include_in_schema=False)
@router.head("/favicon.ico", include_in_schema=False)
def route_favicon(request: Request) -> Response:
    adapter = make_request_adapter(request)
    adapter._send_static("admin_icon.svg")
    return adapter.to_starlette_response()


@router.get("/static/{sub:path}", include_in_schema=False)
@router.head("/static/{sub:path}", include_in_schema=False)
def route_static_asset(request: Request, sub: str) -> Response:
    adapter = make_request_adapter(request)
    adapter._send_static(sub)
    return adapter.to_starlette_response()


@router.get("/v2/themes/{sub:path}", include_in_schema=False)
@router.head("/v2/themes/{sub:path}", include_in_schema=False)
def route_v2_custom_theme_asset(request: Request, sub: str) -> Response:
    adapter = make_request_adapter(request)
    webui._serve_custom_theme_asset(adapter, sub)
    return adapter.to_starlette_response()


def _serve_v2_entry(request: Request, sub: str) -> Response:
    from src.config.store import get_config

    adapter = make_request_adapter(request)
    clean_sub = sub.lstrip("/")
    if not clean_sub.startswith("assets/") and clean_sub not in ("login", "404"):
        if not adapter._guard(need_admin=False, is_page=True):
            return adapter.to_starlette_response()

    is_archive_page = clean_sub in ("", "archive") or clean_sub.startswith("archive/")
    if is_archive_page:
        raw_qs = adapter.path.split("?", 1)[1] if "?" in adapter.path else ""
        qs_map = parse_qs(raw_qs)
        preview_tid = (qs_map.get("preview_theme") or [""])[0].strip() or None
        if preview_tid and get_config().security.auth_enabled:
            cur_u = adapter._current_user()
            if not cur_u or cur_u.get("role") != "admin":
                preview_tid = None
        spa_match = webui._resolve_spa_theme_entry(preview_theme_id=preview_tid)
        if spa_match is not None:
            spa_tid, spa_entry = spa_match
            webui._serve_spa_theme_index(adapter, spa_tid, spa_entry, preview=bool(preview_tid))
            return adapter.to_starlette_response()

    send_v2_asset(adapter, clean_sub)
    return adapter.to_starlette_response()


@router.get("/v2", include_in_schema=False)
@router.head("/v2", include_in_schema=False)
def route_v2_root(request: Request) -> Response:
    return _serve_v2_entry(request, "")


@router.get("/v2/{sub:path}", include_in_schema=False)
@router.head("/v2/{sub:path}", include_in_schema=False)
def route_v2_subpath(request: Request, sub: str) -> Response:
    return _serve_v2_entry(request, sub)


__all__ = ["router"]
