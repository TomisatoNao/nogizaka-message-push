# ============================================================
# tgbot.py — Telegram Bot 推送（HTML 格式化，支持多 Bot 实例）
# ============================================================
import asyncio
import os
from pathlib import Path
import re
from urllib.parse import urlparse

import httpx

from src.config.store import get_config
from src.constants import ROLE_KEY, ROLE_TRANSLATION
from src.logger import log_all
from src.delivery_receipts import durable_delivery_receipts as durable_delivery_receipts, durable_receipts_enabled

# ---- 模块级状态 ----
_bots: list["TGBot"] = []

# Telegram 文本上限 4096、caption 上限 1024（均按转义后的 HTML 计），各留一点余量
_TELEGRAM_MAX_LENGTH = 4000
_TELEGRAM_CAPTION_MAX = 1000
# Telegram Bot API multipart 直传上限：photo 10MB，video/audio/document 50MB
_TELEGRAM_PHOTO_MAX_BYTES = 10 * 1024 * 1024
_TELEGRAM_MEDIA_MAX_BYTES = 50 * 1024 * 1024
_MEDIA_FETCH_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _scrub_token(text: object, token: str | None) -> str:
    """Replace any literal bot token occurrence with a redacted marker."""
    raw = str(text)
    tok = str(token or "")
    if tok and tok in raw:
        return raw.replace(tok, "***HIDDEN***")
    return raw


def _is_bad_request(exc: Exception) -> bool:
    """判断异常是否为 Telegram 明确返回的 HTTP 400 BadRequest（未投递、可安全改用本地二进制回退）。"""
    try:
        from telegram.error import BadRequest
        if isinstance(exc, BadRequest):
            return True
    except ImportError:
        pass
    return type(exc).__name__ == "BadRequest"


def _guess_media_filename(file_url: str, media_type: str) -> str:
    raw = str(file_url or "")
    path_part = urlparse(raw).path if raw.startswith(("http://", "https://")) else raw
    name = Path(path_part).name if path_part else ""
    if name and "." in name and len(name) <= 120:
        return name
    ext_map = {"image": "jpg", "video": "mp4", "record": "m4a"}
    return f"media.{ext_map.get(media_type, 'bin')}"


def _max_bytes_for_media_type(media_type: str) -> int:
    return _TELEGRAM_PHOTO_MAX_BYTES if media_type == "image" else _TELEGRAM_MEDIA_MAX_BYTES


def _resolve_local_media_bytes(
    file_url: str,
    *,
    member_name: str = "",
    media_type: str = "",
) -> tuple[bytes | None, str]:
    """优先复用本地磁盘或本地归档媒体字节，避免 Telegram 远端拉取私有签名 URL 失败或签名过期。"""
    if not file_url:
        return None, _guess_media_filename(file_url, media_type)

    max_bytes = _max_bytes_for_media_type(media_type)
    fname = _guess_media_filename(file_url, media_type)

    if not file_url.startswith(("http://", "https://")):
        p = Path(file_url)
        if p.is_file():
            try:
                size = p.stat().st_size
                if 0 < size <= max_bytes:
                    return p.read_bytes(), p.name
            except OSError:
                return None, fname
        return None, fname

    if member_name:
        try:
            from src import archive

            local_bytes = archive.find_media_bytes_by_url(member_name, file_url)
            if local_bytes and len(local_bytes) <= max_bytes:
                return local_bytes, fname
        except Exception:  # nosec B110
            pass

    return None, fname


async def _download_remote_media_bytes(
    url: str,
    *,
    media_type: str = "image",
) -> tuple[bytes | None, str]:
    """当 Telegram 远端抓取 URL 返回 BadRequest 时，由本机代为拉取媒体字节用于二进制直传。"""
    fname = _guess_media_filename(url, media_type)
    if not url or not url.startswith(("http://", "https://")):
        return None, fname

    max_bytes = _max_bytes_for_media_type(media_type)
    proxy_url = get_config().runtime.proxy or None
    timeout = httpx.Timeout(connect=10.0, read=45.0, write=15.0, pool=10.0)
    try:
        async with httpx.AsyncClient(
            proxy=proxy_url,
            follow_redirects=True,
            timeout=timeout,
        ) as client:
            resp = await client.get(url, headers={"User-Agent": _MEDIA_FETCH_UA})
            if resp.status_code != 200 or not resp.content:
                return None, fname
            if len(resp.content) > max_bytes:
                return None, fname
            return resp.content, fname
    except Exception:
        return None, fname

# ──────────────────────────────────────────────
# TGBot 实例类
# ──────────────────────────────────────────────
class TGBot:
    """单个 Telegram Bot 实例，独立管理 token 和发送目标。"""
    
    def __init__(self, name: str, token: str, target_chat: str, 
                 remark: str = "",
                 member_filter: list[str] | None = None,
                 blog_filter: list[str] | None = None,
                 social_filter: list[str] | None = None,
                 push_message: bool = True,
                 push_blog: bool = False,
                 push_x: bool = True,
                 push_instagram: bool = True,
                 push_tiktok: bool = True,
                 push_live: bool = True,
                 push_tiktok_live: bool | None = None,
                 push_showroom: bool | None = None,
                 push_alert: bool = False,
                 push_security_alert: bool = False,
                 blog_card_mode: str = "card_and_images",
                 social_card_mode: str = "",
                 translation_mode: str = "bilingual"):
        self.name = name
        self.remark = remark
        self.token = token
        self.target_chat = target_chat
        self.member_filter = member_filter or []
        self.blog_filter = blog_filter or []
        self.social_filter = social_filter or []
        self.push_message = push_message
        self.push_blog = push_blog
        self.push_x = push_x
        self.push_instagram = push_instagram
        self.push_tiktok = push_tiktok
        from src.delivery_policy import (
            normalize_social_card_mode,
            normalize_translation_mode,
            resolve_live_flags,
        )

        resolved_live, resolved_tt_live, resolved_showroom = resolve_live_flags({
            "push_live": push_live,
            "push_tiktok_live": push_tiktok_live,
            "push_showroom": push_showroom,
        })
        self.push_live = resolved_live
        self.push_tiktok_live = resolved_tt_live
        self.push_showroom = resolved_showroom
        self.push_alert = push_alert
        self.push_security_alert = push_security_alert
        self.blog_card_mode = blog_card_mode
        self.social_card_mode = normalize_social_card_mode(social_card_mode)
        self.translation_mode = normalize_translation_mode(translation_mode)
        
        self._bot = None
        self._request = None
        
    def initialize(self) -> None:
        if not self.token:
            return
            
        try:
            from telegram import Bot
            from telegram.request import HTTPXRequest

            proxy_url = get_config().runtime.proxy or None
            try:
                self._request = HTTPXRequest(
                    read_timeout=60,
                    connect_timeout=10,
                    write_timeout=60,
                    proxy=proxy_url,
                )
            except (TypeError, ValueError):
                self._request = HTTPXRequest(
                    read_timeout=60,
                    connect_timeout=10,
                    write_timeout=60,
                    proxy_url=proxy_url,
                )
            self._bot = Bot(token=self.token, request=self._request)
        except ImportError:
            log_all("⚠️ python-telegram-bot 未安装，Telegram 推送不可用", is_error=True)
            self._bot = None
            
    async def get_me(self):
        if not self._bot:
            raise Exception("Bot not initialized")
        return await self._bot.get_me()

    async def _send_with_retry(self, label: str, action) -> bool:
        """执行一次 Telegram API 调用，带超时容忍与 flood control 重试。"""
        from telegram.error import RetryAfter, TimedOut

        for attempt in range(1, 4):
            try:
                await action()
                return True
            except TimedOut:
                if durable_receipts_enabled():
                    log_all(f"⚠️ TG Bot [{self.name}] {label}送达未确认，停止后续发送并等待核实", is_error=True)
                    return False
                log_all(f"⚠️ TG Bot [{self.name}] {label}超时（服务端可能已收到），视为成功", is_error=True)
                return True
            except RetryAfter as e:
                wait = _retry_wait(e)
                if attempt < 3:
                    log_all(f"⚠️ TG Bot [{self.name}] {label}触发 flood control，{wait:.1f}s 后重试 ({attempt}/3)", is_error=True)
                    await asyncio.sleep(wait)
                else:
                    log_all(f"❌ TG Bot [{self.name}] {label} flood control 重试耗尽 ({attempt}/3)", is_error=True)
                    return False
            except Exception as e:
                safe_err = str(e).replace(self.token, "***") if self.token else str(e)
                if durable_receipts_enabled():
                    detail = f"{type(e).__name__}: {safe_err[:240]}" if safe_err else type(e).__name__
                    log_all(f"⚠️ TG Bot [{self.name}] {label}未确认完成 ({detail})，禁止自动重试", is_error=True)
                    return False
                if attempt < 3:
                    wait = _retry_wait(e) or (2 ** attempt)
                    log_all(f"⚠️ TG Bot [{self.name}] {label}失败 ({attempt}/3): {safe_err}，{wait:.1f}s 后重试", is_error=True)
                    await asyncio.sleep(wait)
                else:
                    log_all(f"❌ TG Bot [{self.name}] {label}彻底失败 (已重试 3 次): {safe_err}", is_error=True)
                    return False

        return False

    async def _send_html(self, chat_id: str, html: str) -> bool:
        if not html or not html.strip() or not self._bot:
            return True

        from telegram.constants import ParseMode
        return await self._send_with_retry("发送", lambda: self._bot.send_message(
            chat_id=chat_id,
            text=html,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        ))

    async def _post_message(self, chat_id: str, text: str) -> bool:
        return await self._send_html(chat_id, _to_html(text, _TELEGRAM_MAX_LENGTH))

    async def _post_media(
        self,
        chat_id: str,
        media_type: str,
        file_url: str,
        caption: str = "",
        *,
        member_name: str = "",
    ) -> bool:
        from telegram.constants import ParseMode
        
        if not self._bot:
            return False

        safe_caption = _to_html(caption, _TELEGRAM_CAPTION_MAX) if caption else ""
        kwargs = {
            "chat_id": chat_id,
            "caption": safe_caption or None,
            "parse_mode": ParseMode.HTML if safe_caption else None,
        }

        local_bytes, fname = _resolve_local_media_bytes(
            file_url, member_name=member_name, media_type=media_type
        )
        if local_bytes is not None:
            log_all(
                f"📦 TG Bot [{self.name}] 媒体直接复用本地二进制 ({len(local_bytes)} 字节): {fname}",
                is_debug=True,
            )

        if media_type == "image":
            async def _send_photo_payload(payload: str | bytes, filename: str) -> None:
                try:
                    await self._bot.send_photo(photo=payload, **kwargs)
                except Exception as ex:
                    if "invalid_dimensions" in str(ex).lower():
                        log_all(f"ℹ️ TG Bot [{self.name}] 图片超出 Telegram 比例/尺寸限制，自动转为文档发送", is_debug=True)
                        doc_kwargs = {**kwargs, "filename": filename} if isinstance(payload, bytes) else kwargs
                        await self._bot.send_document(document=payload, **doc_kwargs)
                    else:
                        raise

            async def action():
                if local_bytes is not None:
                    await _send_photo_payload(local_bytes, fname)
                    return
                try:
                    await _send_photo_payload(file_url, fname)
                except Exception as ex:
                    if _is_bad_request(ex) and file_url.startswith(("http://", "https://")):
                        log_all(
                            f"ℹ️ TG Bot [{self.name}] 远端图片 URL 被 Telegram 拒绝 ({ex})，自动回退本地下载后二进制直传",
                            is_debug=True,
                        )
                        dl_bytes, dl_name = await _download_remote_media_bytes(file_url, media_type="image")
                        if dl_bytes:
                            await _send_photo_payload(dl_bytes, dl_name)
                            return
                    raise
        elif media_type == "video":
            async def action():
                if local_bytes is not None:
                    await self._bot.send_video(
                        video=local_bytes, filename=fname, supports_streaming=True, **kwargs
                    )
                    return
                try:
                    await self._bot.send_video(video=file_url, **kwargs)
                except Exception as ex:
                    if _is_bad_request(ex) and file_url.startswith(("http://", "https://")):
                        log_all(
                            f"ℹ️ TG Bot [{self.name}] 远端视频 URL 被 Telegram 拒绝 ({ex})，自动回退本地下载后二进制直传",
                            is_debug=True,
                        )
                        dl_bytes, dl_name = await _download_remote_media_bytes(file_url, media_type="video")
                        if dl_bytes:
                            await self._bot.send_video(
                                video=dl_bytes, filename=dl_name, supports_streaming=True, **kwargs
                            )
                            return
                    raise
        elif media_type == "record":
            async def action():
                if local_bytes is not None:
                    await self._bot.send_audio(audio=local_bytes, filename=fname, **kwargs)
                    return
                try:
                    await self._bot.send_audio(audio=file_url, **kwargs)
                except Exception as ex:
                    if _is_bad_request(ex) and file_url.startswith(("http://", "https://")):
                        log_all(
                            f"ℹ️ TG Bot [{self.name}] 远端音频 URL 被 Telegram 拒绝 ({ex})，自动回退本地下载后二进制直传",
                            is_debug=True,
                        )
                        dl_bytes, dl_name = await _download_remote_media_bytes(file_url, media_type="record")
                        if dl_bytes:
                            await self._bot.send_audio(audio=dl_bytes, filename=dl_name, **kwargs)
                            return
                    raise
        else:
            link = f'\n\n📎 <a href="{_escape_html(file_url)}">媒体文件</a>'
            return await self._send_html(chat_id, safe_caption + link)

        return await self._send_with_retry("媒体发送", action)

    async def send_photo_file(self, file_path_or_bytes: str | bytes, caption: str = "") -> bool:
        """发送本地图片文件或二进制数据。若遇到 Telegram 超长图片限制自动降级为 document 发送。"""
        if not self._bot or not self.target_chat or not file_path_or_bytes:
            return False
        from telegram.constants import ParseMode
        safe_caption = _to_html(caption, _TELEGRAM_CAPTION_MAX) if caption else ""
        kwargs = {
            "chat_id": self.target_chat,
            "caption": safe_caption or None,
            "parse_mode": ParseMode.HTML if safe_caption else None,
        }
        try:
            if isinstance(file_path_or_bytes, str):
                with open(file_path_or_bytes, "rb") as f:
                    data = f.read()
            else:
                data = file_path_or_bytes
            async def action():
                try:
                    await self._bot.send_photo(photo=data, **kwargs)
                except Exception as ex:
                    if "invalid_dimensions" in str(ex).lower():
                        log_all(f"ℹ️ TG Bot [{self.name}] 博客长图超出 Telegram 比例/尺寸限制，自动转为无损文档格式发送", is_debug=True)
                        await self._bot.send_document(document=data, filename="blog_card.jpg", **kwargs)
                    else:
                        raise
            return await self._send_with_retry("本地图片发送", action)
        except Exception as e:
            log_all(
                f"⚠️ TG Bot [{self.name}] 本地图片读取或发送失败: {_scrub_token(e, getattr(self, 'token', ''))}",
                is_error=True,
            )
            return False

    async def send_media_group_photos(self, photos: list[str], caption: str = "") -> bool:
        """发送 Telegram 图片专辑组（支持全量图片分批，第一张附带 Caption）。"""
        if not self._bot or not self.target_chat or not photos:
            return False
            
        from telegram import InputMediaPhoto
        from telegram.constants import ParseMode
        
        batches = [photos[i:i+10] for i in range(0, len(photos), 10)]
        safe_caption = _to_html(caption, _TELEGRAM_CAPTION_MAX) if caption else ""
        all_ok = True
        
        for bi, batch in enumerate(batches):
            if len(batch) == 1:
                ok = await self._post_media(
                    self.target_chat, "image", batch[0], caption if bi == 0 else ""
                )
                all_ok = all_ok and ok
                if not ok and bi == 0 and caption:
                    await self._post_message(self.target_chat, caption)
                continue
            media = []
            for i, url in enumerate(batch):
                cap = safe_caption if (bi == 0 and i == 0) else None
                pm = ParseMode.HTML if cap else None
                local_bytes, _fname = _resolve_local_media_bytes(url, media_type="image")
                media.append(InputMediaPhoto(media=local_bytes or url, caption=cap, parse_mode=pm))
                
            async def action(b=media, raw_urls=batch, batch_idx=bi):
                try:
                    await self._bot.send_media_group(chat_id=self.target_chat, media=b)
                except Exception as ex:
                    if _is_bad_request(ex) and any(
                        isinstance(u, str) and u.startswith(("http://", "https://")) for u in raw_urls
                    ):
                        log_all(
                            f"ℹ️ TG Bot [{self.name}] 媒体组 URL 被 Telegram 拒绝 ({ex})，自动回退本地下载后二进制直传",
                            is_debug=True,
                        )
                        downloaded = await asyncio.gather(
                            *(_download_remote_media_bytes(u, media_type="image") for u in raw_urls)
                        )
                        binary_media = []
                        for idx, (dl_bytes, _dl_name) in enumerate(downloaded):
                            if not dl_bytes:
                                continue
                            cap = safe_caption if (batch_idx == 0 and len(binary_media) == 0) else None
                            pm = ParseMode.HTML if cap else None
                            binary_media.append(InputMediaPhoto(media=dl_bytes, caption=cap, parse_mode=pm))
                        if len(binary_media) >= 2:
                            await self._bot.send_media_group(chat_id=self.target_chat, media=binary_media)
                            return
                        if len(binary_media) == 1:
                            await self._bot.send_photo(
                                chat_id=self.target_chat,
                                photo=binary_media[0].media,
                                caption=safe_caption if batch_idx == 0 else None,
                                parse_mode=ParseMode.HTML if (batch_idx == 0 and safe_caption) else None,
                            )
                            return
                    raise

            ok = await self._send_with_retry("Telegram 媒体组", action)
            if not ok:
                if durable_receipts_enabled():
                    all_ok = False
                else:
                    fallback_ok = True
                    for i, url in enumerate(batch):
                        cap = caption if (bi == 0 and i == 0) else ""
                        sent = await self._post_media(self.target_chat, "image", url, cap)
                        fallback_ok = fallback_ok and sent
                        if not sent and bi == 0 and i == 0 and caption:
                            await self._post_message(self.target_chat, caption)
                    all_ok = all_ok and fallback_ok
            if bi < len(batches) - 1:
                await asyncio.sleep(1.0)
        return all_ok

    async def send_translation_tg(self, pairs: list[tuple[str, str] | str]) -> bool:
        """发送 Telegram 中日对照正文（日文斜体<i>，中文常规体，照片占位符[写真X]，自动切分<=4000字符）。"""
        if not self._bot or not self.target_chat or not pairs:
            return True
            
        import html as _html
        blocks = []
        for item in pairs:
            if isinstance(item, tuple):
                ja, zh = item
                ja_esc = _html.escape(ja)
                zh_esc = _html.escape(zh)
                block = f"<i>{ja_esc}</i>"
                if zh_esc:
                    block += f"\n{zh_esc}"
                blocks.append(block)
            elif isinstance(item, str):
                blocks.append(item)
            
        TELEGRAM_MAX = 3900
        parts = []
        buf = ""
        for block in blocks:
            if len(buf) + len(block) + 2 <= TELEGRAM_MAX:
                buf = (buf + "\n\n" + block) if buf else block
            else:
                if buf:
                    parts.append(buf)
                buf = block
        if buf:
            parts.append(buf)
            
        all_ok = True
        for part in parts:
            sent = await self._send_html(self.target_chat, part)
            if not sent:
                all_ok = False
            await asyncio.sleep(0.5)
        return all_ok

    async def send_member_message(self, message_chain: list[dict], *, member_name: str = "") -> bool:
        if not self._bot or not self.target_chat:
            return not durable_receipts_enabled()

        caption, media_list, translation = _chain_extract(message_chain)
        full_text = caption + translation
        ok = True

        if not media_list:
            return await self._post_message(self.target_chat, full_text) if full_text else True

        caption_fits = len(_escape_html(full_text)) <= _TELEGRAM_CAPTION_MAX
        if not caption_fits and full_text:
            if not await self._post_message(self.target_chat, full_text):
                if durable_receipts_enabled():
                    return False
                ok = False
            await asyncio.sleep(0.5)

        for i, (media_type, file_url) in enumerate(media_list):
            cap = full_text if (caption_fits and i == 0) else ""
            if not await self._post_media(
                self.target_chat, media_type, file_url, cap, member_name=member_name
            ):
                if durable_receipts_enabled():
                    return False
                ok = False
            if i < len(media_list) - 1:
                await asyncio.sleep(0.5)

        return ok

    async def send_text(self, text: str, title: str = "") -> bool:
        if not self._bot or not self.target_chat:
            return False
        body = _to_html(text, _TELEGRAM_MAX_LENGTH - 64)
        prefix = f"<b>{_escape_html(title)}</b>\n" if title else ""
        return await self._send_html(self.target_chat, prefix + body)

    async def send_photo_bytes(
        self,
        image_bytes: bytes,
        *,
        caption: str = "",
        filename: str = "image.png",
    ) -> bool:
        """向配置的 Telegram 目标直接上传 PNG/JPEG 字节图片（用于私聊告警截图）。"""
        if not self._bot or not self.target_chat or not image_bytes:
            return False
        from telegram.constants import ParseMode

        safe_caption = _to_html(caption, _TELEGRAM_CAPTION_MAX) if caption else ""

        async def _action() -> None:
            try:
                await self._bot.send_photo(  # type: ignore[union-attr]
                    chat_id=self.target_chat,
                    photo=image_bytes,
                    filename=filename or "image.png",
                    caption=safe_caption or None,
                    parse_mode=ParseMode.HTML if safe_caption else None,
                )
            except Exception as ex:
                if "invalid_dimensions" in str(ex).lower():
                    await self._bot.send_document(  # type: ignore[union-attr]
                        chat_id=self.target_chat,
                        document=image_bytes,
                        filename=filename or "image.png",
                        caption=safe_caption or None,
                        parse_mode=ParseMode.HTML if safe_caption else None,
                    )
                else:
                    raise

        return await self._send_with_retry("发送告警截图", _action)


# ──────────────────────────────────────────────
# 全局 API
# ──────────────────────────────────────────────

def initialize() -> None:
    """在事件循环内调用，初始化所有配置的 TG Bot 实例。"""
    global _bots
    delivery = get_config().delivery
    if not delivery.enable_tg_bot:
        _bots = []
        return

    new_bots: list[TGBot] = []

    # 仅用于迁移提示：旧变量存在时也不会参与凭证解析或 Bot 初始化。
    if os.getenv("TG_BOT_TOKEN", "").strip():
        log_all(
            "⚠️ 检测到已废弃的 TG_BOT_TOKEN；该变量不会被使用，"
            "请为每个 Bot 配置对应的专属 <Bot名称大写>_TOKEN",
            is_warning=True,
        )

    for bot_cfg in delivery.tg_bots:
        if not bot_cfg.get("token"):
            name = str(bot_cfg.get("name") or "未命名 Bot")
            token_env = bot_cfg.get("token_env") or "<Bot名称大写>_TOKEN"
            log_all(
                f"⚠️ TG Bot [{name}] 未配置专属 Token（需要 {token_env}），已跳过",
                is_warning=True,
            )
            continue

        bot = TGBot(
            name=bot_cfg.get("name", "tg_unnamed"),
            remark=bot_cfg.get("remark", ""),
            token=bot_cfg.get("token", ""),
            target_chat=bot_cfg.get("target_chat", ""),
            member_filter=list(bot_cfg.get("member_filter") or []),
            blog_filter=list(bot_cfg.get("blog_filter") or []),
            social_filter=list(bot_cfg.get("social_filter") or []),
            push_message=bool(bot_cfg.get("push_message", True)),
            push_blog=bool(bot_cfg.get("push_blog", False)),
            push_x=bool(bot_cfg.get("push_x", True)),
            push_instagram=bool(bot_cfg.get("push_instagram", True)),
            push_tiktok=bool(bot_cfg.get("push_tiktok", True)),
            push_live=bool(bot_cfg.get("push_live", True)),
            push_tiktok_live=bot_cfg.get("push_tiktok_live"),
            push_showroom=bot_cfg.get("push_showroom"),
            push_alert=bool(bot_cfg.get("push_alert", False)),
            push_security_alert=bool(bot_cfg.get("push_security_alert", False)),
            blog_card_mode=bot_cfg.get("blog_card_mode", "card_and_images"),
            social_card_mode=str(bot_cfg.get("social_card_mode") or ""),
            translation_mode=str(bot_cfg.get("translation_mode") or "bilingual"),
        )
        bot.initialize()
        if bot._bot:
            new_bots.append(bot)
            display_name = f"{bot.name} ({bot.remark})" if bot.remark else bot.name
            log_all(f"📝 注册 TG Bot: {display_name}")
    _bots = new_bots

def get_configured_bots() -> list[TGBot]:
    return _bots

def _chain_extract(message_chain: list[dict]) -> tuple[str, list[tuple[str, str]], str]:
    text_parts: list[str] = []
    media: list[tuple[str, str]] = []
    translation = ""

    for item in message_chain:
        msg_type = item.get("type")
        data = item.get("data", {})

        if msg_type == "text":
            text = data.get("text", "")
            if item.get(ROLE_KEY) == ROLE_TRANSLATION:
                translation = text
            else:
                text_parts.append(text)
        elif msg_type in {"image", "video", "record"}:
            file_url = data.get("file", "")
            if file_url:
                media.append((msg_type, file_url))

    return "\n".join(text_parts), media, translation

def _escape_html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def media_caption_fits(text: str) -> bool:
    """提醒必须完整放进 caption；过长时由调用方改发独立文字消息。"""
    return len(_escape_html(text)) <= _TELEGRAM_CAPTION_MAX

def _to_html(text: str, limit: int) -> str:
    safe = _escape_html(text)
    if len(safe) <= limit:
        return safe
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if len(_escape_html(text[:mid])) <= limit - 3:
            lo = mid
        else:
            hi = mid - 1
    return _escape_html(text[:lo]) + "..."

def _retry_wait(exc: Exception) -> float:
    retry_attr = getattr(exc, "retry_after", None)
    if retry_attr is not None:
        return float(retry_attr) + 0.5
    m = re.search(r"Retry in (\d+(?:\.\d+)?)", str(exc))
    if m:
        return float(m.group(1)) + 0.5
    return 0.0

async def health_check() -> bool:
    """验证所有 Bot Token 有效性。"""
    if get_config().delivery.enable_tg_bot and not _bots:
        log_all(
            "⚠️ Telegram Bot 已启用，但没有配置可用的专属 Token，"
            "请检查每个 Bot 的 <Bot名称大写>_TOKEN",
            is_warning=True,
        )
        return False
        
    any_ok = False
    for bot in _bots:
        display_name = f"{bot.name} ({bot.remark})" if bot.remark else bot.name
        try:
            me = await bot.get_me()
            log_all(f"🟢 TG Bot [{display_name}] 连通正常 (@{me.username})")
            any_ok = True
        except Exception as e:
            log_all(
                f"🔴 TG Bot [{display_name}] 无法连接: {_scrub_token(e, getattr(bot, 'token', ''))}",
                is_error=True,
            )
            
    return any_ok
