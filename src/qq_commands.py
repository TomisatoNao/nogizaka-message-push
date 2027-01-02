# ============================================================
# qq_commands.py — 官方 QQ Bot 指令响应与社媒自动解析 (私聊 / 群聊 @机器人)
# ============================================================
from __future__ import annotations

from collections.abc import Mapping
import asyncio
import re
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from src.config.loader import _load_config
from src.config.store import get_config

JST = timezone(timedelta(hours=9))
MAX_REPLY_CHARS = 1400       # 官方 Bot 单条消息上限保守值

_SOCIAL_URL_RE = re.compile(
    r"https?://(?:[a-zA-Z0-9_-]+\.)*(?:twitter\.com|x\.com|instagram\.com|tiktok\.com)/[^\s]+"
)


def _fmt_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds >= 86400:
        return f"{seconds // 86400}天{seconds % 86400 // 3600}小时"
    if seconds >= 3600:
        return f"{seconds // 3600}小时{seconds % 3600 // 60}分"
    if seconds >= 60:
        return f"{seconds // 60}分{seconds % 60}秒"
    return f"{seconds}秒"


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip().replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "…"


# ──────────────────────────────────────────────
# 各指令实现与功能菜单优化
# ──────────────────────────────────────────────

def _cmd_help(_args: str, *, is_private: bool = False) -> str:
    social_action = "提取高清原图/视频并附带 AI 双语翻译回复" \
        if get_config().delivery.qq_commands_translate_social \
        else "提取高清原图/视频并回复"
    qr_line = ""
    if is_private:
        try:
            from src.platforms.onebot_qr import load_qr_config

            qr_cfg = load_qr_config()
            if qr_cfg.enabled:
                qr_line = "• /qr（扫码）— 抓取当前 OneBot 登录画面\n"
                if qr_cfg.allow_vnc_click and qr_cfg.provider == "vnc":
                    qr_line += "• /qr 刷新（刷新登录码）— 点击刷新二维码并重新抓图\n"
        except Exception:
            qr_line = ""
    return (
        "📖 坂道消息推送 Bot 指令菜单\n\n"
        "【📊 系统与监控】\n"
        "• /status — 查看程序运行状态、Token寿命与轮询周期\n"
        "• /members — 查看当前各平台已订阅监控的偶像名单\n"
        "• /ping — 快速测试机器人连接状态与网络延迟\n"
        f"{qr_line}\n"
        "【🌐 社媒自动解析】\n"
        f"• 直接发送 X(Twitter) / Instagram / TikTok 动态链接，Bot 将自动{social_action}！\n\n"
        "💡 提示：支持中英文指令别名（如「状态」「成员」），群聊中请 @机器人 使用。"
    )


def _cmd_ping(_args: str) -> str:
    now_jst = datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S")
    return f"🏓 Pong! 系统与 WebSocket 通信链路正常\n⏱️ 当前时间: {now_jst} (JST)"


def _cmd_status(_args: str) -> str:
    from src.config.credentials import get_token_health
    from src import health

    snap = health.get_tracker().snapshot()
    lines = [
        "📊 坂道推送助手 · 系统运行状态\n",
        f"⏱️ 运行时长: {_fmt_duration(snap['uptime_seconds'])} (第 {snap['cycle_count']} 轮巡查)"
    ]

    nxt = snap.get("next_cycle")
    if nxt:
        left = nxt["at_epoch"] - time.time()
        wake_info = f" (预计 {nxt['wake_jst']})" if nxt.get("wake_jst") and nxt["wake_jst"] != "-" else ""
        lines.append(f"⏰ 下次巡查: {_fmt_duration(left)} 后 {nxt.get('tag', '')}{wake_info}".strip())

    cfg_snap = get_config()
    tokens = []
    for acc_id in cfg_snap.monitor.accounts:
        token = get_token_health(acc_id)
        status = token.get("status")
        remaining = token.get("remaining")
        if status == "invalid":
            tokens.append(f"• {acc_id}: 凭证已确认失效🔴")
        elif status == "incomplete":
            tokens.append(f"• {acc_id}: 凭证未完整⚠️")
        elif status == "pending_renewal":
            tokens.append(f"• {acc_id}: 待下一轮巡查续期⏳")
        elif status in {"renewal_retry", "renewal_error"}:
            tokens.append(f"• {acc_id}: 续期等待处理⚠️")
        elif remaining is None:
            tokens.append(f"• {acc_id}: 未知")
        else:
            tokens.append(f"• {acc_id}: {_fmt_duration(remaining)}")
    if tokens:
        lines.append("\n🔑 账号状态:\n  " + "\n  ".join(tokens))

    channels = snap.get("channels") or {}
    if channels:
        ch_lines = [f"• {n}: 成功率 {c['success']}/{c['total']}" for n, c in channels.items()]
        lines.append("\n📢 推送通道:\n  " + "\n  ".join(ch_lines))

    bad = [m["name"] for m in snap.get("members", []) if not m["fetch_ok"] or not m["push_ok"]]
    if bad:
        lines.append(f"\n👥 成员监控: ⚠️ 存在异常 ({'、'.join(bad)})")
    else:
        lines.append(f"\n👥 成员监控: ✅ 全部 {len(cfg_snap.monitor.monitor_list)} 位成员正常")

    persistent = [e for e in snap.get("errors", []) if e["tier"] == "PERSISTENT"]
    if persistent:
        lines.append(f"\n⚠️ 待处理告警: {len(persistent)} 条 ({_clip(persistent[-1]['msg'], 40)})")
    return "\n".join(lines).strip()


def _cmd_members(_args: str) -> str:
    monitor_list = get_config().monitor.monitor_list
    if not monitor_list:
        return "👥 当前尚未配置任何监控成员。"
    
    group_map = {"nogizaka46": "乃木坂46", "sakurazaka46": "櫻坂46", "hinatazaka46": "日向坂46"}
    grouped: dict[str, list[str]] = {}
    for m in monitor_list:
        g_key = m.get("group") or m.get("group_type") or ""
        g_name = group_map.get(g_key, "其他成员")
        m_id = m.get("m_id") or m.get("id") or ""
        id_str = f" (id={m_id})" if m_id else ""
        grouped.setdefault(g_name, []).append(f"• {m.get('m_name') or m.get('name')}{id_str}")
    
    lines = [f"👥 监控偶像名单（共 {len(monitor_list)} 位）"]
    for g_name, mems in grouped.items():
        lines.append(f"\n【{g_name}】\n" + "\n".join(mems))
    return "\n".join(lines)


_COMMANDS = {
    "help":     _cmd_help,
    "帮助":     _cmd_help,
    "菜单":     _cmd_help,
    "status":   _cmd_status,
    "状态":     _cmd_status,
    "运行状态": _cmd_status,
    "members":  _cmd_members,
    "成员":     _cmd_members,
    "监控":     _cmd_members,
    "ping":     _cmd_ping,
    "测试":     _cmd_ping,
}


# ──────────────────────────────────────────────
# 公开接口
# ──────────────────────────────────────────────

def allowed_senders() -> set[str]:
    """允许使用指令的 openid 白名单。"""
    delivery = get_config().delivery
    mode = delivery.qq_commands_mode
    if mode == "all":
        return {"*"}

    explicit = delivery.qq_commands_allow or ()
    explicit_set = set()
    for x in explicit:
        if isinstance(x, Mapping):
            val = x.get("openid") or x.get("id") or ""
        else:
            val = str(x)
        if val.strip():
            explicit_set.add(val.strip())

    if mode == "whitelist":
        return explicit_set

    # 默认模式 (configured)：自动合并上方已配置的所有 Bot 目标群与私聊 OpenID，以及额外显式白名单
    res = set(explicit_set)
    for b in delivery.qq_official_bots:
        if b.get("target_openid"):
            res.add(b["target_openid"].strip())
        if b.get("group_openid"):
            res.add(b["group_openid"].strip())
    return res


async def _async_parse_and_reply_social(url: str, target_id: str, scope: str = "users", app_id: str = ""):
    """后台任务：解析社媒链接、下载多媒体并按配置翻译后回复。"""
    from src.logger import log_all
    request_id = f"qq-{uuid4().hex[:12]}"
    raw_cfg = {}
    target_bot = None
    try:
        from src.social.service import SocialService
        from src.social.contracts import DeliveryTarget
        from src.platforms import qq_official

        cfg_snap = get_config()
        raw_cfg = _load_config()

        # 先选择 Bot（优先精确匹配 app_id + group_openid/target_openid），再把解析、下载、翻译、定向回复与归档交给统一服务层。
        bots = qq_official.get_configured_bots()
        target_bot = None
        if app_id and target_id:
            for b in bots:
                if b.app_id != app_id:
                    continue
                if scope == "groups" and getattr(b, "group_openid", "") == target_id:
                    target_bot = b
                    break
                if scope != "groups" and getattr(b, "target_openid", "") == target_id:
                    target_bot = b
                    break
        if not target_bot and app_id:
            for b in bots:
                if b.app_id == app_id:
                    target_bot = b
                    break
        if not target_bot and bots:
            target_bot = bots[0]

        if not target_bot:
            for b_cfg in cfg_snap.delivery.qq_official_bots:
                if not app_id or b_cfg.get("app_id") == app_id:
                    target_bot = qq_official.QQOfficialBot(
                        name=b_cfg.get("name", "official_bot"),
                        app_id=b_cfg.get("app_id", ""),
                        client_secret=b_cfg.get("client_secret", ""),
                        target_openid=b_cfg.get("target_openid", ""),
                        group_openid=b_cfg.get("group_openid", ""),
                        social_card_mode=str(b_cfg.get("social_card_mode") or ""),
                        translation_mode=str(b_cfg.get("translation_mode") or "bilingual"),
                    )
                    break

        if not target_bot:
            log_all("⚠️ [社媒解析] 未找到可用的 QQ 官方 Bot 实例", is_error=True)
            return

        from src.social.route_planner import build_official_direct_target
        service = SocialService(raw_cfg)
        card_override = str(
            raw_cfg.get("qq_commands_social_card_mode")
            or cfg_snap.get_var("QQ_COMMANDS_SOCIAL_CARD_MODE", "")
            or ""
        ).strip().lower()
        target = build_official_direct_target(
            raw_cfg,
            target_bot,
            scope=scope,
            target_id=str(target_id),
            card_mode=card_override,
            allow_missing_media=True,
        )
        log_all(
            f"📤 [社媒解析] 开始向 {scope}:{target_id[:8]}… 处理社媒动态 "
            f"| request_id={request_id}"
        )
        operation = await asyncio.to_thread(
            service.process_url,
            url,
            targets=[target],
            translate=bool(cfg_snap.delivery.qq_commands_translate_social),
            archive=True,
            request_id=request_id,
        )
        result = operation.delivery
        media_ok = result.media_sent if result else 0
        media_total = result.media_total if result else len(operation.post.media)
        if operation.completed:
            log_all(
                f"✅ [社媒解析] 成功向 {scope}:{target_id[:8]}… 回复 "
                f"{operation.post.platform} 动态: {operation.post.author} "
                f"(发送 {media_ok}/{media_total} 个媒体) | request_id={request_id}"
            )
        else:
            log_all(
                f"⚠️ [社媒解析] 向 {scope}:{target_id[:8]}… 回复未完整送达 "
                f"({result.outcome if result else 'error'}，发送 {media_ok}/{media_total} 个媒体) "
                f"| request_id={request_id}",
                is_error=True,
            )

    except Exception as exc:
        # 入口只记录类型和 request_id，避免把 URL、Cookie 或第三方响应写入
        # 日志；失败回复也必须走统一 DeliveryService，而不是直接调用 Bot API。
        error_name = type(exc).__name__
        err_msg = str(exc).strip()
        err_display = f"{error_name}: {err_msg}" if err_msg else error_name
        log_all(
            f"⚠️ [社媒解析] 失败 | request_id={request_id} | error={err_display}",
            is_error=True,
        )
        try:
            from src.social.contracts import DeliveryTarget
            from src.social.adapters import OfficialTarget
            from src.social.service import SocialService
            from src.platforms import qq_official
            if target_bot is None:
                bots = qq_official.get_configured_bots()
                target_bot = bots[0] if bots else None
            if target_bot is not None:
                normalized_scope = "groups" if scope == "groups" else "users"
                fallback_target = DeliveryTarget(
                    channel="qq_official",
                    target_id=str(target_id),
                    scope=normalized_scope,
                    bot_name=str(getattr(target_bot, "name", "") or ""),
                ).bind_runtime(
                    OfficialTarget(
                        target_bot,
                        scope=normalized_scope,
                        target_id=str(target_id),
                        allow_missing_media=True,
                    ),
                    route_id=f"official:error:{normalized_scope}:{target_id}",
                )
                sent = await SocialService(raw_cfg).delivery_service.deliver_text(
                    fallback_target,
                    f"❌ 社媒链接解析失败（{error_name}，request_id={request_id}）",
                )
                if not sent:
                    log_all(
                        f"⚠️ [社媒解析] 失败提示未送达 | request_id={request_id} "
                        f"| route_id={fallback_target.route_id}",
                        is_error=True,
                    )
        except Exception as fallback_exc:  # nosec B110 - best-effort error path
            log_all(
                f"⚠️ [社媒解析] 失败提示异常 | request_id={request_id} "
                f"| error={type(fallback_exc).__name__}",
                is_error=True,
            )


_recent_social_tasks: dict[str, float] = {}


def _trigger_social_reply_task(url: str, target_id: str, scope: str = "users", app_id: str = "") -> None:
    """在当前 loop 或后台线程中触发解析与回复任务（带 30s 幂等防重）。"""
    from src.logger import log_all

    now_ts = time.time()
    task_key = f"{scope}:{target_id}:{url}"
    last_time = _recent_social_tasks.get(task_key, 0.0)
    if now_ts - last_time < 30.0:
        log_all(f"ℹ️ [社媒解析] 忽略 30 秒内重复触发的相同解析任务 ({task_key})", is_debug=True)
        return
    _recent_social_tasks[task_key] = now_ts
    if len(_recent_social_tasks) > 200:
        for k in list(_recent_social_tasks.keys()):
            if now_ts - _recent_social_tasks[k] > 300:
                del _recent_social_tasks[k]

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        loop.create_task(_async_parse_and_reply_social(url, target_id, scope=scope, app_id=app_id))
    else:
        import threading
        t = threading.Thread(
            target=lambda: asyncio.run(_async_parse_and_reply_social(url, target_id, scope=scope, app_id=app_id)),
            daemon=True,
        )
        t.start()


def _select_official_bot(app_id: str = ""):
    from src.platforms import qq_official

    bots = qq_official.get_configured_bots()
    if app_id:
        for b in bots:
            if b.app_id == app_id:
                return b
    if bots:
        return bots[0]

    for b_cfg in get_config().delivery.qq_official_bots:
        if not app_id or b_cfg.get("app_id") == app_id:
            return qq_official.QQOfficialBot(
                name=b_cfg.get("name", "official_bot"),
                app_id=b_cfg.get("app_id", ""),
                client_secret=b_cfg.get("client_secret", ""),
                target_openid=b_cfg.get("target_openid", ""),
                group_openid=b_cfg.get("group_openid", ""),
            )
    return None


_QR_COMMANDS = frozenset({"qr", "onebot_qr", "扫码", "登录码"})
_QR_REFRESH_COMMANDS = frozenset({"qr_refresh", "刷新登录码", "刷新扫码"})
_QR_REFRESH_ARGS = frozenset({"refresh", "刷新", "reload", "click"})
_qr_last_request_at: dict[str, float] = {}


def _allowed_private_qr_senders() -> set[str]:
    """仅允许配置的私聊管理员 OpenID（忽略 QQ_COMMANDS_MODE=all 通配符）。"""
    delivery = get_config().delivery
    explicit = delivery.qq_commands_allow or ()
    explicit_set: set[str] = set()
    for x in explicit:
        val = (x.get("openid") or x.get("id") or "") if isinstance(x, Mapping) else str(x)
        if val.strip():
            explicit_set.add(val.strip())
    mode = delivery.qq_commands_mode
    if mode == "whitelist":
        return explicit_set
    res = set(explicit_set)
    for b in delivery.qq_official_bots:
        if isinstance(b, Mapping) and b.get("target_openid"):
            res.add(str(b["target_openid"]).strip())
    return res


async def _async_capture_and_reply_onebot_qr(
    sender_openid: str,
    *,
    app_id: str = "",
    msg_id: str = "",
    click_refresh: bool = False,
) -> None:
    from src.logger import log_all
    from src.platforms.onebot_qr import (
        OneBotQrError,
        capture_login_qr_png,
        click_and_capture_login_qr_png,
        load_qr_config,
    )

    target_bot = _select_official_bot(app_id)
    if target_bot is None:
        log_all("⚠️ [OneBot QR] 未找到可用的 QQ 官方 Bot 实例", is_error=True)
        return

    try:
        conf = load_qr_config()
        if click_refresh:
            png_bytes = await click_and_capture_login_qr_png(conf, use_refresh_point=True)
        else:
            png_bytes = await capture_login_qr_png(conf)
        sent = await target_bot.send_media_file(
            "users",
            sender_openid,
            "image",
            png_bytes,
            filename="onebot_login_qr.png",
            msg_id=msg_id,
            msg_seq=2,
        )
        if not sent:
            await target_bot.send_private_text(
                sender_openid,
                "⚠️ OneBot 画面已抓取，但图片上传或发送失败，请稍后重试。",
                msg_id=msg_id,
                msg_seq=2,
            )
    except OneBotQrError as exc:
        log_all(f"⚠️ [OneBot QR] 私聊指令抓图失败: {exc.error_code} | {exc}", is_warning=True)
        await target_bot.send_private_text(
            sender_openid,
            f"⚠️ OneBot 画面抓取失败：{exc}",
            msg_id=msg_id,
            msg_seq=2,
        )
    except Exception as exc:
        log_all(f"⚠️ [OneBot QR] 私聊指令异常: {type(exc).__name__}: {exc}", is_error=True)
        await target_bot.send_private_text(
            sender_openid,
            f"⚠️ OneBot 画面抓取失败：{type(exc).__name__}",
            msg_id=msg_id,
            msg_seq=2,
        )


def _trigger_onebot_qr_reply(
    sender_openid: str,
    *,
    app_id: str = "",
    msg_id: str = "",
    click_refresh: bool = False,
) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        loop.create_task(
            _async_capture_and_reply_onebot_qr(
                sender_openid,
                app_id=app_id,
                msg_id=msg_id,
                click_refresh=click_refresh,
            )
        )
    else:
        import threading
        t = threading.Thread(
            target=lambda: asyncio.run(
                _async_capture_and_reply_onebot_qr(
                    sender_openid,
                    app_id=app_id,
                    msg_id=msg_id,
                    click_refresh=click_refresh,
                )
            ),
            daemon=True,
        )
        t.start()


def handle(text: str, sender_openid: str, app_id: str = "", group_openid: str = "", msg_id: str = "") -> str | None:
    """解析并执行指令或社媒链接解析。返回回复文本；不是指令/链接或无权限时返回 None。"""
    from src.logger import log_all

    content = (text or "").strip()
    if not content:
        return None

    # 1. 权限检查（统一大写比对，白名单为空或不在白名单内均静默不响应）
    allow = allowed_senders()
    if not allow:
        return None

    sender_norm = (sender_openid or "").strip().upper()
    group_norm = (group_openid or "").strip().upper()

    allow_upper = {x.upper() for x in allow}
    if "*" not in allow and sender_norm not in allow_upper and (not group_norm or group_norm not in allow_upper):
        return None

    target_id = group_openid if group_openid else sender_openid
    scope = "groups" if group_openid else "users"

    # 2. 识别是否包含社媒链接（复用统一 URL 白名单与标点清洗规则）
    from src.social.url_utils import extract_social_urls
    social_urls = extract_social_urls(content)
    if social_urls:
        url = social_urls[0]
        _trigger_social_reply_task(url, target_id, scope=scope, app_id=app_id)
        log_all(f"🤖 [社媒解析] 收到来自 {scope}:{target_id[:8]}… 的社媒链接: {url[:50]}")
        cfg_snap = get_config()
        if not cfg_snap.get_var("QQ_COMMANDS_SOCIAL_ACK", True):
            return None
        if cfg_snap.delivery.qq_commands_translate_social:
            return "🔍 收到社媒链接，正在提取原图/视频与 AI 双语翻译…"
        return "🔍 收到社媒链接，正在提取原图/视频…"

    # 3. 指令解析（支持 / 开头 或 预定义中文简写指令）
    cmd_name = ""
    cmd_args = ""
    if content.startswith("/"):
        cmd_name, _, cmd_args = content[1:].partition(" ")
    else:
        # 支持不带斜杠的中文指令（如"菜单"、"状态"、"最新 冨里奈央"）
        first_word, _, rest = content.partition(" ")
        if (
            first_word.lower() in _COMMANDS
            or first_word.lower() in _QR_COMMANDS
            or first_word.lower() in _QR_REFRESH_COMMANDS
        ):
            cmd_name = first_word
            cmd_args = rest

    if not cmd_name:
        return None

    cmd_key = cmd_name.lower().strip()
    is_qr_refresh = cmd_key in _QR_REFRESH_COMMANDS or (
        cmd_key in _QR_COMMANDS and cmd_args.strip().lower() in _QR_REFRESH_ARGS
    )
    if cmd_key in _QR_COMMANDS or is_qr_refresh:
        if group_openid:
            return None
        qr_allow = {x.upper() for x in _allowed_private_qr_senders()}
        if not sender_norm or sender_norm not in qr_allow:
            return None
        from src.platforms.onebot_qr import load_qr_config

        qr_cfg = load_qr_config()
        if not qr_cfg.enabled:
            return "⚠️ OneBot 登录画面抓取未启用，请先在管理端或 .env 中配置。"
        if is_qr_refresh:
            if qr_cfg.provider != "vnc" or not qr_cfg.allow_vnc_click:
                return "⚠️ 未启用 VNC 点击刷新功能，请先在管理端开启 allow_vnc_click。"
            if not qr_cfg.vnc_refresh_click.strip():
                return "⚠️ 未配置刷新按钮坐标 (vnc_refresh_click)，请先在管理端配置。"
        now_mono = time.monotonic()
        cooldown = max(0.0, float(qr_cfg.command_cooldown_seconds))
        last_at = _qr_last_request_at.get(sender_norm)
        if cooldown > 0 and last_at is not None and (now_mono - last_at) < cooldown:
            remain = max(1, int(cooldown - (now_mono - last_at) + 0.999))
            return f"⏳ 抓取冷却中，请 {remain} 秒后再试。"
        _qr_last_request_at[sender_norm] = now_mono
        _trigger_onebot_qr_reply(
            sender_openid,
            app_id=app_id,
            msg_id=msg_id,
            click_refresh=is_qr_refresh,
        )
        if is_qr_refresh:
            return "🔄 正在点击刷新并重新抓取 OneBot 登录画面，请稍候…"
        return "📸 正在抓取 OneBot 登录画面，请稍候…"

    if cmd_key in {"help", "帮助", "菜单"}:
        return _clip_reply(_cmd_help(cmd_args.strip(), is_private=not bool(group_openid)))

    handler = _COMMANDS.get(cmd_key)
    if handler is not None:
        try:
            reply = handler(cmd_args.strip())
        except Exception as e:
            log_all(f"⚠️ Bot 指令 /{cmd_key} 执行失败: {type(e).__name__}: {e}", is_error=True)
            return f"⚠️ 指令执行出错: {type(e).__name__}"

        log_all(f"🤖 Bot 指令 /{cmd_key} 已成功响应", is_debug=True)
        return _clip_reply(reply)
    else:
        # 收到未知指令
        return (
            f"❓ 未知指令「/{_clip(cmd_name, 20)}」\n\n"
            f"💡 您可以发送 /help 或「菜单」查看完整可用功能列表。"
        )


def _clip_reply(text: str) -> str:
    if len(text) <= MAX_REPLY_CHARS:
        return text
    return text[:MAX_REPLY_CHARS - 30] + "\n\n…（内容过长已截断）"
