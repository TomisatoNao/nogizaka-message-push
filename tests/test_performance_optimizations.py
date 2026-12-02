"""Performance optimization regression tests (random photo, gallery index, blog image_count, FTS5 rowid, Chromium pool)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

from src import archive, archive_query, blog_card_renderer, blog_fetcher
from src.webui_modules.archive import home


def test_blog_db_backfills_and_maintains_image_count(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "blogs.db"
    blog_fetcher.close_blog_db()
    monkeypatch.setattr(blog_fetcher, "BLOG_DB_PATH", db_path)
    monkeypatch.setattr(blog_fetcher, "_blog_images_healed", True)
    blog_fetcher._blog_db_schema_ready.clear()

    # Create a legacy blog_posts table without image_count
    legacy = sqlite3.connect(str(db_path))
    legacy.execute(
        """
        CREATE TABLE blog_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_key TEXT NOT NULL,
            author TEXT NOT NULL,
            title TEXT NOT NULL,
            url TEXT NOT NULL UNIQUE,
            date TEXT,
            images_json TEXT,
            image_paths_json TEXT,
            raw_json TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """
    )
    legacy.execute(
        """
        INSERT INTO blog_posts (group_key, author, title, url, date, images_json, image_paths_json, raw_json)
        VALUES ('nogizaka', '井上和', '旧博文', 'https://example.test/old1', '2026-12-01',
                '["https://a/1.jpg", "https://a/2.jpg"]', '["a/1.jpg"]', '{}');
        """
    )
    legacy.commit()
    legacy.close()

    # init_blog_db must silently add image_count and backfill it to 2
    conn = blog_fetcher.init_blog_db()
    cnt = conn.execute("SELECT image_count FROM blog_posts WHERE url = 'https://example.test/old1'").fetchone()[0]
    assert cnt == 2

    # New inserts via _store_blog_post must populate image_count
    inserted = blog_fetcher._store_blog_post(
        conn,
        {
            "group_key": "nogizaka",
            "author": "井上和",
            "title": "新博文",
            "url": "https://example.test/new1",
            "date": "2026-12-02",
            "images": ["https://a/1.jpg", "https://a/2.jpg", "https://a/3.jpg"],
            "image_paths": ["a/1.jpg", "a/2.jpg", "a/3.jpg"],
        },
    )
    assert inserted is True
    totals = home._blog_media_totals(conn)
    assert totals == {"pictures": 5, "total": 5}
    blog_fetcher.close_blog_db()


def test_gallery_sort_uses_partial_index_without_temp_btree(tmp_path: Path, monkeypatch):
    from config import config as cfg

    monkeypatch.setattr(cfg, "ARCHIVE_DIR", str(tmp_path))
    archive.close_db()
    conn = archive.init_db()
    assert conn is not None

    plan = conn.execute(
        """
        EXPLAIN QUERY PLAN
        SELECT id, member_name, member_dir, published_at, updated_at, text, translation, local_file, year, month, raw_json
        FROM messages
        WHERE +type IN ('picture', 'image') AND local_file IS NOT NULL AND local_file != ''
        ORDER BY COALESCE(published_at, updated_at) DESC, id DESC
        LIMIT 60 OFFSET 0;
        """
    ).fetchall()
    plan_text = " ".join(str(r[3]) for r in plan)
    assert "idx_msg_gallery_sort" in plan_text
    assert "TEMP B-TREE" not in plan_text
    archive.close_db()


def test_archive_fts_rowid_aligned_and_incremental_update_preserves_search(tmp_path: Path, monkeypatch):
    from config import config as cfg

    monkeypatch.setattr(cfg, "ARCHIVE_DIR", str(tmp_path))
    archive.close_db()
    conn = archive.init_db()
    assert conn is not None

    # Save initial message then update its translation
    msg1 = {
        "id": "m100",
        "type": "text",
        "published_at": "2026-12-02T01:00:00Z",
        "updated_at": "2026-12-02T01:00:00Z",
        "text": "こんにちは乃木坂",
        "_translation": "你好乃木坂",
    }
    assert archive._save_msgs_to_sqlite("成员A", 2026, 12, [msg1]) is True

    msg1_updated = dict(msg1, _translation="更新后的翻译内容")
    assert archive._save_msgs_to_sqlite("成员A", 2026, 12, [msg1_updated]) is True

    msg_rowid = conn.execute("SELECT rowid FROM messages WHERE member_dir='成员A' AND id='m100'").fetchone()[0]
    fts_rows = conn.execute("SELECT rowid, translation FROM messages_fts WHERE id='m100'").fetchall()
    assert len(fts_rows) == 1
    assert fts_rows[0][0] == msg_rowid
    assert fts_rows[0][1] == "更新后的翻译内容"

    # Verify DELETE by rowid does not full-scan messages_fts
    del_plan = conn.execute("EXPLAIN QUERY PLAN DELETE FROM messages_fts WHERE rowid = ?", (msg_rowid,)).fetchall()
    assert "INDEX 0:=" in " ".join(str(r[3]) for r in del_plan)
    archive.close_db()


def test_random_photo_uses_indexed_sampling_for_messages_and_blogs(tmp_path: Path, monkeypatch):
    from config import config as cfg

    monkeypatch.setattr(cfg, "ARCHIVE_DIR", str(tmp_path / "archive"))
    archive.close_db()
    conn = archive.init_db()
    assert conn is not None

    # Create a real local message photo
    img_dir = tmp_path / "archive" / "Member1" / "2026" / "12" / "images"
    img_dir.mkdir(parents=True)
    img_file = img_dir / "20261202_100000_p1.jpg"
    img_file.write_bytes(b"\xff\xd8\xff" + b"0" * 512)

    msg = {
        "id": "p1",
        "type": "picture",
        "published_at": "2026-12-02T01:00:00Z",
        "updated_at": "2026-12-02T01:00:00Z",
        "text": "photo caption",
        "_local_file": "2026/12/images/20261202_100000_p1.jpg",
    }
    assert archive._save_msgs_to_sqlite("Member1", 2026, 12, [msg]) is True

    # Point blog_db to an empty temp db so _draw_message_photo is exercised deterministically
    blog_fetcher.close_blog_db()
    monkeypatch.setattr(blog_fetcher, "BLOG_DB_PATH", tmp_path / "blogs.db")
    monkeypatch.setattr(blog_fetcher, "_blog_images_healed", True)
    blog_fetcher._blog_db_schema_ready.clear()
    blog_fetcher.init_blog_db()
    archive_query._random_photo_counts_cache.clear()

    photo = archive_query.get_random_photo()
    assert photo is not None
    assert photo["source"] == "message"
    assert photo["id"] == "p1"

    # Now add a blog photo and verify _draw_blog_photo draws it via indexed id sampling
    blog_img_dir = tmp_path / "blog_images"
    blog_img_dir.mkdir(parents=True)
    blog_img = blog_img_dir / "b1.jpg"
    blog_img.write_bytes(b"\xff\xd8\xff" + b"1" * 512)
    monkeypatch.setattr(blog_fetcher, "BLOG_IMAGE_DIR", blog_img_dir)

    blog_db = blog_fetcher.init_blog_db()
    blog_fetcher._store_blog_post(
        blog_db,
        {
            "group_key": "nogizaka",
            "author": "Member1",
            "title": "Blog Photo",
            "url": "https://example.test/b1",
            "date": "2026-12-02",
            "images": ["https://example.test/b1.jpg"],
            "image_paths": ["b1.jpg"],
        },
    )
    drawn = archive_query._draw_blog_photo()
    assert drawn is not None
    assert drawn["source"] == "blog"
    assert drawn["local_file"] == "b1.jpg"
    assert json.loads(blog_db.execute("SELECT image_paths_json FROM blog_posts").fetchone()[0]) == ["b1.jpg"]

    blog_fetcher.close_blog_db()
    archive.close_db()


def test_chromium_pool_reuses_browser_and_reclaims_on_idle(monkeypatch):
    monkeypatch.setattr(blog_card_renderer, "_BROWSER_IDLE_SECONDS", 0.05)

    state = {"launches": 0, "closes": 0, "stops": 0}

    class _FakeBrowser:
        def __init__(self):
            self._connected = True

        def is_connected(self) -> bool:
            return self._connected

        async def close(self) -> None:
            self._connected = False
            state["closes"] += 1

    class _FakeChromium:
        async def launch(self, **_kwargs):
            state["launches"] += 1
            return _FakeBrowser()

    class _FakePW:
        def __init__(self):
            self.chromium = _FakeChromium()

        async def stop(self) -> None:
            state["stops"] += 1

    class _FakeStarter:
        async def start(self):
            return _FakePW()

    pool = blog_card_renderer._ChromiumPool()

    async def _run():
        b1 = await pool.acquire(lambda: _FakeStarter())
        await pool.release()
        b2 = await pool.acquire(lambda: _FakeStarter())
        assert b1 is b2
        await pool.release()
        # Wait for idle auto-close
        await asyncio.sleep(0.12)

    asyncio.run(_run())
    assert state["launches"] == 1
    assert state["closes"] == 1
    assert state["stops"] == 1
