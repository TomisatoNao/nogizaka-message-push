"""Archive recap API: period windows, group/member scope, name search, word frequency, and SPA routes."""

from __future__ import annotations

from datetime import date
import sqlite3
from unittest.mock import Mock

import pytest

from src.webui import _Handler
from src.webui_modules import archive_handlers
from src.webui_modules.archive import report


def _msg_db() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE messages (id TEXT, member_name TEXT, member_dir TEXT, year INT, month INT,"
        " type TEXT, published_at TEXT, updated_at TEXT, text TEXT, raw_json TEXT)"
    )
    rows = [
        # 2026-12-14 (Mon) JST 09:00 -> UTC 00:00
        ("1", "大野_愛実", "text", "2026-12-14T00:00:00Z", "今日もライブ楽しかった！ありがとう"),
        ("2", "大野_愛実", "picture", "2026-12-15T03:00:00Z", "ライブの写真"),
        ("3", "大野_愛実", "video", "2026-12-16T03:00:00Z", ""),
        ("4", "大野_愛実", "voice", "2026-12-16T04:00:00Z", None),
        # UTC 2026-12-20 16:00 = JST 2026-12-21 01:00 -> next week
        ("5", "大野_愛実", "text", "2026-12-20T16:00:00Z", "来週のライブ"),
        ("6", "賀喜_遥香", "text", "2026-12-15T05:00:00Z", "乃木坂のライブ"),
        ("7", "賀喜_遥香", "image", "2026-11-03T05:00:00Z", "先月"),
    ]
    for mid, md, mtype, ts, text in rows:
        db.execute(
            "INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?, '{}')",
            (mid, md, md, int(ts[:4]), int(ts[5:7]), mtype, ts, ts, text),
        )
    db.execute("ALTER TABLE messages ADD COLUMN local_file TEXT")
    db.execute("UPDATE messages SET local_file = '2026/12/voice/a b.m4a' WHERE id = '4'")
    return db


def _blog_db() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE blog_posts (id INTEGER PRIMARY KEY, group_key TEXT, author TEXT, title TEXT,"
        " date TEXT, body_text TEXT, image_count INT)"
    )
    db.executemany(
        "INSERT INTO blog_posts (group_key, author, title, date, body_text, image_count) VALUES (?,?,?,?,?,?)",
        [
            ("hinatazaka", "大野 愛実", "クリスマス", "2026-12-17 18:00", "クリスマスのケーキ", 3),
            ("hinatazaka", "正源司 陽子", "ブログ", "2026-12-18 12:00", "卒業セレモニー", 2),
            ("nogizaka", "賀喜 遥香", "ブログ", "2026-10-01 12:00", "", 0),
        ],
    )
    return db


GROUPS = {"大野_愛実": "hinatazaka", "賀喜_遥香": "nogizaka"}


def _build(**kw):
    kw.setdefault("anchor", date(2026, 12, 17))
    return report.build_report(_msg_db(), _blog_db(), group_of=GROUPS.get, **kw)


def test_period_ranges_are_natural_jst_windows():
    assert report.period_range("week", date(2026, 12, 17)) == (date(2026, 12, 14), date(2026, 12, 21))
    assert report.period_range("month", date(2026, 12, 17)) == (date(2026, 12, 1), date(2027, 1, 1))
    assert report.period_range("year", date(2026, 2, 3)) == (date(2026, 1, 1), date(2027, 1, 1))


def test_week_report_counts_content_types_and_blogs():
    r = _build(period="week")
    s = r["summary"]
    assert (s["messages"], s["text"], s["picture"], s["video"], s["voice"]) == (5, 2, 1, 1, 1)
    assert (s["blogs"], s["blog_images"]) == (2, 5)
    assert s["total"] == 7
    assert len(r["timeline"]) == 7
    assert r["timeline"][0]["messages"] == 1  # Monday
    assert sum(b["blog_images"] for b in r["timeline"]) == s["blog_images"]
    assert r["range"]["prev_anchor"] == "2026-12-13"
    assert r["range"]["next_anchor"] == "2026-12-21"
    groups = {g["key"]: g for g in r["groups"]}
    assert groups["hinatazaka"]["messages"] == 4
    assert groups["nogizaka"]["messages"] == 1


def test_group_filter_and_member_scope():
    r = _build(period="week", group="nogizaka")
    assert r["summary"]["messages"] == 1
    assert r["summary"]["blogs"] == 0
    assert [m["key"] for m in r["members"]] == ["賀喜遥香"]

    personal = _build(period="week", member="大野 愛実")
    assert personal["member"]["key"] == "大野愛実"
    # Messages (member_dir 大野_愛実) and blogs (author 大野 愛実) merge into one person.
    assert personal["summary"]["messages"] == 4
    assert personal["summary"]["blogs"] == 1


@pytest.mark.parametrize("category", report.DETAIL_CATEGORIES)
@pytest.mark.parametrize("scope", [
    {"period": "week"}, {"period": "year", "group": "nogizaka"},
    {"period": "month", "member": "大野 愛実", "word_source": "blog"},
])
def test_category_details_match_summary(category, scope):
    result = _build(category=category, **scope)
    assert result["total"] == _build(**scope)["summary"][category]
    assert len(result["items"]) == result["total"]
    dates = [item["date"] for item in result["items"]]
    assert dates == sorted(dates, reverse=True)
    for item in result["items"]:
        if category not in ("total", "messages"):
            assert item["type"] == ("blog" if category == "blogs" else category)
        if item["type"] == "voice":
            assert item["text"] == ""
            assert item["media_url"].startswith("/api/archive/media/")
            assert item["media_url"].endswith("/2026/12/voice/a%20b.m4a")
        if item["type"] == "blog":
            assert item["title"] and item["media_url"] is None


def test_member_drilldown_pushdown_handles_msg_only_blog_only_and_both():
    # Message-only member in selected period (賀喜 遥香 has a message in Dec, blog only in Oct)
    msg_only = _build(period="week", member="賀喜 遥香", category="total")
    assert msg_only["total"] == 1
    assert msg_only["items"][0]["type"] == "text"
    assert _build(period="week", member="賀喜 遥香", category="blogs")["total"] == 0
    assert _build(period="week", member="賀喜 遥香", word="乃木坂")["total"] == 1

    # Blog-only member (正源司 陽子 has no rows in messages table)
    blog_only = _build(period="week", member="正源司 陽子", category="total")
    assert blog_only["total"] == 1
    assert blog_only["items"][0]["type"] == "blog"
    assert _build(period="week", member="正源司 陽子", category="messages")["total"] == 0
    blog_word = _build(period="week", member="正源司 陽子", word_source="all", word="セレモニー")
    assert blog_word["total"] == 1 and blog_word["items"][0]["type"] == "blog"

    # Both messages and blogs (大野 愛実)
    both = _build(period="week", member="大野 愛実", category="total")
    assert both["total"] == 5
    assert {item["type"] for item in both["items"]} == {"text", "picture", "video", "voice", "blog"}


def test_voice_details_paginate_and_keep_entries_without_files():
    db = _msg_db()
    db.executemany(
        "INSERT INTO messages (id,member_dir,type,published_at) VALUES (?, 'A', 'audio', '2026-12-16T00:00:00Z')",
        [(str(i),) for i in range(11)],
    )
    args = dict(anchor=date(2026, 12, 17), category="voice", member="A")
    first = report.build_report(db, None, **args)
    second = report.build_report(db, None, page=2, **args)
    assert first["total_pages"] == 2
    assert len(first["items"]) == 10 and len(second["items"]) == 1
    assert len({item["id"] for item in first["items"] + second["items"]}) == 11
    assert all(item["media_url"] is None for item in first["items"])


def test_name_search_filters_ranking_only():
    r = _build(period="year", q="愛")
    assert [m["key"] for m in r["members"]] == ["大野愛実"]
    assert r["summary"]["messages"] == 7


def test_month_and_year_buckets():
    month = _build(period="month")
    assert len(month["timeline"]) == 31
    year = _build(period="year")
    assert [b["key"] for b in year["timeline"]][:2] == ["2026-01", "2026-02"]
    by_key = {b["key"]: b for b in year["timeline"]}
    assert by_key["2026-11"]["picture"] == 1
    assert by_key["2026-10"]["blogs"] == 1


def test_top_words_respect_scope_and_source():
    r = _build(period="week")
    words = {w["word"]: w["count"] for w in r["top_words"]}
    assert words["ライブ"] == 3
    assert words["ありがとう"] == 1
    blog_words = {w["word"] for w in _build(period="week", word_source="blog")["top_words"]}
    assert "クリスマス" in blog_words and "セレモニー" in blog_words
    assert "ライブ" not in blog_words


def test_tokenize_drops_particle_okurigana_and_urls():
    tokens = report.tokenize("日も目に好きな人 https://example.com/ライブ ログインボーナス")
    assert "日も" not in tokens and "目に" not in tokens
    assert "好き" in tokens
    assert "ログインボーナス" in tokens
    assert "ライブ" not in tokens


def test_word_counts_skip_numeric_suffixes_and_keep_real_short_words():
    text = "日向坂46 19thシングル 1st 2nd 3rd ４６th ５ＴＨ 20thAnniversary 30min 2days"
    assert report.tokenize(text) == ["日向坂", "シングル"]
    assert report.tokenize("MV CD TV LIVE AKB48 Don't J-POP") == [
        "mv", "cd", "tv", "live", "akb48", "don't", "j-pop",
    ]
    assert report.tokenize("楽しかった！嬉しい。好きな人。読んでくれて") == [
        "楽しかった", "嬉しい", "好き",
    ]


def test_ordinal_suffixes_are_absent_from_ranking_and_sources():
    db = _msg_db()
    db.execute("UPDATE messages SET text = '日向坂46 19thシングル 19th MV' WHERE id = '1'")
    args = dict(anchor=date(2026, 12, 17))
    result = report.build_report(db, None, **args)
    assert "th" not in {item["word"] for item in result["top_words"]}
    assert report.build_report(db, None, word="th", **args)["total"] == 0
    source = report.build_report(db, None, word="mv", **args)
    assert source["items"][0]["parts"] == ["日向坂46 19thシングル 19th ", "MV", ""]


def test_word_mentions_match_scope_and_distinguish_documents_from_occurrences():
    personal = _build(period="week", member="大野 愛実", word="ライブ")
    assert personal["total"] == personal["occurrences"] == 2
    assert [item["type"] for item in personal["items"]] == ["picture", "text"]
    assert personal["items"][0]["date"] == "2026-12-15T12:00:00"
    assert _build(period="week", group="nogizaka", word="ライブ")["total"] == 1
    assert _build(period="week", word="クリスマス")["total"] == 0
    for source in ("all", "blog"):
        result = _build(period="week", word_source=source, word="クリスマス")
        assert (result["total"], result["occurrences"]) == (1, 2)
        assert result["items"][0]["parts"] == ["", "クリスマス", "\n", "クリスマス", "のケーキ"]
        assert result["items"][0]["type"] == "blog"


def test_mentions_paginate_and_preserve_only_real_token_matches():
    db = _msg_db()
    text = "🌸 https://site/live Live LIVE livestream"
    db.executemany(
        "INSERT INTO messages (id,member_dir,published_at,text) VALUES (?, 'A', '2026-12-16T00:00:00Z', ?)",
        [(str(i), text) for i in range(11)],
    )
    args = dict(anchor=date(2026, 12, 17), word="live")
    first = report.build_report(db, None, **args)
    last = report.build_report(db, None, page=2, **args)
    assert first["has_more"] and not last["has_more"]
    assert first["occurrences"] == 22
    assert len(first["items"]) == 10
    items = first["items"] + last["items"]
    assert len({row["id"] for row in items}) == 11
    assert all(row["parts"][1::2] == ["Live", "LIVE"] for row in items)
    assert all("".join(row["parts"]) == text for row in items)


@pytest.mark.parametrize("sub", ["recap", "report"])
def test_recap_and_report_routes_are_registered_as_admin_get_routes(monkeypatch, sub):
    assert sub in archive_handlers._ADMIN_GET_ROUTES
    assert sub not in archive_handlers._READ_ROUTES
    called = Mock(return_value=True)
    monkeypatch.setattr(report, "handle_report", called)
    h = Mock()
    h.path = f"/api/archive/{sub}"
    archive_handlers._handle_archive_impl(h, sub, Mock(), Mock())
    called.assert_called_once()


def test_webui_recap_spa_and_report_redirect(monkeypatch):
    from src import webui

    sent = []
    monkeypatch.setattr(webui, "send_spa_index", lambda h: sent.append(h.path))

    # Authorized admin /recap -> serves SPA index
    h_recap = _Handler.__new__(_Handler)
    h_recap.path = "/recap?period=week"
    h_recap._check_host = lambda: True
    h_recap._guard = Mock(return_value=True)
    h_recap._redirect = Mock()
    h_recap.do_GET()
    h_recap._guard.assert_called_once_with(need_admin=True, is_page=True)
    assert sent == ["/recap?period=week"]
    h_recap._redirect.assert_not_called()

    # Authorized admin /report -> redirects to /recap preserving query
    h_report = _Handler.__new__(_Handler)
    h_report.path = "/report?period=week&group=nogizaka"
    h_report._check_host = lambda: True
    h_report._guard = Mock(return_value=True)
    h_report._redirect = Mock()
    h_report.do_GET()
    h_report._guard.assert_called_once_with(need_admin=True, is_page=True)
    h_report._redirect.assert_called_once_with("/recap?period=week&group=nogizaka")

    # Unauthorized /recap -> blocked by _guard, does not serve SPA
    sent.clear()
    h_unauth = _Handler.__new__(_Handler)
    h_unauth.path = "/recap"
    h_unauth._check_host = lambda: True
    h_unauth._guard = Mock(return_value=False)
    h_unauth._redirect = Mock()
    h_unauth.do_GET()
    assert sent == []
    h_unauth._redirect.assert_not_called()


@pytest.mark.parametrize("query", [
    "period=decade", "anchor=2026-13-40", "anchor=2026-12-01junk",
    "anchor=9999-12-31", "anchor=0001-01-01", "word=live&page=0", "word=live&page=no",
    "category=invalid", "category=voice&page=0", "word=live&category=voice",
])
def test_handle_report_rejects_bad_params(query):
    h = Mock()
    h.path = "/api/archive/recap?" + query
    assert report.handle_report(h, "recap") is True
    payload, code = h._send_json.call_args.args
    assert code == 400 and payload["ok"] is False


def test_cached_report_preserves_requested_anchor(monkeypatch):
    from src import archive
    from src.webui_modules.archive import common

    monkeypatch.setattr(report, "_cache", report.OrderedDict())
    monkeypatch.setattr(report, "_db_mtimes", lambda: (1, 1))
    monkeypatch.setattr(report, "_live_resolvers", lambda: (GROUPS.get, None, None))
    db = Mock(return_value=_msg_db())
    monkeypatch.setattr(archive, "init_db", db)
    monkeypatch.setattr(common, "get_blog_db", _blog_db)
    for anchor in ("2026-12-01", "2026-12-17"):
        h = Mock(path="/api/archive/recap?anchor=" + anchor)
        report.handle_report(h, "recap")
        payload, code = h._send_json.call_args.args
        assert code == 200 and payload["anchor"] == anchor
        assert payload["summary"]["total"] == 8
    db.assert_called_once()
    h = Mock(path="/api/archive/recap?anchor=2026-12-17&word=ライブ")
    report.handle_report(h, "recap")
    payload, code = h._send_json.call_args.args
    assert code == 200 and payload["total"] == 4
    h = Mock(path="/api/archive/recap?anchor=2026-12-17&category=voice")
    report.handle_report(h, "recap")
    payload, code = h._send_json.call_args.args
    assert code == 200 and payload["total"] == 1 and payload["items"][0]["type"] == "voice"
    assert len(report._cache) == 1
