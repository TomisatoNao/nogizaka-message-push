<script setup lang="ts">
import triSlashUrl from "./assets/tri-slash.svg";
</script>

<template>
  <div class="sakamichi-skin-root">
    <!-- Topbar: Single-Row on Desktop; Two-Row (Brand+Tools / Scrollable Tabs) on Mobile -->
    <header class="topbar">
      <div class="topbar-inner">
        <div class="topbar-row1">
          <a class="brand" href="#home" data-nav="home">
            <img :src="triSlashUrl" alt="" class="brand-logo" />
            <span class="brand-name">坂道归档</span>
          </a>

          <nav id="topNavDesktop" class="topnav topnav-desktop">
            <button type="button" class="nav-item active" data-nav="home">首页</button>
            <button type="button" class="nav-item" data-nav="messages">消息</button>
            <button type="button" class="nav-item" data-nav="blogs">博客</button>
            <button type="button" class="nav-item" data-nav="gallery">相册</button>
            <button id="navLettersDesktop" type="button" class="nav-item hidden" data-nav="letters">信件</button>
          </nav>

          <div class="topbar-right">
            <button
              id="searchFab"
              type="button"
              class="icon-btn"
              title="全局全文搜索 (Ctrl+K)"
              aria-label="全局全文搜索"
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2.1"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <circle cx="11" cy="11" r="7" />
                <path d="m20 20-3.5-3.5" />
              </svg>
            </button>
            <button
              id="themeToggle"
              type="button"
              class="icon-btn"
              title="切换浅色 / 深色模式"
              aria-label="切换深浅色"
            >
              ◐
            </button>
            <div id="userMenuWrap" class="user-menu-wrap hidden">
              <button
                id="userPill"
                type="button"
                class="user-pill"
                aria-haspopup="menu"
                aria-expanded="false"
                title="账号菜单（更改密码 / 退出登录）"
              >
                <span id="userAvatar" class="user-avatar">A</span>
                <span id="userName" class="user-name">admin</span>
                <span class="user-caret">▾</span>
              </button>
              <div id="userMenu" class="user-menu hidden" role="menu">
                <div class="user-menu-hd">
                  <div id="userMenuName" class="user-menu-name">admin</div>
                  <div id="userMenuRole" class="user-menu-role">已登录</div>
                </div>
                <button id="menuChangePw" type="button" class="user-menu-item" role="menuitem">🔑 更改密码</button>
                <button id="menuLogout" type="button" class="user-menu-item danger" role="menuitem">🚪 退出登录</button>
              </div>
            </div>
            <a id="adminBtn" class="btn-admin hidden" href="/v2/admin">管理后台</a>
            <a id="loginBtn" class="btn-admin hidden" href="/v2/login">登录</a>
          </div>
        </div>

        <nav id="topNavMobile" class="topnav topnav-mobile">
          <button type="button" class="nav-item active" data-nav="home">首页</button>
          <button type="button" class="nav-item" data-nav="messages">消息</button>
          <button type="button" class="nav-item" data-nav="blogs">博客</button>
          <button type="button" class="nav-item" data-nav="gallery">相册</button>
          <button id="navLettersMobile" type="button" class="nav-item hidden" data-nav="letters">信件</button>
        </nav>
      </div>
    </header>

    <main id="appMain" class="container">
      <div
        class="sk-card-shell"
        style="height:210px;margin-bottom:18px;display:flex;align-items:center;justify-content:space-between;gap:24px;"
      >
        <div style="flex:1;max-width:440px;">
          <div class="sk-box sk-line" style="width:140px;height:12px;" />
          <div class="sk-box sk-line" style="width:260px;height:36px;margin:12px 0;" />
          <div class="sk-box sk-line" style="width:90%;height:14px;" />
          <div class="sk-box" style="width:130px;height:38px;margin-top:18px;" />
        </div>
        <div class="sk-box" style="width:320px;height:140px;max-width:40%;" />
      </div>
      <div class="stats-card" style="padding:20px;">
        <div class="stats-grid" style="gap:16px;">
          <div>
            <div class="sk-box sk-line" style="width:80px;" />
            <div class="sk-box sk-line" style="width:120px;height:28px;" />
          </div>
          <div>
            <div class="sk-box sk-line" style="width:80px;" />
            <div class="sk-box sk-line" style="width:120px;height:28px;" />
          </div>
          <div>
            <div class="sk-box sk-line" style="width:80px;" />
            <div class="sk-box sk-line" style="width:120px;height:28px;" />
          </div>
          <div>
            <div class="sk-box sk-line" style="width:80px;" />
            <div class="sk-box sk-line" style="width:120px;height:28px;" />
          </div>
        </div>
      </div>
    </main>

    <slot />

    <footer class="site-footer">
      <div class="footer-inner">
        <div class="footer-left">
          <img :src="triSlashUrl" alt="" class="footer-logo" />
          <span>坂道归档</span>
        </div>
        <div class="footer-right">SAKAMICHI ARCHIVE</div>
      </div>
    </footer>

    <!-- Blog Reader Modal -->
    <div id="blogModal" class="modal-mask hidden" role="dialog" aria-modal="true">
      <div class="modal-card blog-modal-card">
        <div class="modal-head">
          <div class="modal-head-meta">
            <div id="bmMeta" class="modal-kicker" />
            <div id="bmTitleJp" class="modal-title-jp hidden" />
            <h2 id="bmTitle" class="modal-title" />
          </div>
          <div class="modal-head-actions">
            <button id="bmFuriganaBtn" type="button" class="chip-btn" style="height:30px;padding:0 10px;font-size:12px;">振假名</button>
            <button id="bmTranslateBtn" type="button" class="chip-btn hidden" style="height:30px;padding:0 10px;font-size:12px;">✨ 翻译</button>
            <button id="bmDelTransBtn" type="button" class="chip-btn hidden" style="height:30px;padding:0 10px;font-size:12px;color:#dc2626;" title="删除译文">删译</button>
            <button id="bmCardBtn" type="button" class="chip-btn" style="height:30px;padding:0 10px;font-size:12px;">长图</button>
            <div id="bmModeGroup" class="seg-group hidden">
              <button type="button" class="seg-btn active" data-mode="ja-zh">对照</button>
              <button type="button" class="seg-btn" data-mode="ja">原文</button>
              <button type="button" class="seg-btn" data-mode="zh">中文</button>
            </div>
            <button id="bmClose" type="button" class="icon-btn" aria-label="关闭">✕</button>
          </div>
        </div>
        <div id="bmBody" class="modal-body" />
      </div>
    </div>

    <!-- Calendar Modal (Shared by Messages & Blogs) -->
    <div id="calModal" class="modal-mask hidden" role="dialog" aria-modal="true">
      <div class="modal-card cal-modal-card">
        <div class="cal-head">
          <button id="calPrev" type="button" class="icon-btn cal-nav-btn" aria-label="上个月">‹</button>
          <div class="cal-selects">
            <select id="calYearSelect" class="cal-select" aria-label="选择年份" />
            <select id="calMonthSelect" class="cal-select" aria-label="选择月份" />
          </div>
          <button id="calNext" type="button" class="icon-btn cal-nav-btn" aria-label="下个月">›</button>
          <button id="calClose" type="button" class="icon-btn cal-close-btn" aria-label="关闭">✕</button>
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
            placeholder="输入关键词回车，跨成员消息与官方博客全文检索…"
          />
          <button id="globalSearchGo" type="button" class="btn-primary" style="height:40px;">搜索</button>
          <button id="searchClose" type="button" class="icon-btn" aria-label="关闭">✕</button>
        </div>
        <div id="globalSearchResults" class="modal-body">
          <div class="loading-box" style="padding:32px 12px;">输入关键词后按回车开始检索（快捷键 Ctrl+K）</div>
        </div>
      </div>
    </div>

    <!-- Floating Back-to-Top Button -->
    <button id="backTopFab" type="button" class="back-top-fab" title="回到顶部" aria-label="回到顶部">
      ↑ <span class="back-top-lbl">TOP</span>
    </button>

    <!-- Change Password Modal -->
    <div id="pwModal" class="modal-mask hidden" role="dialog" aria-modal="true" aria-label="更改密码">
      <div class="modal-card pw-card">
        <div class="modal-head">
          <div>
            <div class="modal-kicker">账号安全</div>
            <h3 class="modal-title">更改登录密码</h3>
          </div>
          <button id="pwClose" type="button" class="icon-btn" aria-label="关闭">✕</button>
        </div>
        <form id="pwForm" class="pw-form">
          <div class="pw-field">
            <label for="pwOld">当前密码</label>
            <input id="pwOld" type="password" autocomplete="current-password" required placeholder="请输入当前密码" />
          </div>
          <div class="pw-field">
            <label for="pwNew">新密码</label>
            <input id="pwNew" type="password" autocomplete="new-password" required minlength="6" placeholder="请输入新密码（至少 6 位）" />
          </div>
          <div class="pw-field">
            <label for="pwConfirm">确认新密码</label>
            <input id="pwConfirm" type="password" autocomplete="new-password" required minlength="6" placeholder="再次输入新密码" />
          </div>
          <div id="pwMsg" class="pw-msg hidden" />
          <div class="pw-actions">
            <button id="pwCancel" type="button" class="btn-ghost">取消</button>
            <button id="pwSubmit" type="submit" class="btn-primary">确认修改</button>
          </div>
        </form>
      </div>
    </div>

    <!-- Custom Confirm Dialog -->
    <div
      id="confirmModal"
      class="modal-mask hidden"
      style="z-index:95;"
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
      <button id="lbClose" type="button" class="lb-close" aria-label="关闭">✕</button>
      <button id="lbPrev" type="button" class="lb-nav lb-prev" aria-label="上一张">‹</button>
      <div class="lb-stage">
        <div class="lb-img-wrap">
          <img id="lbImg" src="" alt="" />
          <span id="lbHdBadge" class="lb-hd-badge hidden">原图加载中…</span>
        </div>
        <div class="lb-bar">
          <div id="lbCaption" class="lb-caption" />
          <button id="lbSourceBtn" type="button" class="lb-source-btn hidden">↗ 前往原文</button>
        </div>
      </div>
      <button id="lbNext" type="button" class="lb-nav lb-next" aria-label="下一张">›</button>
    </div>
  </div>
</template>
