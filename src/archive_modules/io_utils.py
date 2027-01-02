"""src/archive_modules/io_utils.py — 归档异常类型、持久文件写入、文件锁与路径/时间工具。"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import hashlib
import stat
import sys
import tempfile

import portalocker

from src.config.store import get_config

_BASE_DIR = Path(__file__).resolve().parent.parent.parent
_FILENAME_ILLEGAL = re.compile(r'[<>:"/\\|?*]')
JST_TZ = timezone(timedelta(hours=9))
_FN_TIMESTAMP_RE = re.compile(r'(\d{8})[-_](\d{6})')


class ArchiveWriteError(RuntimeError):
    """归档月文件或对应索引无法安全更新。"""


class ArchiveWriteLockTimeout(ArchiveWriteError):
    """等待归档月锁超时，可在稍后重试。"""


class ArchiveIndexSyncError(ArchiveWriteError):
    """JSON 已保存，但 SQLite 搜索索引尚未同步。"""


class ArchiveDataError(ArchiveWriteError):
    """归档月 JSON 不可读取或结构不符合预期。"""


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


def member_dir_name(m_name: str) -> str:
    """返回成员在归档根目录下的子文件夹名。

    1. 智能复用：优先匹配磁盘上已存在的归档目录（忽略全半角空格与下划线差异），
       防止修改成员显示名（如 '冨里奈央' 变为 '冨里 奈央'）时导致归档数据分叉。
    2. 新建目录：默认去除空格生成紧凑规范的目录名。
    """
    root = archive_root()
    norm = _FILENAME_ILLEGAL.sub("", m_name.replace(" ", "").replace("　", "").replace("_", ""))
    if not norm or norm in {".", ".."} or norm.startswith(".."):
        return ""
    if root.is_dir():
        for d in root.iterdir():
            if d.is_dir():
                d_norm = _FILENAME_ILLEGAL.sub("", d.name.replace(" ", "").replace("　", "").replace("_", ""))
                if d_norm == norm:
                    return d.name
    cleaned = _FILENAME_ILLEGAL.sub("_", m_name.replace(" ", "_").replace("　", "_"))
    if cleaned in {".", ".."} or cleaned.startswith(".."):
        return ""
    return cleaned


def archive_root() -> Path:
    return Path(get_config().archive.archive_dir)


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
        dt = datetime.fromisoformat(s[:-1] + "+00:00").replace(tzinfo=timezone.utc)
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
        _mod = sys.modules.get('src.archive')
        _fsync_fn = getattr(_mod, '_fsync_directory', _fsync_directory) if _mod is not None else _fsync_directory
        _fsync_fn(json_path.parent)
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
        _mod = sys.modules.get('src.archive')
        _fsync_fn = getattr(_mod, '_fsync_directory', _fsync_directory) if _mod is not None else _fsync_directory
        _fsync_fn(path.parent)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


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
    from src.sakamichi_roster import infer_group
    norm = name.replace(" ", "").replace("　", "").replace("_", "")
    for m in get_config().monitor.monitor_list:
        m_norm = m.get("m_name", "").replace(" ", "").replace("　", "").replace("_", "")
        if m_norm == norm:
            gt = m.get("group_type", "")
            if gt:
                return infer_group(name, gt)

    return infer_group(name)
