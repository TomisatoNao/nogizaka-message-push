"""
src/security/alerts.py — 私聊安全告警分发与冷却控制

隐私与隔离红线：
  - 严禁向 NapCat QQ 群推送任何安全告警（绝不调用 ``send_alert_message()``）；
  - ``qq_official_bots`` 仅投递至私聊 ``target_openid``（绝不使用 ``group_openid``）；
  - ``tg_bots`` 默认仅允许正整数私聊 ``target_chat``，拒绝群/频道 ID 及 ``@channel``，
    除非该 Bot 显式设置 ``push_security_alert: true``；
  - 同一 ``(event_type, ip)`` 在 ``cooldown_seconds`` 内仅发送一次告警。
"""
from __future__ import annotations

import asyncio
import threading
import time
from typing import Awaitable, Callable, Coroutine, Any

from src.config.store import get_config
from src.logger import log_all
from src.security import get_security_settings
from src.security.geoip import lookup_ip
from src.security.store import get_store

_MAX_COOLDOWN_KEYS = 4096

_cooldown_lock = threading.Lock()
_cooldown_ts: dict[tuple[str, str], float] = {}
_pending_tasks: set[asyncio.Task[Any]] = set()


def _is_private_tg_chat(target_chat: str) -> bool:
    text = str(target_chat or "").strip()
    return text.isdigit() and int(text) > 0


def _is_tg_bot_allowed_for_security(bot: Any) -> bool:
    target_chat = str(getattr(bot, "target_chat", "") or "").strip()
    if not target_chat:
        return False
    if bool(getattr(bot, "push_security_alert", False)):
        return True
    return bool(getattr(bot, "push_alert", False)) and _is_private_tg_chat(target_chat)


def _prune_cooldowns_locked(now_ts: float, cooldown: int) -> None:
    if len(_cooldown_ts) < _MAX_COOLDOWN_KEYS:
        return
    if cooldown <= 0:
        _cooldown_ts.clear()
        return
    cutoff = now_ts - float(cooldown)
    stale = [k for k, ts in _cooldown_ts.items() if ts <= cutoff]
    for k in stale:
        _cooldown_ts.pop(k, None)
    if len(_cooldown_ts) >= _MAX_COOLDOWN_KEYS:
        _cooldown_ts.clear()


async def send_security_alert(
    event_type: str,
    ip: str,
    title: str,
    text: str,
    *,
    now: float | None = None,
) -> bool:
    """向私聊安全告警通道并发投递告警，按 ``(event_type, ip)`` 执行冷却防抖。"""
    alerts_cfg = get_security_settings().alerts
    if not alerts_cfg.enabled:
        return False
    if event_type == "auto_ban" and not alerts_cfg.on_auto_ban:
        return False
    if event_type == "admin_new_ip" and not alerts_cfg.on_admin_new_ip:
        return False

    ip_key = str(ip or "").strip()
    cooldown = max(0, int(alerts_cfg.cooldown_seconds))
    now_ts = time.time() if now is None else float(now)
    key = (str(event_type), ip_key)

    if cooldown > 0:
        with _cooldown_lock:
            last_ts = _cooldown_ts.get(key)
            if last_ts is not None and (now_ts - last_ts) < cooldown:
                return False

    coros: list[Awaitable[bool]] = []
    full_qq_text = f"{title}\n{text}" if title else text

    delivery_cfg = get_config().delivery
    if delivery_cfg.enable_qq_official_bot:
        from src.platforms import qq_official

        for bot in qq_official.get_configured_bots():
            target_openid = str(getattr(bot, "target_openid", "") or "").strip()
            if target_openid and getattr(bot, "push_alert", False):
                coros.append(bot.send_text(full_qq_text))

    if delivery_cfg.enable_tg_bot:
        from src.platforms import tgbot

        for bot in tgbot.get_configured_bots():
            if _is_tg_bot_allowed_for_security(bot):
                coros.append(bot.send_text(text, title=title))

    if not coros:
        return False

    results = await asyncio.gather(*coros, return_exceptions=True)
    delivered = any(res is True for res in results)
    if delivered:
        with _cooldown_lock:
            _prune_cooldowns_locked(now_ts, cooldown)
            _cooldown_ts[key] = now_ts
    return delivered


def _run_coro_sync(coro_factory: Callable[[], Coroutine[Any, Any, Any]]) -> None:
    try:
        asyncio.run(coro_factory())
    except Exception as exc:
        log_all(f"⚠️ 安全告警后台发送异常: {exc}", is_debug=True)


def _on_task_done(task: asyncio.Task[Any]) -> None:
    _pending_tasks.discard(task)
    try:
        exc = task.exception()
    except asyncio.CancelledError:
        return
    if exc is not None:
        log_all(f"⚠️ 安全告警异步任务异常: {exc}", is_debug=True)


def _dispatch_background(coro_factory: Callable[[], Coroutine[Any, Any, Any]]) -> None:
    main_loop: asyncio.AbstractEventLoop | None = None
    try:
        from src.app import get_main_loop

        main_loop = get_main_loop()
    except Exception:
        main_loop = None

    try:
        running_loop = asyncio.get_running_loop()
    except RuntimeError:
        running_loop = None

    if main_loop is not None and main_loop.is_running():
        if running_loop is main_loop:
            task = main_loop.create_task(coro_factory())
            _pending_tasks.add(task)
            task.add_done_callback(_on_task_done)
        else:
            asyncio.run_coroutine_threadsafe(coro_factory(), main_loop)
        return

    if running_loop is not None and running_loop.is_running():
        task = running_loop.create_task(coro_factory())
        _pending_tasks.add(task)
        task.add_done_callback(_on_task_done)
        return

    thread = threading.Thread(
        target=_run_coro_sync,
        args=(coro_factory,),
        name="security-alert-dispatch",
        daemon=True,
    )
    thread.start()


def _safe_geo_label(ip: str) -> str:
    try:
        return lookup_ip(ip).label
    except Exception:
        return ""


def notify_auto_ban(ip: str, reason: str, path: str, ban_seconds: int) -> None:
    """当自动封禁触发时，在后台非阻塞发送私聊安全告警。"""
    alerts_cfg = get_security_settings().alerts
    if not (alerts_cfg.enabled and alerts_cfg.on_auto_ban):
        return

    geo_label = _safe_geo_label(ip)
    geo_line = f"\n归属地: {geo_label}" if geo_label else ""
    title = "🛡️ 安全自动封禁告警"
    text = (
        f"IP: {ip}{geo_line}\n"
        f"原因: {reason}\n"
        f"触发路径: {path}\n"
        f"封禁时长: {int(ban_seconds)} 秒"
    )
    _dispatch_background(lambda: send_security_alert("auto_ban", ip, title, text))


def notify_admin_login_if_new_ip(username: str, ip: str) -> None:
    """记录管理员登录 IP；若为该管理员首次见到的新 IP，则发送私聊安全告警。"""
    ip_str = str(ip or "").strip()
    if not ip_str or ip_str == "?":
        return

    geo_label = _safe_geo_label(ip_str)
    try:
        is_new = get_store().check_and_record_admin_ip(username, ip_str, geo_label)
    except Exception:
        return

    if not is_new:
        return

    alerts_cfg = get_security_settings().alerts
    if not (alerts_cfg.enabled and alerts_cfg.on_admin_new_ip):
        return

    geo_line = f"\n归属地: {geo_label}" if geo_label else ""
    title = "🔐 管理员新 IP 登录提醒"
    text = f"管理员账号: {username}\n登录 IP: {ip_str}{geo_line}"
    _dispatch_background(lambda: send_security_alert("admin_new_ip", ip_str, title, text))


def reset_alert_cooldowns_for_tests() -> None:
    """清空安全告警冷却表供测试隔离使用。"""
    with _cooldown_lock:
        _cooldown_ts.clear()


__all__ = [
    "notify_admin_login_if_new_ip",
    "notify_auto_ban",
    "reset_alert_cooldowns_for_tests",
    "send_security_alert",
]
