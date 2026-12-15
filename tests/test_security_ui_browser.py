"""Browser E2E & responsive layout tests for Vue 3 AdminSecurityPanel (/v2/admin?tab=security)."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import time

import pytest

from src import auth, webui
import src.config.config as cfg
from src.security import reload_security_config
from src.security import store as sec_store
from src.security.limiter import get_enforcer, reset_enforcer_for_tests
from src.webui_modules import config_service, theme_handlers

pytestmark = pytest.mark.browser

VIEWPORTS = {
    "desktop": {"width": 1440, "height": 900},
    "mobile": {"width": 390, "height": 844},
}


@pytest.fixture
def security_v2_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Start an isolated FastAPI WebUI server with seeded security analytics, rules, and bans."""
    cfg_path = tmp_path / "config.json"
    env_path = tmp_path / ".env"
    themes_dir = tmp_path / "themes"
    themes_dir.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps(
            {
                "accounts": {},
                "monitor": [],
                "web_admin": {"enabled": True, "host": "127.0.0.1", "port": 0},
                "auth": {"archive_public": False, "session_hours": 12},
                "security": {
                    "enabled": True,
                    "analytics_enabled": True,
                    "ip_resolution": {
                        "header_mode": "auto",
                        "trusted_proxies": ["127.0.0.0/8", "::1/128"],
                        "trusted_hops": 1,
                        "proxy_secret_header": "X-Proxy-Secret",
                        "trust_cf_header": False,
                    },
                },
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
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.setattr(cfg, "SECURITY", json.loads(cfg_path.read_text(encoding="utf-8"))["security"])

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

    # Seed realistic security analytics, rule, and auto-ban
    store = sec_store.get_store()
    now = time.time()
    today_key = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
    hour_key = datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:00")
    store.write_access_batch(
        events=[
            {
                "ts": now - 120,
                "ip": "203.0.113.50",
                "actor": "sakura_admin",
                "role": "admin",
                "method": "GET",
                "path_group": "/api/archive/blogs",
                "raw_path": "/api/archive/blogs?member=遠藤さくら",
                "module": "blogs",
                "member_name": "遠藤さくら",
                "status": 200,
                "latency_ms": 14.2,
                "bytes_sent": 4096,
                "ua_family": "Chrome",
                "device_type": "desktop",
                "request_id": "seed-1",
                "blocked_reason": "",
            },
            {
                "ts": now - 60,
                "ip": "198.51.100.77",
                "actor": "",
                "role": "",
                "method": "GET",
                "path_group": "/.env",
                "raw_path": "/.env",
                "module": "other",
                "member_name": "",
                "status": 403,
                "latency_ms": 1.1,
                "bytes_sent": 64,
                "ua_family": "curl",
                "device_type": "bot",
                "request_id": "seed-2",
                "blocked_reason": "auto_ban",
            },
        ],
        agg_deltas=[
            {
                "ts": now - 120,
                "date_key": today_key,
                "hour_key": hour_key,
                "ip": "203.0.113.50",
                "pv": 15,
                "bytes_sent": 4096,
                "latency_sum_ms": 14.2,
                "latency_count": 1,
                "module": "blogs",
                "member_name": "遠藤さくら",
                "module_hits": 15,
            },
            {
                "ts": now - 60,
                "date_key": today_key,
                "hour_key": hour_key,
                "ip": "198.51.100.77",
                "pv": 0,
                "blocked_count": 4,
                "error_4xx": 4,
                "bytes_sent": 64,
            },
        ],
        detail_days=30,
        max_detail_rows=1000,
    )
    store.add_rule("203.0.113.0/24", "allow", note="trusted office", created_by="sakura_admin")
    store.upsert_auto_ban("198.51.100.77", "probe_404", now, now + 1800, "/.env", "curl/8.5")
    get_enforcer().reload_rules()

    server = webui.start_webui(host="127.0.0.1", port=0)
    assert server is not None
    port = server.server_address[1]
    try:
        yield f"http://127.0.0.1:{port}"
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


@pytest.mark.parametrize(
    "viewport_name,color_scheme",
    [
        ("desktop", "light"),
        ("desktop", "dark"),
        ("mobile", "light"),
        ("mobile", "dark"),
    ],
)
def test_admin_security_panel_browser_flows_and_responsive_layout(
    security_v2_server: str,
    chromium_browser,
    viewport_name: str,
    color_scheme: str,
):
    context = chromium_browser.new_context(
        viewport=VIEWPORTS[viewport_name],
        color_scheme=color_scheme,
        locale="zh-CN",
    )
    context.add_init_script(
        f"localStorage.setItem('sakamichi_v2_color_scheme', {json.dumps(color_scheme)});"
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

        page.goto(f"{security_v2_server}/v2/admin?tab=security", wait_until="domcontentloaded")
        page.locator("[data-testid='security-panel']").wait_for(state="visible")
        page.locator("[data-testid='security-trend-svg']").wait_for(state="visible")

        # Verify denoised KPI & seeded content visible on overview (default: exclude_admin & exclude_private)
        body_text = page.locator("[data-testid='security-panel']").inner_text()
        assert "遠藤さくら" in body_text
        assert "203.0.113.50" in body_text
        assert page.locator("[data-testid='security-trend-svg'] polyline").count() >= 2

        # On 1440px desktop, trend chart SVG must expand across the wide container
        if viewport_name == "desktop":
            svg_width = page.evaluate(
                "() => document.querySelector(\"[data-testid='security-trend-svg']\").getBoundingClientRect().width"
            )
            assert svg_width >= 900, f"Expected wide-screen SVG chart >= 900px, got {svg_width}"

        # Switching to 全部请求 + including private IPs shows pre-aggregated PV=15
        page.locator("button[data-scope='all']").click()
        page.locator("button[data-test='toggle-exclude-private']").click()
        page.locator("[data-testid='security-overview-view']").get_by_text("15").first.wait_for(state="visible")
        # Restore denoised defaults for remaining checks
        page.locator("button[data-scope='exclude_admin']").click()
        page.locator("button[data-test='toggle-exclude-private']").click()

        # Verify no horizontal overflow on overview
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        )
        assert overflow, f"Horizontal overflow on overview ({viewport_name}/{color_scheme})"

        # Drill-down from overview IP -> switches to visitors with IP filter pre-filled
        page.locator("button[data-drill-ip='203.0.113.50']").click()
        visitors_view = page.locator("[data-testid='security-visitors-view']")
        visitors_view.wait_for(state="visible")
        assert page.locator("input[data-test='visitors-filter-ip']").input_value() == "203.0.113.50"
        # Reset visitor filters to see 198.51.100.77
        visitors_view.get_by_role("button", name="重置").click()
        visitors_view.get_by_text("198.51.100.77").first.wait_for(state="visible")
        assert page.evaluate(
            "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        ), f"Horizontal overflow on visitors ({viewport_name}/{color_scheme})"

        # Quick-ban button opens confirmation modal instead of immediately banning
        if viewport_name == "desktop" and color_scheme == "light":
            page.locator("button[data-quick-block='198.51.100.77']").click()
            modal = page.locator("[data-testid='quick-rule-confirm-modal']")
            modal.wait_for(state="visible")
            modal.get_by_role("button", name="取消").click()
            modal.wait_for(state="hidden")

        page.locator("button[data-subtab='rules']").click()
        rules_view = page.locator("[data-testid='security-rules-view']")
        rules_view.wait_for(state="visible")
        rules_view.get_by_text("203.0.113.0/24").first.wait_for(state="visible")
        rules_view.get_by_text("198.51.100.77").first.wait_for(state="visible")
        assert page.evaluate(
            "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        ), f"Horizontal overflow on rules ({viewport_name}/{color_scheme})"

        page.locator("button[data-subtab='diagnostic']").click()
        diag_view = page.locator("[data-testid='security-diagnostic-view']")
        diag_view.wait_for(state="visible")
        diag_view.get_by_text("127.0.0.1").first.wait_for(state="visible")
        assert page.evaluate(
            "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        ), f"Horizontal overflow on diagnostic ({viewport_name}/{color_scheme})"

        page.locator("button[data-subtab='overview']").click()
        page.locator("[data-testid='security-trend-svg']").wait_for(state="visible")

        assert not page_errors, f"Unexpected pageerrors: {page_errors}"
        assert not console_errors, f"Unexpected console errors: {console_errors}"
    finally:
        context.close()


def test_admin_security_panel_editorial_skin_and_interactions(
    security_v2_server: str,
    chromium_browser,
):
    context = chromium_browser.new_context(
        viewport=VIEWPORTS["mobile"],
        color_scheme="light",
        locale="zh-CN",
    )
    context.add_init_script("localStorage.setItem('sakamichi_v2_color_scheme', 'light');")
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

        page.goto(f"{security_v2_server}/v2/admin?tab=security&skin=editorial", wait_until="domcontentloaded")
        page.locator("[data-testid='security-panel']").wait_for(state="visible")
        page.locator("[data-testid='security-trend-svg']").wait_for(state="visible")
        assert page.evaluate(
            "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        ), "Horizontal overflow on editorial mobile overview"

        # Rules tab: add rule + release ban
        page.locator("button[data-subtab='rules']").click()
        rules_view = page.locator("[data-testid='security-rules-view']")
        rules_view.wait_for(state="visible")
        rules_view.get_by_text("198.51.100.77").first.wait_for(state="visible")

        page.locator("button[data-release-ban='198.51.100.77']").click()
        rules_view.get_by_text("当前无生效中的自动封禁 IP").wait_for(state="visible")

        page.locator("input[data-test='rule-cidr-input']").fill("198.51.100.88")
        page.locator("button[data-test='rule-submit-btn']").click()
        rules_view.get_by_text("198.51.100.88").first.wait_for(state="visible")

        # Diagnostic tab: policy change triggers AdminSaveBar
        page.locator("button[data-subtab='diagnostic']").click()
        diag_view = page.locator("[data-testid='security-diagnostic-view']")
        diag_view.wait_for(state="visible")
        page.locator("select[data-test='sec-header-mode']").select_option("x_real_ip")
        page.get_by_text("存在未保存的配置改动").wait_for(state="visible")

        assert not page_errors, f"Unexpected pageerrors: {page_errors}"
        assert not console_errors, f"Unexpected console errors: {console_errors}"
    finally:
        context.close()
