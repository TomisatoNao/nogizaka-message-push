"""Unit tests for private OneBot alert image delivery and passive /qr command."""

from __future__ import annotations

import asyncio

import pytest

import src.config.config as cfg
from src import app, notifier, qq_commands
from src.platforms import onebot_qr, tgbot


@pytest.mark.asyncio
async def test_send_private_alert_image_never_hits_groups(monkeypatch):
    qq_calls: list[tuple[str, str, str, bytes]] = []
    tg_calls: list[tuple[str, bytes]] = []

    class _FakeQQBot:
        def __init__(self, name, target_openid, group_openid, push_alert):
            self.name = name
            self.remark = ""
            self.target_openid = target_openid
            self.group_openid = group_openid
            self.push_alert = push_alert

        async def send_media_file(self, scope, target_openid, media_type, content, **_kw):
            qq_calls.append((scope, target_openid, media_type, content))
            return True

    class _FakeTGBot:
        def __init__(self, name, target_chat, push_alert=False, push_security_alert=False):
            self.name = name
            self.remark = ""
            self.target_chat = target_chat
            self.push_alert = push_alert
            self.push_security_alert = push_security_alert

        async def send_photo_bytes(self, image_bytes, **_kw):
            tg_calls.append((self.target_chat, image_bytes))
            return True

    monkeypatch.setattr(cfg, "ENABLE_NAPCAT_QQ", True, raising=False)
    monkeypatch.setattr(cfg, "NAPCAT_ROUTES", [{"group_id": 888888, "push_alert": True}], raising=False)
    monkeypatch.setattr(cfg, "ENABLE_QQ_OFFICIAL_BOT", True, raising=False)
    monkeypatch.setattr(cfg, "ENABLE_TG_BOT", True, raising=False)

    monkeypatch.setattr(
        notifier,
        "get_configured_bots",
        lambda: [
            _FakeQQBot("admin_bot", "USER_OPENID_1", "GROUP_OPENID_1", True),
            _FakeQQBot("group_only_bot", "", "GROUP_OPENID_2", True),
            _FakeQQBot("muted_bot", "USER_OPENID_2", "", False),
        ],
    )
    monkeypatch.setattr(
        tgbot,
        "get_configured_bots",
        lambda: [
            _FakeTGBot("tg_priv", "123456789", push_alert=True),
            _FakeTGBot("tg_group", "-100999999", push_alert=True),
            _FakeTGBot("tg_chan", "@my_channel", push_alert=True),
            _FakeTGBot("tg_sec", "987654321", push_alert=False, push_security_alert=True),
        ],
    )

    ok = await notifier.send_private_alert_image(b"PNGDATA")
    assert ok is True
    assert qq_calls == [("users", "USER_OPENID_1", "image", b"PNGDATA")]
    assert tg_calls == [("123456789", b"PNGDATA"), ("987654321", b"PNGDATA")]


@pytest.mark.asyncio
async def test_offline_alert_sends_qr_snapshot_and_isolates_failures(monkeypatch):
    text_calls: list[str] = []
    image_calls: list[bytes] = []

    async def fake_send_alert(_target_group: int, text: str) -> bool:
        text_calls.append(text)
        return True

    async def fake_send_private_image(image_bytes: bytes, **_kw) -> bool:
        image_calls.append(image_bytes)
        return True

    monkeypatch.setattr(notifier, "send_alert_message", fake_send_alert)
    monkeypatch.setattr(notifier, "send_private_alert_image", fake_send_private_image)
    monkeypatch.setattr(
        cfg,
        "ONEBOT_QR",
        {"enabled": True, "provider": "vnc", "vnc_host": "127.0.0.1", "vnc_port": 5900, "alert_send_snapshot": True},
        raising=False,
    )

    async def fake_capture(_conf=None):
        return b"FAKE_PNG_BYTES"

    monkeypatch.setattr(onebot_qr, "capture_login_qr_png", fake_capture)

    assert await app._send_napcat_session_alert("offline", "账号离线") is True
    assert len(text_calls) == 1
    assert image_calls == [b"FAKE_PNG_BYTES"]

    async def failing_capture(_conf=None):
        raise onebot_qr.OneBotQrError("unreachable", "connection refused")

    monkeypatch.setattr(onebot_qr, "capture_login_qr_png", failing_capture)
    assert await app._send_napcat_session_alert("offline", "账号离线") is True
    assert len(text_calls) == 2
    assert len(image_calls) == 1


@pytest.mark.asyncio
async def test_qr_command_security_cooldown_and_passive_reply(monkeypatch):
    sent_media: list[dict] = []
    sent_text: list[dict] = []

    class _FakeOfficialBot:
        app_id = "APP_1"
        name = "official1"

        async def send_media_file(
            self, scope, target_openid, media_type, content, *, filename="", msg_id="", msg_seq=1, **_kw
        ):
            sent_media.append({
                "scope": scope,
                "target": target_openid,
                "type": media_type,
                "content": content,
                "filename": filename,
                "msg_id": msg_id,
                "msg_seq": msg_seq,
            })
            return True

        async def send_private_text(self, target_openid, text, *, msg_id="", msg_seq=1, **_kw):
            sent_text.append({
                "target": target_openid,
                "text": text,
                "msg_id": msg_id,
                "msg_seq": msg_seq,
            })
            return True

    monkeypatch.setattr(cfg, "QQ_OFFICIAL_BOTS", [{"name": "b1", "app_id": "APP_1", "target_openid": "ADMIN_1"}], raising=False)
    monkeypatch.setattr(cfg, "QQ_COMMANDS_ALLOW", [], raising=False)
    monkeypatch.setattr(cfg, "QQ_COMMANDS_MODE", "all", raising=False)
    monkeypatch.setattr(
        cfg,
        "ONEBOT_QR",
        {"enabled": True, "provider": "vnc", "vnc_host": "127.0.0.1", "vnc_port": 5900, "command_cooldown_seconds": 30},
        raising=False,
    )
    qq_commands._qr_last_request_at.clear()

    async def fake_capture(_conf=None):
        return b"QR_PNG"

    monkeypatch.setattr(onebot_qr, "capture_login_qr_png", fake_capture)
    monkeypatch.setattr(qq_commands, "_select_official_bot", lambda _app_id="": _FakeOfficialBot())

    assert qq_commands.handle("/qr", "ADMIN_1", app_id="APP_1", group_openid="GROUP_1", msg_id="m0") is None
    assert qq_commands.handle("/qr", "STRANGER_1", app_id="APP_1", msg_id="m1") is None
    assert "/qr" not in (qq_commands.handle("/help", "ADMIN_1", group_openid="GROUP_1") or "")
    assert "/qr" in (qq_commands.handle("/help", "ADMIN_1") or "")

    ack = qq_commands.handle("扫码", "ADMIN_1", app_id="APP_1", msg_id="MSG_42")
    assert ack and "正在抓取" in ack
    await asyncio.sleep(0.05)

    assert len(sent_media) == 1
    assert sent_media[0]["scope"] == "users"
    assert sent_media[0]["target"] == "ADMIN_1"
    assert sent_media[0]["msg_id"] == "MSG_42"
    assert sent_media[0]["msg_seq"] == 2
    assert sent_media[0]["content"] == b"QR_PNG"
    assert sent_text == []

    cd_reply = qq_commands.handle("/qr", "ADMIN_1", app_id="APP_1", msg_id="MSG_43")
    assert cd_reply and "冷却" in cd_reply

    monkeypatch.setattr(cfg, "ONEBOT_QR", {"enabled": False}, raising=False)
    assert "/qr" not in (qq_commands.handle("/help", "ADMIN_1") or "")


@pytest.mark.asyncio
async def test_qr_refresh_command_guards_and_invocation(monkeypatch):
    sent_media = []
    click_calls = []

    class _FakeOfficialBot:
        app_id = "APP_1"

        async def send_media_file(self, scope, target_id, file_type, content, *, filename="", msg_id="", msg_seq=1, **_kw):
            sent_media.append({"scope": scope, "target": target_id, "content": content, "msg_id": msg_id})
            return True

        async def send_private_text(self, *_args, **_kw):
            return True

    async def fake_click(_conf=None, **kwargs):
        click_calls.append(kwargs)
        return b"REFRESHED_PNG"

    monkeypatch.setattr(cfg, "QQ_OFFICIAL_BOTS", [{"name": "b1", "app_id": "APP_1", "target_openid": "ADMIN_1"}], raising=False)
    monkeypatch.setattr(cfg, "QQ_COMMANDS_ALLOW", [], raising=False)
    monkeypatch.setattr(cfg, "QQ_COMMANDS_MODE", "all", raising=False)
    monkeypatch.setattr(onebot_qr, "click_and_capture_login_qr_png", fake_click)
    monkeypatch.setattr(qq_commands, "_select_official_bot", lambda _app_id="": _FakeOfficialBot())
    qq_commands._qr_last_request_at.clear()

    # Disabled click guard
    monkeypatch.setattr(
        cfg,
        "ONEBOT_QR",
        {"enabled": True, "provider": "vnc", "vnc_host": "127.0.0.1", "allow_vnc_click": False},
        raising=False,
    )
    reply_dis = qq_commands.handle("/qr 刷新", "ADMIN_1", app_id="APP_1", msg_id="m1")
    assert reply_dis and "allow_vnc_click" in reply_dis
    assert "/qr 刷新" not in (qq_commands.handle("/help", "ADMIN_1") or "")

    # Unset coordinate guard
    monkeypatch.setattr(
        cfg,
        "ONEBOT_QR",
        {"enabled": True, "provider": "vnc", "vnc_host": "127.0.0.1", "allow_vnc_click": True, "vnc_refresh_click": ""},
        raising=False,
    )
    reply_unset = qq_commands.handle("刷新登录码", "ADMIN_1", app_id="APP_1", msg_id="m2")
    assert reply_unset and "vnc_refresh_click" in reply_unset

    # Group and stranger blocked
    monkeypatch.setattr(
        cfg,
        "ONEBOT_QR",
        {
            "enabled": True,
            "provider": "vnc",
            "vnc_host": "127.0.0.1",
            "allow_vnc_click": True,
            "vnc_refresh_click": "1159,503",
            "command_cooldown_seconds": 30,
        },
        raising=False,
    )
    assert qq_commands.handle("/qr 刷新", "ADMIN_1", app_id="APP_1", group_openid="GROUP_1", msg_id="m3") is None
    assert qq_commands.handle("刷新登录码", "STRANGER_1", app_id="APP_1", msg_id="m4") is None
    assert "/qr 刷新" in (qq_commands.handle("/help", "ADMIN_1") or "")

    # Allowed private admin invokes click refresh
    ack = qq_commands.handle("/qr 刷新", "ADMIN_1", app_id="APP_1", msg_id="MSG_99")
    assert ack and "正在点击刷新" in ack
    await asyncio.sleep(0.05)

    assert click_calls == [{"use_refresh_point": True}]
    assert len(sent_media) == 1
    assert sent_media[0]["content"] == b"REFRESHED_PNG"
    assert sent_media[0]["msg_id"] == "MSG_99"
