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
    assert {t["id"] for t in data["themes"]} == {"editorial"}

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
