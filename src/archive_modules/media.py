"""src/archive_modules/media.py — 归档媒体类型推断、本地复用、下载与路径解析。"""

from __future__ import annotations

import asyncio
from datetime import datetime
import hashlib
import os
from pathlib import Path
import re
import sys
import uuid

import httpx

from src.archive_modules.io_utils import (
    _fsync_directory,
    _member_root,
    _mkdir_durable,
    _month_dir,
    member_dir_name,
    parse_jst_datetime,
)
from src.logger import log_all

_EXT_MAP = {
    "image/jpeg":      ".jpg",
    "image/png":       ".png",
    "image/gif":       ".gif",
    "image/webp":      ".webp",
    "video/mp4":       ".mp4",
    "video/quicktime": ".mov",
    "audio/mp4":       ".m4a",
    "audio/mpeg":      ".mp3",
    "audio/ogg":       ".ogg",
    "audio/webm":      ".webm",
    "audio/x-m4a":     ".m4a",
    "audio/aac":       ".aac",
}


def _archive_mod():
    return sys.modules.get("src.archive")


def _get_member_root(m_name: str) -> Path:
    mod = _archive_mod()
    fn = getattr(mod, "_member_root", _member_root) if mod is not None else _member_root
    return fn(m_name)


def _get_media_sem():
    mod = _archive_mod()
    return getattr(mod, "_media_sem", None) if mod is not None else None


def _get_media_client():
    mod = _archive_mod()
    return getattr(mod, "_media_client", None) if mod is not None else None


def _media_subdir(msg_type: str) -> str:
    if msg_type in ("image", "picture"):
        return "images"
    if msg_type == "video":
        return "videos"
    if msg_type == "voice":
        return "audio"
    return "others"


def _guess_extension(url: str, content_type: str | None) -> str:
    if content_type:
        ct = content_type.split(";")[0].strip().lower()
        if ct in _EXT_MAP:
            return _EXT_MAP[ct]
    url_path = url.split("?")[0]
    ext = os.path.splitext(url_path)[1]
    if ext and len(ext) <= 5 and ext.isascii():
        return ext.lower()
    return ".bin"


def _sniff_content_type(path: Path, declared_type: str = "") -> str | None:
    """魔数嗅探：voice/video 的 URL 后缀经常是骗人的。

    M4A 与 MP4 共用 ``ftyp`` 容器头，消息业务类型在此处比容器头更可靠；
    明确声明为 voice/audio 时返回 ``audio/mp4``，避免归档把语音再次保存成
    ``.mp4``。
    """
    try:
        header = path.open("rb").read(12)
    except OSError:
        return None
    if header[4:8] == b"ftyp":
        if declared_type in {"voice", "audio", "record"}:
            return "audio/mp4"
        return "video/mp4"
    if header[:3] == b"ID3" or header[:2] == b"\xff\xfb":
        return "audio/mpeg"
    if header[:4] == b"RIFF":
        return "audio/wav"
    if header[:4] == b"OggS":
        return "audio/ogg"
    return None


def find_media_bytes_by_url(m_name: str, file_url: str) -> bytes | None:
    """根据成员名与媒体 URL 查找本地已有归档文件，返回字节内容。用于多通道直接复用已下载媒体。"""
    if not m_name or not file_url:
        return None
    root = _get_member_root(m_name)
    if not root.exists():
        return None

    # 从 URL 提取 msg_id（例如 /172506-20260827-1122 -> 172506）
    m_match = re.search(r'/(\d+)[-_]', file_url)
    msg_id = m_match.group(1) if m_match else ""
    if not msg_id:
        id_match = re.search(r'/(\d{4,})', file_url)
        msg_id = id_match.group(1) if id_match else ""

    # 优先从 SQLite 索引中直接根据 msg_id 查询本地已落盘文件相对路径（O(1) 秒级定位）
    if msg_id:
        mod = _archive_mod()
        conn = mod.init_db() if mod is not None else None
        if conn:
            try:
                m_dir = member_dir_name(m_name)
                cur = conn.cursor()
                cur.execute("SELECT local_file FROM messages WHERE member_dir = ? AND id = ?;", (m_dir, msg_id))
                row = cur.fetchone()
                if row and row[0]:
                    p = root / row[0]
                    if p.exists() and p.stat().st_size > 0:
                        return p.read_bytes()
            except Exception:  # nosec B110
                pass

    # 降级：按 URL 中的日期定位年月目录（如 20260827 -> 2026/08）
    d_match = re.search(r'[-_](\d{4})(\d{2})\d{2}', file_url)
    target_dirs = []
    if d_match:
        year_str, month_str = d_match.group(1), d_match.group(2)
        m_dir = root / year_str / month_str
        if m_dir.exists():
            target_dirs.append(m_dir)
        m_dir2 = root / (year_str + month_str)
        if m_dir2.exists():
            target_dirs.append(m_dir2)

    if not target_dirs:
        try:
            for y_dir in root.iterdir():
                if y_dir.is_dir():
                    for m_sub in y_dir.iterdir():
                        if m_sub.is_dir():
                            target_dirs.append(m_sub)
                    target_dirs.append(y_dir)
        except OSError:
            return None

    for m_dir in target_dirs:
        for sub in ("images", "videos", "audio", "others", "voice", "other"):
            sub_dir = m_dir / sub
            if not sub_dir.exists():
                continue
            try:
                for f in os.listdir(sub_dir):
                    if f.endswith(".tmp"):
                        continue
                    if msg_id and (f"_{msg_id}." in f or f"_{msg_id}_" in f or f.startswith(f"{msg_id}_") or f.endswith(f"_{msg_id}")):
                        p = sub_dir / f
                        if p.stat().st_size > 0:
                            return p.read_bytes()
            except OSError:
                pass
    return None


def _media_headers_for_message(m_name: str, msg: dict) -> dict[str, str] | None:
    """Resolve account authentication for a private source media URL."""
    try:
        from src.config.credentials import get_source_headers_for_account

        account_id = msg.get("account_id", "")
        group_type = msg.get("group_type", "")
        if not account_id or not group_type:
            from src.config.store import get_config

            for monitor in get_config().monitor.monitor_list:
                if monitor.get("m_name") == m_name or monitor.get("name") == m_name:
                    account_id = account_id or monitor.get("account_id", "")
                    group_type = group_type or monitor.get("group_type", "")
                    break
        if account_id and group_type:
            return get_source_headers_for_account(account_id, group_type)
    except Exception:  # nosec B110
        pass
    return None


async def _download_media(m_name: str, dt: datetime, msg: dict, headers: dict[str, str] | None = None) -> dict:
    """下载消息媒体，返回带 _local_file / _download_failed 字段的增量记录。"""
    file_url = msg.get("file", "")
    thumb_url = msg.get("thumbnail", "")
    msg_id = str(msg.get("id", "0"))
    ts = dt.strftime("%Y%m%d_%H%M%S")
    dest_dir = _month_dir(m_name, dt) / _media_subdir(msg.get("type", ""))
    _mkdir_durable(dest_dir)
    member_root = _get_member_root(m_name)

    # 已有本地文件（按 时间戳_id 前缀匹配，扩展名无关）→ 检查大小后直接复用
    for existing in os.listdir(dest_dir):
        if (
            existing.startswith(f"{ts}_{msg_id}.")
            or existing.startswith(f"{ts}_{msg_id}_")
            or f"_{msg_id}." in existing
            or f"_{msg_id}_" in existing
        ) and not existing.endswith(".tmp"):
            f_path = dest_dir / existing
            try:
                if f_path.stat().st_size > 0:
                    rel = f_path.relative_to(member_root).as_posix()
                    return {"id": msg.get("id"), "updated_at": msg.get("updated_at"), "_local_file": rel}
                else:
                    f_path.unlink(missing_ok=True)
            except OSError:
                pass

    tmp_path = dest_dir / f".{ts}_{hashlib.sha256(msg_id.encode('utf-8')).hexdigest()[:16]}-{uuid.uuid4().hex}.tmp"
    ok = False
    used_url = file_url
    sem = _get_media_sem()
    if sem is None:
        raise RuntimeError("archive.initialize() 未调用")

    # 自动解析账号凭据 headers（私有媒体资源需附带鉴权请求头）
    if not headers:
        headers = _media_headers_for_message(m_name, msg)

    # 优先下载主媒体文件；主文件失效/404 时若为图片且有缩略图则回退
    candidate_urls = [u for u in [file_url, thumb_url] if u]
    if not candidate_urls:
        return {"id": msg.get("id"), "updated_at": msg.get("updated_at"), "_download_failed": True}

    try:
        async with sem:
            client = _get_media_client()
            for u in candidate_urls:
                if ok:
                    break
                for attempt in range(3):
                    try:
                        if client is not None and not getattr(client, "is_closed", False):
                            resp = await client.get(u, headers=headers or {}, timeout=60, follow_redirects=True)
                        else:
                            async with httpx.AsyncClient(timeout=60, follow_redirects=True) as fallback_client:
                                resp = await fallback_client.get(u, headers=headers or {})

                        if resp.status_code == 200 and resp.content:
                            with open(tmp_path, "wb") as f:
                                f.write(resp.content)
                                f.flush()
                                os.fsync(f.fileno())
                            if tmp_path.exists() and tmp_path.stat().st_size > 0:
                                ok = True
                                used_url = u
                                break
                            else:
                                log_all(f"⚠️ 归档媒体下载为空文件 (第 {attempt+1} 次尝试): {u[:80]}", is_debug=True)
                        elif resp.status_code in (403, 404, 410):
                            log_all(f"⚠️ 归档媒体下载 HTTP {resp.status_code} (资源已失效或无权访问): {u[:80]}", is_debug=True)
                            break
                        else:
                            log_all(f"⚠️ 归档媒体下载 HTTP {resp.status_code} (第 {attempt+1} 次重试): {u[:80]}", is_debug=True)
                    except asyncio.CancelledError:
                        # 不吞掉停机/轮次超时取消；finally 会清理未完成的临时文件。
                        raise
                    except Exception as e:
                        log_all(f"⚠️ 归档媒体下载异常 (第 {attempt+1} 次重试): {u[:80]} — {type(e).__name__}: {e}", is_debug=True)
                    if attempt < 2:
                        await asyncio.sleep(1.0 * (attempt + 1))
    finally:
        # 取消发生在网络等待、信号量等待或文件写入期间时，确保 .tmp 不会
        # 被下一轮误认为可复用，也不会持续污染归档目录。
        if not ok:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    if not ok:
        return {"id": msg.get("id"), "updated_at": msg.get("updated_at"), "_download_failed": True}

    try:
        ext = _guess_extension(used_url, _sniff_content_type(tmp_path, str(msg.get("type", ""))))
        final_path = dest_dir / f"{ts}_{msg_id}{ext}"
        os.replace(tmp_path, final_path)
        _fsync_directory(final_path.parent)
    except asyncio.CancelledError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    rel = final_path.relative_to(member_root).as_posix()
    return {"id": msg.get("id"), "updated_at": msg.get("updated_at"), "_local_file": rel}


def resolve_local_media_path(member: dict, msg: dict) -> Path | None:
    """解析单条消息已落盘的本地归档媒体文件路径（供语音 AI 识别等下游免重复下载复用）。"""
    m_name = member.get("m_name", "") or member.get("name", "")
    if not m_name:
        return None
    member_root = _get_member_root(m_name)
    rel = str(msg.get("_local_file") or "").strip()
    if rel:
        candidate = member_root / rel
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        except OSError:
            pass

    ts_str = msg.get("published_at") or msg.get("updated_at", "")
    msg_id = str(msg.get("id") or "")
    if not ts_str or not msg_id:
        return None
    try:
        dt = parse_jst_datetime(ts_str)
    except (ValueError, TypeError):
        return None
    dest_dir = _month_dir(m_name, dt) / _media_subdir(str(msg.get("type", "")))
    if not dest_dir.is_dir():
        return None
    ts = dt.strftime("%Y%m%d_%H%M%S")
    try:
        for existing in os.listdir(dest_dir):
            if (
                existing.startswith(f"{ts}_{msg_id}")
                or f"_{msg_id}." in existing
                or f"_{msg_id}_" in existing
            ) and not existing.endswith(".tmp"):
                candidate = dest_dir / existing
                if candidate.is_file() and candidate.stat().st_size > 0:
                    return candidate
    except OSError:
        return None
    return None
