"""
src/webui_modules/archive/messages.py — 成员消息归档、检索、标签与头像服务
"""

from __future__ import annotations

from collections.abc import Mapping
import os
import uuid
from urllib.parse import parse_qs, unquote

from src import archive as _archive
from src import auth as _auth
from src.audit import record_event
from src.config.store import get_config
from src.webui_modules.archive.common import (
    ARCHIVE_TYPES,
    _send_json_resp,
)
from src.webui_modules.auth_handlers import current_user, get_client_ip
from src.webui_modules.media_service import serve_file_range


def handle_messages(handler, sub: str, guard_fn, read_body_json_fn) -> bool:
    """处理消息归档相关子路由，处理则返回 True，未命中返回 False。"""
    qs = parse_qs(handler.path.partition("?")[2])

    def qp(key: str, default: str = "") -> str:
        return (qs.get(key) or [default])[0]

    # 1. 头像服务
    if sub == "avatar":
        name = qp("name")
        group = qp("group")
        is_raw = qp("raw") == "1"
        from src import avatar_manager
        rel_path = avatar_manager.get_member_avatar_path(name, group)
        if rel_path:
            avatar_root = avatar_manager.AVATAR_DIR.resolve()
            try:
                full_path = (avatar_manager.AVATAR_DIR / rel_path).resolve()
                is_within_root = full_path.is_relative_to(avatar_root)
            except (OSError, ValueError):
                is_within_root = False
            if is_within_root and full_path.is_file():
                if not is_raw:
                    from src.webui_modules.archive.thumbnails import get_or_create_thumbnail
                    thumb_path = get_or_create_thumbnail(full_path, max_width=160, quality=85)
                    if thumb_path and thumb_path.is_file():
                        serve_file_range(handler, thumb_path, cache_control="public, max-age=31536000, immutable")
                        return True
                serve_file_range(handler, full_path, cache_control="public, max-age=2592000")
                return True
        _send_json_resp(handler, {"ok": False, "errors": ["Avatar not found"]}, 404)
        return True

    # 2. 成员列表
    if sub == "members":
        members = []
        monitor_map = {}
        for m in get_config().monitor.monitor_list:
            if not isinstance(m, Mapping):
                continue
            display = str(m.get("m_name") or m.get("name") or "").strip()
            norm = display.replace(" ", "").replace("　", "").replace("_", "")
            if not norm:
                continue
            monitor_map[norm] = {
                "display": display,
                "group": str(m.get("group_type") or "").strip(),
            }

        from src import avatar_manager
        avatar_map = avatar_manager.get_member_avatar_map()
        from src.sakamichi_roster import get_member_sort_tuple

        raw_members = _archive.list_members()
        letter_counts = _archive.get_letters_counts(raw_members)
        for name in raw_members:
            months = _archive.list_months(name)
            norm = name.replace(" ", "").replace("　", "").replace("_", "")
            info = monitor_map.get(norm) or {}
            display = info.get("display") or name.replace("_", " ")
            group = info.get("group") or _archive.infer_member_group(name)
            avatar = avatar_map.get(f"{group}:{norm}") or avatar_map.get(norm) or ""
            members.append({
                "name": name,
                "display": display,
                "group": group,
                "avatar": avatar,
                "months": len(months),
                "total": sum(m["count"] for m in months),
                "letters_total": letter_counts.get(name, 0),
            })

        members.sort(key=lambda x: get_member_sort_tuple(x["group"], x["name"]))

        # 归档浏览器需要保留数据库里的全量历史成员，但回填工具只能针对
        # 当前 config.MONITOR_LIST 中的成员。两者故意分成两个字段，避免
        # 前端再次把历史归档成员误当成当前监控目标。
        archived_by_norm = {
            str(item.get("name") or "").replace(" ", "").replace("　", "").replace("_", ""): item
            for item in members
            if item.get("name")
        }
        monitor_members = []
        monitor_seen = set()
        for raw in get_config().monitor.monitor_list:
            if not isinstance(raw, Mapping):
                continue
            display = str(raw.get("m_name") or raw.get("name") or "").strip()
            norm = display.replace(" ", "").replace("　", "").replace("_", "")
            if not norm or norm in monitor_seen:
                continue
            monitor_seen.add(norm)
            archived = archived_by_norm.get(norm) or {}
            group = str(raw.get("group_type") or archived.get("group") or "").strip()
            monitor_members.append({
                # 使用 config 中的成员名作为回填参数；backfill_archive.py
                # 会按 m_name / m_id 在 MONITOR_LIST 中解析，不依赖归档目录名。
                "name": display,
                "display": display,
                "group": group,
                "avatar": archived.get("avatar") or avatar_map.get(f"{group}:{norm}") or avatar_map.get(norm) or "",
                "months": int(archived.get("months", 0) or 0),
                "total": int(archived.get("total", 0) or 0),
                "letters_total": int(archived.get("letters_total", 0) or 0),
            })
        monitor_members.sort(key=lambda x: get_member_sort_tuple(x["group"], x["name"]))

        _send_json_resp(handler, {
            "ok": True,
            "members": members,
            "monitor_members": monitor_members,
        })
        return True

    # 3. 月份列表
    if sub == "months":
        raw_m = qp("member")
        if not raw_m:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少成员参数 member"]}, 400)
            return True
        member = _archive.member_dir_name(raw_m)
        if not member or member not in _archive.list_members():
            _send_json_resp(handler, {"ok": False, "errors": [f"未归档的成员: {raw_m!r}"]}, 404)
            return True

        type_filter = qp("type")
        wanted = None
        if type_filter:
            if type_filter not in ARCHIVE_TYPES:
                _send_json_resp(handler, {"ok": False, "errors": [f"未知类型: {type_filter!r}"]}, 400)
                return True
            wanted = {"picture", "image"} if type_filter in ("picture", "image") else {type_filter}

        fav_raw = qp("favorite")
        is_fav = fav_raw.lower() in {"1", "true", "yes"} if fav_raw else False
        fav_ids = None
        if is_fav:
            user = current_user(handler)
            if not user and not get_config().security.auth_enabled:
                user = {"username": "local", "role": "admin"}
            if user and user.get("username"):
                fav_ids = _auth.get_user_favorite_message_ids(user["username"], member)
            else:
                fav_ids = set()

        months_data = _archive.list_months(member, type_filter=wanted, id_filter=fav_ids)
        _send_json_resp(handler, {"ok": True, "member": member, "months": months_data})
        return True

    # 4. 消息分页
    if sub == "messages":
        raw_m = qp("member")
        if not raw_m:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少成员参数 member"]}, 400)
            return True
        member = _archive.member_dir_name(raw_m)
        if not member or member not in _archive.list_members():
            _send_json_resp(handler, {"ok": False, "errors": [f"未归档的成员: {raw_m!r}"]}, 404)
            return True
        try:
            year, month = int(qp("year")), int(qp("month"))
            page = max(1, int(qp("page", "1")))
            per_page = min(200, max(1, int(qp("per_page", "50"))))
        except ValueError:
            _send_json_resp(handler, {"ok": False, "errors": ["year/month/page 必须是数字"]}, 400)
            return True

        # 保持未带参数的旧 API 为升序；网页端显式请求 desc 以首屏展示最新消息。
        order = qp("order", "asc").strip().lower()
        if order not in {"asc", "desc"}:
            _send_json_resp(handler, {"ok": False, "errors": ["order 必须是 asc 或 desc"]}, 400)
            return True

        type_filter = qp("type")
        fav_raw = qp("favorite")
        is_fav = fav_raw.lower() in {"1", "true", "yes"} if fav_raw else False

        msgs = _archive.load_month(member, year, month)
        if type_filter:
            if type_filter not in ARCHIVE_TYPES:
                _send_json_resp(handler, {"ok": False, "errors": [f"未知类型: {type_filter!r}"]}, 400)
                return True
            wanted = {"picture", "image"} if type_filter in ("picture", "image") else {type_filter}
            msgs = [m for m in msgs if m.get("type") in wanted]

        req_user = current_user(handler)
        if not req_user and not get_config().security.auth_enabled:
            req_user = {"username": "local", "role": "admin"}

        if is_fav:
            if req_user and req_user.get("username"):
                fav_ids = _auth.get_user_favorite_message_ids(req_user["username"], member)
                msgs = [m for m in msgs if str(m.get("id")) in fav_ids]
            else:
                msgs = []

        if order == "desc":
            msgs.reverse()

        show_auto_tags = get_config().translation.enable_image_tagging
        total = len(msgs)
        start = (page - 1) * per_page
        grp = _archive.infer_member_group(member)
        paged_msgs = msgs[start:start + per_page]

        # 批量附带当前登录用户的收藏/点赞状态
        req_user = current_user(handler)
        if not req_user and not get_config().security.auth_enabled:
            req_user = {"username": "local", "role": "admin"}
        interactions = {}
        if req_user and req_user.get("username"):
            msg_ids = [str(m.get("id")) for m in paged_msgs if m.get("id")]
            try:
                interactions = _auth.get_user_message_interactions(req_user["username"], msg_ids, member_dir=member)
            except TypeError:
                interactions = _auth.get_user_message_interactions(req_user["username"], msg_ids)

        slim = [{
            "id": m.get("id"),
            "state": m.get("state", "published"),
            "type": m.get("type"),
            "text": m.get("text", ""),
            "translation": m.get("_translation", ""),
            "tags": m.get("_tags", "") if show_auto_tags else "",
            "custom_tags": m.get("_custom_tags", ""),
            "published_at": m.get("published_at") or m.get("updated_at", ""),
            "upload_at": _archive.extract_upload_time(m),
            "group": grp,
            "media_url": f"/api/archive/media/{member}/{m['_local_file']}" if m.get("_local_file") else None,
            "download_failed": bool(m.get("_download_failed")),
            "w": m.get("thumbnail_width"),
            "h": m.get("thumbnail_height"),
            "is_favorite": interactions.get(str(m.get("id")), {}).get("is_favorite", False),
            "is_liked": interactions.get(str(m.get("id")), {}).get("is_liked", False),
        } for m in paged_msgs]

        _send_json_resp(handler, {
            "ok": True, "member": member, "group": grp, "year": year, "month": month,
            "total": total, "page": page, "order": order,
            "total_pages": max(1, -(-total // per_page)), "messages": slim,
        })
        return True

    # 4.1 消息收藏与点赞状态切换（仅限有账号已登录用户）
    if sub in ("message/interaction", "message/star"):
        user = current_user(handler)
        if not user and not get_config().security.auth_enabled:
            user = {"username": "local", "role": "admin"}
        if not user or not user.get("username"):
            _send_json_resp(handler, {"ok": False, "errors": ["请先登录账号后再进行收藏或点赞操作"]}, 401)
            return True

        body = read_body_json_fn()
        if body is None:
            return True
        if not isinstance(body, dict):
            _send_json_resp(handler, {"ok": False, "errors": ["请求体必须是 JSON 对象"]}, 400)
            return True

        msg_id = str(body.get("message_id") or body.get("id") or "").strip()
        if not msg_id:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少 message_id"]}, 400)
            return True

        action = str(body.get("action") or "favorite").strip().lower()
        if action not in {"favorite", "like"}:
            _send_json_resp(handler, {"ok": False, "errors": [f"未知操作类型: {action!r}"]}, 400)
            return True

        val_raw = body.get("value", True)
        val = val_raw if isinstance(val_raw, bool) else str(val_raw).lower() in {"1", "true", "yes", "on"}

        raw_m = str(body.get("member") or body.get("member_name") or "").strip()
        member = _archive.member_dir_name(raw_m) if raw_m else ""
        res = _auth.set_user_message_interaction(
            username=user["username"],
            message_id=msg_id,
            member_dir=member,
            member_name=raw_m or member,
            action=action,
            value=val,
        )
        if not res.get("ok"):
            _send_json_resp(handler, {"ok": False, "errors": [res.get("error", "操作失败")]}, 500)
            return True

        try:
            source_ip = get_client_ip(handler)
            record_event(
                f"archive.message.{action}",
                outcome="success",
                actor=user.get("username"),
                source_ip=source_ip,
                target=f"{member}/{msg_id}" if member else msg_id,
                details={"value": val},
            )
        except Exception:
            pass

        _send_json_resp(handler, {
            "ok": True,
            "message_id": msg_id,
            "action": action,
            "is_favorite": res["is_favorite"],
            "is_liked": res["is_liked"],
        })
        return True

    # 4.2 消息收藏与点赞列表全历史筛选（仅限有账号已登录用户）
    if sub in ("messages/interactions", "messages/starred"):
        user = current_user(handler)
        if not user and not get_config().security.auth_enabled:
            user = {"username": "local", "role": "admin"}
        if not user or not user.get("username"):
            _send_json_resp(handler, {"ok": False, "errors": ["请先登录账号后再查看收藏或点赞消息"]}, 401)
            return True

        action = str(qp("action") or qp("filter") or qp("type") or "favorite").strip().lower()
        if action not in {"favorite", "like"}:
            action = "favorite"

        raw_m = qp("member")
        member_dir = _archive.member_dir_name(raw_m) if raw_m else ""

        try:
            page = max(1, int(qp("page", "1")))
            per_page = min(200, max(1, int(qp("per_page", "50"))))
        except ValueError:
            _send_json_resp(handler, {"ok": False, "errors": ["page/per_page 必须是数字"]}, 400)
            return True

        order = qp("order", "desc").strip().lower()
        if order not in {"asc", "desc"}:
            order = "desc"

        records, total = _auth.list_user_interacted_messages(
            username=user["username"],
            action=action,
            member_dir=member_dir,
            page=page,
            per_page=per_page,
            order=order,
        )

        msg_ids = [r["message_id"] for r in records]
        loaded_msgs = _archive.load_messages_by_ids(member_dir if member_dir else None, msg_ids)
        loaded_map = {(str(m.get("_member_dir") or ""), str(m.get("id"))): m for m in loaded_msgs}
        id_fallback_map = {str(m.get("id")): m for m in loaded_msgs}

        show_auto_tags = get_config().translation.enable_image_tagging
        slim = []
        for r in records:
            mid = r["message_id"]
            rec_mdir = r.get("member_dir") or member_dir or ""
            m = loaded_map.get((rec_mdir, mid)) or id_fallback_map.get(mid) or {}
            m_dir = m.get("_member_dir") or r.get("member_dir") or member_dir
            m_name = m.get("_member_name") or r.get("member_name") or m_dir
            grp = _archive.infer_member_group(m_dir) if m_dir else ""
            local_f = m.get("_local_file")
            media_url = f"/api/archive/media/{m_dir}/{local_f}" if (local_f and m_dir) else None
            slim.append({
                "id": mid,
                "member": m_dir,
                "member_name": m_name,
                "group": grp,
                "type": m.get("type") or "text",
                "text": m.get("text", ""),
                "translation": m.get("_translation", ""),
                "tags": m.get("_tags", "") if show_auto_tags else "",
                "custom_tags": m.get("_custom_tags", ""),
                "published_at": m.get("published_at") or m.get("updated_at", ""),
                "upload_at": _archive.extract_upload_time(m) if m else "",
                "year": m.get("_year"),
                "month": m.get("_month"),
                "media_url": media_url,
                "download_failed": bool(m.get("_download_failed")),
                "w": m.get("thumbnail_width"),
                "h": m.get("thumbnail_height"),
                "is_favorite": r["is_favorite"],
                "is_liked": r["is_liked"],
                "interacted_at": r["interacted_at"],
            })

        _send_json_resp(handler, {
            "ok": True,
            "action": action,
            "member": member_dir,
            "total": total,
            "page": page,
            "order": order,
            "per_page": per_page,
            "total_pages": max(1, -(-total // per_page)),
            "messages": slim,
        })
        return True

    # 5. 日历热力图
    if sub == "calendar":
        raw_m = qp("member")
        if not raw_m:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少成员参数 member"]}, 400)
            return True
        member = _archive.member_dir_name(raw_m)
        if not member or member not in _archive.list_members():
            _send_json_resp(handler, {"ok": False, "errors": [f"未归档的成员: {raw_m!r}"]}, 404)
            return True
        type_filter = qp("type")
        wanted = None
        if type_filter:
            if type_filter not in ARCHIVE_TYPES:
                _send_json_resp(handler, {"ok": False, "errors": [f"未知类型: {type_filter!r}"]}, 400)
                return True
            wanted = {"picture", "image"} if type_filter in ("picture", "image") else {type_filter}

        fav_raw = qp("favorite")
        is_fav = fav_raw.lower() in {"1", "true", "yes"} if fav_raw else False
        fav_ids = None
        if is_fav:
            user = current_user(handler)
            if not user and not get_config().security.auth_enabled:
                user = {"username": "local", "role": "admin"}
            if user and user.get("username"):
                fav_ids = _auth.get_user_favorite_message_ids(user["username"], member)
            else:
                fav_ids = set()

        # 搜索模式下日历只统计跨月搜索命中的日期；不带 q 时沿用缓存的全量统计。
        query = qp("q").strip()
        if len(query) > 100:
            _send_json_resp(handler, {"ok": False, "errors": ["搜索关键词不能超过 100 个字符"]}, 400)
            return True
        if query:
            hits = _archive.search(member, query, type_filter=wanted, order="desc")
            if fav_ids is not None:
                hits = [m for m in hits if str(m.get("id")) in fav_ids]
            days = {}
            for message in hits:
                stamp = message.get("published_at") or message.get("updated_at", "")
                day = _archive._jst_date(stamp)
                if day:
                    days[day] = days.get(day, 0) + 1
        else:
            days = _archive.day_counts(member, type_filter=wanted, id_filter=fav_ids)

        _send_json_resp(handler, {
            "ok": True,
            "member": member,
            "days": days,
        })
        return True

    # 6. FTS5 全文搜索
    if sub == "search":
        raw_m = qp("member")
        if not raw_m:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少成员参数 member"]}, 400)
            return True
        member = _archive.member_dir_name(raw_m)
        if not member or member not in _archive.list_members():
            _send_json_resp(handler, {"ok": False, "errors": [f"未归档的成员: {raw_m!r}"]}, 404)
            return True
        query = qp("q").strip()
        if not query:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少搜索关键词 q"]}, 400)
            return True
        if len(query) > 100:
            _send_json_resp(handler, {"ok": False, "errors": ["搜索关键词不能超过 100 个字符"]}, 400)
            return True
        try:
            page = max(1, int(qp("page", "1")))
            per_page = min(200, max(1, int(qp("per_page", "50"))))
        except ValueError:
            _send_json_resp(handler, {"ok": False, "errors": ["page 必须是数字"]}, 400)
            return True

        order = qp("order", "desc").strip().lower()
        if order not in {"asc", "desc"}:
            _send_json_resp(handler, {"ok": False, "errors": ["order 必须是 asc 或 desc"]}, 400)
            return True

        type_filter = qp("type")
        wanted = None
        if type_filter:
            if type_filter not in ARCHIVE_TYPES:
                _send_json_resp(handler, {"ok": False, "errors": [f"未知类型: {type_filter!r}"]}, 400)
                return True
            wanted = {"picture", "image"} if type_filter in ("picture", "image") else {type_filter}

        fav_raw = qp("favorite")
        is_fav = fav_raw.lower() in {"1", "true", "yes"} if fav_raw else False
        req_user = current_user(handler)
        if not req_user and not get_config().security.auth_enabled:
            req_user = {"username": "local", "role": "admin"}

        fav_ids = None
        if is_fav:
            if req_user and req_user.get("username"):
                fav_ids = {
                    str(message_id)
                    for message_id in _auth.get_user_favorite_message_ids(req_user["username"], member)
                }
            else:
                fav_ids = set()

        # Filter a user's favorites inside the bounded search, before the 500-hit cap.
        # An empty favorite set cannot produce results, so avoid opening/searching the archive.
        hits = (
            _archive.search(member, query, type_filter=wanted, order=order, id_filter=fav_ids)
            if fav_ids is not None and fav_ids
            else [] if fav_ids is not None
            else _archive.search(member, query, type_filter=wanted, order=order)
        )

        show_auto_tags = get_config().translation.enable_image_tagging
        grp = _archive.infer_member_group(member)
        total = len(hits)
        start = (page - 1) * per_page
        paged_hits = hits[start:start + per_page]

        interactions = {}
        if req_user and req_user.get("username"):
            msg_ids = [str(m.get("id")) for m in paged_hits if m.get("id")]
            try:
                interactions = _auth.get_user_message_interactions(req_user["username"], msg_ids, member_dir=member)
            except TypeError:
                interactions = _auth.get_user_message_interactions(req_user["username"], msg_ids)

        slim = [{
            "id": m.get("id"),
            "state": m.get("state", "published"),
            "type": m.get("type"),
            "text": m.get("text", ""),
            "translation": m.get("_translation", ""),
            "tags": m.get("_tags", "") if show_auto_tags else "",
            "custom_tags": m.get("_custom_tags", ""),
            "published_at": m.get("published_at") or m.get("updated_at", ""),
            "upload_at": _archive.extract_upload_time(m),
            "group": grp,
            "media_url": f"/api/archive/media/{member}/{m['_local_file']}" if m.get("_local_file") else None,
            "download_failed": bool(m.get("_download_failed")),
            "w": m.get("thumbnail_width"),
            "h": m.get("thumbnail_height"),
            "year": m.get("_year"),
            "month": m.get("_month"),
            "is_favorite": interactions.get(str(m.get("id")), {}).get("is_favorite", False),
            "is_liked": interactions.get(str(m.get("id")), {}).get("is_liked", False),
        } for m in paged_hits]

        _send_json_resp(handler, {
            "ok": True, "member": member, "group": grp, "q": query, "total": total,
            "page": page, "order": order, "total_pages": max(1, -(-total // per_page)),
            "capped": total >= 500, "messages": slim,
        })
        return True

    # 7. 自定义标签
    if sub == "tags":
        if not guard_fn(need_admin=True):
            return True
        raw_m = qp("member")
        member = _archive.member_dir_name(raw_m) if raw_m else ""
        if not member or member not in _archive.list_members():
            _send_json_resp(handler, {"ok": False, "errors": [f"未归档的成员: {raw_m!r}"]}, 404)
            return True
        body = read_body_json_fn()
        if body is None:
            return True
        if not isinstance(body, dict):
            _send_json_resp(handler, {"ok": False, "errors": ["请求体必须是 JSON 对象"]}, 400)
            return True
        msg_id = str(body.get("id") or "")
        raw_tags = body.get("custom_tags", "")
        if not isinstance(raw_tags, str):
            _send_json_resp(handler, {"ok": False, "errors": ["custom_tags 必须是字符串"]}, 400)
            return True
        tags = raw_tags.strip()
        if len(tags) > 500:
            _send_json_resp(handler, {"ok": False, "errors": ["custom_tags 不能超过 500 个字符"]}, 400)
            return True
        try:
            year = int(body.get("year"))
            month = int(body.get("month"))
        except (TypeError, ValueError):
            _send_json_resp(handler, {"ok": False, "errors": ["year/month 必须是数字"]}, 400)
            return True
        if not msg_id or not 1 <= month <= 12 or not 1 <= year <= 9999:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少 id/year/month"]}, 400)
            return True
        try:
            updated = _archive._merge_month_records(
                raw_m or member,
                year,
                month,
                [{"id": msg_id, "_custom_tags": tags}],
                require_existing=True,
            )
        except _archive.ArchiveWriteLockTimeout:
            _send_json_resp(handler, {"ok": False, "errors": ["归档正在更新，请稍后重试"]}, 503)
            return True
        except _archive.ArchiveWriteError:
            _send_json_resp(handler, {"ok": False, "errors": ["归档暂时无法保存，请稍后重试"]}, 503)
            return True
        if not updated:
            _send_json_resp(handler, {"ok": False, "errors": [f"消息 {msg_id} 不存在"]}, 404)
            return True
        try:
            user = current_user(handler) or {}
            source_ip = get_client_ip(handler)
            record_event("archive.custom_tags", outcome="success", actor=user.get("username"),
                         source_ip=source_ip, target=f"{member}/{year:04d}-{month:02d}/{msg_id}",
                         details={"tag_count": len([tag for tag in tags.split(",") if tag.strip()])})
        except Exception:
            pass
        _send_json_resp(handler, {"ok": True, "id": msg_id, "custom_tags": tags})
        return True

    # 8. 消息媒体流服务
    if sub.startswith("media/"):
        rest = unquote(sub[len("media/"):]).replace("\\", "/")
        raw_member, _, rel = rest.partition("/")
        member = _archive.member_dir_name(raw_member) if raw_member else ""
        if not member or member not in _archive.list_members() or not rel:
            _send_json_resp(handler, {"ok": False, "errors": ["媒体不存在"]}, 404)
            return True
        member_root = (_archive.archive_root() / member).resolve()
        full = (member_root / rel).resolve()
        if member_root not in full.parents:
            _send_json_resp(handler, {"ok": False, "errors": ["非法路径"]}, 403)
            return True
        # Classify the resolved resource, not the URL spelling. Letter originals,
        # metadata and thumbnails must have the same permissions as their list.
        rel_parts = full.relative_to(member_root).parts
        is_letter = rel_parts[0].casefold() == "letters"
        if is_letter and not guard_fn(need_admin=True):
            return True
        _allowed_media_exts = {
            ".jpg", ".jpeg", ".png", ".webp", ".gif",
            ".mp4", ".mov", ".m4a", ".mp3", ".aac", ".ogg", ".wav", ".webm",
        }
        is_admin_letter_meta = (
            is_letter
            and len(rel_parts) == 2
            and rel_parts[1].casefold() == "letters.json"
        )
        if any(p.startswith(".") for p in rel_parts) or (
            not is_admin_letter_meta and full.suffix.lower() not in _allowed_media_exts
        ):
            _send_json_resp(handler, {"ok": False, "errors": ["非法路径"]}, 403)
            return True
        if not full.is_file():
            _send_json_resp(handler, {"ok": False, "errors": ["媒体不存在"]}, 404)
            return True
        if qp("thumb").lower() in ("1", "true", "yes"):
            from src.webui_modules.archive.thumbnails import get_or_create_thumbnail
            thumb_path = get_or_create_thumbnail(full)
            if thumb_path and thumb_path.is_file():
                is_public = get_config().security.auth_archive_public
                thumb_cc = (
                    "private, no-store" if is_letter else
                    "public, max-age=31536000, immutable" if is_public else "private, max-age=86400"
                )
                serve_file_range(handler, thumb_path, cache_control=thumb_cc)
                return True
        serve_file_range(handler, full, cache_control="private, no-store" if is_letter else "private, no-cache")
        return True

    # 9. 后台历史消息全量回填
    if sub == "messages/backfill":
        from src.webui_modules.archive.message_backfill import handle_message_backfill
        handle_message_backfill(handler, guard_fn, read_body_json_fn)
        return True

    # 10. 失败媒体重试下载
    if sub == "retry_download":
        if not guard_fn(need_admin=True):
            return True
        raw_m = qp("member")
        member = _archive.member_dir_name(raw_m) if raw_m else ""
        if not member or member not in _archive.list_members():
            _send_json_resp(handler, {"ok": False, "errors": [f"未归档的成员: {raw_m!r}"]}, 404)
            return True
        body = read_body_json_fn()
        if body is None:
            return True
        if not isinstance(body, dict):
            _send_json_resp(handler, {"ok": False, "errors": ["请求体必须是 JSON 对象"]}, 400)
            return True
        msg_id = str(body.get("id") or "")
        try:
            year = int(body.get("year"))
            month = int(body.get("month"))
        except (TypeError, ValueError):
            _send_json_resp(handler, {"ok": False, "errors": ["year/month 必须是数字"]}, 400)
            return True
        if not msg_id or not 1 <= month <= 12 or not 1 <= year <= 9999:
            _send_json_resp(handler, {"ok": False, "errors": ["缺少 id/year/month"]}, 400)
            return True

        target_msg = next(
            (item for item in _archive.load_month(member, year, month) if str(item.get("id", "")) == msg_id),
            None,
        )
        if not target_msg:
            _send_json_resp(handler, {"ok": False, "errors": [f"消息 {msg_id} 不存在"]}, 404)
            return True

        file_url = target_msg.get("file") or target_msg.get("thumbnail") or ""
        if not file_url:
            _send_json_resp(handler, {"ok": False, "errors": ["该消息无媒体下载链接"]}, 400)
            return True

        import httpx
        ts_str = target_msg.get("published_at") or target_msg.get("updated_at", "")
        try:
            dt = _archive.parse_jst_datetime(ts_str)
        except Exception:
            from datetime import datetime
            dt = datetime.now()

        dest_dir = _archive._month_dir(member, dt) / _archive._media_subdir(target_msg.get("type", ""))
        _archive._mkdir_durable(dest_dir)
        ts = dt.strftime("%Y%m%d_%H%M%S")
        tmp_path = dest_dir / f".retry-{uuid.uuid4().hex}.tmp"

        headers = _archive._media_headers_for_message(raw_m or member, target_msg) or {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        }
        candidate_urls = [u for u in [target_msg.get("file"), target_msg.get("thumbnail")] if u]
        _max_retry_bytes = 50 * 1024 * 1024
        ok = False
        used_url = file_url
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            for u in candidate_urls:
                if ok:
                    break
                if not isinstance(u, str) or not u.startswith(("http://", "https://")):
                    continue
                try:
                    written = 0
                    with client.stream("GET", u, headers=headers) as resp:
                        if resp.status_code != 200:
                            continue
                        with open(tmp_path, "wb") as f:
                            for chunk in resp.iter_bytes(chunk_size=65536):
                                if not chunk:
                                    continue
                                written += len(chunk)
                                if written > _max_retry_bytes:
                                    raise ValueError("media exceeds 50 MiB limit")
                                f.write(chunk)
                            f.flush()
                            os.fsync(f.fileno())
                    if written > 0:
                        ok = True
                        used_url = u
                    else:
                        tmp_path.unlink(missing_ok=True)
                except Exception:
                    try:
                        tmp_path.unlink(missing_ok=True)
                    except OSError:
                        pass

        if not ok:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            _send_json_resp(handler, {"ok": False, "errors": ["下载失败，该媒体资源链接可能已过期，可使用 backfill_archive.py 工具带最新 Token 回填重试"]}, 400)
            return True

        ext = _archive._guess_extension(used_url, _archive._sniff_content_type(tmp_path))
        final_path = dest_dir / f"{ts}_{msg_id}{ext}"
        try:
            os.replace(tmp_path, final_path)
            _archive._fsync_directory(final_path.parent)
        except OSError:
            tmp_path.unlink(missing_ok=True)
            _send_json_resp(handler, {"ok": False, "errors": ["媒体文件暂时无法保存，请稍后重试"]}, 503)
            return True
        rel = final_path.relative_to(_archive._member_root(member)).as_posix()

        try:
            updated = _archive._merge_month_records(
                raw_m or member,
                year,
                month,
                [{"id": msg_id, "_local_file": rel}],
                require_existing=True,
            )
        except _archive.ArchiveWriteLockTimeout:
            _send_json_resp(handler, {"ok": False, "errors": ["归档正在更新，请稍后重试"]}, 503)
            return True
        except _archive.ArchiveWriteError:
            _send_json_resp(handler, {"ok": False, "errors": ["归档暂时无法保存，请稍后重试"]}, 503)
            return True
        if not updated:
            _send_json_resp(handler, {"ok": False, "errors": [f"消息 {msg_id} 不存在"]}, 404)
            return True

        _send_json_resp(handler, {"ok": True, "id": int(msg_id) if msg_id.isdigit() else msg_id, "local_file": rel, "media_url": f"/api/archive/media/{member}/{rel}"})
        return True

    return False
