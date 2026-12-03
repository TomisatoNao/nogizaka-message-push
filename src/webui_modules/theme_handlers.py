"""src/webui_modules/theme_handlers.py — Komari 风格后台主题管理与安全主题包上传。

支持：
- 内置唯一官方主题（editorial · 日系纸媒杂志），只读不可删除；
- 管理员上传符合 ``sakamichi-theme.json`` 规范的 ``.zip`` 主题包（防 Zip Slip、防 Zip Bomb、白名单扩展名）；
- 管理员切换全站生效主题（持久化至 ``data/themes/active.json``，历史失效主题自动静默回退至 ``editorial``）；
- 删除自定义主题（若正处于启用态则自动回退至 ``editorial``）；
- 托管自定义主题静态资产（``/v2/themes/<id>/*``）。
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any
import zipfile

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
THEMES_DIR = _PROJECT_ROOT / "data" / "themes"

_THEME_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,40}$")
_MAX_ZIP_BYTES = 10 * 1024 * 1024       # 10 MB 压缩包上限
_MAX_UNZIP_BYTES = 25 * 1024 * 1024     # 25 MB 解压总大小上限
_MAX_ZIP_FILES = 500
_ALLOWED_EXTS = {
    ".html", ".js", ".css", ".svg", ".png", ".jpg", ".jpeg", ".webp",
    ".woff", ".woff2", ".json", ".txt", ".md",
}
_EXT_MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}

BUILTIN_THEMES: list[dict[str, Any]] = [
    {
        "id": "editorial",
        "name": "日系纸媒杂志",
        "author": "Sakamichi Official",
        "version": "v2.0.0",
        "description": "无圆角墨线、衬线刊头与大留白双栏阅读体验。",
        "type": "builtin",
        "builtin": True,
        "preview_gradient": "linear-gradient(135deg, #f9f7f2 0%, #e7e2d8 55%, #6d4c7d 100%)",
    },
]
_BUILTIN_IDS = {t["id"] for t in BUILTIN_THEMES}


def _active_file() -> Path:
    return THEMES_DIR / "active.json"


def _read_active_state() -> dict[str, Any]:
    p = _active_file()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _write_active_state(patch: dict[str, Any]) -> None:
    THEMES_DIR.mkdir(parents=True, exist_ok=True)
    merged = {**_read_active_state(), **patch}
    tmp = THEMES_DIR / f"active.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, _active_file())


def get_active_theme_id() -> str:
    tid = str(_read_active_state().get("active_theme") or "").strip()
    if tid and _theme_exists(tid):
        return tid
    return "editorial"


def get_default_frontend() -> str:
    """返回全站默认前端版本（'v2' 或 'legacy'），优先读取后台持久化配置，未设置时默认启用 V2（可用 WEBUI_FRONTEND=legacy 回退）。"""
    saved = str(_read_active_state().get("default_frontend") or "").strip().lower()
    if saved in {"legacy", "v2"}:
        return saved
    env_val = os.environ.get("WEBUI_FRONTEND", "v2").strip().lower()
    return "legacy" if env_val in {"legacy", "v1"} else "v2"


def _save_active_theme_id(theme_id: str) -> None:
    _write_active_state({"active_theme": theme_id})


def _save_default_frontend(mode: str) -> None:
    _write_active_state({"default_frontend": mode})


def _load_custom_themes() -> list[dict[str, Any]]:
    if not THEMES_DIR.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for entry in sorted(THEMES_DIR.iterdir()):
        if not entry.is_dir():
            continue
        manifest_path = entry / "sakamichi-theme.json"
        if not manifest_path.is_file():
            continue
        try:
            meta = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        tid = str(meta.get("id") or entry.name).strip()
        if not _THEME_ID_RE.match(tid) or tid in _BUILTIN_IDS:
            continue
        preview = str(meta.get("preview") or "").lstrip("/")
        tokens_css = str(meta.get("tokens_css") or "tokens.css").lstrip("/")
        raw_base = str(meta.get("base_skin") or "editorial").strip()
        base_skin = raw_base if raw_base in _BUILTIN_IDS else "editorial"
        items.append({
            "id": tid,
            "name": str(meta.get("name") or tid),
            "author": str(meta.get("author") or "Community"),
            "version": str(meta.get("version") or "v1.0.0"),
            "description": str(meta.get("description") or ""),
            "type": str(meta.get("type") or "tokens"),
            "base_skin": base_skin,
            "builtin": False,
            "preview_url": f"/v2/themes/{tid}/{preview}" if preview and (entry / preview).is_file() else "",
            "tokens_url": f"/v2/themes/{tid}/{tokens_css}" if (entry / tokens_css).is_file() else "",
        })
    return items


def _theme_exists(theme_id: str) -> bool:
    if theme_id in _BUILTIN_IDS:
        return True
    return any(t["id"] == theme_id for t in _load_custom_themes())


def list_all_themes() -> dict[str, Any]:
    active_id = get_active_theme_id()
    all_items = [*BUILTIN_THEMES, *_load_custom_themes()]
    active_obj = next((t for t in all_items if t["id"] == active_id), BUILTIN_THEMES[0])
    return {
        "ok": True,
        "active_theme": active_id,
        "default_frontend": get_default_frontend(),
        "active": active_obj,
        "themes": all_items,
    }


def handle_themes_get(handler: Any) -> None:
    """GET /api/themes — 返回全站当前主题、默认前端版本与所有已安装主题列表。"""
    handler._send_json(list_all_themes(), 200)


def handle_theme_activate(handler: Any, body: dict[str, Any]) -> None:
    """POST /api/themes/activate — 管理员切换全站生效主题。"""
    theme_id = str(body.get("theme_id") or "").strip()
    if not _THEME_ID_RE.match(theme_id) or not _theme_exists(theme_id):
        handler._send_json({"ok": False, "errors": [f"未找到主题: {theme_id!r}"]}, 404)
        return
    _save_active_theme_id(theme_id)
    if hasattr(handler, "_audit"):
        handler._audit("themes.activate", target=theme_id, details={"theme_id": theme_id})
    handler._send_json(list_all_themes(), 200)


def handle_frontend_mode_set(handler: Any, body: dict[str, Any]) -> None:
    """POST /api/themes/frontend — 管理员切换全站默认入口路由（legacy=V1 / v2=V2）。"""
    mode = str(body.get("mode") or "").strip().lower()
    if mode not in {"legacy", "v2"}:
        handler._send_json({"ok": False, "errors": ["mode 必须为 'legacy' 或 'v2'"]}, 400)
        return
    _save_default_frontend(mode)
    if hasattr(handler, "_audit"):
        handler._audit("themes.frontend", target=mode, details={"default_frontend": mode})
    handler._send_json(list_all_themes(), 200)


def _validate_and_extract_theme_zip(zip_bytes: bytes) -> dict[str, Any]:
    if len(zip_bytes) > _MAX_ZIP_BYTES:
        raise ValueError(f"主题包体积超过上限（最大 {_MAX_ZIP_BYTES // (1024 * 1024)} MB）")
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("上传文件不是有效的 ZIP 压缩包") from exc

    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if not infos:
            raise ValueError("主题包为空")
        if len(infos) > _MAX_ZIP_FILES:
            raise ValueError(f"主题包文件数量超过上限（最多 {_MAX_ZIP_FILES} 个）")

        total_size = 0
        normalized_entries: list[tuple[zipfile.ZipInfo, Path]] = []

        # 支持顶层单文件夹包裹（如 my-theme/sakamichi-theme.json）
        top_segments = {Path(i.filename).parts[0] for i in infos if Path(i.filename).parts}
        strip_prefix = len(top_segments) == 1 and any(
            len(Path(i.filename).parts) == 2 and Path(i.filename).parts[1] == "sakamichi-theme.json"
            for i in infos
        )

        for info in infos:
            raw_parts = Path(info.filename).parts
            if strip_prefix and len(raw_parts) > 1:
                raw_parts = raw_parts[1:]
            rel = Path(*raw_parts)
            if rel.is_absolute() or ".." in rel.parts or any(p.startswith("~") for p in rel.parts):
                raise ValueError(f"检测到非法路径（禁止目录穿越）: {info.filename}")
            ext = rel.suffix.lower()
            if ext not in _ALLOWED_EXTS:
                raise ValueError(f"不允许的文件类型: {rel.as_posix()}")
            total_size += info.file_size
            if total_size > _MAX_UNZIP_BYTES:
                raise ValueError(f"主题包解压总大小超过上限（最大 {_MAX_UNZIP_BYTES // (1024 * 1024)} MB）")
            normalized_entries.append((info, rel))

        manifest_entry = next((e for e in normalized_entries if e[1].as_posix() == "sakamichi-theme.json"), None)
        if manifest_entry is None:
            raise ValueError("缺少必需的清单文件 sakamichi-theme.json")

        try:
            manifest = json.loads(zf.read(manifest_entry[0]).decode("utf-8"))
        except Exception as exc:
            raise ValueError("sakamichi-theme.json 解析失败，必须是合法 UTF-8 JSON") from exc

        if not isinstance(manifest, dict):
            raise ValueError("sakamichi-theme.json 根节点必须是 JSON 对象")

        theme_id = str(manifest.get("id") or "").strip()
        theme_name = str(manifest.get("name") or "").strip()
        if not _THEME_ID_RE.match(theme_id):
            raise ValueError("主题 id 必须为 2-41 位小写字母、数字、连字符或下划线")
        if theme_id in _BUILTIN_IDS:
            raise ValueError(f"主题 id {theme_id!r} 与内置官方主题冲突，请更换名称")
        if not theme_name:
            raise ValueError("sakamichi-theme.json 缺少 name 字段")
        base_skin = str(manifest.get("base_skin") or "editorial").strip()
        if base_skin not in _BUILTIN_IDS:
            raise ValueError(f"base_skin 必须为 {sorted(_BUILTIN_IDS)} 之一")

        THEMES_DIR.mkdir(parents=True, exist_ok=True)
        target_dir = (THEMES_DIR / theme_id).resolve()
        target_dir.relative_to(THEMES_DIR.resolve())

        staging = THEMES_DIR / f".staging-{theme_id}-{os.getpid()}"
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True, exist_ok=True)
        try:
            for info, rel in normalized_entries:
                out_path = (staging / rel).resolve()
                out_path.relative_to(staging.resolve())
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(zf.read(info))
            if target_dir.exists():
                shutil.rmtree(target_dir)
            os.replace(staging, target_dir)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise

        return {
            "id": theme_id,
            "name": theme_name,
            "author": str(manifest.get("author") or "Community"),
            "version": str(manifest.get("version") or "v1.0.0"),
            "base_skin": base_skin,
        }


def handle_theme_upload(handler: Any, body: dict[str, Any]) -> None:
    """POST /api/themes/upload — 管理员上传 base64 编码的 .zip 主题包。"""
    b64 = body.get("zip_base64")
    if not isinstance(b64, str) or not b64.strip():
        handler._send_json({"ok": False, "errors": ["缺少 zip_base64 主题包内容"]}, 400)
        return
    try:
        raw = base64.b64decode(b64, validate=True)
    except Exception:
        handler._send_json({"ok": False, "errors": ["zip_base64 编码无效"]}, 400)
        return

    try:
        installed = _validate_and_extract_theme_zip(raw)
    except ValueError as exc:
        handler._send_json({"ok": False, "errors": [str(exc)]}, 400)
        return
    except Exception as exc:
        handler._send_json({"ok": False, "errors": [f"安装主题失败: {type(exc).__name__}"]}, 500)
        return

    if hasattr(handler, "_audit"):
        handler._audit("themes.upload", target=installed["id"], details=installed)
    handler._send_json({"installed": installed, **list_all_themes()}, 200)


def handle_theme_delete(handler: Any, theme_id: str) -> None:
    """DELETE /api/themes/<id> — 管理员卸载自定义主题。"""
    tid = theme_id.strip().strip("/")
    if tid in _BUILTIN_IDS:
        handler._send_json({"ok": False, "errors": ["不能删除内置官方主题"]}, 400)
        return
    if not _THEME_ID_RE.match(tid):
        handler._send_json({"ok": False, "errors": ["非法的主题 id"]}, 400)
        return
    target = (THEMES_DIR / tid).resolve()
    try:
        target.relative_to(THEMES_DIR.resolve())
    except ValueError:
        handler._send_json({"ok": False, "errors": ["非法路径"]}, 400)
        return
    if not target.is_dir():
        handler._send_json({"ok": False, "errors": ["主题不存在"]}, 404)
        return

    shutil.rmtree(target)
    if get_active_theme_id() == tid:
        _save_active_theme_id("editorial")
    if hasattr(handler, "_audit"):
        handler._audit("themes.delete", target=tid, details={"theme_id": tid})
    handler._send_json(list_all_themes(), 200)


def serve_custom_theme_asset(handler: Any, sub_path: str) -> None:
    """托管 /v2/themes/<id>/<file> 自定义主题静态资源。"""
    parts = [p for p in sub_path.lstrip("/").split("/") if p]
    if len(parts) < 2:
        handler._send_404()
        return
    tid = parts[0]
    rel = Path(*parts[1:])
    if not _THEME_ID_RE.match(tid) or ".." in rel.parts or rel.is_absolute():
        handler._send_404()
        return
    theme_root = (THEMES_DIR / tid).resolve()
    candidate = (theme_root / rel).resolve()
    try:
        candidate.relative_to(theme_root)
    except ValueError:
        handler._send_404()
        return
    if not candidate.is_file():
        handler._send_404()
        return
    mime = _EXT_MIME.get(candidate.suffix.lower())
    if not mime:
        handler._send_404()
        return
    body = candidate.read_bytes()
    etag = f'"{hashlib.md5(body).hexdigest()}"'
    handler.send_response(200)
    handler.send_header("Content-Type", mime)
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("ETag", etag)
    handler.end_headers()
    if getattr(handler, "command", "") != "HEAD":
        handler.wfile.write(body)
