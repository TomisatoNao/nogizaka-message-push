"""
src/webui_modules/archive/blogs.py — 官方博客阅读、日历、振假名与异步翻译服务
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
from urllib.parse import parse_qs, unquote
import uuid

import httpx
from src.webui_modules.archive import common as _archive_common
from src.webui_modules.archive.blog_backfill import handle_group_backfill, handle_member_backfill
from src.webui_modules.archive.common import (
    BLOG_IMAGE_DIR,
    _blog_media_url,
    _blog_table_columns,
    _send_json_resp,
)
from src.webui_modules.archive.media_filters import pick_blog_cover
from src.audit import record_event
from src.webui_modules.media_service import serve_file_range
from src.webui_modules.archive import blog_card_download as _card_download
from src.webui_modules.auth_handlers import get_client_ip
from src.config.store import get_config
from src.webui_modules.auth_handlers import current_user

_blog_translation_locks: dict[int, threading.Lock] = {}
_blog_translation_locks_guard = threading.Lock()
_user_in_flight_translations: set[str] = set()
_user_in_flight_lock = threading.Lock()


def _acquire_user_flight(username: str) -> bool:
    if not username:
        return True
    with _user_in_flight_lock:
        if username in _user_in_flight_translations:
            return False
        _user_in_flight_translations.add(username)
        return True


def _release_user_flight(username: str) -> None:
    if not username:
        return
    with _user_in_flight_lock:
        _user_in_flight_translations.discard(username)


def _guard_card_login(handler) -> bool:
    """公开归档也不能匿名触发生成、查询任务或下载图片。"""
    if get_config().security.auth_enabled and current_user(handler) is not None:
        return True
    _send_json_resp(handler, {"ok": False, "errors": ["未登录：下载博客卡片需要先登录账号"]}, 401)
    return False


def _get_db() -> sqlite3.Connection:
    return _archive_common.get_blog_db()


def _get_translation_lock(blog_id: int) -> threading.Lock:
    return _get_blog_translation_lock(blog_id)


def _set_state(
    db: sqlite3.Connection,
    blog_id: int,
    *,
    status: str,
    error: str = "",
    request_id: str = "",
) -> None:
    _set_blog_translation_state(db, blog_id, status=status, error=error, request_id=request_id)


def _cal_days(db: sqlite3.Connection, group: str, author: str = "", query: str = "") -> dict[str, int]:
    return _blog_calendar_days(db, group, author, query)


def _get_blog_translation_lock(blog_id: int) -> threading.Lock:
    """返回博客级翻译锁，避免重复点击/多标签页并发覆盖译文。"""
    with _blog_translation_locks_guard:
        lock = _blog_translation_locks.get(blog_id)
        if lock is None:
            lock = threading.Lock()
            _blog_translation_locks[blog_id] = lock
        return lock


def _set_blog_translation_state(
    db: sqlite3.Connection,
    blog_id: int,
    *,
    status: str,
    error: str = "",
    request_id: str = "",
) -> None:
    """尽力写入翻译状态；旧版数据库缺列时不影响主业务。"""
    columns = _blog_table_columns(db)
    updates: list[str] = []
    values: list[str] = []
    if "translation_status" in columns:
        updates.append("translation_status = ?")
        values.append(status)
    if "translation_error" in columns:
        updates.append("translation_error = ?")
        values.append(error)
    if "translation_request_id" in columns:
        updates.append("translation_request_id = ?")
        values.append(request_id)
    if "translation_updated_at" in columns:
        updates.append("translation_updated_at = ?")
        values.append(datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if not updates:
        return
    try:
        db.execute(
            f"UPDATE blog_posts SET {', '.join(updates)} WHERE id = ?",  # nosec B608
            (*values, blog_id),
        )
        db.commit()
    except (sqlite3.Error, OSError):
        # 状态是辅助诊断信息，不能让翻译/删除结果变成失败。
        return


def _blog_calendar_days(db: sqlite3.Connection, group: str, author: str = "", query: str = "") -> dict[str, int]:
    """按博客分组/作者/搜索词统计有效日期的文章数。"""
    where = [
        "group_key = ?",
        "date IS NOT NULL",
        "length(substr(date, 1, 10)) = 10",
        "substr(date, 5, 1) = '-'",
        "substr(date, 8, 1) = '-'",
    ]
    params: list[str] = [group]
    if author:
        from src.webui_modules.archive.common import _get_matching_blog_authors
        matched = _get_matching_blog_authors(db, author)
        if matched:
            placeholders = ", ".join(["?"] * len(matched))
            where.append(f"author IN ({placeholders})")
            params.extend(matched)
        else:
            return {}

    if query:
        has_title_zh = "title_zh" in _blog_table_columns(db)
        terms = [t.lower() for t in query.split() if t.strip()]
        for t in terms:
            escaped_t = t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pat = f"%{escaped_t}%"
            if has_title_zh:
                where.append(
                    "(lower(COALESCE(title, '')) LIKE ? ESCAPE '\\' OR "
                    "lower(COALESCE(title_zh, '')) LIKE ? ESCAPE '\\' OR "
                    "lower(COALESCE(body_text, '')) LIKE ? ESCAPE '\\' OR "
                    "lower(COALESCE(translation, '')) LIKE ? ESCAPE '\\')"
                )
                params.extend([pat, pat, pat, pat])
            else:
                where.append(
                    "(lower(COALESCE(title, '')) LIKE ? ESCAPE '\\' OR "
                    "lower(COALESCE(body_text, '')) LIKE ? ESCAPE '\\' OR "
                    "lower(COALESCE(translation, '')) LIKE ? ESCAPE '\\')"
                )
                params.extend([pat, pat, pat])

    rows = db.execute(
        "SELECT substr(date, 1, 10) AS day, COUNT(*) AS count "
        "FROM blog_posts WHERE " + " AND ".join(where) +
        " GROUP BY substr(date, 1, 10) ORDER BY day",
        params,
    ).fetchall()

    days: dict[str, int] = {}
    for row in rows:
        day = str(row[0] or "")
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            continue
        days[day] = int(row[1] or 0)
    return days


def _blog_list_excerpt(body_text: str, translation: str, query: str, limit: int = 260) -> str:
    """生成博客列表摘要，不把正文/译文全文下发到列表接口。"""
    text = " ".join(" ".join(re.sub(r"<[^>]+>", " ", str(value or "")).replace("\n", " ").split())
                    for value in (body_text, translation)).strip()
    if not text:
        return ""
    if query:
        terms = [t.lower() for t in str(query).split() if t.strip()]
        lower_text = text.lower()
        earliest_idx = -1
        for t in terms:
            idx = lower_text.find(t)
            if idx >= 0 and (earliest_idx == -1 or idx < earliest_idx):
                earliest_idx = idx
        if earliest_idx >= 0:
            start = max(0, earliest_idx - limit // 3)
            end = min(len(text), start + limit)
            prefix = "…" if start else ""
            suffix = "…" if end < len(text) else ""
            return prefix + text[start:end].strip() + suffix
    return text[:limit].rstrip() + ("…" if len(text) > limit else "")


_SPARSE_SLOT_RE = re.compile(r"^0*(\d+)(?:_hq)?\.[a-z0-9]+$", re.IGNORECASE)


def _normalize_blog_rel_path(raw: object) -> str:
    s = str(raw or "").strip().replace("\\", "/").lstrip("/")
    if s.lower().startswith("data/blog_images/"):
        s = s[len("data/blog_images/"):].lstrip("/")
    return s


def _resolve_blog_images(cdn_imgs: list, rel_paths: list, blog_root: Path) -> list[str]:
    """解析博客详情图片 URL 列表：本地文件存在时走同源代理，否则回退官方 CDN。"""
    clean_cdn = [str(u or "").strip() for u in cdn_imgs]
    clean_rel = [_normalize_blog_rel_path(p) for p in rel_paths]
    root_resolved = blog_root.resolve()

    def _local_or_fallback(rel: str, cdn: str) -> str:
        if rel:
            if re.match(r"^https?://", rel, re.IGNORECASE):
                return rel
            candidate = (blog_root / rel).resolve()
            if root_resolved in candidate.parents and candidate.is_file():
                return _blog_media_url(rel)
        if cdn:
            return cdn
        if rel:
            return _blog_media_url(rel)
        return ""

    non_empty_rel = [r for r in clean_rel if r]
    if 0 < len(non_empty_rel) < len(clean_cdn):
        slot_map: dict[int, str] = {}
        for rel in non_empty_rel:
            base = rel.rsplit("/", 1)[-1]
            m = _SPARSE_SLOT_RE.match(base)
            if not m:
                slot_map.clear()
                break
            slot = int(m.group(1)) - 1
            if not (0 <= slot < len(clean_cdn)) or slot in slot_map:
                slot_map.clear()
                break
            slot_map[slot] = rel
        if len(slot_map) == len(non_empty_rel):
            resolved_sparse: list[str] = []
            for idx, cdn in enumerate(clean_cdn):
                url = _local_or_fallback(slot_map.get(idx, ""), cdn)
                if url:
                    resolved_sparse.append(url)
            return resolved_sparse

    total_slots = max(len(clean_rel), len(clean_cdn))
    resolved: list[str] = []
    for idx in range(total_slots):
        rel = clean_rel[idx] if idx < len(clean_rel) else ""
        cdn = clean_cdn[idx] if idx < len(clean_cdn) else ""
        url = _local_or_fallback(rel, cdn)
        if url:
            resolved.append(url)
    return resolved


def handle_blogs(handler, sub: str, guard_fn, read_body_json_fn) -> bool:
    """处理官方博客子路由，处理则返回 True，未命中返回 False。"""
    if sub == "blogs/card" and getattr(handler, "command", "GET") == "POST":
        if not _guard_card_login(handler):
            return True
        body = read_body_json_fn()
        if body is None:
            return True
        try:
            blog_id = int(body.get("id", 0))
            if blog_id < 1 or str(body.get("id")) != str(blog_id):
                raise ValueError
        except (TypeError, ValueError, AttributeError):
            _send_json_resp(handler, {"ok": False, "errors": ["博客 ID 无效"]}, 400)
            return True
        mode = body.get("mode", "ja-only")
        if mode not in _card_download.MODES:
            _send_json_resp(handler, {"ok": False, "errors": ["不支持的卡片语言模式"]}, 400)
            return True
        style = body.get("style", "classic")
        if style not in _card_download.STYLES:
            _send_json_resp(handler, {"ok": False, "errors": ["不支持的卡片视觉风格"]}, 400)
            return True
        try:
            row = _get_db().execute("SELECT * FROM blog_posts WHERE id=?", (blog_id,)).fetchone()
            if row is None:
                _send_json_resp(handler, {"ok": False, "errors": ["博客不存在"]}, 404)
                return True
            result, code = _card_download.submit(dict(row), mode, get_client_ip(handler), style=style)
            _send_json_resp(handler, result, code)
        except _card_download.CardExportError as exc:
            _send_json_resp(handler, {"ok": False, "errors": [str(exc)]}, 422)
        except (sqlite3.Error, OSError):
            _send_json_resp(handler, {"ok": False, "errors": ["卡片服务暂时不可用"]}, 500)
        return True
    if sub == "blogs/archive_groups":
        handle_group_backfill(handler, guard_fn, read_body_json_fn)
        return True
    if sub == "blogs/archive_member":
        handle_member_backfill(handler, guard_fn, read_body_json_fn)
        return True
    if sub == "blogs/local_images_summary":
        from src.webui_modules.archive.blog_local_images import handle_local_images_summary

        handle_local_images_summary(handler, guard_fn)
        return True
    if sub == "blogs/purge_local_images":
        from src.webui_modules.archive.blog_local_images import handle_purge_local_images

        handle_purge_local_images(handler, guard_fn, read_body_json_fn)
        return True
    qs = parse_qs(handler.path.partition("?")[2])

    def qp(key: str, default: str = "") -> str:
        return (qs.get(key) or [default])[0]

    if sub == "blogs/card_status":
        if not _guard_card_login(handler):
            return True
        job = _card_download.status(qp("job_id"))
        _send_json_resp(handler, job or {"ok": False, "errors": ["卡片任务已过期，请重试"]}, 200 if job else 404)
        return True

    if sub == "blogs/card_file":
        if not _guard_card_login(handler):
            return True
        path = _card_download.ready_file(qp("job_id"))
        if path is None:
            _send_json_resp(handler, {"ok": False, "errors": ["卡片尚未生成或已过期"]}, 404)
            return True
        size = path.stat().st_size
        resp_headers = [
            ("Content-Type", "image/jpeg"),
            ("Content-Disposition", 'attachment; filename="blog-card.jpg"'),
            ("Content-Length", str(size)),
            ("Cache-Control", "private, no-store"),
            ("X-Content-Type-Options", "nosniff"),
        ]
        if getattr(handler, "command", "").upper() != "HEAD" and getattr(handler, "_supports_file_stream", False) is True:
            handler._send_file_stream(path, status=200, headers=resp_headers, start=0, length=size)
            return True
        handler.send_response(200)
        for k, v in resp_headers:
            handler.send_header(k, v)
        handler.end_headers()
        if getattr(handler, "command", "").upper() == "HEAD":
            return True
        try:
            with path.open("rb") as source:
                while chunk := source.read(65536):
                    handler.wfile.write(chunk)
        except (ConnectionError, OSError):
            pass
        return True

    # 1. 博客分组统计
    if sub == "blog_groups":
        try:
            rows = _get_db().execute("""
                SELECT group_key, COUNT(*), MIN(date), MAX(date)
                FROM blog_posts
                GROUP BY group_key
                ORDER BY group_key
            """).fetchall()
        except (sqlite3.Error, OSError):
            _send_json_resp(handler, {"ok": False, "errors": ["博客分组暂时不可用"]}, 500)
            return True
        groups = [{
            "key": row[0],
            "total": int(row[1] or 0),
            "first_date": row[2] or "",
            "last_date": row[3] or "",
        } for row in rows]
        _send_json_resp(handler, {"ok": True, "groups": groups})
        return True

    # 2. 博客日历热力图
    if sub == "blog_calendar":
        group = qp("group", "hinatazaka")
        author = qp("author", "").strip()
        query = qp("q", "").strip()
        if len(query) > 100:
            _send_json_resp(handler, {"ok": False, "errors": ["搜索关键词不能超过 100 个字符"]}, 400)
            return True
        try:
            days = _cal_days(_get_db(), group, author, query)
        except (sqlite3.Error, OSError):
            _send_json_resp(handler, {"ok": False, "errors": ["博客日历暂时不可用"]}, 500)
            return True
        date_keys = sorted(days)
        _send_json_resp(handler, {
            "ok": True,
            "group": group,
            "author": author,
            "query": query,
            "days": days,
            "total": sum(days.values()),
            "first_date": date_keys[0] if date_keys else "",
            "last_date": date_keys[-1] if date_keys else "",
        })
        return True

    # 3. 博客作者列表
    if sub == "blog_authors":
        group = qp("group", "hinatazaka")
        authors = []
        try:
            db = _get_db()
            from src import avatar_manager
            from src.sakamichi_roster import get_author_sort_tuple
            avatar_map = avatar_manager.get_member_avatar_map()
            if group == "all":
                group_rank = {"nogizaka": 0, "sakurazaka": 1, "hinatazaka": 2}
                raw_authors = db.execute("""
                    SELECT group_key, author, COUNT(*)
                    FROM blog_posts WHERE author != '' AND author IS NOT NULL
                    GROUP BY group_key, author
                """).fetchall()
                for r in raw_authors:
                    g_key = str(r[0] or "").strip()
                    if r[1] and str(r[1]).strip():
                        a_name = str(r[1]).strip()
                        norm_a = a_name.replace(" ", "").replace("　", "").replace("_", "")
                        avatar = avatar_map.get(f"{g_key}:{norm_a}") or avatar_map.get(norm_a) or ""
                        sort_key = (group_rank.get(g_key, 99), get_author_sort_tuple(g_key, a_name))
                        authors.append({
                            "name": a_name,
                            "group": g_key,
                            "total": r[2],
                            "avatar": avatar,
                            "_sort": sort_key,
                        })
            else:
                raw_authors = db.execute("""
                    SELECT author, COUNT(*)
                    FROM blog_posts WHERE group_key=? AND author != '' AND author IS NOT NULL
                    GROUP BY author
                """, (group,)).fetchall()
                for r in raw_authors:
                    if r[0] and str(r[0]).strip():
                        a_name = str(r[0]).strip()
                        norm_a = a_name.replace(" ", "").replace("　", "").replace("_", "")
                        avatar = avatar_map.get(f"{group}:{norm_a}") or avatar_map.get(norm_a) or ""
                        sort_key = get_author_sort_tuple(group, a_name)
                        authors.append({
                            "name": a_name,
                            "group": group,
                            "total": r[1],
                            "avatar": avatar,
                            "_sort": sort_key,
                        })
            authors.sort(key=lambda x: x["_sort"])
            for a_item in authors:
                a_item.pop("_sort", None)
        except (sqlite3.Error, OSError, ImportError, ValueError) as exc:
            _send_json_resp(handler, {"ok": False, "errors": [f"博客作者暂时不可用: {exc}"]}, 500)
            return True
        _send_json_resp(handler, {"ok": True, "group": group, "authors": authors})
        return True

    # 4. 博客列表与详情
    if sub == "blogs":
        blog_id = qp("id")
        if blog_id:
            try:
                db = _get_db()
                r = db.execute("SELECT * FROM blog_posts WHERE id=?", (blog_id,)).fetchone()
                if r:
                    d = dict(r)
                    d["images_json"] = d.get("images_json") or "[]"
                    d["image_paths_json"] = d.get("image_paths_json") or "[]"
                    try:
                        cdn_imgs = json.loads(d["images_json"]) if isinstance(d["images_json"], str) else d["images_json"]
                    except (TypeError, ValueError):
                        cdn_imgs = []
                    try:
                        rel_paths = json.loads(d["image_paths_json"]) if isinstance(d["image_paths_json"], str) else d["image_paths_json"]
                    except (TypeError, ValueError):
                        rel_paths = []
                    cdn_imgs = cdn_imgs if isinstance(cdn_imgs, list) else []
                    rel_paths = rel_paths if isinstance(rel_paths, list) else []
                    d["resolved_images"] = _resolve_blog_images(cdn_imgs, rel_paths, Path(BLOG_IMAGE_DIR))
                    _send_json_resp(handler, {"ok": True, "post": d})
                    return True
                _send_json_resp(handler, {"ok": False, "errors": ["博客不存在"]}, 404)
                return True
            except Exception as e:
                _send_json_resp(handler, {"ok": False, "errors": [str(e)]}, 500)
                return True

        group = qp("group", "hinatazaka")
        author = qp("author", "")
        date_filter = qp("date", "")
        year = int(qp("year", "0") or "0")
        month = int(qp("month", "0") or "0")
        page = max(1, int(qp("page", "1") or "1"))
        raw_per_page = qp("per_page", "").strip()
        per_page = min(100, max(1, int(raw_per_page or "30")))
        q = qp("q", "").strip()
        if len(q) > 100:
            _send_json_resp(handler, {"ok": False, "errors": ["搜索关键词不能超过 100 个字符"]}, 400)
            return True
        posts = []
        total = 0
        try:
            db = _get_db()
            where = "WHERE group_key=?"
            params: list = [group]
            if author:
                from src.webui_modules.archive.common import _get_matching_blog_authors
                matched = _get_matching_blog_authors(db, author)
                if matched:
                    placeholders = ", ".join(["?"] * len(matched))
                    where += f" AND author IN ({placeholders})"
                    params.extend(matched)
                else:
                    where += " AND 1=0"
            if date_filter:
                where += " AND substr(date,1,10)=?"
                params.append(date_filter)
            elif year and month:
                where += " AND substr(date,1,7)=?"
                params.append(f"{year:04d}-{month:02d}")
            has_title_zh = "title_zh" in _blog_table_columns(db)
            if q:
                terms = [t.lower() for t in q.split() if t.strip()]
                for t in terms:
                    escaped_t = t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    pat = f"%{escaped_t}%"
                    if has_title_zh:
                        where += (
                            " AND (lower(COALESCE(title, '')) LIKE ? ESCAPE '\\' OR "
                            "lower(COALESCE(title_zh, '')) LIKE ? ESCAPE '\\' OR "
                            "lower(COALESCE(body_text, '')) LIKE ? ESCAPE '\\' OR "
                            "lower(COALESCE(translation, '')) LIKE ? ESCAPE '\\')"
                        )
                        params.extend([pat, pat, pat, pat])
                    else:
                        where += (
                            " AND (lower(COALESCE(title, '')) LIKE ? ESCAPE '\\' OR "
                            "lower(COALESCE(body_text, '')) LIKE ? ESCAPE '\\' OR "
                            "lower(COALESCE(translation, '')) LIKE ? ESCAPE '\\')"
                        )
                        params.extend([pat, pat, pat])
            total = db.execute(f"SELECT COUNT(*) FROM blog_posts {where}", params).fetchone()[0]

            has_hero_mode = (not raw_per_page and not q and not date_filter and not (year and month))
            if has_hero_mode:
                limit = 25 if page == 1 else 24
                offset = 0 if page == 1 else 25 + (page - 2) * 24
                total_pages = 1 if total <= 25 else 1 + (total - 25 + 24 - 1) // 24
            else:
                limit = per_page
                offset = (page - 1) * per_page
                total_pages = max(1, (total + per_page - 1) // per_page)

            title_zh_col = "title_zh" if has_title_zh else "'' AS title_zh"
            sql = f"""
                SELECT id, group_key, author, title, {title_zh_col}, url, date,
                       body_text, translation, content_json,
                       images_json, image_paths_json
                FROM blog_posts {where}
                ORDER BY date DESC LIMIT ? OFFSET ?
            """
            rows = db.execute(sql, params + [limit, offset]).fetchall()
            for r in rows:
                d = dict(r)
                images_raw = d.pop("images_json", "") or "[]"
                paths_raw = d.pop("image_paths_json", "") or "[]"
                content_raw = d.pop("content_json", "") or "[]"
                try:
                    images = json.loads(images_raw) if isinstance(images_raw, str) else images_raw
                except (TypeError, ValueError):
                    images = []
                try:
                    paths = json.loads(paths_raw) if isinstance(paths_raw, str) else paths_raw
                except (TypeError, ValueError):
                    paths = []
                images = images if isinstance(images, list) else []
                paths = paths if isinstance(paths, list) else []
                first_path, first_image, valid_count = pick_blog_cover(
                    paths, images, blog_image_dir=BLOG_IMAGE_DIR
                )
                d["cover"] = _blog_media_url(first_path) if first_path else first_image
                d["cover_original"] = first_image if first_path and first_image else ""
                d["image_count"] = valid_count
                translation = d.pop("translation", "") or ""
                d["has_translation"] = bool(
                    str(translation).strip() or
                    (content_raw not in ("", "[]", "{}"))
                )
                body_text = d.pop("body_text", "") or ""
                d["excerpt"] = _blog_list_excerpt(body_text, translation, q)
                posts.append(d)
        except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
            _send_json_resp(handler, {"ok": False, "errors": [f"博客列表暂时不可用: {exc}"]}, 500)
            return True

        _send_json_resp(handler, {
            "ok": True,
            "group": group,
            "posts": posts,
            "total": total,
            "page": page,
            "total_pages": total_pages,
        })
        return True

    # 5. 手动翻译博客
    if sub == "blogs/translate":
        try:
            if not guard_fn(need_admin=False, capability="archive.blog.translate"):
                return True
        except TypeError:
            if not guard_fn(need_admin=False):
                return True
        if handler.command != "POST":
            _send_json_resp(handler, {"ok": False, "msg": "Method not allowed"}, 405)
            return True

        body = read_body_json_fn()
        if body is None:
            return True
        if not isinstance(body, dict):
            _send_json_resp(handler, {"ok": False, "msg": "请求体必须是 JSON 对象"}, 400)
            return True

        raw_id = body.get("id")
        try:
            if isinstance(raw_id, bool):
                raise ValueError
            blog_id = int(raw_id)
        except (TypeError, ValueError):
            _send_json_resp(handler, {"ok": False, "msg": "无效参数：id 必须是正整数"}, 400)
            return True
        if blog_id <= 0:
            _send_json_resp(handler, {"ok": False, "msg": "无效参数：id 必须是正整数"}, 400)
            return True

        from src import auth as _auth
        current_user_fn = getattr(handler, "_current_user", None)
        user = current_user_fn() if callable(current_user_fn) else current_user(handler)
        username = user.get("username", "") if isinstance(user, dict) else str(user or "")
        is_admin = (user.get("role") == "admin") if isinstance(user, dict) else False

        is_force = bool(body.get("force", False))
        if is_force and not is_admin:
            _send_json_resp(handler, {"ok": False, "msg": "仅管理员可执行强制重译"}, 403)
            return True

        request_id = f"manual-{uuid.uuid4().hex[:12]}"
        translation_lock = _get_translation_lock(blog_id)
        if not translation_lock.acquire(blocking=False):
            _send_json_resp(handler, {
                "ok": False,
                "id": blog_id,
                "status": "running",
                "request_id": request_id,
                "msg": "该博客正在翻译，请稍后重试",
            }, 409)
            return True

        if username and not is_admin and not _acquire_user_flight(username):
            translation_lock.release()
            _send_json_resp(handler, {
                "ok": False,
                "id": blog_id,
                "status": "rate_limited",
                "msg": "您已有正在进行的翻译任务，请等待完成后再发起新任务",
            }, 429)
            return True

        from src import translator
        from src.logger import log_all

        db = None
        user_flight_acquired = bool(username and not is_admin)
        try:
            db = _get_db()
            row = db.execute("SELECT * FROM blog_posts WHERE id = ?", (blog_id,)).fetchone()
            if row is None:
                _send_json_resp(handler, {"ok": False, "msg": "未找到该博客"}, 404)
                return True
            row = dict(row)

            # 结构化译文已存在时直接返回，避免重复调用模型。
            cached_translation = str(row.get("translation") or "")
            cached_blocks = str(row.get("content_json") or "")
            cached_status = str(row.get("translation_status") or "")
            if (
                not is_force
                and cached_translation.strip()
                and cached_blocks not in ("", "[]", "{}")
                and cached_status not in {"partial", "failed", "running"}
            ):
                quota_info = _auth.get_translation_quota(user) if user else None
                _send_json_resp(handler, {
                    "ok": True,
                    "id": blog_id,
                    "title_zh": str(row.get("title_zh") or ""),
                    "html": cached_translation,
                    "content_json": cached_blocks,
                    "translation_model": row.get("translation_model") or "",
                    "translation_status": row.get("translation_status") or "succeeded",
                    "request_id": request_id,
                    "quota": quota_info,
                })
                return True

            body_html = str(row.get("body_html") or "")
            if not body_html.strip():
                _set_state(
                    db, blog_id, status="skipped", error="empty_body", request_id=request_id,
                )
                _send_json_resp(handler, {"ok": False, "msg": "该博客没有可翻译的正文", "request_id": request_id}, 422)
                return True

            quota_info = None
            if user and not is_admin:
                quota_ok, quota_msg, quota_info = _auth.reserve_translation_quota(user, count=1)
                if not quota_ok:
                    _send_json_resp(handler, {
                        "ok": False,
                        "id": blog_id,
                        "status": "quota_exceeded",
                        "msg": quota_msg,
                        "quota": quota_info,
                        "request_id": request_id,
                    }, 429)
                    return True

            start_time = time.time()
            _set_state(db, blog_id, status="running", request_id=request_id)
            log_all(
                f"🔄 网页端博客翻译开始 | trace={request_id} | id={blog_id} | "
                f"author={row.get('author', '')} | chars={len(body_html)}",
                is_debug=True,
            )

            async def _do_translate():
                async with translator.create_client() as temp_client:
                    if getattr(translator.translate_blog_structured, "__module__", "") != translator.__name__:
                        blk, mname = await translator.translate_blog_structured(
                            body_html,
                            row.get("author", ""),
                            row.get("group_key", ""),
                            custom_client=temp_client,
                            request_id=request_id,
                            source="archive_manual",
                        )
                        return blk, "", mname
                    return await translator.translate_blog_with_title(
                        body_html,
                        title=str(row.get("title") or ""),
                        member_name=row.get("author", ""),
                        group_type=row.get("group_key", ""),
                        custom_client=temp_client,
                        request_id=request_id,
                        source="archive_manual",
                    )

            structured, title_zh, model_name = asyncio.run(_do_translate())
            if not structured and not title_zh:
                error_code = "no_model_result"
                _set_state(
                    db, blog_id, status="failed", error=error_code, request_id=request_id,
                )
                log_all(
                    f"⚠️ 网页端博客翻译无结果 | trace={request_id} | id={blog_id} | "
                    f"error={error_code}",
                    is_error=True,
                )
                record_event(
                    "archive.blog_translate",
                    outcome="failure",
                    actor=username or "anonymous",
                    source_ip=get_client_ip(handler),
                    target=str(blog_id),
                    details={
                        "request_id": request_id,
                        "error": error_code,
                        "elapsed_ms": round((time.time() - start_time) * 1000, 2),
                    },
                )
                latest_quota = _auth.get_translation_quota(user) if user else None
                _send_json_resp(handler, {
                    "ok": False,
                    "id": blog_id,
                    "status": "failed",
                    "request_id": request_id,
                    "quota": latest_quota,
                    "msg": "翻译服务暂未返回有效结果，请稍后重试",
                }, 502)
                return True

            translated = translator.blocks_to_html(structured) if structured else ""
            content_json = json.dumps(structured, ensure_ascii=False)
            translation_model = model_name or ""
            translated_count, total_count, complete = (
                translator.blog_translation_stats(structured) if structured else (1, 1, True)
            )
            translation_status = "succeeded" if complete else "partial"
            if "title_zh" in _blog_table_columns(db):
                db.execute(
                    "UPDATE blog_posts SET title_zh = ?, translation = ?, content_json = ?, translation_model = ? WHERE id = ?",
                    (title_zh, translated, content_json, translation_model, blog_id),
                )
            else:
                db.execute(
                    "UPDATE blog_posts SET translation = ?, content_json = ?, translation_model = ? WHERE id = ?",
                    (translated, content_json, translation_model, blog_id),
                )
            db.commit()
            _set_state(
                db, blog_id, status=translation_status, request_id=request_id,
            )
            record_event(
                "archive.blog_translate",
                outcome="success" if complete else "partial",
                actor=username or "anonymous",
                source_ip=get_client_ip(handler),
                target=str(blog_id),
                details={
                    "request_id": request_id,
                    "model": translation_model,
                    "complete": complete,
                    "translated_count": translated_count,
                    "total_count": total_count,
                    "elapsed_ms": round((time.time() - start_time) * 1000, 2),
                },
            )
            latest_quota = _auth.get_translation_quota(user) if user else None
            log_all(
                f"✅ 网页端博客翻译完成 | trace={request_id} | id={blog_id} | "
                f"model={translation_model or 'unknown'} | translated={translated_count}/{total_count} | "
                f"complete={'yes' if complete else 'no'}",
                is_debug=True,
            )
            _send_json_resp(handler, {
                "ok": True,
                "id": blog_id,
                "title_zh": title_zh,
                "html": translated,
                "content_json": content_json,
                "translation_model": translation_model,
                "translation_status": translation_status,
                "translation_complete": complete,
                "request_id": request_id,
                "quota": latest_quota,
            })
        except asyncio.TimeoutError:
            error_code = "timeout"
            if db is not None:
                _set_state(db, blog_id, status="failed", error=error_code, request_id=request_id)
            log_all(
                f"⏱️ 网页端博客翻译超时 | trace={request_id} | id={blog_id} | error={error_code}",
                is_error=True,
            )
            latest_quota = _auth.get_translation_quota(user) if user else None
            _send_json_resp(handler, {
                "ok": False, "id": blog_id, "status": "failed", "request_id": request_id,
                "quota": latest_quota,
                "msg": "翻译超时，请稍后重试",
            }, 504)
        except httpx.TimeoutException:
            error_code = "timeout"
            if db is not None:
                _set_state(db, blog_id, status="failed", error=error_code, request_id=request_id)
            log_all(
                f"⏱️ 网页端博客翻译网络超时 | trace={request_id} | id={blog_id} | error={error_code}",
                is_error=True,
            )
            latest_quota = _auth.get_translation_quota(user) if user else None
            _send_json_resp(handler, {
                "ok": False, "id": blog_id, "status": "failed", "request_id": request_id,
                "quota": latest_quota,
                "msg": "翻译网络超时，请检查网络连接后重试",
            }, 504)
        except httpx.HTTPError as exc:
            from src import translator
            error_code = translator.describe_exception(exc)
            if db is not None:
                _set_state(db, blog_id, status="failed", error=error_code, request_id=request_id)
            log_all(
                f"⚠️ 网页端博客翻译网络失败 | trace={request_id} | id={blog_id} | error={error_code}",
                is_error=True,
            )
            latest_quota = _auth.get_translation_quota(user) if user else None
            _send_json_resp(handler, {
                "ok": False, "id": blog_id, "status": "failed", "request_id": request_id,
                "quota": latest_quota,
                "msg": "翻译服务网络连接失败，请稍后重试",
            }, 502)
        except (sqlite3.Error, OSError, ValueError, TypeError, RuntimeError) as exc:
            from src import translator
            error_code = translator.describe_exception(exc)
            if db is not None:
                _set_state(db, blog_id, status="failed", error=error_code, request_id=request_id)
            log_all(
                f"⚠️ 网页端博客翻译失败 | trace={request_id} | id={blog_id} | error={error_code} | exc={type(exc).__name__}: {exc}",
                is_error=True,
            )
            latest_quota = _auth.get_translation_quota(user) if user else None
            _send_json_resp(handler, {
                "ok": False, "id": blog_id, "status": "failed", "request_id": request_id,
                "quota": latest_quota,
                "msg": "翻译失败，请稍后重试",
            }, 500)
        except Exception as exc:
            from src import translator
            error_code = translator.describe_exception(exc)
            if db is not None:
                _set_state(db, blog_id, status="failed", error=error_code, request_id=request_id)
            log_all(
                f"⚠️ 网页端博客翻译未预期异常 | trace={request_id} | id={blog_id} | error={error_code}",
                is_error=True,
            )
            latest_quota = _auth.get_translation_quota(user) if user else None
            _send_json_resp(handler, {
                "ok": False, "id": blog_id, "status": "failed", "request_id": request_id,
                "quota": latest_quota,
                "msg": "翻译失败，请稍后重试",
            }, 500)
        finally:
            if user_flight_acquired:
                _release_user_flight(username)
            translation_lock.release()
        return True

    # 6. 删除博客译文
    if sub == "blogs/delete_translation":
        if not guard_fn(need_admin=True):
            return True
        if handler.command != "POST":
            _send_json_resp(handler, {"ok": False, "msg": "Method not allowed"}, 405)
            return True

        body = read_body_json_fn()
        if body is None:
            return True
        if not isinstance(body, dict):
            _send_json_resp(handler, {"ok": False, "msg": "请求体必须是 JSON 对象"}, 400)
            return True

        raw_id = body.get("id")
        try:
            if isinstance(raw_id, bool):
                raise ValueError
            blog_id = int(raw_id)
        except (TypeError, ValueError):
            _send_json_resp(handler, {"ok": False, "msg": "无效参数：id 必须是正整数"}, 400)
            return True
        if blog_id <= 0:
            _send_json_resp(handler, {"ok": False, "msg": "无效参数：id 必须是正整数"}, 400)
            return True

        translation_lock = _get_translation_lock(blog_id)
        if not translation_lock.acquire(blocking=False):
            _send_json_resp(handler, {
                "ok": False,
                "id": blog_id,
                "status": "running",
                "msg": "该博客正在翻译，暂时不能删除译文",
            }, 409)
            return True

        try:
            db = _get_db()
            row = db.execute(
                "SELECT author, title FROM blog_posts WHERE id = ?",
                (blog_id,),
            ).fetchone()
            if row is None:
                _send_json_resp(handler, {"ok": False, "msg": "未找到该博客"}, 404)
                return True

            body_html = ""
            try:
                body_row = db.execute(
                    "SELECT body_html FROM blog_posts WHERE id = ?", (blog_id,)
                ).fetchone()
                body_html = str(body_row[0] or "") if body_row else ""
            except (sqlite3.Error, OSError):
                body_html = ""

            db.execute(
                "UPDATE blog_posts "
                "SET translation = NULL, content_json = NULL, translation_model = NULL "
                "WHERE id = ?",
                (blog_id,),
            )
            db.commit()
            _set_state(db, blog_id, status="pending", request_id="")

            from src import translator
            translator.invalidate_blog_cache(row[0] or "", body_html, title=row[1] or "")
        except (sqlite3.Error, OSError) as exc:
            _send_json_resp(handler, {"ok": False, "msg": f"删除翻译失败：{exc}"}, 500)
            return True
        finally:
            translation_lock.release()

        from src.logger import log_all
        log_all(f"🗑️ 管理员删除博客翻译缓存 | id={blog_id}")
        try:
            current_user_fn = getattr(handler, "_current_user", None)
            user = current_user_fn() if callable(current_user_fn) else {}
            source_ip = get_client_ip(handler)
            record_event(
                "archive.blog_translation.delete",
                outcome="success",
                actor=user.get("username"),
                source_ip=source_ip,
                target=str(blog_id),
                details={"author": row[0] or "", "title": row[1] or ""},
            )
        except Exception:
            pass
        _send_json_resp(handler, {"ok": True, "id": blog_id, "msg": "已清除该博客的翻译"})
        return True

    # 7. 博客振假名
    if sub == "blogs/furigana":
        if handler.command != "POST":
            _send_json_resp(handler, {"ok": False, "msg": "Method not allowed"}, 405)
            return True
        body_data = read_body_json_fn()
        if body_data is None:
            return True
        blog_id = body_data.get("id")
        raw_html = body_data.get("html")
        raw_title = body_data.get("title")

        try:
            from src import furigana
            if blog_id:
                db = _get_db()
                row = db.execute("SELECT * FROM blog_posts WHERE id = ?", (int(blog_id),)).fetchone()
                if not row:
                    _send_json_resp(handler, {"ok": False, "msg": "未找到该博客"}, 404)
                    return True
                row = dict(row)
                f_title = furigana.add_furigana_to_text(row.get("title") or "")
                f_html = furigana.add_furigana_to_html(row.get("body_html") or "")
                f_content_json = None
                if row.get("content_json") and row["content_json"] != "[]":
                    try:
                        blocks = json.loads(row["content_json"])
                        f_blocks = furigana.add_furigana_to_blocks(blocks)
                        f_content_json = json.dumps(f_blocks, ensure_ascii=False)
                    except Exception:
                        pass

                _send_json_resp(handler, {
                    "ok": True, "id": blog_id, "title": f_title,
                    "furigana_html": f_html, "furigana_content_json": f_content_json,
                })
                return True

            if raw_html:
                raw_html_str = str(raw_html)
                raw_title_str = str(raw_title) if raw_title else ""
                if len(raw_html_str) > 65536 or len(raw_title_str) > 512:
                    _send_json_resp(handler, {"ok": False, "msg": "html 或 title 长度超过限制"}, 400)
                    return True
                f_html = furigana.add_furigana_to_html(raw_html_str)
                f_title = furigana.add_furigana_to_text(raw_title_str) if raw_title_str else ""
                _send_json_resp(handler, {"ok": True, "title": f_title, "furigana_html": f_html})
                return True

            _send_json_resp(handler, {"ok": False, "msg": "缺少 id 或 html 参数"}, 400)
        except Exception as e:
            _send_json_resp(handler, {"ok": False, "msg": f"生成振假名异常: {e}"}, 500)
        return True

    # 8. 博客静态媒体流服务
    if sub.startswith("blog_media/"):
        rel_str = unquote(sub[len("blog_media/"):].replace("\\", "/"))
        rel = Path(rel_str)
        blog_root = BLOG_IMAGE_DIR.resolve()
        full = (blog_root / rel).resolve()
        if blog_root not in full.parents and full != blog_root:
            _send_json_resp(handler, {"ok": False, "errors": ["非法路径"]}, 403)
            return True
        if full == blog_root:
            _send_json_resp(handler, {"ok": False, "errors": ["非法路径"]}, 403)
            return True
        rel_parts = full.relative_to(blog_root).parts
        _allowed_media_exts = {
            ".jpg", ".jpeg", ".png", ".webp", ".gif",
            ".mp4", ".mov", ".m4a", ".mp3", ".aac", ".ogg", ".wav", ".webm",
        }
        if any(p.startswith(".") for p in rel_parts) or full.suffix.lower() not in _allowed_media_exts:
            _send_json_resp(handler, {"ok": False, "errors": ["非法路径"]}, 403)
            return True
        if not full.is_file() or full.stat().st_size <= 200:
            _send_json_resp(handler, {"ok": False, "errors": ["媒体不存在或已损坏"]}, 404)
            return True
        is_public = get_config().security.auth_archive_public
        blog_cc = "public, max-age=31536000, immutable" if is_public else "private, max-age=86400"
        if qp("thumb").lower() in ("1", "true", "yes"):
            from src.webui_modules.archive.thumbnails import get_or_create_thumbnail
            thumb_path = get_or_create_thumbnail(full)
            if thumb_path and thumb_path.is_file():
                serve_file_range(handler, thumb_path, cache_control=blog_cc)
                return True
        serve_file_range(handler, full, cache_control=blog_cc)
        return True

    return False
