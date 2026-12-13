"""Lightweight unauthenticated SHOWROOM public live detection & HLS stream resolver."""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urlsplit

from src.social.http_client import new_social_http_client

log = logging.getLogger("collink")

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

ROOM_STATUS_URL = "https://www.showroom-live.com/api/room/status"
STREAMING_URL_API = "https://www.showroom-live.com/api/live/streaming_url"
ROOM_LIVE_URL = "https://www.showroom-live.com/r/{slug}"

_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class ShowroomApiError(RuntimeError):
    """SHOWROOM API request or parsing error."""


def normalize_room_slug(raw: Any) -> str:
    """Normalize a SHOWROOM room slug or full room URL into its ``room_url_key``."""
    text = str(raw or "").strip().lstrip("@").strip()
    if not text:
        return ""
    if "://" in text or "showroom-live.com" in text.lower():
        if "://" not in text:
            text = "https://" + text
        parts = urlsplit(text)
        segments = [seg for seg in parts.path.split("/") if seg]
        if segments and segments[0].lower() == "r" and len(segments) >= 2:
            text = segments[1]
        elif segments:
            text = segments[-1]
        else:
            return ""
    else:
        text = text.split("?", 1)[0].split("#", 1)[0].strip("/")
        if text.lower().startswith("r/"):
            text = text[2:].strip("/")
        if "/" in text:
            text = text.rsplit("/", 1)[-1]
    text = text.strip()
    if not text or not _SLUG_RE.match(text):
        return ""
    return text


def select_best_stream_url(streaming_url_list: Any) -> str:
    """Select the highest-quality HLS (.m3u8) playback URL from SHOWROOM API response."""
    if not isinstance(streaming_url_list, list):
        return ""
    candidates: list[tuple[int, int, int, str]] = []
    for entry in streaming_url_list:
        if not isinstance(entry, dict):
            continue
        url = str(entry.get("url") or "").strip()
        if not url:
            continue
        stype = str(entry.get("type") or "").strip().lower()
        is_hls = stype in {"hls", "hls_all"} or ".m3u8" in url.lower()
        if not is_hls:
            continue
        if "audio" in stype and "video" not in stype:
            continue
        try:
            quality = int(entry.get("quality") or 0)
        except (TypeError, ValueError):
            quality = 0
        # Prefer explicit video+audio HLS over hls_all playlist or lower quality,
        # breaking ties with is_default.
        explicit_rank = 1 if stype == "hls" else 0
        default_rank = 1 if entry.get("is_default") else 0
        candidates.append((quality, default_rank, explicit_rank, url))
    if not candidates:
        return ""
    candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return candidates[0][3]


class ShowroomApi:
    """Public unauthenticated SHOWROOM API client."""

    def __init__(self, timeout: int = 15, proxy: str = ""):
        self._timeout = timeout
        self._session = new_social_http_client(
            headers={
                "User-Agent": _UA,
                "Referer": "https://www.showroom-live.com/",
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "ja,en;q=0.8",
            },
            proxy=proxy or None,
            follow_redirects=True,
        )

    def probe_live(self, room_slug: str) -> dict[str, Any]:
        """Query whether ``room_slug`` is currently broadcasting."""
        slug = normalize_room_slug(room_slug)
        if not slug:
            raise ShowroomApiError(f"无效的 SHOWROOM 房间标识: {room_slug!r}")
        try:
            r = self._session.get(
                ROOM_STATUS_URL,
                params={"room_url_key": slug},
                timeout=self._timeout,
            )
        except Exception as exc:
            raise ShowroomApiError(f"room/status 请求失败: {exc}") from exc

        if r.status_code == 404:
            raise ShowroomApiError(f"SHOWROOM 房间不存在 ({slug})")
        if r.status_code != 200:
            raise ShowroomApiError(f"room/status HTTP {r.status_code}")

        try:
            body = r.json()
        except ValueError as exc:
            raise ShowroomApiError(f"room/status 返回非 JSON: {exc}") from exc

        if not isinstance(body, dict):
            raise ShowroomApiError("room/status 响应结构异常")

        is_live = bool(body.get("is_live"))
        room_id = str(body.get("room_id") or "").strip()
        live_id = str(body.get("live_id") or "").strip()
        room_name = str(body.get("room_name") or "").strip()
        try:
            started_at = float(body.get("started_at") or 0)
        except (TypeError, ValueError):
            started_at = 0.0
        image_url = str(
            body.get("image_s") or body.get("image") or body.get("image_m") or ""
        ).strip()
        return {
            "is_live": is_live,
            "room_slug": slug,
            "room_id": room_id,
            "room_name": room_name,
            "live_id": live_id,
            "started_at": started_at,
            "image_url": image_url,
            "live_url": ROOM_LIVE_URL.format(slug=slug),
        }

    def fetch_stream_url(self, room_id: str) -> str:
        """Resolve the highest-quality HLS playback URL for an active ``room_id``."""
        rid = str(room_id or "").strip()
        if not rid:
            return ""
        try:
            r = self._session.get(
                STREAMING_URL_API,
                params={"room_id": rid, "abr_available": "1"},
                timeout=self._timeout,
            )
        except Exception as exc:
            log.debug("[showroom] streaming_url 请求异常 (room_id=%s): %s", rid, exc)
            return ""
        if r.status_code != 200:
            log.debug("[showroom] streaming_url HTTP %s (room_id=%s)", r.status_code, rid)
            return ""
        try:
            body = r.json()
        except ValueError:
            return ""
        if not isinstance(body, dict):
            return ""
        return select_best_stream_url(body.get("streaming_url_list"))


__all__ = [
    "ROOM_LIVE_URL",
    "ROOM_STATUS_URL",
    "STREAMING_URL_API",
    "ShowroomApi",
    "ShowroomApiError",
    "normalize_room_slug",
    "select_best_stream_url",
]
