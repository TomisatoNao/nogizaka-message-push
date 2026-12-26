"""管理端与归档端移动端布局契约。

这些断言不替代浏览器截图测试，而是锁住容易被回归改坏的结构性约束：
作者名防裁切、筛选栏默认折叠、博客元信息排版以及弹窗/信纸溢出防护。
"""

from pathlib import Path
import re


_SAKAMICHI_DIR = Path(__file__).resolve().parents[1] / "frontend" / "src" / "skins" / "sakamichi"
_SAKAMICHI_CSS = (_SAKAMICHI_DIR / "styles" / "sakamichi.css").read_text(encoding="utf-8")
_SAKAMICHI_ENGINE = (_SAKAMICHI_DIR / "sakamichiEngine.js").read_text(encoding="utf-8")


def test_sakamichi_photo_author_uses_valid_text_overflow():
    """相册卡片作者名必须使用合法 text-overflow 且移动端采用方案 2A 单行外置展签。"""
    assert "truncate: ellipsis" not in _SAKAMICHI_CSS
    assert re.search(r"\.photo-author\s*\{[^}]*text-overflow:\s*ellipsis", _SAKAMICHI_CSS)
    assert re.search(
        r"\.masonry-card \.photo-meta-top,\s*html\[data-skin=\"sakamichi\"\] \.photo-card \.photo-meta-top\s*\{[^}]*flex-direction:\s*row",
        _SAKAMICHI_CSS,
    )
    assert re.search(r"\.photo-src\s*\{[^}]*flex-shrink:\s*0", _SAKAMICHI_CSS)


def test_sakamichi_mobile_filter_defaults_collapsed_and_uses_full_hosts():
    """归档页筛选栏移动端默认折叠，展开后成员选择器铺满且年份条单行横向滑动。"""
    assert re.search(
        r"function isFilterCollapsed\(pageKey\)\s*\{[^}]*if \(saved === \"0\"\) return false;\s*return true;",
        _SAKAMICHI_ENGINE,
        re.DOTALL,
    )
    for mount_id in ("msgMemberMount", "blogAuthorMount", "galMemberMount", "letMemberMount"):
        assert re.search(rf'id="{mount_id}"[^>]*class="[^"]*gm-host', _SAKAMICHI_ENGINE)
    assert re.search(r"\.gm-host\s*\{[^}]*width:\s*100%", _SAKAMICHI_CSS)
    assert re.search(r"\.filter-chip-strip-5\s*\{[^}]*repeat\(5,\s*minmax\(0,\s*1fr\)\)", _SAKAMICHI_CSS)
    assert re.search(
        r"\.filter-years-row\s*\{[^}]*flex-wrap:\s*nowrap;[^}]*overflow-x:\s*auto",
        _SAKAMICHI_CSS,
        re.DOTALL,
    )


def test_sakamichi_blog_card_mobile_meta_avoids_dangling_middot():
    """博客卡片移动端元数据跨整行展示并隐藏中间点号，避免行尾悬空点号。"""
    assert 'class="blog-meta-sep blog-meta-sep-mid"' in _SAKAMICHI_ENGINE
    assert re.search(r"\.blog-row-meta\s*\{[^}]*grid-column:\s*1\s*/\s*-1", _SAKAMICHI_CSS)
    assert re.search(r"\.blog-meta-sep-mid\s*\{\s*display:\s*none;\s*\}", _SAKAMICHI_CSS)


def test_sakamichi_mobile_modals_and_letters_prevent_overflow():
    """博客阅读弹窗允许换行、月历移动端规则位于基础规则之后且单列信纸不裁切。"""
    assert re.search(
        r"\.blog-modal-card \.modal-head-actions\s*\{[^}]*flex-wrap:\s*wrap",
        _SAKAMICHI_CSS,
    )
    mobile_640_block = _SAKAMICHI_CSS.split("@media (max-width: 640px)", 1)[1].split("html[data-skin=\"sakamichi\"] .load-more-wrap", 1)[0]
    assert re.search(
        r"\.letter-img-wrap\s*\{\s*aspect-ratio:\s*auto;\s*height:\s*auto;",
        mobile_640_block,
    )
    base_cal_idx = _SAKAMICHI_CSS.index('html[data-skin="sakamichi"] .modal-card.cal-modal-card {')
    mobile_cal_idx = _SAKAMICHI_CSS.rindex('html[data-skin="sakamichi"] .modal-card.cal-modal-card {')
    assert mobile_cal_idx > base_cal_idx
