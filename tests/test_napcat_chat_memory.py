"""AI 拟人群聊人格增强模块（本地归档动态记忆 + 真实口吻样本 + FTS5 话题回忆）单元测试。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from src.platforms import napcat_chat_memory as mem


def _create_sample_dbs(tmp_path: Path) -> tuple[Path, Path]:
    archive_db = tmp_path / "archive.db"
    conn = sqlite3.connect(str(archive_db))
    conn.execute(
        """
        CREATE TABLE messages (
            id TEXT,
            member_name TEXT,
            member_dir TEXT,
            year INTEGER,
            month INTEGER,
            type TEXT,
            published_at TEXT,
            updated_at TEXT,
            text TEXT,
            translation TEXT,
            tags TEXT,
            local_file TEXT,
            raw_json TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE messages_fts USING fts5(
            id UNINDEXED,
            member_dir UNINDEXED,
            member_name,
            text,
            translation,
            tags
        )
        """
    )
    rows = [
        ("1", "冨里奈央", "冨里奈央", 2026, 11, "picture", "2026-11-28T11:37:29Z", "2026-11-28T11:37:29Z",
         "B.L.T.1月号本日発売です！！", "B.L.T.1月号今日发售！！久违的杂志拍摄好开心〜", "", "", "{}"),
        ("2", "冨里 奈央", "冨里奈央", 2026, 11, "voice", "2026-11-27T10:27:09Z", "2026-11-27T10:27:09Z",
         "クリスマス大好きでサンタさんの風船買ったよ", "超级喜欢圣诞节，买了150厘米的圣诞老人气球哟〜", "", "", "{}"),
        ("3", "冨里奈央", "冨里奈央", 2026, 11, "text", "2026-11-27T10:21:41Z", "2026-11-27T10:21:41Z",
         "%%%なにしてるのー", "%%%在做什么呢ー", "", "", "{}"),
        ("4", "冨里奈央", "冨里奈央", 2026, 8, "text", "2026-08-10T09:00:00Z", "2026-08-10T09:00:00Z",
         "新しいフィルムカメラで海を撮ったよ📷", "用新买的胶片相机拍了大海哟📷", "", "", "{}"),
        ("5", "井上和", "井上和", 2026, 11, "text", "2026-11-28T12:00:00Z", "2026-11-28T12:00:00Z",
         "にゃぎです", "我是和和", "", "", "{}"),
    ]
    conn.executemany(
        "INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.executemany(
        "INSERT INTO messages_fts (id, member_dir, member_name, text, translation, tags) VALUES (?,?,?,?,?,?)",
        [(r[0], r[2], r[1], r[8], r[9], r[10]) for r in rows],
    )
    conn.commit()
    conn.close()

    blog_db = tmp_path / "blogs.db"
    bconn = sqlite3.connect(str(blog_db))
    bconn.execute(
        """
        CREATE TABLE blog_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_key TEXT,
            author TEXT,
            title TEXT,
            date TEXT,
            body_text TEXT,
            content_json TEXT
        )
        """
    )
    bconn.execute(
        "INSERT INTO blog_posts (group_key, author, title, date, body_text, content_json) VALUES (?,?,?,?,?,?)",
        (
            "nogizaka",
            "冨里 奈央",
            "冬の足音",
            "2026.11.25",
            "冬が近づいてきました",
            json.dumps([{"type": "text", "jp": "冬が近づいてきました", "zh": "冬天的脚步越来越近啦，最近超级想吃热乎乎的关东煮！"}]),
        ),
    )
    bconn.commit()
    bconn.close()
    return archive_db, blog_db


def test_build_persona_memory_prompt_includes_recent_style_and_fts_recall(tmp_path):
    mem.clear_memory_caches()
    archive_db, blog_db = _create_sample_dbs(tmp_path)

    prompt = mem.build_persona_memory_prompt(
        "奈央之前用胶片相机拍过什么呀？",
        member_name="冨里奈央",
        archive_db=archive_db,
        blog_db=blog_db,
    )
    # 1. 包含近期动态与博客
    assert "B.L.T.1月号今日发售" in prompt
    assert "150厘米的圣诞老人气球" in prompt
    assert "博客《冬の足音》" in prompt
    # 2. 自动清洗 %%% 占位符，且严格隔离其他成员（井上和）
    assert "%%%" not in prompt
    assert "我是和和" not in prompt
    # 3. 命中胶片相机相关回忆
    assert "用新买的胶片相机拍了大海" in prompt
    # 4. 包含防出戏约束与长度上限保护
    assert "严禁提及" in prompt
    assert len(prompt) <= 2200


def test_build_persona_memory_compact_mode_and_missing_db_graceful(tmp_path):
    mem.clear_memory_caches()
    # 数据库不存在时静默返回空字符串，绝不抛异常
    empty = mem.build_persona_memory_prompt(
        "圣诞节快乐",
        archive_db=tmp_path / "missing_archive.db",
        blog_db=tmp_path / "missing_blogs.db",
    )
    assert empty == ""

    archive_db, blog_db = _create_sample_dbs(tmp_path)
    compact = mem.build_persona_memory_prompt(
        "圣诞节有什么打算？",
        compact=True,
        archive_db=archive_db,
        blog_db=blog_db,
    )
    assert compact
    assert len(compact) <= 1200


def test_extract_query_keywords_expands_cn_jp_synonyms():
    kws = mem.extract_query_keywords("奈央圣诞节想去哪里看灯光秀呀？")
    assert "圣诞" in kws or "圣诞节" in kws
    assert "クリスマス" in kws
