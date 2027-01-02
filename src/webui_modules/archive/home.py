"""
src/webui_modules/archive/home.py — 首页聚合、统计指标与缓存服务
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import re
import sqlite3
import threading
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

from src import archive as _archive
from src.config.store import get_config
from src.webui_modules.archive import common as _archive_common
from src.webui_modules.archive.common import _send_json_resp

def get_blog_db() -> sqlite3.Connection:
    return _archive_common.get_blog_db()


def _probe_image_size(file_path: Path) -> tuple[int, int] | None:
    """只读图片文件头解析真实宽高（自动兼容 EXIF 旋转），失败返回 None。"""
    try:
        if not file_path.is_file():
            return None
        from PIL import Image, ExifTags
        with Image.open(file_path) as im:
            w, h = im.size
            try:
                exif = im.getexif()
                orient_key = next((k for k, v in ExifTags.TAGS.items() if v == "Orientation"), None)
                if orient_key and exif.get(orient_key) in (5, 6, 7, 8):
                    w, h = h, w
            except Exception:
                pass
            if w > 0 and h > 0:
                return int(w), int(h)
    except Exception:
        return None
    return None

_home_cache: dict | None = None
_home_cache_key: tuple[float, float, str] | None = None
_home_cache_condition = threading.Condition()
_home_cache_building = False




def _diversify_latest_pics(pool: list[dict[str, Any]], target_count: int) -> list[dict[str, Any]]:
    """按最新优先 + 成员轮询打散，避免同一成员连续发图霸占首页写真画廊。"""
    if not pool or target_count <= 0:
        return []
    seen_urls: set[str] = set()
    by_member: dict[str, list[dict[str, Any]]] = {}
    ordered = sorted(pool, key=lambda x: x.get("published_at", ""), reverse=True)
    for item in ordered:
        url = item.get("url") or ""
        if url:
            if url in seen_urls:
                continue
            seen_urls.add(url)
        raw_key = item.get("member") or item.get("member_display") or ""
        mem_key = re.sub(r"[\s_\u3000]+", "", str(raw_key)) or url
        by_member.setdefault(mem_key, []).append(item)

    result: list[dict[str, Any]] = []
    round_idx = 0
    while len(result) < target_count:
        round_items = [items[round_idx] for items in by_member.values() if round_idx < len(items)]
        if not round_items:
            break
        round_items.sort(key=lambda x: x.get("published_at", ""), reverse=True)
        for item in round_items:
            result.append(item)
            if len(result) >= target_count:
                break
        round_idx += 1
    return result


def _message_media_totals(members: list[dict]) -> dict[str, int]:
    """汇总 Message 媒体数量，保留分类明细供首页展示。"""
    pictures = sum(int((member.get("stats") or {}).get("pictures", 0) or 0) for member in members)
    videos = sum(int((member.get("stats") or {}).get("videos", 0) or 0) for member in members)
    voices = sum(int((member.get("stats") or {}).get("voices", 0) or 0) for member in members)
    return {
        "pictures": pictures,
        "videos": videos,
        "voices": voices,
        "total": pictures + videos + voices,
    }


def _blog_media_totals(blog_db: sqlite3.Connection | None) -> dict[str, int]:
    """统计博客实际图片数量，不把博客文章数当成媒体数。

    ``image_paths_json`` 是已归档的本地图片列表，``images_json`` 是原始
    图片列表。两者通常描述同一组图片，优先使用数量更完整的一组，和博客
    列表中的 ``image_count`` 保持一致；坏数据只影响对应文章，不阻断首页。
    """
    if blog_db is None:
        return {"pictures": 0, "total": 0}

    def _count(raw: object) -> int:
        try:
            values = json.loads(raw or "[]") if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            return 0
        if not isinstance(values, list):
            return 0
        return sum(1 for value in values if str(value or "").strip())

    try:
        has_null = blog_db.execute(
            "SELECT 1 FROM blog_posts WHERE image_count IS NULL LIMIT 1"
        ).fetchone()
        if has_null is None:
            fast_total = int(
                blog_db.execute(
                    "SELECT COALESCE(SUM(image_count), 0) FROM blog_posts WHERE image_count > 0"
                ).fetchone()[0]
                or 0
            )
            return {"pictures": fast_total, "total": fast_total}
    except (sqlite3.Error, TypeError, ValueError):
        pass

    total = 0
    try:
        rows = blog_db.execute(
            "SELECT images_json, image_paths_json FROM blog_posts"
        ).fetchall()
        for row in rows:
            total += max(_count(row[0]), _count(row[1]))
    except (sqlite3.Error, OSError, TypeError, ValueError):
        # 首页统计是辅助信息；博客列表本身仍可独立工作。
        return {"pictures": 0, "total": 0}
    return {"pictures": total, "total": total}


def _home_cache_key_for_request() -> tuple[float, float, str]:
    """返回首页聚合缓存键；数据文件更新时间变化时自动触发重建。"""
    try:
        db_mtime = _archive.get_db_path().stat().st_mtime
    except OSError:
        db_mtime = 0
    try:
        blog_mtime = Path("data/archive/blogs.db").stat().st_mtime
    except OSError:
        blog_mtime = 0
    return db_mtime, blog_mtime, datetime.now().strftime("%Y-%m-%d")


def _trigger_async_rebuild(cache_key: tuple[float, float, str]) -> None:
    """若当前没有后台任务正在构建，启动后台守护线程异步刷新首页缓存。"""
    global _home_cache_building
    with _home_cache_condition:
        if _home_cache_building:
            return
        _home_cache_building = True

    def _worker():
        try:
            class _DummyHandler:
                def __init__(self):
                    self.payload = None

                def _send_json(self, payload, _code=200):
                    self.payload = payload

            h = _DummyHandler()
            handle_home(h, "home", lambda **_: True, lambda: {})
        except Exception as exc:
            from src.logger import log_all
            log_all(f"⚠️ 后台异步刷新首页聚合缓存失败: {exc}", is_debug=True)
        finally:
            _release_home_cache()

    t = threading.Thread(target=_worker, name="ArchiveHomeRebuild", daemon=True)
    t.start()


def _acquire_home_cache(cache_key: tuple[float, float, str]) -> dict | None:
    """命中缓存则直接返回，否则确保只有一个请求执行昂贵的首页聚合。
    支持 Stale-While-Revalidate：命中旧缓存时立即秒级返回并在后台异步刷新。
    """
    global _home_cache_building
    with _home_cache_condition:
        # 1. 命中最新缓存直接返回
        if _home_cache is not None and _home_cache_key == cache_key:
            return _home_cache

        # 2. SWR：命中旧缓存，直接返回并异步触发重构
        if _home_cache is not None:
            stale_data = _home_cache
            _trigger_async_rebuild(cache_key)
            return stale_data

        # 3. 完全无缓存：等待或单飞执行构建
        while True:
            if _home_cache is not None and _home_cache_key == cache_key:
                return _home_cache
            if not _home_cache_building:
                _home_cache_building = True
                return None
            _home_cache_condition.wait()


def _release_home_cache() -> None:
    """释放首页聚合占用并唤醒等待的请求。"""
    global _home_cache_building
    with _home_cache_condition:
        _home_cache_building = False
        _home_cache_condition.notify_all()


def _load_latest_text_by_member(
    db: sqlite3.Connection,
    member_names: list[str],
    limit: int = 4,
) -> dict[str, list[dict]]:
    """一次查询每个成员的最新文本，避免首页聚合产生成员级 N+1 查询。"""
    latest: dict[str, list[dict]] = {name: [] for name in member_names}
    if not member_names or limit <= 0:
        return latest

    try:
        rows = db.execute(
            """
            SELECT id, member_dir, text, translation, published_at, updated_at
            FROM (
                SELECT id, member_dir, text, translation, published_at, updated_at,
                       ROW_NUMBER() OVER (
                           PARTITION BY member_dir
                           ORDER BY COALESCE(published_at, updated_at) DESC, id DESC
                       ) AS row_num
                FROM messages
                WHERE type = 'text'
                  AND text IS NOT NULL
                  AND trim(text) != ''
            )
            WHERE row_num <= ?
            ORDER BY member_dir, COALESCE(published_at, updated_at) DESC, id DESC
            """,
            (limit,),
        ).fetchall()
    except sqlite3.OperationalError:
        # 兼容旧版 SQLite；现代 SQLite 使用上面的窗口查询，旧版退回单次成员查询。
        for name in member_names:
            rows = db.execute(
                """
                SELECT id, text, translation, published_at, updated_at
                FROM messages
                WHERE member_dir = ?
                  AND type = 'text'
                  AND text IS NOT NULL
                  AND trim(text) != ''
                ORDER BY COALESCE(published_at, updated_at) DESC, id DESC
                LIMIT ?
                """,
                (name, limit),
            ).fetchall()
            latest[name] = [
                {
                    "id": row[0],
                    "text": row[1] or "",
                    "translation": row[2] or "",
                    "published_at": row[3] or row[4] or "",
                }
                for row in rows
            ]
        return latest

    for row in rows:
        latest.setdefault(row[1], []).append({
            "id": row[0],
            "text": row[2] or "",
            "translation": row[3] or "",
            "published_at": row[4] or row[5] or "",
        })
    return latest


def handle_home(handler, sub: str, guard_fn, read_body_json_fn) -> None:
    """处理首页聚合请求。"""
    global _home_cache, _home_cache_key
    cache_key = _home_cache_key_for_request()
    today_str = cache_key[2]

    # 检查本地 _home_cache
    if _home_cache is not None and _home_cache_key == cache_key:
        _send_json_resp(handler, _home_cache)
        return

    monitor_names = {}
    for m in get_config().monitor.monitor_list:
        norm = m.get("m_name", "").replace(" ", "").replace("　", "").replace("_", "")
        monitor_names[norm] = m.get("m_name", "")

    now_dt = datetime.now()
    tomorrow_str = (now_dt + timedelta(days=1)).strftime("%Y-%m-%d")
    db = _archive.init_db()
    archive_members = _archive.list_members()
    from src import avatar_manager
    avatar_map = avatar_manager.get_member_avatar_map()

    members = []
    today_msg_cnt = 0
    this_week_msgs = 0
    last_week_msgs = 0
    months_by_member: dict[str, list[dict]] = {}
    types_by_member: dict[str, dict[str, int]] = {}
    latest_msgs_by_member: dict[str, list[dict]] = {}

    if db:
        try:
            r_td = db.execute(
                """
                SELECT COUNT(*) FROM messages
                WHERE (published_at >= ? AND published_at < ?)
                   OR (updated_at >= ? AND updated_at < ?)
                """,
                (today_str, tomorrow_str, today_str, tomorrow_str),
            ).fetchone()
            today_msg_cnt = r_td[0] if r_td else 0
            w0 = (now_dt - timedelta(days=7)).strftime("%Y-%m-%d")
            w1 = (now_dt - timedelta(days=14)).strftime("%Y-%m-%d")
            r_this = db.execute("SELECT COUNT(*) FROM messages WHERE published_at >= ?", (w0,)).fetchone()
            this_week_msgs = r_this[0] if r_this else 0
            r_last = db.execute("SELECT COUNT(*) FROM messages WHERE published_at >= ? AND published_at < ?", (w1, w0)).fetchone()
            last_week_msgs = r_last[0] if r_last else 0

            for r_m in db.execute("SELECT member_dir, year, month, COUNT(*) FROM messages GROUP BY member_dir, year, month ORDER BY member_dir, year DESC, month DESC").fetchall():
                md, y, mo, cnt = r_m[0], r_m[1], r_m[2], r_m[3]
                months_by_member.setdefault(md, []).append({"year": y, "month": mo, "count": cnt})

            for r_tc in db.execute("SELECT member_dir, type, COUNT(*) FROM messages GROUP BY member_dir, type").fetchall():
                md, mtype, cnt = r_tc[0], r_tc[1] or "text", r_tc[2]
                types_by_member.setdefault(md, {})[mtype] = cnt

            latest_msgs_by_member = _load_latest_text_by_member(db, archive_members, limit=4)
        except Exception:
            pass

    for name in archive_members:
        months = months_by_member.get(name) or _archive.list_months(name)
        total = sum(m["count"] for m in months)
        type_counts = types_by_member.get(name, {})
        monthly = [{"year": mo["year"], "month": mo["month"], "count": mo["count"]} for mo in months[:24]]
        first_date, last_date = "", ""
        if months:
            last = months[0]
            first = months[-1]
            first_date = f"{first['year']:04d}/{first['month']:02d}"
            last_date = f"{last['year']:04d}/{last['month']:02d}"

        stats = {
            "total": total, "months": len(months),
            "pictures": type_counts.get("picture", 0) + type_counts.get("image", 0),
            "videos": type_counts.get("video", 0), "voices": type_counts.get("voice", 0),
            "texts": type_counts.get("text", 0), "first_date": first_date, "last_date": last_date,
        }
        if months:
            stats["this_month"] = months[0]["count"]

        norm = name.replace(" ", "").replace("　", "").replace("_", "")
        display = monitor_names.get(norm) or name.replace("_", " ")
        group = _archive.infer_member_group(name)
        avatar = avatar_map.get(f"{group}:{norm}") or avatar_map.get(norm) or ""
        members.append({
            "name": name, "display": display, "group": group, "avatar": avatar,
            "stats": stats, "monthly": monthly, "days": {},
        })

    from src.sakamichi_roster import get_member_sort_tuple
    members.sort(key=lambda x: get_member_sort_tuple(x["group"], x["name"]))

    GROUP_INFO = {
        "nogizaka": {"name": "乃木坂46", "icon": "💜", "color": "#8b5cf6"},
        "sakurazaka": {"name": "樱坂46", "icon": "🌸", "color": "#ec4899"},
        "hinatazaka": {"name": "日向坂46", "icon": "🩵", "color": "#06b6d4"},
    }
    blog_groups = []
    total_blogs = 0
    total_blog_authors = 0
    recent_blogs = []
    blog_pics = []
    probe_paths: dict[str, Path] = {}
    today_blog_cnt = 0
    blog_this_week = 0

    def _encode_blog_media_url(rel_p: str) -> str:
        if not rel_p:
            return ""
        parts = rel_p.replace("\\", "/").strip("/").split("/")
        encoded_parts = [quote(p) for p in parts]
        return "/api/archive/blog_media/" + "/".join(encoded_parts)

    blog_db = get_blog_db()
    if blog_db:
        try:
            from src.webui_modules.archive.common import _blog_table_columns
            title_zh_col = "title_zh" if "title_zh" in _blog_table_columns(blog_db) else "'' AS title_zh"
            total_blogs = blog_db.execute("SELECT COUNT(*) FROM blog_posts").fetchone()[0]
            total_blog_authors = blog_db.execute("SELECT COUNT(DISTINCT author) FROM blog_posts").fetchone()[0]
            for gkey, gmeta in GROUP_INFO.items():
                row = blog_db.execute("SELECT COUNT(*), COUNT(DISTINCT author), MIN(date), MAX(date) FROM blog_posts WHERE group_key=?", (gkey,)).fetchone()
                count = row[0] if row else 0
                if count > 0:
                    lp_row = blog_db.execute(f"SELECT id, author, title, {title_zh_col}, date, image_paths_json FROM blog_posts WHERE group_key=? ORDER BY date DESC LIMIT 1", (gkey,)).fetchone()
                    latest_post = None
                    if lp_row:
                        lp = dict(lp_row)
                        imgs = json.loads(lp.get("image_paths_json") or "[]")
                        first_img = imgs[0].replace("\\", "/") if imgs and imgs[0] else ""
                        cover = _encode_blog_media_url(first_img) if first_img else ""
                        latest_post = {"id": lp["id"], "author": lp["author"], "title": lp["title"], "title_zh": lp.get("title_zh") or "", "date": lp["date"], "cover": cover}
                    blog_groups.append({
                        "key": gkey, "name": gmeta["name"], "icon": gmeta["icon"], "color": gmeta["color"],
                        "total": count, "author_count": row[1],
                        "first_date": (row[2] or "")[:7].replace("-", "/"),
                        "last_date": (row[3] or "")[:7].replace("-", "/"),
                        "latest_post": latest_post,
                    })

            for r in blog_db.execute(f"SELECT id, group_key, author, title, {title_zh_col}, date, image_paths_json FROM blog_posts ORDER BY date DESC LIMIT 24").fetchall():
                bp = dict(r)
                imgs = json.loads(bp.get("image_paths_json") or "[]")
                first_img = imgs[0].replace("\\", "/") if imgs and imgs[0] else ""
                cover = _encode_blog_media_url(first_img) if first_img else ""
                gname = GROUP_INFO.get(bp["group_key"], {}).get("name", bp["group_key"])
                gicon = GROUP_INFO.get(bp["group_key"], {}).get("icon", "📝")
                if len(recent_blogs) < 6:
                    recent_blogs.append({
                        "type": "blog", "id": bp["id"], "group_key": bp["group_key"],
                        "group_name": gname, "group_icon": gicon, "author": bp["author"],
                        "title": bp["title"], "title_zh": bp.get("title_zh") or "", "date": bp["date"], "cover": cover, "has_images": len(imgs) > 0,
                    })
                if cover:
                    thumb_url = f"{cover}?thumb=1" if "?" not in cover else f"{cover}&thumb=1"
                    clean_first = first_img.lstrip("/")
                    if clean_first.lower().startswith("data/blog_images/"):
                        clean_first = clean_first[len("data/blog_images/"):].lstrip("/")
                    probe_paths[cover] = Path(_archive_common.BLOG_IMAGE_DIR) / clean_first
                    blog_pics.append({
                        "type": "blog", "id": bp["id"], "group_key": bp["group_key"], "member": bp["author"],
                        "member_display": f"{gicon} {gname} · {bp['author']}", "text": bp["title"], "url": cover,
                        "thumb_url": thumb_url,
                        "w": None,
                        "h": None,
                        "published_at": bp["date"],
                        "year": int(bp["date"][:4]) if len(bp["date"]) >= 4 and bp["date"][:4].isdigit() else 2026,
                        "month": int(bp["date"][5:7]) if len(bp["date"]) >= 7 and bp["date"][5:7].isdigit() else 8,
                    })

            r_b_td = blog_db.execute(
                "SELECT COUNT(*) FROM blog_posts WHERE date >= ? AND date < ?",
                (today_str, tomorrow_str),
            ).fetchone()
            today_blog_cnt = r_b_td[0] if r_b_td else 0
            week_ago_str = (now_dt - timedelta(days=7)).strftime("%Y-%m-%d")
            r_b_wk = blog_db.execute("SELECT COUNT(*) FROM blog_posts WHERE date >= ?", (week_ago_str,)).fetchone()
            blog_this_week = r_b_wk[0] if r_b_wk else 0
        except Exception:
            pass

    def _ym(utc_str: str) -> tuple[int, int]:
        try:
            return (int(utc_str[:4]), int(utc_str[5:7]))
        except (ValueError, IndexError):
            return (2026, 1)

    def _fill_pic_size(item: dict[str, Any]) -> None:
        if item.get("w") and item.get("h"):
            return
        fp = probe_paths.get(item.get("url") or "")
        if not fp:
            return
        sz = _probe_image_size(fp)
        if sz:
            item["w"], item["h"] = sz

    msg_pics = []
    if db:
        try:
            for row in db.execute("SELECT id, member_name, text, local_file, published_at, updated_at, raw_json FROM messages WHERE type IN ('picture','image') AND local_file IS NOT NULL AND local_file != '' ORDER BY published_at DESC LIMIT 160").fetchall():
                rj = json.loads(row[6]) if row[6] else {}
                pub = row[4] or row[5] or ""
                norm_m = row[1].replace(" ", "").replace("　", "").replace("_", "")
                disp = monitor_names.get(norm_m) or row[1].replace("_", " ")
                canonical_m = _archive.member_dir_name(row[1])
                msg_url = f"/api/archive/media/{canonical_m}/{row[3]}"
                mw = rj.get("thumbnail_width")
                mh = rj.get("thumbnail_height")
                if not (mw and mh):
                    probe_paths[msg_url] = _archive.archive_root() / canonical_m / row[3]
                msg_pics.append({
                    "type": "msg", "member": canonical_m, "member_display": disp,
                    "id": row[0], "text": row[2] or "",
                    "url": msg_url,
                    "thumb_url": f"{msg_url}?thumb=1",
                    "w": mw, "h": mh,
                    "published_at": pub, "year": _ym(pub)[0], "month": _ym(pub)[1],
                })
        except Exception:
            pass

    raw_gallery_pool = msg_pics + blog_pics[:24]
    agg_pics = _diversify_latest_pics(raw_gallery_pool, target_count=30)
    for _pic in agg_pics:
        _fill_pic_size(_pic)

    # Curate up to 4 Hero Artbook covers disjoint from recent_pics[:12] when deeper archive photos exist.
    member_group_by_name: dict[str, str] = {}
    for m in members:
        member_group_by_name[m["name"]] = m["group"]
        member_group_by_name[m["display"]] = m["group"]

    top_gallery_urls = {p["url"] for p in agg_pics[:12] if p.get("url")}
    hero_candidates: list[dict[str, Any]] = []
    seen_candidate_urls: set[str] = set()

    if blog_db:
        try:
            from src.webui_modules.archive.common import _blog_table_columns
            hero_title_zh_col = "title_zh" if "title_zh" in _blog_table_columns(blog_db) else "'' AS title_zh"
            for gkey in ("nogizaka", "sakurazaka", "hinatazaka"):
                gname = GROUP_INFO.get(gkey, {}).get("name", gkey)
                gicon = GROUP_INFO.get(gkey, {}).get("icon", "📝")
                rows = blog_db.execute(
                    f"SELECT id, group_key, author, title, {hero_title_zh_col}, date, image_paths_json "
                    "FROM blog_posts WHERE group_key=? AND image_paths_json IS NOT NULL "
                    "AND image_paths_json != '' AND image_paths_json != '[]' "
                    "ORDER BY date DESC LIMIT 16",
                    (gkey,),
                ).fetchall()
                for r in rows:
                    bp = dict(r)
                    imgs = json.loads(bp.get("image_paths_json") or "[]")
                    first_img = imgs[0].replace("\\", "/") if imgs and imgs[0] else ""
                    cover = _encode_blog_media_url(first_img) if first_img else ""
                    if not cover or cover in top_gallery_urls or cover in seen_candidate_urls:
                        continue
                    seen_candidate_urls.add(cover)
                    thumb_url = f"{cover}?thumb=1" if "?" not in cover else f"{cover}&thumb=1"
                    clean_first = first_img.lstrip("/")
                    if clean_first.lower().startswith("data/blog_images/"):
                        clean_first = clean_first[len("data/blog_images/"):].lstrip("/")
                    b_size = _probe_image_size(Path(_archive_common.BLOG_IMAGE_DIR) / clean_first)
                    hero_candidates.append({
                        "type": "blog",
                        "id": bp["id"],
                        "group_key": bp["group_key"],
                        "member": bp["author"],
                        "member_display": f"{gicon} {gname} · {bp['author']}",
                        "text": bp["title"],
                        "url": cover,
                        "thumb_url": thumb_url,
                        "w": b_size[0] if b_size else None,
                        "h": b_size[1] if b_size else None,
                        "published_at": bp["date"],
                        "year": int(bp["date"][:4]) if len(bp["date"]) >= 4 and bp["date"][:4].isdigit() else 2026,
                        "month": int(bp["date"][5:7]) if len(bp["date"]) >= 7 and bp["date"][5:7].isdigit() else 8,
                    })
        except Exception:
            pass

    if db:
        try:
            older_rows = db.execute(
                "SELECT id, member_name, text, local_file, published_at, updated_at, raw_json "
                "FROM messages WHERE type IN ('picture','image') AND local_file IS NOT NULL AND local_file != '' "
                "ORDER BY published_at DESC LIMIT 60 OFFSET 160"
            ).fetchall()
            for row in older_rows:
                canonical_m = _archive.member_dir_name(row[1])
                msg_url = f"/api/archive/media/{canonical_m}/{row[3]}"
                if msg_url in top_gallery_urls or msg_url in seen_candidate_urls:
                    continue
                seen_candidate_urls.add(msg_url)
                rj = json.loads(row[6]) if row[6] else {}
                pub = row[4] or row[5] or ""
                norm_m = row[1].replace(" ", "").replace("　", "").replace("_", "")
                disp = monitor_names.get(norm_m) or row[1].replace("_", " ")
                mw = rj.get("thumbnail_width")
                mh = rj.get("thumbnail_height")
                if not (mw and mh):
                    local_media = _archive.archive_root() / canonical_m / row[3]
                    m_size = _probe_image_size(local_media)
                    if m_size:
                        mw, mh = m_size
                gkey = member_group_by_name.get(canonical_m) or member_group_by_name.get(disp) or _archive.infer_member_group(canonical_m)
                hero_candidates.append({
                    "type": "msg",
                    "group_key": gkey,
                    "member": canonical_m,
                    "member_display": disp,
                    "id": row[0],
                    "text": row[2] or "",
                    "url": msg_url,
                    "thumb_url": f"{msg_url}?thumb=1",
                    "w": mw,
                    "h": mh,
                    "published_at": pub,
                    "year": _ym(pub)[0],
                    "month": _ym(pub)[1],
                })
        except Exception:
            pass

    for extra_pic in agg_pics[12:] + raw_gallery_pool:
        u = extra_pic.get("url")
        if u and u not in top_gallery_urls and u not in seen_candidate_urls:
            seen_candidate_urls.add(u)
            copied = dict(extra_pic)
            _fill_pic_size(copied)
            if not copied.get("group_key"):
                copied["group_key"] = member_group_by_name.get(copied.get("member", ""), "")
            hero_candidates.append(copied)

    def _is_card_ratio(item: dict[str, Any]) -> bool:
        w = item.get("w") or 0
        h = item.get("h") or 0
        if w > 0 and h > 0:
            ratio = w / h
            return 0.55 <= ratio <= 0.88
        return False

    def _portrait_rank(item: dict[str, Any]) -> int:
        w = item.get("w") or 0
        h = item.get("h") or 0
        if w > 0 and h > 0:
            ratio = w / h
            if 0.55 <= ratio <= 0.88:
                return 0
            if h > w:
                return 1
            if h == w:
                return 2
            return 3
        return 2

    buckets: dict[str, list[dict[str, Any]]] = {
        "nogizaka": [],
        "sakurazaka": [],
        "hinatazaka": [],
        "other": [],
    }
    for cand in hero_candidates:
        gk = cand.get("group_key") or member_group_by_name.get(cand.get("member", ""), "")
        buckets[gk if gk in buckets else "other"].append(cand)
    for bucket in buckets.values():
        bucket.sort(key=lambda x: x.get("published_at", ""), reverse=True)
        bucket.sort(key=_portrait_rank)

    hero_pics: list[dict[str, Any]] = []
    picked_hero_urls: set[str] = set()
    picked_members: set[str] = set()
    bucket_order = ("nogizaka", "sakurazaka", "hinatazaka", "other")

    for require_card_ratio in (True, False):
        for allow_repeat_member in (False, True):
            while len(hero_pics) < 4:
                progressed = False
                for gk in bucket_order:
                    if len(hero_pics) >= 4:
                        break
                    for cand in buckets[gk]:
                        u = cand.get("url") or ""
                        if not u or u in picked_hero_urls:
                            continue
                        if require_card_ratio and not _is_card_ratio(cand):
                            continue
                        mem_key = (cand.get("member") or cand.get("member_display") or "").strip()
                        if not allow_repeat_member and mem_key and mem_key in picked_members:
                            continue
                        hero_pics.append(cand)
                        picked_hero_urls.add(u)
                        if mem_key:
                            picked_members.add(mem_key)
                        progressed = True
                        break
                if not progressed:
                    break

    if len(hero_pics) < 4:
        for fallback_pic in agg_pics[12:]:
            if len(hero_pics) >= 4:
                break
            u = fallback_pic.get("url") or ""
            if not u or u in picked_hero_urls:
                continue
            hero_pics.append(fallback_pic)
            picked_hero_urls.add(u)

    if not hero_pics:
        for fallback_pic in reversed(agg_pics):
            if len(hero_pics) >= 4:
                break
            u = fallback_pic.get("url") or ""
            if not u or u in picked_hero_urls:
                continue
            hero_pics.append(fallback_pic)
            picked_hero_urls.add(u)
    agg_msgs = []
    member_display_by_name = {m["name"]: m["display"] for m in members}
    for name in archive_members:
        for msg in latest_msgs_by_member.get(name, []):
            agg_msgs.append({
                "type": "msg", "member": name, "member_display": member_display_by_name.get(name, name),
                "id": msg["id"], "text": msg["text"], "translation": msg.get("translation", ""),
                "published_at": msg.get("published_at", ""),
                "year": _ym(msg.get("published_at", ""))[0], "month": _ym(msg.get("published_at", ""))[1],
            })

    for b in recent_blogs[:4]:
        agg_msgs.append({
            "type": "blog", "group_key": b["group_key"], "group_name": b["group_name"],
            "group_icon": b["group_icon"], "author": b["author"],
            "member_display": f"{b['group_icon']} {b['group_name']} · {b['author']}",
            "id": b["id"], "text": b["title"], "translation": "", "cover": b.get("cover", ""),
            "published_at": b["date"],
            "year": int(b["date"][:4]) if len(b["date"]) >= 4 and b["date"][:4].isdigit() else 2026,
            "month": int(b["date"][5:7]) if len(b["date"]) >= 7 and b["date"][5:7].isdigit() else 8,
        })

    recent_feed = sorted(agg_msgs, key=lambda x: x.get("published_at", ""), reverse=True)[:8]
    total_messages = sum(m["stats"]["total"] for m in members)
    media_totals = _message_media_totals(members)
    blog_media_totals = _blog_media_totals(blog_db)
    first_dates = [m["stats"]["first_date"] for m in members if m["stats"]["first_date"]] + [g["first_date"] for g in blog_groups if g["first_date"]]
    last_dates = [m["stats"]["last_date"] for m in members if m["stats"]["last_date"]] + [g["last_date"] for g in blog_groups if g["last_date"]]

    result = {
        "ok": True,
        "summary": {
            "total_messages": total_messages,
            "total_blogs": total_blogs,
            "total_all": total_messages + total_blogs,
            # 保留消息媒体分类字段；total_media 单独表示全站实际媒体数量。
            "total_pictures": media_totals["pictures"],
            "total_videos": media_totals["videos"],
            "total_voices": media_totals["voices"],
            "message_media_total": media_totals["total"],
            "blog_images_total": blog_media_totals["pictures"],
            "total_media": media_totals["total"] + blog_media_totals["total"],
            "member_count": len(members),
            "blog_group_count": len(blog_groups),
            "blog_author_count": total_blog_authors,
            "first_date": min(first_dates) if first_dates else "",
            "last_date": max(last_dates) if last_dates else "",
            "last_updated": max((p.get("published_at", "") for p in agg_pics), default=""),
            "today_stats": {"messages": today_msg_cnt, "blogs": today_blog_cnt, "total": today_msg_cnt + today_blog_cnt},
            "week_stats": {"this_week": this_week_msgs + blog_this_week, "last_week": last_week_msgs, "messages_week": this_week_msgs, "blogs_week": blog_this_week},
        },
        "members": members,
        "blog_groups": blog_groups,
        "recent_pics": agg_pics,
        "hero_pics": hero_pics,
        "recent_feed": recent_feed,
        "recent_blogs": recent_blogs[:6],
    }
    _home_cache = result
    _home_cache_key = cache_key
    _send_json_resp(handler, result)


def warm_home_cache(handle_archive_fn=None) -> bool:
    """后台预热首页聚合缓存；失败不影响 WebUI 启动。"""
    class _WarmupHandler:
        path = "/api/archive/home"
        headers = {}
        _pending_headers = []
        _pending_set_cookies = []

        def _send_json(self, payload, _code=200):
            self.payload = payload

    handler = _WarmupHandler()
    try:
        if handle_archive_fn is not None:
            handle_archive_fn(handler, "home", lambda **_: True, lambda: {})
        else:
            handle_home(handler, "home", lambda **_: True, lambda: {})
        return bool(getattr(handler, "payload", None))
    except Exception as exc:
        from src.logger import log_all
        log_all(f"⚠️ 首页缓存预热跳过: {type(exc).__name__}: {exc}", is_debug=True)
        return False


_JST = timezone(timedelta(hours=9))
_MMDD_RE = re.compile(r"^\d{2}-\d{2}$")
_GROUP_NAMES = {
    "nogizaka": "乃木坂46",
    "sakurazaka": "櫻坂46",
    "hinatazaka": "日向坂46",
}


def _jst_now() -> datetime:
    return datetime.now(_JST)


def _resolve_target_mmdd(handler) -> tuple[str, int]:
    now_jst = _jst_now()
    current_year = now_jst.year
    default_mmdd = now_jst.strftime("%m-%d")
    raw_path = str(getattr(handler, "path", "") or "")
    qs = parse_qs(urlparse(raw_path).query)
    raw_mmdd = (qs.get("mmdd") or [""])[0].strip()
    if raw_mmdd and _MMDD_RE.match(raw_mmdd):
        mm, dd = int(raw_mmdd[:2]), int(raw_mmdd[3:5])
        if 1 <= mm <= 12 and 1 <= dd <= 31:
            return raw_mmdd, current_year
    return default_mmdd, current_year


def _monitor_display_map() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for m in get_config().monitor.monitor_list:
            m_name = str(m.get("m_name", "") or "")
            norm = m_name.replace(" ", "").replace("　", "").replace("_", "")
            if norm:
                out[norm] = m_name
    except Exception:
        pass
    return out


def _safe_ym(date_str: str) -> tuple[int, int]:
    s = str(date_str or "")
    try:
        if "T" in s and s.endswith("Z"):
            dt = datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(_JST)
            return dt.year, dt.month
        if len(s) >= 7 and s[:4].isdigit() and s[5:7].isdigit():
            return int(s[:4]), int(s[5:7])
    except Exception:
        pass
    now_jst = _jst_now()
    return now_jst.year, now_jst.month


def _build_msg_memory_item(row: tuple, monitor_names: dict[str, str], current_year: int) -> dict[str, Any]:
    msg_id, member_name, msg_type, local_file, text, translation, pub_at, upd_at = row
    pub = str(pub_at or upd_at or "")
    yr, mo = _safe_ym(pub)
    norm_m = str(member_name or "").replace(" ", "").replace("　", "").replace("_", "")
    disp = monitor_names.get(norm_m) or str(member_name or "").replace("_", " ")
    canonical_m = _archive.member_dir_name(str(member_name or ""))
    group_key = _archive.infer_member_group(str(member_name or ""))
    mt = str(msg_type or "text")
    media_url = f"/api/archive/media/{quote(canonical_m)}/{quote(str(local_file))}" if local_file else ""
    thumb_url = f"{media_url}?thumb=1" if media_url and mt in ("picture", "image") else ""
    return {
        "type": "msg",
        "id": msg_id,
        "member": canonical_m,
        "member_display": disp,
        "group_key": group_key,
        "msg_type": mt,
        "text": str(text or ""),
        "translation": str(translation or ""),
        "url": media_url,
        "thumb_url": thumb_url,
        "published_at": pub,
        "year": yr,
        "month": mo,
        "years_ago": max(0, current_year - yr),
    }


def _build_blog_memory_item(row: tuple, has_title_zh: bool, current_year: int) -> dict[str, Any]:
    if has_title_zh:
        bid, gkey, author, title, title_zh, date_str, image_paths_raw = row
    else:
        bid, gkey, author, title, date_str, image_paths_raw = row
        title_zh = ""
    cover = ""
    try:
        imgs = json.loads(image_paths_raw or "[]")
        if isinstance(imgs, list) and imgs:
            first_img = str(imgs[0] or "").strip()
            if first_img:
                cover = _archive_common._blog_media_url(first_img)
    except Exception:
        cover = ""
    yr, mo = _safe_ym(str(date_str or ""))
    gk = str(gkey or "")
    t_orig = str(title or "")
    t_zh = str(title_zh or "")
    return {
        "type": "blog",
        "id": bid,
        "group_key": gk,
        "group_name": _GROUP_NAMES.get(gk, gk),
        "author": str(author or ""),
        "title": t_orig,
        "title_zh": t_zh,
        "text": t_zh or t_orig,
        "cover": cover,
        "url": cover,
        "thumb_url": f"{cover}?thumb=1" if cover else "",
        "published_at": str(date_str or ""),
        "year": yr,
        "month": mo,
        "years_ago": max(0, current_year - yr),
    }


def handle_on_this_day(handler) -> None:
    """返回往年今日（JST MM-DD）的消息与博客记忆，最多 10 条。"""
    mmdd, current_year = _resolve_target_mmdd(handler)
    monitor_names = _monitor_display_map()
    items: list[dict[str, Any]] = []

    db = _archive.init_db()
    if db:
        try:
            rows = db.execute(
                """
                SELECT id, member_name, type, local_file, text, translation, published_at, updated_at
                FROM messages
                WHERE substr(datetime(COALESCE(published_at, updated_at), '+9 hours'), 6, 5) = ?
                  AND CAST(substr(datetime(COALESCE(published_at, updated_at), '+9 hours'), 1, 4) AS INTEGER) < ?
                  AND (
                    (text IS NOT NULL AND trim(text) != '')
                    OR (local_file IS NOT NULL AND trim(local_file) != '')
                  )
                ORDER BY COALESCE(published_at, updated_at) DESC
                LIMIT 12
                """,
                (mmdd, current_year),
            ).fetchall()
            for row in rows:
                items.append(_build_msg_memory_item(row, monitor_names, current_year))
        except Exception:
            pass

    blog_db = get_blog_db()
    if blog_db:
        try:
            cols = _archive_common._blog_table_columns(blog_db)
            has_title_zh = "title_zh" in cols
            select_cols = (
                "id, group_key, author, title, title_zh, date, image_paths_json"
                if has_title_zh
                else "id, group_key, author, title, date, image_paths_json"
            )
            b_rows = blog_db.execute(
                f"""
                SELECT {select_cols}
                FROM blog_posts
                WHERE date IS NOT NULL AND date != ''
                  AND CASE
                    WHEN date LIKE '%T%' THEN substr(datetime(date, '+9 hours'), 6, 5)
                    ELSE substr(date, 6, 5)
                  END = ?
                  AND CAST(CASE
                    WHEN date LIKE '%T%' THEN substr(datetime(date, '+9 hours'), 1, 4)
                    ELSE substr(date, 1, 4)
                  END AS INTEGER) < ?
                ORDER BY date DESC
                LIMIT 8
                """,
                (mmdd, current_year),
            ).fetchall()
            for row in b_rows:
                items.append(_build_blog_memory_item(row, has_title_zh, current_year))
        except Exception:
            pass

    items.sort(key=lambda x: (int(x.get("year") or 0), str(x.get("published_at") or "")), reverse=True)
    items = items[:10]
    _send_json_resp(handler, {"ok": True, "mmdd": mmdd, "items": items, "total": len(items)})


def handle_random_memory(handler) -> None:
    """随机返回一条归档记忆（约 70% 消息 / 30% 博客，任一为空自动回退）。"""
    current_year = _jst_now().year
    monitor_names = _monitor_display_map()

    msg_count = 0
    db = _archive.init_db()
    if db:
        try:
            r = db.execute(
                """
                SELECT COUNT(*) FROM messages
                WHERE (text IS NOT NULL AND trim(text) != '')
                   OR (local_file IS NOT NULL AND trim(local_file) != '')
                """
            ).fetchone()
            msg_count = int(r[0] or 0) if r else 0
        except Exception:
            msg_count = 0

    blog_count = 0
    blog_db = get_blog_db()
    if blog_db:
        try:
            r = blog_db.execute("SELECT COUNT(*) FROM blog_posts").fetchone()
            blog_count = int(r[0] or 0) if r else 0
        except Exception:
            blog_count = 0

    if msg_count == 0 and blog_count == 0:
        _send_json_resp(handler, {"ok": True, "item": None})
        return

    pick_msg = False
    if msg_count > 0 and blog_count > 0:
        pick_msg = random.random() < 0.7
    elif msg_count > 0:
        pick_msg = True

    item: dict[str, Any] | None = None
    if pick_msg and db and msg_count > 0:
        try:
            offset = random.randrange(msg_count)
            row = db.execute(
                """
                SELECT id, member_name, type, local_file, text, translation, published_at, updated_at
                FROM messages
                WHERE (text IS NOT NULL AND trim(text) != '')
                   OR (local_file IS NOT NULL AND trim(local_file) != '')
                LIMIT 1 OFFSET ?
                """,
                (offset,),
            ).fetchone()
            if row:
                item = _build_msg_memory_item(row, monitor_names, current_year)
        except Exception:
            item = None

    if item is None and blog_db and blog_count > 0:
        try:
            cols = _archive_common._blog_table_columns(blog_db)
            has_title_zh = "title_zh" in cols
            select_cols = (
                "id, group_key, author, title, title_zh, date, image_paths_json"
                if has_title_zh
                else "id, group_key, author, title, date, image_paths_json"
            )
            offset = random.randrange(blog_count)
            row = blog_db.execute(
                f"SELECT {select_cols} FROM blog_posts LIMIT 1 OFFSET ?",
                (offset,),
            ).fetchone()
            if row:
                item = _build_blog_memory_item(row, has_title_zh, current_year)
        except Exception:
            item = None

    _send_json_resp(handler, {"ok": True, "item": item})


def handle_home_extras(handler, sub: str) -> bool:
    """派发首页增强子路由（那年今日、随机漫游）。"""
    if sub == "on_this_day":
        handle_on_this_day(handler)
        return True
    if sub == "random":
        handle_random_memory(handler)
        return True
    return False
