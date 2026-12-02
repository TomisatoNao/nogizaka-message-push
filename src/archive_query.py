"""
src/archive_query.py — 归档数据多维检索与日历统计分析引擎

将归档系统只读查询、FTS5 全文索引检索、粉丝信件查询与日历统计算法
从底层消息管道写入模块中抽离，降低单个模块复杂度，提升可测试性。
"""

from datetime import datetime
import json
from pathlib import Path
import sqlite3
import random
import time

from src.logger import log_all

_MEDIA_TYPES = ("picture", "image", "video", "voice", "audio")
_count_cache: dict[str, tuple[float, int]] = {}
_day_cache: dict[str, tuple[float, dict[str, dict[str, int]]]] = {}
_random_photo_counts_cache: dict[str, tuple[float, int, int]] = {}
_RANDOM_PHOTO_COUNTS_CACHE_TTL = 300.0
_msg_gallery_count_cache: dict[tuple, tuple[float, int]] = {}
_MSG_GALLERY_COUNT_CACHE_TTL = 300.0


def _get_archive_root() -> Path:
    from src.archive import archive_root
    return archive_root()


def _get_init_db() -> sqlite3.Connection | None:
    from src.archive import init_db
    return init_db()


def _get_has_fts5() -> bool:
    from src import archive
    return getattr(archive, "_has_fts5", False)


def get_existing_letter_ids(member_dir: str) -> set[int]:
    """获取指定成员已归档的所有信件 ID 集合。"""
    result: set[int] = set()
    for item in get_archive_letters(member_dir):
        try:
            if item.get("id") is not None:
                result.add(int(item["id"]))
        except (TypeError, ValueError):
            continue
    return result


def _get_legacy_letter_rows(member_dir: str) -> list[dict]:
    """读取历史 JSON 信件列表；无效或不可读文件按空列表处理。"""
    json_path = _get_archive_root() / member_dir / "letters" / "letters.json"
    if not json_path.exists():
        return []
    try:
        with json_path.open("r", encoding="utf-8") as f:
            rows = json.load(f)
        if not isinstance(rows, list):
            return []
        return [dict(item) for item in rows if isinstance(item, dict) and item.get("id") is not None]
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as ex:
        log_all(f"⚠️ 读取 letters.json 异常 ({member_dir}): {ex}", is_debug=True)
        return []


def get_archive_letters(member_dir: str) -> list[dict]:
    """合并 SQLite 和历史 JSON 中的信件记录（数据库字段优先，新在前）。"""
    by_id = {str(item["id"]): item for item in _get_legacy_letter_rows(member_dir)}

    conn = _get_init_db()
    if conn:
        try:
            rows = conn.execute("""
                SELECT id, group_id, member_name, member_dir, created_at, updated_at, text, file_url, local_file, thumbnail_url, is_favorite, raw_json
                FROM letters
                WHERE member_dir = ?
                ORDER BY created_at DESC;
            """, (member_dir,)).fetchall()
            for r in rows:
                item = by_id.setdefault(str(r[0]), {})
                item.update({
                    "id": r[0],
                    "group_id": r[1],
                    "member_name": r[2],
                    "member_dir": r[3],
                    "created_at": r[4],
                    "updated_at": r[5],
                    "text": r[6],
                    "file_url": r[7],
                    "local_file": r[8],
                    "thumbnail_url": r[9],
                    "is_favorite": bool(r[10]),
                })
        except Exception as ex:
            log_all(f"⚠️ 从 SQLite 读取信件失败 ({member_dir}): {ex}", is_debug=True)

    return sorted(
        by_id.values(),
        key=lambda item: item.get("created_at") or item.get("updated_at") or "",
        reverse=True,
    )


def get_archive_letter_member_dir(letter_id: int | str) -> str:
    """按信件 ID 查询成员目录，供兼容旧收藏请求体省略 member 的情况。"""
    conn = _get_init_db()
    if not conn:
        return ""
    try:
        row = conn.execute("SELECT member_dir FROM letters WHERE id = ?;", (letter_id,)).fetchone()
        return str(row[0]) if row and row[0] else ""
    except sqlite3.Error as ex:
        log_all(f"⚠️ 查询信件成员目录失败 ({letter_id}): {ex}", is_debug=True)
        return ""


def get_letters_count(member_dir: str) -> int:
    """返回 SQLite 与历史 JSON 合并去重后的信件数量。"""
    return len(get_archive_letters(member_dir))


def get_letters_counts(member_dirs: list[str] | tuple[str, ...]) -> dict[str, int]:
    """批量合并 SQLite 与历史 JSON 的信件 ID，避免遗漏旧归档或重复计数。"""
    names = [str(name) for name in member_dirs if name]
    if not names:
        return {}
    conn = _get_init_db()
    if conn:
        try:
            placeholders = ",".join("?" for _ in names)
            rows = conn.execute(
                f"SELECT member_dir, id FROM letters WHERE member_dir IN ({placeholders})",
                names,
            ).fetchall()
            ids_by_member = {name: set() for name in names}
            for member_dir, letter_id in rows:
                if letter_id is not None:
                    ids_by_member.setdefault(str(member_dir), set()).add(str(letter_id))
            for name in names:
                ids_by_member.setdefault(name, set()).update(
                    str(item["id"]) for item in _get_legacy_letter_rows(name)
                )
            return {name: len(ids_by_member.get(name, set())) for name in names}
        except sqlite3.Error as ex:
            log_all(f"⚠️ 批量查询信件数量异常: {ex}", is_debug=True)
    return {name: get_letters_count(name) for name in names}


def list_members() -> list[str]:
    """返回所有有归档消息的成员列表。优先从 SQLite 获取。"""
    conn = _get_init_db()
    if conn:
        try:
            rows = conn.execute("SELECT DISTINCT member_dir FROM messages ORDER BY member_dir ASC;").fetchall()
            if rows:
                return [r[0] for r in rows]
        except sqlite3.Error as ex:
            log_all(f"⚠️ 查询归档成员列表异常: {ex}", is_debug=True)

    root = _get_archive_root()
    if not root.is_dir():
        return []
    return sorted(d.name for d in root.iterdir() if d.is_dir() and not d.name.startswith("."))


def _month_count(json_path: Path) -> int:
    try:
        mtime = json_path.stat().st_mtime
    except OSError:
        return 0
    key = str(json_path)
    cached = _count_cache.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            count = len(json.load(f))
    except (OSError, ValueError):
        count = 0
    _count_cache[key] = (mtime, count)
    return count


def list_months(
    member_dir: str,
    type_filter: set[str] | None = None,
    id_filter: set[str] | None = None,
) -> list[dict]:
    """返回 [{year, month, count}]，新的在前。支持 mtime 缓存与类型/收藏复合统计。"""
    root = _get_archive_root() / member_dir
    base_months: list[dict] = []
    if root.is_dir():
        for year_dir in sorted((d for d in root.iterdir() if d.is_dir() and d.name.isdigit()), reverse=True):
            for month_dir in sorted((d for d in year_dir.iterdir() if d.is_dir() and d.name.isdigit()), reverse=True):
                json_path = month_dir / "messages.json"
                if not json_path.is_file():
                    continue
                base_months.append({
                    "year": int(year_dir.name),
                    "month": int(month_dir.name),
                    "count": _month_count(json_path),
                })
    if not base_months:
        conn = _get_init_db()
        if conn:
            try:
                rows = conn.execute("""
                    SELECT year, month, COUNT(*) FROM messages
                    WHERE member_dir = ?
                    GROUP BY year, month
                    ORDER BY year DESC, month DESC;
                """, (member_dir,)).fetchall()
                if rows:
                    base_months = [{"year": r[0], "month": r[1], "count": r[2]} for r in rows]
            except Exception:
                pass

    if not base_months:
        return []

    # 若没有任何筛选条件，直接返回基础月份统计
    if type_filter is None and id_filter is None:
        return base_months

    # 若指定了收藏 ID 过滤且集合为空，各月份计数均为 0
    if id_filter is not None and len(id_filter) == 0:
        return [{"year": m["year"], "month": m["month"], "count": 0} for m in base_months]

    counts_map: dict[tuple[int, int], int] | None = {}
    conn = _get_init_db()
    if conn:
        try:
            if id_filter is not None:
                chunk = list(id_filter)
                for start in range(0, len(chunk), 400):
                    sub_ids = chunk[start:start + 400]
                    placeholders = ",".join("?" for _ in sub_ids)
                    params: list[any] = [member_dir, *sub_ids]
                    sql = f"SELECT year, month, COUNT(*) FROM messages WHERE member_dir = ? AND id IN ({placeholders})"
                    if type_filter:
                        t_placeholders = ",".join("?" for _ in type_filter)
                        sql += f" AND type IN ({t_placeholders})"
                        params.extend(list(type_filter))
                    sql += " GROUP BY year, month;"
                    rows = conn.execute(sql, params).fetchall()
                    for y, mo, c in rows:
                        counts_map[(y, mo)] = counts_map.get((y, mo), 0) + c
            else:
                placeholders = ",".join("?" for _ in type_filter)
                rows = conn.execute(
                    f"SELECT year, month, COUNT(*) FROM messages WHERE member_dir = ? AND type IN ({placeholders}) GROUP BY year, month;",
                    [member_dir, *type_filter],
                ).fetchall()
                for y, mo, c in rows:
                    counts_map[(y, mo)] = c
        except Exception as e:
            log_all(f"⚠️ SQLite 复合月份计数失败，降级扫描 JSON: {e}", is_debug=True)
            counts_map = None

    if counts_map is None:
        counts_map = {}
        for m in base_months:
            json_path = root / str(m["year"]) / f"{m['month']:02d}" / "messages.json"
            if not json_path.is_file():
                json_path = root / str(m["year"]) / str(m["month"]) / "messages.json"
            if not json_path.is_file():
                continue
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    msgs = json.load(f)
            except (OSError, ValueError):
                msgs = []
            c = 0
            for msg in msgs:
                if id_filter is not None and str(msg.get("id")) not in id_filter:
                    continue
                if type_filter is not None and msg.get("type") not in type_filter:
                    continue
                c += 1
            counts_map[(m["year"], m["month"])] = c

    return [
        {"year": m["year"], "month": m["month"], "count": counts_map.get((m["year"], m["month"]), 0)}
        for m in base_months
    ]


def _jst_date(utc_str: str) -> str:
    """UTC 时间串 → JST 日期串 YYYY-MM-DD（解析失败返回空串）。"""
    try:
        dt = datetime.strptime(utc_str, "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError):
        return ""
    from datetime import timedelta
    return (dt + timedelta(hours=9)).strftime("%Y-%m-%d")


def day_counts(
    member_dir: str,
    type_filter: set[str] | None = None,
    id_filter: set[str] | None = None,
) -> dict[str, int]:
    """全档按 JST 日期统计消息数（日历视图用），支持类型与收藏复合过滤。
    type_filter 为 None 统计全部类型，否则只计入指定类型集合。
    id_filter 为 None 统计全部消息，否则只计入指定 ID 集合（如用户收藏）。"""
    out: dict[str, int] = {}
    if id_filter is not None and len(id_filter) == 0:
        return out

    if id_filter is not None:
        conn = _get_init_db()
        if conn:
            try:
                chunk = list(id_filter)
                for start in range(0, len(chunk), 400):
                    sub_ids = chunk[start:start + 400]
                    placeholders = ",".join("?" for _ in sub_ids)
                    params: list[any] = [member_dir, *sub_ids]
                    sql = f"SELECT published_at, updated_at, type FROM messages WHERE member_dir = ? AND id IN ({placeholders})"
                    if type_filter:
                        t_placeholders = ",".join("?" for _ in type_filter)
                        sql += f" AND type IN ({t_placeholders})"
                        params.extend(list(type_filter))
                    rows = conn.execute(sql, params).fetchall()
                    for r in rows:
                        d = _jst_date(r[0] or r[1] or "")
                        if d:
                            out[d] = out.get(d, 0) + 1
                return out
            except Exception as e:
                log_all(f"⚠️ SQLite 复合日历统计失败，降级扫描 JSON: {e}", is_debug=True)

        root = _get_archive_root() / member_dir
        if not root.is_dir():
            return out
        for json_path in root.glob("[0-9]*/[0-9]*/messages.json"):
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    msgs = json.load(f)
            except (OSError, ValueError):
                continue
            for m in msgs:
                if str(m.get("id")) not in id_filter:
                    continue
                if type_filter is not None and m.get("type") not in type_filter:
                    continue
                d = _jst_date(m.get("published_at") or m.get("updated_at", ""))
                if d:
                    out[d] = out.get(d, 0) + 1
        return out

    # id_filter is None: 常规统计模式（优先走 SQLite 原生毫秒级聚合，无 DB 或未建表时降级扫描 JSON）
    conn = _get_init_db()
    if conn:
        try:
            sql = (
                "SELECT date(COALESCE(published_at, updated_at), '+9 hours') AS d, COUNT(*) "
                "FROM messages WHERE member_dir = ? AND COALESCE(published_at, updated_at) IS NOT NULL"
            )
            params: list[any] = [member_dir]
            if type_filter:
                t_placeholders = ",".join("?" for _ in type_filter)
                sql += f" AND type IN ({t_placeholders})"
                params.extend(list(type_filter))
            sql += " GROUP BY d"
            rows = conn.execute(sql, params).fetchall()
            if rows:
                for r in rows:
                    if r[0]:
                        out[r[0]] = r[1]
                return out
            # 若 rows 为空，判断该成员在 messages 表中是否已有记录；若确实存在则说明该成员该筛选下为 0，否则降级
            has_member = conn.execute(
                "SELECT 1 FROM messages WHERE member_dir = ? LIMIT 1",
                (member_dir,),
            ).fetchone()
            if has_member:
                return out
        except Exception as e:
            log_all(f"⚠️ SQLite 常规日历统计失败，降级扫描 JSON: {e}", is_debug=True)

    root = _get_archive_root() / member_dir
    if not root.is_dir():
        return out
    for json_path in root.glob("[0-9]*/[0-9]*/messages.json"):
        try:
            mtime = json_path.stat().st_mtime
        except OSError:
            continue
        key = str(json_path)
        cached = _day_cache.get(key)
        if cached and cached[0] == mtime:
            month_counts = cached[1]
        else:
            month_counts = {}
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    msgs = json.load(f)
            except (OSError, ValueError):
                msgs = []
            for m in msgs:
                d = _jst_date(m.get("published_at") or m.get("updated_at", ""))
                if d:
                    by_type = month_counts.setdefault(d, {})
                    t = m.get("type", "text")
                    by_type[t] = by_type.get(t, 0) + 1
            _day_cache[key] = (mtime, month_counts)
        for d, by_type in month_counts.items():
            n = sum(c for t, c in by_type.items()
                    if type_filter is None or t in type_filter)
            if n:
                out[d] = out.get(d, 0) + n
    return out


def search(member_dir: str, query: str, type_filter: set[str] | None = None,
           limit: int = 500, order: str = "desc",
           id_filter: set[str] | None = None) -> list[dict]:
    """跨月搜索：优先使用 SQLite 原生 SQL 子串匹配，无 DB 或被 mock 时降级为 JSON 遍历。
    原文与译文都参与匹配，空格分词取 AND 语义。
    返回附加 _year/_month 字段的消息列表，最多 limit 条。

    ``order`` 仅接受 ``asc`` / ``desc``。默认新消息在前，保持搜索接口
    原有行为；Web UI 会将用户选择的阅读顺序显式传入。
    """
    terms = [t.lower() for t in query.split() if t.strip()]
    if not terms:
        return []
    if id_filter is not None and not id_filter:
        return []
    if order not in {"asc", "desc"}:
        order = "desc"

    from src import archive
    is_mocked = getattr(archive, "list_months", None) is not getattr(archive, "_ORIGINAL_LIST_MONTHS", None)
    if not is_mocked:
        conn = _get_init_db()
        if conn:
            try:
                possible_dirs = {
                    member_dir,
                    member_dir.replace("_", ""),
                    member_dir.replace(" ", ""),
                    member_dir.replace("　", ""),
                    member_dir.replace("_", " "),
                    member_dir.replace(" ", "_"),
                }
                try:
                    from src.archive import member_dir_name
                    possible_dirs.add(member_dir_name(member_dir))
                except Exception:
                    pass
                dir_list = [d for d in possible_dirs if d]

                placeholders_dirs = ",".join("?" * len(dir_list))
                where_member = f"(member_dir IN ({placeholders_dirs}) OR member_name IN ({placeholders_dirs}))"
                member_params: list[str | int] = list(dir_list) + list(dir_list)

                has_member = conn.execute(
                    f"SELECT 1 FROM messages WHERE {where_member} LIMIT 1;",
                    member_params
                ).fetchone()

                if has_member:
                    where_clauses = [where_member]
                    params: list[str | int] = list(member_params)

                    if type_filter:
                        placeholders_types = ",".join("?" * len(type_filter))
                        where_clauses.append(f"type IN ({placeholders_types})")
                        params.extend(list(type_filter))

                    for t in terms:
                        escaped_t = t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                        pat = f"%{escaped_t}%"
                        where_clauses.append(
                            "(lower(COALESCE(text, '')) LIKE ? ESCAPE '\\' OR "
                            "lower(COALESCE(translation, '')) LIKE ? ESCAPE '\\' OR "
                            "lower(COALESCE(tags, '')) LIKE ? ESCAPE '\\')"
                        )
                        params.extend([pat, pat, pat])

                    direction = "ASC" if order == "asc" else "DESC"
                    sql = f"""
                        SELECT id, raw_json, year, month
                        FROM messages
                        WHERE {' AND '.join(where_clauses)}
                        ORDER BY updated_at {direction}, id {direction}
                    """
                    if id_filter is None:
                        sql += " LIMIT ?"
                        params.append(limit)

                    cursor = conn.cursor()
                    cursor.execute(sql, params)
                    results = []
                    if id_filter is None:
                        for _msg_id, raw, yr, mo in cursor.fetchall():
                            try:
                                msg = json.loads(raw)
                                results.append({**msg, "_year": yr, "_month": mo})
                            except (ValueError, TypeError):
                                continue
                    else:
                        # Apply personal favorite filtering before the API's 500-result
                        # cap. Stream in bounded batches instead of building a potentially
                        # huge SQL IN clause or materializing every search hit at once.
                        while True:
                            batch = cursor.fetchmany(256)
                            if not batch:
                                break
                            for msg_id, raw, yr, mo in batch:
                                if str(msg_id) not in id_filter:
                                    continue
                                try:
                                    msg = json.loads(raw)
                                except (ValueError, TypeError):
                                    continue
                                results.append({**msg, "_year": yr, "_month": mo})
                                if len(results) >= limit:
                                    return results
                    return results
            except Exception as e:
                log_all(f"⚠️ SQLite 搜索异常，降级回 JSON 文件匹配: {e}", is_debug=True)

    list_months_fn = getattr(archive, "list_months", list_months)
    load_month_fn = getattr(archive, "load_month", None)
    if load_month_fn is None:
        from src.archive import load_month as load_month_fn
    results: list[dict] = []
    month_list = list(list_months_fn(member_dir))
    if order == "asc":
        month_list.reverse()
    for m in month_list:
        msgs = load_month_fn(member_dir, m["year"], m["month"])
        iterable = msgs if order == "asc" else reversed(msgs)
        for msg in iterable:
            if id_filter is not None:
                msg_id = msg.get("id")
                if msg_id is None or str(msg_id) not in id_filter:
                    continue
            if type_filter and msg.get("type") not in type_filter:
                continue
            haystack = "\n".join([
                msg.get("text") or "",
                msg.get("_translation") or "",
                msg.get("_tags") or "",
                msg.get("_custom_tags") or "",
            ]).lower()
            if all(t in haystack for t in terms):
                results.append({**msg, "_year": m["year"], "_month": m["month"]})
                if len(results) >= limit:
                    return results
    return results


def load_archived_ids(m_name: str) -> tuple[set[str], set[str]]:
    """返回 (已归档 ID, 媒体下载失败的 ID)。回填工具用于跳过与重试。"""
    from src.archive import _member_root
    root = _member_root(m_name)
    ok_ids: set[str] = set()
    fail_ids: set[str] = set()
    if not root.is_dir():
        return ok_ids, fail_ids
    for json_path in root.glob("[0-9]*/[0-9]*/messages.json"):
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                msgs = json.load(f)
        except (OSError, ValueError):
            continue
        for m in msgs:
            mid = str(m.get("id", ""))
            if not mid:
                continue
            incomplete = (
                m.get("_download_failed")
                or (m.get("type") in _MEDIA_TYPES and m.get("file") and not m.get("_local_file"))
            )
            (fail_ids if incomplete else ok_ids).add(mid)
    return ok_ids, fail_ids


def _get_random_photo_counts(member_dir: str | None = None) -> tuple[int, int]:
    """获取指定成员在消息与博客中的有效照片数量 (count_msg, count_blog)。"""
    cache_key = member_dir or ""
    now = time.monotonic()
    cached = _random_photo_counts_cache.get(cache_key)
    if cached and (now - cached[0]) < _RANDOM_PHOTO_COUNTS_CACHE_TTL:
        return cached[1], cached[2]

    c_msg = 0
    c_blog = 0

    conn_msg = _get_init_db()
    if conn_msg:
        try:
            m_sql = "SELECT COUNT(*) FROM messages WHERE type IN ('picture', 'image') AND local_file IS NOT NULL AND local_file != ''"
            m_params: list[object] = []
            if member_dir:
                m_sql += " AND member_dir = ?"
                m_params.append(member_dir)
            c_msg = conn_msg.execute(m_sql, m_params).fetchone()[0]
        except Exception as ex:
            log_all(f"⚠️ 统计消息图片数量异常: {ex}", is_debug=True)

    try:
        from src.blog_fetcher import init_blog_db
        blog_db = init_blog_db()
        if blog_db:
            norm_m = member_dir.replace(" ", "").replace("　", "").replace("_", "") if member_dir else ""
            b_where = ["((image_paths_json IS NOT NULL AND image_paths_json != '[]' AND image_paths_json != '') OR (images_json IS NOT NULL AND images_json != '[]' AND images_json != ''))"]
            b_params: list[object] = []
            if norm_m:
                from src.webui_modules.archive.common import _get_matching_blog_authors
                matched = _get_matching_blog_authors(blog_db, norm_m)
                if matched:
                    placeholders = ", ".join(["?"] * len(matched))
                    b_where.append(f"author IN ({placeholders})")
                    b_params.extend(matched)
                else:
                    b_where.append("1=0")
            try:
                # 优先走 image_count 覆盖索引（<2ms），避免全表扫描 372MB blogs.db 并逐行解析 JSON
                fast_where = ["image_count > 0"]
                fast_params: list[object] = []
                if norm_m:
                    if matched:
                        placeholders = ", ".join(["?"] * len(matched))
                        fast_where.append(f"author IN ({placeholders})")
                        fast_params.extend(matched)
                    else:
                        fast_where.append("1=0")
                has_null = blog_db.execute("SELECT 1 FROM blog_posts WHERE image_count IS NULL LIMIT 1").fetchone()
                if has_null is None:
                    r = blog_db.execute(
                        f"SELECT COALESCE(SUM(image_count), 0) FROM blog_posts WHERE {' AND '.join(fast_where)};",
                        fast_params,
                    ).fetchone()[0]
                    c_blog = int(r or 0)
                else:
                    raise sqlite3.OperationalError("image_count_incomplete")
            except Exception:
                try:
                    b_sql = f"""
                        SELECT SUM(json_array_length(CASE WHEN image_paths_json IS NOT NULL AND image_paths_json != '[]' AND image_paths_json != '' THEN image_paths_json ELSE images_json END))
                        FROM blog_posts
                        WHERE {' AND '.join(b_where)};
                    """
                    r = blog_db.execute(b_sql, b_params).fetchone()[0]
                    c_blog = int(r or 0)
                except Exception:
                    cnt_posts = blog_db.execute(f"SELECT COUNT(*) FROM blog_posts WHERE {' AND '.join(b_where)};", b_params).fetchone()[0]
                    c_blog = int(cnt_posts or 0) * 3
    except Exception as ex:
        log_all(f"⚠️ 统计博客图片数量异常: {ex}", is_debug=True)

    _random_photo_counts_cache[cache_key] = (now, c_msg, c_blog)
    return c_msg, c_blog


def _draw_message_photo(member_dir: str | None = None) -> dict | None:
    """从 archive.db 随机抽选一张本地存在的照片消息。"""
    conn = _get_init_db()
    if not conn:
        return None

    root = _get_archive_root()
    params: list[object] = []
    id_sql = """
        SELECT rowid
        FROM messages
        WHERE type IN ('picture', 'image') AND local_file IS NOT NULL AND local_file != ''
    """
    if member_dir:
        id_sql += " AND member_dir = ?"
        params.append(member_dir)

    try:
        candidate_rowids = [r[0] for r in conn.execute(id_sql, params).fetchall()]
        if not candidate_rowids:
            return None
        sampled = random.sample(candidate_rowids, min(20, len(candidate_rowids)))
        placeholders = ", ".join(["?"] * len(sampled))
        rows = conn.execute(
            f"""
            SELECT id, member_name, member_dir, published_at, updated_at, text, translation, local_file, raw_json
            FROM messages
            WHERE rowid IN ({placeholders});
            """,
            sampled,
        ).fetchall()
        random.shuffle(rows)
        for r in rows:
            m_dir = r[2]
            rel = r[7]
            full_path = root / m_dir / rel
            if full_path.is_file() and full_path.stat().st_size > 0:
                rj = {}
                if r[8]:
                    try:
                        rj = json.loads(r[8])
                    except (ValueError, TypeError):
                        pass
                pub = r[3] or r[4] or ""
                return {
                    "id": str(r[0]),
                    "source": "message",
                    "member_name": str(r[1]),
                    "member_dir": m_dir,
                    "published_at": pub,
                    "text": str(r[5] or "").strip(),
                    "translation": str(r[6] or "").strip(),
                    "local_file": rel,
                    "abs_path": full_path.resolve(),
                    "url": f"/api/archive/media/{m_dir}/{rel}",
                    "width": rj.get("thumbnail_width"),
                    "height": rj.get("thumbnail_height"),
                }
    except Exception as ex:
        log_all(f"⚠️ 随机抽取消息照片异常: {ex}", is_debug=True)

    return None


def _draw_blog_photo(member_dir: str | None = None) -> dict | None:
    """从 blogs.db 随机抽选一张博客配图（支持本地文件与远程官方图片降级）。"""
    try:
        from src.blog_fetcher import BLOG_IMAGE_DIR, init_blog_db
        blog_db = init_blog_db()
        if not blog_db:
            return None

        norm_m = member_dir.replace(" ", "").replace("　", "").replace("_", "") if member_dir else ""
        b_where = ["image_paths_json IS NOT NULL AND image_paths_json != '[]' AND image_paths_json != ''"]
        b_params: list[object] = []
        if norm_m:
            from src.webui_modules.archive.common import _get_matching_blog_authors
            matched = _get_matching_blog_authors(blog_db, norm_m)
            if matched:
                placeholders = ", ".join(["?"] * len(matched))
                b_where.append(f"author IN ({placeholders})")
                b_params.extend(matched)
            else:
                b_where.append("1=0")

        # 优先通过 image_count > 0 覆盖索引抽取候选主键，再按主键回表，避免在 372MB 大表上 ORDER BY RANDOM()
        b_rows = []
        try:
            fast_where = ["image_count > 0"]
            fast_params: list[object] = []
            if norm_m:
                if matched:
                    placeholders = ", ".join(["?"] * len(matched))
                    fast_where.append(f"author IN ({placeholders})")
                    fast_params.extend(matched)
                else:
                    fast_where.append("1=0")
            has_null = blog_db.execute("SELECT 1 FROM blog_posts WHERE image_count IS NULL LIMIT 1").fetchone()
            if has_null is not None:
                raise sqlite3.OperationalError("image_count_incomplete")
            cand_ids = [
                r[0]
                for r in blog_db.execute(
                    f"SELECT id FROM blog_posts WHERE {' AND '.join(fast_where)};",
                    fast_params,
                ).fetchall()
            ]
            if cand_ids:
                sampled_ids = random.sample(cand_ids, min(24, len(cand_ids)))
                id_ph = ", ".join(["?"] * len(sampled_ids))
                b_rows = blog_db.execute(
                    f"""
                    SELECT id, group_key, author, title, date, image_paths_json
                    FROM blog_posts
                    WHERE id IN ({id_ph})
                      AND image_paths_json IS NOT NULL AND image_paths_json != '[]' AND image_paths_json != '';
                    """,
                    sampled_ids,
                ).fetchall()
                random.shuffle(b_rows)
        except sqlite3.OperationalError:
            b_sql = f"""
                SELECT id, group_key, author, title, date, image_paths_json
                FROM blog_posts
                WHERE {' AND '.join(b_where)}
                ORDER BY RANDOM() LIMIT 20;
            """
            b_rows = blog_db.execute(b_sql, b_params).fetchall()
        for br in b_rows:
            paths = json.loads(br[5]) if br[5] else []
            valid_paths = [p for p in paths if p]
            random.shuffle(valid_paths)
            for p in valid_paths:
                clean_p = str(p).replace(chr(92), "/")
                full_p = BLOG_IMAGE_DIR / Path(clean_p)
                if full_p.is_file() and full_p.stat().st_size > 200:
                    return {
                        "id": f"blog_{br[0]}",
                        "source": "blog",
                        "member_name": member_dir or str(br[2]),
                        "member_dir": member_dir or str(br[2]),
                        "published_at": br[4] or "",
                        "text": str(br[3] or "").strip(),
                        "translation": "",
                        "local_file": clean_p,
                        "abs_path": full_p.resolve(),
                        "remote_url": "",
                        "url": f"/api/archive/blog_media/{clean_p}",
                        "width": None,
                        "height": None,
                    }

        # 若无本地博客图片且指定了成员，尝试抽取带有远程配图的博客
        if norm_m:
            from src.webui_modules.archive.common import _get_matching_blog_authors
            matched = _get_matching_blog_authors(blog_db, norm_m)
            if matched:
                placeholders = ", ".join(["?"] * len(matched))
                try:
                    cand_r = [
                        r[0]
                        for r in blog_db.execute(
                            f"SELECT id FROM blog_posts WHERE image_count > 0 AND author IN ({placeholders});",
                            matched,
                        ).fetchall()
                    ]
                    if cand_r:
                        sampled_r = random.sample(cand_r, min(20, len(cand_r)))
                        r_ph = ", ".join(["?"] * len(sampled_r))
                        r_rows = blog_db.execute(
                            f"""
                            SELECT id, group_key, author, title, date, images_json
                            FROM blog_posts
                            WHERE id IN ({r_ph})
                              AND images_json IS NOT NULL AND images_json != '[]' AND images_json != '';
                            """,
                            sampled_r,
                        ).fetchall()
                        random.shuffle(r_rows)
                    else:
                        r_rows = []
                except sqlite3.OperationalError:
                    r_sql = f"""
                        SELECT id, group_key, author, title, date, images_json
                        FROM blog_posts
                        WHERE images_json IS NOT NULL AND images_json != '[]' AND images_json != ''
                          AND author IN ({placeholders})
                        ORDER BY RANDOM() LIMIT 20;
                    """
                    r_rows = blog_db.execute(r_sql, matched).fetchall()
            else:
                r_rows = []
            for rr in r_rows:
                imgs = json.loads(rr[5]) if rr[5] else []
                valid_imgs = [
                    u for u in imgs
                    if u and (str(u).startswith("http://") or str(u).startswith("https://"))
                    and "_pre/blog" not in str(u) and "img.nogizaka46.com" not in str(u)
                ]
                random.shuffle(valid_imgs)
                for img_url in valid_imgs:
                    return {
                        "id": f"blog_remote_{rr[0]}",
                        "source": "blog",
                        "member_name": member_dir or str(rr[2]),
                        "member_dir": member_dir or str(rr[2]),
                        "published_at": rr[4] or "",
                        "text": str(rr[3] or "").strip(),
                        "translation": "",
                        "local_file": "",
                        "abs_path": None,
                        "remote_url": str(img_url),
                        "url": str(img_url),
                        "width": None,
                        "height": None,
                    }
    except Exception as ex:
        log_all(f"⚠️ 从博客抽取随机照片异常: {ex}", is_debug=True)

    return None


def get_random_photo(member_dir: str | None = None) -> dict | None:
    """从消息归档或博客库中多源加权公平随机抽选一张小偶像照片。

    根据消息和博客中该成员拥有的真实图片数量比例进行加权抽样，
    彻底消除级联阶梯式回退造成的抽样有偏（例如消息仅1张而博客有114张时导致总是重复发单张消息的bug）。
    若首选数据源抽取失败（如磁盘文件被删），则自动无缝降级回退至另一数据源。

    :param member_dir: 可选成员目录名，若指定则仅在该成员归档中抽选。
    :return: 包含文件绝对路径、时间、成员名和文字的字典；未找到时返回 None。
    """
    c_msg, c_blog = _get_random_photo_counts(member_dir)

    order: list[str] = []
    if c_msg > 0 and c_blog > 0:
        chosen = random.choices(["msg", "blog"], weights=[c_msg, c_blog], k=1)[0]
        order = [chosen, "blog" if chosen == "msg" else "msg"]
    elif c_msg > 0:
        order = ["msg", "blog"]
    elif c_blog > 0:
        order = ["blog", "msg"]
    else:
        order = ["msg", "blog"]

    for pool in order:
        if pool == "msg":
            photo = _draw_message_photo(member_dir)
            if photo:
                return photo
        elif pool == "blog":
            photo = _draw_blog_photo(member_dir)
            if photo:
                return photo

    return None


def get_gallery_photos(
    member_dir: str | None = None,
    source: str = "all",
    page: int = 1,
    per_page: int = 20,
    year: int | None = None,
    month: int | None = None,
    order: str = "desc",
) -> dict:
    """分页获取归档美图画廊数据（支持按成员、年月、排序及来源过滤）。"""
    conn = _get_init_db()
    if not conn:
        return {"ok": False, "errors": ["数据库未初始化"], "total": 0, "photos": []}

    page = max(1, int(page))
    per_page = max(1, min(100, int(per_page)))
    offset = (page - 1) * per_page
    root = _get_archive_root()
    order_dir = "ASC" if str(order).lower() == "asc" else "DESC"

    where_clauses = ["+type IN ('picture', 'image')", "local_file IS NOT NULL", "local_file != ''"]
    params: list[object] = []

    if member_dir:
        where_clauses.append("member_dir = ?")
        params.append(member_dir)
    if year:
        where_clauses.append("year = ?")
        params.append(int(year))
    if month:
        where_clauses.append("month = ?")
        params.append(int(month))

    where_str = " AND ".join(where_clauses)
    count_sql = f"SELECT COUNT(*) FROM messages WHERE {where_str};"
    select_sql = f"""
        SELECT id, member_name, member_dir, published_at, updated_at, text, translation, local_file, year, month, raw_json
        FROM messages
        WHERE {where_str}
        ORDER BY COALESCE(published_at, updated_at) {order_dir}, id {order_dir}
        LIMIT ? OFFSET ?;
    """

    try:
        cache_key = (member_dir or "", year, month)
        now = time.monotonic()
        cached = _msg_gallery_count_cache.get(cache_key)
        if cached and (now - cached[0]) < _MSG_GALLERY_COUNT_CACHE_TTL:
            total = cached[1]
        else:
            total = conn.execute(count_sql, params).fetchone()[0]
            _msg_gallery_count_cache[cache_key] = (now, total)
        photos = []
        fetch_limit = per_page
        fetch_offset = offset

        while len(photos) < per_page:
            batch_rows = conn.execute(select_sql, params + [fetch_limit, fetch_offset]).fetchall()
            if not batch_rows:
                break
            for r in batch_rows:
                m_dir = r[2]
                rel = r[7]
                full = root / m_dir / rel
                if not full.is_file():
                    continue
                rj = {}
                if r[10]:
                    try:
                        rj = json.loads(r[10])
                    except (ValueError, TypeError):
                        pass
                pub = r[3] or r[4] or ""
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
                if len(photos) >= per_page:
                    break
            fetch_offset += len(batch_rows)
            if len(batch_rows) < fetch_limit:
                break

        total_pages = (total + per_page - 1) // per_page if total > 0 else 1
        return {
            "ok": True,
            "member": member_dir or "",
            "source": source,
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": total_pages,
            "has_more": bool(len(photos) == per_page and page < total_pages),
            "photos": photos,
        }
    except Exception as ex:
        log_all(f"⚠️ 查询美图画廊异常: {ex}", is_debug=True)
        return {"ok": False, "errors": [str(ex)], "total": 0, "photos": []}


def get_gallery_message_years(member_dir: str | None = None) -> dict[int, int]:
    """获取归档美图消息包含的年份分布及数量字典 {year: count}。"""
    conn = _get_init_db()
    if not conn:
        return {}
    where_clauses = ["type IN ('picture', 'image')", "local_file IS NOT NULL", "local_file != ''", "year IS NOT NULL"]
    params: list[object] = []
    if member_dir:
        where_clauses.append("member_dir = ?")
        params.append(member_dir)
    where_str = " AND ".join(where_clauses)
    sql = f"""
        SELECT year, COUNT(*)
        FROM messages
        WHERE {where_str}
        GROUP BY year
        ORDER BY year DESC;
    """
    try:
        rows = conn.execute(sql, params).fetchall()
        return {int(r[0]): int(r[1]) for r in rows if r[0]}
    except Exception as ex:
        log_all(f"⚠️ 查询归档美图年份异常: {ex}", is_debug=True)
        return {}

