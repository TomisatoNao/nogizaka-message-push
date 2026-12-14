"""
social/formatter.py — 社交平台 QQ 推送格式化

**只服务新增平台**，既有 melink / showroom / youtube 的推送格式完全不变。

统一动态格式：
    平台：X
    作者：xxx
    发布时间：xxx
    内容（原文）：
    xxx
    内容（中文）：
    xxx
    媒体数量：2
    链接：https://...

直播通知格式见 build_live_start_message / build_live_end_message。
"""

from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from src.social.models import Post

_TRACKING_QUERY_KEYS = frozenset({
    "igsh", "igshid", "bqrl", "ig_mid", "ig_rid", "ig_cache_key",
    "s", "t", "si", "ref_src", "ref_url",
    "is_from_webapp", "sender_device", "sender_web_id",
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
})


def clean_social_url(url: str) -> str:
    """剥离社媒链接中的追踪参数，保留干净规范的短链。"""
    raw = (url or "").strip()
    if not raw or "?" not in raw:
        return raw
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or "").lower()
        # Instagram 帖子/Reel/TV 分享链接频繁轮换随机 4 字母追踪参数（igsh/bqrl/dmpr 等），
        # 仅保留 img_index 即可还原完整语义。
        if host in {"instagram.com", "www.instagram.com"} and any(
            seg in parts.path.lower() for seg in ("/p/", "/reel/", "/tv/")
        ):
            kept = [
                (k, v)
                for k, v in parse_qsl(parts.query, keep_blank_values=False)
                if k.lower() == "img_index"
            ]
        else:
            kept = [
                (k, v)
                for k, v in parse_qsl(parts.query, keep_blank_values=False)
                if k.lower() not in _TRACKING_QUERY_KEYS and not k.lower().startswith("utm_")
            ]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), ""))
    except Exception:
        return raw

_JST = timezone(timedelta(hours=9))
_CST = timezone(timedelta(hours=8))

# 平台展示名与 Emoji 图标
PLATFORM_ICONS = {
    "x": "𝕏 X",
    "instagram": "📷 Instagram",
    "tiktok": "🎵 TikTok",
    "tiktok_live": "🔴 TikTok Live",
    "showroom": "📺 SHOWROOM",
}

PLATFORM_LABELS = {
    "x": "X",
    "instagram": "Instagram",
    "tiktok": "TikTok",
    "tiktok_live": "TikTok Live",
    "showroom": "SHOWROOM",
}

# 内容形态展示名（附在平台后，如「📷 Instagram (Story)」）
KIND_LABELS = {
    "post": "",
    "feed": "",
    "photo": "",
    "carousel": "",
    "reel": "Reel",
    "story": "Story",
    "retweet": "转推",
    "quote": "引用推文",
    "video": "",
    "live": "直播",
    "live_start": "直播",
}

# ── 社交平台专用翻译提示词 ─────────────────────────────────
# 与 translator.py 既有的 _SYSTEM_PROMPT 相互独立：
# 既有提示词会为日文梗补充注释，而这里按需求要求「不润色、不总结、不解释」。
SOCIAL_TRANSLATE_PROMPT = """\
你是一名专业的社交媒体文本翻译，把输入文本翻译成简体中文。

严格遵循以下规则：
1. 只输出译文本身，不要任何前后缀、说明、标题或引号。
2. 完整保留所有 Emoji，位置与原文一致。
3. 完整保留所有 Hashtag（#标签），标签内容不翻译、不改写。
4. 完整保留所有 @用户名，不翻译、不改写、不删除。
5. 完整保留所有 URL 链接，原样输出。
6. **人名与昵称一律原样保留原文写法**，绝不翻译、绝不音译、绝不改写、
   绝不换成其它写法。范围包括：
   - 本名：鈴木瞳美 → 鈴木瞳美
   - 昵称／爱称，含 ちゃん・くん・さん・たん・っち 等后缀：
     おぎちゃん → おぎちゃん（**不可**译成「小荻」）
     さやちゃん → さやちゃん（**不可**译成「小纱」）
   - 团体名及其爱称：ノイミー → ノイミー（**不可**换写成「≠ME」），
     イコラブ → イコラブ（**不可**换写成「=LOVE」），≠ME → ≠ME
   - 账号名、品牌名、专辑/歌曲名
   即使某个昵称在中文圈另有惯用译法，也一律保持原文不动。
   ⚠️ 只有「人名/昵称」这几个词保持原文，**句子其余部分必须照常译成简体中文**，
   绝不允许把整句原样返回。示例：
     おぎちゃんがイヤリング貸してくれた🥹 → おぎちゃん借给我耳环了🥹
7. 不润色、不美化、不扩写、不总结、不解释、不添加注释。
8. 只做自然、忠实的翻译，保持原文语气与断行结构。
9. 如果原文本身已经是中文，原样返回原文。"""


def platform_label(post_or_platform, kind: str = "") -> str:
    """生成平台名称（含形态标识）。"""
    if isinstance(post_or_platform, Post):
        platform = post_or_platform.platform
        kind = kind or post_or_platform.extra.get("kind", "")
    else:
        platform = str(post_or_platform)
    label = PLATFORM_ICONS.get(platform, platform.upper())
    suffix = KIND_LABELS.get(kind, "")
    return f"{label} ({suffix})" if suffix else label


def fmt_ts(ts: float | int | None, tz=_JST, suffix: str = "JST") -> str:
    """时间戳 → 人类可读字符串（沿用项目 JST 惯例）。"""
    if not ts:
        return ""
    try:
        s = datetime.fromtimestamp(float(ts), tz=tz).strftime("%Y-%m-%d %H:%M:%S")
        return f"{s} {suffix}".strip()
    except (ValueError, OSError, OverflowError):
        return ""


def normalize_social_timestamp(raw: str | None) -> str:
    """将 ISO-8601 / RFC 2822 等原始社媒时间戳统一转换为 JST 展示格式。"""
    ts_str = str(raw or "").strip()
    if not ts_str:
        return fmt_ts(time.time())

    # 1. ISO-8601（兼容 Python 3.10 的 Z 结尾格式）
    iso_candidate = f"{ts_str[:-1]}+00:00" if ts_str.endswith(("Z", "z")) else ts_str
    if "T" in ts_str or "+" in ts_str[10:] or ts_str.endswith(("Z", "z")):
        try:
            dt = datetime.fromisoformat(iso_candidate)
            if dt.tzinfo is not None:
                return dt.astimezone(_JST).strftime("%Y-%m-%d %H:%M:%S JST")
            return dt.strftime("%Y-%m-%d %H:%M:%S JST")
        except ValueError:
            pass

    # 2. RFC 2822（如 Twitter/X 旧接口返回的 "Thu Dec 10 05:56:49 +0000 2026"）
    if any(ch.isalpha() for ch in ts_str) and not ts_str.endswith(("JST", "CST", "UTC")):
        try:
            dt = parsedate_to_datetime(ts_str)
            if dt is not None and dt.tzinfo is not None:
                return dt.astimezone(_JST).strftime("%Y-%m-%d %H:%M:%S JST")
        except (TypeError, ValueError, IndexError):
            pass

    if ts_str.endswith(("JST", "CST", "UTC")):
        return ts_str
    return f"{ts_str} JST"


def fmt_now_cst() -> str:
    return datetime.now(_CST).strftime("%Y-%m-%d %H:%M:%S CST")


def fmt_duration(seconds: float | int) -> str:
    """秒 → "2h 13m 05s" 形式。"""
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return "未知"
    if total < 0:
        total = 0
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m {s:02d}s"
    if m:
        return f"{m}m {s:02d}s"
    return f"{s}s"


def fmt_size(num_bytes: float | int) -> str:
    """字节 → 人类可读体积。"""
    try:
        n = float(num_bytes)
    except (TypeError, ValueError):
        return "未知"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def collect_alts(post: Post) -> list[tuple]:
    """收集图片的 alt 描述，返回 [(图片序号, alt 文本), ...]。

    X 的无障碍描述（alt）常常包含正文没有的信息，值得连同正文一起展示。
    """
    out = []
    idx = 0
    for m in post.media:
        if m.type != "image":
            continue
        idx += 1
        if m.alt_text and m.alt_text.strip():
            out.append((idx, m.alt_text.strip()))
    return out


def build_post_message(post: Post, translated: str | None = None,
                       alt_translations: dict | None = None) -> str:
    """按统一格式渲染一条社交动态。

    与 Message 推送和 Blog 推送风格保持一致：
    1. 顶部 Header：平台图标 + 平台名 + 账号/成员名 + 时间戳
    2. 正文原文直接输出（无冗余字段标签）
    3. 译文段以纯空行紧随原文输出（与 Message 保持一致，无横线隔断）
    4. 底部输出精简链接
    """
    kind = post.extra.get("kind", "")
    plat_str = platform_label(post, kind)

    author_name = post.author or ""
    member_name = post.extra.get("member_name", "")
    if member_name and member_name != author_name:
        clean_acc = author_name.lstrip("@")
        display_author = f"{member_name} (@{clean_acc})"
    else:
        display_author = author_name

    header_parts = [plat_str]
    if display_author:
        header_parts.append(display_author)
    ts_str = normalize_social_timestamp(post.timestamp)

    header_parts.append(ts_str)
    header = " · ".join(header_parts)

    sections = [header]

    # 正文原文
    orig_text = (post.text or "").strip()
    if orig_text:
        sections.append(orig_text)

        # 译文段（存在且与原文不同时展示，用轻盈分隔符避免多段原文与译文混连）
        trans_text = (translated or "").strip()
        if trans_text and trans_text != orig_text:
            sections.append(f"── 译文 ──\n{trans_text}")

    # 图片无障碍描述 (alt)
    alts = collect_alts(post)
    if alts:
        zh_map = alt_translations or {}
        alt_lines = []
        for i, text in alts:
            zh = zh_map.get(i)
            if zh and zh.strip() and zh.strip() != text:
                alt_lines.append(f"[图{i}] {zh.strip()} ({text})")
            else:
                alt_lines.append(f"[图{i}] {text}")
        if alt_lines:
            sections.append("🖼️ 图片描述：\n" + "\n".join(alt_lines))

    # 引用推文 / 转推
    quoted = post.extra.get("quoted_text", "")
    if quoted:
        qa = post.extra.get("quoted_author", "")
        q_header = f"🔁 引用推文 (@{qa.lstrip('@')}):" if qa else "🔁 引用推文:"
        quoted_body = "\n".join(f"▎ {line}" for line in str(quoted).strip().splitlines())
        sections.append(f"{q_header}\n{quoted_body}")

    # 净化后的干净链接
    url = clean_social_url(post.extra.get("url", ""))
    if url:
        sections.append(f"🔗 {url}")

    return "\n\n".join(sections)


def build_live_start_message(*, author: str, start_time: str, live_url: str,
                             platform: str = "TikTok Live",
                             recording: bool = True,
                             stream_url: str = "") -> str:
    """开播提醒。"""
    status_line = "⏺️ 状态：已开启自动录制" if recording else "👀 状态：直播进行中"
    sections = [
        f"🔴 {platform} 开播提醒 · {author}\n开播时间：{start_time}",
        status_line,
        f"🔗 直播链接：{live_url}",
    ]
    clean_stream = str(stream_url or "").strip()
    if clean_stream:
        sections.append(f"📺 播放流直链（m3u8）：\n{clean_stream}")
    return "\n\n".join(sections)


def make_qq_official_link_safe_text(text: str) -> str:
    """去除可能触发 QQ 官方 Bot 外链拦截的播放流段落与 URL 协议前缀。"""
    import re

    cleaned = re.sub(
        r"\n*📺 播放流直链（m3u8）：\n[^\n]+",
        "",
        str(text or ""),
    )
    cleaned = re.sub(r"https?://", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def build_live_end_message(*, author: str, start_time: str, end_time: str,
                           duration: str, size: str, save_path: str = "",
                           part_count: int = 0, note: str = "",
                           platform: str = "TikTok",
                           download_url: str = "") -> str:
    """直播录制完成通知。"""
    lines = [
        f"🔴 {platform} 直播录制完成 · {author}",
        f"⏱️ 直播时间：{start_time} ~ {end_time}（{duration}）",
        f"📁 录像大小：{size}",
    ]
    if part_count:
        lines.append(f"📦 分段数量：{part_count}")
    if note:
        lines.append(f"📝 备注：{note}")
    clean_dl = str(download_url or "").strip()
    if clean_dl:
        lines.append(f"📥 下载/回放：{clean_dl}")
    elif save_path:
        lines.append(f"💾 保存路径：{save_path}")
    return "\n\n".join(lines)


def chunk_text(text: str, max_chars: int = 1500) -> list[str]:
    """把长文本按行边界切成多条，避免超过 QQ 单条消息长度上限。"""
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    buf: list[str] = []
    size = 0
    for line in text.split("\n"):
        # 单行本身就超长 → 硬切
        while len(line) > max_chars:
            if buf:
                chunks.append("\n".join(buf))
                buf, size = [], 0
            chunks.append(line[:max_chars])
            line = line[max_chars:]
        if size + len(line) + 1 > max_chars and buf:
            chunks.append("\n".join(buf))
            buf, size = [], 0
        buf.append(line)
        size += len(line) + 1
    if buf:
        chunks.append("\n".join(buf))
    return chunks
