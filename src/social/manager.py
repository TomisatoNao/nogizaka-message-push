import logging
import threading

from src.logger import install_stdlib_log_bridge, log_all
from src.social.downloader import MediaDownloader
from src.social.fetchers.instagram_fetcher import InstagramFetcher
from src.social.fetchers.showroom_fetcher import ShowroomFetcher
from src.social.fetchers.tiktok_fetcher import TikTokFetcher
from src.social.fetchers.tiktok_live_fetcher import TikTokLiveFetcher
from src.social.fetchers.x_fetcher import XFetcher
from src.social.forwarder import SocialForwarder
from src.social.scheduler import SocialScheduler
from src.social.service import SocialService
from src.social.store import SocialStore

_store: SocialStore | None = None
_downloader: MediaDownloader | None = None
_forwarder: SocialForwarder | None = None
_service: SocialService | None = None
_scheduler: SocialScheduler | None = None
_shared_config: dict | None = None
_lock = threading.Lock()
_forward_lock = threading.Lock()


def _setup_social_logger() -> None:
    """Delegate social logging solely to the central stdlib log bridge to avoid double output."""
    install_stdlib_log_bridge()
    for name in ("social", "social.forwarder"):
        logger = logging.getLogger(name)
        for h in list(logger.handlers):
            if type(h).__name__ == "_SocialLogBridge":
                logger.removeHandler(h)
    logging.getLogger("social.forwarder").propagate = True


def start_social_service(config: dict) -> SocialScheduler | None:
    """初始化并启动社交媒体监控守护调度器。"""
    global _store, _downloader, _forwarder, _service, _scheduler, _shared_config

    with _lock:
        if _scheduler is not None:
            return _scheduler

        _setup_social_logger()
        _shared_config = config
        _store = SocialStore()
        _downloader = MediaDownloader(config)
        _forwarder = SocialForwarder(config, _downloader, _store)
        _service = SocialService(
            config,
            downloader=_downloader,
            forwarder=_forwarder,
            store=_store,
        )

        # 实例化全部 Fetcher
        fetchers = [
            XFetcher(config, _store, _downloader),
            InstagramFetcher(config, _store, _downloader),
            TikTokFetcher(config, _store, _downloader),
        ]
        live_fetcher = TikTokLiveFetcher(config, _store, _downloader)
        live_fetcher.set_recording_callback(_forwarder.send_recording)
        fetchers.append(live_fetcher)
        showroom_fetcher = ShowroomFetcher(config, _store, _downloader)
        showroom_fetcher.set_recording_callback(_forwarder.send_recording)
        fetchers.append(showroom_fetcher)

        def _forward_callback(platform: str, posts: list):
            succeeded = []
            outcome_counts: dict[str, int] = {}
            unrouted_accounts: list[str] = []
            for p in posts:
                try:
                    operation = _service.process_post(
                        p,
                        translate=None,
                        # Fetcher 通常已经完成媒体下载；下载器会跳过已有文件，
                        # 这里只补齐异常情况下仍缺失的媒体，
                        # 避免监控与手动入口各自维护一套翻译/投递编排。
                        download=True,
                        archive=True,
                    )
                    completed = operation.completed
                    result = operation.delivery
                    outcome = result.outcome if result is not None else (
                        "success" if completed else "error"
                    )
                    outcome_counts[outcome] = outcome_counts.get(outcome, 0) + 1
                    if outcome == "no_route":
                        acc_label = str(
                            p.extra.get("account") or p.extra.get("member_name") or p.author or ""
                        ).strip().lstrip("@")
                        if acc_label and acc_label not in unrouted_accounts:
                            unrouted_accounts.append(acc_label)
                    if completed:
                        succeeded.append(p)
                    elif result is None:
                        log_all(
                            f"⚠️ [{platform}] 动态 {p.post_id} 未投递成功，将在下轮重试",
                            is_error=True,
                        )
                except Exception as ex:
                    outcome_counts["error"] = outcome_counts.get("error", 0) + 1
                    log_all(f"⚠️ [{platform}] 动态 {p.post_id} 推送失败: {type(ex).__name__}", is_error=True)

            if posts:
                labels = (
                    ("success", "完整成功"),
                    ("partial", "部分成功"),
                    ("failed", "全部失败"),
                    ("no_route", "无匹配路由"),
                    ("already_delivered", "已投递"),
                    ("error", "异常"),
                )
                parts = []
                for key, label in labels:
                    cnt = outcome_counts.get(key, 0)
                    if not cnt:
                        continue
                    if key == "no_route" and unrouted_accounts:
                        shown = ", ".join(f"@{a}" for a in unrouted_accounts[:5])
                        suffix = f" 等{len(unrouted_accounts)}个" if len(unrouted_accounts) > 5 else ""
                        parts.append(f"{label} {cnt} ({shown}{suffix})")
                    else:
                        parts.append(f"{label} {cnt}")
                summary = " · ".join(parts)
                log_all(
                    f"📊 [{platform}] 推送汇总 | 待处理 {len(posts)} | "
                    f"完成 {len(succeeded)} | {summary or '无结果'}",
                )
            return succeeded

        _scheduler = SocialScheduler(
            config=config,
            fetchers=fetchers,
            forward_cb=_forward_callback,
            forward_lock=_forward_lock,
        )

        _scheduler.start()
        log_all("🌐 社交媒体监控服务已启动（支持 X / Instagram / TikTok / TikTok Live / SHOWROOM）")
        return _scheduler


def reload_social_service(config: dict | None = None) -> None:
    """热重载社媒监控配置，使所有 Fetcher 的账号列表与配置即时生效。"""
    global _shared_config
    with _lock:
        if config is None:
            import json5
            from src.config.store import get_config_paths
            _, config_path, _, _ = get_config_paths()
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    config = json5.load(f)
            except Exception as e:
                log_all(f"⚠️ 读取 config.json 热重载社媒失败: {e}", is_error=True)
                return

        if _shared_config is not None and isinstance(config, dict):
            stale_keys = set(_shared_config.keys()) - set(config.keys())
            _shared_config.update(config)
            for key in stale_keys:
                _shared_config.pop(key, None)
            if _scheduler is not None:
                _scheduler.notify_config_reload()
            log_all("⚙️ 社交媒体监控配置已热重载（X / Instagram / TikTok / SHOWROOM 即时生效）", is_debug=True)


def get_social_service() -> SocialService | None:
    """返回当前统一社媒服务实例，供轻量入站适配器复用。"""

    with _lock:
        return _service


def get_instagram_monitor_status() -> dict:
    """Return non-secret, in-memory Feed discovery diagnostics."""
    from src.social.ig_safety import get_guard

    with _lock:
        scheduler = _scheduler
        cfg = _shared_config or {}
        if scheduler is None:
            guard = get_guard()
            return {
                "running": False,
                "mode": "disabled",
                "accounts": {},
                "safety": guard.status(cfg),
                "ssr_health": guard.ssr_health_24h(),
            }
        fetcher = next(
            (item for item in scheduler._fetchers if item.platform_name == "instagram"),
            None,
        )
    mode = "disabled"
    if fetcher is not None and getattr(fetcher, "is_enabled", False):
        if getattr(fetcher, "has_cookies", False):
            mode = "cookies"
        elif fetcher.cfg.get("anonymous_ssr_enabled", True) is not False:
            mode = "anonymous_ssr"
        else:
            mode = "paused_no_cookies"
    safety = get_guard().status(cfg)
    ssr_health = get_guard().ssr_health_24h()
    return {
        "running": True,
        "mode": mode,
        "accounts": fetcher.discovery_status() if fetcher is not None else {},
        "safety": safety,
        "ssr_health": ssr_health,
    }


def get_x_monitor_status() -> dict:
    """Return non-secret X timeline discovery diagnostics."""
    with _lock:
        scheduler = _scheduler
        if scheduler is None:
            return {"running": False, "accounts": {}}
        fetcher = next(
            (item for item in scheduler._fetchers if item.platform_name == "x"),
            None,
        )
    return {
        "running": True,
        "accounts": fetcher.discovery_status() if fetcher is not None else {},
    }


def get_showroom_monitor_status() -> dict:
    """Return non-secret SHOWROOM live monitoring diagnostics."""
    with _lock:
        scheduler = _scheduler
        if scheduler is None:
            return {"running": False, "accounts": {}}
        fetcher = next(
            (item for item in scheduler._fetchers if item.platform_name == "showroom"),
            None,
        )
    return {
        "running": True,
        "accounts": fetcher.discovery_status() if fetcher is not None else {},
    }


def stop_social_service():
    """优雅停止社媒监控服务。"""
    global _scheduler, _shared_config, _service, _store
    with _lock:
        if _scheduler:
            _scheduler.stop()
            _scheduler.join(timeout=5)
            _scheduler = None
            _service = None
            _shared_config = None
            log_all("🛑 社交媒体监控服务已停止")
        if _store is not None:
            try:
                _store.close()
            except Exception:  # nosec B110
                pass
            _store = None
