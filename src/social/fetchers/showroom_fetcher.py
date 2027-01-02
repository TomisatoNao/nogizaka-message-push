"""SHOWROOM live broadcast monitoring and lossless automatic recording fetcher."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

from src.social.fetchers.social_base import SocialFetcher
from src.social.formatter import build_live_start_message, fmt_ts
from src.social.live_recorder import LiveRecorder, RecordingResult
from src.social.models import MediaItem, Post
from src.social.showroom_api import (
    ROOM_LIVE_URL,
    ShowroomApi,
    ShowroomApiError,
    normalize_room_slug,
)

log = logging.getLogger("social")


class ShowroomFetcher(SocialFetcher):
    """Monitor SHOWROOM rooms for broadcasts, push start alerts, and record losslessly."""

    platform_name = "showroom"
    kinds = ("live",)
    _MAX_COMPLETION_DELIVERY_ATTEMPTS = 3

    def __init__(
        self,
        config: dict,
        store=None,
        downloader=None,
        on_recording_finished=None,
    ):
        super().__init__(config, store, downloader)
        try:
            from src.config.store import get_config
            global_proxy = get_config().runtime.proxy
        except Exception:
            global_proxy = ""
        proxy = (
            self.cfg.get("proxy")
            or config.get("proxy")
            or global_proxy
            or os.environ.get("HTTP_PROXY")
            or os.environ.get("HTTPS_PROXY")
            or os.environ.get("ALL_PROXY")
            or ""
        )
        self._proxy = str(proxy or "").strip()
        self._api = ShowroomApi(timeout=min(20, max(10, int(self._dl.timeout or 15))), proxy=self._proxy)
        self._recorders: dict[str, LiveRecorder] = {}
        self._on_recording_finished = on_recording_finished
        self._first_poll_done = False
        self._completion_delivery_lock = threading.Lock()
        self._room_status: dict[str, dict[str, Any]] = {}
        self._status_lock = threading.Lock()

    def set_recording_callback(self, cb) -> None:
        self._on_recording_finished = cb

    @property
    def accounts(self) -> list[str]:
        """Combine standalone room slugs (accounts/room_slugs) with member bindings."""
        slugs: list[str] = []
        raw_sources: list[Any] = []
        raw_accounts = self.cfg.get("accounts")
        if isinstance(raw_accounts, list):
            raw_sources.extend(raw_accounts)
        raw_slugs = self.cfg.get("room_slugs")
        if isinstance(raw_slugs, list):
            raw_sources.extend(raw_slugs)

        for entry in raw_sources:
            slug = normalize_room_slug(entry)
            if slug and slug not in slugs:
                slugs.append(slug)

        for member in self._config.get("monitor", []):
            for raw_val in self._member_accounts(member):
                slug = normalize_room_slug(raw_val)
                if slug and slug not in slugs:
                    slugs.append(slug)
        return slugs

    def member_name(self, account: str) -> str | None:
        target_slug = normalize_room_slug(account) or str(account or "").strip()
        if not target_slug:
            return None
        for member in self._config.get("monitor", []):
            for raw_val in self._member_accounts(member):
                slug = normalize_room_slug(raw_val)
                if slug and slug.lower() == target_slug.lower():
                    return member.get("name") or target_slug
        return None

    def discovery_status(self) -> dict[str, dict[str, Any]]:
        with self._status_lock:
            active = set(self.accounts)
            return {
                slug: dict(st)
                for slug, st in self._room_status.items()
                if slug in active
            }

    def _record_room_status(self, slug: str, state: str, **extra: Any) -> None:
        with self._status_lock:
            prev = self._room_status.get(slug, {})
            payload = {
                "state": state,
                "last_checked_at": time.time(),
                "last_error": extra.get("error", ""),
                "is_live": bool(extra.get("is_live", False)),
                "recording": bool(extra.get("recording", False)),
                "room_id": extra.get("room_id") or prev.get("room_id", ""),
                "room_name": extra.get("room_name") or prev.get("room_name", ""),
            }
            self._room_status[slug] = payload

    def fetch(self) -> list[Post]:
        """Poll all configured SHOWROOM rooms; start recording & emit live-start alert."""
        self._reap_finished()
        self._retry_pending_completion_notifications()
        if not self._first_poll_done:
            self._first_poll_done = True
            self._recover_stale_sessions()

        posts: list[Post] = []
        for slug in self.accounts:
            log.debug("[showroom] 🔎 检测房间 %s 是否开播", slug)
            try:
                post = self._check_room(slug)
                if post:
                    posts.append(post)
            except Exception as exc:
                msg = str(exc).replace("\n", " ")[:180]
                self._record_room_status(slug, "error", error=msg)
                log.warning("[showroom] %s 检测失败: %s", slug, msg)
        return posts

    def _check_room(self, slug: str) -> Post | None:
        try:
            state = self._api.probe_live(slug)
        except ShowroomApiError as exc:
            raise RuntimeError(str(exc)) from exc

        room_id = str(state.get("room_id") or "")
        room_name = str(state.get("room_name") or "")
        if not state.get("is_live"):
            self._record_room_status(slug, "offline", is_live=False, room_id=room_id, room_name=room_name)
            return None

        live_id = str(state.get("live_id") or "")
        session_suffix = live_id or room_id or "live"
        session_key = f"showroom_{slug}_{session_suffix}"
        display = self.display_name(slug)
        if display == slug and room_name:
            display = room_name
        live_url = str(state.get("live_url") or ROOM_LIVE_URL.format(slug=slug))
        started_at = float(state.get("started_at") or 0) or time.time()
        image_url = str(state.get("image_url") or "").strip()
        record_enabled = bool(self.cfg.get("record_enabled", True))

        if session_key in self._recorders and self._recorders[session_key].is_alive():
            self._record_room_status(
                slug,
                "recording",
                is_live=True,
                recording=True,
                room_id=room_id,
                room_name=room_name,
            )
            sess = self._store.get_live_session(session_key)
            if sess and not sess.get("notified_start"):
                log.info("[showroom] %s 开播提醒尚未送达，补发一次", display)
                retry_stream = (
                    self._api.fetch_stream_url(room_id)
                    if (room_id and self.cfg.get("push_stream_url", True) is not False)
                    else ""
                )
                return self._build_start_post(
                    slug,
                    display,
                    live_url,
                    session_key,
                    room_id,
                    room_name,
                    float(sess.get("started_at") or started_at),
                    image_url=image_url,
                    recording=record_enabled,
                    stream_url=retry_stream,
                )
            return None

        if record_enabled and self._store.is_recording(
            session_key,
            active_session_keys=self._active_recorder_keys(),
        ):
            self._record_room_status(
                slug,
                "recording",
                is_live=True,
                recording=True,
                room_id=room_id,
                room_name=room_name,
            )
            log.info("[showroom] %s 该场直播已有录制任务在运行，跳过", display)
            return None

        sess_existing = self._store.get_live_session(session_key)
        if sess_existing and sess_existing.get("status") == "finished":
            self._record_room_status(
                slug,
                "live",
                is_live=True,
                recording=False,
                room_id=room_id,
                room_name=room_name,
            )
            return None

        push_stream = self.cfg.get("push_stream_url", True) is not False
        resolved_stream = ""
        if room_id and (push_stream or record_enabled):
            resolved_stream = self._api.fetch_stream_url(room_id)
        delivered_stream = resolved_stream if push_stream else ""

        if not record_enabled:
            post_id = f"{session_key}_start"
            if self.is_sent(post_id) or (sess_existing and sess_existing.get("notified_start")):
                self._record_room_status(
                    slug,
                    "live",
                    is_live=True,
                    recording=False,
                    room_id=room_id,
                    room_name=room_name,
                )
                return None
            self._record_room_status(
                slug,
                "live",
                is_live=True,
                recording=False,
                room_id=room_id,
                room_name=room_name,
            )
            return self._build_start_post(
                slug,
                display,
                live_url,
                session_key,
                room_id,
                room_name,
                started_at,
                image_url=image_url,
                recording=False,
                stream_url=delivered_stream,
            )

        session = self._store.begin_live_session(
            session_key,
            platform=self.platform_name,
            account=slug,
            room_id=room_id,
            title=room_name,
            output_dir="",
            started_at=started_at,
        )
        initial_stream = resolved_stream
        recorder = LiveRecorder(
            platform=self.platform_name,
            account=slug,
            display_name=display,
            room_id=room_id,
            live_url=live_url,
            title=room_name,
            config=self._config,
            platform_cfg=self.cfg,
            downloader=self._dl,
            store=self._store,
            session_key=session_key,
            session=session,
            on_finish=self._handle_recording_finished,
            initial_stream_url=initial_stream,
            stream_resolver=lambda s=slug, rid=room_id: self._resolve_stream(s, rid),
            member_name=self.member_name(slug),
        )
        recorder.start()
        self._recorders[session_key] = recorder
        self._record_room_status(
            slug,
            "recording",
            is_live=True,
            recording=True,
            room_id=room_id,
            room_name=room_name,
        )
        log.info(
            "[showroom] 🔴 发现直播 %s（room=%s），已启动无损录制",
            display,
            room_id or slug,
        )
        if session.get("notified_start"):
            return None
        return self._build_start_post(
            slug,
            display,
            live_url,
            session_key,
            room_id,
            room_name,
            started_at,
            image_url=image_url,
            recording=True,
            stream_url=delivered_stream,
        )

    def _build_start_post(
        self,
        slug: str,
        display: str,
        live_url: str,
        session_key: str,
        room_id: str,
        room_name: str,
        started_at: float,
        *,
        image_url: str = "",
        recording: bool = True,
        stream_url: str = "",
    ) -> Post:
        extra: dict[str, Any] = {
            "account": slug,
            "room_name": room_name or display,
            "kind": "live_start",
            "url": live_url,
            "session_key": session_key,
            "room_id": room_id,
            "raw_message": True,
        }
        if stream_url:
            extra["stream_url"] = stream_url
        m_name = self.member_name(slug)
        if m_name:
            extra["member_name"] = m_name
        media: list[MediaItem] = []
        if image_url:
            media.append(MediaItem(type="image", url=image_url))
        return Post(
            platform="showroom",
            post_id=f"{session_key}_start",
            author=display,
            text=build_live_start_message(
                author=display,
                start_time=fmt_ts(started_at) or time.strftime("%Y-%m-%d %H:%M:%S"),
                live_url=live_url,
                platform="SHOWROOM",
                recording=recording,
                stream_url=stream_url,
            ),
            media=media,
            timestamp="",
            extra=extra,
        )

    def _resolve_stream(self, slug: str, room_id: str) -> str | None:
        try:
            state = self._api.probe_live(slug)
            if not state.get("is_live"):
                return None
            rid = str(state.get("room_id") or room_id or "")
            if rid:
                url = self._api.fetch_stream_url(rid)
                if url:
                    return url
        except ShowroomApiError:
            pass
        # Fallback: yt-dlp (LiveRecorder calls yt-dlp when resolver returns None or fails;
        # only return None if room confirmed offline so grace period works cleanly).
        return None

    def _active_recorder_keys(self) -> set[str]:
        return {k for k, rec in self._recorders.items() if rec.is_alive()}

    def _recover_stale_sessions(self) -> None:
        stale = self._store.stale_recording_sessions(
            self.platform_name,
            active_session_keys=self._active_recorder_keys(),
        )
        for sess in stale:
            self._store.update_live_session(sess["session_key"], status="crashed", pid=0)
            log.info(
                "[showroom] 🔧 恢复：会话 %s 上次异常中断，若主播仍在播将自动续录",
                sess["session_key"],
            )

    def _reap_finished(self) -> None:
        for key in [k for k, rec in self._recorders.items() if not rec.is_alive()]:
            self._recorders.pop(key, None)

    def _result_from_session(self, session: dict) -> RecordingResult:
        output_dir = str(session.get("output_dir") or "")
        parts: list[str] = []
        if output_dir and os.path.isdir(output_dir):
            try:
                parts = sorted(
                    os.path.abspath(os.path.join(output_dir, name))
                    for name in os.listdir(output_dir)
                    if name.startswith("part_")
                    and os.path.isfile(os.path.join(output_dir, name))
                    and os.path.getsize(os.path.join(output_dir, name)) > 0
                )
            except OSError:
                pass
        total_bytes = sum(os.path.getsize(p) for p in parts if os.path.exists(p))
        slug = str(session.get("account") or "")
        started_at = float(session.get("started_at") or 0)
        ended_at = float(session.get("ended_at") or time.time())
        return RecordingResult(
            session_key=session["session_key"],
            account=slug,
            display_name=self.display_name(slug),
            room_id=str(session.get("room_id") or ""),
            title=str(session.get("title") or ""),
            live_url=ROOM_LIVE_URL.format(slug=slug),
            started_at=started_at,
            ended_at=ended_at,
            output_dir=os.path.abspath(output_dir) if output_dir else "",
            parts=parts,
            total_bytes=total_bytes,
            total_duration=max(0.0, ended_at - started_at),
            container="",
            note="重试此前未送达的录制完成通知",
            platform=self.platform_name,
            platform_label="SHOWROOM",
            member_name=self.member_name(slug),
        )

    def _retry_pending_completion_notifications(self) -> None:
        if not self._on_recording_finished:
            return
        for session in self._store.pending_finished_sessions(self.platform_name):
            result = self._result_from_session(session)
            log.info("[showroom] 🔁 重试录制完成通知：%s", result.session_key)
            self._deliver_recording_finished(result)

    def _deliver_recording_finished(self, result: RecordingResult) -> None:
        if not self._on_recording_finished:
            return
        with self._completion_delivery_lock:
            session = self._store.get_live_session(result.session_key) or {}
            if int(session.get("notified_end") or 0):
                return
            attempts = int(session.get("delivery_attempts") or 0)
            if attempts >= self._MAX_COMPLETION_DELIVERY_ATTEMPTS:
                return
            attempt = attempts + 1
            self._store.update_live_session(
                result.session_key,
                delivery_attempts=attempt,
            )
            try:
                self._on_recording_finished(result)
            except Exception as exc:
                log.error("[showroom] 录制完成通知失败，将在后续轮询重试: %s", exc)
                return
            if getattr(result, "delivery_succeeded", False):
                self._store.update_live_session(result.session_key, notified_end=1)

    def _handle_recording_finished(self, result: RecordingResult) -> None:
        if not getattr(result, "platform", ""):
            result.platform = self.platform_name
        if not getattr(result, "platform_label", ""):
            result.platform_label = "SHOWROOM"
        if getattr(result, "member_name", None) is None:
            result.member_name = self.member_name(result.account)
        log.info(
            "[showroom] ✅ %s 录制完成：%s 段 / %s / %s",
            result.display_name,
            len(result.parts),
            result.duration_str,
            result.size_str,
        )
        self._deliver_recording_finished(result)

    def mark_synced(self, synced_posts: list[Post]) -> None:
        for p in synced_posts:
            if p.platform != self.platform_name:
                continue
            self._store.mark_sent(
                self.platform_name,
                p.post_id,
                account=p.extra.get("account", ""),
                kind=p.extra.get("kind", ""),
            )
            if p.extra.get("kind") == "live_start" and p.extra.get("session_key"):
                self._store.update_live_session(
                    p.extra["session_key"],
                    notified_start=1,
                )

    def stop_all(self, reason: str = "手动停止") -> None:
        for rec in list(self._recorders.values()):
            if rec.is_alive():
                rec.stop(reason=reason)


__all__ = ["ShowroomFetcher"]
