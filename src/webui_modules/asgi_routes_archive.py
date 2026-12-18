"""src/webui_modules/asgi_routes_archive.py — 阶段 3 全量归档与媒体流原生 FastAPI 路由。

覆盖：
  - 全部归档读接口（首页聚合、消息时间线、日历、FTS5 搜索、博客、长图状态/流式文件、画廊、完整性、信件、任务中心）；
  - 全部归档写接口（标签、重试下载、回填、信件收藏、博客归档/翻译/删译/瘦身、消息互动/星标、任务重试）；
  - ``POST /api/archive/letters_sync`` 零桥接原生 ``async def`` 直接 ``await``；
  - 头像与媒体流（``/avatar/*``、``/media/*``、``/blog_media/*``、``/api/archive/media/*``、``/api/archive/blog_media/*``）零内存缓冲流式直出；
  - 100% 保留原有 405 ``Allow: GET|POST`` 契约、单飞首页缓存与权限/能力守卫。
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from src import webui
from src.webui_modules.archive.letters import sync_letters_payload_async
from src.webui_modules.asgi_deps import (
    json_response,
    make_request_adapter,
    read_json_body,
    require_guard,
)

from src.webui_modules.asgi_schemas import (
    ArchiveHomeResponse,
    ArchiveTasksResponse,
)

router = APIRouter()

_ARCHIVE_GET_RESPONSE_MODELS: dict[str, type] = {
    "home": ArchiveHomeResponse,
    "tasks": ArchiveTasksResponse,
}

_ARCHIVE_GET_READ_SUBS: tuple[tuple[str, str], ...] = (
    ("home", "get_archive_home"),
    ("members", "get_archive_members"),
    ("months", "get_archive_months"),
    ("messages", "get_archive_messages"),
    ("calendar", "get_archive_calendar"),
    ("search", "get_archive_search"),
    ("messages/interactions", "get_archive_messages_interactions"),
    ("messages/starred", "get_archive_messages_starred"),
    ("blog_groups", "get_archive_blog_groups"),
    ("blog_calendar", "get_archive_blog_calendar"),
    ("blog_authors", "get_archive_blog_authors"),
    ("blogs", "get_archive_blogs"),
    ("blogs/card_status", "get_archive_blogs_card_status"),
    ("blogs/card_file", "get_archive_blogs_card_file"),
    ("gallery", "get_archive_gallery"),
    ("gallery_members", "get_archive_gallery_members"),
    ("gallery_years", "get_archive_gallery_years"),
    ("recap", "get_archive_recap"),
    ("report", "get_archive_report"),
    ("integrity", "get_archive_integrity"),
    ("blogs/local_images_summary", "get_archive_blogs_local_images_summary"),
    ("letters", "get_archive_letters"),
    ("avatar", "get_archive_avatar"),
    ("tasks", "get_archive_tasks"),
)

_ARCHIVE_POST_SUBS: tuple[tuple[str, str], ...] = (
    ("tags", "post_archive_tags"),
    ("retry_download", "post_archive_retry_download"),
    ("messages/backfill", "post_archive_messages_backfill"),
    ("letters/favorite", "post_archive_letters_favorite"),
    ("blogs/archive_groups", "post_archive_blogs_archive_groups"),
    ("blogs/archive_member", "post_archive_blogs_archive_member"),
    ("blogs/delete_translation", "post_archive_blogs_delete_translation"),
    ("blogs/purge_local_images", "post_archive_blogs_purge_local_images"),
    ("integrity/check", "post_archive_integrity_check"),
    ("blogs/translate", "post_archive_blogs_translate"),
    ("message/interaction", "post_archive_message_interaction"),
    ("message/star", "post_archive_message_star"),
    ("blogs/card", "post_archive_blogs_card"),
    ("blogs/furigana", "post_archive_blogs_furigana"),
)

_NON_GET_METHODS = ["POST", "PUT", "DELETE", "PATCH"]
_NON_POST_METHODS = ["GET", "HEAD", "PUT", "DELETE", "PATCH"]


async def _dispatch_archive_native(request: Request, sub: str, *, read_body: bool = False) -> Response:
    body = b""
    if read_body or request.method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
        from src.webui_modules.asgi_app import _max_body_bytes_for_path, _read_bounded_body

        raw, err_resp = await _read_bounded_body(request, _max_body_bytes_for_path(request.url.path))
        if err_resp is not None:
            return err_resp
        body = raw or b""
    adapter = make_request_adapter(request, body=body)
    await run_in_threadpool(
        webui._mod_handle_archive,
        adapter,
        sub,
        adapter._guard,
        adapter._read_body_json,
    )
    return adapter.to_starlette_response()


def _register_archive_get_route(sub: str, op_id: str) -> None:
    path = f"/api/archive/{sub}"

    async def _get_endpoint(request: Request) -> Response:
        return await _dispatch_archive_native(request, sub, read_body=False)

    async def _wrong_method_endpoint(request: Request) -> Response:
        return await _dispatch_archive_native(request, sub, read_body=False)

    router.add_api_route(
        path,
        _get_endpoint,
        methods=["GET"],
        operation_id=op_id,
        response_model=_ARCHIVE_GET_RESPONSE_MODELS.get(sub),
    )
    router.add_api_route(path, _get_endpoint, methods=["HEAD"], include_in_schema=False)
    router.add_api_route(path, _wrong_method_endpoint, methods=_NON_GET_METHODS, include_in_schema=False)


def _register_archive_post_route(sub: str, op_id: str) -> None:
    path = f"/api/archive/{sub}"

    async def _post_endpoint(request: Request) -> Response:
        return await _dispatch_archive_native(request, sub, read_body=True)

    async def _wrong_method_endpoint(request: Request) -> Response:
        return await _dispatch_archive_native(request, sub, read_body=False)

    router.add_api_route(path, _post_endpoint, methods=["POST"], operation_id=op_id)
    router.add_api_route(path, _wrong_method_endpoint, methods=_NON_POST_METHODS, include_in_schema=False)


for _sub, _op_id in _ARCHIVE_GET_READ_SUBS:
    _register_archive_get_route(_sub, _op_id)

for _sub, _op_id in _ARCHIVE_POST_SUBS:
    _register_archive_post_route(_sub, _op_id)


# ── 原生零桥接 async def：粉丝信件同步 ─────────────────────────────────────────
@router.post("/api/archive/letters_sync", operation_id="post_archive_letters_sync")
async def route_archive_letters_sync(request: Request, member: str = "") -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    raw_m = member.strip()
    if not raw_m:
        body, err_resp = await read_json_body(request, allow_empty=True)
        if err_resp is not None:
            return err_resp
        if isinstance(body, dict) and body.get("member"):
            raw_m = str(body.get("member", "")).strip()
    payload, status = await sync_letters_payload_async(raw_m)
    return json_response(payload, status)


@router.api_route("/api/archive/letters_sync", methods=_NON_POST_METHODS, include_in_schema=False)
async def route_archive_letters_sync_wrong_method(request: Request) -> Response:
    return await _dispatch_archive_native(request, "letters_sync", read_body=False)


# ── 归档任务中心参数路由（支持 404/405 精准语义）────────────────────────────────
@router.get("/api/archive/tasks/{task_id}", operation_id="get_archive_task_detail")
async def route_archive_task_detail(request: Request, task_id: str) -> Response:
    return await _dispatch_archive_native(request, f"tasks/{task_id}", read_body=False)


@router.api_route("/api/archive/tasks/{task_id}", methods=["HEAD", *_NON_GET_METHODS], include_in_schema=False)
async def route_archive_task_detail_other(request: Request, task_id: str) -> Response:
    return await _dispatch_archive_native(request, f"tasks/{task_id}", read_body=False)


@router.post("/api/archive/tasks/{task_id}/retry", operation_id="post_archive_task_retry")
async def route_archive_task_retry(request: Request, task_id: str) -> Response:
    return await _dispatch_archive_native(request, f"tasks/{task_id}/retry", read_body=True)


@router.api_route("/api/archive/tasks/{task_id}/retry", methods=_NON_POST_METHODS, include_in_schema=False)
async def route_archive_task_retry_other(request: Request, task_id: str) -> Response:
    return await _dispatch_archive_native(request, f"tasks/{task_id}/retry", read_body=False)


# ── 归档媒体与头像零缓冲流式出口 ────────────────────────────────────────────────
@router.get("/api/archive/media/{sub:path}", operation_id="get_archive_api_media")
async def route_archive_api_media(request: Request, sub: str) -> Response:
    return await _dispatch_archive_native(request, f"media/{sub}", read_body=False)


@router.api_route("/api/archive/media/{sub:path}", methods=["HEAD", *_NON_GET_METHODS], include_in_schema=False)
async def route_archive_api_media_other(request: Request, sub: str) -> Response:
    return await _dispatch_archive_native(request, f"media/{sub}", read_body=False)


@router.get("/api/archive/blog_media/{sub:path}", operation_id="get_archive_api_blog_media")
async def route_archive_api_blog_media(request: Request, sub: str) -> Response:
    return await _dispatch_archive_native(request, f"blog_media/{sub}", read_body=False)


@router.api_route("/api/archive/blog_media/{sub:path}", methods=["HEAD", *_NON_GET_METHODS], include_in_schema=False)
async def route_archive_api_blog_media_other(request: Request, sub: str) -> Response:
    return await _dispatch_archive_native(request, f"blog_media/{sub}", read_body=False)


@router.get("/avatar/{sub:path}", include_in_schema=False)
@router.head("/avatar/{sub:path}", include_in_schema=False)
async def route_public_avatar(request: Request, sub: str) -> Response:  # noqa: ARG001
    return await _dispatch_archive_native(request, "avatar", read_body=False)


@router.get("/media/{sub:path}", include_in_schema=False)
@router.head("/media/{sub:path}", include_in_schema=False)
async def route_public_media(request: Request, sub: str) -> Response:
    return await _dispatch_archive_native(request, f"media/{sub}", read_body=False)


@router.get("/blog_media/{sub:path}", include_in_schema=False)
@router.head("/blog_media/{sub:path}", include_in_schema=False)
async def route_public_blog_media(request: Request, sub: str) -> Response:
    return await _dispatch_archive_native(request, f"blog_media/{sub}", read_body=False)


# ── 未知 /api/archive/* 子路径兜底（返回规范 404/405 JSON 信封）──────────────────
@router.api_route(
    "/api/archive/{sub:path}",
    methods=["GET", "HEAD", "POST", "PUT", "DELETE", "PATCH"],
    include_in_schema=False,
)
async def route_archive_unknown_sub(request: Request, sub: str) -> Response:
    return await _dispatch_archive_native(request, sub, read_body=False)


__all__ = ["router"]
