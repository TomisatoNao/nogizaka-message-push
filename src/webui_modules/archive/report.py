"""
src/webui_modules/archive/report.py — 归档周期回顾（团体 / 个人 · 年 / 月 / 周）

``GET /api/archive/recap``（兼容别名 ``/api/archive/report``）查询参数：

- ``period``: ``year`` | ``month`` | ``week``（默认 ``month``）
- ``anchor``: ``YYYY-MM-DD``，时间窗口内任意一天（默认今天，JST）
- ``group``: ``all`` | ``nogizaka`` | ``sakurazaka`` | ``hinatazaka`` | ...（默认 ``all``）
- ``member``: 成员键（去空格/下划线后的姓名），指定后统计切换为个人
- ``q``: 人名搜索关键词，仅过滤返回的成员排行列表
- ``words``: 高频词数量（默认 40，上限 100）
- ``word_source``: ``msg`` | ``blog`` | ``all``（默认 ``msg``）
- ``word``: 按回顾分词规则查看出处，``page`` 从 1 开始
- ``category``: 汇总卡片明细，与 word 互斥，每页 10 条

所有时间窗口以日本标准时间 (JST) 自然日划分；消息 ``published_at`` 为 UTC，
博客 ``date`` 为 JST 本地时间。
"""

from __future__ import annotations

from collections import Counter, OrderedDict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any
from urllib.parse import parse_qs, quote

from src.webui_modules.archive.common import _send_json_resp

JST = timezone(timedelta(hours=9))
PERIODS = ("year", "month", "week")
WORD_SOURCES = ("msg", "blog", "all")
CONTENT_KEYS = ("text", "picture", "video", "voice")
DETAIL_CATEGORIES = ("total", "messages", "blogs", *CONTENT_KEYS)

GROUP_INFO: dict[str, dict[str, str]] = {
    "nogizaka": {"name": "乃木坂46", "color": "#8b5cf6"},
    "sakurazaka": {"name": "樱坂46", "color": "#ec4899"},
    "hinatazaka": {"name": "日向坂46", "color": "#06b6d4"},
    "yodel": {"name": "Yodel", "color": "#f59e0b"},
}
OTHER_GROUP = "other"

_TYPE_ALIASES = {"image": "picture", "photo": "picture", "movie": "video", "audio": "voice"}

# ---------------------------------------------------------------------------
# 分词：基于文字脚本切分的轻量日文高频词提取（无额外依赖，毫秒级）
# ---------------------------------------------------------------------------

_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
# 不从单个汉字后任取一个假名。只提取明确的完整词形，长词优先。
_KANJI_WORDS = (
    "好き", "思う", "思います", "思いました", "会う", "会いたい", "会えた",
    "楽しい", "楽しかった", "楽しみ", "楽しもう", "楽しんで", "楽しめた",
    "嬉しい", "嬉しかった", "寂しい", "寂しかった", "悲しい", "悲しかった",
    "美しい", "美しかった", "可愛い", "可愛かった", "美味しい", "美味しかった",
    "大好き", "頑張る", "頑張って", "頑張ります", "頑張った", "幸せ",
)
_TOKEN_RE = re.compile(
    r"(?P<known>" + "|".join(sorted(_KANJI_WORDS, key=len, reverse=True)) + r")"
    r"|(?P<kanji>[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〆ヶ]{2,})"
    r"|(?P<kata>[\u30a1-\u30fa\u30fc\u30fd\u30fe\uff66-\uff9f]{2,})"
    # Consume the whole identifier, including full-width digits, before filtering.
    r"|(?P<latin>[A-Za-zＡ-Ｚａ-ｚ\d]+(?:['’_\-][A-Za-zＡ-Ｚａ-ｚ\d]+)*)"
)
# 偶像消息里高频且有信息量的平假名口语表达（整体平假名串无法可靠切分，仅统计白名单）
_HIRAGANA_PHRASES = (
    "おはよう", "おはよー", "おやすみ", "ありがとう", "おつかれ", "かわいい", "だいすき",
    "がんばる", "がんばって", "うれしい", "たのしい", "さみしい", "よろしく", "おめでとう",
    "ただいま", "いってきます", "おいしい", "すごい", "えらい", "ばいばい",
)
_STOPWORDS = frozenset({
    # 博客正文中的图片占位符
    "图片", "画像",
    "http", "https", "www", "com", "jp", "the", "and", "you", "for",
    "st", "nd", "rd", "th",
})


def tokenize(text: str, *, target: str = "", spans: list[tuple[int, int]] | None = None) -> list[str]:
    """把一段日文/混合文本切成候选词列表。

    - 已知的完整日语词形，或长度 ≥2 的连续汉字串
    - 连续片假名串（长度 ≥2，如「ライブ」「ログインボーナス」）
    - 字母开头的完整拉丁词（小写化），跳过数字开头的序数、单位等
    - 平假名口语白名单短语（按出现次数计）
    """
    if not text:
        return []
    # Keep offsets in the original text when collecting highlights.
    cleaned = _URL_RE.sub(lambda m: " " * len(m[0]), str(text))
    words: list[str] = []
    for m in _TOKEN_RE.finditer(cleaned):
        if m.group("known") or m.group("kanji"):
            word = m[0]
        elif m.group("kata"):
            word = m.group("kata").lstrip("ー")
            if len(word) < 2:
                continue
        else:
            word = m.group("latin").lower()
            if len(word) < 2 or word[0].isdigit() or "_" in word:
                continue
            if word.isascii() and re.fullmatch(r"[a-z]+\d+(?:st|nd|rd|th)", word):
                continue
        if word not in _STOPWORDS:
            words.append(word)
            if spans is not None and word == target:
                start = m.start() + len(m[0]) - len(m[0].lstrip("ー"))
                spans.append((start, start + len(word)))
    for phrase in _HIRAGANA_PHRASES:
        n = cleaned.count(phrase)
        if n:
            words.extend([phrase] * n)
            if spans is not None and phrase == target:
                spans.extend(m.span() for m in re.finditer(re.escape(phrase), cleaned))
    return words


def top_words(texts, limit: int = 40) -> list[dict]:
    counter: Counter[str] = Counter()
    for t in texts:
        counter.update(tokenize(t))
    return [{"word": w, "count": c} for w, c in counter.most_common(limit)]


# ---------------------------------------------------------------------------
# 时间窗口
# ---------------------------------------------------------------------------

def norm_name(name: str) -> str:
    return str(name or "").replace(" ", "").replace("\u3000", "").replace("_", "").strip()


def period_range(period: str, anchor: date) -> tuple[date, date]:
    """返回 JST 自然日窗口 ``[start, end)``。周以周一为起点。"""
    if period == "year":
        return date(anchor.year, 1, 1), date(anchor.year + 1, 1, 1)
    if period == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=7)
    start = date(anchor.year, anchor.month, 1)
    end = date(anchor.year + 1, 1, 1) if anchor.month == 12 else date(anchor.year, anchor.month + 1, 1)
    return start, end


def _bucket_keys(period: str, start: date, end: date) -> list[tuple[str, str]]:
    """返回 ``(key, label)`` 时间桶：年→12 个月，月/周→每日。"""
    if period == "year":
        return [(f"{start.year:04d}-{m:02d}", f"{m}月") for m in range(1, 13)]
    out = []
    weekdays = "一二三四五六日"
    d = start
    while d < end:
        label = f"周{weekdays[d.weekday()]} {d.month}/{d.day}" if period == "week" else f"{d.day}"
        out.append((d.isoformat(), label))
        d += timedelta(days=1)
    return out


def _range_label(period: str, start: date, end: date) -> str:
    if period == "year":
        return f"{start.year} 年"
    if period == "month":
        return f"{start.year} 年 {start.month} 月"
    last = end - timedelta(days=1)
    iso_year, iso_week, _ = start.isocalendar()
    return f"{iso_year} 年第 {iso_week} 周（{start.month}/{start.day} – {last.month}/{last.day}）"


def _parse_msg_time(value: str | None) -> datetime | None:
    """把消息时间戳解析为 JST datetime；无时区的值按 UTC 处理（与归档写入一致）。"""
    if not value:
        return None
    s = str(value).strip()
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s.replace(" ", "T", 1))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(JST)


def _empty_counts() -> dict[str, int]:
    return {"messages": 0, "text": 0, "picture": 0, "video": 0, "voice": 0, "blogs": 0, "blog_images": 0}


# ---------------------------------------------------------------------------
# 回顾构建（纯函数，便于测试）
# ---------------------------------------------------------------------------

def build_report(
    msg_db: sqlite3.Connection | None,
    blog_db: sqlite3.Connection | None,
    *,
    period: str = "month",
    anchor: date | None = None,
    group: str = "all",
    member: str = "",
    q: str = "",
    words: int = 40,
    word_source: str = "msg",
    word: str = "",
    category: str = "",
    page: int = 1,
    group_of=None,
    display_of=None,
    avatar_of=None,
) -> dict:
    period = period if period in PERIODS else "month"
    word_source = word_source if word_source in WORD_SOURCES else "msg"
    anchor = anchor or datetime.now(JST).date()
    group = (group or "all").strip() or "all"
    member_key = norm_name(member)
    words = max(0, min(int(words or 0), 100))
    group_of = group_of or (lambda _name: "")
    display_of = display_of or (lambda name: str(name).replace("_", " "))
    avatar_of = avatar_of or (lambda _g, _n: "")

    start, end = period_range(period, anchor)
    buckets = _bucket_keys(period, start, end)
    bucket_index = {k: i for i, (k, _) in enumerate(buckets)}

    # ---- 成员目录（全时段，保证人名搜索不受时间窗口影响）----
    members: dict[str, dict[str, Any]] = {}
    key_to_msg_dirs: dict[str, set[str]] = {}
    key_to_blog_authors: dict[str, set[str]] = {}

    def _ensure(key: str, name: str, grp: str, display: str) -> dict[str, Any]:
        info = members.get(key)
        if info is None:
            info = {
                "key": key, "name": name, "display": display, "group": grp or OTHER_GROUP,
                "avatar": "", "has_messages": False, "has_blogs": False, **_empty_counts(),
            }
            members[key] = info
        elif info["group"] == OTHER_GROUP and grp:
            info["group"] = grp
        return info

    msg_dirs: dict[str, str] = {}
    if msg_db is not None:
        try:
            for (md,) in msg_db.execute("SELECT DISTINCT member_dir FROM messages").fetchall():
                if not md:
                    continue
                key = norm_name(md)
                grp = group_of(md) or ""
                info = _ensure(key, md, grp, display_of(md))
                info["has_messages"] = True
                msg_dirs[md] = key
                key_to_msg_dirs.setdefault(key, set()).add(md)
        except sqlite3.Error:
            msg_db = None
    if blog_db is not None:
        try:
            for gk, author in blog_db.execute("SELECT DISTINCT group_key, author FROM blog_posts").fetchall():
                if not author:
                    continue
                key = norm_name(author)
                info = _ensure(key, author, gk or "", author)
                info["has_blogs"] = True
                key_to_blog_authors.setdefault(key, set()).add(author)
                if not info["has_messages"]:
                    info["display"] = author
        except sqlite3.Error:
            blog_db = None
    for info in members.values():
        info["avatar"] = avatar_of(info["group"], info["key"]) or ""

    def _in_group(info: dict[str, Any]) -> bool:
        return group == "all" or info["group"] == group

    selected = members.get(member_key) if member_key else None
    if (word or category) and member_key and selected is None:
        return {"ok": False, "errors": ["找不到该成员，请刷新回顾"]}

    def _in_scope(key: str) -> bool:
        if selected is not None:
            return key == selected["key"]
        info = members.get(key)
        return info is not None and _in_group(info)

    summary = _empty_counts()
    timeline = [{"key": k, "label": lbl, **_empty_counts()} for k, lbl in buckets]
    groups: dict[str, dict[str, Any]] = {}
    word_counts: Counter[str] = Counter()
    word_doc_count = 0
    matches: list[tuple[str, str, str, str, str, int]] = []

    def collect_match(text: str, key: str, kind: str, stamp: str | datetime, item_id, name: str) -> None:
        if word not in text and (not word.islower() or word not in text.lower()):
            return
        count = tokenize(text).count(word)
        if count:
            when = (stamp.isoformat(timespec="seconds")[:19] if isinstance(stamp, datetime)
                    else stamp[:19].replace(" ", "T"))
            matches.append((when, kind, str(item_id), key, name, count))

    def count_words(text: str) -> None:
        nonlocal word_doc_count
        if text and text.strip():
            word_doc_count += 1
            if words:
                word_counts.update(tokenize(text))

    def _group_row(gk: str) -> dict[str, Any]:
        row = groups.get(gk)
        if row is None:
            meta = GROUP_INFO.get(gk, {"name": "其他", "color": "#94a3b8"})
            row = {"key": gk, "name": meta["name"], "color": meta["color"], "active_members": 0, **_empty_counts()}
            groups[gk] = row
        return row

    def _bucket_for(day: date) -> int | None:
        key = f"{day.year:04d}-{day.month:02d}" if period == "year" else day.isoformat()
        return bucket_index.get(key)

    is_detail = bool(word or category)
    pushdown_dirs = sorted(key_to_msg_dirs.get(selected["key"], ())) if (is_detail and selected is not None) else None
    pushdown_authors = sorted(key_to_blog_authors.get(selected["key"], ())) if (is_detail and selected is not None) else None

    # ---- 消息（UTC 存储；先按日期前缀宽松预筛，再在 Python 精确落桶）----
    if (
        msg_db is not None
        and category != "blogs"
        and not (word and word_source == "blog")
        and (pushdown_dirs is None or pushdown_dirs)
    ):
        lo = (start - timedelta(days=1)).isoformat()
        hi = (end + timedelta(days=1)).isoformat()
        member_clause = ""
        sql_params: list[Any] = [bool(category), lo, hi, lo, hi]
        if pushdown_dirs:
            placeholders = ",".join("?" for _ in pushdown_dirs)
            member_clause = f" AND member_dir IN ({placeholders})"
            sql_params.extend(pushdown_dirs)
        # Keep the indexed date columns bare and stream rows for annual reports.
        rows = msg_db.execute(
            f"""
            SELECT member_dir, type, COALESCE(NULLIF(published_at, ''), updated_at),
                   CASE WHEN ? THEN NULL ELSE text END, id
            FROM messages
            WHERE ((published_at >= ? AND published_at < ?)
               OR ((published_at IS NULL OR published_at = '') AND updated_at >= ? AND updated_at < ?)){member_clause}
            """,
            sql_params,
        )
        for md, mtype, ts, text, item_id in rows:
            dt = _parse_msg_time(ts)
            if dt is None:
                continue
            day = dt.date()
            if not (start <= day < end):
                continue
            key = msg_dirs.get(md) or norm_name(md)
            info = members.get(key)
            if info is None:
                continue
            ctype = _TYPE_ALIASES.get((mtype or "text").lower(), (mtype or "text").lower())
            ctype = ctype if ctype in CONTENT_KEYS else "text"
            if category:
                if category in ("total", "messages", ctype) and _in_scope(key):
                    matches.append((dt.isoformat(timespec="seconds")[:19], ctype, str(item_id), key, md, 0))
                continue
            if word:
                if _in_scope(key) and text:
                    collect_match(text, key, ctype, dt, item_id, md)
                continue
            info["messages"] += 1
            info[ctype] += 1
            grow = _group_row(info["group"])
            grow["messages"] += 1
            grow[ctype] += 1
            if not _in_scope(key):
                continue
            summary["messages"] += 1
            summary[ctype] += 1
            idx = _bucket_for(day)
            if idx is not None:
                timeline[idx]["messages"] += 1
                timeline[idx][ctype] += 1
            if word_source in ("msg", "all") and text:
                count_words(text)

    # ---- 博客（JST 本地时间字符串）----
    if (
        blog_db is not None
        and category in ("", "total", "blogs")
        and not (word and word_source == "msg")
        and (pushdown_authors is None or pushdown_authors)
    ):
        body_col = "body_text" if not category and word_source in ("blog", "all") else "''"
        author_clause = ""
        blog_params: list[Any] = [start.isoformat(), end.isoformat()]
        if pushdown_authors:
            placeholders = ",".join("?" for _ in pushdown_authors)
            author_clause = f" AND author IN ({placeholders})"
            blog_params.extend(pushdown_authors)
        rows = blog_db.execute(
            f"SELECT group_key, author, date, COALESCE(image_count, 0), title, {body_col}, id "
            f"FROM blog_posts WHERE date >= ? AND date < ?{author_clause}",
            blog_params,
        )
        for gk, author, dstr, img_cnt, title, body, item_id in rows:
            try:
                day = date.fromisoformat(str(dstr or "")[:10])
            except ValueError:
                continue
            key = norm_name(author)
            info = members.get(key) or _ensure(key, author, gk or "", author)
            if category:
                if _in_scope(key):
                    matches.append((str(dstr)[:19].replace(" ", "T"), "blog", str(item_id), key, author, 0))
                continue
            if word:
                if _in_scope(key):
                    collect_match(f"{title or ''}\n{body or ''}", key, "blog", dstr, item_id, author)
                continue
            img_cnt = int(img_cnt or 0)
            info["blogs"] += 1
            info["blog_images"] += img_cnt
            grow = _group_row(info["group"])
            grow["blogs"] += 1
            grow["blog_images"] += img_cnt
            if not _in_scope(key):
                continue
            summary["blogs"] += 1
            summary["blog_images"] += img_cnt
            idx = _bucket_for(day)
            if idx is not None:
                timeline[idx]["blogs"] += 1
                timeline[idx]["blog_images"] += img_cnt
            if word_source in ("blog", "all"):
                count_words(f"{title or ''}\n{body or ''}")

    if is_detail:
        matches.sort(reverse=True)
        size = 10
        offset = (page - 1) * size
        items = []
        # Fetch only this page's originals by primary key, never cache full bodies.
        for stamp, kind, item_id, key, name, _ in matches[offset:offset + size]:
            item = {
                "id": item_id, "type": kind, "member": key, "display": members[key]["display"],
                "date": stamp,
            }
            media_url = None
            if kind == "blog":
                if blog_db is None:
                    continue
                row = blog_db.execute(
                    "SELECT title, body_text FROM blog_posts WHERE id = ? AND author = ?", (item_id, name),
                ).fetchone()
                if not row:
                    continue
                title = row[0] or ""
                text = row[1] or ""
                if word:
                    text = f"{title}\n{text}"
            else:
                if msg_db is None:
                    continue
                row = msg_db.execute(
                    ("SELECT text, local_file FROM messages WHERE member_dir = ? AND id = ?" if category
                     else "SELECT text FROM messages WHERE member_dir = ? AND id = ?"),
                    (name, item_id),
                ).fetchone()
                if not row:
                    continue
                title, text = "", row[0] or ""
                if category and row[1] and kind != "text":
                    parts = row[1].replace("\\", "/").split("/")
                    if all(p not in ("", ".", "..") for p in [name, *parts]):
                        media_url = "/api/archive/media/" + "/".join(quote(p, safe="") for p in [name, *parts])
            if category:
                items.append({**item, "title": title, "text": text, "media_url": media_url})
                continue
            spans: list[tuple[int, int]] = []
            tokenize(text, target=word, spans=spans)
            if not spans:
                continue
            # Alternate plain and matched text, preserving case and Unicode offsets.
            parts_out: list[str] = []
            cursor = 0
            for start_pos, end_pos in spans:
                parts_out.extend((text[cursor:start_pos], text[start_pos:end_pos]))
                cursor = end_pos
            parts_out.append(text[cursor:])
            items.append({**item, "count": len(spans), "parts": parts_out, "title": title})
        if category:
            return {
                "ok": True, "category": category, "total": len(matches), "page": page,
                "total_pages": (len(matches) + size - 1) // size, "items": items,
            }
        return {
            "ok": True, "word": word, "total": len(matches), "page": page,
            "occurrences": sum(row[5] for row in matches),
            "has_more": offset + size < len(matches), "items": items,
        }

    for info in members.values():
        info["total"] = info["messages"] + info["blogs"]
        if info["total"]:
            _group_row(info["group"])["active_members"] += 1

    # ---- 成员排行（按团体 + 人名搜索过滤）----
    q_norm = norm_name(q).lower()

    def _match(info: dict[str, Any]) -> bool:
        if not q_norm:
            return True
        hay = (info["key"] + norm_name(info["display"]) + norm_name(info["name"])).lower()
        return q_norm in hay

    ranking = [
        {k: v for k, v in info.items()}
        for info in members.values()
        if _in_group(info) and _match(info)
    ]
    ranking.sort(key=lambda r: (-r["total"], -r["messages"], r["display"]))

    in_scope_members = [m for m in members.values() if _in_scope(m["key"])]
    summary["total"] = summary["messages"] + summary["blogs"]
    summary["active_members"] = sum(1 for m in in_scope_members if m["total"])
    summary["member_count"] = len(in_scope_members)

    group_rows = sorted(groups.values(), key=lambda g: (g["key"] == OTHER_GROUP, -(g["messages"] + g["blogs"])))
    for g in group_rows:
        g["total"] = g["messages"] + g["blogs"]

    available_groups = sorted({m["group"] for m in members.values()}, key=lambda g: (g == OTHER_GROUP, g))

    return {
        "ok": True,
        "period": period,
        "anchor": anchor.isoformat(),
        "range": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "label": _range_label(period, start, end),
            "prev_anchor": (start - timedelta(days=1)).isoformat(),
            "next_anchor": end.isoformat(),
        },
        "group": group,
        "member": selected,
        "q": q,
        "summary": summary,
        "timeline": timeline,
        "groups": group_rows,
        "available_groups": [
            {"key": g, "name": GROUP_INFO.get(g, {"name": "其他"})["name"]} for g in available_groups
        ],
        "members": ranking,
        "top_words": [{"word": w, "count": c} for w, c in word_counts.most_common(words)],
        "word_source": word_source,
        "word_doc_count": word_doc_count,
    }


# ---------------------------------------------------------------------------
# HTTP 入口 + 短期缓存
# ---------------------------------------------------------------------------

_CACHE_MAX = 48
_cache: OrderedDict[tuple, dict] = OrderedDict()
_cache_lock = threading.Lock()


def _db_mtimes() -> tuple[float, float]:
    from src import archive as _archive
    from src import blog_fetcher as _blog_fetcher

    blog_path = Path(getattr(_blog_fetcher, "BLOG_DB_PATH", "data/archive/blogs.db"))
    out = []
    for p in (_archive.get_db_path(), blog_path):
        try:
            base = p.stat().st_mtime
        except OSError:
            base = 0.0
        try:
            wal = Path(str(p) + "-wal").stat().st_mtime
        except OSError:
            wal = 0.0
        out.append(max(base, wal))
    return out[0], out[1]


def _live_resolvers():
    from collections.abc import Mapping

    from src import archive as _archive
    from src.config.store import get_config

    try:
        raw_monitor_list = get_config().monitor.monitor_list
    except Exception:
        raw_monitor_list = []

    monitor_names: dict[str, str] = {}
    for m in raw_monitor_list or []:
        if not isinstance(m, Mapping):
            continue
        name = str(m.get("m_name") or m.get("name") or "").strip()
        if name:
            monitor_names[norm_name(name)] = name
    group_cache: dict[str, str] = {}

    def group_of(name: str) -> str:
        if name not in group_cache:
            try:
                group_cache[name] = _archive.infer_member_group(name) or ""
            except Exception:
                group_cache[name] = ""
        return group_cache[name]

    def display_of(name: str) -> str:
        return monitor_names.get(norm_name(name)) or str(name).replace("_", " ")

    try:
        from src import avatar_manager

        avatar_map = avatar_manager.get_member_avatar_map() or {}
    except Exception:
        avatar_map = {}

    def avatar_of(grp: str, key: str) -> str:
        return avatar_map.get(f"{grp}:{key}") or avatar_map.get(key) or ""

    return group_of, display_of, avatar_of


def _parse_anchor(raw: str) -> date | None:
    try:
        day = date.fromisoformat(raw)
        # Leave room for adjacent periods and the UTC prefilter.
        return day if day.isoformat() == raw and 1 < day.year < 9999 else None
    except ValueError:
        return None


def handle_report(handler, sub: str, guard_fn=None, read_body_json_fn=None) -> bool:
    if sub not in ("recap", "report"):
        return False
    qs = parse_qs(handler.path.partition("?")[2])

    def _q(key: str, default: str = "") -> str:
        return (qs.get(key) or [default])[0].strip()

    period = _q("period", "month")
    if period not in PERIODS:
        _send_json_resp(handler, {"ok": False, "errors": ["period 仅支持 year / month / week"]}, 400)
        return True
    raw_anchor = _q("anchor")
    anchor = _parse_anchor(raw_anchor)
    if raw_anchor and anchor is None:
        _send_json_resp(handler, {"ok": False, "errors": ["anchor 需为 YYYY-MM-DD"]}, 400)
        return True
    anchor = anchor or datetime.now(JST).date()
    try:
        raw_words = int(_q("words", "40") or 40)
    except ValueError:
        raw_words = 40
    group_val = _q("group", "all")[:32] or "all"
    member_val = _q("member")[:64]
    q_val = _q("q")[:64]
    words_val = max(0, min(raw_words, 100))
    raw_word_source = _q("word_source", "msg")
    word_source_val = raw_word_source if raw_word_source in WORD_SOURCES else "msg"

    # 同一窗口内的结果只依赖数据库内容；以 DB(+WAL) mtime 作为失效键
    start, end = period_range(period, anchor)
    cache_key = (
        period, start.isoformat(), group_val, norm_name(member_val),
        q_val, words_val, word_source_val, _db_mtimes(),
    )
    details = "word" in qs or "category" in qs
    with _cache_lock:
        cached = None if details else _cache.get(cache_key)
        if cached is not None:
            _cache.move_to_end(cache_key)
    if cached is None:
        from src import archive as _archive
        from src.webui_modules.archive import common as _common

        word_arg = ""
        category_arg = ""
        page_arg = 1
        if details:
            try:
                page_arg = int(_q("page", "1"))
            except ValueError:
                page_arg = 0
            if ("category" in qs and ("word" in qs or _q("category") not in DETAIL_CATEGORIES)
                    or "word" in qs and not _q("word") or page_arg < 1):
                _send_json_resp(handler, {"ok": False, "errors": ["无效的回顾明细条件或页码"]}, 400)
                return True
            word_arg = _q("word")
            category_arg = _q("category")
        msg_db = _archive.init_db()
        try:
            blog_db = _common.get_blog_db()
        except Exception:
            blog_db = None
        group_of, display_of, avatar_of = _live_resolvers()
        cached = build_report(
            msg_db,
            blog_db,
            period=period,
            anchor=anchor,
            group=group_val,
            member=member_val,
            q=q_val,
            words=words_val,
            word_source=word_source_val,
            word=word_arg,
            category=category_arg,
            page=page_arg,
            group_of=group_of,
            display_of=display_of,
            avatar_of=avatar_of,
        )
        if details:
            _send_json_resp(handler, cached, 200 if cached["ok"] else 400)
            return True
        with _cache_lock:
            _cache[cache_key] = cached
            while len(_cache) > _CACHE_MAX:
                _cache.popitem(last=False)
    _send_json_resp(handler, {**cached, "anchor": anchor.isoformat()})
    return True


__all__ = ["build_report", "handle_report", "period_range", "tokenize", "top_words"]
