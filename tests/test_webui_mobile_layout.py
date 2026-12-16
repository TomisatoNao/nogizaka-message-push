"""管理端移动端布局契约。

这些断言不替代浏览器截图测试，而是锁住容易被回归改坏的结构性约束：
成对输入不能拆行、状态表必须在自己的容器内横向滚动、单个开关不能被拆开。
"""

from pathlib import Path
import re


_STATIC = Path(__file__).resolve().parents[1] / "src" / "webui_static"
_HTML = (_STATIC / "index.html").read_text(encoding="utf-8")
_CSS = (_STATIC / "admin_layout.css").read_text(encoding="utf-8")


def test_compact_pairs_stay_single_line_on_mobile():
    """移动端覆盖规则必须让 min/max 与起/止输入保持一行。"""
    mobile_css = _CSS.split('@media (max-width: 640px)', 1)[1]
    assert re.search(r"\.pair\s*\{[^}]*flex-wrap:\s*nowrap", mobile_css)
    assert re.search(
        r"\.pair input\s*\{[^}]*flex:\s*1 1 0;[^}]*width:\s*auto;[^}]*min-width:\s*0",
        mobile_css,
    )
    assert re.search(r"\.pair\s*>\s*span\s*\{[^}]*white-space:\s*nowrap", mobile_css)


def test_status_table_has_horizontal_scroll_contract():
    """状态表关键列不能被窄屏压成逐字换行。"""
    assert '<table class="status-table">' in _HTML
    assert re.search(r"\.status-table\s*\{[^}]*min-width:\s*560px", _CSS)
    assert re.search(
        r"\.status-table th:nth-child\(2\).*?white-space:\s*nowrap",
        _CSS,
        re.DOTALL,
    )
    assert ".table-wrap { overflow-x: auto; }" in _CSS


def test_switch_group_keeps_each_toggle_atomic():
    """团体开关可在项目之间换行，但单个开关和标签不可拆分。"""
    assert 'class="switch-group"' in _HTML
    assert re.search(r"\.switch\s*\{[^}]*white-space:\s*nowrap", _CSS)
    assert re.search(r"\.switch-group \.switch\s*\{[^}]*flex:\s*0 0 auto", _CSS)


_SAKAMICHI_DIR = Path(__file__).resolve().parents[1] / "frontend" / "src" / "skins" / "sakamichi"
_SAKAMICHI_CSS = (_SAKAMICHI_DIR / "styles" / "sakamichi.css").read_text(encoding="utf-8")
_SAKAMICHI_ENGINE = (_SAKAMICHI_DIR / "sakamichiEngine.js").read_text(encoding="utf-8")


def test_sakamichi_photo_author_uses_valid_text_overflow():
    """相册卡片作者名必须使用合法 text-overflow 且移动端双行排布防裁切。"""
    assert "truncate: ellipsis" not in _SAKAMICHI_CSS
    assert re.search(r"\.photo-author\s*\{[^}]*text-overflow:\s*ellipsis", _SAKAMICHI_CSS)
    assert re.search(
        r"\.masonry-card \.photo-meta-top,\s*html\[data-skin=\"sakamichi\"\] \.photo-card \.photo-meta-top\s*\{[^}]*flex-direction:\s*column",
        _SAKAMICHI_CSS,
    )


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
