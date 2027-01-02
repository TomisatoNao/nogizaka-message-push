"""src/webui_modules/theme_handlers.py — Komari 风格后台主题管理与安全主题包上传。

支持：
- 内置唯一官方主题（sakamichi · 坂道时光归档），只读不可删除；
- 管理员上传符合 ``sakamichi-theme.json`` 规范的 ``.zip`` 主题包（防 Zip Slip、防 Zip Bomb、白名单扩展名）；
- 管理员切换全站生效主题（持久化至 ``data/themes/active.json``，历史失效主题自动静默回退至 ``sakamichi``）；
- 删除自定义主题（若正处于启用态则自动回退至 ``sakamichi``）；
- 托管自定义主题静态资产（``/themes/<id>/*``）。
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
import threading
from typing import Any
import uuid
import zipfile

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
THEMES_DIR = _PROJECT_ROOT / "data" / "themes"
_THEME_IO_LOCK = threading.RLock()
_MAX_MANIFEST_BYTES = 256 * 1024
_STREAM_CHUNK_BYTES = 64 * 1024

_THEME_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,40}$")
_SETTING_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
_CSS_VAR_RE = re.compile(r"^--[a-z0-9][a-z0-9-]{1,50}$")
_COLOR_VALUE_RE = re.compile(
    r"^(#[0-9a-fA-F]{3,8}|rgba?\([0-9.,%\s/]+\)|hsla?\([0-9.,%\s/deg]+\))$"
)
_UNSAFE_CSS_RE = re.compile(r"[;{}<>]|expression\s*\(|javascript:|@import", re.IGNORECASE)
_ALLOWED_SETTING_TYPES = {"color", "text", "number", "select"}
_ALLOWED_BLOG_CARD_STYLES = {"editorial", "editorial-dark", "classic"}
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
        "id": "sakamichi",
        "name": "坂道时光归档",
        "author": "Sakamichi Official",
        "version": "v2.0.0",
        "description": "单行玻璃顶栏、柔和圆角卡片与三坂归档统一体验（归档/后台/登录/404）。",
        "type": "builtin",
        "builtin": True,
        "preview_gradient": "linear-gradient(135deg, #f6f6fb 0%, #eb729f 50%, #5bb4e5 100%)",
        "settings_schema": [
            {
                "key": "accent",
                "label": "主强调色",
                "type": "color",
                "css_var": "--accent",
                "default": "#63438f",
                "description": "全站主按钮、当前页签与强调色（如乃木紫 #63438f / 樱粉 #d45b8e / 日向蓝 #2c8bc4）",
            },
        ],
    },
]
_BUILTIN_IDS = {t["id"] for t in BUILTIN_THEMES}


def _settings_file() -> Path:
    return THEMES_DIR / "settings.json"


def _read_all_theme_settings() -> dict[str, dict[str, str]]:
    p = _settings_file()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                out: dict[str, dict[str, str]] = {}
                for tid, vals in data.items():
                    if isinstance(tid, str) and isinstance(vals, dict):
                        out[tid] = {
                            str(k): str(v)
                            for k, v in vals.items()
                            if isinstance(k, str) and v is not None
                        }
                return out
        except Exception:
            pass
    return {}


def _write_all_theme_settings(data: dict[str, dict[str, str]]) -> None:
    with _THEME_IO_LOCK:
        THEMES_DIR.mkdir(parents=True, exist_ok=True)
        tmp = THEMES_DIR / f"settings.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
        try:
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, _settings_file())
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise


def _sanitize_settings_schema(raw: Any) -> list[dict[str, Any]]:
    """清洗 sakamichi-theme.json 中声明的 settings 配置项列表。"""
    if not isinstance(raw, list):
        return []
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw[:24]:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "").strip()
        label = str(item.get("label") or key).strip()[:60]
        stype = str(item.get("type") or "text").strip().lower()
        if not _SETTING_KEY_RE.match(key) or key in seen or stype not in _ALLOWED_SETTING_TYPES:
            continue
        css_var = str(item.get("css_var") or "").strip()
        if css_var and not _CSS_VAR_RE.match(css_var):
            continue
        entry: dict[str, Any] = {
            "key": key,
            "label": label or key,
            "type": stype,
            "css_var": css_var,
            "default": str(item.get("default") if item.get("default") is not None else "").strip()[:200],
        }
        if item.get("description"):
            entry["description"] = str(item["description"]).strip()[:160]
        if item.get("placeholder"):
            entry["placeholder"] = str(item["placeholder"]).strip()[:120]
        if item.get("unit"):
            unit = str(item["unit"]).strip()[:12]
            if not _UNSAFE_CSS_RE.search(unit):
                entry["unit"] = unit
        if stype == "select":
            raw_opts = item.get("options")
            opts: list[dict[str, str]] = []
            if isinstance(raw_opts, list):
                for opt in raw_opts[:20]:
                    if isinstance(opt, dict):
                        val = str(opt.get("value") if opt.get("value") is not None else "").strip()[:120]
                        lbl = str(opt.get("label") or val).strip()[:60]
                        if val and not _UNSAFE_CSS_RE.search(val):
                            opts.append({"label": lbl, "value": val})
                    elif isinstance(opt, str) and opt.strip() and not _UNSAFE_CSS_RE.search(opt):
                        opts.append({"label": opt.strip()[:60], "value": opt.strip()[:120]})
            if not opts:
                continue
            entry["options"] = opts
        seen.add(key)
        cleaned.append(entry)
    return cleaned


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
    with _THEME_IO_LOCK:
        THEMES_DIR.mkdir(parents=True, exist_ok=True)
        merged = {**_read_active_state(), **patch}
        tmp = THEMES_DIR / f"active.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
        try:
            tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, _active_file())
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise


def get_active_theme_id() -> str:
    tid = str(_read_active_state().get("active_theme") or "").strip()
    if tid and _theme_exists(tid):
        return tid
    return "sakamichi"


def get_blog_card_style() -> str:
    """返回自动推送博客长图卡片风格（'editorial' / 'editorial-dark' / 'classic'），默认日系纸媒浅色 'editorial'。"""
    saved = str(_read_active_state().get("blog_card_style") or "").strip().lower()
    if saved in _ALLOWED_BLOG_CARD_STYLES:
        return saved
    env_val = os.environ.get("BLOG_CARD_STYLE", "editorial").strip().lower()
    return env_val if env_val in _ALLOWED_BLOG_CARD_STYLES else "editorial"


def get_blog_card_footer() -> str:
    """返回博客长图卡片底部自定义水印/网址文案（留空则仅显示默认品牌）。"""
    state = _read_active_state()
    if "blog_card_footer" in state:
        raw = str(state.get("blog_card_footer") or "")
    else:
        raw = os.environ.get("BLOG_CARD_FOOTER", "")
    return " ".join(raw.split())[:120]


def _save_active_theme_id(theme_id: str) -> None:
    _write_active_state({"active_theme": theme_id})


def _save_blog_card_style(style: str) -> None:
    _write_active_state({"blog_card_style": style})


def _save_blog_card_footer(footer: str) -> None:
    _write_active_state({"blog_card_footer": footer})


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
        theme_type = str(meta.get("type") or "tokens").strip().lower()
        if theme_type not in {"tokens", "spa"}:
            theme_type = "tokens"
        entry_rel = str(meta.get("entry") or "index.html").lstrip("/")
        raw_base = str(meta.get("base_skin") or "sakamichi").strip()
        base_skin = raw_base if raw_base in _BUILTIN_IDS else "sakamichi"
        has_entry = theme_type == "spa" and bool(entry_rel) and (entry / entry_rel).is_file()
        items.append({
            "id": tid,
            "name": str(meta.get("name") or tid),
            "author": str(meta.get("author") or "Community"),
            "version": str(meta.get("version") or "v1.0.0"),
            "description": str(meta.get("description") or ""),
            "type": theme_type,
            "base_skin": base_skin,
            "builtin": False,
            "preview_url": f"/themes/{tid}/{preview}" if preview and (entry / preview).is_file() else "",
            "tokens_url": f"/themes/{tid}/{tokens_css}" if (entry / tokens_css).is_file() else "",
            "entry_file": entry_rel if has_entry else "",
            "entry_url": f"/themes/{tid}/{entry_rel}" if has_entry else "",
            "settings_schema": _sanitize_settings_schema(meta.get("settings")),
        })
    return items


def _theme_exists(theme_id: str) -> bool:
    if theme_id in _BUILTIN_IDS:
        return True
    return any(t["id"] == theme_id for t in _load_custom_themes())


def list_all_themes() -> dict[str, Any]:
    active_id = get_active_theme_id()
    all_settings = _read_all_theme_settings()
    all_items: list[dict[str, Any]] = []
    for raw in [*BUILTIN_THEMES, *_load_custom_themes()]:
        item = dict(raw)
        item.setdefault("settings_schema", [])
        item["settings_values"] = dict(all_settings.get(item["id"], {}))
        all_items.append(item)
    active_obj = next((t for t in all_items if t["id"] == active_id), all_items[0])
    return {
        "ok": True,
        "active_theme": active_id,
        "blog_card_style": get_blog_card_style(),
        "blog_card_footer": get_blog_card_footer(),
        "active": active_obj,
        "themes": all_items,
    }


def handle_themes_get(handler: Any) -> None:
    """GET /api/themes — 返回全站当前主题、博客卡片风格与所有已安装主题列表。"""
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


def handle_blog_card_style_set(handler: Any, body: dict[str, Any]) -> None:
    """POST /api/themes/card-style — 管理员切换博客长图卡片风格与底部自定义水印/网址。"""
    updated: dict[str, Any] = {}
    if "style" in body and body.get("style") is not None:
        style = str(body.get("style") or "").strip().lower()
        if style not in _ALLOWED_BLOG_CARD_STYLES:
            handler._send_json(
                {"ok": False, "errors": ["style 必须为 'editorial'、'editorial-dark' 或 'classic'"]},
                400,
            )
            return
        _save_blog_card_style(style)
        updated["blog_card_style"] = style
    if "footer" in body:
        footer = " ".join(str(body.get("footer") or "").split())
        if len(footer) > 120:
            handler._send_json(
                {"ok": False, "errors": ["底部水印文案不能超过 120 个字符"]},
                400,
            )
            return
        _save_blog_card_footer(footer)
        updated["blog_card_footer"] = footer
    if not updated:
        handler._send_json(
            {"ok": False, "errors": ["请提供 style 或 footer 参数"]},
            400,
        )
        return
    if hasattr(handler, "_audit"):
        handler._audit("themes.card_style", target=",".join(sorted(updated)), details=updated)
    handler._send_json(list_all_themes(), 200)


def _read_zip_entry_bounded(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    remaining_bytes: int,
) -> bytes:
    """分块流式读取 ZIP 条目并计量真实解压字节数，防御伪造 file_size 的 Zip Bomb。"""
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ValueError(f"不支持的压缩算法: {info.filename}")
    chunks: list[bytes] = []
    read_total = 0
    with zf.open(info, "r") as stream:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            read_total += len(chunk)
            if read_total > remaining_bytes:
                raise ValueError(f"主题包解压总大小超过上限（最大 {_MAX_UNZIP_BYTES // (1024 * 1024)} MB）")
            chunks.append(chunk)
    return b"".join(chunks)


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
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise ValueError(f"不支持的压缩算法: {rel.as_posix()}")
            total_size += info.file_size
            if total_size > _MAX_UNZIP_BYTES:
                raise ValueError(f"主题包解压总大小超过上限（最大 {_MAX_UNZIP_BYTES // (1024 * 1024)} MB）")
            normalized_entries.append((info, rel))

        manifest_entry = next((e for e in normalized_entries if e[1].as_posix() == "sakamichi-theme.json"), None)
        if manifest_entry is None:
            raise ValueError("缺少必需的清单文件 sakamichi-theme.json")

        try:
            with zf.open(manifest_entry[0], "r") as mf:
                manifest_raw = mf.read(_MAX_MANIFEST_BYTES + 1)
            if len(manifest_raw) > _MAX_MANIFEST_BYTES:
                raise ValueError("sakamichi-theme.json 文件过大（上限 256 KB）")
            manifest = json.loads(manifest_raw.decode("utf-8"))
        except ValueError:
            raise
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
        raw_base = str(manifest.get("base_skin") or "sakamichi").strip()
        if "base_skin" in manifest and raw_base and raw_base not in _BUILTIN_IDS and raw_base != "editorial":
            raise ValueError(f"base_skin 必须为 {sorted(_BUILTIN_IDS)} 之一")
        base_skin = "sakamichi"
        theme_type = str(manifest.get("type") or "tokens").strip().lower()
        if theme_type not in {"tokens", "spa"}:
            raise ValueError("type 必须为 'tokens' 或 'spa'")
        if theme_type == "tokens":
            for _info, rel in normalized_entries:
                if rel.suffix.lower() in {".html", ".js"}:
                    raise ValueError(f"tokens 样式主题不允许包含可执行文件: {rel.as_posix()}")
        if theme_type == "spa":
            entry_rel = str(manifest.get("entry") or "index.html").lstrip("/")
            if not entry_rel.lower().endswith(".html"):
                raise ValueError("SPA 主题的 entry 必须是 .html 文件（例如 index.html）")
            if not any(e[1].as_posix() == entry_rel for e in normalized_entries):
                raise ValueError(f"SPA 主题缺少入口文件: {entry_rel}")

        with _THEME_IO_LOCK:
            THEMES_DIR.mkdir(parents=True, exist_ok=True)
            target_dir = (THEMES_DIR / theme_id).resolve()
            target_dir.relative_to(THEMES_DIR.resolve())

            staging = THEMES_DIR / f".staging-{theme_id}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
            backup_dir = THEMES_DIR / f".backup-{theme_id}-{uuid.uuid4().hex[:8]}"
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
            staging.mkdir(parents=True, exist_ok=True)
            actual_total_bytes = 0
            try:
                for info, rel in normalized_entries:
                    out_path = (staging / rel).resolve()
                    out_path.relative_to(staging.resolve())
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src, open(out_path, "wb") as dst:
                        while True:
                            chunk = src.read(_STREAM_CHUNK_BYTES)
                            if not chunk:
                                break
                            actual_total_bytes += len(chunk)
                            if actual_total_bytes > _MAX_UNZIP_BYTES:
                                raise ValueError(
                                    f"主题包解压总大小超过上限（最大 {_MAX_UNZIP_BYTES // (1024 * 1024)} MB）"
                                )
                            dst.write(chunk)
                moved_backup = False
                if target_dir.exists():
                    os.replace(target_dir, backup_dir)
                    moved_backup = True
                try:
                    os.replace(staging, target_dir)
                except Exception:
                    if moved_backup and backup_dir.exists() and not target_dir.exists():
                        try:
                            os.replace(backup_dir, target_dir)
                        except OSError:
                            pass
                    raise
                if moved_backup:
                    shutil.rmtree(backup_dir, ignore_errors=True)
            except Exception:
                shutil.rmtree(staging, ignore_errors=True)
                raise

        return {
            "id": theme_id,
            "name": theme_name,
            "author": str(manifest.get("author") or "Community"),
            "version": str(manifest.get("version") or "v1.0.0"),
            "type": theme_type,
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
    with _THEME_IO_LOCK:
        if not target.is_dir():
            handler._send_json({"ok": False, "errors": ["主题不存在"]}, 404)
            return

        shutil.rmtree(target)
        all_settings = _read_all_theme_settings()
        if tid in all_settings:
            all_settings.pop(tid, None)
            _write_all_theme_settings(all_settings)
        if get_active_theme_id() == tid:
            _save_active_theme_id("sakamichi")
    if hasattr(handler, "_audit"):
        handler._audit("themes.delete", target=tid, details={"theme_id": tid})
    handler._send_json(list_all_themes(), 200)


def handle_theme_settings_set(handler: Any, body: dict[str, Any]) -> None:
    """POST /api/themes/settings — 管理员保存或重置指定主题的可视化配置参数。"""
    theme_id = str(body.get("theme_id") or "").strip()
    if not _THEME_ID_RE.match(theme_id) or not _theme_exists(theme_id):
        handler._send_json({"ok": False, "errors": [f"未找到主题: {theme_id!r}"]}, 404)
        return

    all_items = [*BUILTIN_THEMES, *_load_custom_themes()]
    theme_obj = next((t for t in all_items if t["id"] == theme_id), None)
    schema = list(theme_obj.get("settings_schema") or []) if theme_obj else []
    schema_by_key = {s["key"]: s for s in schema}

    with _THEME_IO_LOCK:
        all_settings = _read_all_theme_settings()
        if body.get("reset"):
            all_settings.pop(theme_id, None)
            _write_all_theme_settings(all_settings)
            if hasattr(handler, "_audit"):
                handler._audit("themes.settings.reset", target=theme_id, details={"theme_id": theme_id})
            handler._send_json(list_all_themes(), 200)
            return

        raw_values = body.get("values")
        if not isinstance(raw_values, dict):
            handler._send_json({"ok": False, "errors": ["values 必须是 JSON 对象"]}, 400)
            return

        validated: dict[str, str] = {}
        for key, val in raw_values.items():
            if key not in schema_by_key:
                continue
            spec = schema_by_key[key]
            sval = str(val if val is not None else "").strip()
            if not sval:
                continue
            if len(sval) > 300 or _UNSAFE_CSS_RE.search(sval):
                handler._send_json(
                    {"ok": False, "errors": [f"配置项 {spec['label']} 包含非法字符或超出长度限制"]},
                    400,
                )
                return
            stype = spec["type"]
            if stype == "color" and not _COLOR_VALUE_RE.match(sval):
                handler._send_json(
                    {"ok": False, "errors": [f"配置项 {spec['label']} 必须是合法颜色值（如 #6d4c7d）"]},
                    400,
                )
                return
            if stype == "select":
                allowed = {opt["value"] for opt in spec.get("options") or []}
                if sval not in allowed:
                    handler._send_json(
                        {"ok": False, "errors": [f"配置项 {spec['label']} 的选项值不在允许范围内"]},
                        400,
                    )
                    return
            if stype == "number":
                try:
                    float(sval)
                except ValueError:
                    handler._send_json(
                        {"ok": False, "errors": [f"配置项 {spec['label']} 必须是数字"]},
                        400,
                    )
                    return
            validated[key] = sval

        if validated:
            all_settings[theme_id] = validated
        else:
            all_settings.pop(theme_id, None)
        _write_all_theme_settings(all_settings)
    if hasattr(handler, "_audit"):
        handler._audit("themes.settings", target=theme_id, details={"keys": sorted(validated.keys())})
    handler._send_json(list_all_themes(), 200)


def build_starter_theme_zip() -> bytes:
    """动态生成官方 Starter 主题模板包 (.zip)，上传后即可直接使用与二次开发。"""
    manifest = {
        "id": "sakura-journal-starter",
        "name": "樱坂春信（Starter 示例主题）",
        "author": "Sakamichi Official",
        "version": "v1.0.0",
        "description": "官方主题二次开发起步模板：包含浅/深色 Token、语义类名覆写示例、矢量封面与可视化配置项。",
        "type": "tokens",
        "base_skin": "sakamichi",
        "tokens_css": "tokens.css",
        "preview": "preview.svg",
        "settings": [
            {
                "key": "accent",
                "label": "主强调色",
                "type": "color",
                "css_var": "--skin-accent",
                "default": "#c95f86",
                "description": "按钮、当前页签与高亮链接颜色",
            },
            {
                "key": "radius",
                "label": "卡片圆角",
                "type": "select",
                "css_var": "--skin-radius",
                "default": "8px",
                "options": [
                    {"label": "纸媒直角 (0px)", "value": "0px"},
                    {"label": "微圆角 (6px)", "value": "6px"},
                    {"label": "柔和卡片 (8px)", "value": "8px"},
                    {"label": "圆润手账 (14px)", "value": "14px"},
                ],
            },
            {
                "key": "radius_sm",
                "label": "按钮与输入圆角",
                "type": "select",
                "css_var": "--skin-radius-sm",
                "default": "6px",
                "options": [
                    {"label": "直角 (0px)", "value": "0px"},
                    {"label": "微圆角 (4px)", "value": "4px"},
                    {"label": "柔和 (6px)", "value": "6px"},
                    {"label": "胶囊 (10px)", "value": "10px"},
                ],
            },
        ],
    }

    tokens_css = """/* =====================================================================
 * Sakamichi Archive Journal V2 — Custom Theme Starter (tokens.css)
 * 修改 sakamichi-theme.json 中的 "id" 后，同步替换下方选择器里的 theme id。
 * ===================================================================== */

/* 1. 浅色模式核心 Token（覆盖默认日系纸媒变量） */
html[data-custom-theme="sakura-journal-starter"] {
  --skin-bg: #fdf8fa;
  --skin-surface: #ffffff;
  --skin-surface-2: #f8edf2;
  --skin-border: rgba(164, 82, 114, 0.16);
  --skin-text: #2a1d24;
  --skin-muted: #846a77;
  --skin-accent: #c95f86;
  --skin-radius: 8px;
  --skin-radius-sm: 6px;
  --skin-serif: Georgia, "Noto Serif SC", "Songti SC", serif;
}

/* 2. 深色模式核心 Token */
html[data-custom-theme="sakura-journal-starter"][data-theme="dark"] {
  --skin-bg: #171215;
  --skin-surface: #21191e;
  --skin-surface-2: #2c2128;
  --skin-border: rgba(244, 189, 211, 0.16);
  --skin-text: #f7eef2;
  --skin-muted: #b39aa6;
  --skin-accent: #e58eb0;
}

/* 3. 可选：利用稳定语义类名 (.sk-*) 做精细视觉定制 */
html[data-custom-theme="sakura-journal-starter"] .sk-header {
  border-bottom-style: dashed;
}

html[data-custom-theme="sakura-journal-starter"] .sk-card {
  box-shadow: 0 2px 10px rgba(201, 95, 134, 0.06);
}

html[data-custom-theme="sakura-journal-starter"][data-theme="dark"] .sk-card {
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.25);
}

/* 4. 可选：引入主题包内自带字体或图片素材示例
@font-face {
  font-family: "MyCustomSerif";
  src: url("/themes/sakura-journal-starter/fonts/custom.woff2") format("woff2");
  font-display: swap;
}
*/
"""

    preview_svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#fdf8fa"/>
      <stop offset="58%" stop-color="#f6e3ec"/>
      <stop offset="100%" stop-color="#c95f86"/>
    </linearGradient>
  </defs>
  <rect width="640" height="360" fill="url(#bg)"/>
  <rect x="44" y="42" width="552" height="276" rx="12" fill="#ffffff" fill-opacity="0.82" stroke="#c95f86" stroke-opacity="0.28"/>
  <text x="72" y="102" fill="#846a77" font-family="monospace" font-size="14" letter-spacing="3">SAKAMICHI THEME STARTER</text>
  <text x="72" y="156" fill="#2a1d24" font-family="Georgia, serif" font-size="34">樱坂春信 · Starter</text>
  <rect x="72" y="190" width="120" height="32" rx="6" fill="#c95f86"/>
  <rect x="206" y="190" width="120" height="32" rx="6" fill="#f8edf2" stroke="#c95f86" stroke-opacity="0.35"/>
  <rect x="72" y="246" width="496" height="44" rx="8" fill="#fdf8fa" stroke="#c95f86" stroke-opacity="0.2"/>
</svg>
"""

    readme_md = """# Sakamichi Archive V2 主题开发起步模板

## 文件结构
- `sakamichi-theme.json`：主题清单与可选的后台可视化配置项（`settings`）
- `tokens.css`：浅色/深色 CSS 变量及 `.sk-*` 语义类名覆写样式
- `preview.svg`：管理后台主题卡片封面图（支持 `.svg`/`.png`/`.jpg`/`.webp`）

## 快速二次开发步骤
1. 修改 `sakamichi-theme.json` 中的 `id`（2-41 位小写字母/数字/`-`/`_`）与 `name`；
2. 将 `tokens.css` 中选择器里的 `sakura-journal-starter` 替换为你新的 `id`；
3. 按需修改配色、圆角、字体、背景图或 `.sk-*` 语义类名样式；
4. 重新打包为 `.zip`，在「管理编目 → 主题与路由」中上传，点击「本地预览」确认效果后再全站启用。
"""

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("sakamichi-theme.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.writestr("tokens.css", tokens_css.encode("utf-8"))
        zf.writestr("preview.svg", preview_svg.encode("utf-8"))
        zf.writestr("README.md", readme_md.encode("utf-8"))
    return buf.getvalue()


def handle_theme_starter_zip(handler: Any) -> None:
    """GET /api/themes/starter.zip — 下载官方主题开发 Starter 模板包。"""
    body = build_starter_theme_zip()
    handler.send_response(200)
    handler.send_header("Content-Type", "application/zip")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Content-Disposition", 'attachment; filename="sakamichi-theme-starter.zip"')
    handler.send_header("Cache-Control", "no-cache")
    handler.end_headers()
    if getattr(handler, "command", "") != "HEAD":
        handler.wfile.write(body)


def handle_theme_spa_guide(handler: Any) -> None:
    """GET /api/themes/spa-guide.md — 下载/阅读官方 SPA 独立主题开发行为规范（单一真源）。"""
    guide_path = _PROJECT_ROOT / "docs" / "spa-theme-development-guidelines.md"
    if guide_path.is_file():
        body = guide_path.read_bytes()
    else:
        fallback = (
            "# 坂道归档站 · SPA 独立主题开发行为规范\n\n"
            "完整规范文档见项目仓库 `docs/spa-theme-development-guidelines.md`。\n"
        )
        body = fallback.encode("utf-8")
    handler.send_response(200)
    handler.send_header("Content-Type", "text/markdown; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header(
        "Content-Disposition",
        'attachment; filename="sakamichi-spa-theme-guidelines.md"',
    )
    handler.send_header("Cache-Control", "no-cache")
    handler.end_headers()
    if getattr(handler, "command", "") != "HEAD":
        handler.wfile.write(body)


def serve_custom_theme_asset(handler: Any, sub_path: str) -> None:
    """托管 /themes/<id>/<file> 自定义主题静态资源。"""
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
    handler.send_header("X-Content-Type-Options", "nosniff")
    if candidate.suffix.lower() == ".svg":
        handler.send_header("Content-Security-Policy", "sandbox; default-src 'none'; style-src 'unsafe-inline'")
    handler.send_header("ETag", etag)
    handler.end_headers()
    if getattr(handler, "command", "") != "HEAD":
        handler.wfile.write(body)


def resolve_spa_theme_entry(preview_theme_id: str | None = None) -> tuple[str, Path] | None:
    """解析当前归档站应使用的 SPA 主题入口 HTML；非 SPA 主题返回 None。"""
    target_id = (preview_theme_id or "").strip() or get_active_theme_id()
    if not target_id or target_id in _BUILTIN_IDS or not _THEME_ID_RE.match(target_id):
        return None
    custom_map = {t["id"]: t for t in _load_custom_themes()}
    item = custom_map.get(target_id)
    if not item or item.get("type") != "spa":
        return None
    entry_file = str(item.get("entry_file") or "").strip().lstrip("/")
    if not entry_file:
        return None
    theme_root = (THEMES_DIR / target_id).resolve()
    candidate = (theme_root / entry_file).resolve()
    try:
        candidate.relative_to(theme_root)
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    return target_id, candidate


def serve_spa_theme_index(
    handler: Any,
    theme_id: str,
    entry_path: Path,
    *,
    preview: bool = False,
) -> None:
    """输出 SPA 独立主题入口 HTML，自动注入 <base> 与后台主题配置 window.__SAKAMICHI_THEME__。"""
    html_text = entry_path.read_text(encoding="utf-8", errors="replace")
    all_themes = list_all_themes()["themes"]
    item = next((t for t in all_themes if t["id"] == theme_id), None)
    merged_settings: dict[str, str] = {}
    if item:
        for field in item.get("settings_schema") or []:
            k = field.get("key")
            if k and field.get("default") is not None:
                merged_settings[k] = str(field["default"])
        for k, v in (item.get("settings_values") or {}).items():
            if v is not None and str(v).strip():
                merged_settings[k] = str(v)

    boot_payload = {
        "id": theme_id,
        "name": item.get("name", theme_id) if item else theme_id,
        "version": item.get("version", "v1.0.0") if item else "v1.0.0",
        "preview": bool(preview),
        "baseUrl": f"/themes/{theme_id}/",
        "settings": merged_settings,
    }
    safe_json = json.dumps(boot_payload, ensure_ascii=False).replace("</", "<\\/")
    inject_parts: list[str] = []
    if not re.search(r"<base\b", html_text, re.IGNORECASE):
        inject_parts.append(f'<base href="/themes/{theme_id}/">')
    inject_parts.append(f"<script>window.__SAKAMICHI_THEME__={safe_json};</script>")
    inject_block = "\n  ".join(inject_parts)

    head_match = re.search(r"<head\b[^>]*>", html_text, re.IGNORECASE)
    if head_match:
        pos = head_match.end()
        html_text = html_text[:pos] + "\n  " + inject_block + html_text[pos:]
    else:
        html_text = inject_block + "\n" + html_text

    body = html_text.encode("utf-8")
    handler.send_response(200)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    if getattr(handler, "command", "") != "HEAD":
        handler.wfile.write(body)
