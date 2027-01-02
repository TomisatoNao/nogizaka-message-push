"""
src/webui_modules/archive/gallery.py — 纯享美图画廊服务
"""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import os
from pathlib import Path
import time as _time
import threading
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs

from src import archive as _archive
from src.webui_modules.archive.common import _blog_media_url, _send_json_resp
from src.webui_modules.archive.media_filters import (
    ensure_blog_gallery_sql_filter,
    is_gallery_blog_image,
    resolve_blog_local_path,
)


_GALLERY_JST = timezone(timedelta(hours=9))
# Fixed stripes bound memory even when many filter combinations are requested.
_gallery_statistics_locks = [threading.RLock() for _ in range(64)]


def _gallery_timestamp_value(value: object, source: str = "") -> float:
    """将博客/消息的发布时间统一转换成可比较的时间值。

    博客归档使用不带时区的 JST 字符串，Message 归档通常使用带 ``Z`` 的
    UTC 字符串。直接按字符串排序会在格式混用或带偏移量时产生错序，因而
    先解析成同一时间轴；无法解析的旧数据统一排在有效时间之后/之前由
    ``order`` 决定，但仍会通过稳定 tie-break 保持确定顺序。
    """
    text = str(value or "").strip()
    if not text:
        return float("-inf")

    normalized = text.replace("/", "-").replace("T", " ", 1)
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"

    try:
        parsed = datetime.fromisoformat(normalized)
    except (TypeError, ValueError):
        return float("-inf")

    if parsed.tzinfo is None:
        # blog_posts.date 是站点本地（JST）时间；旧 Message 时间沿用
        # archive.parse_jst_datetime 的兼容约定解释为 UTC。
        parsed = parsed.replace(tzinfo=timezone.utc if source == "message" else _GALLERY_JST)
    try:
        return parsed.astimezone(timezone.utc).timestamp()
    except (OverflowError, ValueError, OSError):
        return float("-inf")


def _gallery_tie_key(item: dict) -> tuple[str, str, int]:
    """为相同发布时间提供稳定顺序，并保持博客多图的原始顺序。"""
    source = str(item.get("source") or "")
    identity = str(item.get("blog_id") or item.get("id") or "")
    media_index = 0
    if source == "blog":
        raw_id = str(item.get("id") or "")
        suffix = raw_id.rsplit("_", 1)[-1]
        if suffix.isdigit():
            media_index = int(suffix)
    return source, identity, media_index


def handle_gallery(handler, sub: str, guard_fn, read_body_json_fn) -> bool:
    """处理相册画廊子路由，命中返回 True，未命中返回 False。"""
    if sub not in {"gallery", "gallery_members", "gallery_years"}:
        return False

    if not guard_fn(need_admin=False):
        return True

    if sub == "gallery_members":
        data = get_gallery_members()
        _send_json_resp(handler, data)
        return True

    if sub == "gallery_years":
        qs = parse_qs(handler.path.partition("?")[2])
        raw_m = (qs.get("member") or [""])[0]
        member = _archive.member_dir_name(raw_m) if raw_m else ""
        source = (qs.get("source") or ["all"])[0].lower().strip()
        if source not in {"all", "message", "blog"}:
            source = "all"
        data = get_gallery_years(member=member, source=source)
        _send_json_resp(handler, data)
        return True

    qs = parse_qs(handler.path.partition("?")[2])

    def qp(key: str, default: str = "") -> str:
        return (qs.get(key) or [default])[0]

    raw_m = qp("member")
    member = _archive.member_dir_name(raw_m) if raw_m else ""
    source = qp("source", "all").lower().strip()
    if source not in {"all", "message", "blog"}:
        source = "all"

    order = qp("order", "desc").lower().strip()
    if order not in {"asc", "desc"}:
        order = "desc"

    try:
        page = max(1, min(500, int(qp("page", "1"))))
    except (ValueError, TypeError):
        page = 1

    try:
        per_page = max(1, min(100, int(qp("per_page", "20"))))
    except (ValueError, TypeError):
        per_page = 20

    year = None
    if qp("year"):
        try:
            year = int(qp("year"))
        except (ValueError, TypeError):
            pass

    month = None
    if qp("month"):
        try:
            month = int(qp("month"))
        except (ValueError, TypeError):
            pass

    # 1. 仅查博客图片
    if source == "blog":
        data = _attach_gallery_thumb_urls(
            _get_blog_gallery(member=member, page=page, per_page=per_page, year=year, month=month, order=order)
        )
        _send_json_resp(handler, data)
        return True

    # 2. 仅查 Message 图片
    if source == "message":
        res = _attach_gallery_thumb_urls(
            _archive.get_gallery_photos(
                member_dir=member,
                source=source,
                page=page,
                per_page=per_page,
                year=year,
                month=month,
                order=order,
            )
        )
        _send_json_resp(handler, res)
        return True

    # 3. all 模式：使用统一聚合全局分页，彻底杜绝跨页漏图与乱序
    data = _attach_gallery_thumb_urls(
        _get_combined_gallery(member=member, page=page, per_page=per_page, year=year, month=month, order=order)
    )
    _send_json_resp(handler, data)
    return True


def _attach_gallery_thumb_urls(payload: dict) -> dict:
    """为相册列表中的本地媒体补充轻量 WebP 缩略图地址（thumb_url），保留原图 url 供灯箱查看。"""
    photos = payload.get("photos")
    if isinstance(photos, list):
        for item in photos:
            if not isinstance(item, dict) or item.get("thumb_url"):
                continue
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            if url.startswith("/api/archive/"):
                sep = "&" if "?" in url else "?"
                item["thumb_url"] = url if "thumb=" in url else f"{url}{sep}thumb=1"
            else:
                item["thumb_url"] = url
    return payload


_GALLERY_CACHE_MAX = 512


class _BoundedCache(OrderedDict):
    """有界 LRU dict，防止未校验查询参数导致内存无限增长。"""

    def __init__(self, maxsize: int = _GALLERY_CACHE_MAX) -> None:
        super().__init__()
        self._maxsize = maxsize

    def __setitem__(self, key, value) -> None:
        super().__setitem__(key, value)
        self.move_to_end(key)
        while len(self) > self._maxsize:
            self.popitem(last=False)


_gallery_total_cache: dict[tuple, tuple[float, int]] = _BoundedCache()
_GALLERY_TOTAL_CACHE_TTL = 300.0
_blog_count_cache = _gallery_total_cache
_BLOG_COUNT_CACHE_TTL = _GALLERY_TOTAL_CACHE_TTL


def _get_gallery_total_count(
    source: str = "all",
    member: str = "",
    year: int | None = None,
    month: int | None = None,
) -> int:
    """快速获取或按需查询画廊总图片数，配合缓存实现 0 毫秒秒开。"""
    cache_key = (source, member, year, month)
    now = _time.monotonic()
    cached = _gallery_total_cache.get(cache_key)
    if cached and (now - cached[0]) < _GALLERY_TOTAL_CACHE_TTL:
        return cached[1]

    # 优先尝试从 _gallery_years_cache 获取
    years_cached = _gallery_years_cache.get((member, source))
    if years_cached and (now - years_cached[0]) < _GALLERY_YEARS_CACHE_TTL:
        y_data = years_cached[1]
        if year is None and month is None:
            tot = y_data.get("total", 0)
            _gallery_total_cache[cache_key] = (now, tot)
            return tot
        if year is not None and month is None:
            for item in y_data.get("years", []):
                if item.get("year") == year:
                    tot = item.get("count", 0)
                    _gallery_total_cache[cache_key] = (now, tot)
                    return tot

    # 未命中时，如果 month 为 None，直接调用一次 get_gallery_years 填充全局缓存
    if month is None:
        y_res = get_gallery_years(member=member, source=source)
        if year is None:
            return y_res.get("total", 0)
        for item in y_res.get("years", []):
            if item.get("year") == year:
                return item.get("count", 0)
        return 0

    # 指定了年月（month 不为 None），针对性执行极少量月份的轻量计数（通常 < 5ms）
    total = 0
    if source in {"all", "message"}:
        conn = _archive.init_db()
        if conn:
            m_where = ["type IN ('picture', 'image')", "local_file IS NOT NULL", "local_file != ''"]
            m_params: list[object] = []
            if member:
                m_where.append("member_dir = ?")
                m_params.append(member)
            if year:
                m_where.append("year = ?")
                m_params.append(int(year))
            if month:
                m_where.append("month = ?")
                m_params.append(int(month))
            try:
                c = conn.execute(f"SELECT COUNT(*) FROM messages WHERE {' AND '.join(m_where)};", m_params).fetchone()[0]
                total += c
            except Exception:
                pass

    if source in {"all", "blog"}:
        try:
            from src.webui_modules.archive_handlers import get_blog_db
            blog_db = get_blog_db()
            if blog_db:
                from src.webui_modules.archive.common import _blog_table_columns, _get_matching_blog_authors
                b_cols = _blog_table_columns(blog_db)
                img_where, json_target = _get_blog_image_expr(b_cols)
                has_media_udf = ensure_blog_gallery_sql_filter(blog_db)
                paths_expr = "p.image_paths_json" if "image_paths_json" in b_cols else "NULL"
                b_where = [
                    img_where,
                    "j.value IS NOT NULL",
                    "j.value != ''",
                    "j.value NOT LIKE '%_pre/blog%'",
                    "j.value NOT LIKE '%img.nogizaka46.com%'",
                    _get_blog_gallery_media_filter(has_media_udf, paths_expr),
                    _get_blog_image_body_filter(b_cols),
                ]
                b_params: list[object] = []
                if member:
                    matched_authors = _get_matching_blog_authors(blog_db, member)
                    if not matched_authors:
                        return total
                    placeholders = ", ".join(["?"] * len(matched_authors))
                    b_where.append(f"p.author IN ({placeholders})")
                    b_params.extend(matched_authors)
                if year:
                    b_where.append("substr(p.date, 1, 4) = ?")
                    b_params.append(f"{year:04d}")
                if month and year:
                    b_where.append("substr(p.date, 1, 7) = ?")
                    b_params.append(f"{year:04d}-{month:02d}")
                c = blog_db.execute(
                    f"SELECT COUNT(*) FROM blog_posts p, json_each({json_target}) j WHERE {' AND '.join(b_where)};",
                    b_params,
                ).fetchone()[0]
                total += c
        except Exception:
            pass

    _gallery_total_cache[cache_key] = (now, total)
    return total


def _get_blog_image_expr(cols: set[str]) -> tuple[str, str]:
    """返回用于匹配包含图片的 WHERE 子句与 json_each 解构表达式。"""
    has_images = "images_json" in cols
    has_paths = "image_paths_json" in cols

    if has_images and has_paths:
        where_expr = (
            "((p.images_json IS NOT NULL AND p.images_json != '[]' AND p.images_json != '') OR "
            "(p.image_paths_json IS NOT NULL AND p.image_paths_json != '[]' AND p.image_paths_json != ''))"
        )
        json_target = (
            "CASE WHEN (p.images_json IS NOT NULL AND p.images_json != '[]' AND p.images_json != '') "
            "THEN p.images_json ELSE p.image_paths_json END"
        )
    elif has_images:
        where_expr = "p.images_json IS NOT NULL AND p.images_json != '[]' AND p.images_json != ''"
        json_target = "p.images_json"
    else:
        where_expr = "p.image_paths_json IS NOT NULL AND p.image_paths_json != '[]' AND p.image_paths_json != ''"
        json_target = "p.image_paths_json"

    return where_expr, json_target


def _get_blog_image_body_filter(cols: set[str], image_value: str = "j.value") -> str:
    """仅校验日向坂图片是否属于对应正文，过滤已知历史错配图片。"""
    if "images_json" not in cols or "body_html" not in cols:
        return "1 = 1"

    body_html = "COALESCE(p.body_html, '')"
    normalized_body = (
        f"replace(replace(replace(lower({body_html}), '&amp;', '&'), 'https://', '//'), 'http://', '//')"
    )
    normalized_image = (
        f"replace(replace(replace(lower(CAST({image_value} AS TEXT)), '&amp;', '&'), 'https://', '//'), 'http://', '//')"
    )
    body_match = f"instr({normalized_body}, {normalized_image}) > 0"
    has_article_images = f"instr(lower({body_html}), '<img') > 0"
    is_hinata = "lower(COALESCE(p.group_key, '')) IN ('hinatazaka', 'hinatazaka46')"
    allow_local_path_fallback = "(p.images_json IS NULL OR trim(p.images_json) = '' OR p.images_json = '[]')"
    return (
        f"(NOT ({is_hinata}) OR {allow_local_path_fallback} OR {body_html} = '' "
        f"OR NOT ({has_article_images}) OR {body_match})"
    )


def _get_blog_gallery_media_filter(has_udf: bool, paths_expr: str = "NULL") -> str:
    """生成过滤博客装饰性表情包的 SQL 谓词；不支持自定义函数时退化为 GIF 后缀过滤。"""
    if has_udf:
        return f"is_gallery_blog_media(j.value, {paths_expr}, j.key) = 1"
    return (
        "lower(CAST(j.value AS TEXT)) NOT LIKE '%.gif' "
        "AND lower(CAST(j.value AS TEXT)) NOT LIKE '%.gif?%'"
    )


def _blog_count_source(cols: set[str], where: str) -> tuple[str, str]:
    """Normalize each article once, not once per expanded photo.

    MATERIALIZED is an optimization fence on SQLite >= 3.35. Callers retain
    their per-article Python fallback for older SQLite versions.
    """
    _, target = _get_blog_image_expr(cols)
    paths_select = "p.image_paths_json" if "image_paths_json" in cols else "NULL"
    if "images_json" in cols and "body_html" in cols:
        body = "COALESCE(p.body_html, '')"
        bypass = (
            "(lower(COALESCE(p.group_key, '')) NOT IN ('hinatazaka', 'hinatazaka46') "
            "OR p.images_json IS NULL OR trim(p.images_json) = '' OR p.images_json = '[]' "
            f"OR {body} = '' OR instr(lower({body}), '<img') = 0)"
        )
        normalized = (
            f"replace(replace(replace(lower({body}), '&amp;', '&'), 'https://', '//'), 'http://', '//')"
        )
        image = (
            "replace(replace(replace(lower(CAST(j.value AS TEXT)), '&amp;', '&'), "
            "'https://', '//'), 'http://', '//')"
        )
        body_filter = f"(p.body_bypass OR instr(p.body_normalized, {image}) > 0)"
    else:
        bypass, normalized, body_filter = "1", "''", "1 = 1"
    cte = f"""WITH gallery_posts AS MATERIALIZED (
        SELECT p.group_key, p.author, p.date, {target} AS gallery_images,
               {paths_select} AS gallery_paths,
               {bypass} AS body_bypass,
               CASE WHEN {bypass} THEN '' ELSE {normalized} END AS body_normalized
        FROM blog_posts p WHERE {where}
    ) """
    return cte, body_filter


def _filter_blog_images_by_body(images: list, body_html: str, group_key: str = "") -> list:
    """供不支持 json_each 的 SQLite 降级查询执行相同的正文关联校验。"""
    if str(group_key or "").strip().lower() not in {"hinatazaka", "hinatazaka46"}:
        return images
    body = (
        str(body_html or "").replace("&amp;", "&").lower()
        .replace("https://", "//").replace("http://", "//")
    )
    if "<img" not in body:
        return images

    def _normalize(value: object) -> str:
        return (
            str(value or "").strip().replace("&amp;", "&").lower()
            .replace("https://", "//").replace("http://", "//")
        )

    def _matches_body(image: object) -> bool:
        normalized = _normalize(image)
        return bool(normalized and normalized in body)

    return [image for image in images if image and _matches_body(image)]


def _stream_blog_gallery_photos(
    blog_db,
    *,
    member: str = "",
    year: int | None = None,
    month: int | None = None,
    order: str = "desc",
    offset: int = 0,
    limit: int = 20,
) -> list[dict]:
    """按日期索引顺序流式扫描 blog_posts，避免 json_each 全表扫描与临时表排序。"""
    from src.blog_fetcher import BLOG_IMAGE_DIR
    from src.webui_modules.archive.common import _blog_table_columns

    cols = _blog_table_columns(blog_db)
    img_where, _ = _get_blog_image_expr(cols)
    where = [img_where]
    params: list[object] = []

    if member:
        from src.webui_modules.archive.common import _get_matching_blog_authors
        matched_authors = _get_matching_blog_authors(blog_db, member)
        if not matched_authors:
            return []
        placeholders = ", ".join(["?"] * len(matched_authors))
        where.append(f"p.author IN ({placeholders})")
        params.extend(matched_authors)
    if year and month:
        ym = f"{year:04d}-{month:02d}"
        where.append("p.date >= ? AND p.date < ?")
        next_y, next_m = (year + 1, 1) if month == 12 else (year, month + 1)
        params.extend([f"{ym}-01", f"{next_y:04d}-{next_m:02d}-01"])
    elif year:
        where.append("p.date >= ? AND p.date < ?")
        params.extend([f"{year:04d}-01-01", f"{year + 1:04d}-01-01"])

    has_images = "images_json" in cols
    has_paths = "image_paths_json" in cols
    has_body = "body_html" in cols
    images_col = "p.images_json" if has_images else "NULL"
    paths_col = "p.image_paths_json" if has_paths else "NULL"
    body_col = "p.body_html" if has_body else "NULL"

    where_str = " AND ".join(where)
    order_dir = "ASC" if str(order).lower() == "asc" else "DESC"
    # 仅按 p.date 排序可直接命中 idx_blog_date / idx_blog_author_date，无需全表扫和临时表排序
    post_sql = f"""
        SELECT p.id, p.group_key, p.author, p.title, p.date, {images_col}, {paths_col}, {body_col}
        FROM blog_posts p
        WHERE {where_str}
        ORDER BY p.date {order_dir}
        LIMIT ? OFFSET ?;
    """

    photos: list[dict] = []
    skipped = 0
    post_offset = 0
    post_batch_size = max(40, min(120, (limit + offset) // 2 + 20))

    while len(photos) < limit:
        post_rows = blog_db.execute(post_sql, params + [post_batch_size, post_offset]).fetchall()
        if not post_rows:
            break
        for r in post_rows:
            post_id, g_key, author, title, raw_dt, imgs_raw, paths_raw, body_html = r
            dt = raw_dt or ""

            use_imgs_json = bool(imgs_raw and str(imgs_raw).strip() not in ("", "[]"))
            target_raw = imgs_raw if use_imgs_json else paths_raw
            if not target_raw:
                continue
            try:
                items = json.loads(target_raw) if isinstance(target_raw, str) else target_raw
            except (TypeError, ValueError):
                continue
            if not isinstance(items, list) or not items:
                continue

            # 仅对日向坂且使用 images_json 的文章做正文匹配过滤（与原 SQL 规则完全一致）
            norm_body = ""
            need_body_check = False
            if use_imgs_json and str(g_key or "").lower() in ("hinatazaka", "hinatazaka46") and body_html:
                low_body = str(body_html).lower()
                if "<img" in low_body:
                    need_body_check = True
                    norm_body = low_body.replace("&amp;", "&").replace("https://", "//").replace("http://", "//")

            for idx, img_val in enumerate(items):
                if not img_val:
                    continue
                val_str = str(img_val).strip()
                if not val_str or "_pre/blog" in val_str or "img.nogizaka46.com" in val_str:
                    continue
                if need_body_check:
                    norm_img = val_str.lower().replace("&amp;", "&").replace("https://", "//").replace("http://", "//")
                    if norm_img not in norm_body:
                        continue

                clean_local = resolve_blog_local_path(val_str, paths_raw, idx)
                if not is_gallery_blog_image(val_str, local_path=clean_local, blog_image_dir=BLOG_IMAGE_DIR):
                    continue

                url = _blog_media_url(clean_local) if clean_local else ""
                if not url:
                    if val_str.startswith(("http://", "https://")):
                        url = val_str
                    elif val_str.startswith("/"):
                        base = (
                            "https://www.nogizaka46.com"
                            if g_key == "nogizaka"
                            else "https://sakurazaka46.com"
                            if g_key == "sakurazaka"
                            else "https://www.hinatazaka46.com"
                        )
                        url = base + val_str
                    else:
                        url = _blog_media_url(val_str.replace("\\", "/"))
                if not url:
                    continue

                if skipped < offset:
                    skipped += 1
                    continue

                photos.append({
                    "id": f"blog_{post_id}_{idx}",
                    "blog_id": str(post_id),
                    "source": "blog",
                    "group_key": g_key,
                    "member_name": author,
                    "member_dir": _archive.member_dir_name(author),
                    "published_at": dt,
                    "text": title,
                    "url": url,
                    "local_file": clean_local or (val_str if not val_str.startswith("http") else ""),
                    "year": int(dt[:4]) if len(dt) >= 4 and dt[:4].isdigit() else None,
                    "month": int(dt[5:7]) if len(dt) >= 7 and dt[5:7].isdigit() else None,
                })
                if len(photos) >= limit:
                    return photos

        post_offset += len(post_rows)
        if len(post_rows) < post_batch_size:
            break

    return photos


def _get_blog_gallery(
    member: str = "",
    page: int = 1,
    per_page: int = 20,
    year: int | None = None,
    month: int | None = None,
    order: str = "desc",
) -> dict:
    """从 blog.db 检索博客配图（按日期索引流式分页，极速毫秒响应）。"""
    try:
        from src.webui_modules.archive_handlers import get_blog_db
        blog_db = get_blog_db()
        if not blog_db:
            return {"ok": True, "total": 0, "photos": [], "page": page, "per_page": per_page, "has_more": False}

        total_photos = _get_gallery_total_count(source="blog", member=member, year=year, month=month)
        offset = (page - 1) * per_page
        photos = _stream_blog_gallery_photos(
            blog_db,
            member=member,
            year=year,
            month=month,
            order=order,
            offset=offset,
            limit=per_page,
        )
        total_pages = (total_photos + per_page - 1) // per_page if total_photos > 0 else 1
        return {
            "ok": True,
            "source": "blog",
            "member": member,
            "page": page,
            "per_page": per_page,
            "total": total_photos,
            "total_pages": total_pages,
            "has_more": bool(len(photos) == per_page and page < total_pages),
            "photos": photos,
        }
    except Exception as exc:
        return {"ok": False, "errors": [f"博客相册暂时不可用: {exc}"], "photos": [], "total": 0}


def _fetch_message_gallery_photos(
    member: str = "",
    limit: int = 20,
    year: int | None = None,
    month: int | None = None,
    order: str = "desc",
) -> list[dict]:
    """按时间排序从 messages 归档表中提取指定数量的照片记录。"""
    conn = _archive.init_db()
    if not conn:
        return []

    root = _archive.archive_root()
    order_dir = "ASC" if str(order).lower() == "asc" else "DESC"

    where_clauses = ["type IN ('picture', 'image')", "local_file IS NOT NULL", "local_file != ''"]
    params: list[object] = []
    if member:
        where_clauses.append("member_dir = ?")
        params.append(member)
    if year:
        where_clauses.append("year = ?")
        params.append(int(year))
    if month:
        where_clauses.append("month = ?")
        params.append(int(month))

    where_str = " AND ".join(where_clauses)
    select_sql = f"""
        SELECT id, member_name, member_dir, published_at, updated_at, text, translation, local_file, year, month, raw_json
        FROM messages
        WHERE {where_str}
        ORDER BY COALESCE(published_at, updated_at) {order_dir}, id {order_dir}
        LIMIT ? OFFSET ?;
    """

    photos = []
    fetch_limit = max(limit, 20)
    fetch_offset = 0

    while len(photos) < limit:
        batch_rows = conn.execute(select_sql, params + [fetch_limit, fetch_offset]).fetchall()
        if not batch_rows:
            break
        for r in batch_rows:
            m_dir = r[2]
            rel = str(r[7] or "").replace("\\", "/")
            full = root / m_dir / rel
            if not full.is_file():
                continue
            rj = {}
            if r[10]:
                try:
                    rj = json.loads(r[10])
                except (ValueError, TypeError):
                    pass
            pub = str(r[3] or r[4] or "")
            photos.append({
                "id": str(r[0]),
                "source": "message",
                "member_name": str(r[1]),
                "member_dir": m_dir,
                "published_at": pub,
                "text": str(r[5] or "").strip(),
                "translation": str(r[6] or "").strip(),
                "local_file": rel,
                "url": f"/api/archive/media/{m_dir}/{rel}",
                "w": rj.get("thumbnail_width"),
                "h": rj.get("thumbnail_height"),
                "year": r[8],
                "month": r[9],
            })
            if len(photos) >= limit:
                break
        fetch_offset += len(batch_rows)
        if len(batch_rows) < fetch_limit:
            break

    return photos


def _fetch_blog_gallery_photos(
    member: str = "",
    limit: int = 20,
    year: int | None = None,
    month: int | None = None,
    order: str = "desc",
) -> list[dict]:
    """按日期索引顺序从 blog.db 中流式提取指定数量的博客配图记录。"""
    try:
        from src.webui_modules.archive_handlers import get_blog_db
        blog_db = get_blog_db()
    except Exception:
        blog_db = None
    if not blog_db:
        return []
    try:
        return _stream_blog_gallery_photos(
            blog_db,
            member=member,
            year=year,
            month=month,
            order=order,
            offset=0,
            limit=limit,
        )
    except Exception:
        return []


def _get_combined_gallery(
    member: str = "",
    page: int = 1,
    per_page: int = 20,
    year: int | None = None,
    month: int | None = None,
    order: str = "desc",
) -> dict:
    """多源聚合（Message + Blog）全局统一分页查询。

    采用双路有序流时间轴归并（Two-Way Merge Window）结合全局智能计数缓存，
    实现首屏与无限滚动毫秒级秒开（< 20ms），且彻底杜绝跨页漏图与乱序。
    """
    page = max(1, int(page))
    per_page = max(1, min(100, int(per_page)))

    blog_db = None
    try:
        from src.webui_modules.archive_handlers import get_blog_db
        blog_db = get_blog_db()
    except Exception:
        pass

    if not blog_db:
        return _archive.get_gallery_photos(
            member_dir=member,
            source="all",
            page=page,
            per_page=per_page,
            year=year,
            month=month,
            order=order,
        )

    target_total = page * per_page

    msg_photos = _fetch_message_gallery_photos(
        member=member, limit=target_total, year=year, month=month, order=order
    )
    blog_photos = _fetch_blog_gallery_photos(
        member=member, limit=target_total, year=year, month=month, order=order
    )

    # 先按来源/记录/媒体序号建立确定的 tie-break，再按统一后的时间值做
    # 稳定排序。Python 的稳定排序会保留相同时间的 tie-break 顺序，因而
    # 无论 desc 还是 asc，博客同一篇文章中的图片都不会被反转。
    combined = msg_photos + blog_photos
    combined.sort(key=_gallery_tie_key)
    combined.sort(
        key=lambda item: _gallery_timestamp_value(
            item.get("published_at"), str(item.get("source") or "")
        ),
        reverse=(str(order).lower() == "desc"),
    )

    start_idx = (page - 1) * per_page
    end_idx = start_idx + per_page
    photos = combined[start_idx:end_idx]

    total = _get_gallery_total_count(source="all", member=member, year=year, month=month)
    total_pages = (total + per_page - 1) // per_page if total > 0 else 1
    has_more = bool(len(photos) == per_page and page < total_pages)

    return {
        "ok": True,
        "source": "all",
        "member": member,
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "has_more": has_more,
        "photos": photos,
    }


_gallery_years_cache: dict[tuple, tuple[float, dict]] = _BoundedCache()
_GALLERY_YEARS_CACHE_TTL = 300.0

_BLOG_STATS_CACHE_FILENAME = ".gallery_blog_stats_cache.json"
_BLOG_STATS_INDEX_MIN_POSTS = 200
_blog_stats_index_lock = threading.RLock()
_blog_stats_index: dict[str, Any] | None = None


def _get_blog_db_identity(blog_db) -> str:
    try:
        rows = blog_db.execute("PRAGMA database_list").fetchall()
        for row in rows:
            if len(row) >= 3 and row[1] == "main" and row[2]:
                return os.path.abspath(str(row[2]))
    except Exception:
        pass
    return ""


def _excluded_paths_signature(excluded: frozenset[str]) -> str:
    if not excluded:
        return "0"
    digest = hashlib.sha1("\n".join(sorted(excluded)).encode("utf-8")).hexdigest()[:16]
    return f"{len(excluded)}:{digest}"


def _load_blog_stats_disk_cache(cache_path: Path) -> dict[str, Any] | None:
    if not cache_path.is_file():
        return None
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("version") != 1:
            return None
        entries = payload.get("entries")
        if not isinstance(entries, list):
            return None
        counts: dict[tuple[str, str, int], int] = {}
        for item in entries:
            if isinstance(item, list) and len(item) == 4:
                counts[(str(item[0]), str(item[1]), int(item[2]))] = int(item[3])
        return {
            "db_id": str(payload.get("db_id") or ""),
            "post_count": int(payload.get("post_count") or 0),
            "max_id": int(payload.get("max_id") or 0),
            "excl_sig": str(payload.get("excl_sig") or ""),
            "counts": counts,
        }
    except (OSError, ValueError, TypeError):
        return None


def _save_blog_stats_disk_cache(cache_path: Path, state: dict[str, Any]) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = cache_path.with_name(f".{_BLOG_STATS_CACHE_FILENAME}.tmp.{os.getpid()}.{threading.get_ident()}")
        payload = {
            "version": 1,
            "db_id": state["db_id"],
            "post_count": state["post_count"],
            "max_id": state["max_id"],
            "excl_sig": state["excl_sig"],
            "entries": [[g, a, y, c] for (g, a, y), c in state["counts"].items()],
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
    except OSError:
        pass


def _scan_blog_gallery_stats_rows(
    rows,
    excluded: frozenset[str],
    counts: dict[tuple[str, str, int], int],
) -> None:
    """单趟流式统计每篇博客的有效画廊配图数，与 SQL 过滤规则 100% 等价。"""
    for grp, author, y_str, imgs_raw, paths_raw, body_html in rows:
        use_imgs = bool(imgs_raw and imgs_raw != "[]" and str(imgs_raw).strip() not in ("", "[]"))
        target_raw = imgs_raw if use_imgs else paths_raw
        if not target_raw:
            continue
        try:
            items = json.loads(target_raw) if isinstance(target_raw, str) else target_raw
        except (TypeError, ValueError):
            continue
        if not isinstance(items, list) or not items:
            continue

        grp_s = str(grp or "")
        norm_body = ""
        need_body = False
        if use_imgs and body_html and grp_s.lower() in ("hinatazaka", "hinatazaka46"):
            lb = str(body_html).lower()
            if "<img" in lb:
                need_body = True
                norm_body = lb.replace("&amp;", "&").replace("https://", "//").replace("http://", "//")

        paths_list = None
        has_paths = bool(paths_raw and paths_raw != "[]" and (".gif" in str(paths_raw).lower() or excluded))
        valid = 0
        for idx, img_val in enumerate(items):
            if not img_val:
                continue
            val = str(img_val).strip()
            if not val or "_pre/blog" in val or "img.nogizaka46.com" in val:
                continue
            lv = val.lower()
            if lv.endswith(".gif") or ".gif?" in lv or ".gif#" in lv:
                continue
            if need_body:
                ni = lv.replace("&amp;", "&").replace("https://", "//").replace("http://", "//")
                if ni not in norm_body:
                    continue
            if not val.startswith(("http://", "https://", "/")):
                rel = val.replace("\\", "/").lstrip("/")
                if rel in excluded:
                    continue
            elif has_paths:
                if paths_list is None:
                    try:
                        p_parsed = json.loads(paths_raw) if isinstance(paths_raw, str) else paths_raw
                        paths_list = p_parsed if isinstance(p_parsed, list) else []
                    except (TypeError, ValueError):
                        paths_list = []
                if idx < len(paths_list) and paths_list[idx]:
                    rel = str(paths_list[idx]).replace("\\", "/").lstrip("/")
                    if rel.lower().endswith(".gif") or rel in excluded:
                        continue
            valid += 1

        if valid:
            y_text = str(y_str or "")
            y = int(y_text) if len(y_text) == 4 and y_text.isdigit() else 0
            key = (grp_s, str(author or ""), y)
            counts[key] = counts.get(key, 0) + valid


def _get_blog_gallery_stats_index(blog_db) -> dict[tuple[str, str, int], int] | None:
    """返回基于 (group_key, author, year) 的博客相册统一聚合索引（O(1) 指纹校验 + 增量更新 + 磁盘持久化）。

    大库（>200 篇博客）下用单次流式扫描替代多处重复的 json_each + Python UDF 全表扫描，
    并持久化约 20KB 摘要到磁盘，使容器重启、5 分钟过期、切换来源/成员均降至 1~2ms。
    """
    global _blog_stats_index
    try:
        from src.blog_fetcher import BLOG_IMAGE_DIR
        from src.webui_modules.archive.common import _blog_table_columns
        from src.webui_modules.archive.media_filters import _get_excluded_paths_snapshot

        cols = _blog_table_columns(blog_db)
        if "id" not in cols or "date" not in cols:
            return None

        fp_row = blog_db.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM blog_posts").fetchone()
        if not fp_row:
            return None
        post_count = int(fp_row[0] or 0)
        max_id = int(fp_row[1] or 0)
        if post_count <= _BLOG_STATS_INDEX_MIN_POSTS:
            return None

        db_id = _get_blog_db_identity(blog_db)
        root_dir = Path(BLOG_IMAGE_DIR)
        excluded = _get_excluded_paths_snapshot(root_dir, post_count)
        excl_sig = _excluded_paths_signature(excluded)
        cache_path = root_dir / _BLOG_STATS_CACHE_FILENAME

        with _blog_stats_index_lock:
            cur = _blog_stats_index
            if (
                cur is not None
                and cur["db_id"] == db_id
                and cur["post_count"] == post_count
                and cur["max_id"] == max_id
                and cur["excl_sig"] == excl_sig
            ):
                return cur["counts"]

            base_state = cur
            if base_state is None and db_id:
                disk_state = _load_blog_stats_disk_cache(cache_path)
                if disk_state is not None and disk_state["db_id"] == db_id:
                    if (
                        disk_state["post_count"] == post_count
                        and disk_state["max_id"] == max_id
                        and disk_state["excl_sig"] == excl_sig
                    ):
                        _blog_stats_index = disk_state
                        return disk_state["counts"]
                    base_state = disk_state

            img_where, _ = _get_blog_image_expr(cols)
            imgs_col = "p.images_json" if "images_json" in cols else "NULL"
            paths_col = "p.image_paths_json" if "image_paths_json" in cols else "NULL"
            if "images_json" in cols and "body_html" in cols:
                body_col = (
                    "CASE WHEN lower(COALESCE(p.group_key, '')) IN ('hinatazaka', 'hinatazaka46') "
                    "AND p.images_json IS NOT NULL AND trim(p.images_json) != '' AND p.images_json != '[]' "
                    "THEN p.body_html ELSE NULL END"
                )
            else:
                body_col = "NULL"

            # 纯追加场景：仅增量扫描新增的几篇博客（~2ms）
            if (
                base_state is not None
                and base_state["db_id"] == db_id
                and base_state["excl_sig"] == excl_sig
                and post_count > base_state["post_count"]
                and max_id > base_state["max_id"]
            ):
                delta_row = blog_db.execute(
                    "SELECT COUNT(*) FROM blog_posts WHERE id > ?",
                    (base_state["max_id"],),
                ).fetchone()
                if delta_row and int(delta_row[0] or 0) == (post_count - base_state["post_count"]):
                    counts = dict(base_state["counts"])
                    delta_sql = f"""
                        SELECT COALESCE(p.group_key, ''), COALESCE(p.author, ''),
                               substr(COALESCE(p.date, ''), 1, 4),
                               {imgs_col}, {paths_col}, {body_col}
                        FROM blog_posts p
                        WHERE p.id > ? AND ({img_where})
                    """
                    _scan_blog_gallery_stats_rows(
                        blog_db.execute(delta_sql, (base_state["max_id"],)),
                        excluded,
                        counts,
                    )
                    new_state = {
                        "db_id": db_id,
                        "post_count": post_count,
                        "max_id": max_id,
                        "excl_sig": excl_sig,
                        "counts": counts,
                    }
                    _blog_stats_index = new_state
                    if db_id:
                        _save_blog_stats_disk_cache(cache_path, new_state)
                    return counts

            # 全量单趟重建（仅首次冷启动或删帖/过滤集合变更时触发一次）
            full_sql = f"""
                SELECT COALESCE(p.group_key, ''), COALESCE(p.author, ''),
                       substr(COALESCE(p.date, ''), 1, 4),
                       {imgs_col}, {paths_col}, {body_col}
                FROM blog_posts p
                WHERE {img_where}
            """
            counts = {}
            _scan_blog_gallery_stats_rows(blog_db.execute(full_sql), excluded, counts)
            new_state = {
                "db_id": db_id,
                "post_count": post_count,
                "max_id": max_id,
                "excl_sig": excl_sig,
                "counts": counts,
            }
            _blog_stats_index = new_state
            if db_id:
                _save_blog_stats_disk_cache(cache_path, new_state)
            return counts
    except Exception:
        return None


def warm_gallery_stats_cache() -> None:
    """启动阶段后台预热相册统计索引，消除首次点击相册的冷启动延迟。"""
    try:
        get_gallery_members()
        get_gallery_years(member="", source="all")
    except Exception:
        pass


def get_gallery_years(member: str = "", source: str = "all") -> dict:
    with _gallery_statistics_locks[hash(("years", member, source)) % 64]:
        return _get_gallery_years_locked(member, source)


def _get_gallery_years_locked(member: str = "", source: str = "all") -> dict:
    """获取指定成员及来源下的年份分布列表及照片统计。"""
    cache_key = (member, source)
    now = _time.monotonic()
    cached = _gallery_years_cache.get(cache_key)
    if cached and (now - cached[0]) < _GALLERY_YEARS_CACHE_TTL:
        return cached[1]

    counts_by_year: dict[int, int] = {}

    # 1. 检索归档消息配图年份
    if source in {"all", "message"}:
        try:
            m_years = _archive.get_gallery_message_years(member_dir=member if member else None)
            for y, c in m_years.items():
                if 2010 <= y <= 2035:
                    counts_by_year[y] = counts_by_year.get(y, 0) + c
        except Exception:
            pass

    # 2. 检索博客配图年份
    if source in {"all", "blog"}:
        try:
            from src.webui_modules.archive.common import _blog_table_columns, _get_matching_blog_authors
            from src.webui_modules.archive_handlers import get_blog_db
            blog_db = get_blog_db()
            if blog_db:
                stats_index = _get_blog_gallery_stats_index(blog_db)
                if stats_index is not None:
                    matched_set: set[str] | None = None
                    if member:
                        matched_authors = _get_matching_blog_authors(blog_db, member)
                        matched_set = set(matched_authors) if matched_authors else set()
                    for (_grp, author, y), cnt in stats_index.items():
                        if matched_set is not None and author not in matched_set:
                            continue
                        if 2010 <= y <= 2035:
                            counts_by_year[y] = counts_by_year.get(y, 0) + cnt
                else:
                    cols = _blog_table_columns(blog_db)
                    img_where, json_target = _get_blog_image_expr(cols)
                    where = [img_where, "p.date IS NOT NULL", "LENGTH(p.date) >= 4"]
                    where_params: list[object] = []
                    if member:
                        matched_authors = _get_matching_blog_authors(blog_db, member)
                        if not matched_authors:
                            where.append("0 = 1")
                        else:
                            placeholders = ", ".join(["?"] * len(matched_authors))
                            where.append(f"p.author IN ({placeholders})")
                            where_params.extend(matched_authors)
                    where_str = " AND ".join(where)

                    try:
                        cte, body_filter = _blog_count_source(cols, where_str)
                        has_media_udf = ensure_blog_gallery_sql_filter(blog_db)
                        media_filter = _get_blog_gallery_media_filter(has_media_udf, "p.gallery_paths")
                        sql = cte + f"""
                            SELECT CAST(substr(p.date, 1, 4) AS INTEGER) AS y, COUNT(*)
                            FROM gallery_posts p, json_each(p.gallery_images) j
                            WHERE j.value IS NOT NULL AND j.value != ''
                              AND j.value NOT LIKE '%_pre/blog%' AND j.value NOT LIKE '%img.nogizaka46.com%'
                              AND {media_filter}
                              AND {body_filter}
                            GROUP BY y
                            ORDER BY y DESC;
                        """
                        b_rows = blog_db.execute(sql, where_params).fetchall()
                        for row in b_rows:
                            if row[0]:
                                y = int(row[0])
                                if 2010 <= y <= 2035:
                                    counts_by_year[y] = counts_by_year.get(y, 0) + int(row[1])
                    except Exception:
                        # 降级：若不支持 json_each，在 Python 中按同一规则校验正文 URL。
                        select_cols = ["p.date", "p.group_key"]
                        if "images_json" in cols:
                            select_cols.append("p.images_json")
                        select_cols.append(json_target)
                        if "image_paths_json" in cols:
                            select_cols.append("p.image_paths_json")
                        if "body_html" in cols:
                            select_cols.append("p.body_html")
                        b_posts = blog_db.execute(
                            f"SELECT {', '.join(select_cols)} FROM blog_posts p WHERE {where_str};",
                            where_params,
                        ).fetchall()
                        for row in b_posts:
                            dt = row[0] or ""
                            if len(dt) < 4 or not dt[:4].isdigit():
                                continue
                            y = int(dt[:4])
                            if not (2010 <= y <= 2035):
                                continue
                            cur_idx = 2
                            image_json_idx = None
                            if "images_json" in cols:
                                image_json_idx = cur_idx
                                cur_idx += 1
                            gallery_images_idx = cur_idx
                            cur_idx += 1
                            paths_idx = None
                            if "image_paths_json" in cols:
                                paths_idx = cur_idx
                                cur_idx += 1
                            body_idx = cur_idx if "body_html" in cols else None
                            try:
                                imgs = json.loads(row[gallery_images_idx]) if row[gallery_images_idx] else []
                            except (TypeError, ValueError):
                                imgs = []
                            if not isinstance(imgs, list):
                                continue
                            paths_list = []
                            if paths_idx is not None and row[paths_idx]:
                                try:
                                    parsed_paths = json.loads(row[paths_idx])
                                    if isinstance(parsed_paths, list):
                                        paths_list = parsed_paths
                                except (TypeError, ValueError):
                                    paths_list = []
                            if image_json_idx is not None and row[image_json_idx]:
                                imgs = _filter_blog_images_by_body(
                                    imgs,
                                    row[body_idx] if body_idx is not None else "",
                                    str(row[1] or ""),
                                )
                            valid_cnt = 0
                            for idx, img in enumerate(imgs):
                                if not img:
                                    continue
                                clean_local = resolve_blog_local_path(img, paths_list, idx)
                                if is_gallery_blog_image(img, local_path=clean_local):
                                    valid_cnt += 1
                            if valid_cnt:
                                counts_by_year[y] = counts_by_year.get(y, 0) + valid_cnt
        except Exception:
            pass

    sorted_years = sorted(counts_by_year.keys(), reverse=True)
    years_data = [{"year": y, "count": counts_by_year[y]} for y in sorted_years]
    total = sum(counts_by_year.values())

    res = {
        "ok": True,
        "member": member,
        "source": source,
        "years": years_data,
        "total": total,
    }
    _gallery_years_cache[cache_key] = (now, res)
    _gallery_total_cache[(source, member, None, None)] = (now, total)
    for y_item in years_data:
        _gallery_total_cache[(source, member, y_item["year"], None)] = (now, y_item["count"])
    return res


_gallery_members_cache: tuple[float, list[dict]] | None = None
_GALLERY_MEMBERS_CACHE_TTL = 300.0


def get_gallery_members() -> dict:
    with _gallery_statistics_locks[hash(("members",)) % 64]:
        return _get_gallery_members_locked()


def _get_gallery_members_locked() -> dict:
    """获取所有相册成员（合并含照片的消息成员与含配图的博客作者），返回归一化名册与各源照片数。"""
    global _gallery_members_cache
    now = _time.monotonic()
    if _gallery_members_cache and (now - _gallery_members_cache[0]) < _GALLERY_MEMBERS_CACHE_TTL:
        return {"ok": True, "members": _gallery_members_cache[1]}

    try:
        from src import avatar_manager
        from src.sakamichi_roster import get_member_sort_tuple
        from src.webui_modules.archive_handlers import get_blog_db

        avatar_map = avatar_manager.get_member_avatar_map()
        members_by_norm: dict[str, dict] = {}

        # 1. 查询 messages 归档表中含有本地有效图片的成员与数量
        conn = _archive.init_db()
        if conn:
            try:
                m_rows = conn.execute("""
                    SELECT member_dir, member_name, COUNT(*)
                    FROM messages
                    WHERE type IN ('picture', 'image') AND local_file IS NOT NULL AND local_file != ''
                    GROUP BY member_dir;
                """).fetchall()
                for m_dir, m_name, cnt in m_rows:
                    if not m_dir:
                        continue
                    norm = m_dir.replace(" ", "").replace("　", "").replace("_", "")
                    grp = _archive.infer_member_group(m_dir)
                    display = m_name.replace("_", " ") if m_name else m_dir.replace("_", " ")
                    avatar = avatar_map.get(f"{grp}:{norm}") or avatar_map.get(norm) or ""
                    members_by_norm[norm] = {
                        "name": m_dir,
                        "display": display,
                        "group": grp,
                        "avatar": avatar,
                        "msg_photos": cnt,
                        "blog_photos": 0,
                        "total_photos": cnt,
                    }
            except Exception:
                pass

        # 2. 查询 blogs.db 中含有有效配图的作者与数量（支持即使无 message 归档的成员）
        try:
            blog_db = get_blog_db()
        except Exception:
            blog_db = None

        if blog_db:
            try:
                stats_index = _get_blog_gallery_stats_index(blog_db)
                if stats_index is not None:
                    by_author: dict[tuple[str, str], int] = {}
                    for (grp, author, _y), cnt in stats_index.items():
                        if not author or not author.strip() or cnt <= 0:
                            continue
                        key = (grp, author)
                        by_author[key] = by_author.get(key, 0) + cnt
                    b_rows = [(k[0], k[1], v) for k, v in by_author.items()]
                else:
                    from src.webui_modules.archive.common import _blog_table_columns
                    b_cols = _blog_table_columns(blog_db)
                    where_expr, json_target = _get_blog_image_expr(b_cols)
                    try:
                        cte, body_filter = _blog_count_source(b_cols, where_expr)
                        has_media_udf = ensure_blog_gallery_sql_filter(blog_db)
                        media_filter = _get_blog_gallery_media_filter(has_media_udf, "p.gallery_paths")
                        b_rows = blog_db.execute(cte + f"""
                            SELECT p.group_key, p.author, COUNT(*)
                            FROM gallery_posts p, json_each(p.gallery_images) j
                            WHERE j.value IS NOT NULL AND j.value != ''
                              AND j.value NOT LIKE '%_pre/blog%' AND j.value NOT LIKE '%img.nogizaka46.com%'
                              AND {media_filter}
                              AND {body_filter}
                            GROUP BY p.group_key, p.author;
                        """).fetchall()
                    except Exception:
                        select_cols = ["p.group_key", "p.author"]
                        if "images_json" in b_cols:
                            select_cols.append("p.images_json")
                        select_cols.append(json_target)
                        if "image_paths_json" in b_cols:
                            select_cols.append("p.image_paths_json")
                        if "body_html" in b_cols:
                            select_cols.append("p.body_html")
                        b_posts = blog_db.execute(f"""
                            SELECT {', '.join(select_cols)}
                            FROM blog_posts p
                            WHERE {where_expr};
                        """).fetchall()
                        counts_dict = {}
                        for row in b_posts:
                            g_k = row[0]
                            auth = row[1]
                            if not auth:
                                continue
                            cur_idx = 2
                            remote_images_raw = None
                            if "images_json" in b_cols:
                                remote_images_raw = row[cur_idx]
                                cur_idx += 1
                            gallery_images_idx = cur_idx
                            cur_idx += 1
                            paths_idx = None
                            if "image_paths_json" in b_cols:
                                paths_idx = cur_idx
                                cur_idx += 1
                            body_idx = cur_idx if "body_html" in b_cols else None
                            try:
                                imgs = json.loads(row[gallery_images_idx]) if row[gallery_images_idx] else []
                            except (TypeError, ValueError):
                                remote_images_raw = None
                                imgs = []
                            if not isinstance(imgs, list):
                                imgs = []
                            paths_list = []
                            if paths_idx is not None and row[paths_idx]:
                                try:
                                    parsed_paths = json.loads(row[paths_idx])
                                    if isinstance(parsed_paths, list):
                                        paths_list = parsed_paths
                                except (TypeError, ValueError):
                                    paths_list = []
                            if remote_images_raw and str(remote_images_raw).strip() not in {"", "[]"}:
                                imgs = _filter_blog_images_by_body(
                                    imgs, row[body_idx] if body_idx is not None else "", g_k
                                )
                            c = sum(
                                1
                                for idx, img in enumerate(imgs)
                                if img and is_gallery_blog_image(img, local_path=resolve_blog_local_path(img, paths_list, idx))
                            )
                            counts_dict[(g_k, auth)] = counts_dict.get((g_k, auth), 0) + c
                        b_rows = [(k[0], k[1], v) for k, v in counts_dict.items()]

                for grp, author, cnt in b_rows:
                    if not author or not author.strip() or cnt <= 0:
                        continue
                    a_clean = author.strip()
                    norm = a_clean.replace(" ", "").replace("　", "").replace("_", "")
                    if norm in members_by_norm:
                        members_by_norm[norm]["blog_photos"] += cnt
                        members_by_norm[norm]["total_photos"] += cnt
                        if not members_by_norm[norm]["avatar"]:
                            members_by_norm[norm]["avatar"] = avatar_map.get(f"{grp}:{norm}") or avatar_map.get(norm) or ""
                    else:
                        m_dir = _archive.member_dir_name(a_clean)
                        resolved_grp = grp or _archive.infer_member_group(a_clean)
                        avatar = avatar_map.get(f"{resolved_grp}:{norm}") or avatar_map.get(norm) or ""
                        members_by_norm[norm] = {
                            "name": m_dir,
                            "display": a_clean,
                            "group": resolved_grp,
                            "avatar": avatar,
                            "msg_photos": 0,
                            "blog_photos": cnt,
                            "total_photos": cnt,
                        }
            except Exception:
                pass

        # 3. 按团队与坂道名册自然顺序排序
        res_list = list(members_by_norm.values())
        res_list.sort(key=lambda x: get_member_sort_tuple(x["group"], x["name"]))

        _gallery_members_cache = (now, res_list)
        return {"ok": True, "members": res_list}
    except Exception as ex:
        return {"ok": False, "errors": [f"获取相册成员异常: {ex}"], "members": []}
