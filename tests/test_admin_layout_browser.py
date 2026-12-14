"""Browser regression tests for the 7-module two-character V2 Admin layout."""
from __future__ import annotations

import json
from pathlib import Path
import urllib.request

import pytest

from src import auth, webui
import src.config.config as cfg
from src.security import reload_security_config
from src.security import store as sec_store
from src.security.limiter import reset_enforcer_for_tests
from src.webui_modules import config_service, theme_handlers

pytestmark = pytest.mark.browser

VIEWPORTS = {
    "desktop": {"width": 1440, "height": 900},
    "mobile": {"width": 390, "height": 844},
}

EXPECTED_PRIMARY_TABS = ["总览", "监控", "推送", "模型", "归档", "安全", "系统"]


@pytest.fixture
def admin_v2_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Start an isolated FastAPI WebUI server serving the built V2 admin bundle."""
    cfg_path = tmp_path / "config.json"
    env_path = tmp_path / ".env"
    themes_dir = tmp_path / "themes"
    themes_dir.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps(
            {
                "accounts": {
                    "nogi_main": {"group": "nogizaka46", "auth": "web"},
                },
                "monitor": [
                    {"id": "55", "name": "遠藤さくら", "account": "nogi_main", "social": {"x": "sakura_demo"}},
                ],
                "channels": {"napcat": True, "telegram": True, "qq_official": True},
                "napcat_routes": [{"group_id": 12345678, "remark": "测试群", "push_message": True}],
                "tg_bots": [],
                "qq_official_bots": [],
                "ai_providers": [
                    {
                        "id": "gemini_default",
                        "name": "Google Gemini",
                        "preset": "gemini",
                        "protocol": "gemini",
                        "base_url": "https://generativelanguage.googleapis.com",
                        "auth_mode": "api_key",
                        "api_key_env": "GEMINI_API_KEY",
                        "enabled": True,
                    },
                    {
                        "id": "deepseek",
                        "name": "DeepSeek",
                        "preset": "deepseek",
                        "protocol": "anthropic_messages",
                        "base_url": "https://api.deepseek.com",
                        "auth_mode": "api_key",
                        "api_key_env": "AI_PROVIDER_DEEPSEEK_API_KEY",
                        "enabled": False,
                    },
                ],
                "ai_routes": {
                    "message": [
                        {"provider_id": "deepseek", "model": "deepseek-chat", "thinking": "auto", "enabled": True},
                        {"provider_id": "gemini_default", "model": "gemini-3.5-flash-lite", "thinking": "auto", "enabled": True},
                        {"provider_id": "gemini_default", "model": "gemini-2.5-flash-lite", "thinking": "auto", "enabled": True},
                    ],
                },
                "web_admin": {"enabled": True, "host": "127.0.0.1", "port": 0},
                "auth": {"archive_public": False, "session_hours": 12},
                "archive": {"enabled": False, "media": True, "dir": str(tmp_path / "archive")},
                "security": {"enabled": True, "analytics_enabled": True},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    env_path.write_text("", encoding="utf-8")

    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "auth.db")
    monkeypatch.setattr(auth, "_auth_conn", None)
    monkeypatch.setattr(auth, "_sessions", {})
    monkeypatch.setattr(auth, "_sessions_loaded_from_db", False)
    auth._failures.clear()
    auth._locked_until.clear()

    monkeypatch.setattr(cfg, "_CONFIG_PATH", cfg_path)
    monkeypatch.setattr(cfg, "AUDIT_LOG_FILE", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(cfg, "AUTH_ENABLED", True)
    monkeypatch.setattr(cfg, "SECURITY", json.loads(cfg_path.read_text(encoding="utf-8"))["security"])

    ok_user, err_user = auth.add_user("demo_admin", "DemoPass1234", "admin")
    assert ok_user, err_user
    session_token = auth.create_session("demo_admin", "admin", 3600)

    monkeypatch.setattr(webui, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(webui, "ENV_PATH", env_path)
    monkeypatch.setattr(config_service, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(config_service, "ENV_PATH", env_path)
    monkeypatch.setattr(theme_handlers, "THEMES_DIR", themes_dir)
    monkeypatch.setattr(webui, "_enforce_host_check", True)

    monkeypatch.setattr(sec_store, "SECURITY_DB_PATH", tmp_path / "access_security.db")
    monkeypatch.setenv("WEBUI_SERVER", "fastapi")
    monkeypatch.setenv("WEBUI_FRONTEND", "v2")
    monkeypatch.delenv("SECURITY_DISABLE_ENFORCEMENT", raising=False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)

    sec_store.reset_store_for_tests(tmp_path / "access_security.db")
    reload_security_config(None)
    reset_enforcer_for_tests(None)

    server = webui.start_webui(host="127.0.0.1", port=0)
    assert server is not None
    port = server.server_address[1]
    try:
        yield f"http://127.0.0.1:{port}", session_token
    finally:
        server.shutdown()
        server.server_close()
        reset_enforcer_for_tests(None)
        reload_security_config(None)
        sec_store.SECURITY_DB_PATH = None
        if sec_store._store is not None:
            sec_store._store.close()
            sec_store._store = None
            sec_store._last_default_path = None
        if auth._auth_conn is not None:
            auth._auth_conn.close()
            auth._auth_conn = None


@pytest.mark.parametrize("skin", ["sakamichi", "editorial"])
@pytest.mark.parametrize("viewport_name", ["desktop", "mobile"])
def test_admin_seven_two_char_modules_and_no_overflow(
    admin_v2_server: tuple[str, str],
    chromium_browser,
    skin: str,
    viewport_name: str,
):
    base_url, session_token = admin_v2_server
    context = chromium_browser.new_context(
        viewport=VIEWPORTS[viewport_name],
        color_scheme="light",
        locale="zh-CN",
    )
    context.add_cookies(
        [
            {
                "name": "sakamichi_session",
                "value": session_token,
                "url": base_url,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    page_errors: list[str] = []
    console_errors: list[str] = []
    try:
        page = context.new_page()
        page.set_default_timeout(8000)
        page.set_default_navigation_timeout(12000)
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )

        page.goto(f"{base_url}/v2/admin?skin={skin}", wait_until="domcontentloaded")
        page.wait_for_function("() => document.body.innerText.includes('总览') && document.body.innerText.includes('系统')")

        if skin == "sakamichi":
            nav_selector = (
                "nav.topnav-desktop .nav-item" if viewport_name == "desktop" else "nav.topnav-mobile .nav-item"
            )
            labels = [
                t.strip()
                for t in page.locator(nav_selector).all_inner_texts()
            ]
        else:
            labels = [
                t.strip()
                for t in page.locator("div.overflow-x-auto button").filter(has_text="总览").locator("..").locator("button").all_inner_texts()
            ]
        assert labels == EXPECTED_PRIMARY_TABS, f"Unexpected tabs for {skin}/{viewport_name}: {labels}"

        routes_to_check = [
            ("overview", None, "运行状态总览"),
            ("monitor", "accounts", "账号池管理"),
            ("monitor", "schedule", "全局监控调度与平台开关"),
            ("channels", "routes", "全局推送通道总开关"),
            ("channels", "bot", "OneBot 高级互动中心"),
            ("channels", "diagnostics", "成员推送配置检查"),
            ("ai", "providers", "AI 渠道仓库"),
            ("ai", "routes", "各场景模型接力顺序"),
            ("ai", "capabilities", "AI 自动翻译总开关与分域控制"),
            ("archive", "tasks", "归档任务中心"),
            ("archive", "storage", "存储空间统计与缓存清理"),
            ("archive", "integrity", "归档完整性只读检查"),
            ("security", "overview", "总访问量"),
            ("security", "users", "访问与会话策略"),
            ("system", "logs", "实时日志查看器"),
            ("system", "appearance", "外观主题与站点展示"),
            ("system", "maintenance", "服务控制与巡查"),
        ]
        for tab, sub, expected_text in routes_to_check:
            q = f"skin={skin}" if tab == "overview" else (f"tab={tab}&sub={sub}&skin={skin}" if sub else f"tab={tab}&skin={skin}")
            page.goto(f"{base_url}/v2/admin?{q}", wait_until="domcontentloaded")
            page.get_by_text(expected_text).first.wait_for(state="visible")
            if tab == "monitor" and sub == "accounts":
                page.get_by_text("监控成员列表（1）").wait_for(state="visible")
                if viewport_name == "desktop":
                    page.locator("table tbody tr", has_text="遠藤さくら").first.wait_for(state="visible")
                    assert not page.locator("div.sm\\:hidden", has_text="遠藤さくら").first.is_visible()
                else:
                    page.locator("div.sm\\:hidden", has_text="遠藤さくら").first.wait_for(state="visible")
                    assert not page.locator("table", has_text="遠藤さくら").first.is_visible()
            if tab == "ai" and sub == "providers":
                assert page.get_by_role("button", name="渠道仓库", exact=True).count() == 1
                assert page.get_by_role("button", name="场景路由", exact=True).count() == 1
                assert page.get_by_role("button", name="能力与参数", exact=True).count() == 1
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
            )
            assert overflow, f"Horizontal overflow on {skin}/{viewport_name} at {q}"
            if viewport_name == "mobile":
                clipped = page.evaluate(
                    """() => {
                        const vw = document.documentElement.clientWidth;
                        const bad = [];
                        for (const el of document.querySelectorAll('button, select, input:not([type="checkbox"]):not([type="radio"]):not([type="hidden"])')) {
                            const st = window.getComputedStyle(el);
                            if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') continue;
                            const r = el.getBoundingClientRect();
                            if (r.width === 0 || r.height === 0) continue;
                            if (r.right > vw + 1) {
                                bad.push((el.innerText || el.getAttribute('aria-label') || el.tagName).trim().slice(0, 24));
                            }
                        }
                        return bad;
                    }"""
                )
                assert not clipped, f"Mobile clipped controls on {skin} at {q}: {clipped}"

        assert not page_errors, f"Unexpected pageerrors: {page_errors}"
        assert not console_errors, f"Unexpected console errors: {console_errors}"
    finally:
        context.close()


def test_admin_legacy_tab_redirects(admin_v2_server: tuple[str, str], chromium_browser):
    base_url, session_token = admin_v2_server
    context = chromium_browser.new_context(viewport=VIEWPORTS["desktop"], locale="zh-CN")
    context.add_cookies(
        [
            {
                "name": "sakamichi_session",
                "value": session_token,
                "url": base_url,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    try:
        page = context.new_page()
        page.set_default_timeout(8000)
        legacy_cases = [
            ("tab=accounts", "账号池管理"),
            ("tab=settings", "全局监控调度与平台开关"),
            ("tab=tasks", "归档任务中心"),
            ("tab=users", "访问与会话策略"),
            ("tab=themes", "外观主题与站点展示"),
            ("tab=ops", "实时日志查看器"),
            ("tab=tools", "服务控制与巡查"),
        ]
        for query, expected_text in legacy_cases:
            page.goto(f"{base_url}/v2/admin?{query}", wait_until="domcontentloaded")
            page.get_by_text(expected_text).first.wait_for(state="visible")
    finally:
        context.close()


@pytest.mark.parametrize("skin", ["sakamichi", "editorial"])
@pytest.mark.parametrize("viewport_name", ["desktop", "mobile"])
def test_admin_revision_pill_is_static_and_zero_layout_shift(
    admin_v2_server: tuple[str, str],
    chromium_browser,
    skin: str,
    viewport_name: str,
):
    base_url, session_token = admin_v2_server
    viewport = VIEWPORTS[viewport_name]
    context = chromium_browser.new_context(
        viewport=viewport,
        color_scheme="light",
        locale="zh-CN",
    )
    context.add_cookies(
        [
            {
                "name": "sakamichi_session",
                "value": session_token,
                "url": base_url,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    page_errors: list[str] = []
    console_errors: list[str] = []
    try:
        page = context.new_page()
        page.set_default_timeout(8000)
        page.set_default_navigation_timeout(12000)
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )

        page.goto(f"{base_url}/v2/admin?skin={skin}", wait_until="domcontentloaded")
        pill = page.locator('[data-testid="admin-rev-pill"]')
        pill.wait_for(state="visible")

        tag_name = pill.evaluate("el => el.tagName")
        assert tag_name == "SPAN"
        pill_text_before = pill.inner_text().strip()
        assert pill_text_before.startswith("rev: ")
        short_hash = pill_text_before.removeprefix("rev:").strip()
        assert 1 <= len(short_hash) <= 8

        title_attr = pill.get_attribute("title") or ""
        full_hash = title_attr.split("：", 1)[-1].strip()
        assert len(full_hash) >= 32
        assert full_hash.startswith(short_hash)

        pill_before = pill.bounding_box()
        assert pill_before is not None

        if skin == "sakamichi":
            hero = page.locator(".sk-ov-hero")
            actions = page.locator(".sk-ov-actions")
            hero_before = hero.bounding_box()
            actions_before = actions.bounding_box()
            assert hero_before is not None and actions_before is not None
        else:
            header = page.locator("div.border-b").first
            header_before = header.bounding_box()
            assert header_before is not None

        pill.click()
        assert page.locator('[data-testid="admin-rev-popover"]').count() == 0

        pill_text_after = pill.inner_text().strip()
        assert pill_text_after == pill_text_before
        pill_after = pill.bounding_box()
        assert pill_after is not None
        assert abs(pill_after["width"] - pill_before["width"]) < 1

        if skin == "sakamichi":
            hero_after = page.locator(".sk-ov-hero").bounding_box()
            actions_after = page.locator(".sk-ov-actions").bounding_box()
            assert hero_after is not None and actions_after is not None
            assert abs(hero_after["height"] - hero_before["height"]) < 1
            assert abs(actions_after["y"] - actions_before["y"]) < 1
        else:
            header_after = page.locator("div.border-b").first.bounding_box()
            assert header_after is not None
            assert abs(header_after["height"] - header_before["height"]) < 1

        no_overflow = page.evaluate(
            "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        )
        assert no_overflow, f"Horizontal overflow on {skin}/{viewport_name}"

        assert not page_errors, f"Unexpected pageerrors: {page_errors}"
        assert not console_errors, f"Unexpected console errors: {console_errors}"
    finally:
        context.close()



def test_sakamichi_archive_hidden_modals_stay_hidden(
    admin_v2_server: tuple[str, str],
    chromium_browser,
):
    base_url, session_token = admin_v2_server
    context = chromium_browser.new_context(viewport=VIEWPORTS["desktop"], locale="zh-CN")
    context.add_cookies(
        [
            {
                "name": "sakamichi_session",
                "value": session_token,
                "url": base_url,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    try:
        page = context.new_page()
        page.set_default_timeout(8000)
        page.goto(f"{base_url}/v2/archive?skin=sakamichi", wait_until="domcontentloaded")
        page.locator(".sakamichi-skin-root").wait_for(state="visible")
        for selector in ("#blogModal", "#calModal", "#searchModal", "#lightbox", "#appToast"):
            assert page.locator(selector).is_visible() is False, f"{selector} should remain hidden"
    finally:
        context.close()


def test_v2_login_has_no_editorial_boot_skeleton_flash(
    admin_v2_server: tuple[str, str],
    chromium_browser,
):
    base_url, _session_token = admin_v2_server
    with urllib.request.urlopen(f"{base_url}/v2/login", timeout=5) as resp:
        raw_html = resp.read().decode("utf-8")

    assert "SAKAMICHI ARCHIVE JOURNAL" not in raw_html
    assert "坂道通信与博客手账" not in raw_html
    assert "boot-bar" not in raw_html

    context = chromium_browser.new_context(viewport=VIEWPORTS["desktop"], locale="zh-CN")
    page_errors: list[str] = []
    console_errors: list[str] = []
    try:
        page = context.new_page()
        page.set_default_timeout(8000)
        page.set_default_navigation_timeout(12000)
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )

        page.goto(f"{base_url}/v2/login", wait_until="domcontentloaded")
        page.locator("#loginUsername").wait_for(state="visible")
        page.locator("#loginPassword").wait_for(state="visible")

        body_text = page.evaluate("() => document.body.innerText")
        assert "SAKAMICHI ARCHIVE JOURNAL" not in body_text
        assert "坂道通信与博客手账" not in body_text
        assert not page_errors, f"Unexpected pageerrors: {page_errors}"
        assert not console_errors, f"Unexpected console errors: {console_errors}"
    finally:
        context.close()


@pytest.mark.parametrize("viewport_name", ["desktop", "mobile"])
def test_admin_channel_sub_filter_picker_and_route_matrix(
    admin_v2_server: tuple[str, str],
    chromium_browser,
    viewport_name: str,
):
    base_url, session_token = admin_v2_server
    viewport = VIEWPORTS[viewport_name]
    context = chromium_browser.new_context(viewport=viewport, locale="zh-CN")
    context.add_cookies(
        [
            {
                "name": "sakamichi_session",
                "value": session_token,
                "url": base_url,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    page_errors: list[str] = []
    console_errors: list[str] = []
    try:
        page = context.new_page()
        page.set_default_timeout(8000)
        page.set_default_navigation_timeout(12000)
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )

        page.goto(f"{base_url}/v2/admin?tab=channels&sub=routes&skin=sakamichi", wait_until="domcontentloaded")
        matrix = page.locator('[data-testid="route-matrix-card"]')
        matrix.wait_for(state="visible")
        assert "OneBot · 测试群" in matrix.inner_text()
        assert "遠藤さくら" in matrix.inner_text()

        for tab_testid, expected_text in (
            ("matrix-tab-blog", "乃木坂46 官方博客"),
            ("matrix-tab-social", "@sakura_demo"),
            ("matrix-tab-message", "遠藤さくら"),
        ):
            page.locator(f'[data-testid="{tab_testid}"]').click()
            matrix.get_by_text(expected_text).first.wait_for(state="visible")
            no_overflow = page.evaluate(
                "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
            )
            assert no_overflow, f"Horizontal overflow on route-matrix {tab_testid}/{viewport_name}"

        page.get_by_role("button", name="订阅规则").first.click()
        modal = page.locator('[data-testid="sub-filter-modal"]')
        modal.wait_for(state="visible")

        modal.locator('[data-testid="member-mode-selected"]').click()
        member_panel = modal.locator('[data-testid="member-picker-panel"]')
        member_panel.wait_for(state="visible")
        member_panel.get_by_text("遠藤さくら").click()

        blog_cb = modal.locator('input[data-subkey="push_blog"]')
        if not blog_cb.is_checked():
            blog_cb.check()
        mode_select = modal.locator('[data-testid="blog-card-mode-select"]')
        mode_select.wait_for(state="visible")
        option_values = mode_select.locator("option").evaluate_all(
            "opts => opts.map(o => o.value)"
        )
        assert option_values == ["", "card_and_images", "card_only", "text_and_images"]

        push_x = modal.locator('input[data-subkey="push_x"]')
        if not push_x.is_checked():
            push_x.check()
        modal.locator('[data-testid="social-mode-selected"]').click()
        social_panel = modal.locator('[data-testid="social-picker-panel"]')
        social_panel.wait_for(state="visible")
        social_panel.get_by_text("@sakura_demo").click()

        modal.locator('[data-testid="sub-filter-apply"]').click()
        modal.wait_for(state="hidden")

        assert "成员：遠藤さくら" in page.locator("body").inner_text()
        assert "社媒：@sakura_demo" in page.locator("body").inner_text()

        assert not page_errors, f"Unexpected pageerrors: {page_errors}"
        assert not console_errors, f"Unexpected console errors: {console_errors}"
    finally:
        context.close()
