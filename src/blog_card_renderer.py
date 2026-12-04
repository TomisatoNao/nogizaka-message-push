"""
博客精美长图卡片渲染器 (Blog Image Card Renderer)
基于 Playwright Headless Chromium + 自适应杂志级排版模板。
支持乃木坂46、櫻坂46、日向坂46三大团体官方主题色自适应、中日双语精读对照、高清原图原位无损嵌入与无黑边视网膜级出图。
"""

import re
import json
import asyncio
import gc
import base64
import html as html_lib
from pathlib import Path
from typing import Optional
from PIL import Image

from src.logger import log_all

# 三团品牌视觉配置
GROUP_THEMES = {
    "nogizaka": {
        "name": "乃木坂46",
        "badge_icon": "🟣",
        "gradient": "linear-gradient(135deg, #8a2be2 0%, #742581 45%, #4a154b 100%)",
        "accent": "#c084fc",
        "tag": "Nogizaka46 Official Blog",
    },
    "sakurazaka": {
        "name": "櫻坂46",
        "badge_icon": "🌸",
        "gradient": "linear-gradient(135deg, #f472b6 0%, #ec4899 45%, #be185d 100%)",
        "accent": "#f9a8d4",
        "tag": "Sakurazaka46 Official Diary",
    },
    "hinatazaka": {
        "name": "日向坂46",
        "badge_icon": "☀️",
        "gradient": "linear-gradient(135deg, #38bdf8 0%, #0284c7 45%, #0369a1 100%)",
        "accent": "#7dd3fc",
        "tag": "Hinatazaka46 Official Diary",
    },
}

DEFAULT_THEME = {
    "name": "官方博客",
    "badge_icon": "📝",
    "gradient": "linear-gradient(135deg, #6366f1 0%, #4f46e5 45%, #3730a3 100%)",
    "accent": "#818cf8",
    "tag": "Official Member Diary",
}

_PLAYWRIGHT_AVAILABLE: Optional[bool] = None


def is_playwright_available() -> bool:
    """检查当前 Python 环境是否支持 Playwright。"""
    global _PLAYWRIGHT_AVAILABLE
    if _PLAYWRIGHT_AVAILABLE is not None:
        return _PLAYWRIGHT_AVAILABLE
    try:
        import playwright  # noqa: F401
        _PLAYWRIGHT_AVAILABLE = True
    except ImportError:
        _PLAYWRIGHT_AVAILABLE = False
    return _PLAYWRIGHT_AVAILABLE


def _file_to_base64(filepath: Path) -> str:
    if filepath.exists() and filepath.stat().st_size > 0:
        try:
            with open(filepath, "rb") as f:
                data = base64.b64encode(f.read()).decode("utf-8")
                suffix = filepath.suffix.lower()
                mime = {
                    ".png": "image/png",
                    ".svg": "image/svg+xml",
                }.get(suffix, "image/jpeg")
                return f"data:{mime};base64,{data}"
        except Exception:  # nosec B110
            pass
    return ""


def _bytes_to_base64(data: bytes, ext: str = "jpg") -> str:
    if data:
        b64 = base64.b64encode(data).decode("utf-8")
        mime = "image/png" if ext == "png" else "image/jpeg"
        return f"data:{mime};base64,{b64}"
    return ""


def _get_author_avatar_b64(author: str, group_key: str = "") -> str:
    """获取博客作者的官方本地缓存头像 Base64 编码。"""
    try:
        from src import avatar_manager
        # 1. 尝试从 avatar_manager 获取本地缓存文件路径
        rel_path = avatar_manager.get_member_avatar_path(author, group_key)
        if rel_path:
            full_path = Path("data/avatars") / rel_path
            b64 = _file_to_base64(full_path)
            if b64:
                return b64

        # 2. 若指定了 group_key 但没找到，尝试跨组查找
        if group_key:
            rel_path_any = avatar_manager.get_member_avatar_path(author)
            if rel_path_any:
                full_path = Path("data/avatars") / rel_path_any
                b64 = _file_to_base64(full_path)
                if b64:
                    return b64
    except Exception as e:
        log_all(f"⚠️ 获取博客作者头像失败 ({author}): {e}", is_debug=True)
    return ""


MAX_IMAGES_PER_CARD = 8
MAX_ESTIMATED_HEIGHT_PER_CARD = 12000
MAX_RENDER_HEIGHT_PX = 13500
MAX_SLICE_HEIGHT_PX = 12000


def _paginate_body_items(
    body_items: list[tuple[str, bool, int]],
    *,
    max_images: int = MAX_IMAGES_PER_CARD,
    max_est_height: int = MAX_ESTIMATED_HEIGHT_PER_CARD,
) -> list[list[str]]:
    """按图片数量与估算像素高度把超长博客内容安全切分为多页，避免单张数万像素巨图导致 OOM 与上传失败。"""
    if not body_items:
        return [[]]

    pages: list[list[str]] = []
    cur_page: list[str] = []
    cur_imgs = 0
    cur_height = 420  # 首页头部与底部基础高度

    for elem_html, is_img, est_h in body_items:
        next_imgs = cur_imgs + (1 if is_img else 0)
        next_h = cur_height + est_h
        if cur_page and (next_imgs > max_images or next_h > max_est_height):
            pages.append(cur_page)
            cur_page = [elem_html]
            cur_imgs = 1 if is_img else 0
            cur_height = 220 + est_h  # 续页紧凑头部基础高度
        else:
            cur_page.append(elem_html)
            cur_imgs = next_imgs
            cur_height = next_h

    if cur_page:
        pages.append(cur_page)
    return pages


def _build_card_body_items(
    post: dict,
    image_b64_list: list[str],
    *,
    mode: str = "ja-zh",
):
    from src.blog_content import normalize_blog_content

    author = html_lib.escape(str(post.get("author", "成员")))
    norm_content = normalize_blog_content(post, mode=mode)
    structured_blocks = norm_content.blocks
    body_items: list[tuple[str, bool, int]] = []
    img_idx = 0

    if structured_blocks:
        for b_idx, b in enumerate(structured_blocks):
            if b.get("type") == "img":
                if img_idx < len(image_b64_list) and image_b64_list[img_idx]:
                    body_items.append((
                        f'<div class="blog-img-wrap">'
                        f'<img src="{image_b64_list[img_idx]}" class="blog-img" alt="写真 {img_idx + 1}"/>'
                        f'</div>',
                        True,
                        1150,
                    ))
                img_idx += 1
            else:
                jp = (b.get("jp") or "").strip()
                zh = (b.get("zh") or "").strip()
                valid_zh = bool(zh and "[翻译失败]" not in zh)
                if not jp and not zh:
                    continue
                jp_escaped = html_lib.escape(jp).replace("\n", "<br>")
                zh_escaped = html_lib.escape(zh).replace("\n", "<br>")

                is_last = (b_idx == len(structured_blocks) - 1)
                is_sig = is_last and len(jp) < 30 and (
                    any(g in jp for g in ("乃木坂", "櫻坂", "日向坂"))
                    or author in jp
                    or bool(re.search(r"[0-9]{1,2}[./月][0-9]{1,2}", jp))
                )
                block_cls = "para-block signature-block" if is_sig else "para-block"
                elem_html = f'<div class="{block_cls}">'
                if jp_escaped and norm_content.actual_mode != "zh-only":
                    elem_html += f'<div class="jp-text">{jp_escaped}</div>'
                if norm_content.actual_mode == "zh-only" and not valid_zh:
                    elem_html += f'<div class="jp-text">{jp_escaped}</div>'
                if norm_content.actual_mode != "ja-only" and valid_zh and (not is_sig or zh_escaped != jp_escaped):
                    elem_html += f'<div class="zh-text">{zh_escaped}</div>'
                elem_html += '</div>'
                lines_est = max(1, (len(jp) // 28) + 1) + (max(1, (len(zh) // 24) + 1) if valid_zh else 0)
                body_items.append((elem_html, False, 48 + lines_est * 42))

    # 兜底：若正文中未匹配完所有图片，将剩余图片附在文末
    while img_idx < len(image_b64_list):
        if image_b64_list[img_idx]:
            body_items.append((
                f'<div class="blog-img-wrap">'
                f'<img src="{image_b64_list[img_idx]}" class="blog-img" alt="写真 {img_idx + 1}"/>'
                f'</div>',
                True,
                1150,
            ))
        img_idx += 1

    return norm_content, body_items


def _editorial_style_override(theme: dict, *, dark: bool = False) -> str:
    """日系纸媒杂志风格（浅色 / 深色）覆盖样式，与 V2 Editorial 主题保持一致。"""
    accent = theme.get("accent", "#742581")
    if dark:
        bg = "#161412"
        surface = "#1e1b18"
        border = "#312b26"
        ink = "#f1ece4"
        muted = "#a1988e"
        subtle = "#7d746b"
        badge_bg = "rgba(255, 255, 255, 0.05)"
        img_shadow = "0 6px 24px rgba(0, 0, 0, 0.45)"
    else:
        bg = "#faf8f4"
        surface = "#f3efe7"
        border = "#e6dfd3"
        ink = "#1a1715"
        muted = "#6f675e"
        subtle = "#8c8378"
        badge_bg = "rgba(26, 23, 21, 0.04)"
        img_shadow = "0 6px 20px rgba(26, 23, 21, 0.08)"

    return f"""
  .card-container {{
    background: {bg};
    color: {ink};
    border-top: 5px solid {accent};
  }}
  .card-header {{
    background: {surface};
    color: {ink};
    padding: 36px 48px 30px;
    border-bottom: 1px solid {border};
  }}
  .card-header::after {{
    display: none;
  }}
  .header-top {{
    padding-bottom: 16px;
    margin-bottom: 22px;
    border-bottom: 1px solid {border};
  }}
  .brand-badge {{
    background: transparent;
    backdrop-filter: none;
    border: 1px solid {border};
    color: {accent};
    border-radius: 3px;
    padding: 5px 14px;
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.12em;
    box-shadow: none;
  }}
  .time-badge {{
    color: {muted};
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 14px;
    font-weight: 500;
    letter-spacing: 0.06em;
  }}
  .author-avatar {{
    width: 64px;
    height: 64px;
    border: 2px solid {border};
    box-shadow: none;
  }}
  .author-avatar-fallback {{
    width: 64px;
    height: 64px;
    border: 2px solid {border};
    background: {badge_bg};
    color: {accent};
    font-size: 26px;
  }}
  .author-name {{
    font-size: 24px;
    font-weight: 600;
    color: {ink};
    text-shadow: none;
    font-family: "Noto Serif SC", "Noto Serif JP", "Songti SC", Georgia, serif;
  }}
  .author-tag {{
    color: {muted};
    font-size: 13.5px;
    letter-spacing: 0.06em;
  }}
  .blog-title-jp {{
    font-size: 18px;
    font-weight: 400;
    line-height: 1.5;
    color: {muted};
    margin-top: 14px;
    margin-bottom: 4px;
    font-family: "Noto Sans JP", "Noto Sans SC", sans-serif;
  }}
  .blog-title-jp + .blog-title {{
    margin-top: 0;
  }}
  .blog-title {{
    font-size: 32px;
    font-weight: 600;
    line-height: 1.5;
    color: {ink};
    text-shadow: none;
    margin-top: 14px;
    font-family: "Noto Serif SC", "Noto Serif JP", "Songti SC", Georgia, serif;
  }}
  .ai-badge {{
    background: {badge_bg};
    border: 1px solid {border};
    color: {muted};
    border-radius: 3px;
    padding: 4px 12px;
    font-size: 13px;
  }}
  .card-body {{
    padding: 36px 48px 44px;
    font-size: 23px;
    line-height: 1.85;
  }}
  .jp-text, .card-body em {{
    color: {muted};
    font-size: 19.5px;
    line-height: 1.75;
    margin-bottom: 6px;
    opacity: 1;
    font-family: "Noto Serif JP", "Noto Serif SC", "Hiragino Mincho ProN", Georgia, serif;
  }}
  .export-single-language .jp-text {{
    color: {ink};
    font-size: 23px;
    font-weight: 500;
    line-height: 1.85;
  }}
  .zh-text, .card-body span {{
    color: {ink};
    font-weight: 500;
    font-size: 23px;
    line-height: 1.82;
    padding-left: 0;
    border-left: none;
  }}
  .export-single-language .zh-text, .export-single-language .card-body span {{
    padding-left: 0;
    border-left: none;
  }}
  .signature-block .jp-text, .signature-block .zh-text {{
    color: {muted};
    border-left: none;
    padding-left: 0;
  }}
  .blog-img {{
    border-radius: 4px;
    border: 1px solid {border};
    box-shadow: {img_shadow};
  }}
  .card-footer {{
    background: {surface};
    border-top: 1px solid {border};
    padding: 22px 48px;
    color: {subtle};
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 13.5px;
  }}
  .footer-brand {{
    color: {muted};
    font-weight: 500;
  }}
  .footer-brand-icon {{
    box-shadow: none;
    border: 1px solid {border};
  }}
  .footer-right {{
    color: {subtle};
    font-size: 13px;
  }}
"""


def _render_html_document(
    post: dict,
    image_b64_list: list[str],
    norm_content,
    body_elements: list[str],
    *,
    mode: str = "ja-zh",
    export: bool = False,
    page_index: int = 1,
    total_pages: int = 1,
    style: str = "classic",
) -> str:
    group_key = post.get("group_key", "").lower()
    theme = GROUP_THEMES.get(group_key, DEFAULT_THEME)

    author = html_lib.escape(str(post.get("author", "成员")))
    raw_title = str(post.get("title", "无标题") or "无标题")
    raw_title_zh = str(post.get("title_zh") or "").strip()
    title = html_lib.escape(raw_title)
    title_zh = html_lib.escape(raw_title_zh)
    show_bilingual_title = bool(
        raw_title_zh
        and raw_title_zh != raw_title.strip()
        and not (export and norm_content.actual_mode == "ja-only")
    )
    if show_bilingual_title:
        title_block_p1 = f'<div class="blog-title-jp">{title}</div>\n    <div class="blog-title">{title_zh}</div>'
        title_block_cont = f'<div class="blog-title" style="font-size: 24px; margin-top: 0;">{title_zh}</div>'
    else:
        title_block_p1 = f'<div class="blog-title">{title}</div>'
        title_block_cont = f'<div class="blog-title" style="font-size: 24px; margin-top: 0;">{title}</div>'
    date_str = html_lib.escape(str(post.get("date", "")))
    processed_body = "\n".join(body_elements)

    valid_images_count = sum(1 for b in image_b64_list if b)
    if export and norm_content.actual_mode == "ja-only":
        ai_badge = ""
    elif norm_content.badge_text:
        ai_badge = f'<div class="ai-badge">{norm_content.badge_text}</div>'
    else:
        ai_badge = "" 
    author_avatar_b64 = post.get("author_avatar_b64") or _get_author_avatar_b64(author, group_key)
    if author_avatar_b64:
        avatar_html = f'<img src="{author_avatar_b64}" class="author-avatar" alt="{author}"/>'
    else:
        initial = author[:1] if author else "🌸"
        avatar_html = f'<div class="author-avatar-fallback">{initial}</div>'

    # 卡片与 Web 归档首页使用同一套品牌图标。博客卡片是独立渲染的图片，
    # 不能依赖浏览器访问 /static 路径，因此将仓库内 SVG 内嵌为 data URI。
    archive_icon_path = Path(__file__).resolve().parent / "webui_static" / "archive_icon.svg"
    archive_icon_b64 = _file_to_base64(archive_icon_path)
    footer_brand_icon = (
        f'<img src="{archive_icon_b64}" class="footer-brand-icon" alt="" />'
        if archive_icon_b64
        else ""
    )
    raw_footer_custom = post.get("footer_text")
    if raw_footer_custom is None:
        try:
            from src.webui_modules.theme_handlers import get_blog_card_footer
            raw_footer_custom = get_blog_card_footer()
        except Exception:
            raw_footer_custom = ""
    footer_custom = html_lib.escape(str(raw_footer_custom or "").strip())
    footer_custom_html = (
        f'<div class="footer-custom-url">{footer_custom}</div>' if footer_custom else ""
    )

    page_suffix = f"第 {page_index}/{total_pages} 页 · " if total_pages > 1 else ""
    if page_index == 1:
        page_badge_html = (
            f' · 第 {page_index}/{total_pages} 页' if total_pages > 1 else ""
        )
        header_block = f'''<div class="card-header">
    <div class="header-top">
      <div class="brand-badge">{theme["badge_icon"]} {theme["name"]} 官方博客{page_badge_html}</div>
      <div class="time-badge">{date_str} JST</div>
    </div>
    <div class="author-row">
      {avatar_html}
      <div class="author-meta">
        <div class="author-name">{author}</div>
        <div class="author-tag">{theme["tag"]}</div>
      </div>
    </div>
    {title_block_p1}
    {ai_badge}
  </div>'''
    else:
        header_block = f'''<div class="card-header" style="padding: 24px 44px 28px;">
    <div class="header-top" style="margin-bottom: 10px;">
      <div class="brand-badge">{theme["badge_icon"]} {theme["name"]} · {author}（续）</div>
      <div class="time-badge">第 {page_index}/{total_pages} 页</div>
    </div>
    {title_block_cont}
  </div>'''

    html_code = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    background: transparent;
    margin: 0;
    padding: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", "Noto Sans JP", sans-serif;
    -webkit-font-smoothing: antialiased;
  }}

  .card-container {{
    width: 900px;
    background: #121422;
    overflow: hidden;
    color: #e2e8f0;
    position: relative;
  }}

  /* Header Section */
  .card-header {{
    background: {theme["gradient"]};
    padding: 38px 44px 34px;
    position: relative;
    color: #ffffff;
  }}
  .card-header::after {{
    content: "";
    position: absolute;
    bottom: 0;
    left: 0;
    right: 0;
    height: 20px;
    background: #121422;
    border-radius: 24px 24px 0 0;
  }}

  .header-top {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 22px;
  }}
  .brand-badge {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: rgba(255, 255, 255, 0.25);
    backdrop-filter: blur(12px);
    border: 1px solid rgba(255, 255, 255, 0.4);
    padding: 7px 18px;
    border-radius: 30px;
    font-size: 16px;
    font-weight: 700;
    letter-spacing: 0.05em;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
  }}
  .time-badge {{
    font-size: 15px;
    color: rgba(255, 255, 255, 0.95);
    font-weight: 600;
    letter-spacing: 0.03em;
  }}

  .author-row {{
    display: flex;
    align-items: center;
    gap: 20px;
    margin-bottom: 18px;
  }}
  .author-avatar {{
    width: 72px;
    height: 72px;
    border-radius: 50%;
    border: 3px solid #ffffff;
    object-fit: cover;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
    flex-shrink: 0;
  }}
  .author-avatar-fallback {{
    width: 72px;
    height: 72px;
    border-radius: 50%;
    border: 3px solid #ffffff;
    background: rgba(255, 255, 255, 0.2);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 32px;
    font-weight: bold;
    color: #ffffff;
    flex-shrink: 0;
  }}
  .author-meta {{
    display: flex;
    flex-direction: column;
    gap: 4px;
  }}
  .author-name {{
    font-size: 28px;
    font-weight: 800;
    letter-spacing: 0.03em;
    text-shadow: 0 2px 4px rgba(0, 0, 0, 0.2);
  }}
  .author-tag {{
    font-size: 14.5px;
    color: rgba(255, 255, 255, 0.9);
    font-weight: 500;
  }}

  .blog-title-jp {{
    font-size: 18px;
    font-weight: 500;
    line-height: 1.45;
    color: rgba(255, 255, 255, 0.72);
    margin-bottom: 4px;
  }}

  .blog-title {{
    font-size: 32px;
    font-weight: 800;
    line-height: 1.45;
    letter-spacing: 0.02em;
    color: #ffffff;
    text-shadow: 0 2px 8px rgba(0, 0, 0, 0.25);
    margin-top: 6px;
  }}

  .ai-badge {{
    display: inline-flex;
    align-items: center;
    gap: 7px;
    margin-top: 16px;
    background: rgba(0, 0, 0, 0.28);
    border: 1px solid rgba(255, 255, 255, 0.28);
    padding: 6px 16px;
    border-radius: 10px;
    font-size: 14.5px;
    color: rgba(255, 255, 255, 0.95);
    font-weight: 500;
  }}

  /* Content Body with Crisp Large Typography & Tight Bilingual Pairing */
  .card-body {{
    padding: 24px 44px 40px;
    font-size: 24px;
    line-height: 1.8;
  }}

  .para-block {{
    margin-bottom: 28px;
  }}

  .signature-block {{
    margin-top: 36px;
    margin-bottom: 8px;
    text-align: right;
  }}
  .signature-block .jp-text, .signature-block .zh-text {{
    font-size: 21px;
    color: #94a3b8;
    font-weight: 500;
    line-height: 1.6;
  }}

  .jp-text, .card-body em {{
    display: block;
    color: #94a3b8;
    font-style: normal;
    font-size: 20px;
    line-height: 1.65;
    margin-bottom: 4px;
    opacity: 0.92;
    letter-spacing: 0.01em;
  }}
  .export-single-language .jp-text {{
    color: #f8fafc;
    font-size: 24px;
    font-weight: 600;
    line-height: 1.75;
    opacity: 1;
  }}

  .zh-text, .card-body span {{
    display: block;
    color: #f8fafc;
    font-weight: 600;
    font-size: 24px;
    line-height: 1.75;
    margin-bottom: 0;
    letter-spacing: 0.015em;
  }}

  .card-body p {{
    margin-bottom: 28px;
  }}

  .card-body a {{
    color: {theme["accent"]};
    text-decoration: none;
    word-break: break-all;
    font-weight: 500;
  }}

  /* Image styling */
  .blog-img-wrap {{
    margin: 28px 0;
    text-align: center;
  }}
  .blog-img {{
    width: 100%;
    border-radius: 20px;
    box-shadow: 0 12px 36px rgba(0, 0, 0, 0.5);
    display: block;
  }}

  /* Footer Section */
  .card-footer {{
    background: #0b0c16;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
    padding: 26px 44px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 15px;
    color: #64748b;
  }}
  .footer-brand {{
    display: flex;
    align-items: center;
    gap: 10px;
    font-weight: 600;
    color: #94a3b8;
  }}
  .footer-brand-text {{
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }}
  .footer-custom-url {{
    font-size: 13px;
    font-weight: 500;
    opacity: 0.78;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    letter-spacing: 0.02em;
    word-break: break-all;
  }}
  .footer-brand-icon {{
    width: 26px;
    height: 26px;
    border-radius: 7px;
    object-fit: cover;
    flex: 0 0 auto;
    box-shadow: 0 2px 8px rgba(192, 132, 252, 0.28);
  }}
  .footer-right {{
    font-size: 14.5px;
    color: #475569;
    font-weight: 500;
  }}
  {_editorial_style_override(theme, dark=(style == "editorial-dark")) if style in ("editorial", "editorial-dark") else ""}
</style>
</head>
<body>

<div class="card-container" id="cardContainer">
  {header_block}

  <div class="card-body{' export-single-language' if export and mode != 'ja-zh' else ''}">
    {processed_body}
  </div>

  <div class="card-footer">
    <div class="footer-brand">{footer_brand_icon}<div class="footer-brand-text"><div>坂道联合监控系统 · {'博客卡片下载' if export else '自动推送归档'}</div>{footer_custom_html}</div></div>
    <div class="footer-right">{page_suffix}写真共 {valid_images_count} 张{' · 官方原图无损呈现' if not export else ''}</div>
  </div>
</div>

</body>
</html>
"""
    return html_code


def _generate_html_pages(
    post: dict,
    image_b64_list: list[str],
    *,
    mode: str = "ja-zh",
    export: bool = False,
    paginate: bool = True,
    style: str = "classic",
) -> list[str]:
    """生成一篇博客的一页或多页 HTML（超长博客自动安全分页）。"""
    norm_content, body_items = _build_card_body_items(post, image_b64_list, mode=mode)
    if paginate and not export:
        pages = _paginate_body_items(body_items)
    else:
        pages = [[item[0] for item in body_items]]
    total_pages = len(pages)
    return [
        _render_html_document(
            post,
            image_b64_list,
            norm_content,
            page_elems,
            mode=mode,
            export=export,
            page_index=idx + 1,
            total_pages=total_pages,
            style=style,
        )
        for idx, page_elems in enumerate(pages)
    ]


def _generate_html(
    post: dict,
    image_b64_list: list[str],
    *,
    mode: str = "ja-zh",
    export: bool = False,
    style: str = "classic",
) -> str:
    """根据博客数据与三团配置生成自适应 HTML 模板字符串（兼容单页调用与导出）。"""
    return _generate_html_pages(
        post, image_b64_list, mode=mode, export=export, paginate=False, style=style,
    )[0]


_DEFAULT_GENERATE_HTML = _generate_html


_WARNED_PLAYWRIGHT_MISSING = False


_BROWSER_IDLE_SECONDS = 60.0
_MAX_CONCURRENT_RENDERS = 2


class _ChromiumPool:
    """按事件循环复用单个 Chromium 实例并在空闲 60 秒后自动回收内存。"""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock: asyncio.Lock | None = None
        self._sem: asyncio.Semaphore | None = None
        self._pw = None
        self._browser = None
        self._active_pages = 0
        self._idle_timer: asyncio.Task | None = None

    def _ensure_loop_primitives(self) -> tuple[asyncio.Lock, asyncio.Semaphore]:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            self._loop = loop
            self._lock = asyncio.Lock()
            self._sem = asyncio.Semaphore(_MAX_CONCURRENT_RENDERS)
            self._pw = None
            self._browser = None
            self._active_pages = 0
            self._idle_timer = None
        assert self._lock is not None and self._sem is not None
        return self._lock, self._sem

    async def acquire(self, async_playwright_fn):
        lock, sem = self._ensure_loop_primitives()
        await sem.acquire()
        try:
            async with lock:
                if self._idle_timer is not None and not self._idle_timer.done():
                    self._idle_timer.cancel()
                    self._idle_timer = None
                if self._browser is None or not self._browser.is_connected():
                    await self._close_locked()
                    self._pw = await async_playwright_fn().start()
                    self._browser = await self._pw.chromium.launch(
                        args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"]
                    )
                self._active_pages += 1
                return self._browser
        except BaseException:
            sem.release()
            raise

    async def release(self, *, broken: bool = False) -> None:
        lock, sem = self._ensure_loop_primitives()
        try:
            async with lock:
                self._active_pages = max(0, self._active_pages - 1)
                if broken:
                    await self._close_locked()
                elif self._active_pages == 0 and self._browser is not None:
                    self._schedule_idle_close_locked()
        finally:
            sem.release()

    def _schedule_idle_close_locked(self) -> None:
        if self._idle_timer is not None and not self._idle_timer.done():
            self._idle_timer.cancel()

        async def _idle_reaper() -> None:
            try:
                await asyncio.sleep(_BROWSER_IDLE_SECONDS)
                if self._lock is None:
                    return
                async with self._lock:
                    if self._active_pages == 0:
                        await self._close_locked()
            except asyncio.CancelledError:
                pass

        self._idle_timer = asyncio.create_task(_idle_reaper())

    async def _close_locked(self) -> None:
        browser, self._browser = self._browser, None
        pw, self._pw = self._pw, None
        if browser is not None:
            try:
                await browser.close()
            except Exception:  # nosec B110
                pass
        if pw is not None:
            try:
                await pw.stop()
            except Exception:  # nosec B110
                pass

    async def close(self) -> None:
        if self._lock is None:
            return
        async with self._lock:
            if self._idle_timer is not None and not self._idle_timer.done():
                self._idle_timer.cancel()
                self._idle_timer = None
            await self._close_locked()


_chromium_pool = _ChromiumPool()


async def close_blog_card_browser() -> None:
    """关闭空闲复用的博客卡片 Chromium 进程。"""
    await _chromium_pool.close()


def _save_png_as_bounded_jpg(tmp_png: Path, final_jpg: Path) -> bool:
    """将临时 PNG 转换为受控体积的 JPG，并在退出前严格释放 PIL 图像对象。"""
    if not tmp_png.exists():
        return False

    with Image.open(tmp_png) as raw_img:
        img = raw_img.convert("RGB") if raw_img.mode != "RGB" else raw_img
        try:
            img.save(final_jpg, "JPEG", quality=85, optimize=True)
            if final_jpg.stat().st_size > int(2.6 * 1024 * 1024):
                img.save(final_jpg, "JPEG", quality=78, optimize=True)
            if final_jpg.stat().st_size > int(2.8 * 1024 * 1024):
                img.save(final_jpg, "JPEG", quality=70, optimize=True)
            return True
        finally:
            if img is not raw_img:
                img.close()


async def render_blog_cards(post: dict, *, style: Optional[str] = None) -> list[Path]:
    """将一篇博客渲染为一张或多张安全尺寸的长图 JPG 卡片（超长博客自动分页切图），失败返回空列表。"""
    global _WARNED_PLAYWRIGHT_MISSING
    if not is_playwright_available():
        if not _WARNED_PLAYWRIGHT_MISSING:
            _WARNED_PLAYWRIGHT_MISSING = True
            log_all(
                "💡 Playwright 未安装，博客长图卡片功能已自动降级为标准图文推送。"
                "（如需开启长图卡片，请在环境内执行: pip install playwright && playwright install --with-deps chromium）"
            )
        return []

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        return []

    image_paths = post.get("image_paths") or []
    image_urls = post.get("images") or []
    if isinstance(image_urls, str):
        try:
            image_urls = json.loads(image_urls)
        except Exception:
            image_urls = []

    slot_count = max(len(image_urls), len(image_paths))
    image_b64_list = [""] * slot_count
    fallback_cursor = 0
    for idx_in_list, p_str in enumerate(image_paths):
        b64 = ""
        target_idx = idx_in_list
        if isinstance(p_str, str) and p_str:
            p = Path(p_str)
            if not p.is_absolute():
                p = Path("data/blog_images") / p
            b64 = _file_to_base64(p)
            # 当单张配图下载失败被跳过时，image_paths 长度会短于 image_urls；
            # 按文件名末尾的 _{idx}.ext 还原原始槽位，避免后续配图整体前移错位。
            if len(image_paths) < len(image_urls):
                m_slot = re.search(r"_(\d+)\.[^.]+$", p.name)
                if m_slot:
                    parsed_slot = int(m_slot.group(1))
                    if 0 <= parsed_slot < slot_count and not image_b64_list[parsed_slot]:
                        target_idx = parsed_slot
                    else:
                        while fallback_cursor < slot_count and image_b64_list[fallback_cursor]:
                            fallback_cursor += 1
                        target_idx = fallback_cursor
        if 0 <= target_idx < slot_count:
            image_b64_list[target_idx] = b64

    # 兜底：如果本地文件读取为空，但有 HTTP URL，并发获取 bytes 转换为 base64
    if (not image_b64_list or any(not b for b in image_b64_list)) and image_urls:
        import httpx
        while len(image_b64_list) < len(image_urls):
            image_b64_list.append("")
        for idx, url in enumerate(image_urls):
            if idx < len(image_b64_list) and not image_b64_list[idx] and isinstance(url, str) and url.startswith("http"):
                try:
                    headers = {"User-Agent": "Mozilla/5.0"}
                    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as c:
                        r = await c.get(url, headers=headers)
                        if r.status_code == 200:
                            image_b64_list[idx] = _bytes_to_base64(r.content)
                except Exception:  # nosec B110
                    pass

    cache_dir = Path("data/cache/blog_cards")
    cache_dir.mkdir(parents=True, exist_ok=True)

    group_key = post.get("group_key", "blog")
    safe_author = re.sub(r'[\\/:*?"<>|#%&]', '', post.get("author", "author"))[:20].strip()
    safe_title = re.sub(r'[\\/:*?"<>|#%&]', '', post.get("title", "title"))[:30].strip()
    safe_ts = re.sub(r'[\\/:*?"<>|\\s-]', '', post.get("date", ""))[:12]

    resolved_style = (style or "").strip().lower()
    if resolved_style not in {"editorial", "editorial-dark", "classic"}:
        try:
            from src.webui_modules.theme_handlers import get_blog_card_style
            resolved_style = get_blog_card_style()
        except Exception:
            resolved_style = "editorial"

    base_name = f"{group_key}_{safe_author}_{safe_title}_{safe_ts}_{resolved_style}"
    try:
        if _generate_html is not _DEFAULT_GENERATE_HTML:
            html_pages = [_generate_html(post, image_b64_list)]
        else:
            html_pages = _generate_html_pages(
                post, image_b64_list, paginate=True, style=resolved_style,
            )
    except Exception as e:
        log_all(f"⚠️ 博客卡片 HTML 预处理异常，自动降级为标准图文: {e}", is_error=True)
        return []

    rendered_cards: list[Path] = []
    temp_files: list[Path] = []
    total_rendered_height = 0.0
    card_seq = 0

    try:
        browser = await _chromium_pool.acquire(async_playwright)
        broken = False
        try:
            for page_idx, html_content in enumerate(html_pages, 1):
                tmp_html = cache_dir / f"{base_name}_p{page_idx}.html"
                temp_files.append(tmp_html)
                with open(tmp_html, "w", encoding="utf-8") as f:
                    f.write(html_content)

                context = None
                page = None
                try:
                    context = await browser.new_context(
                        viewport={"width": 900, "height": 1000},
                        device_scale_factor=1.5,
                    )
                    page = await context.new_page()
                    await page.goto(f"file:///{tmp_html.resolve().as_posix()}")
                    await page.wait_for_load_state("networkidle")
                    card_el = await page.query_selector("#cardContainer")
                    box = await card_el.bounding_box() if card_el else None
                    elem_height = float(box["height"]) if box and box.get("height") else 0.0
                    total_rendered_height += elem_height

                    if box and elem_height > MAX_RENDER_HEIGHT_PX:
                        y_offset = float(box["y"])
                        end_y = y_offset + elem_height
                        while y_offset < end_y - 1.0:
                            slice_h = min(float(MAX_SLICE_HEIGHT_PX), end_y - y_offset)
                            card_seq += 1
                            tmp_png = cache_dir / f"{base_name}_part{card_seq}.png"
                            final_jpg = cache_dir / f"{base_name}_part{card_seq}.jpg"
                            temp_files.append(tmp_png)
                            await page.screenshot(
                                path=str(tmp_png),
                                type="png",
                                clip={
                                    "x": float(box["x"]),
                                    "y": y_offset,
                                    "width": float(box["width"]),
                                    "height": slice_h,
                                },
                            )
                            if _save_png_as_bounded_jpg(tmp_png, final_jpg):
                                rendered_cards.append(final_jpg)
                            try:
                                tmp_png.unlink(missing_ok=True)
                            except OSError:
                                pass
                            y_offset += slice_h
                    else:
                        card_seq += 1
                        suffix = "" if (len(html_pages) == 1 and card_seq == 1) else f"_part{card_seq}"
                        tmp_png = cache_dir / f"{base_name}{suffix}.png"
                        final_jpg = cache_dir / f"{base_name}{suffix}.jpg"
                        temp_files.append(tmp_png)
                        if card_el:
                            await card_el.screenshot(path=str(tmp_png), type="png")
                        else:
                            await page.screenshot(path=str(tmp_png), full_page=True, type="png")
                        if _save_png_as_bounded_jpg(tmp_png, final_jpg):
                            rendered_cards.append(final_jpg)
                        try:
                            tmp_png.unlink(missing_ok=True)
                        except OSError:
                            pass
                finally:
                    if page is not None:
                        try:
                            await page.close()
                        except Exception:  # nosec B110
                            pass
                    if context is not None:
                        try:
                            await context.close()
                        except Exception:  # nosec B110
                            pass
                    try:
                        tmp_html.unlink(missing_ok=True)
                    except OSError:
                        pass
        except Exception:
            broken = not browser.is_connected()
            raise
        finally:
            should_recycle = broken or len(rendered_cards) > 1 or total_rendered_height > 10000.0
            await _chromium_pool.release(broken=should_recycle)
            if should_recycle:
                gc.collect()

        if rendered_cards:
            total_mb = sum(p.stat().st_size for p in rendered_cards if p.exists()) / 1024 / 1024
            if len(rendered_cards) == 1:
                log_all(
                    f"🎨 已成功渲染博客长图卡片: {post.get('author')} - {post.get('title')} ({total_mb:.2f} MB)"
                )
            else:
                log_all(
                    f"🎨 超长博客已自动分页渲染 {len(rendered_cards)} 张卡片: "
                    f"{post.get('author')} - {post.get('title')} (合计 {total_mb:.2f} MB)"
                )
            return rendered_cards

    except Exception as e:
        err_msg = str(e)
        if "Executable doesn't exist" in err_msg or "playwright install" in err_msg:
            log_all(
                "⚠️ 博客长图渲染失败：未安装 Chromium 浏览器内核。"
                "请在终端执行 `playwright install --with-deps chromium` 后重试，当前已自动降级为标准图文推送。",
                is_error=True,
            )
        else:
            log_all(f"⚠️ 博客长图渲染异常，已自动降级为标准图文推送: {e}", is_error=True)
        for tf in temp_files:
            try:
                tf.unlink(missing_ok=True)
            except OSError:
                pass

    return []


async def render_blog_card(post: dict) -> Optional[Path]:
    """兼容旧调用方的单图入口：返回首张卡片路径（推荐使用 render_blog_cards 支持超长博客分页）。"""
    cards = await render_blog_cards(post)
    return cards[0] if cards else None
