"""Tests for per-member local blog image summary and safe purge (Issue #34)."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3

from src.webui_modules.archive.blog_local_images import (
    compute_local_images_summary,
    purge_member_local_images,
)


def _init_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE blog_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_key TEXT NOT NULL,
            author TEXT NOT NULL,
            title TEXT,
            body_html TEXT,
            translation TEXT,
            images_json TEXT,
            image_paths_json TEXT
        )
        """
    )
    return conn


def test_summary_and_purge_preserve_text_translation_and_cdn_urls(tmp_path: Path):
    image_root = tmp_path / "blog_images"
    nogi_dir = image_root / "nogizaka" / "member_a"
    sakura_dir = image_root / "sakurazaka" / "member_b"
    nogi_dir.mkdir(parents=True)
    sakura_dir.mkdir(parents=True)

    f1 = nogi_dir / "img1.jpg"
    f2 = nogi_dir / "img2.jpg"
    f3 = sakura_dir / "img3.jpg"
    outside = tmp_path / "secret.txt"

    f1.write_bytes(b"a" * 2048)
    f2.write_bytes(b"b" * 1024)
    f3.write_bytes(b"c" * 4096)
    outside.write_bytes(b"do-not-delete")

    db = _init_db()
    db.execute(
        """
        INSERT INTO blog_posts (group_key, author, title, body_html, translation, images_json, image_paths_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "nogizaka",
            "冨里 奈央",
            "测试博客",
            "<p>こんにちは</p>",
            "<p>你好</p>",
            json.dumps(["https://www.nogizaka46.com/files/1.jpg", "https://www.nogizaka46.com/files/2.jpg"]),
            json.dumps(["nogizaka/member_a/img1.jpg", "nogizaka/member_a/img2.jpg", "../secret.txt"]),
        ),
    )
    db.execute(
        """
        INSERT INTO blog_posts (group_key, author, title, body_html, translation, images_json, image_paths_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "sakurazaka",
            "森田 ひかる",
            "櫻坂测试",
            "<p>おはよう</p>",
            "<p>早安</p>",
            json.dumps(["https://sakurazaka46.com/files/3.jpg"]),
            json.dumps(["sakurazaka/member_b/img3.jpg"]),
        ),
    )

    summary = compute_local_images_summary(db, image_root=image_root)
    assert summary["ok"] is True
    assert summary["member_count"] == 2
    assert summary["total_files"] == 3
    assert summary["total_bytes"] == 2048 + 1024 + 4096

    # Dry run does not delete anything
    preview = purge_member_local_images(
        db, [{"group_key": "nogizaka", "author": "冨里 奈央"}], dry_run=True, image_root=image_root,
    )
    assert preview["dry_run"] is True
    assert preview["file_count"] == 2
    assert preview["freed_bytes"] == 3072
    assert f1.exists() and f2.exists() and outside.exists()

    # Real purge deletes ONLY selected member's files inside image_root
    res = purge_member_local_images(
        db, [{"group_key": "nogizaka", "author": "冨里 奈央"}], dry_run=False, image_root=image_root,
    )
    assert res["ok"] is True
    assert res["affected_posts"] == 1
    assert res["deleted_files"] == 2
    assert res["freed_bytes"] == 3072
    assert not f1.exists() and not f2.exists()
    assert f3.exists()  # unselected member untouched
    assert outside.exists()  # path traversal blocked

    # Blog text, translation, and official CDN URLs are 100% preserved
    row = db.execute(
        "SELECT body_html, translation, images_json, image_paths_json FROM blog_posts WHERE author = ?",
        ("冨里 奈央",),
    ).fetchone()
    assert row[0] == "<p>こんにちは</p>"
    assert row[1] == "<p>你好</p>"
    assert json.loads(row[2]) == [
        "https://www.nogizaka46.com/files/1.jpg",
        "https://www.nogizaka46.com/files/2.jpg",
    ]
    assert row[3] == "[]"
