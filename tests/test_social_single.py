import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.social.single_fetcher import SocialUrlParser, _orig_image, _shortcode_to_media_id, _syndication_token


def test_twitter_utils():
    # Token calculation
    token = _syndication_token("1234567890")
    assert isinstance(token, str) and len(token) > 0

    # Orig image rewrite
    img1 = "https://pbs.twimg.com/media/Gabcdef.jpg"
    assert _orig_image(img1) == "https://pbs.twimg.com/media/Gabcdef?format=jpg&name=orig"

    card_img = "https://pbs.twimg.com/card_img/123/abc.jpg"
    assert _orig_image(card_img) == "https://pbs.twimg.com/card_img/123/abc.jpg?name=large"


def test_instagram_shortcode():
    media_id = _shortcode_to_media_id("B_abcdef")
    assert isinstance(media_id, int)
    assert media_id > 0


def test_social_url_parser_routing():
    parser = SocialUrlParser()

    # Empty URL error
    import pytest
    with pytest.raises(ValueError):
        parser.parse("")

    # Unsupported domain
    with pytest.raises(ValueError):
        parser.parse("https://youtube.com/watch?v=123")


def test_instagram_story_mocked(monkeypatch):
    from unittest.mock import MagicMock
    import httpx
    from src.social import ig_session

    parser = SocialUrlParser()
    # Story is intentionally an authenticated-only path; provide a synthetic
    # session so this API fixture exercises the parser rather than the auth
    # boundary.
    monkeypatch.setattr(ig_session, "resolve_cookies", lambda *args: {"sessionid": "test-session"})

    # Mock user id lookup
    def mock_get(self, url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        if "feed/user/suzuno_mio/username" in url:
            resp.json.return_value = {
                "user": {
                    "pk": 12345678,
                    "username": "suzuno_mio",
                    "full_name": "鈴野美央",
                    "profile_pic_url": "https://ig.cdn/avatar.jpg"
                }
            }
        elif "reels_media" in url:
            resp.json.return_value = {
                "reels": {
                    "12345678": {
                        "items": [
                            {
                                "pk": "3974361302645425079",
                                "media_type": 1,
                                "taken_at": 1700000000,
                                "image_versions2": {
                                    "candidates": [{"url": "https://ig.cdn/img1.jpg", "width": 1080, "height": 1920}]
                                }
                            },
                            {
                                "pk": "3974361302645425080",
                                "media_type": 1,
                                "taken_at": 1700000010,
                                "image_versions2": {
                                    "candidates": [{"url": "https://ig.cdn/img2.jpg", "width": 1080, "height": 1920}]
                                }
                            },
                            {
                                "pk": "3974361302645425081",
                                "media_type": 1,
                                "taken_at": 1700000020,
                                "image_versions2": {
                                    "candidates": [{"url": "https://ig.cdn/img3.jpg", "width": 1080, "height": 1920}]
                                }
                            }
                        ]
                    }
                }
            }
        return resp

    monkeypatch.setattr(httpx.Client, "get", mock_get)
    post = parser.parse("https://www.instagram.com/stories/suzuno_mio/3974361302645425080/")

    assert post.platform == "instagram"
    assert post.author == "鈴野美央"
    assert len(post.media) == 3
    assert all(m.type == "image" for m in post.media)
    assert post.media[0].url == "https://ig.cdn/img1.jpg"
    assert post.media[1].url == "https://ig.cdn/img2.jpg"
    assert post.media[2].url == "https://ig.cdn/img3.jpg"
    assert post.extra.get("story_count") == 3


def test_instagram_post_url_patterns():
    from src.social.instagram_embed import _post_parts, _SHORTCODE_RE
    import re

    # Test _SHORTCODE_RE on various Instagram link formats
    urls = [
        ("https://www.instagram.com/p/Dc56WSAoHrh/", "p", "Dc56WSAoHrh"),
        ("https://www.instagram.com/p/Dc56WSAoHrh/?img_index=5", "p", "Dc56WSAoHrh"),
        ("https://www.instagram.com/miku_osushi/p/Dc56WSAoHrh/?img_index=5", "p", "Dc56WSAoHrh"),
        ("https://www.instagram.com/miku_osushi/reel/Dc56WSAoHrh/", "reel", "Dc56WSAoHrh"),
        ("https://www.instagram.com/reel/Dc56WSAoHrh/", "reel", "Dc56WSAoHrh"),
        ("https://www.instagram.com/share/p/Dc56WSAoHrh/", "p", "Dc56WSAoHrh"),
        ("https://www.instagram.com/share/reel/Dc56WSAoHrh/", "reel", "Dc56WSAoHrh"),
    ]

    for url, exp_kind, exp_code in urls:
        m_re = _SHORTCODE_RE.search(url)
        assert m_re is not None
        assert m_re.group(1).lower() == exp_kind
        assert m_re.group(2) == exp_code

        kind, code, embed_url = _post_parts(url)
        assert kind == exp_kind
        assert code == exp_code
        assert embed_url == f"https://www.instagram.com/{exp_kind}/{exp_code}/embed/captioned/"

        # Also test regex used in single_fetcher
        m = re.search(r"instagram\.com/(?:[a-zA-Z0-9_.]+/)?(?:p|reel|tv)/([^/?#\s]+)", url)
        assert m is not None
        assert m.group(1) == exp_code


def test_parse_x_falls_back_to_fxtwitter_on_syndication_403(monkeypatch):
    from unittest.mock import MagicMock
    import httpx

    parser = SocialUrlParser()
    ytdlp_called = False

    def fake_ytdlp(*args, **kwargs):
        nonlocal ytdlp_called
        ytdlp_called = True
        raise AssertionError("_extract_with_ytdlp should not be called when FxTwitter succeeds")

    def mock_get(self, url, *args, **kwargs):
        resp = MagicMock()
        if "cdn.syndication.twimg.com" in url:
            resp.status_code = 403
            resp.json.return_value = {"error": "Forbidden."}
            return resp
        if "api.fxtwitter.com/tanda_hazuki/status/2134622409634517442" in url:
            resp.status_code = 200
            resp.json.return_value = {
                "code": 200,
                "message": "OK",
                "tweet": {
                    "id": "2134622409634517442",
                    "text": "",
                    "created_at": "Sun Dec 20 12:10:16 +0000 2026",
                    "author": {
                        "name": "反田葉月",
                        "screen_name": "tanda_hazuki",
                        "avatar_url": "https://pbs.twimg.com/profile_images/1/avatar.jpg",
                    },
                    "media": {
                        "all": [
                            {
                                "type": "photo",
                                "url": "https://pbs.twimg.com/media/HZ92on4aAAAmHds.jpg?name=orig",
                                "altText": "photo alt 1",
                            },
                            {
                                "type": "photo",
                                "url": "https://pbs.twimg.com/media/HZ92on4aYAI3E8J.jpg",
                                "alt_text": "photo alt 2",
                            },
                        ]
                    },
                },
            }
            return resp
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(httpx.Client, "get", mock_get)
    monkeypatch.setattr(parser, "_extract_with_ytdlp", fake_ytdlp)

    post = parser.parse("https://x.com/tanda_hazuki/status/2134622409634517442?a=u4agss5zd3WjopsaGQk&s=19")

    assert not ytdlp_called
    assert post.platform == "x"
    assert post.post_id == "2134622409634517442"
    assert post.author == "反田葉月"
    assert post.text == ""
    assert post.timestamp == "Sun Dec 20 12:10:16 +0000 2026"
    assert post.extra["screen_name"] == "tanda_hazuki"
    assert post.extra["avatar_url"] == "https://pbs.twimg.com/profile_images/1/avatar.jpg"
    assert post.extra["url"] == "https://x.com/tanda_hazuki/status/2134622409634517442"
    assert len(post.media) == 2
    assert all(m.type == "image" for m in post.media)
    assert post.media[0].url == "https://pbs.twimg.com/media/HZ92on4aAAAmHds?format=jpg&name=orig"
    assert post.media[0].alt_text == "photo alt 1"
    assert post.media[1].url == "https://pbs.twimg.com/media/HZ92on4aYAI3E8J?format=jpg&name=orig"
    assert post.media[1].alt_text == "photo alt 2"


def test_parse_x_fxtwitter_video_variants_and_thumbnail_fallback(monkeypatch):
    from unittest.mock import MagicMock
    import httpx

    parser = SocialUrlParser()

    def mock_get(self, url, *args, **kwargs):
        if "cdn.syndication.twimg.com" in url:
            raise httpx.ConnectError("TLS failure")
        if "api.fxtwitter.com/i/status/2130904550731391206" in url:
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = {
                "code": 200,
                "tweet": {
                    "id": "2130904550731391206",
                    "text": "video test",
                    "created_at": "Thu Dec 10 05:56:49 +0000 2026",
                    "author": {"name": "Poster", "screen_name": "poster_user"},
                    "media": {
                        "all": [
                            {
                                "type": "video",
                                "url": "https://video.twimg.com/direct.mp4",
                                "thumbnail_url": "https://pbs.twimg.com/amplify_video_thumb/1/img.jpg",
                            },
                            {
                                "type": "gif",
                                "variants": [
                                    {"content_type": "video/mp4", "bitrate": 256000, "url": "https://video.twimg.com/low.mp4"},
                                    {"content_type": "video/mp4", "bitrate": 832000, "url": "https://video.twimg.com/high.mp4"},
                                    {"content_type": "application/x-mpegURL", "url": "https://video.twimg.com/list.m3u8"},
                                ],
                            },
                            {
                                "type": "video",
                                "thumbnail_url": "https://pbs.twimg.com/ext_tw_video_thumb/2/img.jpg",
                            },
                        ]
                    },
                },
            }
            return resp
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(httpx.Client, "get", mock_get)

    post = parser.parse("https://x.com/i/status/2130904550731391206")

    assert post.platform == "x"
    assert post.author == "Poster"
    assert len(post.media) == 3
    assert post.media[0].type == "video"
    assert post.media[0].url == "https://video.twimg.com/direct.mp4"
    assert post.media[1].type == "video"
    assert post.media[1].url == "https://video.twimg.com/high.mp4"
    assert post.media[2].type == "image"
    assert post.media[2].url == "https://pbs.twimg.com/ext_tw_video_thumb/2/img.jpg?name=large"


def test_parse_x_falls_back_to_ytdlp_when_syndication_and_fxtwitter_fail(monkeypatch):
    from unittest.mock import MagicMock
    import httpx
    from src.social.models import Post

    parser = SocialUrlParser()
    called = []
    stub_post = Post(platform="x", post_id="999999", author="Fallback", text="from ytdlp")

    def fake_ytdlp(url, platform, post_id):
        called.append((url, platform, post_id))
        return stub_post

    def mock_get(self, url, *args, **kwargs):
        resp = MagicMock()
        if "cdn.syndication.twimg.com" in url:
            resp.status_code = 403
            return resp
        if "api.fxtwitter.com" in url:
            resp.status_code = 500
            return resp
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(httpx.Client, "get", mock_get)
    monkeypatch.setattr(parser, "_extract_with_ytdlp", fake_ytdlp)

    url = "https://x.com/example/status/999999"
    post = parser.parse(url)

    assert post is stub_post
    assert called == [(url, "x", "999999")]


def test_fxtwitter_url_validation_and_routing(monkeypatch):
    from src.social.models import Post
    from src.social.url_utils import validate_social_url

    url = "https://fxtwitter.com/tanda_hazuki/status/2134622409634517442"
    assert validate_social_url(url) == url

    parser = SocialUrlParser()
    routed = []
    stub_post = Post(platform="x", post_id="2134622409634517442", author="A", text="")

    def fake_parse_x(target_url):
        routed.append(target_url)
        return stub_post

    monkeypatch.setattr(parser, "_parse_x", fake_parse_x)
    post = parser.parse(url)

    assert post is stub_post
    assert routed == [url]

