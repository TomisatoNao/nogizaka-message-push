# ============================================================
# app.py — 程序入口：初始化所有模块、驱动主轮询循环
# ============================================================
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from concurrent.futures import TimeoutError as FutureTimeoutError
import os
import signal
import sys
from typing import Any
import weakref
import httpx

from src.config.models import thaw_value
from src.config.store import get_config, get_config_paths
from src.config.credentials import (
    ACCOUNT_CREDS,
    clear_loop_state as clear_credentials_loop_state,
    get_token_health,
    get_token_remaining_seconds,
    initialize as init_credentials,
    load_all_accounts,
    refresh_mobile_token,
    refresh_token,
    validate_account_cred,
)
from src.config.watcher import start_watcher
from src import archive, blog_fetcher, fetcher, health, http_pool, tagger, translator
from src.app_modules.daily_summary import (
    DISK_WARN_BYTES,
    SUMMARY_MAX_ATTEMPTS,
    SUMMARY_RETRY_SECONDS,
    _build_daily_summary,
    _daily_summary_loop,
    _dir_size,
    _get_jst_now,
    _send_summary_with_retry,
    _storage_line,
    _to_jst_date,
)
from src.app_modules.message_worker import (
    _MemberCycleResult,
    _calc_sleep_seconds,
    _message_cycle_summary,
    _next_interval,
    _run_cycle,
    _run_loop,
    _wait_or_trigger,
)
from src.app_modules.blog_worker import run_blog_loop
from src.app_modules.process_lock import (
    InstanceAlreadyRunning,
    PID_FILE,
    STOP_FILE,
    _acquire_instance_lock,
    _is_pid_running,
    _is_python_process,
    _kill_pid,
    _release_instance_lock,
    _stop_requested,
)
from src.logger import init_loggers, log_all
from src.monitor_schedule import MonitorSchedule
from src.platforms import napcat, qq_official, tgbot
from src.platforms.napcat_session import (
    NapCatSessionAlertTracker,
    NapCatSessionMonitor,
    classify_status_response,
    resolve_status_endpoint,
)
from src.platforms.napcat_listener import NapCatInboundListener
from src.platforms.qq_official import health_check as qq_official_health_check
from src.social.manager import (
    get_social_service,
    start_social_service,
    stop_social_service,
)
from src.webui import start_webui, start_webui_async  # noqa: F401

# ---- 博客状态 ----
_blog_db: object = None
_blog_client: httpx.AsyncClient | None = None

# 指令监听主事件循环引用与任务状态
_main_loop: asyncio.AbstractEventLoop | None = None
_message_reload_event: asyncio.Event | None = None
_command_listeners: dict[str, tuple[str, asyncio.Task]] = {}
_last_command_status: str = ""
_command_listener_connected: set[str] = set()
_command_reload_expected: dict[str, set[str]] = {}
_command_reload_ready: dict[str, set[str]] = {}
_command_listener_waiters: dict[str, set[str]] = {}
_napcat_inbound_listener: NapCatInboundListener | None = None
_napcat_alert_tracker: NapCatSessionAlertTracker | None = None


def _get_napcat_alert_tracker() -> NapCatSessionAlertTracker:
    global _napcat_alert_tracker
    if _napcat_alert_tracker is None:
        threshold = 3
        try:
            from src.platforms.onebot_qr import load_qr_config

            threshold = load_qr_config().unreachable_alert_threshold
        except Exception:
            threshold = 3
        _napcat_alert_tracker = NapCatSessionAlertTracker(unreachable_threshold=threshold)
    return _napcat_alert_tracker


async def _handle_inbound_bot_offline(event: object) -> None:
    """Handle OneBot inbound ``bot_offline`` notice immediately."""
    tag = ""
    msg = ""
    if isinstance(event, dict) or hasattr(event, "get"):
        tag = str(event.get("tag") or "").strip()  # type: ignore[union-attr]
        msg = str(event.get("message") or "").strip()  # type: ignore[union-attr]
    parts = [p for p in (tag, msg) if p]
    reason = " / ".join(parts) if parts else "OneBot 收到下线通知 (bot_offline)"
    health.get_tracker().record_napcat_session(
        "offline",
        api_reachable=True,
        online=False,
        reason=reason,
    )
    napcat.set_session_state("offline")
    alert_event = _get_napcat_alert_tracker().update("offline")
    if alert_event:
        await _send_napcat_session_alert(alert_event, reason)


def _is_napcat_startup_degraded_reason(reason: str) -> bool:
    """判断启动降级原因是否仅由 NapCat 会话未就绪引起。"""
    return str(reason).strip().startswith("NapCat")


def _reconcile_napcat_startup_recovery(session_state: str) -> str | None:
    """当 NapCat 会话恢复 online 时，自动清除启动阶段的 NapCat 降级项。"""
    if str(session_state or "").strip().lower() != "online":
        return None
    recovered = health.get_tracker().clear_startup_degraded_reasons(
        _is_napcat_startup_degraded_reason
    )
    if recovered:
        log_all(f"🚦 启动状态已自动恢复：{recovered}（NapCat 会话已上线）")
    return recovered


# ──────────────────────────────────────────────
# 启动监控项检查与工作负载判定
# ──────────────────────────────────────────────
def _message_monitor_enabled() -> bool:
    """读取 Message 监控开关；缺失时采用首次运行的安全默认值 False。"""
    return get_config().monitor.message_monitor_enabled


def _valid_monitors() -> list[dict]:
    """返回具备账号与成员 ID 的有效 Message 监控项。"""
    return [
        dict(member) for member in get_config().monitor.monitor_list
        if isinstance(member, Mapping) and member.get("account_id") and member.get("m_id")
    ]


def _required_account_ids() -> list[str]:
    """返回当前有效监控项真正需要的账号，不把账号池预设当成已启用任务。"""
    return sorted({str(member["account_id"]).strip() for member in _valid_monitors()})


def _has_configured_workload() -> bool:
    """判断是否至少配置了一项会实际工作的监控任务。"""
    cfg_snap = get_config()
    if _message_monitor_enabled() and _valid_monitors():
        return True
    blog_cfg = cfg_snap.monitor.blog_monitor
    if isinstance(blog_cfg, Mapping) and blog_cfg.get("enabled", False):
        return True
    platforms = cfg_snap.social.platforms
    return isinstance(platforms, Mapping) and any(
        isinstance(item, Mapping) and item.get("enabled", False)
        for item in platforms.values()
    )


def _initial_admin_banner(admin_user: str, admin_pw: str, web_port: int) -> str:
    """生成一次性的初始管理员提示，避免隐式字符串拼接造成重复输出。"""
    return "\n".join([
        "",
        "=" * 70,
        "🔑 系统首次运行：已为您自动创建初始管理员账号！",
        f"   • 用户名:   {admin_user}",
        f"   • 初始密码: {admin_pw}",
        f"   • Web 管理端: http://127.0.0.1:{web_port}/",
        "",
        "⚠️ 请妥善保存初始密码！若遗忘，可在终端执行：",
        f"   python tools/manage_users.py passwd {admin_user}",
        "=" * 70,
        "",
    ])


def _alert_group_for_account(acc_id: str) -> int:
    """该账号的告警目标群号。
    账号下所有成员都没配 QQ 群（纯 TG 推送）时返回 0，告警将只走 TG / 官方 Bot。"""
    for m in get_config().monitor.monitor_list:
        if m.get("account_id") == acc_id and m.get("target_groups"):
            return m["target_groups"][0]
    return 0


async def _send_napcat_session_alert(event: str, reason: str = "") -> bool:
    """通过现有系统告警路由通知 NapCat 会话离线/恢复。

    NapCat 账号掉线时，其自身群路由可能无法发送，因此这里复用
    ``send_alert_message`` 的全量告警路由（Telegram、官方 QQ Bot 以及
    仍可用的 NapCat 路由）。调用边界隔离异常，不能让告警故障影响会话
    巡检任务本身。
    """

    normalized = str(event or "").lower()
    if normalized == "offline":
        detail = str(reason or "QQ 账号当前离线").replace("\r", " ").replace("\n", " ").strip()
        detail = detail[:160] + ("…" if len(detail) > 160 else "")
        text = (
            "NapCat QQ 会话已离线（可能是 KickedOffline/账号登录失效）。"
            f"探针原因：{detail}。请在 NapCat 中重新登录。"
        )
    elif normalized == "recovered":
        text = "NapCat QQ 会话已恢复在线，离线熔断已解除。"
    else:
        return False

    try:
        # send_alert_message 当前会按每条路由的 push_alert 配置广播；
        # 0 仅作为兼容参数，避免与账号级告警目标耦合。
        from src.notifier import send_alert_message

        delivered = await send_alert_message(0, text)
    except Exception as exc:  # 告警不能反向打断会话巡检
        log_all(
            f"⚠️ NapCat 会话告警发送异常 | event={normalized} | "
            f"error={type(exc).__name__}: {exc}",
            is_warning=True,
            exc=exc,
        )
        return False

    if normalized == "offline":
        try:
            from src.platforms.onebot_qr import capture_login_qr_png, load_qr_config

            qr_cfg = load_qr_config()
            if qr_cfg.enabled and qr_cfg.alert_send_snapshot:
                png_bytes = await capture_login_qr_png(qr_cfg)
                from src.notifier import send_private_alert_image

                img_ok = await send_private_alert_image(
                    png_bytes,
                    filename="onebot_login_qr.png",
                )
                if img_ok:
                    log_all("✅ OneBot 掉线登录画面已私聊推送", is_debug=True)
                else:
                    log_all(
                        "⚠️ OneBot 掉线登录画面未送达（请检查官方 Bot/TG 私聊告警通道）",
                        is_warning=True,
                    )
        except Exception as qr_exc:
            log_all(
                f"⚠️ OneBot 掉线抓图发送失败（不影响文字告警） | error={type(qr_exc).__name__}: {qr_exc}",
                is_warning=True,
            )

    if delivered:
        log_all(
            f"✅ NapCat 会话告警已发送 | event={normalized}",
            is_debug=True,
        )
    else:
        log_all(
            f"⚠️ NapCat 会话告警未送达 | event={normalized} | "
            "请检查告警渠道的 push_alert 配置",
            is_warning=True,
        )
    return delivered


# ──────────────────────────────────────────────
# 启动健康检查
# ──────────────────────────────────────────────
async def _health_check(qq_client: httpx.AsyncClient) -> bool:
    """
    启动时检查：
      1. 已启用的 QQ 推送通道是否可用
      2. MONITOR_LIST 里每个 account_id 是否都已加载凭证

    未配置项使用 INFO/WARN 表示等待配置；已启用服务的真实连通性故障
    使用 ERROR 记录，但都不阻止程序启动，让运维人员能区分“未配置”和“故障”。
    """
    all_ok = True
    setup_reasons: list[str] = []
    degraded_reasons: list[str] = []
    delivery = get_config().delivery
    napcat_enabled = delivery.enable_napcat_qq
    official_enabled = delivery.enable_qq_official_bot
    tg_enabled = delivery.enable_tg_bot

    if not napcat_enabled and not official_enabled and not tg_enabled:
        log_all("🟡 推送通道尚未启用，等待配置（当前不会发送成员消息）")
        setup_reasons.append("尚未启用推送通道")

    # ── 检查 NapCat 连通性 ────────────────────────────────
    if napcat_enabled:
        bot_api = delivery.qq_bot_api
        try:
            # 与实际发送请求保持同一套基地址/Token 解析规则；新版 Token
            # 独立配置，旧版完整 URL 仍由探针兼容解析。
            status_url, napcat_headers = resolve_status_endpoint(bot_api)
            resp = await qq_client.get(status_url, headers=napcat_headers)
            body = None
            try:
                body = resp.json()
            except Exception:
                pass
            state, online, reason = classify_status_response(
                int(getattr(resp, "status_code", 0) or 0),
                body,
                getattr(resp, "text", ""),
            )
            if state == "online":
                log_all("🟢 NapCat QQ 会话探针正常（实际发送状态待真实投递确认）")
                health.get_tracker().record_channel("napcat", True)
                health.get_tracker().record_napcat_session(
                    state,
                    api_reachable=bool(getattr(resp, "status_code", 0)),
                    online=online,
                    reason=reason or "启动探针通过",
                )
            elif state == "offline":
                log_all("🟡 NapCat QQ 接口可达，但 QQ 账号当前离线", is_warning=True)
                health.get_tracker().record_channel("napcat", False, "QQ 账号离线")
                health.get_tracker().record_napcat_session(
                    state,
                    api_reachable=bool(getattr(resp, "status_code", 0)),
                    online=online,
                    reason=reason or "QQ 账号离线",
                )
                all_ok = False
                degraded_reasons.append("NapCat QQ 账号离线")
            elif state == "unknown":
                # HTTP 200 但响应缺少可验证的 online 字段时，不能再把
                # “接口有响应”当成“QQ 会话正常”，否则实际 sendMsg
                # 失败会被健康页掩盖。
                log_all(
                    f"🟡 NapCat QQ 接口可达，但会话状态未知（HTTP {resp.status_code}）",
                    is_warning=True,
                )
                health.get_tracker().record_channel("napcat", False, "status_unknown")
                health.get_tracker().record_napcat_session(
                    state,
                    api_reachable=bool(getattr(resp, "status_code", 0)),
                    online=online,
                    reason=reason or "响应缺少 online 状态",
                )
                all_ok = False
                degraded_reasons.append("NapCat 会话状态未知")
            else:
                log_all(f"🟡 NapCat QQ 返回 HTTP {resp.status_code}，可能运行异常", is_error=True)
                health.get_tracker().record_channel("napcat", False, f"HTTP {resp.status_code}")
                health.get_tracker().record_napcat_session(
                    state,
                    api_reachable=bool(getattr(resp, "status_code", 0)),
                    online=online,
                    reason=reason or f"HTTP {resp.status_code}",
                )
                all_ok = False
                degraded_reasons.append(f"NapCat 返回 HTTP {resp.status_code}")
        except Exception as e:
            log_all(f"🔴 NapCat QQ 无法连接 ({type(e).__name__})，请确认 napcat/lagrange 已启动", is_error=True)
            health.get_tracker().record_channel("napcat", False, "无法连接")
            health.get_tracker().record_napcat_session(
                "unreachable",
                api_reachable=False,
                reason="启动探针无法连接",
                consecutive_failures=1,
            )
            all_ok = False
            degraded_reasons.append("NapCat 无法连接")
    else:
        log_all("⏸️ NapCat QQ 推送未启用", is_debug=True)

    # ── 检查官方 QQ Bot 凭证 ──────────────────────────────
    if official_enabled:
        if not qq_official.has_bots():
            log_all("⚠️ QQ 官方 Bot 已启用，但尚未配置有效 Bot", is_warning=True)
            all_ok = False
            setup_reasons.append("QQ 官方 Bot 尚未配置")
        elif not await qq_official.health_check():
            all_ok = False
            degraded_reasons.append("QQ 官方 Bot 凭证检查失败")
    else:
        log_all("⏸️ 官方 QQ Bot 推送未启用", is_debug=True)

    # ── 检查 TG Bot 连通性 ──────────────────────────────────
    if tg_enabled:
        if not tgbot.get_configured_bots():
            log_all(
                "⚠️ Telegram Bot 已启用，但没有配置可用的专属 Token，"
                "请在每个 Bot 的环境变量中填写 <Bot名称大写>_TOKEN",
                is_warning=True,
            )
            all_ok = False
            setup_reasons.append("Telegram Bot 专属凭证未配置")
        elif await tgbot.health_check():
            health.get_tracker().record_channel("tg", True)
        else:
            health.get_tracker().record_channel("tg", False, "无法连接")
            all_ok = False
            degraded_reasons.append("Telegram Bot 无法连接")
    else:
        log_all("⏸️ TG Bot 推送未启用", is_debug=True)

    # ── 检查每个成员至少有一个可用推送目标 ──────────────────
    if _message_monitor_enabled():
        monitors = _valid_monitors()
        if not monitors:
            log_all("ℹ️ Message 监控已启用但尚未配置有效成员，等待配置")
            setup_reasons.append("尚未配置监控成员")
        else:
            official_covers_all = official_enabled and qq_official.has_bots()
            tg_ready = tg_enabled and bool(tgbot.get_configured_bots())
            orphans = [] if official_covers_all else [
                str(member.get("m_name") or member.get("m_id")) for member in monitors
                if not (napcat_enabled and member.get("target_groups"))
                and not (tg_ready and (member.get("tg_chat_id") or "").strip())
            ]
            if orphans:
                log_all(
                    "⚠️ 以下成员尚未配置有效推送目标（可稍后在管理端补充）："
                    f"{' · '.join(orphans)}",
                    is_warning=True,
                )
                all_ok = False
                setup_reasons.append(f"{len(orphans)} 个成员缺少推送目标")

            # ── 只检查当前有效监控项需要的账号凭证 ─────────────
            needed = set(_required_account_ids())
            missing = needed - set(ACCOUNT_CREDS.keys())
            if missing:
                log_all(f"⚠️ 以下监控账号尚未配置凭证：{'、'.join(sorted(missing))}", is_warning=True)
                all_ok = False
                setup_reasons.append(f"{len(missing)} 个监控账号缺少凭证")

            invalid = []
            for acc_id in sorted(needed - missing):
                ok, reason = validate_account_cred(acc_id)
                if not ok:
                    invalid.append(f"{acc_id}（{reason}）")

            if invalid:
                log_all(f"⚠️ 以下监控账号凭证尚未就绪：{'；'.join(invalid)}", is_warning=True)
                all_ok = False
                setup_reasons.append(f"{len(invalid)} 个监控账号凭证待完善")
            elif not missing:
                log_all(f"🟢 监控账号凭证完整（已加载 {len(ACCOUNT_CREDS)} 个凭证，其中 {len(needed)} 个处于活跃监控）")
                for acc_id in sorted(needed):
                    token_health = get_token_health(acc_id)
                    # 访问 Token 过期但尚未进入本轮巡查时，只表示等待自动
                    # 续期；不要在健康追踪器中制造“Token 刷新失败”的持久错误。
                    if (
                        token_health.get("remaining") is not None
                        and token_health.get("status") not in {"pending_renewal", "incomplete", "unknown"}
                    ):
                        health.get_tracker().record_token(
                            acc_id, token_health["remaining"]
                        )
    else:
        log_all("ℹ️ Message 监控尚未启用，跳过账号握手、成员目标和凭证检查")
        if not _has_configured_workload():
            setup_reasons.append("尚未启用监控任务")

    if degraded_reasons:
        startup_state = "DEGRADED"
        startup_reasons = degraded_reasons + setup_reasons
    elif setup_reasons:
        startup_state = "SETUP_REQUIRED"
        startup_reasons = setup_reasons
    else:
        startup_state = "READY"
        startup_reasons = []
    health.get_tracker().set_startup_state(
        startup_state,
        startup_reasons,
        degraded_reasons=degraded_reasons,
        setup_reasons=setup_reasons,
    )
    log_all(
        f"🚦 启动状态：{startup_state}"
        + (f"（{'；'.join(startup_reasons)}）" if startup_reasons else ""),
        is_warning=startup_state == "DEGRADED",
    )

    return all_ok


def _install_stop_handlers(stop_event: asyncio.Event) -> None:
    """注册 SIGTERM / SIGINT → 优雅停止。"""
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            try:
                signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop_event.set))
            except (ValueError, OSError):
                pass


async def _init_accounts() -> None:
    """启动时为当前 Message 监控引用的账号并发执行初始 Token 刷新与握手。"""
    if not _message_monitor_enabled():
        log_all("ℹ️ Message 监控尚未启用，跳过账号初始握手", is_debug=True)
        return

    needed = _required_account_ids()
    if not needed:
        log_all("ℹ️ Message 监控已启用但尚未配置有效成员，跳过账号初始握手")
        return

    async def _init_one(acc_id: str, acc_cfg: Mapping[str, Any]) -> None:
        is_mobile = acc_cfg.get("auth_method") == "mobile"
        remaining = get_token_remaining_seconds(acc_id)
        if remaining is not None and remaining > 60:
            log_all(f"🔑 账号 {acc_id} Token 有效（剩余 {int(remaining)}s），跳过初始化")
            return
        target_group = _alert_group_for_account(acc_id)
        if is_mobile:
            log_all(f"🔑 移动端账号 {acc_id} 执行初始 Token 刷新...")
            await refresh_mobile_token(acc_id, target_group)
        else:
            log_all(f"🔑 Web 账号 {acc_id} 执行初始 Token 刷新与握手...")
            await refresh_token(acc_id, target_group)

    tasks = []
    accounts = get_config().monitor.accounts
    for acc_id in needed:
        acc_cfg = accounts.get(acc_id)
        if not isinstance(acc_cfg, Mapping):
            log_all(f"⚠️ 监控账号 {acc_id} 未定义，跳过初始握手", is_warning=True)
            continue
        tasks.append(_init_one(acc_id, acc_cfg))
    if tasks:
        await asyncio.gather(*tasks)


# ──────────────────────────────────────────────
# 官方 Bot 指令监听与生命周期管理
# ──────────────────────────────────────────────
def set_main_loop(loop: asyncio.AbstractEventLoop | None) -> None:
    global _main_loop
    _main_loop = loop


def get_main_loop() -> asyncio.AbstractEventLoop | None:
    return _main_loop


def get_command_listeners() -> dict[str, tuple[str, asyncio.Task]]:
    return _command_listeners


def _record_reload_component(
    reload_id: str | None,
    component_id: str,
    state: str,
    *,
    reason_code: str | None = None,
    progress: dict | None = None,
) -> None:
    if not reload_id:
        return
    from src.webui_modules.reload_status import record_component

    record_component(reload_id, component_id, state, reason_code=reason_code, progress=progress)


def _apply_reload_component(reload_id: str | None, component_id: str, action) -> bool:
    """Run one synchronous reconfiguration step and record a safe result."""
    try:
        result = action()
    except Exception as exc:
        _record_reload_component(reload_id, component_id, "failed", reason_code="component_exception")
        log_all(f"⚠️ 配置重载组件失败: {component_id} ({type(exc).__name__}: {exc})", is_error=True, exc=exc)
        return False
    if result is False:
        _record_reload_component(reload_id, component_id, "failed", reason_code="component_reported_failure")
        return False
    _record_reload_component(reload_id, component_id, "completed")
    return True


def _command_listener_connected_event(app_id: str) -> None:
    _command_listener_connected.add(app_id)
    desired_count = len(_command_listeners)
    connected_count = len(_command_listener_connected)
    log_all(
        f"🟢 官方 Bot 指令监听已连接: {app_id[:6]}...（{connected_count}/{desired_count} 个应用已连接）",
        is_debug=True,
    )
    for reload_id in list(_command_listener_waiters.get(app_id, ())):
        expected = _command_reload_expected.get(reload_id, set())
        ready = _command_reload_ready.setdefault(reload_id, set())
        ready.add(app_id)
        state = "completed" if expected and ready >= expected else "pending"
        _record_reload_component(
            reload_id,
            "qq_command_listener",
            state,
            progress={"ready": len(ready & expected), "expected": len(expected)},
        )
        if state == "completed":
            _drop_command_reload_tracking(reload_id)


def _drop_command_reload_tracking(reload_id: str) -> None:
    _command_reload_expected.pop(reload_id, None)
    _command_reload_ready.pop(reload_id, None)
    for app_id in list(_command_listener_waiters):
        waiting = _command_listener_waiters[app_id]
        waiting.discard(reload_id)
        if not waiting:
            _command_listener_waiters.pop(app_id, None)


def _command_listener_task_done(app_id: str, task: asyncio.Task) -> None:
    current = _command_listeners.get(app_id)
    if current is not None and current[1] is not task:
        if not task.cancelled():
            try:
                task.exception()
            except (asyncio.CancelledError, Exception):
                pass
        return
    if current is not None and current[1] is task:
        _command_listeners.pop(app_id, None)
    _command_listener_connected.discard(app_id)
    waiting = list(_command_listener_waiters.pop(app_id, ()))
    for reload_id in waiting:
        _record_reload_component(reload_id, "qq_command_listener", "failed", reason_code="listener_task_ended")
        _drop_command_reload_tracking(reload_id)
    if not task.cancelled():
        try:
            task_exc = task.exception()
            if task_exc is not None:
                log_all(
                    f"⚠️ 官方 Bot 指令监听任务异常退出 ({app_id[:6]}...): {type(task_exc).__name__}: {task_exc}",
                    is_error=True,
                    exc=task_exc,
                    module="qq_commands",
                )
        except (asyncio.CancelledError, Exception):
            pass


def _sync_command_listeners(reload_id: str | None = None) -> None:
    """按当前配置增删官方 Bot 指令监听任务（必须在事件循环里调用）。"""
    try:
        _sync_command_listeners_impl(reload_id)
    except Exception as exc:
        _record_reload_component(reload_id, "qq_command_listener", "failed", reason_code="component_exception")
        log_all(f"⚠️ 官方 Bot 指令监听同步失败 ({type(exc).__name__}: {exc})", is_error=True, exc=exc)
        if reload_id is None:
            raise


def _sync_command_listeners_impl(reload_id: str | None = None) -> None:
    global _last_command_status
    from src import qq_commands
    from src.qq_openid import listen_forever

    if reload_id:
        for previous_id in list(_command_reload_expected):
            if previous_id != reload_id:
                _record_reload_component(previous_id, "qq_command_listener", "unconfirmed", reason_code="listener_superseded")
                _drop_command_reload_tracking(previous_id)

    delivery = get_config().delivery
    enabled = delivery.qq_commands_enabled
    desired: dict[str, str] = {}
    bot_names: dict[str, str] = {}
    bot_configs = [b for b in delivery.qq_official_bots if isinstance(b, Mapping)]
    total_configs = len([b for b in bot_configs if b.get("app_id")])
    conflicts = []
    if enabled:
        for bot in bot_configs:
            app_id = bot.get("app_id")
            secret = bot.get("client_secret")
            if app_id and secret:
                if app_id in desired and desired[app_id] != secret:
                    conflicts.append(app_id)
                    continue
                desired.setdefault(app_id, secret)
                bot_names.setdefault(app_id, bot.get("name") or app_id)
        if conflicts:
            log_all(
                f"⚠️ 官方 Bot 配置冲突: 存在 {len(conflicts)} 个相同 App ID 但 Client Secret 不一致的配置项，已使用首个有效凭证",
                is_warning=True,
            )

    for app_id, (secret, task) in list(_command_listeners.items()):
        if desired.get(app_id) != secret or task.done():
            task.cancel()
            del _command_listeners[app_id]
            _command_listener_connected.discard(app_id)

    for app_id in desired:
        if app_id in _command_listeners:
            continue
        task = asyncio.create_task(listen_forever(
            app_id,
            desired[app_id],
            qq_commands.handle,
            bot_name=bot_names.get(app_id, ""),
            on_connected=lambda listener_id=app_id: _command_listener_connected_event(listener_id),
        ))
        _command_listeners[app_id] = (desired[app_id], task)
        task.add_done_callback(lambda done, listener_id=app_id: _command_listener_task_done(listener_id, done))

    if not enabled:
        status, is_error = "", False
    elif not desired:
        status, is_error = ("⚠️ Bot 指令已启用，但没有任何填好 App ID + Client Secret 的"
                            "官方 Bot，指令监听未启动"), True
    elif not qq_commands.allowed_senders():
        status, is_error = ("⚠️ Bot 指令已启用，但白名单为空（既无 target_openid 也无 "
                            "qq_commands.allow_openids），将不响应任何人的指令"), True
    else:
        connected_now = len(_command_listener_connected & set(desired))
        status, is_error = (
            f"🤖 官方 Bot 指令监听任务已启动（配置项 {total_configs}，独立应用 {len(desired)}，已连接 {connected_now}）",
            False,
        )
    if status and status != _last_command_status:
        log_all(status, is_error=is_error)
    _last_command_status = status

    if not reload_id:
        return
    if not enabled:
        _record_reload_component(reload_id, "qq_command_listener", "not_required", reason_code="listener_disabled")
        return
    if not desired:
        _record_reload_component(reload_id, "qq_command_listener", "failed", reason_code="component_reported_failure")
        return
    expected = set(desired)
    ready = expected & _command_listener_connected
    _command_reload_expected[reload_id] = expected
    _command_reload_ready[reload_id] = ready
    state = "completed" if ready >= expected else "pending"
    _record_reload_component(
        reload_id, "qq_command_listener", state,
        progress={"ready": len(ready), "expected": len(expected)},
    )
    if state == "completed":
        _drop_command_reload_tracking(reload_id)
    else:
        for app_id in expected - ready:
            _command_listener_waiters.setdefault(app_id, set()).add(reload_id)


_napcat_inbound_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)


def _get_napcat_inbound_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _napcat_inbound_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _napcat_inbound_locks[loop] = lock
    return lock


async def _sync_napcat_inbound_listener(reload_id: str | None = None) -> bool:
    """按当前配置启停 NapCat 入站社媒链接监听。"""

    global _napcat_inbound_listener
    async with _get_napcat_inbound_lock():
        if _napcat_inbound_listener is None:
            _napcat_inbound_listener = NapCatInboundListener(
                config_provider=lambda: thaw_value(get_config().to_flat_dict()),
                service_provider=get_social_service,
                on_bot_offline=_handle_inbound_bot_offline,
                logger=log_all,
            )
        try:
            _napcat_inbound_listener.set_bot_offline_callback(_handle_inbound_bot_offline)
            settings = _napcat_inbound_listener._settings()
            desired = bool(settings.get("enabled", False)) and _napcat_inbound_listener._napcat_enabled()
            token_configured = (
                bool(os.getenv("NAPCAT_EVENT_TOKEN", "").strip())
                if _napcat_inbound_listener._event_token_from_env
                else bool(_napcat_inbound_listener._event_token)
            )
            if not desired:
                await _napcat_inbound_listener.reconcile()
                _record_reload_component(reload_id, "napcat_inbound_listener", "not_required", reason_code="listener_disabled")
                return False
            if not token_configured:
                await _napcat_inbound_listener.reconcile()
                _record_reload_component(reload_id, "napcat_inbound_listener", "failed", reason_code="missing_event_token")
                return False
            applied = await _napcat_inbound_listener.reconcile()
            _record_reload_component(
                reload_id,
                "napcat_inbound_listener",
                "completed" if applied else "failed",
                reason_code=None if applied else "listener_start_failed",
            )
            return applied
        except Exception as exc:
            _record_reload_component(reload_id, "napcat_inbound_listener", "failed", reason_code="component_exception")
            log_all(f"⚠️ NapCat 入站监听同步失败: {type(exc).__name__}: {exc}", is_error=True, exc=exc)
            return False


def _schedule_napcat_inbound_listener(reload_id: str | None = None) -> None:
    """在主事件循环线程中异步执行入站监听热重载。"""
    try:
        task = asyncio.create_task(_sync_napcat_inbound_listener(reload_id), name="napcat-inbound-reconcile")
        if reload_id:
            task.add_done_callback(lambda done: _napcat_reload_task_done(reload_id, done))
    except RuntimeError:
        _record_reload_component(reload_id, "napcat_inbound_listener", "failed", reason_code="no_event_loop")


def _napcat_reload_task_done(reload_id: str, task: asyncio.Task) -> None:
    if not task.cancelled():
        return
    _record_reload_component(reload_id, "napcat_inbound_listener", "failed", reason_code="listener_task_ended")


def _on_config_reload(success: bool = True, *, reload_id: str | None = None) -> None:
    """config.json 热重载后的补偿动作（由 watchdog 线程调用）。"""
    if not success:
        return
    if reload_id:
        from src.webui_modules.reload_status import begin_component_tracking
        begin_component_tracking(reload_id)
    log_all("🔄 检测到配置文件变动，正在热重载系统组件...")
    _apply_reload_component(reload_id, "loggers", init_loggers)
    _apply_reload_component(reload_id, "accounts", load_all_accounts)

    cfg_snap = get_config()
    delivery = cfg_snap.delivery
    if not delivery.enable_tg_bot:
        tgbot.initialize()
        _record_reload_component(reload_id, "telegram_bots", "not_required", reason_code="listener_disabled")
    else:
        _apply_reload_component(reload_id, "telegram_bots", tgbot.initialize)

    configured_qq_bots = [
        bot for bot in delivery.qq_official_bots
        if isinstance(bot, Mapping) and bot.get("app_id")
    ]
    if not configured_qq_bots:
        qq_official.reload()
        _record_reload_component(reload_id, "qq_official_bots", "not_required", reason_code="listener_disabled")
    else:
        _apply_reload_component(reload_id, "qq_official_bots", qq_official.reload)

    # 配置热重载后，若首次启动为 SETUP_REQUIRED 且现已具备有效监控任务，切换至 READY 以启用真实存活探针。
    try:
        tracker = health.get_tracker()
        if getattr(tracker, "_startup_state", "") == "SETUP_REQUIRED" and _has_configured_workload():
            tracker.set_startup_state("READY", [])
            log_all("🚦 检测到监控任务已配置，启动状态更新为 READY")
    except Exception:  # nosec B110
        pass

    try:
        from src.social.manager import reload_social_service
        if get_social_service() is None:
            _record_reload_component(reload_id, "social_config", "not_required", reason_code="listener_disabled")
        else:
            _apply_reload_component(reload_id, "social_config", reload_social_service)
    except Exception as exc:
        _record_reload_component(reload_id, "social_config", "failed", reason_code="component_exception")
        log_all(f"⚠️ 热重载社媒监控配置失败 ({type(exc).__name__}: {exc})", is_error=True, exc=exc)

    loop = _main_loop
    command_enabled = delivery.qq_commands_enabled
    command_desired = any(
        isinstance(bot, Mapping) and bot.get("app_id") and bot.get("client_secret")
        for bot in delivery.qq_official_bots
    )
    if loop is None or loop.is_closed():
        _record_reload_component(
            reload_id, "qq_command_listener",
            "failed" if command_enabled and command_desired else "not_required",
            reason_code="no_event_loop" if command_enabled and command_desired else "listener_disabled",
        )
        inbound = delivery.napcat_inbound
        inbound_enabled = isinstance(inbound, Mapping) and bool(inbound.get("enabled", False))
        napcat_enabled = delivery.enable_napcat_qq
        enabled = inbound_enabled and napcat_enabled
        _record_reload_component(
            reload_id,
            "napcat_inbound_listener",
            "failed" if enabled else "not_required",
            reason_code="no_event_loop" if enabled else "listener_disabled",
        )
        return
    try:
        loop.call_soon_threadsafe(_sync_command_listeners, reload_id)
        loop.call_soon_threadsafe(_schedule_napcat_inbound_listener, reload_id)
        if _message_reload_event is not None:
            loop.call_soon_threadsafe(_message_reload_event.set)
    except RuntimeError:
        _record_reload_component(
            reload_id, "qq_command_listener",
            "failed" if command_enabled and command_desired else "not_required",
            reason_code="event_loop_closed" if command_enabled and command_desired else "listener_disabled",
        )
        _record_reload_component(reload_id, "napcat_inbound_listener", "failed", reason_code="event_loop_closed")


# ──────────────────────────────────────────────
# WebUI 回调处理（线程安全调度至主事件循环）
# ──────────────────────────────────────────────
def _resolve_test_push_wait_timeout(channel: str) -> float:
    wait_timeout = 45.0
    if channel == "napcat":
        try:
            wait_timeout = min(
                305.0,
                max(1.0, float(get_config().delivery.napcat_send_timeout_seconds)) + 5.0,
            )
        except (TypeError, ValueError):
            wait_timeout = 50.0
    return wait_timeout


async def handle_test_push_async(channel: str, target: str, text: str) -> tuple[bool, str]:
    """原生异步测试推送（FastAPI 嵌入式主循环直接 await，零跨线程桥接）。"""
    delivery = get_config().delivery
    try:
        if channel == "tg":
            if not delivery.enable_tg_bot:
                return False, "TG 通道未启用"
            bots = tgbot.get_configured_bots()
            bot = next((b for b in bots if b.name == target), None)
            if not bot:
                return False, f"找不到指定的 TG Bot: {target}"
            coro = bot.send_text(text)
        elif channel == "napcat":
            if not delivery.enable_napcat_qq:
                return False, "NapCat 通道未启用"
            chain = [{"type": "text", "data": {"text": text}}]
            coro = napcat.send_qq_message(int(target), chain)
        elif channel in ("qq_official", "official"):
            if not delivery.enable_qq_official_bot:
                return False, "QQ 官方 Bot 通道未启用"
            parts = target.split("|")
            if len(parts) != 2:
                return False, "无效的目标格式"
            bot_name, mode = parts[0], parts[1]
            bots = qq_official.get_configured_bots()
            bot = next((b for b in bots if b.name == bot_name), None)
            if not bot:
                return False, f"找不到指定的官方 Bot: {bot_name}"
            if mode == "group":
                if not bot.group_openid:
                    return False, "未配置群 openid"
                coro = bot.send_group_text(bot.group_openid, text)
            else:
                if not bot.target_openid:
                    return False, "未配置单聊 openid"
                coro = bot.send_private_text(bot.target_openid, text)
        else:
            return False, f"不支持的通道: {channel}"

        wait_timeout = _resolve_test_push_wait_timeout(channel)
        ok = await asyncio.wait_for(coro, timeout=wait_timeout)
        if ok:
            err = ""
        elif channel == "napcat":
            snapshot = napcat.get_send_gate_snapshot()
            error_code = (
                snapshot.get("last_error")
                or snapshot.get("blocked_reason")
                or "delivery_failed"
            )
            err = f"{error_code}（NapCat 接口可达，但 QQNT 发送未完成）"
        else:
            err = "发送失败（详见日志）"
    except asyncio.TimeoutError:
        if channel == "napcat":
            napcat.record_send_timeout(target)
            ok, err = False, "timeout（NapCat 单路发送超时，已记录并进入恢复流程）"
        else:
            ok, err = False, "timeout（发送超时）"
    except Exception as e:
        ok, err = False, f"{type(e).__name__}: {e}"
    health.get_tracker().record_channel(channel, ok, err or None)
    return ok, err


def handle_test_push(channel: str, target: str, text: str, loop: asyncio.AbstractEventLoop | None = None) -> tuple[bool, str]:
    """网页「测试推送」同步兼容回调（供 legacy HTTP 线程调度至主事件循环）。"""
    active_loop = loop or _main_loop
    if active_loop is None or active_loop.is_closed():
        return False, "主事件循环未就绪"
    try:
        running_loop = asyncio.get_running_loop()
    except RuntimeError:
        running_loop = None
    if running_loop is active_loop:
        return False, "检测到同循环同步重入，请使用异步测试推送入口"
    wait_timeout = _resolve_test_push_wait_timeout(channel) + 2.0
    try:
        fut = asyncio.run_coroutine_threadsafe(
            handle_test_push_async(channel, target, text),
            active_loop,
        )
        return fut.result(timeout=wait_timeout)
    except FutureTimeoutError:
        try:
            fut.cancel()
        except (UnboundLocalError, AttributeError):
            pass
        if channel == "napcat":
            napcat.record_send_timeout(target)
            ok, err = False, "timeout（NapCat 单路发送超时，已记录并进入恢复流程）"
        else:
            ok, err = False, "timeout（发送超时）"
        health.get_tracker().record_channel(channel, ok, err)
        return ok, err
    except Exception as e:
        ok, err = False, f"{type(e).__name__}: {e}"
        health.get_tracker().record_channel(channel, ok, err)
        return ok, err


async def handle_openid_action_async(
    action: str, app_id: str, secret: str, mode: str = "user",
) -> tuple[bool, str]:
    """原生异步 openid 监听控制（FastAPI 主循环直接 await，零跨线程桥接）。"""
    from src import qq_openid

    try:
        if action == "stop":
            qq_openid.stop_session()
            return True, "已停止监听"
        return qq_openid.start_session(app_id, secret, mode)
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def handle_openid_action(action: str, app_id: str, secret: str, mode: str = "user", loop: asyncio.AbstractEventLoop | None = None) -> tuple[bool, str]:
    """网页端的 openid 监听同步兼容控制（供 legacy HTTP 线程调度到主事件循环）。"""
    active_loop = loop or _main_loop
    if active_loop is None or active_loop.is_closed():
        return False, "主事件循环未就绪"
    try:
        running_loop = asyncio.get_running_loop()
    except RuntimeError:
        running_loop = None
    if running_loop is active_loop:
        return False, "检测到同循环同步重入，请使用异步 openid 入口"
    try:
        return asyncio.run_coroutine_threadsafe(
            handle_openid_action_async(action, app_id, secret, mode),
            active_loop,
        ).result(timeout=20)
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


# ──────────────────────────────────────────────
# 主生命周期入口
# ──────────────────────────────────────────────
async def main() -> None:
    global _main_loop, _napcat_inbound_listener
    http_client: httpx.AsyncClient | None = None
    auth_http_client: httpx.AsyncClient | None = None
    qq_client: httpx.AsyncClient | None = None
    observer = None
    webui_server = None
    summary_task: asyncio.Task | None = None
    blog_task: asyncio.Task | None = None
    startup_bg_tasks: set[asyncio.Task] = set()
    napcat_monitor: NapCatSessionMonitor | None = None
    general_rebind_callback = None
    auth_rebind_callback = None
    restart_requested = False

    # Only the lock owner may initialize or tear down shared resources.
    _acquire_instance_lock()
    try:
        # 1. 基础设施
        init_loggers()
        log_all("🌸 坂道联合监控系统已启动")
        from datetime import datetime
        from src.runtime_info import runtime_metadata
        meta = runtime_metadata()
        local_tz = datetime.now().astimezone().tzname() or "Local"
        cfg_snap = get_config()
        log_all(
            f"🏷️ 运行环境指纹 | 版本={meta['version']} | git_sha={meta['git_sha']} | "
            f"日志时区={local_tz} | 调度时区=JST (UTC+9) | "
            f"窗口={MonitorSchedule.from_config(cfg_snap).window_summary()}"
        )
        # 上次的停止信号不该影响本次启动
        try:
            STOP_FILE.unlink(missing_ok=True)
        except OSError:
            pass

        load_all_accounts()
        health.initialize(
            summary_interval=cfg_snap.runtime.health_summary_interval,
            error_buffer=cfg_snap.runtime.health_error_buffer,
            token_warn_seconds=cfg_snap.runtime.health_token_warn_seconds,
            cycle_timeout_seconds=cfg_snap.monitor.message_cycle_timeout_seconds,
            monitor_stale_seconds=cfg_snap.monitor.monitor_stale_seconds,
            startup_grace_seconds=cfg_snap.monitor.monitor_startup_grace_seconds,
        )

        # 首次运行自动生成 admin 管理员并输出初始密码
        from src import auth
        created, admin_user, admin_pw = auth.ensure_initial_admin()
        if created:
            banner = _initial_admin_banner(
                admin_user,
                admin_pw,
                int(cfg_snap.runtime.web_admin_port),
            )
            print(banner, flush=True)
            log_all("🔑 系统首次运行：已初始化创建 admin 账号（初始密码已输出至控制台）")

        proxy_url = cfg_snap.runtime.proxy or None
        if proxy_url:
            log_all(f"🌐 已配置网络代理: {proxy_url}")

        # 2. 创建普通请求与认证专用 HTTP 客户端。
        #    认证续期使用独立连接池，避免媒体/翻译慢请求占满普通池；
        #    credentials 内部还会用 TOKEN_REFRESH_CONCURRENCY 限制续期并发。
        http_client = http_pool.new_general_client()
        auth_http_client = http_pool.new_auth_client()
        qq_client = httpx.AsyncClient(
            timeout=15,
            transport=httpx.AsyncHTTPTransport(retries=0, http2=False, trust_env=False),
            limits=httpx.Limits(max_connections=5, max_keepalive_connections=3),
        )
        semaphore = asyncio.Semaphore(cfg_snap.runtime.http_semaphore_limit)

        # 3. 注入依赖 & 在事件循环内创建各模块的锁
        #    translator / archive / tagger 复用普通池；credentials 使用认证专用池。
        from src.notifier import send_alert_message
        init_credentials(http_client, auth_client=auth_http_client, alert_sender=send_alert_message)
        translator.initialize(http_client)
        archive.initialize(http_client)
        # Disabling new intent writes must not leave interrupted attempts
        # permanently displayed as active sends after a restart.
        from src.member_send_intent import recover_interrupted_send_intents
        from src.delivery_state import DeliveryStateError
        try:
            recovered = recover_interrupted_send_intents()
        except DeliveryStateError:
            if os.environ.get("MEMBER_DELIVERY_INTENTS_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}:
                raise
            log_all("⚠️ 无法读取中断投递状态，请检查归档数据库；发送前仍会执行状态保护检查", is_error=True)
        else:
            if recovered:
                log_all(f"⚠️ 已将 {recovered} 条中断投递转为待核实，禁止自动重发", is_warning=True)
        # 自动检查并纠正历史归档中因旧版 UTC 导致的跨月错位数据（全自动无损自愈）
        try:
            archive.realign_archive_timezones()
        except Exception as e:
            log_all(f"⚠️ 历史归档时区自动自愈异常: {e}", is_debug=True)
        tagger.initialize(http_client)
        tgbot.initialize()
        napcat.initialize(qq_client)
        qq_official.initialize(qq_client)
        fetcher.initialize(http_client, semaphore)

        # 博客数据库初始化
        global _blog_db
        _blog_db = blog_fetcher.init_blog_db()

        # 博客 http 客户端
        global _blog_client
        from src.proxy_transport import new_async_client

        _blog_client = new_async_client(timeout=30, proxy=proxy_url, follow_redirects=True)

        # 连接池恢复必须同步更新所有复用普通 Client 的模块；否则只替换
        # fetcher 会让归档/翻译/标签仍握着已经损坏的旧 transport。
        http_pool.bind_runtime_clients(
            http_client,
            auth_client=auth_http_client,
            qq_client=qq_client,
            blog_client=_blog_client,
        )

        def _rebind_general_client(new_client: httpx.AsyncClient) -> None:
            nonlocal http_client
            http_client = new_client
            init_credentials(new_client)
            translator.rebind_client(new_client)
            archive.rebind_client(new_client)
            tagger.rebind_client(new_client)
            fetcher.initialize(new_client, semaphore)
            log_all("♻️ 通用 HTTP 连接池已重建，相关模块已完成重新绑定", is_debug=True)

        general_rebind_callback = _rebind_general_client
        http_pool.register_general_client_rebind(general_rebind_callback)

        def _rebind_auth_client(new_client: httpx.AsyncClient) -> None:
            nonlocal auth_http_client
            auth_http_client = new_client
            init_credentials(auth_client=new_client)
            log_all("♻️ Token 认证 HTTP 连接池已自动重建", is_debug=True)

        auth_rebind_callback = _rebind_auth_client
        http_pool.register_auth_client_rebind(auth_rebind_callback)

        # 博客长图渲染引擎检测
        try:
            from src.blog_card_renderer import is_playwright_available
            if is_playwright_available():
                log_all("🎨 博客长图卡片渲染引擎已就绪 (Playwright Chromium)")
            else:
                log_all("💡 博客长图卡片渲染引擎未就绪（Playwright 未安装，博客将以标准图文模式推送）")
        except Exception as e:
            log_all(f"⚠️ 博客长图卡片环境检测异常: {e}", is_debug=True)

        # 4. 账号初始 Token 刷新与自动握手
        await _init_accounts()

        # 4.5 启动成员订阅状态同步（后台异步更新 SQLite 订阅状态缓存）。
        if _message_monitor_enabled() and _valid_monitors():
            try:
                from src.member_directory import sync_all_accounts_subscriptions
                sub_sync_task = asyncio.create_task(
                    sync_all_accounts_subscriptions(
                        http_client, account_ids=_required_account_ids(),
                    )
                )
                startup_bg_tasks.add(sub_sync_task)
                sub_sync_task.add_done_callback(startup_bg_tasks.discard)
            except Exception as e:
                log_all(f"⚠️ 初始同步账号订阅状态异常: {e}", is_warning=True)
        else:
            log_all("ℹ️ 未满足成员订阅同步条件，跳过初始订阅同步", is_debug=True)

        # 5. 启动健康检查
        await _health_check(qq_client)

        # 5.5 持续巡检 NapCat 会话。该任务只读 get_status，不会自动登录或
        # 重启 QQ；离线时由发送门闩短暂熔断，避免监控/社媒同时制造重试风暴。
        if cfg_snap.delivery.enable_napcat_qq:
            napcat_alert_tracker = _get_napcat_alert_tracker()

            async def _on_napcat_snapshot(snapshot) -> None:
                tracker = health.get_tracker()
                tracker.record_napcat_session(
                    snapshot.state,
                    api_reachable=snapshot.api_reachable,
                    online=snapshot.online,
                    reason=snapshot.reason,
                    checked_at=snapshot.checked_at,
                    consecutive_failures=snapshot.consecutive_failures,
                )
                napcat.set_session_state(snapshot.state)
                _reconcile_napcat_startup_recovery(snapshot.state)
                alert_event = napcat_alert_tracker.update(snapshot.state)
                if alert_event:
                    await _send_napcat_session_alert(alert_event, snapshot.reason)

            napcat_monitor = NapCatSessionMonitor(
                qq_client,
                cfg_snap.delivery.qq_bot_api,
                interval_seconds=cfg_snap.get_var("NAPCAT_SESSION_CHECK_INTERVAL", 60),
                logger=log_all,
                on_snapshot=_on_napcat_snapshot,
            )
            napcat_monitor.start()

        # 6. 可选启动 config.json 文件监控
        _, config_path, _, _ = get_config_paths()
        observer = start_watcher(config_path, on_reload=_on_config_reload)

        # 6.5 启动社交媒体监控守护（X / Instagram / TikTok / TikTok Live）
        try:
            import json5
            with open(config_path, "r", encoding="utf-8") as f:
                raw_cfg = json5.load(f)
            start_social_service(raw_cfg)
        except Exception as e:
            log_all(f"⚠️ 启动社交媒体监控失败: {type(e).__name__}: {e}", is_error=True, exc=e)

        # NapCat 入站监听使用独立端口，仅在显式开启、NapCat 通道开启且
        # NAPCAT_EVENT_TOKEN 已配置时启动；事件接收本身只做校验和排队。
        await _sync_napcat_inbound_listener()

        stop_event = asyncio.Event()
        _install_stop_handlers(stop_event)

        # 博客独立于 Message 主循环运行；worker 每轮读取当前配置快照，支持
        # 热重载 blog_monitor 的开关、频率和全局 JST 休眠边界。
        if _blog_client is not None and _blog_db is not None:
            blog_task = asyncio.create_task(
                run_blog_loop(
                    _blog_client,
                    _blog_db,
                    lambda: thaw_value(get_config().to_flat_dict()),
                    stop_event,
                ),
                name="blog-monitor",
            )
            log_all("📝 官方博客独立监控任务已启动", is_debug=True)

        loop = asyncio.get_running_loop()
        _main_loop = loop

        # Windows 平台 IOCP 异步操作中止容错（防止 WinError 995 异常中断事件循环）
        def _loop_exception_handler(current_loop, context):
            exc = context.get("exception")
            if isinstance(exc, (ConnectionResetError, OSError)) and getattr(exc, "winerror", None) == 995:
                return
            if isinstance(exc, asyncio.InvalidStateError) and sys.platform == "win32":
                return
            current_loop.default_exception_handler(context)

        loop.set_exception_handler(_loop_exception_handler)

        poll_event = asyncio.Event()
        global _message_reload_event
        _message_reload_event = asyncio.Event()

        def _request_restart() -> None:
            nonlocal restart_requested
            restart_requested = True
            loop.call_soon_threadsafe(stop_event.set)

        def _request_poll() -> None:
            loop.call_soon_threadsafe(poll_event.set)

        def _request_test_push(channel: str, target: str, text: str) -> tuple[bool, str]:
            return handle_test_push(channel, target, text, loop)

        def _openid_action(action: str, app_id: str, secret: str, mode: str = "user") -> tuple[bool, str]:
            return handle_openid_action(action, app_id, secret, mode, loop)

        webui_server = (
            await start_webui_async(
                on_reload=_on_config_reload,
                on_restart=_request_restart,
                on_poll=_request_poll,
                on_test_push=_request_test_push,
                on_openid=_openid_action,
                on_test_push_async=handle_test_push_async,
                on_openid_async=handle_openid_action_async,
                prewarm_home=True,
            )
            if cfg_snap.runtime.web_admin_enabled else None
        )

        summary_task = (
            asyncio.create_task(_daily_summary_loop()) if cfg_snap.monitor.daily_summary_enabled else None
        )

        # 异步非阻塞预热成员与博客作者头像
        async def _bg_avatar_warmup():
            try:
                from src.avatar_manager import sync_all_avatars
                await sync_all_avatars(force=False)
            except Exception:  # nosec B110
                pass

        avatar_warmup_task = asyncio.create_task(_bg_avatar_warmup())
        startup_bg_tasks.add(avatar_warmup_task)
        avatar_warmup_task.add_done_callback(startup_bg_tasks.discard)

        # 官方 Bot 指令监听（私聊 Bot 查状态 / 归档）
        _main_loop = loop
        _sync_command_listeners()

        loop_task = asyncio.create_task(_run_loop(http_client, poll_event, stop_event, _message_reload_event))
        stop_task = asyncio.create_task(stop_event.wait())
        done, _ = await asyncio.wait(
            {loop_task, stop_task}, return_when=asyncio.FIRST_COMPLETED,
        )
        if stop_task in done:
            log_all("🛑 收到停止信号，安全退出中...")
            loop_task.cancel()
            await asyncio.gather(loop_task, return_exceptions=True)
        else:
            stop_task.cancel()
            loop_task.result()   # _run_loop 不会正常返回；到这里说明它抛了异常，向上传播
    except KeyboardInterrupt:
        log_all("🛑 安全退出中...")
    finally:
        if webui_server is not None:
            try:
                if hasattr(webui_server, "ashutdown"):
                    await webui_server.ashutdown()
                else:
                    webui_server.shutdown()
                    webui_server.server_close()
            except Exception:
                pass
        if general_rebind_callback is not None:
            try:
                http_pool.unregister_general_client_rebind(general_rebind_callback)
            except Exception:  # nosec B110
                pass
        if auth_rebind_callback is not None:
            try:
                http_pool.unregister_auth_client_rebind(auth_rebind_callback)
            except Exception:  # nosec B110
                pass
        if summary_task is not None:
            summary_task.cancel()
            await asyncio.gather(summary_task, return_exceptions=True)
        if blog_task is not None:
            blog_task.cancel()
            await asyncio.gather(blog_task, return_exceptions=True)
        if napcat_monitor is not None:
            try:
                await napcat_monitor.stop()
            except Exception:  # nosec B110
                pass
        _main_loop = None
        listener_tasks = [task for _, task in _command_listeners.values()]
        _command_listeners.clear()
        for task in listener_tasks:
            task.cancel()
        if listener_tasks:
            await asyncio.gather(*listener_tasks, return_exceptions=True)
        if observer is not None:
            try:
                observer.stop()
                observer.join(timeout=2.0)
            except Exception:
                pass
        if _napcat_inbound_listener is not None:
            try:
                await _napcat_inbound_listener.stop()
            except Exception:  # nosec B110
                pass
            _napcat_inbound_listener = None
        try:
            stop_social_service()
        except Exception:
            pass
        try:
            await tagger.wait_pending(timeout=30)
            await archive.wait_pending(timeout=30)   # 归档后台任务收尾
        except Exception:  # nosec B110
            pass
        try:
            from src.browser_pool import close_shared_browser
            await close_shared_browser()
        except Exception:  # nosec B110
            pass
        if startup_bg_tasks:
            pending_bg = list(startup_bg_tasks)
            for task in pending_bg:
                task.cancel()
            await asyncio.gather(*pending_bg, return_exceptions=True)
            startup_bg_tasks.clear()
        try:
            await tgbot.shutdown()
        except Exception:  # nosec B110
            pass
        try:
            await http_pool.close_all()
        except Exception:  # nosec B110
            pass
        clients_to_close = [
            c for c in (http_client, auth_http_client, qq_client, _blog_client)
            if c is not None and not getattr(c, "is_closed", False)
        ]
        if clients_to_close:
            try:
                await asyncio.gather(*(c.aclose() for c in clients_to_close), return_exceptions=True)
            except Exception:  # nosec B110
                pass
        try:
            from src.translation.http_client import close_loop_clients
            from src.translation.protocols import close_proxy_loop_clients

            await close_proxy_loop_clients(asyncio.get_running_loop())
            await close_loop_clients(asyncio.get_running_loop())
        except Exception:  # nosec B110
            pass
        # 凭证模块的锁/续期闸门按事件循环创建；所有后台任务和客户端
        # 都收尾后再清理，避免热重载或测试新 loop 误复用旧对象。
        try:
            clear_credentials_loop_state(asyncio.get_running_loop())
        except Exception:  # nosec B110
            pass
        try:
            http_pool.clear_loop_state(asyncio.get_running_loop())
        except Exception:  # nosec B110
            pass
        _release_instance_lock()
        log_all("✅ 资源清理完毕")

    if restart_requested:
        # 进程自替换：拉起全新进程，.env / 模块状态全部重新加载
        log_all("🔁 正在重启主程序...")
        if sys.platform == "win32":
            import subprocess  # nosec B404
            subprocess.Popen([sys.executable] + sys.argv, close_fds=True)  # nosec B603
            os._exit(0)
        else:
            os.execv(sys.executable, [sys.executable] + sys.argv)  # nosec B606


__all__ = [
    # 核心主入口与生命周期
    "main",
    "_blog_db",
    "_blog_client",
    "_message_monitor_enabled",
    "_valid_monitors",
    "_required_account_ids",
    "_has_configured_workload",
    "_initial_admin_banner",
    "_health_check",
    "_alert_group_for_account",
    "_send_napcat_session_alert",
    "_reconcile_napcat_startup_recovery",
    "_install_stop_handlers",
    "_init_accounts",
    "_sync_command_listeners",
    "_sync_napcat_inbound_listener",
    "_schedule_napcat_inbound_listener",
    "_on_config_reload",
    "_command_listeners",
    "_last_command_status",
    "_napcat_inbound_listener",
    "set_main_loop",
    "get_main_loop",
    "get_command_listeners",
    "handle_test_push",
    "handle_openid_action",
    "get_token_remaining_seconds",
    "refresh_mobile_token",
    "refresh_token",
    "qq_official_health_check",
    # 子模块 re-export（向下兼容外部及单测测试钩子）
    # process_lock
    "PID_FILE",
    "STOP_FILE",
    "_is_pid_running",
    "_is_python_process",
    "_kill_pid",
    "_acquire_instance_lock",
    "_release_instance_lock",
    "_stop_requested",
    # daily_summary
    "DISK_WARN_BYTES",
    "SUMMARY_MAX_ATTEMPTS",
    "SUMMARY_RETRY_SECONDS",
    "_get_jst_now",
    "_to_jst_date",
    "_dir_size",
    "_storage_line",
    "_build_daily_summary",
    "_send_summary_with_retry",
    "_daily_summary_loop",
    # message_worker
    "_MemberCycleResult",
    "_message_cycle_summary",
    "_calc_sleep_seconds",
    "_next_interval",
    "_wait_or_trigger",
    "_run_cycle",
    "_run_loop",
]


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except InstanceAlreadyRunning as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        pass
