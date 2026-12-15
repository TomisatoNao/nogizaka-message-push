"""Unit tests for the shared cross-event-loop ChromiumPool."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import threading
import types

from src.browser_pool import ChromiumPool
from src.social import card_renderer as _card_renderer_mod
from src.social.models import MediaItem, Post

_REAL_RENDER_CARD_ASYNC = _card_renderer_mod.render_social_card_png_async


def _make_fake_playwright_factory(events: dict):
    class _FakeBrowser:
        def __init__(self, idx: int) -> None:
            self.idx = idx
            self.connected = True
            self.closed_pages = 0
            self.closed_contexts = 0

        def is_connected(self) -> bool:
            return self.connected

        async def new_context(self, **_kwargs):
            browser = self

            class _FakePage:
                def locator(self, _sel):
                    class _Loc:
                        async def screenshot(self, *, path: str, **_kw):
                            Path(path).write_bytes(b"PNG" + b"\x00" * 300)

                    return _Loc()

                async def set_content(self, *_args, **_kwargs):
                    return None

                async def close(self):
                    browser.closed_pages += 1

            class _FakeContext:
                async def new_page(self):
                    return _FakePage()

                async def close(self):
                    browser.closed_contexts += 1

            return _FakeContext()

        async def close(self) -> None:
            self.connected = False
            events["closes"] += 1

    class _FakeChromium:
        async def launch(self, **_kwargs):
            events["launches"] += 1
            return _FakeBrowser(events["launches"])

    class _FakePW:
        def __init__(self) -> None:
            self.chromium = _FakeChromium()

        async def stop(self) -> None:
            events["stops"] += 1

    class _FakeStarter:
        async def start(self):
            return _FakePW()

    return lambda: _FakeStarter()


def test_chromium_pool_reuses_browser_and_reclaims_on_idle():
    events = {"launches": 0, "closes": 0, "stops": 0}
    starter = _make_fake_playwright_factory(events)
    pool = ChromiumPool(idle_seconds=0.05)

    async def _run():
        b1 = await pool.acquire(starter)
        await pool.release()
        b2 = await pool.acquire(starter)
        assert b1 is b2
        await pool.release()
        await asyncio.sleep(0.12)

    asyncio.run(_run())
    assert events == {"launches": 1, "closes": 1, "stops": 1}


def test_chromium_pool_isolates_concurrent_event_loops():
    events = {"launches": 0, "closes": 0, "stops": 0}
    starter = _make_fake_playwright_factory(events)
    pool = ChromiumPool(idle_seconds=10.0)

    both_acquired = threading.Barrier(2)
    loop_a_done = threading.Event()
    results: dict[str, object] = {}

    def _worker_a():
        async def _run_a():
            b = await pool.acquire(starter)
            results["a"] = b
            both_acquired.wait(timeout=5)
            await pool.release()
            assert b.is_connected()
            await asyncio.to_thread(loop_a_done.wait, 5)
            assert b.is_connected()
            await pool.close()

        asyncio.run(_run_a())

    def _worker_b():
        async def _run_b():
            b = await pool.acquire(starter)
            results["b"] = b
            both_acquired.wait(timeout=5)
            await pool.release()
            await pool.close()
            loop_a_done.set()

        asyncio.run(_run_b())

    t1 = threading.Thread(target=_worker_a)
    t2 = threading.Thread(target=_worker_b)
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert not t1.is_alive() and not t2.is_alive()
    assert results["a"] is not results["b"]
    assert events == {"launches": 2, "closes": 2, "stops": 2}


def test_chromium_pool_recreates_browser_on_broken_release():
    events = {"launches": 0, "closes": 0, "stops": 0}
    starter = _make_fake_playwright_factory(events)
    pool = ChromiumPool(idle_seconds=10.0)

    async def _run():
        b1 = await pool.acquire(starter)
        await pool.release(broken=True)
        assert not b1.is_connected()
        b2 = await pool.acquire(starter)
        assert b2 is not b1
        await pool.release()
        await pool.close()

    asyncio.run(_run())
    assert events == {"launches": 2, "closes": 2, "stops": 2}


def test_social_card_renderer_uses_shared_pool_and_reuses_browser(monkeypatch):
    from src.social import card_renderer

    events = {"launches": 0, "closes": 0, "stops": 0}
    starter = _make_fake_playwright_factory(events)
    pool = ChromiumPool(idle_seconds=10.0)

    fake_pw_async = types.ModuleType("playwright.async_api")
    fake_pw_async.async_playwright = starter  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "playwright.async_api", fake_pw_async)
    monkeypatch.setattr(card_renderer, "get_chromium_pool", lambda: pool)

    post = Post(
        platform="x",
        post_id="p_shared_pool",
        author="@demo",
        text="hello world",
        timestamp="2026-12-15 20:00:00 JST",
        media=[MediaItem(type="image", url="https://example.com/a.jpg")],
    )

    render_fn = _REAL_RENDER_CARD_ASYNC

    async def _run():
        p1 = await render_fn(post, translated="你好", mode="header")
        p2 = await render_fn(post, translated="世界", mode="header")
        try:
            assert p1 is not None and p1.is_file()
            assert p2 is not None and p2.is_file()
            assert events["launches"] == 1
        finally:
            if p1 is not None:
                p1.unlink(missing_ok=True)
            if p2 is not None:
                p2.unlink(missing_ok=True)
            await pool.close()

    asyncio.run(_run())
    assert events == {"launches": 1, "closes": 1, "stops": 1}
