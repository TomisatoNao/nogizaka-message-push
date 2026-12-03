"""按成员统计并安全释放本地博客原图（保留博客正文、AI 译文与官方 CDN 图片链接）。"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3

from src.audit import record_event
from src.logger import log_all
from src.sakamichi_roster import get_author_sort_tuple
from src.webui_modules.archive.common import _send_json_resp, get_blog_db
from src.webui_modules.auth_handlers import current_user, get_client_ip

IMAGE_ROOT = Path("data/blog_images")
VALID_GROUPS = ("nogizaka", "sakurazaka", "hinatazaka")


def _format_bytes(size: int) -> str:
    value = float(max(0, size))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return "0 B"


def _parse_paths(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if isinstance(x, str) and x.strip()]
    except (ValueError, TypeError):
        pass
    return []


def _resolve_local_image(raw: str, root: Path) -> Path | None:
    """将 image_paths_json 项解析为严格位于 IMAGE_ROOT 内的真实文件路径。"""
    if not isinstance(raw, str) or not raw.strip():
        return None
    val = raw.strip().replace("\\", "/")
    candidate = Path(val)
    if candidate.is_absolute():
        resolved = candidate.resolve()
    else:
        resolved = (root / candidate).resolve()
        if not resolved.is_file():
            alt = candidate.resolve()
            if alt.is_relative_to(root) and alt.is_file():
                resolved = alt
    if not resolved.is_relative_to(root):
        return None
    if not resolved.is_file():
        return None
    return resolved


def _prune_empty_parents(directory: Path, root: Path) -> None:
    cur = directory
    while cur != root and cur.is_relative_to(root):
        try:
            cur.rmdir()
        except OSError:
            break
        cur = cur.parent


def compute_local_images_summary(
    db: sqlite3.Connection,
    image_root: Path | None = None,
) -> dict:
    """汇总每位成员在本地已落盘的博客原图数量与占用空间。"""
    root = (image_root or IMAGE_ROOT).resolve()
    rows = db.execute(
        """
        SELECT group_key, author, image_paths_json
        FROM blog_posts
        WHERE image_paths_json IS NOT NULL
          AND image_paths_json != ''
          AND image_paths_json != '[]'
        """
    ).fetchall()

    grouped: dict[tuple[str, str], dict] = {}
    for row in rows:
        gkey = str(row[0] or "").strip().lower()
        author = str(row[1] or "").strip()
        if not gkey or not author:
            continue
        paths = _parse_paths(row[2])
        if not paths:
            continue
        bucket = grouped.setdefault(
            (gkey, author),
            {"group_key": gkey, "author": author, "post_count": 0, "files": set()},
        )
        post_has_local = False
        for p_str in paths:
            resolved = _resolve_local_image(p_str, root)
            if resolved is not None:
                bucket["files"].add(resolved)
                post_has_local = True
        if post_has_local:
            bucket["post_count"] += 1

    group_rank = {g: idx for idx, g in enumerate(VALID_GROUPS)}
    items: list[dict] = []
    total_bytes_all = 0
    total_files_all = 0
    for (gkey, author), bucket in grouped.items():
        if not bucket["files"]:
            continue
        file_bytes = 0
        for fp in bucket["files"]:
            try:
                file_bytes += fp.stat().st_size
            except OSError:
                continue
        file_count = len(bucket["files"])
        total_bytes_all += file_bytes
        total_files_all += file_count
        items.append({
            "group_key": gkey,
            "author": author,
            "post_count": bucket["post_count"],
            "file_count": file_count,
            "total_bytes": file_bytes,
            "human_size": _format_bytes(file_bytes),
            "_roster_sort": (group_rank.get(gkey, 99), get_author_sort_tuple(gkey, author)),
        })

    items.sort(key=lambda x: (-x["total_bytes"], x["_roster_sort"]))
    for idx, item in enumerate(
        sorted(items, key=lambda x: x["_roster_sort"])
    ):
        item["roster_index"] = idx
    for item in items:
        item.pop("_roster_sort", None)

    return {
        "ok": True,
        "items": items,
        "total_bytes": total_bytes_all,
        "total_human": _format_bytes(total_bytes_all),
        "total_files": total_files_all,
        "member_count": len(items),
    }


def purge_member_local_images(
    db: sqlite3.Connection,
    targets: list[dict],
    *,
    dry_run: bool = False,
    image_root: Path | None = None,
) -> dict:
    """删除指定成员的本地博客原图并清空 image_paths_json（完整保留正文、译文与 images_json CDN 链接）。"""
    root = (image_root or IMAGE_ROOT).resolve()
    normalized_targets: list[tuple[str, str]] = []
    seen_targets: set[tuple[str, str]] = set()
    for item in targets:
        if not isinstance(item, dict):
            continue
        gkey = str(item.get("group_key") or "").strip().lower()
        author = str(item.get("author") or "").strip()
        if gkey not in VALID_GROUPS or not author:
            continue
        pair = (gkey, author)
        if pair not in seen_targets:
            seen_targets.add(pair)
            normalized_targets.append(pair)

    if not normalized_targets:
        raise ValueError("请至少选择一位有效成员")

    post_ids: list[int] = []
    files_to_delete: dict[Path, int] = {}
    for gkey, author in normalized_targets:
        rows = db.execute(
            """
            SELECT id, image_paths_json
            FROM blog_posts
            WHERE group_key = ? AND author = ?
              AND image_paths_json IS NOT NULL
              AND image_paths_json != ''
              AND image_paths_json != '[]'
            """,
            (gkey, author),
        ).fetchall()
        for row in rows:
            post_id = int(row[0])
            paths = _parse_paths(row[1])
            post_ids.append(post_id)
            for p_str in paths:
                resolved = _resolve_local_image(p_str, root)
                if resolved is not None and resolved not in files_to_delete:
                    try:
                        files_to_delete[resolved] = resolved.stat().st_size
                    except OSError:
                        files_to_delete[resolved] = 0

    reclaimable_bytes = sum(files_to_delete.values())
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "target_count": len(normalized_targets),
            "affected_posts": len(post_ids),
            "file_count": len(files_to_delete),
            "freed_bytes": reclaimable_bytes,
            "freed_human": _format_bytes(reclaimable_bytes),
        }

    deleted_files = 0
    freed_bytes = 0
    parent_dirs: set[Path] = set()
    for fp, size in files_to_delete.items():
        try:
            fp.unlink(missing_ok=True)
            deleted_files += 1
            freed_bytes += size
            parent_dirs.add(fp.parent)
        except OSError:
            continue

    for parent in sorted(parent_dirs, key=lambda p: len(p.parts), reverse=True):
        _prune_empty_parents(parent, root)

    if post_ids:
        with db:
            db.executemany(
                "UPDATE blog_posts SET image_paths_json = '[]' WHERE id = ?",
                [(pid,) for pid in post_ids],
            )

    return {
        "ok": True,
        "dry_run": False,
        "target_count": len(normalized_targets),
        "affected_posts": len(post_ids),
        "deleted_files": deleted_files,
        "freed_bytes": freed_bytes,
        "freed_human": _format_bytes(freed_bytes),
    }


def handle_local_images_summary(handler, guard_fn) -> None:
    if not guard_fn(need_admin=True):
        return
    try:
        db = get_blog_db()
        result = compute_local_images_summary(db)
        _send_json_resp(handler, result, 200)
    except (sqlite3.Error, OSError) as exc:
        _send_json_resp(handler, {"ok": False, "errors": [f"扫描本地博客原图失败: {exc}"]}, 500)


def handle_purge_local_images(handler, guard_fn, read_body_json_fn) -> None:
    if not guard_fn(need_admin=True):
        return
    body = read_body_json_fn()
    if body is None:
        return
    if not isinstance(body, dict):
        _send_json_resp(handler, {"ok": False, "errors": ["请求体必须是 JSON 对象"]}, 400)
        return
    targets = body.get("targets")
    if not isinstance(targets, list) or not targets:
        _send_json_resp(handler, {"ok": False, "errors": ["请选择至少一位需要释放本地原图的成员"]}, 400)
        return
    dry_run = bool(body.get("dry_run", False))
    try:
        db = get_blog_db()
        result = purge_member_local_images(db, targets, dry_run=dry_run)
    except ValueError as exc:
        _send_json_resp(handler, {"ok": False, "errors": [str(exc)]}, 400)
        return
    except (sqlite3.Error, OSError) as exc:
        _send_json_resp(handler, {"ok": False, "errors": [f"释放本地博客原图失败: {exc}"]}, 500)
        return

    if not dry_run:
        user = current_user(handler) or {}
        record_event(
            "blog.purge_local_images",
            outcome="success",
            actor=user.get("username"),
            source_ip=get_client_ip(handler),
            target=f"{result['target_count']} members",
            details={
                "affected_posts": result["affected_posts"],
                "deleted_files": result["deleted_files"],
                "freed_bytes": result["freed_bytes"],
            },
        )
        log_all(
            f"[存储瘦身] 已释放 {result['target_count']} 位成员的本地博客原图 "
            f"({result['deleted_files']} 张 / {result['freed_human']}，保留正文与官方 CDN 链接)"
        )
    _send_json_resp(handler, result, 200)
