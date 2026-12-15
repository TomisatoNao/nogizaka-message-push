"""
src/security/store.py — 访客 IP 安全防护与访问分析独立 SQLite WAL 存储底座

物理隔离于 data/archive.db 与 data/auth.db，默认落盘于
``src.auth.AUTH_DB_PATH.parent / "access_security.db"``（生产环境即
``data/access_security.db``），并支持在测试切换 ``auth.AUTH_DB_PATH`` 或
``SECURITY_DB_PATH`` 时自动隔离。

``write_access_batch(events, agg_deltas, ...)`` 的 ``agg_deltas`` 契约：
  - ``events`` 仅写入 ``access_events`` 明细表（允许上游对拦截事件抽样或省略媒体流）。
  - ``agg_deltas`` 单独驱动多维聚合表（``daily_stats`` / ``daily_unique_ips`` /
    ``hourly_stats`` / ``hourly_unique_ips`` / ``module_daily_stats`` / ``geo_daily_stats``），
    二者互不重复累加，避免抽样明细与全量聚合发生双计。
  - 每条 ``agg_delta`` 支持字段：
      * ``ts`` (float, 可选): 用于推算本地时区 ``date_key`` 与 ``hour_key``
      * ``date_key`` (str, 可选): ``YYYY-MM-DD``
      * ``hour_key`` (str, 可选): ``YYYY-MM-DD HH:00``
      * ``ip`` (str, 可选) / ``ips`` (Iterable[str], 可选): 用于精确去重计数
      * ``count_uv`` (bool, 可选): 默认 ``pv > 0``，确保仅记录字节数的媒体流或纯拦截不虚增 UV
      * ``pv`` (int, 默认 0)
      * ``blocked_count`` (int, 默认 0)
      * ``rate_limited_count`` (int, 默认 0)
      * ``error_4xx`` (int, 默认 0)
      * ``error_5xx`` (int, 默认 0)
      * ``bytes_sent`` (int, 默认 0)
      * ``latency_sum_ms`` (float, 默认 0.0; 若缺省且提供 ``latency_ms`` 则回退读取)
      * ``latency_count`` (int, 可选; 默认在存在延迟数据时取 ``pv``)
      * ``module`` (str, 可选), ``member_name`` (str, 可选), ``module_hits`` (int, 可选，默认 ``pv``)
      * ``geo_country``, ``geo_province``, ``geo_city`` (str, 可选), ``geo_hits`` (int, 可选，默认 ``pv``)
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
import ipaddress
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any

from src.security.geoip import format_geo_display, is_private_lan_ip, normalize_geo_fields

SECURITY_DB_PATH: Path | None = None

_store_lock = threading.RLock()
_store: SecurityStore | None = None
_last_default_path: Path | None = None

_VALID_ACTIONS = frozenset({"allow", "block"})
_ALLOWED_SCOPES = frozenset({"all", "exclude_admin", "archive_only"})
_LEGACY_ADMIN_EXCLUSION_CLAUSES: tuple[str, ...] = (
    "raw_path NOT LIKE '/api/ai/%'",
    "raw_path != '/api/ai'",
    "raw_path NOT LIKE '/api/users%'",
    "raw_path NOT LIKE '/api/reload%'",
    "raw_path NOT LIKE '/api/proxy/%'",
    "raw_path NOT LIKE '/api/member-delivery/%'",
    "raw_path != '/api/openapi.json'",
    "raw_path NOT LIKE '/api/archive/tasks%'",
    "raw_path NOT LIKE '/api/archive/integrity%'",
    "raw_path NOT LIKE '/api/archive/blogs/local_images_summary%'",
    "raw_path NOT LIKE '/api/archive/blogs/purge_local_images%'",
    "raw_path NOT LIKE '/api/archive/blogs/archive_%'",
    "raw_path NOT LIKE '/api/archive/blogs/delete_translation%'",
    "raw_path NOT LIKE '/api/archive/messages/backfill%'",
)


def _normalize_scope(raw: str) -> str:
    val = str(raw or "all").strip().lower()
    return val if val in _ALLOWED_SCOPES else "all"


def _parse_bool_flag(raw: Any) -> bool:
    if isinstance(raw, str):
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return bool(raw)


def _build_scope_private_clauses(
    scope: str = "all", exclude_private: bool = False
) -> tuple[list[str], list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    norm_scope = _normalize_scope(scope)
    if norm_scope == "exclude_admin":
        clauses.append("module != 'admin'")
        clauses.extend(_LEGACY_ADMIN_EXCLUSION_CLAUSES)
    elif norm_scope == "archive_only":
        clauses.append("module IN ('home', 'messages', 'blogs', 'gallery', 'letters', 'search')")
        clauses.extend(_LEGACY_ADMIN_EXCLUSION_CLAUSES)
    if exclude_private:
        clauses.append("is_private_ip(ip) = 0")
    return clauses, params


def _merge_normalized_geo_rows(rows: Iterable[Any], *, limit: int = 20) -> list[dict[str, Any]]:
    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in rows:
        country, province, city = normalize_geo_fields(
            str(r["geo_country"] or ""),
            str(r["geo_province"] or ""),
            str(r["geo_city"] or ""),
        )
        if not (country or province or city):
            continue
        key = (country, province, city)
        bucket = merged.get(key)
        hits = int(r["hits"] or 0)
        uips = int(r["unique_ips"] or 0)
        if bucket is None:
            merged[key] = {
                "geo_country": country,
                "geo_province": province,
                "geo_city": city,
                "label": format_geo_display(country, province, city),
                "hits": hits,
                "unique_ips": uips,
            }
        else:
            bucket["hits"] += hits
            bucket["unique_ips"] += uips
    ordered = sorted(merged.values(), key=lambda x: (-int(x["hits"]), str(x["label"])))
    return ordered[:limit] if limit > 0 else ordered

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ip_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cidr_or_ip TEXT UNIQUE NOT NULL,
    action TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    expires_at REAL
);

CREATE TABLE IF NOT EXISTS auto_bans (
    ip TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    hit_count INTEGER NOT NULL DEFAULT 1,
    banned_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    last_path TEXT NOT NULL DEFAULT '',
    sample_ua TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS auth_failures (
    ip TEXT PRIMARY KEY,
    fail_count INTEGER NOT NULL DEFAULT 0,
    window_start REAL NOT NULL DEFAULT 0,
    locked_until REAL NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS access_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    ip TEXT NOT NULL,
    geo_label TEXT NOT NULL DEFAULT '',
    geo_country TEXT NOT NULL DEFAULT '',
    geo_province TEXT NOT NULL DEFAULT '',
    geo_city TEXT NOT NULL DEFAULT '',
    geo_isp TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT '',
    method TEXT NOT NULL,
    path_group TEXT NOT NULL,
    raw_path TEXT NOT NULL,
    module TEXT NOT NULL,
    member_name TEXT NOT NULL DEFAULT '',
    status INTEGER NOT NULL,
    latency_ms REAL NOT NULL DEFAULT 0,
    bytes_sent INTEGER NOT NULL DEFAULT 0,
    ua_family TEXT NOT NULL DEFAULT '',
    device_type TEXT NOT NULL DEFAULT '',
    request_id TEXT NOT NULL DEFAULT '',
    blocked_reason TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS daily_unique_ips (
    date_key TEXT NOT NULL,
    ip TEXT NOT NULL,
    PRIMARY KEY (date_key, ip)
);

CREATE TABLE IF NOT EXISTS daily_stats (
    date_key TEXT PRIMARY KEY,
    pv INTEGER NOT NULL DEFAULT 0,
    uv INTEGER NOT NULL DEFAULT 0,
    blocked_count INTEGER NOT NULL DEFAULT 0,
    rate_limited_count INTEGER NOT NULL DEFAULT 0,
    error_4xx INTEGER NOT NULL DEFAULT 0,
    error_5xx INTEGER NOT NULL DEFAULT 0,
    bytes_sent INTEGER NOT NULL DEFAULT 0,
    avg_latency_ms REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS hourly_stats (
    hour_key TEXT PRIMARY KEY,
    pv INTEGER NOT NULL DEFAULT 0,
    unique_ips INTEGER NOT NULL DEFAULT 0,
    blocked_count INTEGER NOT NULL DEFAULT 0,
    error_4xx INTEGER NOT NULL DEFAULT 0,
    error_5xx INTEGER NOT NULL DEFAULT 0,
    avg_latency_ms REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS hourly_unique_ips (
    hour_key TEXT NOT NULL,
    ip TEXT NOT NULL,
    PRIMARY KEY (hour_key, ip)
);

CREATE TABLE IF NOT EXISTS module_daily_stats (
    date_key TEXT NOT NULL,
    module TEXT NOT NULL,
    member_name TEXT NOT NULL DEFAULT '',
    hits INTEGER NOT NULL DEFAULT 0,
    unique_ips INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (date_key, module, member_name)
);

CREATE TABLE IF NOT EXISTS module_daily_unique_ips (
    date_key TEXT NOT NULL,
    module TEXT NOT NULL,
    member_name TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL,
    PRIMARY KEY (date_key, module, member_name, ip)
);

CREATE TABLE IF NOT EXISTS geo_daily_stats (
    date_key TEXT NOT NULL,
    geo_country TEXT NOT NULL DEFAULT '',
    geo_province TEXT NOT NULL DEFAULT '',
    geo_city TEXT NOT NULL DEFAULT '',
    hits INTEGER NOT NULL DEFAULT 0,
    unique_ips INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (date_key, geo_country, geo_province, geo_city)
);

CREATE TABLE IF NOT EXISTS geo_daily_unique_ips (
    date_key TEXT NOT NULL,
    geo_country TEXT NOT NULL DEFAULT '',
    geo_province TEXT NOT NULL DEFAULT '',
    geo_city TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL,
    PRIMARY KEY (date_key, geo_country, geo_province, geo_city, ip)
);

CREATE TABLE IF NOT EXISTS admin_known_ips (
    username TEXT NOT NULL,
    ip TEXT NOT NULL,
    first_seen_at REAL NOT NULL,
    last_seen_at REAL NOT NULL,
    geo_label TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (username, ip)
);

CREATE INDEX IF NOT EXISTS idx_access_events_ts ON access_events(ts DESC);
CREATE INDEX IF NOT EXISTS idx_access_events_ip_ts ON access_events(ip, ts DESC);
CREATE INDEX IF NOT EXISTS idx_access_events_blocked_ts ON access_events(blocked_reason, ts DESC);
CREATE INDEX IF NOT EXISTS idx_hourly_stats_hour_key ON hourly_stats(hour_key);
"""


def _normalize_cidr_or_ip(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        raise ValueError("cidr_or_ip must not be empty")
    if "/" in text:
        net = ipaddress.ip_network(text, strict=False)
        return str(net)
    addr = ipaddress.ip_address(text)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return str(addr)


def _iter_delta_ips(delta: dict[str, Any]) -> list[str]:
    seen: list[str] = []
    single = str(delta.get("ip") or "").strip()
    if single:
        seen.append(single)
    extra = delta.get("ips")
    if isinstance(extra, Iterable) and not isinstance(extra, (str, bytes)):
        for item in extra:
            val = str(item or "").strip()
            if val and val not in seen:
                seen.append(val)
    return seen


def _row_to_rule(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "cidr_or_ip": str(row["cidr_or_ip"]),
        "action": str(row["action"]),
        "note": str(row["note"]),
        "created_by": str(row["created_by"]),
        "created_at": float(row["created_at"]),
        "expires_at": float(row["expires_at"]) if row["expires_at"] is not None else None,
    }


def _row_to_ban(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "ip": str(row["ip"]),
        "reason": str(row["reason"]),
        "hit_count": int(row["hit_count"]),
        "banned_at": float(row["banned_at"]),
        "expires_at": float(row["expires_at"]),
        "last_path": str(row["last_path"]),
        "sample_ua": str(row["sample_ua"]),
    }


class SecurityStore:
    """Thread-safe SQLite WAL persistence store for visitor security & analytics."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = sqlite3.connect(
            str(self.db_path),
            timeout=5.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise sqlite3.ProgrammingError("SecurityStore connection is closed")
        return self._conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._require_conn()
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA busy_timeout=5000;")
            conn.create_function(
                "is_private_ip",
                1,
                lambda s: 1 if is_private_lan_ip(str(s or "")) else 0,
                deterministic=True,
            )
            conn.executescript(_SCHEMA_SQL)

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    # ------------------------------------------------------------------
    # IP Rules & Auto Bans
    # ------------------------------------------------------------------

    def list_rules(self) -> list[dict[str, Any]]:
        """List all configured allow/block IP or CIDR rules."""
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                "SELECT id, cidr_or_ip, action, note, created_by, created_at, expires_at "
                "FROM ip_rules ORDER BY id DESC;"
            ).fetchall()
            return [_row_to_rule(r) for r in rows]

    def add_rule(
        self,
        cidr_or_ip: str,
        action: str,
        *,
        note: str = "",
        created_by: str = "",
        expires_at: float | None = None,
    ) -> dict[str, Any]:
        """Insert or update an allow/block IP/CIDR rule and return its record."""
        act = str(action or "").strip().lower()
        if act not in _VALID_ACTIONS:
            raise ValueError(f"Unsupported rule action: {action!r}")
        normalized = _normalize_cidr_or_ip(cidr_or_ip)
        now_ts = time.time()
        exp = float(expires_at) if expires_at is not None else None
        with self._lock:
            conn = self._require_conn()
            with conn:
                conn.execute(
                    """
                    INSERT INTO ip_rules (cidr_or_ip, action, note, created_by, created_at, expires_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(cidr_or_ip) DO UPDATE SET
                        action = excluded.action,
                        note = excluded.note,
                        created_by = excluded.created_by,
                        created_at = excluded.created_at,
                        expires_at = excluded.expires_at;
                    """,
                    (normalized, act, str(note or ""), str(created_by or ""), now_ts, exp),
                )
            row = conn.execute(
                "SELECT id, cidr_or_ip, action, note, created_by, created_at, expires_at "
                "FROM ip_rules WHERE cidr_or_ip = ?;",
                (normalized,),
            ).fetchone()
            assert row is not None
            return _row_to_rule(row)

    def delete_rule(self, rule_id: int) -> bool:
        """Delete an IP/CIDR rule by primary key ID."""
        with self._lock:
            conn = self._require_conn()
            with conn:
                cur = conn.execute("DELETE FROM ip_rules WHERE id = ?;", (int(rule_id),))
            return cur.rowcount > 0

    def list_active_bans(self, now: float | None = None) -> list[dict[str, Any]]:
        """List currently active (non-expired) automatic bans."""
        now_ts = time.time() if now is None else float(now)
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                "SELECT ip, reason, hit_count, banned_at, expires_at, last_path, sample_ua "
                "FROM auto_bans WHERE expires_at > ? ORDER BY banned_at DESC, ip ASC;",
                (now_ts,),
            ).fetchall()
            return [_row_to_ban(r) for r in rows]

    def upsert_auto_ban(
        self,
        ip: str,
        reason: str,
        banned_at: float,
        expires_at: float,
        last_path: str,
        sample_ua: str,
    ) -> None:
        """Create or extend an automatic ban entry for an offending IP."""
        with self._lock:
            conn = self._require_conn()
            with conn:
                conn.execute(
                    """
                    INSERT INTO auto_bans (ip, reason, hit_count, banned_at, expires_at, last_path, sample_ua)
                    VALUES (?, ?, 1, ?, ?, ?, ?)
                    ON CONFLICT(ip) DO UPDATE SET
                        reason = excluded.reason,
                        hit_count = auto_bans.hit_count + 1,
                        banned_at = excluded.banned_at,
                        expires_at = excluded.expires_at,
                        last_path = excluded.last_path,
                        sample_ua = excluded.sample_ua;
                    """,
                    (
                        str(ip),
                        str(reason),
                        float(banned_at),
                        float(expires_at),
                        str(last_path or ""),
                        str(sample_ua or ""),
                    ),
                )

    def delete_auto_ban(self, ip: str) -> bool:
        """Remove an automatic ban entry for an IP."""
        with self._lock:
            conn = self._require_conn()
            with conn:
                cur = conn.execute("DELETE FROM auto_bans WHERE ip = ?;", (str(ip),))
            return cur.rowcount > 0

    def load_enforcement_snapshot(
        self, now: float | None = None
    ) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
        """Load active IP rules and active auto-bans map for in-memory enforcement."""
        now_ts = time.time() if now is None else float(now)
        with self._lock:
            conn = self._require_conn()
            rule_rows = conn.execute(
                "SELECT id, cidr_or_ip, action, note, created_by, created_at, expires_at "
                "FROM ip_rules WHERE expires_at IS NULL OR expires_at > ? ORDER BY id ASC;",
                (now_ts,),
            ).fetchall()
            ban_rows = conn.execute(
                "SELECT ip, reason, hit_count, banned_at, expires_at, last_path, sample_ua "
                "FROM auto_bans WHERE expires_at > ?;",
                (now_ts,),
            ).fetchall()
            rules = [_row_to_rule(r) for r in rule_rows]
            bans = {str(r["ip"]): _row_to_ban(r) for r in ban_rows}
            return rules, bans

    # ------------------------------------------------------------------
    # Persistent Auth Lockout
    # ------------------------------------------------------------------

    def is_locked_out(self, ip: str, now: float | None = None) -> float:
        """Return remaining login lockout seconds for ``ip``, or 0.0 if unlocked."""
        now_ts = time.time() if now is None else float(now)
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                "SELECT locked_until FROM auth_failures WHERE ip = ?;",
                (str(ip),),
            ).fetchone()
            if row is None:
                return 0.0
            remaining = float(row["locked_until"]) - now_ts
            return max(0.0, remaining)

    def record_failure(
        self,
        ip: str,
        *,
        max_failures: int,
        lock_window: float,
        lock_seconds: float,
        now: float | None = None,
    ) -> float:
        """Record a failed login attempt and return remaining lockout seconds if locked."""
        now_ts = time.time() if now is None else float(now)
        ip_key = str(ip)
        with self._lock:
            conn = self._require_conn()
            with conn:
                row = conn.execute(
                    "SELECT fail_count, window_start, locked_until FROM auth_failures WHERE ip = ?;",
                    (ip_key,),
                ).fetchone()
                if row is not None and float(row["locked_until"]) > now_ts:
                    remaining = float(row["locked_until"]) - now_ts
                    conn.execute(
                        "UPDATE auth_failures SET updated_at = ? WHERE ip = ?;",
                        (now_ts, ip_key),
                    )
                    return remaining

                if (
                    row is None
                    or float(row["locked_until"]) > 0.0
                    or (now_ts - float(row["window_start"])) >= float(lock_window)
                ):
                    fail_count = 1
                    window_start = now_ts
                else:
                    fail_count = int(row["fail_count"]) + 1
                    window_start = float(row["window_start"])

                if fail_count >= max_failures:
                    locked_until = now_ts + float(lock_seconds)
                    stored_count = 0
                    remaining = float(lock_seconds)
                else:
                    locked_until = 0.0
                    stored_count = fail_count
                    remaining = 0.0

                conn.execute(
                    """
                    INSERT INTO auth_failures (ip, fail_count, window_start, locked_until, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(ip) DO UPDATE SET
                        fail_count = excluded.fail_count,
                        window_start = excluded.window_start,
                        locked_until = excluded.locked_until,
                        updated_at = excluded.updated_at;
                    """,
                    (ip_key, stored_count, window_start, locked_until, now_ts),
                )
                return remaining

    def clear_failures(self, ip: str) -> None:
        """Clear stored login failure window and active lockout for ``ip``."""
        with self._lock:
            conn = self._require_conn()
            with conn:
                conn.execute("DELETE FROM auth_failures WHERE ip = ?;", (str(ip),))

    # ------------------------------------------------------------------
    # Analytics Batch Write & Pruning
    # ------------------------------------------------------------------

    def write_access_batch(
        self,
        events: list[dict[str, Any]],
        agg_deltas: list[dict[str, Any]],
        *,
        detail_days: int,
        max_detail_rows: int,
    ) -> None:
        """Atomically persist sampled access events, exact aggregation deltas, and prune old rows."""
        with self._lock:
            conn = self._require_conn()
            max_ts: float | None = None

            with conn:
                if events:
                    event_rows = []
                    for ev in events:
                        ts = float(ev["ts"])
                        if max_ts is None or ts > max_ts:
                            max_ts = ts
                        event_rows.append((
                            ts,
                            str(ev.get("ip") or ""),
                            str(ev.get("geo_label") or ""),
                            str(ev.get("geo_country") or ""),
                            str(ev.get("geo_province") or ""),
                            str(ev.get("geo_city") or ""),
                            str(ev.get("geo_isp") or ""),
                            str(ev.get("actor") or ""),
                            str(ev.get("role") or ""),
                            str(ev.get("method") or "GET"),
                            str(ev.get("path_group") or "/"),
                            str(ev.get("raw_path") or "/"),
                            str(ev.get("module") or "other"),
                            str(ev.get("member_name") or ""),
                            int(ev.get("status") or 0),
                            float(ev.get("latency_ms") or 0.0),
                            int(ev.get("bytes_sent") or 0),
                            str(ev.get("ua_family") or ""),
                            str(ev.get("device_type") or ""),
                            str(ev.get("request_id") or ""),
                            str(ev.get("blocked_reason") or ""),
                        ))
                    conn.executemany(
                        """
                        INSERT INTO access_events (
                            ts, ip, geo_label, geo_country, geo_province, geo_city, geo_isp,
                            actor, role, method, path_group, raw_path, module, member_name,
                            status, latency_ms, bytes_sent, ua_family, device_type,
                            request_id, blocked_reason
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        event_rows,
                    )

                if agg_deltas:
                    max_delta_ts = self._apply_agg_deltas(conn, agg_deltas)
                    if max_delta_ts is not None and (max_ts is None or max_delta_ts > max_ts):
                        max_ts = max_delta_ts

                ref_ts = max_ts if max_ts is not None else time.time()
                self._prune_retention(
                    conn,
                    ref_ts=ref_ts,
                    detail_days=int(detail_days),
                    max_detail_rows=int(max_detail_rows),
                )

    def _apply_agg_deltas(
        self, conn: sqlite3.Connection, agg_deltas: list[dict[str, Any]]
    ) -> float | None:
        daily_acc: dict[str, dict[str, Any]] = {}
        hourly_acc: dict[str, dict[str, Any]] = {}
        module_acc: dict[tuple[str, str, str], dict[str, Any]] = {}
        geo_acc: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        max_ts: float | None = None

        for delta in agg_deltas:
            ts_raw = delta.get("ts")
            dt: datetime | None = None
            if ts_raw is not None:
                ts_val = float(ts_raw)
                if max_ts is None or ts_val > max_ts:
                    max_ts = ts_val
                dt = datetime.fromtimestamp(ts_val)
            else:
                dt = datetime.now()

            date_key = str(delta.get("date_key") or dt.strftime("%Y-%m-%d"))
            hour_key = str(delta.get("hour_key") or dt.strftime("%Y-%m-%d %H:00"))
            pv = int(delta.get("pv") or 0)
            blocked_count = int(delta.get("blocked_count") or 0)
            rate_limited_count = int(delta.get("rate_limited_count") or 0)
            error_4xx = int(delta.get("error_4xx") or 0)
            error_5xx = int(delta.get("error_5xx") or 0)
            bytes_sent = int(delta.get("bytes_sent") or 0)
            if "latency_sum_ms" in delta:
                latency_sum = float(delta["latency_sum_ms"] or 0.0)
            elif "latency_ms" in delta:
                latency_sum = float(delta["latency_ms"] or 0.0)
            else:
                latency_sum = 0.0
            latency_count = int(
                delta.get("latency_count", pv if latency_sum > 0.0 else 0) or 0
            )
            count_uv = bool(delta.get("count_uv", pv > 0))
            ips = _iter_delta_ips(delta) if count_uv else []

            d_bucket = daily_acc.setdefault(
                date_key,
                {
                    "pv": 0,
                    "blocked_count": 0,
                    "rate_limited_count": 0,
                    "error_4xx": 0,
                    "error_5xx": 0,
                    "bytes_sent": 0,
                    "latency_sum": 0.0,
                    "latency_count": 0,
                    "ips": set(),
                },
            )
            d_bucket["pv"] += pv
            d_bucket["blocked_count"] += blocked_count
            d_bucket["rate_limited_count"] += rate_limited_count
            d_bucket["error_4xx"] += error_4xx
            d_bucket["error_5xx"] += error_5xx
            d_bucket["bytes_sent"] += bytes_sent
            d_bucket["latency_sum"] += latency_sum
            d_bucket["latency_count"] += latency_count
            d_bucket["ips"].update(ips)

            h_bucket = hourly_acc.setdefault(
                hour_key,
                {
                    "pv": 0,
                    "blocked_count": 0,
                    "error_4xx": 0,
                    "error_5xx": 0,
                    "latency_sum": 0.0,
                    "latency_count": 0,
                    "ips": set(),
                },
            )
            h_bucket["pv"] += pv
            h_bucket["blocked_count"] += blocked_count
            h_bucket["error_4xx"] += error_4xx
            h_bucket["error_5xx"] += error_5xx
            h_bucket["latency_sum"] += latency_sum
            h_bucket["latency_count"] += latency_count
            h_bucket["ips"].update(ips)

            module = str(delta.get("module") or "").strip()
            member_name = str(delta.get("member_name") or "").strip()
            mod_hits = int(delta.get("module_hits", pv if module else 0) or 0)
            if module and mod_hits > 0:
                m_bucket = module_acc.setdefault(
                    (date_key, module, member_name),
                    {"hits": 0, "ips": set()},
                )
                m_bucket["hits"] += mod_hits
                m_bucket["ips"].update(ips)

            geo_country = str(delta.get("geo_country") or "").strip()
            geo_province = str(delta.get("geo_province") or "").strip()
            geo_city = str(delta.get("geo_city") or "").strip()
            has_geo = bool(geo_country or geo_province or geo_city)
            geo_hits = int(delta.get("geo_hits", pv if has_geo else 0) or 0)
            if has_geo and geo_hits > 0:
                g_bucket = geo_acc.setdefault(
                    (date_key, geo_country, geo_province, geo_city),
                    {"hits": 0, "ips": set()},
                )
                g_bucket["hits"] += geo_hits
                g_bucket["ips"].update(ips)

        for date_key, b in daily_acc.items():
            new_uv = 0
            for ip in b["ips"]:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO daily_unique_ips (date_key, ip) VALUES (?, ?);",
                    (date_key, ip),
                )
                new_uv += cur.rowcount

            existing = conn.execute(
                "SELECT pv, avg_latency_ms FROM daily_stats WHERE date_key = ?;",
                (date_key,),
            ).fetchone()
            old_pv = int(existing["pv"]) if existing is not None else 0
            old_avg = float(existing["avg_latency_ms"]) if existing is not None else 0.0
            total_samples = old_pv + b["latency_count"]
            if total_samples > 0:
                new_avg = (old_avg * old_pv + b["latency_sum"]) / total_samples
            else:
                new_avg = old_avg

            conn.execute(
                """
                INSERT INTO daily_stats (
                    date_key, pv, uv, blocked_count, rate_limited_count,
                    error_4xx, error_5xx, bytes_sent, avg_latency_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(date_key) DO UPDATE SET
                    pv = daily_stats.pv + excluded.pv,
                    uv = daily_stats.uv + excluded.uv,
                    blocked_count = daily_stats.blocked_count + excluded.blocked_count,
                    rate_limited_count = daily_stats.rate_limited_count + excluded.rate_limited_count,
                    error_4xx = daily_stats.error_4xx + excluded.error_4xx,
                    error_5xx = daily_stats.error_5xx + excluded.error_5xx,
                    bytes_sent = daily_stats.bytes_sent + excluded.bytes_sent,
                    avg_latency_ms = excluded.avg_latency_ms;
                """,
                (
                    date_key,
                    b["pv"],
                    new_uv,
                    b["blocked_count"],
                    b["rate_limited_count"],
                    b["error_4xx"],
                    b["error_5xx"],
                    b["bytes_sent"],
                    new_avg,
                ),
            )

        for hour_key, b in hourly_acc.items():
            new_uips = 0
            for ip in b["ips"]:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO hourly_unique_ips (hour_key, ip) VALUES (?, ?);",
                    (hour_key, ip),
                )
                new_uips += cur.rowcount

            existing = conn.execute(
                "SELECT pv, avg_latency_ms FROM hourly_stats WHERE hour_key = ?;",
                (hour_key,),
            ).fetchone()
            old_pv = int(existing["pv"]) if existing is not None else 0
            old_avg = float(existing["avg_latency_ms"]) if existing is not None else 0.0
            total_samples = old_pv + b["latency_count"]
            if total_samples > 0:
                new_avg = (old_avg * old_pv + b["latency_sum"]) / total_samples
            else:
                new_avg = old_avg

            conn.execute(
                """
                INSERT INTO hourly_stats (
                    hour_key, pv, unique_ips, blocked_count, error_4xx, error_5xx, avg_latency_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(hour_key) DO UPDATE SET
                    pv = hourly_stats.pv + excluded.pv,
                    unique_ips = hourly_stats.unique_ips + excluded.unique_ips,
                    blocked_count = hourly_stats.blocked_count + excluded.blocked_count,
                    error_4xx = hourly_stats.error_4xx + excluded.error_4xx,
                    error_5xx = hourly_stats.error_5xx + excluded.error_5xx,
                    avg_latency_ms = excluded.avg_latency_ms;
                """,
                (
                    hour_key,
                    b["pv"],
                    new_uips,
                    b["blocked_count"],
                    b["error_4xx"],
                    b["error_5xx"],
                    new_avg,
                ),
            )

        for (date_key, module, member_name), b in module_acc.items():
            new_uips = 0
            for ip in b["ips"]:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO module_daily_unique_ips "
                    "(date_key, module, member_name, ip) VALUES (?, ?, ?, ?);",
                    (date_key, module, member_name, ip),
                )
                new_uips += cur.rowcount
            conn.execute(
                """
                INSERT INTO module_daily_stats (date_key, module, member_name, hits, unique_ips)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(date_key, module, member_name) DO UPDATE SET
                    hits = module_daily_stats.hits + excluded.hits,
                    unique_ips = module_daily_stats.unique_ips + excluded.unique_ips;
                """,
                (date_key, module, member_name, b["hits"], new_uips),
            )

        for (date_key, geo_country, geo_province, geo_city), b in geo_acc.items():
            new_uips = 0
            for ip in b["ips"]:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO geo_daily_unique_ips "
                    "(date_key, geo_country, geo_province, geo_city, ip) VALUES (?, ?, ?, ?, ?);",
                    (date_key, geo_country, geo_province, geo_city, ip),
                )
                new_uips += cur.rowcount
            conn.execute(
                """
                INSERT INTO geo_daily_stats (
                    date_key, geo_country, geo_province, geo_city, hits, unique_ips
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(date_key, geo_country, geo_province, geo_city) DO UPDATE SET
                    hits = geo_daily_stats.hits + excluded.hits,
                    unique_ips = geo_daily_stats.unique_ips + excluded.unique_ips;
                """,
                (date_key, geo_country, geo_province, geo_city, b["hits"], new_uips),
            )

        return max_ts

    def _prune_retention(
        self,
        conn: sqlite3.Connection,
        *,
        ref_ts: float,
        detail_days: int,
        max_detail_rows: int,
    ) -> None:
        if detail_days > 0:
            cutoff_ts = ref_ts - detail_days * 86400
            conn.execute("DELETE FROM access_events WHERE ts < ?;", (cutoff_ts,))

        if max_detail_rows > 0:
            total = int(conn.execute("SELECT COUNT(*) FROM access_events;").fetchone()[0])
            if total > max_detail_rows:
                conn.execute(
                    "DELETE FROM access_events WHERE id NOT IN ("
                    "SELECT id FROM access_events ORDER BY ts DESC, id DESC LIMIT ?"
                    ");",
                    (max_detail_rows,),
                )

        cutoff_90_dt = datetime.fromtimestamp(ref_ts - 90 * 86400)
        cutoff_date_90 = cutoff_90_dt.strftime("%Y-%m-%d")
        cutoff_hour_90 = cutoff_90_dt.strftime("%Y-%m-%d %H:00")
        conn.execute("DELETE FROM daily_unique_ips WHERE date_key < ?;", (cutoff_date_90,))
        conn.execute("DELETE FROM hourly_stats WHERE hour_key < ?;", (cutoff_hour_90,))
        conn.execute("DELETE FROM hourly_unique_ips WHERE hour_key < ?;", (cutoff_hour_90,))
        conn.execute("DELETE FROM module_daily_unique_ips WHERE date_key < ?;", (cutoff_date_90,))
        conn.execute("DELETE FROM geo_daily_unique_ips WHERE date_key < ?;", (cutoff_date_90,))

    # ------------------------------------------------------------------
    # Analytics Queries
    # ------------------------------------------------------------------

    def query_today_summary(self) -> dict[str, int]:
        """Return today's count-only PV, UV, and blocked request totals."""
        today_key = datetime.now().strftime("%Y-%m-%d")
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                "SELECT pv, uv, blocked_count FROM daily_stats WHERE date_key = ?;",
                (today_key,),
            ).fetchone()
            if row is None:
                return {"pv": 0, "uv": 0, "blocked": 0}
            return {
                "pv": int(row["pv"]),
                "uv": int(row["uv"]),
                "blocked": int(row["blocked_count"]),
            }

    def query_overview(
        self,
        days: int,
        *,
        scope: str = "all",
        exclude_private: bool = False,
    ) -> dict[str, Any]:
        """Return aggregated KPI summary, trends, module/geo/user/IP rankings over ``days``."""
        window_days = max(1, int(days))
        norm_scope = _normalize_scope(scope)
        exclude_priv = bool(exclude_private)
        now_ts = time.time()
        start_ts = now_ts - window_days * 86400
        start_date_key = datetime.fromtimestamp(
            now_ts - (window_days - 1) * 86400
        ).strftime("%Y-%m-%d")
        hourly_hours = 24 if window_days == 1 else min(window_days, 90) * 24
        start_hour_ts = now_ts - hourly_hours * 3600
        start_hour_key = datetime.fromtimestamp(start_hour_ts).strftime("%Y-%m-%d %H:00")

        with self._lock:
            conn = self._require_conn()

            active_bans = int(
                conn.execute(
                    "SELECT COUNT(*) FROM auto_bans WHERE expires_at > ?;",
                    (now_ts,),
                ).fetchone()[0]
            )
            active_rules = int(
                conn.execute(
                    "SELECT COUNT(*) FROM ip_rules WHERE expires_at IS NULL OR expires_at > ?;",
                    (now_ts,),
                ).fetchone()[0]
            )

            if norm_scope == "all" and not exclude_priv:
                totals = conn.execute(
                    """
                    SELECT
                        COALESCE(SUM(pv), 0) AS pv,
                        COALESCE(SUM(uv), 0) AS uv_sum,
                        COALESCE(SUM(blocked_count), 0) AS blocked_count,
                        COALESCE(SUM(rate_limited_count), 0) AS rate_limited_count,
                        COALESCE(SUM(error_4xx), 0) AS error_4xx,
                        COALESCE(SUM(error_5xx), 0) AS error_5xx,
                        COALESCE(SUM(bytes_sent), 0) AS bytes_sent
                    FROM daily_stats
                    WHERE date_key >= ?;
                    """,
                    (start_date_key,),
                ).fetchone()

                distinct_uv = int(
                    conn.execute(
                        "SELECT COUNT(DISTINCT ip) FROM daily_unique_ips WHERE date_key >= ?;",
                        (start_date_key,),
                    ).fetchone()[0]
                )
                uv_val = distinct_uv if distinct_uv > 0 else int(totals["uv_sum"])

                daily_rows = conn.execute(
                    """
                    SELECT date_key, pv, uv, blocked_count, rate_limited_count,
                           error_4xx, error_5xx, bytes_sent, avg_latency_ms
                    FROM daily_stats
                    WHERE date_key >= ?
                    ORDER BY date_key ASC;
                    """,
                    (start_date_key,),
                ).fetchall()

                hourly_rows = conn.execute(
                    """
                    SELECT hour_key, pv, unique_ips, blocked_count,
                           error_4xx, error_5xx, avg_latency_ms
                    FROM hourly_stats
                    WHERE hour_key >= ?
                    ORDER BY hour_key ASC;
                    """,
                    (start_hour_key,),
                ).fetchall()

                module_rows = conn.execute(
                    """
                    SELECT module, SUM(hits) AS hits, SUM(unique_ips) AS unique_ips
                    FROM module_daily_stats
                    WHERE date_key >= ?
                    GROUP BY module
                    ORDER BY hits DESC
                    LIMIT 20;
                    """,
                    (start_date_key,),
                ).fetchall()

                member_rows = conn.execute(
                    """
                    SELECT member_name, SUM(hits) AS hits, SUM(unique_ips) AS unique_ips
                    FROM module_daily_stats
                    WHERE date_key >= ? AND member_name != ''
                    GROUP BY member_name
                    ORDER BY hits DESC
                    LIMIT 20;
                    """,
                    (start_date_key,),
                ).fetchall()

                geo_rows = conn.execute(
                    """
                    SELECT geo_country, geo_province, geo_city,
                           SUM(hits) AS hits, SUM(unique_ips) AS unique_ips
                    FROM geo_daily_stats
                    WHERE date_key >= ?
                      AND (geo_country != '' OR geo_province != '' OR geo_city != '')
                    GROUP BY geo_country, geo_province, geo_city
                    ORDER BY hits DESC
                    LIMIT 500;
                    """,
                    (start_date_key,),
                ).fetchall()
                geo_merged = _merge_normalized_geo_rows(geo_rows, limit=0)
                unique_regions = len(geo_merged)
                geo_top = geo_merged[:20]

                user_rows = conn.execute(
                    """
                    SELECT actor, role, COUNT(*) AS hits, MAX(ts) AS last_seen
                    FROM access_events
                    WHERE ts >= ? AND actor != ''
                    GROUP BY actor, role
                    ORDER BY hits DESC
                    LIMIT 20;
                    """,
                    (start_ts,),
                ).fetchall()

                top_ip_rows = conn.execute(
                    """
                    SELECT ip,
                           MAX(geo_label) AS geo_label,
                           COUNT(*) AS hits,
                           SUM(CASE WHEN blocked_reason != '' THEN 1 ELSE 0 END) AS blocked_hits,
                           MAX(ts) AS last_seen
                    FROM access_events
                    WHERE ts >= ?
                    GROUP BY ip
                    ORDER BY hits DESC
                    LIMIT 20;
                    """,
                    (start_ts,),
                ).fetchall()

                top_blocked_rows = conn.execute(
                    """
                    SELECT ip,
                           MAX(geo_label) AS geo_label,
                           COUNT(*) AS hits,
                           MAX(blocked_reason) AS last_reason,
                           MAX(ts) AS last_seen
                    FROM access_events
                    WHERE ts >= ? AND blocked_reason != ''
                    GROUP BY ip
                    ORDER BY hits DESC
                    LIMIT 20;
                    """,
                    (start_ts,),
                ).fetchall()

                return {
                    "days": window_days,
                    "filters": {"scope": norm_scope, "exclude_private": exclude_priv},
                    "data_source": "aggregated",
                    "summary": {
                        "pv": int(totals["pv"]),
                        "uv": uv_val,
                        "blocked_count": int(totals["blocked_count"]),
                        "rate_limited_count": int(totals["rate_limited_count"]),
                        "error_4xx": int(totals["error_4xx"]),
                        "error_5xx": int(totals["error_5xx"]),
                        "bytes_sent": int(totals["bytes_sent"]),
                        "active_bans": active_bans,
                        "active_rules": active_rules,
                        "unique_regions": unique_regions,
                    },
                    "trend": {
                        "daily": [
                            {
                                "date_key": str(r["date_key"]),
                                "pv": int(r["pv"]),
                                "uv": int(r["uv"]),
                                "blocked_count": int(r["blocked_count"]),
                                "rate_limited_count": int(r["rate_limited_count"]),
                                "error_4xx": int(r["error_4xx"]),
                                "error_5xx": int(r["error_5xx"]),
                                "bytes_sent": int(r["bytes_sent"]),
                                "avg_latency_ms": float(r["avg_latency_ms"]),
                            }
                            for r in daily_rows
                        ],
                        "hourly": [
                            {
                                "hour_key": str(r["hour_key"]),
                                "pv": int(r["pv"]),
                                "unique_ips": int(r["unique_ips"]),
                                "blocked_count": int(r["blocked_count"]),
                                "error_4xx": int(r["error_4xx"]),
                                "error_5xx": int(r["error_5xx"]),
                                "avg_latency_ms": float(r["avg_latency_ms"]),
                            }
                            for r in hourly_rows
                        ],
                    },
                    "modules": [
                        {
                            "module": str(r["module"]),
                            "hits": int(r["hits"]),
                            "unique_ips": int(r["unique_ips"]),
                        }
                        for r in module_rows
                    ],
                    "top_members": [
                        {
                            "member_name": str(r["member_name"]),
                            "hits": int(r["hits"]),
                            "unique_ips": int(r["unique_ips"]),
                        }
                        for r in member_rows
                    ],
                    "geo_top": geo_top,
                    "active_users": [
                        {
                            "actor": str(r["actor"]),
                            "role": str(r["role"]),
                            "hits": int(r["hits"]),
                            "last_seen": float(r["last_seen"]),
                        }
                        for r in user_rows
                    ],
                    "top_ips": [
                        {
                            "ip": str(r["ip"]),
                            "geo_label": str(r["geo_label"]),
                            "hits": int(r["hits"]),
                            "blocked_hits": int(r["blocked_hits"]),
                            "last_seen": float(r["last_seen"]),
                        }
                        for r in top_ip_rows
                    ],
                    "top_blocked_ips": [
                        {
                            "ip": str(r["ip"]),
                            "geo_label": str(r["geo_label"]),
                            "hits": int(r["hits"]),
                            "last_reason": str(r["last_reason"]),
                            "last_seen": float(r["last_seen"]),
                        }
                        for r in top_blocked_rows
                    ],
                }

            # Filtered event-level overview (scope != 'all' or exclude_private=True)
            extra_clauses, extra_params = _build_scope_private_clauses(norm_scope, exclude_priv)
            base_clauses = ["ts >= ?", *extra_clauses]
            base_params: list[Any] = [start_ts, *extra_params]
            where_sql = "WHERE " + " AND ".join(base_clauses)

            totals = conn.execute(
                f"""
                SELECT
                    COALESCE(SUM(CASE WHEN blocked_reason = '' THEN 1 ELSE 0 END), 0) AS pv,
                    COUNT(DISTINCT CASE WHEN blocked_reason = '' THEN ip END) AS uv,
                    COALESCE(SUM(CASE WHEN blocked_reason != '' THEN 1 ELSE 0 END), 0) AS blocked_count,
                    COALESCE(SUM(CASE WHEN blocked_reason IN ('rate_limit', 'rate_limited') THEN 1 ELSE 0 END), 0) AS rate_limited_count,
                    COALESCE(SUM(CASE WHEN status >= 400 AND status < 500 THEN 1 ELSE 0 END), 0) AS error_4xx,
                    COALESCE(SUM(CASE WHEN status >= 500 AND status < 600 THEN 1 ELSE 0 END), 0) AS error_5xx,
                    COALESCE(SUM(bytes_sent), 0) AS bytes_sent
                FROM access_events
                {where_sql};
                """,
                base_params,
            ).fetchone()

            daily_rows = conn.execute(
                f"""
                SELECT
                    strftime('%Y-%m-%d', ts, 'unixepoch', 'localtime') AS date_key,
                    COALESCE(SUM(CASE WHEN blocked_reason = '' THEN 1 ELSE 0 END), 0) AS pv,
                    COUNT(DISTINCT CASE WHEN blocked_reason = '' THEN ip END) AS uv,
                    COALESCE(SUM(CASE WHEN blocked_reason != '' THEN 1 ELSE 0 END), 0) AS blocked_count,
                    COALESCE(SUM(CASE WHEN blocked_reason IN ('rate_limit', 'rate_limited') THEN 1 ELSE 0 END), 0) AS rate_limited_count,
                    COALESCE(SUM(CASE WHEN status >= 400 AND status < 500 THEN 1 ELSE 0 END), 0) AS error_4xx,
                    COALESCE(SUM(CASE WHEN status >= 500 AND status < 600 THEN 1 ELSE 0 END), 0) AS error_5xx,
                    COALESCE(SUM(bytes_sent), 0) AS bytes_sent,
                    COALESCE(AVG(CASE WHEN blocked_reason = '' THEN latency_ms END), 0.0) AS avg_latency_ms
                FROM access_events
                {where_sql}
                GROUP BY date_key
                ORDER BY date_key ASC;
                """,
                base_params,
            ).fetchall()

            hourly_where = "WHERE " + " AND ".join(["ts >= ?", *extra_clauses])
            hourly_params: list[Any] = [start_hour_ts, *extra_params]
            hourly_rows = conn.execute(
                f"""
                SELECT
                    strftime('%Y-%m-%d %H:00', ts, 'unixepoch', 'localtime') AS hour_key,
                    COALESCE(SUM(CASE WHEN blocked_reason = '' THEN 1 ELSE 0 END), 0) AS pv,
                    COUNT(DISTINCT CASE WHEN blocked_reason = '' THEN ip END) AS unique_ips,
                    COALESCE(SUM(CASE WHEN blocked_reason != '' THEN 1 ELSE 0 END), 0) AS blocked_count,
                    COALESCE(SUM(CASE WHEN status >= 400 AND status < 500 THEN 1 ELSE 0 END), 0) AS error_4xx,
                    COALESCE(SUM(CASE WHEN status >= 500 AND status < 600 THEN 1 ELSE 0 END), 0) AS error_5xx,
                    COALESCE(AVG(CASE WHEN blocked_reason = '' THEN latency_ms END), 0.0) AS avg_latency_ms
                FROM access_events
                {hourly_where}
                GROUP BY hour_key
                ORDER BY hour_key ASC;
                """,
                hourly_params,
            ).fetchall()

            module_rows = conn.execute(
                f"""
                SELECT module, COUNT(*) AS hits, COUNT(DISTINCT ip) AS unique_ips
                FROM access_events
                {where_sql} AND blocked_reason = ''
                GROUP BY module
                ORDER BY hits DESC
                LIMIT 20;
                """,
                base_params,
            ).fetchall()

            member_rows = conn.execute(
                f"""
                SELECT member_name, COUNT(*) AS hits, COUNT(DISTINCT ip) AS unique_ips
                FROM access_events
                {where_sql} AND blocked_reason = '' AND member_name != ''
                GROUP BY member_name
                ORDER BY hits DESC
                LIMIT 20;
                """,
                base_params,
            ).fetchall()

            geo_rows = conn.execute(
                f"""
                SELECT geo_country, geo_province, geo_city,
                       COUNT(*) AS hits, COUNT(DISTINCT ip) AS unique_ips
                FROM access_events
                {where_sql}
                  AND blocked_reason = ''
                  AND (geo_country != '' OR geo_province != '' OR geo_city != '')
                GROUP BY geo_country, geo_province, geo_city
                ORDER BY hits DESC
                LIMIT 500;
                """,
                base_params,
            ).fetchall()
            geo_merged = _merge_normalized_geo_rows(geo_rows, limit=0)
            unique_regions = len(geo_merged)
            geo_top = geo_merged[:20]

            user_rows = conn.execute(
                f"""
                SELECT actor, role, COUNT(*) AS hits, MAX(ts) AS last_seen
                FROM access_events
                {where_sql} AND actor != ''
                GROUP BY actor, role
                ORDER BY hits DESC
                LIMIT 20;
                """,
                base_params,
            ).fetchall()

            top_ip_rows = conn.execute(
                f"""
                SELECT ip,
                       MAX(geo_label) AS geo_label,
                       COUNT(*) AS hits,
                       SUM(CASE WHEN blocked_reason != '' THEN 1 ELSE 0 END) AS blocked_hits,
                       MAX(ts) AS last_seen
                FROM access_events
                {where_sql}
                GROUP BY ip
                ORDER BY hits DESC
                LIMIT 20;
                """,
                base_params,
            ).fetchall()

            top_blocked_rows = conn.execute(
                f"""
                SELECT ip,
                       MAX(geo_label) AS geo_label,
                       COUNT(*) AS hits,
                       MAX(blocked_reason) AS last_reason,
                       MAX(ts) AS last_seen
                FROM access_events
                {where_sql} AND blocked_reason != ''
                GROUP BY ip
                ORDER BY hits DESC
                LIMIT 20;
                """,
                base_params,
            ).fetchall()

            return {
                "days": window_days,
                "filters": {"scope": norm_scope, "exclude_private": exclude_priv},
                "data_source": "events",
                "summary": {
                    "pv": int(totals["pv"]),
                    "uv": int(totals["uv"]),
                    "blocked_count": int(totals["blocked_count"]),
                    "rate_limited_count": int(totals["rate_limited_count"]),
                    "error_4xx": int(totals["error_4xx"]),
                    "error_5xx": int(totals["error_5xx"]),
                    "bytes_sent": int(totals["bytes_sent"]),
                    "active_bans": active_bans,
                    "active_rules": active_rules,
                    "unique_regions": unique_regions,
                },
                "trend": {
                    "daily": [
                        {
                            "date_key": str(r["date_key"]),
                            "pv": int(r["pv"]),
                            "uv": int(r["uv"]),
                            "blocked_count": int(r["blocked_count"]),
                            "rate_limited_count": int(r["rate_limited_count"]),
                            "error_4xx": int(r["error_4xx"]),
                            "error_5xx": int(r["error_5xx"]),
                            "bytes_sent": int(r["bytes_sent"]),
                            "avg_latency_ms": float(r["avg_latency_ms"]),
                        }
                        for r in daily_rows
                    ],
                    "hourly": [
                        {
                            "hour_key": str(r["hour_key"]),
                            "pv": int(r["pv"]),
                            "unique_ips": int(r["unique_ips"]),
                            "blocked_count": int(r["blocked_count"]),
                            "error_4xx": int(r["error_4xx"]),
                            "error_5xx": int(r["error_5xx"]),
                            "avg_latency_ms": float(r["avg_latency_ms"]),
                        }
                        for r in hourly_rows
                    ],
                },
                "modules": [
                    {
                        "module": str(r["module"]),
                        "hits": int(r["hits"]),
                        "unique_ips": int(r["unique_ips"]),
                    }
                    for r in module_rows
                ],
                "top_members": [
                    {
                        "member_name": str(r["member_name"]),
                        "hits": int(r["hits"]),
                        "unique_ips": int(r["unique_ips"]),
                    }
                    for r in member_rows
                ],
                "geo_top": geo_top,
                "active_users": [
                    {
                        "actor": str(r["actor"]),
                        "role": str(r["role"]),
                        "hits": int(r["hits"]),
                        "last_seen": float(r["last_seen"]),
                    }
                    for r in user_rows
                ],
                "top_ips": [
                    {
                        "ip": str(r["ip"]),
                        "geo_label": str(r["geo_label"]),
                        "hits": int(r["hits"]),
                        "blocked_hits": int(r["blocked_hits"]),
                        "last_seen": float(r["last_seen"]),
                    }
                    for r in top_ip_rows
                ],
                "top_blocked_ips": [
                    {
                        "ip": str(r["ip"]),
                        "geo_label": str(r["geo_label"]),
                        "hits": int(r["hits"]),
                        "last_reason": str(r["last_reason"]),
                        "last_seen": float(r["last_seen"]),
                    }
                    for r in top_blocked_rows
                ],
            }

    def query_visitors(self, page: int = 1, limit: int = 50, **filters: Any) -> dict[str, Any]:
        """Query paginated visitor access events with optional exact/class filters."""
        page_num = max(1, int(page))
        limit_num = max(1, min(200, int(limit)))
        offset = (page_num - 1) * limit_num

        clauses: list[str] = []
        params: list[Any] = []

        ip_filter = str(filters.get("ip") or "").strip()
        if ip_filter:
            clauses.append("ip = ?")
            params.append(ip_filter)

        actor_filter = str(filters.get("actor") or "").strip()
        if actor_filter:
            clauses.append("actor = ?")
            params.append(actor_filter)

        module_filter = str(filters.get("module") or "").strip()
        if module_filter:
            clauses.append("module = ?")
            params.append(module_filter)

        member_filter = str(filters.get("member_name") or "").strip()
        if member_filter:
            clauses.append("member_name = ?")
            params.append(member_filter)

        status_class = str(filters.get("status_class") or "").strip().lower()
        if status_class == "2xx":
            clauses.append("status >= 200 AND status < 300")
        elif status_class == "3xx":
            clauses.append("status >= 300 AND status < 400")
        elif status_class == "4xx":
            clauses.append("status >= 400 AND status < 500")
        elif status_class == "5xx":
            clauses.append("status >= 500 AND status < 600")
        elif status_class.isdigit():
            clauses.append("status = ?")
            params.append(int(status_class))

        blocked_only = filters.get("blocked_only")
        if _parse_bool_flag(blocked_only):
            clauses.append("blocked_reason != ''")

        days_val = int(filters.get("days") or 0)
        if days_val > 0:
            clauses.append("ts >= ?")
            params.append(time.time() - days_val * 86400)

        scope_val = _normalize_scope(str(filters.get("scope") or "all"))
        exclude_priv = _parse_bool_flag(filters.get("exclude_private"))
        extra_clauses, extra_params = _build_scope_private_clauses(scope_val, exclude_priv)
        clauses.extend(extra_clauses)
        params.extend(extra_params)

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""

        with self._lock:
            conn = self._require_conn()
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM access_events {where_sql};",
                    params,
                ).fetchone()[0]
            )
            rows = conn.execute(
                f"""
                SELECT id, ts, ip, geo_label, geo_country, geo_province, geo_city, geo_isp,
                       actor, role, method, path_group, raw_path, module, member_name,
                       status, latency_ms, bytes_sent, ua_family, device_type,
                       request_id, blocked_reason
                FROM access_events
                {where_sql}
                ORDER BY ts DESC, id DESC
                LIMIT ? OFFSET ?;
                """,
                [*params, limit_num, offset],
            ).fetchall()
            items = [
                {
                    "id": int(r["id"]),
                    "ts": float(r["ts"]),
                    "ip": str(r["ip"]),
                    "geo_label": str(r["geo_label"]),
                    "geo_country": str(r["geo_country"]),
                    "geo_province": str(r["geo_province"]),
                    "geo_city": str(r["geo_city"]),
                    "geo_isp": str(r["geo_isp"]),
                    "actor": str(r["actor"]),
                    "role": str(r["role"]),
                    "method": str(r["method"]),
                    "path_group": str(r["path_group"]),
                    "raw_path": str(r["raw_path"]),
                    "module": str(r["module"]),
                    "member_name": str(r["member_name"]),
                    "status": int(r["status"]),
                    "latency_ms": float(r["latency_ms"]),
                    "bytes_sent": int(r["bytes_sent"]),
                    "ua_family": str(r["ua_family"]),
                    "device_type": str(r["device_type"]),
                    "request_id": str(r["request_id"]),
                    "blocked_reason": str(r["blocked_reason"]),
                }
                for r in rows
            ]
            return {
                "total": total,
                "page": page_num,
                "limit": limit_num,
                "items": items,
            }

    # ------------------------------------------------------------------
    # Admin Known IPs
    # ------------------------------------------------------------------

    def check_and_record_admin_ip(
        self,
        username: str,
        ip: str,
        geo_label: str,
        now: float | None = None,
    ) -> bool:
        """Record an admin login IP and return ``True`` iff this ``(username, ip)`` is new."""
        now_ts = time.time() if now is None else float(now)
        user_key = str(username)
        ip_key = str(ip)
        label = str(geo_label or "")
        with self._lock:
            conn = self._require_conn()
            with conn:
                row = conn.execute(
                    "SELECT 1 FROM admin_known_ips WHERE username = ? AND ip = ?;",
                    (user_key, ip_key),
                ).fetchone()
                if row is None:
                    conn.execute(
                        """
                        INSERT INTO admin_known_ips (username, ip, first_seen_at, last_seen_at, geo_label)
                        VALUES (?, ?, ?, ?, ?);
                        """,
                        (user_key, ip_key, now_ts, now_ts, label),
                    )
                    return True
                conn.execute(
                    """
                    UPDATE admin_known_ips
                    SET last_seen_at = ?,
                        geo_label = CASE WHEN ? != '' THEN ? ELSE geo_label END
                    WHERE username = ? AND ip = ?;
                    """,
                    (now_ts, label, label, user_key, ip_key),
                )
                return False


def _resolve_default_db_path() -> Path:
    if SECURITY_DB_PATH is not None:
        return Path(SECURITY_DB_PATH)
    import src.auth as _auth

    return Path(_auth.AUTH_DB_PATH).parent / "access_security.db"


def get_store(db_path: Path | None = None) -> SecurityStore:
    """Return the process-wide ``SecurityStore`` singleton, auto-switching on path changes."""
    global _store, _last_default_path
    with _store_lock:
        if db_path is not None:
            target = Path(db_path)
            if (
                _store is None
                or _store._conn is None
                or _store.db_path.resolve() != target.resolve()
            ):
                if _store is not None:
                    _store.close()
                _store = SecurityStore(target)
                _last_default_path = None
            return _store

        default_path = _resolve_default_db_path()
        resolved_default = default_path.resolve()
        if _store is None or _store._conn is None:
            _store = SecurityStore(default_path)
            _last_default_path = resolved_default
        elif _last_default_path != resolved_default:
            _store.close()
            _store = SecurityStore(default_path)
            _last_default_path = resolved_default
        return _store


def reset_store_for_tests(db_path: Path | None = None) -> SecurityStore:
    """Close any active store singleton and reopen a fresh instance for test isolation."""
    global _store, _last_default_path
    with _store_lock:
        if _store is not None:
            _store.close()
            _store = None
        default_resolved = _resolve_default_db_path().resolve()
        target = Path(db_path) if db_path is not None else _resolve_default_db_path()
        _store = SecurityStore(target)
        _last_default_path = default_resolved
        return _store


__all__ = [
    "SECURITY_DB_PATH",
    "SecurityStore",
    "get_store",
    "reset_store_for_tests",
]
