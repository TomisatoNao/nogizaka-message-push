"""Unit tests for pluggable OneBot login QR capture providers (vnc + http_image)."""

from __future__ import annotations

import asyncio
import http.server
import io
import struct
import threading

from PIL import Image
import pytest

import src.config.config as cfg
from src.platforms.onebot_qr import (
    OneBotQrConfig,
    OneBotQrError,
    _des_encrypt_block,
    capture_login_qr_png,
    click_and_capture_login_qr_png,
    load_qr_config,
    parse_vnc_click_point,
    qr_status_snapshot,
    vnc_auth_response,
)
from src.webui_modules import config_service


def test_des_nist_vector_and_vnc_auth_bit_reversal():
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
        self.pointer_events: list[tuple[int, int, int]] = []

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
                writer.write(b"\x01\x01")
                await writer.drain()
                chosen = (await reader.readexactly(1))[0]
                assert chosen == 1
                writer.write(struct.pack("!I", 0))
                await writer.drain()
            else:
                writer.write(b"\x01\x02")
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
            name = b"onebot-test"
            writer.write(struct.pack("!HH", self.width, self.height) + pf + struct.pack("!I", len(name)) + name)
            await writer.drain()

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
                elif msg_id == 5:
                    mask, px, py = struct.unpack("!BHH", await reader.readexactly(5))
                    self.pointer_events.append((mask, px, py))

            if self.hang_before_frame:
                await asyncio.sleep(0.2)
                return

            if self.send_noise_msgs:
                writer.write(b"\x02")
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
async def test_capture_login_qr_png_vnc_with_auth_and_shared_mode():
    srv = _MockRfbServer(password="my-vnc-pw", width=640, height=480, send_noise_msgs=True, split_rects=True)
    await srv.start()
    try:
        conf = OneBotQrConfig(
            enabled=True,
            provider="vnc",
            vnc_host="127.0.0.1",
            vnc_port=srv.port,
            vnc_password="my-vnc-pw",
            timeout_seconds=5.0,
        )
        png_bytes = await capture_login_qr_png(conf)

        assert srv.client_shared_flags == [1]
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        img = Image.open(io.BytesIO(png_bytes))
        assert img.width < 640 and img.height < 480
        assert img.width >= 200 and img.height >= 200
        assert b"\x0a\xb4\x5a" in img.convert("RGB").tobytes()
    finally:
        await srv.close()


@pytest.mark.asyncio
async def test_capture_login_qr_png_vnc_no_auth_and_downscale():
    srv = _MockRfbServer(password=None, width=420, height=340, draw_complex_frame=True)
    await srv.start()
    try:
        conf = OneBotQrConfig(
            enabled=True,
            provider="vnc",
            vnc_host="127.0.0.1",
            vnc_port=srv.port,
            vnc_password="",
            timeout_seconds=5.0,
        )
        png_bytes = await capture_login_qr_png(conf, max_bytes=40_000)
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(png_bytes) <= 40_000
    finally:
        await srv.close()


@pytest.mark.asyncio
async def test_capture_login_qr_png_vnc_auth_failure_redacts_password():
    srv = _MockRfbServer(password="correct-pw")
    await srv.start()
    try:
        wrong_pw = "super-secret-wrong-pw"
        conf = OneBotQrConfig(
            enabled=True,
            provider="vnc",
            vnc_host="127.0.0.1",
            vnc_port=srv.port,
            vnc_password=wrong_pw,
            timeout_seconds=5.0,
        )
        with pytest.raises(OneBotQrError) as exc_info:
            await capture_login_qr_png(conf)
        assert exc_info.value.error_code == "auth_failed"
        assert wrong_pw not in str(exc_info.value)

        empty_conf = OneBotQrConfig(
            enabled=True,
            provider="vnc",
            vnc_host="127.0.0.1",
            vnc_port=srv.port,
            vnc_password="",
            timeout_seconds=5.0,
        )
        with pytest.raises(OneBotQrError) as exc_empty:
            await capture_login_qr_png(empty_conf)
        assert exc_empty.value.error_code == "auth_failed"
    finally:
        await srv.close()


@pytest.mark.asyncio
async def test_capture_login_qr_png_timeout_disabled_and_unsupported_provider():
    with pytest.raises(OneBotQrError) as disabled_exc:
        await capture_login_qr_png(OneBotQrConfig(enabled=False))
    assert disabled_exc.value.error_code == "disabled"

    with pytest.raises(OneBotQrError) as unsup_exc:
        await capture_login_qr_png(OneBotQrConfig(enabled=True, provider="unknown_provider"))
    assert unsup_exc.value.error_code == "unsupported_provider"

    srv = _MockRfbServer(password=None, hang_before_frame=True)
    await srv.start()
    try:
        conf = OneBotQrConfig(
            enabled=True,
            provider="vnc",
            vnc_host="127.0.0.1",
            vnc_port=srv.port,
            timeout_seconds=0.05,
        )
        with pytest.raises(OneBotQrError) as exc_info:
            await capture_login_qr_png(conf)
        assert exc_info.value.error_code == "timeout"
    finally:
        await srv.close()


@pytest.mark.asyncio
async def test_capture_login_qr_png_http_image_provider():
    img = Image.new("RGB", (240, 240), (255, 255, 255))
    img.putpixel((10, 10), (20, 140, 220))
    jpeg_buf = io.BytesIO()
    img.save(jpeg_buf, format="JPEG")
    jpeg_bytes = jpeg_buf.getvalue()

    class _Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            if self.path == "/bad_image":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"not an image")
                return
            if self.headers.get("Authorization") != "Bearer http-secret":
                self.send_response(401)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.end_headers()
            self.wfile.write(jpeg_bytes)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        # 1. Valid Bearer token normalizes JPEG to PNG
        ok_conf = OneBotQrConfig(
            enabled=True,
            provider="http_image",
            http_url=f"http://127.0.0.1:{port}/qr",
            http_token="http-secret",
            timeout_seconds=5.0,
        )
        png_bytes = await capture_login_qr_png(ok_conf)
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"

        # 2. Wrong token raises auth_failed
        bad_auth = OneBotQrConfig(
            enabled=True,
            provider="http_image",
            http_url=f"http://127.0.0.1:{port}/qr",
            http_token="wrong",
            timeout_seconds=5.0,
        )
        with pytest.raises(OneBotQrError) as auth_exc:
            await capture_login_qr_png(bad_auth)
        assert auth_exc.value.error_code == "auth_failed"

        # 3. Non-image response raises invalid_image
        bad_img = OneBotQrConfig(
            enabled=True,
            provider="http_image",
            http_url=f"http://127.0.0.1:{port}/bad_image",
            timeout_seconds=5.0,
        )
        with pytest.raises(OneBotQrError) as img_exc:
            await capture_login_qr_png(bad_img)
        assert img_exc.value.error_code == "invalid_image"

        # 4. Embedded credentials rejected
        cred_url = OneBotQrConfig(
            enabled=True,
            provider="http_image",
            http_url=f"http://user:pass@127.0.0.1:{port}/qr",
            timeout_seconds=5.0,
        )
        with pytest.raises(OneBotQrError) as cred_exc:
            await capture_login_qr_png(cred_url)
        assert cred_exc.value.error_code == "invalid_config"
    finally:
        srv.shutdown()
        srv.server_close()


def test_load_qr_config_and_status_never_expose_secrets(monkeypatch):
    monkeypatch.setattr(
        cfg,
        "ONEBOT_QR",
        {"enabled": False, "provider": "vnc", "vnc_host": "", "vnc_port": 5900},
        raising=False,
    )
    monkeypatch.setenv("ONEBOT_QR_ENABLED", "true")
    monkeypatch.setenv("ONEBOT_QR_PROVIDER", "vnc")
    monkeypatch.setenv("ONEBOT_QR_VNC_HOST", "127.0.0.1")
    monkeypatch.setenv("ONEBOT_QR_VNC_PORT", "15900")
    monkeypatch.setenv("ONEBOT_QR_VNC_PASSWORD", "top-secret-vnc-pw")

    conf = load_qr_config()
    assert conf.enabled is True
    assert conf.provider == "vnc"
    assert conf.vnc_host == "127.0.0.1"
    assert conf.vnc_port == 15900
    assert conf.vnc_password == "top-secret-vnc-pw"

    snap = qr_status_snapshot()
    assert snap["secret_set"] is True
    assert snap["configured"] is True
    assert "vnc_password" not in snap
    assert "http_token" not in snap
    assert "top-secret-vnc-pw" not in str(snap)


def test_validate_config_rejects_onebot_qr_plaintext_secrets_and_bad_targets():
    errs_pwd = config_service.validate_config({
        "accounts": {},
        "monitor": [],
        "onebot_qr": {"enabled": True, "provider": "vnc", "vnc_host": "127.0.0.1", "vnc_password": "leak"},
    })
    assert any("ONEBOT_QR_VNC_PASSWORD" in e for e in errs_pwd)

    errs_host = config_service.validate_config({
        "accounts": {},
        "monitor": [],
        "onebot_qr": {"enabled": True, "provider": "vnc", "vnc_host": "http://bad-host", "vnc_port": 5900},
    })
    assert any("onebot_qr.vnc_host" in e for e in errs_host)

    errs_url = config_service.validate_config({
        "accounts": {},
        "monitor": [],
        "onebot_qr": {"enabled": True, "provider": "http_image", "http_url": "http://u:p@127.0.0.1:8080/qr"},
    })
    assert any("onebot_qr.http_url" in e for e in errs_url)

    errs_click = config_service.validate_config({
        "accounts": {},
        "monitor": [],
        "onebot_qr": {"enabled": True, "provider": "vnc", "vnc_host": "127.0.0.1", "vnc_refresh_click": "bad"},
    })
    assert any("onebot_qr.vnc_refresh_click" in e for e in errs_click)


def test_parse_vnc_click_point_variants():
    assert parse_vnc_click_point("") is None
    assert parse_vnc_click_point("1159, 503") == (1159.0, 503.0, False)
    assert parse_vnc_click_point("0.604,0.466") == (0.604, 0.466, True)

    for bad in ("100", "1,2,3", "a,b", "-1,10", "99999,10"):
        with pytest.raises(OneBotQrError) as exc_info:
            parse_vnc_click_point(bad)
        assert exc_info.value.error_code == "invalid_config"


@pytest.mark.asyncio
async def test_click_and_capture_login_qr_png_guards_and_rfb_pointer():
    with pytest.raises(OneBotQrError) as dis_exc:
        await click_and_capture_login_qr_png(OneBotQrConfig(enabled=True, provider="vnc", allow_vnc_click=False))
    assert dis_exc.value.error_code == "click_disabled"

    with pytest.raises(OneBotQrError) as http_exc:
        await click_and_capture_login_qr_png(OneBotQrConfig(enabled=True, provider="http_image", allow_vnc_click=True))
    assert http_exc.value.error_code == "unsupported_provider"

    with pytest.raises(OneBotQrError) as unset_exc:
        await click_and_capture_login_qr_png(
            OneBotQrConfig(enabled=True, provider="vnc", vnc_host="127.0.0.1", allow_vnc_click=True, vnc_refresh_click=""),
            use_refresh_point=True,
        )
    assert unset_exc.value.error_code == "refresh_point_unset"

    srv = _MockRfbServer(password="click-pw", width=640, height=480)
    await srv.start()
    try:
        conf = OneBotQrConfig(
            enabled=True,
            provider="vnc",
            vnc_host="127.0.0.1",
            vnc_port=srv.port,
            vnc_password="click-pw",
            allow_vnc_click=True,
            vnc_refresh_click="320,240",
            click_wait_seconds=0.05,
            timeout_seconds=5.0,
        )
        # 1. Fixed refresh point click
        png_bytes = await click_and_capture_login_qr_png(conf, use_refresh_point=True)
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        assert srv.pointer_events == [(0, 320, 240), (1, 320, 240), (0, 320, 240)]

        # 2. Ratio click mapped through last captured frame crop metadata
        srv.pointer_events.clear()
        png_ratio = await click_and_capture_login_qr_png(conf, x_ratio=0.5, y_ratio=0.5)
        assert png_ratio[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(srv.pointer_events) == 3
        assert srv.pointer_events[0][0] == 0
        assert srv.pointer_events[1][0] == 1
        assert srv.pointer_events[2][0] == 0
        cx, cy = srv.pointer_events[0][1], srv.pointer_events[0][2]
        assert 200 <= cx <= 440 and 140 <= cy <= 340
    finally:
        await srv.close()
