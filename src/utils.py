# ============================================================
# utils.py — 公共工具：时间转换、速率限制
# ============================================================
import asyncio
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from src.logger import log_all

_JST = timezone(timedelta(hours=9))


def _parse_utc(raw: str) -> datetime | None:
    """解析 API 返回的时间字符串，失败返回 None（不抛异常）。
    优先 ISO 8601（兼容小数秒和 ±HH:MM 偏移），回退到 '%Y-%m-%dT%H:%M:%SZ'。"""
    s = (raw or "").strip()
    if not s:
        return None
    # Python 3.10 的 fromisoformat 不认结尾的 Z，先换成显式偏移
    iso = s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        try:
            dt = datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def utc_to_jst(utc_str: str, fmt: str = "%m/%d %H:%M:%S") -> str:
    """将 UTC 时间字符串转换为 JST 格式化字符串。
    无法解析时原样返回入参 —— 单条畸形时间戳不应中断整轮推送。"""
    dt = _parse_utc(utc_str)
    if dt is None:
        log_all(f"⚠️ 无法解析时间戳 {utc_str!r}，原样输出", is_debug=True)
        return utc_str
    return dt.astimezone(_JST).strftime(fmt)


def in_hour_range(hour: int, start: int, end: int) -> bool:
    """判断小时是否在 [start, end) 区间内，正确处理跨午夜（如 22→6）。"""
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def match_member_filter(
    member_name: str,
    filters: list[str] | None,
    member_id: str | int | None = None,
) -> bool:
    """检查成员名或 ID 是否命中过滤列表。

    支持：
    1. 空列表或 None 表示不过滤（放行全部）
    2. 精确匹配（如 '冨里 奈央' in filters）
    3. 忽略全角/半角空格和下划线的模糊匹配（如 '冨里奈央' 匹配 '冨里 奈央'）
    4. 成员 ID 匹配（如 '55' in filters）
    """
    if not filters:
        return True
    if not member_name and member_id is None:
        return False
    if member_name in filters:
        return True
    if member_id is not None and str(member_id) in [str(f).strip() for f in filters]:
        return True

    # 归一化（去除所有空格、全角空格、下划线并转小写）
    norm_name = str(member_name or "").replace(" ", "").replace("　", "").replace("_", "").lower()
    norm_filters = {str(f).replace(" ", "").replace("　", "").replace("_", "").lower() for f in filters}
    return norm_name in norm_filters


class RateLimiter:
    """基于时间戳与线程安全锁的异步速率限制器（支持多线程与不同 event loop）。

    interval 可以是固定 float 或 Callable[[], float]，后者每次检查时实时读取，
    自然支持配置热重载（只需确保 Callable 读取的是模块级变量而非本地副本）。

    保证进入区间的操作间隔 >= interval 秒，多协程/多线程并发调用时严格串行。
    """

    def __init__(self, interval: float | Callable[[], float]):
        if callable(interval):
            self._get_interval = interval
        else:
            self._get_interval = lambda: interval
        self._thread_lock = threading.Lock()
        self._next_allowed_ts: float = 0.0

    async def __aenter__(self):
        with self._thread_lock:
            now = time.monotonic()
            interval = float(self._get_interval())
            # 计算当前请求获准执行的时间点
            scheduled_ts = max(now, self._next_allowed_ts)
            self._next_allowed_ts = scheduled_ts + interval
            wait_time = scheduled_ts - now

        if wait_time > 0:
            await asyncio.sleep(wait_time)
        return self

    async def __aexit__(self, *args):
        pass


def format_bytes(num_bytes: int | float) -> str:
    """将字节数格式化为人类可读的字符串（B / KB / MB / GB / TB）。"""
    n = float(num_bytes or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024.0 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0
    return f"{n:.1f} TB"


_STORAGE_CACHE_TTL_SECONDS = 60.0
_STORAGE_STALE_MAX_SECONDS = 600.0
_DB_FILE_EXTS: tuple[str, ...] = (".db", ".db-wal", ".db-shm", ".db-journal")

_storage_cache: dict = {}
_storage_cache_mono: float = 0.0
_storage_last_scan_started_mono: float = 0.0
_storage_scan_seq: int = 0
_storage_scanning: bool = False
_storage_cond = threading.Condition()


def _scandir_totals(
    dir_path,
    *,
    skip_dirs: frozenset[str] = frozenset(),
) -> tuple[int, int, int, int]:
    """Single-pass iterative os.scandir returning (other_bytes, other_count, db_bytes, db_count)."""
    import os
    from pathlib import Path

    root = Path(dir_path)
    if not root.exists() or not root.is_dir():
        return 0, 0, 0, 0
    other_b = 0
    other_cnt = 0
    db_b = 0
    db_cnt = 0
    stack: list[Path] = [root]
    is_root = True
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if is_root and entry.name in skip_dirs:
                                continue
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            sz = entry.stat(follow_symlinks=False).st_size
                            if entry.name.lower().endswith(_DB_FILE_EXTS):
                                db_b += sz
                                db_cnt += 1
                            else:
                                other_b += sz
                                other_cnt += 1
                    except OSError:
                        pass
        except OSError:
            pass
        is_root = False
    return other_b, other_cnt, db_b, db_cnt


def _compute_storage_breakdown() -> dict:
    """使用单遍 os.scandir 统计磁盘空间及各分项存储占用。"""
    import shutil
    from pathlib import Path

    now = time.time()
    base_dir = Path(__file__).resolve().parent.parent
    data_dir = base_dir / "data"

    # 1. 宿主机 / 容器文件系统磁盘用量
    try:
        total_b, used_b, free_b = shutil.disk_usage(str(base_dir))
        used_pct = round((used_b / total_b * 100), 1) if total_b > 0 else 0.0
    except Exception:
        total_b, used_b, free_b, used_pct = 0, 0, 0, 0.0

    # 2. 单遍扫描各目录，避免对 data/archive 等大目录二次 rglob
    msg_media_b, msg_media_cnt, archive_db_b, archive_db_c = _scandir_totals(data_dir / "archive")
    blog_b1, blog_c1, blog_db_b, blog_db_c = _scandir_totals(data_dir / "blog_images")
    blog_img_b = blog_b1 + blog_db_b
    blog_img_cnt = blog_c1 + blog_db_c

    soc_b1, soc_c1, soc_db_b, soc_db_c = _scandir_totals(data_dir / "social_media")
    social_b = soc_b1 + soc_db_b
    social_cnt = soc_c1 + soc_db_c

    live_b1, live_c1, live_db1, live_dc1 = _scandir_totals(base_dir / "recordings")
    live_b2, live_c2, live_db2, live_dc2 = _scandir_totals(data_dir / "recordings")
    live_b = live_b1 + live_db1 + live_b2 + live_db2
    live_cnt = live_c1 + live_dc1 + live_c2 + live_dc2

    _, _, other_db_b, other_db_c = _scandir_totals(
        data_dir,
        skip_dirs=frozenset({"archive", "blog_images", "social_media", "recordings"}),
    )
    db_bytes = archive_db_b + blog_db_b + soc_db_b + live_db2 + other_db_b
    db_count = archive_db_c + blog_db_c + soc_db_c + live_dc2 + other_db_c

    logs_b1, logs_c1, logs_db_b, logs_db_c = _scandir_totals(base_dir / "logs")
    logs_b = logs_b1 + logs_db_b
    logs_cnt = logs_c1 + logs_db_c

    app_total_b = msg_media_b + blog_img_b + social_b + live_b + db_bytes + logs_b

    return {
        "disk": {
            "total_bytes": total_b,
            "total_human": format_bytes(total_b),
            "used_bytes": used_b,
            "used_human": format_bytes(used_b),
            "free_bytes": free_b,
            "free_human": format_bytes(free_b),
            "used_percent": used_pct,
        },
        "app_total": {
            "bytes": app_total_b,
            "human": format_bytes(app_total_b),
        },
        "categories": {
            "message_media": {
                "name": "Message 媒体",
                "bytes": msg_media_b,
                "human": format_bytes(msg_media_b),
                "count": msg_media_cnt,
                "color": "#ec4899",
            },
            "blog_images": {
                "name": "博客原图",
                "bytes": blog_img_b,
                "human": format_bytes(blog_img_b),
                "count": blog_img_cnt,
                "color": "#8b5cf6",
            },
            "social_media": {
                "name": "社媒媒体",
                "bytes": social_b,
                "human": format_bytes(social_b),
                "count": social_cnt,
                "color": "#3b82f6",
            },
            "live_recordings": {
                "name": "直播录像",
                "bytes": live_b,
                "human": format_bytes(live_b),
                "count": live_cnt,
                "color": "#f59e0b",
            },
            "databases": {
                "name": "SQLite 数据库",
                "bytes": db_bytes,
                "human": format_bytes(db_bytes),
                "count": db_count,
                "color": "#10b981",
            },
            "logs": {
                "name": "运行日志",
                "bytes": logs_b,
                "human": format_bytes(logs_b),
                "count": logs_cnt,
                "color": "#6b7280",
            },
        },
        "updated_at": now,
    }


def _run_background_storage_refresh(scan_started_mono: float) -> None:
    global _storage_cache, _storage_cache_mono, _storage_last_scan_started_mono, _storage_scan_seq, _storage_scanning
    try:
        res = _compute_storage_breakdown()
        with _storage_cond:
            _storage_cache = res
            _storage_cache_mono = time.monotonic()
            _storage_last_scan_started_mono = scan_started_mono
            _storage_scan_seq += 1
    except Exception:
        pass
    finally:
        with _storage_cond:
            _storage_scanning = False
            _storage_cond.notify_all()


def get_storage_breakdown(force_refresh: bool = False) -> dict:
    """计算磁盘总空间及 Message、博客、社媒、数据库与日志的分项存储占用（单飞去重 + 60s 缓存 + SWR 后台刷新）。"""
    global _storage_cache, _storage_cache_mono, _storage_last_scan_started_mono, _storage_scan_seq, _storage_scanning

    entry_mono = time.monotonic()
    with _storage_cond:
        now_mono = time.monotonic()
        if not force_refresh and _storage_cache:
            age = now_mono - _storage_cache_mono
            if age < _STORAGE_CACHE_TTL_SECONDS:
                return dict(_storage_cache)
            if age < _STORAGE_STALE_MAX_SECONDS:
                if not _storage_scanning:
                    _storage_scanning = True
                    t = threading.Thread(
                        target=_run_background_storage_refresh,
                        args=(now_mono,),
                        name="storage-bg-refresh",
                        daemon=True,
                    )
                    t.start()
                return dict(_storage_cache)

        while _storage_scanning:
            prev_seq = _storage_scan_seq
            _storage_cond.wait()
            if _storage_cache and _storage_scan_seq > prev_seq:
                if not force_refresh or _storage_last_scan_started_mono >= entry_mono:
                    return dict(_storage_cache)

        scan_started_mono = time.monotonic()
        _storage_scanning = True

    try:
        res = _compute_storage_breakdown()
    except Exception:
        with _storage_cond:
            _storage_scanning = False
            _storage_cond.notify_all()
        raise

    with _storage_cond:
        _storage_cache = res
        _storage_cache_mono = time.monotonic()
        _storage_last_scan_started_mono = scan_started_mono
        _storage_scan_seq += 1
        _storage_scanning = False
        _storage_cond.notify_all()
        return dict(res)


def clean_storage_category(category: str) -> tuple[bool, str, int]:
    """清理指定分类的存储媒体/缓存，返回 (成功, 描述信息, 清理释放的字节数)。"""
    import shutil
    from pathlib import Path

    base_dir = Path(__file__).resolve().parent.parent
    freed_bytes = 0
    deleted_files = 0

    def _remove_files_in_dir(d: Path) -> tuple[int, int]:
        nonlocal freed_bytes, deleted_files
        b_count, f_count = 0, 0
        if not d.exists() or not d.is_dir():
            return 0, 0
        for item in list(d.iterdir()):
            try:
                if item.is_file():
                    sz = item.stat().st_size
                    item.unlink()
                    b_count += sz
                    f_count += 1
                elif item.is_dir():
                    for sub in item.rglob("*"):
                        if sub.is_file():
                            try:
                                b_count += sub.stat().st_size
                                f_count += 1
                            except OSError:
                                pass
                    shutil.rmtree(item, ignore_errors=True)
            except OSError:
                pass
        freed_bytes += b_count
        deleted_files += f_count
        return b_count, f_count

    if category == "live_recordings":
        _remove_files_in_dir(base_dir / "recordings")
        _remove_files_in_dir(base_dir / "data" / "recordings")
        get_storage_breakdown(force_refresh=True)
        return True, f"已清理直播录像（共删除 {deleted_files} 个文件，释放 {format_bytes(freed_bytes)}）", freed_bytes

    elif category == "social_media":
        _remove_files_in_dir(base_dir / "data" / "social_media")
        get_storage_breakdown(force_refresh=True)
        return True, f"已清理社交媒体下载缓存（共删除 {deleted_files} 个文件，释放 {format_bytes(freed_bytes)}）", freed_bytes

    elif category == "logs":
        log_dir = base_dir / "logs"
        if log_dir.exists() and log_dir.is_dir():
            for f in log_dir.glob("*.log*"):
                if f.is_file():
                    try:
                        sz = f.stat().st_size
                        with open(f, "w", encoding="utf-8"):
                            pass
                        freed_bytes += sz
                        deleted_files += 1
                    except OSError:
                        pass
        get_storage_breakdown(force_refresh=True)
        return True, f"已截断清空运行日志（释放 {format_bytes(freed_bytes)}）", freed_bytes

    else:
        return False, f"不支持清理该分类: {category}", 0
