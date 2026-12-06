"""
src/webui_modules/archive/gallery.py — 纯享美图画廊服务
"""

from __future__ import annotations

import json
import time as _time
import threading
from datetime import datetime, timedelta, timezone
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
        page = max(1, int(qp("page", "1")))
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


_gallery_total_cache: dict[tuple, tuple[float, int]] = {}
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


def _get_blog_gallery(
    member: str = "",
    page: int = 1,
    per_page: int = 20,
    year: int | None = None,
    month: int | None = None,
    order: str = "desc",
) -> dict:
    """从 blog.db 检索博客配图（利用 SQLite json_each 引擎级分页，极速毫秒响应）。"""
    try:
        from src.webui_modules.archive.common import _blog_table_columns
        from src.webui_modules.archive_handlers import get_blog_db
        blog_db = get_blog_db()
        if not blog_db:
            return {"ok": True, "total": 0, "photos": [], "page": page, "per_page": per_page, "has_more": False}

        cols = _blog_table_columns(blog_db)
        img_where, json_target = _get_blog_image_expr(cols)
        body_filter = _get_blog_image_body_filter(cols)
        where = [img_where, body_filter]
        params: list[object] = []

        if member:
            from src.webui_modules.archive.common import _get_matching_blog_authors
            matched_authors = _get_matching_blog_authors(blog_db, member)
            if not matched_authors:
                return {"ok": True, "total": 0, "photos": [], "page": page, "per_page": per_page, "has_more": False}
            placeholders = ", ".join(["?"] * len(matched_authors))
            where.append(f"p.author IN ({placeholders})")
            params.extend(matched_authors)
        if year:
            y_str = f"{year:04d}"
            where.append("substr(p.date, 1, 4) = ?")
            params.append(y_str)
        if month and year:
            ym_str = f"{year:04d}-{month:02d}"
            where.append("substr(p.date, 1, 7) = ?")
            params.append(ym_str)

        where_str = " AND ".join(where)
        order_dir = "ASC" if str(order).lower() == "asc" else "DESC"

        total_photos = _get_gallery_total_count(source="blog", member=member, year=year, month=month)

        # 1. 尝试使用 SQLite json_each 引擎级极速分页
        try:
            offset = (page - 1) * per_page
            has_media_udf = ensure_blog_gallery_sql_filter(blog_db)
            paths_col = "p.image_paths_json" if "image_paths_json" in cols else "NULL"
            media_filter = _get_blog_gallery_media_filter(has_media_udf, paths_col)
            photos_sql = f"""
                SELECT p.id, p.group_key, p.author, p.title, p.date, j.key, j.value, {paths_col}
                FROM blog_posts p, json_each({json_target}) j
                WHERE {where_str} AND j.value IS NOT NULL AND j.value != ''
                  AND j.value NOT LIKE '%_pre/blog%' AND j.value NOT LIKE '%img.nogizaka46.com%'
                  AND {media_filter}
                ORDER BY p.date {order_dir}, p.id {order_dir}, CAST(j.key AS INTEGER) ASC
                LIMIT ? OFFSET ?;
            """
            from src.blog_fetcher import BLOG_IMAGE_DIR

            photos = []
            fetch_limit = per_page
            fetch_offset = offset

            while len(photos) < per_page:
                batch_rows = blog_db.execute(photos_sql, params + [fetch_limit, fetch_offset]).fetchall()
                if not batch_rows:
                    break
                for r in batch_rows:
                    post_id = r[0]
                    g_key = r[1]
                    author = r[2]
                    title = r[3]
                    dt = r[4] or ""
                    idx = r[5]
                    img_val = r[6]
                    paths_raw = r[7]
                    if not img_val:
                        continue

                    clean_local = resolve_blog_local_path(img_val, paths_raw, idx)
                    if not is_gallery_blog_image(img_val, local_path=clean_local, blog_image_dir=BLOG_IMAGE_DIR):
                        continue

                    url = ""
                    if clean_local:
                        url = _blog_media_url(clean_local)

                    if not url:
                        val_str = str(img_val).strip()
                        if val_str.startswith("http://") or val_str.startswith("https://"):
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
                        elif val_str:
                            url = _blog_media_url(val_str.replace("\\", "/"))

                    if not url:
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
                        "local_file": clean_local or (str(img_val) if not str(img_val).startswith("http") else ""),
                        "year": int(dt[:4]) if len(dt) >= 4 and dt[:4].isdigit() else None,
                        "month": int(dt[5:7]) if len(dt) >= 7 and dt[5:7].isdigit() else None,
                    })
                    if len(photos) >= per_page:
                        break

                fetch_offset += len(batch_rows)
                if len(batch_rows) < fetch_limit:
                    break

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
        except Exception:
            # 降级方案：针对不支持 json_each 的旧 SQLite 环境
            select_cols = ["p.id", "p.group_key", "p.author", "p.title", "p.date"]
            if "images_json" in cols:
                select_cols.append("p.images_json")
            if "image_paths_json" in cols:
                select_cols.append("p.image_paths_json")
            if "body_html" in cols:
                select_cols.append("p.body_html")
            fallback_where_str = " AND ".join(item for item in where if item != body_filter)
            posts_sql = f"""
                SELECT {', '.join(select_cols)}
                FROM blog_posts p
                WHERE {fallback_where_str}
                ORDER BY p.date {order_dir}, p.id {order_dir};
            """
            rows = blog_db.execute(posts_sql, params).fetchall()
            all_photos = []
            for r in rows:
                post_id = r[0]
                g_key = r[1]
                author = r[2]
                title = r[3]
                dt = r[4] or ""
                extra = r[5:]
                imgs = []
                paths = []
                if "images_json" in cols and extra:
                    try:
                        imgs = json.loads(extra[0]) if extra[0] else []
                    except Exception:
                        pass
                if "image_paths_json" in cols and extra:
                    p_idx = 1 if "images_json" in cols else 0
                    if p_idx < len(extra):
                        try:
                            paths = json.loads(extra[p_idx]) if extra[p_idx] else []
                        except Exception:
                            pass
                selected_images = isinstance(imgs, list) and bool(imgs)
                if selected_images and "body_html" in cols:
                    body_idx = (1 if "images_json" in cols else 0) + (1 if "image_paths_json" in cols else 0)
                    imgs = _filter_blog_images_by_body(
                        imgs, extra[body_idx] if body_idx < len(extra) else "", g_key
                    )
                source_list = imgs if (isinstance(imgs, list) and imgs) else paths if isinstance(paths, list) else []
                if selected_images and not imgs:
                    source_list = []
                for idx, img_val in enumerate(source_list):
                    if not img_val:
                        continue
                    clean_local = resolve_blog_local_path(img_val, paths, idx)
                    if not is_gallery_blog_image(img_val, local_path=clean_local, blog_image_dir=BLOG_IMAGE_DIR):
                        continue
                    url = ""
                    if clean_local:
                        url = _blog_media_url(clean_local)
                    if not url:
                        val_str = str(img_val).strip()
                        if val_str.startswith("http://") or val_str.startswith("https://"):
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
                        elif val_str:
                            url = _blog_media_url(val_str.replace("\\", "/"))
                    if not url:
                        continue
                    all_photos.append({
                        "id": f"blog_{post_id}_{idx}",
                        "blog_id": str(post_id),
                        "source": "blog",
                        "group_key": g_key,
                        "member_name": author,
                        "member_dir": _archive.member_dir_name(author),
                        "published_at": dt,
                        "text": title,
                        "url": url,
                        "local_file": clean_local or (str(img_val) if not str(img_val).startswith("http") else ""),
                        "year": int(dt[:4]) if len(dt) >= 4 and dt[:4].isdigit() else None,
                        "month": int(dt[5:7]) if len(dt) >= 7 and dt[5:7].isdigit() else None,
                    })

            total_photos = len(all_photos)
            offset = (page - 1) * per_page
            photos = all_photos[offset:offset + per_page]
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
    except Exception as ex:
        return {"ok": False, "errors": [f"博客图片查询异常: {ex}"], "total": 0, "photos": []}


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
    """按时间排序从 blog.db 中提取指定数量的博客配图记录。"""
    blog_db = None
    try:
        from src.webui_modules.archive_handlers import get_blog_db
        blog_db = get_blog_db()
    except Exception:
        pass
    if not blog_db:
        return []

    from src.blog_fetcher import BLOG_IMAGE_DIR
    from src.webui_modules.archive.common import _blog_table_columns

    cols = _blog_table_columns(blog_db)
    img_where, json_target = _get_blog_image_expr(cols)
    body_filter = _get_blog_image_body_filter(cols)
    where = [img_where, body_filter]
    params: list[object] = []

    if member:
        from src.webui_modules.archive.common import _get_matching_blog_authors
        matched_authors = _get_matching_blog_authors(blog_db, member)
        if not matched_authors:
            return []
        placeholders = ", ".join(["?"] * len(matched_authors))
        where.append(f"p.author IN ({placeholders})")
        params.extend(matched_authors)
    if year:
        where.append("substr(p.date, 1, 4) = ?")
        params.append(f"{year:04d}")
    if month and year:
        where.append("substr(p.date, 1, 7) = ?")
        params.append(f"{year:04d}-{month:02d}")

    where_str = " AND ".join(where)
    order_dir = "ASC" if str(order).lower() == "asc" else "DESC"
    has_media_udf = ensure_blog_gallery_sql_filter(blog_db)
    paths_col = "p.image_paths_json" if "image_paths_json" in cols else "NULL"
    media_filter = _get_blog_gallery_media_filter(has_media_udf, paths_col)
    photos_sql = f"""
        SELECT p.id, p.group_key, p.author, p.title, p.date, j.key, j.value, {paths_col}
        FROM blog_posts p, json_each({json_target}) j
        WHERE {where_str} AND j.value IS NOT NULL AND j.value != ''
          AND j.value NOT LIKE '%_pre/blog%' AND j.value NOT LIKE '%img.nogizaka46.com%'
          AND {media_filter}
        ORDER BY p.date {order_dir}, p.id {order_dir}, CAST(j.key AS INTEGER) ASC
        LIMIT ? OFFSET ?;
    """

    photos = []
    fetch_limit = max(limit, 20)
    fetch_offset = 0

    try:
        while len(photos) < limit:
            batch_rows = blog_db.execute(photos_sql, params + [fetch_limit, fetch_offset]).fetchall()
            if not batch_rows:
                break
            for r in batch_rows:
                post_id, g_key, author, title, dt, idx, img_val, paths_raw = r
                if not img_val:
                    continue

                clean_local = resolve_blog_local_path(img_val, paths_raw, idx)
                if not is_gallery_blog_image(img_val, local_path=clean_local, blog_image_dir=BLOG_IMAGE_DIR):
                    continue

                url = ""
                if clean_local:
                    url = _blog_media_url(clean_local)

                if not url:
                    val_str = str(img_val).strip()
                    if val_str.startswith("http://") or val_str.startswith("https://"):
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
                    elif val_str:
                        url = _blog_media_url(val_str.replace("\\", "/"))

                if not url:
                    continue

                photos.append({
                    "id": f"blog_{post_id}_{idx}",
                    "blog_id": str(post_id),
                    "source": "blog",
                    "group_key": g_key,
                    "member_name": author,
                    "member_dir": _archive.member_dir_name(author),
                    "published_at": dt or "",
                    "text": title or "",
                    "url": url,
                    "local_file": clean_local or (str(img_val) if not str(img_val).startswith("http") else ""),
                    "year": int(dt[:4]) if dt and len(dt) >= 4 and dt[:4].isdigit() else None,
                    "month": int(dt[5:7]) if dt and len(dt) >= 7 and dt[5:7].isdigit() else None,
                })
                if len(photos) >= limit:
                    break
            fetch_offset += len(batch_rows)
            if len(batch_rows) < fetch_limit:
                break
    except Exception:
        # 降级方案：针对不支持 json_each 的旧 SQLite 环境
        select_cols = ["p.id", "p.group_key", "p.author", "p.title", "p.date"]
        if "images_json" in cols:
            select_cols.append("p.images_json")
        if "image_paths_json" in cols:
            select_cols.append("p.image_paths_json")
        if "body_html" in cols:
            select_cols.append("p.body_html")
        fallback_where_str = " AND ".join(item for item in where if item != body_filter)
        posts_sql = f"""
            SELECT {', '.join(select_cols)}
            FROM blog_posts p
            WHERE {fallback_where_str}
            ORDER BY p.date {order_dir}, p.id {order_dir};
        """
        rows = blog_db.execute(posts_sql, params).fetchall()
        for r in rows:
            post_id, g_key, author, title, dt = r[:5]
            dt = dt or ""
            extra = r[5:]
            imgs = []
            paths = []
            if "images_json" in cols and extra:
                try:
                    imgs = json.loads(extra[0]) if extra[0] else []
                except Exception:
                    pass
            if "image_paths_json" in cols and extra:
                p_idx = 1 if "images_json" in cols else 0
                if p_idx < len(extra):
                    try:
                        paths = json.loads(extra[p_idx]) if extra[p_idx] else []
                    except Exception:
                        pass
            selected_images = isinstance(imgs, list) and bool(imgs)
            if selected_images and "body_html" in cols:
                body_idx = (1 if "images_json" in cols else 0) + (1 if "image_paths_json" in cols else 0)
                imgs = _filter_blog_images_by_body(
                    imgs, extra[body_idx] if body_idx < len(extra) else "", g_key
                )
            source_list = imgs if (isinstance(imgs, list) and imgs) else paths if isinstance(paths, list) else []
            if selected_images and not imgs:
                source_list = []
            for idx, img_val in enumerate(source_list):
                if not img_val:
                    continue
                clean_local = resolve_blog_local_path(img_val, paths, idx)
                if not is_gallery_blog_image(img_val, local_path=clean_local, blog_image_dir=BLOG_IMAGE_DIR):
                    continue
                url = ""
                if clean_local:
                    url = _blog_media_url(clean_local)
                if not url:
                    val_str = str(img_val).strip()
                    if val_str.startswith("http://") or val_str.startswith("https://"):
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
                    elif val_str:
                        url = _blog_media_url(val_str.replace("\\", "/"))
                if not url:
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
                    "local_file": clean_local or (str(img_val) if not str(img_val).startswith("http") else ""),
                    "year": int(dt[:4]) if dt and len(dt) >= 4 and dt[:4].isdigit() else None,
                    "month": int(dt[5:7]) if dt and len(dt) >= 7 and dt[5:7].isdigit() else None,
                })
                if len(photos) >= limit:
                    break
            if len(photos) >= limit:
                break

    return photos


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


_gallery_years_cache: dict[tuple, tuple[float, dict]] = {}
_GALLERY_YEARS_CACHE_TTL = 300.0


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
