"""NapCat AI 拟人群聊人格增强模块（基于本地 SQLite 归档的动态记忆 + 真实口吻样本 + FTS5 回忆检索）。

完全只读访问本地归档库（archive.db / blogs.db）：
1. 近期动态记忆（1 小时内存缓存）：最近 msg（含语音听写文字）+ 最近博客摘要；
2. 真实口吻风格样本（6 小时内存缓存）：从历史真实短句中抽样，辅助模型对齐断句与语气；
3. 按话题实时回忆检索（<10ms 本地 FTS5 + 中日高频词扩展）：根据群友当前提问召回相关历史记忆。

归档不存在、为空或只读查询异常时静默降级返回空字符串，绝不阻塞或影响正常群聊回复。
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path

from src import archive as _archive_mod

# ── 缓存配置 ──
_RECENT_TTL_SECONDS = 3600.0
_STYLE_TTL_SECONDS = 21600.0

_recent_cache: dict[tuple[str, str], tuple[float, list[str], list[str]]] = {}
_style_cache: dict[tuple[str, str], tuple[float, list[str]]] = {}

# ── 文本清洗与分词 ──
_PLACEHOLDER_RE = re.compile(r"%{2,}")
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")
_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[\u3040-\u309f\u30a0-\u30ff]{2,}|[A-Za-z0-9]{2,}")

_STOPWORDS = frozenset({
    "奈央", "奈央酱", "闹闹", "なおなお", "今天", "明天", "昨天", "最近", "现在", "时候",
    "什么", "怎么", "为什么", "可以", "是不是", "有没有", "一下", "一点", "觉得", "真的",
    "感觉", "好像", "大家", "我们", "你们", "自己", "这个", "那个", "还是", "或者", "已经",
    "晚上", "早上", "中午", "下午", "晚安", "早安", "你好", "哈喽", "请问", "告诉", "聊聊",
})

# 中日高频生活/偶像话题同义扩展，弥补 FTS5 跨语种精确匹配盲区
_TOPIC_SYNONYMS: dict[str, tuple[str, ...]] = {
    "圣诞": ("クリスマス", "サンタ", "イルミネーション"),
    "圣诞节": ("クリスマス", "サンタ", "イルミネーション"),
    "相机": ("カメラ", "フィルム", "写真"),
    "拍照": ("カメラ", "写真", "フィルム"),
    "胶片": ("フィルム", "カメラ"),
    "拉面": ("ラーメン",),
    "草莓": ("いちご", "イチゴ", "大福"),
    "大福": ("大福", "いちご"),
    "甜甜圈": ("ドーナツ",),
    "布丁": ("プリン",),
    "可乐饼": ("コロッケ",),
    "演唱会": ("ライブ", "ツアー", "アンダラ"),
    "live": ("ライブ", "ツアー"),
    "杂志": ("雑誌", "B.L.T", "撮影"),
    "拍摄": ("撮影", "雑誌"),
    "见面会": ("ミーグリ",),
    "握手会": ("ミーグリ", "リアルミーグリ"),
    "刘海": ("前髪",),
    "头发": ("髪", "前髪", "ヘア"),
    "生日": ("誕生日", "生誕"),
    "冬天": ("冬", "寒い"),
    "夏天": ("夏", "暑い"),
    "千叶": ("千葉",),
    "小熊": ("くま", "クマ", "熊"),
    "电影": ("映画",),
    "游戏": ("ゲーム",),
    "咖啡": ("カフェ", "コーヒー"),
}


def _clean_snippet(text: str, max_len: int = 120) -> str:
    """清理占位符（如 %%%）、URL 与多余换行，并按长度安全截断。"""
    if not text:
        return ""
    s = _PLACEHOLDER_RE.sub("", str(text))
    s = _URL_RE.sub("", s)
    s = _SPACE_RE.sub(" ", s).strip()
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def _norm_member_name(name: str) -> str:
    return str(name or "").replace(" ", "").replace("　", "").strip()


def _open_readonly_db(path: Path) -> sqlite3.Connection | None:
    if not path or not path.is_file():
        return None
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=2.0)
        conn.execute("PRAGMA query_only = ON;")
        return conn
    except sqlite3.Error:
        return None


def _default_archive_db_path() -> Path:
    return _archive_mod.archive_root() / "archive.db"


def _default_blog_db_path() -> Path:
    return _archive_mod.archive_root() / "blogs.db"


def _extract_blog_excerpt(content_json: str, body_text: str, max_len: int = 160) -> str:
    """优先从结构化 content_json 提取中文译文要点，缺失时回退正文纯文本。"""
    parts: list[str] = []
    if content_json:
        try:
            blocks = json.loads(content_json)
            if isinstance(blocks, list):
                for b in blocks:
                    if not isinstance(b, dict) or b.get("type") == "img":
                        continue
                    seg = _clean_snippet(str(b.get("zh") or b.get("jp") or ""), 80)
                    if seg:
                        parts.append(seg)
                    if sum(len(p) for p in parts) >= max_len:
                        break
        except (TypeError, ValueError):
            pass
    if parts:
        return _clean_snippet(" ".join(parts), max_len)
    return _clean_snippet(body_text or "", max_len)


def _format_short_date(ts: str) -> str:
    raw = str(ts or "").strip()
    if len(raw) >= 10 and raw[4] in ("-", ".", "/"):
        return raw[5:10].replace(".", "-").replace("/", "-")
    return raw[:10]


def _load_recent_memory_cached(
    member_name: str,
    archive_db: Path,
    blog_db: Path,
    *,
    msg_limit: int = 12,
    blog_limit: int = 2,
) -> tuple[list[str], list[str]]:
    """读取最近动态记忆（带 1 小时内存缓存）。"""
    norm = _norm_member_name(member_name)
    cache_key = (norm, f"{archive_db}|{blog_db}")
    now = time.monotonic()
    cached = _recent_cache.get(cache_key)
    if cached and (now - cached[0]) < _RECENT_TTL_SECONDS:
        return cached[1][:msg_limit], cached[2][:blog_limit]

    recent_msgs: list[str] = []
    conn = _open_readonly_db(archive_db)
    if conn is not None:
        try:
            rows = conn.execute(
                """
                SELECT published_at, type, text, translation
                FROM messages
                WHERE REPLACE(REPLACE(member_name, ' ', ''), '　', '') = ?
                  AND (TRIM(COALESCE(translation, '')) != '' OR TRIM(COALESCE(text, '')) != '')
                ORDER BY published_at DESC
                LIMIT ?
                """,
                (norm, max(16, msg_limit)),
            ).fetchall()
            for pub_at, mtype, text, trans in rows:
                body = _clean_snippet(trans or text, 110)
                if not body or len(body) < 2:
                    continue
                date_tag = _format_short_date(pub_at)
                prefix = "语音" if mtype == "voice" else ("图文" if mtype in ("picture", "image") else "消息")
                recent_msgs.append(f"[{date_tag} {prefix}] {body}")
                if len(recent_msgs) >= max(16, msg_limit):
                    break
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    recent_blogs: list[str] = []
    bconn = _open_readonly_db(blog_db)
    if bconn is not None:
        try:
            rows = bconn.execute(
                """
                SELECT date, title, content_json, body_text
                FROM blog_posts
                WHERE REPLACE(REPLACE(author, ' ', ''), '　', '') = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (norm, max(3, blog_limit)),
            ).fetchall()
            for bdate, title, cjson, btext in rows:
                clean_title = _clean_snippet(title or "", 40)
                excerpt = _extract_blog_excerpt(cjson or "", btext or "", 150)
                if clean_title or excerpt:
                    date_tag = _format_short_date(bdate)
                    recent_blogs.append(f"[{date_tag} 博客《{clean_title}》] {excerpt}")
        except sqlite3.Error:
            pass
        finally:
            bconn.close()

    _recent_cache[cache_key] = (now, recent_msgs, recent_blogs)
    return recent_msgs[:msg_limit], recent_blogs[:blog_limit]


def _load_style_samples_cached(
    member_name: str,
    archive_db: Path,
    *,
    sample_limit: int = 10,
) -> list[str]:
    """抽样真实短句作为口吻/断句参考（带 6 小时内存缓存）。"""
    norm = _norm_member_name(member_name)
    cache_key = (norm, str(archive_db))
    now = time.monotonic()
    cached = _style_cache.get(cache_key)
    if cached and (now - cached[0]) < _STYLE_TTL_SECONDS:
        return cached[1][:sample_limit]

    samples: list[str] = []
    conn = _open_readonly_db(archive_db)
    if conn is not None:
        try:
            rows = conn.execute(
                """
                SELECT translation, text
                FROM messages
                WHERE REPLACE(REPLACE(member_name, ' ', ''), '　', '') = ?
                  AND type IN ('text', 'voice')
                  AND TRIM(COALESCE(translation, '')) != ''
                  AND LENGTH(translation) BETWEEN 6 AND 55
                  AND translation NOT LIKE '%http%'
                ORDER BY published_at DESC
                LIMIT 60
                """,
                (norm,),
            ).fetchall()
            seen: set[str] = set()
            for trans, orig in rows:
                s = _clean_snippet(trans or orig, 55)
                if len(s) < 6 or s in seen:
                    continue
                seen.add(s)
                samples.append(s)
                if len(samples) >= max(15, sample_limit):
                    break
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    _style_cache[cache_key] = (now, samples)
    return samples[:sample_limit]


def extract_query_keywords(user_query: str, max_terms: int = 6) -> list[str]:
    """提取提问中的核心检索词，并附加高频中日同义词。"""
    cleaned = _clean_snippet(user_query, 200)
    if not cleaned:
        return []
    raw_tokens = _TOKEN_RE.findall(cleaned)
    terms: list[str] = []
    seen: set[str] = set()

    def _add(tok: str) -> None:
        t = tok.strip()
        if not t or len(t) < 2 or t.lower() in _STOPWORDS or t in _STOPWORDS:
            return
        if t not in seen:
            seen.add(t)
            terms.append(t)

    # 先检查中文子串命中同义词典（处理未分词的中文长句，如"圣诞节想去哪"命中"圣诞节"）
    for cn_key, jp_list in _TOPIC_SYNONYMS.items():
        if cn_key in cleaned.lower() or cn_key in cleaned:
            _add(cn_key)
            for jp in jp_list:
                _add(jp)

    for tok in raw_tokens:
        _add(tok)
        low = tok.lower()
        if low in _TOPIC_SYNONYMS:
            for jp in _TOPIC_SYNONYMS[low]:
                _add(jp)
        if len(terms) >= max_terms:
            break

    return terms[:max_terms]


def _recall_relevant_memories(
    user_query: str,
    member_name: str,
    archive_db: Path,
    blog_db: Path,
    *,
    limit: int = 4,
    exclude_snippets: set[str] | None = None,
) -> list[str]:
    """根据当前群友提问，从本地 FTS5 与博客库快速召回相关历史回忆（<10ms）。"""
    keywords = extract_query_keywords(user_query)
    if not keywords:
        return []

    norm = _norm_member_name(member_name)
    excluded = exclude_snippets or set()
    recalled: list[str] = []

    # 1. 本地 archive.db FTS5 检索（回退 LIKE 兼容无 FTS 表环境）
    conn = _open_readonly_db(archive_db)
    if conn is not None:
        try:
            fts_query = " OR ".join(f'"{kw.replace(chr(34), "")}"' for kw in keywords if kw.replace('"', ""))
            rows = []
            if fts_query:
                try:
                    rows = conn.execute(
                        """
                        SELECT m.published_at, m.type, m.text, m.translation
                        FROM messages_fts f
                        JOIN messages m ON m.id = f.id AND m.member_dir = f.member_dir
                        WHERE messages_fts MATCH ?
                          AND REPLACE(REPLACE(m.member_name, ' ', ''), '　', '') = ?
                        ORDER BY m.published_at DESC
                        LIMIT ?
                        """,
                        (fts_query, norm, limit * 2),
                    ).fetchall()
                except sqlite3.Error:
                    rows = []

            if not rows:
                like_clauses = " OR ".join(["(translation LIKE ? OR text LIKE ?)" for _ in keywords[:3]])
                params: list[object] = [norm]
                for kw in keywords[:3]:
                    like_pat = f"%{kw}%"
                    params.extend([like_pat, like_pat])
                params.append(limit * 2)
                rows = conn.execute(
                    f"""
                    SELECT published_at, type, text, translation
                    FROM messages
                    WHERE REPLACE(REPLACE(member_name, ' ', ''), '　', '') = ?
                      AND ({like_clauses})
                    ORDER BY published_at DESC
                    LIMIT ?
                    """,
                    params,
                ).fetchall()

            for pub_at, mtype, text, trans in rows:
                body = _clean_snippet(trans or text, 110)
                if not body or body in excluded:
                    continue
                excluded.add(body)
                date_tag = _format_short_date(pub_at)
                prefix = "语音回忆" if mtype == "voice" else "回忆"
                recalled.append(f"[{date_tag} {prefix}] {body}")
                if len(recalled) >= limit:
                    break
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    # 2. 若名额未满，顺带检索博客标题与正文
    if len(recalled) < limit:
        bconn = _open_readonly_db(blog_db)
        if bconn is not None:
            try:
                like_clauses = " OR ".join(["(title LIKE ? OR body_text LIKE ? OR content_json LIKE ?)" for _ in keywords[:3]])
                params_b: list[object] = [norm]
                for kw in keywords[:3]:
                    pat = f"%{kw}%"
                    params_b.extend([pat, pat, pat])
                params_b.append(limit - len(recalled))
                rows = bconn.execute(
                    f"""
                    SELECT date, title, content_json, body_text
                    FROM blog_posts
                    WHERE REPLACE(REPLACE(author, ' ', ''), '　', '') = ?
                      AND ({like_clauses})
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    params_b,
                ).fetchall()
                for bdate, title, cjson, btext in rows:
                    clean_title = _clean_snippet(title or "", 40)
                    excerpt = _extract_blog_excerpt(cjson or "", btext or "", 130)
                    line = f"[{_format_short_date(bdate)} 博客《{clean_title}》] {excerpt}"
                    if excerpt and excerpt not in excluded:
                        excluded.add(excerpt)
                        recalled.append(line)
            except sqlite3.Error:
                pass
            finally:
                bconn.close()

    return recalled[:limit]


def clear_memory_caches() -> None:
    """清空内存中的近期动态与口吻样本缓存（供单元测试或刷新调用）。"""
    _recent_cache.clear()
    _style_cache.clear()


def build_persona_memory_prompt(
    user_query: str = "",
    *,
    member_name: str = "冨里奈央",
    compact: bool = False,
    archive_db: Path | None = None,
    blog_db: Path | None = None,
) -> str:
    """构造注入系统提示词的「真实动态记忆 + 口吻样本 + 话题回忆」区块。

    compact=True 时缩减注入条数，适用于回退免费 Key 时节省上下文额度。
    """
    adb = archive_db if archive_db is not None else _default_archive_db_path()
    bdb = blog_db if blog_db is not None else _default_blog_db_path()

    msg_limit = 6 if compact else 10
    blog_limit = 1 if compact else 2
    style_limit = 6 if compact else 10
    recall_limit = 2 if compact else 4
    max_total_chars = 1200 if compact else 2200

    recent_msgs, recent_blogs = _load_recent_memory_cached(
        member_name, adb, bdb, msg_limit=msg_limit, blog_limit=blog_limit
    )
    style_samples = _load_style_samples_cached(member_name, adb, sample_limit=style_limit)

    exclude_bodies = {line.split("] ", 1)[-1] for line in recent_msgs}
    recalled = _recall_relevant_memories(
        user_query, member_name, adb, bdb, limit=recall_limit, exclude_snippets=exclude_bodies
    )

    if not recent_msgs and not recent_blogs and not style_samples and not recalled:
        return ""

    sections: list[str] = [
        "\n\n【你的真实近况、回忆与本人说话习惯（仅作自然聊天背景；严禁提及“归档/记录/资料/消息库”等出戏字眼，只在话题自然契合时随口带出）】"
    ]
    if recent_msgs or recent_blogs:
        sections.append("▼ 你最近的真实动态：")
        sections.extend(f"- {item}" for item in recent_msgs)
        sections.extend(f"- {item}" for item in recent_blogs)
    if recalled:
        sections.append("▼ 与当前话题相关的过往回忆：")
        sections.extend(f"- {item}" for item in recalled)
    if style_samples:
        sections.append("▼ 你本人平时发消息的真实语感参考（模仿断句节奏、口癖与表情习惯，不要原样照抄）：")
        sections.append(" / ".join(f"「{s}」" for s in style_samples))

    result = "\n".join(sections)
    if len(result) > max_total_chars:
        result = result[: max_total_chars - 1].rstrip() + "…"
    return result
