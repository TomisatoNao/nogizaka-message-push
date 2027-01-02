# ============================================================
# qq_openid.py — 监听官方 QQ Bot 单聊事件，捕获对方 openid
# ============================================================
# 官方 Bot 推送需要目标用户的 openid，而 openid 只能从"用户主动给 Bot
# 发消息"的事件里拿到。这里把这套流程封装成可被网页端驱动的会话：
#
#   start_session(app_id, secret) → 后台连 WebSocket 网关并等待事件
#   get_state()                   → 前端轮询：connecting / waiting / captured / error
#   stop_session()                → 主动结束
#
# 命令行工具 tools/get_qq_openid.py 与网页端共用本模块。
# ============================================================
from __future__ import annotations

import asyncio
import json
import random
import re
import time

import httpx

from src.config.store import get_config

# 订阅群聊与单聊事件（群聊返回 group_openid，单聊返回 author.user_openid）
GROUP_AND_C2C_EVENT_INTENT = 1 << 25

SESSION_TIMEOUT = 300      # 无人发消息时 5 分钟自动结束，避免空转占用连接
_RECONNECT_MIN_SECONDS = 1380  # 23 分钟
_RECONNECT_MAX_SECONDS = 1560  # 26 分钟
_seen_msg_ids: dict[str, float] = {}  # 消息 ID 去重缓存 (msg_id -> monotonic_time)


def _should_log_listener_disconnect(consecutive_failures: int) -> bool:
    """连续断连日志阶梯节流：第 1、3、6 次及之后每 12 次输出 ERROR。"""
    return consecutive_failures in (1, 3, 6) or (
        consecutive_failures > 6 and consecutive_failures % 12 == 0
    )


def _next_reconnect_delay() -> float:
    """在 23~26 分钟区间内随机错峰主动重连，避免多 Bot 同时请求 access_token。"""
    return random.uniform(_RECONNECT_MIN_SECONDS, _RECONNECT_MAX_SECONDS)


class OpenIdSession:
    """一次 openid 捕获会话（同一时刻只跑一个）。"""

    def __init__(self) -> None:
        self.state = "idle"        # idle | connecting | waiting | captured | error | stopped
        self.openid = ""
        self.sender = ""           # 附带的用户昵称（若事件里有）
        self.error = ""
        self.mode = "user"         # "user" | "group"
        self.app_id = ""
        self.via_existing_listener = False
        self.started_at = 0.0
        self.task: asyncio.Task | None = None
        self._capture_event: asyncio.Event | None = None

    def snapshot(self) -> dict:
        remaining = 0
        if self.state in ("connecting", "waiting") and self.started_at:
            remaining = max(0, int(SESSION_TIMEOUT - (time.time() - self.started_at)))
        return {
            "state": self.state,
            "openid": self.openid,
            "sender": self.sender,
            "error": self.error,
            "seconds_left": remaining,
            "mode": self.mode,
            "via_existing_listener": self.via_existing_listener,
        }


_session = OpenIdSession()
_active_listeners: dict[str, int] = {}


def is_listener_active(app_id: str) -> bool:
    """返回指定 AppID 当前是否有在线的 listen_forever 指令监听连接。"""
    return bool(app_id and _active_listeners.get(app_id, 0) > 0)


def _try_capture_from_listener(app_id: str, event: dict) -> bool:
    """若当前有等待同一 AppID 的 OpenID 捕获会话，旁路复用在线连接事件。"""
    if _session.state not in ("connecting", "waiting") or _session.app_id != app_id:
        return False
    matched = _match_openid_event(event, _session.mode)
    if not matched:
        return False
    from src.logger import log_all

    _session.openid = matched["openid"]
    _session.sender = matched.get("sender", "")
    _session.state = "captured"
    if _session._capture_event is not None:
        _session._capture_event.set()
    label = "群 openid" if _session.mode == "group" else "目标 openid"
    log_all(f"🎯 已捕获 QQ 官方 Bot {label}（复用在线监听，来自 {_session.sender or '未知用户'}）")
    return True


def get_state() -> dict:
    return _session.snapshot()


def find_openid_values(obj, path: str = "") -> list[tuple[str, str]]:
    """深度遍历事件体，找出所有键名含 openid 的字符串值。"""
    found: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            next_path = f"{path}.{key}" if path else key
            if "openid" in key.lower() and isinstance(value, str) and value:
                found.append((next_path, value))
            found.extend(find_openid_values(value, next_path))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            found.extend(find_openid_values(value, f"{path}[{i}]"))
    return found


def _match_openid_event(event: dict, mode: str = "user") -> dict | None:
    """按场景严格匹配 OpenID 事件，避免群聊/单聊身份串用。"""
    event_type = event.get("t", "")
    data = event.get("d") or {}
    author = data.get("author") or {}
    if mode == "group":
        if event_type != "GROUP_AT_MESSAGE_CREATE":
            return None
        openid = data.get("group_openid")
        sender = author.get("username", "") or author.get("member_openid", "")
    else:
        if event_type != "C2C_MESSAGE_CREATE":
            return None
        openid = author.get("user_openid") or data.get("user_openid")
        sender = author.get("username", "") or openid or ""
    if not isinstance(openid, str) or not openid.strip():
        return None
    return {"openid": openid.strip(), "sender": sender, "raw": event}


async def get_access_token(client: httpx.AsyncClient, app_id: str, client_secret: str) -> str:
    resp = await client.post(
        get_config().delivery.qq_official_token_url,
        json={"appId": app_id, "clientSecret": client_secret},
        headers={"Content-Type": "application/json"},
        timeout=15,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"获取 access_token 失败: HTTP {resp.status_code} {resp.text[:200]}")
    token = resp.json().get("access_token")
    if not token:
        raise RuntimeError(f"响应里没有 access_token: {resp.text[:200]}")
    return token


async def get_gateway_url(client: httpx.AsyncClient, token: str) -> str:
    headers = {"Authorization": f"QQBot {token}"}
    last = ""
    api_base = get_config().delivery.qq_official_api_base
    for url in (f"{api_base}/gateway",
                f"{api_base}/gateway/bot"):
        resp = await client.get(url, headers=headers, timeout=15)
        if resp.status_code == 200 and resp.json().get("url"):
            return resp.json()["url"]
        last = f"{url} → HTTP {resp.status_code}"
    raise RuntimeError(f"获取 WebSocket 网关失败: {last}")


async def _heartbeat(ws, interval_ms: int, seq_ref: dict, ack_state: dict | None = None) -> None:
    interval = max(interval_ms / 1000, 1)
    while True:
        await asyncio.sleep(interval)
        if ack_state is not None:
            if ack_state.get("awaiting_ack"):
                # 上一次心跳未收到 ACK，主动断开让外层重连，避免 26 分钟僵死
                try:
                    await ws.close()
                except Exception:  # nosec B110
                    pass
                return
            ack_state["awaiting_ack"] = True
        await ws.send(json.dumps({"op": 1, "d": seq_ref.get("seq")}))


async def listen_once(app_id: str, client_secret: str,
                      on_event=None, timeout: float = SESSION_TIMEOUT,
                      mode: str = "user", on_ready=None) -> dict:
    """连接网关并等待匹配的事件。
    mode='user': 监听 C2C_MESSAGE_CREATE → 返回 user openid
    mode='group': 监听 GROUP_AT_MESSAGE_CREATE → 返回 group_openid
    返回 {"openid": ..., "sender": ..., "raw": {...}}；超时抛 TimeoutError。"""
    try:
        import websockets
    except ImportError as e:
        raise RuntimeError("缺少依赖 websockets，请执行: pip install websockets") from e

    async with httpx.AsyncClient() as client:
        token = await get_access_token(client, app_id, client_secret)
        gateway = await get_gateway_url(client, token)

    seq_ref: dict = {"seq": None}
    ready_notified = False
    async with websockets.connect(gateway) as ws:
        hello = json.loads(await ws.recv())
        interval_ms = hello.get("d", {}).get("heartbeat_interval", 45000)
        hb = asyncio.create_task(_heartbeat(ws, interval_ms, seq_ref))
        try:
            await ws.send(json.dumps({
                "op": 2,
                "d": {
                    "token": f"QQBot {token}",
                    "intents": GROUP_AND_C2C_EVENT_INTENT,
                    "shard": [0, 1],
                    "properties": {"$os": "linux", "$browser": "sakamichi", "$device": "sakamichi"},
                },
            }))

            deadline = time.time() + timeout
            while True:
                left = deadline - time.time()
                if left <= 0:
                    kind = "群聊 @ 消息" if mode == "group" else "私聊消息"
                    raise TimeoutError(f"等待超时：期间没有收到任何{kind}")
                raw = await asyncio.wait_for(ws.recv(), timeout=left)
                event = json.loads(raw)
                if event.get("s") is not None:
                    seq_ref["seq"] = event["s"]
                if event.get("op") == 11:          # 心跳 ACK
                    continue
                if event.get("t") == "READY" and not ready_notified:
                    ready_notified = True
                    if callable(on_ready):
                        on_ready()
                if on_event:
                    on_event(event)
                matched = _match_openid_event(event, mode)
                if matched:
                    return matched
        finally:
            hb.cancel()


async def listen_forever(
    app_id: str,
    client_secret: str,
    on_message,
    bot_name: str = "",
    on_connected=None,
) -> None:
    """长期监听 Bot 网关的私聊消息（指令功能用），断线自动重连。

    on_message(text, sender_openid, app_id) -> str | None，返回非空则作为回复发送。
    """
    from src.logger import log_all
    try:
        import websockets
    except ImportError:
        log_all("⚠️ 缺少 websockets 依赖，官方 Bot 指令功能不可用", is_error=True)
        return

    label = f"[{bot_name}] " if bot_name else f"[{app_id[:6]}...] " if app_id else ""
    backoff = 5
    consecutive_failures = 0
    first_connect = True
    connection_reported = False
    seq_ref: dict = {"seq": None}
    session_id = ""
    while True:
        try:
            async with httpx.AsyncClient() as client:
                token = await get_access_token(client, app_id, client_secret)
                gateway = await get_gateway_url(client, token)

            registered_listener = False
            async with websockets.connect(gateway) as ws:
                hello = json.loads(await asyncio.wait_for(ws.recv(), timeout=15.0))
                ack_state: dict = {"awaiting_ack": False}
                hb = asyncio.create_task(
                    _heartbeat(ws, hello.get("d", {}).get("heartbeat_interval", 45000), seq_ref, ack_state))
                try:
                    if session_id and seq_ref["seq"] is not None:
                        await ws.send(json.dumps({
                            "op": 6,
                            "d": {
                                "token": f"QQBot {token}",
                                "session_id": session_id,
                                "seq": seq_ref["seq"],
                            },
                        }))
                    else:
                        await ws.send(json.dumps({
                            "op": 2,
                            "d": {
                                "token": f"QQBot {token}",
                                "intents": GROUP_AND_C2C_EVENT_INTENT,
                                "shard": [0, 1],
                                "properties": {"$os": "linux", "$browser": "sakamichi",
                                               "$device": "sakamichi"},
                            },
                        }))
                    if first_connect:
                        log_all(f"🤖 官方 Bot {label}指令监听已连接")
                        first_connect = False
                    else:
                        log_all(f"🤖 官方 Bot {label}指令监听已平滑重连")
                    backoff = 5
                    consecutive_failures = 0
                    # QQ WebSocket 网关约 30 分钟强制踢人（4009 Session timed out），
                    # 被动等掉线再重连会有几秒~几十秒断口。主动在 23~26 分钟时
                    # 错峰平滑断开重连，保证指令监听始终在线并避免多 Bot 并发拿 token。
                    reconnect_at = time.monotonic() + _next_reconnect_delay()
                    while True:
                        if hb.done():
                            break
                        try:
                            raw = await asyncio.wait_for(
                                ws.recv(), timeout=max(reconnect_at - time.monotonic(), 1))
                        except asyncio.TimeoutError:
                            break  # 25 分钟到了，主动重连
                        event = json.loads(raw)
                        op = event.get("op")
                        if op == 11:
                            ack_state["awaiting_ack"] = False
                            if time.monotonic() >= reconnect_at:
                                break
                            continue
                        if op == 1:
                            await ws.send(json.dumps({"op": 1, "d": seq_ref["seq"]}))
                            continue
                        if op == 7:
                            break  # 服务端要求重连
                        if op == 9:
                            if not event.get("d"):
                                session_id = ""
                                seq_ref["seq"] = None
                            break
                        if event.get("t") == "READY":
                            ready_sid = (event.get("d") or {}).get("session_id")
                            if isinstance(ready_sid, str) and ready_sid:
                                session_id = ready_sid
                            if not registered_listener:
                                _active_listeners[app_id] = _active_listeners.get(app_id, 0) + 1
                                registered_listener = True
                            if not connection_reported:
                                connection_reported = True
                                if on_connected is not None:
                                    try:
                                        on_connected()
                                    except Exception as callback_exc:
                                        log_all(
                                            "⚠️ 官方 Bot 指令监听状态回报失败 "
                                            f"({type(callback_exc).__name__})",
                                            is_warning=True,
                                        )
                        if event.get("s") is not None:
                            seq_ref["seq"] = event["s"]
                        t = event.get("t", "")
                        if t not in ("C2C_MESSAGE_CREATE", "GROUP_AT_MESSAGE_CREATE"):
                            if time.monotonic() >= reconnect_at:
                                break
                            continue
                        _try_capture_from_listener(app_id, event)
                        data = event.get("d") or {}

                        # 消息 ID 级幂等去重（防御腾讯网关重复推送相同事件）
                        msg_id = data.get("id") or ""
                        if msg_id:
                            now_mono = time.monotonic()
                            if msg_id in _seen_msg_ids:
                                log_all(f"⚠️ [QQ 网关] 忽略腾讯重复推送的事件 (msg_id={msg_id})", is_debug=True)
                                continue
                            _seen_msg_ids[msg_id] = now_mono
                            if len(_seen_msg_ids) > 1000:
                                for k in [k for k, v in _seen_msg_ids.items() if now_mono - v > 300]:
                                    _seen_msg_ids.pop(k, None)

                        author = data.get("author") or {}
                        raw_content = data.get("content", "")
                        if t == "GROUP_AT_MESSAGE_CREATE":
                            group_openid = data.get("group_openid", "")
                            sender = author.get("member_openid", "") or author.get("user_openid", "")
                            scope = "groups"
                            target_id = group_openid
                            # 清理开头的 @机器人 标记与空白（支持带空格昵称、XML 标签与中文指令）
                            content = re.sub(r"<@![^>]+>", "", raw_content).strip()
                            if "http://" in content or "https://" in content:
                                url_m = re.search(r"https?://[^\s]+", content)
                                if url_m:
                                    content = url_m.group(0)
                            else:
                                cmd_m = re.search(r"(?:^|\s+)(/[a-zA-Z0-9_-]+|(?:菜单|帮助|状态|成员|ping|测试)(?:\s.*|$))", content)
                                if cmd_m:
                                    content = cmd_m.group(1).strip()
                                elif content.startswith("@"):
                                    content = re.sub(r"^@[^\s]+(?:\s+[^\s]+)?\s*", "", content).strip() or content
                        else:
                            group_openid = ""
                            sender = author.get("user_openid", "")
                            scope = "users"
                            target_id = sender
                            content = raw_content.strip()

                        log_all(f"📩 收到官方 Bot [{app_id[:6]}] {t}: scope={scope}, target={target_id[:8]}…, sender={sender[:8]}…, 内容={content!r}")

                        try:
                            try:
                                reply = on_message(
                                    content,
                                    sender,
                                    app_id=app_id,
                                    group_openid=group_openid,
                                    msg_id=msg_id,
                                )
                            except TypeError:
                                reply = on_message(content, sender, app_id=app_id, group_openid=group_openid)
                        except TypeError:
                            try:
                                reply = on_message(content, sender, app_id=app_id)
                            except TypeError:
                                reply = on_message(content, sender)

                        if reply:
                            await _reply(data, target_id, reply, app_id, client_secret, scope=scope)
                        if time.monotonic() >= reconnect_at:
                            break
                finally:
                    if registered_listener:
                        remaining = _active_listeners.get(app_id, 0) - 1
                        if remaining <= 0:
                            _active_listeners.pop(app_id, None)
                        else:
                            _active_listeners[app_id] = remaining
                    hb.cancel()
                    await asyncio.gather(hb, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            consecutive_failures += 1
            suffix = f"（连续失败 {consecutive_failures} 次）" if consecutive_failures > 1 else ""
            msg = f"⚠️ 官方 Bot {label}指令监听断开{suffix}（{type(e).__name__}: {e}），{backoff}s 后重连"
            if _should_log_listener_disconnect(consecutive_failures):
                log_all(msg, is_error=True)
            else:
                log_all(msg, is_debug=True)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 300)


async def _reply(data: dict, target_id: str, text: str,
                 app_id: str, client_secret: str, scope: str = "users") -> None:
    """被动回复用户私聊或群聊 @ 消息（带 msg_id，不消耗主动推送额度）。"""
    from src.logger import log_all
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            token = await get_access_token(client, app_id, client_secret)
            endpoint = "groups" if scope == "groups" else "users"
            payload = {"content": text, "msg_type": 0}
            if data.get("id"):
                payload["msg_id"] = data["id"]
            if scope == "groups":
                payload["msg_seq"] = 1
            resp = await client.post(
                f"{get_config().delivery.qq_official_api_base}/v2/{endpoint}/{target_id}/messages",
                headers={"Authorization": f"QQBot {token}", "Content-Type": "application/json"},
                json=payload,
            )
            if resp.status_code >= 400:
                log_all(f"⚠️ Bot [{scope}:{target_id[:8]}] 指令回复失败: HTTP {resp.status_code} {resp.text[:150]}",
                        is_error=True)
            else:
                log_all(f"✅ Bot [{scope}:{target_id[:8]}] 指令回复已送达: HTTP {resp.status_code}")
    except Exception as e:
        log_all(f"⚠️ Bot 指令回复异常: {type(e).__name__}: {e}", is_error=True)


def _mark_waiting() -> None:
    if _session.state == "connecting":
        _session.state = "waiting"


async def _run_passive_session(app_id: str, mode: str = "user", timeout: float = SESSION_TIMEOUT) -> None:
    event = _session._capture_event
    if event is None:
        return
    try:
        await asyncio.wait_for(event.wait(), timeout=timeout)
    except asyncio.CancelledError:
        if _session.state in ("connecting", "waiting"):
            _session.state = "stopped"
        raise
    except asyncio.TimeoutError:
        if _session.state in ("connecting", "waiting"):
            kind = "群聊 @ 消息" if mode == "group" else "私聊消息"
            _session.state = "error"
            _session.error = f"等待超时：期间没有收到任何{kind}"


async def _run_session(app_id: str, client_secret: str, mode: str = "user") -> None:
    from src.logger import log_all
    try:
        _session.state = "connecting"
        result = await listen_once(app_id, client_secret, mode=mode, on_ready=_mark_waiting)
        _session.openid = result["openid"]
        _session.sender = result.get("sender", "")
        _session.state = "captured"
        label = "群 openid" if mode == "group" else "目标 openid"
        log_all(f"🎯 已捕获 QQ 官方 Bot {label}（来自 {_session.sender or '未知用户'}）")
    except asyncio.CancelledError:
        _session.state = "stopped"
        raise
    except TimeoutError as e:
        _session.state = "error"
        _session.error = str(e)
    except Exception as e:
        _session.state = "error"
        _session.error = f"{type(e).__name__}: {e}"
        log_all(f"⚠️ openid 监听失败: {_session.error}", is_error=True)


def start_session(app_id: str, client_secret: str, mode: str = "user") -> tuple[bool, str]:
    """启动监听（需在事件循环内调用）。mode: 'user' | 'group'。返回 (是否启动, 说明)。"""
    if _session.state in ("connecting", "waiting"):
        return False, "已有监听在进行中，请先停止"
    _session.__init__()          # 重置状态
    _session.mode = mode
    _session.app_id = app_id
    _session.started_at = time.time()
    hint = "请把 Bot 拉进目标群，然后 @机器人 发一条消息" if mode == "group" else "请让目标用户现在给 Bot 发一条私聊消息"
    if is_listener_active(app_id):
        _session.via_existing_listener = True
        _session.state = "waiting"
        _session._capture_event = asyncio.Event()
        _session.task = asyncio.create_task(_run_passive_session(app_id, mode))
        return True, "已复用在线监听连接等待消息，" + hint

    _session.via_existing_listener = False
    _session.state = "connecting"
    _session.task = asyncio.create_task(_run_session(app_id, client_secret, mode))
    asyncio.get_running_loop().call_later(4, _mark_waiting)
    return True, "已开始监听，" + hint


def stop_session() -> None:
    if _session.task and not _session.task.done():
        _session.task.cancel()
    _session._capture_event = None
    _session.state = "stopped" if _session.state in ("connecting", "waiting") else _session.state
