# ============================================================
# archive.py — 消息归档门面（SQLite 索引、月文件合并与消息归档）
# ============================================================
from __future__ import annotations

import asyncio
from datetime import datetime
import json
import os
import re
import sqlite3
import threading
from pathlib import Path

import httpx

from src.config.store import get_config
from src.logger import log_all
from src.async_utils import cancel_tasks_bounded, gather_cancel_safe
from src.archive_modules import (  # noqa: F401
    ArchiveDataError,
    ArchiveIndexSyncError,
    ArchiveWriteError,
    ArchiveWriteLockTimeout,
    _EXT_MAP,
    _archive_letters_by_id,
    _atomic_write_bytes,
    _atomic_write_json,
    _download_media,
    _fsync_directory,
    _guess_extension,
    _is_complete_letter_jpeg,
    _is_complete_letter_jpeg_bytes,
    _load_month_for_write,
    _locked_file,
    _locked_months,
    _media_headers_for_message,
    _media_subdir,
    _member_letters_dir,
    _member_root,
    _mkdir_durable,
    _month_dir,
    _month_lock_path,
    _parse_utc,
    _sniff_content_type,
    archive_letters_batch,
    archive_root,
    archive_single_letter,
    extract_upload_time,
    find_media_bytes_by_url,
    infer_member_group,
    member_dir_name,
    parse_jst_datetime,
    realign_archive_timezones,
    resolve_local_media_path,
)
from src.archive_query import (
    _day_cache,
    _jst_date,
    _month_count,
    get_archive_letter_member_dir,
    day_counts,
    get_archive_letters,
    get_existing_letter_ids,
    get_gallery_message_years,
    get_gallery_photos,
    get_letters_count,
    get_letters_counts,
    get_random_photo,
    list_members,
    list_months,
    load_archived_ids,
    search,
)

_ORIGINAL_LIST_MONTHS = list_months

__all__ = [
    "_day_cache",
    "_jst_date",
    "_month_count",
    "archive_message",
    "archive_messages_batch",
    "archive_root",
    "archive_single_letter",
    "close_db",
    "day_counts",
    "extract_upload_time",
    "find_media_bytes_by_url",
    "get_archive_letter_member_dir",
    "get_archive_letters",
    "get_db_path",
    "get_existing_letter_ids",
    "get_gallery_message_years",
    "get_gallery_photos",
    "get_letters_count",
    "get_letters_counts",
    "get_random_photo",
    "get_timeline_watermark",
    "infer_member_group",
    "init_db",
    "initialize",
    "list_members",
    "list_months",
    "load_messages_by_ids",
    "load_archived_ids",
    "load_month",
    "member_dir_name",
    "parse_jst_datetime",
    "rebind_client",
    "realign_archive_timezones",
    "schedule_archive",
    "search",
    "set_timeline_watermark",
    "sync_all_to_sqlite",
    "wait_pending",
]

_BASE_DIR = Path(__file__).resolve().parent.parent
_FILENAME_ILLEGAL = re.compile(r'[<>:"/\\|?*]')

_MEDIA_TYPES = {"image", "picture", "video", "voice"}

# ---- 模块级状态 ----
_media_client: httpx.AsyncClient | None = None
_media_sem: asyncio.Semaphore | None = None
_bg_tasks: set = set()

_local_storage = threading.local()
_sqlite_conn: sqlite3.Connection | None = None
_schema_initialized: bool = False
_schema_initialized_key: tuple[str, int] | None = None
_db_epoch: int = 0
_schema_lock = threading.Lock()
_has_fts5: bool = False
_MESSAGE_INDEX_VERSION = 3


def get_db_path() -> Path:
    return archive_root() / "archive.db"


def init_db() -> sqlite3.Connection | None:
    """初始化 SQLite 归档数据库与 FTS5 全文索引表（支持线程局部独立连接与并发安全）。"""
    global _sqlite_conn, _has_fts5, _schema_initialized, _schema_initialized_key

    db_file = get_db_path()
    try:
        schema_key = (str(db_file.resolve()), _db_epoch)
    except OSError:
        schema_key = (str(db_file), _db_epoch)
    conn = getattr(_local_storage, "conn", None)
    conn_path = getattr(_local_storage, "db_path", None)
    conn_epoch = getattr(_local_storage, "db_epoch", -1)
    if conn is not None:
        if conn_path == db_file and conn_epoch == _db_epoch:
            try:
                conn.execute("SELECT 1;")
                return conn
            except Exception:
                pass
        try:
            conn.close()
        except (sqlite3.Error, OSError):
            pass
        _local_storage.conn = None
        _local_storage.db_path = None
        _local_storage.db_epoch = -1
        conn = None

    try:
        db_file.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_file), timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
        conn.execute("PRAGMA cache_size=-4000;")
        conn.execute("PRAGMA temp_store=MEMORY;")

        with _schema_lock:
            if not _schema_initialized or _schema_initialized_key != schema_key:
                # 自动静默自愈旧版 messages 表（将单一 id 主键升级为 member_dir, id 复合主键）
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='messages';")
                if cursor.fetchone() is not None:
                    cursor.execute("PRAGMA table_info(messages);")
                    cols = cursor.fetchall()
                    pk_cols = [c[1] for c in cols if c[5] > 0]
                    if "member_dir" not in pk_cols:
                        log_all("🔧 检测到 messages 表采用旧版全局 ID 主键，自动执行自愈迁移至 (member_dir, id)...")
                        conn.execute("""
                            CREATE TABLE messages_scoped_v2 (
                                id TEXT NOT NULL,
                                member_name TEXT NOT NULL,
                                member_dir TEXT NOT NULL,
                                year INTEGER NOT NULL,
                                month INTEGER NOT NULL,
                                type TEXT,
                                published_at TEXT,
                                updated_at TEXT,
                                text TEXT,
                                translation TEXT,
                                tags TEXT,
                                local_file TEXT,
                                raw_json TEXT NOT NULL,
                                PRIMARY KEY (member_dir, id)
                            );
                        """)
                        conn.execute("""
                            INSERT OR REPLACE INTO messages_scoped_v2 (
                                id, member_name, member_dir, year, month, type,
                                published_at, updated_at, text, translation, tags, local_file, raw_json
                            )
                            SELECT id, member_name, member_dir, year, month, type,
                                   published_at, updated_at, text, translation, tags, local_file, raw_json
                            FROM messages;
                        """)
                        conn.execute("DROP TABLE messages;")
                        conn.execute("ALTER TABLE messages_scoped_v2 RENAME TO messages;")
                        log_all("✅ messages 表 (member_dir, id) 复合主键自愈迁移厌成")

                conn.execute("""
                    CREATE TABLE IF NOT EXISTS messages (
                        id TEXT NOT NULL,
                        member_name TEXT NOT NULL,
                        member_dir TEXT NOT NULL,
                        year INTEGER NOT NULL,
                        month INTEGER NOT NULL,
                        type TEXT,
                        published_at TEXT,
                        updated_at TEXT,
                        text TEXT,
                        translation TEXT,
                        tags TEXT,
                        local_file TEXT,
                        raw_json TEXT NOT NULL,
                        PRIMARY KEY (member_dir, id)
                    );
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_msg_member_year_month ON messages(member_dir, year, month);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_msg_updated_at ON messages(updated_at DESC);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_msg_pub_desc ON messages(published_at DESC);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_msg_type_pub ON messages(type, published_at DESC);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_msg_member_type_pub ON messages(member_dir, type, published_at DESC);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_msg_member_type_ym ON messages(member_dir, type, year, month);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_msg_member_updated ON messages(member_dir, updated_at DESC);")
                # 画廊与随机看图专用部分索引：直接覆盖 type IN ('picture', 'image') 且有本地文件的记录，
                # 消除 ORDER BY COALESCE(published_at, updated_at) DESC 触发的 TEMP B-TREE 排序。
                for _idx_sql in (
                    "CREATE INDEX IF NOT EXISTS idx_msg_gallery_sort "
                    "ON messages(COALESCE(published_at, updated_at) DESC, id DESC) "
                    "WHERE local_file IS NOT NULL AND local_file != '';",
                    "CREATE INDEX IF NOT EXISTS idx_msg_gallery_member_sort "
                    "ON messages(member_dir, COALESCE(published_at, updated_at) DESC, id DESC) "
                    "WHERE local_file IS NOT NULL AND local_file != '';",
                ):
                    try:
                        conn.execute(_idx_sql)
                    except sqlite3.OperationalError:
                        pass
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS archive_meta (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                """)

                conn.execute("""
                    CREATE TABLE IF NOT EXISTS sent_ids (
                        group_type TEXT NOT NULL,
                        m_id TEXT NOT NULL,
                        msg_id TEXT NOT NULL,
                        created_at REAL NOT NULL,
                        PRIMARY KEY (group_type, m_id, msg_id)
                    );
                """)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS timeline_watermarks (
                        group_type TEXT NOT NULL,
                        m_id TEXT NOT NULL,
                        last_time TEXT NOT NULL,
                        updated_at REAL NOT NULL,
                        PRIMARY KEY (group_type, m_id)
                    );
                """)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS letters (
                        id INTEGER PRIMARY KEY,
                        group_id INTEGER,
                        member_name TEXT NOT NULL,
                        member_dir TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT,
                        text TEXT,
                        file_url TEXT,
                        local_file TEXT,
                        thumbnail_url TEXT,
                        is_favorite INTEGER DEFAULT 0,
                        raw_json TEXT NOT NULL
                    );
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_letters_member ON letters(member_dir, created_at DESC);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_letters_created ON letters(created_at DESC);")

                try:
                    conn.execute("""
                        CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
                            id UNINDEXED,
                            member_dir UNINDEXED,
                            member_name,
                            text,
                            translation,
                            tags,
                            tokenize='unicode61'
                        );
                    """)
                    _has_fts5 = True
                    # 一次性将 messages_fts.rowid 与 messages.rowid 对齐，
                    # 使后续增量写入的 DELETE FROM messages_fts WHERE rowid = ? 从 O(N) 全表扫描降为 O(log N)。
                    aligned_row = conn.execute(
                        "SELECT value FROM archive_meta WHERE key = 'fts_rowid_aligned';"
                    ).fetchone()
                    if not aligned_row or str(aligned_row[0]) != "1":
                        conn.execute("DELETE FROM messages_fts;")
                        conn.execute("""
                            INSERT INTO messages_fts (rowid, id, member_dir, member_name, text, translation, tags)
                            SELECT rowid, id, member_dir, member_name, text, translation, tags FROM messages;
                        """)
                        conn.execute(
                            "INSERT INTO archive_meta(key, value) VALUES ('fts_rowid_aligned', '1') "
                            "ON CONFLICT(key) DO UPDATE SET value = '1';"
                        )
                except sqlite3.OperationalError:
                    _has_fts5 = False

                conn.commit()

                # 自动无缝平滑迁移旧版 data/time_records/*.txt 到 timeline_watermarks
                time_dir = _BASE_DIR / "data" / "time_records"
                if time_dir.exists() and time_dir.is_dir():
                    try:
                        import time as _t
                        for f in list(time_dir.glob("time_*.txt")):
                            parts = f.stem.split("_")
                            if len(parts) >= 3:
                                g_type = parts[1]
                                m_id = "_".join(parts[2:])
                                with open(f, "r", encoding="utf-8") as tf:
                                    val = tf.read().strip()
                                if val:
                                    conn.execute(
                                        "INSERT INTO timeline_watermarks (group_type, m_id, last_time, updated_at) VALUES (?, ?, ?, ?) "
                                        "ON CONFLICT(group_type, m_id) DO UPDATE SET last_time = excluded.last_time, updated_at = excluded.updated_at;",
                                        (g_type, m_id, val, _t.time())
                                    )
                                try:
                                    f.unlink()
                                except OSError:
                                    pass
                        conn.commit()
                        try:
                            if not any(time_dir.iterdir()):
                                time_dir.rmdir()
                        except OSError:
                            pass
                    except Exception:  # nosec B110
                        pass

                _schema_initialized = True
                _schema_initialized_key = schema_key

        _local_storage.conn = conn
        _local_storage.db_path = db_file
        _local_storage.db_epoch = _db_epoch
        _sqlite_conn = conn
        return conn
    except Exception as e:
        log_all(f"⚠️ SQLite 数据库初始化失败: {e}", is_error=True)
        return None


def close_db() -> None:
    """关闭当前线程连接并递增 epoch，避免跨线程强关其他线程正在使用的连接。"""
    global _sqlite_conn, _schema_initialized, _schema_initialized_key, _db_epoch
    _db_epoch += 1
    conn = getattr(_local_storage, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except (sqlite3.Error, OSError):
            pass
        _local_storage.conn = None
    _local_storage.db_path = None
    _local_storage.db_epoch = -1
    if _sqlite_conn is not None and _sqlite_conn is conn:
        _sqlite_conn = None
    else:
        _sqlite_conn = None
    _schema_initialized = False
    _schema_initialized_key = None


def get_timeline_watermark(group_type: str, m_id: str) -> str | None:
    """从数据库读取成员上次成功抓取的最后时间戳水位线。"""
    conn = init_db()
    if not conn:
        return None
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT last_time FROM timeline_watermarks WHERE group_type = ? AND m_id = ?",
            (group_type, m_id)
        )
        row = cur.fetchone()
        return str(row[0]) if row and row[0] else None
    except Exception:
        return None


def set_timeline_watermark(group_type: str, m_id: str, last_time: str) -> None:
    """持久化成员最新抓取时间戳水位线到 SQLite 数据库（单调不倒退）。"""
    conn = init_db()
    if not conn or not last_time:
        return
    import time
    new_val = str(last_time).strip()
    if not new_val:
        return
    try:
        with conn:
            row = conn.execute(
                "SELECT last_time FROM timeline_watermarks WHERE group_type = ? AND m_id = ?",
                (group_type, m_id),
            ).fetchone()
            existing = str(row[0]).strip() if row and row[0] else ""
            if existing:
                try:
                    if parse_jst_datetime(new_val) < parse_jst_datetime(existing):
                        return
                except (ValueError, TypeError):
                    if new_val < existing:
                        return
            conn.execute(
                "INSERT INTO timeline_watermarks (group_type, m_id, last_time, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(group_type, m_id) DO UPDATE SET last_time = excluded.last_time, updated_at = excluded.updated_at;",
                (group_type, m_id, new_val, time.time())
            )
    except Exception as e:
        log_all(f"⚠️ 保存时间戳水位线失败 ({group_type}_{m_id}): {e}", is_debug=True)


def _messages_index_dirty_path() -> Path:
    return archive_root() / ".messages-index-dirty"


def _mark_messages_index_dirty() -> bool:
    marker = _messages_index_dirty_path()
    try:
        archive_root().mkdir(parents=True, exist_ok=True)
        fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        _fsync_directory(marker.parent)
        return True
    except OSError as exc:
        log_all(f"⚠️ 无法标记归档索引待修复: {type(exc).__name__}", is_error=True)
        return False


def _clear_messages_index_dirty() -> bool:
    marker = _messages_index_dirty_path()
    try:
        marker.unlink(missing_ok=True)
        _fsync_directory(marker.parent)
        return True
    except OSError as exc:
        log_all(f"⚠️ 归档索引已同步，但待修复标记无法清除: {type(exc).__name__}", is_error=True)
        return False


def _messages_index_lock_path() -> Path:
    return archive_root() / ".locks" / "messages-index.lock"


def _save_msgs_to_sqlite(member_name: str, year: int, month: int, msgs: list[dict]) -> bool:
    """同步一组消息至 SQLite 数据库与 FTS 索引。"""
    if not msgs:
        return True
    conn = init_db()
    if not conn:
        _mark_messages_index_dirty()
        return False
    m_dir = member_dir_name(member_name)
    rows = []
    fts_rows = []
    for msg in msgs:
        rid = str(msg.get("id", ""))
        if not rid:
            continue
        txt = msg.get("text") or ""
        trans = msg.get("_translation") or ""
        tags = (msg.get("_tags") or "") + " " + (msg.get("_custom_tags") or "")
        loc_file = msg.get("_local_file") or ""
        pub_at = msg.get("published_at") or msg.get("updated_at") or ""
        upd_at = msg.get("updated_at") or pub_at
        msg_type = msg.get("type") or "text"
        raw = json.dumps(msg, ensure_ascii=False)

        rows.append((rid, member_name, m_dir, year, month, msg_type, pub_at, upd_at, txt, trans, tags, loc_file, raw))
        if _has_fts5:
            fts_rows.append((rid, m_dir, member_name, txt, trans, tags))

    if not rows:
        return True

    try:
        with conn:
            conn.executemany("""
                INSERT INTO messages (id, member_name, member_dir, year, month, type, published_at, updated_at, text, translation, tags, local_file, raw_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(member_dir, id) DO UPDATE SET
                    member_name=excluded.member_name,
                    member_dir=excluded.member_dir,
                    year=excluded.year,
                    month=excluded.month,
                    type=excluded.type,
                    published_at=excluded.published_at,
                    updated_at=excluded.updated_at,
                    text=excluded.text,
                    translation=excluded.translation,
                    tags=excluded.tags,
                    local_file=excluded.local_file,
                    raw_json=excluded.raw_json;
            """, rows)
            if _has_fts5 and fts_rows:
                aligned_fts = []
                for r in fts_rows:
                    row_pk = conn.execute(
                        "SELECT rowid FROM messages WHERE member_dir = ? AND id = ?;",
                        (r[1], r[0]),
                    ).fetchone()
                    if row_pk is not None:
                        aligned_fts.append((int(row_pk[0]), r[0], r[1], r[2], r[3], r[4], r[5]))
                if aligned_fts:
                    conn.executemany(
                        "DELETE FROM messages_fts WHERE rowid = ?;",
                        [(item[0],) for item in aligned_fts],
                    )
                    conn.executemany("""
                        INSERT INTO messages_fts (rowid, id, member_dir, member_name, text, translation, tags)
                        VALUES (?, ?, ?, ?, ?, ?, ?);
                    """, aligned_fts)
    except Exception as e:
        log_all(f"⚠️ SQLite 保存消息数据失败: {e}", is_error=True)
        _mark_messages_index_dirty()
        return False
    return True


def sync_all_to_sqlite(force: bool = False) -> int:
    """自动扫描磁盘下所有历史归档 JSON，高性能单事务批量全量同步导入 SQLite 数据库。"""
    root = archive_root()
    if not root.is_dir():
        return 0

    conn = init_db()
    if not conn:
        return 0

    try:
        with _locked_file(_messages_index_lock_path(), timeout=120):
            return _sync_all_to_sqlite_locked(root, conn, force=force)
    except ArchiveWriteError as exc:
        log_all(f"⚠️ SQLite 归档全量同步等待写锁失败: {type(exc).__name__}", is_error=True)
        return 0


def _sync_all_to_sqlite_locked(root: Path, conn: sqlite3.Connection, *, force: bool) -> int:
    """Rebuild the message index while holding the global message-write lock."""
    dirty_marker = _messages_index_dirty_path()
    if not force and not dirty_marker.exists():
        try:
            row = conn.execute("SELECT COUNT(*) FROM messages;").fetchone()
            version_row = conn.execute(
                "SELECT value FROM archive_meta WHERE key = ?;",
                ("messages_index_version",),
            ).fetchone()
            if (
                row
                and row[0] > 0
                and version_row
                and str(version_row[0]) == str(_MESSAGE_INDEX_VERSION)
            ):
                log_all(f"💾 SQLite 归档已就绪（共 {row[0]} 条记录）", is_debug=True)
                return row[0]
        except Exception:  # nosec B110
            pass

    if not _mark_messages_index_dirty():
        return 0
    all_rows = []
    fts_rows = []
    for member_dir in root.iterdir():
        if not member_dir.is_dir() or member_dir.name.startswith("."):
            continue
        m_name = member_dir.name
        m_dirname = member_dir_name(m_name)
        for year_dir in member_dir.iterdir():
            if not year_dir.is_dir() or not year_dir.name.isdigit():
                continue
            year = int(year_dir.name)
            for month_dir in year_dir.iterdir():
                if not month_dir.is_dir() or not month_dir.name.isdigit():
                    continue
                month = int(month_dir.name)
                json_path = month_dir / "messages.json"
                if not json_path.is_file():
                    continue

                try:
                    with open(json_path, "r", encoding="utf-8") as f:
                        msgs = json.load(f)
                    if not isinstance(msgs, list) or any(not isinstance(msg, dict) for msg in msgs):
                        raise ValueError("归档 JSON 结构无效")
                    for msg in msgs:
                        rid = str(msg.get("id", ""))
                        if not rid:
                            continue
                        txt = msg.get("text") or ""
                        trans = msg.get("_translation") or ""
                        tags = (msg.get("_tags") or "") + " " + (msg.get("_custom_tags") or "")
                        loc_file = msg.get("_local_file") or ""
                        pub_at = msg.get("published_at") or msg.get("updated_at") or ""
                        upd_at = msg.get("updated_at") or pub_at
                        msg_type = msg.get("type") or "text"
                        raw = json.dumps(msg, ensure_ascii=False)

                        all_rows.append((rid, m_name, m_dirname, year, month, msg_type, pub_at, upd_at, txt, trans, tags, loc_file, raw))
                        if _has_fts5:
                            fts_rows.append((rid, m_dirname, m_name, txt, trans, tags))
                except Exception as e:
                    log_all(f"⚠️ 无法同步归档 {json_path}: {e}", is_error=True)
                    return 0

    try:
        with conn:
            # JSON 归档是权威数据；删除旧索引行可清理已从 JSON 移除的记录。
            conn.execute("DELETE FROM messages;")
            if _has_fts5:
                conn.execute("DELETE FROM messages_fts;")
            if all_rows:
                conn.executemany("""
                    INSERT INTO messages (id, member_name, member_dir, year, month, type, published_at, updated_at, text, translation, tags, local_file, raw_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(member_dir, id) DO UPDATE SET
                        member_name=excluded.member_name,
                        member_dir=excluded.member_dir,
                        year=excluded.year,
                        month=excluded.month,
                        type=excluded.type,
                        published_at=excluded.published_at,
                        updated_at=excluded.updated_at,
                        text=excluded.text,
                        translation=excluded.translation,
                        tags=excluded.tags,
                        local_file=excluded.local_file,
                        raw_json=excluded.raw_json;
                """, all_rows)
                if _has_fts5 and fts_rows:
                    conn.execute("""
                        INSERT INTO messages_fts (rowid, id, member_dir, member_name, text, translation, tags)
                        SELECT rowid, id, member_dir, member_name, text, translation, tags FROM messages;
                    """)
                    conn.execute(
                        "INSERT INTO archive_meta(key, value) VALUES ('fts_rowid_aligned', '1') "
                        "ON CONFLICT(key) DO UPDATE SET value = '1';"
                    )
            # 只有整批同步事务成功后才写入版本标记；异常时下次启动仍会重建。
            conn.execute(
                "INSERT INTO archive_meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value;",
                ("messages_index_version", str(_MESSAGE_INDEX_VERSION)),
            )
    except Exception as e:
        log_all(f"⚠️ SQLite 批量全量保存失败: {e}", is_error=True)
        _mark_messages_index_dirty()
        return 0

    _clear_messages_index_dirty()

    log_all(f"💾 SQLite 归档全量同步完成，共计同步 {len(all_rows)} 条记录")
    return len(all_rows)


def initialize(client: httpx.AsyncClient) -> None:
    """注入共享 HTTP 客户端（媒体下载用）并初始化 SQLite 数据库同步。"""
    global _media_client, _media_sem
    _media_client = client
    _media_sem = asyncio.Semaphore(3)
    init_db()
    sync_all_to_sqlite()


def rebind_client(client: httpx.AsyncClient) -> None:
    """只替换媒体下载 Client，不重复初始化数据库或重建事件循环锁。"""
    global _media_client
    _media_client = client


def load_month(m_name: str, year: int, month: int) -> list[dict]:
    json_path = _member_root(m_name) / f"{year:04d}" / f"{month:02d}" / "messages.json"
    if not json_path.exists():
        fallback = _member_root(m_name) / f"{year:04d}" / str(month) / "messages.json"
        if fallback.exists():
            json_path = fallback
        else:
            return []
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except ValueError as e:
        # 文件损坏：改名保留现场再返回空，后续写入重建新文件——绝不静默丢弃旧数据
        rescue = json_path.with_name(f"messages.corrupt-{datetime.now():%Y%m%d%H%M%S}.json")
        try:
            os.replace(json_path, rescue)
            log_all(f"⚠️ 归档文件损坏，已改名保留: {rescue}（{e}）", is_error=True)
        except OSError:
            log_all(f"⚠️ 归档读取失败 {json_path}: {e}", is_error=True)
        return []
    except OSError as e:
        log_all(f"⚠️ 归档读取失败 {json_path}: {e}", is_error=True)
        return []


def load_messages_by_ids(m_name: str | None, message_ids: list[str] | set[str] | tuple[str, ...]) -> list[dict]:
    """从 SQLite 归档索引恢复指定消息的原始记录。

    路由补偿只保存消息 ID，不在投递状态表复制正文/媒体 URL；恢复时从
    归档的 ``raw_json`` 读取完整消息，并补上 SQLite 中已回填的翻译和本地
    媒体路径。找不到的消息会被忽略，让调用方继续依赖 API 的历史回放。
    支持传入 m_name="" 或 None 以进行跨成员全量恢复。
    """
    if not message_ids:
        return []
    normalized = list(dict.fromkeys(str(item) for item in message_ids if str(item)))
    if not normalized:
        return []
    conn = init_db()
    if conn is None:
        return []
    member_dir = member_dir_name(m_name) if m_name else ""
    records: list[dict] = []
    try:
        # SQLite 默认变量数有限制，分块读取，避免大批积压恢复失败。
        for start in range(0, len(normalized), 400):
            chunk = normalized[start:start + 400]
            placeholders = ",".join("?" for _ in chunk)
            if member_dir:
                query = f"""
                    SELECT id, published_at, updated_at, text, translation,
                           type, local_file, raw_json, member_name, member_dir, year, month, tags
                    FROM messages
                    WHERE member_dir=? AND id IN ({placeholders})
                """
                params = [member_dir, *chunk]
            else:
                query = f"""
                    SELECT id, published_at, updated_at, text, translation,
                           type, local_file, raw_json, member_name, member_dir, year, month, tags
                    FROM messages
                    WHERE id IN ({placeholders})
                """
                params = list(chunk)
            rows = conn.execute(query, params).fetchall()
            for row in rows:
                try:
                    record = json.loads(row[7]) if row[7] else {}
                except (TypeError, ValueError):
                    record = {}
                if not isinstance(record, dict):
                    record = {}
                record.setdefault("id", str(row[0]))
                if row[1] and not record.get("published_at"):
                    record["published_at"] = row[1]
                if row[2] and not record.get("updated_at"):
                    record["updated_at"] = row[2]
                if row[3] is not None and "text" not in record:
                    record["text"] = row[3]
                if row[5] and not record.get("type"):
                    record["type"] = row[5]
                if row[4] and not record.get("_translation"):
                    record["_translation"] = row[4]
                if row[6] and not record.get("_local_file"):
                    record["_local_file"] = row[6]
                if row[8]:
                    record["_member_name"] = row[8]
                if row[9]:
                    record["_member_dir"] = row[9]
                if row[10] is not None:
                    record["_year"] = row[10]
                if row[11] is not None:
                    record["_month"] = row[11]
                if row[12] and not record.get("_tags"):
                    record["_tags"] = row[12]
                records.append(record)
    except (sqlite3.Error, OSError) as exc:
        log_all(f"⚠️ 恢复待投递归档消息失败: {type(exc).__name__}", is_error=True)
        return []
    records.sort(key=lambda item: (str(item.get("updated_at") or ""), str(item.get("id") or "")))
    return records


def _merge_month_records(
    m_name: str,
    year: int,
    month: int,
    records: list[dict],
    *,
    require_existing: bool = False,
) -> list[dict]:
    """Serialize month read/merge/write across threads and processes.

    Records are merged by string ID while holding a persistent sidecar lock. The
    sidecar is intentionally never removed: unlinking it could let two writers
    lock different inodes for the same month.
    """
    updates: list[dict] = []
    for record in records:
        if not isinstance(record, dict) or not str(record.get("id", "")):
            continue
        updates.append(dict(record))
    if not updates:
        return []

    lock_path = _month_lock_path(m_name, year, month)
    try:
        with _locked_file(_messages_index_lock_path(), timeout=60):
            dirty_was_present = _messages_index_dirty_path().exists()
            with _locked_file(lock_path):
                json_path, existing = _load_month_for_write(m_name, year, month)
                by_id = {str(item.get("id", "")): item for item in existing}
                update_ids: list[str] = []
                seen_update_ids: set[str] = set()
                for record in updates:
                    rid = str(record["id"])
                    if rid not in by_id:
                        if require_existing:
                            return []
                        by_id[rid] = {}
                    if rid not in seen_update_ids:
                        update_ids.append(rid)
                        seen_update_ids.add(rid)
                    merged = {**by_id[rid], **record}
                    merged.pop("_download_failed", None)
                    if record.get("_download_failed"):
                        merged["_download_failed"] = True
                    by_id[rid] = merged

                merged_updates = [by_id[rid] for rid in dict.fromkeys(update_ids)]
                out = sorted(by_id.values(), key=lambda item: item.get("updated_at", ""))
                if not _mark_messages_index_dirty():
                    raise ArchiveWriteError("无法建立索引恢复标记，拒绝修改归档")
                _atomic_write_json(json_path, out)
                if not _save_msgs_to_sqlite(m_name, year, month, merged_updates):
                    raise ArchiveIndexSyncError("JSON 已保存，SQLite 索引待修复")
                if not dirty_was_present:
                    _clear_messages_index_dirty()
                return merged_updates
    except OSError as exc:
        raise ArchiveWriteError(f"归档文件写入失败: {type(exc).__name__}") from exc


async def _merge_write(
    m_name: str, dt: datetime, record: dict, *, require_existing: bool = False
) -> None:
    """把单条记录按 id 合并进当月 messages.json（新字段覆盖旧字段）。"""
    await asyncio.to_thread(
        _merge_month_records, m_name, dt.year, dt.month, [record], require_existing=require_existing
    )


async def archive_message(member: dict, msg: dict, translated: str = "") -> None:
    """归档单条消息：按 JST 日本标准时间划分年月，先落 JSON，再下载媒体回填。幂等，可安全重复调用。"""
    m_name = member.get("m_name", "") or member.get("name", "")
    ts_str = msg.get("published_at") or msg.get("updated_at", "")
    if not m_name or not ts_str:
        return
    try:
        dt = parse_jst_datetime(ts_str)
    except (ValueError, TypeError):
        log_all(f"⚠️ 归档跳过（无法解析时间戳 {ts_str!r}）", is_debug=True)
        return

    record = dict(msg)
    if translated:
        record["_translation"] = translated
    try:
        await _merge_write(m_name, dt, record)
        _local_file = ""
        if get_config().archive.archive_media and msg.get("file") and msg.get("type") in _MEDIA_TYPES:
            from src.config.credentials import get_source_headers_for_account
            headers = get_source_headers_for_account(
                member.get("account_id", "") or msg.get("account_id", ""),
                member.get("group_type", "") or msg.get("group_type", "")
            )
            delta = await _download_media(m_name, dt, msg, headers=headers)
            await _merge_write(m_name, dt, delta)
            _local_file = delta.get("_local_file", "")
        # ── 图片后台打标签 ──
        if msg.get("type") in ("picture", "image") and msg.get("file") and _local_file:
            from src.tagger import schedule_tag as _schedule_tag
            _schedule_tag(member_dir_name(m_name), dict(msg, _local_file=_local_file))
    except Exception:
        import traceback
        log_all(f"⚠️ 归档失败 [{m_name}] id={msg.get('id')}:\n{traceback.format_exc()}", is_error=True)


async def archive_messages_batch(
    member: dict,
    msgs: list[dict],
    archived_ids: set[str] | None = None,
    failed_ids: set[str] | None = None,
    max_concurrency: int = 6,
) -> int:
    """高性能批量归档消息列表：
    1. 快速秒级过滤已归档/跳过类型
    2. 多媒体受控并发（默认 6 并发）并行下载
    3. 按 (year, month) 聚合批量写入 JSON（每个月仅写一次磁盘）
    4. 单事务批量 executemany 写入 SQLite / FTS 索引
    5. 自动调度图片打标
    返回本次新归档或更新的消息条数。
    """
    m_name = member.get("m_name", "") or member.get("name", "")
    if not m_name or not msgs:
        return 0

    from src.config.credentials import get_source_headers_for_account
    headers = get_source_headers_for_account(
        member.get("account_id", "") or (msgs[0].get("account_id", "") if msgs else ""),
        member.get("group_type", "") or (msgs[0].get("group_type", "") if msgs else "")
    )

    # 1. 过滤与时间戳解析
    to_process: list[tuple[datetime, dict]] = []
    skip_types = get_config().monitor.skip_publish_types
    for msg in msgs:
        if msg.get("publish_type") in skip_types:
            continue
        mid = str(msg.get("id", ""))
        if not mid:
            continue
        if archived_ids is not None and failed_ids is not None:
            if mid in archived_ids and mid not in failed_ids:
                continue
        ts_str = msg.get("published_at") or msg.get("updated_at", "")
        if not ts_str:
            continue
        try:
            dt = parse_jst_datetime(ts_str)
            to_process.append((dt, dict(msg)))
        except (ValueError, TypeError):
            continue

    if not to_process:
        return 0

    # 2. 受控并发下载媒体
    sem = asyncio.Semaphore(max_concurrency)

    archive_media = get_config().archive.archive_media

    async def _dl_worker(dt: datetime, msg: dict) -> tuple[dict, str]:
        if archive_media and msg.get("file") and msg.get("type") in _MEDIA_TYPES:
            async with sem:
                delta = await _download_media(m_name, dt, msg, headers=headers)
                msg.update(delta)
                return msg, delta.get("_local_file", "")
        return msg, msg.get("_local_file", "")

    tasks = [_dl_worker(dt, msg) for dt, msg in to_process]
    results = await gather_cancel_safe(tasks, cleanup_timeout=5.0)

    # 3. 按 (year, month) 聚合批量写入 JSON 与 SQLite
    month_groups: dict[tuple[int, int], list[dict]] = {}
    for (dt, _), (updated_msg, _) in zip(to_process, results, strict=False):
        ym = (dt.year, dt.month)
        month_groups.setdefault(ym, []).append(updated_msg)

    for (year, month), batch in month_groups.items():
        await asyncio.to_thread(_merge_month_records, m_name, year, month, batch)

    # 4. 触发打标与更新缓存集合
    new_count = 0
    for (_, _), (updated_msg, local_f) in zip(to_process, results, strict=False):
        mid = str(updated_msg.get("id", ""))
        if updated_msg.get("type") in ("picture", "image") and updated_msg.get("file") and local_f:
            from src.tagger import schedule_tag as _schedule_tag
            _schedule_tag(member_dir_name(m_name), dict(updated_msg, _local_file=local_f))
        if archived_ids is not None:
            archived_ids.add(mid)
        if failed_ids is not None:
            failed_ids.discard(mid)
        new_count += 1

    return new_count


def schedule_archive(member: dict, msg: dict, translated: str = "") -> None:
    """后台归档（不阻塞推送管线）。ARCHIVE_ENABLED 关闭时为 no-op。"""
    if not get_config().archive.archive_enabled:
        return
    task = asyncio.create_task(archive_message(member, msg, translated))
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


async def wait_pending(timeout: float = 60) -> None:
    """等待后台归档任务收尾（优雅停机用）。"""
    if not _bg_tasks:
        return
    tasks = list(_bg_tasks)
    done, pending = await asyncio.wait(tasks, timeout=max(0.01, float(timeout)))
    if pending:
        cleaned = await cancel_tasks_bounded(pending, timeout=min(5.0, max(0.01, float(timeout))))
        if not cleaned:
            log_all(
                f"⚠️ 归档后台任务未能在收尾预算内全部结束 | pending={len(pending)}",
                is_error=True,
            )
