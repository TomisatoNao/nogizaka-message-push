from pathlib import Path
import sys
import json
from io import BytesIO
from urllib.parse import quote

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.webui_modules.archive import common as archive_common, home as archive_home  # noqa: E402
from src.webui_modules import (  # noqa: E402
    archive_handlers,
    auth_handlers,
    config_service,
    media_service,
    social_handlers,
    static_handler,
    system_handlers,
)


def test_static_handler_mime():
    assert set(static_handler._STATIC_MIME.keys()) == {"admin_icon.svg", "archive_icon.svg"}
    assert static_handler._STATIC_MIME["archive_icon.svg"] == "image/svg+xml"
    assert static_handler._STATIC_MIME["admin_icon.svg"] == "image/svg+xml"


def test_static_handler_serves_all_referenced_assets():
    """dist/index.html 与静态图标白名单完整有效。"""
    static_root = _ROOT / "src" / "webui_static"
    assert (static_root / "dist" / "index.html").is_file()
    for name in static_handler._STATIC_MIME:
        assert (static_root / name).is_file(), f"缺少静态白名单文件: {name}"


class _ResponseHandler:
    def __init__(self, accept_encoding: str = ""):
        self.headers = {"Accept-Encoding": accept_encoding}
        self.sent_headers: list[tuple[str, str]] = []
        self.wfile = BytesIO()
        self._pending_headers = []
        self._pending_set_cookies = []

    def send_response(self, _code):
        pass

    def send_header(self, key, value):
        self.sent_headers.append((key, value))

    def end_headers(self):
        pass


def test_static_handler_respects_gzip_quality_and_consumes_pending_headers():
    handler = _ResponseHandler("gzip;q=0")
    data, headers = static_handler.compress_if_supported(handler, b"x" * 1024)
    assert data == b"x" * 1024
    assert headers == {}

    handler._pending_headers = [("Clear-Site-Data", '"cache"')]
    handler._pending_set_cookies = ["session=abc; HttpOnly"]
    static_handler.send_json(handler, {"ok": True})
    assert ("Vary", "Accept-Encoding") in handler.sent_headers
    assert ("Clear-Site-Data", '"cache"') in handler.sent_headers
    assert ("Set-Cookie", "session=abc; HttpOnly") in handler.sent_headers

    handler.sent_headers.clear()
    static_handler.send_json(handler, {"ok": True})
    assert not any(key in {"Clear-Site-Data", "Set-Cookie"} for key, _ in handler.sent_headers)


def test_static_handler_uses_long_cache_for_versioned_assets():
    handler = _ResponseHandler("gzip")
    handler.path = "/static/archive_icon.svg?v=2"
    static_handler.send_static(handler, "archive_icon.svg")
    headers = dict(handler.sent_headers)
    assert headers["Cache-Control"] == "public, max-age=31536000, immutable"

    handler.sent_headers.clear()
    handler.path = "/static/archive_icon.svg"
    static_handler.send_static(handler, "archive_icon.svg")
    headers = dict(handler.sent_headers)
    assert headers["Cache-Control"] == "public, max-age=120, must-revalidate"


def test_system_handlers_env():
    status = system_handlers.env_status()
    assert isinstance(status, dict)
    assert "GEMINI_API_KEY" in status
    assert "ZHIPU_API_KEY" in status


def test_member_handler_uses_current_directory_api(monkeypatch):
    """成员选择器必须调用当前 fetch_member_directory，而不是已删除的旧符号。"""
    import src.config.credentials as credentials
    from src import member_directory

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

    async def fake_fetch(client, account_id):
        assert isinstance(client, FakeClient)
        assert account_id == "demo"
        return ([
            {
                "id": "55",
                "name": "测试成员",
                "state": "open",
                "tags": ["乃木坂46"],
                "subscription": {
                    "state": "active", "type": "monthly",
                    "start_at": "2026-01-01", "end_at": "2026-12-31",
                    "auto_renewing": True,
                },
            },
            {"id": "56", "name": "离线成员", "state": "closed",
             "subscription": {"state": "expired", "type": "monthly"}},
        ], None)

    monkeypatch.setattr(credentials, "load_all_accounts", lambda: None)
    monkeypatch.setattr(credentials, "is_account_fetch_available", lambda _account: (True, ""))
    monkeypatch.setattr(credentials, "validate_account_cred", lambda _account: (True, ""))
    monkeypatch.setattr(system_handlers.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(member_directory, "fetch_member_directory", fake_fetch)

    handler = _ResponseHandler()
    handler.path = "/api/members?account=demo"
    system_handlers.handle_members(handler, lambda: {"accounts": {"demo": {"group": "nogizaka46"}}})
    payload = json.loads(handler.wfile.getvalue())

    assert payload["ok"]
    assert payload["total"] == 2
    assert payload["subscribed_count"] == 1
    assert payload["past_subscribed_count"] == 1
    assert payload["open_count"] == 1
    assert payload["members"][0]["is_subscribed"]
    assert payload["members"][1]["is_past_subscribed"]
    assert payload["group"] == "nogizaka46"


def test_member_handler_rejects_unsupported_account_group():
    """成员目录只能从四个官方 Message 团体账号拉取。"""
    handler = _ResponseHandler()
    handler.path = "/api/members?account=instagram_only"
    system_handlers.handle_members(
        handler,
        lambda: {"accounts": {"instagram_only": {"group": "other"}}},
    )
    payload = json.loads(handler.wfile.getvalue())

    assert payload["ok"] is False
    assert any("不支持成员目录拉取" in error for error in payload["errors"])


def test_test_push_normalizes_legacy_official_channel():
    """旧版前端的 official 仍应路由到统一的 qq_official 通道。"""
    calls = []

    def callback(channel, target, text):
        calls.append((channel, target, text))
        return True, ""

    handler = _ResponseHandler()
    system_handlers.handle_test_push(
        handler,
        {"channel": "official", "target": "bot1|private", "text": "hello"},
        callback,
    )
    payload = json.loads(handler.wfile.getvalue())

    assert payload["ok"]
    assert calls == [("qq_official", "bot1|private", "hello")]


def test_config_commit_service_rolls_back_both_files_on_env_failure(monkeypatch, tmp_path):
    """组合提交写 .env 失败时，config 与 .env 都恢复到请求前内容。"""
    import src.webui_modules.config_service as service

    config_path = tmp_path / "config.json"
    env_path = tmp_path / ".env"
    original = {"accounts": {}, "monitor": []}
    config_path.write_text(service.serialize_config(original), encoding="utf-8")
    env_path.write_text("ROLLBACK_TOKEN='before'\n", encoding="utf-8")
    history_dir = config_path.parent / "history"
    history_dir.mkdir()
    history_file = history_dir / "config-previous.json"
    history_file.write_text("{\"previous\":true}\n", encoding="utf-8")
    before_config = config_path.read_bytes()
    before_env = env_path.read_bytes()
    before_history = history_file.read_bytes()

    def fail_env(*_args, **_kwargs):
        raise OSError("fixture env write failure")

    monkeypatch.setattr(service, "update_env_file", fail_env)
    try:
        service.commit_config_and_secrets(
            {"accounts": {}, "monitor": [], "translate": True},
            secret_updates={"ROLLBACK_TOKEN": "after"},
            config_path=config_path,
            env_path=env_path,
        )
    except OSError as exc:
        assert "fixture env write failure" in str(exc)
    else:
        raise AssertionError(".env 写入失败时组合提交应抛出异常")

    assert config_path.read_bytes() == before_config
    assert env_path.read_bytes() == before_env
    assert history_file.read_bytes() == before_history
    assert list(history_dir.glob("config-*.json")) == [history_file]


def test_system_handlers_smart_parse():
    import asyncio
    raw_curl = "curl 'https://api.message.nogizaka46.com/v1/messages' -H 'authorization: Bearer my_jwt_token_12345678901234567890'"
    res = asyncio.run(system_handlers.smart_parse_credentials_text(raw_curl))
    assert res["token"] == "my_jwt_token_12345678901234567890"


def test_auth_handlers_loopback():
    assert "127.0.0.1" in auth_handlers.LOOPBACK_HOSTS
    assert "localhost" in auth_handlers.LOOPBACK_HOSTS


def test_auth_cookie_secure_configuration():
    import src.config.config as cfg
    original = cfg.AUTH_COOKIE_SECURE
    try:
        cfg.AUTH_COOKIE_SECURE = True
        assert auth_handlers._cookie("session", "abc", 60).endswith("Secure")
    finally:
        cfg.AUTH_COOKIE_SECURE = original


def test_auth_origin_auto_detects_reverse_proxy_without_manual_origin():
    import src.config.config as cfg
    class Handler(_ResponseHandler):
        def __init__(self, headers):
            super().__init__()
            self.headers = headers

    original = cfg.WEB_ADMIN_ORIGIN
    try:
        cfg.WEB_ADMIN_ORIGIN = ""
        # 代理保留 Host 但未传协议头时，HTTPS Origin 也应能正常登录。
        assert auth_handlers.check_origin(Handler({
            "Host": "push.example.com",
            "Origin": "https://push.example.com",
        }))
        # 标准代理头存在时仍严格校验协议，避免 HTTPS/HTTP 混淆。
        assert auth_handlers.check_origin(Handler({
            "Host": "internal:46046",
            "X-Forwarded-Host": "push.example.com",
            "X-Forwarded-Proto": "https",
            "Origin": "https://push.example.com",
        }))
        assert not auth_handlers.check_origin(Handler({
            "Host": "push.example.com",
            "X-Forwarded-Proto": "http",
            "Origin": "https://push.example.com",
        }))
        assert not auth_handlers.check_origin(Handler({
            "Host": "push.example.com",
            "Origin": "https://evil.example.com",
        }))
        assert not auth_handlers.check_origin(Handler({
            "Host": "push.example.com",
            "Origin": "https://push.example.com:8443",
        }))

        # 配置了固定 Origin 时，自动模式不应放宽该约束。
        cfg.WEB_ADMIN_ORIGIN = "https://admin.example.com"
        assert not auth_handlers.check_origin(Handler({
            "Host": "push.example.com",
            "Origin": "https://push.example.com",
        }))
    finally:
        cfg.WEB_ADMIN_ORIGIN = original


def test_archive_handlers_and_media_service():
    assert archive_handlers.ARCHIVE_TYPES == frozenset({"text", "picture", "image", "video", "voice"})
    assert callable(media_service.serve_file_range)
    assert callable(config_service.validate_config)


def test_message_media_totals_do_not_fall_back_to_total_messages():
    members = [
        {"stats": {"total": 10, "pictures": 3, "videos": 2, "voices": 1}},
        {"stats": {"total": 7, "pictures": 0, "videos": 1, "voices": 0}},
    ]
    assert archive_handlers._message_media_totals(members) == {
        "pictures": 3,
        "videos": 3,
        "voices": 1,
        "total": 7,
    }


def test_blog_media_totals_count_actual_images_not_posts():
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE blog_posts (images_json TEXT, image_paths_json TEXT)")
    db.executemany(
        "INSERT INTO blog_posts (images_json, image_paths_json) VALUES (?, ?)",
        [
            ('["remote-1", "remote-2"]', '["local-1", "local-2"]'),
            ('["remote-3"]', '[]'),
            ('not-json', '["local-4", "local-5", "local-6"]'),
        ],
    )
    db.commit()

    assert archive_handlers._blog_media_totals(db) == {
        "pictures": 6,
        "total": 6,
    }


def test_blog_calendar_endpoint_filters_group_author_and_invalid_dates(monkeypatch):
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE blog_posts (group_key TEXT, author TEXT, date TEXT)")
    db.executemany(
        "INSERT INTO blog_posts (group_key, author, date) VALUES (?, ?, ?)",
        [
            ("nogizaka", "冨里 奈央", "2026-08-01 10:00"),
            ("nogizaka", "冨里奈央", "2026-08-01 12:00"),
            ("nogizaka", "冨里 奈央", "2026-08-02 10:00"),
            ("nogizaka", "池田 瑛紗", "2026-08-01 10:00"),
            ("sakurazaka", "冨里 奈央", "2026-08-01 10:00"),
            ("nogizaka", "冨里 奈央", "not-a-date"),
        ],
    )
    db.commit()
    monkeypatch.setattr(archive_common, "get_blog_db", lambda: db)
    monkeypatch.setattr(archive_handlers, "get_blog_db", lambda: db)

    class Handler(_ResponseHandler):
        def __init__(self, path):
            super().__init__()
            self.path = path
            self.command = "GET"
            self.payload = None
            self.code = None

        def _send_json(self, payload, code=200):
            self.payload = payload
            self.code = code

    groups = Handler("/api/archive/blog_groups")
    archive_handlers.handle_archive(groups, "blog_groups", lambda **_: True, lambda: None)
    assert groups.code == 200
    assert [(item["key"], item["total"]) for item in groups.payload["groups"]] == [
        ("nogizaka", 5),
        ("sakurazaka", 1),
    ]

    all_posts = Handler("/api/archive/blog_calendar?group=nogizaka")
    archive_handlers.handle_archive(all_posts, "blog_calendar", lambda **_: True, lambda: None)
    assert all_posts.code == 200
    assert all_posts.payload["days"] == {"2026-08-01": 3, "2026-08-02": 1}
    assert all_posts.payload["total"] == 4
    assert all_posts.payload["first_date"] == "2026-08-01"
    assert all_posts.payload["last_date"] == "2026-08-02"

    author = Handler("/api/archive/blog_calendar?group=nogizaka&author=" + quote("冨里 奈央"))
    archive_handlers.handle_archive(author, "blog_calendar", lambda **_: True, lambda: None)
    assert author.code == 200
    assert author.payload["days"] == {"2026-08-01": 2, "2026-08-02": 1}
    assert author.payload["total"] == 3


def test_blog_list_endpoint_returns_summary_dto_without_full_body(monkeypatch):
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute(
        """CREATE TABLE blog_posts (
            id INTEGER PRIMARY KEY, group_key TEXT, author TEXT, title TEXT, url TEXT,
            date TEXT, body_html TEXT, body_text TEXT, translation TEXT,
            content_json TEXT, translation_model TEXT, images_json TEXT,
            image_paths_json TEXT, raw_json TEXT
        )"""
    )
    db.execute(
        """INSERT INTO blog_posts
           (id, group_key, author, title, url, date, body_html, body_text,
            translation, content_json, translation_model, images_json, image_paths_json, raw_json)
           VALUES (1, 'nogizaka', '冨里 奈央', '夏のブログ', 'https://example.test/1',
                   '2026-08-01 10:00', '<p>正文</p>', ?, '译文', '[]', '', ?, ?, '{}')""",
        ("正文 " * 400, '["https://cdn.test/cover.jpg"]', '["nogizaka/1/cover.jpg"]'),
    )
    db.commit()
    monkeypatch.setattr(archive_common, "get_blog_db", lambda: db)
    monkeypatch.setattr(archive_handlers, "get_blog_db", lambda: db)

    class Handler(_ResponseHandler):
        def __init__(self, path):
            super().__init__()
            self.path = path
            self.command = "GET"
            self.payload = None
            self.code = None

        def _send_json(self, payload, code=200):
            self.payload = payload
            self.code = code

    handler = Handler("/api/archive/blogs?group=nogizaka&page=1&per_page=24")
    archive_handlers.handle_archive(handler, "blogs", lambda **_: True, lambda: None)

    assert handler.code == 200
    post = handler.payload["posts"][0]
    assert post["id"] == 1
    assert post["cover"] == "/api/archive/blog_media/nogizaka/1/cover.jpg"
    assert post["cover_original"] == "https://cdn.test/cover.jpg"
    assert post["has_translation"] is True
    assert len(post["excerpt"]) <= 261
    assert "body_html" not in post
    assert "raw_json" not in post
    assert "images_json" not in post

    detail = Handler("/api/archive/blogs?id=1")
    archive_handlers.handle_archive(detail, "blogs", lambda **_: True, lambda: None)
    assert detail.code == 200
    assert detail.payload["post"]["body_html"] == "<p>正文</p>"


def test_blog_search_multi_term_and_escaping_and_case_insensitive(monkeypatch):
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute(
        """CREATE TABLE blog_posts (
            id INTEGER PRIMARY KEY, group_key TEXT, author TEXT, title TEXT, url TEXT,
            date TEXT, body_html TEXT, body_text TEXT, translation TEXT,
            content_json TEXT, translation_model TEXT, images_json TEXT,
            image_paths_json TEXT, raw_json TEXT
        )"""
    )
    db.executemany(
        """INSERT INTO blog_posts
           (id, group_key, author, title, url, date, body_html, body_text,
            translation, content_json, translation_model, images_json, image_paths_json, raw_json)
           VALUES (?, 'nogizaka', '冨里 奈央', ?, 'https://example.test',
                   ?, '<p>body</p>', ?, ?, '[]', '', '[]', '[]', '{}')""",
        [
            (1, "アンダーライブ リハーサル", "2026-08-01 10:00", "今日はUNDER LIVEの通しリハーサルでした！楽しかった！", "今天是Live总彩排！"),
            (2, "日常の100%満足な日", "2026-08-02 10:00", "100%の力を出し切ったよ_特別な一日", "发挥了100%的实力_特别的一天"),
            (3, "普通のタイトル", "2026-08-03 10:00", "何気ない日常の文章です。", "平淡日常"),
        ],
    )
    db.commit()
    monkeypatch.setattr(archive_common, "get_blog_db", lambda: db)
    monkeypatch.setattr(archive_handlers, "get_blog_db", lambda: db)

    class Handler(_ResponseHandler):
        def __init__(self, path):
            super().__init__()
            self.path = path
            self.command = "GET"
            self.payload = None
            self.code = None

        def _send_json(self, payload, code=200):
            self.payload = payload
            self.code = code

    # 1. 多词分词 AND 语义匹配（不同语序，同时命中标题与正文）
    multi_term = Handler("/api/archive/blogs?group=nogizaka&q=" + quote("リハーサル アンダー"))
    archive_handlers.handle_archive(multi_term, "blogs", lambda **_: True, lambda: None)
    assert multi_term.code == 200
    assert multi_term.payload["total"] == 1
    assert multi_term.payload["posts"][0]["id"] == 1

    # 2. 大小写不敏感测试
    case_insensitive = Handler("/api/archive/blogs?group=nogizaka&q=live")
    archive_handlers.handle_archive(case_insensitive, "blogs", lambda **_: True, lambda: None)
    assert case_insensitive.code == 200
    assert case_insensitive.payload["total"] == 1
    assert case_insensitive.payload["posts"][0]["id"] == 1

    # 3. SQL 通配符安全转义（搜索 % 不穿透匹配全量，搜索 _ 不匹配单字符）
    percent_search = Handler("/api/archive/blogs?group=nogizaka&q=" + quote("100%"))
    archive_handlers.handle_archive(percent_search, "blogs", lambda **_: True, lambda: None)
    assert percent_search.code == 200
    assert percent_search.payload["total"] == 1
    assert percent_search.payload["posts"][0]["id"] == 2

    underscore_search = Handler("/api/archive/blogs?group=nogizaka&q=" + quote("切ったよ_特別"))
    archive_handlers.handle_archive(underscore_search, "blogs", lambda **_: True, lambda: None)
    assert underscore_search.code == 200
    assert underscore_search.payload["total"] == 1
    assert underscore_search.payload["posts"][0]["id"] == 2

    # 搜索单个下划线只匹配包含字面值下划线的文章，不应匹配所有文章
    single_underscore = Handler("/api/archive/blogs?group=nogizaka&q=_")
    archive_handlers.handle_archive(single_underscore, "blogs", lambda **_: True, lambda: None)
    assert single_underscore.code == 200
    assert single_underscore.payload["total"] == 1
    assert single_underscore.payload["posts"][0]["id"] == 2

    # 4. 超长关键词校验（> 100 字符直接返回 400）
    too_long = Handler("/api/archive/blogs?group=nogizaka&q=" + quote("a" * 101))
    archive_handlers.handle_archive(too_long, "blogs", lambda **_: True, lambda: None)
    assert too_long.code == 400
    assert "超过 100 个字符" in too_long.payload["errors"][0]


def test_blog_calendar_search_query_filter(monkeypatch):
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute(
        """CREATE TABLE blog_posts (
            id INTEGER PRIMARY KEY, group_key TEXT, author TEXT, title TEXT,
            date TEXT, body_text TEXT, translation TEXT
        )"""
    )
    db.executemany(
        """INSERT INTO blog_posts (id, group_key, author, title, date, body_text, translation)
           VALUES (?, 'nogizaka', '冨里 奈央', ?, ?, ?, ?)""",
        [
            (1, "アンダーライブ", "2026-08-01 10:00", "リハーサル開始", "开始彩排"),
            (2, "アンダーライブ", "2026-08-01 14:00", "本番初日", "初日演出"),
            (3, "普通の日常", "2026-08-02 10:00", "美味しいケーキ", "美味蛋糕"),
        ],
    )
    db.commit()
    monkeypatch.setattr(archive_common, "get_blog_db", lambda: db)
    monkeypatch.setattr(archive_handlers, "get_blog_db", lambda: db)

    class Handler(_ResponseHandler):
        def __init__(self, path):
            super().__init__()
            self.path = path
            self.command = "GET"
            self.payload = None
            self.code = None

        def _send_json(self, payload, code=200):
            self.payload = payload
            self.code = code

    # 不带 q 时：统计全量有效天数
    cal_all = Handler("/api/archive/blog_calendar?group=nogizaka")
    archive_handlers.handle_archive(cal_all, "blog_calendar", lambda **_: True, lambda: None)
    assert cal_all.code == 200
    assert cal_all.payload["days"] == {"2026-08-01": 2, "2026-08-02": 1}
    assert cal_all.payload["total"] == 3

    # 带 q 时：仅统计命中关键词的文章与日期
    cal_query = Handler("/api/archive/blog_calendar?group=nogizaka&q=" + quote("アンダー ライブ"))
    archive_handlers.handle_archive(cal_query, "blog_calendar", lambda **_: True, lambda: None)
    assert cal_query.code == 200
    assert cal_query.payload["days"] == {"2026-08-01": 2}
    assert cal_query.payload["total"] == 2
    assert cal_query.payload["first_date"] == "2026-08-01"
    assert cal_query.payload["last_date"] == "2026-08-01"
    assert cal_query.payload["query"] == "アンダー ライブ"

    # 超长关键词 400 校验
    cal_too_long = Handler("/api/archive/blog_calendar?group=nogizaka&q=" + quote("x" * 105))
    archive_handlers.handle_archive(cal_too_long, "blog_calendar", lambda **_: True, lambda: None)
    assert cal_too_long.code == 400
    assert "超过 100 个字符" in cal_too_long.payload["errors"][0]


def test_blog_delete_translation_endpoint_clears_translation(monkeypatch):
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.execute(
        """CREATE TABLE blog_posts (
            id INTEGER PRIMARY KEY, author TEXT, title TEXT,
            translation TEXT, content_json TEXT, translation_model TEXT
        )"""
    )
    db.execute(
        """INSERT INTO blog_posts
           (id, author, title, translation, content_json, translation_model)
           VALUES (1, '冨里 奈央', '夏のブログ', '译文', '[{"zh":"翻译"}]', 'gemini-test')"""
    )
    db.commit()
    monkeypatch.setattr(archive_common, "get_blog_db", lambda: db)
    monkeypatch.setattr(archive_handlers, "get_blog_db", lambda: db)
    monkeypatch.setattr(archive_handlers, "record_event", lambda *args, **kwargs: None)

    class Handler(_ResponseHandler):
        def __init__(self, command="POST"):
            super().__init__()
            self.command = command
            self.path = "/api/archive/blogs/delete_translation"
            self.payload = None
            self.code = None

        def _send_json(self, payload, code=200):
            self.payload = payload
            self.code = code

    handler = Handler()
    archive_handlers.handle_archive(
        handler,
        "blogs/delete_translation",
        lambda **kwargs: kwargs.get("need_admin") is True,
        lambda: {"id": 1},
    )
    assert handler.code == 200
    assert handler.payload == {"ok": True, "id": 1, "msg": "已清除该博客的翻译"}
    row = db.execute(
        "SELECT translation, content_json, translation_model FROM blog_posts WHERE id=1"
    ).fetchone()
    assert row == (None, None, None)

    missing = Handler()
    archive_handlers.handle_archive(
        missing,
        "blogs/delete_translation",
        lambda **_: True,
        lambda: {"id": 999},
    )
    assert missing.code == 404
    assert missing.payload["msg"] == "未找到该博客"

    invalid = Handler()
    archive_handlers.handle_archive(
        invalid,
        "blogs/delete_translation",
        lambda **_: True,
        lambda: {"id": "not-a-number"},
    )
    assert invalid.code == 400
    assert "正整数" in invalid.payload["msg"]


def test_blog_translate_endpoint_persists_structured_translation(monkeypatch):
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute(
        """CREATE TABLE blog_posts (
            id INTEGER PRIMARY KEY, group_key TEXT, author TEXT, title TEXT,
            body_html TEXT, translation TEXT, content_json TEXT, translation_model TEXT
        )"""
    )
    db.execute(
        """INSERT INTO blog_posts
           (id, group_key, author, title, body_html, translation, content_json, translation_model)
           VALUES (1, 'nogizaka', '冨里 奈央', '夏のブログ', '<p>こんにちは</p>', NULL, NULL, NULL)"""
    )
    db.commit()
    monkeypatch.setattr(archive_common, "get_blog_db", lambda: db)
    monkeypatch.setattr(archive_handlers, "get_blog_db", lambda: db)

    async def fake_translate(*_args, **_kwargs):
        return ([{"type": "text", "jp": "こんにちは", "zh": "你好"}], "test-model")

    from src import translator
    monkeypatch.setattr(translator, "translate_blog_structured", fake_translate)

    class Handler(_ResponseHandler):
        command = "POST"
        path = "/api/archive/blogs/translate"

        def __init__(self):
            super().__init__()
            self.payload = None
            self.code = None

        def _send_json(self, payload, code=200):
            self.payload = payload
            self.code = code

    handler = Handler()
    archive_handlers.handle_archive(
        handler,
        "blogs/translate",
        lambda **_: True,
        lambda: {"id": 1},
    )

    assert handler.code == 200
    assert handler.payload["ok"] is True
    assert handler.payload["translation_model"] == "test-model"
    row = db.execute(
        "SELECT translation, content_json, translation_model FROM blog_posts WHERE id=1"
    ).fetchone()
    assert row[0] == "<em>こんにちは</em><br><span>你好</span>"
    assert '"zh": "你好"' in row[1]
    assert row[2] == "test-model"


def test_archive_home_cache_is_single_flight(monkeypatch):
    import threading

    cache_key = (1.0, 2.0, "2026-09-01")
    monkeypatch.setattr(archive_home, "_home_cache", None)
    monkeypatch.setattr(archive_home, "_home_cache_key", None)
    monkeypatch.setattr(archive_home, "_home_cache_building", False)
    monkeypatch.setattr(archive_home, "_home_cache_key_for_request", lambda: cache_key)

    started = threading.Event()
    release = threading.Event()
    calls = []

    def fake_impl(handler, _sub, _guard_fn, _read_body_json_fn):
        calls.append(handler)
        started.set()
        if release.wait(2):
            archive_home._home_cache = {"ok": True, "source": "builder"}
            archive_home._home_cache_key = cache_key
            handler._send_json(archive_home._home_cache)

    monkeypatch.setattr(archive_handlers, "_handle_archive_impl", fake_impl)

    class Handler:
        command = "GET"

        def __init__(self):
            self.payload = None

        def _send_json(self, payload, _code=200):
            self.payload = payload

    first, second = Handler(), Handler()
    t1 = threading.Thread(target=archive_handlers.handle_archive, args=(first, "home", lambda **_: True, None))
    t2 = threading.Thread(target=archive_handlers.handle_archive, args=(second, "home", lambda **_: True, None))
    t1.start()
    assert started.wait(1)
    t2.start()
    release.set()
    t1.join(2)
    t2.join(2)

    assert len(calls) == 1
    assert first.payload == second.payload == {"ok": True, "source": "builder"}
    assert archive_home._home_cache_building is False


def test_archive_home_latest_messages_use_one_window_query():
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE messages (id TEXT, member_dir TEXT, type TEXT, text TEXT, translation TEXT, published_at TEXT, updated_at TEXT)"
    )
    db.executemany(
        "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("a-old", "a", "text", "old", "", "2026-08-01 10:00", "2026-08-01 10:00"),
            ("a-new", "a", "text", "new", "译", "2026-09-01 10:00", "2026-09-01 10:00"),
            ("a-mid", "a", "text", "mid", "", "2026-08-20 10:00", "2026-08-20 10:00"),
            ("b-new", "b", "text", "b-new", "", "2026-09-01 11:00", "2026-09-01 11:00"),
            ("ignored", "a", "picture", "image", "", "2026-09-01 12:00", "2026-09-01 12:00"),
        ],
    )
    rows = archive_handlers._load_latest_text_by_member(db, ["a", "b"], limit=2)

    assert [item["id"] for item in rows["a"]] == ["a-new", "a-mid"]
    assert [item["id"] for item in rows["b"]] == ["b-new"]


def test_archive_home_warmup_uses_noop_handler(monkeypatch):
    def fake_handle(handler, sub, _guard_fn, _read_body_json_fn):
        assert sub == "home"
        handler._send_json({"ok": True})

    monkeypatch.setattr(archive_handlers, "handle_archive", fake_handle)
    assert archive_handlers.warm_home_cache() is True


def test_archive_members_payload_separates_monitor_list(monkeypatch):
    """归档 API 保留历史浏览列表，同时单独返回当前监控成员。"""
    from src.webui_modules.archive import messages

    monkeypatch.setattr("src.config.config.MONITOR_LIST", [
        {"m_name": "监控成员", "group_type": "nogizaka46"},
        {"m_name": "无归档成员", "group_type": "yodel"},
    ])
    monkeypatch.setattr(messages._archive, "list_members", lambda: ["监控成员", "历史成员"])
    monkeypatch.setattr(messages._archive, "get_letters_counts", lambda _names: {})
    monkeypatch.setattr(messages._archive, "list_months", lambda _name: [{"count": 2}])
    monkeypatch.setattr(messages._archive, "infer_member_group", lambda _name: "")

    import src.avatar_manager as avatar_manager
    monkeypatch.setattr(avatar_manager, "get_member_avatar_map", lambda: {})

    handler = _ResponseHandler()
    handler.path = "/api/archive/members"
    assert messages.handle_messages(handler, "members", lambda **_: True, lambda: {})
    payload = json.loads(handler.wfile.getvalue())

    assert {item["name"] for item in payload["members"]} == {"监控成员", "历史成员"}
    assert [item["name"] for item in payload["monitor_members"]] == ["监控成员", "无归档成员"]


def test_social_handlers_restore_webui_routes():
    assert callable(social_handlers.handle_subscriptions)
    assert callable(social_handlers.handle_subscriptions_sync)
    assert callable(social_handlers.handle_ig_session_status)
    assert callable(social_handlers.handle_ig_session_save)
    assert callable(social_handlers.handle_ig_session_check)
    assert callable(social_handlers.handle_ig_session_clear)


def test_proxy_test_response_matches_webui_contract(monkeypatch):
    class FakeResponse:
        status_code = 204

    class FakeClient:
        seen_urls = []

        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def head(self, url):
            self.seen_urls.append(url)
            return FakeResponse()

    monkeypatch.setattr(system_handlers.httpx, "AsyncClient", FakeClient)
    handler = _ResponseHandler()
    system_handlers.handle_proxy_test(handler, {"proxy": "http://proxy.example:7890"})
    payload = json.loads(handler.wfile.getvalue())

    assert payload["ok"] and payload["all_ok"] and payload["any_ok"]
    assert payload["success_count"] == payload["total_count"] == 4
    first = payload["results"][0]
    assert first["name"] == first["target"] == "Google (Gemini)"
    assert first["status_code"] == first["status"] == 204
    assert "https://generativelanguage.googleapis.com/v1beta/models" in FakeClient.seen_urls


def test_proxy_test_classifies_transport_failure(monkeypatch):
    class FailingClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def head(self, _url):
            raise system_handlers.httpx.ConnectError("simulated failure")

    monkeypatch.setattr(system_handlers.httpx, "AsyncClient", FailingClient)
    handler = _ResponseHandler()
    system_handlers.handle_proxy_test(handler, {})
    payload = json.loads(handler.wfile.getvalue())

    assert not payload["any_ok"] and not payload["all_ok"]
    assert all(item["error_code"] == "network_error" for item in payload["results"])
    assert all(item["name"] and item["target"] for item in payload["results"])


def test_subscription_sync_reports_partial_failure(monkeypatch):
    async def fake_sync(*_args, **_kwargs):
        return {"healthy": 3}, {"expired": "凭证不可用或已过期"}

    import src.member_directory as member_directory
    monkeypatch.setattr(member_directory, "sync_all_accounts_subscriptions", fake_sync)
    monkeypatch.setattr(member_directory, "get_all_subscriptions", lambda: {"healthy:1": {"state": "active"}})
    handler = _ResponseHandler()

    assert social_handlers.handle_subscriptions_sync(handler)
    payload = json.loads(handler.wfile.getvalue())
    assert payload["ok"] and payload["partial"]
    assert payload["warnings"] == {"expired": "凭证不可用或已过期"}


def test_archive_retry_download_validation(monkeypatch):
    from src.webui_modules.archive import messages

    handler = _ResponseHandler()
    handler.path = "/api/archive/retry_download?member=test_member"
    monkeypatch.setattr(messages._archive, "list_members", lambda: ["test_member"])
    sent_resps = []
    monkeypatch.setattr(messages, "_send_json_resp", lambda h, data, code=200: sent_resps.append((data, code)))

    # 1. Non-dict body
    assert messages.handle_messages(handler, "retry_download", lambda **_: True, lambda: [])
    assert sent_resps[-1][1] == 400

    # 2. Invalid year/month
    assert messages.handle_messages(handler, "retry_download", lambda **_: True, lambda: {"id": "1", "year": "bad", "month": 5})
    assert sent_resps[-1][1] == 400

    # 3. Message not found
    monkeypatch.setattr(messages._archive, "load_month", lambda *a: [])
    assert messages.handle_messages(handler, "retry_download", lambda **_: True, lambda: {"id": "999", "year": 2026, "month": 5})
    assert sent_resps[-1][1] == 404


def test_accounts_verify_route(monkeypatch):
    from unittest.mock import MagicMock
    from src.webui import _Handler
    import src.config.credentials as creds

    handler = _Handler.__new__(_Handler)
    handler.path = "/api/accounts/verify"
    handler.command = "POST"
    handler.headers = {}
    handler._check_host = MagicMock(return_value=True)
    handler._check_origin = MagicMock(return_value=True)
    handler._check_auth = MagicMock(return_value=True)
    sent_resps = []
    handler._send_json = lambda data, code=200: sent_resps.append((data, code))

    # Missing account
    handler._read_body_json = MagicMock(return_value={})
    handler.do_POST()
    assert sent_resps[-1][1] == 400

    # Successful verify
    async def mock_verify(acc):
        return True, "握手成功", {"plan": "active"}

    monkeypatch.setattr(creds, "verify_and_handshake_account", mock_verify)
    handler._read_body_json = MagicMock(return_value={"account": "acc1"})
    handler.do_POST()
    assert sent_resps[-1][0]["ok"] is True
    assert sent_resps[-1][0]["msg"] == "握手成功"


def test_accounts_smart_parse_route(monkeypatch):
    from unittest.mock import MagicMock
    from src.webui import _Handler

    handler = _Handler.__new__(_Handler)
    handler.path = "/api/accounts/smart_parse"
    handler.command = "POST"
    handler.headers = {}
    handler._check_host = MagicMock(return_value=True)
    handler._check_origin = MagicMock(return_value=True)
    handler._check_auth = MagicMock(return_value=True)
    sent_resps = []
    handler._send_json = lambda data, code=200: sent_resps.append((data, code))

    # Missing raw text
    handler._read_body_json = MagicMock(return_value={})
    handler.do_POST()
    assert sent_resps[-1][1] == 400

    # Successful parse
    async def mock_parse(raw, acc=""):
        return {"token": "tok123", "cookie": "c=1", "refresh_token": "rt123", "extracted": []}

    handler._smart_parse_credentials_text = mock_parse
    handler._read_body_json = MagicMock(return_value={"raw": "curl ...", "account": "acc1"})
    handler.do_POST()
    assert sent_resps[-1][0]["ok"] is True
    assert sent_resps[-1][0]["token"] == "tok123"


def test_accounts_rename_route(monkeypatch):
    from unittest.mock import MagicMock
    from src.webui import _Handler
    import src.config.credentials as creds

    handler = _Handler.__new__(_Handler)
    handler.path = "/api/accounts/rename"
    handler.command = "POST"
    handler.headers = {}
    handler._check_host = MagicMock(return_value=True)
    handler._check_origin = MagicMock(return_value=True)
    handler._check_auth = MagicMock(return_value=True)
    sent_resps = []
    handler._send_json = lambda data, code=200: sent_resps.append((data, code))

    # Missing params
    handler._read_body_json = MagicMock(return_value={"old_id": "a"})
    handler.do_POST()
    assert sent_resps[-1][1] == 400

    # Successful rename
    renamed = []
    monkeypatch.setattr(creds, "rename_account", lambda old_id, new_id: renamed.append((old_id, new_id)))
    handler._read_body_json = MagicMock(return_value={"old_id": "acc_old", "new_id": "acc_new"})
    handler.do_POST()
    assert sent_resps[-1][0]["ok"] is True
    assert renamed == [("acc_old", "acc_new")]


