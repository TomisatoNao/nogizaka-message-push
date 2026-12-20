"""日志降噪与投递/翻译容错加固单测（覆盖 5 项整改）。"""

from __future__ import annotations

import errno
import logging
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from src.platforms.qq_official_client import QQOfficialClient
from src.social.fetchers import x_fetcher
from src.social.fetchers.instagram_fetcher import InstagramDiscoveryUnavailable, InstagramFetcher
from src.social.scheduler import _should_warn_failure
from src.translation.layout import BlogTranslationLayout, TranslationValidationError
from src import translator
from src.webui_modules import asgi_app, config_service


@pytest.mark.asyncio
async def test_qq_official_client_detects_40034006_content_violation(monkeypatch: pytest.MonkeyPatch):
    captured_logs: list[tuple[str, bool, bool]] = []

    def fake_log(msg: str, *, is_error: bool = False, is_warning: bool = False, **_kwargs):
        captured_logs.append((msg, is_error, is_warning))

    calls = 0

    class _FakeResp:
        def __init__(self, status_code: int, body: str):
            self.status_code = status_code
            self.text = body

        def json(self):
            import json

            return json.loads(self.text)

    async def fake_safe_post(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _FakeResp(400, '{"message":"消息内容违规","code":40034006,"err_code":40034006}')
        return _FakeResp(200, '{"id":"msg-ok"}')

    monkeypatch.setattr("src.platforms.qq_official_client.log_all", fake_log)

    client = QQOfficialClient("app1", "sec1", name="official_bot2", target_openid="grp1")
    client._access_token = "tok"
    client._token_expire_at = 9999999999.0
    monkeypatch.setattr(client, "_safe_post", fake_safe_post)

    async def _no_wait():
        return None

    monkeypatch.setattr(client, "_wait_rate_limit", _no_wait)

    resp1 = await client._post_json("https://api.sgroup.qq.com/v2/groups/grp1/messages", {"msg_type": 7}, max_retries=3)
    assert resp1 is None
    assert calls == 1
    assert client.last_error_is_content_violation() is True
    assert captured_logs and captured_logs[0][1] is False and captured_logs[0][2] is True
    assert "40034006" in captured_logs[0][0]

    resp2 = await client._post_json("https://api.sgroup.qq.com/v2/groups/grp1/messages", {"msg_type": 0}, max_retries=1)
    assert resp2 is not None
    assert client.last_error_is_content_violation() is False


@pytest.mark.asyncio
async def test_notifier_skips_40034006_image_and_continues_remaining(monkeypatch: pytest.MonkeyPatch):
    from src import notifier

    sent_urls: list[str] = []
    warnings: list[str] = []

    def fake_log(msg: str, *, is_warning: bool = False, **_kwargs):
        if is_warning:
            warnings.append(msg)

    class _FakeBot:
        name = "official_bot2"
        remark = "地偶痴群bot"
        push_blog = True
        blog_filter: list[str] = []
        target_openid = ""
        group_openid = "GRP_TEST"
        blog_card_mode = "images_only"
        translation_mode = "bilingual"

        def __init__(self):
            self._violation = False

        async def send_group_text(self, *_args, **_kwargs):
            return True

        async def send_private_text(self, *_args, **_kwargs):
            return True

        async def send_translation_qq(self, *_args, **_kwargs):
            return True

        async def send_media_url(self, _scope, _target, _mtype, url):
            sent_urls.append(url)
            if url.endswith("bad2.jpg"):
                self._violation = True
                return False, False
            self._violation = False
            return True, False

        def last_error_is_content_violation(self) -> bool:
            return self._violation

    fake_bot = _FakeBot()
    fake_cfg = SimpleNamespace(
        delivery=SimpleNamespace(
            enable_qq_official_bot=True,
            enable_tg_bot=False,
            enable_napcat_qq=False,
            napcat_routes=[],
            tg_bots=[],
            qq_official_bots=[],
        ),
        monitor=SimpleNamespace(blog_card_mode="text_and_images"),
        group_name_map={},
    )
    fake_bot.blog_card_mode = "text_and_images"
    monkeypatch.setattr(notifier, "get_config", lambda: fake_cfg)
    monkeypatch.setattr("src.logger.log_all", fake_log)
    monkeypatch.setattr("src.platforms.qq_official.get_configured_bots", lambda: [fake_bot])
    monkeypatch.setattr(notifier.asyncio, "sleep", lambda _s: _noop_coro())
    monkeypatch.setattr("src.blog_card_renderer.is_playwright_available", lambda: False)

    async def _noop_coro():
        return None

    post = {
        "group_key": "sakurazaka",
        "author": "中川 智尋",
        "title": "🌙",
        "url": "https://sakurazaka46.com/s/s46/diary/detail/72192",
        "date": "2026-12-18 20:50",
        "images": [
            "https://example.com/1.jpg",
            "https://example.com/bad2.jpg",
            "https://example.com/3.jpg",
        ],
        "content_blocks": [],
        "body_text": "hello",
    }

    ok = await notifier.send_blog_post(post)
    assert ok is True
    assert sent_urls == [
        "https://example.com/1.jpg",
        "https://example.com/bad2.jpg",
        "https://example.com/3.jpg",
    ]
    assert any("第 2/3 张配图" in w and "40034006" in w for w in warnings)


def test_blog_layout_and_parser_recover_partial_items_from_truncated_json():
    items = {
        "0": "こんばんは",
        "1": "ありがとう",
        "2": "楽しかった",
        "3": "おやすみ",
    }
    layout = BlogTranslationLayout.from_items(items)
    truncated = (
        '{"segments":['
        '{"index":0,"text":"晚上好"},'
        '{"index":1,"text":"谢谢"},'
        '{"index":2,"text":"很开'
    )
    partial = layout.restore_partial_items(truncated)
    assert partial == {"0": "晚上好", "1": "谢谢"}

    parsed = translator._parse_blog_translation_output(layout, items, truncated)
    assert parsed == {"0": "晚上好", "1": "谢谢"}

    with pytest.raises(TranslationValidationError):
        translator._parse_blog_translation_output(layout, items, '{"segments":[{"index":0,"text":"半')


@pytest.mark.asyncio
async def test_blog_translation_batch_threshold_is_75_segments(monkeypatch: pytest.MonkeyPatch):
    batch_sizes: list[int] = []

    async def fake_translate_batch(items, *_args, **_kwargs):
        batch_sizes.append(len(items))
        return {k: f"zh:{v}" for k, v in items.items()}, "mock-model"

    monkeypatch.setattr(translator, "_do_translate_gemini_json", fake_translate_batch)
    monkeypatch.setattr(translator, "_is_already_chinese", lambda _t: False)
    monkeypatch.setattr(translator, "_resolve_candidates_for_scenario", lambda _s: [object()])
    monkeypatch.setattr(translator, "_blog_structured_cache", {})

    # 70 segments should stay in 1 batch under 5000 chars / 75 segments
    html_70 = "<img src='https://example.com/sep.jpg'>".join(f"<p>テスト段落{i}</p>" for i in range(70))
    await translator.translate_blog_with_title(html_70, title="", member_name="test70", group_type="nogizaka")
    assert batch_sizes == [70]

    # 80 segments should split into 2 batches (75 + 5)
    batch_sizes.clear()
    html_80 = "<img src='https://example.com/sep.jpg'>".join(f"<p>テスト段落{i}</p>" for i in range(80))
    await translator.translate_blog_with_title(html_80, title="", member_name="test80", group_type="nogizaka")
    assert batch_sizes == [75, 5]


def test_scheduler_warn_throttling_and_nitter_defaults():
    warn_counts = [n for n in range(1, 31) if _should_warn_failure(n)]
    assert warn_counts == [1, 3, 6, 12, 24]

    assert "https://nitter.net" not in x_fetcher._DEFAULT_NITTER_INSTANCES
    assert "https://xcancel.com" not in x_fetcher._DEFAULT_NITTER_INSTANCES
    assert len(x_fetcher._DEFAULT_NITTER_INSTANCES) >= 1


def test_instagram_unavailable_warning_deduplicates_per_account(monkeypatch: pytest.MonkeyPatch, caplog):
    cfg = {
        "platforms": {
            "instagram": {
                "enabled": True,
                "include_feed": True,
                "include_stories": False,
                "accounts": ["demo_user"],
            }
        }
    }
    fetcher = InstagramFetcher(cfg)
    calls = 0

    def fake_fetch_feed(_account: str):
        nonlocal calls
        calls += 1
        if calls in (1, 2, 4):
            raise InstagramDiscoveryUnavailable("未配置有效登录态；匿名主页触发登录墙")
        return []

    monkeypatch.setattr(fetcher, "_fetch_feed", fake_fetch_feed)

    with caplog.at_level(logging.WARNING, logger="social"):
        fetcher._fetch_account("demo_user")  # 1st fail -> WARN
        fetcher._fetch_account("demo_user")  # repeat same reason -> DEBUG only
        fetcher._fetch_account("demo_user")  # success -> resets state
        fetcher._fetch_account("demo_user")  # fail after recovery -> WARN again

    warn_hits = [
        r for r in caplog.records
        if r.name == "social" and r.levelno == logging.WARNING and "Feed 未检查" in r.message
    ]
    assert len(warn_hits) == 2


def test_slow_request_skip_prefixes_and_ebusy_log_level(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert "/api/archive/blogs/translate" in asgi_app._SLOW_REQUEST_SKIP_PREFIXES
    assert "/api/accounts/verify" in asgi_app._SLOW_REQUEST_SKIP_PREFIXES

    target = tmp_path / ".env"
    target.write_text("KEY=old\n", encoding="utf-8")

    logs: list[tuple[str, bool, bool]] = []

    def capture_log(msg: str, *, is_warning: bool = False, is_debug: bool = False, **_kwargs):
        logs.append((msg, is_warning, is_debug))

    real_replace = config_service.os.replace

    def fake_replace(src, dst):
        if Path(dst) == target:
            raise OSError(errno.EBUSY, "Device or resource busy")
        return real_replace(src, dst)

    monkeypatch.setattr("src.logger.log_all", capture_log)
    monkeypatch.setattr(config_service.os, "replace", fake_replace)

    config_service._replace_or_inplace_write(target, "KEY=new\n", tmp_path=tmp_path / ".env.tmp")
    assert target.read_text(encoding="utf-8") == "KEY=new\n"
    ebusy_logs = [entry for entry in logs if "原子替换受限" in entry[0]]
    assert len(ebusy_logs) == 1
    assert ebusy_logs[0][1] is False  # not warning
    assert ebusy_logs[0][2] is True   # debug


# Keep httpx import referenced for pyright clarity in mock-based tests
_ = httpx.HTTPError
