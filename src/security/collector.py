"""
src/security/collector.py — 异步批量访问采集器与降噪聚合引擎

实现 Spec §5.3.1 & §5.3.2：
  - 有界非阻塞队列（``queue.Queue(maxsize=4096)`` + ``put_nowait``），满队列静默丢弃并递增 ``dropped_events_total``；
  - 独立守护线程每 5 秒或积攒 100 条唤醒批量落盘，调用 ``SecurityStore.write_access_batch``；
  - 噪声跳过（健康探针、SSE 日志流、静态资产、favicon、robots.txt、OPTIONS）；
  - 媒体流折叠（不写 ``access_events`` 明细，仅累加 ``bytes_sent``）；
  - 拦截事件按 ``(ip, blocked_reason)`` 每 60 秒抽样写 1 条明细，同时全量累加 ``blocked_count`` / ``rate_limited_count``；
  - 敏感查询参数脱敏（保留 ``member`` / ``author`` 用于成员热度统计）与可选懒加载 GeoIP 归属地。
"""
from __future__ import annotations

import importlib
import queue
import threading
import time
from typing import Any
from urllib.parse import parse_qs, parse_qsl, quote_plus

from src.security import get_security_settings
from src.security.store import SecurityStore, get_store

DEFAULT_QUEUE_MAXSIZE = 4096
DEFAULT_FLUSH_INTERVAL_SECONDS = 5.0
DEFAULT_BATCH_SIZE = 100
DEFAULT_BLOCKED_SAMPLE_WINDOW_SECONDS = 60.0
_MAX_RAW_PATH_LEN = 2048
_MAX_MEMBER_NAME_LEN = 64
_MAX_SAMPLE_CACHE_KEYS = 10000

_SENSITIVE_QUERY_KEYS = frozenset({
    "token",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "key",
    "secret",
    "client_secret",
    "password",
    "passwd",
    "pwd",
    "auth",
    "authorization",
    "session",
    "cookie",
    "sig",
    "signature",
})

_MEDIA_PATH_PREFIXES = (
    "/api/archive/media/",
    "/api/archive/blog_media/",
    "/media/",
    "/blog_media/",
    "/avatar/",
    "/api/archive/avatar/",
    "/api/social/media/",
)

_ADMIN_EXACT_PATHS = frozenset({
    "/v2/admin",
    "/admin",
    "/admin/",
    "/admin.html",
    "/api/status",
    "/api/security",
    "/api/system",
    "/api/social",
    "/api/qq_openid",
    "/api/poll",
    "/api/restart",
    "/api/test_push",
    "/api/ai",
    "/api/users",
    "/api/reload",
    "/api/openapi.json",
    "/api/archive/tasks",
    "/api/archive/integrity",
    "/api/archive/letters_sync",
    "/api/archive/retry_download",
})

_ADMIN_PREFIXES = (
    "/v2/admin/",
    "/api/config",
    "/api/security/",
    "/api/themes",
    "/api/storage",
    "/api/system/",
    "/api/logs",
    "/api/secrets",
    "/api/accounts",
    "/api/members",
    "/api/route-diagnostics",
    "/api/subscriptions",
    "/api/social/",
    "/api/qq_openid/",
    "/api/ai/",
    "/api/users/",
    "/api/proxy/",
    "/api/member-delivery/",
    "/api/credentials/",
    "/api/archive/tasks/",
    "/api/archive/integrity/",
    "/api/archive/blogs/local_images_summary",
    "/api/archive/blogs/purge_local_images",
    "/api/archive/blogs/archive_groups",
    "/api/archive/blogs/archive_member",
    "/api/archive/blogs/delete_translation",
    "/api/archive/messages/backfill",
)

_HOME_EXACT_PATHS = frozenset({
    "/",
    "/index.html",
    "/archive.html",
    "/v2",
    "/v2/",
    "/v2/archive",
    "/v2/archive/",
    "/archive",
    "/archive/",
    "/api/archive/home",
    "/api/archive/members",
    "/api/archive/months",
})

_AUTH_EXACT_PATHS = frozenset({
    "/api/auth",
    "/login",
    "/login/",
    "/login.html",
    "/v2/login",
    "/v2/login/",
})

_ARCHIVE_MODULES = frozenset({
    "home",
    "messages",
    "blogs",
    "gallery",
    "letters",
    "search",
})

_BOT_UA_TOKENS = (
    "bot",
    "spider",
    "crawler",
    "slurp",
    "wget",
    "python-requests",
    "httpx",
    "aiohttp",
    "go-http-client",
    "headless",
    "scrapy",
    "zgrab",
    "nikto",
    "sqlmap",
    "nmap",
    "masscan",
)

_MOBILE_UA_TOKENS = (
    "mobile",
    "iphone",
    "ipad",
    "ipod",
    "android",
    "harmonyos",
    "windows phone",
)

_EMPTY_GEO: dict[str, str] = {
    "geo_label": "",
    "geo_country": "",
    "geo_province": "",
    "geo_city": "",
    "geo_isp": "",
}


def sanitize_raw_path(raw_path: str) -> str:
    """脱敏查询字符串中的敏感凭据参数（置为 ``***``），保留 ``member`` 等非敏感参数。"""
    text = str(raw_path or "/").strip()
    if not text:
        return "/"
    text = text.split("#", 1)[0]
    path_part, sep, query_part = text.partition("?")
    clean_path = path_part or "/"
    if not sep or not query_part:
        return clean_path[:_MAX_RAW_PATH_LEN]

    pairs = parse_qsl(query_part, keep_blank_values=True)
    if not pairs:
        return clean_path[:_MAX_RAW_PATH_LEN]

    parts: list[str] = []
    for k, v in pairs:
        encoded_k = quote_plus(k)
        if k.strip().lower() in _SENSITIVE_QUERY_KEYS:
            parts.append(f"{encoded_k}=***")
        else:
            parts.append(f"{encoded_k}={quote_plus(v)}")

    rebuilt_qs = "&".join(parts)
    if not rebuilt_qs:
        return clean_path[:_MAX_RAW_PATH_LEN]
    return f"{clean_path}?{rebuilt_qs}"[:_MAX_RAW_PATH_LEN]


def _derive_path_group(clean_path: str) -> str:
    parts = [p for p in clean_path.split("/") if p]
    if not parts:
        return "/"
    if parts[0] == "api" and len(parts) >= 3 and parts[1] in (
        "archive",
        "auth",
        "security",
        "system",
        "social",
        "qq_openid",
        "ai",
        "member-delivery",
    ):
        return f"/{parts[0]}/{parts[1]}/{parts[2]}"
    if parts[0] == "api" and len(parts) >= 2:
        return f"/{parts[0]}/{parts[1]}"
    if parts[0] == "v2" and len(parts) >= 2:
        return f"/{parts[0]}/{parts[1]}"
    return f"/{parts[0]}"


def classify_path(raw_path: str) -> tuple[str, str, str]:
    """将请求路径与查询参数归类为 ``(path_group, module, member_name)``。"""
    text = str(raw_path or "/").strip() or "/"
    path_part, _, query_part = text.partition("?")
    clean_path = path_part.split("#", 1)[0] or "/"

    if clean_path in _ADMIN_EXACT_PATHS or clean_path.startswith(_ADMIN_PREFIXES):
        module = "admin"
    elif clean_path in _HOME_EXACT_PATHS:
        module = "home"
    elif (
        clean_path.startswith("/api/archive/messages")
        or clean_path.startswith("/api/archive/message/")
        or clean_path == "/api/archive/calendar"
        or clean_path == "/v2/archive/messages"
        or clean_path.startswith("/v2/archive/messages/")
    ):
        module = "messages"
    elif (
        clean_path.startswith("/api/archive/blogs")
        or clean_path.startswith("/api/archive/blog_")
        or clean_path == "/v2/archive/blogs"
        or clean_path.startswith("/v2/archive/blogs/")
    ):
        module = "blogs"
    elif (
        clean_path.startswith("/api/archive/gallery")
        or clean_path == "/v2/archive/gallery"
        or clean_path.startswith("/v2/archive/gallery/")
    ):
        module = "gallery"
    elif (
        clean_path.startswith("/api/archive/letters")
        or clean_path == "/v2/archive/letters"
        or clean_path.startswith("/v2/archive/letters/")
    ):
        module = "letters"
    elif (
        clean_path == "/api/archive/search"
        or clean_path.startswith("/api/archive/search/")
        or clean_path == "/v2/archive/search"
        or clean_path.startswith("/v2/archive/search/")
    ):
        module = "search"
    elif clean_path.startswith("/v2/archive/"):
        module = "home"
    elif clean_path in _AUTH_EXACT_PATHS or clean_path.startswith("/api/auth/"):
        module = "auth"
    else:
        module = "other"

    member_name = ""
    if query_part and (module in _ARCHIVE_MODULES or clean_path.startswith("/api/archive/")):
        params = parse_qs(query_part, keep_blank_values=False)
        for key in ("member", "author"):
            vals = params.get(key)
            if vals:
                candidate = str(vals[0] or "").strip()
                if candidate:
                    member_name = candidate[:_MAX_MEMBER_NAME_LEN]
                    break

    return _derive_path_group(clean_path), module, member_name


def parse_user_agent(user_agent: str) -> tuple[str, str]:
    """将 User-Agent 归一化为 ``(ua_family, device_type)``。"""
    ua = str(user_agent or "").strip().lower()
    if not ua:
        return "Other", "desktop"

    if ua.startswith("curl") or "curl/" in ua:
        return "Curl", "bot"
    if any(tok in ua for tok in _BOT_UA_TOKENS):
        return "Bot", "bot"

    device_type = "mobile" if any(tok in ua for tok in _MOBILE_UA_TOKENS) else "desktop"

    if "edg/" in ua or "edge/" in ua:
        ua_family = "Edge"
    elif "firefox/" in ua or "fxios/" in ua:
        ua_family = "Firefox"
    elif "chrome/" in ua or "crios/" in ua or "chromium/" in ua:
        ua_family = "Chrome"
    elif "safari/" in ua:
        ua_family = "Safari"
    else:
        ua_family = "Other"

    return ua_family, device_type


def _is_ignored_path(clean_path: str) -> bool:
    if clean_path == "/api/health" or clean_path.startswith("/api/health/"):
        return True
    if clean_path == "/api/logs/stream" or clean_path.startswith("/api/logs/stream/"):
        return True
    if (
        clean_path.startswith("/v2/assets/")
        or clean_path.startswith("/v2/themes/")
        or clean_path.startswith("/static/")
    ):
        return True
    if clean_path.startswith("/favicon") or clean_path == "/robots.txt":
        return True
    return False


def _is_media_path(clean_path: str) -> bool:
    return clean_path.startswith(_MEDIA_PATH_PREFIXES)


def _lookup_geo(ip: str) -> dict[str, str]:
    if not ip or ip == "?":
        return dict(_EMPTY_GEO)
    try:
        geoip_mod = importlib.import_module("src.security.geoip")
    except ImportError:
        return dict(_EMPTY_GEO)

    lookup_fn = getattr(geoip_mod, "lookup_ip", None)
    if not callable(lookup_fn):
        return dict(_EMPTY_GEO)
    try:
        info = lookup_fn(ip)
    except Exception:
        return dict(_EMPTY_GEO)
    if info is None:
        return dict(_EMPTY_GEO)

    if isinstance(info, dict):
        return {
            "geo_label": str(info.get("label") or info.get("geo_label") or ""),
            "geo_country": str(info.get("country") or info.get("geo_country") or ""),
            "geo_province": str(info.get("province") or info.get("geo_province") or ""),
            "geo_city": str(info.get("city") or info.get("geo_city") or ""),
            "geo_isp": str(info.get("isp") or info.get("geo_isp") or ""),
        }

    return {
        "geo_label": str(getattr(info, "label", "") or ""),
        "geo_country": str(getattr(info, "country", "") or ""),
        "geo_province": str(getattr(info, "province", "") or ""),
        "geo_city": str(getattr(info, "city", "") or ""),
        "geo_isp": str(getattr(info, "isp", "") or ""),
    }


class AccessCollector:
    """有界非阻塞异步访问采集器，负责降噪折叠、采样与批量落盘。"""

    def __init__(
        self,
        store: SecurityStore | None = None,
        *,
        flush_interval: float = DEFAULT_FLUSH_INTERVAL_SECONDS,
        batch_size: int = DEFAULT_BATCH_SIZE,
        queue_maxsize: int = DEFAULT_QUEUE_MAXSIZE,
        blocked_sample_window: float = DEFAULT_BLOCKED_SAMPLE_WINDOW_SECONDS,
    ) -> None:
        self._explicit_store = store
        self._flush_interval = max(0.05, float(flush_interval))
        self._batch_size = max(1, int(batch_size))
        self._blocked_sample_window = max(0.0, float(blocked_sample_window))

        self._queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=max(1, int(queue_maxsize)))
        self._state_lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._dropped_events_total = 0
        self._flushed_events_total = 0
        self._blocked_sample_ts: dict[tuple[str, str], float] = {}

    def _get_store(self) -> SecurityStore:
        if self._explicit_store is not None:
            return self._explicit_store
        return get_store()

    def start(self) -> None:
        """幂等启动后台批量刷盘守护线程。"""
        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._wake_event.clear()
            thread = threading.Thread(
                target=self._run_loop,
                name="security-access-collector",
                daemon=True,
            )
            self._thread = thread
            thread.start()

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self._wake_event.wait(timeout=self._flush_interval)
            self._wake_event.clear()
            if self._stop_event.is_set():
                break
            try:
                self.flush_now()
            except Exception:
                pass

    def shutdown(self, timeout: float = 3.0) -> None:
        """停止后台线程并排空队列中的剩余访问事件。"""
        with self._state_lock:
            thread = self._thread
            self._stop_event.set()
            self._wake_event.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=max(0.05, float(timeout)))
        with self._state_lock:
            if self._thread is thread:
                self._thread = None
        try:
            self.flush_now()
        except Exception:
            pass

    def enqueue(self, event: dict[str, Any]) -> bool:
        """非阻塞校验并入队单次访问事件；忽略噪声或队列满时返回 ``False``。"""
        if not isinstance(event, dict):
            return False

        if not get_security_settings().analytics_enabled:
            return False

        method = str(event.get("method") or "GET").strip().upper() or "GET"
        if method == "OPTIONS":
            return False

        raw_input = str(event.get("raw_path") or "/").strip() or "/"
        clean_path = raw_input.split("?", 1)[0].split("#", 1)[0] or "/"
        if _is_ignored_path(clean_path):
            return False

        sanitized_path = sanitize_raw_path(raw_input)
        path_group, module, member_name = classify_path(sanitized_path)
        if event.get("path_group"):
            path_group = str(event["path_group"])
        if event.get("module"):
            module = str(event["module"])
        if event.get("member_name"):
            member_name = str(event["member_name"]).strip()[:_MAX_MEMBER_NAME_LEN]

        if event.get("ua_family") or event.get("device_type"):
            ua_family = str(event.get("ua_family") or "Other")
            device_type = str(event.get("device_type") or "desktop")
        else:
            ua_family, device_type = parse_user_agent(str(event.get("user_agent") or ""))

        raw_ts = event.get("ts")
        ts_val = float(raw_ts) if raw_ts is not None else time.time()
        item = {
            "ts": ts_val,
            "ip": str(event.get("ip") or "").strip(),
            "actor": str(event.get("actor") or "").strip(),
            "role": str(event.get("role") or "").strip(),
            "method": method,
            "clean_path": clean_path,
            "path_group": path_group,
            "raw_path": sanitized_path,
            "module": module,
            "member_name": member_name,
            "status": int(event.get("status") or 0),
            "latency_ms": float(event.get("latency_ms") or 0.0),
            "bytes_sent": max(0, int(event.get("bytes_sent") or 0)),
            "ua_family": ua_family,
            "device_type": device_type,
            "request_id": str(event.get("request_id") or ""),
            "blocked_reason": str(event.get("blocked_reason") or "").strip(),
        }

        try:
            self._queue.put_nowait(item)
        except queue.Full:
            with self._state_lock:
                self._dropped_events_total += 1
            return False

        if self._queue.qsize() >= self._batch_size:
            self._wake_event.set()
        return True

    def _should_sample_blocked(self, ip: str, blocked_reason: str, ts: float) -> bool:
        key = (ip, blocked_reason)
        with self._state_lock:
            last_ts = self._blocked_sample_ts.get(key)
            if last_ts is not None and (ts - last_ts) < self._blocked_sample_window:
                return False
            if len(self._blocked_sample_ts) >= _MAX_SAMPLE_CACHE_KEYS:
                cutoff = ts - self._blocked_sample_window
                self._blocked_sample_ts = {
                    k: v for k, v in self._blocked_sample_ts.items() if v > cutoff
                }
                if len(self._blocked_sample_ts) >= _MAX_SAMPLE_CACHE_KEYS:
                    self._blocked_sample_ts.clear()
            self._blocked_sample_ts[key] = ts
            return True

    def flush_now(self) -> int:
        """立即排空当前队列并事务批量写入 ``SecurityStore``，返回本次处理条数。"""
        with self._flush_lock:
            drained: list[dict[str, Any]] = []
            while True:
                try:
                    drained.append(self._queue.get_nowait())
                except queue.Empty:
                    break

            if not drained:
                return 0

            events_to_write: list[dict[str, Any]] = []
            agg_deltas: list[dict[str, Any]] = []
            geo_cache: dict[str, dict[str, str]] = {}

            for item in drained:
                ts = float(item["ts"])
                ip = item["ip"]
                status = int(item["status"])
                bytes_sent = int(item["bytes_sent"])
                blocked_reason = item["blocked_reason"]
                clean_path = item["clean_path"]
                is_blocked = bool(blocked_reason)
                is_media = (not is_blocked) and _is_media_path(clean_path)

                err_4xx = 1 if 400 <= status < 500 else 0
                err_5xx = 1 if 500 <= status < 600 else 0

                if is_blocked:
                    is_rl = 1 if blocked_reason in ("rate_limit", "rate_limited") else 0
                    agg_deltas.append({
                        "ts": ts,
                        "ip": ip,
                        "count_uv": False,
                        "pv": 0,
                        "blocked_count": 1,
                        "rate_limited_count": is_rl,
                        "error_4xx": err_4xx,
                        "error_5xx": err_5xx,
                        "bytes_sent": bytes_sent,
                        "latency_sum_ms": 0.0,
                        "latency_count": 0,
                        "module": "",
                        "member_name": "",
                        "module_hits": 0,
                        "geo_hits": 0,
                    })
                    if self._should_sample_blocked(ip, blocked_reason, ts):
                        geo = geo_cache.get(ip)
                        if geo is None:
                            geo = _lookup_geo(ip)
                            geo_cache[ip] = geo
                        events_to_write.append({**item, **geo})
                elif is_media:
                    agg_deltas.append({
                        "ts": ts,
                        "ip": ip,
                        "count_uv": False,
                        "pv": 0,
                        "blocked_count": 0,
                        "rate_limited_count": 0,
                        "error_4xx": 0,
                        "error_5xx": 0,
                        "bytes_sent": bytes_sent,
                        "latency_sum_ms": 0.0,
                        "latency_count": 0,
                        "module": "",
                        "member_name": "",
                        "module_hits": 0,
                        "geo_hits": 0,
                    })
                else:
                    geo = geo_cache.get(ip)
                    if geo is None:
                        geo = _lookup_geo(ip)
                        geo_cache[ip] = geo
                    events_to_write.append({**item, **geo})
                    has_geo = bool(
                        geo["geo_country"] or geo["geo_province"] or geo["geo_city"]
                    )
                    agg_deltas.append({
                        "ts": ts,
                        "ip": ip,
                        "count_uv": True,
                        "pv": 1,
                        "blocked_count": 0,
                        "rate_limited_count": 0,
                        "error_4xx": err_4xx,
                        "error_5xx": err_5xx,
                        "bytes_sent": bytes_sent,
                        "latency_sum_ms": float(item["latency_ms"]),
                        "latency_count": 1,
                        "module": item["module"],
                        "member_name": item["member_name"],
                        "module_hits": 1,
                        "geo_country": geo["geo_country"],
                        "geo_province": geo["geo_province"],
                        "geo_city": geo["geo_city"],
                        "geo_hits": 1 if has_geo else 0,
                    })

            ret = get_security_settings().retention
            self._get_store().write_access_batch(
                events_to_write,
                agg_deltas,
                detail_days=ret.detail_days,
                max_detail_rows=ret.max_detail_rows,
            )
            with self._state_lock:
                self._flushed_events_total += len(drained)
            return len(drained)

    def stats(self) -> dict[str, int]:
        """返回采集器队列长度、丢弃计数与已落盘事件计数快照。"""
        with self._state_lock:
            return {
                "queue_size": self._queue.qsize(),
                "dropped_events_total": self._dropped_events_total,
                "flushed_events_total": self._flushed_events_total,
            }


_collector_lock = threading.RLock()
_collector: AccessCollector | None = None


def get_collector() -> AccessCollector:
    """获取进程级 ``AccessCollector`` 单例。"""
    global _collector
    with _collector_lock:
        if _collector is None:
            _collector = AccessCollector(store=None)
        return _collector


def reset_collector_for_tests(store: SecurityStore | None = None) -> AccessCollector:
    """关闭既有采集器单例并重建新实例供测试隔离使用。"""
    global _collector
    with _collector_lock:
        prev = _collector
        _collector = None
    if prev is not None:
        prev.shutdown(timeout=1.0)
    with _collector_lock:
        _collector = AccessCollector(store=store)
        return _collector


__all__ = [
    "AccessCollector",
    "DEFAULT_BATCH_SIZE",
    "DEFAULT_BLOCKED_SAMPLE_WINDOW_SECONDS",
    "DEFAULT_FLUSH_INTERVAL_SECONDS",
    "DEFAULT_QUEUE_MAXSIZE",
    "classify_path",
    "get_collector",
    "parse_user_agent",
    "reset_collector_for_tests",
    "sanitize_raw_path",
]
