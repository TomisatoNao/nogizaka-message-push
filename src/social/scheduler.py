"""
social/scheduler.py — 社交平台异步轮询调度器

每个社交平台一个独立守护线程，各自按自己的 interval 轮询：

  * 平台之间完全隔离 —— 任一平台抛异常只会让它自己退避，
    不影响其它平台，也绝不会让主程序退出
  * 支持热更新 —— 每轮循环都重新读取 config（enabled / interval 即时生效）；
    平台被关闭时线程转为空转（idle_sleep_seconds），重新打开立即恢复
  * 转发串行化 —— 所有线程共用一把锁调用 forward 回调，
    因为 SyncState / QQBot / Translator 都不是线程安全的
  * 指数退避 —— 连续失败按 error_backoff_seconds 递增，上限 error_backoff_max

既有 melink / showroom / youtube 仍在 SyncManager.watch() 主循环里跑，
本调度器不接管它们，因此既有行为零变化。
"""

import logging
import random
import threading
import time

from src.monitor_schedule import MonitorSchedule
from src.social.fetchers.base import BaseFetcher
from src.social.models import Post
from src.social.settings import social_settings

log = logging.getLogger("social")


def _should_warn_failure(count: int) -> bool:
    """连续失败告警阶梯节流：第 1、3、6 次及之后每 12 次输出 WARN。"""
    return count in (1, 3, 6) or (count > 6 and count % 12 == 0)


class SocialScheduler:
    """社交平台线程池调度器（每平台一线程）。"""

    def __init__(self, config: dict, fetchers: list[BaseFetcher],
                 forward_cb, forward_lock: threading.Lock,
                 alert_cb=None):
        """
        :param config: 共享 config dict（热更新时原地替换内容）
        :param fetchers: 社交 fetcher 列表（无论 enabled 与否都传进来，
                         线程内每轮自行判断，从而支持热开关）
        :param forward_cb: forward_cb(platform, posts) -> list[Post]（成功列表）
        :param forward_lock: 与主循环共用的转发锁
        :param alert_cb: alert_cb(platform, failures) 连续失败告警
        """
        self._config = config
        self._fetchers = list(fetchers)
        self._forward = forward_cb
        self._lock = forward_lock
        self._alert = alert_cb
        self._stop_evt = threading.Event()
        self._cond = threading.Condition()
        self._reload_seq = 0
        self._threads: list[threading.Thread] = []
        self._failures: dict[str, int] = {}
        self._sleep_phase_logged: set[str] = set()
        self._maintenance_lock = threading.Lock()
        self._last_maintenance_at = 0.0

    # ── 生命周期 ──────────────────────────────────────────

    @property
    def _cfg(self) -> dict:
        return social_settings(self._config)

    def start(self) -> None:
        if self._threads:
            return
        for f in self._fetchers:
            t = threading.Thread(target=self._worker, args=(f,),
                                 name=f"social-{f.platform_name}", daemon=True)
            t.start()
            self._threads.append(t)
        if self._threads:
            log.info("[social] 🧵 已启动 %s 个平台监控线程: %s",
                     len(self._threads),
                     " · ".join(f.platform_name for f in self._fetchers))

    def notify_config_reload(self) -> None:
        """Wake sleeping scheduler workers so hot-reloaded intervals/switches apply right away."""
        with self._cond:
            self._reload_seq += 1
            self._cond.notify_all()

    def stop(self) -> None:
        self._stop_evt.set()
        with self._cond:
            self._cond.notify_all()
        for f in self._fetchers:
            if hasattr(f, "stop_all"):
                try:
                    f.stop_all()
                except Exception:  # nosec B110
                    pass

    def join(self, timeout: float = 5) -> None:
        for t in self._threads:
            t.join(timeout=timeout)

    # ── 工作线程 ──────────────────────────────────────────

    def _maybe_run_maintenance(self) -> None:
        interval = max(60, int(self._cfg.get("cleanup_interval_seconds", 86400) or 86400))
        now = time.monotonic()
        if self._last_maintenance_at and (now - self._last_maintenance_at) < interval:
            return
        if not self._maintenance_lock.acquire(blocking=False):
            return
        try:
            now = time.monotonic()
            if self._last_maintenance_at and (now - self._last_maintenance_at) < interval:
                return
            self._last_maintenance_at = now
            from src.social.media_cleanup import cleanup_unarchived_social_media

            cleanup_unarchived_social_media(self._config)
        except Exception as exc:
            log.debug("[social] 定期缓存维护跳过: %s", exc)
        finally:
            self._maintenance_lock.release()

    def _wait_between_polls(
        self,
        fetcher: BaseFetcher,
        initial_sleep: float,
        *,
        idle: bool = False,
    ) -> bool:
        """Wait until next poll or config reload/stop; returns True if stop was requested."""
        started = time.monotonic()
        target_sleep = max(0.05 if idle else 5.0, float(initial_sleep))
        with self._cond:
            seen_seq = self._reload_seq
            while not self._stop_evt.is_set():
                elapsed = time.monotonic() - started
                remaining = target_sleep - elapsed
                if remaining <= 0:
                    return False
                self._cond.wait(timeout=remaining)
                if self._stop_evt.is_set():
                    return True
                if self._reload_seq != seen_seq:
                    seen_seq = self._reload_seq
                    if idle:
                        if fetcher.is_enabled:
                            return False
                        target_sleep = max(
                            5.0,
                            float(self._cfg.get("idle_sleep_seconds", 30)),
                        )
                    else:
                        if not fetcher.is_enabled:
                            return False
                        new_interval = max(5.0, float(fetcher.get_interval()))
                        if (time.monotonic() - started) >= new_interval:
                            return False
                        target_sleep = new_interval
        return True

    def _worker(self, fetcher: BaseFetcher) -> None:
        pname = fetcher.platform_name
        # 各平台启动时间错开，避免同时打多个站点
        if self._stop_evt.wait(random.uniform(0, 3)):  # nosec B311
            return

        while not self._stop_evt.is_set():
            cfg = self._cfg
            try:
                if not fetcher.is_enabled:
                    # 平台未启用 → 空转等待（支持配置热开启）
                    if self._wait_between_polls(
                        fetcher,
                        float(cfg.get("idle_sleep_seconds", 30)),
                        idle=True,
                    ):
                        return
                    continue

                # 全局休眠只阻止新的内容轮询。健康检查、告警和已经启动的
                # 直播录制不经过这个线程，因此不会被一起暂停。每次循环重读
                # 配置，热重载后无需重启即可在下一小段等待中生效。
                if self._is_content_sleeping():
                    if pname not in self._sleep_phase_logged:
                        log.info("[%s] 😴 全局内容监控休眠，暂停新一轮轮询", pname)
                        self._sleep_phase_logged.add(pname)
                    if self._wait_for_schedule_wake():
                        return
                    continue
                self._sleep_phase_logged.discard(pname)

                self._poll_once(fetcher)
                self._maybe_run_maintenance()
                self._failures[pname] = 0
                sleep_for = fetcher.get_interval()
            except Exception as e:
                attempted = bool(getattr(e, "attempted", True))
                retry_after = getattr(e, "retry_after", None)
                base = int(cfg.get("error_backoff_seconds", 60))
                cap = int(cfg.get("error_backoff_max", 900))
                max_sleep = max(cap, 1800)
                err_summary = str(e).replace("\n", " ")[:200]
                if not attempted:
                    sleep_for = min(max_sleep, max(5, int(retry_after or base)))
                    log.debug("[%s] 账号仍在退避期内，跳过空转计数（%ss 后重试）: %s", pname, sleep_for, err_summary)
                else:
                    n = self._failures.get(pname, 0) + 1
                    self._failures[pname] = n
                    if _should_warn_failure(n):
                        log.warning("[%s] 异常（连续失败 %s 次）: %s", pname, n, err_summary)
                    else:
                        log.debug("[%s] 异常（连续失败 %s 次）: %s", pname, n, err_summary)
                    if self._alert:
                        try:
                            self._alert(pname, n)
                        except Exception:  # nosec B110
                            pass
                    backoff_sleep = min(cap, base * (2 ** min(n - 1, 5)))
                    if isinstance(retry_after, (int, float)) and retry_after > 0:
                        sleep_for = max(backoff_sleep, min(max_sleep, int(retry_after)))
                    else:
                        sleep_for = backoff_sleep
                    log.info("[%s] ⏳ 异常恢复：%ss 后重试", pname, sleep_for)

            if self._wait_between_polls(fetcher, max(5, int(sleep_for)), idle=False):
                return

    def _wait_for_schedule_wake(self) -> bool:
        """休眠时以短片段等待，返回 True 表示收到停止信号。"""
        while not self._stop_evt.is_set():
            schedule = MonitorSchedule.from_config(self._config)
            remaining = schedule.seconds_until_wake()
            if remaining <= 0:
                return False
            # 最长 30 秒一次，既不会占住退出，也能及时看到热重载后的新边界。
            if self._stop_evt.wait(min(30, max(1, remaining))):
                return True
        return True

    def _is_content_sleeping(self) -> bool:
        """当前是否应暂停新的内容轮询（用于测试和日志契约）。"""
        return MonitorSchedule.from_config(self._config).is_sleeping()

    def _poll_once(self, fetcher: BaseFetcher) -> None:
        """一次轮询：抓取 → 转发（加锁）→ 回写游标。"""
        pname = fetcher.platform_name
        posts: list[Post] = fetcher.fetch()

        succeeded: list[Post] = []
        if posts:
            if self._lock is not None:
                with self._lock:
                    succeeded = self._forward(pname, posts) or []
            else:
                succeeded = self._forward(pname, posts) or []
            try:
                fetcher.mark_synced(succeeded)
            except Exception as e:
                log.warning("[%s] 回写同步状态失败: %s", pname, e)
        else:
            log.debug("[%s] 本轮无新内容", pname)
