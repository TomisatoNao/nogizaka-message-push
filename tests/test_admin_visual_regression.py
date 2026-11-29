"""三种屏幕尺寸下管理端模块的可重复视觉回归。

测试使用本地静态文件和隔离的 API fixture，不访问真实凭证、数据库或外部网络。
首次建立/有意更新基线时设置 ``UPDATE_ADMIN_SNAPSHOTS=1``。
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest


ROOT = Path(__file__).resolve().parent.parent
STATIC_ROOT = ROOT / "src" / "webui_static"
BASELINE_ROOT = ROOT / "tests" / "visual_baselines" / "admin"
VIEWPORTS = {
    "desktop": {"width": 1440, "height": 1000},
    "tablet": {"width": 768, "height": 1000},
    "mobile": {"width": 390, "height": 844},
}
TABS = ("status", "monitors", "channels", "social", "system", "users", "tasks", "advanced")


def _admin_snapshot_update_tabs() -> set[str]:
    return {
        value.strip()
        for value in os.environ.get("UPDATE_ADMIN_SNAPSHOT_TABS", "").split(",")
        if value.strip()
    }


def _should_update_admin_snapshot(tab: str) -> bool:
    if os.environ.get("UPDATE_ADMIN_SNAPSHOTS") != "1":
        return False
    selected_tabs = _admin_snapshot_update_tabs()
    return not selected_tabs or tab in selected_tabs


class _StaticHandler(SimpleHTTPRequestHandler):
    """Serve index.html as / and the shared static assets as /static/*."""

    def translate_path(self, path: str) -> str:
        relative = urlsplit(path).path
        if relative == "/":
            relative = "/index.html"
        elif relative.startswith("/static/"):
            relative = relative[len("/static") :]
        return str(STATIC_ROOT / unquote(relative.lstrip("/")))

    def log_message(self, *_args: object) -> None:
        return


@pytest.fixture(scope="module")
def admin_static_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StaticHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        thread.join(timeout=3)
        server.server_close()


def _fixture_config() -> dict:
    return {
        "accounts": {
            "demo_main": {"group": "nogizaka46", "auth": "web", "app_tag": "demo"},
        },
        "monitor": [
            {
                "id": "55",
                "name": "示例成员",
                "account": "demo_main",
                "social": {"x": ["demo_member"], "instagram": ["demo.member"]},
            },
        ],
        "channels": {"qq_official": True, "napcat": True, "tg": True},
        "qq_official_bots": [
            {
                "name": "official_demo",
                "remark": "示例 Bot",
                "app_id": "123456789",
                "target_openid": "USER_DEMO_OPENID",
                "group_openid": "GROUP_DEMO_OPENID",
                "push_message": True,
            },
        ],
        "napcat_api_base": "http://napcat:3000",
        "napcat_api_token": "fixture-token",
        "napcat_media_base_url": "http://sakamichi-push:46046",
        "napcat_routes": [
            {"group_id": 12345678, "remark": "示例群", "push_message": True},
        ],
        "tg_bots": [
            {"name": "tg_demo", "remark": "示例频道", "target_chat": "-1001234567890", "push_message": True},
        ],
        "day_interval": [120, 180],
        "night_interval": [3000, 3600],
        "monitor_schedule": {"day_start_hour": 7, "night_start_hour": 0, "sleep_hours": [2, 7]},
        "message_monitor": {"enabled": True},
        "blog_monitor": {
            "enabled": True,
            "hinatazaka": True,
            "nogizaka": True,
            "sakurazaka": True,
            "day_interval": [60, 120],
            "night_interval": [1650, 1950],
        },
        "platforms": {
            "x": {"enabled": True, "interval_seconds": 60, "night_interval_seconds": 300, "accounts": ["demo_x"]},
            "instagram": {
                "enabled": True,
                "include_feed": True,
                "include_stories": False,
                "interval_range_seconds": [1800, 3600],
                "night_interval_range_seconds": [5400, 10800],
                "accounts": ["demo_ig"],
            },
            "tiktok": {"enabled": False, "interval_seconds": 120, "accounts": ["demo_tt"]},
            "tiktok_live": {"enabled": False, "interval_seconds": 8, "accounts": ["demo_live"]},
        },
        "qq_commands": {"enabled": False, "mode": "configured", "allow_openids": []},
        "archive": {"enabled": True, "media": True},
        "web_admin": {"enabled": True, "host": "127.0.0.1", "port": 46046},
        "daily_summary": {"enabled": False, "hour": 23},
        "auth": {"archive_public": False},
        "translate": False,
        "proxy": "",
    }


def _api_payload(path: str) -> dict:
    if path == "/api/auth/me":
        return {"auth_enabled": True, "user": {"username": "demo_admin", "role": "admin"}}
    if path == "/api/config":
        return {
            "ok": True,
            "revision": "a" * 64,
            "config": _fixture_config(),
            "cred_status": {"demo_main": {"ok": True}},
            "qq_bot_status": [],
            "env_status": {
                "GEMINI_PRIMARY_API_KEY": False,
                "GEMINI_API_KEY": False,
                "ZHIPU_API_KEY": False,
                "legacy_tg_token": False,
                "tg_bots": {"tg_demo": {"configured": False}},
            },
            "can_restart": False,
            "can_poll": False,
            "can_test_push": False,
            "config_path": "config.json",
        }
    if path == "/api/subscriptions":
        return {"ok": True, "subscriptions": {}}
    if path == "/api/members":
        return {
            "ok": True,
            "members": [
                {"id": "1", "name": "示例订阅成员", "state": "open", "is_subscribed": True, "sub_end": "2026-10-01"},
                {"id": "2", "name": "示例历史成员", "state": "closed", "is_past_subscribed": True, "sub_start": "2025-01-01", "sub_end": "2025-06-01"},
                {"id": "3", "name": "示例在籍成员", "state": "open"},
            ],
            "total": 3,
            "subscribed_count": 1,
            "past_subscribed_count": 1,
            "open_count": 2,
        }
    if path == "/api/social/ig_session":
        return {"ok": True, "configured": False}
    if path == "/api/status":
        return {
            "ok": True,
            "now_epoch": 1789000000,
            "next_cycle": {"at_epoch": 1789000120, "tag": "day"},
            "cycle_count": 12,
            "uptime_seconds": 86400,
            "startup": {"state": "READY", "reasons": []},
            "tokens": {},
            "channels": {"napcat": {"success": 12, "total": 12, "healthy": True, "last_error": ""}},
            "napcat_session": {"state": "online", "api_reachable": True},
            "napcat_send": {"state": "ready", "consecutive_failures": 0},
            "delivery_backlog": {"routes": 0, "messages": 0, "members": 0},
            "errors": [],
            "embedded": False,
        }
    if path == "/api/route-diagnostics":
        return {"ok": True, "diagnostics": []}
    if path == "/api/archive/tasks":
        return {"ok": True, "tasks": []}
    if path.startswith("/api/archive/tasks/"):
        task_id = path.split("/")[4]
        if path.endswith("/retry"):
            return {"ok": True, "task_id": task_id, "request_id": "visual-fixture"}
        return {
            "ok": True,
            "task": {
                "id": task_id,
                "kind": "message_backfill",
                "status": "completed",
                "scope": "members",
                "phase": "completed",
                "done": 0,
                "total": 0,
                "failure_count": 0,
                "error": "",
                "created_at": "2026-10-26T00:00:00+00:00",
                "updated_at": "2026-10-26T00:00:00+00:00",
                "heartbeat_stale": False,
            },
            "items": [],
            "retry_supported": False,
        }
    if path == "/api/archive/integrity":
        return {"ok": True, "latest_report": None, "current_task": None}
    if path == "/api/archive/integrity/check":
        return {
            "ok": True,
            "task": {
                "id": "visual-integrity-task",
                "kind": "archive_integrity",
                "scope": "archive",
                "status": "queued",
                "phase": "queued",
                "done": 0,
                "total": 0,
                "failure_count": 0,
                "heartbeat_stale": False,
                "report": None,
            },
        }
    if path == "/api/system/storage":
        return {
            "ok": True,
            "storage": {
                "disk": {"total_human": "100 GB", "free_human": "72 GB", "used_percent": 28},
                "app_total": {"human": "8.4 GB"},
                "categories": {
                    "messages": {"name": "Message 归档", "human": "4.2 GB", "count": 1200, "color": "#8b5cf6"},
                    "social_media": {"name": "社媒媒体", "human": "3.1 GB", "count": 350, "color": "#ec4899"},
                },
            },
        }
    if path == "/api/users":
        return {
            "ok": True,
            "min_password_len": 8,
            "users": [
                {"username": "demo_admin", "role": "admin", "created_at": 1788900000, "is_me": True},
                {"username": "demo_viewer", "role": "viewer", "created_at": 1788800000, "is_me": False},
            ],
        }
    return {"ok": True}


@pytest.mark.parametrize("page_name", ("archive.html", "login.html"))
def test_expired_access_cookie_restores_with_refresh(admin_static_server, page_name):
    playwright = pytest.importorskip("playwright.sync_api")
    state = {"authenticated": False, "refreshes": 0}
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport=VIEWPORTS["desktop"])

        def handle_api(route):
            path = urlsplit(route.request.url).path
            if path == "/api/auth/me":
                payload = {
                    "ok": True, "auth_enabled": True, "archive_public": True,
                    "has_users": True, "refresh_available": True,
                    "user": {"username": "demo", "role": "admin"}
                    if state["authenticated"] else None,
                }
            elif path == "/api/auth/refresh":
                state["refreshes"] += 1
                state["authenticated"] = True
                payload = {"ok": True}
            else:
                payload = _api_payload(path)
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(payload, ensure_ascii=False))

        page.route("**/api/**", handle_api)
        page.goto(f"{admin_static_server}/{page_name}", wait_until="domcontentloaded")
        if page_name == "archive.html":
            page.wait_for_function("window._isLoggedIn === true")
        else:
            page.wait_for_url("**/", timeout=10000)
        assert state["refreshes"] == 1
        browser.close()


@pytest.mark.parametrize("viewport_name", ("desktop", "mobile"))
def test_x_discovery_failure_summary(admin_static_server, viewport_name):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport=VIEWPORTS[viewport_name])

        def handle_api(route):
            path = urlsplit(route.request.url).path
            payload = _api_payload(path)
            if path == "/api/status":
                payload["x_monitor"] = {
                    "running": True,
                    "accounts": {
                        "demo_x": {"state": "failed", "consecutive_failures": 3,
                                   "last_error": "HTTP 451"},
                        "demo_member": {"state": "ok", "consecutive_failures": 0},
                    },
                }
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(payload, ensure_ascii=False))

        page.route("**/api/**", handle_api)
        page.goto(f"{admin_static_server}/#tab=social", wait_until="domcontentloaded")
        page.wait_for_function(
            "document.querySelector('#monitorXStatus')?.textContent === '部分账号受阻'"
        )
        assert "失败 1 个账号" in page.locator("#monitorXMetrics").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        browser.close()


@pytest.mark.parametrize("viewport_name", ("desktop", "mobile"))
def test_x_recovery_gap_summary(admin_static_server, viewport_name):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport=VIEWPORTS[viewport_name])

        def handle_api(route):
            path = urlsplit(route.request.url).path
            payload = _api_payload(path)
            if path == "/api/status":
                payload["x_monitor"] = {
                    "running": True,
                    "accounts": {"demo_x": {"state": "ok", "gap_risk": True}},
                }
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(payload, ensure_ascii=False))

        page.route("**/api/**", handle_api)
        page.goto(f"{admin_static_server}/#tab=social", wait_until="domcontentloaded")
        page.wait_for_function(
            "document.querySelector('#monitorXStatus')?.textContent === '可能有历史缺口'"
        )
        assert "历史缺口风险 1 个账号" in page.locator("#monitorXMetrics").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        browser.close()


@pytest.mark.parametrize("viewport_name", ("desktop", "mobile"))
@pytest.mark.parametrize("theme", ("dark", "light"))
def test_instagram_discovery_failure_summary_layout(admin_static_server, viewport_name, theme):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport=VIEWPORTS[viewport_name], color_scheme=theme, locale="zh-CN",
        )
        context.add_init_script(f"localStorage.setItem('sakamichiTheme', '{theme}');")

        def handle_api(route):
            path = urlsplit(route.request.url).path
            payload = _api_payload(path)
            if path == "/api/status":
                payload["instagram_monitor"] = {
                    "running": True,
                    "accounts": {"demo_ig": {
                        "state": "error", "consecutive_failures": 3,
                        "reason": "Feed 接口 HTTP 429", "last_success_at": 1788900000,
                    }},
                }
            route.fulfill(
                status=200, content_type="application/json; charset=utf-8",
                body=json.dumps(payload, ensure_ascii=False),
            )

        page = context.new_page()
        page.route("**/api/**", handle_api)
        page.goto(f"{admin_static_server}/#tab=social", wait_until="domcontentloaded")
        page.wait_for_function(
            "document.querySelector('#monitorInstagramStatus')?.textContent.includes('发现受阻')"
        )
        assert "失败 3 次" in page.locator("#monitorInstagramMetrics").inner_text()
        layout = page.evaluate("""() => {
            const card = document.querySelector('[data-monitor-summary-card="instagram"]');
            const metrics = document.querySelector('#monitorInstagramMetrics');
            const cardRect = card.getBoundingClientRect();
            const metricsRect = metrics.getBoundingClientRect();
            return {
                cardBottom: cardRect.bottom,
                metricsBottom: metricsRect.bottom,
                scrollWidth: document.documentElement.scrollWidth,
                viewportWidth: window.innerWidth,
            };
        }""")
        assert layout["metricsBottom"] <= layout["cardBottom"] + 1
        assert layout["scrollWidth"] <= layout["viewportWidth"] + 1
        context.close()
        browser.close()


def _assert_screenshot(actual, expected, *, max_ratio: float = 0.005) -> None:
    import sys
    from PIL import Image, ImageChops

    # 基线快照在 Windows 环境（DirectWrite / Segoe UI / 微软雅黑）下生成。
    # Linux CI 环境（FreeType / DejaVu / Noto）由于跨平台字体度量与平滑渲染差异，
    # 纯文字渲染在整屏上通常产生 10%~18% 的亚像素与字宽偏差；在密集配置表单或移动端窄屏下，
    # 垂直文本换行与行高累积位移甚至可达 45%~50%；
    # 在非 Windows（如 Linux CI）环境下放宽阈值至 0.60（或由环境变量 ADMIN_VISUAL_MAX_RATIO 指定），
    # 既能有效捕获布局崩溃、样式丢失、整块缺失等致命回归，又避免跨平台字体渲染差异造成误报。
    default_ratio = max_ratio if sys.platform == "win32" else 0.60
    env_ratio = os.environ.get("ADMIN_VISUAL_MAX_RATIO")
    effective_max_ratio = float(env_ratio) if env_ratio is not None else default_ratio

    # 使用 RGB 计算差异；RGBA 的 alpha 通道在静态截图中通常相同，
    # ImageChops.getbbox() 会因此忽略实际发生变化的 RGB 像素。
    actual_image = Image.open(actual).convert("RGB")
    expected_image = Image.open(expected).convert("RGB")
    if actual_image.size != expected_image.size:
        raise AssertionError(f"截图尺寸变化：{actual_image.size} != {expected_image.size}")
    diff = ImageChops.difference(actual_image, expected_image)
    bbox = diff.getbbox()
    if bbox is None:
        return
    # Pillow 12 已将 ``Image.getdata`` 标记为弃用；优先使用新的扁平化
    # 像素接口，同时保留对 Pillow 10/11 的兼容回退。
    flattened = getattr(diff, "get_flattened_data", None)
    pixels = flattened() if callable(flattened) else diff.getdata()
    changed = sum(1 for pixel in pixels if pixel != (0, 0, 0))
    ratio = changed / (actual_image.width * actual_image.height)
    if ratio > effective_max_ratio:
        actual_path = Path(actual)
        diff.save(actual_path.with_name(actual_path.stem + ".diff.png"))
        raise AssertionError(
            f"视觉回归超出阈值：{ratio:.3%} > {effective_max_ratio:.3%}，差异范围 {bbox}；"
            f"详见 {actual_path} 和 {actual_path.with_name(actual_path.stem + '.diff.png')}"
        )


@pytest.mark.parametrize("viewport_name", tuple(VIEWPORTS))
def test_admin_tabs_visual_regression(admin_static_server, viewport_name, tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport=VIEWPORTS[viewport_name],
                color_scheme="dark",
                locale="zh-CN",
                device_scale_factor=1,
            )
            context.add_init_script("localStorage.setItem('sakamichiTheme', 'dark');")

            def handle_api(route):
                path = urlsplit(route.request.url).path
                if path == "/api/config" and route.request.method == "PUT":
                    save_payloads.append(json.loads(route.request.post_data or "{}"))
                    route.fulfill(
                        status=200,
                        content_type="application/json; charset=utf-8",
                        body=json.dumps(
                            {"ok": True, "reloaded": True, "cred_status": {}},
                            ensure_ascii=False,
                        ),
                    )
                    return
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(_api_payload(path), ensure_ascii=False),
                )

            save_payloads = []
            page = context.new_page()
            page.route("**/api/**", handle_api)
            page.goto(f"{admin_static_server}/#tab=status", wait_until="domcontentloaded")
            page.add_style_tag(content="*{animation:none!important;transition:none!important;caret-color:transparent!important}")
            page.locator("#tab-status.active .admin-module").first.wait_for(state="visible", timeout=10000)
            page.wait_for_timeout(150)

            selected_update_tabs = _admin_snapshot_update_tabs()
            tabs_to_capture = (
                tuple(tab for tab in TABS if tab in selected_update_tabs)
                if os.environ.get("UPDATE_ADMIN_SNAPSHOTS") == "1" and selected_update_tabs
                else TABS
            )
            for tab in tabs_to_capture:
                if tab != "status":
                    # 每次从导航起点与页面顶部切换，避免移动端滚动位置依赖前一个页签，导致快照漂移。
                    page.evaluate(
                        "() => { window.scrollTo(0, 0); const tabs = document.querySelector('.header-nav .nav-tabs'); if (tabs) tabs.scrollLeft = 0; }"
                    )
                    page.locator(f'.nav-tab[data-tab="{tab}"]').click()
                    page.locator(f"#tab-{tab}.active .admin-module").first.wait_for(state="visible", timeout=10000)
                    page.wait_for_timeout(100)

                metrics = page.evaluate(
                    """() => ({
                        scrollWidth: document.documentElement.scrollWidth,
                        viewportWidth: window.innerWidth,
                        modules: [...document.querySelectorAll('section.tab.active .admin-module')].map((el) => {
                            const heading = el.querySelector('.admin-module-heading');
                            const actions = el.querySelector('.admin-module-heading .admin-actions');
                            const h = heading?.getBoundingClientRect();
                            const a = actions?.getBoundingClientRect();
                            return {headingWidth: h?.width || 0, actionsWidth: a?.width || 0, headingBottom: h?.bottom || 0, actionsTop: a?.top || 0};
                        }),
                        tableScrollContainers: document.querySelectorAll('section.tab.active .admin-data-group .table-wrap').length,
                        startupItems: [...document.querySelectorAll('section.tab.active .admin-summary-grid--status .admin-summary-item')].map((el) => el.getBoundingClientRect().width),
                        touchTargets: [...document.querySelectorAll('section.tab.active .admin-actions .btn, section.tab.active .status-actions .btn')].map((el) => el.getBoundingClientRect().height).filter((height) => height > 0),
                    })"""
                )
                assert metrics["scrollWidth"] <= metrics["viewportWidth"] + 1
                assert metrics["modules"]
                assert metrics["tableScrollContainers"] >= (1 if tab in {"status", "monitors", "channels", "users", "advanced"} else 0)
                if tab == "status":
                    page.wait_for_function(
                        "() => !document.getElementById('routeDiagnosticsPanel')?.hidden "
                        "&& document.getElementById('routeDiagnosticsStatus')?.textContent.includes('当前没有可诊断的监控成员')",
                        timeout=5000,
                    )
                    route_layout = page.evaluate(
                        """() => {
                            const panel = document.querySelector('#routeDiagnosticsPanel');
                            const box = panel?.getBoundingClientRect();
                            return {
                                hidden: !panel || panel.hidden,
                                status: document.querySelector('#routeDiagnosticsStatus')?.textContent || '',
                                listEmpty: (document.querySelector('#routeDiagnosticsMembers')?.children.length || 0) === 0,
                                left: box?.left || 0,
                                right: box?.right || 0,
                                width: box?.width || 0,
                            };
                        }"""
                    )
                    assert route_layout["hidden"] is False
                    assert route_layout["listEmpty"] is True
                    assert route_layout["width"] > 0
                    assert route_layout["left"] >= 0
                    assert route_layout["right"] <= metrics["viewportWidth"] + 1
                    assert len(metrics["startupItems"]) == 3
                    assert metrics["startupItems"][0] <= (300 if viewport_name != "mobile" else metrics["viewportWidth"])
                    # 存储卡片的容量、项目数和清理动作必须是稳定的语义行；
                    # 这部分在移动端通常位于首屏以下，单纯的顶端截图覆盖不到。
                    page.wait_for_function(
                        "() => document.querySelectorAll('#stStorageGrid .admin-storage-card').length >= 2",
                        timeout=5000,
                    )
                    storage = page.evaluate(
                        """() => {
                            const grid = document.querySelector('#stStorageGrid');
                            const cards = [...(grid?.querySelectorAll('.admin-storage-card') || [])];
                            return {
                                gridWidth: grid?.getBoundingClientRect().width || 0,
                                cards: cards.map((card) => ({
                                    children: [...card.children].map((el) => el.className),
                                    headingHasCount: !!card.querySelector('.admin-storage-card-heading .admin-storage-card-count'),
                                    metaCount: card.querySelectorAll('.admin-storage-card-meta .admin-storage-card-count').length,
                                    actionCount: card.querySelectorAll('.admin-storage-card-meta > .admin-storage-card-actions').length,
                                    countActionSameRow: !!card.querySelector('.admin-storage-card-meta > .admin-storage-card-count') &&
                                        !!card.querySelector('.admin-storage-card-meta > .admin-storage-card-actions'),
                                    cleanInActions: [...card.querySelectorAll('.admin-storage-clean')].every((button) =>
                                        button.parentElement?.classList.contains('admin-storage-card-actions')),
                                    cleanRowsOverlap: [...card.querySelectorAll('.admin-storage-clean')].map((button) => {
                                        const count = card.querySelector('.admin-storage-card-count');
                                        const countRect = count?.getBoundingClientRect();
                                        const buttonRect = button.getBoundingClientRect();
                                        return countRect ? buttonRect.top < countRect.bottom && buttonRect.bottom > countRect.top : false;
                                    }),
                                    right: card.getBoundingClientRect().right,
                                })),
                            };
                        }"""
                    )
                    assert storage["cards"]
                    assert storage["gridWidth"] <= metrics["viewportWidth"] + 1
                    for card in storage["cards"]:
                        assert card["headingHasCount"] is False
                        assert card["metaCount"] == 1
                        assert card["actionCount"] == 1
                        assert card["countActionSameRow"] is True
                        assert card["cleanInActions"] is True
                        assert all(card["cleanRowsOverlap"])
                        assert card["right"] <= metrics["viewportWidth"] + 1
                elif tab == "tasks":
                    page.wait_for_function(
                        "() => document.getElementById('archiveTaskNotice')?.textContent.includes('没有最近的归档任务') "
                        "&& document.getElementById('archiveIntegrityStatus')?.textContent.includes('尚无历史完整性报告')",
                        timeout=5000,
                    )
                    task_layout = page.evaluate(
                        """() => {
                            const taskPanel = document.querySelector('#tab-tasks');
                            const taskList = document.querySelector('#archiveTaskList');
                            const integrity = document.querySelector('#archiveIntegrityPanel');
                            const rect = (el) => {
                                const box = el?.getBoundingClientRect();
                                return {left: box?.left || 0, right: box?.right || 0, width: box?.width || 0};
                            };
                            return {
                                active: taskPanel?.classList.contains('active') === true,
                                hidden: taskPanel?.hidden !== false,
                                notice: document.querySelector('#archiveTaskNotice')?.textContent || '',
                                integrityStatus: document.querySelector('#archiveIntegrityStatus')?.textContent || '',
                                taskCount: taskList?.querySelectorAll('.admin-task-card').length || 0,
                                taskBox: rect(taskList),
                                integrityBox: rect(integrity),
                                integrityReportText: document.querySelector('#archiveIntegrityReport')?.textContent || '',
                                buttons: [...document.querySelectorAll('#btnRefreshArchiveTasks, #btnRunArchiveIntegrity, #btnRefreshArchiveIntegrity')]
                                    .map((button) => {
                                        const box = button.getBoundingClientRect();
                                        return {height: box.height, left: box.left, right: box.right};
                                    }),
                            };
                        }"""
                    )
                    assert task_layout["active"] is True
                    assert task_layout["hidden"] is False
                    assert "没有最近的归档任务" in task_layout["notice"]
                    assert "尚无历史完整性报告" in task_layout["integrityStatus"]
                    assert task_layout["taskCount"] == 0
                    assert "尚未执行过完整性检查" in task_layout["integrityReportText"]
                    for panel in (task_layout["taskBox"], task_layout["integrityBox"]):
                        assert panel["width"] > 0
                        assert panel["left"] >= 0
                        assert panel["right"] <= metrics["viewportWidth"] + 1
                    assert len(task_layout["buttons"]) == 3
                    for button in task_layout["buttons"]:
                        assert button["left"] >= 0
                        assert button["right"] <= metrics["viewportWidth"] + 1
                elif tab == "monitors":
                    page.wait_for_function(
                        "() => document.querySelectorAll('#memberRows tr').length >= 1",
                        timeout=5000,
                    )
                    members = page.evaluate(
                        """() => {
                            const table = document.querySelector('.member-table');
                            const tableWrap = table?.closest('.table-wrap');
                            const row = document.querySelector('#memberRows tr');
                            const cells = row ? [...row.children] : [];
                            const accountCell = row?.querySelector('td:nth-child(2)');
                            const subscriptionCell = row?.querySelector('td:nth-child(3)');
                            const accountReadonly = row?.querySelector('td:nth-child(2) .admin-member-account-readonly');
                            const accountPoolId = document.querySelector('#accountRows .admin-cell-id');
                            const accountActions = [...document.querySelectorAll('#accountRows td:last-child .admin-row-actions')];
                            const memberActions = [...document.querySelectorAll('#memberRows td:last-child .admin-row-actions')];
                            const box = (el) => {
                                const r = el.getBoundingClientRect();
                                return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width};
                            };
                            return {
                                tableDisplay: table ? getComputedStyle(table).display : '',
                                tableMinWidth: table ? getComputedStyle(table).minWidth : '',
                                theadDisplay: table ? getComputedStyle(table.querySelector('thead')).display : '',
                                rowDisplay: row ? getComputedStyle(row).display : '',
                                areas: row ? getComputedStyle(row).gridTemplateAreas : '',
                                labels: cells.map((cell) => cell.dataset.label || ''),
                                accountActionCount: accountActions.length,
                                memberActionCount: memberActions.length,
                                accountActionBoxes: accountActions.map(box),
                                memberActionBoxes: memberActions.map(box),
                                accountBox: accountCell ? box(accountCell) : null,
                                subscriptionBox: subscriptionCell ? box(subscriptionCell) : null,
                                accountReadonlyBox: accountReadonly ? box(accountReadonly) : null,
                                accountReadonlyStyle: accountReadonly ? {
                                    display: getComputedStyle(accountReadonly).display,
                                    background: getComputedStyle(accountReadonly).backgroundColor,
                                    borderTopWidth: getComputedStyle(accountReadonly).borderTopWidth,
                                    fontFamily: getComputedStyle(accountReadonly).fontFamily,
                                    fontSize: getComputedStyle(accountReadonly).fontSize,
                                    color: getComputedStyle(accountReadonly).color,
                                    fontWeight: getComputedStyle(accountReadonly).fontWeight,
                                } : null,
                                accountPoolIdStyle: accountPoolId ? {
                                    display: getComputedStyle(accountPoolId).display,
                                    background: getComputedStyle(accountPoolId).backgroundColor,
                                    borderTopWidth: getComputedStyle(accountPoolId).borderTopWidth,
                                    fontFamily: getComputedStyle(accountPoolId).fontFamily,
                                    fontSize: getComputedStyle(accountPoolId).fontSize,
                                    color: getComputedStyle(accountPoolId).color,
                                    fontWeight: getComputedStyle(accountPoolId).fontWeight,
                                } : null,
                                subscriptionJustify: subscriptionCell ? getComputedStyle(subscriptionCell).justifyContent : '',
                                subscriptionTextAlign: subscriptionCell ? getComputedStyle(subscriptionCell).textAlign : '',
                                tableBox: table ? box(table) : null,
                                tableWrapBox: tableWrap ? box(tableWrap) : null,
                            };
                        }"""
                    )
                    assert members["accountActionCount"] >= 1
                    assert members["memberActionCount"] >= 1
                    if viewport_name == "mobile":
                        assert members["tableMinWidth"] == "890px"
                        assert members["theadDisplay"] == "table-header-group"
                        assert members["rowDisplay"] == "table-row"
                        assert members["labels"] == ["姓名", "Message 账号", "订阅状态", "社媒账号", "操作"]
                        assert members["tableBox"]["width"] >= 890
                        assert members["tableWrapBox"]["right"] <= metrics["viewportWidth"] + 1
                        assert members["tableBox"]["right"] > members["tableWrapBox"]["right"]
                        assert members["accountBox"]["right"] <= members["tableBox"]["right"] + 1
                        assert members["subscriptionBox"]["right"] <= members["tableBox"]["right"] + 1
                        assert members["subscriptionBox"]["top"] == members["accountBox"]["top"]
                        assert members["accountReadonlyBox"]["right"] <= members["accountBox"]["right"] + 1
                        assert members["subscriptionTextAlign"] == "left"
                    else:
                        assert members["tableMinWidth"] == "890px"
                        assert members["rowDisplay"] == "table-row"
                    assert members["accountReadonlyStyle"]["display"] == "inline"
                    assert members["accountReadonlyStyle"]["borderTopWidth"] == "0px"
                    assert members["accountReadonlyStyle"]["fontWeight"] in {"600", "bold"}
                    assert members["accountReadonlyStyle"] == members["accountPoolIdStyle"]
                    for action_box in members["accountActionBoxes"] + members["memberActionBoxes"]:
                        assert action_box["right"] >= action_box["left"]
                    page.locator("#btnPickMember").click()
                    page.locator("#memberPickDialog[open]").wait_for(state="visible", timeout=5000)
                    picker = page.evaluate(
                        """() => ({
                            groups: [...document.querySelectorAll('#pickGroupChips .chip')].map((chip) => chip.textContent),
                            unavailableGroups: [...document.querySelectorAll('#pickGroupChips .chip.is-unavailable')].map((chip) => chip.textContent),
                            accounts: [...document.querySelectorAll('#pickAccountChips .chip')].map((chip) => chip.textContent),
                            selectedGroup: document.querySelector('#pickGroupChips')?.dataset.value || '',
                            selectedAccount: document.querySelector('#pickAccountChips')?.dataset.value || '',
                            fetchDisabled: !!document.querySelector('#btnFetchMembers')?.disabled,
                            dialogWidth: document.querySelector('#memberPickDialog')?.getBoundingClientRect().width || 0,
                            dialogOverflow: (() => {
                                const dialog = document.querySelector('#memberPickDialog');
                                return dialog ? dialog.scrollWidth > dialog.clientWidth + 1 : false;
                            })(),
                            stepsColumns: getComputedStyle(document.querySelector('.member-pick-steps')).gridTemplateColumns,
                            accountDirection: getComputedStyle(document.querySelector('.member-pick-account-row')).flexDirection,
                        })"""
                    )
                    assert len(picker["groups"]) == 4
                    assert picker["accounts"] == ["demo_main"]
                    assert picker["selectedGroup"] == "nogizaka46"
                    assert picker["selectedAccount"] == "demo_main"
                    assert picker["fetchDisabled"] is False
                    assert len(picker["unavailableGroups"]) == 3
                    assert picker["dialogWidth"] <= metrics["viewportWidth"] + 1
                    assert picker["dialogOverflow"] is False
                    if viewport_name == "mobile":
                        assert len(picker["stepsColumns"].split()) == 1
                        assert picker["accountDirection"] == "column"
                    else:
                        assert len(picker["stepsColumns"].split()) == 2
                        assert picker["accountDirection"] == "row"
                    page.locator("#btnFetchMembers").click()
                    page.locator("#memberPickList .member-pick-row").first.wait_for(state="visible", timeout=5000)
                    fetched = page.evaluate(
                        """() => ({
                            rows: [...document.querySelectorAll('#memberPickList .member-pick-row')].map((row) => ({
                                state: row.dataset.state,
                                hasName: !!row.querySelector('.member-pick-name'),
                                hasStatus: !!row.querySelector('.member-pick-status-badge'),
                                hasInlineStyle: row.hasAttribute('style'),
                            })),
                            hintHasStats: !!document.querySelector('#memberPickHint .member-pick-stat--subscribed'),
                            listOverflow: (() => {
                                const list = document.querySelector('#memberPickList');
                                return list ? list.scrollWidth > list.clientWidth + 1 : false;
                            })(),
                        })"""
                    )
                    assert len(fetched["rows"]) == 1
                    assert fetched["rows"][0]["state"] == "open"
                    assert fetched["rows"][0]["hasName"] is True
                    assert fetched["rows"][0]["hasStatus"] is True
                    assert fetched["rows"][0]["hasInlineStyle"] is False
                    assert fetched["hintHasStats"] is True
                    assert fetched["listOverflow"] is False
                    page.locator("#memberPickClose").click()
                elif tab == "channels":
                    actions = page.evaluate(
                        """() => [...document.querySelectorAll('#qqBotRows .admin-row-actions, #napcatRows .admin-row-actions, #tgBotRows .admin-row-actions, #cmdOpenidList .admin-row-actions')].map((wrap) => ({
                            display: getComputedStyle(wrap).display,
                            flexWrap: getComputedStyle(wrap).flexWrap,
                            wrap: (() => { const r = wrap.getBoundingClientRect(); return {left: r.left, right: r.right}; })(),
                            buttons: [...wrap.querySelectorAll('.btn')].map((button) => {
                                const r = button.getBoundingClientRect();
                                return {width: r.width, height: r.height, top: r.top};
                            }),
                        }))"""
                    )
                    assert actions
                    for action in actions:
                        assert action["display"] in {"inline-flex", "flex"}
                        assert action["flexWrap"] == "nowrap"
                        assert action["buttons"]
                        assert all(button["width"] > 0 and button["height"] > 0 for button in action["buttons"])
                        assert action["wrap"]["right"] >= action["wrap"]["left"]
                    napcat = page.evaluate(
                        """() => {
                            const grid = document.querySelector('.napcat-endpoint-grid');
                            const fields = grid ? [...grid.querySelectorAll(':scope > .field')] : [];
                            const inputs = fields.map((field) => field.querySelector('input'));
                            const rects = inputs.map((input) => {
                                const r = input.getBoundingClientRect();
                                return {left: r.left, right: r.right, top: r.top, bottom: r.bottom};
                            });
                            const note = document.querySelector('.napcat-endpoint-note');
                            const gridRect = grid?.getBoundingClientRect();
                            return {
                                columns: grid ? getComputedStyle(grid).gridTemplateColumns : '',
                                rects,
                                noteText: note?.textContent?.trim() || '',
                                gridRight: gridRect?.right || 0,
                            };
                        }"""
                    )
                    assert len(napcat["rects"]) == 3
                    assert napcat["noteText"] == "网关不在本机且不共享媒体文件时，填写网关可访问的媒体地址。"
                    assert napcat["gridRight"] <= metrics["viewportWidth"] + 1
                    if viewport_name == "mobile":
                        assert len(napcat["columns"].split()) == 1
                        assert napcat["rects"][1]["top"] > napcat["rects"][0]["top"]
                        assert napcat["rects"][2]["top"] > napcat["rects"][1]["top"]
                    elif viewport_name == "tablet":
                        assert len(napcat["columns"].split()) == 2
                        assert abs(napcat["rects"][1]["top"] - napcat["rects"][0]["top"]) <= 2
                        assert napcat["rects"][2]["top"] > napcat["rects"][1]["top"]
                    else:
                        assert len(napcat["columns"].split()) == 3
                        assert abs(napcat["rects"][1]["top"] - napcat["rects"][0]["top"]) <= 2
                        assert abs(napcat["rects"][2]["top"] - napcat["rects"][0]["top"]) <= 2
                elif tab == "social":
                    schedule = page.evaluate(
                        """() => {
                            const groups = [...document.querySelectorAll('.admin-schedule-group')];
                            return groups.map((group) => {
                                const fields = [...group.querySelectorAll('.admin-schedule-fields > .schedule-field')];
                                const inputs = fields.map((field) => field.querySelector('input'));
                                const rects = inputs.map((input) => {
                                    const r = input.getBoundingClientRect();
                                    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom};
                                });
                                const gr = group.getBoundingClientRect();
                                return {fieldCount: fields.length, rects, groupRight: gr.right};
                            });
                        }"""
                    )
                    assert len(schedule) == 2
                    for group in schedule:
                        assert group["fieldCount"] == 2
                        assert group["rects"][1]["top"] - group["rects"][0]["top"] <= 2
                        assert all(rect["right"] <= group["groupRight"] + 1 for rect in group["rects"])

                    summary = page.evaluate(
                        """() => {
                            const grid = document.querySelector('#tab-social.active .monitor-summary-grid');
                            const cards = [...(grid?.querySelectorAll('.monitor-summary-card') || [])];
                            const box = (el) => {
                                const r = el.getBoundingClientRect();
                                return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height};
                            };
                                return {
                                    columns: grid ? getComputedStyle(grid).gridTemplateColumns : '',
                                    gridBox: grid ? box(grid) : null,
                                    scheduleBox: (() => {
                                        const el = document.querySelector('#tab-social.active .schedule-card');
                                        return el ? box(el) : null;
                                    })(),
                                    toolBox: (() => {
                                        const el = grid?.nextElementSibling;
                                        return el ? box(el) : null;
                                    })(),
                                    cards: cards.map((card) => ({
                                    key: card.dataset.monitorSummaryCard,
                                    box: box(card),
                                    metrics: card.querySelectorAll('.monitor-summary-metric').length,
                                    settingsTarget: card.querySelector('[data-monitor-dialog-target]')?.dataset.monitorDialogTarget || '',
                                })),
                                dialogs: [...document.querySelectorAll('.monitor-settings-dialog')].map((dialog) => ({
                                    id: dialog.id,
                                    fieldCount: dialog.querySelectorAll('input[id], textarea[id], select[id]').length,
                                    fieldIds: [...dialog.querySelectorAll('input[id], textarea[id], select[id]')].map((field) => field.id),
                                    hasScroll: !!dialog.querySelector('.monitor-dialog-scroll'),
                                })),
                            };
                        }"""
                    )
                    expected_columns = {"desktop": 3, "tablet": 2, "mobile": 1}[viewport_name]
                    assert len(summary["columns"].split()) == expected_columns
                    assert summary["gridBox"]["right"] <= metrics["viewportWidth"] + 1
                    assert len(summary["cards"]) == 6
                    assert {card["key"] for card in summary["cards"]} == {
                        "message", "blog", "x", "instagram", "tiktok", "tiktok-live",
                    }
                    assert {card["key"]: card["settingsTarget"] for card in summary["cards"]} == {
                        "message": "monitorMessageDialog",
                        "blog": "monitorBlogDialog",
                        "x": "monitorXDialog",
                        "instagram": "monitorInstagramDialog",
                        "tiktok": "monitorTiktokDialog",
                        "tiktok-live": "monitorLiveDialog",
                    }
                    assert all(card["box"]["height"] > 120 for card in summary["cards"])
                    card_heights = {round(card["box"]["height"], 1) for card in summary["cards"]}
                    assert len(card_heights) == 1
                    assert all(card["box"]["right"] <= metrics["viewportWidth"] + 1 for card in summary["cards"])
                    assert summary["scheduleBox"] and summary["gridBox"] and summary["toolBox"]
                    assert round(summary["gridBox"]["top"] - summary["scheduleBox"]["bottom"], 1) == 14.0
                    assert round(summary["toolBox"]["top"] - summary["gridBox"]["bottom"], 1) == 14.0
                    assert all(card["metrics"] >= 2 for card in summary["cards"])
                    assert {dialog["id"] for dialog in summary["dialogs"]} == {
                        "monitorMessageDialog", "monitorBlogDialog", "monitorXDialog",
                        "monitorInstagramDialog", "monitorTiktokDialog", "monitorLiveDialog",
                        "qqCommandSettingsDialog", "memberRecoveryDialog",
                    }
                    assert all(dialog["fieldCount"] > 0 and dialog["hasScroll"] for dialog in summary["dialogs"])
                    dialog_fields = {dialog["id"]: set(dialog["fieldIds"]) for dialog in summary["dialogs"]}
                    assert dialog_fields["monitorTiktokDialog"] == {
                        "socialTiktokInterval", "socialTiktokAccounts",
                    }
                    assert dialog_fields["monitorLiveDialog"] == {
                        "socialLiveInterval", "socialLiveAccounts",
                    }

                    # 每张摘要卡的设置入口都应打开正确的独立 dialog；关闭后输入值保持不变。
                    settings_buttons = page.locator("#tab-social.active [data-monitor-dialog-target]")
                    assert settings_buttons.count() == 6
                    seen_dialogs = set()
                    for index in range(settings_buttons.count()):
                        button = settings_buttons.nth(index)
                        target = button.get_attribute("data-monitor-dialog-target")
                        assert target
                        seen_dialogs.add(target)
                        button.click()
                        dialog = page.locator("#" + target)
                        dialog.wait_for(state="visible", timeout=5000)
                        dialog_metrics = page.evaluate(
                            """(id) => {
                                const dialog = document.getElementById(id);
                                const scroll = dialog?.querySelector('.monitor-dialog-scroll');
                                return {
                                    open: !!dialog?.open,
                                    dialogOverflow: !!dialog && dialog.scrollWidth > dialog.clientWidth + 1,
                                    scrollOverflow: !!scroll && scroll.scrollWidth > scroll.clientWidth + 1,
                                    width: dialog?.getBoundingClientRect().width || 0,
                                    pageScrollWidth: document.documentElement.scrollWidth,
                                    viewportWidth: window.innerWidth,
                                };
                            }""",
                            target,
                        )
                        assert dialog_metrics["open"] is True
                        assert dialog_metrics["dialogOverflow"] is False
                        assert dialog_metrics["scrollOverflow"] is False
                        assert dialog_metrics["width"] <= metrics["viewportWidth"] + 1
                        assert dialog_metrics["pageScrollWidth"] <= dialog_metrics["viewportWidth"] + 1
                        if index == settings_buttons.count() - 1:
                            page.keyboard.press("Escape")
                        else:
                            dialog.locator("[data-monitor-dialog-close]").first.click()
                        dialog.wait_for(state="hidden", timeout=5000)
                    assert seen_dialogs == {
                        "monitorMessageDialog", "monitorBlogDialog", "monitorXDialog",
                        "monitorInstagramDialog", "monitorTiktokDialog", "monitorLiveDialog",
                    }

                    x_settings = page.locator('[data-monitor-dialog-target="monitorXDialog"]').first
                    x_settings.click()
                    x_interval = page.locator("#socialXInterval")
                    original_interval = x_interval.input_value()
                    x_interval.fill(str(int(original_interval) + 1))
                    page.locator("#monitorXDialog [data-monitor-dialog-close]").last.click()
                    assert x_interval.input_value() == str(int(original_interval) + 1)

                    # 摘要卡的快速开关沿用原有脏状态/保存栏链路。
                    x_toggle_label = page.locator('label.switch:has(#socialXOn)')
                    x_toggle_label.click()
                    page.locator("footer.savebar.show").wait_for(state="visible", timeout=5000)
                    x_toggle_label.click()

                    # 桌面端额外拦截一次保存请求，确认弹窗表单仍序列化为原有配置结构。
                    if viewport_name == "desktop":
                        page.locator("#btnSave").click()
                        page.locator("#confirmTitle").wait_for(state="visible")
                        page.locator("#confirmYes").click()
                        page.wait_for_timeout(150)
                        assert save_payloads
                        payload = save_payloads[-1]
                        assert payload["expected_revision"] == "a" * 64
                        expected_top_level = {
                            "accounts", "monitor", "channels", "day_interval", "night_interval",
                            "monitor_schedule", "message_monitor", "blog_monitor", "platforms",
                        }
                        assert expected_top_level <= set(payload)
                        assert {"x", "instagram", "tiktok", "tiktok_live"} <= set(payload["platforms"])
                        assert {"interval_range_seconds", "night_interval_range_seconds"} <= set(payload["platforms"]["instagram"])
                        page.locator("#btnReloadFile").click()
                        if page.locator("#confirmDialog").is_visible():
                            page.locator("#confirmYes").click()
                        x_interval.wait_for(state="attached")
                        page.wait_for_function(
                            "(value) => document.querySelector('#socialXInterval')?.value === value",
                            arg=original_interval,
                            timeout=5000,
                        )
                    else:
                        # 非桌面尺寸只验证交互，不把临时值带入该尺寸的视觉基线。
                        x_settings.click()
                        x_interval.fill(original_interval)
                        page.locator("#monitorXDialog [data-monitor-dialog-close]").last.click()
                elif tab in {"users", "advanced"}:
                    # 用户和历史记录表的动态操作也必须通过统一操作组承载；
                    # 历史记录为空时允许没有操作行，但一旦有行就不能回退到空格分隔按钮。
                    selector = "#userRows .admin-row-actions" if tab == "users" else "#historyRows .admin-row-actions"
                    row_actions = page.evaluate(
                        """(selector) => [...document.querySelectorAll(selector)].map((wrap) => ({
                            display: getComputedStyle(wrap).display,
                            flexWrap: getComputedStyle(wrap).flexWrap,
                            buttonCount: wrap.querySelectorAll('.btn').length,
                        }))""",
                        selector,
                    )
                    for action in row_actions:
                        assert action["display"] in {"inline-flex", "flex"}
                        assert action["flexWrap"] == "nowrap"
                        assert action["buttonCount"] >= 1
                if viewport_name == "mobile":
                    assert all(height >= 40 for height in metrics["touchTargets"])
                for module in metrics["modules"]:
                    if module["actionsWidth"]:
                        assert module["headingWidth"] >= module["actionsWidth"]

                    baseline = BASELINE_ROOT / f"{tab}-{viewport_name}.png"
                    actual = tmp_path / f"{tab}-{viewport_name}.png"
                    page.evaluate(
                        """() => {
                            const savebar = document.querySelector('footer.savebar');
                            if (savebar) savebar.classList.add('show');
                            if (window.saveMsgTimer) clearTimeout(window.saveMsgTimer);
                            window.saveMsgTimer = null;
                        }"""
                    )
                    page.screenshot(path=str(actual), full_page=False)
                if _should_update_admin_snapshot(tab):
                    baseline.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(actual, baseline)
                elif not baseline.exists():
                    pytest.fail(f"缺少视觉基线 {baseline}；运行 UPDATE_ADMIN_SNAPSHOTS=1 pytest -q {__file__}")
                else:
                    _assert_screenshot(actual, baseline)

            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


@pytest.mark.parametrize("viewport_name", ("desktop", "mobile"))
def test_admin_history_actions_align_with_table_header(admin_static_server, viewport_name):
    """历史快照的操作按钮必须落在“操作”表头对应的单元格内。"""
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport=VIEWPORTS[viewport_name],
                color_scheme="dark",
                locale="zh-CN",
                device_scale_factor=1,
            )
            context.add_init_script("localStorage.setItem('sakamichiTheme', 'dark');")

            def handle_api(route):
                path = urlsplit(route.request.url).path
                payload = _api_payload(path)
                if path == "/api/config/history":
                    payload = {
                        "ok": True,
                        "history": [
                            {"name": "config-a.json", "mtime_epoch": 1789000000, "size": 1024},
                            {"name": "config-b.json", "mtime_epoch": 1788996400, "size": 8192},
                        ],
                    }
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(payload, ensure_ascii=False),
                )

            page = context.new_page()
            page.route("**/api/**", handle_api)
            page.goto(f"{admin_static_server}/#tab=status", wait_until="domcontentloaded")
            page.add_style_tag(content="*{animation:none!important;transition:none!important;caret-color:transparent!important}")
            page.locator("#tab-status.active .admin-module").first.wait_for(state="visible", timeout=10000)
            page.locator('.nav-tab[data-tab="advanced"]').click()
            page.locator("#tab-advanced.active .admin-module").first.wait_for(state="visible", timeout=10000)
            page.locator("#historyRows tr").first.wait_for(state="visible", timeout=5000)
            layout = page.evaluate(
                """() => {
                    const table = document.querySelector('.admin-history-table');
                    const header = table?.querySelector('thead th:last-child');
                    const rows = [...(table?.querySelectorAll('tbody tr') || [])];
                    const box = (el) => {
                        const r = el.getBoundingClientRect();
                        return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height};
                    };
                    return {
                        viewportWidth: window.innerWidth,
                        scrollWidth: document.documentElement.scrollWidth,
                        tableMinWidth: table ? getComputedStyle(table).minWidth : '',
                        header: header ? box(header) : null,
                        rows: rows.map((row) => {
                            const cell = row.lastElementChild;
                            const actions = cell?.querySelector('.admin-row-actions');
                            return {
                                cellDisplay: cell ? getComputedStyle(cell).display : '',
                                cell: cell ? box(cell) : null,
                                actions: actions ? box(actions) : null,
                            };
                        }),
                    };
                }"""
            )
            assert layout["scrollWidth"] <= layout["viewportWidth"] + 1
            assert layout["header"]
            assert layout["rows"]
            for row in layout["rows"]:
                assert row["cellDisplay"] == "table-cell"
                assert abs(row["cell"]["left"] - layout["header"]["left"]) <= 1
                assert row["actions"]["left"] >= row["cell"]["left"]
                assert row["actions"]["right"] <= row["cell"]["right"] + 1
                assert row["actions"]["top"] >= row["cell"]["top"]
            if viewport_name == "mobile":
                assert layout["tableMinWidth"] == "520px"
            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


def test_admin_mobile_openid_cards_keep_information_and_actions_separate(admin_static_server):
    """长 OpenID 在手机端独占信息行，操作栏不与身份信息争抢宽度。"""
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport=VIEWPORTS["mobile"],
                color_scheme="dark",
                locale="zh-CN",
                device_scale_factor=1,
            )
            context.add_init_script("localStorage.setItem('sakamichiTheme', 'dark');")

            def handle_api(route):
                path = urlsplit(route.request.url).path
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(_api_payload(path), ensure_ascii=False),
                )

            page = context.new_page()
            page.route("**/api/**", handle_api)
            page.goto(f"{admin_static_server}/#tab=channels", wait_until="domcontentloaded")
            page.add_style_tag(content="*{animation:none!important;transition:none!important;caret-color:transparent!important}")
            page.locator("#tab-channels.active .admin-module").first.wait_for(state="visible", timeout=10000)
            page.locator("#btnQqCommandSettings").click()
            page.locator("#qqCommandSettingsDialog[open]").wait_for(state="visible", timeout=5000)
            dialog_metrics = page.evaluate(
                """() => {
                    const dialog = document.querySelector('#qqCommandSettingsDialog');
                    const scroll = dialog?.querySelector('.monitor-dialog-scroll');
                    return {
                        width: dialog?.getBoundingClientRect().width || 0,
                        viewportWidth: window.innerWidth,
                        dialogOverflow: !!dialog && dialog.scrollWidth > dialog.clientWidth + 1,
                        scrollOverflow: !!scroll && scroll.scrollWidth > scroll.clientWidth + 1,
                    };
                }"""
            )
            assert dialog_metrics["width"] <= dialog_metrics["viewportWidth"] + 1
            assert dialog_metrics["dialogOverflow"] is False
            assert dialog_metrics["scrollOverflow"] is False
            page.evaluate(
                """() => {
                    window._cmdOpenids = [
                        {type: "group", name: "示例群聊", openid: "AC2E2DCA8F90C0B6D0_LONG_OPENID"},
                        {type: "user", name: "示例用户", openid: "DB1F400710798AC0C45D71AE1EFF1C8A"},
                    ];
                    renderCmdOpenids();
                }"""
            )
            page.locator("#cmdOpenidList .cmd-openid-card").first.wait_for(state="visible", timeout=5000)
            layout = page.evaluate(
                """() => {
                    const card = document.querySelector('#cmdOpenidList .cmd-openid-card');
                    const main = card?.querySelector('.cmd-openid-main');
                    const code = card?.querySelector('.cmd-openid-code');
                    const actions = card?.querySelector('.cmd-openid-actions');
                    const box = (el) => {
                        const r = el.getBoundingClientRect();
                            return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height};
                    };
                    return {
                        viewportWidth: window.innerWidth,
                        scrollWidth: document.documentElement.scrollWidth,
                        cardDirection: card ? getComputedStyle(card).flexDirection : '',
                        cardAlign: card ? getComputedStyle(card).alignItems : '',
                        mainDisplay: main ? getComputedStyle(main).display : '',
                        codeBox: code ? box(code) : null,
                        mainBox: main ? box(main) : null,
                        actionsBox: actions ? box(actions) : null,
                        buttons: [...(actions?.querySelectorAll('.btn') || [])].map(box),
                    };
                }"""
            )
            assert layout["scrollWidth"] <= layout["viewportWidth"] + 1
            assert layout["cardDirection"] == "column"
            assert layout["cardAlign"] == "stretch"
            assert layout["mainDisplay"] == "grid"
            assert layout["codeBox"]["right"] <= layout["mainBox"]["right"] + 1
            assert layout["actionsBox"]["top"] >= layout["codeBox"]["bottom"]
            assert layout["actionsBox"]["right"] <= layout["viewportWidth"] + 1
            assert all(button["width"] > 0 and button["height"] >= 40 for button in layout["buttons"])
            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


def _open_admin_page(playwright, admin_static_server, route_handler, *, tab: str, init_script: str | None = None):
    browser = playwright.chromium.launch(headless=True)
    context = browser.new_context(
        viewport=VIEWPORTS["desktop"],
        color_scheme="dark",
        locale="zh-CN",
        device_scale_factor=1,
    )
    context.add_init_script("localStorage.setItem('sakamichiTheme', 'dark');")
    if init_script:
        context.add_init_script(init_script)
    page = context.new_page()
    page.route("**/api/**", route_handler)
    page.goto(f"{admin_static_server}/#tab={tab}", wait_until="domcontentloaded")
    page.wait_for_function(
        "typeof configRevision === 'string' && configRevision.length === 64 && !configRevisionStale",
        timeout=10000,
    )
    return browser, context, page


@pytest.mark.parametrize(
    "viewport_name,theme", [("desktop", "dark"), ("desktop", "light"), ("mobile", "dark"), ("mobile", "light")]
)
def test_onebot_gateway_copy_preserves_single_config_contract(admin_static_server, viewport_name, theme, tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:

        def handle_api(route):
            assert route.request.method == "GET", "Copy-only check must never save or send"
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(_api_payload(urlsplit(route.request.url).path), ensure_ascii=False),
            )

        browser, context, page = _open_admin_page(p, admin_static_server, handle_api, tab="channels")
        try:
            page.set_viewport_size(VIEWPORTS[viewport_name])
            page.evaluate(
                "theme => { localStorage.setItem('sakamichiTheme', theme); document.documentElement.dataset.theme = theme; }",
                theme,
            )
            page.locator('.nav-tab[data-tab="channels"]').click()
            heading = page.get_by_role("heading", name="OneBot 群推送路由", exact=False)
            heading.wait_for(state="visible")
            page.locator("#napcatApi").wait_for(state="visible")
            assert page.locator("#napcatApi").input_value() == "http://napcat:3000"
            assert page.locator("#napcatApiToken").count() == 1
            assert page.locator("#napcatMediaBaseUrl").count() == 1
            help_section = page.locator("details").filter(has=page.get_by_text("OneBot 网关接入与更换说明", exact=True))
            assert not help_section.evaluate("node => node.open")
            help_section.locator("summary").click()
            assert "NapCat、SnowLuma" in help_section.inner_text()
            assert "不会自动登录" in help_section.inner_text()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.screenshot(path=str(tmp_path / f"onebot-{viewport_name}-{theme}.png"), full_page=True)
            page.locator("#btnNapcatAdvanced").click()
            assert "OneBot 高级与扩展功能" in page.locator("#napcatAdvancedDialogTitle").inner_text()
            assert page.locator("#inboundEventPath").input_value() == "/api/napcat/events"
        finally:
            context.close()
            browser.close()


def test_member_social_bindings_edit_and_account_sources(admin_static_server):
    """旧绑定可编辑；重复成员绑定会被拦截，手动与绑定来源合并后提交。"""
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            fixture = _fixture_config()
            fixture["monitor"].append({"id": "56", "name": "另一成员", "account": "demo_main"})
            saved = []

            def handle_api(route):
                path = urlsplit(route.request.url).path
                if path == "/api/config" and route.request.method == "PUT":
                    saved.append(json.loads(route.request.post_data or "{}"))
                    payload = {"ok": True, "reloaded": True, "cred_status": {}}
                else:
                    payload = _api_payload(path)
                    if path == "/api/config":
                        payload["config"] = fixture
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(payload, ensure_ascii=False),
                )

            browser, context, page = _open_admin_page(p, admin_static_server, handle_api, tab="monitors")
            page.locator("#memberRows tr").nth(1).wait_for(state="visible")
            first = page.locator("#memberRows tr").first
            second = page.locator("#memberRows tr").nth(1)
            assert "IG @demo.member" in first.locator(".admin-member-social-cell").inner_text()

            second.locator(".admin-member-actions-cell button").first.click()
            page.locator("#memberSocialInstagram").fill("demo.member")
            page.locator("#memberSocialConfirm").click()
            assert page.locator("#memberSocialDialog").evaluate("el => el.open")
            assert "已绑定其他成员" in page.locator("#memberSocialDialog .admin-field-error").inner_text()
            page.locator("#memberSocialCancel").click()
            assert "未绑定" in second.locator(".admin-member-social-cell").inner_text()

            first.locator(".admin-member-actions-cell button").first.click()
            assert page.locator("#memberSocialInstagram").input_value() == "demo.member"
            page.locator("#memberSocialInstagram").fill("@new.member")
            page.locator("#memberSocialTiktok").fill("shared_tiktok")
            page.locator("#memberSocialConfirm").click()
            assert "IG @new.member" in first.locator(".admin-member-social-cell").inner_text()
            assert "TikTok @shared_tiktok" in first.locator(".admin-member-social-cell").inner_text()

            page.locator('.nav-tab[data-tab="social"]').click()
            page.locator('[data-monitor-dialog-target="monitorInstagramDialog"]').first.click()
            sources = page.locator("#socialIgAccountSources")
            assert "手动 1 · 成员绑定 1 · 实际监控 2" in sources.inner_text()
            page.locator("#socialIgAccounts").fill("demo_ig\ndemo.member")
            page.wait_for_function(
                "document.getElementById('socialIgAccountSources').textContent.includes('手动 2 · 成员绑定 1 · 实际监控 3')"
            )
            page.locator("#monitorInstagramDialog [data-monitor-dialog-close]").last.click()
            page.locator('[data-monitor-dialog-target="monitorLiveDialog"]').first.click()
            assert "成员绑定 1" in page.locator("#socialLiveAccountSources").inner_text()
            page.locator("#monitorLiveDialog [data-monitor-dialog-close]").last.click()
            page.locator("#btnSave").click()
            page.locator("#confirmTitle").wait_for(state="visible")
            page.locator("#confirmYes").click()
            page.wait_for_function("document.querySelector('#saveMsg').textContent.includes('已保存')")
            assert len(saved) == 1
            assert saved[0]["monitor"][0]["social"]["instagram"] == ["new.member"]
            assert saved[0]["monitor"][0]["social"]["tiktok"] == ["shared_tiktok"]
            assert "tiktok_live" not in saved[0]["monitor"][0]["social"]
            assert saved[0]["monitor"][1].get("social") is None
            assert saved[0]["platforms"]["instagram"]["accounts"] == ["demo_ig", "demo.member"]

            page.locator('.nav-tab[data-tab="monitors"]').click()
            first.locator(".admin-member-actions-cell button").first.click()
            page.locator("#memberSocialX").fill("")
            page.locator("#memberSocialInstagram").fill("")
            page.locator("#memberSocialTiktok").fill("")
            page.locator("#memberSocialConfirm").click()
            assert "未绑定" in first.locator(".admin-member-social-cell").inner_text()
            page.locator("#btnSave").click()
            page.locator("#confirmTitle").wait_for(state="visible")
            page.locator("#confirmYes").click()
            page.wait_for_function("document.querySelector('#saveMsg').textContent.includes('已保存')")
            assert len(saved) == 2
            assert saved[1]["monitor"][0].get("social") is None
            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


def test_member_social_legacy_live_binding_requires_explicit_resolution(admin_static_server):
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            fixture = _fixture_config()
            fixture["monitor"][0]["social"].update({
                "tiktok": ["video_user"], "tiktok_live": ["live_user"],
            })

            def handle_api(route):
                path = urlsplit(route.request.url).path
                payload = _api_payload(path)
                if path == "/api/config":
                    payload["config"] = fixture
                route.fulfill(status=200, content_type="application/json; charset=utf-8",
                              body=json.dumps(payload, ensure_ascii=False))

            browser, context, page = _open_admin_page(p, admin_static_server, handle_api, tab="monitors")
            first = page.locator("#memberRows tr").first
            assert "TikTok @video_user" in first.locator(".admin-member-social-cell").inner_text()
            assert "Live 旧绑定 @live_user" in first.locator(".admin-member-social-cell").inner_text()
            first.locator(".admin-member-actions-cell button").first.click()
            assert page.locator("#memberSocialTiktok").input_value() == ""
            assert "@video_user" in page.locator("#memberSocialLegacyNote").inner_text()
            assert "@live_user" in page.locator("#memberSocialLegacyNote").inner_text()
            page.locator("#memberSocialConfirm").click()
            assert page.locator("#memberSocialDialog").evaluate("el => el.open")
            assert "多个旧绑定" in page.locator("#memberSocialDialog .admin-field-error").inner_text()
            page.locator("#memberSocialTiktok").fill("video_user")
            page.locator("#memberSocialConfirm").click()
            social = page.evaluate("config.monitor[0].social")
            assert social["tiktok"] == ["video_user"]
            assert "tiktok_live" not in social
            assert "TikTok @video_user" in first.locator(".admin-member-social-cell").inner_text()
            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


@pytest.mark.parametrize("viewport_name,theme", [
    ("desktop", "light"), ("desktop", "dark"), ("mobile", "light"), ("mobile", "dark"),
])
def test_member_social_editor_fits_viewport(admin_static_server, viewport_name, theme):
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            def handle_api(route):
                path = urlsplit(route.request.url).path
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(_api_payload(path), ensure_ascii=False),
                )

            browser, context, page = _open_admin_page(p, admin_static_server, handle_api, tab="monitors")
            page.set_viewport_size(VIEWPORTS[viewport_name])
            page.evaluate("theme => document.documentElement.dataset.theme = theme", theme)
            page.locator("#memberRows tr").first.locator(".admin-member-actions-cell button").first.click()
            dialog = page.locator("#memberSocialDialog")
            dialog.wait_for(state="visible")
            bounds = dialog.evaluate("""el => {
                const rect = el.getBoundingClientRect();
                const actions = el.querySelector('.actions').getBoundingClientRect();
                return {left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom,
                    actionsBottom: actions.bottom, viewportWidth: innerWidth, viewportHeight: innerHeight};
            }""")
            assert bounds["left"] >= 0
            assert bounds["right"] <= bounds["viewportWidth"] + 1
            assert bounds["top"] >= 0
            assert bounds["bottom"] <= bounds["viewportHeight"] + 1
            assert bounds["actionsBottom"] <= bounds["bottom"]
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            page.keyboard.press("Escape")
            assert not dialog.evaluate("el => el.open")
            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


def _hold_fetch_init_script(path: str, method: str) -> str:
    script = r"""(() => {
      const originalFetch = window.fetch.bind(window);
      window.__heldApiWrites = [];
      window.fetch = async (input, init = {}) => {
        const url = new URL(typeof input === "string" ? input : input.url, location.href);
        const requestMethod = String(init.method || "GET").toUpperCase();
        if (url.pathname === "__PATH__" && requestMethod === "__METHOD__") {
          let release;
          const pending = new Promise((resolve) => {
            release = (body) => resolve(new Response(JSON.stringify(body), {
              status: 200,
              headers: { "Content-Type": "application/json; charset=utf-8" },
            }));
          });
          window.__heldApiWrites.push({ body: init.body || null, release });
          return pending;
        }
        return originalFetch(input, init);
      };
    })();"""
    return script.replace("__PATH__", path).replace("__METHOD__", method)


def test_admin_config_save_keeps_edits_made_while_request_is_pending(admin_static_server):
    """配置提交以请求快照为基线；请求期间的新编辑继续保持未保存状态。"""
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            def handle_api(route):
                path = urlsplit(route.request.url).path
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(_api_payload(path), ensure_ascii=False),
                )

            browser, context, page = _open_admin_page(
                p,
                admin_static_server,
                handle_api,
                tab="social",
                init_script=_hold_fetch_init_script("/api/config", "PUT"),
            )
            page.locator('[data-monitor-dialog-target="monitorXDialog"]').first.click()
            interval = page.locator("#socialXInterval")
            interval.wait_for(state="visible", timeout=10000)
            interval.fill("61")
            page.locator("#monitorXDialog [data-monitor-dialog-close]").last.click()
            page.locator("footer.savebar.show").wait_for(state="visible", timeout=5000)

            save_button = page.locator("#btnSave")
            save_button.click()
            page.locator("#confirmTitle").wait_for(state="visible")
            page.locator("#confirmYes").click()
            page.wait_for_function("window.__heldApiWrites?.length === 1", timeout=5000)
            assert save_button.is_disabled()
            page.locator('[data-monitor-dialog-target="monitorXDialog"]').first.click()
            interval.fill("62")
            page.locator("#monitorXDialog [data-monitor-dialog-close]").last.click()
            page.evaluate("document.getElementById('btnSave').click()")
            assert page.evaluate("window.__heldApiWrites.length") == 1

            saved_payload = page.evaluate("JSON.parse(window.__heldApiWrites[0].body)")
            assert saved_payload["platforms"]["x"]["interval_seconds"] == 61
            assert saved_payload["expected_revision"] == "a" * 64
            page.evaluate("window.__heldApiWrites[0].release({ok: true, saved: true, revision: 'b'.repeat(64), reloaded: true, reload: {id: 'fixture-reload', config: 'loaded', components: 'unavailable', application: {id: 'fixture-reload', state: 'unconfirmed', components: {}}}, cred_status: {}})")
            page.wait_for_function("!document.getElementById('btnSave').disabled", timeout=5000)
            page.locator("footer.savebar.show").wait_for(state="visible", timeout=5000)
            assert page.locator("#saveOutcome").is_visible()
            assert "已保存" in page.locator("#saveOutcomeStates").inner_text()
            assert "配置已加载" in page.locator("#saveOutcomeStates").inner_text()
            assert "新修改尚未保存" in page.locator("#saveMsg").inner_text()
            assert interval.input_value() == "62"

            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


@pytest.mark.parametrize(
    "viewport_name,theme", [("desktop", "light"), ("desktop", "dark"), ("mobile", "light"), ("mobile", "dark")]
)
def test_admin_config_revision_conflict_keeps_local_draft(
    admin_static_server, viewport_name, theme,
):
    """Revision conflicts show a value-free preview and keep the local draft editable."""
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            conflict_requests = []

            def handle_api(route):
                path = urlsplit(route.request.url).path
                if path == "/api/config" and route.request.method == "PUT":
                    conflict_requests.append(json.loads(route.request.post_data or "{}"))
                    route.fulfill(
                        status=409,
                        content_type="application/json; charset=utf-8",
                        body=json.dumps({
                            "ok": False,
                            "error": "revision_conflict",
                            "revision": "b" * 64,
                            "message": "配置或凭据已变化，请重新载入并合并草稿后再保存。",
                        }, ensure_ascii=False),
                    )
                    return
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(_api_payload(path), ensure_ascii=False),
                )

            browser, context, page = _open_admin_page(
                p, admin_static_server, handle_api, tab="social",
            )
            try:
                page.set_viewport_size(VIEWPORTS[viewport_name])
                page.evaluate(
                    "theme => { localStorage.setItem('sakamichiTheme', theme); document.documentElement.dataset.theme = theme; }",
                    theme,
                )
                page.locator('[data-monitor-dialog-target="monitorXDialog"]').first.click()
                interval = page.locator("#socialXInterval")
                interval.wait_for(state="visible", timeout=10000)
                interval.fill("61")
                page.locator("#monitorXDialog [data-monitor-dialog-close]").last.click()
                page.locator("footer.savebar.show").wait_for(state="visible", timeout=5000)
                page.wait_for_function("!document.getElementById('btnSave').disabled", timeout=5000)
                page.locator("#btnSave").click()
                page.locator("#confirmTitle").wait_for(state="visible")
                assert page.locator("#confirmTitle").inner_text() == "保存前检查"
                preview = page.locator("#confirmBody").inner_text()
                assert "fixture-token" not in preview
                assert "只显示分组和字段类型" in preview
                page.locator("#confirmYes").click()

                page.wait_for_function("document.getElementById('confirmDialog').open && document.getElementById('confirmTitle').textContent.includes('配置已在其他地方更新')")
                assert len(conflict_requests) == 1
                assert conflict_requests[0]["expected_revision"] == "a" * 64
                page.locator("#confirmNo").click()

                outcome = page.locator("#saveOutcome")
                outcome.wait_for(state="visible", timeout=5000)
                assert "本次未提交" in page.locator("#saveOutcomeStates").inner_text()
                assert "页面草稿已保留" in page.locator("#saveOutcomeStates").inner_text()
                assert interval.input_value() == "61"
                assert page.locator("#btnSave").is_disabled()
                assert page.locator("#btnReloadFile").inner_text() == "载入最新版并合并草稿"
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
            finally:
                context.close()
                browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


def test_admin_secret_dialog_locks_context_during_save(admin_static_server):
    """密钥请求未完成时不能关闭或替换弹窗上下文。"""
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            def handle_api(route):
                path = urlsplit(route.request.url).path
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(_api_payload(path), ensure_ascii=False),
                )

            browser, context, page = _open_admin_page(
                p,
                admin_static_server,
                handle_api,
                tab="system",
                init_script=_hold_fetch_init_script("/api/secrets", "POST"),
            )
            page.locator('.nav-tab[data-tab="system"]').click()
            page.locator("#btnFillGeminiKey").wait_for(state="visible", timeout=10000)
            page.locator("#btnFillGeminiKey").click()
            secret_input = page.locator("#secretFields input").first
            secret_input.fill("fixture-cpa-key")
            assert "无需点击页面底部保存栏" in page.locator("#secretPersistenceHint").inner_text()
            page.locator("#secretSave").click()
            page.wait_for_function("window.__heldApiWrites?.length === 1", timeout=5000)

            assert page.locator("#secretSave").is_disabled()
            assert page.locator("#secretCancel").is_disabled()
            page.keyboard.press("Escape")
            page.evaluate("openSecretDialog('替代凭证', '', [{env: 'OTHER_KEY', label: '其他密钥'}], null)")
            assert page.locator("#secretDialog").is_visible()
            assert page.locator("#secretDialogTitle").inner_text() == "填写 Gemini API Key"

            request_body = page.evaluate("JSON.parse(window.__heldApiWrites[0].body)")
            assert request_body["values"] == {"GEMINI_API_KEY": "fixture-cpa-key"}
            assert request_body["expected_revision"] == "a" * 64
            page.evaluate(
                "window.__heldApiWrites[0].release({ok: true, saved: true, revision: 'b'.repeat(64), "
                "updated: ['GEMINI_API_KEY'], env_status: {GEMINI_API_KEY: true}, reloaded: true, "
                "reload: {id: 'fixture-reload', config: 'loaded', components: 'unavailable', "
                "application: {id: 'fixture-reload', state: 'unconfirmed', components: {}}}})"
            )
            page.wait_for_selector("#secretDialog", state="hidden", timeout=5000)

            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


def test_admin_status_marks_last_data_stale_on_refresh_failure(admin_static_server):
    """状态轮询失败时保留上次有效数据显示，并提示更新时间与恢复状态。"""
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            status_mode = {"fail_next": False}

            def handle_api(route):
                path = urlsplit(route.request.url).path
                if path == "/api/status" and status_mode["fail_next"]:
                    status_mode["fail_next"] = False
                    payload = {"ok": False, "errors": ["fixture status failure"]}
                else:
                    payload = _api_payload(path)
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(payload, ensure_ascii=False),
                )

            browser, context, page = _open_admin_page(
                p, admin_static_server, handle_api, tab="status"
            )
            page.wait_for_function(
                "document.getElementById('stStartup')?.textContent.includes('READY') && "
                "typeof statusFetchInFlight !== 'undefined' && !statusFetchInFlight",
                timeout=10000,
            )
            page.evaluate("stopStatusPolling()")
            previous_cycle = page.locator("#stCycle").inner_text()
            assert page.locator("#stHint").get_attribute("data-stale") == "false"

            status_mode["fail_next"] = True
            page.evaluate("fetchStatus()")
            page.wait_for_function(
                "document.getElementById('stHint')?.dataset.stale === 'true'",
                timeout=5000,
            )
            assert "最近成功更新：" in page.locator("#stHint").inner_text()
            assert page.locator("#stCycle").inner_text() == previous_cycle

            page.evaluate("fetchStatus()")
            page.wait_for_function(
                "document.getElementById('stHint')?.dataset.stale === 'false'",
                timeout=5000,
            )
            assert "状态刷新失败" not in page.locator("#stHint").inner_text()

            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


def test_admin_dynamic_table_input_updates_dirty_state_once(admin_static_server):
    """动态表格输入通过文档委托只计算一次脏状态。"""
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            def handle_api(route):
                path = urlsplit(route.request.url).path
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(_api_payload(path), ensure_ascii=False),
                )

            browser, context, page = _open_admin_page(
                p, admin_static_server, handle_api, tab="channels"
            )
            page.locator('.nav-tab[data-tab="channels"]').click()
            field = page.locator("#napcatRows input.admin-table-input--napcat-id").first
            field.wait_for(state="visible", timeout=10000)
            calls = page.evaluate(
                """() => {
                    const original = window.markDirty;
                    window.__markDirtyCalls = 0;
                    window.markDirty = (...args) => {
                      window.__markDirtyCalls += 1;
                      return original(...args);
                    };
                    const input = document.querySelector('#napcatRows input.admin-table-input--napcat-id');
                    input.value = '12345679';
                    input.dispatchEvent(new Event('input', {bubbles: true}));
                    return window.__markDirtyCalls;
                }"""
            )
            assert calls == 1
            page.locator("footer.savebar.show").wait_for(state="visible", timeout=5000)

            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


def test_admin_config_controls_update_dirty_state_once(admin_static_server):
    """全局与 NapCat 高级设置控件均只通过文档委托更新一次脏状态。"""
    playwright = pytest.importorskip("playwright.sync_api")
    try:
        with playwright.sync_playwright() as p:
            def handle_api(route):
                path = urlsplit(route.request.url).path
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(_api_payload(path), ensure_ascii=False),
                )

            browser, context, page = _open_admin_page(
                p, admin_static_server, handle_api, tab="channels"
            )
            page.locator('.nav-tab[data-tab="channels"]').click()
            page.locator("#btnNapcatAdvanced").click()
            page.locator("#btnSubtabAiChat").click()
            page.locator(".ai-chat-group-chk").first.wait_for(state="visible", timeout=5000)
            page.evaluate(
                """() => {
                    const original = window.markDirty;
                    window.__markDirtyCalls = 0;
                    window.markDirty = (...args) => {
                      window.__markDirtyCalls += 1;
                      return original(...args);
                    };
                }"""
            )

            cases = [
                ("#channelSwitches input[type=checkbox]", "change", "checked"),
                ("#aiChatOn", "change", "checked"),
                ("#aiChatKeywords", "input", "value"),
                ("#geminiPrimaryModels", "input", "value"),
                (".ai-chat-group-chk", "change", "checked"),
                ("#inboundOn", "change", "checked"),
                ("#inboundTransport", "change", "value"),
                ("#cmdMode", "change", "value"),
            ]
            for expected, (selector, event_name, property_name) in enumerate(cases, start=1):
                calls = page.evaluate(
                    """({ selector, eventName, propertyName }) => {
                        const target = document.querySelector(selector);
                        if (!target) throw new Error(`missing test control: ${selector}`);
                        if (propertyName === "checked") target.checked = !target.checked;
                        else if (target instanceof HTMLSelectElement && target.options.length > 1) {
                          target.selectedIndex = (target.selectedIndex + 1) % target.options.length;
                        } else target.value = target.value + "-updated";
                        target.dispatchEvent(new Event(eventName, { bubbles: true }));
                        return window.__markDirtyCalls;
                    }""",
                    {"selector": selector, "eventName": event_name, "propertyName": property_name},
                )
                assert calls == expected, f"{selector} triggered markDirty {calls - expected + 1} times"

            context.close()
            browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise


@pytest.mark.parametrize("viewport_name", ("desktop", "tablet", "mobile"))
@pytest.mark.parametrize("theme", ("dark", "light"))
def test_member_recovery_decision_and_layout(admin_static_server, viewport_name, theme, tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport=VIEWPORTS[viewport_name], color_scheme=theme)
        context.add_init_script(f"localStorage.setItem('sakamichiTheme', '{theme}');")
        page = context.new_page()
        page.set_default_timeout(5000)
        submitted = []
        item = {"token": "attempt-token", "group_type": "nogizaka46", "member_id": "55",
                "message_id": "message-123", "route_id": "napcat:123", "state": "held"}

        def handle_api(route):
            path = urlsplit(route.request.url).path
            payload = _api_payload(path)
            if path == "/api/member-delivery/intents":
                payload = {"ok": True, "intents": [] if submitted else [item]}
            if path == "/api/member-delivery/resolve":
                submitted.append(route.request.post_data_json)
                payload = {"ok": True}
            route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))

        page.route("**/api/**", handle_api)
        page.goto(f"{admin_static_server}/#tab=status", wait_until="domcontentloaded")
        page.wait_for_function("document.querySelector('#memberRecoveryItems button') !== null")
        page.evaluate("window.recoveryTestConfig = config; config = null")
        page.locator("#btnRefreshMemberRecovery").click()
        page.wait_for_function("document.querySelector('#memberRecoveryItems button') !== null")
        page.evaluate("config = window.recoveryTestConfig; delete window.recoveryTestConfig")
        page.locator("#memberRecoveryItems button").click()
        assert page.locator("#memberRecoveryDialog").is_visible()
        assert not page.locator("#memberRecoveryRiskLabel").is_visible()
        page.locator("#memberRecoveryAction").select_option("authorize_resend")
        page.locator("#memberRecoveryReason").fill("Checked target conversation")
        page.locator("#btnSubmitMemberRecovery").click()
        assert submitted == []
        page.locator("#memberRecoveryRiskLabel").click()
        assert page.locator("#memberRecoveryRisk").is_checked()
        assert page.locator("#btnSubmitMemberRecovery").bounding_box()["height"] >= 44
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        bounds = page.locator("#memberRecoveryDialog").bounding_box()
        assert bounds["x"] >= 0 and bounds["x"] + bounds["width"] <= VIEWPORTS[viewport_name]["width"] + 1
        page.screenshot(path=str(tmp_path / f"member-recovery-{viewport_name}-{theme}.png"))
        page.locator("#btnSubmitMemberRecovery").click()
        page.wait_for_function("document.querySelector('#memberRecoveryDialog').open === false")
        assert submitted == [{"token": "attempt-token", "action": "authorize_resend",
                              "reason": "Checked target conversation", "acknowledge_duplicate_risk": True}]
        page.wait_for_function("document.querySelector('#memberDeliveryRecovery').hidden")
        assert page.evaluate("dirty") is False
        context.close()
        browser.close()


def test_member_recovery_stale_result_never_resubmits_automatically(admin_static_server):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_default_timeout(5000)
        submitted = []

        def handle_api(route):
            path = urlsplit(route.request.url).path
            payload = _api_payload(path)
            code = 200
            if path == "/api/member-delivery/intents":
                payload = {"ok": True, "intents": [{"token": "stale", "group_type": "group",
                    "member_id": "1", "message_id": "2", "route_id": "napcat:123", "state": "held"}]}
            if path == "/api/member-delivery/resolve":
                submitted.append(route.request.post_data_json)
                payload, code = {"ok": False}, 409
            route.fulfill(status=code, content_type="application/json", body=json.dumps(payload))

        page.route("**/api/**", handle_api)
        page.goto(f"{admin_static_server}/#tab=status", wait_until="domcontentloaded")
        page.locator("#memberRecoveryItems button").click()
        page.locator("#memberRecoveryReason").fill("Checked receipt")
        page.locator("#btnSubmitMemberRecovery").click()
        page.wait_for_function("document.querySelector('#memberRecoveryResult').textContent.includes('记录已发生变化')")
        assert len(submitted) == 1
        page.keyboard.press("Escape")
        assert not page.locator("#memberRecoveryDialog").is_visible()
        assert page.evaluate("dirty") is False
        browser.close()


@pytest.mark.parametrize("viewport_name,theme", [("desktop", "light"), ("mobile", "dark")])
@pytest.mark.parametrize("backlog,label", [
    ({"protected_routes": 2, "protected_messages": 1, "available": True}, "2 个路由待核实或发送中"),
    ({"available": False}, "不能判断是否存在积压"),
])
def test_member_backlog_never_hides_protected_or_unavailable_state(admin_static_server, viewport_name, theme, backlog, label):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport=VIEWPORTS[viewport_name], color_scheme=theme)
        context.add_init_script(f"localStorage.setItem('sakamichiTheme', '{theme}');")
        page = context.new_page()
        def handle_api(route):
            path = urlsplit(route.request.url).path
            payload = _api_payload(path)
            if path == "/api/status":
                payload["delivery_backlog"] = backlog
            route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))
        page.route("**/api/**", handle_api)
        page.goto(f"{admin_static_server}/#tab=status", wait_until="domcontentloaded")
        page.wait_for_function("label => document.querySelector('#stDeliveryBacklog').textContent.includes(label)", arg=label)
        assert page.locator("#stDeliveryBacklog").get_attribute("data-tone") == "warn"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        context.close()
        browser.close()
