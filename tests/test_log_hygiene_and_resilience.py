"""日志降噪与投递/翻译容错加固单测（覆盖 5 项整改）。"""

from __future__ import annotations

from contextlib import contextmanager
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
    assert "https://nitter.tiekoetter.com" not in x_fetcher._DEFAULT_NITTER_INSTANCES
    assert len(x_fetcher._DEFAULT_NITTER_INSTANCES) >= 1


def test_x_nitter_detects_html_challenge_without_xml_error(monkeypatch: pytest.MonkeyPatch):
    fetcher = x_fetcher.XFetcher(
        {
            "platforms": {
                "x": {
                    "enabled": True,
                    "accounts": ["demo"],
                    "backends": ["nitter"],
                    "nitter_instances": ["https://nitter.example"],
                }
            }
        }
    )

    class _HtmlResp:
        status_code = 200
        headers = {"content-type": "text/html; charset=utf-8"}
        text = "<!DOCTYPE html><html><head><title>Just a moment...</title></head></html>"

    monkeypatch.setattr(fetcher._session, "get", lambda *_a, **_kw: _HtmlResp())
    with pytest.raises(RuntimeError, match="返回 HTML/验证页（非 RSS）"):
        fetcher._backend_nitter("demo")


@contextmanager
def _capture_social_logs(level: int = logging.WARNING):
    """Capture records emitted to the ``social`` logger exactly once regardless of xdist bridge state."""
    records: list[logging.LogRecord] = []

    class _ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    lg = logging.getLogger("social")
    old_level = lg.level
    handler = _ListHandler(level=level)
    lg.addHandler(handler)
    if old_level == logging.NOTSET or old_level > level:
        lg.setLevel(level)
    try:
        yield records
    finally:
        lg.removeHandler(handler)
        lg.setLevel(old_level)


def test_x_fetcher_aggregates_warnings_and_suppresses_flapping_same_reason(
    monkeypatch: pytest.MonkeyPatch,
):
    cfg = {
        "platforms": {
            "x": {
                "enabled": True,
                "accounts": ["acc_a", "acc_b", "acc_c"],
                "backends": ["syndication"],
            }
        }
    }
    fetcher = x_fetcher.XFetcher(cfg)
    now = [1000.0]
    mode = ["fail_tls"]
    monkeypatch.setattr(x_fetcher.time, "time", lambda: now[0])

    def fake_syndication(_account: str):
        if mode[0] == "fail_tls":
            raise RuntimeError("curl: (35) TLS connect error")
        if mode[0] == "fail_451":
            raise RuntimeError("HTTP 451")
        return []

    monkeypatch.setattr(fetcher, "_backend_syndication", fake_syndication)

    with _capture_social_logs(logging.WARNING) as records:
        # Round 1: all 3 accounts fail with the same reason -> 1 aggregated WARN
        with pytest.raises(x_fetcher.TimelineUnavailable) as exc_info:
            fetcher.fetch()
        assert exc_info.value.attempted is True
        assert exc_info.value.retry_after is not None and exc_info.value.retry_after >= 5.0
        warns = [r for r in records if r.levelno == logging.WARNING]
        assert len(warns) == 1
        assert "3 个账号" in warns[0].getMessage()
        assert "@acc_a" in warns[0].getMessage() and "@acc_b" in warns[0].getMessage() and "@acc_c" in warns[0].getMessage()

        # Round 2: brief recovery clears health state, should NOT clear cooldown timestamp
        records.clear()
        mode[0] = "ok"
        now[0] += 120.0
        assert fetcher.fetch() == []

        # Round 3: quick re-failure with SAME reason inside 2h -> suppressed
        mode[0] = "fail_tls"
        now[0] += 60.0
        with pytest.raises(x_fetcher.TimelineUnavailable):
            fetcher.fetch()
        warns = [r for r in records if r.levelno == logging.WARNING]
        assert len(warns) == 0

        # Round 4: different error reason -> warns immediately
        now[0] += 120.0
        mode[0] = "fail_451"
        with pytest.raises(x_fetcher.TimelineUnavailable):
            fetcher.fetch()
        warns = [r for r in records if r.levelno == logging.WARNING]
        assert len(warns) == 1
        assert "HTTP 451" in warns[0].getMessage()


def test_x_fetcher_and_scheduler_skip_backoff_idle_failure_counting(
    monkeypatch: pytest.MonkeyPatch,
):
    import threading
    from src.social.scheduler import SocialScheduler

    fetcher = x_fetcher.XFetcher(
        {"platforms": {"x": {"enabled": True, "accounts": ["demo"], "backends": ["syndication"]}}}
    )
    now = [2000.0]
    monkeypatch.setattr(x_fetcher.time, "time", lambda: now[0])
    monkeypatch.setattr(
        fetcher,
        "_backend_syndication",
        lambda _acc: (_ for _ in ()).throw(RuntimeError("HTTP 503")),
    )

    with pytest.raises(x_fetcher.TimelineUnavailable) as first_exc:
        fetcher.fetch()
    assert first_exc.value.attempted is True

    # Next call before next_retry_at -> due is empty -> attempted=False
    now[0] += 10.0
    with pytest.raises(x_fetcher.TimelineUnavailable) as idle_exc:
        fetcher.fetch()
    assert idle_exc.value.attempted is False
    assert idle_exc.value.retry_after is not None and idle_exc.value.retry_after >= 40.0

    # Verify SocialScheduler skips incrementing _failures / alerting / warning on attempted=False
    stop_evt = threading.Event()
    calls = 0
    alerts: list[tuple[str, int]] = []
    waits: list[int] = []

    class _StubFetcher:
        platform_name = "x"
        is_enabled = True

        def fetch(self):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise x_fetcher.TimelineUnavailable("all down", retry_after=1200.0, attempted=True)
            raise x_fetcher.TimelineUnavailable("cooling down", retry_after=600.0, attempted=False)

        def get_interval(self) -> int:
            return 60

    stub = _StubFetcher()
    sched = SocialScheduler(
        {"social": {"error_backoff_seconds": 60, "error_backoff_max": 900}},
        [stub],  # type: ignore[list-item]
        forward_cb=lambda _p, _posts: [],
        forward_lock=threading.Lock(),
        alert_cb=lambda pname, n: alerts.append((pname, n)),
    )
    sched._stop_evt = stop_evt
    monkeypatch.setattr(sched, "_is_content_sleeping", lambda: False)
    monkeypatch.setattr(stop_evt, "wait", lambda _timeout=None: False)

    def fake_wait(_fetcher, seconds: int, *, idle: bool = False) -> bool:
        waits.append(seconds)
        if len(waits) >= 2:
            stop_evt.set()
            return True
        return False

    monkeypatch.setattr(sched, "_wait_between_polls", fake_wait)

    with _capture_social_logs(logging.WARNING) as records:
        sched._worker(stub)  # type: ignore[arg-type]

    assert sched._failures["x"] == 1
    assert alerts == [("x", 1)]
    assert waits == [1200, 600]
    warns = [r for r in records if r.levelno == logging.WARNING]
    assert len(warns) == 1


def test_single_fetcher_x_fxtwitter_fallback_log_levels(monkeypatch: pytest.MonkeyPatch):
    from unittest.mock import MagicMock
    from src.social.models import Post
    from src.social.single_fetcher import SocialUrlParser

    parser = SocialUrlParser()
    fx_result: list[Post | None] = [
        Post(platform="x", post_id="123456", author="Ok", text="via fxtwitter")
    ]
    ytdlp_called: list[str] = []

    def mock_get(self, url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 403
        return resp

    monkeypatch.setattr(httpx.Client, "get", mock_get)
    monkeypatch.setattr(parser, "_parse_x_fxtwitter", lambda *_a, **_kw: fx_result[0])
    monkeypatch.setattr(
        parser,
        "_extract_with_ytdlp",
        lambda url, **_kw: (ytdlp_called.append(url) or Post(platform="x", post_id="123456", author="Yt", text="")),
    )

    with _capture_social_logs(logging.DEBUG) as records:
        post = parser._parse_x("https://x.com/demo/status/123456")
    assert post.text == "via fxtwitter"
    assert not ytdlp_called
    assert not [r for r in records if r.levelno == logging.WARNING]
    assert any(
        r.levelno == logging.INFO and "FxTwitter 成功解析" in r.getMessage()
        for r in records
    )

    fx_result[0] = None
    with _capture_social_logs(logging.WARNING) as records:
        parser._parse_x("https://x.com/demo/status/123456")
    assert ytdlp_called == ["https://x.com/demo/status/123456"]
    assert any(
        r.levelno == logging.WARNING and "FxTwitter 均失败" in r.getMessage()
        for r in records
    )


@pytest.mark.asyncio
async def test_fetcher_retries_transient_connect_errors_and_refreshes_401_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src import fetcher

    assert fetcher.MAX_FETCH_ATTEMPTS == 3
    recorded_logs: list[tuple[str, bool, bool, bool]] = []
    sleeps: list[float] = []

    def capture_log(
        msg: str,
        *,
        is_error: bool = False,
        is_warning: bool = False,
        is_debug: bool = False,
        **_kwargs,
    ):
        recorded_logs.append((msg, is_error, is_warning, is_debug))

    async def no_sleep(delay: float):
        sleeps.append(delay)

    fake_cfg = SimpleNamespace(
        archive=SimpleNamespace(time_record_dir=str(tmp_path)),
        monitor=SimpleNamespace(
            accounts={"acc1": {"auth_method": "web"}},
            backtrack_hours=24,
            skip_publish_types=(),
        ),
    )

    monkeypatch.setattr(fetcher, "log_all", capture_log)
    monkeypatch.setattr(fetcher, "log_response", lambda _t: None)
    monkeypatch.setattr(fetcher.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(fetcher, "get_config", lambda: fake_cfg)
    monkeypatch.setattr(fetcher, "ACCOUNT_CREDS", {"acc1": {"token": "tok", "cookies": {}}})
    monkeypatch.setattr(fetcher, "is_account_fetch_available", lambda _aid: (True, ""))
    monkeypatch.setattr(fetcher.archive, "get_timeline_watermark", lambda *_a: "2026-12-20T00:00:00Z")
    monkeypatch.setattr(fetcher.archive, "set_timeline_watermark", lambda *_a: None)
    monkeypatch.setattr(fetcher, "matching_member_route_ids", lambda _m: [])
    monkeypatch.setattr(fetcher, "reconcile_pending_routes", lambda *_a: None)
    monkeypatch.setattr(fetcher, "pending_routes_for_member", lambda *_a: [])
    monkeypatch.setattr(fetcher, "load_sent_ids", lambda *_a: ([], set()))
    monkeypatch.setattr("src.member_directory.is_member_active_subscription", lambda *_a: True)

    class _Resp:
        def __init__(self, status_code: int, body: dict | None = None, text: str = ""):
            self.status_code = status_code
            self._body = body or {"messages": []}
            self.text = text

        def json(self):
            return self._body

    calls = 0

    async def fake_fetch_get_connect(*_a, **_kw):
        nonlocal calls
        calls += 1
        if calls < 3:
            raise httpx.ConnectError("All connection attempts failed")
        return _Resp(200, {"messages": []})

    monkeypatch.setattr(fetcher, "_fetch_get", fake_fetch_get_connect)
    member = {"account_id": "acc1", "group_type": "hinatazaka46", "m_id": "36", "m_name": "小坂 菜緒"}
    res = await fetcher.fetch_member_messages(member)
    assert res is not None
    assert calls == 3
    assert len(sleeps) == 2
    assert not any(entry[1] for entry in recorded_logs)  # zero ERROR logs on recovery

    # Attempt 1 is DEBUG, attempt 2 is WARNING
    net_logs = [entry for entry in recorded_logs if "网络错误" in entry[0]]
    assert len(net_logs) == 2
    assert net_logs[0][3] is True and net_logs[0][2] is False  # attempt 1 -> DEBUG
    assert net_logs[1][2] is True and net_logs[1][1] is False  # attempt 2 -> WARNING

    # Repeated HTTP 401 should still refresh token at most ONCE
    refresh_calls = 0
    get_401_calls = 0

    async def fake_fetch_get_401(*_a, **_kw):
        nonlocal get_401_calls
        get_401_calls += 1
        return _Resp(401, text='{"code":"unauthorized"}')

    async def fake_refresh(*_a, **_kw):
        nonlocal refresh_calls
        refresh_calls += 1
        return True

    recorded_logs.clear()
    monkeypatch.setattr(fetcher, "_fetch_get", fake_fetch_get_401)
    monkeypatch.setattr(fetcher, "refresh_token", fake_refresh)
    res_401 = await fetcher.fetch_member_messages(member)
    assert res_401 is None
    assert refresh_calls == 1
    assert get_401_calls == 2


def test_instagram_unavailable_warning_deduplicates_per_account(monkeypatch: pytest.MonkeyPatch):
    from src.social import ig_safety

    cfg = {
        "platforms": {
            "instagram": {
                "enabled": True,
                "include_feed": True,
                "include_stories": False,
                "accounts": ["demo_user"],
                "safety": {"enabled": False},
            }
        }
    }
    monkeypatch.setattr(ig_safety, "get_guard", lambda: ig_safety.IgSafety())
    fetcher = InstagramFetcher(cfg)
    calls = 0

    def fake_fetch_feed(_account: str):
        nonlocal calls
        calls += 1
        if calls in (1, 2, 4):
            raise InstagramDiscoveryUnavailable("未配置有效登录态；匿名主页触发登录墙")
        return []

    monkeypatch.setattr(fetcher, "_fetch_feed", fake_fetch_feed)

    with _capture_social_logs(logging.WARNING) as records:
        fetcher._fetch_account("demo_user")  # 1st fail -> WARN
        fetcher._fetch_account("demo_user")  # repeat same reason -> DEBUG only
        fetcher._fetch_account("demo_user")  # success -> resets state
        fetcher._fetch_account("demo_user")  # fail after recovery -> WARN again

    warn_hits = [
        r for r in records
        if r.levelno == logging.WARNING and "Feed 未检查" in r.getMessage()
    ]
    assert len(warn_hits) == 2


def test_instagram_no_session_ssr_oscillating_reasons_are_throttled(monkeypatch):
    from src.social import ig_safety

    cfg = {
        "platforms": {
            "instagram": {
                "enabled": True,
                "include_feed": True,
                "include_stories": False,
                "accounts": ["demo_user"],
                "safety": {"enabled": False},
            }
        }
    }
    monkeypatch.setattr(ig_safety, "get_guard", lambda: ig_safety.IgSafety())
    fetcher = InstagramFetcher(cfg)
    reasons = [
        "未配置有效登录态；匿名主页触发登录墙",
        "未配置有效登录态；匿名主页发现源被限流 (HTTP 429)，已自动退避",
        "未配置有效登录态；匿名主页发现源暂不可用，未进行 Feed 检查",
        "OK",
        "未配置有效登录态；匿名主页触发登录墙",
    ]
    idx = 0

    def fake_fetch_feed(_account: str):
        nonlocal idx
        current = reasons[idx]
        idx += 1
        if current == "OK":
            return []
        raise InstagramDiscoveryUnavailable(current)

    monkeypatch.setattr(fetcher, "_fetch_feed", fake_fetch_feed)

    with _capture_social_logs(logging.WARNING) as records:
        for _ in reasons:
            fetcher._fetch_account("demo_user")

    warn_hits = [
        r for r in records
        if r.levelno == logging.WARNING and "Feed 未检查" in r.getMessage()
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


def _ensure_test_delivery_conn(db_file: Path):
    import sqlite3

    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """CREATE TABLE IF NOT EXISTS delivered_routes (
           group_type TEXT NOT NULL, member_id TEXT NOT NULL, message_id TEXT NOT NULL,
           route_id TEXT NOT NULL, delivered_at REAL NOT NULL,
           PRIMARY KEY (group_type, member_id, message_id, route_id))"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS delivery_pending_routes (
           group_type TEXT NOT NULL, member_id TEXT NOT NULL, message_id TEXT NOT NULL,
           route_id TEXT NOT NULL, message_time TEXT, last_error TEXT,
           attempts INTEGER NOT NULL DEFAULT 0, first_seen_at REAL NOT NULL,
           updated_at REAL NOT NULL, route_state TEXT NOT NULL DEFAULT 'pending',
           PRIMARY KEY (group_type, member_id, message_id, route_id))"""
    )
    conn.commit()
    return conn


@pytest.mark.asyncio
async def test_qq_official_presubmit_token_failure_stays_pending_and_post_timeout_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src import archive, delivery_state, notifier
    from src.platforms.qq_official import QQOfficialBot

    db_file = tmp_path / "archive.db"
    conn = _ensure_test_delivery_conn(db_file)
    monkeypatch.setattr(archive, "init_db", lambda: conn)
    delivery_state._conn()

    bot = QQOfficialBot(
        name="official_bot4",
        app_id="1905000000",
        client_secret="secret",
        target_openid="user1",
        group_openid="grp1",
    )

    try:
        # Case 1: ensure_access_token fails before any /messages POST -> not_submitted (pending, NOT held)
        async def fail_token():
            return False

        monkeypatch.setattr(bot, "ensure_access_token", fail_token)
        attempt1 = await notifier._run_member_delivery_with_intent(
            ("hinatazaka46", "83", "492867", "2026-12-28T23:26:23Z"),
            "official",
            "official:official_bot4:group",
            "official_bot4",
            "grp1",
            lambda: bot.send_message_chain_to_group("grp1", {"m_name": "test"}, [{"type": "text", "data": {"text": "hi"}}]),
        )
        assert attempt1.ok is False
        assert attempt1.error_code != "delivery_unconfirmed"
        assert attempt1.error_code != "delivery_held"
        row1 = conn.execute(
            "SELECT route_state, last_error FROM delivery_pending_routes WHERE message_id='492867'"
        ).fetchone()
        assert row1 == ("pending", None)
        assert delivery_state.held_member_routes("hinatazaka46", "83") == set()

        # Case 2: ensure_access_token succeeds, /messages POST raises ReadTimeout -> unconfirmed (held)
        async def ok_token():
            bot._access_token = "tok"
            bot._token_expire_at = 9999999999.0
            return True

        async def timeout_post(*_a, **_kw):
            raise httpx.ReadTimeout("timed out")

        async def no_wait():
            return None

        monkeypatch.setattr(bot, "ensure_access_token", ok_token)
        monkeypatch.setattr(bot, "_safe_post", timeout_post)
        monkeypatch.setattr(bot, "_wait_rate_limit", no_wait)

        attempt2 = await notifier._run_member_delivery_with_intent(
            ("hinatazaka46", "83", "492867", "2026-12-28T23:26:23Z"),
            "official",
            "official:official_bot4:group",
            "official_bot4",
            "grp1",
            lambda: bot.send_message_chain_to_group("grp1", {"m_name": "test"}, [{"type": "text", "data": {"text": "hi"}}]),
        )
        assert attempt2.ok is False
        assert attempt2.error_code == "delivery_unconfirmed"
        row2 = conn.execute(
            "SELECT route_state, last_error FROM delivery_pending_routes WHERE message_id='492867'"
        ).fetchone()
        assert row2 == ("held", "delivery_unconfirmed")
        assert delivery_state.held_member_routes("hinatazaka46", "83") == {"official:official_bot4:group"}
    finally:
        conn.close()


def test_delivery_held_report_and_qq_openid_disconnect_throttling(monkeypatch: pytest.MonkeyPatch):
    from src import notifier, qq_openid

    logged: list[tuple[str, bool, bool]] = []

    def capture(msg: str, *, is_error: bool = False, is_debug: bool = False, **_kw):
        logged.append((msg, is_error, is_debug))

    monkeypatch.setattr(notifier, "log_all", capture)
    monkeypatch.setattr(notifier, "_HELD_REPORT_LOG_AT", {})

    held_attempt = notifier.DeliveryAttempt(
        "official", "official:official_bot4:group", "official_bot4", "grp", False, "delivery_held"
    )
    report = notifier.DeliveryReport(attempts=(held_attempt,), matched_route_ids=("official:official_bot4:group",))

    notifier._record_delivery_report("成员消息 | 测试", report)
    notifier._record_delivery_report("成员消息 | 测试", report)
    assert len(logged) == 2
    assert logged[0][1] is True   # 1st held -> ERROR
    assert logged[1][1] is False and logged[1][2] is True  # repeat -> DEBUG

    ladder = [n for n in range(1, 31) if qq_openid._should_log_listener_disconnect(n)]
    assert ladder == [1, 3, 6, 12, 24]


# Keep httpx import referenced for pyright clarity in mock-based tests
_ = httpx.HTTPError
