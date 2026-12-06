"""tests/test_webui_themes.py — Komari 风格后台主题管理与安全上传单测。"""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import zipfile

from src.webui_modules import theme_handlers


class _FakeHandler:
    def __init__(self):
        self.responses = []
        self.audits = []

    def _send_json(self, data: dict, status: int = 200) -> None:
        self.responses.append((status, data))

    def _audit(self, action: str, target: str = "", details: dict | None = None) -> None:
        self.audits.append((action, target, details))


def _make_zip_b64(files: dict[str, str | bytes]) -> str:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content.encode("utf-8") if isinstance(content, str) else content)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def test_builtin_themes_list_and_legacy_fallback(tmp_path: Path, monkeypatch):
    themes_dir = tmp_path / "themes"
    monkeypatch.setattr(theme_handlers, "THEMES_DIR", themes_dir)
    h = _FakeHandler()
    theme_handlers.handle_themes_get(h)
    status, data = h.responses[-1]
    assert status == 200
    assert data["active_theme"] == "editorial"
    assert {t["id"] for t in data["themes"]} == {"editorial", "sakamichi"}

    # Legacy active.json pointing to a removed builtin skin silently falls back to editorial
    themes_dir.mkdir(parents=True, exist_ok=True)
    (themes_dir / "active.json").write_text(json.dumps({"active_theme": "cinema"}), encoding="utf-8")
    assert theme_handlers.get_active_theme_id() == "editorial"

    # Activating editorial explicitly succeeds
    theme_handlers.handle_theme_activate(h, {"theme_id": "editorial"})
    status, data = h.responses[-1]
    assert status == 200
    assert data["active_theme"] == "editorial"


def test_upload_activate_and_delete_custom_theme(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(theme_handlers, "THEMES_DIR", tmp_path / "themes")
    h = _FakeHandler()

    valid_zip = _make_zip_b64({
        "sakamichi-theme.json": json.dumps({
            "id": "hinata-sky",
            "name": "日向天蓝限定",
            "author": "Ohisama",
            "version": "v1.0.0",
            "base_skin": "editorial",
            "tokens_css": "tokens.css",
        }),
        "tokens.css": 'html[data-custom-theme="hinata-sky"] { --skin-accent: #0ea5e9; }',
    })
    theme_handlers.handle_theme_upload(h, {"zip_base64": valid_zip})
    status, data = h.responses[-1]
    assert status == 200
    assert data["installed"]["id"] == "hinata-sky"
    assert any(t["id"] == "hinata-sky" and not t["builtin"] for t in data["themes"])

    # Activate custom theme
    theme_handlers.handle_theme_activate(h, {"theme_id": "hinata-sky"})
    assert theme_handlers.get_active_theme_id() == "hinata-sky"

    # Deleting active custom theme falls back safely to editorial
    theme_handlers.handle_theme_delete(h, "hinata-sky")
    status, data = h.responses[-1]
    assert status == 200
    assert data["active_theme"] == "editorial"
    assert not any(t["id"] == "hinata-sky" for t in data["themes"])


def test_upload_rejects_zip_slip_builtin_override_and_bad_extensions(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(theme_handlers, "THEMES_DIR", tmp_path / "themes")
    h = _FakeHandler()

    # 1. Zip Slip traversal
    bad_slip = _make_zip_b64({
        "../evil.css": "body {}",
        "sakamichi-theme.json": json.dumps({"id": "evil", "name": "Evil"}),
    })
    theme_handlers.handle_theme_upload(h, {"zip_base64": bad_slip})
    assert h.responses[-1][0] == 400
    assert "非法路径" in h.responses[-1][1]["errors"][0]

    # 2. Disallowed executable file
    bad_ext = _make_zip_b64({
        "sakamichi-theme.json": json.dumps({"id": "badext", "name": "BadExt"}),
        "run.py": "print(1)",
    })
    theme_handlers.handle_theme_upload(h, {"zip_base64": bad_ext})
    assert h.responses[-1][0] == 400
    assert "不允许的文件类型" in h.responses[-1][1]["errors"][0]

    # 3. Builtin ID collision & delete protection
    bad_id = _make_zip_b64({
        "sakamichi-theme.json": json.dumps({"id": "editorial", "name": "Override"}),
    })
    theme_handlers.handle_theme_upload(h, {"zip_base64": bad_id})
    assert h.responses[-1][0] == 400
    assert "冲突" in h.responses[-1][1]["errors"][0]

    theme_handlers.handle_theme_delete(h, "editorial")
    assert h.responses[-1][0] == 400
    assert "不能删除内置" in h.responses[-1][1]["errors"][0]


def test_default_frontend_mode_switch_and_persistence(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(theme_handlers, "THEMES_DIR", tmp_path / "themes")
    monkeypatch.delenv("WEBUI_FRONTEND", raising=False)
    h = _FakeHandler()

    assert theme_handlers.get_default_frontend() == "v2"

    # Switch to legacy
    theme_handlers.handle_frontend_mode_set(h, {"mode": "legacy"})
    status, data = h.responses[-1]
    assert status == 200
    assert data["default_frontend"] == "legacy"
    assert theme_handlers.get_default_frontend() == "legacy"

    # Reject invalid mode
    theme_handlers.handle_frontend_mode_set(h, {"mode": "v3"})
    assert h.responses[-1][0] == 400

    # Switch back to v2
    theme_handlers.handle_frontend_mode_set(h, {"mode": "v2"})
    assert h.responses[-1][0] == 200
    assert theme_handlers.get_default_frontend() == "v2"


def test_starter_zip_download_and_upload_roundtrip(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(theme_handlers, "THEMES_DIR", tmp_path / "themes")
    h = _FakeHandler()

    raw_zip = theme_handlers.build_starter_theme_zip()
    assert len(raw_zip) > 200

    b64 = base64.b64encode(raw_zip).decode("ascii")
    theme_handlers.handle_theme_upload(h, {"zip_base64": b64})
    status, data = h.responses[-1]
    assert status == 200
    assert data["installed"]["id"] == "sakura-journal-starter"
    starter = next(t for t in data["themes"] if t["id"] == "sakura-journal-starter")
    assert starter["tokens_url"].endswith("/tokens.css")
    assert starter["preview_url"].endswith("/preview.svg")
    assert len(starter["settings_schema"]) >= 2


def test_theme_settings_save_validate_and_reset(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(theme_handlers, "THEMES_DIR", tmp_path / "themes")
    h = _FakeHandler()

    # Save valid settings for builtin editorial theme
    theme_handlers.handle_theme_settings_set(
        h,
        {
            "theme_id": "editorial",
            "values": {"accent": "#d4749c", "radius": "6px"},
        },
    )
    status, data = h.responses[-1]
    assert status == 200
    ed = next(t for t in data["themes"] if t["id"] == "editorial")
    assert ed["settings_values"] == {"accent": "#d4749c", "radius": "6px"}

    # Reject invalid color
    theme_handlers.handle_theme_settings_set(
        h,
        {"theme_id": "editorial", "values": {"accent": "not-a-color"}},
    )
    assert h.responses[-1][0] == 400

    # Reject CSS injection attempt
    theme_handlers.handle_theme_settings_set(
        h,
        {"theme_id": "editorial", "values": {"accent": "#fff; body { display: none }"}},
    )
    assert h.responses[-1][0] == 400

    # Reset restores empty override
    theme_handlers.handle_theme_settings_set(h, {"theme_id": "editorial", "reset": True})
    status, data = h.responses[-1]
    assert status == 200
    ed = next(t for t in data["themes"] if t["id"] == "editorial")
    assert ed["settings_values"] == {}


def test_blog_card_style_default_switch_and_validation(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(theme_handlers, "THEMES_DIR", tmp_path / "themes")
    monkeypatch.delenv("BLOG_CARD_STYLE", raising=False)
    h = _FakeHandler()

    # Default is light editorial
    assert theme_handlers.get_blog_card_style() == "editorial"
    assert theme_handlers.list_all_themes()["blog_card_style"] == "editorial"

    # Switch to editorial-dark
    theme_handlers.handle_blog_card_style_set(h, {"style": "editorial-dark"})
    status, data = h.responses[-1]
    assert status == 200
    assert data["blog_card_style"] == "editorial-dark"
    assert theme_handlers.get_blog_card_style() == "editorial-dark"

    # Reject unknown style
    theme_handlers.handle_blog_card_style_set(h, {"style": "neon"})
    assert h.responses[-1][0] == 400

    # Switch back to editorial
    theme_handlers.handle_blog_card_style_set(h, {"style": "editorial"})
    assert h.responses[-1][0] == 200
    assert theme_handlers.get_blog_card_style() == "editorial"

    # Set & clear custom blog card footer URL
    theme_handlers.handle_blog_card_style_set(h, {"footer": "https://zakapush.220206.xyz"})
    assert h.responses[-1][0] == 200
    assert h.responses[-1][1]["blog_card_footer"] == "https://zakapush.220206.xyz"
    assert theme_handlers.get_blog_card_footer() == "https://zakapush.220206.xyz"

    theme_handlers.handle_blog_card_style_set(h, {"footer": ""})
    assert h.responses[-1][0] == 200
    assert theme_handlers.get_blog_card_footer() == ""


def test_spa_theme_upload_resolve_and_index_injection(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(theme_handlers, "THEMES_DIR", tmp_path / "themes")
    h = _FakeHandler()

    # Reject SPA zip missing index.html
    missing_entry = _make_zip_b64({
        "sakamichi-theme.json": json.dumps({
            "id": "broken-spa",
            "name": "Broken SPA",
            "type": "spa",
            "entry": "index.html",
        }),
    })
    theme_handlers.handle_theme_upload(h, {"zip_base64": missing_entry})
    assert h.responses[-1][0] == 400
    assert "缺少入口文件" in h.responses[-1][1]["errors"][0]

    # Upload valid SPA zip
    valid_spa = _make_zip_b64({
        "sakamichi-theme.json": json.dumps({
            "id": "time-spa",
            "name": "时光归档 SPA",
            "type": "spa",
            "entry": "index.html",
            "settings": [
                {"key": "accent", "label": "强调色", "type": "color", "default": "#5f4389"},
            ],
        }),
        "index.html": "<!doctype html><html><head><title>Time</title></head><body><div id='app'></div></body></html>",
    })
    theme_handlers.handle_theme_upload(h, {"zip_base64": valid_spa})
    status, data = h.responses[-1]
    assert status == 200
    assert data["installed"]["type"] == "spa"

    # Preview resolves SPA entry even before activation
    assert theme_handlers.resolve_spa_theme_entry() is None
    preview_res = theme_handlers.resolve_spa_theme_entry(preview_theme_id="time-spa")
    assert preview_res is not None
    tid, entry_path = preview_res
    assert tid == "time-spa" and entry_path.name == "index.html"

    # Activate SPA theme and verify serve_spa_theme_index injects <base> & window.__SAKAMICHI_THEME__
    theme_handlers.handle_theme_activate(h, {"theme_id": "time-spa"})
    active_res = theme_handlers.resolve_spa_theme_entry()
    assert active_res is not None

    class _StreamHandler:
        command = "GET"
        def __init__(self):
            self.status = 0
            self.headers = {}
            self.wfile = io.BytesIO()
        def send_response(self, code):
            self.status = code
        def send_header(self, k, v):
            self.headers[k] = v
        def end_headers(self):
            pass

    sh = _StreamHandler()
    theme_handlers.serve_spa_theme_index(sh, tid, entry_path, preview=True)
    assert sh.status == 200
    html_out = sh.wfile.getvalue().decode("utf-8")
    assert '<base href="/v2/themes/time-spa/">' in html_out
    assert "window.__SAKAMICHI_THEME__=" in html_out
    assert '"accent": "#5f4389"' in html_out


def test_spa_guide_markdown_endpoint():
    class _StreamHandler:
        command = "GET"

        def __init__(self):
            self.status = 0
            self.headers = {}
            self.wfile = io.BytesIO()

        def send_response(self, code):
            self.status = code

        def send_header(self, k, v):
            self.headers[k] = v

        def end_headers(self):
            pass

    sh = _StreamHandler()
    theme_handlers.handle_theme_spa_guide(sh)
    assert sh.status == 200
    assert sh.headers.get("Content-Type", "").startswith("text/markdown")
    assert "sakamichi-spa-theme-guidelines.md" in sh.headers.get("Content-Disposition", "")
    md = sh.wfile.getvalue().decode("utf-8")
    assert "window.__SAKAMICHI_THEME__" in md
    assert "/api/archive/home" in md
    assert "thumb_url" in md
