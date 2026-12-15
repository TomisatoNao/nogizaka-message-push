"""可靠性与可观测性优化单测（卡片 JPEG 压缩、超时隔离、告警降噪、官方 Bot 重连错峰）。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.social import card_renderer as _card_renderer_mod
from src.social.delivery_service import DeliveryService, DeliveryTarget
from src.social.models import Post
from src.social.route_planner import PlannedRoute

_REAL_RENDER_CARD_ASYNC = _card_renderer_mod.render_social_card_png_async


@pytest.mark.asyncio
async def test_social_card_renders_jpeg_with_quality_88(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src.social import card_renderer

    monkeypatch.setattr(card_renderer.tempfile, "gettempdir", lambda: str(tmp_path))
    recorded_screenshot_kwargs: list[dict[str, object]] = []

    class _FakeLocator:
        async def screenshot(self, **kwargs):
            recorded_screenshot_kwargs.append(dict(kwargs))
            out_file = Path(str(kwargs["path"]))
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 256)

    class _FakePage:
        async def set_content(self, *_args, **_kwargs):
            return None

        def locator(self, _selector: str):
            return _FakeLocator()

        async def close(self):
            return None

    class _FakeContext:
        async def new_page(self):
            return _FakePage()

        async def close(self):
            return None

    class _FakeBrowser:
        def is_connected(self) -> bool:
            return True

        async def new_context(self, **_kwargs):
            return _FakeContext()

        async def new_page(self, **_kwargs):
            return _FakePage()

        async def close(self):
            return None

    class _FakeChromium:
        async def launch(self, **_kwargs):
            return _FakeBrowser()

    class _FakePW:
        def __init__(self):
            self.chromium = _FakeChromium()

        async def stop(self):
            return None

    class _FakePlaywrightCtx:
        async def start(self):
            return _FakePW()

        async def __aenter__(self):
            return SimpleNamespace(chromium=_FakeChromium())

        async def __aexit__(self, *_args):
            return False

    from src.browser_pool import ChromiumPool

    pool = ChromiumPool(idle_seconds=10.0)
    monkeypatch.setattr(card_renderer, "get_chromium_pool", lambda: pool)
    fake_playwright_async = SimpleNamespace(async_playwright=lambda: _FakePlaywrightCtx())
    monkeypatch.setitem(
        __import__("sys").modules,
        "playwright.async_api",
        fake_playwright_async,
    )

    post = Post(
        platform="instagram",
        post_id="jpeg_card_1",
        author="@nao.tomisato_official",
        text="hello",
        timestamp="2026-12-14 21:00:00 JST",
    )
    try:
        out = await _REAL_RENDER_CARD_ASYNC(post, translated="你好", mode="header")
    finally:
        await pool.close()

    assert out is not None
    assert out.suffix == ".jpg"
    assert out.is_file()
    assert len(recorded_screenshot_kwargs) == 1
    assert recorded_screenshot_kwargs[0]["type"] == "jpeg"
    assert recorded_screenshot_kwargs[0]["quality"] == 88
    assert str(recorded_screenshot_kwargs[0]["path"]).endswith(".jpg")


@pytest.mark.asyncio
async def test_delivery_service_card_render_excluded_from_route_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src.social import card_renderer

    card_dir = tmp_path / "sakamichi_social_cards"
    card_dir.mkdir(parents=True, exist_ok=True)
    rendered_card = card_dir / "rendered.jpg"

    async def slow_render(*_args, **_kwargs):
        await asyncio.sleep(0.04)
        rendered_card.write_bytes(b"\xff\xd8\xff" + b"\x00" * 300)
        return rendered_card

    monkeypatch.setattr(card_renderer, "render_social_card_png_async", slow_render)

    seen_card_path = ""

    class _FastAdapter:
        async def send_post(self, target, _text, _media):
            nonlocal seen_card_path
            seen_card_path = str(target.runtime.get("card_path") or "")
            return True

    target = DeliveryTarget("napcat", "533072575", "groups").bind_runtime(
        {"group_id": 533072575, "social_card_mode": "header_card_and_media"},
        route_id="napcat:533072575",
    )
    route = PlannedRoute("napcat:533072575", _FastAdapter(), target)  # type: ignore[arg-type]
    service = DeliveryService({"napcat_send_timeout_seconds": 0.02})
    post = Post(platform="instagram", post_id="p1", author="tester", text="hi")

    attempt = await service._send_route(route, "hi", [], post=post)
    assert attempt.ok
    assert seen_card_path == str(rendered_card)
    assert not rendered_card.exists()


@pytest.mark.asyncio
async def test_delivery_service_cleans_up_owned_card_on_route_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from src.social import card_renderer

    card_dir = tmp_path / "sakamichi_social_cards"
    card_dir.mkdir(parents=True, exist_ok=True)
    rendered_card = card_dir / "owned_timeout.jpg"

    async def quick_render(*_args, **_kwargs):
        rendered_card.write_bytes(b"\xff\xd8\xff" + b"\x00" * 300)
        return rendered_card

    monkeypatch.setattr(card_renderer, "render_social_card_png_async", quick_render)

    class _SlowAdapter:
        async def send_post(self, _target, _text, _media):
            await asyncio.Event().wait()
            return True

    target = DeliveryTarget("napcat", "533072575", "groups").bind_runtime(
        {"group_id": 533072575, "social_card_mode": "header_card_and_media"},
        route_id="napcat:533072575",
    )
    route = PlannedRoute("napcat:533072575", _SlowAdapter(), target)  # type: ignore[arg-type]
    service = DeliveryService({"napcat_send_timeout_seconds": 0.02})
    monkeypatch.setattr(service, "_route_timeout_seconds", lambda _route: 0.02)
    post = Post(platform="instagram", post_id="p_timeout", author="tester", text="hi")

    attempt = await service._send_route(route, "hi", [], post=post)
    assert not attempt.ok
    assert attempt.error == "timeout"
    assert not rendered_card.exists()


def test_delivery_service_dispatch_timeout_scales_with_napcat_budget():
    assert DeliveryService({"napcat_send_timeout_seconds": 45})._dispatch_timeout_seconds() == 150.0
    assert DeliveryService({"napcat_send_timeout_seconds": 90})._dispatch_timeout_seconds() == 150.0
    assert DeliveryService({"napcat_send_timeout_seconds": 180})._dispatch_timeout_seconds() == 210.0
    assert DeliveryService({"napcat_send_timeout_seconds": 999})._dispatch_timeout_seconds() == 330.0


@pytest.mark.asyncio
async def test_delivery_service_demotes_intermediate_delivery_unconfirmed_warnings():
    from src.social.adapters import SocialDeliveryUnconfirmed

    logs: list[tuple[str, bool, bool, bool]] = []

    def capture_log(msg: str, *, is_error: bool = False, is_warning: bool = False, is_debug: bool = False):
        logs.append((msg, is_error, is_warning, is_debug))

    class _UnconfirmedAdapter:
        async def send_post(self, _target, _text, _media):
            raise SocialDeliveryUnconfirmed("delivery_unconfirmed")

    target = DeliveryTarget("napcat", "533072575", "groups").bind_runtime(
        {"group_id": 533072575},
        route_id="napcat:inbound:533072575",
    )
    route = PlannedRoute("napcat:inbound:533072575", _UnconfirmedAdapter(), target)  # type: ignore[arg-type]
    service = DeliveryService({}, logger=capture_log)
    post = Post(platform="instagram", post_id="Dg40nsKEkaA", author="tester", text="hi", request_id="req-1")

    res = await service._deliver_routes(post, "hi", [route], set(), persist=False)
    service._log_summary(post, res)
    assert res.outcome == "unconfirmed"

    warning_logs = [msg for msg, _err, warn, _dbg in logs if warn]
    error_logs = [msg for msg, err, _warn, _dbg in logs if err]
    debug_msgs = [msg for msg, _err, _warn, dbg in logs if dbg]

    assert len(warning_logs) == 1
    assert "动态送达未确认" in warning_logs[0]
    assert not error_logs
    assert any("路由送达未确认" in m for m in debug_msgs)
    assert any("delivery_unconfirmed" in m for m in debug_msgs)


def test_qq_openid_reconnect_jitter_range():
    from src import qq_openid

    samples = [qq_openid._next_reconnect_delay() for _ in range(30)]
    assert all(1380 <= s <= 1560 for s in samples)
    assert len(set(samples)) > 1


@pytest.mark.asyncio
async def test_qq_openid_disconnect_log_includes_bot_label(monkeypatch: pytest.MonkeyPatch):
    from src import logger as app_logger
    from src import qq_openid

    captured: list[tuple[str, bool]] = []

    def fake_log(msg: str, *, is_error: bool = False, **_kwargs):
        captured.append((msg, is_error))

    async def fake_get_token(_client, _app_id: str, _secret: str) -> str:
        raise RuntimeError('响应里没有 access_token: {"code":10004,"message":"机器人不存在"}')

    async def fake_sleep(_seconds: float) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(app_logger, "log_all", fake_log)
    monkeypatch.setattr(qq_openid, "get_access_token", fake_get_token)
    monkeypatch.setattr(qq_openid.asyncio, "sleep", fake_sleep)

    with pytest.raises(asyncio.CancelledError):
        await qq_openid.listen_forever(
            "1905503630",
            "secret",
            lambda *_args: None,
            bot_name="official_bot5",
        )

    assert len(captured) == 1
    msg, is_error = captured[0]
    assert is_error is True
    assert "[official_bot5]" in msg
    assert "官方 Bot [official_bot5] 指令监听断开" in msg
    assert "10004" in msg
