"""src/webui_modules/asgi_routes_management.py — 阶段 2C 配置、密钥、主题、社媒工具与投递核实原生路由。

将全部剩余非归档管理端 API 原生注册到 FastAPI ``APIRouter``：
  - 配置中心（``/api/config``、``/api/config/commit``、``reveal``、``rollback``/``restore``）与 ``/api/secrets``；
  - 主题管理（``/api/themes*``，保留 15MB 主题包上传上限）；
  - 社媒会话写操作、单帖解析/手动推送工具与签名媒体流；
  - 成员投递意图核实（``/api/member-delivery/intents`` 与 ``resolve``）。
"""

from __future__ import annotations

import os

from fastapi import APIRouter, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from src import webui
from src.webui_modules.ai_handlers import (
    handle_ai_presets,
    handle_ai_providers_models,
    handle_ai_providers_test,
)
from src.webui_modules.asgi_deps import (
    head_json_response,
    json_response,
    make_request_adapter,
    read_json_body,
    require_guard,
)
from src.webui_modules.asgi_schemas import ConfigGetResponse
from src.webui_modules.secrets_handlers import handle_secrets_write
from src.webui_modules.social_media_service import serve_signed_social_media
from src.webui_modules.theme_handlers import (
    handle_blog_card_style_set,
    handle_frontend_mode_set,
    handle_theme_activate,
    handle_theme_delete,
    handle_theme_settings_set,
    handle_theme_spa_guide,
    handle_theme_starter_zip,
    handle_theme_upload,
    handle_themes_get,
)

_THEME_UPLOAD_MAX_BYTES = 15 * 1024 * 1024

router = APIRouter()


# ── 1. 配置中心与密钥管理 ───────────────────────────────────────────────────────
def _build_config_get_payload() -> tuple[dict, int]:
    try:
        with webui._mutation_lock:
            raw = webui._load_raw_config()
            revision = webui.config_state_revision(webui.CONFIG_PATH, webui.ENV_PATH)
    except Exception as e:
        return {"ok": False, "errors": [f"读取 config.json 失败: {type(e).__name__}"]}, 500
    return {
        "ok": True,
        "config": webui.redact_sensitive_config(raw),
        "revision": revision,
        "cred_status": webui._cred_status(raw),
        "qq_bot_status": webui._qq_bot_status(raw),
        "env_status": webui._env_status(raw),
        "config_path": webui.CONFIG_PATH.name,
        "auth_required": bool(os.getenv("WEB_ADMIN_TOKEN", "")),
        "can_restart": webui._on_restart_cb is not None,
        "can_poll": webui._on_poll_cb is not None,
        "can_test_push": (webui._on_test_push_async_cb is not None) or (webui._on_test_push_cb is not None),
    }, 200


@router.get("/api/config", operation_id="get_config", response_model=ConfigGetResponse)
def route_config_get(request: Request) -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    payload, status = _build_config_get_payload()
    return json_response(payload, status)


@router.head("/api/config", include_in_schema=False)
def route_config_head(request: Request) -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    payload, status = _build_config_get_payload()
    return head_json_response(payload, status)


@router.put("/api/config", operation_id="put_config")
async def route_config_put(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    raw, err_resp = await read_json_body(request)
    if err_resp is not None or raw is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)

    def _apply() -> Response:
        expected_revision = webui._read_expected_revision(adapter, raw)
        if expected_revision is None:
            return adapter.to_starlette_response()
        merged = raw
        try:
            with webui._mutation_lock:
                curr_raw = webui._load_raw_config()
            merged = webui.restore_sensitive_config(raw, curr_raw)
        except Exception:
            pass
        errors = webui.redact_config_error_messages(
            webui.validate_config(merged, schema_path=webui.SCHEMA_PATH),
            merged,
        )
        if errors:
            return json_response({"ok": False, "errors": errors}, 400)
        with webui._mutation_lock:
            if webui._check_expected_revision_locked(adapter, expected_revision) is None:
                return adapter.to_starlette_response()
            try:
                webui.save_config(merged, path=webui.CONFIG_PATH)
            except Exception as e:
                return json_response({"ok": False, "errors": [f"写入 config.json 失败: {type(e).__name__}"]}, 500)
            revision = webui.config_state_revision(webui.CONFIG_PATH, webui.ENV_PATH)
            report = webui._trigger_reload_report()
        webui._log_saved_reload("配置", report)
        adapter._audit("config.update", details={
            "saved": True,
            "reloaded": report["reloaded"],
            "components": report["reload"]["components"],
        })
        return json_response({
            "ok": True,
            "saved": True,
            "revision": revision,
            **report,
            "cred_status": webui._cred_status(merged),
            "qq_bot_status": webui._qq_bot_status(merged),
        }, 200)

    return await run_in_threadpool(_apply)


@router.put("/api/config/commit", operation_id="put_config_commit")
async def route_config_commit(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)

    def _apply() -> Response:
        expected_revision = webui._read_expected_revision(adapter, body)
        if expected_revision is None:
            return adapter.to_starlette_response()
        raw, updates, removes, renames, op_errors = webui._validate_secret_commit_operations(body)
        try:
            with webui._mutation_lock:
                curr_raw = webui._load_raw_config()
            raw = webui.restore_sensitive_config(raw, curr_raw)
        except Exception:
            pass
        errors = webui.redact_config_error_messages(
            list(op_errors) + webui.validate_config(raw, schema_path=webui.SCHEMA_PATH),
            raw,
            updates,
        )
        if errors:
            return json_response({"ok": False, "errors": errors}, 400)
        with webui._mutation_lock:
            if webui._check_expected_revision_locked(adapter, expected_revision) is None:
                return adapter.to_starlette_response()
            try:
                result = webui.commit_config_and_secrets(
                    raw,
                    secret_updates=updates,
                    secret_removes=removes,
                    secret_renames=renames,
                    config_path=webui.CONFIG_PATH,
                    env_path=webui.ENV_PATH,
                )
            except ValueError as e:
                return json_response({"ok": False, "errors": [f"组合提交失败: {e}"]}, 400)
            except Exception as e:
                return json_response({"ok": False, "errors": [f"组合提交失败: {type(e).__name__}"]}, 500)
            touched_keys = set(result.get("updated") or []) | set(result.get("removed") or [])
            for acc_id in webui.extract_touched_account_ids(raw, touched_keys):
                webui._rotate_account_creds(acc_id)
            revision = webui.config_state_revision(webui.CONFIG_PATH, webui.ENV_PATH)
            report = webui._trigger_reload_report()
        webui._log_saved_reload("组合配置与 Bot 凭证", report)
        adapter._audit(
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
            latest = webui._load_raw_config()
        except Exception:
            latest = raw
        return json_response({
            "ok": True,
            "saved": True,
            "revision": revision,
            **report,
            "updated": result["updated"],
            "removed": result["removed"],
            "renamed": result["renamed"],
            "cred_status": webui._cred_status(latest),
            "qq_bot_status": webui._qq_bot_status(latest),
            "env_status": webui._env_status(latest),
        }, 200)

    return await run_in_threadpool(_apply)


def _serve_config_reveal(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    try:
        with webui._mutation_lock:
            raw = webui._load_raw_config()
    except Exception as e:
        return json_response({"ok": False, "errors": [f"读取 config.json 失败: {type(e).__name__}"]}, 500)
    adapter._audit("config.reveal_sensitive", details={"reason": "admin_requested"})
    return json_response({"ok": True, "config": raw}, 200)


@router.post("/api/config/reveal", operation_id="post_config_reveal")
def route_config_reveal_post(request: Request) -> Response:
    return _serve_config_reveal(request)


@router.put("/api/config/reveal", operation_id="put_config_reveal")
def route_config_reveal_put(request: Request) -> Response:
    return _serve_config_reveal(request)


async def _serve_config_restore(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)

    def _apply() -> Response:
        expected_revision = webui._read_expected_revision(adapter, body)
        if expected_revision is None:
            return adapter.to_starlette_response()
        filename = str(body.get("name") or body.get("filename", "")).strip()
        if not webui._HISTORY_NAME_RE.match(filename):
            return json_response({"ok": False, "errors": [f"非法快照文件名: {filename!r}"]}, 400)
        src = webui._history_dir(webui.CONFIG_PATH) / filename
        if not src.is_file():
            return json_response({"ok": False, "errors": [f"快照文件不存在: {filename!r}"]}, 404)
        import json5
        try:
            with open(src, "r", encoding="utf-8") as f:
                raw = json5.load(f)
        except Exception as e:
            return json_response({"ok": False, "errors": [f"解析快照失败: {type(e).__name__}"]}, 500)
        errors = webui.redact_config_error_messages(
            webui.validate_config(raw, schema_path=webui.SCHEMA_PATH),
            raw,
        )
        if errors:
            return json_response({"ok": False, "errors": errors}, 400)
        with webui._mutation_lock:
            if webui._check_expected_revision_locked(adapter, expected_revision) is None:
                return adapter.to_starlette_response()
            try:
                webui.save_config(raw, path=webui.CONFIG_PATH)
            except Exception as e:
                return json_response({"ok": False, "errors": [f"写入 config.json 失败: {type(e).__name__}"]}, 500)
            revision = webui.config_state_revision(webui.CONFIG_PATH, webui.ENV_PATH)
            report = webui._trigger_reload_report()
        webui._log_saved_reload("恢复历史配置", report)
        adapter._audit("config.restore", target=filename, details={
            "saved": True,
            "reloaded": report["reloaded"],
            "components": report["reload"]["components"],
        })
        return json_response({
            "ok": True,
            "saved": True,
            "revision": revision,
            **report,
            "restored": filename,
            "restored_from": filename,
            "cred_status": webui._cred_status(raw),
            "qq_bot_status": webui._qq_bot_status(raw),
        }, 200)

    return await run_in_threadpool(_apply)


@router.post("/api/config/rollback", operation_id="post_config_rollback")
async def route_config_rollback(request: Request) -> Response:
    return await _serve_config_restore(request)


@router.post("/api/config/restore", operation_id="post_config_restore")
async def route_config_restore(request: Request) -> Response:
    return await _serve_config_restore(request)


@router.post("/api/secrets", operation_id="post_secrets")
async def route_secrets_post(request: Request) -> Response:
    from src.webui_modules.asgi_app import _read_bounded_body

    raw, err_resp = await _read_bounded_body(request, 5 * 1024 * 1024)
    if err_resp is not None:
        return err_resp
    adapter = make_request_adapter(request, body=raw or b"")
    await run_in_threadpool(handle_secrets_write, adapter)
    return adapter.to_starlette_response()


# ── 2. 主题与前端模式管理 ───────────────────────────────────────────────────────
@router.get("/api/themes", operation_id="get_themes")
def route_themes_get(request: Request) -> Response:
    adapter = make_request_adapter(request)
    handle_themes_get(adapter)
    return adapter.to_starlette_response()


@router.head("/api/themes", include_in_schema=False)
def route_themes_head(request: Request) -> Response:
    adapter = make_request_adapter(request)
    handle_themes_get(adapter)
    return adapter.to_starlette_response()


@router.get("/api/themes/starter.zip", operation_id="get_themes_starter_zip")
def route_themes_starter_zip(request: Request) -> Response:
    adapter = make_request_adapter(request)
    handle_theme_starter_zip(adapter)
    return adapter.to_starlette_response()


@router.get("/api/themes/spa-guide.md", operation_id="get_themes_spa_guide")
def route_themes_spa_guide(request: Request) -> Response:
    adapter = make_request_adapter(request)
    handle_theme_spa_guide(adapter)
    return adapter.to_starlette_response()


async def _serve_theme_post(request: Request, fn, *, max_bytes: int = 5 * 1024 * 1024) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request, max_bytes=max_bytes)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)
    await run_in_threadpool(fn, adapter, body)
    return adapter.to_starlette_response()


@router.post("/api/themes/activate", operation_id="post_themes_activate")
async def route_themes_activate(request: Request) -> Response:
    return await _serve_theme_post(request, handle_theme_activate)


@router.post("/api/themes/frontend", operation_id="post_themes_frontend")
async def route_themes_frontend(request: Request) -> Response:
    return await _serve_theme_post(request, handle_frontend_mode_set)


@router.post("/api/themes/upload", operation_id="post_themes_upload")
async def route_themes_upload(request: Request) -> Response:
    return await _serve_theme_post(request, handle_theme_upload, max_bytes=_THEME_UPLOAD_MAX_BYTES)


@router.post("/api/themes/settings", operation_id="post_themes_settings")
async def route_themes_settings(request: Request) -> Response:
    return await _serve_theme_post(request, handle_theme_settings_set)


@router.post("/api/themes/card-style", operation_id="post_themes_card_style")
async def route_themes_card_style(request: Request) -> Response:
    return await _serve_theme_post(request, handle_blog_card_style_set)


@router.delete("/api/themes/{theme_id:path}", operation_id="delete_theme")
def route_themes_delete(request: Request, theme_id: str) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    handle_theme_delete(adapter, theme_id)
    return adapter.to_starlette_response()


# ── 3. 社媒会话写操作、单帖工具与签名媒体直出 ────────────────────────────────────
@router.post("/api/social/ig_session", operation_id="post_social_ig_session")
async def route_social_ig_session_save(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)

    def _run() -> Response:
        expected_revision = webui._read_expected_revision(adapter, body)
        if expected_revision is None:
            return adapter.to_starlette_response()
        ok, cookie_count = webui._social_handle_ig_session_save(
            adapter,
            body,
            load_raw_config=webui._load_raw_config,
            trigger_reload=webui._trigger_reload_report,
            update_env_file=lambda values, **kwargs: webui.update_env_file(values, path=webui.ENV_PATH, **kwargs),
            mutation_lock=webui._mutation_lock,
            expected_revision=expected_revision,
            check_revision_locked=webui._check_expected_revision_locked,
            get_revision=lambda: webui.config_state_revision(webui.CONFIG_PATH, webui.ENV_PATH),
        )
        if ok:
            adapter._audit("social.ig_session.save", details={"cookie_count": cookie_count})
        return adapter.to_starlette_response()

    return await run_in_threadpool(_run)


@router.post("/api/social/ig_session/check", operation_id="post_social_ig_session_check")
def route_social_ig_session_check(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    webui._social_handle_ig_session_check(adapter, load_raw_config=webui._load_raw_config)
    return adapter.to_starlette_response()


@router.post("/api/social/ig_session/clear", operation_id="post_social_ig_session_clear")
async def route_social_ig_session_clear(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)

    def _run() -> Response:
        expected_revision = webui._read_expected_revision(adapter, body)
        if expected_revision is None:
            return adapter.to_starlette_response()
        if webui._social_handle_ig_session_clear(
            adapter,
            trigger_reload=webui._trigger_reload_report,
            update_env_file=webui.update_env_file,
            mutation_lock=webui._mutation_lock,
            expected_revision=expected_revision,
            check_revision_locked=webui._check_expected_revision_locked,
            get_revision=lambda: webui.config_state_revision(webui.CONFIG_PATH, webui.ENV_PATH),
            env_path=webui.ENV_PATH,
        ):
            adapter._audit("social.ig_session.clear")
        return adapter.to_starlette_response()

    return await run_in_threadpool(_run)


@router.post("/api/social/parse_post", operation_id="post_social_parse_post")
async def route_social_parse_post(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)
    await run_in_threadpool(
        webui._social_tool_handle_parse_post,
        adapter,
        body,
        load_raw_config=webui._load_raw_config,
    )
    return adapter.to_starlette_response()


@router.post("/api/social/manual_push", operation_id="post_social_manual_push")
async def route_social_manual_push(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)
    await run_in_threadpool(
        webui._social_tool_handle_manual_push,
        adapter,
        body,
        load_raw_config=webui._load_raw_config,
    )
    return adapter.to_starlette_response()


@router.get("/api/social/preview_media/{token}", operation_id="get_social_preview_media")
async def route_social_preview_media(request: Request, token: str) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    await run_in_threadpool(
        webui._social_tool_handle_preview_media,
        adapter,
        token,
        load_raw_config=webui._load_raw_config,
    )
    return adapter.to_starlette_response()


@router.get("/api/social/media/{token:path}", operation_id="get_social_signed_media")
def route_social_signed_media(request: Request, token: str) -> Response:  # noqa: ARG001
    adapter = make_request_adapter(request)
    serve_signed_social_media(adapter, request.url.path)
    return adapter.to_starlette_response()


@router.head("/api/social/media/{token:path}", include_in_schema=False)
def route_social_signed_media_head(request: Request, token: str) -> Response:  # noqa: ARG001
    adapter = make_request_adapter(request)
    serve_signed_social_media(adapter, request.url.path)
    return adapter.to_starlette_response()


# ── 4. 成员中断投递核实 ────────────────────────────────────────────────────────
@router.get("/api/member-delivery/intents", operation_id="get_member_delivery_intents")
def route_member_delivery_intents(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    webui._route_member_delivery_intents(adapter)
    return adapter.to_starlette_response()


@router.post("/api/member-delivery/resolve", operation_id="post_member_delivery_resolve")
async def route_member_delivery_resolve(request: Request) -> Response:
    adapter, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    actor = (adapter._current_user() or {}).get("username")
    if not actor:
        return json_response({"ok": False, "error": "authenticated_actor_required"}, 403)
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)

    def _apply() -> Response:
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
            return json_response({"ok": False, "error": "invalid_resolution"}, 400)
        except DeliveryStateError:
            return json_response({"ok": False, "error": "delivery_state_unavailable"}, 503)
        return json_response({"ok": changed}, 200 if changed else 409)

    return await run_in_threadpool(_apply)


# ── 5. 多渠道 AI 预设、模型发现与连通性测试 ────────────────────────────────────
@router.get("/api/ai/presets", operation_id="get_ai_presets")
def route_ai_presets_get(request: Request) -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    payload, status = handle_ai_presets()
    return json_response(payload, status)


@router.post("/api/ai/providers/models", operation_id="post_ai_providers_models")
async def route_ai_providers_models(request: Request) -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)
    payload, status = await handle_ai_providers_models(body)
    return json_response(payload, status)


@router.post("/api/ai/providers/test", operation_id="post_ai_providers_test")
async def route_ai_providers_test(request: Request) -> Response:
    _, rejected = require_guard(request, need_admin=True)
    if rejected is not None:
        return rejected
    body, err_resp = await read_json_body(request)
    if err_resp is not None or body is None:
        return err_resp or json_response({"ok": False, "errors": ["请求体格式错误"]}, 400)
    payload, status = await handle_ai_providers_test(body)
    return json_response(payload, status)


__all__ = ["router"]
