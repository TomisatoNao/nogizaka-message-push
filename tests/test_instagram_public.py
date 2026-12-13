"""Regression tests for Instagram anonymous public-post handling."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from src.social import ig_session
from src.social.downloader import MediaDownloader
from src.social.instagram_embed import _extract_page_data
from src.social.models import MediaItem, Post
from src.social.single_fetcher import InstagramAuthRequired, SocialUrlParser
from src.social.fetchers.instagram_fetcher import (
    InstagramDiscoveryUnavailable,
    InstagramFetcher,
    _safe_feed_reason,
)
from src.social.store import SocialStore


def test_public_post_uses_embed_after_private_api_rejection(monkeypatch, caplog):
    # Keep the regression deterministic in CI, where no local SQLite session
    # exists.  This case specifically verifies the private-API rejection
    # fallback, so provide the session that makes that branch reachable.
    monkeypatch.setattr(ig_session, "resolve_cookies", lambda *args: {"sessionid": "session"})
    parser = SocialUrlParser({"platforms": {"instagram": {}}})
    expected = Post(
        platform="instagram",
        post_id="DbNlqsAFPDm",
        author="public_user",
        media=[MediaItem(type="image", url="https://scontent.cdninstagram.com/a.jpg")],
        extra={"source": "public_embed", "auth": "anonymous"},
    )

    def rejected(_shortcode, _url):
        raise InstagramAuthRequired("HTTP 403")

    monkeypatch.setattr(parser, "_parse_instagram_api", rejected)
    monkeypatch.setattr(parser, "_parse_instagram_embed", lambda _url: expected)
    caplog.set_level(logging.DEBUG, logger="collink")

    result = parser.parse("https://www.instagram.com/p/DbNlqsAFPDm/?img_index=1")

    assert result is expected
    assert "转公开 Embed" in caplog.text


def test_story_without_session_does_not_fall_back_to_ytdlp(monkeypatch):
    parser = SocialUrlParser()
    monkeypatch.setattr(ig_session, "resolve_cookies", lambda *args: {})

    def should_not_run(*_args, **_kwargs):
        raise AssertionError("匿名 Story 不应调用后续解析器")

    monkeypatch.setattr(parser, "_parse_instagram_story", should_not_run)
    monkeypatch.setattr(parser, "_extract_with_ytdlp", should_not_run)

    with pytest.raises(InstagramAuthRequired, match="需要有效登录 Cookies"):
        parser.parse("https://www.instagram.com/stories/example_user/123/")


def test_story_api_failure_is_reported_as_auth_boundary(monkeypatch):
    parser = SocialUrlParser()
    monkeypatch.setattr(ig_session, "resolve_cookies", lambda *args: {"sessionid": "session"})
    monkeypatch.setattr(
        parser,
        "_parse_instagram_story",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("HTTP 403")),
    )

    with pytest.raises(RuntimeError, match="Story 官方接口暂时失败"):
        parser.parse("https://www.instagram.com/stories/example_user/123/")


def test_temp_cookie_file_is_netscape_and_removed(tmp_path: Path):
    cookies = {"sessionid": "sid", "csrftoken": "csrf"}
    with ig_session.temporary_cookie_file(cookies) as path:
        cookie_path = Path(path)
        assert cookie_path.exists()
        lines = cookie_path.read_text(encoding="utf-8").splitlines()
        assert lines[0] == "# Netscape HTTP Cookie File"
        assert any(line.endswith("\tsessionid\tsid") for line in lines[1:])
    assert not cookie_path.exists()


def test_ytdlp_options_never_use_raw_cookie_header(monkeypatch):
    monkeypatch.setattr(ig_session, "resolve_cookies", lambda *args: {"sessionid": "sid"})
    downloader = MediaDownloader({})
    opts = downloader.base_ydl_opts({"_platform": "instagram"})

    assert "Cookie" not in opts.get("http_headers", {})
    temp = opts.get("_collink_temp_cookiefile")
    assert temp and Path(temp).exists()
    downloader._take_temp_cookiefile(opts)
    ig_session.remove_temp_cookie_file(temp)
    assert not Path(temp).exists()


class _FakeLocator:
    def __init__(self, values, attrs=None):
        self.values = values
        self.attrs = attrs or {}

    def evaluate_all(self, _script):
        return self.values

    @property
    def first(self):
        return self

    def count(self):
        return 1 if self.attrs else len(self.values)

    def get_attribute(self, name):
        return self.attrs.get(name, "")


class _FakePage:
    def __init__(self):
        self.locators = {
            "img": _FakeLocator([
                {
                    "src": "https://scontent.cdninstagram.com/avatar.jpg?s100x100",
                    "srcset": "",
                    "alt": "public_user",
                    "className": "",
                    "width": 100,
                    "height": 100,
                },
                {
                    "src": "https://scontent.cdninstagram.com/low.jpg",
                    "srcset": "https://scontent.cdninstagram.com/low.jpg 640w, https://scontent.cdninstagram.com/high.jpg 1440w",
                    "alt": "public photo",
                    "className": "EmbeddedMediaImage",
                    "width": 1440,
                    "height": 1000,
                },
                {
                    "src": "https://scontent.cdninstagram.com/thumb.jpg?s150x150",
                    "srcset": "",
                    "alt": "",
                    "className": "",
                    "width": 150,
                    "height": 150,
                }
            ]),
            "video": _FakeLocator([]),
            "a": _FakeLocator([
                {"href": "https://www.instagram.com/public_user/", "text": "Public User"}
            ]),
            'meta[property="og:image"]': _FakeLocator([], {"content": ""}),
            'meta[name="twitter:image"]': _FakeLocator([], {"content": ""}),
            'meta[property="og:description"]': _FakeLocator([], {"content": "A public caption"}),
            'meta[name="description"]': _FakeLocator([], {"content": ""}),
            'meta[property="article:published_time"]': _FakeLocator([], {"content": "2026-09-02T10:00:00+00:00"}),
        }

    def locator(self, selector):
        return self.locators[selector]


def test_embed_dom_extraction_prefers_largest_cdn_image():
    media, author, username, caption, timestamp = _extract_page_data(_FakePage(), max_media=20)

    assert len(media) == 1
    assert media[0].url.endswith("/high.jpg")
    assert media[0].type == "image"
    assert author == "Public User"
    assert username == "public_user"
    assert caption == "A public caption"
    assert timestamp == "2026-09-02 10:00:00"


class _FeedDownloader:
    def extract_info(self, *_args, **_kwargs):
        return None

    def download_many(self, tasks, referer=""):
        paths = []
        for _url, target in tasks:
            path = Path(target)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fake-image")
            paths.append(str(path))
        return paths

    def download_via_ytdlp(self, *_args, **_kwargs):
        return []


def test_scheduled_feed_uses_embed_when_detail_extraction_fails(tmp_path, monkeypatch):
    config = {
        "platforms": {
            "instagram": {
                "enabled": True,
                "accounts": ["public_user"],
                "download_dir": str(tmp_path / "media"),
            }
        }
    }
    expected = Post(
        platform="instagram",
        post_id="shortcode",
        author="Public User",
        text="caption",
        media=[MediaItem(type="image", url="https://scontent.cdninstagram.com/photo.jpg")],
        timestamp="2026-09-02 10:00:00",
    )
    monkeypatch.setattr(
        "src.social.instagram_embed.fetch_public_post",
        lambda *_args, **_kwargs: expected,
    )
    fetcher = InstagramFetcher(
        config,
        SocialStore(str(tmp_path / "social.db")),
        _FeedDownloader(),
    )

    post = fetcher._build_feed_post(
        "public_user",
        {"id": "shortcode", "url": "https://www.instagram.com/p/shortcode/", "kind": "post"},
    )

    assert post is not None
    assert post.text == "caption"
    assert len(post.media) == 1
    assert post.media[0].local_path and Path(post.media[0].local_path).exists()


def test_feed_direct_media_skips_redundant_ytdlp_probe(tmp_path: Path, monkeypatch):
    config = {"platforms": {"instagram": {
        "enabled": True, "accounts": ["public_user"],
        "download_dir": str(tmp_path / "media"),
    }}}
    downloader = _FeedDownloader()
    downloader.extract_info = lambda *_args, **_kwargs: (
        _ for _ in ()).throw(AssertionError("Feed 已有媒体时不应逐帖解析"))
    fetcher = InstagramFetcher(config, SocialStore(str(tmp_path / "social.db")), downloader)
    monkeypatch.setattr(
        "src.social.instagram_embed.fetch_public_post",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("不应启动 Embed")),
    )

    post = fetcher._build_feed_post("public_user", {
        "id": "shortcode", "url": "https://www.instagram.com/p/shortcode/",
        "timestamp": 1788300000, "title": "caption", "kind": "post",
        "media": [{"type": "image", "url": "https://scontent.cdninstagram.com/photo.jpg"}],
    })

    assert post is not None
    assert post.text == "caption"
    assert len(post.media) == 1


def test_instagram_anonymous_429_graceful_handling(tmp_path: Path):
    from src.social.ig_safety import get_guard
    guard = get_guard()
    guard.reset()

    config = {
        "platforms": {
            "instagram": {
                "safety": {"failure_threshold": 3, "rate_limit_cooldown_seconds": 600}
            }
        }
    }

    # 1. 验证匿名模式（has_session=False）遇到 429 时，立即触发静默退避（返回 True），不需要连撞 3 次
    triggered = guard.record_failure(config, 429, has_session=False)
    assert triggered is True
    assert guard.status(config)["blocked"] is True
    assert "匿名限流" in guard._block_reason

    guard.reset()

    # 2. 验证有会话模式（has_session=True）遇到 429 时，仍需达到阈值 (3 次)
    assert guard.record_failure(config, 429, has_session=True) is False
    assert guard.record_failure(config, 429, has_session=True) is False
    assert guard.record_failure(config, 429, has_session=True) is True
    assert guard.status(config)["blocked"] is True


def test_monitor_reloads_cookie_session_after_webui_update(tmp_path: Path, monkeypatch):
    """WebUI 保存 Cookies 后，常驻监控线程不能继续使用旧 sessionid。"""
    config = {
        "platforms": {
            "instagram": {
                "enabled": True,
                "accounts": ["public_user"],
                "download_dir": str(tmp_path / "media"),
            }
        }
    }
    fetcher = InstagramFetcher(
        config,
        SocialStore(str(tmp_path / "social.db")),
        _FeedDownloader(),
    )

    versions = iter([("sqlite", 1.0), ("sqlite", 2.0)])
    cookies = iter([
        {"sessionid": "old-session", "csrftoken": "old-csrf"},
        {"sessionid": "new-session", "csrftoken": "new-csrf"},
    ])
    monkeypatch.setattr(ig_session, "cookie_store_version", lambda *_args: next(versions))
    monkeypatch.setattr(ig_session, "read_cookie_file", lambda *_args: next(cookies))

    fetcher._warm_session()
    assert fetcher._session.cookies.get("sessionid") == "old-session"
    assert fetcher._session.headers["X-CSRFToken"] == "old-csrf"

    # 模拟管理端重新粘贴 Cookies 后的第二轮监控。
    fetcher._warm_session()
    assert fetcher._session.cookies.get("sessionid") == "new-session"
    assert fetcher._session.headers["X-CSRFToken"] == "new-csrf"


def test_invalid_cookie_source_reports_discovery_unavailable(tmp_path: Path, monkeypatch):
    """An invalid session must not turn broken anonymous discovery into a false empty scan."""
    from src.social.ig_safety import get_guard

    get_guard().reset()
    config = {
        "platforms": {
            "instagram": {
                "enabled": True,
                "accounts": ["public_user"],
                "cookies_file": str(tmp_path / "missing.cookies.txt"),
                "safety": {"quiet_hours": [0, 0], "max_requests_per_hour": 100000},
                "download_dir": str(tmp_path / "media"),
            }
        }
    }
    fetcher = InstagramFetcher(
        config,
        SocialStore(str(tmp_path / "social.db")),
        _FeedDownloader(),
    )
    fetcher._warm_session = lambda: setattr(fetcher, "_warmed", True)
    monkeypatch.setattr(ig_session, "read_cookie_file", lambda *_args: {})
    monkeypatch.setattr(ig_session, "resolve_cookies", lambda *_args: {})
    monkeypatch.setattr(ig_session, "cookie_store_version", lambda *_args: ("sqlite", 0.0))
    monkeypatch.setattr(
        fetcher,
        "_api_feed_entries",
        lambda *_args: (_ for _ in ()).throw(AssertionError("匿名 Feed 不应调用登录态 API")),
    )
    fetcher._dl.extract_info = lambda *_args, **_kwargs: (
        _ for _ in ()).throw(AssertionError("不应再轮询 yt-dlp 用户主页"))
    shell_resp = type("Resp", (), {"status_code": 200, "url": "https://www.instagram.com/public_user/", "text": "<html><body>shell</body></html>"})()
    monkeypatch.setattr(fetcher._session, "get", lambda *_args, **_kwargs: shell_resp)

    try:
        with pytest.raises(InstagramDiscoveryUnavailable, match="匿名主页发现源暂不可用"):
            fetcher._list_feed_entries("public_user")
    finally:
        get_guard().reset()


def test_anonymous_session_setup_does_not_preheat_instagram(tmp_path: Path, monkeypatch):
    config = {"platforms": {"instagram": {
        "enabled": True, "accounts": ["public_user"],
        "download_dir": str(tmp_path / "media"),
    }}}
    fetcher = InstagramFetcher(config, SocialStore(str(tmp_path / "social.db")), _FeedDownloader())
    monkeypatch.setattr(ig_session, "read_cookie_file", lambda *_args: {})
    monkeypatch.setattr(ig_session, "cookie_store_version", lambda: ("sqlite", 0))
    fetcher._session.get = lambda *_args, **_kwargs: (
        _ for _ in ()).throw(AssertionError("无登录态不应请求 Instagram 主页"))

    fetcher._warm_session()

    assert fetcher._warmed is True
    assert not fetcher._session.cookies.get("sessionid")


def test_feed_runtime_status_distinguishes_failed_and_empty_scan(tmp_path: Path):
    from src.social.ig_safety import get_guard
    get_guard().reset()
    config = {"platforms": {"instagram": {
        "enabled": True, "accounts": ["public_user"], "include_stories": False,
        # This status-only test should not depend on the wall clock's quiet-hours window.
        "safety": {"quiet_hours": [0, 0], "max_requests_per_hour": 100000},
        "download_dir": str(tmp_path / "media"),
    }}}
    fetcher = InstagramFetcher(config, SocialStore(str(tmp_path / "social.db")), _FeedDownloader())
    fetcher._warm_session = lambda: None
    fetcher._list_feed_entries = lambda _account: (_ for _ in ()).throw(
        InstagramDiscoveryUnavailable("no discovery source"))

    assert fetcher._fetch_account("public_user") == []
    failed = fetcher.discovery_status()["public_user"]
    assert failed["state"] == "unavailable"
    assert failed["last_success_at"] is None
    assert failed["consecutive_failures"] == 1

    fetcher._list_feed_entries = lambda _account: []
    assert fetcher._fetch_account("public_user") == []
    checked = fetcher.discovery_status()["public_user"]
    assert checked["state"] == "ok"
    assert checked["last_success_at"] is not None
    assert checked["consecutive_failures"] == 0
    get_guard().reset()


def test_logged_in_discovery_failure_does_not_fall_back_to_anonymous(tmp_path: Path):
    config = {"platforms": {"instagram": {
        "enabled": True, "accounts": ["public_user"],
        "download_dir": str(tmp_path / "media"),
    }}}
    fetcher = InstagramFetcher(config, SocialStore(str(tmp_path / "social.db")), _FeedDownloader())
    fetcher._warm_session = lambda: None
    fetcher._session.cookies.set("sessionid", "test-session")
    fetcher._api_feed_entries = lambda _account: (_ for _ in ()).throw(RuntimeError("feed HTTP 429"))
    fetcher._dl.extract_info = lambda *_args, **_kwargs: (
        _ for _ in ()).throw(AssertionError("不应回退到用户主页提取器"))

    with pytest.raises(RuntimeError, match="429"):
        fetcher._list_feed_entries("public_user")


def test_feed_status_reason_never_exposes_proxy_credentials():
    error = RuntimeError("Proxy failed at https://user:secret@proxy.example/")
    assert _safe_feed_reason(error) == "RuntimeError"
    assert _safe_feed_reason(RuntimeError("feed/username HTTP 429")) == "Feed 接口 HTTP 429"


def test_instagram_embed_decodes_snowflake_timestamp_and_context_gql_caption():
    """匿名 Embed 缺少 taken_at_timestamp 与 og:description 时，自动从 contextJSON 与 Snowflake ID 还原真实文案与发帖时间。"""
    import json
    from src.social.instagram_embed import _timestamp_from_shortcode, _timestamp_from_media_id

    # 已知实测帖子：DfUB_I_Nr93 真实发帖时间 2026-11-04 17:30:06 JST（Snowflake 解码误差 <1s）
    assert _timestamp_from_shortcode("DfUB_I_Nr93") == "2026-11-04 17:30:05 JST"
    assert _timestamp_from_media_id("4047657529405097644") == "2026-12-08 23:00:00 JST"
    assert _timestamp_from_shortcode("DgsKxPcoEas") == "2026-12-08 23:00:00 JST"
    # 超长自定义/私密码不误解码
    assert _timestamp_from_shortcode("too_long_custom_shortcode_1234") == ""

    gql_payload = {
        "gql_data": {
            "shortcode_media": {
                "id": "4047657529405097644",
                "shortcode": "DgsKxPcoEas",
                "display_url": "https://scontent.cdninstagram.com/v/p1.jpg",
                "edge_media_to_caption": {
                    "edges": [{"node": {"text": "デジタル写真集『春待ち交差点』オフショット🌸"}}]
                },
                "owner": {
                    "username": "chiharu_okr",
                    "full_name": "千春 Chiharu",
                    "profile_pic_url": "https://scontent.cdninstagram.com/v/avatar.jpg",
                },
            }
        }
    }
    encoded_ctx = json.dumps(json.dumps(gql_payload, ensure_ascii=False))
    script_text = f'window.__data = {{"contextJSON":{encoded_ctx}}};'

    class _EmbedContextPage:
        def __init__(self):
            self.locators = {
                "img": _FakeLocator([]),
                "video": _FakeLocator([]),
                "a": _FakeLocator([]),
                "script": _FakeLocator([script_text]),
                'meta[property="og:image"]': _FakeLocator([], {"content": ""}),
                'meta[name="twitter:image"]': _FakeLocator([], {"content": ""}),
                'meta[property="og:description"]': _FakeLocator([], {"content": ""}),
                'meta[name="description"]': _FakeLocator([], {"content": ""}),
                "time[datetime]": _FakeLocator([], {"datetime": ""}),
                'meta[property="article:published_time"]': _FakeLocator([], {"content": ""}),
                'meta[itemprop="datePublished"]': _FakeLocator([], {"content": ""}),
                'meta[property="og:updated_time"]': _FakeLocator([], {"content": ""}),
                'meta[name="twitter:timestamp"]': _FakeLocator([], {"content": ""}),
            }

        def locator(self, selector):
            return self.locators[selector]

    extra_meta: dict[str, str] = {}
    media, author, username, caption, timestamp = _extract_page_data(
        _EmbedContextPage(), max_media=20, shortcode="DgsKxPcoEas", extra_meta=extra_meta
    )
    assert len(media) == 1
    assert author == "千春 Chiharu"
    assert username == "chiharu_okr"
    assert caption == "デジタル写真集『春待ち交差点』オフショット🌸"
    assert timestamp == "2026-12-08 23:00:00 JST"
    assert extra_meta["avatar_url"] == "https://scontent.cdninstagram.com/v/avatar.jpg"


def test_clean_social_url_strips_rotating_instagram_tracking_params():
    from src.social.formatter import clean_social_url

    assert (
        clean_social_url("https://www.instagram.com/p/DgsKxPcoEas/?dmpr=NTc4MTIwNjQ2YQ%3D%3D&utm_source=ig")
        == "https://www.instagram.com/p/DgsKxPcoEas/"
    )
    assert (
        clean_social_url("https://www.instagram.com/p/DgsKxPcoEas/?img_index=3&dmpr=xyz")
        == "https://www.instagram.com/p/DgsKxPcoEas/?img_index=3"
    )


def test_instagram_reel_embed_cover_only_upgrades_to_ytdlp_video(monkeypatch):
    """Reel 公开 Embed 仅返回封面图时，自动转由 yt-dlp 提取真实视频并合并元数据。"""
    from src.social.models import MediaItem, Post

    parser = SocialUrlParser({})
    monkeypatch.setattr(parser, "_instagram_cookies", lambda: {})

    cover_post = Post(
        platform="instagram",
        post_id="DgsJNfyJh5A",
        author="@_minamiii_26",
        text="🎄💫",
        media=[MediaItem(type="image", url="https://scontent.cdninstagram.com/cover.jpg")],
        timestamp="2026-12-08 22:46:23 JST",
        extra={"url": "https://www.instagram.com/reel/DgsJNfyJh5A/", "username": "_minamiii_26", "kind": "reel", "is_video": True},
    )
    video_post = Post(
        platform="instagram",
        post_id="DgsJNfyJh5A",
        author="星野みなみ",
        text="",
        media=[MediaItem(type="video", url="https://scontent.cdninstagram.com/video.mp4")],
        timestamp="2026-12-08 22:47:59 JST",
        extra={"url": "https://www.instagram.com/reel/DgsJNfyJh5A/", "username": "_minamiii_26", "kind": "reel"},
    )
    monkeypatch.setattr(parser, "_parse_instagram_embed", lambda _url: cover_post)
    monkeypatch.setattr(parser, "_extract_with_ytdlp", lambda *_args, **_kw: video_post)

    result = parser.parse("https://www.instagram.com/reel/DgsJNfyJh5A/")
    assert len(result.media) == 1
    assert result.media[0].type == "video"
    assert result.author == "星野みなみ"
    assert result.text == "🎄💫"  # 从 Embed 合并补齐

    # 当 yt-dlp 异常时优雅回退到 Embed 封面图
    monkeypatch.setattr(
        parser,
        "_extract_with_ytdlp",
        lambda *_args, **_kw: (_ for _ in ()).throw(RuntimeError("yt-dlp blocked")),
    )
    fallback = parser.parse("https://www.instagram.com/reel/DgsJNfyJh5A/")
    assert len(fallback.media) == 1
    assert fallback.media[0].type == "image"


def test_card_renderer_display_name_and_underscore_avatar_initial():
    from src.social.card_renderer import build_social_card_html
    from src.social.models import MediaItem, Post

    p1 = Post(
        platform="instagram",
        post_id="DgsJNfyJh5A",
        author="星野みなみ",
        text="🎄💫",
        media=[MediaItem(type="video", url="https://cdn/v.mp4")],
        timestamp="2026-12-08 22:47:59 JST",
        extra={"username": "_minamiii_26", "kind": "reel", "url": "https://www.instagram.com/reel/DgsJNfyJh5A/"},
    )
    html1 = build_social_card_html(p1)
    assert '<span class="display-name">星野みなみ</span>' in html1
    assert '<span class="handle">@_minamiii_26</span>' in html1
    assert '<div class="avatar">星</div>' in html1

    p2 = Post(
        platform="instagram",
        post_id="DgsJNfyJh5A",
        author="@_minamiii_26",
        text="🎄💫",
        media=[MediaItem(type="video", url="https://cdn/v.mp4")],
        timestamp="2026-12-08 22:47:59 JST",
        extra={"url": "https://www.instagram.com/reel/DgsJNfyJh5A/"},
    )
    html2 = build_social_card_html(p2)
    assert '<div class="avatar">M</div>' in html2


def test_anonymous_ssr_discovers_feed_entries_with_snowflake_timestamps(
    tmp_path: Path, monkeypatch
):
    import json
    from src.social.ig_safety import get_guard

    get_guard().reset()
    config = {
        "platforms": {
            "instagram": {
                "enabled": True,
                "accounts": ["nao.tomisato_official"],
                "safety": {"quiet_hours": [0, 0], "max_requests_per_hour": 100000},
                "download_dir": str(tmp_path / "media"),
            }
        }
    }
    fetcher = InstagramFetcher(config, SocialStore(str(tmp_path / "social.db")), _FeedDownloader())
    monkeypatch.setattr(ig_session, "read_cookie_file", lambda *_args: {})
    monkeypatch.setattr(ig_session, "resolve_cookies", lambda *_args: {})
    monkeypatch.setattr(ig_session, "cookie_store_version", lambda *_args: ("sqlite", 0.0))
    monkeypatch.setattr(
        fetcher,
        "_api_feed_entries",
        lambda *_args: (_ for _ in ()).throw(AssertionError("匿名 SSR 不应调用登录态 API")),
    )
    fetcher._dl.extract_info = lambda *_args, **_kwargs: (
        _ for _ in ()).throw(AssertionError("发现阶段不应调用 yt-dlp"))

    ssr_payload = {
        "require": [[{
            "polaris_ordered_timeline_connection": {
                "edges": [
                    {
                        "node": {
                            "code": "DfUB_I_Nr93",
                            "pk": "3758000000000000000",
                            "media_type": 1,
                            "caption": {"text": "pinned old post"},
                        }
                    },
                    {
                        "node": {
                            "code": "Dg4Ol9_GysW",
                            "pk": "4047657529405097644",
                            "media_type": 8,
                            "carousel_media_count": 6,
                            "caption": {"text": "carousel caption"},
                        }
                    },
                    {
                        "node": {
                            "code": "Dg2Ko39z4l_",
                            "pk": "4047657529405097644",
                            "media_type": 2,
                            "product_type": "clips",
                            "caption": {"text": "reel caption"},
                        }
                    },
                ]
            }
        }]]
    }
    html = (
        '<html><head></head><body>'
        f'<script type="application/json">{json.dumps(ssr_payload)}</script>'
        "</body></html>"
    )
    resp = type("Resp", (), {
        "status_code": 200,
        "url": "https://www.instagram.com/nao.tomisato_official/",
        "text": html,
    })()
    monkeypatch.setattr(fetcher._session, "get", lambda *_args, **_kwargs: resp)

    try:
        entries = fetcher._list_feed_entries("nao.tomisato_official")
        assert len(entries) == 3
        assert entries[0]["id"] == "DfUB_I_Nr93"
        assert entries[0]["kind"] == "post"
        assert entries[0]["url"] == "https://www.instagram.com/p/DfUB_I_Nr93/"
        assert entries[0]["timestamp"] > 0
        assert entries[1]["kind"] == "carousel"
        assert entries[1]["source"] == "anonymous_ssr"
        assert entries[2]["kind"] == "reel"
        assert entries[2]["url"] == "https://www.instagram.com/reel/Dg2Ko39z4l_/"
    finally:
        get_guard().reset()


def test_anonymous_ssr_429_triggers_safety_cooldown_and_raises_unavailable(
    tmp_path: Path, monkeypatch
):
    from src.social.ig_safety import get_guard

    get_guard().reset()
    config = {
        "platforms": {
            "instagram": {
                "enabled": True,
                "accounts": ["public_user"],
                "safety": {
                    "quiet_hours": [0, 0],
                    "max_requests_per_hour": 100000,
                    "rate_limit_cooldown_seconds": 600,
                },
                "download_dir": str(tmp_path / "media"),
            }
        }
    }
    fetcher = InstagramFetcher(config, SocialStore(str(tmp_path / "social.db")), _FeedDownloader())
    monkeypatch.setattr(ig_session, "read_cookie_file", lambda *_args: {})
    monkeypatch.setattr(ig_session, "resolve_cookies", lambda *_args: {})
    monkeypatch.setattr(ig_session, "cookie_store_version", lambda *_args: ("sqlite", 0.0))
    resp_429 = type("Resp", (), {"status_code": 429, "url": "https://www.instagram.com/public_user/", "text": ""})()
    monkeypatch.setattr(fetcher._session, "get", lambda *_args, **_kwargs: resp_429)

    try:
        with pytest.raises(InstagramDiscoveryUnavailable, match="429"):
            fetcher._list_feed_entries("public_user")
        assert get_guard().status(config)["blocked"] is True
    finally:
        get_guard().reset()


def test_anonymous_ssr_can_be_disabled_via_config(tmp_path: Path, monkeypatch):
    config = {
        "platforms": {
            "instagram": {
                "enabled": True,
                "accounts": ["public_user"],
                "anonymous_ssr_enabled": False,
                "download_dir": str(tmp_path / "media"),
            }
        }
    }
    fetcher = InstagramFetcher(config, SocialStore(str(tmp_path / "social.db")), _FeedDownloader())
    monkeypatch.setattr(ig_session, "read_cookie_file", lambda *_args: {})
    monkeypatch.setattr(ig_session, "resolve_cookies", lambda *_args: {})
    monkeypatch.setattr(ig_session, "cookie_store_version", lambda *_args: ("sqlite", 0.0))
    monkeypatch.setattr(
        fetcher._session,
        "get",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("禁用 SSR 时不应请求主页")),
    )

    with pytest.raises(InstagramDiscoveryUnavailable, match="匿名主页发现源暂不可用"):
        fetcher._list_feed_entries("public_user")


def test_build_feed_post_parses_embed_jst_timestamp_and_skips_ytdlp_for_anonymous_carousel(
    tmp_path: Path, monkeypatch
):
    config = {
        "platforms": {
            "instagram": {
                "enabled": True,
                "accounts": ["kaede_sato.official"],
                "download_dir": str(tmp_path / "media"),
            }
        }
    }
    downloader = _FeedDownloader()
    downloader.extract_info = lambda *_args, **_kwargs: (
        _ for _ in ()).throw(AssertionError("匿名轮播帖子 Embed 成功时不应再调用 yt-dlp"))
    fetcher = InstagramFetcher(config, SocialStore(str(tmp_path / "social.db")), downloader)
    monkeypatch.setattr(ig_session, "read_cookie_file", lambda *_args: {})
    monkeypatch.setattr(ig_session, "resolve_cookies", lambda *_args: {})
    monkeypatch.setattr(ig_session, "cookie_store_version", lambda *_args: ("sqlite", 0.0))

    expected = Post(
        platform="instagram",
        post_id="Dg4Ol9_GysW",
        author="kaede_sato.official",
        text="carousel body",
        media=[MediaItem(type="image", url="https://scontent.cdninstagram.com/p1.jpg")],
        timestamp="2026-12-13 15:24:18 JST",
        extra={"username": "kaede_sato.official"},
    )
    monkeypatch.setattr(
        "src.social.instagram_embed.fetch_public_post",
        lambda *_args, **_kwargs: expected,
    )

    post = fetcher._build_feed_post(
        "kaede_sato.official",
        {
            "id": "Dg4Ol9_GysW",
            "url": "https://www.instagram.com/p/Dg4Ol9_GysW/",
            "kind": "carousel",
        },
    )
    assert post is not None
    assert post.timestamp == "2026-12-13 15:24:18 JST"
    assert len(post.media) == 1


def test_ig_session_check_reads_jsonc_proxy_fallback(tmp_path: Path, monkeypatch):
    import sys

    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "config.json").write_text(
        '{\n  // JSONC comment\n  "proxy": "http://127.0.0.1:7890"\n}\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("HTTP_PROXY", raising=False)
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.delenv("ALL_PROXY", raising=False)
    import src.config.config as cfg

    monkeypatch.setattr(cfg, "PROXY", "", raising=False)
    monkeypatch.setattr(cfg, "SOCIAL_CONFIG", {}, raising=False)
    monkeypatch.setitem(sys.modules, "curl_cffi", None)
    monkeypatch.setitem(sys.modules, "curl_cffi.requests", None)

    seen_proxies: list[object] = []

    class _FakeResp:
        status_code = 200
        text = '{"form_data": {"username": "demo_user"}}'

        @staticmethod
        def json():
            return {"form_data": {"username": "demo_user"}}

    def fake_get(*_args, **kwargs):
        seen_proxies.append(kwargs.get("proxy"))
        return _FakeResp()

    monkeypatch.setattr(ig_session.httpx, "get", fake_get)

    res = ig_session.check_session({"sessionid": "12345%3Aabc", "csrftoken": "csrf1"})
    assert res["valid"] is True
    assert res["username"] == "demo_user"
    assert seen_proxies == ["http://127.0.0.1:7890"]
