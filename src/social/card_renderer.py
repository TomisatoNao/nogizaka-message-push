"""src/social/card_renderer.py — 社媒动态精致信息卡渲染器（Playwright + HTML/CSS）。

核心设计原则：
  - **原图与原视频零妥协**：默认 ``header`` 模式只渲染平台徽标、作者、时间、
    清晰中日双语正文、引用推文与底部媒体统计角标（不重复拼原图），
    由通道适配器紧接着发出全部无损原图与原始视频。
  - 可选 ``overview`` 模式额外在卡片内附带多图/视频缩略网格，便于群外一图总览。
  - 若环境未安装 Playwright 或渲染异常，静默返回 ``None``，调用方无缝回退精排纯文本。
"""

from __future__ import annotations

import asyncio
import base64
import html as html_lib
import os
from pathlib import Path
import tempfile
import time

from src.logger import log_all
from src.social.formatter import clean_social_url, collect_alts, fmt_ts
from src.social.models import MediaItem, Post

_PLATFORM_THEMES: dict[str, dict[str, str]] = {
    "x": {
        "name": "X",
        "badge": "𝕏",
        "accent": "#111827",
        "grad": "linear-gradient(135deg, #111827 0%, #374151 100%)",
        "pill_bg": "#f3f4f6",
        "pill_fg": "#111827",
    },
    "instagram": {
        "name": "Instagram",
        "badge": "IG",
        "accent": "#c026d3",
        "grad": "linear-gradient(135deg, #f59e0b 0%, #ec4899 50%, #7c3aed 100%)",
        "pill_bg": "#fdf2f8",
        "pill_fg": "#be185d",
    },
    "tiktok": {
        "name": "TikTok",
        "badge": "TT",
        "accent": "#0f172a",
        "grad": "linear-gradient(135deg, #06b6d4 0%, #0f172a 50%, #f43f5e 100%)",
        "pill_bg": "#ecfeff",
        "pill_fg": "#0e7490",
    },
}

_GROUP_ACCENTS: dict[str, tuple[str, str, str]] = {
    "nogizaka": ("乃木坂46", "#742581", "#f3e8ff"),
    "sakurazaka": ("櫻坂46", "#db2777", "#fce7f3"),
    "hinatazaka": ("日向坂46", "#0284c7", "#e0f2fe"),
}


def _detect_member_group(post: Post) -> tuple[str, str, str] | None:
    """尝试从成员名匹配三坂道团别主题色。"""
    candidate = str(post.extra.get("member_name") or post.author or "").strip()
    if not candidate:
        return None
    norm = candidate.replace(" ", "").replace("　", "").replace("_", "").lower()
    try:
        from src import sakamichi_roster

        for g_key, roster in sakamichi_roster.ALL_ROSTERS.items():
            for name_k in roster:
                if name_k.replace(" ", "").replace("　", "").lower() == norm:
                    return _GROUP_ACCENTS.get(g_key)
    except Exception:
        return None
    return None


def _file_data_uri(path: str, *, max_dim: int = 760) -> str | None:
    """读取本地图片并轻量缩略为预览 JPEG data URI（无论原图多大均 100% 正常上卡）。"""
    if not path or not os.path.isfile(path):
        return None
    try:
        import io
        from PIL import Image, ImageOps

        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            elif img.mode == "L":
                img = img.convert("RGB")
            if max(img.size) > max_dim:
                img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=84, optimize=True)
            return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
    except Exception:
        pass
    try:
        if os.path.getsize(path) > 6 * 1024 * 1024:
            return None
        raw = Path(path).read_bytes()
        if not raw:
            return None
        ext = Path(path).suffix.lower()
        mime = {
            ".png": "image/png",
            ".webp": "image/webp",
            ".gif": "image/gif",
        }.get(ext, "image/jpeg")
        return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
    except OSError:
        return None


def _nl2br_escaped(text: str) -> str:
    return html_lib.escape(text.strip()).replace("\n", "<br/>")


def build_social_card_html(
    post: Post,
    *,
    translated: str | None = None,
    alt_translations: dict | None = None,
    mode: str = "header",
) -> str:
    """构建高保真社媒信息卡 HTML（支持 header 紧凑卡 / overview 全览卡）。"""
    theme = _PLATFORM_THEMES.get(
        (post.platform or "").lower(),
        {
            "name": (post.platform or "SOCIAL").upper(),
            "badge": "SM",
            "accent": "#4f46e5",
            "grad": "linear-gradient(135deg, #6366f1 0%, #4f46e5 100%)",
            "pill_bg": "#eef2ff",
            "pill_fg": "#3730a3",
        },
    )
    group_info = _detect_member_group(post)

    author_raw = (post.author or "").strip()
    member_name = str(post.extra.get("member_name") or "").strip()
    extra_username = str(post.extra.get("username") or "").strip().lstrip("@")
    handle = author_raw.lstrip("@")
    if member_name:
        display_name = member_name
        sub_h = extra_username or handle
        sub_handle = f"@{sub_h}" if sub_h and sub_h.lower() != member_name.lower() else ""
    elif author_raw and not author_raw.startswith("@") and extra_username and extra_username.lower() != author_raw.lower():
        display_name = author_raw
        sub_handle = f"@{extra_username}"
    elif handle:
        display_name = f"@{handle}"
        sub_handle = ""
    else:
        display_name = theme["name"]
        sub_handle = ""
    avatar_source = (member_name or (display_name if not display_name.startswith("@") else handle) or theme["name"]).lstrip("@_.")
    avatar_char = html_lib.escape((avatar_source or "坂")[0].upper())

    ts_str = (post.timestamp or "").strip() or fmt_ts(time.time())
    if not (ts_str.endswith("JST") or ts_str.endswith("CST") or ts_str.endswith("UTC")):
        ts_str = f"{ts_str} JST"

    kind = str(post.extra.get("kind") or "").strip()
    kind_badge = f" · {html_lib.escape(kind.upper())}" if kind and kind not in ("post", "feed", "photo") else ""

    orig_text = (post.text or "").strip()
    trans_text = (translated or "").strip()
    if trans_text == orig_text:
        trans_text = ""

    body_blocks: list[str] = []
    if orig_text:
        if trans_text:
            body_blocks.append(f'<div class="orig-text">{_nl2br_escaped(orig_text)}</div>')
            body_blocks.append(
                '<div class="trans-box">'
                '<div class="trans-label">中文译文</div>'
                f'<div class="trans-text">{_nl2br_escaped(trans_text)}</div>'
                "</div>"
            )
        else:
            body_blocks.append(f'<div class="trans-text">{_nl2br_escaped(orig_text)}</div>')

    alts = collect_alts(post)
    if alts:
        zh_map = alt_translations or {}
        alt_rows = []
        for idx, alt_t in alts:
            zh = str(zh_map.get(idx) or "").strip()
            label = f"[图{idx}] {zh} ({alt_t})" if zh and zh != alt_t else f"[图{idx}] {alt_t}"
            alt_rows.append(f"<div>{html_lib.escape(label)}</div>")
        body_blocks.append(f'<div class="alt-box"><div class="sub-label">图片描述</div>{"".join(alt_rows)}</div>')

    quoted = str(post.extra.get("quoted_text") or "").strip()
    if quoted:
        qa = str(post.extra.get("quoted_author") or "").strip().lstrip("@")
        q_head = f"引用 @{html_lib.escape(qa)}" if qa else "引用动态"
        body_blocks.append(
            f'<div class="quote-box"><div class="sub-label">{q_head}</div>'
            f'<div class="quote-text">{_nl2br_escaped(quoted)}</div></div>'
        )

    # 统计原图与原视频数量，明确告知下方将附带原文件
    images = [m for m in post.media if m.type == "image"]
    videos = [m for m in post.media if m.type == "video"]
    media_badges: list[str] = []
    if images:
        media_badges.append(f"📷 {len(images)} 张原图")
    if videos:
        media_badges.append(f"🎬 {len(videos)} 段原视频")
    media_summary = " · ".join(media_badges)

    # overview 模式下附带最多 6 格精致缩略网格预览（仍不替代下方无损原图/视频）
    grid_html = ""
    if mode == "overview" and (images or videos):
        total_media = len(images) + len(videos)
        tiles: list[str] = []
        max_tiles = 6
        for idx, item in enumerate(images[:max_tiles]):
            uri = _file_data_uri(item.local_path)
            if uri:
                extra_overlay = ""
                if idx == max_tiles - 1 and total_media > max_tiles:
                    extra_overlay = f'<div class="tile-more">+{total_media - max_tiles}</div>'
                tiles.append(
                    f'<div class="tile"><img src="{uri}" alt="" />'
                    f'<span class="tile-tag">#{idx + 1}</span>{extra_overlay}</div>'
                )
        for v_idx, _v in enumerate(videos[: max(0, max_tiles - len(tiles))]):
            tiles.append(
                f'<div class="tile tile-video"><div class="play-icon">▶</div>'
                f'<span class="tile-tag">视频 #{v_idx + 1}</span></div>'
            )
        if tiles:
            cols = 1 if len(tiles) == 1 else (2 if len(tiles) in (2, 4) else 3)
            grid_cls = f"media-grid cols-{cols}" + (" grid-five" if len(tiles) == 5 else "")
            grid_html = f'<div class="{grid_cls}">{"".join(tiles)}</div>'

    clean_url = clean_social_url(str(post.extra.get("url") or ""))
    url_display = clean_url.replace("https://", "").replace("http://", "")
    if len(url_display) > 54:
        url_display = url_display[:53] + "…"

    group_pill = ""
    top_bar_bg = theme["grad"]
    if group_info:
        g_name, g_fg, g_bg = group_info
        group_pill = (
            f'<span class="group-pill" style="color:{g_fg};background:{g_bg};">'
            f"{html_lib.escape(g_name)}</span>"
        )
        top_bar_bg = f"linear-gradient(90deg, {g_fg} 0%, {theme['accent']} 100%)"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 680px;
    background: #f5f5f7;
    font-family: "Noto Sans CJK SC", "Noto Sans CJK JP", "PingFang SC", "Microsoft YaHei", sans-serif;
    color: #18181b;
    -webkit-font-smoothing: antialiased;
  }}
  .frame {{
    width: 680px;
    padding: 18px;
    background: #f5f5f7;
  }}
  .card {{
    background: #ffffff;
    border-radius: 20px;
    overflow: hidden;
    border: 1px solid #e4e4e7;
    box-shadow: 0 10px 28px rgba(15, 23, 42, 0.08);
  }}
  .accent-bar {{
    height: 7px;
    background: {top_bar_bg};
  }}
  .inner {{
    padding: 22px 24px 20px;
  }}
  .header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 16px;
  }}
  .author-wrap {{
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }}
  .avatar {{
    width: 44px;
    height: 44px;
    border-radius: 50%;
    background: {theme['grad']};
    color: #ffffff;
    font-size: 18px;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }}
  .author-meta {{ min-width: 0; }}
  .name-row {{
    display: flex;
    align-items: baseline;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .display-name {{
    font-size: 17px;
    font-weight: 700;
    color: #09090b;
  }}
  .handle {{
    font-size: 13px;
    color: #71717a;
  }}
  .time-row {{
    font-size: 12.5px;
    color: #71717a;
    margin-top: 2px;
  }}
  .pills {{
    display: flex;
    align-items: center;
    gap: 6px;
    flex-shrink: 0;
  }}
  .plat-pill {{
    font-size: 12px;
    font-weight: 700;
    padding: 4px 10px;
    border-radius: 999px;
    background: {theme['pill_bg']};
    color: {theme['pill_fg']};
  }}
  .group-pill {{
    font-size: 12px;
    font-weight: 600;
    padding: 4px 10px;
    border-radius: 999px;
  }}
  .orig-text {{
    font-size: 14.5px;
    line-height: 1.68;
    color: #52525b;
    word-break: break-word;
  }}
  .trans-box {{
    margin-top: 14px;
    padding: 13px 15px;
    background: #fafafa;
    border-left: 3.5px solid {theme['accent']};
    border-radius: 0 12px 12px 0;
  }}
  .trans-label {{
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.04em;
    color: #71717a;
    margin-bottom: 5px;
  }}
  .trans-text {{
    font-size: 15.5px;
    line-height: 1.72;
    color: #18181b;
    font-weight: 500;
    word-break: break-word;
  }}
  .alt-box, .quote-box {{
    margin-top: 12px;
    padding: 11px 14px;
    border-radius: 12px;
    background: #f4f4f5;
    font-size: 13.5px;
    line-height: 1.6;
    color: #3f3f46;
  }}
  .sub-label {{
    font-size: 11.5px;
    font-weight: 700;
    color: #71717a;
    margin-bottom: 4px;
  }}
  .media-grid {{
    display: grid;
    gap: 8px;
    margin-top: 16px;
  }}
  .media-grid.cols-1 {{ grid-template-columns: 1fr; }}
  .media-grid.cols-2 {{ grid-template-columns: repeat(2, 1fr); }}
  .media-grid.cols-3 {{ grid-template-columns: repeat(3, 1fr); }}
  .media-grid.grid-five {{ grid-template-columns: repeat(6, 1fr); }}
  .media-grid.grid-five .tile:nth-child(1),
  .media-grid.grid-five .tile:nth-child(2) {{ grid-column: span 3; aspect-ratio: 4 / 3; }}
  .media-grid.grid-five .tile:nth-child(n+3) {{ grid-column: span 2; aspect-ratio: 1 / 1; }}
  .tile {{
    position: relative;
    border-radius: 12px;
    overflow: hidden;
    background: #e4e4e7;
    aspect-ratio: 1 / 1;
  }}
  .tile-more {{
    position: absolute;
    inset: 0;
    background: rgba(9, 9, 11, 0.52);
    color: #ffffff;
    font-size: 24px;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .media-grid.cols-1 .tile {{ aspect-ratio: 16 / 10; }}
  .tile img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }}
  .tile-video {{
    background: linear-gradient(135deg, #1e1b4b 0%, #312e81 100%);
    display: flex;
    align-items: center;
    justify-content: center;
    color: #ffffff;
  }}
  .play-icon {{
    width: 44px;
    height: 44px;
    border-radius: 50%;
    background: rgba(255, 255, 255, 0.22);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 18px;
  }}
  .tile-tag {{
    position: absolute;
    left: 8px;
    top: 8px;
    font-size: 11px;
    font-weight: 700;
    color: #ffffff;
    background: rgba(9, 9, 11, 0.62);
    padding: 2px 7px;
    border-radius: 999px;
  }}
  .footer {{
    margin-top: 16px;
    padding-top: 12px;
    border-top: 1px solid #f4f4f5;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    font-size: 12px;
    color: #71717a;
  }}
  .media-pill {{
    font-weight: 600;
    color: #27272a;
    background: #f4f4f5;
    padding: 3px 10px;
    border-radius: 999px;
    flex-shrink: 0;
  }}
  .url-text {{
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }}
</style>
</head>
<body>
  <div class="frame">
  <div class="card">
    <div class="accent-bar"></div>
    <div class="inner">
      <div class="header">
        <div class="author-wrap">
          <div class="avatar">{avatar_char}</div>
          <div class="author-meta">
            <div class="name-row">
              <span class="display-name">{html_lib.escape(display_name)}</span>
              {f'<span class="handle">{html_lib.escape(sub_handle)}</span>' if sub_handle else ''}
            </div>
            <div class="time-row">{html_lib.escape(theme['name'])}{kind_badge} · {html_lib.escape(ts_str)}</div>
          </div>
        </div>
        <div class="pills">
          {group_pill}
          <span class="plat-pill">{html_lib.escape(theme['badge'])}</span>
        </div>
      </div>
      {"".join(body_blocks)}
      {grid_html}
      <div class="footer">
        <span class="url-text">{html_lib.escape(url_display or theme['name'])}</span>
        {f'<span class="media-pill">{html_lib.escape(media_summary)}</span>' if media_summary else ''}
      </div>
    </div>
  </div>
  </div>
</body>
</html>
"""


async def render_social_card_png_async(
    post: Post,
    *,
    translated: str | None = None,
    alt_translations: dict | None = None,
    mode: str = "header",
) -> Path | None:
    """使用 Playwright 将社媒动态渲染为视网膜级 PNG 信息卡，失败时返回 ``None``。"""
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        return None

    html_content = build_social_card_html(
        post,
        translated=translated,
        alt_translations=alt_translations,
        mode=mode,
    )
    out_dir = Path(tempfile.gettempdir()) / "sakamichi_social_cards"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_id = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in (post.post_id or "card"))[:40]
    out_path = out_dir / f"social_{safe_id}_{int(time.time() * 1000)}.png"

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
            )
            try:
                page = await browser.new_page(
                    viewport={"width": 680, "height": 200},
                    device_scale_factor=2,
                )
                await page.set_content(html_content, wait_until="load", timeout=10000)
                await page.locator(".frame").screenshot(path=str(out_path), type="png")
            finally:
                await browser.close()
        if out_path.is_file() and out_path.stat().st_size > 200:
            return out_path
        return None
    except Exception as exc:
        log_all(f"⚠️ [社媒卡片] Playwright 渲染失败，已无缝回退文本: {type(exc).__name__}", is_debug=True)
        try:
            if out_path.exists():
                out_path.unlink()
        except OSError:
            pass
        return None


def render_social_card_png(
    post: Post,
    *,
    translated: str | None = None,
    alt_translations: dict | None = None,
    mode: str = "header",
) -> Path | None:
    """同步包装器，兼容工作线程中的渲染调用。"""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(
                asyncio.run,
                render_social_card_png_async(
                    post,
                    translated=translated,
                    alt_translations=alt_translations,
                    mode=mode,
                ),
            ).result(timeout=20)
    return asyncio.run(
        render_social_card_png_async(
            post,
            translated=translated,
            alt_translations=alt_translations,
            mode=mode,
        )
    )


def cleanup_temp_card(path: Path | str | None) -> None:
    """清理单次发送后的临时社媒卡片文件。"""
    if not path:
        return
    try:
        p = Path(path)
        if p.is_file() and p.parent.name == "sakamichi_social_cards":
            p.unlink(missing_ok=True)
    except OSError:
        pass


__all__ = [
    "build_social_card_html",
    "cleanup_temp_card",
    "render_social_card_png",
    "render_social_card_png_async",
    "MediaItem",
]
