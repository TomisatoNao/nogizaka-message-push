import json
import sqlite3
from types import SimpleNamespace


def _make_blog_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE blog_posts (
            id INTEGER PRIMARY KEY,
            group_key TEXT,
            author TEXT,
            title TEXT,
            title_zh TEXT,
            url TEXT,
            date TEXT,
            body_html TEXT,
            body_text TEXT,
            translation TEXT,
            content_json TEXT,
            translation_model TEXT,
            images_json TEXT,
            image_paths_json TEXT,
            raw_json TEXT
        )"""
    )
    return conn


def _call_blog_detail(blogs_mod, blog_id: int) -> dict:
    out: dict = {}
    handler = SimpleNamespace(
        path=f"/api/archive/blogs?id={blog_id}",
        command="GET",
        headers={},
        _send_json=lambda payload, code=200: out.update({"code": code, "body": payload}),
    )
    assert blogs_mod.handle_blogs(handler, "blogs", lambda **_: True, lambda: {}) is True
    assert out["code"] == 200
    return out["body"]["post"]


def test_blog_detail_resolves_local_files_under_blog_image_dir(tmp_path, monkeypatch):
    from src.webui_modules.archive import blogs

    img_dir = tmp_path / "blog_images"
    post_dir = img_dir / "hinatazaka" / "大越 ひなの" / "話し足りない!-20261208"
    post_dir.mkdir(parents=True)
    (post_dir / "01.jpg").write_bytes(b"img1")
    (post_dir / "02.jpg").write_bytes(b"img2")

    db = _make_blog_db()
    try:
        cdn_urls = [
            "https://cdn.hinatazaka46.com/files/14/diary/official/member/moblog/202612/mobeR2FG1.jpg",
            "https://cdn.hinatazaka46.com/files/14/diary/official/member/moblog/202612/moboQu4Vf.jpg",
        ]
        # 同时覆盖 Windows 反斜杠与冗余的 data/blog_images/ 前缀
        local_paths = [
            r"hinatazaka\大越 ひなの\話し足りない!-20261208\01.jpg",
            "data/blog_images/hinatazaka/大越 ひなの/話し足りない!-20261208/02.jpg",
        ]
        db.execute(
            """INSERT INTO blog_posts
               (id, group_key, author, title, title_zh, url, date, body_html, body_text,
                translation, content_json, translation_model, images_json, image_paths_json, raw_json)
               VALUES (1, 'hinatazaka', '大越 ひなの', '話し足りない!', '还没聊够呢',
                       'https://example.test/1', '2026-12-08 21:40', '<p><img src="a"><img src="b"></p>',
                       '', '', '[]', '', ?, ?, '{}')""",
            (json.dumps(cdn_urls), json.dumps(local_paths, ensure_ascii=False)),
        )
        db.commit()

        monkeypatch.setattr(blogs, "BLOG_IMAGE_DIR", img_dir)
        monkeypatch.setattr(blogs, "_get_db", lambda: db)

        post = _call_blog_detail(blogs, 1)
        assert post["resolved_images"] == [
            "/api/archive/blog_media/hinatazaka/%E5%A4%A7%E8%B6%8A%20%E3%81%B2%E3%81%AA%E3%81%AE/%E8%A9%B1%E3%81%97%E8%B6%B3%E3%82%8A%E3%81%AA%E3%81%84%21-20261208/01.jpg",
            "/api/archive/blog_media/hinatazaka/%E5%A4%A7%E8%B6%8A%20%E3%81%B2%E3%81%AA%E3%81%AE/%E8%A9%B1%E3%81%97%E8%B6%B3%E3%82%8A%E3%81%AA%E3%81%84%21-20261208/02.jpg",
        ]
    finally:
        db.close()


def test_blog_detail_falls_back_to_cdn_for_missing_local_file_and_supports_sparse_slots(tmp_path, monkeypatch):
    from src.webui_modules.archive import blogs

    img_dir = tmp_path / "blog_images"
    post1_dir = img_dir / "nogizaka" / "member" / "post1"
    post1_dir.mkdir(parents=True)
    (post1_dir / "01.jpg").write_bytes(b"ok")

    post2_dir = img_dir / "17804"
    post2_dir.mkdir(parents=True)
    (post2_dir / "05_hq.jpg").write_bytes(b"hq")

    db = _make_blog_db()
    try:
        db.execute(
            """INSERT INTO blog_posts
               (id, group_key, author, title, title_zh, url, date, body_html, body_text,
                translation, content_json, translation_model, images_json, image_paths_json, raw_json)
               VALUES (1, 'nogizaka', 'member', 'post1', '', 'https://example.test/1', '2026-12-08 21:00',
                       '<p>body</p>', '', '', '[]', '', ?, ?, '{}')""",
            (
                json.dumps(["https://cdn.example.test/1.jpg", "https://cdn.example.test/2.jpg"]),
                json.dumps(["nogizaka/member/post1/01.jpg", "nogizaka/member/post1/02_missing.jpg"]),
            ),
        )
        sparse_cdns = [
            "https://static.example.com/deco/01.gif",
            "https://static.example.com/deco/02.gif",
            "https://static.example.com/deco/03.gif",
            "https://static.example.com/deco/04.gif",
            "https://static.example.com/photo/05.jpg",
            "https://static.example.com/deco/06.gif",
        ]
        db.execute(
            """INSERT INTO blog_posts
               (id, group_key, author, title, title_zh, url, date, body_html, body_text,
                translation, content_json, translation_model, images_json, image_paths_json, raw_json)
               VALUES (2, 'nogizaka', 'member', 'post2', '', 'https://example.test/2', '2026-12-08 22:00',
                       '<p>body</p>', '', '', '[]', '', ?, ?, '{}')""",
            (json.dumps(sparse_cdns), json.dumps(["17804/05_hq.jpg"])),
        )
        db.commit()

        monkeypatch.setattr(blogs, "BLOG_IMAGE_DIR", img_dir)
        monkeypatch.setattr(blogs, "_get_db", lambda: db)

        post1 = _call_blog_detail(blogs, 1)
        assert post1["resolved_images"] == [
            "/api/archive/blog_media/nogizaka/member/post1/01.jpg",
            "https://cdn.example.test/2.jpg",
        ]

        post2 = _call_blog_detail(blogs, 2)
        assert post2["resolved_images"] == [
            "https://static.example.com/deco/01.gif",
            "https://static.example.com/deco/02.gif",
            "https://static.example.com/deco/03.gif",
            "https://static.example.com/deco/04.gif",
            "/api/archive/blog_media/17804/05_hq.jpg",
            "https://static.example.com/deco/06.gif",
        ]
    finally:
        db.close()
