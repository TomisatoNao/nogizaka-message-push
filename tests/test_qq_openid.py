import asyncio
import pytest

from src import qq_openid
from src.webui_modules.system_handlers import (
    validate_openid_action_request,
    validate_test_push_request,
)


def test_group_openid_matching_ignores_c2c_events() -> None:
    c2c = {
        "t": "C2C_MESSAGE_CREATE",
        "d": {"author": {"user_openid": "USER_OPENID", "username": "user"}},
    }
    group = {
        "t": "GROUP_AT_MESSAGE_CREATE",
        "d": {
            "group_openid": "GROUP_OPENID",
            "author": {"member_openid": "MEMBER_OPENID", "username": "member"},
        },
    }
    assert qq_openid._match_openid_event(c2c, "group") is None
    assert qq_openid._match_openid_event(group, "group") == {
        "openid": "GROUP_OPENID",
        "sender": "member",
        "raw": group,
    }


def test_user_openid_matching_ignores_group_events() -> None:
    group = {
        "t": "GROUP_AT_MESSAGE_CREATE",
        "d": {
            "group_openid": "GROUP_OPENID",
            "author": {"member_openid": "MEMBER_OPENID", "username": "member"},
        },
    }
    c2c = {
        "t": "C2C_MESSAGE_CREATE",
        "d": {"author": {"user_openid": "USER_OPENID", "username": "user"}},
    }
    assert qq_openid._match_openid_event(group, "user") is None
    assert qq_openid._match_openid_event(c2c, "user") == {
        "openid": "USER_OPENID",
        "sender": "user",
        "raw": c2c,
    }


@pytest.mark.asyncio
async def test_passive_capture_reuses_active_listener_without_opening_websocket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    qq_openid.stop_session()
    qq_openid._active_listeners.clear()
    qq_openid._active_listeners["app_live_1"] = 1

    async def fail_listen_once(*_args, **_kwargs):
        raise AssertionError("listen_once must not be called when listener is already active")

    monkeypatch.setattr(qq_openid, "listen_once", fail_listen_once)
    try:
        ok, msg = qq_openid.start_session("app_live_1", "secret", mode="group")
        assert ok is True
        assert "复用在线监听" in msg
        snap = qq_openid.get_state()
        assert snap["state"] == "waiting"
        assert snap["via_existing_listener"] is True
        assert snap["mode"] == "group"

        # Mismatched C2C event must be ignored in group mode
        assert not qq_openid._try_capture_from_listener(
            "app_live_1",
            {"t": "C2C_MESSAGE_CREATE", "d": {"author": {"user_openid": "U1"}}},
        )
        # Matching event from a different app_id must be ignored
        assert not qq_openid._try_capture_from_listener(
            "other_app",
            {"t": "GROUP_AT_MESSAGE_CREATE", "d": {"group_openid": "G_WRONG", "author": {}}},
        )
        # Matching group event completes passive session
        assert qq_openid._try_capture_from_listener(
            "app_live_1",
            {
                "t": "GROUP_AT_MESSAGE_CREATE",
                "d": {
                    "group_openid": "G_OK_123",
                    "author": {"member_openid": "M1", "username": "tester"},
                },
            },
        )
        await asyncio.sleep(0)
        done_snap = qq_openid.get_state()
        assert done_snap["state"] == "captured"
        assert done_snap["openid"] == "G_OK_123"
        assert done_snap["sender"] == "tester"
        assert done_snap["via_existing_listener"] is True
    finally:
        qq_openid.stop_session()
        qq_openid._active_listeners.clear()
        qq_openid._session.__init__()


@pytest.mark.asyncio
async def test_passive_capture_stop_session_cancels_cleanly() -> None:
    qq_openid.stop_session()
    qq_openid._active_listeners.clear()
    qq_openid._active_listeners["app_live_2"] = 1
    try:
        ok, _ = qq_openid.start_session("app_live_2", "secret", mode="user")
        assert ok is True
        assert qq_openid.get_state()["state"] == "waiting"
        qq_openid.stop_session()
        await asyncio.sleep(0)
        assert qq_openid.get_state()["state"] == "stopped"
    finally:
        qq_openid.stop_session()
        qq_openid._active_listeners.clear()
        qq_openid._session.__init__()


def test_validate_openid_action_request_resolves_source_bot_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SOURCE_BOT_CLIENT_SECRET", "from-source-env")
    parsed, err = validate_openid_action_request(
        "start",
        {
            "app_id": "102000123",
            "bot_name": "new_bot",
            "source_bot_name": "source_bot",
            "mode": "group",
        },
    )
    assert err is None
    assert parsed == ("start", "102000123", "from-source-env", "group")

    parsed_missing, err_missing = validate_openid_action_request(
        "start",
        {
            "app_id": "102000123",
            "source_bot_name": "missing_bot",
            "mode": "user",
        },
    )
    assert parsed_missing is None
    assert err_missing is not None
    payload, status = err_missing
    assert status == 400
    assert "MISSING_BOT_CLIENT_SECRET" in payload["errors"][0]


def test_validate_test_push_request_normalizes_telegram_alias() -> None:
    parsed, err = validate_test_push_request(
        {"channel": "telegram", "target": "tg_main", "text": "hello"}
    )
    assert err is None
    assert parsed == ("tg", "tg_main", "hello")
