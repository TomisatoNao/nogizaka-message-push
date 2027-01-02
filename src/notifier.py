# ============================================================
# notifier.py — QQ 多通道推送调度 (已解耦)
# ============================================================
import asyncio
from dataclasses import dataclass
import inspect
import time
from typing import Awaitable, Callable

import httpx

from src.config.store import get_config
from src.logger import log_all
from src.platforms.napcat import record_send_timeout, send_qq_message, track_delivery_progress
from src.platforms import qq_official
from src.platforms.qq_official import get_configured_bots, has_bots
from src.platforms import tgbot
from src import health
from src.health import ErrorTier
from src.utils import match_member_filter
from src.delivery_state import DeliveryStateError, held_member_routes
from src.delivery_receipts import durable_delivery_receipts


PREFLIGHT_DELIVERY_ERROR_CODES = frozenset({
    "delivery_held",
    "delivery_state_unavailable",
    "delivery_identity_missing",
})


@dataclass(frozen=True)
class DeliveryAttempt:
    """一次路由投递的安全结果摘要。

    ``error_code`` 只保留可展示、可聚合的分类，不携带上游响应或凭证，
    这样既能诊断部分失败，也不会把 Bot Token 等内容带进管理端日志。
    """

    channel: str
    route_id: str
    label: str
    target: str
    ok: bool
    error_code: str | None = None


@dataclass(frozen=True)
class DeliveryReport:
    """一条消息在多个已匹配目标上的投递结果。"""

    attempts: tuple[DeliveryAttempt, ...]
    # 即使路由因前序消息失败或幂等状态而被本次跳过，也保留完整的
    # 匹配集合；队列协调器据此区分“没有路由”和“还有待补偿路由”。
    matched_route_ids: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """至少一个目标已成功接收；保持旧接口的去重/重试语义。"""
        return any(attempt.ok for attempt in self.attempts)

    @property
    def partial(self) -> bool:
        return self.ok and any(not attempt.ok for attempt in self.attempts)

    @property
    def success_count(self) -> int:
        return sum(attempt.ok for attempt in self.attempts)

    @property
    def failure_count(self) -> int:
        return sum(not attempt.ok for attempt in self.attempts)

    @property
    def matched_count(self) -> int:
        return len(self.matched_route_ids) or len(self.attempts)

    @property
    def attempted_count(self) -> int:
        return sum(
            attempt.error_code not in PREFLIGHT_DELIVERY_ERROR_CODES
            for attempt in self.attempts
        )

    @property
    def skipped_count(self) -> int:
        return max(0, self.matched_count - self.attempted_count)


def _classify_delivery_exception(exc: Exception) -> str:
    """将跨通道异常压缩为稳定、安全的错误码。"""
    if isinstance(exc, (asyncio.TimeoutError, httpx.TimeoutException)):
        return "timeout"
    if isinstance(exc, httpx.RequestError):
        return "network_error"
    if isinstance(exc, (ValueError, TypeError)):
        return "invalid_response"
    return "unexpected_error"


_NAPCAT_VIDEO_MIN_BUDGET_SECONDS = 120.0


def _chain_has_video(message_chain: list[dict] | None) -> bool:
    return any(isinstance(seg, dict) and seg.get("type") == "video" for seg in (message_chain or ()))


def _route_timeout_seconds(channel: str, *, has_video: bool = False) -> float | None:
    """返回通道级投递预算。

    NapCat 的 OneBot 请求可能在 HTTP 已连通但 QQNT 无响应时长时间等待，
    因而需要独立于共享客户端的单路预算；包含视频时自动放宽至至少 120 秒，
    与底层 NapCat 视频 HTTP 读写超时保持一致。其它通道继续使用各自的 SDK
    超时策略，避免把媒体上传等既有行为意外截短。
    """

    if channel != "napcat":
        return None
    raw = get_config().delivery.napcat_send_timeout_seconds
    try:
        budget = float(raw)
    except (TypeError, ValueError):
        budget = 45.0
    if has_video:
        budget = max(budget, _NAPCAT_VIDEO_MIN_BUDGET_SECONDS)
    return max(1.0, min(300.0, budget))


async def _run_delivery(
    channel: str,
    route_id: str,
    label: str,
    target: str,
    sender: Callable[[], Awaitable[bool]],
    *,
    known_error: str | None = None,
    timeout_seconds: float | None = None,
) -> DeliveryAttempt:
    """执行单个路由，确保一个协程异常不会吞掉同批其他通道。"""
    if known_error:
        return DeliveryAttempt(channel, route_id, label, target, False, known_error)

    active_progress = None

    async def invoke_sender() -> tuple[bool, str]:
        nonlocal active_progress
        if channel == "napcat":
            # 布尔兼容接口会丢失底层错误；上下文随 wait_for 子任务传递，
            # 每个路由各自保存结果，不能读取全局熔断器猜测本次错误。
            with track_delivery_progress() as progress:
                active_progress = progress
                ok = bool(await sender())
                return ok, progress.last_error_code
        return bool(await sender()), ""

    try:
        budget = _route_timeout_seconds(channel) if timeout_seconds is None else timeout_seconds
        if budget is not None:
            ok, error_code = await asyncio.wait_for(invoke_sender(), timeout=budget)
        else:
            ok, error_code = await invoke_sender()
    except asyncio.TimeoutError:
        # 仅在确实非门闩等待阶段超时才计入熔断；门闩排队等待超时未发出请求，
        # 不得误触全局熔断。
        if channel == "napcat" and not (active_progress is not None and getattr(active_progress, "waiting_for_gate", False)):
            record_send_timeout(target)
        return DeliveryAttempt(channel, route_id, label, target, False, "timeout")
    except Exception as exc:  # 外部 SDK / 网络调用的边界，必须隔离单路失败
        error_code = _classify_delivery_exception(exc)
        return DeliveryAttempt(channel, route_id, label, target, False, error_code)
    return DeliveryAttempt(
        channel, route_id, label, target, ok, None if ok else error_code or "delivery_failed"
    )


_HELD_REPORT_LOG_COOLDOWN = 1800.0
_HELD_REPORT_LOG_AT: dict[tuple[str, str], float] = {}


def _record_delivery_report(context: str, report: DeliveryReport) -> None:
    """写入通道健康状态和可读日志，不记录不可信的原始异常文本。"""
    for attempt in report.attempts:
        health.get_tracker().record_channel(
            attempt.channel, attempt.ok, attempt.error_code
        )
        if attempt.ok:
            log_all(
                f"✅ [{context} | 通道: {attempt.label} | 目标: {attempt.target}] 推送成功",
                is_debug=True,
            )

    failed = [attempt for attempt in report.attempts if not attempt.ok]
    if not failed:
        for key in [k for k in _HELD_REPORT_LOG_AT if k[0] == context]:
            _HELD_REPORT_LOG_AT.pop(key, None)
        if report.skipped_count:
            log_all(
                f"ℹ️ [{context}] 路由幂等跳过 | 匹配 {report.matched_count}，"
                f"尝试 {report.attempted_count}，跳过 {report.skipped_count}",
                is_debug=True,
            )
        return

    details = "; ".join(
        f"{attempt.label} -> {attempt.target} ({attempt.error_code})"
        for attempt in failed
    )
    state = "部分目标失败" if report.ok else "全部目标失败"
    msg = (
        f"⚠️ [{context}] {state}，匹配 {report.matched_count}，尝试 {report.attempted_count}，"
        f"成功 {report.success_count}，失败 {report.failure_count}，跳过 {report.skipped_count}；{details}"
    )
    held_only = (
        report.attempted_count == 0
        and all(attempt.error_code == "delivery_held" for attempt in failed)
    )
    if held_only:
        now = time.monotonic()
        key = (context, details)
        last_at = _HELD_REPORT_LOG_AT.get(key)
        if last_at is not None and now - last_at < _HELD_REPORT_LOG_COOLDOWN:
            log_all(msg, is_debug=True)
            return
        _HELD_REPORT_LOG_AT[key] = now
    log_all(msg, is_error=True)
    health.get_tracker().record_error(
        f"{context}{state}: {details}", ErrorTier.TRANSIENT
    )


def enabled_channels() -> list[str]:
    delivery = get_config().delivery
    channels: list[str] = []
    if delivery.enable_napcat_qq:
        channels.append("napcat")
    if delivery.enable_qq_official_bot and has_bots():
        channels.append("official")
    # 只有成功初始化且具备专属 Token 的 Bot 才算可用通道；
    # 声明了路由但凭证缺失时不能把 Telegram 误报为已启用。
    if delivery.enable_tg_bot and tgbot.get_configured_bots():
        channels.append("tg")
    return channels


def matching_member_route_ids(member: dict) -> tuple[str, ...]:
    """返回成员当前配置下匹配到的稳定路由 ID。

    该函数只做路由规划，不执行网络请求；消息队列可以先登记每个 lane
    的待处理状态，再决定本轮哪些路由实际尝试发送。
    """

    m_name = member.get("m_name") or member.get("name") or "未知成员"
    m_id = member.get("m_id") or member.get("id")
    matched: set[str] = set()

    delivery = get_config().delivery
    if delivery.enable_napcat_qq:
        for route in delivery.napcat_routes:
            if not route.get("push_message", True):
                continue
            gid = route.get("group_id")
            if gid and match_member_filter(m_name, route.get("member_filter") or [], m_id):
                matched.add(f"napcat:{gid}")

    if delivery.enable_qq_official_bot:
        for bot in get_configured_bots():
            if not bot.push_message or not match_member_filter(m_name, bot.member_filter, m_id):
                continue
            if bot.target_openid:
                matched.add(f"official:{bot.name}:private")
            if bot.group_openid:
                matched.add(f"official:{bot.name}:group")

    if delivery.enable_tg_bot:
        for bot in tgbot.get_configured_bots():
            if bot.target_chat and bot.push_message and match_member_filter(m_name, bot.member_filter, m_id):
                matched.add(f"tg:{bot.name}")

    return tuple(sorted(matched))


def _route_attempt_identity(route_id: str) -> tuple[str, str, str]:
    """Build safe display metadata for a route before any sender is invoked."""

    if route_id.startswith("napcat:"):
        target = route_id.partition(":")[2]
        return "napcat", "NapCat", f"群 {target}"
    if route_id.startswith("official:"):
        channel, separator, destination = route_id.rpartition(":")
        name = channel.removeprefix("official:") if separator else route_id.removeprefix("official:")
        target_kind = "群聊" if destination == "group" else "私聊"
        return channel or "official", f"官方Bot:{name}", f"官方Bot {name} {target_kind}"
    if route_id.startswith("tg:"):
        name = route_id.removeprefix("tg:")
        return route_id, f"TG:{name}", f"Telegram {name}"
    return route_id.partition(":")[0], route_id, route_id


def _failed_route_attempt(route_id: str, error_code: str) -> DeliveryAttempt:
    channel, label, target = _route_attempt_identity(route_id)
    return DeliveryAttempt(channel, route_id, label, target, False, error_code)


async def _invoke_tg_member_send(bot, message_chain: list[dict], member_name: str) -> bool:
    """兼容旧版/测试替身的 1 参 send_member_message(chain) 签名，新版传入 member_name 复用本地归档。"""
    fn = bot.send_member_message
    try:
        params = inspect.signature(fn).parameters
        accepts_member_name = "member_name" in params or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
    except (TypeError, ValueError):
        accepts_member_name = False
    if accepts_member_name:
        return bool(await fn(message_chain, member_name=member_name))
    return bool(await fn(message_chain))


async def _run_member_delivery_with_intent(
    identity,
    channel,
    route_id,
    label,
    target,
    sender,
    *,
    known_error=None,
    timeout_seconds: float | None = None,
):
    """Protect a member route before invoking its sender."""
    from src.member_send_intent import begin_send_intent, finish_send_intent

    if known_error:
        return DeliveryAttempt(channel, route_id, label, target, False, known_error)

    group, member_id, message_id, message_time = identity
    try:
        token = begin_send_intent(group, member_id, message_id, route_id, message_time)
    except DeliveryStateError:
        return DeliveryAttempt(channel, route_id, label, target, False, "delivery_state_unavailable")
    if token is None:
        return DeliveryAttempt(channel, route_id, label, target, False, "delivery_held")

    # The mutable progress survives wait_for cancellation and distinguishes
    # waiting for the send gate from a request whose receipt may be lost.
    with track_delivery_progress() as progress, durable_delivery_receipts():
        try:
            attempt = await _run_delivery(
                channel, route_id, label, target, sender, timeout_seconds=timeout_seconds
            )
        except asyncio.CancelledError:
            safe = (
                channel in {"napcat", "official"}
                and progress.submission_tracked
                and not progress.possible_submission
                and not progress.confirmed_batches
            )
            try:
                finish_send_intent(token, "not_submitted" if safe else "unconfirmed")
            except DeliveryStateError:
                # A committed in-flight intent still protects the route.
                pass
            raise
    if attempt.ok:
        outcome = "confirmed"
    elif (channel == "napcat" and attempt.error_code == "circuit_open") or (
        channel in {"napcat", "official"}
        and progress.submission_tracked
        and not progress.possible_submission
        and not progress.confirmed_batches
    ):
        outcome = "not_submitted"
    else:
        # Legacy channel results cannot prove non-submission for every failure.
        outcome = "unconfirmed"
    try:
        if not finish_send_intent(token, outcome):
            return DeliveryAttempt(channel, route_id, label, target, False, "delivery_held")
    except DeliveryStateError:
        return DeliveryAttempt(channel, route_id, label, target, False, "delivery_receipt_write_failed")
    if outcome == "unconfirmed":
        return DeliveryAttempt(channel, route_id, label, target, False, "delivery_unconfirmed")
    return attempt


async def send_member_message_detailed(
    member: dict, message_chain: list[dict], *, skip_route_ids: set[str] | None = None,
    intent_identity: tuple[str, str, str, str] | None = None,
) -> DeliveryReport:
    """向已匹配的通道并发广播成员消息，并返回每个目标的结果。

    这是新调用方可使用的细粒度接口；旧的 ``send_member_message`` 保持 bool
    返回值，避免把部分成功误当作需要重试的整条消息，从而造成重复推送。
    """
    m_name = member.get("m_name") or member.get("name") or "未知成员"
    m_id = member.get("m_id") or member.get("id")
    skip_route_ids = skip_route_ids or set()
    matched_route_ids = matching_member_route_ids(member)
    candidate_route_ids = set(matched_route_ids) - skip_route_ids
    held_attempts: list[DeliveryAttempt] = []

    # Read compatibility state before media preparation or any external send.
    # Without an identity we cannot scope that read safely, so fail every
    # otherwise eligible route closed.
    if candidate_route_ids and (m_id is None or not str(m_id).strip()):
        held_attempts = [
            _failed_route_attempt(route_id, "delivery_identity_missing")
            for route_id in sorted(candidate_route_ids)
        ]
        report = DeliveryReport(tuple(held_attempts), matched_route_ids)
        _record_delivery_report(f"成员消息 | {m_name}", report)
        return report

    if candidate_route_ids:
        raw_group_type = member.get("group_type")
        normalized_group_type = str(raw_group_type).strip() if raw_group_type is not None else ""
        group_type = normalized_group_type or None
        normalized_member_id = str(m_id).strip()
        try:
            protected_route_ids = held_member_routes(group_type, normalized_member_id)
        except DeliveryStateError:
            held_attempts = [
                _failed_route_attempt(route_id, "delivery_state_unavailable")
                for route_id in sorted(candidate_route_ids)
            ]
            report = DeliveryReport(tuple(held_attempts), matched_route_ids)
            _record_delivery_report(f"成员消息 | {m_name}", report)
            return report
        held_attempts = [
            _failed_route_attempt(route_id, "delivery_held")
            for route_id in sorted(candidate_route_ids & protected_route_ids)
        ]
    protected_route_ids = {attempt.route_id for attempt in held_attempts}
    def run_route(*args, **kwargs):
        if intent_identity is not None:
            return _run_member_delivery_with_intent(intent_identity, *args, **kwargs)
        return _run_delivery(*args, **kwargs)

    def _channel_chain(translation_mode: object) -> list[dict]:
        from src.delivery_policy import resolve_channel_translation_mode

        if resolve_channel_translation_mode({"translation_mode": translation_mode}) != "original_only":
            return message_chain
        from src.constants import ROLE_KEY, ROLE_TRANSLATION

        return [
            item
            for item in message_chain
            if not (isinstance(item, dict) and item.get(ROLE_KEY) == ROLE_TRANSLATION)
        ]

    tasks: list[Awaitable[DeliveryAttempt]] = []

    # 1. NapCat QQ 路由并发任务
    delivery = get_config().delivery
    napcat_timeout = _route_timeout_seconds("napcat", has_video=_chain_has_video(message_chain))
    if delivery.enable_napcat_qq:
        routes = delivery.napcat_routes
        for route in routes:
            if not route.get("push_message", True):
                continue
            filters = route.get("member_filter") or []
            if match_member_filter(m_name, filters, m_id):
                gid = route.get("group_id")
                if gid:
                    route_id = f"napcat:{gid}"
                    if route_id in skip_route_ids or route_id in protected_route_ids:
                        continue
                    r_label = f"NapCat:{route['remark']}" if route.get("remark") else "NapCat"
                    napcat_chain = _channel_chain(route.get("translation_mode"))
                    tasks.append(run_route(
                        "napcat", route_id, r_label, f"群 {gid}",
                        lambda target_gid=gid, ch=napcat_chain: send_qq_message(target_gid, ch),
                        timeout_seconds=napcat_timeout,
                    ))

    # 2. QQ 官方 Bot 路由并发任务
    if delivery.enable_qq_official_bot:
        bots = get_configured_bots()
        media_payloads = None
        media_error = None
        official_routes_to_send: set[str] = set()
        for bot in bots:
            if not bot.push_message or not match_member_filter(m_name, bot.member_filter, m_id):
                continue
            if bot.target_openid:
                route_id = f"official:{bot.name}:private"
                if route_id not in skip_route_ids and route_id not in protected_route_ids:
                    official_routes_to_send.add(route_id)
            if bot.group_openid:
                route_id = f"official:{bot.name}:group"
                if route_id not in skip_route_ids and route_id not in protected_route_ids:
                    official_routes_to_send.add(route_id)
        if official_routes_to_send:
            try:
                media_payloads = await qq_official.download_media_payloads(member, message_chain)
            except (asyncio.TimeoutError, httpx.RequestError, OSError, ValueError):
                # 媒体预处理本身也属于官方 Bot 通道失败；不可阻塞 NapCat/TG 投递。
                media_error = "media_prepare_failed"
            for bot in bots:
                b_label = f"官方Bot:{bot.remark} ({bot.name})" if getattr(bot, "remark", None) else f"官方Bot:{bot.name}"
                official_chain = _channel_chain(getattr(bot, "translation_mode", "bilingual"))
                # 单聊目标（target_openid）
                if bot.target_openid and bot.push_message and match_member_filter(m_name, bot.member_filter, m_id):
                    route_id = f"official:{bot.name}:private"
                    if route_id in skip_route_ids or route_id in protected_route_ids:
                        continue
                    tasks.append(run_route(
                        f"official:{bot.name}", route_id, b_label,
                        f"用户 {bot.target_openid[:10]}...",
                        lambda b=bot, ch=official_chain: b.send_message_chain(
                            member, ch, media_payloads=media_payloads
                        ),
                        known_error=media_error,
                    ))

                # 群聊目标（group_openid）
                if bot.group_openid and bot.push_message and match_member_filter(m_name, bot.member_filter, m_id):
                    route_id = f"official:{bot.name}:group"
                    if route_id in skip_route_ids or route_id in protected_route_ids:
                        continue
                    tasks.append(run_route(
                        f"official:{bot.name}:group", route_id, b_label,
                        f"群 {bot.group_openid[:10]}...",
                        lambda b=bot, ch=official_chain: b.send_message_chain_to_group(
                            b.group_openid, member, ch,
                            media_payloads=media_payloads,
                        ),
                        known_error=media_error,
                    ))

    # 3. TG Bot 路由并发任务
    if delivery.enable_tg_bot:
        tg_bots = tgbot.get_configured_bots()
        for bot in tg_bots:
            if bot.target_chat and bot.push_message and match_member_filter(m_name, bot.member_filter, m_id):
                route_id = f"tg:{bot.name}"
                if route_id in skip_route_ids or route_id in protected_route_ids:
                    continue
                tg_label = f"TG:{bot.remark} ({bot.name})" if getattr(bot, "remark", None) else f"TG:{bot.name}"
                tg_chain = _channel_chain(getattr(bot, "translation_mode", "bilingual"))
                tasks.append(run_route(
                    f"tg:{bot.name}", route_id, tg_label, f"Chat {bot.target_chat}",
                    lambda b=bot, ch=tg_chain: _invoke_tg_member_send(b, ch, m_name),
                ))

    if not tasks and not held_attempts:
        return DeliveryReport((), matched_route_ids)

    normal_attempts = tuple(await asyncio.gather(*tasks)) if tasks else ()
    report = DeliveryReport(tuple(held_attempts) + normal_attempts, matched_route_ids)
    _record_delivery_report(f"成员消息 | {m_name}", report)
    return report


async def send_member_message(member: dict, message_chain: list[dict]) -> bool:
    """兼容旧调用方：无匹配目标视为已处理，至少一个成功才确认消息。"""
    report = await send_member_message_detailed(member, message_chain)
    return report.ok or not report.attempts


async def send_report_message(text: str) -> bool:
    """向所有已启用通道并发发送运行报告（每日摘要等，非警报语义、无前缀）。"""
    tasks: list[Awaitable[DeliveryAttempt]] = []

    delivery = get_config().delivery
    if delivery.enable_napcat_qq:
        for route in delivery.napcat_routes:
            if route.get("push_alert") and route.get("group_id"):
                gid = route["group_id"]
                label = f"NapCat:{route.get('remark')}" if route.get("remark") else "NapCat"
                tasks.append(_run_delivery(
                    "napcat", f"napcat:{gid}", label, f"群 {gid}",
                    lambda target_gid=gid: send_qq_message(
                        target_gid, [{"type": "text", "data": {"text": text}}]
                    ),
                ))

    if delivery.enable_qq_official_bot:
        for bot in get_configured_bots():
            if bot.target_openid and bot.push_alert:
                label = f"官方Bot:{bot.remark} ({bot.name})" if getattr(bot, "remark", None) else f"官方Bot:{bot.name}"
                tasks.append(_run_delivery(
                    f"official:{bot.name}", f"official:{bot.name}:private", label, f"用户 {bot.target_openid[:10]}...",
                    lambda b=bot: b.send_text(text),
                ))

    if delivery.enable_tg_bot:
        for bot in tgbot.get_configured_bots():
            if bot.target_chat and bot.push_alert:
                label = f"TG:{bot.remark} ({bot.name})" if getattr(bot, "remark", None) else f"TG:{bot.name}"
                tasks.append(_run_delivery(
                    f"tg:{bot.name}", f"tg:{bot.name}", label, f"Chat {bot.target_chat}",
                    lambda b=bot: b.send_text(text),
                ))

    if not tasks:
        return False
    report = DeliveryReport(tuple(await asyncio.gather(*tasks)))
    _record_delivery_report("运行报告", report)
    return report.ok


async def send_alert_message(target_group: int, text: str) -> bool:
    """向所有配置为推送告警的通道并发发送系统警报。"""
    channels = enabled_channels()
    if not channels:
        log_all(f"⏸️ 没有可用的推送通道，警报未发送: {text}", is_error=True)
        return False

    tasks: list[Awaitable[DeliveryAttempt]] = []

    # NapCat 群告警
    delivery = get_config().delivery
    if delivery.enable_napcat_qq:
        for route in delivery.napcat_routes:
            if route.get("push_alert") and route.get("group_id"):
                gid = route["group_id"]
                label = f"NapCat:{route.get('remark')}" if route.get("remark") else "NapCat"
                tasks.append(_run_delivery(
                    "napcat", f"napcat:{gid}", label, f"群 {gid}",
                    lambda target_gid=gid: send_qq_message(
                        target_gid,
                        [{"type": "text", "data": {"text": f"📢 系统警报\n{text}"}}],
                    ),
                ))

    # QQ 官方 Bot 告警
    if delivery.enable_qq_official_bot:
        for bot in get_configured_bots():
            if bot.target_openid and bot.push_alert:
                label = f"官方Bot:{bot.remark} ({bot.name})" if getattr(bot, "remark", None) else f"官方Bot:{bot.name}"
                tasks.append(_run_delivery(
                    f"official:{bot.name}", f"official:{bot.name}:private", label, f"用户 {bot.target_openid[:10]}...",
                    lambda b=bot: b.send_text(f"📢 系统警报\n{text}"),
                ))

    # TG Bot 告警
    if delivery.enable_tg_bot:
        for bot in tgbot.get_configured_bots():
            if bot.push_alert and bot.target_chat:
                label = f"TG:{bot.remark} ({bot.name})" if getattr(bot, "remark", None) else f"TG:{bot.name}"
                tasks.append(_run_delivery(
                    f"tg:{bot.name}", f"tg:{bot.name}", label, f"Chat {bot.target_chat}",
                    lambda b=bot: b.send_text(f"📢 系统警报\n{text}"),
                ))

    if not tasks:
        return False
    report = DeliveryReport(tuple(await asyncio.gather(*tasks)))
    _record_delivery_report("系统警报", report)
    return report.ok


def _is_private_tg_alert_chat(target_chat: str) -> bool:
    text = str(target_chat or "").strip()
    return text.isdigit() and int(text) > 0


async def send_private_alert_image(
    image_bytes: bytes,
    *,
    caption: str = "",
    filename: str = "onebot_login_qr.png",
) -> bool:
    """仅向私聊告警通道发送敏感图片（如 OneBot 登录二维码），严禁发往任何群聊或频道。"""
    if not image_bytes:
        return False

    tasks: list[Awaitable[DeliveryAttempt]] = []
    delivery = get_config().delivery

    if delivery.enable_qq_official_bot:
        for bot in get_configured_bots():
            if bot.target_openid and bot.push_alert:
                label = f"官方Bot:{bot.remark} ({bot.name})" if getattr(bot, "remark", None) else f"官方Bot:{bot.name}"
                tasks.append(_run_delivery(
                    f"official:{bot.name}",
                    f"official:{bot.name}:private_image",
                    label,
                    f"用户 {bot.target_openid[:10]}...",
                    lambda b=bot: b.send_media_file(
                        "users",
                        b.target_openid,
                        "image",
                        image_bytes,
                        filename=filename,
                    ),
                ))

    if delivery.enable_tg_bot:
        for bot in tgbot.get_configured_bots():
            if not _is_private_tg_alert_chat(getattr(bot, "target_chat", "")):
                continue
            if not (getattr(bot, "push_alert", False) or getattr(bot, "push_security_alert", False)):
                continue
            label = f"TG:{bot.remark} ({bot.name})" if getattr(bot, "remark", None) else f"TG:{bot.name}"
            tasks.append(_run_delivery(
                f"tg:{bot.name}",
                f"tg:{bot.name}:private_image",
                label,
                f"Chat {bot.target_chat}",
                lambda b=bot: b.send_photo_bytes(
                    image_bytes,
                    caption=caption,
                    filename=filename,
                ),
            ))

    if not tasks:
        return False
    report = DeliveryReport(tuple(await asyncio.gather(*tasks)))
    _record_delivery_report("私聊告警图片", report)
    return report.ok


# ── 博客推送 ──

EMOJI_MAP = {"hinatazaka": "☀️", "nogizaka": "💜", "sakurazaka": "🌸"}


def _compress_photo_placeholders(items: list[tuple[str, str] | str]) -> list[tuple[str, str] | str]:
    import re
    res = []
    i = 0
    while i < len(items):
        item = items[i]
        if isinstance(item, str) and re.match(r'^\[写真\d+\]$', item):
            nums = []
            while i < len(items) and isinstance(items[i], str) and re.match(r'^\[写真\d+\]$', items[i]):
                val = int(re.match(r'^\[写真(\d+)\]$', items[i]).group(1))
                if nums and val != nums[-1] + 1:
                    break
                nums.append(val)
                i += 1
            if len(nums) == 1:
                res.append(f"[写真{nums[0]}]")
            else:
                res.append(f"[写真{nums[0]}-{nums[-1]}]")
        else:
            res.append(item)
            i += 1
    return res


def _extract_bilingual_pairs(html_or_text: str, media_urls: list[str] | None = None) -> list[tuple[str, str] | str]:
    if not html_or_text:
        return []

    if media_urls and "<img" in html_or_text:
        import re
        def _repl_img(match):
            img_tag = match.group(0)
            src_m = re.search(r'src=["\']([^"\']+)["\']', img_tag)
            if src_m:
                src = src_m.group(1)
                for i, u in enumerate(media_urls):
                    if src in u or u in src or (src and u and src.split("/")[-1] == u.split("/")[-1]):
                        return f"\n<p>[写真{i+1}]</p>\n"
            return ""
        html_or_text = re.sub(r'<img[^>]*>', _repl_img, html_or_text)

    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html_or_text, "html.parser")
        items = []

        elements = soup.find_all(["em", "p"])
        for el in elements:
            if el.name == "em":
                ja_text = el.get_text("\n").strip()
                next_node = el.next_sibling
                zh_text = ""
                while next_node:
                    name = getattr(next_node, "name", None)
                    if name in ("em", "p", "img"):
                        break
                    if name == "span":
                        zh_text = next_node.get_text("\n").strip()
                        break
                    next_node = next_node.next_sibling
                if ja_text:
                    items.append((ja_text, zh_text))
            elif el.name == "p":
                txt = el.get_text().strip()
                import re
                if re.match(r'^\[写真\d+\]$', txt):
                    items.append(txt)

        if items:
            return _compress_photo_placeholders(items)
    except Exception:  # nosec B110
        pass

    lines = [line.strip() for line in (html_or_text or "").split("\n") if line.strip()]
    return [("\n".join(lines), "")] if lines else []





def _strip_blog_post_translation(post: dict) -> dict:
    """构造仅保留日文原文的浅拷贝，用于 original_only 通道渲染纯原文卡片。"""
    import json

    stripped = dict(post)
    stripped["_card_variant"] = "orig"
    stripped["title_zh"] = ""
    stripped["translation"] = ""
    stripped["translation_model"] = ""
    raw_cj = post.get("content_json")
    if isinstance(raw_cj, str) and raw_cj.strip():
        try:
            blocks = json.loads(raw_cj)
            if isinstance(blocks, list):
                stripped["content_json"] = json.dumps(
                    [{**b, "zh": ""} if isinstance(b, dict) and "zh" in b else b for b in blocks],
                    ensure_ascii=False,
                )
        except (TypeError, ValueError):
            pass
    elif isinstance(raw_cj, list):
        stripped["content_json"] = [
            {**b, "zh": ""} if isinstance(b, dict) and "zh" in b else b for b in raw_cj
        ]
    return stripped


async def send_blog_post(post: dict) -> bool:
    """向配置的渠道推送一篇博客。

    按通道配置的 blog_card_mode 分发博客内容。Telegram 的传统图文模式
    将提醒头附在首组图片，正文仍单独发送；无图或提醒超出 caption 限制时
    退回独立文字提醒。其他模式仍先发送提醒头：
    1. card_only: 提醒头 -> 精美长图卡片（极简防刷屏，坚决不发单张原图，不发正文纯文本）；
    2. card_and_images: 提醒头 -> 精美长图卡片 -> 紧随推送全量高清原始写真（方便存图）；
    3. text_and_images: Telegram 首组原图附提醒头 -> 后续原图 -> 中日对照正文。
    """
    import asyncio
    import json
    import os
    import httpx
    from src.logger import log_all
    from src.delivery_receipts import durable_receipts_enabled
    from src.blog_fetcher import get_blog_delivery_receipts, record_blog_delivery_receipt

    group_key = post.get("group_key", "")
    group_name = post.get("group_name", "")
    emoji = EMOJI_MAP.get(group_key, "🤖")
    blog_url = post.get("url", "")
    durable_enabled = bool(blog_url) and (durable_receipts_enabled() or bool(post.get("durable_receipts", False)))
    author = post.get("author", "")
    title = post.get("title", "")
    title_zh = str(post.get("title_zh") or "").strip()
    display_title = f"{title_zh}（{title}）" if (title_zh and title_zh != str(title or "").strip()) else title
    footer_url = ""
    try:
        from src.webui_modules.theme_handlers import get_blog_card_footer
        footer_url = get_blog_card_footer()
    except Exception:
        footer_url = ""
    footer_line = f"归档：{footer_url}\n" if footer_url else ""
    date = post.get("date", "")

    imgs_raw = post.get("images") or (json.loads(post.get("images_json")) if isinstance(post.get("images_json"), str) else [])
    media_urls = [img for img in imgs_raw if isinstance(img, str) and img.startswith("http")]
    trans_model = post.get("translation_model") or ""
    model_line = f"模型：{trans_model}\n" if trans_model else ""

    # 1. 统一提醒头消息 (Header text) 与纯原文提醒头
    header_text = (
        f"{emoji} {group_name} ブログ更新\n\n"
        f"作者：{author}\n"
        f"标题：{display_title}\n"
        f"时间：{date}\n"
        f"{footer_line}"
        f"{model_line}"
        f"照片：共 {len(media_urls)} 张\n\n"
        f"👉 博客链接：\n{blog_url}"
    )
    orig_header_text = (
        f"{emoji} {group_name} ブログ更新\n\n"
        f"作者：{author}\n"
        f"标题：{title}\n"
        f"时间：{date}\n"
        f"{footer_line}"
        f"照片：共 {len(media_urls)} 张\n\n"
        f"👉 博客链接：\n{blog_url}"
    )

    # 2. 提取双语段落 (Pairs) 与纯原文段落
    trans_content = post.get("translation") or ""
    if not trans_content and (post.get("content_json") or post.get("body_html")):
        from src.blog_content import normalize_blog_content, blocks_to_interleaved_html
        norm_content = normalize_blog_content(post, mode="ja-zh")
        trans_content = blocks_to_interleaved_html(norm_content.blocks)
    if not trans_content:
        trans_content = post.get("body_text") or post.get("body") or ""
    pairs = _extract_bilingual_pairs(trans_content, media_urls=media_urls)
    orig_content = ""
    if post.get("content_json") or post.get("body_html"):
        from src.blog_content import blocks_to_interleaved_html, normalize_blog_content

        orig_norm = normalize_blog_content(_strip_blog_post_translation(post), mode="ja-only")
        orig_content = blocks_to_interleaved_html(orig_norm.blocks)
    if not orig_content:
        orig_content = post.get("body_text") or post.get("body") or ""
    orig_pairs = (
        _extract_bilingual_pairs(orig_content, media_urls=media_urls)
        if orig_content
        else [(item[0], "") if isinstance(item, tuple) else item for item in pairs]
    )

    # 3. 预渲染精美长图卡片（超长博客自动分页为多张安全卡片；若 Playwright 不可用则自动降级）
    async def _render_cards_for(target_post: dict) -> tuple[list, list[bytes]]:
        rendered: list = []
        try:
            import src.blog_card_renderer as _card_mod
            # 若调用方/测试显式替换了 render_blog_card，则兼容其单图返回；否则使用分页多图入口
            _render_single = getattr(_card_mod, "render_blog_card", None)
            _render_multi = getattr(_card_mod, "render_blog_cards", None)
            if callable(_render_single) and getattr(_render_single, "__module__", "") != _card_mod.__name__:
                single_res = await _render_single(target_post)
                if single_res:
                    rendered = [single_res]
            elif callable(_render_multi):
                rendered = list(await _render_multi(target_post) or [])
            elif callable(_render_single):
                single_res = await _render_single(target_post)
                if single_res:
                    rendered = [single_res]
        except Exception as e:
            log_all(f"💡 长图卡片预渲染跳过或失败，自动降级为标准图文: {type(e).__name__}", is_debug=True)
        valid = [p for p in rendered if p and p.exists()]
        raw_bytes: list[bytes] = []
        for cp in valid:
            try:
                with open(cp, "rb") as _cf:
                    raw_bytes.append(_cf.read())
            except OSError:
                raw_bytes = []
                break
        return valid, raw_bytes

    valid_card_paths, shared_card_bytes = await _render_cards_for(post)
    orig_card_paths: list = []
    orig_card_bytes: list[bytes] = []
    orig_cards_loaded = False
    orig_cards_lock = asyncio.Lock()

    async def _get_orig_cards() -> tuple[list, list[bytes]]:
        nonlocal orig_card_paths, orig_card_bytes, orig_cards_loaded
        if orig_cards_loaded:
            return orig_card_paths, orig_card_bytes
        async with orig_cards_lock:
            if not orig_cards_loaded:
                rendered_paths, rendered_bytes = await _render_cards_for(
                    _strip_blog_post_translation(post)
                )
                orig_card_paths, orig_card_bytes = rendered_paths, rendered_bytes
                orig_cards_loaded = True
        return orig_card_paths, orig_card_bytes

    # 辅助函数：向 QQ 官方 Bot 发送全量原始写真
    async def _send_qq_official_raw_images(bot, scope, target):
        local_paths = post.get("image_paths") or []
        for idx, img_url in enumerate(media_urls):
            try:
                # 公开 CDN 图片优先让 QQ 服务端按 URL 拉取，避免每个官方
                # Bot 都重复下载/编码同一份原图；只有明确拒绝时才回退本地字节。
                send_url = getattr(bot, "send_media_url", None)
                if callable(send_url):
                    url_result = send_url(
                        scope,
                        target,
                        "image",
                        img_url,
                    )
                    if inspect.isawaitable(url_result):
                        sent_by_url, safe_to_fallback = await url_result
                        if sent_by_url:
                            await asyncio.sleep(0.4)
                            continue
                        if not safe_to_fallback:
                            checker = getattr(bot, "last_error_is_content_violation", None)
                            if callable(checker) and checker():
                                log_all(
                                    f"⚠️ 官方 Bot [{bot.name}] 博客第 {idx + 1}/{len(media_urls)} 张配图"
                                    "触发 QQ 内容审核 (40034006)，已跳过并继续发送剩余图片",
                                    is_warning=True,
                                )
                                await asyncio.sleep(0.4)
                                continue
                            return False

                img_bytes = None
                if idx < len(local_paths) and local_paths[idx]:
                    lp = local_paths[idx]
                    if not os.path.isabs(lp):
                        lp = os.path.join("data/blog_images", lp)
                    if os.path.exists(lp):
                        try:
                            with open(lp, "rb") as f:
                                img_bytes = f.read()
                        except OSError:
                            pass

                if not img_bytes:
                    headers = {
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                        "Referer": blog_url or img_url,
                    }
                    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
                        r = await c.get(img_url, headers=headers)
                        if r.status_code == 200:
                            img_bytes = r.content

                if not img_bytes:
                    return False
                if not await bot.send_media_file(
                    scope,
                    target,
                    "image",
                    img_bytes,
                ):
                    checker = getattr(bot, "last_error_is_content_violation", None)
                    if callable(checker) and checker():
                        log_all(
                            f"⚠️ 官方 Bot [{bot.name}] 博客第 {idx + 1}/{len(media_urls)} 张配图"
                            "触发 QQ 内容审核 (40034006)，已跳过并继续发送剩余图片",
                            is_warning=True,
                        )
                        await asyncio.sleep(0.4)
                        continue
                    return False
            except (OSError, httpx.HTTPError, ValueError) as ex:
                log_all(f"⚠️ 官方 Bot [{bot.name}] 博客图片推送失败: {type(ex).__name__}", is_debug=True)
                return False
            await asyncio.sleep(0.4)
        return True

    tasks = []

    from src.blog_delivery import BlogDeliveryContext, deliver_blog_to_channel

    # ----------------------------------------------------
    # Channel 1: QQ 官方 Bot 并发分发
    # ----------------------------------------------------
    cfg_snap = get_config()
    delivery = cfg_snap.delivery
    default_blog_card_mode = cfg_snap.monitor.blog_card_mode
    if delivery.enable_qq_official_bot:
        from src.platforms.qq_official import get_configured_bots
        for bot in get_configured_bots():
            if not getattr(bot, "push_blog", False):
                continue
            if bot.blog_filter and group_key not in bot.blog_filter:
                continue
            bot_targets: list[tuple[str, str]] = []
            if getattr(bot, "target_openid", None):
                bot_targets.append(("users", str(bot.target_openid)))
            if getattr(bot, "group_openid", None):
                bot_targets.append(("groups", str(bot.group_openid)))
            if not bot_targets:
                continue

            for scope_item, target_item in bot_targets:
                async def _send_official_blog(b=bot, scope=scope_item, target=target_item):
                    try:
                        from src.delivery_policy import resolve_channel_translation_mode

                        mode = getattr(b, "blog_card_mode", "") or default_blog_card_mode
                        orig_only = resolve_channel_translation_mode(b) == "original_only"
                        use_header = orig_header_text if orig_only else header_text
                        use_pairs = orig_pairs if orig_only else pairs
                        use_cards = shared_card_bytes
                        if orig_only and mode in ("card_only", "card_and_images"):
                            _, use_cards = await _get_orig_cards()
                        ctx = BlogDeliveryContext(
                            blog_url=blog_url,
                            route_id=f"qq_official:{b.name}:{target}",
                            mode=mode,
                            header_text=use_header,
                            pairs=use_pairs,
                            media_urls=media_urls,
                            cards=use_cards,
                            durable_enabled=durable_enabled,
                        )
                        return await deliver_blog_to_channel(
                            ctx,
                            send_header=lambda txt: (
                                b.send_group_text(target, txt)
                                if scope == "groups"
                                else b.send_private_text(target, txt)
                            ),
                            send_card=lambda data: b.send_media_file(scope, target, "image", data),
                            send_text=lambda p_list: b.send_translation_qq(scope, target, p_list),
                            send_images=lambda _urls, _cap: _send_qq_official_raw_images(b, scope, target),
                            get_receipts=get_blog_delivery_receipts,
                            record_receipt=record_blog_delivery_receipt,
                            sleep_fn=asyncio.sleep,
                        )
                    except (OSError, httpx.HTTPError, ValueError, RuntimeError) as e:
                        b_label = f"{b.remark} ({b.name})" if getattr(b, "remark", None) else b.name
                        log_all(f"⚠️ 官方 QQ Bot 博客推送失败 [{b_label}]: {type(e).__name__}", is_error=True)
                        return False

                tasks.append(_send_official_blog())

    # ----------------------------------------------------
    # Channel 2: NapCat 并发分发
    # ----------------------------------------------------
    if delivery.enable_napcat_qq:
        routes = delivery.napcat_routes
        for route in routes:
            if not route.get("push_blog", False):
                continue
            filters = route.get("blog_filter") or []
            if filters and group_key not in filters:
                continue
            gid = route.get("group_id")
            if not gid:
                continue

            async def _send_napcat_blog(r=route, target_gid=gid):
                from src.delivery_policy import resolve_channel_translation_mode
                from src.platforms.napcat import send_qq_message
                from src.social.adapters import NapCatAdapter
                try:
                    mode = r.get("blog_card_mode") or default_blog_card_mode
                    orig_only = resolve_channel_translation_mode(r) == "original_only"
                    use_header = orig_header_text if orig_only else header_text
                    use_pairs = orig_pairs if orig_only else pairs
                    use_cards = valid_card_paths
                    if orig_only and mode in ("card_only", "card_and_images"):
                        use_cards, _ = await _get_orig_cards()
                    ctx = BlogDeliveryContext(
                        blog_url=blog_url,
                        route_id=f"napcat:{target_gid}",
                        mode=mode,
                        header_text=use_header,
                        pairs=use_pairs,
                        media_urls=media_urls,
                        cards=use_cards,
                        durable_enabled=durable_enabled,
                    )

                    async def _send_napcat_text(p_list):
                        blocks = [
                            item if isinstance(item, str) else (f"{item[0]}\n{item[1]}" if item[1] else item[0])
                            for item in p_list
                        ]
                        body_txt = "\n\n".join(blocks)
                        return await send_qq_message(int(target_gid), [{"type": "text", "data": {"text": body_txt}}])

                    async def _send_napcat_images(urls, _cap):
                        img_chain = [{"type": "image", "data": {"file": u}} for u in urls]
                        if len(img_chain) >= 2:
                            custom_nick = f"{author} · 博客原图 ({len(img_chain)}张)"[:64] if author else ""
                            sent = await NapCatAdapter.send_group_bundle(
                                r,
                                img_chain,
                                group_id=int(target_gid),
                                nickname_override=custom_nick,
                                fallback_items=img_chain,
                            )
                            return bool(sent)
                        return await send_qq_message(int(target_gid), img_chain)

                    return await deliver_blog_to_channel(
                        ctx,
                        send_header=lambda txt: send_qq_message(int(target_gid), [{"type": "text", "data": {"text": txt}}]),
                        send_card=lambda cp: send_qq_message(
                            int(target_gid), [{"type": "image", "data": {"file": f"file:///{cp.resolve().as_posix()}"}}]
                        ),
                        send_text=_send_napcat_text,
                        send_images=_send_napcat_images,
                        get_receipts=get_blog_delivery_receipts,
                        record_receipt=record_blog_delivery_receipt,
                        sleep_fn=asyncio.sleep,
                    )
                except (OSError, ValueError, RuntimeError) as e:
                    r_label = f"{r.get('remark')} ({target_gid})" if r.get("remark") else f"群 {target_gid}"
                    log_all(f"⚠️ NapCat 博客推送失败 [{r_label}]: {type(e).__name__}", is_error=True)
                    return False

            async def _send_napcat_blog_bounded(send=_send_napcat_blog, target_gid=gid):
                try:
                    return await asyncio.wait_for(
                        send(), timeout=_route_timeout_seconds("napcat")
                    )
                except asyncio.TimeoutError:
                    record_send_timeout(target_gid)
                    log_all(
                        f"⏱️ NapCat 博客路由超时 | 群 {target_gid} | error=timeout",
                        is_error=True,
                    )
                    return False

            tasks.append(_send_napcat_blog_bounded())

    # ----------------------------------------------------
    # Channel 3: Telegram 并发分发
    # ----------------------------------------------------
    if delivery.enable_tg_bot:
        from src.platforms.tgbot import get_configured_bots
        bots = get_configured_bots()
        for bot in bots:
            if not bot.target_chat:
                continue
            if not getattr(bot, "push_blog", False):
                continue
            if bot.blog_filter and group_key not in bot.blog_filter:
                continue

            async def _send_tg_blog(b=bot):
                try:
                    mode = getattr(b, "blog_card_mode", "") or default_blog_card_mode
                    orig_only = str(getattr(b, "translation_mode", "bilingual") or "").strip().lower() == "original_only"
                    use_header = orig_header_text if orig_only else header_text
                    use_pairs = orig_pairs if orig_only else pairs
                    use_cards = valid_card_paths
                    if orig_only and mode in ("card_only", "card_and_images"):
                        use_cards, _ = await _get_orig_cards()
                    ctx = BlogDeliveryContext(
                        blog_url=blog_url,
                        route_id=f"telegram:{b.name}:{b.target_chat}",
                        mode=mode,
                        header_text=use_header,
                        pairs=use_pairs,
                        media_urls=media_urls,
                        cards=use_cards,
                        durable_enabled=durable_enabled,
                        inline_header_on_images=bool(tgbot.media_caption_fits(use_header)),
                        images_before_text=True,
                    )
                    return await deliver_blog_to_channel(
                        ctx,
                        send_header=lambda txt: b._post_message(b.target_chat, txt),
                        send_card=lambda cp: b.send_photo_file(str(cp)),
                        send_text=lambda p_list: b.send_translation_tg(p_list),
                        send_images=lambda urls, cap: b.send_media_group_photos(urls, caption=cap),
                        get_receipts=get_blog_delivery_receipts,
                        record_receipt=record_blog_delivery_receipt,
                        sleep_fn=asyncio.sleep,
                    )
                except (OSError, ValueError, RuntimeError) as e:
                    b_label = f"{b.remark} ({b.name})" if getattr(b, "remark", None) else b.name
                    log_all(f"⚠️ TG 博客推送失败 [{b_label}]: {type(e).__name__}", is_error=True)
                    return False

            tasks.append(_send_tg_blog())

    if not tasks:
        return True

    results = await asyncio.gather(*tasks, return_exceptions=True)
    failures = [type(r).__name__ for r in results if isinstance(r, Exception)]
    if failures:
        log_all(f"⚠️ 博客路由任务异常: {' · '.join(failures)}", is_error=True)
    return all(r is True for r in results)
