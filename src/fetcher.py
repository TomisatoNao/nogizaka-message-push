# ============================================================
# fetcher.py — 核心抓取逻辑：拉取成员消息并分发推送
# ============================================================
import asyncio
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field
import os
import random
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import httpx
from anyio import BrokenResourceError, ClosedResourceError

from src import archive
from src.config.store import get_config
from src.logger import format_httpx_error, log_all, log_response
from src.http_diagnostics import is_closed_transport_error, observe_request, set_request_phase
from src.config.credentials import (
    ACCOUNT_CREDS, get_file_lock, get_mobile_api_base, get_mobile_headers,
    get_web_headers, refresh_mobile_token, refresh_token, write_time_record,
    get_refresh_state, is_account_fetch_available,
)
from src.dedup import load_sent_ids, save_sent_id
from src.translator import transcribe_and_translate_audio_with_model, translate_text_with_model
from src.notifier import (
    PREFLIGHT_DELIVERY_ERROR_CODES,
    matching_member_route_ids,
    send_member_message_detailed,
)
from src.delivery_state import (
    DeliveryStateError,
    mark_pending_routes,
    mark_successful_routes,
    pending_routes_for_member,
    reconcile_pending_routes,
    successful_routes,
)
from src.health import ErrorTier, get_tracker as _health_tracker
from src.platforms.napcat import build_message_chain

# ---- 模块级状态（由 initialize() 在 main() 中注入） ----
_http_client: httpx.AsyncClient  = None   # type: ignore
_semaphore:   asyncio.Semaphore  = None   # type: ignore

MAX_FETCH_ATTEMPTS = 3
RETRY_BASE_DELAY = 2.0   # 基础退避秒数，实际延迟 = base * 2^(attempt-1) + jitter


_HELD_LANE_LOG_COOLDOWN = 1800.0
_HELD_LANE_LOG_AT: dict[tuple[str, str, str], float] = {}


@dataclass
class _DeliveryLaneContext:
    """单成员本轮的路由 lane 协调状态。

    ``blocked_routes`` 只在当前成员循环内阻止同一路由越过失败消息；
    每条待处理记录同时写入 SQLite，下一轮/重启后可继续补偿。
    """

    blocked_routes: set[str] = field(default_factory=set)
    unresolved: dict[str, str] = field(default_factory=dict)
    handled_count: int = 0
    held_only_unresolved: bool = True


_delivery_lane_context: ContextVar[_DeliveryLaneContext | None] = ContextVar(
    "delivery_lane_context", default=None
)


async def _maybe_alert_napcat_lane_failure(
    member: dict,
    route_ids: set[str],
    errors: dict[str, str],
) -> None:
    """熔断后通过仍可用的告警路由通知 NapCat lane 积压。"""

    napcat_routes = sorted(route for route in route_ids if route.startswith("napcat:"))
    if not napcat_routes:
        return
    try:
        from src.platforms.napcat import get_send_gate_snapshot

        gate = get_send_gate_snapshot()
        threshold = int(gate.get("failure_threshold") or 3)
        streak = int(gate.get("failure_streak") or 0)
        blocked = bool(gate.get("blocked_until"))
        if streak < threshold and not blocked:
            return
        tracker = _health_tracker()
        cooldown = get_config().delivery.alert_cooldown_seconds
        if not tracker.alert_due("napcat_delivery", cooldown):
            return
        from src.notifier import send_alert_message

        member_name = str(member.get("m_name") or member.get("name") or "未知成员")
        gate_error = str(gate.get("last_error") or "")
        error_codes = sorted({
            gate_error if errors.get(route) in {None, "", "delivery_failed", "circuit_open"} and gate_error
            else errors.get(route)
            for route in napcat_routes
            if errors.get(route) or gate_error
        })
        error_text = ", ".join(error_codes[:3]) or str(gate.get("last_error") or "delivery_failed")
        if "network_error" in error_codes:
            guidance = "无法连接 OneBot HTTP 服务，请检查桥接服务及监听端口；容器运行不代表发送接口可用。"
        elif "auth_failed" in error_codes:
            guidance = "OneBot 接口鉴权失败，请核对访问令牌配置。"
        elif "qq_offline" in error_codes:
            guidance = "QQ 会话离线，请在桥接服务管理界面恢复登录。"
        elif "timeout" in error_codes:
            guidance = "OneBot 请求超时，请检查接口响应及 QQ 会话状态。"
        else:
            guidance = "请检查桥接服务的发送状态和具体错误日志。"
        text = (
            f"NapCat 路由已连续失败（成员：{member_name}，路由：{', '.join(napcat_routes[:3])}）。"
            f"错误：{error_text}；当前待补偿消息将按顺序保留。{guidance}"
        )
        try:
            delivered = await asyncio.wait_for(send_alert_message(0, text), timeout=10.0)
        except Exception as exc:
            log_all(
                f"⚠️ NapCat 投递告警发送异常 | error={type(exc).__name__}",
                is_warning=True,
            )
        else:
            log_all(
                f"{'✅' if delivered else '⚠️'} NapCat 投递告警{'已发送' if delivered else '未送达'} | "
                f"member={member_name}",
                is_debug=bool(delivered),
                is_warning=not delivered,
            )
    except Exception as exc:
        # 告警属于旁路能力，任何配置/状态读取异常不能影响 lane 推进。
        log_all(
            f"⚠️ NapCat 投递告警准备失败 | error={type(exc).__name__}",
            is_warning=True,
        )


def initialize(client: httpx.AsyncClient, semaphore: asyncio.Semaphore) -> None:
    """注入共享的 HTTP 客户端和并发信号量。"""
    global _http_client, _semaphore
    _http_client = client
    _semaphore   = semaphore


async def _fetch_get(url: str, *, headers: dict, account_id: str, operation: str):
    """测量每次 GET；关闭的传输只重建对应旧池，重试预算由抓取层统一控制。"""
    global _http_client
    client = None
    try:
        async with observe_request(operation, url, account_id=account_id, semaphore=_semaphore) as sample:
            client = _http_client
            response = await client.get(url, headers=headers)
            sample.status_code = response.status_code
            return response
    except (RuntimeError, ClosedResourceError, BrokenResourceError) as exc:
        if client is not None and is_closed_transport_error(exc):
            from src import http_pool

            try:
                set_request_phase("client_recovery")
                _http_client = await http_pool.reset_general_client(expected_client=client)
            except Exception as reset_exc:
                log_all(
                    f"HTTP 抓取连接池修复失败 | error={type(reset_exc).__name__}",
                    is_warning=True,
                )
        raise


async def fetch_member_messages(
    member: Mapping[str, Any],
    account_cfg: Mapping[str, Any] | None = None,
    backtrack_hours: int | None = None,
    skip_publish_types: tuple | list | set | None = None,
):
    """公开接口：抓取单个成员消息。"""
    return await _fetch_member_messages(
        member,
        account_cfg=account_cfg,
        backtrack_hours=backtrack_hours,
        skip_publish_types=skip_publish_types,
    )


async def push_member_messages(member: Mapping[str, Any], new_msgs: list,
                               id_list: list, id_set: set,
                               l_time_ref: list,
                               time_file: str, file_lock) -> bool:
    """公开接口：推送单个成员消息并更新状态。"""
    return await _push_member_messages(
        member, new_msgs, id_list, id_set, l_time_ref, time_file, file_lock
    )


# ──────────────────────────────────────────────
# 语音音频加载（优先复用归档本地文件，避免重复下载）
# ──────────────────────────────────────────────
async def _load_voice_audio_bytes(member: dict, msg: dict) -> tuple[bytes, str, str]:
    """加载语音消息音频字节，返回 (audio_bytes, mime_type, filename)。

    优先复用归档已落盘的本地音频文件（零重复下载）；若归档未启用或本地文件缺失，
    则使用账号鉴权请求头直接从上游媒体地址拉取到内存。
    """
    max_bytes = int(get_config().translation.translate_voice_max_bytes or (18 * 1024 * 1024))
    local_path = archive.resolve_local_media_path(member, msg)
    if local_path is not None:
        try:
            size = local_path.stat().st_size
            if 0 < size <= max_bytes:
                return (
                    local_path.read_bytes(),
                    str(msg.get("mime_type") or msg.get("content_type") or ""),
                    local_path.name,
                )
            if size > max_bytes:
                log_all(
                    f"⚠️ 语音本地文件过大 ({size / (1024 * 1024):.1f}MB)，跳过 AI 语音识别: {local_path.name}",
                    is_warning=True,
                )
                return b"", "", local_path.name
        except OSError as exc:
            log_all(f"⚠️ 读取本地归档语音文件失败 ({local_path.name}): {exc}", is_debug=True)

    file_url = str(msg.get("file") or "").strip()
    if not file_url:
        return b"", "", ""

    from src.config.credentials import get_source_headers_for_account
    headers = get_source_headers_for_account(
        member.get("account_id", "") or msg.get("account_id", ""),
        member.get("group_type", "") or msg.get("group_type", ""),
    )
    proxy_url = get_config().runtime.proxy or None
    filename = str(
        msg.get("filename")
        or msg.get("file_name")
        or msg.get("name")
        or file_url.split("?")[0].rsplit("/", 1)[-1]
    )
    try:
        async with httpx.AsyncClient(timeout=30.0, proxy=proxy_url, follow_redirects=True) as client:
            async with client.stream("GET", file_url, headers=headers) as resp:
                if resp.status_code != 200:
                    log_all(f"⚠️ 下载语音用于 AI 识别失败 HTTP {resp.status_code}", is_debug=True)
                    return b"", "", filename
                content_type = str(
                    resp.headers.get("content-type")
                    or msg.get("mime_type")
                    or msg.get("content_type")
                    or ""
                )
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if total > max_bytes:
                        log_all(
                            f"⚠️ 远端语音文件超过上限 ({max_bytes / (1024 * 1024):.1f}MB)，跳过 AI 语音识别",
                            is_warning=True,
                        )
                        return b"", content_type, filename
                    chunks.append(chunk)
                return b"".join(chunks), content_type, filename
    except Exception as exc:
        log_all(f"⚠️ 下载语音用于 AI 识别异常 ({type(exc).__name__}): {exc}", is_debug=True)
        return b"", "", filename


# ──────────────────────────────────────────────
# 单条消息处理
# ──────────────────────────────────────────────
async def _handle_message(member: dict, msg: dict,
                           id_list: list, id_set: set, l_time_ref: list) -> bool:
    """
    翻译 → 推送各通道 → 记录状态。
    返回 True 表示本条所有匹配路由均完成；在路由 lane 模式下，False
    只表示本条仍有待补偿路由，不会阻止其它健康 lane 处理后续消息。
    l_time_ref 是单元素列表，用于在此函数内修改外层的 l_time 变量。
    """
    m_name     = member["m_name"]
    group_type = member["group_type"]
    m_id       = member["m_id"]

    updated       = msg.get("updated_at", "")
    msg_id        = str(msg.get("id") or updated)
    original_text = msg.get("text", "")

    lane_context = _delivery_lane_context.get()

    if msg_id in id_set:
        l_time_ref[0] = updated
        if lane_context is not None:
            lane_context.handled_count += 1
            lane_context.unresolved.pop(msg_id, None)
        return True

    # 官方撤回消息处理：若消息已在上游被撤回且无任何媒体或正文，仅归档并更新去重集合，跳过外部通道推送
    if msg.get("state") == "canceled" and not original_text.strip() and not msg.get("file"):
        await archive.archive_message(member, msg, "")
        save_sent_id(group_type, m_id, msg_id, id_list, id_set)
        l_time_ref[0] = updated
        log_all(
            f"🚫 [成员ID: {m_id} | 名字: {m_name}] 消息已在上游被撤回 (ID: {msg_id})，仅归档记录，跳过通道推送",
            is_debug=True,
        )
        if lane_context is not None:
            lane_context.handled_count += 1
        return True

    # 翻译与归档（语音消息先行归档落盘以便零重复下载复用本地音频进行 AI 识别与翻译）
    translated = ""
    trans_model = ""
    msg_for_delivery = msg
    is_voice_msg = str(msg.get("type") or "").lower() == "voice" and bool(msg.get("file"))

    if is_voice_msg:
        # 1) 先行归档并下载语音到本地
        await archive.archive_message(member, msg, str(msg.get("_translation") or ""))
        existing_transcript = str(msg.get("_voice_transcript") or "").strip()
        existing_translation = str(msg.get("_translation") or "").strip()
        if existing_transcript or existing_translation:
            # 路由补偿重放场景：复用已识别并归档的语音原文与译文，避免重复调用 AI
            translated = existing_translation
            trans_model = str(msg.get("_voice_model") or "")
        elif (
            get_config().translation.enable_translation
            and get_config().translation.enable_voice_transcription
        ):
            audio_bytes, audio_mime, audio_name = await _load_voice_audio_bytes(member, msg)
            if audio_bytes:
                v_transcript, v_translation, v_model = await transcribe_and_translate_audio_with_model(
                    audio_bytes,
                    mime_type=audio_mime,
                    member_name=m_name,
                    group_type=group_type,
                    filename=audio_name,
                )
                if v_transcript or v_translation:
                    msg_for_delivery = dict(msg)
                    if v_transcript:
                        msg_for_delivery["_voice_transcript"] = v_transcript
                        if not original_text.strip():
                            msg_for_delivery["text"] = v_transcript
                    if v_translation:
                        translated = v_translation
                        trans_model = v_model or ""
                    elif v_model:
                        trans_model = v_model
                    if trans_model:
                        msg_for_delivery["_voice_model"] = trans_model
                    # 幂等回写归档：本地音频已存在不会重复下载，补全语音识别原文与中文译文供归档检索
                    await archive.archive_message(member, msg_for_delivery, translated)
                    log_all(
                        f"🎙️ [成员ID: {m_id} | 名字: {m_name}] 语音识别与翻译完成 | "
                        f"模型: {trans_model or '未知'} | 原文: {len(v_transcript)} 字 | "
                        f"译文: {len(translated)} 字",
                        is_debug=True,
                    )
                else:
                    log_all(
                        f"ℹ️ [成员ID: {m_id} | 名字: {m_name}] 语音未识别出有效人声或识别失败，仅推送原语音",
                        is_debug=True,
                    )
    else:
        existing_translation = str(msg.get("_translation") or "").strip()
        if existing_translation and not existing_translation.startswith("[翻译失败") and not existing_translation.startswith("[消息过长"):
            # 路由补偿重放场景：复用已归档的译文，避免每轮重复消耗 AI 翻译额度
            translated = existing_translation
        elif (
            (trans_cfg := get_config().translation).enable_translation
            and trans_cfg.enable_message_translation
            and original_text.strip()
        ):
            raw, model_name = await translate_text_with_model(original_text, m_name, group_type)
            if raw.startswith("[翻译失败") or raw.startswith("[消息过长"):
                log_all(f"⚠️ [成员ID: {m_id} | 名字: {m_name}] 翻译失败，仅推送原文 ({raw})", is_error=True)
            elif raw.strip() == original_text.strip():
                log_all(f"ℹ️ [成员ID: {m_id} | 名字: {m_name}] 翻译结果与原文一致，跳过翻译推送", is_debug=True)
            else:
                translated = raw
                trans_model = model_name or ""
                # 日志只保留可定位的元数据，不输出翻译正文：正文可能包含隐私，
                # 且多行内容会把一条事件拆成大量难以检索的日志行。
                log_all(
                    f"🌐 [成员ID: {m_id} | 名字: {m_name}] 翻译完成 | "
                    f"模型: {trans_model or '未知'} | 原文: {len(original_text)} 字 | "
                    f"译文: {len(translated)} 字",
                    is_debug=True,
                )

        # 归档（先行下载媒体并持久化，保证本地素材就绪供各推送通道复用）
        await archive.archive_message(member, msg, translated)

    # 推送各通道（若含有媒体，各通道直接复用本地素材，免去重复网络请求）
    chain = build_message_chain(m_name, updated, msg_for_delivery, translated, model_name=trans_model)
    delivered_routes = successful_routes(group_type, m_id, msg_id)
    skip_routes = set(delivered_routes)
    if lane_context is not None:
        # 同一成员本轮内，某路由一旦在较早消息失败，就不能越过它发送
        # 后续消息；其它路由不受影响。
        skip_routes.update(lane_context.blocked_routes)
    delivery_options = {"skip_route_ids": skip_routes}
    if os.environ.get("MEMBER_DELIVERY_INTENTS_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}:
        if not all((group_type, m_id, msg_id, updated)):
            raise DeliveryStateError("成员消息缺少持久投递所需的标识或时间")
        delivery_options["intent_identity"] = (str(group_type), str(m_id), msg_id, str(updated))
    report = await send_member_message_detailed(member, chain, **delivery_options)
    successful = {attempt.route_id for attempt in report.attempts if attempt.ok}
    attempted = {attempt.route_id for attempt in report.attempts}
    failed_attempts = {
        attempt.route_id: str(attempt.error_code or "delivery_failed")
        for attempt in report.attempts
        if not attempt.ok
    }

    if lane_context is None:
        # 兼容直接调用 _handle_message 的旧入口；真正的成员循环会在
        # 下方使用 route lane 语义，不改变旧测试/插件的布尔契约。
        mark_successful_routes(group_type, m_id, msg_id, successful)
        if report.failure_count:
            log_all(
                f"⚠️ [成员ID: {m_id} | 名字: {m_name}] 消息推送失败，保留时间戳等待下次重试",
                is_error=True,
            )
            return False
        log_all(
            f"📤 [成员ID: {m_id} | 名字: {m_name}] 成功分发 1 条消息 (ID: {msg_id})",
            is_debug=True,
        )
        save_sent_id(group_type, m_id, msg_id, id_list, id_set)
        l_time_ref[0] = updated
        delay = max(0, get_config().delivery.qq_send_interval + random.uniform(-0.3, 0.5))  # nosec B311
        await asyncio.sleep(delay)
        return True

    matched = set(report.matched_route_ids)
    if not matched:
        # 兼容自定义/旧版 notifier 返回只有 attempts 的报告。
        matched.update(attempted)
    completed = set(delivered_routes) | successful
    pending = matched - completed
    if successful:
        mark_successful_routes(
            group_type, m_id, msg_id, successful, message_time=updated
        )
    if pending:
        attempted_failed_routes = {
            attempt.route_id
            for attempt in report.attempts
            if not attempt.ok and attempt.error_code not in PREFLIGHT_DELIVERY_ERROR_CODES
        }
        mark_pending_routes(
            group_type,
            m_id,
            msg_id,
            updated,
            pending,
            errors=failed_attempts,
            attempted_route_ids=attempted_failed_routes,
        )
        # 失败路由及其后续消息都留在该 lane 的队列中，不能乱序越过。
        lane_context.blocked_routes.update(failed_attempts)
        lane_context.unresolved[msg_id] = str(updated or "")
        is_held_only = (
            bool(failed_attempts)
            and not successful
            and all(code == "delivery_held" for code in failed_attempts.values())
        )
        lane_msg = (
            f"⚠️ [成员ID: {m_id} | 名字: {m_name}] 消息部分投递，"
            f"健康路由继续，待补偿 {len(pending)} 个路由 (ID: {msg_id})"
        )
        msg_log_key = (str(group_type), str(m_id), str(msg_id))
        if is_held_only:
            now_mono = time.monotonic()
            last_at = _HELD_LANE_LOG_AT.get(msg_log_key)
            if last_at is not None and now_mono - last_at < _HELD_LANE_LOG_COOLDOWN:
                log_all(lane_msg, is_debug=True)
            else:
                _HELD_LANE_LOG_AT[msg_log_key] = now_mono
                log_all(lane_msg, is_error=True)
        else:
            lane_context.held_only_unresolved = False
            _HELD_LANE_LOG_AT.pop(msg_log_key, None)
            log_all(lane_msg, is_error=True)
        await _maybe_alert_napcat_lane_failure(member, pending, failed_attempts)
    else:
        lane_context.unresolved.pop(msg_id, None)
        log_all(
            f"📤 [成员ID: {m_id} | 名字: {m_name}] 成功分发 1 条消息 (ID: {msg_id})",
            is_debug=True,
        )
        save_sent_id(group_type, m_id, msg_id, id_list, id_set)

    lane_context.handled_count += 1
    l_time_ref[0] = updated
    delay = max(0, get_config().delivery.qq_send_interval + random.uniform(-0.3, 0.5))  # nosec B311 -- 基于配置值随机微调
    if report.attempts:
        await asyncio.sleep(delay)
    return not pending


# ──────────────────────────────────────────────
# 单成员轮询
# ──────────────────────────────────────────────
async def _fetch_member_messages(
    member: Mapping[str, Any],
    account_cfg: Mapping[str, Any] | None = None,
    backtrack_hours: int | None = None,
    skip_publish_types: tuple | list | set | None = None,
):
    """
    Phase 1（并发抓取）：读取时间戳 → API 请求（含 401 续期/重试）→ 排序过滤。
    返回 (new_msgs, id_list, id_set, l_time_ref, time_file, file_lock) 或 None。
    """
    account_id   = member.get("account_id") or ""
    group_type   = member.get("group_type") or ""
    m_id         = member.get("m_id") or ""
    m_name       = member.get("m_name") or ""

    if not account_id or not m_id:
        # 该成员未绑定 Message 账号（例如纯社媒/博客监控成员），静默跳过 Message 抓取
        return None

    # 只推 TG 的成员可以没有 QQ 群；0 表示告警不走 NapCat
    target_groups = member.get("target_groups") or []
    target_group  = target_groups[0] if target_groups else 0

    cred = ACCOUNT_CREDS.get(account_id)
    if not cred:
        log_all(f"🚨 [成员ID: {m_id} | 名字: {m_name}] 账号 {account_id} 无可用凭据", is_error=True)
        _health_tracker().record_member_fetch(m_name, False, ErrorTier.PERSISTENT, f"账号 {account_id} 无可用凭据")
        return None

    # 主动续期失败后禁止继续拿旧 Token 扫描所有成员；网络型失败会在冷却
    # 到期后自动恢复，认证型失败则等待用户更新凭据并由管理端清除状态。
    fetch_available, refresh_reason = is_account_fetch_available(account_id)
    if not fetch_available:
        refresh_state = get_refresh_state(account_id)
        failure_kind = refresh_state.get("kind", "unknown")
        tier = ErrorTier.PERSISTENT if failure_kind == "credential_invalid" else ErrorTier.TRANSIENT
        message = f"账号 {account_id} {refresh_reason}，跳过成员抓取"
        log_all(f"⏸️ [成员ID: {m_id} | 名字: {m_name}] {message}", is_debug=True)
        _health_tracker().record_member_fetch(m_name, False, tier, message)
        return None

    # 优先从 SQLite 数据库获取时间戳水位线，旧磁盘文本文件作为平滑过渡
    l_time = archive.get_timeline_watermark(group_type, m_id)
    time_dir = get_config().archive.time_record_dir
    time_file = os.path.join(time_dir, f"time_{group_type}_{m_id}.txt") if time_dir else ""
    file_lock = get_file_lock(time_file or f"{group_type}_{m_id}")

    if not l_time and time_file and os.path.exists(time_file):
        try:
            with open(time_file, "r", encoding="utf-8") as f:
                l_time = f.read().strip()
            if l_time:
                archive.set_timeline_watermark(group_type, m_id, l_time)
        except (OSError, UnicodeError) as exc:
            log_all(f"⚠️ [成员ID: {m_id} | 名字: {m_name}] 读取旧时间水位线失败: {type(exc).__name__}: {exc}", is_error=True)

    # 路由 lane 的失败消息不能依赖上游 timeline 长期保留；优先把最早
    # 待补偿时间拉回查询窗口，并在成功响应后从本地归档索引恢复消息。
    # 路由配置可能在 NapCat 故障期间被关闭、删除或改过滤条件。先同步
    # 活跃 route_id：停用路由的历史记录保留在 SQLite，但进入 suspended
    # 状态，不再把成员时间水位永久拉回；恢复同一 route_id 时自动重试。
    active_route_ids = set(matching_member_route_ids(member))
    reconcile_pending_routes(group_type, m_id, active_route_ids)
    pending_rows = pending_routes_for_member(group_type, m_id)
    pending_message_ids = [str(row.get("message_id") or "") for row in pending_rows]
    pending_times = [str(row.get("message_time") or "") for row in pending_rows if row.get("message_time")]
    if pending_times and (not l_time or min(pending_times) < str(l_time)):
        l_time = min(pending_times)

    is_first_fetch = False
    if not l_time:
        is_first_fetch = True
        effective_backtrack = backtrack_hours if backtrack_hours is not None else get_config().monitor.backtrack_hours
        l_time = (
            datetime.now(timezone.utc) - timedelta(hours=effective_backtrack)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")

    # ── 订阅感知优化：未订阅/已离线成员跳过日常实时抓取 ──
    from src.member_directory import is_member_active_subscription, get_member_subscription
    sub_is_active = is_member_active_subscription(account_id, m_id)
    if sub_is_active is False:
        if is_first_fetch:
            log_all(f"ℹ️ [成员ID: {m_id} | 名字: {m_name}] 处于曾订阅/离线状态，首次巡查尝试建立历史归档 (past_messages)", is_debug=True)
        else:
            sub_info = get_member_subscription(account_id, m_id) or {}
            sub_state_txt = sub_info.get("state", "未订阅")
            if sub_state_txt in ("cancelled", "canceled"):
                sub_state_txt = f"{sub_state_txt}(已到期)"
            log_all(f"⏸️ [成员ID: {m_id} | 名字: {m_name}] 订阅状态为【{sub_state_txt}】，跳过实时抓取 (保留社媒/博客/离线归档)", is_debug=True)
            return None

    id_list, id_set = load_sent_ids(group_type, m_id)
    l_time_ref = [l_time]

    auth_refreshed = False
    for attempt in range(1, MAX_FETCH_ATTEMPTS + 1):
        try:
            acc_cfg = account_cfg if account_cfg is not None else get_config().monitor.accounts.get(account_id, {})
            is_mobile = acc_cfg.get("auth_method") == "mobile"

            # ── URL 构建 ──
            if is_mobile:
                base = acc_cfg.get("api_base") or get_mobile_api_base(account_id, account_cfg=acc_cfg)
            elif acc_cfg.get("api_base"):
                base = acc_cfg["api_base"]
            elif group_type.lower() == "yodel":
                base = "https://api.service.yodel-app.com"
            else:
                base = f"https://api.message.{group_type}.com"

            url = (
                f"{base.rstrip('/')}/v2/groups/{m_id}/timeline"
                f"?updated_from={quote(l_time_ref[0])}&count=200&order=asc"
            )
            past_url = f"{base.rstrip('/')}/v2/groups/{m_id}/past_messages"

            # ── Header 构建（在 await 发起请求前捕获本次实际发送的 token，确保并发 401 刷新去重生效） ──
            sent_token = str(cred.get("token") or "")
            if is_mobile:
                headers = get_mobile_headers(account_id, account_cfg=acc_cfg)
            else:
                cookie_str = "; ".join(f"{k}={v}" for k, v in (cred.get("cookies") or {}).items())
                headers = get_web_headers(
                    group_type, sent_token,
                    app_tag=acc_cfg.get("app_tag"),
                    api_base=acc_cfg.get("api_base"),
                    web_origin=acc_cfg.get("web_origin"),
                )
                headers["cookie"] = cookie_str

            # 首次请求成功是正常路径，不额外打印“开始请求”噪声；只有真正进入
            # 重试时才保留尝试次数，失败分支本身会记录具体状态码/异常类型。
            if attempt > 1:
                log_all(
                    f"🔁 [成员ID: {m_id} | 名字: {m_name}] 重试 API 请求 "
                    f"(尝试 {attempt}/{MAX_FETCH_ATTEMPTS})",
                    is_debug=True,
                )
            resp = await _fetch_get(url, headers=headers, account_id=account_id, operation="timeline")

            if resp.status_code == 200:
                try:
                    msgs = resp.json().get("messages", [])
                except ValueError:
                    log_all(f"🚨 [成员ID: {m_id} | 名字: {m_name}] API 响应 HTTP 200 但不是合法 JSON", is_error=True)
                    _health_tracker().record_member_fetch(m_name, False, ErrorTier.TRANSIENT, "API 响应非 JSON")
                    return None

                if pending_message_ids:
                    # 归档索引只存消息本体，投递状态表仍不携带正文；
                    # API 返回的新版本优先，归档记录用于补齐被截断的历史。
                    archived_pending = archive.load_messages_by_ids(m_name, pending_message_ids)
                    if archived_pending:
                        existing_ids = {
                            str(item.get("id") or item.get("updated_at") or "")
                            for item in msgs
                        }
                        msgs.extend(
                            item for item in archived_pending
                            if str(item.get("id") or item.get("updated_at") or "") not in existing_ids
                        )
                        log_all(
                            f"♻️ [成员ID: {m_id} | 名字: {m_name}] 恢复待投递消息 "
                            f"{len(archived_pending)} 条",
                            is_debug=True,
                        )

                # 首次加入监控时，额外尝试拉取过去 24 小时历史消息 (/past_messages)
                if is_first_fetch:
                    try:
                        past_resp = await _fetch_get(
                            past_url, headers=headers, account_id=account_id, operation="past_messages",
                        )
                        if past_resp.status_code == 200:
                            past_msgs = past_resp.json().get("messages", [])
                            if past_msgs:
                                log_all(f"📥 [成员ID: {m_id} | 名字: {m_name}] 首次巡查：成功拉取 {len(past_msgs)} 条订阅前历史消息 (past_messages)", is_debug=True)
                                existing_ids = {str(m.get("id") or m.get("updated_at", "")) for m in msgs}
                                for pm in past_msgs:
                                    if str(pm.get("id") or pm.get("updated_at", "")) not in existing_ids:
                                        msgs.append(pm)
                    except httpx.TimeoutException:
                        log_all(f"⚠️ [成员ID: {m_id} | 名字: {m_name}] 拉取 past_messages 超时，已跳过历史补偿", is_debug=True)
                    except httpx.RequestError as e:
                        log_all(f"⚠️ [成员ID: {m_id} | 名字: {m_name}] 拉取 past_messages 网络失败: {format_httpx_error(e)}", is_debug=True)
                    except ValueError:
                        log_all(f"⚠️ [成员ID: {m_id} | 名字: {m_name}] past_messages 响应不是合法 JSON", is_debug=True)
                    except Exception as e:  # 可选历史补偿不可阻断实时抓取，但必须可追踪。
                        log_all(f"⚠️ [成员ID: {m_id} | 名字: {m_name}] past_messages 未处理异常: {type(e).__name__}: {e}", is_error=True)

                effective_skip_types = skip_publish_types if skip_publish_types is not None else get_config().monitor.skip_publish_types
                new_msgs = sorted(
                    [
                        m for m in msgs
                        if m.get("updated_at")
                        and m.get("updated_at") >= l_time_ref[0]
                        and m.get("publish_type") not in effective_skip_types
                    ],
                    key=lambda x: x["updated_at"],
                )
                truly_new = [m for m in new_msgs if str(m.get("id") or m.get("updated_at", "")) not in id_set]
                log_all(
                    f"📥 [成员ID: {m_id} | 名字: {m_name}] API 成功 | HTTP 200 | "
                    f"原始消息 {len(msgs)} 条 | 待处理 {len(truly_new)} 条",
                    is_debug=True,
                )

                if truly_new:
                    log_response(resp.text)
                elif is_first_fetch:
                    archive.set_timeline_watermark(group_type, m_id, l_time_ref[0])

                _health_tracker().record_member_fetch(m_name, True)
                return (new_msgs, id_list, id_set, l_time_ref, time_file, file_lock)

            elif resp.status_code == 401:
                log_response(resp.text)
                body_snippet = resp.text[:300] if resp.text else "(空响应)"
                if auth_refreshed or attempt >= MAX_FETCH_ATTEMPTS:
                    log_all(f"🔥 [成员ID: {m_id} | 名字: {m_name}] HTTP 401 达到最大尝试次数，放弃轮询 | {body_snippet}", is_error=True)
                    _health_tracker().record_member_fetch(m_name, False, ErrorTier.PERSISTENT, f"401 认证失败 (已重试{attempt}次)")
                    return None
                log_all(
                    f"⚠️ [成员ID: {m_id} | 名字: {m_name}] 触发 HTTP 401，尝试刷新账号 {account_id} token "
                    f"(尝试 {attempt}/{MAX_FETCH_ATTEMPTS})...",
                    is_error=True,
                )
                if is_mobile:
                    if not await refresh_mobile_token(
                        account_id, target_group, old_token=sent_token, account_cfg=acc_cfg
                    ):
                        log_all(f"🔥 {m_name} 账号移动端刷新失败，放弃本次轮询", is_error=True)
                        state = get_refresh_state(account_id)
                        tier = ErrorTier.PERSISTENT if state.get("kind") == "credential_invalid" else ErrorTier.TRANSIENT
                        _health_tracker().record_member_fetch(m_name, False, tier, "移动端 Token 刷新失败")
                        return None
                else:
                    if not await refresh_token(
                        account_id, target_group, old_token=sent_token, account_cfg=acc_cfg
                    ):
                        log_all(f"🔥 {m_name} 账号刷新失败，放弃本次轮询", is_error=True)
                        state = get_refresh_state(account_id)
                        tier = ErrorTier.PERSISTENT if state.get("kind") == "credential_invalid" else ErrorTier.TRANSIENT
                        _health_tracker().record_member_fetch(m_name, False, tier, "Web Token 刷新失败")
                        return None
                auth_refreshed = True
                continue

            else:
                log_response(resp.text)
                body_snippet = resp.text[:300] if resp.text else "(空响应)"
                log_all(f"🚨 {m_name} 异常状态码 HTTP {resp.status_code} | {body_snippet}", is_error=True)
                _health_tracker().record_member_fetch(m_name, False, ErrorTier.TRANSIENT, f"HTTP {resp.status_code}")
                return None

        except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as e:
            log_all(
                f"🔥 {m_name} 网络错误 (尝试 {attempt}/{MAX_FETCH_ATTEMPTS}): {format_httpx_error(e)}",
                is_debug=attempt == 1,
                is_warning=1 < attempt < MAX_FETCH_ATTEMPTS,
                is_error=attempt >= MAX_FETCH_ATTEMPTS,
            )
            if attempt < MAX_FETCH_ATTEMPTS:
                delay = RETRY_BASE_DELAY * (2 ** (attempt - 1)) + random.uniform(0, 1.5)  # nosec B311
                log_all(f"⏳ {m_name} {delay:.1f}s 后重试...", is_debug=True)
                set_request_phase("retry_backoff")
                await asyncio.sleep(delay)
            else:
                _health_tracker().record_member_fetch(m_name, False, ErrorTier.TRANSIENT, f"网络错误: {format_httpx_error(e)}")
                return None

        except httpx.RequestError as e:
            log_all(
                f"🔥 {m_name} HTTP 请求失败 (尝试 {attempt}/{MAX_FETCH_ATTEMPTS}): {format_httpx_error(e)}",
                is_error=True,
            )
            if attempt < MAX_FETCH_ATTEMPTS:
                delay = RETRY_BASE_DELAY * (2 ** (attempt - 1)) + random.uniform(0, 1.5)  # nosec B311
                set_request_phase("retry_backoff")
                await asyncio.sleep(delay)
                continue
            _health_tracker().record_member_fetch(m_name, False, ErrorTier.TRANSIENT, "HTTP 请求失败")
            return None

        except (RuntimeError, ClosedResourceError, BrokenResourceError) as e:
            if is_closed_transport_error(e):
                log_all(f"⚠️ {m_name} 传输已关闭，已尝试修复连接池 | error={type(e).__name__}", is_warning=True)
                if attempt < MAX_FETCH_ATTEMPTS:
                    set_request_phase("retry_backoff")
                    await asyncio.sleep(1.0)
                    continue
            log_all(f"🔥 {m_name} 运行时异常: {format_httpx_error(e)}", is_error=True)
            _health_tracker().record_member_fetch(m_name, False, ErrorTier.TRANSIENT, format_httpx_error(e))
            return None

        except Exception as e:
            log_all(f"🔥 {m_name} 巡查异常 ({type(e).__name__}): {e}", is_error=True)
            _health_tracker().record_member_fetch(m_name, False, ErrorTier.TRANSIENT, f"未预料错误: {type(e).__name__}")
            return None

    return None


async def _push_member_messages(member: dict, new_msgs: list,
                                 id_list: list, id_set: set,
                                 l_time_ref: list,
                                 time_file: str, file_lock) -> bool:
    """
    Phase 2（按路由 lane 推送）：消息仍按时间顺序准备，但每个路由
    只允许在自己的前序消息完成后继续；某路由失败不会阻断其它路由。
    返回 True 表示本批没有待补偿路由，False 表示仍有持久化积压。
    """
    m_name = member["m_name"]
    truly_new = [m for m in new_msgs
                 if str(m.get("id") or m.get("updated_at", "")) not in id_set]
    lane_context = _DeliveryLaneContext()
    context_token = _delivery_lane_context.set(lane_context)
    try:
        for msg in new_msgs:
            handled_before = lane_context.handled_count
            ok = await _handle_message(member, msg, id_list, id_set, l_time_ref)
            if not ok and lane_context.handled_count == handled_before:
                # 旧扩展/单测可能替换了只返回 bool 的 _handle_message；
                # 无法获得 lane 结果时保持原先的“失败即停”安全语义。
                archive.set_timeline_watermark(member["group_type"], member["m_id"], l_time_ref[0])
                if time_file:
                    await write_time_record(time_file, file_lock, l_time_ref[0])
                _health_tracker().record_member_push(m_name, False)
                return False
    except DeliveryStateError as exc:
        # l_time_ref advances only after this message's route state is durable.
        # Stop before a later message can move the watermark across this gap.
        archive.set_timeline_watermark(member["group_type"], member["m_id"], l_time_ref[0])
        log_all(
            f"⚠️ [{m_name}] 投递状态保存或读取失败，保留安全水位 | "
            f"error={type(exc).__name__}",
            is_error=True,
        )
        _health_tracker().record_member_push(m_name, False)
        return False
    except asyncio.CancelledError:
        # 路由状态和 sent_id 在单条消息成功后已落盘；取消可能发生在
        # 后续发送间隔或下一条消息等待期间。先 checkpoint 最后一条成功
        # 消息的 SQLite 水位线，避免恢复后重复扫描已完成进度，再保留
        # 取消语义让上层结束本轮。SQLite 是当前水位线的主来源，旧时间
        # 文件同步在取消路径跳过，下一轮仍会以数据库值为准。
        archive.set_timeline_watermark(member["group_type"], member["m_id"], l_time_ref[0])
        _health_tracker().record_member_push(m_name, False)
        raise
    finally:
        _delivery_lane_context.reset(context_token)

    # 待补偿路由已写入 delivery_pending_routes，成员总水位可以推进到
    # 本批最后一条；下一次抓取会按最早 pending 时间回放归档消息。
    archive.set_timeline_watermark(member["group_type"], member["m_id"], l_time_ref[0])
    if time_file:
        await write_time_record(time_file, file_lock, l_time_ref[0])

    new_count = len(truly_new)
    member_log_key = ("__member__", str(member["group_type"]), str(member["m_id"]))
    if lane_context.unresolved:
        summary_msg = (
            f"⚠️ {m_name} 已处理 {new_count} 条消息，"
            f"待补偿 {len(lane_context.unresolved)} 条消息/路由 lane"
        )
        if new_count == 0 and lane_context.held_only_unresolved:
            now_mono = time.monotonic()
            last_at = _HELD_LANE_LOG_AT.get(member_log_key)
            if last_at is not None and now_mono - last_at < _HELD_LANE_LOG_COOLDOWN:
                log_all(summary_msg, is_debug=True)
            else:
                _HELD_LANE_LOG_AT[member_log_key] = now_mono
                log_all(summary_msg, is_error=True)
        else:
            _HELD_LANE_LOG_AT.pop(member_log_key, None)
            log_all(summary_msg, is_error=True)
        _health_tracker().record_member_push(m_name, False)
        return False
    _HELD_LANE_LOG_AT.pop(member_log_key, None)
    if new_count > 0:
        log_all(f"✅ {m_name} 推送 {new_count} 条新消息")
    _health_tracker().record_member_push(m_name, True)
    return True
