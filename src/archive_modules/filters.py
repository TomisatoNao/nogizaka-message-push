"""Pure archive data and decorative image filters (no WebUI layer dependencies)."""

from __future__ import annotations

import json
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

_JPEG_SOF_MARKERS = frozenset({
    0xC0, 0xC1, 0xC2, 0xC3,
    0xC5, 0xC6, 0xC7,
    0xC9, 0xCA, 0xCB,
    0xCD, 0xCE, 0xCF,
})
_JPEG_STANDALONE_MARKERS = frozenset({0x01, 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9})

_dim_cache_lock = threading.Lock()
_dim_cache: dict[tuple[str, int, int], tuple[int, int] | None] = {}


def _default_blog_image_dir() -> Path:
    from src import blog_fetcher

    return Path(blog_fetcher.BLOG_IMAGE_DIR)


def get_matching_blog_authors(blog_db: sqlite3.Connection, member: str) -> list[str]:
    """根据输入的成员名或目录名，从 blog_posts 中高效匹配真实存储的 author 列表。

    通过内存归一化匹配，避免在 SQL WHERE 子句中使用 REPLACE(...) 函数导致索引失效。
    无状态直查（依靠 author 索引仅需 ~1ms），杜绝多环境及单元测试中的内存地址复用污染。
    """
    if not member or not blog_db:
        return []

    try:
        rows = blog_db.execute(
            "SELECT DISTINCT author FROM blog_posts WHERE author IS NOT NULL AND author != ''"
        ).fetchall()
        all_authors = [str(r[0]) for r in rows if r[0]]
    except Exception:
        all_authors = []

    norm_target = member.replace(" ", "").replace("　", "").replace("_", "").lower()
    return [
        a
        for a in all_authors
        if a.replace(" ", "").replace("　", "").replace("_", "").lower() == norm_target
    ]


_get_matching_blog_authors = get_matching_blog_authors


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
