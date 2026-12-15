"""Unit tests for pure-Python RFB 3.8 / VNCAuth screen capture."""

from __future__ import annotations

import asyncio
import io
import struct

from PIL import Image
import pytest

import src.config.config as cfg
from src.platforms.onebot_vnc import (
    OneBotVncConfig,
    OneBotVncError,
    _des_encrypt_block,
    capture_vnc_png,
    load_vnc_config,
    vnc_auth_response,
    vnc_status_snapshot,
)
from src.webui_modules import config_service


def test_des_nist_vector_and_vnc_auth_bit_reversal():
    # Official NIST DES test vector: key=133457799BBCDFF1, pt=0123456789ABCDEF -> 85E813540F0AB405
    key = bytes.fromhex("133457799BBCDFF1")
    pt = bytes.fromhex("0123456789ABCDEF")
    assert _des_encrypt_block(pt, key).hex().upper() == "85E813540F0AB405"

    challenge = b"0123456789abcdef"
    resp = vnc_auth_response(challenge, "secretpw")
    assert len(resp) == 16
    assert resp != vnc_auth_response(challenge, "otherpwd")


class _MockRfbServer:
    def __init__(
        self,
        *,
        password: str | None = "secret12",
        width: int = 400,
        height: int = 360,
        send_noise_msgs: bool = False,
        hang_before_frame: bool = False,
        split_rects: bool = False,
        draw_complex_frame: bool = False,
    ) -> None:
        self.password = password
        self.width = width
        self.height = height
        self.send_noise_msgs = send_noise_msgs
        self.hang_before_frame = hang_before_frame
        self.split_rects = split_rects
        self.draw_complex_frame = draw_complex_frame
        self.server: asyncio.AbstractServer | None = None
        self.port: int = 0
        self.client_shared_flags: list[int] = []

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._handle_client, "127.0.0.1", 0)
        sock = self.server.sockets[0]
        self.port = int(sock.getsockname()[1])

    async def close(self) -> None:
        if self.server is not None:
            self.server.close()
            await self.server.wait_closed()

    def _build_rgbx_frame(self) -> bytes:
        img = Image.new("RGB", (self.width, self.height), (24, 24, 30))
        if self.draw_complex_frame:
            for x in range(self.width):
                for y in range(self.height):
                    img.putpixel((x, y), ((x * 37) % 255, (y * 53) % 255, ((x ^ y) * 19) % 255))
        else:
            # Draw a centered 320x320 white dialog simulating a QQ login window on dark desktop
            cx0, cy0 = max(10, self.width // 2 - 160), max(10, self.height // 2 - 160)
            cx1, cy1 = min(self.width - 10, cx0 + 320), min(self.height - 10, cy0 + 320)
            for x in range(cx0, cx1):
                for y in range(cy0, cy1):
                    img.putpixel((x, y), (250, 250, 250))
            img.putpixel((cx0 + 20, cy0 + 20), (10, 180, 90))
        return img.convert("RGBX").tobytes()

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            writer.write(b"RFB 003.008\n")
            await writer.drain()
            client_ver = await reader.readexactly(12)
            assert client_ver == b"RFB 003.008\n"

            if self.password is None:
                writer.write(b"\x01\x01")  # 1 type: None(1)
                await writer.drain()
                chosen = (await reader.readexactly(1))[0]
                assert chosen == 1
                writer.write(struct.pack("!I", 0))
                await writer.drain()
            else:
                writer.write(b"\x01\x02")  # 1 type: VNCAuth(2)
                await writer.drain()
                chosen = (await reader.readexactly(1))[0]
                assert chosen == 2
                challenge = b"ABCDEFGH12345678"
                writer.write(challenge)
                await writer.drain()
                resp = await reader.readexactly(16)
                expected = vnc_auth_response(challenge, self.password)
                if resp != expected:
                    msg = b"Auth failed"
                    writer.write(struct.pack("!II", 1, len(msg)) + msg)
                    await writer.drain()
                    return
                writer.write(struct.pack("!I", 0))
                await writer.drain()

            shared = (await reader.readexactly(1))[0]
            self.client_shared_flags.append(shared)

            pf = struct.pack("!BBBBHHHBBB3x", 32, 24, 0, 1, 255, 255, 255, 0, 8, 16)
            name = b"snowluma-test"
            writer.write(struct.pack("!HH", self.width, self.height) + pf + struct.pack("!I", len(name)) + name)
            await writer.drain()

            # Read SetPixelFormat(20) + SetEncodings(8) + FramebufferUpdateRequest(10)
            while True:
                msg_id = (await reader.readexactly(1))[0]
                if msg_id == 0:
                    await reader.readexactly(19)
                elif msg_id == 2:
                    _, cnt = struct.unpack("!BH", await reader.readexactly(3))
                    await reader.readexactly(cnt * 4)
                elif msg_id == 3:
                    await reader.readexactly(9)
                    break

            if self.hang_before_frame:
                await asyncio.sleep(0.2)
                return

            if self.send_noise_msgs:
                writer.write(b"\x02")  # Bell
                cut = b"clipboard"
                writer.write(struct.pack("!B3xI", 3, len(cut)) + cut)
                await writer.drain()

            rgbx = self._build_rgbx_frame()
            if self.split_rects:
                half_h = self.height // 2
                top_bytes = rgbx[: self.width * half_h * 4]
                bot_bytes = rgbx[self.width * half_h * 4 :]
                writer.write(struct.pack("!BBH", 0, 0, 2))
                writer.write(struct.pack("!HHHHi", 0, 0, self.width, half_h, 0) + top_bytes)
                writer.write(struct.pack("!HHHHi", 0, half_h, self.width, self.height - half_h, 0) + bot_bytes)
            else:
                writer.write(struct.pack("!BBH", 0, 0, 1))
                writer.write(struct.pack("!HHHHi", 0, 0, self.width, self.height, 0) + rgbx)
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()


@pytest.mark.asyncio
async def test_capture_vnc_png_with_vncauth_and_shared_mode():
    srv = _MockRfbServer(password="my-vnc-pw", width=640, height=480, send_noise_msgs=True, split_rects=True)
    await srv.start()
    try:
        conf = OneBotVncConfig(enabled=True, host="127.0.0.1", port=srv.port, password="my-vnc-pw", timeout_seconds=5.0)
        png_bytes = await capture_vnc_png(conf)

        assert srv.client_shared_flags == [1]
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        img = Image.open(io.BytesIO(png_bytes))
        # Safe uniform margin trim reduces outer solid desktop while staying >= 320px
        assert img.width < 640 and img.height < 480
        assert img.width >= 200 and img.height >= 200
        # Verify green marker pixel exists inside trimmed image (10, 180, 90)
        rgb_bytes = img.convert("RGB").tobytes()
        assert b"\x0a\xb4\x5a" in rgb_bytes
    finally:
        await srv.close()


@pytest.mark.asyncio
async def test_capture_vnc_png_no_auth_and_size_downscale():
    srv = _MockRfbServer(password=None, width=420, height=340, draw_complex_frame=True)
    await srv.start()
    try:
        conf = OneBotVncConfig(enabled=True, host="127.0.0.1", port=srv.port, password="", timeout_seconds=5.0)
        png_bytes = await capture_vnc_png(conf, max_bytes=40_000)
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(png_bytes) <= 40_000
    finally:
        await srv.close()


@pytest.mark.asyncio
async def test_capture_vnc_png_auth_failure_redacts_password():
    srv = _MockRfbServer(password="correct-pw")
    await srv.start()
    try:
        wrong_pw = "super-secret-wrong-pw"
        conf = OneBotVncConfig(enabled=True, host="127.0.0.1", port=srv.port, password=wrong_pw, timeout_seconds=5.0)
        with pytest.raises(OneBotVncError) as exc_info:
            await capture_vnc_png(conf)
        assert exc_info.value.error_code == "auth_failed"
        assert wrong_pw not in str(exc_info.value)

        empty_conf = OneBotVncConfig(enabled=True, host="127.0.0.1", port=srv.port, password="", timeout_seconds=5.0)
        with pytest.raises(OneBotVncError) as exc_empty:
            await capture_vnc_png(empty_conf)
        assert exc_empty.value.error_code == "auth_failed"
    finally:
        await srv.close()


@pytest.mark.asyncio
async def test_capture_vnc_png_timeout_and_disabled():
    with pytest.raises(OneBotVncError) as disabled_exc:
        await capture_vnc_png(OneBotVncConfig(enabled=False))
    assert disabled_exc.value.error_code == "disabled"

    srv = _MockRfbServer(password=None, hang_before_frame=True)
    await srv.start()
    try:
        conf = OneBotVncConfig(enabled=True, host="127.0.0.1", port=srv.port, password="", timeout_seconds=0.05)
        with pytest.raises(OneBotVncError) as exc_info:
            await capture_vnc_png(conf)
        assert exc_info.value.error_code == "timeout"
    finally:
        await srv.close()


def test_load_vnc_config_and_status_never_expose_password(monkeypatch):
    monkeypatch.setattr(
        cfg,
        "ONEBOT_VNC",
        {"enabled": False, "host": "snowluma-production", "port": 5900},
        raising=False,
    )
    monkeypatch.setenv("ONEBOT_VNC_ENABLED", "true")
    monkeypatch.setenv("ONEBOT_VNC_HOST", "127.0.0.1")
    monkeypatch.setenv("ONEBOT_VNC_PORT", "15900")
    monkeypatch.setenv("ONEBOT_VNC_PASSWORD", "top-secret-vnc-pw")

    conf = load_vnc_config()
    assert conf.enabled is True
    assert conf.host == "127.0.0.1"
    assert conf.port == 15900
    assert conf.password == "top-secret-vnc-pw"

    snap = vnc_status_snapshot()
    assert snap["password_set"] is True
    assert "password" not in snap
    assert "top-secret-vnc-pw" not in str(snap)


def test_validate_config_rejects_onebot_vnc_plaintext_password_and_bad_host():
    errs_pwd = config_service.validate_config({
        "accounts": {},
        "monitor": [],
        "onebot_vnc": {"enabled": True, "host": "snowluma-production", "port": 5900, "password": "leak"},
    })
    assert any("ONEBOT_VNC_PASSWORD" in e for e in errs_pwd)

    errs_host = config_service.validate_config({
        "accounts": {},
        "monitor": [],
        "onebot_vnc": {"enabled": True, "host": "http://snowluma-production", "port": 5900},
    })
    assert any("onebot_vnc.host" in e for e in errs_host)
