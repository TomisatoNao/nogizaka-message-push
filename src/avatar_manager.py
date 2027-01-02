# ============================================================
# avatar_manager.py — 坂道官方成员与博客作者头像本地缓存及数据库持久化
# ============================================================
from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

import httpx
from bs4 import BeautifulSoup
from src.logger import log_all

AVATAR_DIR = Path("data/avatars")
AVATAR_DB_PATH = Path("data/archive/archive.db")
_ALLOWED_GROUP_KEYS = frozenset({
    "nogizaka",
    "nogizaka46",
    "sakurazaka",
    "sakurazaka46",
    "hinatazaka",
    "hinatazaka46",
    "yodel",
    "msg",
    "general",
})

_lock = asyncio.Lock()
_AVATAR_SCHEMA_LOCK = threading.Lock()
_INITIALIZED_AVATAR_DBS: set[str] = set()
_AVATAR_MAP_LOCK = threading.Lock()
_AVATAR_MAP_TTL_SECONDS = 60.0
_AVATAR_MAP_CACHE: tuple[tuple[str, str], float, dict[str, str]] | None = None


def clear_avatar_map_cache() -> None:
    """Clear the cached member avatar web-path mapping."""
    global _AVATAR_MAP_CACHE
    with _AVATAR_MAP_LOCK:
        _AVATAR_MAP_CACHE = None


def _resolve_within_avatar_dir(path: Path) -> Path | None:
    """Resolve ``path`` and ensure it stays strictly inside ``AVATAR_DIR``."""
    try:
        root = AVATAR_DIR.resolve()
        resolved = path.resolve()
        if resolved.is_relative_to(root):
            return resolved
    except (OSError, ValueError):
        return None
    return None


def _is_safe_group_key(group_key: str) -> bool:
    """Allow only known group identifiers without path separators or traversal."""
    normalized = (group_key or "").strip().lower()
    if not normalized:
        return False
    if "/" in normalized or "\\" in normalized or ".." in normalized:
        return False
    return normalized in _ALLOWED_GROUP_KEYS


def get_avatar_db() -> sqlite3.Connection:
    """初始化并返回包含 member_avatars 的数据库连接。"""
    AVATAR_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(AVATAR_DB_PATH), timeout=60.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        db_key = str(AVATAR_DB_PATH.resolve())
    except OSError:
        db_key = str(AVATAR_DB_PATH)
    if db_key not in _INITIALIZED_AVATAR_DBS or not AVATAR_DB_PATH.exists():
        with _AVATAR_SCHEMA_LOCK:
            if db_key not in _INITIALIZED_AVATAR_DBS:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA synchronous=NORMAL;")
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS member_avatars (
                        group_key TEXT NOT NULL,
                        name TEXT NOT NULL,
                        display_name TEXT NOT NULL,
                        avatar_url TEXT NOT NULL,
                        local_file TEXT DEFAULT '',
                        updated_at REAL NOT NULL,
                        PRIMARY KEY (group_key, name)
                    );
                """)
                conn.commit()
                if len(_INITIALIZED_AVATAR_DBS) >= 64:
                    _INITIALIZED_AVATAR_DBS.clear()
                _INITIALIZED_AVATAR_DBS.add(db_key)
    return conn


def _norm_name(name: str) -> str:
    """规范化成员姓名（去空格、下划线、全角空格）。"""
    return (name or "").replace(" ", "").replace("　", "").replace("_", "").strip()


def _safe_filename(name: str) -> str:
    """生成安全的文件名。"""
    return re.sub(r'[\\/:*?"<>|#%&\s]', '_', name)


async def _download_avatar(client: httpx.AsyncClient, url: str, group_key: str, norm_name: str) -> str:
    """下载单个头像到 data/avatars/{group_key}/{norm_name}.jpg。"""
    group_key = (group_key or "").strip().lower()
    if not url or not _is_safe_group_key(group_key) or not norm_name:
        return ""
    try:
        dest_dir = AVATAR_DIR / group_key
        if _resolve_within_avatar_dir(dest_dir) is None:
            return ""
        dest_dir.mkdir(parents=True, exist_ok=True)

        ext = url.rsplit(".", 1)[-1].split("?")[0].lower()
        if ext not in ("jpg", "jpeg", "png", "gif", "webp"):
            ext = "jpg"
        fname = f"{_safe_filename(norm_name)}.{ext}"
        fpath = dest_dir / fname
        if _resolve_within_avatar_dir(fpath) is None:
            return ""

        # 如果本地已存在且文件大小 > 500 字节，直接复用
        if fpath.exists() and fpath.stat().st_size > 500:
            return f"{group_key}/{fname}"

        r = await client.get(url, timeout=15, follow_redirects=True, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": "https://www.nogizaka46.com/" if "nogizaka" in group_key else "https://sakurazaka46.com/",
        })
        if r.status_code == 200 and len(r.content) > 200:
            fpath.write_bytes(r.content)
            return f"{group_key}/{fname}"
    except Exception as e:
        log_all(f"⚠️ 下载头像失败 ({group_key} - {norm_name}): {e}", is_debug=True)
    return ""


# ──────────────────────────────────────────────
# 官方网站头像抓取引擎
# ──────────────────────────────────────────────

async def fetch_nogizaka_avatars(client: httpx.AsyncClient) -> list[dict]:
    """从乃木坂46 官方 API 获取全部成员公式写真头像。"""
    url = "https://www.nogizaka46.com/s/n46/api/list/member"
    results = []
    try:
        r = await client.get(url, headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
        }, timeout=15)
        text = re.sub(r"^\w+\(", "", r.text).rstrip(");")
        data = json.loads(text)
        for m in data.get("data", []):
            name = (m.get("name") or "").strip()
            img = (m.get("img") or "").strip()
            if name and img:
                results.append({
                    "group_key": "nogizaka",
                    "name": _norm_name(name),
                    "display_name": name,
                    "avatar_url": img,
                })
    except Exception as e:
        log_all(f"⚠️ 获取乃木坂官方头像列表异常: {e}", is_debug=True)
    return results


async def fetch_sakurazaka_avatars(client: httpx.AsyncClient) -> list[dict]:
    """从樱坂46 官方成员名录获取全体成员写真头像。"""
    url = "https://sakurazaka46.com/s/s46/search/artist?ima=0000"
    results = []
    try:
        r = await client.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        for li in soup.find_all("li", class_="box"):
            p_name = li.find(class_="name")
            img = li.find("img")
            if p_name and img:
                name = p_name.text.strip()
                src = img.get("src", "").strip()
                if src:
                    if src.startswith("/"):
                        src = "https://sakurazaka46.com" + src
                    results.append({
                        "group_key": "sakurazaka",
                        "name": _norm_name(name),
                        "display_name": name,
                        "avatar_url": src,
                    })
    except Exception as e:
        log_all(f"⚠️ 获取樱坂官方头像列表异常: {e}", is_debug=True)
    return results


async def fetch_hinatazaka_avatars(client: httpx.AsyncClient) -> list[dict]:
    """从日向坂46 官方成员名录及博客作者页面获取全体成员与作者头像（含 ポカ）。"""
    results = []
    seen = set()

    # 1. 官方成员名录
    url_artist = "https://www.hinatazaka46.com/s/official/search/artist?ima=0000"
    try:
        r = await client.get(url_artist, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        for li in soup.find_all("li", class_="p-member__item"):
            div_name = li.find(class_="c-member__name")
            img = li.find("img")
            if div_name and img:
                name = div_name.text.strip()
                src = img.get("src", "").strip()
                if src:
                    if src.startswith("//"):
                        src = "https:" + src
                    elif src.startswith("/"):
                        src = "https://www.hinatazaka46.com" + src
                    norm = _norm_name(name)
                    if norm not in seen:
                        seen.add(norm)
                        results.append({
                            "group_key": "hinatazaka",
                            "name": norm,
                            "display_name": name,
                            "avatar_url": src,
                        })
    except Exception as e:
        log_all(f"⚠️ 获取日向坂官方头像列表异常: {e}", is_debug=True)

    # 2. 官方博客作者页面（捕获 ポカ 等特别作者）
    url_diary = "https://www.hinatazaka46.com/s/official/diary/member?ima=0000"
    try:
        r = await client.get(url_diary, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        for a_tag in soup.find_all("a", href=re.compile(r"ct=\d+")):
            name_div = a_tag.find(class_="c-blog-face__name")
            face_div = a_tag.find(class_="c-blog-face__item")
            if name_div:
                name = name_div.text.strip()
                norm = _norm_name(name)
                src = ""
                if face_div:
                    style = face_div.get("style", "")
                    m_bg = re.search(r"url\((.*?)\)", style)
                    if m_bg:
                        src = m_bg.group(1).strip("'\"")
                if not src and norm in ("ポカ", "poka"):
                    src = "https://cdn.hinatazaka46.com/images/14/1e6/c3049a93d54c3f9a8ded4694e158b/200_200_102400.jpg"
                if src and norm not in seen:
                    seen.add(norm)
                    if src.startswith("//"):
                        src = "https:" + src
                    elif src.startswith("/"):
                        src = "https://www.hinatazaka46.com" + src
                    results.append({
                        "group_key": "hinatazaka",
                        "name": norm,
                        "display_name": name,
                        "avatar_url": src,
                    })
    except Exception as e:
        log_all(f"⚠️ 获取日向坂博客作者头像列表异常: {e}", is_debug=True)

    # 确保 ポカ 保底存在
    if "ポカ" not in seen:
        results.append({
            "group_key": "hinatazaka",
            "name": "ポカ",
            "display_name": "ポカ",
            "avatar_url": "https://cdn.hinatazaka46.com/images/14/1e6/c3049a93d54c3f9a8ded4694e158b/200_200_102400.jpg",
        })

    return results


# ──────────────────────────────────────────────
# 头像保存与批量同步
# ──────────────────────────────────────────────

def save_member_avatar_record(group_key: str, name: str, display_name: str, avatar_url: str, local_file: str = "") -> None:
    """持久化保存单条成员头像记录至 SQLite。"""
    group_key = (group_key or "").strip().lower()
    if not _is_safe_group_key(group_key) or not name or not avatar_url:
        return
    if local_file and _resolve_within_avatar_dir(AVATAR_DIR / local_file) is None:
        return
    norm = _norm_name(name)
    disp = display_name or name
    now_ts = time.time()
    conn = get_avatar_db()
    try:
        with conn:
            conn.execute("""
                INSERT INTO member_avatars (group_key, name, display_name, avatar_url, local_file, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(group_key, name) DO UPDATE SET
                    display_name = excluded.display_name,
                    avatar_url = excluded.avatar_url,
                    local_file = CASE WHEN excluded.local_file != '' THEN excluded.local_file ELSE member_avatars.local_file END,
                    updated_at = excluded.updated_at;
            """, (group_key, norm, disp, avatar_url, local_file, now_ts))
        clear_avatar_map_cache()
    except Exception as e:
        log_all(f"⚠️ 保存头像记录失败: {e}", is_debug=True)
    finally:
        conn.close()


async def sync_all_avatars(force: bool = False) -> dict[str, int]:
    """并发同步并下载所有官方网站头像 + 消息账号头像（带 3 天智能缓存，避免每次启动重复网络请求）。"""
    async with _lock:
        conn = get_avatar_db()
        try:
            row = conn.execute("SELECT COUNT(*), MAX(updated_at) FROM member_avatars WHERE local_file != ''").fetchone()
            count = row[0] or 0
            max_updated = row[1] or 0.0
            now_ts = time.time()
            # 若已有 50+ 个成员头像且最近 3 天内已同步过，直接复用本地缓存
            if not force and count >= 50 and (now_ts - max_updated < 86400 * 3):
                log_all(f"✨ 成员与博客头像已就绪（已命中本地缓存，共 {count} 位成员）")
                return {"total": count, "downloaded": count}
        except Exception:  # nosec B110
            pass
        finally:
            conn.close()

        counts = {"total": 0, "downloaded": 0}
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            # 1. 抓取三坂官网头像列表
            nogi_list, sakura_list, hinata_list = await asyncio.gather(
                fetch_nogizaka_avatars(client),
                fetch_sakurazaka_avatars(client),
                fetch_hinatazaka_avatars(client),
                return_exceptions=False,
            )
            all_official = nogi_list + sakura_list + hinata_list
            counts["total"] = len(all_official)

            # 2. 并发下载与数据库更新
            sem = asyncio.Semaphore(10)

            async def _process_item(item: dict):
                async with sem:
                    g_key = item["group_key"]
                    norm = item["name"]
                    disp = item["display_name"]
                    url = item["avatar_url"]
                    local_f = await _download_avatar(client, url, g_key, norm)
                    save_member_avatar_record(g_key, norm, disp, url, local_f)
                    if local_f:
                        counts["downloaded"] += 1

            tasks = [_process_item(item) for item in all_official]
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

        clear_avatar_map_cache()
        log_all(f"✨ 成员与博客头像同步完成：已索引 {counts['total']} 位成员，成功缓存 {counts['downloaded']} 张本地头像")
        return counts


def get_member_avatar_path(name: str, group_key: str = "") -> Optional[str]:
    """查询指定成员/作者的本地头像文件路径（相对于 data/avatars/）。"""
    if not name:
        return None
    group_key = (group_key or "").strip().lower()
    if group_key and not _is_safe_group_key(group_key):
        return None
    norm = _norm_name(name)
    conn = get_avatar_db()
    try:
        if group_key:
            row = conn.execute("""
                SELECT local_file, avatar_url FROM member_avatars
                WHERE name = ? AND group_key = ?
            """, (norm, group_key)).fetchone()
        else:
            row = conn.execute("""
                SELECT local_file, avatar_url FROM member_avatars
                WHERE name = ?
                ORDER BY CASE WHEN local_file != '' THEN 0 ELSE 1 END
                LIMIT 1
            """, (norm,)).fetchone()

        if row:
            local_file = row[0]
            if local_file:
                resolved_local = _resolve_within_avatar_dir(AVATAR_DIR / local_file)
                if resolved_local is not None and resolved_local.exists() and resolved_local.stat().st_size > 500:
                    return local_file
            remote_url = row[1]
            if remote_url and remote_url.startswith("http"):
                try:
                    from src.security.primitives import download_url_bounded
                    target_grp = group_key or "general"
                    if not _is_safe_group_key(target_grp):
                        return None
                    dest_dir = AVATAR_DIR / target_grp
                    if _resolve_within_avatar_dir(dest_dir) is None:
                        return None
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    ext = remote_url.rsplit(".", 1)[-1].split("?")[0].lower()
                    if ext not in ("jpg", "jpeg", "png", "webp"):
                        ext = "jpg"
                    fname = f"{_safe_filename(norm)}.{ext}"
                    fpath = dest_dir / fname
                    if _resolve_within_avatar_dir(fpath) is None:
                        return None
                    content = download_url_bounded(
                        remote_url,
                        max_bytes=10 * 1024 * 1024,
                        timeout=5.0,
                        headers={
                            "User-Agent": "Mozilla/5.0",
                            "Referer": "https://www.nogizaka46.com/" if "nogizaka" in target_grp else "https://sakurazaka46.com/",
                        },
                        allow_private_ips=False,
                    )
                    if len(content) > 200:
                        fpath.write_bytes(content)
                        rel = f"{target_grp}/{fname}"
                        save_member_avatar_record(target_grp, norm, norm, remote_url, rel)
                        return rel
                except Exception:
                    pass
    except Exception:  # nosec B110
        pass
    finally:
        conn.close()

    # 兜底：直接按常规命名查找本地文件
    for g in ([group_key] if group_key else ["nogizaka", "sakurazaka", "hinatazaka", "yodel", "msg"]):
        for ext in ("jpg", "png", "webp", "jpeg"):
            cand = AVATAR_DIR / g / f"{_safe_filename(norm)}.{ext}"
            resolved_cand = _resolve_within_avatar_dir(cand)
            if resolved_cand is not None and resolved_cand.exists() and resolved_cand.stat().st_size > 500:
                return f"{g}/{_safe_filename(norm)}.{ext}"
    return None


def get_member_avatar_map() -> dict[str, str]:
    """返回全站成员规范名到本地头像 Web 路径的映射字典（带 60s TTL 内存缓存）。"""
    global _AVATAR_MAP_CACHE
    try:
        cache_key = (str(AVATAR_DB_PATH.resolve()), str(AVATAR_DIR.resolve()))
    except OSError:
        cache_key = (str(AVATAR_DB_PATH), str(AVATAR_DIR))
    now_mono = time.monotonic()
    with _AVATAR_MAP_LOCK:
        if (
            _AVATAR_MAP_CACHE is not None
            and _AVATAR_MAP_CACHE[0] == cache_key
            and (now_mono - _AVATAR_MAP_CACHE[1]) < _AVATAR_MAP_TTL_SECONDS
        ):
            return dict(_AVATAR_MAP_CACHE[2])

    conn = get_avatar_db()
    res: dict[str, str] = {}
    try:
        rows = conn.execute("""
            SELECT name, group_key, local_file, avatar_url FROM member_avatars
        """).fetchall()
        for r in rows:
            name, g_key, local_f, remote_url = r[0], r[1], r[2], r[3]
            if local_f and (AVATAR_DIR / local_f).exists() and (AVATAR_DIR / local_f).stat().st_size > 500:
                res[f"{g_key}:{name}"] = f"/api/archive/avatar?group={g_key}&name={name}"
                res[name] = f"/api/archive/avatar?group={g_key}&name={name}"
            elif remote_url:
                res[f"{g_key}:{name}"] = f"/api/archive/avatar?group={g_key}&name={name}"
                res[name] = f"/api/archive/avatar?group={g_key}&name={name}"
    except Exception:  # nosec B110
        pass
    finally:
        conn.close()
    with _AVATAR_MAP_LOCK:
        _AVATAR_MAP_CACHE = (cache_key, time.monotonic(), res)
    return dict(res)
