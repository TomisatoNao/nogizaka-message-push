"""
src/webui_modules/archive/media_filters.py — 相册与博客封面装饰性表情图标过滤工具

历史早期博客正文中常内嵌 20x20 装饰性 GIF 表情/分割线（<img> 标签），
需要保留在博客正文归档中以维持原文风味，但不得进入相册画廊、博客列表封面或随机抽图池。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import threading
from urllib.parse import unquote

_MIN_VALID_BYTES = 200
_DECORATIVE_MAX_CHECK_BYTES = 20480
_DECORATIVE_MIN_SIDE_PX = 60
_DECORATIVE_SQUARE_MAX_PX = 64
_GIF_REAL_MIN_BYTES = 20480
_GIF_REAL_MIN_SIDE_PX = 100
_DIM_CACHE_LIMIT = 50000
_LARGE_DB_POST_THRESHOLD = 200
_DECORATIVE_CACHE_FILENAME = ".gallery_decorative_cache.json"

_JPEG_SOF_MARKERS = frozenset({
    0xC0, 0xC1, 0xC2, 0xC3,
    0xC5, 0xC6, 0xC7,
    0xC9, 0xCA, 0xCB,
    0xCD, 0xCE, 0xCF,
})
_JPEG_STANDALONE_MARKERS = frozenset({0x01, 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9})

_dim_cache_lock = threading.Lock()
_dim_cache: dict[tuple[str, int, int], tuple[int, int] | None] = {}

_cache_lock = threading.Lock()
_cached_root: str = ""
_cached_post_count: int | None = None
_excluded_paths: frozenset[str] = frozenset()
_scan_in_progress: bool = False


def _default_blog_image_dir() -> Path:
    from src import blog_fetcher
    return Path(blog_fetcher.BLOG_IMAGE_DIR)


def _default_blog_db_path() -> Path:
    from src import blog_fetcher
    return Path(blog_fetcher.BLOG_DB_PATH)


def _extract_extension(value: str) -> str:
    cleaned = unquote(str(value or "").strip()).split("?", 1)[0].split("#", 1)[0]
    dot_idx = cleaned.rfind(".")
    slash_idx = max(cleaned.rfind("/"), cleaned.rfind("\\"))
    if dot_idx <= slash_idx:
        return ""
    return cleaned[dot_idx:].lower()


def _parse_header_dimensions(head: bytes) -> tuple[int, int] | None:
    if len(head) >= 10 and head[:6] in (b"GIF87a", b"GIF89a"):
        return int.from_bytes(head[6:8], "little"), int.from_bytes(head[8:10], "little")

    if len(head) >= 24 and head.startswith(b"\x89PNG\r\n\x1a\n"):
        return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")

    if len(head) >= 30 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        chunk = head[12:16]
        if chunk == b"VP8 " and head[23:26] == b"\x9d\x01\x2a":
            return (
                int.from_bytes(head[26:28], "little") & 0x3FFF,
                int.from_bytes(head[28:30], "little") & 0x3FFF,
            )
        if chunk == b"VP8L" and head[20] == 0x2F:
            bits = int.from_bytes(head[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if chunk == b"VP8X":
            return (
                int.from_bytes(head[24:27], "little") + 1,
                int.from_bytes(head[27:30], "little") + 1,
            )

    if len(head) >= 4 and head[:2] == b"\xff\xd8":
        pos = 2
        total = len(head)
        while pos < total:
            while pos < total and head[pos] != 0xFF:
                pos += 1
            while pos < total and head[pos] == 0xFF:
                pos += 1
            if pos >= total:
                break
            marker = head[pos]
            pos += 1
            if marker in _JPEG_STANDALONE_MARKERS:
                continue
            if marker == 0xDA:
                break
            if pos + 2 > total:
                break
            seg_len = int.from_bytes(head[pos:pos + 2], "big")
            if seg_len < 2 or pos + seg_len > total:
                break
            if marker in _JPEG_SOF_MARKERS and pos + 7 <= total:
                height = int.from_bytes(head[pos + 3:pos + 5], "big")
                width = int.from_bytes(head[pos + 5:pos + 7], "big")
                return width, height
            pos += seg_len

    return None


def _read_image_dimensions(path: Path, st_size: int | None = None, st_mtime_ns: int | None = None) -> tuple[int, int] | None:
    if st_size is None or st_mtime_ns is None:
        try:
            st = path.stat()
        except OSError:
            return None
        st_size = st.st_size
        st_mtime_ns = st.st_mtime_ns

    cache_key = (str(path), st_mtime_ns, st_size)
    with _dim_cache_lock:
        if cache_key in _dim_cache:
            return _dim_cache[cache_key]

    dims: tuple[int, int] | None = None
    try:
        with path.open("rb") as f:
            head = f.read(65536)
        dims = _parse_header_dimensions(head)
    except OSError:
        dims = None

    if dims is None:
        try:
            from PIL import Image, ImageFile
            ImageFile.LOAD_TRUNCATED_IMAGES = True
            with Image.open(path) as img:
                dims = (int(img.width), int(img.height))
        except Exception:
            dims = None

    with _dim_cache_lock:
        if len(_dim_cache) >= _DIM_CACHE_LIMIT:
            _dim_cache.clear()
        _dim_cache[cache_key] = dims
    return dims


def resolve_blog_local_path(img_val: object, paths_raw: object = None, idx: object = None) -> str:
    """从博客配图列表及本地路径数组中解析对应下标的规范化相对路径。"""
    if paths_raw and idx is not None:
        idx_str = str(idx).strip()
        if idx_str.isdigit():
            idx_int = int(idx_str)
            paths = paths_raw
            if isinstance(paths_raw, str):
                try:
                    paths = json.loads(paths_raw)
                except (TypeError, ValueError):
                    paths = None
            if isinstance(paths, list) and 0 <= idx_int < len(paths) and paths[idx_int]:
                return str(paths[idx_int]).replace("\\", "/").lstrip("/")

    val = str(img_val or "").strip()
    if val and not val.startswith(("http://", "https://", "/")):
        return val.replace("\\", "/").lstrip("/")
    return ""


def is_gallery_blog_image(
    img_val: object,
    local_path: str = "",
    blog_image_dir: Path | None = None,
) -> bool:
    """判断博客图片是否属于真实摄影配图，排除装饰性表情包与分割线图标。"""
    val = str(img_val or "").strip()
    rel = str(local_path or "").replace("\\", "/").lstrip("/")
    if not val and not rel:
        return False

    if "_pre/blog" in val or "img.nogizaka46.com" in val:
        return False
    if rel and ("_pre/blog" in rel or "img.nogizaka46.com" in rel):
        return False

    if not rel and val and not val.startswith(("http://", "https://", "/")):
        rel = val.replace("\\", "/").lstrip("/")

    ext = _extract_extension(rel or val)
    is_gif = ext == ".gif"

    if rel:
        root_dir = Path(blog_image_dir) if blog_image_dir is not None else _default_blog_image_dir()
        full_p = root_dir / rel
        if full_p.is_file():
            try:
                st = full_p.stat()
            except OSError:
                return False
            sz = st.st_size
            if sz <= _MIN_VALID_BYTES:
                return False
            if is_gif:
                if sz <= _GIF_REAL_MIN_BYTES:
                    return False
                dims = _read_image_dimensions(full_p, st_size=sz, st_mtime_ns=st.st_mtime_ns)
                return bool(dims and min(dims) > _GIF_REAL_MIN_SIDE_PX)
            if sz < _DECORATIVE_MAX_CHECK_BYTES:
                dims = _read_image_dimensions(full_p, st_size=sz, st_mtime_ns=st.st_mtime_ns)
                if dims:
                    w, h = dims
                    if w <= 0 or h <= 0:
                        return False
                    if min(w, h) <= _DECORATIVE_MIN_SIDE_PX:
                        return False
                    if w <= _DECORATIVE_SQUARE_MAX_PX and h <= _DECORATIVE_SQUARE_MAX_PX:
                        return False
            return True

    return not is_gif


def pick_blog_cover(
    paths: list,
    images: list,
    blog_image_dir: Path | None = None,
) -> tuple[str, str, int]:
    """为博客列表挑选第一张非表情符号的真实配图作为封面，并统计有效配图数量。"""
    paths_list = paths if isinstance(paths, list) else []
    images_list = images if isinstance(images, list) else []
    total_slots = max(len(paths_list), len(images_list))
    first_path = ""
    first_image = ""
    valid_count = 0

    for idx in range(total_slots):
        raw_p = paths_list[idx] if idx < len(paths_list) and paths_list[idx] else ""
        raw_u = images_list[idx] if idx < len(images_list) and images_list[idx] else ""
        clean_p = str(raw_p).replace("\\", "/").lstrip("/") if raw_p else ""
        clean_u = str(raw_u).strip() if raw_u else ""
        if not clean_p and not clean_u:
            continue
        if not is_gallery_blog_image(clean_u or clean_p, local_path=clean_p, blog_image_dir=blog_image_dir):
            continue
        valid_count += 1
        if not first_path and not first_image:
            first_path = clean_p
            first_image = clean_u

    return first_path, first_image, valid_count


def _decorative_cache_path(root_dir: Path) -> Path:
    return root_dir / _DECORATIVE_CACHE_FILENAME


def _load_decorative_cache(root_dir: Path) -> tuple[int | None, frozenset[str]]:
    cache_path = _decorative_cache_path(root_dir)
    if not cache_path.is_file():
        return None, frozenset()
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return None, frozenset()
        raw_count = payload.get("post_count")
        post_count = int(raw_count) if raw_count is not None else None
        excluded_raw = payload.get("excluded_paths") or []
        if not isinstance(excluded_raw, list):
            excluded_raw = []
        excluded = frozenset(
            str(item).replace("\\", "/").lstrip("/")
            for item in excluded_raw
            if item
        )
        return post_count, excluded
    except (OSError, ValueError, TypeError):
        return None, frozenset()


def _save_decorative_cache(root_dir: Path, post_count: int, excluded: frozenset[str]) -> None:
    cache_path = _decorative_cache_path(root_dir)
    root_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = cache_path.with_name(f".{_DECORATIVE_CACHE_FILENAME}.tmp.{os.getpid()}.{threading.get_ident()}")
    payload = {
        "version": 1,
        "post_count": int(post_count),
        "excluded_paths": sorted(excluded),
    }
    try:
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, cache_path)
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass


def _invalidate_gallery_caches() -> None:
    try:
        from src.webui_modules.archive import gallery as _gm
        _gm._gallery_members_cache = None
        _gm._gallery_years_cache.clear()
        _gm._gallery_total_cache.clear()
        _gm._blog_stats_index = None
    except Exception:
        pass
    try:
        from src import archive_query as _aq
        _aq._random_photo_counts_cache.clear()
    except Exception:
        pass


def _scan_decorative_paths(root_dir: Path, blog_db_path: Path | None = None) -> tuple[int, frozenset[str]]:
    db_path = Path(blog_db_path) if blog_db_path is not None else _default_blog_db_path()
    conn: sqlite3.Connection | None = None
    try:
        if db_path.is_file():
            try:
                conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=15.0)
            except sqlite3.Error:
                conn = sqlite3.connect(str(db_path), timeout=15.0)
        else:
            conn = sqlite3.connect(str(db_path), timeout=15.0)

        post_count_row = conn.execute("SELECT COUNT(*) FROM blog_posts").fetchone()
        post_count = int(post_count_row[0] if post_count_row else 0)
        rows = conn.execute(
            "SELECT image_paths_json FROM blog_posts "
            "WHERE image_paths_json IS NOT NULL AND image_paths_json != '' AND image_paths_json != '[]'"
        ).fetchall()
    finally:
        if conn is not None:
            conn.close()

    excluded: set[str] = set()
    for (raw_paths,) in rows:
        try:
            paths = json.loads(raw_paths)
        except (TypeError, ValueError):
            continue
        if not isinstance(paths, list):
            continue
        for item in paths:
            if not item:
                continue
            rel = str(item).replace("\\", "/").lstrip("/")
            if not rel or _extract_extension(rel) == ".gif":
                continue
            if not is_gallery_blog_image(rel, local_path=rel, blog_image_dir=root_dir):
                excluded.add(rel)
    return post_count, frozenset(excluded)


def _update_decorative_cache_state(root_dir: Path, post_count: int, excluded: frozenset[str]) -> bool:
    global _cached_root, _cached_post_count, _excluded_paths
    with _cache_lock:
        changed = (_excluded_paths != excluded)
        _cached_root = str(root_dir)
        _cached_post_count = int(post_count)
        _excluded_paths = excluded
        return changed


def rebuild_decorative_cache_sync(
    blog_image_dir: Path | None = None,
    blog_db_path: Path | None = None,
) -> int:
    """同步扫描并刷新非 GIF 装饰性图标持久化缓存，返回排除路径数量。"""
    root_dir = Path(blog_image_dir) if blog_image_dir is not None else _default_blog_image_dir()
    post_count, excluded = _scan_decorative_paths(root_dir, blog_db_path=blog_db_path)
    _save_decorative_cache(root_dir, post_count, excluded)
    if _update_decorative_cache_state(root_dir, post_count, excluded):
        _invalidate_gallery_caches()
    return len(excluded)


def _schedule_decorative_scan(root_dir: Path) -> None:
    def _worker() -> None:
        global _scan_in_progress
        try:
            post_count, excluded = _scan_decorative_paths(root_dir)
            _save_decorative_cache(root_dir, post_count, excluded)
            if _update_decorative_cache_state(root_dir, post_count, excluded):
                _invalidate_gallery_caches()
        except Exception:
            pass
        finally:
            with _cache_lock:
                _scan_in_progress = False

    thread = threading.Thread(target=_worker, name="gallery-decorative-scan", daemon=True)
    thread.start()


def _get_excluded_paths_snapshot(root_dir: Path, post_count: int) -> frozenset[str]:
    global _cached_root, _cached_post_count, _excluded_paths, _scan_in_progress
    root_str = str(root_dir)
    need_scan = False
    with _cache_lock:
        if _cached_root != root_str:
            loaded_count, loaded_excluded = _load_decorative_cache(root_dir)
            _cached_root = root_str
            _cached_post_count = loaded_count
            _excluded_paths = loaded_excluded
        if not _scan_in_progress and _cached_post_count != post_count:
            _scan_in_progress = True
            need_scan = True
        snapshot = _excluded_paths

    if need_scan:
        _schedule_decorative_scan(root_dir)
    return snapshot


def ensure_blog_gallery_sql_filter(
    conn: sqlite3.Connection | object,
    blog_image_dir: Path | None = None,
) -> bool:
    """在 SQLite 连接上注册确定性函数 is_gallery_blog_media，供画廊与统计 SQL 直接过滤表情图标。"""
    create_fn = getattr(conn, "create_function", None)
    if not callable(create_fn):
        return False

    post_count = 0
    execute_fn = getattr(conn, "execute", None)
    if callable(execute_fn):
        try:
            row = execute_fn("SELECT COUNT(*) FROM blog_posts").fetchone()
            post_count = int(row[0] if row else 0)
        except Exception:
            post_count = 0

    if post_count <= _LARGE_DB_POST_THRESHOLD:
        def _sql_is_gallery_blog_media(img_val: object, paths_json: object, idx: object) -> int:
            local_path = resolve_blog_local_path(img_val, paths_json, idx)
            return 1 if is_gallery_blog_image(img_val, local_path=local_path, blog_image_dir=blog_image_dir) else 0
    else:
        root_dir = Path(blog_image_dir) if blog_image_dir is not None else _default_blog_image_dir()
        excluded = _get_excluded_paths_snapshot(root_dir, post_count)

        def _sql_is_gallery_blog_media(img_val: object, paths_json: object, idx: object) -> int:
            val = str(img_val or "").strip()
            if not val:
                return 0
            if "_pre/blog" in val or "img.nogizaka46.com" in val:
                return 0
            lower_val = val.lower()
            if lower_val.endswith(".gif") or ".gif?" in lower_val or ".gif#" in lower_val:
                return 0
            if not val.startswith(("http://", "https://", "/")):
                rel = val.replace("\\", "/").lstrip("/")
                return 0 if rel in excluded else 1
            if paths_json and (".gif" in str(paths_json).lower() or excluded):
                rel = resolve_blog_local_path(val, paths_json, idx)
                if rel:
                    if rel.lower().endswith(".gif") or rel in excluded:
                        return 0
            return 1

    try:
        create_fn("is_gallery_blog_media", 3, _sql_is_gallery_blog_media, deterministic=True)
        return True
    except TypeError:
        try:
            create_fn("is_gallery_blog_media", 3, _sql_is_gallery_blog_media)
            return True
        except Exception:
            return False
    except Exception:
        return False
