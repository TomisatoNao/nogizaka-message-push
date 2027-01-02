"""Shared, event-loop-isolated Playwright Chromium pool for card renderers."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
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


def _extract_driver_proc(pw: Any) -> Any:
    impl = getattr(pw, "_impl_obj", None)
    conn = getattr(impl, "_connection", None)
    transport = getattr(conn, "_transport", None)
    return getattr(transport, "_proc", None)


@dataclass
class _LoopBrowserSlot:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    sem: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(DEFAULT_MAX_CONCURRENT_RENDERS))
    pw: Any = None
    browser: Any = None
    active_pages: int = 0
    recycle_pending: bool = False
    idle_timer: asyncio.Task[None] | None = None
    disarm_idle_timer: Callable[[], None] | None = None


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

    @staticmethod
    def _cancel_idle_timer_locked(slot: _LoopBrowserSlot) -> None:
        if slot.disarm_idle_timer is not None:
            slot.disarm_idle_timer()
            slot.disarm_idle_timer = None
        if slot.idle_timer is not None and not slot.idle_timer.done():
            slot.idle_timer.cancel()
        slot.idle_timer = None

    async def acquire(self, async_playwright_fn: Callable[[], Any]) -> Any:
        slot = self._get_slot()
        await slot.sem.acquire()
        try:
            async with slot.lock:
                self._cancel_idle_timer_locked(slot)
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
        self._cancel_idle_timer_locked(slot)

        idle_delay = self._resolve_idle_seconds()
        disarmed = False

        def _disarm() -> None:
            nonlocal disarmed
            disarmed = True

        async def _idle_reaper() -> None:
            try:
                await asyncio.sleep(idle_delay)
                async with slot.lock:
                    if not disarmed and slot.active_pages == 0:
                        slot.disarm_idle_timer = None
                        slot.idle_timer = None
                        await self._close_slot_locked(slot)
            except asyncio.CancelledError:
                if disarmed:
                    raise
                # 外部取消通常意味着临时 asyncio.run() 事件循环正在销毁。
                # 在此兜底回收 Playwright 驱动与 Chromium 子进程，避免孤儿进程泄漏。
                async with slot.lock:
                    if not disarmed and slot.active_pages == 0:
                        slot.disarm_idle_timer = None
                        slot.idle_timer = None
                        await self._close_slot_locked(slot, loop_closing=True)
                raise

        slot.disarm_idle_timer = _disarm
        slot.idle_timer = asyncio.create_task(_idle_reaper())

    async def _close_slot_locked(
        self,
        slot: _LoopBrowserSlot,
        *,
        loop_closing: bool = False,
    ) -> None:
        browser, slot.browser = slot.browser, None
        pw, slot.pw = slot.pw, None
        proc = _extract_driver_proc(pw) if pw is not None else None
        if browser is not None and (not loop_closing or proc is None):
            try:
                if loop_closing:
                    await asyncio.wait_for(browser.close(), timeout=1.0)
                else:
                    await browser.close()
            except Exception:  # nosec B110
                pass
        if pw is not None:
            try:
                if loop_closing:
                    await asyncio.wait_for(pw.stop(), timeout=2.0)
                else:
                    await pw.stop()
            except Exception:  # nosec B110
                pass
        if loop_closing and proc is not None and getattr(proc, "returncode", 0) is None:
            try:
                await asyncio.wait_for(proc.wait(), timeout=2.5)
            except Exception:  # nosec B110
                try:
                    proc.terminate()
                    await asyncio.wait_for(proc.wait(), timeout=1.5)
                except Exception:  # nosec B110
                    try:
                        proc.kill()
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
            self._cancel_idle_timer_locked(slot)
            await self._close_slot_locked(slot)


_shared_chromium_pool = ChromiumPool()


def get_chromium_pool() -> ChromiumPool:
    """返回全局共享的跨事件循环隔离 Chromium 渲染池。"""
    return _shared_chromium_pool


async def _abort_external_http(route: Any) -> Any:
    """拦截渲染页面向外部 HTTP/HTTPS 发起的请求，防止 SSRF 与外链卡死。"""
    url = str(getattr(getattr(route, "request", None), "url", "") or "").lower()
    if url.startswith(("http://", "https://")):
        return await route.abort()
    return await route.continue_()


@asynccontextmanager
async def open_isolated_page(
    browser: Any,
    *,
    viewport: dict[str, int] | None = None,
    device_scale_factor: float = 1.0,
    block_external_http: bool = True,
) -> AsyncIterator[Any]:
    """创建隔离浏览器上下文与页面，默认拦截外部 HTTP(S) 请求并在退出时安全释放。"""
    context_kwargs: dict[str, Any] = {"device_scale_factor": device_scale_factor}
    if viewport is not None:
        context_kwargs["viewport"] = viewport
    context = None
    page = None
    try:
        context = await browser.new_context(**context_kwargs)
        page = await context.new_page()
        if block_external_http and hasattr(page, "route"):
            await page.route("**/*", _abort_external_http)
        yield page
    finally:
        if page is not None:
            try:
                await page.close()
            except Exception:  # nosec B110
                pass
        if context is not None:
            try:
                await context.close()
            except Exception:  # nosec B110
                pass


async def close_shared_browser() -> None:
    """关闭当前事件循环关联的共享 Chromium 实例。"""
    await _shared_chromium_pool.close()
