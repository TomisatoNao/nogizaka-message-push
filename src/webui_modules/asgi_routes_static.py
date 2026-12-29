"""src/webui_modules/asgi_routes_static.py — 根路径 Vue 3 SPA 页面、资产与自定义 SPA 主题原生路由。

路由契约：
  - ``/`` 与 ``/index.html``：统一重定向至 ``/archive``（私密模式未登录则先跳转 ``/login``）；
  - ``/archive`` 与 ``/archive/*``：仅访客归档路径允许 ``type="spa"`` 自定义主题接管；
  - ``/recap``、``/recap/*``、``/report`` 与 ``/report/*``：需管理员权限（未登录跳 ``/login``，只读访客返回 403）；
  - ``/admin`` 与 ``/admin/*``：需管理员权限（未登录跳 ``/login``，只读访客返回 403），永远锁定官方前端；
  - ``/login`` 与 ``/404``：永远锁定官方前端；
  - ``/assets/*``：Vue 3 Vite 构建产物（immutable 长效缓存 + gzip + 路径穿越防护）；
  - ``/themes/<id>/*``：自定义主题静态资产；
  - ``/v2/*``：已移除（交由 404 处理器返回 HTTP 404）。
"""

from __future__ import annotations

from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import Response

from src import webui
from src.webui_modules.asgi_deps import make_request_adapter
from src.webui_modules.static_handler import send_spa_asset, send_spa_index

router = APIRouter()


@router.get("/", include_in_schema=False)
@router.head("/", include_in_schema=False)
@router.get("/index.html", include_in_schema=False)
@router.head("/index.html", include_in_schema=False)
def route_root_index(request: Request) -> Response:
    adapter = make_request_adapter(request)
    if not adapter._guard(need_admin=False, is_page=True):
        return adapter.to_starlette_response()
    adapter._redirect("/archive")
    return adapter.to_starlette_response()


def _serve_archive_entry(request: Request) -> Response:
    from src.config.store import get_config

    adapter = make_request_adapter(request)
    if not adapter._guard(need_admin=False, is_page=True):
        return adapter.to_starlette_response()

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

    send_spa_index(adapter)
    return adapter.to_starlette_response()


@router.get("/archive", include_in_schema=False)
@router.head("/archive", include_in_schema=False)
def route_archive_page(request: Request) -> Response:
    return _serve_archive_entry(request)


@router.get("/archive/{sub:path}", include_in_schema=False)
@router.head("/archive/{sub:path}", include_in_schema=False)
def route_archive_subpath(request: Request, sub: str) -> Response:
    return _serve_archive_entry(request)


@router.get("/recap", include_in_schema=False)
@router.head("/recap", include_in_schema=False)
@router.get("/recap/{sub:path}", include_in_schema=False)
@router.head("/recap/{sub:path}", include_in_schema=False)
def route_recap_page(request: Request, sub: str = "") -> Response:
    adapter = make_request_adapter(request)
    if not adapter._guard(need_admin=True, is_page=True):
        return adapter.to_starlette_response()
    send_spa_index(adapter)
    return adapter.to_starlette_response()


@router.get("/report", include_in_schema=False)
@router.head("/report", include_in_schema=False)
@router.get("/report/{sub:path}", include_in_schema=False)
@router.head("/report/{sub:path}", include_in_schema=False)
def route_report_redirect(request: Request, sub: str = "") -> Response:
    adapter = make_request_adapter(request)
    if not adapter._guard(need_admin=True, is_page=True):
        return adapter.to_starlette_response()
    raw_qs = adapter.path.split("?", 1)[1] if "?" in adapter.path else ""
    adapter._redirect(f"/recap?{raw_qs}" if raw_qs else "/recap")
    return adapter.to_starlette_response()


@router.get("/admin", include_in_schema=False)
@router.head("/admin", include_in_schema=False)
@router.get("/admin/{sub:path}", include_in_schema=False)
@router.head("/admin/{sub:path}", include_in_schema=False)
def route_admin_page(request: Request, sub: str = "") -> Response:
    adapter = make_request_adapter(request)
    if not adapter._guard(need_admin=True, is_page=True):
        return adapter.to_starlette_response()
    send_spa_index(adapter)
    return adapter.to_starlette_response()


@router.get("/login", include_in_schema=False)
@router.head("/login", include_in_schema=False)
@router.get("/404", include_in_schema=False)
@router.head("/404", include_in_schema=False)
def route_public_spa_page(request: Request) -> Response:
    adapter = make_request_adapter(request)
    send_spa_index(adapter)
    return adapter.to_starlette_response()


@router.get("/favicon.ico", include_in_schema=False)
@router.head("/favicon.ico", include_in_schema=False)
def route_favicon(request: Request) -> Response:
    adapter = make_request_adapter(request)
    adapter._send_static("archive_icon.svg")
    return adapter.to_starlette_response()


@router.get("/static/{sub:path}", include_in_schema=False)
@router.head("/static/{sub:path}", include_in_schema=False)
def route_static_asset(request: Request, sub: str) -> Response:
    adapter = make_request_adapter(request)
    adapter._send_static(sub)
    return adapter.to_starlette_response()


@router.get("/assets/{sub:path}", include_in_schema=False)
@router.head("/assets/{sub:path}", include_in_schema=False)
def route_dist_asset(request: Request, sub: str) -> Response:
    adapter = make_request_adapter(request)
    send_spa_asset(adapter, f"assets/{sub}")
    return adapter.to_starlette_response()


@router.get("/themes/{sub:path}", include_in_schema=False)
@router.head("/themes/{sub:path}", include_in_schema=False)
def route_custom_theme_asset(request: Request, sub: str) -> Response:
    adapter = make_request_adapter(request)
    webui._serve_custom_theme_asset(adapter, sub)
    return adapter.to_starlette_response()


__all__ = ["router"]
