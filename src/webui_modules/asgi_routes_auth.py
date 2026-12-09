"""src/webui_modules/asgi_routes_auth.py — 阶段 2C 原生 FastAPI 鉴权与用户管理路由。

完整保留 ``auth_handlers`` 的多 ``Set-Cookie``、RTR 静默刷新轮换、登录限流、
密码哈希校验与审计日志语义，所有阻塞 I/O 与哈希运算均通过线程池执行，不阻塞主事件循环。
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from src.webui_modules import auth_handlers
from src.webui_modules.asgi_deps import (
    json_response,
    make_request_adapter,
    read_json_body,
)

from src.webui_modules.asgi_schemas import AuthMeResponse

router = APIRouter()


def _run_auth_no_body(request: Request, fn) -> Response:
    adapter = make_request_adapter(request)
    fn(adapter)
    return adapter.to_starlette_response()


@router.get("/api/auth/me", operation_id="get_auth_me", response_model=AuthMeResponse)
def route_auth_me(request: Request) -> Response:
    return _run_auth_no_body(request, auth_handlers.handle_auth_me)


@router.head("/api/auth/me", include_in_schema=False)
def route_auth_me_head(request: Request) -> Response:
    return _run_auth_no_body(request, auth_handlers.handle_auth_me)


@router.post("/api/auth/login", operation_id="post_auth_login")
async def route_auth_login(request: Request) -> Response:
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)
    adapter = make_request_adapter(request)
    await run_in_threadpool(auth_handlers.handle_login, adapter, body)
    return adapter.to_starlette_response()


@router.post("/api/auth/refresh", operation_id="post_auth_refresh")
def route_auth_refresh(request: Request) -> Response:
    return _run_auth_no_body(request, auth_handlers.handle_refresh)


@router.post("/api/auth/token-session", operation_id="post_auth_token_session")
def route_auth_token_session(request: Request) -> Response:
    return _run_auth_no_body(request, auth_handlers.handle_api_token_session)


@router.post("/api/auth/logout", operation_id="post_auth_logout")
def route_auth_logout(request: Request) -> Response:
    return _run_auth_no_body(request, auth_handlers.handle_logout)


async def _serve_change_password(request: Request) -> Response:
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)
    adapter = make_request_adapter(request)
    await run_in_threadpool(auth_handlers.handle_change_password, adapter, body)
    return adapter.to_starlette_response()


@router.post("/api/auth/change_password", operation_id="post_auth_change_password")
async def route_auth_change_password(request: Request) -> Response:
    return await _serve_change_password(request)


@router.post("/api/auth/password", operation_id="post_auth_password")
async def route_auth_password(request: Request) -> Response:
    return await _serve_change_password(request)


@router.get("/api/auth/users", operation_id="get_auth_users")
def route_auth_users_get(request: Request) -> Response:
    return _run_auth_no_body(request, auth_handlers.handle_users_get)


@router.get("/api/users", operation_id="get_users")
def route_users_get(request: Request) -> Response:
    return _run_auth_no_body(request, auth_handlers.handle_users_get)


async def _serve_users_write(request: Request, method: str) -> Response:
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)
    adapter = make_request_adapter(request)
    await run_in_threadpool(auth_handlers.handle_users_write, adapter, body, method)
    return adapter.to_starlette_response()


@router.post("/api/auth/users", operation_id="post_auth_users")
async def route_auth_users_post(request: Request) -> Response:
    return await _serve_users_write(request, "POST")


@router.post("/api/users", operation_id="post_users")
async def route_users_post(request: Request) -> Response:
    return await _serve_users_write(request, "POST")


@router.put("/api/auth/users", operation_id="put_auth_users")
async def route_auth_users_put(request: Request) -> Response:
    return await _serve_users_write(request, "PUT")


@router.put("/api/users", operation_id="put_users")
async def route_users_put(request: Request) -> Response:
    return await _serve_users_write(request, "PUT")


@router.delete("/api/auth/users", operation_id="delete_auth_users")
async def route_auth_users_delete(request: Request) -> Response:
    return await _serve_users_write(request, "POST")


@router.delete("/api/users", operation_id="delete_users")
async def route_users_delete(request: Request) -> Response:
    return await _serve_users_write(request, "POST")


__all__ = ["router"]
