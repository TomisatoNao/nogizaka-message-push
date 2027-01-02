"""
src/webui_modules/archive/letters.py — 粉丝信件查询、同步与收藏服务
"""

from __future__ import annotations

import asyncio
import concurrent.futures
from urllib.parse import parse_qs

import httpx
from src import archive as _archive
from src import auth as _auth
from src.config.store import get_config
from src.webui_modules.archive.common import _send_json_resp
from src.webui_modules.auth_handlers import current_user


def _letter_actor(handler) -> str:
    user = current_user(handler)
    if user and user.get("username"):
        return str(user["username"])
    if not get_config().security.auth_enabled:
        return "local"
    return ""


async def sync_letters_payload_async(raw_m: str) -> tuple[dict, int]:
    """原生异步同步单成员粉丝信件（供 FastAPI 直接 await，零临时 asyncio.run）。"""
    clean_m = str(raw_m or "").strip()
    if not clean_m:
        return {"ok": False, "errors": ["缺少成员参数 member"]}, 400
    member = _archive.member_dir_name(clean_m)
    target_mem = None
    norm_raw = clean_m.replace(" ", "").replace("　", "").replace("_", "").lower()
    for m in get_config().monitor.monitor_list:
        m_name = m.get("m_name") or m.get("name", "")
        norm_m = m_name.replace(" ", "").replace("　", "").replace("_", "").lower()
        if norm_m == norm_raw or _archive.member_dir_name(m_name) == member:
            target_mem = m
            break
    if not target_mem:
        target_mem = {"name": clean_m, "m_name": clean_m}

    import tools.archive_letters as _al

    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            tot, nw, media_failed = await _al.sync_letters_for_member(target_mem, client)
        return {
            "ok": True,
            "member": member,
            "total": tot,
            "new": nw,
            "count": tot,
            "media_failed": media_failed,
        }, 200
    except Exception as e:
        from src.logger import log_all
        log_all(f"同步信件异常: {type(e).__name__}: {e}", is_error=True, exc=e)
        return {"ok": False, "errors": [f"同步信件异常: {type(e).__name__}"]}, 500


def handle_letters(handler, sub: str, guard_fn, read_body_json_fn) -> bool:
    """处理粉丝信件子路由，处理则返回 True，未命中返回 False。"""
    qs = parse_qs(handler.path.partition("?")[2])

    def qp(key: str, default: str = "") -> str:
        return (qs.get(key) or [default])[0]

    # 1. 粉丝信件列表
    if sub == "letters":
        if not guard_fn(need_admin=True):
            return True
        raw_m = qp("member")
        member = _archive.member_dir_name(raw_m) if raw_m else ""
        if not member or member in {".", ".."} or "/" in member or "\\" in member:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少成员参数 member"]}, 400)
            return True
        letters = _archive.get_archive_letters(member)
        username = _letter_actor(handler)
        favorite_ids = _auth.get_user_favorite_letter_ids(username, member) if username else set()
        grp = _archive.infer_member_group(member)
        slim = []
        for item in letters:
            loc = item.get("local_file") or ""
            if loc:
                rel_path = loc[len(member) + 1:] if loc.startswith(member + "/") else loc
                media_url = f"/api/archive/media/{member}/{rel_path}"
            else:
                media_url = None

            slim.append({
                "id": item.get("id"),
                "group_id": item.get("group_id"),
                "member_name": item.get("member_name"),
                "member_dir": item.get("member_dir"),
                "created_at": item.get("created_at"),
                "updated_at": item.get("updated_at"),
                "text": item.get("text", ""),
                "file_url": item.get("file_url"),
                "media_url": media_url,
                "thumbnail_url": item.get("thumbnail_url"),
                "is_favorite": str(item.get("id")) in favorite_ids,
            })
        _send_json_resp(handler, {"ok": True, "member": member, "group": grp, "total": len(slim), "letters": slim})
        return True

    # 2. 粉丝信件同步
    if sub == "letters_sync":
        if not guard_fn(need_admin=True):
            return True
        raw_m = qp("member")
        if not raw_m:
            body = read_body_json_fn()
            if body and isinstance(body, dict):
                raw_m = body.get("member")
        if not raw_m:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少成员参数 member"]}, 400)
            return True
        member = _archive.member_dir_name(raw_m)
        target_mem = None
        norm_raw = raw_m.replace(" ", "").replace("　", "").replace("_", "").lower()
        for m in get_config().monitor.monitor_list:
            m_name = m.get("m_name") or m.get("name", "")
            norm_m = m_name.replace(" ", "").replace("　", "").replace("_", "").lower()
            if norm_m == norm_raw or _archive.member_dir_name(m_name) == member:
                target_mem = m
                break
        if not target_mem:
            target_mem = {"name": raw_m, "m_name": raw_m}

        import tools.archive_letters as _al

        async def _do_sync():
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                return await _al.sync_letters_for_member(target_mem, client)

        try:
            try:
                _loop = asyncio.get_running_loop()
            except RuntimeError:
                _loop = None

            if _loop and _loop.is_running():
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as _pool:
                    tot, nw, media_failed = _pool.submit(asyncio.run, _do_sync()).result(timeout=60)
            else:
                tot, nw, media_failed = asyncio.run(_do_sync())
            _send_json_resp(handler, {"ok": True, "member": member, "total": tot, "new": nw, "count": tot, "media_failed": media_failed})
        except Exception as e:
            _send_json_resp(handler, {"ok": False, "errors": [f"同步信件异常: {e}"]}, 500)
        return True

    # 3. 粉丝信件收藏切换
    if sub == "letters/favorite":
        if not guard_fn(need_admin=True):
            return True
        body = read_body_json_fn()
        if body is None:
            return True
        if not isinstance(body, dict):
            _send_json_resp(handler, {"ok": False, "errors": ["请求体必须是 JSON 对象"]}, 400)
            return True
        raw_id = body.get("id")
        if isinstance(raw_id, bool) or not isinstance(raw_id, (str, int)):
            raw_id = None
        try:
            letter_id = int(str(raw_id).strip()) if raw_id is not None else 0
        except (TypeError, ValueError):
            letter_id = 0
        if letter_id <= 0:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少 letter id"]}, 400)
            return True
        is_fav = body.get("is_favorite")
        if not isinstance(is_fav, bool):
            _send_json_resp(handler, {"ok": False, "errors": ["is_favorite 必须是布尔值"]}, 400)
            return True

        raw_member = body.get("member")
        if raw_member is None or raw_member == "":
            raw_member = qp("member")
        if raw_member is not None and not isinstance(raw_member, str):
            _send_json_resp(handler, {"ok": False, "errors": ["member 必须是字符串"]}, 400)
            return True
        raw_member = raw_member.strip() if isinstance(raw_member, str) else ""
        member = _archive.member_dir_name(raw_member) if raw_member else _archive.get_archive_letter_member_dir(letter_id)
        if not member:
            _send_json_resp(handler, {"ok": False, "errors": ["未找到信件"]}, 404)
            return True
        exists = any(
            str(item.get("id")) == str(letter_id)
            for item in _archive.get_archive_letters(member)
        )
        if not exists:
            _send_json_resp(handler, {"ok": False, "errors": ["未找到信件"]}, 404)
            return True

        username = _letter_actor(handler)
        if not username:
            _send_json_resp(handler, {"ok": False, "errors": ["请先登录账号后再收藏信件"]}, 401)
            return True
        result = _auth.set_user_letter_favorite(username, member, letter_id, is_fav)
        if not result.get("ok"):
            _send_json_resp(handler, {"ok": False, "errors": [result.get("error", "操作失败")]}, 500)
            return True
        _send_json_resp(handler, {"ok": True, "id": letter_id, "is_favorite": is_fav})
        return True

    return False
