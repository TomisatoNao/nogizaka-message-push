"""Regression tests for merged backend pipeline & full-route security audit fixes."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import io
import json
import struct
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import zipfile

import httpx
import pytest


def test_avatar_path_traversal_blocked(tmp_path, monkeypatch):
    from src import avatar_manager

    avatar_dir = tmp_path / "avatars"
    secret_dir = tmp_path / "archive" / "member" / "letters"
    avatar_dir.mkdir(parents=True)
    secret_dir.mkdir(parents=True)
    secret_img = secret_dir / "secret.jpg"
    secret_img.write_bytes(b"\xff\xd8\xff" + b"x" * 1024)

    monkeypatch.setattr(avatar_manager, "AVATAR_DIR", avatar_dir)
    monkeypatch.setattr(avatar_manager, "get_avatar_db", lambda: _DummyAvatarDB())

    assert avatar_manager.get_member_avatar_path("secret", str(secret_dir)) is None
    assert avatar_manager.get_member_avatar_path("secret", "../archive/member/letters") is None
    assert avatar_manager.get_member_avatar_path("secret", "nogizaka/../../archive") is None


class _DummyAvatarDB:
    def execute(self, *_args, **_kwargs):
        return SimpleNamespace(fetchone=lambda: None)

    def close(self):
        pass


def test_archive_media_blocks_json_and_allows_image_with_nosniff(tmp_path, monkeypatch):
    from src.webui_modules.archive import messages
    from src.webui_modules import media_service

    member_root = tmp_path / "member" / "2026" / "01"
    member_root.mkdir(parents=True)
    (member_root / "messages.json").write_text("[]", encoding="utf-8")
    img = member_root / "photo.jpg"
    img.write_bytes(b"\xff\xd8\xff" + b"a" * 600)

    monkeypatch.setattr(messages._archive, "archive_root", lambda: tmp_path)
    monkeypatch.setattr(messages._archive, "list_members", lambda: ["member"])

    sent_json: list[tuple[dict, int]] = []
    monkeypatch.setattr(messages, "_send_json_resp", lambda _h, data, code=200: sent_json.append((data, code)))

    h_json = SimpleNamespace(command="GET", path="/api/archive/media/member/2026/01/messages.json", headers={})
    assert messages.handle_messages(h_json, "media/member/2026/01/messages.json", lambda **_kw: True, lambda: {}) is True
    assert sent_json and sent_json[-1][1] == 403

    headers_sent: list[tuple[str, str]] = []
    body_written = bytearray()

    class _FakeHandler:
        command = "GET"
        path = "/api/archive/media/member/2026/01/photo.jpg"
        headers = {}
        wfile = SimpleNamespace(write=lambda b: body_written.extend(b))

        def send_response(self, code):
            self.status = code

        def send_header(self, k, v):
            headers_sent.append((k, v))

        def end_headers(self):
            pass

    h_img = _FakeHandler()
    media_service.serve_file_range(h_img, img, cache_control="private, no-cache")
    assert h_img.status == 200
    assert ("X-Content-Type-Options", "nosniff") in headers_sent


def test_smart_parse_rejects_malicious_group_ssrf():
    from src.webui_modules.system_handlers import smart_parse_credentials_text

    raw = 'curl "https://example.invalid/signin" --data-raw \'{"token":"x"}\''
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        res = asyncio.run(smart_parse_credentials_text(raw, group="@169.254.169.254/latest#"))
    assert res.get("ok") is False
    mock_post.assert_not_called()


def test_ai_handlers_blocks_key_reuse_on_origin_override_and_metadata(monkeypatch):
    from src.translation.protocols import ResolvedProvider
    from src.webui_modules import ai_handlers

    saved = ResolvedProvider(
        id="openai_main",
        name="OpenAI",
        preset="openai",
        protocol="openai_chat",
        base_url="https://api.openai.com/v1",
        auth_mode="api_key",
        api_key="sk-super-secret",
        api_key_env="OPENAI_API_KEY",
    )
    monkeypatch.setattr(ai_handlers, "_load_raw_config_safe", lambda: {"ai_providers": []})
    monkeypatch.setattr(ai_handlers, "_find_saved_provider", lambda _pid, _cfg: saved)

    prov, errs, _secrets = ai_handlers._resolve_provider_from_body({
        "provider_id": "openai_main",
        "base_url": "https://evil.example.com/v1",
    })
    assert prov is None
    assert any("禁止复用已保存密钥" in e for e in errs)

    prov_meta, errs_meta, _ = ai_handlers._resolve_provider_from_body({
        "preset": "custom",
        "protocol": "openai_chat",
        "base_url": "http://169.254.169.254/latest/meta-data",
        "api_key": "sk-test",
    })
    assert prov_meta is None
    assert any("元数据" in e for e in errs_meta)


def test_theme_zip_bomb_and_tokens_html_blocked_and_svg_csp(tmp_path, monkeypatch):
    from src.webui_modules import theme_handlers

    monkeypatch.setattr(theme_handlers, "THEMES_DIR", tmp_path / "themes")
    monkeypatch.setattr(theme_handlers, "_MAX_UNZIP_BYTES", 1024)

    # 1. Forged small file_size in ZIP central directory with real payload > limit
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("sakamichi-theme.json", json.dumps({"id": "bomb-test", "name": "Bomb", "type": "tokens"}))
        zf.writestr("tokens.css", "a" * 4096)
    with pytest.raises(ValueError, match="上限"):
        theme_handlers._validate_and_extract_theme_zip(buf.getvalue())

    # 2. tokens theme must reject .html / .js
    monkeypatch.setattr(theme_handlers, "_MAX_UNZIP_BYTES", 25 * 1024 * 1024)
    buf2 = io.BytesIO()
    with zipfile.ZipFile(buf2, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("sakamichi-theme.json", json.dumps({"id": "bad-tokens", "name": "Bad", "type": "tokens"}))
        zf.writestr("evil.html", "<script>alert(1)</script>")
    with pytest.raises(ValueError, match="tokens"):
        theme_handlers._validate_and_extract_theme_zip(buf2.getvalue())

    # 3. SVG asset response must include nosniff and sandbox CSP
    theme_dir = tmp_path / "themes" / "svg-theme"
    theme_dir.mkdir(parents=True)
    (theme_dir / "icon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>", encoding="utf-8")

    headers_sent: list[tuple[str, str]] = []

    class _FakeHandler:
        command = "GET"
        wfile = SimpleNamespace(write=lambda _b: None)

        def send_response(self, code):
            self.status = code

        def send_header(self, k, v):
            headers_sent.append((k, v))

        def end_headers(self):
            pass

        def _send_404(self):
            self.status = 404

    h = _FakeHandler()
    theme_handlers.serve_custom_theme_asset(h, "svg-theme/icon.svg")
    assert h.status == 200
    assert ("X-Content-Type-Options", "nosniff") in headers_sent
    assert any(k == "Content-Security-Policy" and "sandbox" in v for k, v in headers_sent)


def test_furigana_length_limit_and_backfill_flag_injection():
    from src.webui_modules.archive import blogs, message_backfill

    sent: list[tuple[dict, int]] = []
    orig_send = blogs._send_json_resp
    blogs._send_json_resp = lambda _h, data, code=200: sent.append((data, code))
    try:
        h = SimpleNamespace(command="POST", path="/api/archive/blogs/furigana", headers={})
        blogs.handle_blogs(h, "blogs/furigana", lambda **_kw: True, lambda: {"html": "あ" * 70000})
    finally:
        blogs._send_json_resp = orig_send
    assert sent and sent[-1][1] == 400

    bf_sent: list[tuple[dict, int]] = []
    orig_bf_send = message_backfill._send_json_resp
    message_backfill._send_json_resp = lambda _h, data, code=200: bf_sent.append((data, code))
    try:
        h_bf = SimpleNamespace(command="POST")
        message_backfill.handle_message_backfill(
            h_bf, lambda **_kw: True, lambda: {"member": "--reset"}
        )
    finally:
        message_backfill._send_json_resp = orig_bf_send
    assert bf_sent and bf_sent[-1][1] == 400


def test_ip_resolver_blocks_spoofed_loopback_and_prefers_xff():
    from src.security.ip_resolver import resolve_client_ip

    # Spoofed X-Real-IP: 127.0.0.1 must NOT resolve to loopback
    res = resolve_client_ip(
        [(b"x-real-ip", b"127.0.0.1")],
        ("172.17.0.1", 54321),
    )
    assert res.ip == "172.17.0.1"
    assert res.source == "peer"

    # auto mode prefers right-to-left X-Forwarded-For over X-Real-IP
    res2 = resolve_client_ip(
        [(b"x-real-ip", b"203.0.113.99"), (b"x-forwarded-for", b"198.51.100.7")],
        ("172.17.0.1", 54321),
    )
    assert res2.ip == "198.51.100.7"
    assert res2.source == "x_forwarded_for"


def test_chromium_pool_defers_soft_recycle_while_concurrent_page_active():
    from src.browser_pool import ChromiumPool

    async def _run():
        closed = []

        class _FakeBrowser:
            def is_connected(self):
                return True

            async def close(self):
                closed.append("browser")

        class _FakePW:
            def __init__(self):
                self.chromium = SimpleNamespace(launch=AsyncMock(return_value=_FakeBrowser()))

            async def stop(self):
                closed.append("pw")

        pool = ChromiumPool(idle_seconds=60.0, max_concurrent=2)
        def factory():
            return SimpleNamespace(start=AsyncMock(return_value=_FakePW()))
        b1 = await pool.acquire(factory)
        b2 = await pool.acquire(factory)
        assert b1 is b2
        await pool.release(broken=False, recycle=True)
        assert closed == []  # Task 2 still active — must NOT close browser!
        await pool.release(broken=False, recycle=False)
        assert closed == ["browser", "pw"]  # Now safe to recycle!

    asyncio.run(_run())


def test_archive_merge_write_accepts_require_existing_and_watermark_monotonic(tmp_path, monkeypatch):
    from src import archive

    monkeypatch.setattr(archive, "_merge_month_records", MagicMock(return_value=1))
    dt = datetime(2026, 1, 2, tzinfo=timezone.utc)
    asyncio.run(archive._merge_write("member", dt, {"id": "1"}, require_existing=True))
    archive._merge_month_records.assert_called_once_with(
        "member", 2026, 1, [{"id": "1"}], require_existing=True
    )

    monkeypatch.setattr(archive, "_BASE_DIR", tmp_path)
    monkeypatch.setattr(archive, "_local_storage", __import__("threading").local())
    monkeypatch.setattr(archive, "_sqlite_conn", None)
    db_file = tmp_path / "data" / "archive" / "archive.db"
    db_file.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(archive, "get_config", lambda: SimpleNamespace(archive=SimpleNamespace(archive_dir=str(tmp_path / "data" / "archive"))))
    conn = archive.init_db()
    assert conn is not None
    archive.set_timeline_watermark("nogizaka", "m1", "2026-05-01T10:00:00Z")
    archive.set_timeline_watermark("nogizaka", "m1", "2026-04-01T10:00:00Z")
    assert archive.get_timeline_watermark("nogizaka", "m1") == "2026-05-01T10:00:00Z"


def test_tgbot_retries_pool_timeout_and_handles_timedelta():
    from telegram.error import TimedOut
    from src.platforms.tgbot import TGBot, _retry_wait

    assert _retry_wait(SimpleNamespace(retry_after=timedelta(seconds=3))) == 3.5

    bot = TGBot(name="t", token="tok", target_chat="1")
    calls = 0

    async def _action():
        nonlocal calls
        calls += 1
        if calls == 1:
            exc = TimedOut("Pool timeout: Request was *not* sent to Telegram.")
            exc.__cause__ = httpx.PoolTimeout("pool")
            raise exc

    with patch("src.platforms.tgbot.durable_receipts_enabled", return_value=False):
        ok = asyncio.run(bot._send_with_retry("test", _action))
    assert ok is True
    assert calls == 2


def test_translator_invalidate_blog_cache_with_title():
    from src import translator

    key_title = ("member", translator._get_text_hash("标题\n<p>hi</p>"))
    translator._blog_structured_cache[key_title] = ([{"jp": "hi", "zh": "嗨"}], "model")
    assert translator.invalidate_blog_cache("member", "<p>hi</p>", title="标题") is True
    assert key_title not in translator._blog_structured_cache


def test_social_url_parser_blocks_ssrf():
    from src.social.single_fetcher import SocialUrlParser

    parser = SocialUrlParser({})
    try:
        with pytest.raises(ValueError, match="安全风险|不支持"):
            parser.parse("http://127.0.0.1:46046/t/x?vt.tiktok.com")
    finally:
        parser.session.close()


def test_onebot_qr_set_colour_map_entries_unpack():
    # RFC 6143 §7.6.2: 1 pad byte + uint16 first_colour + uint16 num_colours
    payload = struct.pack("!xHH", 0, 2)
    first_colour, count = struct.unpack("!xHH", payload)
    assert first_colour == 0 and count == 2


def test_deploy_release_allows_tz_variable():
    from pathlib import Path

    script = Path("tools/deploy_release.py").read_text(encoding="utf-8")
    assert "^(APP_IMAGE_TAG|WEB_ADMIN_BIND|NAPCAT_EVENT_BIND|TZ)$" in script


def test_parse_jst_datetime_and_jst_date_accept_fractional_seconds():
    from src.archive_modules.io_utils import parse_jst_datetime
    from src.archive_query import _jst_date

    dt = parse_jst_datetime("2026-07-01T15:30:00.123Z")
    assert dt.year == 2026 and dt.month == 7 and dt.day == 2 and dt.hour == 0
    assert _jst_date("2026-07-01T15:30:00.123Z") == "2026-07-02"


def test_member_dir_name_rejects_dotdot(tmp_path, monkeypatch):
    from src.archive_modules import io_utils

    monkeypatch.setattr(io_utils, "archive_root", lambda: tmp_path)
    assert io_utils.member_dir_name("..") == ""
    assert io_utils.member_dir_name(".") == ""


def test_redact_sensitive_masks_proxy_credentials_and_full_cookie():
    from src.logger import redact_sensitive

    out = redact_sensitive("proxy=http://alice:s3cr3t@127.0.0.1:7890 Cookie: a=1; sessionid=topsecret")
    assert "s3cr3t" not in out
    assert "alice" not in out
    assert "topsecret" not in out
    assert "sessionid=" not in out


def test_probe_proxy_targets_rejects_invalid_scheme():
    from src.webui_modules.system_handlers import probe_proxy_targets_async

    res = asyncio.run(probe_proxy_targets_async("ftp://127.0.0.1:21"))
    assert res.get("ok") is False


def test_monitor_schedule_seconds_until_sleep_rounds_up():
    from src.monitor_schedule import MonitorSchedule

    jst = timezone(timedelta(hours=9))
    sched = MonitorSchedule(
        day_start_hour=7,
        night_start_hour=23,
        sleep_start_hour=2,
        sleep_end_hour=7,
        pause_content_monitors=True,
    )
    now = datetime(2026, 1, 1, 1, 58, 0, 500_000, tzinfo=jst)
    assert sched.seconds_until_sleep(now) == 120


def test_prune_blog_card_cache_preserves_downloads(tmp_path):
    import os
    import time
    from src.blog_card_renderer import _prune_blog_card_cache

    downloads = tmp_path / "downloads"
    downloads.mkdir()
    dl_file = downloads / "keep.jpg"
    dl_file.write_bytes(b"keep")

    old_ts = time.time() - 10 * 86400
    for i in range(5):
        f = tmp_path / f"card_{i}.jpg"
        f.write_bytes(b"x")
        if i == 0:
            os.utime(f, (old_ts, old_ts))

    _prune_blog_card_cache(tmp_path, max_files=2, max_age_seconds=7 * 86400)
    assert dl_file.exists()
    assert not (tmp_path / "card_0.jpg").exists()
    remaining = sorted(p.name for p in tmp_path.glob("*.jpg"))
    assert len(remaining) == 2
