"""Shared, event-loop-isolated Playwright Chromium pool for card renderers."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
import weakref

DEFAULT_BROWSER_IDLE_SECONDS = 60.0
DEFAULT_MAX_CONCURRENT_RENDERS = 2
_LAUNCH_ARGS = (
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
)


@dataclass
class _LoopBrowserSlot:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    sem: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(DEFAULT_MAX_CONCURRENT_RENDERS))
    pw: Any = None
    browser: Any = None
    active_pages: int = 0
    recycle_pending: bool = False
    idle_timer: asyncio.Task[None] | None = None


class ChromiumPool:
    """按事件循环隔离并复用 Chromium 实例，支持并发限流与空闲自动回收。"""

    def __init__(
        self,
        *,
        idle_seconds: float | Callable[[], float] | None = None,
        max_concurrent: int = DEFAULT_MAX_CONCURRENT_RENDERS,
    ) -> None:
        self._idle_seconds: float | Callable[[], float] = (
            DEFAULT_BROWSER_IDLE_SECONDS if idle_seconds is None else idle_seconds
        )
        self._max_concurrent = max(1, int(max_concurrent))
        self._slots: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _LoopBrowserSlot] = (
            weakref.WeakKeyDictionary()
        )

    def _resolve_idle_seconds(self) -> float:
        raw = self._idle_seconds() if callable(self._idle_seconds) else self._idle_seconds
        return max(0.0, float(raw))

    def _get_slot(self, loop: asyncio.AbstractEventLoop | None = None) -> _LoopBrowserSlot:
        target_loop = loop or asyncio.get_running_loop()
        slot = self._slots.get(target_loop)
        if slot is None:
            slot = _LoopBrowserSlot(sem=asyncio.Semaphore(self._max_concurrent))
            self._slots[target_loop] = slot
        return slot

    async def acquire(self, async_playwright_fn: Callable[[], Any]) -> Any:
        slot = self._get_slot()
        await slot.sem.acquire()
        try:
            async with slot.lock:
                if slot.idle_timer is not None and not slot.idle_timer.done():
                    slot.idle_timer.cancel()
                    slot.idle_timer = None
                if slot.browser is None or not slot.browser.is_connected() or (slot.recycle_pending and slot.active_pages == 0):
                    await self._close_slot_locked(slot)
                    slot.recycle_pending = False
                    try:
                        slot.pw = await async_playwright_fn().start()
                        slot.browser = await slot.pw.chromium.launch(args=list(_LAUNCH_ARGS))
                    except BaseException:
                        await self._close_slot_locked(slot)
                        raise
                slot.active_pages += 1
                return slot.browser
        except BaseException:
            slot.sem.release()
            raise

    async def release(self, *, broken: bool = False, recycle: bool = False) -> None:
        slot = self._get_slot()
        try:
            async with slot.lock:
                slot.active_pages = max(0, slot.active_pages - 1)
                browser_dead = slot.browser is None or not slot.browser.is_connected()
                if (broken and (slot.active_pages == 0 or browser_dead)):
                    slot.recycle_pending = False
                    await self._close_slot_locked(slot)
                elif broken or recycle or slot.recycle_pending:
                    if slot.active_pages == 0:
                        slot.recycle_pending = False
                        await self._close_slot_locked(slot)
                    else:
                        slot.recycle_pending = True
                elif slot.active_pages == 0 and slot.browser is not None:
                    self._schedule_idle_close_locked(slot)
        finally:
            slot.sem.release()

    def _schedule_idle_close_locked(self, slot: _LoopBrowserSlot) -> None:
        if slot.idle_timer is not None and not slot.idle_timer.done():
            slot.idle_timer.cancel()

        idle_delay = self._resolve_idle_seconds()

        async def _idle_reaper() -> None:
            try:
                await asyncio.sleep(idle_delay)
                async with slot.lock:
                    if slot.active_pages == 0:
                        await self._close_slot_locked(slot)
            except asyncio.CancelledError:
                pass

        slot.idle_timer = asyncio.create_task(_idle_reaper())

    async def _close_slot_locked(self, slot: _LoopBrowserSlot) -> None:
        browser, slot.browser = slot.browser, None
        pw, slot.pw = slot.pw, None
        if browser is not None:
            try:
                await browser.close()
            except Exception:  # nosec B110
                pass
        if pw is not None:
            try:
                await pw.stop()
            except Exception:  # nosec B110
                pass

    async def close(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        slot = self._slots.get(loop)
        if slot is None:
            return
        async with slot.lock:
            if slot.idle_timer is not None and not slot.idle_timer.done():
                slot.idle_timer.cancel()
                slot.idle_timer = None
            await self._close_slot_locked(slot)


_shared_chromium_pool = ChromiumPool()


def get_chromium_pool() -> ChromiumPool:
    """返回全局共享的跨事件循环隔离 Chromium 渲染池。"""
    return _shared_chromium_pool


async def close_shared_browser() -> None:
    """关闭当前事件循环关联的共享 Chromium 实例。"""
    await _shared_chromium_pool.close()
