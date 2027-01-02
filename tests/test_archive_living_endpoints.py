"""Unit tests for GET /api/archive/on_this_day and GET /api/archive/random."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from unittest.mock import MagicMock

from src import archive, blog_fetcher
import src.config.config as cfg
from src.webui_modules.archive import common as archive_common
from src.webui_modules.archive.home import handle_home_extras


def _reset_dbs(monkeypatch, tmp_path):
    archive.close_db()
    conn = getattr(archive_common._blog_db_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
        archive_common._blog_db_local.conn = None

    monkeypatch.setattr(cfg, "ARCHIVE_DIR", str(tmp_path / "archive"))
    monkeypatch.setattr(blog_fetcher, "BLOG_DB_PATH", tmp_path / "blogs.db")
    monkeypatch.setattr(blog_fetcher, "BLOG_IMAGE_DIR", tmp_path / "blog_images")
    monkeypatch.setattr(blog_fetcher, "_blog_images_healed", False)


def _cleanup_dbs():
    archive.close_db()
    conn = getattr(archive_common._blog_db_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
        archive_common._blog_db_local.conn = None


def _make_handler(path: str):
    h = MagicMock()
    h.path = path
    h.command = "GET"
    captured: dict = {}

    def _send(payload, code=200):
        captured["payload"] = payload
        captured["code"] = code

    h._send_json = _send
    return h, captured


def _seed_sample_data():
    now_jst = datetime.now(timezone(timedelta(hours=9)))
    cur_year = now_jst.year
    past_year = cur_year - 2
    mmdd = now_jst.strftime("%m-%d")
    # Pick a UTC timestamp that lands on `mmdd` in JST (12:00 JST = 03:00 UTC)
    past_utc = f"{past_year:04d}-{mmdd}T03:00:00Z"
    cur_utc = f"{cur_year:04d}-{mmdd}T03:00:00Z"
    other_mmdd = "01-02" if mmdd == "01-01" else "01-01"
    other_utc = f"{past_year:04d}-{other_mmdd}T03:00:00Z"

    db = archive.init_db()
    assert db is not None
    rows = [
        ("m-past", "冨里 奈央", "冨里_奈央", past_year, int(mmdd[:2]), "text", past_utc, past_utc, "去年の今日！", "往年今日！", "[]", "", "{}"),
        ("m-cur", "冨里 奈央", "冨里_奈央", cur_year, int(mmdd[:2]), "text", cur_utc, cur_utc, "今年の今日！", "今年今日！", "[]", "", "{}"),
        ("m-other", "小坂 菜緒", "小坂_菜緒", past_year, 1, "text", other_utc, other_utc, "元日だよ", "元旦快乐", "[]", "", "{}"),
    ]
    db.executemany(
        """
        INSERT INTO messages (
            id, member_name, member_dir, year, month, type,
            published_at, updated_at, text, translation, tags, local_file, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    db.commit()

    bdb = archive_common.get_blog_db()
    bdb.execute(
        """
        INSERT INTO blog_posts (
            group_key, author, title, title_zh, url, date,
            body_html, body_text, translation, images_json, image_paths_json, image_count, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "nogizaka",
            "賀喜遥香",
            "去年のブログ",
            "去年的博客",
            "https://example.com/blog/past",
            f"{past_year:04d}-{mmdd} 18:00",
            "<p>hi</p>",
            "hi",
            "嗨",
            json.dumps([]),
            json.dumps([]),
            0,
            "{}",
        ),
    )
    bdb.execute(
        """
        INSERT INTO blog_posts (
            group_key, author, title, title_zh, url, date,
            body_html, body_text, translation, images_json, image_paths_json, image_count, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "hinatazaka",
            "小坂菜緒",
            "今年のブログ",
            "今年的博客",
            "https://example.com/blog/cur",
            f"{cur_year:04d}-{mmdd} 19:00",
            "<p>now</p>",
            "now",
            "现在",
            json.dumps([]),
            json.dumps([]),
            0,
            "{}",
        ),
    )
    bdb.commit()
    return cur_year, past_year, mmdd


def test_on_this_day_matches_past_years_only(monkeypatch, tmp_path):
    _reset_dbs(monkeypatch, tmp_path)
    try:
        cur_year, past_year, mmdd = _seed_sample_data()
        h, cap = _make_handler(f"/api/archive/on_this_day?mmdd={mmdd}")
        assert handle_home_extras(h, "on_this_day") is True
        assert cap["code"] == 200
        data = cap["payload"]
        assert data["ok"] is True
        assert data["mmdd"] == mmdd
        assert data["total"] == len(data["items"]) == 2
        years = {item["year"] for item in data["items"]}
        assert years == {past_year}
        assert cur_year not in years
        types = {item["type"] for item in data["items"]}
        assert types == {"msg", "blog"}
    finally:
        _cleanup_dbs()


def test_on_this_day_invalid_mmdd_falls_back_to_today(monkeypatch, tmp_path):
    _reset_dbs(monkeypatch, tmp_path)
    try:
        _seed_sample_data()
        now_mmdd = datetime.now(timezone(timedelta(hours=9))).strftime("%m-%d")
        h, cap = _make_handler("/api/archive/on_this_day?mmdd=99-99")
        assert handle_home_extras(h, "on_this_day") is True
        assert cap["payload"]["ok"] is True
        assert cap["payload"]["mmdd"] == now_mmdd
    finally:
        _cleanup_dbs()


def test_on_this_day_empty_db(monkeypatch, tmp_path):
    _reset_dbs(monkeypatch, tmp_path)
    try:
        h, cap = _make_handler("/api/archive/on_this_day?mmdd=05-05")
        assert handle_home_extras(h, "on_this_day") is True
        assert cap["code"] == 200
        assert cap["payload"]["ok"] is True
        assert cap["payload"]["items"] == []
        assert cap["payload"]["total"] == 0
    finally:
        _cleanup_dbs()


def test_random_memory_empty_and_single_source_fallback(monkeypatch, tmp_path):
    _reset_dbs(monkeypatch, tmp_path)
    try:
        # Both empty -> item is None
        h_empty, cap_empty = _make_handler("/api/archive/random")
        assert handle_home_extras(h_empty, "random") is True
        assert cap_empty["payload"] == {"ok": True, "item": None}

        # Blog-only fallback
        bdb = archive_common.get_blog_db()
        bdb.execute(
            """
            INSERT INTO blog_posts (
                group_key, author, title, title_zh, url, date,
                body_html, body_text, translation, images_json, image_paths_json, image_count, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "sakurazaka",
                "森田ひかる",
                "桜の季節",
                "樱花季节",
                "https://example.com/blog/only",
                "2024-04-01 12:00",
                "<p>ok</p>",
                "ok",
                "好",
                "[]",
                "[]",
                0,
                "{}",
            ),
        )
        bdb.commit()
        h_blog, cap_blog = _make_handler("/api/archive/random")
        assert handle_home_extras(h_blog, "random") is True
        assert cap_blog["payload"]["ok"] is True
        assert cap_blog["payload"]["item"]["type"] == "blog"
        assert cap_blog["payload"]["item"]["author"] == "森田ひかる"

        # Add message and verify unknown sub returns False
        assert handle_home_extras(h_blog, "unknown_route") is False
    finally:
        _cleanup_dbs()
