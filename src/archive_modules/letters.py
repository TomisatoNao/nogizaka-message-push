"""src/archive_modules/letters.py — 粉丝信件归档、完整 JPEG 校验与批量拉取。"""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
import os
from pathlib import Path
import sys

import httpx

from src.archive_modules.io_utils import (
    JST_TZ,
    _atomic_write_bytes,
    _atomic_write_json,
    _locked_file,
    _member_root,
    _mkdir_durable,
    archive_root,
    member_dir_name,
    parse_jst_datetime,
)
from src.archive_query import get_archive_letters
from src.async_utils import gather_cancel_safe
from src.logger import log_all


def _archive_mod():
    return sys.modules.get("src.archive")


def _get_member_root(m_name: str) -> Path:
    mod = _archive_mod()
    fn = getattr(mod, "_member_root", _member_root) if mod is not None else _member_root
    return fn(m_name)


def _get_init_db():
    mod = _archive_mod()
    if mod is None:
        from src import archive as mod
    return mod.init_db


def _get_media_client():
    mod = _archive_mod()
    return getattr(mod, "_media_client", None) if mod is not None else None


def _get_media_sem():
    mod = _archive_mod()
    return getattr(mod, "_media_sem", None) if mod is not None else None


def _get_archive_single_letter():
    mod = _archive_mod()
    return getattr(mod, "archive_single_letter", archive_single_letter) if mod is not None else archive_single_letter


def _is_complete_letter_jpeg(path: Path) -> bool:
    """Reject the truncated JPEGs left by pre-atomic letter downloads."""
    try:
        if path.stat().st_size < 4:
            return False
        with path.open("rb") as f:
            if f.read(2) != b"\xff\xd8":
                return False
            f.seek(-2, os.SEEK_END)
            return f.read(2) == b"\xff\xd9"
    except OSError:
        return False


def _is_complete_letter_jpeg_bytes(data: bytes) -> bool:
    """Check JPEG start/end markers before accepting an official letter card."""
    return len(data) >= 4 and data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9")


def _archive_letters_by_id(letters: list[dict]) -> dict[str, dict]:
    """Index letter records by ID while keeping JSON-only legacy metadata."""
    result: dict[str, dict] = {}
    for item in letters:
        if isinstance(item, dict) and item.get("id") is not None:
            result[str(item["id"])] = dict(item)
    return result


def _member_letters_dir(m_name: str) -> Path:
    d = _get_member_root(m_name) / "letters"
    _mkdir_durable(d)
    return d


async def archive_single_letter(
    member_name: str, letter: dict, headers: dict | None = None, *,
    client: httpx.AsyncClient | None = None, semaphore: asyncio.Semaphore | None = None,
) -> dict:
    """归档单封粉丝信件：下载高清信纸卡片、持久化至 SQLite letters 表和本地文件。"""
    letter_id = letter.get("id")
    if not letter_id or not member_name:
        return letter

    m_dir = member_dir_name(member_name)
    raw_json = json.dumps(letter, ensure_ascii=False)
    created_at = letter.get("created_at") or ""
    updated_at = letter.get("updated_at") or created_at
    text = letter.get("text") or ""
    file_url = letter.get("file") or ""
    thumbnail_url = letter.get("thumbnail") or ""
    is_favorite = 1 if letter.get("is_favorite") else 0
    group_id = letter.get("group_id") or letter.get("member_id") or 0

    # 尝试解析时间并下载信纸原图卡片
    local_file = ""
    if file_url or created_at:
        try:
            dt = parse_jst_datetime(created_at) if created_at else datetime.now(JST_TZ)
            time_prefix = dt.strftime("%Y%m%d_%H%M%S")
            letters_dir = _member_letters_dir(member_name)
            target_path = letters_dir / f"{time_prefix}_{letter_id}.jpg"

            if _is_complete_letter_jpeg(target_path):
                local_file = f"{m_dir}/letters/{target_path.name}"
            elif file_url:
                # An explicitly supplied client belongs to the caller's loop;
                # never pair it with the monitor's cross-loop semaphore.
                download_client = client if client is not None else _get_media_client()
                sem = semaphore
                if sem is None:
                    sem = _get_media_sem() if client is None and _get_media_sem() is not None else asyncio.Semaphore(3)
                async with sem:
                    try:
                        if download_client is not None:
                            if download_client.is_closed:
                                raise RuntimeError("Provided letter download client is closed")
                            resp = await download_client.get(file_url, headers=headers, timeout=30.0)
                        else:
                            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as temp_c:
                                resp = await temp_c.get(file_url, headers=headers)
                        if resp.status_code == 200 and _is_complete_letter_jpeg_bytes(resp.content):
                            _atomic_write_bytes(target_path, resp.content)
                            local_file = f"{m_dir}/letters/{target_path.name}"
                            log_all(f"✉️ [信件归档] 成功保存信件卡片: {m_dir}/letters/{target_path.name} ({len(resp.content)/1024:.1f} KB)", is_debug=True)
                        elif resp.status_code == 200:
                            raise ValueError("下载内容不是完整的 JPEG 图片")
                    except Exception as ex:
                        log_all(f"⚠️ [信件归档] 下载信件卡片失败 (ID: {letter_id}): {ex}", is_debug=True)
        except Exception as ex:
            log_all(f"⚠️ [信件归档] 处理信件媒体异常 (ID: {letter_id}): {ex}", is_debug=True)

    # 写入/更新 SQLite
    conn = _get_init_db()()
    if not conn:
        raise RuntimeError(f"无法初始化信件归档数据库 (ID: {letter_id})")
    try:
        with conn:
            conn.execute("""
                INSERT INTO letters (id, group_id, member_name, member_dir, created_at, updated_at, text, file_url, local_file, thumbnail_url, is_favorite, raw_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    group_id=excluded.group_id,
                    member_name=excluded.member_name,
                    member_dir=excluded.member_dir,
                    created_at=excluded.created_at,
                    updated_at=excluded.updated_at,
                    text=excluded.text,
                    file_url=excluded.file_url,
                    local_file=CASE
                        WHEN excluded.local_file != '' THEN excluded.local_file
                        WHEN excluded.file_url != '' THEN ''
                        ELSE letters.local_file
                    END,
                    thumbnail_url=excluded.thumbnail_url,
                    is_favorite=excluded.is_favorite,
                    raw_json=excluded.raw_json;
            """, (letter_id, group_id, member_name, m_dir, created_at, updated_at, text, file_url, local_file, thumbnail_url, is_favorite, raw_json))
    except Exception as ex:
        log_all(f"⚠️ 保存信件到 SQLite 失败 (ID: {letter_id}): {ex}", is_error=True)
        raise

    res = dict(letter)
    if local_file:
        res["local_file"] = local_file
    res["_media_download_failed"] = bool(file_url and not local_file)
    return res


async def archive_letters_batch(
    member_name: str, letters: list[dict], headers: dict | None = None, *,
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    """批量归档信件列表，并发下载信纸原图并更新本地 letters.json 汇总与 SQLite。"""
    if not member_name or not letters:
        return []

    sem = _get_media_sem() if client is None and _get_media_sem() is not None else asyncio.Semaphore(3)
    tasks = [archive_single_letter(member_name, l_item, headers=headers, client=client, semaphore=sem)
             for l_item in letters]
    results = await gather_cancel_safe(tasks, cleanup_timeout=5.0)

    # 按照 created_at DESC 排序整理
    sorted_results = sorted(
        results,
        key=lambda x: x.get("created_at") or x.get("updated_at") or "",
        reverse=True
    )

    # 锁内重新读取并合并数据库与旧 JSON，避免并发同步用较旧批次覆盖新信件。
    m_dir = member_dir_name(member_name)
    letters_dir = _member_letters_dir(member_name)
    json_path = letters_dir / "letters.json"
    member_lock = archive_root() / ".locks" / f"letters-{m_dir}.lock"
    with _locked_file(member_lock, timeout=120):
        stored = _archive_letters_by_id(get_archive_letters(m_dir))
        for item in sorted_results:
            if item.get("id") is None:
                continue
            key = str(item["id"])
            current = stored.setdefault(key, {})
            current.update({key: value for key, value in item.items() if key != "_media_download_failed"})
        merged = sorted(
            stored.values(),
            key=lambda item: item.get("created_at") or item.get("updated_at") or "",
            reverse=True,
        )
        _atomic_write_json(json_path, merged)

    return sorted_results
