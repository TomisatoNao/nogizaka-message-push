"""WebUI handlers for one-off social URL parsing and delivery.

The management page already exposes the two actions in its JavaScript client,
but they must be explicit server routes.  Keeping the handlers in a small
module prevents the HTTP dispatcher from accumulating platform-specific logic
and gives both actions the same validation/error contract.
"""

from __future__ import annotations

from collections import OrderedDict
import os
import re
import secrets
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from src.logger import log_all
from src.social.url_utils import (
    SOCIAL_HOSTS,
    SocialUrlValidationError,
    validate_social_url,
)
from src.webui_modules.static_handler import send_json

_MAX_URL_LENGTH = 4096
_MAX_CHANNELS = 64
# 兼容旧版插件/单测读取的内部常量；实际校验统一由 url_utils 执行。
_SOCIAL_HOSTS = SOCIAL_HOSTS

_PREVIEW_MEDIA_LOCK = threading.Lock()
_PREVIEW_MEDIA_CACHE: OrderedDict[str, tuple[str, str, float]] = OrderedDict()
_PREVIEW_MEDIA_MAX_ITEMS = 256
_PREVIEW_MEDIA_TTL_SECONDS = 600.0
_PREVIEW_MEDIA_MAX_BYTES = 15 * 1024 * 1024
_PREVIEW_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_PREVIEW_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def register_preview_media(url: str, platform: str = "") -> str:
    """为解析出的外链图片生成短时效本站预览路径，避免前端直连受限 CDN 失败。"""
    clean_url = str(url or "").strip()
    parsed = urlsplit(clean_url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return ""
    now = time.monotonic()
    token = secrets.token_urlsafe(24)
    norm_platform = str(platform or "").strip().lower()
    with _PREVIEW_MEDIA_LOCK:
        expired = [k for k, (_u, _p, exp) in _PREVIEW_MEDIA_CACHE.items() if exp <= now]
        for k in expired:
            _PREVIEW_MEDIA_CACHE.pop(k, None)
        while len(_PREVIEW_MEDIA_CACHE) >= _PREVIEW_MEDIA_MAX_ITEMS:
            _PREVIEW_MEDIA_CACHE.popitem(last=False)
        _PREVIEW_MEDIA_CACHE[token] = (clean_url, norm_platform, now + _PREVIEW_MEDIA_TTL_SECONDS)
    return f"/api/social/preview_media/{token}"


def _lookup_preview_media(token: str) -> tuple[str, str] | None:
    if not _PREVIEW_TOKEN_RE.fullmatch(str(token or "")):
        return None
    now = time.monotonic()
    with _PREVIEW_MEDIA_LOCK:
        entry = _PREVIEW_MEDIA_CACHE.get(token)
        if not entry:
            return None
        url, platform, exp = entry
        if exp <= now:
            _PREVIEW_MEDIA_CACHE.pop(token, None)
            return None
        _PREVIEW_MEDIA_CACHE.move_to_end(token)
        return url, platform


class SocialToolRequestError(ValueError):
    """Client supplied invalid input."""


def _request_id() -> str:
    return uuid4().hex[:12]


def _error(handler, request_id: str, message: str, *, code: int, error_code: str,
           details: dict | None = None) -> bool:
    payload = {
        "ok": False,
        "request_id": request_id,
        "error_code": error_code,
        "errors": [message],
    }
    if details:
        payload.update(details)
    send_json(handler, payload, code)
    return False


def _validate_url(value) -> str:
    try:
        url = validate_social_url(value)
    except SocialUrlValidationError as exc:
        raise SocialToolRequestError(str(exc)) from exc
    if len(url) > _MAX_URL_LENGTH:
        raise SocialToolRequestError("社媒链接过长")
    return url


def _validate_channels(value):
    from src.social.targeting import (
        DeliveryTargetInputError,
        normalize_delivery_targets,
    )

    if value is None:
        return None
    if not isinstance(value, list):
        raise SocialToolRequestError("channels 必须是数组")
    if not value:
        raise SocialToolRequestError("请至少选择一个推送目标通道")
    if len(value) > _MAX_CHANNELS:
        raise SocialToolRequestError("推送目标通道数量过多")
    try:
        normalize_delivery_targets(value, allow_legacy=True)
        return value
    except DeliveryTargetInputError as exc:
        raise SocialToolRequestError(str(exc)) from exc


def _as_bool(value, default: bool = True) -> bool:
    """Parse JSON booleans while tolerating older string-valued clients."""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "on"}:
        return True
    if text in {"false", "0", "no", "off"}:
        return False
    return default


def _public_media(post) -> list[dict[str, str]]:
    platform = str(getattr(post, "platform", "") or "").strip().lower()
    media = []
    for item in getattr(post, "media", []) or []:
        mtype = str(getattr(item, "type", "image") or "image")
        url = str(getattr(item, "url", "") or "")
        entry = {
            "type": mtype,
            "url": url,
            "local_path": os.path.basename(str(getattr(item, "local_path", "") or "")),
        }
        if mtype == "image" and url:
            preview_url = register_preview_media(url, platform)
            if preview_url:
                entry["preview_url"] = preview_url
        media.append(entry)
    return media


def _public_extra(post, source_url: str) -> dict[str, str]:
    extra = getattr(post, "extra", {}) or {}
    # Only expose stable, non-secret metadata.  In particular, do not return
    # cookies, request headers, or the complete platform response object.
    allowed = ("source", "auth", "kind", "username", "screen_name")
    result = {key: str(extra[key]) for key in allowed if extra.get(key)}
    result["url"] = source_url
    return result


def _post_payload(post, source_url: str, translation: str | None = None) -> dict:
    payload = {
        "ok": True,
        "platform": str(getattr(post, "platform", "") or ""),
        "author": str(getattr(post, "author", "") or ""),
        "text": str(getattr(post, "text", "") or ""),
        "translation": translation,
        "media_count": len(getattr(post, "media", []) or []),
        "media": _public_media(post),
        "timestamp": str(getattr(post, "timestamp", "") or ""),
        "post_id": str(getattr(post, "post_id", "") or ""),
        "extra": _public_extra(post, source_url),
    }
    return payload


def _delivery_payload(result) -> dict | None:
    delivery = result.get("delivery") if isinstance(result, dict) else None
    return delivery if isinstance(delivery, dict) else None


def _handle_exception(handler, request_id: str, action: str, exc: BaseException) -> bool:
    """Map typed social failures without leaking URLs, cookies, or internals."""
    from src.social.errors import (
        SocialAuthRequired,
        SocialDeliveryError,
        SocialDownloadError,
        SocialParseError,
        SocialTranslationError,
    )

    try:
        # 兼容尚未迁移的第三方解析器；SocialService 会在核心边界先将
        # 这些异常转换为统一类型。
        from src.social.single_fetcher import InstagramAuthRequired
        from src.social.instagram_embed import InstagramEmbedUnavailable
        known_auth = InstagramAuthRequired
        known_embed = InstagramEmbedUnavailable
    except ImportError:  # pragma: no cover - imports are present in production
        known_auth = RuntimeError
        known_embed = RuntimeError

    if isinstance(exc, SocialToolRequestError):
        return _error(handler, request_id, str(exc), code=400, error_code="invalid_request")
    # ``SocialService`` wraps parser/download timeouts in a typed exception so
    # callers keep the domain contract.  Inspect only the exception class of
    # the cause (never its message) to retain the dedicated 504 response.
    if isinstance(exc, TimeoutError) or (
        isinstance(exc, (SocialParseError, SocialDownloadError, SocialDeliveryError))
        and isinstance(exc.__cause__, TimeoutError)
    ):
        return _error(handler, request_id, "社媒上游请求超时，请稍后重试", code=504, error_code="upstream_timeout")
    if isinstance(exc, (SocialAuthRequired, known_auth)):
        return _error(handler, request_id, "Instagram 内容需要有效登录 Cookies（Story 不支持匿名解析）", code=422,
                      error_code="instagram_auth_required")
    if isinstance(exc, SocialParseError):
        return _error(handler, request_id, "Instagram 公开内容暂时无法解析，请稍后重试或检查链接权限", code=502,
                      error_code="instagram_unavailable")
    if isinstance(exc, known_embed):
        return _error(handler, request_id, "Instagram 公开内容暂时无法解析，请稍后重试或检查链接权限", code=502,
                      error_code="instagram_unavailable")
    if isinstance(exc, SocialDownloadError):
        return _error(handler, request_id, "社媒媒体下载失败，请稍后重试", code=502,
                      error_code="download_failed")
    if isinstance(exc, SocialTranslationError):
        return _error(handler, request_id, "社媒翻译服务暂时不可用，请稍后重试", code=502,
                      error_code="translation_failed")
    if isinstance(exc, SocialDeliveryError):
        return _error(handler, request_id, "社媒推送服务暂时不可用，请稍后重试", code=502,
                      error_code="delivery_failed")
    if isinstance(exc, OSError):
        return _error(handler, request_id, "社媒媒体服务暂时不可用，请查看系统日志", code=502,
                      error_code="upstream_unavailable")
    if isinstance(exc, RuntimeError):
        return _error(handler, request_id, "社媒链接解析或推送失败，请查看系统日志", code=502,
                      error_code="social_operation_failed")

    log_all(
        f"🚨 [社媒工具] {action} 未处理异常 | request_id={request_id} | error={type(exc).__name__}",
        is_error=True,
    )
    return _error(handler, request_id, "社媒工具发生内部错误，请查看系统日志", code=500, error_code="internal_error")


def handle_parse_post(handler, body, *, load_raw_config) -> bool:
    """POST /api/social/parse_post：只解析，不下载、不推送。"""
    request_id = _request_id()
    try:
        if not isinstance(body, dict):
            raise SocialToolRequestError("请求体必须是 JSON 对象")
        url = _validate_url(body.get("url"))
        raw_config = load_raw_config()
        if not isinstance(raw_config, dict):
            raise RuntimeError("配置不是对象")

        from src.social.service import SocialService

        log_all(f"🔎 [社媒工具] 开始解析 | request_id={request_id}", is_debug=True)
        service = SocialService(raw_config)
        post = service.parse_url(url, request_id=request_id)
        # 解析接口严格只负责 URL → Post；翻译/下载在 manual_push 的
        # process_url 流程中完成，避免预览请求隐式触发准备副作用。
        translation = None
        payload = _post_payload(post, url, translation)
        payload["request_id"] = request_id
        log_all(
            f"✅ [社媒工具] 解析完成 | request_id={request_id} | platform={post.platform} "
            f"| media={len(post.media)}",
            is_debug=True,
        )
        send_json(handler, payload)
        return True
    except Exception as exc:
        return _handle_exception(handler, request_id, "parse_post", exc)


def handle_preview_media(handler, token: str, *, load_raw_config) -> bool:
    """GET /api/social/preview_media/{token}：以管理员权限通过服务端代理输出已解析图片的预览流。"""
    entry = _lookup_preview_media(token)
    if entry is None:
        handler.send_error(404, "Preview media not found or expired")
        return False
    url, platform = entry
    raw_config = load_raw_config() or {}
    from src.social.single_fetcher import _get_proxy

    proxy = _get_proxy(raw_config if isinstance(raw_config, dict) else {})
    headers = {
        "User-Agent": _PREVIEW_UA,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    if platform == "instagram":
        headers["Referer"] = "https://www.instagram.com/"
    try:
        with httpx.Client(proxy=proxy or None, follow_redirects=True, timeout=15.0) as client:
            with client.stream("GET", url, headers=headers) as resp:
                if resp.status_code != 200:
                    handler.send_error(502, "Upstream media unavailable")
                    return False
                content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if not content_type.startswith("image/"):
                    handler.send_error(502, "Invalid media content type")
                    return False
                buf = bytearray()
                for chunk in resp.iter_bytes():
                    if not chunk:
                        continue
                    buf.extend(chunk)
                    if len(buf) > _PREVIEW_MEDIA_MAX_BYTES:
                        handler.send_error(502, "Preview media exceeds size limit")
                        return False
                payload = bytes(buf)
        handler.send_response(200)
        handler.send_header("Content-Type", content_type)
        handler.send_header("Content-Length", str(len(payload)))
        handler.send_header("Cache-Control", "private, max-age=300")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.end_headers()
        if getattr(handler, "command", "GET") != "HEAD":
            handler.wfile.write(payload)
        return True
    except (httpx.TimeoutException, TimeoutError):
        handler.send_error(504, "Preview media upstream timeout")
        return False
    except (httpx.HTTPError, OSError):
        handler.send_error(502, "Preview media fetch failed")
        return False


def handle_manual_push(handler, body, *, load_raw_config) -> bool:
    """POST /api/social/manual_push：解析、下载、定向推送并按需归档。"""
    request_id = _request_id()
    try:
        if not isinstance(body, dict):
            raise SocialToolRequestError("请求体必须是 JSON 对象")
        url = _validate_url(body.get("url"))
        raw_channels = body.get("channels")
        if "channels" not in body and "targets" in body:
            raw_channels = body.get("targets")
        targets = _validate_channels(raw_channels)
        raw_config = load_raw_config()
        if not isinstance(raw_config, dict):
            raise RuntimeError("配置不是对象")

        from src.social.single_fetcher import manual_push_social_url

        log_all(f"🚀 [社媒工具] 开始手动推送 | request_id={request_id}", is_debug=True)
        try:
            result = manual_push_social_url(
                url,
                raw_config,
                targets,
                _as_bool(body.get("translate"), True),
                _as_bool(body.get("archive"), True),
                request_id=request_id,
            )
        except TypeError:
            result = manual_push_social_url(
                url,
                raw_config,
                targets,
                _as_bool(body.get("translate"), True),
                _as_bool(body.get("archive"), True),
            )
        if not isinstance(result, dict):
            raise RuntimeError("推送器返回格式无效")
        result = dict(result)
        result["request_id"] = request_id
        media_list = result.get("media")
        if isinstance(media_list, list):
            plat = str(result.get("platform") or "").strip().lower()
            for item in media_list:
                if (
                    isinstance(item, dict)
                    and item.get("type") == "image"
                    and item.get("url")
                    and not item.get("preview_url")
                ):
                    preview_url = register_preview_media(str(item["url"]), plat)
                    if preview_url:
                        item["preview_url"] = preview_url
        delivery = _delivery_payload(result)
        if delivery:
            outcome = str(delivery.get("outcome") or "")
            if outcome == "no_route":
                return _error(handler, request_id, "未找到匹配的推送路由，请检查通道是否启用", code=422,
                              error_code="no_matching_route", details={"delivery": delivery})
            if outcome in {"failed", "partial", "error"}:
                return _error(handler, request_id, "推送未完整送达，请查看系统日志并重试", code=502,
                              error_code="delivery_failed", details={
                                  "platform": result.get("platform", ""),
                                  "media_count": result.get("media_count", 0),
                                  "delivery": delivery,
                              })
        log_all(
            f"✅ [社媒工具] 手动推送完成 | request_id={request_id} "
            f"| media={result.get('media_count', 0)}",
            is_debug=True,
        )
        send_json(handler, result)
        return True
    except Exception as exc:
        return _handle_exception(handler, request_id, "manual_push", exc)


__all__ = [
    "handle_manual_push",
    "handle_parse_post",
    "handle_preview_media",
    "register_preview_media",
]
