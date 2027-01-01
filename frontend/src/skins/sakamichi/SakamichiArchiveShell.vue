<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { Moon, Search, Sun } from "lucide-vue-next";
import AuthUserMenu from "@/components/shared/AuthUserMenu.vue";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";
import { archiveSection, archiveTabs } from "@/core/utils/archiveNavigation";

const route = useRoute();
const authStore = useAuthStore();
const skinStore = useSkinStore();
const initialSection = archiveSection(route.query.section);
const showAdminImmediate = computed(() => authStore.loaded && authStore.isAdmin);
</script>

<template>
  <div class="sakamichi-skin-root">
    <div class="paper-grain-layer" aria-hidden="true" />
    <canvas id="birthdayPetalCanvas" class="birthday-petal-canvas" aria-hidden="true" />
    <!-- Topbar: Single-Row on Desktop; Two-Row (Brand+Tools / Scrollable Tabs) on Mobile -->
    <header class="topbar">
      <div class="topbar-inner">
        <div class="topbar-row1">
          <a class="brand" href="#home" data-nav="home">
            <svg class="brand-logo tri-slash-svg" viewBox="0 0 28 16" aria-hidden="true">
              <polygon class="ts-bar ts-bar-1" points="4,15 9,1 13,1 8,15" fill="#7c4da8" />
              <polygon class="ts-bar ts-bar-2" points="11,15 16,1 20,1 15,15" fill="#e27ba6" />
              <polygon class="ts-bar ts-bar-3" points="18,15 23,1 27,1 22,15" fill="#5bb4e5" />
            </svg>
            <span class="brand-name">坂道归档</span>
          </a>

          <nav id="topNavDesktop" class="topnav topnav-desktop">
            <span class="nav-spring-line" aria-hidden="true" />
            <button
              v-for="tab in archiveTabs"
              :key="tab.id"
              type="button"
              class="nav-item"
              :id="tab.id === 'letters' ? 'navLettersDesktop' : undefined"
              :class="{ active: tab.id === initialSection, hidden: tab.id === 'letters' && !showAdminImmediate }"
              :data-nav="tab.id"
            >
              {{ tab.label }}
            </button>
            <RouterLink id="navRecapDesktop" class="nav-item hidden" to="/recap">回顾</RouterLink>
          </nav>

          <div class="topbar-right">
            <button
              id="searchFab"
              type="button"
              class="icon-btn"
              title="全局全文搜索 (Ctrl+K)"
              aria-label="全局全文搜索"
            >
              <Search :size="15" />
            </button>
            <button
              id="themeToggle"
              type="button"
              class="icon-btn"
              title="切换浅色 / 深色模式"
              :aria-label="skinStore.colorScheme === 'dark' ? '切换为浅色' : '切换为深色'"
            >
              <Sun v-if="skinStore.colorScheme === 'dark'" :size="15" />
              <Moon v-else :size="15" />
            </button>
            <AuthUserMenu />
            <RouterLink id="adminBtn" class="btn-admin" :class="{ hidden: !showAdminImmediate }" to="/admin">管理后台</RouterLink>
            <RouterLink id="loginBtn" class="btn-admin hidden" to="/login">登录</RouterLink>
          </div>
        </div>

        <nav id="topNavMobile" class="topnav topnav-mobile">
          <span class="nav-spring-line" aria-hidden="true" />
          <button
            v-for="tab in archiveTabs"
            :key="tab.id"
            type="button"
            class="nav-item"
            :id="tab.id === 'letters' ? 'navLettersMobile' : undefined"
            :class="{ active: tab.id === initialSection, hidden: tab.id === 'letters' && !showAdminImmediate }"
            :data-nav="tab.id"
          >
            {{ tab.label }}
          </button>
          <RouterLink id="navRecapMobile" class="nav-item hidden" to="/recap">回顾</RouterLink>
        </nav>
      </div>
    </header>

    <main id="appMain" class="container">
      <template v-if="initialSection === 'home'">
        <div class="sk-card-shell sk-hero">
          <div class="sk-hero-left">
            <div class="sk-box sk-line" style="width:min(60%,140px);height:12px;" />
            <div class="sk-box sk-line" style="width:min(88%,260px);height:34px;margin:12px 0;" />
            <div class="sk-box sk-line" style="width:90%;height:14px;" />
            <div class="sk-box" style="width:min(55%,130px);height:38px;margin-top:18px;" />
          </div>
          <div class="sk-box sk-hero-art" />
        </div>
        <div class="stats-card" style="padding:20px;">
          <div class="stats-grid" style="gap:16px;">
            <div v-for="i in 4" :key="i">
              <div class="sk-box sk-line" style="width:min(60%,80px);" />
              <div class="sk-box sk-line" style="width:min(80%,120px);height:28px;" />
              <div class="sk-box sk-line" style="width:min(70%,100px);height:11px;margin:0;" />
            </div>
          </div>
        </div>
        <div class="sk-carousel-row">
          <div v-for="i in 5" :key="i" class="sk-carousel-card">
            <div class="sk-box" style="aspect-ratio:3/4;border-radius:0;" />
            <div class="photo-meta">
              <div class="sk-box sk-line" style="width:65%;" />
              <div class="sk-box sk-line" style="width:90%;height:11px;margin:0;" />
            </div>
          </div>
        </div>
      </template>
      <template v-else-if="initialSection === 'gallery'">
        <div class="sk-card-shell sk-filter-bar">
          <div class="sk-box" style="width:min(28%,80px);height:32px;" />
          <div class="sk-box" style="width:min(28%,80px);height:32px;" />
          <div class="sk-box" style="width:min(42%,150px);height:32px;" />
        </div>
        <div class="gallery-grid">
          <div v-for="i in 8" :key="i" class="photo-card">
            <div class="sk-box" style="aspect-ratio:3/4;border-radius:0;" />
            <div class="photo-meta">
              <div class="sk-box sk-line" style="width:60%;margin:0;" />
            </div>
          </div>
        </div>
      </template>
      <template v-else>
        <div class="sk-card-shell sk-filter-bar">
          <div class="sk-box" style="width:min(40%,140px);height:34px;" />
          <div class="sk-box" style="width:min(30%,110px);height:34px;" />
          <div class="sk-box" style="width:min(24%,90px);height:34px;" />
        </div>
        <div class="sk-list-stack">
          <div v-for="i in 4" :key="i" class="sk-card-shell">
            <div style="display:flex;justify-content:space-between;gap:12px;margin-bottom:12px;">
              <div class="sk-box" style="width:min(42%,140px);height:14px;" />
              <div class="sk-box" style="width:min(28%,90px);height:12px;" />
            </div>
            <div class="sk-box sk-line" style="width:92%;" />
            <div class="sk-box sk-line" style="width:74%;margin:0;" />
          </div>
        </div>
      </template>
    </main>

    <slot />

    <footer class="site-footer">
      <div class="footer-inner">
        <div class="footer-left">
          <svg class="footer-logo tri-slash-svg" viewBox="0 0 28 16" aria-hidden="true">
            <polygon class="ts-bar ts-bar-1" points="4,15 9,1 13,1 8,15" fill="#7c4da8" />
            <polygon class="ts-bar ts-bar-2" points="11,15 16,1 20,1 15,15" fill="#e27ba6" />
            <polygon class="ts-bar ts-bar-3" points="18,15 23,1 27,1 22,15" fill="#5bb4e5" />
          </svg>
          <span>坂道归档</span>
          <span id="footerColophon" class="footer-colophon hidden" />
        </div>
        <div class="footer-right">SAKAMICHI ARCHIVE</div>
      </div>
    </footer>

    <!-- Blog Reader Modal -->
    <div id="blogModal" class="modal-mask hidden" role="dialog" aria-modal="true">
      <div class="modal-card blog-modal-card">
        <div id="bmReadProgress" class="blog-read-progress" aria-hidden="true">
          <div id="bmReadProgressFill" class="blog-read-progress-fill" />
        </div>
        <div class="modal-head">
          <div class="modal-head-meta">
            <div id="bmMeta" class="modal-kicker" />
            <div id="bmTitleJp" class="modal-title-jp hidden" />
            <h2 id="bmTitle" class="modal-title" />
          </div>
          <div class="modal-head-actions">
            <div class="bm-font-ctrl" role="group" aria-label="正文字号">
              <button id="bmFontDec" type="button" class="chip-btn bm-tool-btn bm-font-btn" title="减小字号" aria-label="减小字号">A-</button>
              <button id="bmFontInc" type="button" class="chip-btn bm-tool-btn bm-font-btn" title="增大字号" aria-label="增大字号">A+</button>
            </div>
            <button id="bmTranslateBtn" type="button" class="chip-btn bm-tool-btn hidden">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6 5.6 18.4" /></svg>
              <span>翻译</span>
            </button>
            <div id="bmModeGroup" class="seg-group hidden">
              <button type="button" class="seg-btn active" data-mode="ja-zh">对照</button>
              <button type="button" class="seg-btn" data-mode="ja">原文</button>
              <button type="button" class="seg-btn" data-mode="zh">中文</button>
            </div>
            <div class="bm-more-wrap">
              <button id="bmMoreBtn" type="button" class="icon-btn bm-tool-btn" title="更多阅读操作" aria-label="更多阅读操作" aria-expanded="false">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="1.1" /><circle cx="19" cy="12" r="1.1" /><circle cx="5" cy="12" r="1.1" /></svg>
              </button>
              <div id="bmMoreMenu" class="bm-more-menu hidden" role="menu">
                <button id="bmFuriganaBtn" type="button" class="bm-more-item" role="menuitem">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7V4h16v3M9 20h6M12 4v16" /></svg>
                  <span>振假名</span>
                </button>
                <button id="bmCardBtn" type="button" class="bm-more-item" role="menuitem">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3" /></svg>
                  <span>下载长图</span>
                </button>
                <div id="bmMoreDangerSep" class="bm-more-sep hidden" />
                <button id="bmDelTransBtn" type="button" class="bm-more-item bm-more-item-danger hidden" role="menuitem" title="删除译文">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" /></svg>
                  <span>删除译文</span>
                </button>
              </div>
            </div>
            <button id="bmClose" type="button" class="icon-btn bm-close-btn" aria-label="关闭">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12" /></svg>
            </button>
          </div>
        </div>
        <div class="blog-body-shell">
          <div id="bmLeftMarginalia" class="blog-left-marginalia" aria-hidden="true" />
          <div id="bmBody" class="modal-body" />
        </div>
      </div>
    </div>

    <!-- Calendar Modal (Shared by Messages & Blogs) -->
    <div id="calModal" class="modal-mask hidden" role="dialog" aria-modal="true">
      <div class="modal-card cal-modal-card">
        <div class="cal-head">
          <button id="calPrev" type="button" class="icon-btn cal-nav-btn" aria-label="上个月">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 18-6-6 6-6" /></svg>
          </button>
          <div class="cal-selects">
            <select id="calYearSelect" class="cal-select" aria-label="选择年份" />
            <select id="calMonthSelect" class="cal-select" aria-label="选择月份" />
          </div>
          <button id="calNext" type="button" class="icon-btn cal-nav-btn" aria-label="下个月">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6" /></svg>
          </button>
          <button id="calClose" type="button" class="icon-btn cal-close-btn" aria-label="关闭">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12" /></svg>
          </button>
        </div>
        <div class="cal-subbar">
          <span id="calTitle" class="cal-sub-hint">选择有记录的日期快速定位</span>
          <button id="calClearDate" type="button" class="cal-clear-btn hidden">清除日期</button>
        </div>
        <div class="cal-weekdays">
          <span>日</span><span>一</span><span>二</span><span>三</span><span>四</span><span>五</span><span>六</span>
        </div>
        <div id="calGrid" class="cal-grid" />
      </div>
    </div>

    <!-- Global Search Modal (Ctrl+K / Topbar Search Icon) -->
    <div id="searchModal" class="modal-mask hidden" role="dialog" aria-modal="true">
      <div class="modal-card search-modal-card">
        <div class="modal-head" style="align-items:center;">
          <input
            id="globalSearchInput"
            type="search"
            class="ctrl-input"
            style="flex:1;height:40px;"
            placeholder="输入关键词实时检索消息与官方博客…（↑↓ 选择 · Enter 打开）"
          />
          <button id="globalSearchGo" type="button" class="btn-primary" style="height:40px;">搜索</button>
          <button id="searchClose" type="button" class="icon-btn" aria-label="关闭">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12" /></svg>
          </button>
        </div>
        <div id="globalSearchResults" class="modal-body">
          <div class="loading-box" style="padding:32px 12px;">输入关键词即可实时检索全站归档（快捷键 Ctrl+K · ↑↓ 选择）</div>
        </div>
      </div>
    </div>

    <!-- Persistent Mini Turntable Floating Player (User opt-in via 📌 跟听) -->
    <div id="miniTurntableBar" class="mini-turntable hidden" role="region" aria-label="后台跟听播放器">
      <span class="mtb-disc" aria-hidden="true" />
      <div class="mtb-meta">
        <div id="mtbTitle" class="mtb-title">成员语音</div>
        <div id="mtbSub" class="mtb-sub">跟听中</div>
      </div>
      <div class="mtb-prog-wrap">
        <div id="mtbProgFill" class="mtb-prog-fill" />
      </div>
      <button id="mtbToggleBtn" type="button" class="mtb-btn" aria-label="播放或暂停">❚❚</button>
      <button id="mtbCloseBtn" type="button" class="mtb-btn mtb-close" aria-label="关闭跟听">✕</button>
    </div>

    <!-- Floating Back-to-Top Button -->
    <button id="backTopFab" type="button" class="back-top-fab" title="回到顶部" aria-label="回到顶部">
      ↑ <span class="back-top-lbl">TOP</span>
    </button>

    <!-- Custom Confirm Dialog -->
    <div
      id="confirmModal"
      class="modal-mask hidden"
      style="z-index:90;"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirmTitle"
    >
      <div class="modal-card confirm-modal-card">
        <div class="modal-head" style="border-bottom:1px solid var(--border);padding:14px 18px;">
          <h3 id="confirmTitle" style="margin:0;font-size:15px;font-weight:700;">确认操作</h3>
          <button id="confirmClose" type="button" class="modal-close" aria-label="关闭">✕</button>
        </div>
        <div style="padding:16px 18px 18px;">
          <p id="confirmMsg" style="margin:0 0 18px;font-size:13.5px;line-height:1.65;color:var(--muted);" />
          <div class="pw-actions">
            <button id="confirmCancel" type="button" class="btn-ghost">取消</button>
            <button id="confirmOk" type="button" class="btn-primary">确认</button>
          </div>
        </div>
      </div>
    </div>

    <!-- Non-blocking Toast Notification -->
    <div id="appToast" class="app-toast hidden" role="status" aria-live="polite" />

    <!-- Photo Lightbox -->
    <div id="lightbox" class="lightbox-mask hidden" role="dialog" aria-modal="true">
      <div id="lbAmbientGlow" class="lb-ambient-glow" aria-hidden="true" />
      <button id="lbClose" type="button" class="lb-close" aria-label="关闭">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12" /></svg>
      </button>
      <button id="lbPrev" type="button" class="lb-nav lb-prev" aria-label="上一张">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 18-6-6 6-6" /></svg>
      </button>
      <div class="lb-stage">
        <div id="lbFlipScene" class="lb-flip-scene">
          <div id="lbFlipInner" class="lb-flip-inner">
            <div class="lb-face lb-face-front">
              <div class="lb-img-wrap">
                <img id="lbImg" src="" alt="" />
                <span id="lbHdBadge" class="lb-hd-badge hidden">原图加载中…</span>
              </div>
            </div>
            <div class="lb-face lb-face-back" aria-label="相片背面档案卡">
              <div class="lb-back-card">
                <div class="lb-back-head">
                  <span id="lbBackGroup" class="lb-back-group">SAKAMICHI ARCHIVE</span>
                  <div class="lb-back-stamp">
                    <span id="lbBackStampYr" class="lb-stamp-yr">2026</span>
                    <span id="lbBackStampMd" class="lb-stamp-md">12.22</span>
                  </div>
                </div>
                <div class="lb-back-body">
                  <div id="lbBackMember" class="lb-back-member">—</div>
                  <div id="lbBackTime" class="lb-back-time">—</div>
                  <p id="lbBackJp" class="lb-back-jp hidden" />
                  <p id="lbBackZh" class="lb-back-zh hidden" />
                  <div id="lbBackTags" class="lb-back-tags hidden" />
                </div>
                <div class="lb-back-foot">
                  <span id="lbBackMeta" class="lb-back-meta">FUJIFILM-STYLE PRINT · ARCHIVE</span>
                  <button id="lbFlipBackBtn" type="button" class="lb-back-btn">↺ 翻回正面</button>
                </div>
              </div>
            </div>
          </div>
        </div>
        <div class="lb-bar">
          <div id="lbPager" class="lb-pager hidden">
            <button id="lbBarPrev" type="button" class="lb-bar-nav" aria-label="上一张">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 18-6-6 6-6" /></svg>
            </button>
            <span id="lbCount" class="lb-count-pill hidden" />
            <button id="lbBarNext" type="button" class="lb-bar-nav" aria-label="下一张">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6" /></svg>
            </button>
          </div>
          <span id="lbArchiveId" class="lb-code-pill hidden" />
          <div id="lbCaption" class="lb-caption" />
          <button id="lbFlipBtn" type="button" class="lb-source-btn lb-flip-btn" title="翻转查看相片背面 (I)">↻ 背面</button>
          <button id="lbSourceBtn" type="button" class="lb-source-btn hidden">↗ 前往原文</button>
        </div>
        <div id="lbFilmstrip" class="lb-filmstrip hidden" />
      </div>
      <button id="lbNext" type="button" class="lb-nav lb-next" aria-label="下一张">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6" /></svg>
      </button>
    </div>
  </div>
</template>
