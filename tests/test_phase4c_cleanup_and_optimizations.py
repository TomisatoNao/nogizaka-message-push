"""阶段 4C 架构收尾与四项轻量优化回归测试。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.translation import router as translation_router
from src.webui_modules import asgi_app, auth_handlers
from src.webui_modules.system_handlers import build_status_payload


def test_gemini_404_long_cooldown_and_status_snapshot():
    """HTTP 404 模型异常自动拉长冷却至 30 分钟，并暴露在 /api/status 的 translator_cooldowns 中。"""
    translation_router.clear_all_model_cooldowns()
    translation_router.clear_primary_key_cooldown()
    try:
        translation_router.mark_model_cooldown("gemini-2.5-flash-deprecated", seconds=60.0, reason="HTTP 404")
        translation_router.mark_model_cooldown("gemini-2.5-flash-lite", seconds=45.0, reason="HTTP 429")
        translation_router.mark_primary_key_cooldown(seconds=300.0, reason="HTTP 403 配额不足")

        snap = translation_router.get_translator_cooldown_snapshot()
        assert snap["primary_key_cooling"] is True
        assert 250 <= snap["primary_key_remaining_seconds"] <= 301
        assert "403" in snap["primary_key_reason"]

        by_name = {m["name"]: m for m in snap["models"]}
        assert "gemini-2.5-flash-deprecated" in by_name
        assert by_name["gemini-2.5-flash-deprecated"]["remaining_seconds"] >= 1790
        assert by_name["gemini-2.5-flash-deprecated"]["reason"] == "HTTP 404"

        assert "gemini-2.5-flash-lite" in by_name
        assert 30 <= by_name["gemini-2.5-flash-lite"]["remaining_seconds"] <= 46

        status = build_status_payload()
        assert "translator_cooldowns" in status
        assert status["translator_cooldowns"]["primary_key_cooling"] is True
        assert len(status["translator_cooldowns"]["models"]) == 2
    finally:
        translation_router.clear_all_model_cooldowns()
        translation_router.clear_primary_key_cooldown()


def test_legacy_fallback_bridge_removed_and_native_404_works(monkeypatch):
    """确认 FastAPI 已彻底移除 _legacy_fallback_bridge/_dispatch_legacy_sync，未知路径直走原生 404/302。"""
    from src import webui

    assert not hasattr(asgi_app, "_dispatch_legacy_sync")
    monkeypatch.setattr(auth_handlers, "guard", lambda *a, **kw: True)
    app = asgi_app.create_fastapi_app()

    route_names = {getattr(r, "name", "") for r in app.routes}
    assert "_legacy_fallback_bridge" not in route_names

    with TestClient(app, base_url="http://127.0.0.1:46046") as client:
        r_api = client.get("/api/definitely_unknown_route_4c")
        assert r_api.status_code == 404
        assert r_api.json().get("ok") is False

        monkeypatch.setattr(webui, "_prefer_v2_frontend", lambda: False)
        r_html = client.get("/definitely-unknown-page-4c", headers={"Accept": "text/html"})
        assert r_html.status_code == 404
        assert "text/html" in r_html.headers.get("content-type", "")

        monkeypatch.setattr(webui, "_prefer_v2_frontend", lambda: True)
        r_v2 = client.get("/definitely-unknown-page-4c", headers={"Accept": "text/html"}, follow_redirects=False)
        assert r_v2.status_code == 302
        assert r_v2.headers.get("location") == "/v2/404"


def test_fastapi_lifespan_caps_anyio_threadpool_tokens(monkeypatch):
    """确认 FastAPI lifespan 会按配置收敛 AnyIO 默认工作线程池上限。"""
    import asyncio
    from anyio import to_thread

    monkeypatch.setenv("WEBUI_THREADPOOL_TOKENS", "12")
    app = asgi_app.create_fastapi_app()

    async def _run():
        async with asgi_app._fastapi_lifespan(app):
            return to_thread.current_default_thread_limiter().total_tokens

    assert asyncio.run(_run()) == 12


def test_sqlite_connections_apply_cache_size_cap(tmp_path, monkeypatch):
    """确认 archive.db 与 blogs.db 线程连接均应用 PRAGMA cache_size=-4000 内存上限。"""
    from src import archive, blog_fetcher

    monkeypatch.setattr(archive, "archive_root", lambda: tmp_path / "archive")
    archive.close_db()
    monkeypatch.setattr(archive, "_schema_initialized", False)
    conn = archive.init_db()
    assert conn is not None
    assert conn.execute("PRAGMA cache_size;").fetchone()[0] == -4000
    archive.close_db()

    monkeypatch.setattr(blog_fetcher, "BLOG_DB_PATH", tmp_path / "blogs.db")
    blog_fetcher.close_blog_db()
    blog_fetcher._blog_db_schema_ready.clear()
    bconn = blog_fetcher.init_blog_db()
    assert bconn.execute("PRAGMA cache_size;").fetchone()[0] == -4000
    blog_fetcher.close_blog_db()


def test_zero_requests_imports_in_src():
    """确认 src/ 下已彻底收敛至 httpx，不再直接导入 requests。"""
    src_root = Path(__file__).resolve().parent.parent / "src"
    offenders: list[str] = []
    for py_file in src_root.rglob("*.py"):
        for line in py_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            stripped = line.strip()
            if stripped == "import requests" or stripped.startswith("import requests ") or stripped.startswith("from requests "):
                offenders.append(str(py_file.relative_to(src_root)))
    assert not offenders, f"Unexpected requests imports in src/: {offenders}"
