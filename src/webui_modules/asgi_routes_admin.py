"""src/webui_modules/asgi_routes_admin.py — 阶段 2B 原生 FastAPI 管理端与零桥接异步路由。

将高异步收益接口迁移为原生 ``async def``（消除跨线程 ``run_coroutine_threadsafe`` 与
工作线程内临时 ``asyncio.run``），并将状态、存储、订阅、账号、控制类路由原生注册到
FastAPI ``APIRouter``（普通 ``def`` 自动入线程池，不阻塞主事件循环）。
"""

from __future__ import annotations

import asyncio
import json
import threading

from fastapi import APIRouter, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from src import webui
from src.webui_modules.asgi_deps import (
    guard_or_reject,
    head_json_response,
    json_response,
    read_json_body,
    require_guard,
)
from src.webui_modules.asgi_schemas import (
    StatusResponse,
    StorageSummaryResponse,
)
from src.webui_modules.social_handlers import (
    handle_subscriptions_sync as _default_handle_subscriptions_sync,
)
from src.webui_modules.social_handlers import (
    sync_subscriptions_payload_async,
)
from src.webui_modules.system_handlers import (
    build_openid_status_payload,
    build_status_payload,
    build_storage_clean_payload,
    build_storage_payload,
    fetch_members_payload_async,
    format_test_push_result,
    probe_proxy_targets_async,
    smart_parse_credentials_text,
    validate_openid_action_request,
    validate_test_push_request,
)

router = APIRouter()


async def _await_with_optional_main_loop(coro, *, timeout: float):
    """在嵌入式主循环直接 await；若存在独立运行中的主循环则非阻塞调度。"""
    main_loop = None
    try:
        from src.app import get_main_loop
        main_loop = get_main_loop()
    except ImportError:
        main_loop = None

    curr_loop = asyncio.get_running_loop()
    if main_loop is not None and main_loop.is_running() and main_loop is not curr_loop:
        fut = asyncio.run_coroutine_threadsafe(coro, main_loop)
        return await asyncio.wait_for(asyncio.wrap_future(fut), timeout=timeout)
    return await asyncio.wait_for(coro, timeout=timeout)


# ── 1. 系统状态、存储与运维只读查询（普通 def，自动入线程池）──────────────────
def _serve_status(request: Request, reload_id: str | None) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    payload = build_status_payload(reload_id or None, on_poll_cb=webui._on_poll_cb)
    if request.method.upper() == "HEAD":
        return head_json_response(payload, 200)
    return json_response(payload, 200)


@router.get("/api/status", operation_id="get_status", response_model=StatusResponse)
def route_status_get(request: Request, reload_id: str | None = None) -> Response:
    return _serve_status(request, reload_id)


@router.head("/api/status", include_in_schema=False)
def route_status_head(request: Request, reload_id: str | None = None) -> Response:
    return _serve_status(request, reload_id)


def _serve_storage(request: Request, refresh: str) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    payload = build_storage_payload(force=bool(refresh))
    if request.method.upper() == "HEAD":
        return head_json_response(payload, 200)
    return json_response(payload, 200)


@router.get("/api/storage", operation_id="get_storage", response_model=StorageSummaryResponse)
def route_storage_get(request: Request, refresh: str = "") -> Response:
    return _serve_storage(request, refresh)


@router.get("/api/system/storage", operation_id="get_system_storage", response_model=StorageSummaryResponse)
def route_system_storage_get(request: Request, refresh: str = "") -> Response:
    return _serve_storage(request, refresh)


@router.head("/api/storage", include_in_schema=False)
@router.head("/api/system/storage", include_in_schema=False)
def route_storage_head(request: Request, refresh: str = "") -> Response:
    return _serve_storage(request, refresh)


@router.get("/api/qq_openid/status", operation_id="get_qq_openid_status")
def route_openid_status(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    cb = webui._on_openid_async_cb or webui._on_openid_cb
    return json_response(build_openid_status_payload(cb), 200)


@router.get("/api/subscriptions", operation_id="get_subscriptions")
def route_subscriptions_get(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    from src.member_directory import get_all_subscriptions
    return json_response({"ok": True, "subscriptions": get_all_subscriptions()}, 200)


@router.get("/api/social/ig_session", operation_id="get_ig_session_status")
def route_ig_session_status(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    from src.social import ig_session
    return json_response({"ok": True, **ig_session.status()}, 200)


@router.get("/api/config/schema", operation_id="get_config_schema")
def route_config_schema(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    try:
        with open(webui.SCHEMA_PATH, "r", encoding="utf-8") as f:
            return json_response({"ok": True, "schema": json.load(f)}, 200)
    except Exception as e:
        from src.logger import log_all
        log_all(f"读取 schema 失败: {type(e).__name__}: {e}", is_error=True, exc=e)
        return json_response({"ok": False, "errors": [f"读取 schema 失败: {type(e).__name__}"]}, 500)


@router.get("/api/config/history", operation_id="get_config_history")
def route_config_history(request: Request, name: str = "") -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    if name:
        if not webui._HISTORY_NAME_RE.match(name):
            return json_response({"ok": False, "errors": [f"非法快照文件名: {name!r}"]}, 400)
        src = webui._history_dir(webui.CONFIG_PATH) / name
        if not src.is_file():
            return json_response({"ok": False, "errors": [f"快照文件不存在: {name!r}"]}, 404)
        try:
            import json5
            with webui._mutation_lock:
                snapshot_raw = json5.loads(src.read_text(encoding="utf-8"))
                current_raw = webui._load_raw_config()
            if not isinstance(snapshot_raw, dict):
                return json_response({"ok": False, "errors": ["快照内容格式无效"]}, 400)
            safe_content = json.dumps(
                webui.redact_config_preview(snapshot_raw), ensure_ascii=False, indent=2,
            )
            return json_response({
                "ok": True,
                "name": name,
                "content": safe_content,
                "content_redacted": True,
                "restore_uses_server_snapshot": True,
                "preview": webui.config_preview_diff(current_raw, snapshot_raw),
            }, 200)
        except Exception as e:
            return json_response({"ok": False, "errors": [f"读取快照失败: {type(e).__name__}"]}, 500)
    return json_response({"ok": True, "history": webui.list_config_history(webui.CONFIG_PATH)}, 200)


# ── 2. 运维控制与账号管理写操作 ────────────────────────────────────────────────
async def _serve_storage_clean(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体不能为空"]}, 400)
    payload, status = await run_in_threadpool(build_storage_clean_payload, body)
    return json_response(payload, status)


@router.post("/api/storage/clean", operation_id="post_storage_clean")
async def route_storage_clean(request: Request) -> Response:
    return await _serve_storage_clean(request)


@router.post("/api/system/storage/clean", operation_id="post_system_storage_clean")
async def route_system_storage_clean(request: Request) -> Response:
    return await _serve_storage_clean(request)


def _serve_poll(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    if webui._on_poll_cb is not None:
        webui._on_poll_cb()
        adapter._audit("system.poll")
        return json_response({"ok": True, "message": "已触发立即巡查"}, 200)
    return json_response({"ok": False, "errors": ["独立运行模式不支持立即巡查"]}, 400)


@router.post("/api/poll", operation_id="post_poll")
def route_poll(request: Request) -> Response:
    return _serve_poll(request)


@router.post("/api/system/poll", operation_id="post_system_poll")
def route_system_poll(request: Request) -> Response:
    return _serve_poll(request)


def _serve_restart(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    if webui._on_restart_cb is not None:
        adapter._audit("system.restart")
        threading.Thread(target=webui._on_restart_cb, name="restart_trigger", daemon=True).start()
        return json_response({"ok": True, "message": "已触发系统优雅重启"}, 200)
    return json_response({"ok": False, "errors": ["独立运行模式不支持通过网页重启"]}, 400)


@router.post("/api/restart", operation_id="post_restart")
def route_restart(request: Request) -> Response:
    return _serve_restart(request)


@router.post("/api/system/restart", operation_id="post_system_restart")
def route_system_restart(request: Request) -> Response:
    return _serve_restart(request)


@router.post("/api/reload", operation_id="post_reload")
def route_reload(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    with webui._mutation_lock:
        report = webui._trigger_reload_report()
    from src.logger import log_all
    log_all("⟳ 网页端请求系统配置热重载")
    adapter._audit("config.reload", details={
        "reloaded": report["reloaded"],
        "components": report["reload"]["components"],
    })
    return json_response({"ok": True, **report}, 200)


@router.post("/api/accounts/rename", operation_id="post_accounts_rename")
async def route_accounts_rename(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体不能为空"]}, 400)
    old_id = str(body.get("old_id", "")).strip()
    new_id = str(body.get("new_id", "")).strip()
    if not old_id or not new_id:
        return json_response({"ok": False, "errors": ["缺少 old_id 或 new_id 参数"]}, 400)
    try:
        from src.config import credentials
        await run_in_threadpool(credentials.rename_account, old_id, new_id)
        from src.logger import log_all
        log_all(f"🔄 账号凭证与状态已同步重命名: {old_id} -> {new_id}")
        return json_response({"ok": True, "old_id": old_id, "new_id": new_id}, 200)
    except Exception as e:
        from src.logger import log_all
        log_all(f"重命名账号失败: {type(e).__name__}: {e}", is_error=True, exc=e)
        return json_response({"ok": False, "errors": [f"重命名账号失败: {type(e).__name__}"]}, 500)


# ── 3. 原生 async def 零桥接异步热点路由（彻底消除临时 asyncio.run & 跨线程阻塞）──
async def _serve_proxy_test(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request, allow_empty=True)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)
    proxy_url = str(body.get("proxy", "")).strip()
    payload = await probe_proxy_targets_async(proxy_url)
    return json_response(payload, 400 if payload.get("ok") is False else 200)


@router.post("/api/proxy/test", operation_id="post_proxy_test")
async def route_proxy_test(request: Request) -> Response:
    return await _serve_proxy_test(request)


@router.post("/api/system/proxy/test", operation_id="post_system_proxy_test")
async def route_system_proxy_test(request: Request) -> Response:
    return await _serve_proxy_test(request)


@router.get("/api/members", operation_id="get_members")
async def route_members_get(request: Request, account: str = "") -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    payload, status = await fetch_members_payload_async(account, webui._load_raw_config)
    return json_response(payload, status)


@router.post("/api/subscriptions/sync", operation_id="post_subscriptions_sync")
async def route_subscriptions_sync(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    # 兼容旧测试对 webui._social_handle_subscriptions_sync 的猴补丁桩；正常运行时走零桥接原生 await。
    if webui._social_handle_subscriptions_sync is not _default_handle_subscriptions_sync:
        ok = await run_in_threadpool(webui._social_handle_subscriptions_sync, adapter)
        if ok:
            adapter._audit("subscriptions.sync")
        return adapter.to_starlette_response()
    payload, status = await sync_subscriptions_payload_async()
    if status == 200 and payload.get("ok"):
        adapter._audit("subscriptions.sync")
    return json_response(payload, status)


@router.post("/api/accounts/verify", operation_id="post_accounts_verify")
async def route_accounts_verify(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体不能为空"]}, 400)
    account = str(body.get("account", "")).strip()
    if not account:
        return json_response({"ok": False, "errors": ["缺少 account 参数"]}, 400)
    try:
        from src.config.credentials import verify_and_handshake_account
        h_ok, h_msg, h_details = await _await_with_optional_main_loop(
            verify_and_handshake_account(account),
            timeout=30.0,
        )
        return json_response({"ok": h_ok, "msg": h_msg, "details": h_details}, 200)
    except Exception as e:
        from src.logger import log_all
        log_all(f"验证账号异常: {type(e).__name__}: {e}", is_error=True, exc=e)
        return json_response({"ok": False, "msg": f"验证异常: {type(e).__name__}"}, 500)


@router.post("/api/accounts/smart_parse", operation_id="post_accounts_smart_parse")
async def route_accounts_smart_parse(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体不能为空"]}, 400)
    raw_text = str(body.get("raw", "")).strip()
    account = str(body.get("account", "")).strip()
    group = str(body.get("group", "")).strip()
    if not raw_text:
        return json_response({"ok": False, "errors": ["缺少 raw 文本"]}, 400)
    try:
        coro = (
            smart_parse_credentials_text(raw_text, account, group=group)
            if group
            else smart_parse_credentials_text(raw_text, account)
        )
        res = await asyncio.wait_for(
            coro,
            timeout=30.0,
        )
        status_code = 400 if res.get("ok") is False else 200
        return json_response({"ok": True, **res}, status_code)
    except Exception as e:
        from src.logger import log_all
        log_all(f"智能解析异常: {type(e).__name__}: {e}", is_error=True, exc=e)
        return json_response({"ok": False, "errors": [f"智能解析异常: {type(e).__name__}"]}, 500)


async def _serve_test_push(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体不能为空"]}, 400)

    async_cb = webui._on_test_push_async_cb
    sync_cb = webui._on_test_push_cb
    if async_cb is None and sync_cb is None:
        return json_response({"ok": False, "errors": ["独立运行模式不支持测试推送"]}, 400)

    parsed, val_err = validate_test_push_request(body)
    if val_err is not None:
        return json_response(val_err[0], val_err[1])
    if parsed is None:
        return json_response({"ok": False, "errors": ["测试推送参数无效"]}, 400)
    channel, target, text = parsed

    if async_cb is not None:
        ok, err = await async_cb(channel, target, text)
    else:
        assert sync_cb is not None
        ok, err = await run_in_threadpool(sync_cb, channel, target, text)
    payload, status = format_test_push_result(ok, err, channel, target)
    return json_response(payload, status)


@router.post("/api/test_push", operation_id="post_test_push")
async def route_test_push(request: Request) -> Response:
    return await _serve_test_push(request)


@router.post("/api/system/test_push", operation_id="post_system_test_push")
async def route_system_test_push(request: Request) -> Response:
    return await _serve_test_push(request)


async def _serve_openid_action(request: Request, action: str) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request, allow_empty=(action == "stop"))
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体不能为空"]}, 400)

    async_cb = webui._on_openid_async_cb
    sync_cb = webui._on_openid_cb
    if async_cb is None and sync_cb is None:
        return json_response({"ok": False, "errors": ["独立模式下不可用，请通过主程序启动"]}, 400)

    parsed, val_err = validate_openid_action_request(action, body)
    if val_err is not None:
        return json_response(val_err[0], val_err[1])
    if parsed is None:
        return json_response({"ok": False, "errors": ["OpenID 请求参数无效"]}, 400)
    act, app_id, secret, mode = parsed

    if act == "stop":
        if async_cb is not None:
            ok, msg = await async_cb("stop", "", "", "user")
        else:
            assert sync_cb is not None
            ok, msg = await run_in_threadpool(sync_cb, "stop", "", "")
        return json_response({"ok": ok, "message": msg}, 200)

    if async_cb is not None:
        ok, msg = await async_cb("start", app_id, secret, mode)
    else:
        assert sync_cb is not None
        ok, msg = await run_in_threadpool(sync_cb, "start", app_id, secret, mode)
    if not ok:
        return json_response({"ok": False, "errors": [msg]}, 400)
    return json_response({"ok": True, "message": msg}, 200)


@router.post("/api/qq_openid/start", operation_id="post_qq_openid_start")
async def route_openid_start(request: Request) -> Response:
    return await _serve_openid_action(request, "start")


@router.post("/api/qq_openid/stop", operation_id="post_qq_openid_stop")
async def route_openid_stop(request: Request) -> Response:
    return await _serve_openid_action(request, "stop")


@router.get("/api/onebot/login_qr/status", operation_id="get_onebot_login_qr_status")
def route_onebot_login_qr_status(request: Request) -> Response:
    rejected = guard_or_reject(request, need_admin=True)
    if rejected is not None:
        return rejected
    from src import health
    from src.platforms.onebot_qr import qr_status_snapshot

    return json_response(
        {
            "ok": True,
            **qr_status_snapshot(),
            "session": health.get_tracker().napcat_session_snapshot(),
        },
        200,
    )


@router.post("/api/onebot/login_qr/snapshot", operation_id="post_onebot_login_qr_snapshot")
async def route_onebot_login_qr_snapshot(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    from src.platforms.onebot_qr import OneBotQrError, capture_login_qr_png

    try:
        png_bytes = await capture_login_qr_png()
    except OneBotQrError as exc:
        status_map = {
            "disabled": 400,
            "invalid_config": 400,
            "unsupported_provider": 400,
            "timeout": 504,
        }
        status_code = status_map.get(exc.error_code, 502)
        return json_response(
            {"ok": False, "error": exc.error_code, "errors": [str(exc)]},
            status_code,
        )
    except Exception as exc:
        return json_response(
            {"ok": False, "error": "capture_failed", "errors": [f"抓取失败: {type(exc).__name__}"]},
            500,
        )

    adapter._audit("onebot.login_qr_snapshot")
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/api/onebot/login_qr/click", operation_id="post_onebot_login_qr_click")
async def route_onebot_login_qr_click(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    from src.platforms.onebot_qr import OneBotQrError, click_and_capture_login_qr_png

    payload: dict[str, object] = {}
    raw_body = await request.body()
    if raw_body.strip():
        try:
            parsed = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return json_response(
                {"ok": False, "error": "invalid_json", "errors": ["请求体必须是有效 JSON"]},
                400,
            )
        if not isinstance(parsed, dict):
            return json_response(
                {"ok": False, "error": "invalid_json", "errors": ["请求体必须是 JSON 对象"]},
                400,
            )
        payload = parsed

    has_coords = any(payload.get(k) is not None for k in ("x", "y", "x_ratio", "y_ratio"))
    use_refresh_point = bool(payload.get("use_refresh_point", not has_coords))

    try:
        png_bytes = await click_and_capture_login_qr_png(
            x=payload.get("x"),  # type: ignore[arg-type]
            y=payload.get("y"),  # type: ignore[arg-type]
            x_ratio=payload.get("x_ratio"),  # type: ignore[arg-type]
            y_ratio=payload.get("y_ratio"),  # type: ignore[arg-type]
            use_refresh_point=use_refresh_point,
        )
    except OneBotQrError as exc:
        status_map = {
            "disabled": 400,
            "invalid_config": 400,
            "unsupported_provider": 400,
            "click_disabled": 400,
            "refresh_point_unset": 400,
            "timeout": 504,
        }
        status_code = status_map.get(exc.error_code, 502)
        return json_response(
            {"ok": False, "error": exc.error_code, "errors": [str(exc)]},
            status_code,
        )
    except Exception as exc:
        return json_response(
            {"ok": False, "error": "click_failed", "errors": [f"点击刷新失败: {type(exc).__name__}"]},
            500,
        )

    adapter._audit("onebot.login_qr_click")
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


__all__ = ["router"]
