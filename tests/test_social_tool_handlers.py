"""Regression tests for the WebUI social one-off tools."""

from __future__ import annotations

from io import BytesIO
import json
import urllib.request

from src.social.instagram_embed import _extract_page_data
from src.social.models import MediaItem, Post
from src.social.errors import (
    SocialAuthRequired,
    SocialDownloadError,
    SocialParseError,
    SocialTranslationError,
    SocialDeliveryError,
)
from src.webui_modules.static_handler import send_json
from src.webui_modules import social_tool_handlers


class _Locator:
    def __init__(self, values=None, attrs=None):
        self.values = values or []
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


class _CarouselPage:
    def __init__(self, script: str):
        self._locators = {
            "script": _Locator([script]),
            "img": _Locator([]),
            "video": _Locator([]),
            "a": _Locator([]),
            'meta[property="og:image"]': _Locator([], {"content": ""}),
            'meta[name="twitter:image"]': _Locator([], {"content": ""}),
            'meta[property="og:description"]': _Locator([], {"content": ""}),
            'meta[name="description"]': _Locator([], {"content": ""}),
            'meta[property="article:published_time"]': _Locator([], {"content": ""}),
        }

    def locator(self, selector):
        return self._locators[selector]


class _ResponseHandler:
    def __init__(self):
        self.headers = {}
        self.wfile = BytesIO()
        self.sent = None
        self.error_message = None

    def send_response(self, code):
        self.sent = code

    def send_header(self, _key, _value):
        pass

    def end_headers(self):
        pass

    def send_error(self, code, message=None):
        self.sent = code
        self.error_message = message


def _payload(handler):
    return json.loads(handler.wfile.getvalue().decode("utf-8"))


def test_send_json_escapes_isolated_surrogate_from_upstream_text():
    handler = _ResponseHandler()

    send_json(handler, {"ok": True, "text": "caption\ud800"})

    assert handler.sent == 200
    assert _payload(handler)["text"] == "caption\ud800"


def test_instagram_carousel_structured_payload_deduplicates_seven_fields_to_six():
    urls = [f"https://scontent.cdninstagram.com/photo-{idx}.jpg" for idx in range(6)]
    # The final field is the same first photo with a different signed query,
    # mirroring the root ``display_url`` vs sidecar child rendition.
    duplicate_variant = urls[0] + "?stp=alternate"
    escaped_urls = [url.replace("/", "\\/") for url in [*urls, duplicate_variant]]
    fields = ",".join(
        f'{{"node":{{"display_url":"{url}"}}}}'
        for url in escaped_urls
    )
    script = (
        r'{"GraphSidecar":true,"shortcode":"Dcz0fgID5h_",'
        r'"edge_sidecar_to_children":{"edges":[' + fields + "]}}"
    )
    # The fixture above intentionally models the escaped JSON found in an
    # inert script tag, including the root/first-slide duplicate.
    media, *_ = _extract_page_data(
        _CarouselPage(script), max_media=20, shortcode="Dcz0fgID5h_"
    )

    assert len(media) == 6
    assert [item.url for item in media] == urls
    assert all(item.type == "image" for item in media)


def test_instagram_carousel_handles_escaped_json_field_delimiters():
    urls = [f"https://scontent.cdninstagram.com/escaped-{idx}.jpg" for idx in range(2)]
    fields = ",".join(
        r'{\"node\":{\"display_url\":\"' + url.replace("/", r"\/") + r'\"}}'
        for url in urls
    )
    script = r'{"GraphSidecar":true,"edge_sidecar_to_children":{"edges":[' + fields + r"]}}"

    media, *_ = _extract_page_data(
        _CarouselPage(script), max_media=20, shortcode="escaped"
    )

    assert [item.url for item in media] == urls


def test_parse_post_handler_returns_structured_result(monkeypatch):
    post = Post(
        platform="instagram",
        post_id="Dcz0fgID5h_",
        author="Public User",
        text="caption",
        media=[MediaItem(type="image", url="https://cdn.example/photo.jpg")],
    )

    class _Parser:
        def __init__(self, _config):
            pass

        def parse(self, _url):
            return post

    monkeypatch.setattr("src.social.single_fetcher.SocialUrlParser", _Parser)
    handler = _ResponseHandler()

    assert social_tool_handlers.handle_parse_post(
        handler,
        {"url": "https://www.instagram.com/p/Dcz0fgID5h_/", "translate": False},
        load_raw_config=lambda: {},
    )
    payload = _payload(handler)
    assert handler.sent == 200
    assert payload["ok"] and payload["media_count"] == 1
    assert payload["extra"]["url"].endswith("Dcz0fgID5h_/")
    assert "request_id" in payload and len(payload["request_id"]) == 12


def test_parse_post_handler_rejects_unknown_domain_without_calling_parser(monkeypatch):
    called = []

    class _Parser:
        def __init__(self, _config):
            called.append(True)

    monkeypatch.setattr("src.social.single_fetcher.SocialUrlParser", _Parser)
    handler = _ResponseHandler()

    assert not social_tool_handlers.handle_parse_post(
        handler,
        {"url": "https://evil.example/p/abc"},
        load_raw_config=lambda: {},
    )
    payload = _payload(handler)
    assert handler.sent == 400
    assert payload["error_code"] == "invalid_request"
    assert not called


def test_typed_social_errors_map_to_stable_http_codes():
    cases = [
        (SocialAuthRequired("auth"), 422, "instagram_auth_required"),
        (SocialParseError("parse"), 502, "instagram_unavailable"),
        (SocialDownloadError("download"), 502, "download_failed"),
        (SocialTranslationError("translation"), 502, "translation_failed"),
        (SocialDeliveryError("delivery"), 502, "delivery_failed"),
        (SocialParseError("timeout"), 504, "upstream_timeout"),
    ]
    # The final case models the typed wrapper used by SocialService.
    cases[-1][0].__cause__ = TimeoutError("upstream")
    for exc, expected_code, expected_error in cases:
        handler = _ResponseHandler()
        assert not social_tool_handlers._handle_exception(
            handler, "req-typed", "test", exc
        )
        payload = _payload(handler)
        assert handler.sent == expected_code
        assert payload["error_code"] == expected_error
        assert payload["request_id"] == "req-typed"


def test_manual_push_handler_reports_delivery_summary(monkeypatch):
    def fake_push(url, config, target_channels, translate, archive):
        assert url.startswith("https://www.instagram.com/p/")
        assert target_channels == ["official:bot1:private"]
        assert translate is False and archive is True
        return {
            "ok": True,
            "platform": "instagram",
            "media_count": 6,
            "media": [],
            "delivery": {
                "outcome": "success",
                "matched_routes": 1,
                "attempted_routes": 1,
                "success_routes": 1,
                "failed_routes": 0,
                "skipped_routes": 0,
                "errors": [],
            },
        }

    monkeypatch.setattr("src.social.single_fetcher.manual_push_social_url", fake_push)
    handler = _ResponseHandler()

    assert social_tool_handlers.handle_manual_push(
        handler,
        {
            "url": "https://www.instagram.com/p/Dcz0fgID5h_/",
            "channels": ["official:bot1:private"],
            "translate": False,
            "archive": True,
        },
        load_raw_config=lambda: {},
    )
    payload = _payload(handler)
    assert handler.sent == 200
    assert payload["media_count"] == 6 and payload["delivery"]["success_routes"] == 1


def test_webui_dispatches_social_tool_routes_instead_of_404(monkeypatch):
    import src.config.config as cfg
    from src import webui

    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    calls = []

    def fake_parse(handler, body, **_kwargs):
        calls.append(("parse", body))
        handler._send_json({"ok": True, "route": "parse"})
        return True

    def fake_push(handler, body, **_kwargs):
        calls.append(("push", body))
        handler._send_json({"ok": True, "route": "push"})
        return True

    monkeypatch.setattr(webui, "_social_tool_handle_parse_post", fake_parse)
    monkeypatch.setattr(webui, "_social_tool_handle_manual_push", fake_push)
    server = webui.start_webui(host="127.0.0.1", port=0)
    assert server is not None
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def post(path, body):
        request = urllib.request.Request(
            base + path,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    try:
        assert post("/api/social/parse_post", {"url": "https://www.instagram.com/p/demo/"}) == (
            200, {"ok": True, "route": "parse"}
        )
        assert post("/api/social/manual_push", {"url": "https://www.instagram.com/p/demo/"}) == (
            200, {"ok": True, "route": "push"}
        )
    finally:
        server.shutdown()
        server.server_close()

    assert [kind for kind, _body in calls] == ["parse", "push"]


def test_parse_post_handler_includes_preview_url_for_images(monkeypatch):
    post = Post(
        platform="instagram",
        post_id="DgubC1sjj97",
        author="nao.tomisato_official",
        text="紅葉観に行ってきた",
        media=[
            MediaItem(type="image", url="https://scontent.cdninstagram.com/pic1.jpg"),
            MediaItem(type="video", url="https://scontent.cdninstagram.com/vid1.mp4"),
        ],
    )

    class _Parser:
        def __init__(self, _config):
            pass

        def parse(self, _url):
            return post

    monkeypatch.setattr("src.social.single_fetcher.SocialUrlParser", _Parser)
    handler = _ResponseHandler()

    assert social_tool_handlers.handle_parse_post(
        handler,
        {"url": "https://www.instagram.com/p/DgubC1sjj97/?img_index=1"},
        load_raw_config=lambda: {},
    )
    payload = _payload(handler)
    assert handler.sent == 200
    assert payload["media_count"] == 2
    img_item, vid_item = payload["media"]
    assert img_item["preview_url"].startswith("/api/social/preview_media/")
    assert "preview_url" not in vid_item


def test_preview_media_handler_streams_image_and_enforces_validation(monkeypatch):
    token_url = social_tool_handlers.register_preview_media(
        "https://scontent.cdninstagram.com/pic-preview.jpg",
        "instagram",
    )
    token = token_url.rsplit("/", 1)[-1]
    seen_requests: list[tuple[str, dict, str | None]] = []

    class _FakeStreamResp:
        def __init__(self, status_code: int, content_type: str, chunks: list[bytes]):
            self.status_code = status_code
            self.headers = {"content-type": content_type}
            self._chunks = chunks

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def iter_bytes(self):
            return iter(self._chunks)

    class _FakeClient:
        def __init__(self, *, proxy=None, **_kwargs):
            self._proxy = proxy

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def stream(self, _method, url, headers=None):
            seen_requests.append((url, dict(headers or {}), self._proxy))
            if "not-an-image" in url:
                return _FakeStreamResp(200, "text/html; charset=utf-8", [b"<html>"])
            return _FakeStreamResp(200, "image/jpeg", [b"\xff\xd8\xff", b"demo"])

    monkeypatch.setattr(social_tool_handlers.httpx, "Client", _FakeClient)

    handler = _ResponseHandler()
    assert social_tool_handlers.handle_preview_media(
        handler,
        token,
        load_raw_config=lambda: {"proxy": "http://127.0.0.1:7890"},
    )
    assert handler.sent == 200
    assert handler.wfile.getvalue() == b"\xff\xd8\xffdemo"
    assert seen_requests[0][0] == "https://scontent.cdninstagram.com/pic-preview.jpg"
    assert seen_requests[0][1]["Referer"] == "https://www.instagram.com/"
    assert seen_requests[0][2] == "http://127.0.0.1:7890"

    # Unknown token returns 404
    missing_handler = _ResponseHandler()
    assert not social_tool_handlers.handle_preview_media(
        missing_handler,
        "unknown-missing-token-12345",
        load_raw_config=lambda: {},
    )
    assert missing_handler.sent == 404

    # Non-image upstream content-type is rejected with 502
    bad_url = social_tool_handlers.register_preview_media(
        "https://scontent.cdninstagram.com/not-an-image",
        "instagram",
    )
    bad_handler = _ResponseHandler()
    assert not social_tool_handlers.handle_preview_media(
        bad_handler,
        bad_url.rsplit("/", 1)[-1],
        load_raw_config=lambda: {},
    )
    assert bad_handler.sent == 502


def test_manual_push_handler_supports_unicode_bot_names_and_rejects_legacy_targets_field(monkeypatch):
    from src.social.targeting import normalize_delivery_targets

    parsed_targets = normalize_delivery_targets(
        [
            "official:个人bot:private",
            "official:何巧可Blog bot:group",
            "napcat:533072575",
            "tg:@my_channel",
        ],
        allow_legacy=True,
    )
    assert parsed_targets is not None and len(parsed_targets) == 4
    assert parsed_targets[0].bot_name == "个人bot" and parsed_targets[0].scope == "users"
    assert parsed_targets[1].bot_name == "何巧可Blog bot" and parsed_targets[1].scope == "groups"
    assert parsed_targets[2].channel == "napcat" and parsed_targets[2].target_id == "533072575"
    assert parsed_targets[3].channel == "tg" and parsed_targets[3].target_id == "@my_channel"

    # Stale clients sending `targets: ["napcat-0"]` instead of `channels` must be rejected (400),
    # never silently interpreted as `channels=None` (broadcast-all).
    called = []

    def fake_push(*_args, **_kwargs):
        called.append(True)
        return {"ok": True}

    monkeypatch.setattr("src.social.single_fetcher.manual_push_social_url", fake_push)
    handler = _ResponseHandler()
    assert not social_tool_handlers.handle_manual_push(
        handler,
        {
            "url": "https://www.instagram.com/p/DgubC1sjj97/",
            "targets": ["napcat-0"],
        },
        load_raw_config=lambda: {},
    )
    assert handler.sent == 400
    assert _payload(handler)["error_code"] == "invalid_request"
    assert not called
