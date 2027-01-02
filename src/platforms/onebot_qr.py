"""Pluggable OneBot login screen / QR code capture providers.

Supports generic OneBot deployments without coupling the main codebase to any
specific OneBot implementation:
- ``vnc``: reads a single frame over RFB 3.8 / VNCAuth (for GUI/Xvfb containers),
  with optional opt-in left-click refresh (``allow_vnc_click``) that sends a
  single ``PointerEvent`` and recaptures a frame.
- ``http_image``: fetches a PNG/JPEG login image from a configured HTTP endpoint
  (with optional Bearer token from ``ONEBOT_QR_HTTP_TOKEN``).

Never modifies OneBot state unless ``allow_vnc_click`` is explicitly enabled,
and never stores or logs secrets.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
import io
import math
import os
import struct
import threading
import time
from urllib.parse import urlsplit, urlunsplit
import weakref

import httpx
from PIL import Image, ImageChops

from src.config.store import get_config

SUPPORTED_PROVIDERS = frozenset({"vnc", "http_image"})


class OneBotQrError(RuntimeError):
    """Safe login-screen capture failure carrying a stable ``error_code``."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = str(error_code or "qr_capture_error")


@dataclass(frozen=True)
class OneBotQrConfig:
    """Runtime configuration for read-only OneBot login QR/screen capture."""

    enabled: bool = False
    provider: str = "vnc"
    vnc_host: str = ""
    vnc_port: int = 5900
    vnc_password: str = ""
    http_url: str = ""
    http_token: str = ""
    timeout_seconds: float = 10.0
    alert_send_snapshot: bool = True
    command_cooldown_seconds: float = 10.0
    unreachable_alert_threshold: int = 3
    allow_vnc_click: bool = False
    vnc_refresh_click: str = ""
    click_wait_seconds: float = 1.5


_DEFAULT_QR_CONFIG = OneBotQrConfig()
_MAX_DIMENSIONS = 8192
_MAX_CUT_TEXT_BYTES = 16 * 1024 * 1024
_MAX_HTTP_RESPONSE_BYTES = 10 * 1024 * 1024
_DEFAULT_MAX_PNG_BYTES = 1_500_000

_state_lock = threading.Lock()
_last_captured_at: float | None = None
_last_error: str | None = None
_last_frame_meta: dict[str, int] | None = None
_loop_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)


def _get_capture_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    with _state_lock:
        lock = _loop_locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            _loop_locks[loop] = lock
        return lock


def _record_capture_result(*, ok: bool, error: str | None = None) -> None:
    global _last_captured_at, _last_error
    with _state_lock:
        if ok:
            _last_captured_at = time.time()
            _last_error = None
        else:
            _last_error = str(error or "capture_failed")[:200]


def _parse_bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on"}:
        return True
    if text in {"0", "false", "no", "n", "off", ""}:
        return False
    return default


def _parse_int(value: object, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _parse_float(value: object, default: float, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _record_frame_meta(meta: dict[str, int] | None) -> None:
    global _last_frame_meta
    with _state_lock:
        _last_frame_meta = dict(meta) if meta is not None else None


def _get_last_frame_meta() -> dict[str, int] | None:
    with _state_lock:
        return dict(_last_frame_meta) if _last_frame_meta is not None else None


def parse_vnc_click_point(raw: object) -> tuple[float, float, bool] | None:
    """Parse ``"x,y"`` pixel coords or ``"0.60,0.47"`` ratios.

    Returns ``(x, y, is_ratio)`` or ``None`` when blank. Raises ``OneBotQrError``
    on malformed values.
    """
    text = str(raw or "").strip()
    if not text:
        return None
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise OneBotQrError("invalid_config", "刷新按钮坐标格式无效，应为 \"x,y\" 或 \"0.60,0.47\"")
    try:
        vx = float(parts[0])
        vy = float(parts[1])
    except ValueError as exc:
        raise OneBotQrError("invalid_config", "刷新按钮坐标必须是数字") from exc
    if not (math.isfinite(vx) and math.isfinite(vy)) or vx < 0 or vy < 0:
        raise OneBotQrError("invalid_config", "刷新按钮坐标不能为负数或非有限数字")
    is_ratio = ("." in parts[0] or "." in parts[1]) and vx <= 1.0 and vy <= 1.0
    if is_ratio:
        return (vx, vy, True)
    if vx > _MAX_DIMENSIONS or vy > _MAX_DIMENSIONS:
        raise OneBotQrError("invalid_config", f"刷新按钮坐标超出允许范围 (0..{_MAX_DIMENSIONS})")
    return (float(round(vx)), float(round(vy)), False)


def validate_vnc_host(host: object) -> str:
    """Validate and normalize a VNC hostname or IP without scheme/whitespace."""
    text = str(host or "").strip()
    if not text:
        raise OneBotQrError("invalid_config", "VNC 主机名不能为空")
    if "://" in text or any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in text):
        raise OneBotQrError("invalid_config", "VNC 主机名格式无效")
    return text


def validate_http_url(url: object) -> str:
    """Validate an ``http(s)`` URL for the ``http_image`` provider."""
    text = str(url or "").strip()
    if not text:
        raise OneBotQrError("invalid_config", "HTTP 取码接口 URL 不能为空")
    if any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in text):
        raise OneBotQrError("invalid_config", "HTTP 取码接口 URL 不能包含空白或控制字符")
    try:
        parsed = urlsplit(text)
    except ValueError as exc:
        raise OneBotQrError("invalid_config", "HTTP 取码接口 URL 格式无效") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise OneBotQrError("invalid_config", "HTTP 取码接口 URL 必须是有效的 http(s) 地址")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise OneBotQrError("invalid_config", "HTTP 取码接口 URL 不能内嵌账号密码凭据")
    return text


def _safe_http_url_display(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
        if not parsed.scheme or not parsed.netloc:
            return ""
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
    except ValueError:
        return ""


def load_qr_config() -> OneBotQrConfig:
    """Load effective OneBot login QR config from ``ConfigStore`` and env vars."""
    raw = get_config().delivery.onebot_qr
    data = raw if isinstance(raw, Mapping) else {}

    enabled = _parse_bool(data.get("enabled"), _DEFAULT_QR_CONFIG.enabled)
    env_enabled = os.getenv("ONEBOT_QR_ENABLED")
    if env_enabled is not None and env_enabled.strip() != "":
        enabled = _parse_bool(env_enabled, enabled)

    provider = str(
        os.getenv("ONEBOT_QR_PROVIDER") or data.get("provider") or _DEFAULT_QR_CONFIG.provider
    ).strip().lower()

    vnc_host = str(
        os.getenv("ONEBOT_QR_VNC_HOST") or data.get("vnc_host") or _DEFAULT_QR_CONFIG.vnc_host
    ).strip()

    raw_port = os.getenv("ONEBOT_QR_VNC_PORT")
    if raw_port is not None and raw_port.strip() != "":
        vnc_port = _parse_int(raw_port, _DEFAULT_QR_CONFIG.vnc_port, 1, 65535)
    else:
        vnc_port = _parse_int(data.get("vnc_port"), _DEFAULT_QR_CONFIG.vnc_port, 1, 65535)

    http_url = str(
        os.getenv("ONEBOT_QR_HTTP_URL") or data.get("http_url") or _DEFAULT_QR_CONFIG.http_url
    ).strip()

    timeout_seconds = _parse_float(
        data.get("timeout_seconds"), _DEFAULT_QR_CONFIG.timeout_seconds, 2.0, 30.0
    )
    alert_send_snapshot = _parse_bool(
        data.get("alert_send_snapshot"), _DEFAULT_QR_CONFIG.alert_send_snapshot
    )
    command_cooldown_seconds = _parse_float(
        data.get("command_cooldown_seconds"),
        _DEFAULT_QR_CONFIG.command_cooldown_seconds,
        0.0,
        300.0,
    )
    unreachable_alert_threshold = _parse_int(
        data.get("unreachable_alert_threshold"),
        _DEFAULT_QR_CONFIG.unreachable_alert_threshold,
        1,
        20,
    )

    allow_vnc_click = _parse_bool(data.get("allow_vnc_click"), _DEFAULT_QR_CONFIG.allow_vnc_click)
    env_allow_click = os.getenv("ONEBOT_QR_ALLOW_VNC_CLICK")
    if env_allow_click is not None and env_allow_click.strip() != "":
        allow_vnc_click = _parse_bool(env_allow_click, allow_vnc_click)

    env_refresh_click = os.getenv("ONEBOT_QR_VNC_REFRESH_CLICK")
    if env_refresh_click is not None and env_refresh_click.strip() != "":
        vnc_refresh_click = env_refresh_click.strip()
    else:
        vnc_refresh_click = str(data.get("vnc_refresh_click") or _DEFAULT_QR_CONFIG.vnc_refresh_click).strip()

    click_wait_seconds = _parse_float(
        data.get("click_wait_seconds"),
        _DEFAULT_QR_CONFIG.click_wait_seconds,
        0.2,
        5.0,
    )

    vnc_password = os.getenv("ONEBOT_QR_VNC_PASSWORD", "")
    http_token = os.getenv("ONEBOT_QR_HTTP_TOKEN", "")

    return OneBotQrConfig(
        enabled=enabled,
        provider=provider,
        vnc_host=vnc_host,
        vnc_port=vnc_port,
        vnc_password=vnc_password,
        http_url=http_url,
        http_token=http_token,
        timeout_seconds=timeout_seconds,
        alert_send_snapshot=alert_send_snapshot,
        command_cooldown_seconds=command_cooldown_seconds,
        unreachable_alert_threshold=unreachable_alert_threshold,
        allow_vnc_click=allow_vnc_click,
        vnc_refresh_click=vnc_refresh_click,
        click_wait_seconds=click_wait_seconds,
    )


def qr_status_snapshot() -> dict[str, object]:
    """Return non-sensitive OneBot QR capture status for admin diagnostics."""
    conf = load_qr_config()
    configured = False
    secret_set = False
    if conf.provider == "vnc":
        try:
            validate_vnc_host(conf.vnc_host)
            configured = 1 <= int(conf.vnc_port) <= 65535
        except OneBotQrError:
            configured = False
        secret_set = bool(conf.vnc_password)
    elif conf.provider == "http_image":
        try:
            validate_http_url(conf.http_url)
            configured = True
        except OneBotQrError:
            configured = False
        secret_set = bool(conf.http_token)

    with _state_lock:
        captured_at = _last_captured_at
        last_err = _last_error

    return {
        "enabled": conf.enabled,
        "provider": conf.provider,
        "configured": configured,
        "secret_set": secret_set,
        "vnc_host": conf.vnc_host,
        "vnc_port": conf.vnc_port,
        "http_url": _safe_http_url_display(conf.http_url),
        "timeout_seconds": conf.timeout_seconds,
        "alert_send_snapshot": conf.alert_send_snapshot,
        "command_cooldown_seconds": conf.command_cooldown_seconds,
        "unreachable_alert_threshold": conf.unreachable_alert_threshold,
        "allow_vnc_click": conf.allow_vnc_click,
        "vnc_refresh_click": conf.vnc_refresh_click,
        "click_wait_seconds": conf.click_wait_seconds,
        "last_captured_at": captured_at,
        "last_error": last_err,
    }


# ---------------------------------------------------------------------------
# Pure-Python FIPS 46-3 DES-ECB (for RFC 6143 VNCAuth only; zero extra deps)
# ---------------------------------------------------------------------------

_DES_IP = (
    58, 50, 42, 34, 26, 18, 10, 2,
    60, 52, 44, 36, 28, 20, 12, 4,
    62, 54, 46, 38, 30, 22, 14, 6,
    64, 56, 48, 40, 32, 24, 16, 8,
    57, 49, 41, 33, 25, 17, 9, 1,
    59, 51, 43, 35, 27, 19, 11, 3,
    61, 53, 45, 37, 29, 21, 13, 5,
    63, 55, 47, 39, 31, 23, 15, 7,
)

_DES_FP = (
    40, 8, 48, 16, 56, 24, 64, 32,
    39, 7, 47, 15, 55, 23, 63, 31,
    38, 6, 46, 14, 54, 22, 62, 30,
    37, 5, 45, 13, 53, 21, 61, 29,
    36, 4, 44, 12, 52, 20, 60, 28,
    35, 3, 43, 11, 51, 19, 59, 27,
    34, 2, 42, 10, 50, 18, 58, 26,
    33, 1, 41, 9, 49, 17, 57, 25,
)

_DES_E = (
    32, 1, 2, 3, 4, 5,
    4, 5, 6, 7, 8, 9,
    8, 9, 10, 11, 12, 13,
    12, 13, 14, 15, 16, 17,
    16, 17, 18, 19, 20, 21,
    20, 21, 22, 23, 24, 25,
    24, 25, 26, 27, 28, 29,
    28, 29, 30, 31, 32, 1,
)

_DES_P = (
    16, 7, 20, 21,
    29, 12, 28, 17,
    1, 15, 23, 26,
    5, 18, 31, 10,
    2, 8, 24, 14,
    32, 27, 3, 9,
    19, 13, 30, 6,
    22, 11, 4, 25,
)

_DES_PC1 = (
    57, 49, 41, 33, 25, 17, 9,
    1, 58, 50, 42, 34, 26, 18,
    10, 2, 59, 51, 43, 35, 27,
    19, 11, 3, 60, 52, 44, 36,
    63, 55, 47, 39, 31, 23, 15,
    7, 62, 54, 46, 38, 30, 22,
    14, 6, 61, 53, 45, 37, 29,
    21, 13, 5, 28, 20, 12, 4,
)

_DES_PC2 = (
    14, 17, 11, 24, 1, 5,
    3, 28, 15, 6, 21, 10,
    23, 19, 12, 4, 26, 8,
    16, 7, 27, 20, 13, 2,
    41, 52, 31, 37, 47, 55,
    30, 40, 51, 45, 33, 48,
    44, 49, 39, 56, 34, 53,
    46, 42, 50, 36, 29, 32,
)

_DES_SHIFTS = (1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1)

_DES_SBOXES = (
    (
        14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7,
        0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8,
        4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0,
        15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13,
    ),
    (
        15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10,
        3, 13, 4, 7, 15, 2, 8, 14, 12, 0, 1, 10, 6, 9, 11, 5,
        0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15,
        13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9,
    ),
    (
        10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8,
        13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1,
        13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7,
        1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12,
    ),
    (
        7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15,
        13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9,
        10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4,
        3, 15, 0, 6, 10, 1, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14,
    ),
    (
        2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9,
        14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6,
        4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14,
        11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3,
    ),
    (
        12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11,
        10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8,
        9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6,
        4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13,
    ),
    (
        4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1,
        13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6,
        1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2,
        6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12,
    ),
    (
        13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7,
        1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2,
        7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8,
        2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11,
    ),
)


def _permute(val: int, table: tuple[int, ...], width: int) -> int:
    out = 0
    for bit_pos in table:
        out = (out << 1) | ((val >> (width - bit_pos)) & 1)
    return out


def _des_subkeys(key8: bytes) -> list[int]:
    key_int = int.from_bytes(key8, "big")
    perm = _permute(key_int, _DES_PC1, 64)
    c = (perm >> 28) & 0x0FFFFFFF
    d = perm & 0x0FFFFFFF
    subkeys: list[int] = []
    for shift in _DES_SHIFTS:
        c = ((c << shift) | (c >> (28 - shift))) & 0x0FFFFFFF
        d = ((d << shift) | (d >> (28 - shift))) & 0x0FFFFFFF
        subkeys.append(_permute((c << 28) | d, _DES_PC2, 56))
    return subkeys


def _des_feistel(r: int, subkey: int) -> int:
    expanded = _permute(r, _DES_E, 32) ^ subkey
    s_out = 0
    for idx in range(8):
        chunk = (expanded >> (42 - idx * 6)) & 0x3F
        row = ((chunk >> 4) & 0x2) | (chunk & 0x1)
        col = (chunk >> 1) & 0xF
        s_out = (s_out << 4) | _DES_SBOXES[idx][(row << 4) | col]
    return _permute(s_out, _DES_P, 32)


def _des_encrypt_block(block8: bytes, key8: bytes) -> bytes:
    if len(block8) != 8 or len(key8) != 8:
        raise ValueError("DES block and key must be 8 bytes")
    data = _permute(int.from_bytes(block8, "big"), _DES_IP, 64)
    left = (data >> 32) & 0xFFFFFFFF
    right = data & 0xFFFFFFFF
    for subkey in _des_subkeys(key8):
        left, right = right, left ^ _des_feistel(right, subkey)
    combined = (right << 32) | left
    return _permute(combined, _DES_FP, 64).to_bytes(8, "big")


def _reverse_byte_bits(byte: int) -> int:
    out = 0
    for idx in range(8):
        if byte & (1 << idx):
            out |= 1 << (7 - idx)
    return out


def vnc_auth_response(challenge: bytes, password: str) -> bytes:
    """Compute RFC 6143 VNCAuth response (bit-reversed 8-byte DES key)."""
    if len(challenge) != 16:
        raise ValueError("VNCAuth challenge must be 16 bytes")
    raw_pwd = password.encode("utf-8")[:8].ljust(8, b"\x00")
    key = bytes(_reverse_byte_bits(b) for b in raw_pwd)
    return _des_encrypt_block(challenge[:8], key) + _des_encrypt_block(challenge[8:], key)


# ---------------------------------------------------------------------------
# Image Encoding & Provider Implementations
# ---------------------------------------------------------------------------

def _safe_rfb_text(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace").replace("\r", " ").replace("\n", " ").strip()
    return text[:120]


async def _read_exact(reader: asyncio.StreamReader, n: int, deadline: float) -> bytes:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise asyncio.TimeoutError()
    return await asyncio.wait_for(reader.readexactly(n), timeout=remaining)


def _downscale_and_encode_png(canvas: Image.Image, max_bytes: int) -> bytes:
    rgb = canvas.convert("RGB") if canvas.mode != "RGB" else canvas

    def _dump(img: Image.Image) -> bytes:
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    png_bytes = _dump(rgb)
    current = rgb
    while len(png_bytes) > max_bytes and min(current.size) > 240:
        nw = max(240, int(current.width * 0.85))
        nh = max(240, int(current.height * 0.85))
        if (nw, nh) == current.size:
            break
        current = current.resize((nw, nh), Image.Resampling.LANCZOS)
        png_bytes = _dump(current)
    return png_bytes


def _encode_frame_png_with_meta(
    width: int,
    height: int,
    rects: list[tuple[int, int, int, int, bytes]],
    max_bytes: int,
) -> tuple[bytes, dict[str, int]]:
    canvas = Image.new("RGB", (width, height), (0, 0, 0))
    for x, y, rw, rh, raw in rects:
        if rw <= 0 or rh <= 0:
            continue
        tile = Image.frombytes("RGBX", (rw, rh), raw).convert("RGB")
        canvas.paste(tile, (x, y))

    crop_x, crop_y, crop_w, crop_h = 0, 0, width, height
    # Safely trim uniform solid desktop margin when all 4 corners match.
    corners = (
        canvas.getpixel((0, 0)),
        canvas.getpixel((width - 1, 0)),
        canvas.getpixel((0, height - 1)),
        canvas.getpixel((width - 1, height - 1)),
    )
    bg = corners[0]
    if (
        isinstance(bg, tuple)
        and len(bg) >= 3
        and all(
            isinstance(c, tuple)
            and len(c) >= 3
            and max(abs(c[0] - bg[0]), abs(c[1] - bg[1]), abs(c[2] - bg[2])) <= 6
            for c in corners[1:]
        )
    ):
        diff = ImageChops.difference(canvas, Image.new("RGB", (width, height), bg[:3]))
        mask = diff.convert("L").point(lambda p: 255 if p > 8 else 0)
        bbox = mask.getbbox()
        if bbox is not None:
            left, top, right, bottom = bbox
            pad = 24
            crop_box = (
                max(0, left - pad),
                max(0, top - pad),
                min(width, right + pad),
                min(height, bottom + pad),
            )
            cw = crop_box[2] - crop_box[0]
            ch = crop_box[3] - crop_box[1]
            if cw >= 320 and ch >= 320 and (cw < width or ch < height):
                canvas = canvas.crop(crop_box)
                crop_x, crop_y, crop_w, crop_h = crop_box[0], crop_box[1], cw, ch

    meta = {
        "fb_width": width,
        "fb_height": height,
        "crop_x": crop_x,
        "crop_y": crop_y,
        "crop_w": crop_w,
        "crop_h": crop_h,
    }
    return _downscale_and_encode_png(canvas, max_bytes), meta


def _encode_frame_png(
    width: int,
    height: int,
    rects: list[tuple[int, int, int, int, bytes]],
    max_bytes: int,
) -> bytes:
    png_bytes, _ = _encode_frame_png_with_meta(width, height, rects, max_bytes)
    return png_bytes


def _normalize_http_image_png(raw_bytes: bytes, max_bytes: int) -> bytes:
    if not raw_bytes:
        raise OneBotQrError("empty_frame", "HTTP 接口返回了空响应")
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            if img.width <= 0 or img.height <= 0 or img.width > _MAX_DIMENSIONS or img.height > _MAX_DIMENSIONS:
                raise OneBotQrError("invalid_image", "HTTP 返回的图片尺寸异常")
            return _downscale_and_encode_png(img, max_bytes)
    except OneBotQrError:
        raise
    except Exception as exc:
        raise OneBotQrError("invalid_image", "HTTP 接口返回的不是有效图片数据") from exc


async def _vnc_connect_and_init(
    conf: OneBotQrConfig,
    deadline: float,
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter, int, int]:
    host = validate_vnc_host(conf.vnc_host)
    port = int(conf.vnc_port)
    if not (1 <= port <= 65535):
        raise OneBotQrError("invalid_config", "VNC 端口无效")

    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(host, port),
        timeout=max(0.01, deadline - time.monotonic()),
    )
    try:
        # 1. ProtocolVersion handshake
        server_ver = await _read_exact(reader, 12, deadline)
        if not server_ver.startswith(b"RFB ") or not server_ver.endswith(b"\n"):
            raise OneBotQrError("protocol_error", "VNC 服务端握手响应无效")
        try:
            major = int(server_ver[4:7])
            minor = int(server_ver[8:11])
        except ValueError as exc:
            raise OneBotQrError("protocol_error", "VNC 协议版本号无效") from exc
        if major != 3 or minor < 3:
            raise OneBotQrError("protocol_error", f"不支持的 VNC 协议版本: {major}.{minor}")

        if minor >= 8:
            writer.write(b"RFB 003.008\n")
            proto_minor = 8
        elif minor >= 7:
            writer.write(b"RFB 003.007\n")
            proto_minor = 7
        else:
            writer.write(b"RFB 003.003\n")
            proto_minor = 3
        await writer.drain()

        # 2. Security handshake
        if proto_minor >= 7:
            num_sec = (await _read_exact(reader, 1, deadline))[0]
            if num_sec == 0:
                rlen = struct.unpack("!I", await _read_exact(reader, 4, deadline))[0]
                reason = _safe_rfb_text(await _read_exact(reader, min(rlen, 1024), deadline))
                raise OneBotQrError("handshake_failed", f"VNC 握手被拒绝: {reason or 'unknown'}")
            sec_types = list(await _read_exact(reader, num_sec, deadline))
            if 2 in sec_types and (conf.vnc_password or 1 not in sec_types):
                chosen = 2
            elif 1 in sec_types:
                chosen = 1
            else:
                raise OneBotQrError("unsupported_auth", "VNC 服务端不支持无密码或 VNCAuth")
            writer.write(bytes([chosen]))
            await asyncio.wait_for(writer.drain(), timeout=max(0.1, deadline - time.monotonic()))

            if chosen == 2:
                if not conf.vnc_password:
                    raise OneBotQrError(
                        "auth_failed",
                        "VNC 需要密码认证，请在 .env 中配置 ONEBOT_QR_VNC_PASSWORD",
                    )
                challenge = await _read_exact(reader, 16, deadline)
                writer.write(vnc_auth_response(challenge, conf.vnc_password))
                await asyncio.wait_for(writer.drain(), timeout=max(0.1, deadline - time.monotonic()))
                sec_result = struct.unpack("!I", await _read_exact(reader, 4, deadline))[0]
                if sec_result != 0:
                    reason = ""
                    if proto_minor >= 8:
                        try:
                            rlen = struct.unpack("!I", await _read_exact(reader, 4, deadline))[0]
                            if 0 < rlen <= 1024:
                                reason = _safe_rfb_text(await _read_exact(reader, rlen, deadline))
                        except (asyncio.IncompleteReadError, asyncio.TimeoutError):
                            reason = ""
                    raise OneBotQrError(
                        "auth_failed",
                        f"VNC 密码认证失败{f': {reason}' if reason else ''}",
                    )
            elif proto_minor >= 8:
                sec_result = struct.unpack("!I", await _read_exact(reader, 4, deadline))[0]
                if sec_result != 0:
                    raise OneBotQrError("auth_failed", "VNC 安全握手失败")
        else:
            sec_type = struct.unpack("!I", await _read_exact(reader, 4, deadline))[0]
            if sec_type == 0:
                rlen = struct.unpack("!I", await _read_exact(reader, 4, deadline))[0]
                reason = _safe_rfb_text(await _read_exact(reader, min(rlen, 1024), deadline))
                raise OneBotQrError("handshake_failed", f"VNC 握手被拒绝: {reason or 'unknown'}")
            if sec_type == 2:
                if not conf.vnc_password:
                    raise OneBotQrError(
                        "auth_failed",
                        "VNC 需要密码认证，请在 .env 中配置 ONEBOT_QR_VNC_PASSWORD",
                    )
                challenge = await _read_exact(reader, 16, deadline)
                writer.write(vnc_auth_response(challenge, conf.vnc_password))
                await asyncio.wait_for(writer.drain(), timeout=max(0.1, deadline - time.monotonic()))
                sec_result = struct.unpack("!I", await _read_exact(reader, 4, deadline))[0]
                if sec_result != 0:
                    raise OneBotQrError("auth_failed", "VNC 密码认证失败")
            elif sec_type != 1:
                raise OneBotQrError("unsupported_auth", "VNC 服务端不支持当前认证方式")

        # 3. ClientInit (shared=1, never kick existing viewers)
        writer.write(b"\x01")
        await asyncio.wait_for(writer.drain(), timeout=max(0.1, deadline - time.monotonic()))

        # 4. ServerInit
        width, height = struct.unpack("!HH", await _read_exact(reader, 4, deadline))
        if not (1 <= width <= _MAX_DIMENSIONS and 1 <= height <= _MAX_DIMENSIONS):
            raise OneBotQrError("protocol_error", f"VNC 分辨率异常: {width}x{height}")
        await _read_exact(reader, 16, deadline)
        name_len = struct.unpack("!I", await _read_exact(reader, 4, deadline))[0]
        if name_len > 65536:
            raise OneBotQrError("protocol_error", "VNC 桌面名称过长")
        if name_len > 0:
            await _read_exact(reader, name_len, deadline)
        return reader, writer, width, height
    except Exception:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:  # nosec B110
            pass
        raise


async def _vnc_read_frame(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    width: int,
    height: int,
    deadline: float,
    max_bytes: int,
) -> tuple[bytes, dict[str, int]]:
    # SetPixelFormat (32bpp RGBX matching PIL RGBX) + SetEncodings (Raw=0)
    set_pf = struct.pack(
        "!B3xBBBBHHHBBB3x",
        0,
        32,
        24,
        0,
        1,
        255, 255, 255,
        0, 8, 16,
    )
    set_enc = struct.pack("!BBHi", 2, 0, 1, 0)
    fb_req = struct.pack("!BBHHHH", 3, 0, 0, 0, width, height)
    writer.write(set_pf + set_enc + fb_req)
    await writer.drain()

    rects: list[tuple[int, int, int, int, bytes]] = []
    covered_pixels = 0
    total_pixels = width * height
    while covered_pixels < total_pixels:
        msg_type = (await _read_exact(reader, 1, deadline))[0]
        if msg_type == 0:
            _, num_rects = struct.unpack("!BH", await _read_exact(reader, 3, deadline))
            for _ in range(num_rects):
                rx, ry, rw, rh, enc = struct.unpack(
                    "!HHHHi", await _read_exact(reader, 12, deadline)
                )
                if enc != 0:
                    raise OneBotQrError("unsupported_encoding", f"不支持的 VNC 编码: {enc}")
                if rx + rw > width or ry + rh > height:
                    raise OneBotQrError("protocol_error", "VNC 矩形区域越界")
                pixel_bytes = await _read_exact(reader, rw * rh * 4, deadline)
                rects.append((rx, ry, rw, rh, pixel_bytes))
                covered_pixels += rw * rh
            if num_rects == 0:
                break
        elif msg_type == 1:
            _, count = struct.unpack("!3xH", await _read_exact(reader, 5, deadline))
            await _read_exact(reader, min(count * 6, 65536 * 6), deadline)
        elif msg_type == 2:
            continue
        elif msg_type == 3:
            cut_len = struct.unpack("!3xI", await _read_exact(reader, 7, deadline))[0]
            if cut_len > _MAX_CUT_TEXT_BYTES:
                raise OneBotQrError("protocol_error", "VNC 剪贴板负载过大")
            if cut_len > 0:
                await _read_exact(reader, cut_len, deadline)
        else:
            raise OneBotQrError("protocol_error", f"未知 VNC 服务端消息类型: {msg_type}")

    if not rects:
        raise OneBotQrError("empty_frame", "VNC 未返回任何画面数据")

    return await asyncio.to_thread(_encode_frame_png_with_meta, width, height, rects, max_bytes)


async def _vnc_send_left_click(writer: asyncio.StreamWriter, x: int, y: int) -> None:
    """Send a single RFB PointerEvent left click (move -> down -> up)."""
    writer.write(struct.pack("!BBHH", 5, 0, x, y))
    await writer.drain()
    await asyncio.sleep(0.05)
    writer.write(struct.pack("!BBHH", 5, 1, x, y))
    await writer.drain()
    await asyncio.sleep(0.08)
    writer.write(struct.pack("!BBHH", 5, 0, x, y))
    await writer.drain()


def _resolve_vnc_click_target(
    conf: OneBotQrConfig,
    width: int,
    height: int,
    *,
    x: int | None,
    y: int | None,
    x_ratio: float | None,
    y_ratio: float | None,
    use_refresh_point: bool,
) -> tuple[int, int]:
    if use_refresh_point or (x is None and y is None and x_ratio is None and y_ratio is None):
        parsed = parse_vnc_click_point(conf.vnc_refresh_click)
        if parsed is None:
            raise OneBotQrError("refresh_point_unset", "未配置刷新按钮坐标 (vnc_refresh_click)")
        px_val, py_val, is_ratio = parsed
        if is_ratio:
            tx = int(round(px_val * (width - 1)))
            ty = int(round(py_val * (height - 1)))
        else:
            tx = int(round(px_val))
            ty = int(round(py_val))
        return max(0, min(width - 1, tx)), max(0, min(height - 1, ty))

    if x_ratio is not None and y_ratio is not None:
        try:
            rx = float(x_ratio)
            ry = float(y_ratio)
        except (TypeError, ValueError) as exc:
            raise OneBotQrError("invalid_config", "点击比例坐标必须是数字") from exc
        if not (math.isfinite(rx) and math.isfinite(ry)) or not (0.0 <= rx <= 1.0 and 0.0 <= ry <= 1.0):
            raise OneBotQrError("invalid_config", "点击比例坐标必须在 0 到 1 之间")
        meta = _get_last_frame_meta()
        if meta and meta.get("fb_width") == width and meta.get("fb_height") == height:
            tx = int(round(meta["crop_x"] + rx * max(0, meta["crop_w"] - 1)))
            ty = int(round(meta["crop_y"] + ry * max(0, meta["crop_h"] - 1)))
        else:
            tx = int(round(rx * max(0, width - 1)))
            ty = int(round(ry * max(0, height - 1)))
        return max(0, min(width - 1, tx)), max(0, min(height - 1, ty))

    if x is not None and y is not None:
        try:
            tx = int(x)
            ty = int(y)
        except (TypeError, ValueError) as exc:
            raise OneBotQrError("invalid_config", "点击像素坐标必须是整数") from exc
        if tx < 0 or ty < 0 or tx >= width or ty >= height:
            raise OneBotQrError("invalid_config", f"点击像素坐标超出画面范围 ({width}x{height})")
        return tx, ty

    raise OneBotQrError("invalid_config", "点击坐标参数不完整")


async def _capture_via_vnc(conf: OneBotQrConfig, *, max_bytes: int) -> bytes:
    host = validate_vnc_host(conf.vnc_host)
    port = int(conf.vnc_port)
    timeout = _parse_float(conf.timeout_seconds, 10.0, 0.01, 30.0)
    deadline = time.monotonic() + timeout
    writer: asyncio.StreamWriter | None = None
    try:
        reader, writer, width, height = await _vnc_connect_and_init(conf, deadline)
        png_bytes, meta = await _vnc_read_frame(reader, writer, width, height, deadline, max_bytes)
        _record_frame_meta(meta)
        return png_bytes
    except asyncio.TimeoutError as exc:
        raise OneBotQrError("timeout", f"连接或读取 VNC 超时 ({host}:{port})") from exc
    except (OSError, asyncio.IncompleteReadError) as exc:
        raise OneBotQrError("unreachable", f"VNC 不可达 ({host}:{port}): {type(exc).__name__}") from exc
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # nosec B110
                pass


async def _click_and_capture_via_vnc(
    conf: OneBotQrConfig,
    *,
    x: int | None = None,
    y: int | None = None,
    x_ratio: float | None = None,
    y_ratio: float | None = None,
    use_refresh_point: bool = False,
    max_bytes: int = _DEFAULT_MAX_PNG_BYTES,
) -> bytes:
    host = validate_vnc_host(conf.vnc_host)
    port = int(conf.vnc_port)
    timeout = _parse_float(conf.timeout_seconds, 10.0, 0.01, 30.0)
    wait_sec = _parse_float(conf.click_wait_seconds, 1.5, 0.05, 5.0)
    deadline = time.monotonic() + timeout
    writer: asyncio.StreamWriter | None = None
    try:
        reader, writer, width, height = await _vnc_connect_and_init(conf, deadline)
        tx, ty = _resolve_vnc_click_target(
            conf,
            width,
            height,
            x=x,
            y=y,
            x_ratio=x_ratio,
            y_ratio=y_ratio,
            use_refresh_point=use_refresh_point,
        )
        await _vnc_send_left_click(writer, tx, ty)
        await asyncio.sleep(wait_sec)
        read_deadline = time.monotonic() + timeout
        png_bytes, meta = await _vnc_read_frame(reader, writer, width, height, read_deadline, max_bytes)
        _record_frame_meta(meta)
        return png_bytes
    except asyncio.TimeoutError as exc:
        raise OneBotQrError("timeout", f"连接或读取 VNC 超时 ({host}:{port})") from exc
    except (OSError, asyncio.IncompleteReadError) as exc:
        raise OneBotQrError("unreachable", f"VNC 不可达 ({host}:{port}): {type(exc).__name__}") from exc
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # nosec B110
                pass


async def _capture_via_http_image(conf: OneBotQrConfig, *, max_bytes: int) -> bytes:
    url = validate_http_url(conf.http_url)
    timeout = _parse_float(conf.timeout_seconds, 10.0, 0.01, 30.0)
    headers: dict[str, str] = {"Accept": "image/png, image/*"}
    if conf.http_token:
        headers["Authorization"] = f"Bearer {conf.http_token}"

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            resp = await client.get(url, headers=headers)
    except httpx.TimeoutException as exc:
        raise OneBotQrError("timeout", "请求 OneBot HTTP 取码接口超时") from exc
    except httpx.RequestError as exc:
        raise OneBotQrError("unreachable", f"HTTP 取码接口不可达: {type(exc).__name__}") from exc

    if resp.status_code in {401, 403}:
        raise OneBotQrError("auth_failed", f"HTTP 取码接口鉴权失败 (HTTP {resp.status_code})")
    if resp.status_code != 200:
        raise OneBotQrError("unreachable", f"HTTP 取码接口返回状态码 {resp.status_code}")

    if len(resp.content) > _MAX_HTTP_RESPONSE_BYTES:
        raise OneBotQrError("invalid_image", "HTTP 取码接口返回图片体积过大")

    return await asyncio.to_thread(_normalize_http_image_png, resp.content, max_bytes)


async def capture_login_qr_png(
    config: OneBotQrConfig | None = None,
    *,
    max_bytes: int = _DEFAULT_MAX_PNG_BYTES,
) -> bytes:
    """Capture a single read-only PNG login screen/QR image via the configured provider."""
    conf = config if config is not None else load_qr_config()
    if not conf.enabled:
        raise OneBotQrError("disabled", "OneBot 登录画面抓取未启用")
    if conf.provider not in SUPPORTED_PROVIDERS:
        raise OneBotQrError("unsupported_provider", f"不支持的取码提供方: {conf.provider}")

    lock = _get_capture_lock()
    async with lock:
        try:
            if conf.provider == "vnc":
                png_bytes = await _capture_via_vnc(conf, max_bytes=max_bytes)
            else:
                png_bytes = await _capture_via_http_image(conf, max_bytes=max_bytes)
            _record_capture_result(ok=True)
            return png_bytes
        except OneBotQrError as exc:
            _record_capture_result(ok=False, error=str(exc))
            raise


async def click_and_capture_login_qr_png(
    config: OneBotQrConfig | None = None,
    *,
    x: int | None = None,
    y: int | None = None,
    x_ratio: float | None = None,
    y_ratio: float | None = None,
    use_refresh_point: bool = False,
    max_bytes: int = _DEFAULT_MAX_PNG_BYTES,
) -> bytes:
    """Send a single VNC left click and capture the refreshed login screen PNG."""
    conf = config if config is not None else load_qr_config()
    if not conf.enabled:
        raise OneBotQrError("disabled", "OneBot 登录画面抓取未启用")
    if conf.provider != "vnc":
        raise OneBotQrError("unsupported_provider", "仅 VNC 模式支持点击刷新登录画面")
    if not conf.allow_vnc_click:
        raise OneBotQrError("click_disabled", "未启用 VNC 点击操作 (allow_vnc_click)")

    if use_refresh_point or (x is None and y is None and x_ratio is None and y_ratio is None):
        if parse_vnc_click_point(conf.vnc_refresh_click) is None:
            raise OneBotQrError("refresh_point_unset", "未配置刷新按钮坐标 (vnc_refresh_click)")

    lock = _get_capture_lock()
    async with lock:
        try:
            png_bytes = await _click_and_capture_via_vnc(
                conf,
                x=x,
                y=y,
                x_ratio=x_ratio,
                y_ratio=y_ratio,
                use_refresh_point=use_refresh_point,
                max_bytes=max_bytes,
            )
            _record_capture_result(ok=True)
            return png_bytes
        except OneBotQrError as exc:
            _record_capture_result(ok=False, error=str(exc))
            raise


__all__ = [
    "OneBotQrConfig",
    "OneBotQrError",
    "SUPPORTED_PROVIDERS",
    "capture_login_qr_png",
    "click_and_capture_login_qr_png",
    "load_qr_config",
    "parse_vnc_click_point",
    "qr_status_snapshot",
    "validate_http_url",
    "validate_vnc_host",
    "vnc_auth_response",
]
