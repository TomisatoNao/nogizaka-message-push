# ============================================================
# logger.py — 日志系统：初始化、彩色终端输出、文件滚动日志、异常环与实时订阅
# ============================================================
from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime
import logging
from logging.handlers import RotatingFileHandler
import os
import re
import sys
import threading
import time
import traceback

from src.config.store import get_config
from src.http_diagnostics import classify_http_error

# ---- ANSI 彩色支持检测 ----
_ANSI_SUPPORTED: bool = (
    hasattr(sys.stdout, "isatty")
    and sys.stdout.isatty()
    and (
        os.name != "nt"
        or "ANSICON" in os.environ
        or os.environ.get("TERM_PROGRAM") == "vscode"
        or "WT_SESSION" in os.environ
        or "COLORTERM" in os.environ
    )
)

error_logger: logging.Logger | None = None
system_logger: logging.Logger | None = None
response_logger: logging.Logger | None = None

# 终端单行最大长度（保留足够排障上下文，多行内容逐行判断）
_MAX_LINE_LENGTH = 240

# ---- 双环内存日志缓冲（主环 + 永不被 DEBUG 冲掉的独立异常环）----
_RECENT_MAX = 1000
_RECENT_ISSUES_MAX = 200
_recent: deque[dict] = deque(maxlen=_RECENT_MAX)
_recent_issues: deque[dict] = deque(maxlen=_RECENT_ISSUES_MAX)
_recent_lock = threading.Lock()
_recent_seq = 0
_level_counts: dict[str, int] = {"DEBUG": 0, "INFO": 0, "WARN": 0, "ERROR": 0}
_ISSUE_DEDUP_WINDOW_SECONDS = 60.0
_last_issue_mono: float = 0.0

# ---- 实时日志订阅器（供 FastAPI SSE 推流使用，线程安全、背压有界）----
_subscribers_lock = threading.Lock()
_subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()


def subscribe_logs(
    loop: asyncio.AbstractEventLoop | None = None,
    *,
    maxsize: int = 256,
) -> tuple[asyncio.AbstractEventLoop, asyncio.Queue]:
    """注册一个异步实时日志订阅队列，调用方退出时必须调用 ``unsubscribe_logs``。"""
    target_loop = loop or asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=max(16, int(maxsize)))
    sub = (target_loop, queue)
    with _subscribers_lock:
        _subscribers.add(sub)
    return sub


def unsubscribe_logs(sub: tuple[asyncio.AbstractEventLoop, asyncio.Queue]) -> None:
    """注销实时日志订阅队列（幂等）。"""
    with _subscribers_lock:
        _subscribers.discard(sub)


def subscriber_count() -> int:
    """返回当前活跃实时日志订阅数（供观测与测试检查泄漏）。"""
    with _subscribers_lock:
        return len(_subscribers)


def _enqueue_nonblocking(queue: asyncio.Queue, entry: dict) -> None:
    try:
        queue.put_nowait(entry)
    except asyncio.QueueFull:
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
        try:
            queue.put_nowait(entry)
        except asyncio.QueueFull:
            pass


def _broadcast_entry(entry: dict) -> None:
    with _subscribers_lock:
        if not _subscribers:
            return
        targets = tuple(_subscribers)
    stale: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
    for sub in targets:
        loop, queue = sub
        if loop.is_closed():
            stale.append(sub)
            continue
        try:
            loop.call_soon_threadsafe(_enqueue_nonblocking, queue, entry)
        except RuntimeError:
            stale.append(sub)
    if stale:
        with _subscribers_lock:
            for sub in stale:
                _subscribers.discard(sub)


def _push_recent(level: str, ts: str, ts_iso: str, text: str) -> dict:
    global _recent_seq, _last_issue_mono
    norm_level = level.strip().upper()
    clipped = text[:4000]
    now_mono = time.monotonic()
    with _recent_lock:
        _recent_seq += 1
        entry: dict = {
            "seq": _recent_seq,
            "ts": ts,
            "ts_iso": ts_iso,
            "level": norm_level,
            "text": clipped,
        }
        _recent.append(entry)
        if norm_level in _level_counts:
            _level_counts[norm_level] += 1
        if norm_level in ("WARN", "ERROR"):
            if (
                _recent_issues
                and _recent_issues[-1]["level"] == norm_level
                and _recent_issues[-1]["text"] == clipped
                and (now_mono - _last_issue_mono) <= _ISSUE_DEDUP_WINDOW_SECONDS
            ):
                prev_count = int(_recent_issues[-1].get("count", 1))
                folded = {**entry, "count": prev_count + 1}
                _recent_issues[-1] = folded
                entry = folded
            else:
                _recent_issues.append(entry)
            _last_issue_mono = now_mono
    _broadcast_entry(entry)
    return entry


def get_recent(after: int = 0) -> tuple[list[dict], int]:
    """返回 seq > after 的日志条目和当前最大 seq（供增量轮询）。"""
    with _recent_lock:
        return [e for e in _recent if e["seq"] > after], _recent_seq


def get_recent_issues(after: int = 0, limit: int = _RECENT_ISSUES_MAX) -> tuple[list[dict], int]:
    """返回独立异常环中 seq > after 的 WARN/ERROR 条目，避免被高频 DEBUG 刷屏淹没。"""
    cap = max(1, min(int(limit), _RECENT_ISSUES_MAX))
    with _recent_lock:
        items = [e for e in _recent_issues if e["seq"] > after]
        return items[-cap:], _recent_seq


def get_log_stats() -> dict[str, int]:
    """返回运行期间各级别日志累计计数与缓冲深度。"""
    with _recent_lock:
        return {
            "total": _recent_seq,
            "debug": _level_counts["DEBUG"],
            "info": _level_counts["INFO"],
            "warn": _level_counts["WARN"],
            "error": _level_counts["ERROR"],
            "buffered": len(_recent),
            "issues_buffered": len(_recent_issues),
            "seq": _recent_seq,
        }


def _short_logger_name(name: str) -> str:
    cleaned = str(name or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("src.webui_modules."):
        return cleaned[len("src.webui_modules."):]
    if cleaned.startswith("src.social.fetchers."):
        return "social." + cleaned[len("src.social.fetchers."):]
    if cleaned.startswith("src."):
        return cleaned[len("src."):]
    return cleaned


def _extract_exc_details(exc: BaseException | bool | None) -> tuple[str, str]:
    """从异常中提取精简源码定位（``at file.py:line in func``）与脱敏完整堆栈。"""
    if not exc:
        return "", ""
    if exc is True:
        exc_type, exc_val, exc_tb = sys.exc_info()
        if exc_val is None:
            return "", ""
    elif isinstance(exc, BaseException):
        exc_type, exc_val, exc_tb = type(exc), exc, exc.__traceback__
    else:
        return "", ""

    origin = ""
    if exc_tb is not None:
        frames = traceback.extract_tb(exc_tb)
        if frames:
            chosen = frames[-1]
            for frame in reversed(frames):
                norm_fn = frame.filename.replace("\\", "/")
                if "/src/" in norm_fn or norm_fn.startswith("src/"):
                    chosen = frame
                    break
            norm_path = chosen.filename.replace("\\", "/")
            idx = norm_path.rfind("/src/")
            short_path = norm_path[idx + 5:] if idx != -1 else os.path.basename(norm_path)
            origin = f"at {short_path}:{chosen.lineno} in {chosen.name}"

    tb_text = "".join(traceback.format_exception(exc_type, exc_val, exc_tb)).rstrip()
    if len(tb_text) > 6000:
        tb_text = tb_text[:6000] + "\n...[TRACEBACK TRUNCATED]"
    return origin, redact_sensitive(tb_text) if tb_text else ""


class _StdlibLogBridge(logging.Handler):
    """将项目内标准 logging 模块（src.* / social.*）统一桥接至 log_all。"""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            mod = _short_logger_name(record.name)
            exc_obj: BaseException | bool = False
            if record.exc_info and record.exc_info[1] is not None:
                exc_obj = record.exc_info[1]
            if record.levelno >= logging.ERROR:
                log_all(msg, is_error=True, exc=exc_obj, module=mod)
            elif record.levelno >= logging.WARNING:
                prefix = "" if "⚠️" in msg[:16] else "⚠️ "
                log_all(f"{prefix}{msg}", is_warning=True, exc=exc_obj, module=mod)
            elif record.levelno >= logging.INFO:
                log_all(msg, module=mod)
            else:
                log_all(msg, is_debug=True, module=mod)
        except Exception:  # nosec B110
            pass


_STDLIB_BRIDGE_NAMES = ("src", "social")
_STDLIB_BRIDGE_HANDLER = _StdlibLogBridge()


def install_stdlib_log_bridge() -> None:
    """将项目内标准 logging 记录器统一桥接到 log_all（幂等，防止告警静默丢失）。"""
    for name in _STDLIB_BRIDGE_NAMES:
        lg = logging.getLogger(name)
        if not any(isinstance(h, _StdlibLogBridge) for h in lg.handlers):
            lg.addHandler(_STDLIB_BRIDGE_HANDLER)
        if lg.level == logging.NOTSET or lg.level > logging.INFO:
            lg.setLevel(logging.INFO)
        lg.propagate = False


def _make_rotating_logger(name: str, filepath: str) -> logging.Logger:
    parent = os.path.dirname(filepath)
    if parent:
        os.makedirs(parent, exist_ok=True)
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    if not logger.handlers:
        handler = RotatingFileHandler(
            filepath, maxBytes=10 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(
            logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
        )
        logger.addHandler(handler)
    return logger


def init_loggers() -> None:
    global error_logger, system_logger, response_logger
    runtime = get_config().runtime
    error_logger = _make_rotating_logger("error", runtime.error_log_file)
    system_logger = _make_rotating_logger("system", runtime.system_log_file)
    response_logger = _make_rotating_logger("response", runtime.response_log_file)
    install_stdlib_log_bridge()


def redact_sensitive(content: str) -> str:
    """脱敏日志内容中的 token / cookie / secret / password / api_key 等敏感信息。"""
    safe = str(content)
    safe = re.sub(
        r'"(access_token|refresh_token|token|session|authorization|cookie|set-cookie|'
        r'client_secret|password|passwd|api_key|apikey|secret)"\s*:\s*"[^"]*"',
        r'"\1":"***HIDDEN***"',
        safe,
        flags=re.IGNORECASE,
    )
    safe = re.sub(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', "***JWT***", safe)
    safe = re.sub(r'\bBearer\s+(?!token\b)[A-Za-z0-9._~+/=-]+', "Bearer ***HIDDEN***", safe, flags=re.IGNORECASE)
    safe = re.sub(r'\bQQBot\s+[A-Za-z0-9._~+/=-]+', "QQBot ***HIDDEN***", safe, flags=re.IGNORECASE)
    safe = re.sub(
        r'\b(X-Auth-Token|Set-Cookie|Cookie)\s*:\s*[^\r\n]+',
        r'\1: ***HIDDEN***',
        safe,
        flags=re.IGNORECASE,
    )
    safe = re.sub(
        r'(https?|socks5h?)://[^:@/\s]+:[^@/\s]+@',
        r'\1://***:***@',
        safe,
        flags=re.IGNORECASE,
    )
    safe = re.sub(
        r'([?&](?:amp;)?(?:key|api_key|apikey|token|access_token|refresh_token|'
        r'client_secret|authorization|cookie|session|signature|sig)=)[^&\s\x22\x27<>#]+',
        r'\1***HIDDEN***',
        safe,
        flags=re.IGNORECASE,
    )
    safe = re.sub(r'(/bot)\d+:[A-Za-z0-9_-]{10,}', r'\1***HIDDEN***', safe)
    safe = re.sub(r'\b\d{6,12}:AA[A-Za-z0-9_-]{20,}\b', '***TG_BOT_TOKEN***', safe)
    return safe


def log_all(
    content: str,
    *,
    is_error: bool = False,
    is_debug: bool = False,
    is_warning: bool = False,
    exc: BaseException | bool = False,
    module: str = "",
) -> None:
    """统一输出一条日志。

    ``is_warning`` 用于“配置尚未完成/可稍后重试”的可恢复状态；这类状态
    不应污染错误日志或触发故障告警。
    ``exc`` 传入异常实例或 ``True`` 时，会在单行摘要追加 ``at file.py:line in func``
    定位信息，并将完整脱敏堆栈写入滚动日志文件（控制台与实时环保持简洁单行）。
    ``module`` 可选提供子系统标签（如 ``webui`` / ``napcat``），若内容未带方括号前缀则自动补齐。
    """
    now = datetime.now()
    ts = now.strftime("%H:%M:%S")
    ts_iso = now.isoformat(timespec="seconds")
    if is_error:
        tag, color = "ERROR", "\033[31m"
    elif is_warning:
        tag, color = "WARN ", "\033[33m"
    elif is_debug:
        tag, color = "DEBUG", "\033[90m"
    else:
        tag, color = "INFO ", "\033[32m"

    text_body = str(content)
    mod_tag = str(module or "").strip()
    if mod_tag and not text_body.lstrip().startswith(f"[{mod_tag}]"):
        text_body = f"[{mod_tag}] {text_body}"

    exc_origin, exc_tb_text = _extract_exc_details(exc)
    if exc_origin and exc_origin not in text_body:
        text_body = f"{text_body} | {exc_origin}"

    safe_content = redact_sensitive(text_body)
    # 逐行处理与格式化，确保控制台输出每一行都具备规范统一的 [时间戳 级别] 前缀
    lines = [
        line if len(line) <= _MAX_LINE_LENGTH else line[:_MAX_LINE_LENGTH] + "...[TRUNCATED]"
        for line in safe_content.split("\n")
    ]
    for line in lines:
        if not line.strip() and len(lines) > 1:
            continue
        try:
            if _ANSI_SUPPORTED:
                print(f"{ts} {color}[{tag}]\033[0m {line}")
            else:
                print(f"{ts} [{tag}] {line}")
        except UnicodeEncodeError:
            line_fallback = line.encode("gbk", "replace").decode("gbk")
            if _ANSI_SUPPORTED:
                print(f"{ts} {color}[{tag}]\033[0m {line_fallback}")
            else:
                print(f"{ts} [{tag}] {line_fallback}")
        except Exception:  # nosec B110
            pass

    _push_recent(tag.strip(), ts, ts_iso, safe_content)

    file_content = f"{safe_content}\n{exc_tb_text}" if exc_tb_text else safe_content

    # ERROR 同时写入 error.log 与 system_info.log，保证系统日志拥有完整连续时间线
    if is_error:
        if error_logger:
            error_logger.error(file_content)
        if system_logger:
            system_logger.error(file_content)
    elif system_logger:
        if is_debug:
            system_logger.debug(safe_content)
        elif is_warning:
            system_logger.warning(file_content)
        else:
            system_logger.info(safe_content)


def log_exception(
    content: str,
    exc: BaseException | None = None,
    *,
    is_warning: bool = False,
    module: str = "",
) -> None:
    """记录带源码定位与完整脱敏堆栈的异常日志（``log_all`` 便捷封装）。"""
    log_all(
        content,
        is_error=not is_warning,
        is_warning=is_warning,
        exc=exc if exc is not None else True,
        module=module,
    )


def log_response(content: str) -> None:
    if not get_config().runtime.debug_log_response or not response_logger:
        return
    safe = redact_sensitive(content)
    response_logger.debug(safe)


def format_httpx_error(e: Exception) -> str:
    """将 httpx 异常格式化为包含 URL 和底层原因的详细错误信息。"""
    try:
        message = str(e)
    except Exception:
        message = ""
    detail = message or type(e).__name__
    try:
        request = e.request
    except (AttributeError, RuntimeError):
        request = None
    if request is not None:
        detail += f" | URL: {request.url}"
    current = e
    seen = {id(e)}
    for _ in range(6):
        cause = current.__cause__ or current.__context__
        if cause is None or id(cause) in seen:
            break
        seen.add(id(cause))
        cause_msg = str(cause)
        detail += f" | 原因: {type(cause).__name__}"
        if cause_msg:
            detail += f": {cause_msg}"
        current = cause
    return redact_sensitive(f"kind={classify_http_error(e)} | {detail}")


def redact_for_export(content: str) -> str:
    """脱敏导出日志中的个人与群组身份信息（如 QQ 群号、发言人等）。"""
    safe = redact_sensitive(content)
    safe = re.sub(r'来自群\d+/[^\s|]+', '来自群***/***', safe)
    safe = re.sub(r'\b群\d{5,12}\b', '群***', safe)
    safe = re.sub(r'(\b(?:user_id|sender_id|from_id|openid|target_id)=)\d{5,12}\b', r'\1***', safe)
    return safe
