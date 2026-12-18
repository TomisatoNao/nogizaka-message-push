"""Tests for decoupled immutable account IDs and mutable display names."""

from __future__ import annotations

import copy
import time

import src.auth as auth
import src.config.config as cfg
from src.webui_modules import config_service


def _base_config() -> dict:
    return {
        "channels": {"napcat": False, "tg": False, "qq_official": False},
        "accounts": {
            "nogi_k8x2m9": {"name": "乃木坂主号", "group": "nogizaka46", "auth": "web"},
            "legacy_acc": {"group": "sakurazaka46", "auth": "mobile"},
        },
        "monitor": [
            {"id": "42", "name": "冨里 奈央", "account": "nogi_k8x2m9", "groups": []},
        ],
    }


def test_validate_config_supports_display_name_and_legacy_accounts():
    raw = _base_config()
    assert config_service.validate_config(raw) == []

    # Renaming the display name keeps monitor[].account binding valid.
    renamed = copy.deepcopy(raw)
    renamed["accounts"]["nogi_k8x2m9"]["name"] = "五期生专用号 · 乃木坂"
    assert config_service.validate_config(renamed) == []


def test_validate_config_rejects_invalid_account_display_name():
    with_newline = _base_config()
    with_newline["accounts"]["nogi_k8x2m9"]["name"] = "bad\nname"
    errs = config_service.validate_config(with_newline)
    assert any("显示名称" in e for e in errs)

    too_long = _base_config()
    too_long["accounts"]["nogi_k8x2m9"]["name"] = "名" * 65
    errs_long = config_service.validate_config(too_long)
    assert errs_long


def test_match_account_credentials_and_display_name_helper(monkeypatch):
    monkeypatch.setenv("NOGI_K8X2M9_TOKEN", "jwt_tok_123")
    monkeypatch.setenv("NOGI_K8X2M9_COOKIE", "session=abc")

    raw = _base_config()
    matched = cfg._match_account_credentials(copy.deepcopy(raw))
    acc = matched["accounts"]["nogi_k8x2m9"]
    assert acc["name"] == "乃木坂主号"
    assert acc["init_token"] == "jwt_tok_123"
    assert acc["init_cookie"] == "session=abc"
    assert acc["group_type"] == "nogizaka46"

    assert cfg.get_account_display_name("nogi_k8x2m9", raw["accounts"]) == "乃木坂主号"
    assert cfg.get_account_display_name("legacy_acc", raw["accounts"]) == "legacy_acc"
    assert cfg.get_account_display_name("missing_acc", raw["accounts"]) == "missing_acc"


def test_rename_account_credential_updates_all_account_tables(tmp_path, monkeypatch):
    db_path = tmp_path / "auth.db"
    monkeypatch.setattr(auth, "AUTH_DB_PATH", db_path)
    monkeypatch.setattr(auth, "_auth_conn", None)
    conn = auth.get_auth_db()
    try:
        auth.set_account_credential("old_id", "web", {"token": "t1", "cookies": {"session": "s1"}})
        auth.save_env_seen({"old_id": "fp1"})
        with conn:
            conn.execute(
                """
                INSERT INTO member_subscriptions (
                    account_id, member_id, member_name, state, sub_type, start_at, end_at, auto_renewing, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("old_id", "42", "冨里 奈央", "active", "monthly", None, None, 1, time.time()),
            )

        assert auth.rename_account_credential("old_id", "new_id") is True
        assert auth.get_account_credential("old_id") is None
        assert auth.get_account_credential("new_id") == {"token": "t1", "cookies": {"session": "s1"}}
        assert auth.load_env_seen() == {"new_id": "fp1"}
        rows = conn.execute(
            "SELECT account_id, member_id FROM member_subscriptions WHERE member_id = ?",
            ("42",),
        ).fetchall()
        assert rows == [("new_id", "42")]
    finally:
        with auth._lock:
            if auth._auth_conn is not None:
                auth._auth_conn.close()
                auth._auth_conn = None
