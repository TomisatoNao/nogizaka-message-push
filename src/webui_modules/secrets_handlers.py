"""src/webui_modules/secrets_handlers.py — .env 凭证写入与删除 HTTP 处理。"""

from __future__ import annotations

import os
import sys
from typing import Any


def _webui_mod():
    mod = sys.modules.get("src.webui")
    if mod is None:
        from src import webui as mod
    return mod


def handle_secrets_write(handler: Any) -> None:
    """写入或删除 .env 凭证，并在修改锁内校验修订号与触发热重载。"""
    w = _webui_mod()
    if not handler._check_auth():
        return
    body = handler._read_body_json()
    if body is None:
        return
    expected_revision = w._read_expected_revision(handler, body)
    if expected_revision is None:
        return
    remove = body.get("remove")
    if isinstance(remove, list) and remove and not body.get("values"):
        bad = [
            k for k in remove
            if not isinstance(k, str) or k in w._FORBIDDEN_ENV_KEYS or not w._SECRET_KEY_RE.match(k)
        ]
        if bad:
            handler._send_json({"ok": False, "errors": [f"不允许删除的变量: {bad}"]}, 400)
            return
        with w._mutation_lock:
            if w._check_expected_revision_locked(handler, expected_revision) is None:
                return
            try:
                w.update_env_file({}, remove=remove, path=w.ENV_PATH)
            except Exception as e:
                handler._send_json({"ok": False, "errors": [f"写入 .env 失败: {type(e).__name__}"]}, 500)
                return
            for key in remove:
                os.environ.pop(key, None)
            revision = w.config_state_revision(w.CONFIG_PATH, w.ENV_PATH)
            report = w._trigger_reload_report()
        raw = None
        try:
            raw = w._load_raw_config()
            status = {"cred_status": w._cred_status(raw), "qq_bot_status": w._qq_bot_status(raw)}
        except Exception:
            status = {}
        handler._audit("secrets.remove", details={
            "keys": ",".join(sorted(remove)),
            "saved": True,
            "reloaded": report["reloaded"],
            "components": report["reload"]["components"],
        })
        handler._send_json({
            "ok": True, "saved": True, "revision": revision, **report,
            "removed": sorted(remove), "env_status": w._env_status(raw), **status,
        })
        return

    values = body.get("values")
    if not isinstance(values, dict):
        handler._send_json({"ok": False, "errors": ["缺少 values 对象"]}, 400)
        return

    errors = w.redact_config_error_messages(w.validate_secret_values(values), values)
    account = body.get("account")
    if account is not None:
        try:
            raw = w._load_raw_config()
        except Exception as e:
            handler._send_json({"ok": False, "errors": [f"读取 config.json 失败: {type(e).__name__}"]}, 500)
            return
        if account not in raw.get("accounts", {}):
            errors.append(f"未知账号: {account!r}")
    if errors:
        handler._send_json({"ok": False, "errors": errors}, 400)
        return

    with w._mutation_lock:
        if w._check_expected_revision_locked(handler, expected_revision) is None:
            return
        try:
            w.update_env_file(values, path=w.ENV_PATH)
        except Exception as e:
            handler._send_json({"ok": False, "errors": [f"写入 .env 失败: {type(e).__name__}"]}, 500)
            return
        for key, val in values.items():
            os.environ[key] = val
        if account is not None:
            w._rotate_account_creds(account)
        revision = w.config_state_revision(w.CONFIG_PATH, w.ENV_PATH)
        report = w._trigger_reload_report()

    raw = None
    try:
        raw = w._load_raw_config()
        status = {"cred_status": w._cred_status(raw), "qq_bot_status": w._qq_bot_status(raw)}
    except Exception:
        status = {}
    handler._audit("secrets.update", target=str(account or ""), details={
        "keys": ",".join(sorted(values)),
        "saved": True,
        "reloaded": report["reloaded"],
        "components": report["reload"]["components"],
    })
    handler._send_json({
        "ok": True, "saved": True, "revision": revision, **report,
        "updated": sorted(values), "env_status": w._env_status(raw), **status,
    })
