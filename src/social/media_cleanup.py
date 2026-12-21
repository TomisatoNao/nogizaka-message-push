"""Archive-safe cleanup for transient social media caches and SSR audit logs.

``data/archive.db`` references media files inside ``data/social_media/<platform>/...``.
This module **must fail closed**: if ``archive.db`` exists and cannot be read cleanly,
no media file is deleted. Live recordings under ``recordings/`` or ``data/recordings/`` are never touched.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

from src.social.settings import platform_settings, social_settings

log = logging.getLogger("social")

_MANAGED_PLATFORMS = ("x", "instagram", "tiktok")
_DEFAULT_ARCHIVE_DB = Path("data") / "archive.db"
_DEFAULT_AUDIT_LOG = Path("data") / "instagram_ssr_audit.jsonl"


def _resolve_under_base(raw_path: str | Path, base_dir: Path) -> Path:
    p = Path(raw_path)
    if not p.is_absolute():
        p = base_dir / p
    return p.resolve()


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def collect_archived_media_paths(
    archive_db_path: str | Path = _DEFAULT_ARCHIVE_DB,
    *,
    base_dir: Path | None = None,
) -> set[Path]:
    """Read all media paths still referenced by ``archive.db``.

    Raises ``RuntimeError`` / ``sqlite3.Error`` if ``archive.db`` exists on disk
    but cannot be queried (fail-closed safety).
    """
    root = (base_dir or Path.cwd()).resolve()
    db_path = Path(archive_db_path)
    if not db_path.is_absolute():
        db_path = root / db_path
    if not db_path.exists():
        return set()

    protected: set[Path] = set()
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)
    try:
        cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='posts'")
        if cur.fetchone() is None:
            return protected
        rows = conn.execute("SELECT media FROM posts WHERE media IS NOT NULL AND media != ''").fetchall()
        for (raw_media,) in rows:
            try:
                items = json.loads(raw_media)
            except (TypeError, ValueError):
                continue
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                rel_or_abs = str(item.get("path") or "").strip()
                if not rel_or_abs:
                    continue
                try:
                    protected.add(_resolve_under_base(rel_or_abs, root))
                except OSError:
                    continue
    finally:
        conn.close()
    return protected


def trim_audit_log_if_oversize(
    audit_path: str | Path = _DEFAULT_AUDIT_LOG,
    *,
    max_bytes: int,
    dry_run: bool = False,
) -> bool:
    """Keep the newest tail of a JSONL audit log when it exceeds ``max_bytes``."""
    if max_bytes <= 0:
        return False
    target = Path(audit_path)
    if not target.is_file():
        return False
    try:
        size = target.stat().st_size
    except OSError:
        return False
    if size <= max_bytes:
        return False
    if dry_run:
        return True

    keep_budget = max(4096, max_bytes // 2)
    try:
        with target.open("rb") as fh:
            fh.seek(max(0, size - keep_budget))
            tail = fh.read()
        nl = tail.find(b"\n")
        if nl != -1 and nl + 1 < len(tail):
            tail = tail[nl + 1 :]
        tmp = target.with_name(target.name + ".tmp")
        with tmp.open("wb") as out:
            out.write(tail)
        os.replace(tmp, target)
        log.info(
            "[social:cleanup] 已裁剪超限审计日志 %s (%d -> %d B)",
            target.name,
            size,
            len(tail),
        )
        return True
    except OSError as exc:
        log.debug("[social:cleanup] 裁剪审计日志失败: %s", exc)
        return False


def cleanup_unarchived_social_media(
    config: dict[str, Any],
    *,
    archive_db_path: str | Path = _DEFAULT_ARCHIVE_DB,
    audit_log_path: str | Path = _DEFAULT_AUDIT_LOG,
    base_dir: Path | None = None,
    now: float | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Delete expired transient files under ``download_dir`` not referenced by ``archive.db``."""
    root = (base_dir or Path.cwd()).resolve()
    scfg = social_settings(config)
    result: dict[str, Any] = {
        "enabled": bool(scfg.get("media_cleanup_enabled", True)),
        "aborted": False,
        "deleted_files": 0,
        "freed_bytes": 0,
        "skipped_archived": 0,
        "pruned_dirs": 0,
        "audit_trimmed": False,
    }
    if not result["enabled"]:
        return result

    try:
        max_audit_bytes = int(scfg.get("audit_log_max_bytes", 2 * 1024 * 1024))
    except (TypeError, ValueError):
        max_audit_bytes = 2 * 1024 * 1024

    audit_target = Path(audit_log_path)
    if not audit_target.is_absolute():
        audit_target = root / audit_target
    result["audit_trimmed"] = trim_audit_log_if_oversize(
        audit_target, max_bytes=max_audit_bytes, dry_run=dry_run
    )

    try:
        retention_days = float(scfg.get("media_retention_days", 14))
    except (TypeError, ValueError):
        retention_days = 14.0
    if retention_days <= 0:
        return result

    try:
        protected_paths = collect_archived_media_paths(archive_db_path, base_dir=root)
    except Exception as exc:
        log.warning(
            "[social:cleanup] archive.db 读取失败，已安全中止媒体清理 (%s)",
            type(exc).__name__,
        )
        result["aborted"] = True
        return result

    ts_now = time.time() if now is None else float(now)
    cutoff = ts_now - (retention_days * 86400.0)
    data_dir = (root / "data").resolve()
    recordings_dir = (root / "recordings").resolve()
    data_recordings_dir = (data_dir / "recordings").resolve()

    seen_dirs: set[Path] = set()
    for platform in _MANAGED_PLATFORMS:
        pcfg = platform_settings(config, platform)
        raw_dir = str(pcfg.get("download_dir") or f"data/social_media/{platform}").strip()
        if not raw_dir:
            continue
        target_dir = _resolve_under_base(raw_dir, root)
        if not target_dir.is_dir() or target_dir in seen_dirs:
            continue
        # Guard: only operate inside base_dir/data (or explicit tests tmp_path under base_dir)
        # and NEVER touch recordings/, data/recordings/, or archive/.
        if not _is_within(target_dir, root) and not _is_within(target_dir, data_dir):
            continue
        if (
            _is_within(target_dir, recordings_dir)
            or _is_within(target_dir, data_recordings_dir)
            or target_dir.name == "archive"
        ):
            continue
        seen_dirs.add(target_dir)

        for current_root, _dirs, files in os.walk(target_dir):
            cur_path = Path(current_root)
            for fname in files:
                fpath = (cur_path / fname).resolve()
                try:
                    st = fpath.stat()
                except OSError:
                    continue
                if fpath in protected_paths:
                    result["skipped_archived"] += 1
                    continue
                if st.st_mtime >= cutoff:
                    continue
                if dry_run:
                    result["deleted_files"] += 1
                    result["freed_bytes"] += int(st.st_size)
                    continue
                try:
                    fpath.unlink()
                    result["deleted_files"] += 1
                    result["freed_bytes"] += int(st.st_size)
                except OSError:
                    continue

        if not dry_run:
            # Prune empty directories bottom-up, leaving root download_dir intact.
            for current_root, _dirs, _files in os.walk(target_dir, topdown=False):
                cur_path = Path(current_root)
                if cur_path == target_dir:
                    continue
                try:
                    if not any(cur_path.iterdir()):
                        cur_path.rmdir()
                        result["pruned_dirs"] += 1
                except OSError:
                    continue

    if result["deleted_files"]:
        log.info(
            "[social:cleanup] 已清理 %d 个过期未归档暂存文件，释放 %.1f MB",
            result["deleted_files"],
            result["freed_bytes"] / (1024 * 1024),
        )
    return result


__all__ = [
    "cleanup_unarchived_social_media",
    "collect_archived_media_paths",
    "trim_audit_log_if_oversize",
]
