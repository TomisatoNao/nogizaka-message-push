# ============================================================
# archive.py — 消息归档：按 成员/年/月 落地 messages.json 与媒体文件
# ============================================================
# 目录布局（借鉴 nogizaka-message-archive，修正其反斜杠路径问题）：
#   {ARCHIVE_DIR}/{成员名}/{YYYY}/{MM}/
#       messages.json     # 该月全部消息（含 _translation / _local_file 附加字段）
#       images/ videos/ audio/ others/
# 媒体文件名: {YYYYMMDD_HHMMSS}_{消息id}{ext}（UTC updated_at）
#
# 写入语义：
#   - 幂等合并：按消息 id 合并进当月 JSON，按 updated_at 排序，原子写
#   - 两段式：先落 JSON（保住消息本体），再下载媒体回填 _local_file
#     —— 进程中途退出最多丢媒体文件，不丢消息；失败标记 _download_failed
#     供回填工具重试
#   - 所有相对路径使用正斜杠（跨平台，网页端直接可用）
# ============================================================
from __future__ import annotations

import asyncio
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
import re
import sqlite3
import stat
import tempfile
import threading
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

import httpx
import portalocker

import src.config.config as cfg
from src.logger import log_all
from src.async_utils import cancel_tasks_bounded, gather_cancel_safe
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

_EXT_MAP = {

    "image/jpeg":      ".jpg",
    "image/png":       ".png",
    "image/gif":       ".gif",
    "image/webp":      ".webp",
    "video/mp4":       ".mp4",
    "video/quicktime": ".mov",
    "audio/mp4":       ".m4a",
    "audio/mpeg":      ".mp3",
    "audio/ogg":       ".ogg",
    "audio/webm":      ".webm",
    "audio/x-m4a":     ".m4a",
    "audio/aac":       ".aac",
}

_MEDIA_TYPES = {"image", "picture", "video", "voice"}

# ---- 模块级状态 ----
_media_client: httpx.AsyncClient | None = None
_media_sem: asyncio.Semaphore | None = None
_bg_tasks: set = set()

_local_storage = threading.local()
_sqlite_conn: sqlite3.Connection | None = None
_schema_initialized: bool = False
_schema_lock = threading.Lock()
_has_fts5: bool = False
# 归档 JSON 中的自定义标签由管理端直接编辑。索引版本用于在升级后只做一次
# 全量重建，补齐旧版本已经保存到 JSON、但尚未写入 SQLite/FTS 的标签。
_MESSAGE_INDEX_VERSION = 3


class ArchiveWriteError(RuntimeError):
    """归档月文件或对应索引无法安全更新。"""


class ArchiveWriteLockTimeout(ArchiveWriteError):
    """等待归档月锁超时，可在稍后重试。"""


class ArchiveIndexSyncError(ArchiveWriteError):
    """JSON 已保存，但 SQLite 搜索索引尚未同步。"""


class ArchiveDataError(ArchiveWriteError):
    """归档月 JSON 不可读取或结构不符合预期。"""


def get_db_path() -> Path:
    return archive_root() / "archive.db"


def init_db() -> sqlite3.Connection | None:
    """初始化 SQLite 归档数据库与 FTS5 全文索引表（支持线程局部独立连接与并发安全）。"""
    global _sqlite_conn, _has_fts5, _schema_initialized

    conn = getattr(_local_storage, "conn", None)
    if conn is not None:
        try:
            conn.execute("SELECT 1;")
            return conn
        except Exception:
            conn = None

    db_file = get_db_path()
    try:
        db_file.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_file), timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=30000;")

        with _schema_lock:
            if not _schema_initialized:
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

        _local_storage.conn = conn
        _sqlite_conn = conn
        return conn
    except Exception as e:
        log_all(f"⚠️ SQLite 数据库初始化失败: {e}", is_error=True)
        return None


def close_db() -> None:
    """关闭当前线程与全局数据库连接。"""
    global _sqlite_conn, _schema_initialized
    conn = getattr(_local_storage, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except (sqlite3.Error, OSError):
            pass
        _local_storage.conn = None
    if _sqlite_conn is not None:
        try:
            _sqlite_conn.close()
        except (sqlite3.Error, OSError):
            pass
        _sqlite_conn = None
    _schema_initialized = False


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
    """持久化成员最新抓取时间戳水位线到 SQLite 数据库。"""
    conn = init_db()
    if not conn or not last_time:
        return
    import time
    try:
        with conn:
            conn.execute(
                "INSERT INTO timeline_watermarks (group_type, m_id, last_time, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(group_type, m_id) DO UPDATE SET last_time = excluded.last_time, updated_at = excluded.updated_at;",
                (group_type, m_id, str(last_time), time.time())
            )
    except Exception as e:
        log_all(f"⚠️ 保存时间戳水位线失败 ({group_type}_{m_id}): {e}", is_debug=True)


def _messages_index_dirty_path() -> Path:
    return archive_root() / ".messages-index-dirty"


def _fsync_directory(path: Path) -> None:
    """Persist directory entry changes on POSIX filesystems such as the NAS Btrfs volume."""
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _mkdir_durable(path: Path) -> None:
    """Create missing directories and persist their entries up to the existing parent."""
    missing: list[Path] = []
    cursor = path
    while not cursor.exists():
        missing.append(cursor)
        if cursor.parent == cursor:
            break
        cursor = cursor.parent
    path.mkdir(parents=True, exist_ok=True)
    if missing and os.name != "nt":
        for directory in missing:
            _fsync_directory(directory)
        _fsync_directory(cursor)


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


@contextmanager
def _locked_file(path: Path, *, timeout: float = 15):
    """Acquire a persistent cross-process lock without masking body errors."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = portalocker.Lock(
        path,
        mode="a",
        timeout=timeout,
        check_interval=0.05,
        flags=portalocker.LockFlags.EXCLUSIVE | portalocker.LockFlags.NON_BLOCKING,
    )
    try:
        lock.acquire()
    except portalocker.exceptions.AlreadyLocked as exc:
        raise ArchiveWriteLockTimeout(f"等待归档锁超时: {path.name}") from exc
    except portalocker.exceptions.LockException as exc:
        raise ArchiveWriteError(f"归档文件锁不可用: {type(exc).__name__}") from exc
    except OSError as exc:
        raise ArchiveWriteError(f"归档文件锁不可用: {type(exc).__name__}") from exc
    try:
        yield
    finally:
        lock.release()


@contextmanager
def _locked_months(m_name: str, months: set[tuple[int, int]]):
    """Acquire month locks in stable path order; callers hold the index lock first."""
    paths = sorted(
        {_month_lock_path(m_name, year, month) for year, month in months},
        key=lambda path: str(path),
    )
    with ExitStack() as stack:
        for path in paths:
            stack.enter_context(_locked_file(path))
        yield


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



# ──────────────────────────────────────────────
# 路径工具
# ──────────────────────────────────────────────
def member_dir_name(m_name: str) -> str:
    """返回成员在归档根目录下的子文件夹名。

    1. 智能复用：优先匹配磁盘上已存在的归档目录（忽略全半角空格与下划线差异），
       防止修改成员显示名（如 '冨里奈央' 变为 '冨里 奈央'）时导致归档数据分叉。
    2. 新建目录：默认去除空格生成紧凑规范的目录名。
    """
    root = archive_root()
    norm = _FILENAME_ILLEGAL.sub("", m_name.replace(" ", "").replace("　", "").replace("_", ""))
    if root.is_dir():
        for d in root.iterdir():
            if d.is_dir():
                d_norm = _FILENAME_ILLEGAL.sub("", d.name.replace(" ", "").replace("　", "").replace("_", ""))
                if d_norm == norm:
                    return d.name
    return _FILENAME_ILLEGAL.sub("_", m_name.replace(" ", "_").replace("　", "_"))


def archive_root() -> Path:
    return Path(cfg.ARCHIVE_DIR)


def _member_root(m_name: str) -> Path:
    return archive_root() / member_dir_name(m_name)


def _month_dir(m_name: str, dt: datetime) -> Path:
    return _member_root(m_name) / f"{dt.year:04d}" / f"{dt.month:02d}"


JST_TZ = timezone(timedelta(hours=9))


def parse_jst_datetime(ts_str: str) -> datetime:
    """将时间戳统一解析为日本标准时间 (JST, UTC+9) 的 datetime 对象。"""
    if not ts_str:
        raise ValueError("Empty timestamp string")
    s = str(ts_str).strip()
    if s.endswith("Z"):
        dt = datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return dt.astimezone(JST_TZ)
    if "+" in s or (s.count("-") >= 3 and "T" in s):
        dt = datetime.fromisoformat(s)
        return dt.astimezone(JST_TZ)
    s_iso = s.replace(" ", "T")
    try:
        dt = datetime.fromisoformat(s_iso).replace(tzinfo=timezone.utc)
        return dt.astimezone(JST_TZ)
    except Exception:
        dt = datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        return dt.astimezone(JST_TZ)


def _parse_utc(utc_str: str) -> datetime:
    """兼容旧接口：返回 JST 归档时间的 datetime。"""
    return parse_jst_datetime(utc_str)


def _media_subdir(msg_type: str) -> str:
    if msg_type in ("image", "picture"):
        return "images"
    if msg_type == "video":
        return "videos"
    if msg_type == "voice":
        return "audio"
    return "others"


def _guess_extension(url: str, content_type: str | None) -> str:
    if content_type:
        ct = content_type.split(";")[0].strip().lower()
        if ct in _EXT_MAP:
            return _EXT_MAP[ct]
    url_path = url.split("?")[0]
    ext = os.path.splitext(url_path)[1]
    if ext and len(ext) <= 5 and ext.isascii():
        return ext.lower()
    return ".bin"


def _sniff_content_type(path: Path, declared_type: str = "") -> str | None:
    """魔数嗅探：voice/video 的 URL 后缀经常是骗人的。

    M4A 与 MP4 共用 ``ftyp`` 容器头，消息业务类型在此处比容器头更可靠；
    明确声明为 voice/audio 时返回 ``audio/mp4``，避免归档把语音再次保存成
    ``.mp4``。
    """
    try:
        header = path.open("rb").read(12)
    except OSError:
        return None
    if header[4:8] == b"ftyp":
        if declared_type in {"voice", "audio", "record"}:
            return "audio/mp4"
        return "video/mp4"
    if header[:3] == b"ID3" or header[:2] == b"\xff\xfb":
        return "audio/mpeg"
    if header[:4] == b"RIFF":
        return "audio/wav"
    if header[:4] == b"OggS":
        return "audio/ogg"
    return None


# ──────────────────────────────────────────────
# 月度 JSON 读写（幂等合并 + 原子写）
# ──────────────────────────────────────────────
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


def _month_lock_path(m_name: str, year: int, month: int) -> Path:
    """Return a stable sidecar path shared by every writer of one archive month."""
    root = archive_root()
    key = f"{member_dir_name(m_name)}\0{year:04d}\0{month:02d}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return root / ".locks" / f"{digest}.lock"


def _load_month_for_write(m_name: str, year: int, month: int) -> tuple[Path, list[dict]]:
    """Read a month without treating corruption or I/O errors as an empty archive."""
    member_root = _member_root(m_name)
    candidates = [
        member_root / f"{year:04d}" / f"{month:02d}" / "messages.json",
        member_root / f"{year:04d}" / str(month) / "messages.json",
    ]
    for json_path in dict.fromkeys(candidates):
        try:
            with json_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ArchiveDataError(f"无法安全读取归档文件 {json_path}: {type(exc).__name__}") from exc
        if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
            raise ArchiveDataError(f"归档文件结构无效，拒绝覆盖: {json_path}")
        return json_path, data
    return candidates[0], []


def _atomic_write_json(json_path: Path, data: list[dict]) -> None:
    """Write JSON through a unique same-directory file, then atomically replace."""
    _mkdir_durable(json_path.parent)
    try:
        mode = stat.S_IMODE(json_path.stat().st_mode)
    except FileNotFoundError:
        mode = 0o644
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{json_path.name}.", suffix=".tmp", dir=json_path.parent
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, json_path)
        _fsync_directory(json_path.parent)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write media through a same-directory temporary file and atomic replace."""
    _mkdir_durable(path.parent)
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        mode = 0o644
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
        _fsync_directory(path.parent)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _is_complete_letter_jpeg(path: Path) -> bool:
    """Reject the truncated JPEGs left by pre-atomic letter downloads."""
    try:
        if path.stat().st_size < 4:
            return False
        with path.open("rb") as f:
            if f.read(2) != b"\xff\xd8":
                return False
            f.seek(-2, os.SEEK_END)
            return f.read(2) == b"\xff\xd9"
    except OSError:
        return False


def _is_complete_letter_jpeg_bytes(data: bytes) -> bool:
    """Check JPEG start/end markers before accepting an official letter card."""
    return len(data) >= 4 and data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9")


def _archive_letters_by_id(letters: list[dict]) -> dict[str, dict]:
    """Index letter records by ID while keeping JSON-only legacy metadata."""
    result: dict[str, dict] = {}
    for item in letters:
        if isinstance(item, dict) and item.get("id") is not None:
            result[str(item["id"])] = dict(item)
    return result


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


async def _merge_write(m_name: str, dt: datetime, record: dict) -> None:
    """把单条记录按 id 合并进当月 messages.json（新字段覆盖旧字段）。"""
    await asyncio.to_thread(_merge_month_records, m_name, dt.year, dt.month, [record])




# ──────────────────────────────────────────────
# ──────────────────────────────────────────────
# 媒体下载与复用
# ──────────────────────────────────────────────
def find_media_bytes_by_url(m_name: str, file_url: str) -> bytes | None:
    """根据成员名与媒体 URL 查找本地已有归档文件，返回字节内容。用于多通道直接复用已下载媒体。"""
    if not m_name or not file_url:
        return None
    root = _member_root(m_name)
    if not root.exists():
        return None

    # 从 URL 提取 msg_id（例如 /172506-20260827-1122 -> 172506）
    m_match = re.search(r'/(\d+)[-_]', file_url)
    msg_id = m_match.group(1) if m_match else ""
    if not msg_id:
        id_match = re.search(r'/(\d{4,})', file_url)
        msg_id = id_match.group(1) if id_match else ""

    # 优先从 SQLite 索引中直接根据 msg_id 查询本地已落盘文件相对路径（O(1) 秒级定位）
    if msg_id:
        conn = init_db()
        if conn:
            try:
                m_dir = member_dir_name(m_name)
                cur = conn.cursor()
                cur.execute("SELECT local_file FROM messages WHERE member_dir = ? AND id = ?;", (m_dir, msg_id))
                row = cur.fetchone()
                if row and row[0]:
                    p = root / row[0]
                    if p.exists() and p.stat().st_size > 0:
                        return p.read_bytes()
            except Exception:  # nosec B110
                pass

    # 降级：按 URL 中的日期定位年月目录（如 20260827 -> 2026/08）
    d_match = re.search(r'[-_](\d{4})(\d{2})\d{2}', file_url)
    target_dirs = []
    if d_match:
        year_str, month_str = d_match.group(1), d_match.group(2)
        m_dir = root / year_str / month_str
        if m_dir.exists():
            target_dirs.append(m_dir)
        m_dir2 = root / (year_str + month_str)
        if m_dir2.exists():
            target_dirs.append(m_dir2)

    if not target_dirs:
        try:
            for y_dir in root.iterdir():
                if y_dir.is_dir():
                    for m_sub in y_dir.iterdir():
                        if m_sub.is_dir():
                            target_dirs.append(m_sub)
                    target_dirs.append(y_dir)
        except OSError:
            return None

    for m_dir in target_dirs:
        for sub in ("images", "videos", "audio", "others", "voice", "other"):
            sub_dir = m_dir / sub
            if not sub_dir.exists():
                continue
            try:
                for f in os.listdir(sub_dir):
                    if f.endswith(".tmp"):
                        continue
                    if msg_id and (f"_{msg_id}." in f or f"_{msg_id}_" in f or f.startswith(f"{msg_id}_") or f.endswith(f"_{msg_id}")):
                        p = sub_dir / f
                        if p.stat().st_size > 0:
                            return p.read_bytes()
            except OSError:
                pass
    return None


def _media_headers_for_message(m_name: str, msg: dict) -> dict[str, str] | None:
    """Resolve account authentication for a private source media URL."""
    try:
        from src.config.credentials import get_source_headers_for_account

        account_id = msg.get("account_id", "")
        group_type = msg.get("group_type", "")
        if not account_id or not group_type:
            from src.config.config import MONITOR_LIST

            for monitor in MONITOR_LIST:
                if monitor.get("m_name") == m_name or monitor.get("name") == m_name:
                    account_id = account_id or monitor.get("account_id", "")
                    group_type = group_type or monitor.get("group_type", "")
                    break
        if account_id and group_type:
            return get_source_headers_for_account(account_id, group_type)
    except Exception:  # nosec B110
        pass
    return None


async def _download_media(m_name: str, dt: datetime, msg: dict, headers: dict[str, str] | None = None) -> dict:
    """下载消息媒体，返回带 _local_file / _download_failed 字段的增量记录。"""
    file_url = msg.get("file", "")
    thumb_url = msg.get("thumbnail", "")
    msg_id = str(msg.get("id", "0"))
    ts = dt.strftime("%Y%m%d_%H%M%S")
    dest_dir = _month_dir(m_name, dt) / _media_subdir(msg.get("type", ""))
    _mkdir_durable(dest_dir)
    member_root = _member_root(m_name)

    # 已有本地文件（按 时间戳_id 前缀匹配，扩展名无关）→ 检查大小后直接复用
    for existing in os.listdir(dest_dir):
        if (
            existing.startswith(f"{ts}_{msg_id}.")
            or existing.startswith(f"{ts}_{msg_id}_")
            or f"_{msg_id}." in existing
            or f"_{msg_id}_" in existing
        ) and not existing.endswith(".tmp"):
            f_path = dest_dir / existing
            try:
                if f_path.stat().st_size > 0:
                    rel = f_path.relative_to(member_root).as_posix()
                    return {"id": msg.get("id"), "updated_at": msg.get("updated_at"), "_local_file": rel}
                else:
                    f_path.unlink(missing_ok=True)
            except OSError:
                pass

    tmp_path = dest_dir / f".{ts}_{hashlib.sha256(msg_id.encode('utf-8')).hexdigest()[:16]}-{uuid.uuid4().hex}.tmp"
    ok = False
    used_url = file_url
    if _media_sem is None:
        raise RuntimeError("archive.initialize() 未调用")

    # 自动解析账号凭据 headers（私有媒体资源需附带鉴权请求头）
    if not headers:
        headers = _media_headers_for_message(m_name, msg)

    # 优先下载主媒体文件；主文件失效/404 时若为图片且有缩略图则回退
    candidate_urls = [u for u in [file_url, thumb_url] if u]
    if not candidate_urls:
        return {"id": msg.get("id"), "updated_at": msg.get("updated_at"), "_download_failed": True}

    try:
        async with _media_sem:
            client = _media_client
            for u in candidate_urls:
                if ok:
                    break
                for attempt in range(3):
                    try:
                        if client is not None and not getattr(client, "is_closed", False):
                            resp = await client.get(u, headers=headers or {}, timeout=60, follow_redirects=True)
                        else:
                            async with httpx.AsyncClient(timeout=60, follow_redirects=True) as fallback_client:
                                resp = await fallback_client.get(u, headers=headers or {})

                        if resp.status_code == 200 and resp.content:
                            with open(tmp_path, "wb") as f:
                                f.write(resp.content)
                                f.flush()
                                os.fsync(f.fileno())
                            if tmp_path.exists() and tmp_path.stat().st_size > 0:
                                ok = True
                                used_url = u
                                break
                            else:
                                log_all(f"⚠️ 归档媒体下载为空文件 (第 {attempt+1} 次尝试): {u[:80]}", is_debug=True)
                        elif resp.status_code in (403, 404, 410):
                            log_all(f"⚠️ 归档媒体下载 HTTP {resp.status_code} (资源已失效或无权访问): {u[:80]}", is_debug=True)
                            break
                        else:
                            log_all(f"⚠️ 归档媒体下载 HTTP {resp.status_code} (第 {attempt+1} 次重试): {u[:80]}", is_debug=True)
                    except asyncio.CancelledError:
                        # 不吞掉停机/轮次超时取消；finally 会清理未完成的临时文件。
                        raise
                    except Exception as e:
                        log_all(f"⚠️ 归档媒体下载异常 (第 {attempt+1} 次重试): {u[:80]} — {type(e).__name__}: {e}", is_debug=True)
                    if attempt < 2:
                        await asyncio.sleep(1.0 * (attempt + 1))
    finally:
        # 取消发生在网络等待、信号量等待或文件写入期间时，确保 .tmp 不会
        # 被下一轮误认为可复用，也不会持续污染归档目录。
        if not ok:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    if not ok:
        return {"id": msg.get("id"), "updated_at": msg.get("updated_at"), "_download_failed": True}

    try:
        ext = _guess_extension(used_url, _sniff_content_type(tmp_path, str(msg.get("type", ""))))
        final_path = dest_dir / f"{ts}_{msg_id}{ext}"
        os.replace(tmp_path, final_path)
        _fsync_directory(final_path.parent)
    except asyncio.CancelledError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    rel = final_path.relative_to(member_root).as_posix()
    return {"id": msg.get("id"), "updated_at": msg.get("updated_at"), "_local_file": rel}


_FN_TIMESTAMP_RE = re.compile(r'(\d{8})[-_](\d{6})')


def extract_upload_time(msg: dict) -> str | None:
    """从消息的媒体文件 URL 中提取成员真实上传时间戳 (ISO 8601 UTC 字符串)。"""
    file_url = msg.get("file") or msg.get("thumbnail") or ""
    if not file_url and msg.get("raw_json"):
        try:
            raw = json.loads(msg["raw_json"]) if isinstance(msg["raw_json"], str) else msg["raw_json"]
            file_url = raw.get("file") or raw.get("thumbnail") or ""
        except Exception:  # nosec B110
            pass
    if not file_url:
        return None
    m = _FN_TIMESTAMP_RE.search(file_url)
    if not m:
        return None
    date_str, time_str = m.group(1), m.group(2)
    try:
        from datetime import timezone
        dt_utc = datetime.strptime(f"{date_str}{time_str}", "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        return dt_utc.isoformat()
    except Exception:
        return None


def infer_member_group(name: str) -> str:
    """根据成员姓名或配置推断所属团体：'nogizaka' | 'sakurazaka' | 'hinatazaka' | 'yodel' | ''。"""
    import src.config.config as cfg
    from src.sakamichi_roster import infer_group
    norm = name.replace(" ", "").replace("　", "").replace("_", "")
    for m in getattr(cfg, "MONITOR_LIST", []):
        m_norm = m.get("m_name", "").replace(" ", "").replace("　", "").replace("_", "")
        if m_norm == norm:
            gt = m.get("group_type", "")
            if gt:
                return infer_group(name, gt)

    return infer_group(name)


# ──────────────────────────────────────────────
# 公开接口
# ──────────────────────────────────────────────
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
        if cfg.ARCHIVE_MEDIA and msg.get("file") and msg.get("type") in _MEDIA_TYPES:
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


def resolve_local_media_path(member: dict, msg: dict) -> Path | None:
    """解析单条消息已落盘的本地归档媒体文件路径（供语音 AI 识别等下游免重复下载复用）。"""
    m_name = member.get("m_name", "") or member.get("name", "")
    if not m_name:
        return None
    member_root = _member_root(m_name)
    rel = str(msg.get("_local_file") or "").strip()
    if rel:
        candidate = member_root / rel
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        except OSError:
            pass

    ts_str = msg.get("published_at") or msg.get("updated_at", "")
    msg_id = str(msg.get("id") or "")
    if not ts_str or not msg_id:
        return None
    try:
        dt = parse_jst_datetime(ts_str)
    except (ValueError, TypeError):
        return None
    dest_dir = _month_dir(m_name, dt) / _media_subdir(str(msg.get("type", "")))
    if not dest_dir.is_dir():
        return None
    ts = dt.strftime("%Y%m%d_%H%M%S")
    try:
        for existing in os.listdir(dest_dir):
            if (
                existing.startswith(f"{ts}_{msg_id}")
                or f"_{msg_id}." in existing
                or f"_{msg_id}_" in existing
            ) and not existing.endswith(".tmp"):
                candidate = dest_dir / existing
                if candidate.is_file() and candidate.stat().st_size > 0:
                    return candidate
    except OSError:
        return None
    return None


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
    for msg in msgs:
        if msg.get("publish_type") in cfg.SKIP_PUBLISH_TYPES:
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

    async def _dl_worker(dt: datetime, msg: dict) -> tuple[dict, str]:
        if cfg.ARCHIVE_MEDIA and msg.get("file") and msg.get("type") in _MEDIA_TYPES:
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
    if not cfg.ARCHIVE_ENABLED:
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


# ──────────────────────────────────────────────
# 粉丝信件 (Fan Letters) 归档与查询
# ──────────────────────────────────────────────
def _member_letters_dir(m_name: str) -> Path:
    d = _member_root(m_name) / "letters"
    _mkdir_durable(d)
    return d


async def archive_single_letter(
    member_name: str, letter: dict, headers: dict | None = None, *,
    client: httpx.AsyncClient | None = None, semaphore: asyncio.Semaphore | None = None,
) -> dict:
    """归档单封粉丝信件：下载高清信纸卡片、持久化至 SQLite letters 表和本地文件。"""
    letter_id = letter.get("id")
    if not letter_id or not member_name:
        return letter

    m_dir = member_dir_name(member_name)
    raw_json = json.dumps(letter, ensure_ascii=False)
    created_at = letter.get("created_at") or ""
    updated_at = letter.get("updated_at") or created_at
    text = letter.get("text") or ""
    file_url = letter.get("file") or ""
    thumbnail_url = letter.get("thumbnail") or ""
    is_favorite = 1 if letter.get("is_favorite") else 0
    group_id = letter.get("group_id") or letter.get("member_id") or 0

    # 尝试解析时间并下载信纸原图卡片
    local_file = ""
    if file_url or created_at:
        try:
            dt = parse_jst_datetime(created_at) if created_at else datetime.now(JST_TZ)
            time_prefix = dt.strftime("%Y%m%d_%H%M%S")
            letters_dir = _member_letters_dir(member_name)
            target_path = letters_dir / f"{time_prefix}_{letter_id}.jpg"

            if _is_complete_letter_jpeg(target_path):
                local_file = f"{m_dir}/letters/{target_path.name}"
            elif file_url:
                # An explicitly supplied client belongs to the caller's loop;
                # never pair it with the monitor's cross-loop semaphore.
                download_client = client if client is not None else _media_client
                sem = semaphore
                if sem is None:
                    sem = _media_sem if client is None and _media_sem is not None else asyncio.Semaphore(3)
                async with sem:
                    try:
                        if download_client is not None:
                            if download_client.is_closed:
                                raise RuntimeError("Provided letter download client is closed")
                            resp = await download_client.get(file_url, headers=headers, timeout=30.0)
                        else:
                            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as temp_c:
                                resp = await temp_c.get(file_url, headers=headers)
                        if resp.status_code == 200 and _is_complete_letter_jpeg_bytes(resp.content):
                            _atomic_write_bytes(target_path, resp.content)
                            local_file = f"{m_dir}/letters/{target_path.name}"
                            log_all(f"✉️ [信件归档] 成功保存信件卡片: {m_dir}/letters/{target_path.name} ({len(resp.content)/1024:.1f} KB)", is_debug=True)
                        elif resp.status_code == 200:
                            raise ValueError("下载内容不是完整的 JPEG 图片")
                    except Exception as ex:
                        log_all(f"⚠️ [信件归档] 下载信件卡片失败 (ID: {letter_id}): {ex}", is_debug=True)
        except Exception as ex:
            log_all(f"⚠️ [信件归档] 处理信件媒体异常 (ID: {letter_id}): {ex}", is_debug=True)

    # 写入/更新 SQLite
    conn = init_db()
    if not conn:
        raise RuntimeError(f"无法初始化信件归档数据库 (ID: {letter_id})")
    try:
        with conn:
            conn.execute("""
                INSERT INTO letters (id, group_id, member_name, member_dir, created_at, updated_at, text, file_url, local_file, thumbnail_url, is_favorite, raw_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    group_id=excluded.group_id,
                    member_name=excluded.member_name,
                    member_dir=excluded.member_dir,
                    created_at=excluded.created_at,
                    updated_at=excluded.updated_at,
                    text=excluded.text,
                    file_url=excluded.file_url,
                    local_file=CASE
                        WHEN excluded.local_file != '' THEN excluded.local_file
                        WHEN excluded.file_url != '' THEN ''
                        ELSE letters.local_file
                    END,
                    thumbnail_url=excluded.thumbnail_url,
                    is_favorite=excluded.is_favorite,
                    raw_json=excluded.raw_json;
            """, (letter_id, group_id, member_name, m_dir, created_at, updated_at, text, file_url, local_file, thumbnail_url, is_favorite, raw_json))
    except Exception as ex:
        log_all(f"⚠️ 保存信件到 SQLite 失败 (ID: {letter_id}): {ex}", is_error=True)
        raise

    res = dict(letter)
    if local_file:
        res["local_file"] = local_file
    res["_media_download_failed"] = bool(file_url and not local_file)
    return res


async def archive_letters_batch(
    member_name: str, letters: list[dict], headers: dict | None = None, *,
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    """批量归档信件列表，并发下载信纸原图并更新本地 letters.json 汇总与 SQLite。"""
    if not member_name or not letters:
        return []

    sem = _media_sem if client is None and _media_sem is not None else asyncio.Semaphore(3)
    tasks = [archive_single_letter(member_name, l_item, headers=headers, client=client, semaphore=sem)
             for l_item in letters]
    results = await gather_cancel_safe(tasks, cleanup_timeout=5.0)

    # 按照 created_at DESC 排序整理
    sorted_results = sorted(
        results,
        key=lambda x: x.get("created_at") or x.get("updated_at") or "",
        reverse=True
    )

    # 锁内重新读取并合并数据库与旧 JSON，避免并发同步用较旧批次覆盖新信件。
    m_dir = member_dir_name(member_name)
    letters_dir = _member_letters_dir(member_name)
    json_path = letters_dir / "letters.json"
    member_lock = archive_root() / ".locks" / f"letters-{m_dir}.lock"
    with _locked_file(member_lock, timeout=120):
        stored = _archive_letters_by_id(get_archive_letters(m_dir))
        for item in sorted_results:
            if item.get("id") is None:
                continue
            key = str(item["id"])
            current = stored.setdefault(key, {})
            current.update({key: value for key, value in item.items() if key != "_media_download_failed"})
        merged = sorted(
            stored.values(),
            key=lambda item: item.get("created_at") or item.get("updated_at") or "",
            reverse=True,
        )
        _atomic_write_json(json_path, merged)

    return sorted_results


def realign_archive_timezones(force: bool = False) -> int:
    """全自动历史数据对齐：扫描全部已归档消息，按 JST (UTC+9) 真实年月纠正跨月错位数据。
    返回修正的消息条数。
    """
    root = archive_root()
    if not root.is_dir():
        return 0

    marker_file = root / ".timezone_realigned"
    try:
        with _locked_file(_messages_index_lock_path(), timeout=120):
            if not force and marker_file.exists():
                return 0

            dirty_marker = _messages_index_dirty_path()
            dirty_was_present = dirty_marker.exists()
            dirty_marked = False
            realigned_count = 0
            for member_path in sorted(root.iterdir()):
                if not member_path.is_dir() or member_path.name.startswith("."):
                    continue
                m_dir = member_path.name
                processed_months: set[tuple[int, int]] = set()
                json_files = sorted(member_path.glob("[0-9]*/[0-9]*/messages.json"))
                for json_file in json_files:
                    try:
                        cur_year = int(json_file.parent.parent.name)
                        cur_month = int(json_file.parent.name)
                    except ValueError:
                        continue
                    source_month = (cur_year, cur_month)
                    if source_month in processed_months:
                        continue
                    processed_months.add(source_month)

                    source_path, msgs = _load_month_for_write(m_dir, cur_year, cur_month)
                    stay_msgs: list[dict] = []
                    moved_records: list[tuple[int, int, dict]] = []
                    for message in msgs:
                        published_at = message.get("published_at") or message.get("updated_at") or ""
                        try:
                            dt = parse_jst_datetime(published_at)
                        except Exception:
                            stay_msgs.append(message)
                            continue
                        if (dt.year, dt.month) == source_month:
                            stay_msgs.append(message)
                        else:
                            moved_records.append((dt.year, dt.month, dict(message)))

                    if not moved_records:
                        continue

                    target_months = {(year, month) for year, month, _ in moved_records}
                    with _locked_months(m_dir, target_months | {source_month}):
                        # Re-read after all relevant month locks are held.
                        source_path, msgs = _load_month_for_write(m_dir, cur_year, cur_month)
                        stay_msgs = []
                        moved_records = []
                        for message in msgs:
                            published_at = message.get("published_at") or message.get("updated_at") or ""
                            try:
                                dt = parse_jst_datetime(published_at)
                            except Exception:
                                stay_msgs.append(message)
                                continue
                            if (dt.year, dt.month) == source_month:
                                stay_msgs.append(message)
                            else:
                                moved_records.append((dt.year, dt.month, dict(message)))
                        if not moved_records:
                            continue

                        if not dirty_marked:
                            if not _mark_messages_index_dirty():
                                raise ArchiveWriteError("无法建立索引恢复标记，拒绝迁移归档")
                            dirty_marked = True

                        target_groups: dict[tuple[int, int], list[dict]] = {}
                        for target_year, target_month, message in moved_records:
                            target_month_dir = member_path / f"{target_year:04d}" / f"{target_month:02d}"
                            local_file = message.get("_local_file")
                            if local_file:
                                old_path = member_path / local_file
                                new_path = target_month_dir / _media_subdir(message.get("type", "")) / Path(local_file).name
                                if old_path.exists() and old_path != new_path:
                                    _mkdir_durable(new_path.parent)
                                    if not new_path.exists():
                                        import shutil
                                        shutil.move(str(old_path), str(new_path))
                                        _fsync_directory(old_path.parent)
                                        _fsync_directory(new_path.parent)
                                if new_path.is_file():
                                    message["_local_file"] = new_path.relative_to(member_path).as_posix()
                            target_groups.setdefault((target_year, target_month), []).append(message)

                        # Write destinations first. A restart can safely merge these by ID again.
                        for (target_year, target_month), records in target_groups.items():
                            target_path, target_msgs = _load_month_for_write(m_dir, target_year, target_month)
                            by_id = {str(item.get("id", "")): item for item in target_msgs}
                            for record in records:
                                rid = str(record.get("id", ""))
                                if rid:
                                    by_id[rid] = {**by_id.get(rid, {}), **record}
                            _atomic_write_json(
                                target_path,
                                sorted(by_id.values(), key=lambda item: item.get("updated_at", "")),
                            )

                        # Remove moved messages only after every destination is durable.
                        _atomic_write_json(source_path, stay_msgs)
                        if not stay_msgs:
                            source_path.unlink(missing_ok=True)
                            try:
                                source_path.parent.rmdir()
                                year_dir = source_path.parent.parent
                                if year_dir.exists() and not any(year_dir.iterdir()):
                                    year_dir.rmdir()
                            except OSError:
                                pass

                        for (target_year, target_month), records in target_groups.items():
                            if not _save_msgs_to_sqlite(m_dir, target_year, target_month, records):
                                raise ArchiveIndexSyncError("时区迁移已写入 JSON，SQLite 索引待修复")
                        realigned_count += len(moved_records)

            if dirty_marked and not dirty_was_present:
                _clear_messages_index_dirty()
            _day_cache.clear()
            marker_file.touch(exist_ok=True)
    except ArchiveWriteError:
        raise
    except OSError as exc:
        raise ArchiveWriteError(f"时区迁移写入失败: {type(exc).__name__}") from exc

    if realigned_count > 0:
        log_all(f"🕒 历史归档时区自动自愈完成：已纠正 {realigned_count} 条跨月时区错位消息至 JST 年月")
    return realigned_count
