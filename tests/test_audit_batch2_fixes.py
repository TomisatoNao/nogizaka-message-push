"""Batch 2 + P0-1 深度审计修复回归测试（tagger JST 分月、代理头防伪造、SSRF、配置脱敏、用户锁、前端 XSS/开放重定向）。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from src import archive, auth, tagger
from src.webui_modules.auth_handlers import get_client_ip
from src.webui_modules.config_service import redact_sensitive_config, restore_sensitive_config


def test_p0_1_tagger_uses_jst_month_and_require_existing(monkeypatch):
    """JST 跨月首日 00:30（UTC 上月 15:30）图片打标必须写入 JST 所在月份且启用 require_existing=True。"""
    captured: list[tuple[str, int, int, bool]] = []

    async def fake_tag_image(member_dir, local_file, text=""):
        return ["自拍", "冬装"]

    async def fake_merge_write(m_name, dt, record, *, require_existing=False):
        captured.append((m_name, dt.year, dt.month, require_existing))
        return True

    monkeypatch.setattr(tagger, "tag_image", fake_tag_image)
    monkeypatch.setattr(archive, "_merge_write", fake_merge_write)

    # UTC 2026-11-30T15:30:00Z == JST 2026-12-01T00:30:00+09:00
    msg = {
        "id": "p_jst_1",
        "published_at": "2026-11-30T15:30:00Z",
        "updated_at": "2026-11-30T15:30:00Z",
        "text": "テスト",
    }
    asyncio.run(tagger._do_tag("冨里奈央", msg, "2026/12/images/test.jpg"))
    assert captured == [("冨里奈央", 2026, 12, True)]


def test_p1_s2_get_client_ip_only_trusts_forwarded_headers_from_private_proxy():
    # 公网直连伪造 X-Forwarded-For -> 必须忽略，返回真实 peer IP
    public_handler = SimpleNamespace(
        client_address=("93.184.216.34", 12345),
        headers={"X-Forwarded-For": "1.2.3.4", "X-Real-IP": "5.6.7.8"},
    )
    assert get_client_ip(public_handler) == "93.184.216.34"

    # 本机/内网反代转发 -> 正常信任 X-Forwarded-For
    local_proxy = SimpleNamespace(
        client_address=("127.0.0.1", 54321),
        headers={"X-Forwarded-For": "198.51.100.7, 127.0.0.1"},
    )
    assert get_client_ip(local_proxy) == "198.51.100.7"

    docker_proxy = SimpleNamespace(
        client_address=("172.20.0.2", 54321),
        headers={"X-Real-IP": "198.51.100.9"},
    )
    assert get_client_ip(docker_proxy) == "198.51.100.9"


def test_p1_s4_redact_and_restore_legacy_napcat_api_and_proxy_credentials():
    raw = {
        "napcat_api": "http://127.0.0.1:3000/send_group_msg?access_token=supersecret999",
        "proxy": "http://myuser:mypass123@127.0.0.1:7890",
        "napcat_api_token": "tok_abcdef123456",
    }
    redacted = redact_sensitive_config(raw)
    assert "supersecret999" not in redacted["napcat_api"]
    assert "mypass123" not in redacted["proxy"]
    assert "tok_abcdef123456" not in redacted["napcat_api_token"]

    restored = restore_sensitive_config(redacted, raw)
    assert restored["napcat_api"] == raw["napcat_api"]
    assert restored["proxy"] == raw["proxy"]
    assert restored["napcat_api_token"] == raw["napcat_api_token"]


def test_p1_s1_and_p2_6_frontend_xss_and_open_redirect_guards():
    root = Path(__file__).resolve().parent.parent / "src" / "webui_static"
    archive_js = "\n".join(
        (root / name).read_text(encoding="utf-8")
        for name in (
            "archive_core.js", "archive_blogs.js", "archive_reader.js",
            "archive_home.js", "archive_letters_gallery.js", "archive.js",
        )
    )
    admin_js = "\n".join(
        (root / name).read_text(encoding="utf-8")
        for name in ("admin_core.js", "admin_settings.js", "admin_accounts.js", "admin_channels.js", "admin_system.js")
    )
    login_html = (root / "login.html").read_text(encoding="utf-8")

    # esc() 必须同时转义双引号和单引号
    assert '.replace(/"/g, "&quot;")' in archive_js
    assert ".replace(/'/g, \"&#39;\")" in archive_js
    assert '.replace(/"/g, "&quot;")' in admin_js
    assert ".replace(/'/g, \"&#39;\")" in admin_js
    # 振假名标题走 sanitizeHtml，社媒直链走 https? 校验 + esc()
    assert "sanitizeHtml(currentBlogReaderPost._furigana_title)" in archive_js
    assert "safeMediaUrl" in admin_js
    # 登录页拦截 /\evil.com 开放重定向
    assert '!p.startsWith("/\\\\")' in login_html


def test_p1_c1_auth_user_mutation_lock_present():
    assert hasattr(auth, "_user_mutation_lock")
