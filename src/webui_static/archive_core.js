/* archive_core.js — 归档站核心状态、缓存、媒体可见性、JST 时间、日历与数据加载 */
// archive.js
"use strict";
const $ = (id) => document.getElementById(id);
const ARCHIVE_HOME_CACHE_TTL_MS = 7 * 86400000;
const ARCHIVE_HOME_CACHE_VERSION = 2;
const ARCHIVE_HOME_CACHE_LEGACY_KEY = "archive_portal_home_cache";
const ARCHIVE_READING_SCROLL_PREFIX = "archive_reading_scroll_v1:";
const ARCHIVE_READING_SCROLL_MAX_AGE_MS = 6 * 60 * 60 * 1000;
const ARCHIVE_READING_SCROLL_MAX_ENTRIES = 24;
let archiveCacheIdentity = null; // null 表示身份尚未确认，此时不读取持久首页缓存
let lastConfirmedIdentity = null; // 重验期间保留最后确认的 scope，供登出清理使用
const readingScrollMemory = new Map();
let activeReadingRouteKey = "";
let activeReadingRouteLoaded = false;
let readingScrollSaveTimer = null;

function archiveStorage(name) {
  try { return window[name] || null; } catch (_) { return null; }
}

function archiveStorageGet(name, key) {
  const storage = archiveStorage(name);
  if (!storage || typeof storage.getItem !== "function") return null;
  try { return storage.getItem(key); } catch (_) { return null; }
}

function archiveStorageSet(name, key, value) {
  const storage = archiveStorage(name);
  if (!storage || typeof storage.setItem !== "function") return false;
  try { storage.setItem(key, value); return true; } catch (_) { return false; }
}

function archiveStorageRemove(name, key) {
  const storage = archiveStorage(name);
  if (!storage || typeof storage.removeItem !== "function") return;
  try { storage.removeItem(key); } catch (_) {}
}

function setArchiveCacheIdentity(me) {
  if (me && me.user && typeof me.user.username === "string" && me.user.username.trim()) {
    archiveCacheIdentity = { key: "user:" + me.user.username, label: "此账号" };
  } else if (me && me.auth_enabled === true && !me.user) {
    archiveCacheIdentity = { key: "guest", label: "访客" };
  } else if (me && me.auth_enabled === false) {
    archiveCacheIdentity = { key: "public", label: "访客" };
  } else {
    archiveCacheIdentity = null;
  }
  if (archiveCacheIdentity) lastConfirmedIdentity = archiveCacheIdentity;
}

function archiveHomeCacheKey(identity = archiveCacheIdentity) {
  return identity ? ARCHIVE_HOME_CACHE_LEGACY_KEY + ":v" + ARCHIVE_HOME_CACHE_VERSION + ":" + encodeURIComponent(identity.key) : "";
}

function clearArchiveHomeCache(identity = archiveCacheIdentity) {
  const scopedKey = archiveHomeCacheKey(identity);
  if (scopedKey) {
    archiveStorageRemove("localStorage", scopedKey);
    archiveStorageRemove("sessionStorage", scopedKey);
  }
  archiveStorageRemove("localStorage", ARCHIVE_HOME_CACHE_LEGACY_KEY);
  archiveStorageRemove("sessionStorage", ARCHIVE_HOME_CACHE_LEGACY_KEY);
}

function archiveReadingScrollStorageKey(identity = archiveCacheIdentity) {
  return identity ? ARCHIVE_READING_SCROLL_PREFIX + encodeURIComponent(identity.key) : "";
}

function clearArchiveReadingScroll(identity = archiveCacheIdentity) {
  if (readingScrollSaveTimer !== null) {
    clearTimeout(readingScrollSaveTimer);
    readingScrollSaveTimer = null;
  }
  const storageKey = archiveReadingScrollStorageKey(identity);
  if (storageKey) archiveStorageRemove("sessionStorage", storageKey);
  if (identity) {
    const prefix = identity.key + "\u001f";
    for (const key of readingScrollMemory.keys()) {
      if (key.startsWith(prefix)) readingScrollMemory.delete(key);
    }
  }
  activeReadingRouteKey = "";
  activeReadingRouteLoaded = false;
}

function clearArchiveBrowserStateForLogout(identity = archiveCacheIdentity || lastConfirmedIdentity) {
  clearArchiveHomeCache(identity);
  clearArchiveReadingScroll(identity);
  archiveCacheIdentity = null;
  lastConfirmedIdentity = null;
  _portalHomeCached = null;
  _portalHomeCacheScopeKey = "";
  blogReaderSavedScroll = 0;
  blogReaderSavedScrollReady = false;
  blogListLoadedRouteKey = "";
  try { if (_homePhotoCleanup) _homePhotoCleanup(); } catch (_) {}
  _homePhotoCleanup = null;
  const portalContent = $("portalContent");
  if (portalContent) portalContent.style.display = "none";
  for (const id of ["portalHero", "photoStrip", "portalSections", "homeFeedList"]) {
    const content = $(id);
    if (content) content.textContent = "";
  }
  const notice = $("homeCacheNotice");
  if (notice) { notice.hidden = true; notice.textContent = ""; }
}

// 旧版缓存没有身份范围，升级后不再读取并移除这份共享缓存。
clearArchiveHomeCache(null);

// 清理旧版本遗留的可读 Token；新的 Token 模式使用 HttpOnly 会话 Cookie。
archiveStorageRemove("localStorage", "webAdminToken");
const TYPES = [["", "全部"], ["text", "文字"], ["picture", "图片"], ["video", "视频"], ["voice", "语音"]];
const BLOG_GROUP_KEYS = ["nogizaka", "sakurazaka", "hinatazaka"];

let members = [];        // 归档浏览列表：包含所有已有历史数据的成员
let monitorMembers = []; // 回填目标列表：仅来自当前 config.MONITOR_LIST
let blogGroups = [];     // [{key, total, first_date, last_date}]
let curMember = "";
let curBlogGroup = "";   // 非空 = 博客模式
let months = [];         // [{year, month, count}] 新的在前
let curYM = null;        // {year, month}
let curType = "";
let isFavFilter = false; // 是否开启收藏筛选
const MESSAGE_ORDER_DEFAULT = "desc";
let messageOrder = (() => {
  try {
    return archiveStorageGet("localStorage", "archive_message_order") === "asc" ? "asc" : MESSAGE_ORDER_DEFAULT;
  } catch (_) {
    return MESSAGE_ORDER_DEFAULT;
  }
})();
let page = 1, totalPages = 1;
let images = [];         // 当月已渲染图片 [{url, caption}]，供灯箱翻页
let lastDay = "";
let searchQuery = "";    // 非空 = 搜索模式
let dayCounts = {};      // "YYYY-MM-DD" -> 条数（日历用）
let calYM = null;        // 日历当前显示的 {year, month}（可独立于时间线翻页）
let blogCalendarError = "";
let calendarLoading = false;
let blogGroupsError = "";
let contentVersion = 0;  // 成员 / 月份 / 筛选变化后，旧响应不应覆盖新页面
let contentAbort = null;
let dayJumpAbort = null; // 仅取消过期的日期跳转批次，不打断普通滚动加载
let pageLoading = false;
let favoriteTimelineSyncState = "idle"; // idle / syncing / error；收藏筛选重排期间禁止旧偏移继续翻页
let favoriteTimelineAbort = null;
let favoriteTimelineSyncAnchor = null;
let favoriteTimelineSyncTargetId = "";
let dayJumpVersion = 0;  // 日期跳转请求版本，避免连续点击时旧定位覆盖新目标
let calendarVersion = 0;
let calendarAbort = null;
let blogPageVersion = 0;      // 博客列表请求版本，避免旧响应覆盖当前筛选
let blogPageAbort = null;
let blogSelectionVersion = 0; // 博客分组/作者切换版本
let lightboxOpener = null;
let memberVersion = 0;
let targetMsgId = "";    // 首页跳转目标消息 ID（避免被 syncHash 冲掉）
let curMode = "msg";     // "msg" 或 "blog"
let curBlogAuthor = "";  // 当前选中的博客作者
let curBlogDate = "";    // 当前选中的博客日期 (YYYY-MM-DD)

// 前端毫秒级 SWR 瞬时缓存
const memberMonthsCache = new Map();   // `${member}:${type}:${fav}` -> months array
const msgCalendarCache = new Map();    // `${member}:${type}:${fav}:${q}` -> dayCounts
const blogAuthorsCache = new Map();    // groupKey -> authors array
const blogCalendarCache = new Map();   // `${group}:${author}:${q}` -> dayCounts

// 消息时间线分页参数。普通滚动仍保持 50 条/页；日期跳转会在此基础上
// 以小批次并行补齐缺失页，避免从第 1 页逐页等待。
const MESSAGE_PAGE_SIZE = 50;
const DAY_JUMP_BATCH_SIZE = 4;
let loadedMessagePages = new Set();

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
function safeHref(u) {
  const s = String(u || "").trim();
  if (!s) return "#";
  if (/^https?:\/\//i.test(s) || (s.startsWith("/") && !s.startsWith("//") && !s.startsWith("/\\"))) {
    return s;
  }
  return "#";
}
function sanitizeHtml(htmlStr) {
  if (!htmlStr) return "";
  try {
    const parser = new DOMParser();
    const doc = parser.parseFromString(htmlStr, "text/html");
    const dangerousTags = doc.querySelectorAll("script, iframe, object, embed, base, link, form, meta, svg, math, style, template");
    dangerousTags.forEach(el => el.remove());
    const allElements = doc.querySelectorAll("*");
    allElements.forEach(el => {
      for (let i = el.attributes.length - 1; i >= 0; i--) {
        const attr = el.attributes[i];
        const attrName = attr.name.toLowerCase();
        const attrNorm = String(attr.value || "").replace(/[\u0000-\u0020]+/g, "").toLowerCase();
        if (
          attrName.startsWith("on")
          || attrName === "srcdoc"
          || ((attrName === "href" || attrName === "src" || attrName === "xlink:href" || attrName === "formaction")
              && /^(?:javascript|vbscript|data):/i.test(attrNorm))
        ) {
          el.removeAttribute(attr.name);
        }
      }
    });
    return doc.body.innerHTML;
  } catch (e) {
    return esc(htmlStr);
  }
}
function mediaUrl(u) {
  return u || "";
}

// ── Message 媒体可见性控制 ─────────────────────────
// 媒体只在用户明确点击后播放；滚动离开视野或切到后台时暂停，返回后
// 保持暂停，避免突然出声、持续耗流量。25% 是“仍在阅读区域内”的最低
// 可见比例，IntersectionObserver 不支持时才启用节流后的几何计算兜底。
const ARCHIVE_MEDIA_VISIBILITY_THRESHOLD = 0.25;
let archiveMediaObserver = null;
const observedArchiveMedia = new Set();
let archiveMediaFallbackBound = false;
let archiveMediaFallbackFrame = 0;

function requestArchiveMediaFrame(callback) {
  if (typeof window.requestAnimationFrame === "function") {
    return window.requestAnimationFrame(callback);
  }
  return window.setTimeout(callback, 0);
}

function archiveMediaElements() {
  const timeline = $("timeline");
  return timeline ? timeline.querySelectorAll("video, audio") : [];
}

function pauseArchiveMedia(media) {
  if (!media || typeof media.pause !== "function" || media.paused) return;
  try {
    media.pause();
  } catch (_) {
    // 某些浏览器在页面切换瞬间可能拒绝 pause；不能阻塞其它媒体处理。
  }
}

function pauseAllArchiveMedia() {
  archiveMediaElements().forEach(pauseArchiveMedia);
}

function isArchiveMediaVisible(media) {
  if (!media || typeof media.getBoundingClientRect !== "function") return false;
  const rect = media.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return false;
  const viewportWidth = window.innerWidth || document.documentElement.clientWidth || 0;
  const viewportHeight = window.innerHeight || document.documentElement.clientHeight || 0;
  const visibleWidth = Math.max(0, Math.min(rect.right, viewportWidth) - Math.max(rect.left, 0));
  const visibleHeight = Math.max(0, Math.min(rect.bottom, viewportHeight) - Math.max(rect.top, 0));
  const visibleRatio = (visibleWidth * visibleHeight) / (rect.width * rect.height);
  return visibleRatio >= ARCHIVE_MEDIA_VISIBILITY_THRESHOLD;
}

function checkArchiveMediaVisibility() {
  archiveMediaElements().forEach((media) => {
    if (!isArchiveMediaVisible(media)) pauseArchiveMedia(media);
  });
}

function scheduleArchiveMediaVisibilityCheck() {
  if (archiveMediaFallbackFrame) return;
  archiveMediaFallbackFrame = requestArchiveMediaFrame(() => {
    archiveMediaFallbackFrame = 0;
    checkArchiveMediaVisibility();
  });
}

function bindArchiveMediaFallback() {
  if (archiveMediaFallbackBound) return;
  archiveMediaFallbackBound = true;
  window.addEventListener("scroll", scheduleArchiveMediaVisibilityCheck, { passive: true });
  window.addEventListener("resize", scheduleArchiveMediaVisibilityCheck, { passive: true });
}

if (typeof IntersectionObserver === "function") {
  archiveMediaObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting || entry.intersectionRatio < ARCHIVE_MEDIA_VISIBILITY_THRESHOLD) {
        pauseArchiveMedia(entry.target);
      }
    }
  }, { threshold: [0, ARCHIVE_MEDIA_VISIBILITY_THRESHOLD] });
} else {
  bindArchiveMediaFallback();
}

function observeArchiveMedia(media) {
  if (!media || (media.tagName !== "VIDEO" && media.tagName !== "AUDIO")) return;
  if (observedArchiveMedia.has(media)) return;
  observedArchiveMedia.add(media);
  if (archiveMediaObserver) {
    archiveMediaObserver.observe(media);
  } else {
    scheduleArchiveMediaVisibilityCheck();
  }
}

function clearArchiveMediaObservers(container) {
  for (const media of observedArchiveMedia) {
    if (!container || container.contains(media)) {
      if (archiveMediaObserver) archiveMediaObserver.unobserve(media);
      observedArchiveMedia.delete(media);
    }
  }
}

document.addEventListener("visibilitychange", () => {
  if (document.hidden || document.visibilityState !== "visible") pauseAllArchiveMedia();
});
window.addEventListener("pagehide", pauseAllArchiveMedia);

window.handleImgError = function(img) {
  const retryCount = parseInt(img.dataset.retry || "0", 10);
  if (retryCount < 3) {
    img.dataset.retry = String(retryCount + 1);
    const rawUrl = img.dataset.src || img.src;
    setTimeout(() => {
      const base = rawUrl.split("?")[0];
      img.src = base + "?_retry=" + Date.now();
    }, 250 * (retryCount + 1));
  } else {
    // 若本地媒体重试失败，尝试回退到官方 CDN 原始链接
    const origUrl = img.dataset.origSrc;
    if (origUrl && img.src !== origUrl) {
      img.dataset.retry = "99";
      img.src = origUrl;
      return;
    }
    img.classList.add("img-broken");
    if (!img.nextElementSibling || !img.nextElementSibling.classList.contains("pc-broken-fallback")) {
      const fb = document.createElement("div");
      fb.className = "pc-broken-fallback";
      fb.innerHTML = '<span style="font-size:26px;opacity:0.5;">🖼️</span>';
      img.parentNode.insertBefore(fb, img.nextSibling);
    }
  }
};

let _refreshingPromise = null;

async function probeCurrentAuth() {
  const response = await fetch("/api/auth/me", { cache: "no-store" });
  return response.json();
}

async function silentRefreshToken() {
  if (!_refreshingPromise) {
    _refreshingPromise = (async () => {
      try {
        const attempt = async () => {
          const me = await probeCurrentAuth();
          if (me.user) return true; // another tab may already have refreshed
          if (!me.refresh_available) return false;
          const resp = await fetch("/api/auth/refresh", {
            method: "POST", cache: "no-store",
          });
          if (resp.ok) return true;
          const after = await probeCurrentAuth();
          return !!after.user;
        };
        return navigator.locks?.request
          ? await navigator.locks.request("sakamichi-auth-refresh", attempt)
          : await attempt();
      } catch (_) {
        return false;
      } finally {
        _refreshingPromise = null;
      }
    })();
  }
  return _refreshingPromise;
}

async function establishApiTokenSession(rawToken) {
  try {
    const resp = await fetch("/api/auth/token-session", {
      method: "POST",
      headers: { "X-Auth-Token": rawToken },
      cache: "no-store",
    });
    const data = await resp.json();
    return !!(resp.ok && data && data.ok);
  } catch (_) {
    return false;
  }
}

async function api(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  const resp = await fetch(path, {
    method: options.method || "GET",
    headers: headers,
    body: options.body,
    cache: "no-store",
    signal: options.signal,
  });

  if (resp.status === 401 && !options._retried && path !== "/api/auth/refresh" && path !== "/api/auth/login") {
    const refreshed = await silentRefreshToken();
    if (refreshed) {
      return api(path, Object.assign({}, options, { _retried: true }));
    }
  }

  let data = null;
  try { data = await resp.json(); } catch (_) {}
  if (!resp.ok) {
    const err = (data && data.errors && data.errors.join("；")) || ("HTTP " + resp.status);
    if (resp.status === 401 && err.includes("未授权")) {
      const supplied = prompt("需要访问令牌（.env 的 WEB_ADMIN_TOKEN）：");
      if (supplied && await establishApiTokenSession(supplied.trim())) {
        return api(path, Object.assign({}, options, { _retried: true }));
      }
    }
    if (resp.status === 401 && err.includes("未登录")) {
      window.location.href = "/login?next=" + encodeURIComponent(window.location.pathname + window.location.search);
    }
    throw new Error(err);
  }
  return data;
}

function normalizedQuery(value) { return String(value || "").trim().slice(0, 100); }
function syncMessageMonthNavigation() {
  const monthNav = $("monthNavGroup");
  if (!monthNav) return;
  const locked = curMode === "msg" && Boolean(searchQuery);
  // 保持顶部月份控件占位，搜索态只禁用交互，避免页面跳动。
  monthNav.hidden = false;
  monthNav.setAttribute("aria-disabled", String(locked));
  const prev = $("prevMonth");
  const next = $("nextMonth");
  const select = $("monthSelect");
  if (select) select.disabled = locked;
  if (locked) {
    if (prev) prev.disabled = true;
    if (next) next.disabled = true;
    return;
  }
  const monthIndex = currentMessageMonthIndex();
  if (prev) prev.disabled = monthIndex < 0 || monthIndex >= months.length - 1;
  if (next) next.disabled = monthIndex < 0 || monthIndex <= 0;
}
function syncSearchInput() {
  $("searchBox").value = searchQuery;
  $("searchClear").hidden = !searchQuery;
  // 搜索结果跨越全部月份，时间线月份控件保留布局但不允许切换。
  // 日历仍然独立显示搜索命中的日期，并允许用户跨月浏览。
  syncMessageMonthNavigation();
}
function messageOrderLabel() {
  return messageOrder === "asc" ? "从早到晚" : "最新优先";
}
function loadMoreLabel() {
  return messageOrder === "asc" ? "加载后续消息 ↓" : "加载更早消息 ↓";
}
function syncMessageOrderControls() {
  document.querySelectorAll("#messageOrderToggle [data-order]").forEach((button) => {
    const active = button.dataset.order === messageOrder;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
}
function setMessageOrder(order, { persist = true, reload = true } = {}) {
  const next = order === "asc" ? "asc" : MESSAGE_ORDER_DEFAULT;
  const changed = next !== messageOrder;
  messageOrder = next;
  if (persist) {
    archiveStorageSet("localStorage", "archive_message_order", messageOrder);
  }
  syncMessageOrderControls();
  if (!changed || !reload || curMode !== "msg") {
    if (reload && curMode === "msg" && !curBlogGroup) syncHash();
    return;
  }
  if (searchQuery) {
    startSearch(searchQuery);
  } else if (curYM) {
    selectMonth(curYM.year, curYM.month);
  }
}

function resetContent() {
  contentVersion++;
  if (contentAbort) contentAbort.abort();
  if (dayJumpAbort) dayJumpAbort.abort();
  if (favoriteTimelineAbort) favoriteTimelineAbort.abort();
  favoriteTimelineAbort = null;
  favoriteTimelineSyncState = "idle";
  favoriteTimelineSyncAnchor = null;
  favoriteTimelineSyncTargetId = "";
  dayJumpAbort = null;
  contentAbort = null;
  pageLoading = false;
  page = 1; totalPages = 1; images = []; lastDay = "";
  loadedMessagePages = new Set();
  clearArchiveMediaObservers($("timeline"));
  $("timeline").innerHTML = "";
  $("emptyHint").hidden = true;
  $("loadMore").hidden = true;
  $("loadMore").disabled = false;
  $("loadMore").textContent = loadMoreLabel();
  return contentVersion;
}
function highlightQuery(str, query) {
  if (!str) return "";
  if (!query) return esc(str);
  const terms = query.split(/\s+/).filter(Boolean);
  if (!terms.length) return esc(str);
  let safe = esc(str);
  terms.forEach(t => {
    try {
      const re = new RegExp("(" + escRegex(t) + ")", "gi");
      safe = safe.replace(re, '<mark class="search-highlight">$1</mark>');
    } catch(e){}
  });
  return safe;
}

function formatMessageText(str, query) {
  if (!str) return "";
  // 直接移除订阅者占位符 %%%，恢复自然流畅的原文排版
  const cleaned = str.replace(/%%%/g, "");
  return highlightQuery(cleaned, query);
}

function formatCardText(str, maxLen = 160) {
  if (!str) return "";
  let s = str.replace(/%%%/g, "")
             .replace(/\[(?:opt|img|image|video|voice|media|emoji)[^\]]*\]/gi, "")
             .replace(/<[^>]+>/g, "")
             .replace(/[ \t]+/g, " ");
  // 压缩连续换行与多余空行
  s = s.replace(/\n\s*\n+/g, "\n").trim();
  if (s.length > maxLen) s = s.slice(0, maxLen).trim() + "...";
  return esc(s);
}

function escRegex(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function initInfiniteScroll() {
  window.addEventListener("scroll", () => {
    if (curMode !== "msg") return;
    if (favoriteTimelineSyncState !== "idle") return;
    if (pageLoading || page >= totalPages) return;
    const scrollBottom = window.innerHeight + window.scrollY;
    const docHeight = document.documentElement.scrollHeight;
    if (docHeight - scrollBottom < 350) {
      page++;
      loadPage();
    }
  }, { passive: true });
}


function setPageLoading(loading) {
  pageLoading = loading;
  const button = $("loadMore");
  if (favoriteTimelineSyncState === "syncing") {
    button.disabled = true;
    button.textContent = "同步收藏筛选…";
    return;
  }
  if (favoriteTimelineSyncState === "error") {
    button.disabled = false;
    button.hidden = false;
    button.textContent = "同步失败，点击重试";
    return;
  }
  button.disabled = loading;
  button.textContent = loading ? "加载中…" : loadMoreLabel();
}

function setFavoriteTimelineSyncState(state) {
  favoriteTimelineSyncState = state;
  const button = $("loadMore");
  if (state === "syncing") {
    button.hidden = false;
    button.disabled = true;
    button.textContent = "同步收藏筛选…";
  } else if (state === "error") {
    button.hidden = false;
    button.disabled = false;
    button.textContent = "同步失败，点击重试";
  } else {
    button.disabled = pageLoading;
    button.textContent = pageLoading ? "加载中…" : loadMoreLabel();
    button.hidden = page >= totalPages;
  }
}


// ── JST 时间 ─────────────────────────────────────
function toJst(utc) {
  if (!utc) return new Date();
  if (utc instanceof Date) return new Date(utc.getTime() + 9 * 3600 * 1000);
  const s = String(utc).trim();
  let iso = s.replace(" ", "T");
  if (!iso.endsWith("Z") && !iso.includes("+") && !iso.includes("-", 10)) {
    iso += "Z";
  }
  const d = new Date(iso);
  if (isNaN(d.getTime())) return new Date();
  return new Date(d.getTime() + 9 * 3600 * 1000);
}
function fmtDay(utc) {
  const d = toJst(utc);
  const w = "日一二三四五六"[d.getUTCDay()];
  return d.getUTCFullYear() + "/" + (d.getUTCMonth() + 1) + "/" + d.getUTCDate() + "（" + w + "）";
}
function fmtTime(utc) {
  const d = toJst(utc);
  return String(d.getUTCHours()).padStart(2, "0") + ":" +
         String(d.getUTCMinutes()).padStart(2, "0") + ":" +
         String(d.getUTCSeconds()).padStart(2, "0");
}
function fmtUploadTime(uploadUtc, pubUtc) {
  const uD = toJst(uploadUtc);
  const pD = toJst(pubUtc);
  const isSameDay = uD.getUTCFullYear() === pD.getUTCFullYear() &&
                    uD.getUTCMonth() === pD.getUTCMonth() &&
                    uD.getUTCDate() === pD.getUTCDate();
  const timeStr = String(uD.getUTCHours()).padStart(2, "0") + ":" +
                  String(uD.getUTCMinutes()).padStart(2, "0") + ":" +
                  String(uD.getUTCSeconds()).padStart(2, "0");
  if (isSameDay) {
    return timeStr;
  }
  const dateStr = (uD.getUTCMonth() + 1) + "/" + uD.getUTCDate();
  return dateStr + " " + timeStr;
}
function fmtDelayDuration(sec) {
  if (sec < 0) return "0秒";
  if (sec < 60) return sec + "秒";
  const mins = Math.floor(sec / 60);
  if (mins < 60) {
    const s = sec % 60;
    return mins + "分" + (s > 0 ? s + "秒" : "");
  }
  const hrs = Math.floor(mins / 60);
  const remM = mins % 60;
  if (hrs < 24) {
    return hrs + "小时" + (remM > 0 ? remM + "分" : "");
  }
  const days = Math.floor(hrs / 24);
  const remH = hrs % 24;
  return days + "天" + (remH > 0 ? remH + "小时" : "");
}
function fmtCopyTime(utc) {
  const d = toJst(utc);
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, "0");
  const day = String(d.getUTCDate()).padStart(2, "0");
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  const ss = String(d.getUTCSeconds()).padStart(2, "0");
  return y + "/" + m + "/" + day + " " + hh + ":" + mm + ":" + ss;
}

function fmtDateKey(utc) {
  const d = toJst(utc);
  return d.getUTCFullYear() + "-" + String(d.getUTCMonth() + 1).padStart(2, "0") +
         "-" + String(d.getUTCDate()).padStart(2, "0");
}

function inferMemberGroup(m) {
  if (!m) return "";
  const grp = ((typeof m === "object" ? m.group : "") || "").toLowerCase();
  if (grp.includes("nogi")) return "nogizaka";
  if (grp.includes("sakura")) return "sakurazaka";
  if (grp.includes("yodel")) return "yodel";
  if (grp.includes("hinata")) return "hinatazaka";

  const nm = ((typeof m === "object" ? (m.name || m.display || "") : m) || "").replace(/[\s_　]/g, "");
  if (/^(マネダコ|松田好|丹生|yodel)/i.test(nm)) return "yodel";
  if (/^(冨里|賀喜|一ノ瀬|井上和|川崎|川﨑|五百城|中西|池田|奥田|菅原|小川|秋元|生田|生驹|伊藤|岩本|梅澤|遠藤さ|久保|齋藤飛|阪口|佐藤楓|柴田|白石|新内|鈴木|高山|田村真|筒井|西野|桥本|橋本|樋口|星野|松村|向井葉|山下美|弓木|与田|川端|小津|松尾美|黒見)/.test(nm)) return "nogizaka";
  if (/^(石森|小池|小林|田村保|森田|藤吉|山崎|山﨑|谷口|中川|山田|浅井|的野|上村莉|齋藤冬|菅井|土生|守屋|渡邉理|渡辺梨|井上梨|遠藤光|遠藤理|大園|大沼|幸阪|武元|増本|松田里|村井|村山|山下瞳|小島|向井|櫻坂|桜坂)/.test(nm)) return "sakurazaka";
  if (/^(金村|大野|佐藤|片山|坂井|下田|山下葉|大田|正源司|藤嶌|渡辺|小坂|加藤|齐藤|齊藤|佐佐木|佐々木|東村|河田|濱岸|富田|高本|高瀬|上村ひ|高橋|髙橋|森本|山口|平尾|平岡|竹内|岸|小西|清水|宮地|石塚|海邉|森平|矢田|松尾桜|新参者)/.test(nm)) return "hinatazaka";
  return "";
}

function getCurGroup() {
  const mObj = members.find(x => x.name === curMember);
  return inferMemberGroup(mObj || curMember);
}

// ── 日历 ─────────────────────────────────────────
function ensureCalendarMonth() {
  if (calYM) return;
  const now = toJst(new Date());
  calYM = { year: now.getUTCFullYear(), month: now.getUTCMonth() + 1 };
}

async function loadCalendar() {
  if (curMode === "blog") {
    return loadBlogCalendar();
  }
  if (curMode !== "msg" || !curMember) return;
  const version = ++calendarVersion;
  if (calendarAbort) calendarAbort.abort();
  calendarAbort = new AbortController();

  const calCacheKey = `${curMember}:${curType}:${isFavFilter ? 1 : 0}:${searchQuery || ""}`;
  if (msgCalendarCache.has(calCacheKey)) {
    dayCounts = msgCalendarCache.get(calCacheKey) || {};
    if (searchQuery) syncSearchCalendarMonth();
    renderCalendar();
  }

  try {
    let calUrl = "/api/archive/calendar?member=" + encodeURIComponent(curMember) + "&type=" + curType;
    if (isFavFilter) calUrl += "&favorite=1";
    if (searchQuery) calUrl += "&q=" + encodeURIComponent(searchQuery);
    const data = await api(calUrl, { signal: calendarAbort.signal });
    if (version !== calendarVersion) return;
    dayCounts = data.ok ? data.days : {};
    msgCalendarCache.set(calCacheKey, dayCounts);
  } catch (e) {
    if (e.name === "AbortError" || version !== calendarVersion) return;
    if (!msgCalendarCache.has(calCacheKey)) {
      dayCounts = {};
    }
  }
  if (version !== calendarVersion) return;
  if (searchQuery) syncSearchCalendarMonth();
  renderCalendar();
}

function hasCalendarMatchesInMonth(year, month) {
  const prefix = year + "-" + String(month).padStart(2, "0") + "-";
  return Object.keys(dayCounts).some((key) => key.startsWith(prefix) && Number(dayCounts[key]) > 0);
}

function syncSearchCalendarMonth() {
  if ((curMode !== "msg" && curMode !== "blog") || !searchQuery || !dayCounts || !Object.keys(dayCounts).length) return;
  ensureCalendarMonth();
  if (hasCalendarMatchesInMonth(calYM.year, calYM.month)) return;
  const latest = Object.keys(dayCounts)
    .filter((key) => Number(dayCounts[key]) > 0)
    .sort()
    .pop();
  if (!latest) return;
  const [year, month] = latest.split("-").map(Number);
  calYM = { year, month };
}

async function loadBlogCalendar() {
  if (curMode !== "blog" || !curBlogGroup) return;
  const version = ++calendarVersion;
  if (calendarAbort) calendarAbort.abort();
  calendarAbort = new AbortController();

  const cacheKey = `${curBlogGroup}:${curBlogAuthor || ""}:${searchQuery || ""}`;
  if (blogCalendarCache.has(cacheKey)) {
    dayCounts = blogCalendarCache.get(cacheKey) || {};
    blogCalendarError = "";
    calendarLoading = false;
    if (searchQuery) {
      syncSearchCalendarMonth();
    } else if (!curBlogDate && (!calYM || Object.keys(dayCounts).length > 0)) {
      const keys = Object.keys(dayCounts).sort();
      if (keys.length > 0) {
        const latest = keys[keys.length - 1];
        const [y, m] = latest.split("-").map(Number);
        calYM = { year: y, month: m };
      }
    }
    renderCalendar();
  }

  if (!blogCalendarCache.has(cacheKey)) {
    calendarLoading = true;
    renderCalendar();
  }
  try {
    let url = "/api/archive/blog_calendar?group=" + encodeURIComponent(curBlogGroup) +
              "&author=" + encodeURIComponent(curBlogAuthor || "");
    if (searchQuery) url += "&q=" + encodeURIComponent(searchQuery);
    const data = await api(url, { signal: calendarAbort.signal });
    if (version !== calendarVersion) return;
    if (!data.ok || typeof data.days !== "object") throw new Error("博客日历接口返回无效数据");
    blogCalendarError = "";
    calendarLoading = false;
    dayCounts = data.days || {};
    blogCalendarCache.set(cacheKey, dayCounts);
  } catch (e) {
    if (e.name === "AbortError" || version !== calendarVersion) return;
    if (!blogCalendarCache.has(cacheKey)) {
      dayCounts = {};
      blogCalendarError = "日历暂时不可用，请稍后重试";
    }
    calendarLoading = false;
  }
  if (version !== calendarVersion) return;
  
  if (searchQuery) {
    syncSearchCalendarMonth();
  } else if (!curBlogDate && (!calYM || Object.keys(dayCounts).length > 0)) {
    const keys = Object.keys(dayCounts).sort();
    if (keys.length > 0) {
      const latest = keys[keys.length - 1];
      const [y, m] = latest.split("-").map(Number);
      calYM = { year: y, month: m };
    }
  }
  renderCalendar();
}

function renderCalendar() {
  // 即使接口暂时失败或分组暂无数据，也显示一个可用的空日历，避免只剩标题占位符。
  ensureCalendarMonth();
  const { year, month } = calYM;
  $("calTitle").textContent = year + " 年 " + month + " 月";
  const grid = $("calGrid");
  grid.innerHTML = "";
  const entryNoun = curMode === "blog" ? "篇博客" : (searchQuery ? "条匹配消息" : "条消息");
  for (const w of ["日", "一", "二", "三", "四", "五", "六"]) {
    const h = document.createElement("div");
    h.className = "cal-dow";
    h.textContent = w;
    grid.appendChild(h);
  }
  const firstDow = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  const daysInMonth = new Date(Date.UTC(year, month, 0)).getUTCDate();
  for (let i = 0; i < firstDow; i++) grid.appendChild(document.createElement("div"));
  let monthTotal = 0;
  for (let d = 1; d <= daysInMonth; d++) {
    const key = year + "-" + String(month).padStart(2, "0") + "-" + String(d).padStart(2, "0");
    const n = dayCounts[key] || 0;
    monthTotal += n;
    const cell = document.createElement(n > 0 ? "button" : "div");
    cell.setAttribute("role", "gridcell");
    let cls = "cal-day" + (n > 0 ? " has" : "") +
      (n >= 6 ? " h3" : n >= 3 ? " h2" : n >= 1 ? " h1" : "");
    if (curMode === "blog" && curBlogDate === key) {
      cls += " active-day";
    }
    cell.className = cls;
    cell.textContent = d;
    if (n > 0) {
      cell.type = "button";
      cell.title = key + " · " + n + " " + entryNoun;
      cell.setAttribute("aria-label", key + "，共 " + n + " " + entryNoun + "，跳转到当天");
      cell.setAttribute("aria-pressed", String(curMode === "blog" && curBlogDate === key));
      const count = document.createElement("span");
      count.className = "n";
      count.textContent = n;
      cell.appendChild(count);
      cell.addEventListener("click", () => jumpToDay(key));
    }
    grid.appendChild(cell);
  }
  $("calFoot").textContent = (curMode === "blog" && blogCalendarError)
    ? blogCalendarError
    : (calendarLoading
      ? "正在同步本月博客日历…"
      : (monthTotal > 0
        ? "本月 " + monthTotal + " " + entryNoun + " · 点日期跳转"
        : (curMode === "blog" ? (searchQuery ? "本月无匹配博客" : "本月无博客") : (searchQuery ? "本月无匹配消息" : "本月无消息"))));
}

$("calPrev").addEventListener("click", () => {
  ensureCalendarMonth();
  calYM = calYM.month === 1 ? { year: calYM.year - 1, month: 12 }
                            : { year: calYM.year, month: calYM.month - 1 };
  renderCalendar();
});
$("calNext").addEventListener("click", () => {
  ensureCalendarMonth();
  calYM = calYM.month === 12 ? { year: calYM.year + 1, month: 1 }
                             : { year: calYM.year, month: calYM.month + 1 };
  renderCalendar();
});

function hasDaySeparator(dateKey) {
  return Boolean(document.querySelector('.day-sep[data-date="' + dateKey + '"]'));
}

function sameMessageMonth(year, month) {
  return curMode === "msg" && curYM && curYM.year === year && curYM.month === month;
}

function estimateMessagePageForDay(dateKey) {
  // 日历接口已经按当前成员、类型、收藏和搜索条件给出精确的日计数。
  // 消息接口按发布时间排序，因此可以用目标日期之前的消息数估算页码，
  // 再由实际返回结果校正边界（异常时间戳/同秒排序不会影响最终命中）。
  let offset = 0;
  const monthPrefix = !searchQuery && curYM
    ? curYM.year + "-" + String(curYM.month).padStart(2, "0") + "-"
    : "";
  for (const [day, rawCount] of Object.entries(dayCounts || {})) {
    if (monthPrefix && !day.startsWith(monthPrefix)) continue;
    if (messageOrder === "desc" ? day > dateKey : day < dateKey) {
      const count = Number(rawCount);
      if (Number.isFinite(count) && count > 0) offset += count;
    }
  }
  return Math.max(1, Math.floor(offset / MESSAGE_PAGE_SIZE) + 1);
}

function waitForMessagePageIdle(jumpVersion) {
  if (favoriteTimelineSyncState !== "idle") return Promise.resolve(false);
  if (!pageLoading) return Promise.resolve(true);
  return new Promise((resolve) => {
    const check = () => {
      if (jumpVersion !== dayJumpVersion || favoriteTimelineSyncState !== "idle" || !pageLoading) {
        resolve(jumpVersion === dayJumpVersion && favoriteTimelineSyncState === "idle");
        return;
      }
      window.setTimeout(check, 16);
    };
    check();
  });
}

function messagePageRange(startPage, endPage) {
  const pages = [];
  for (let p = startPage; p <= endPage; p++) {
    if (!loadedMessagePages.has(p)) pages.push(p);
  }
  return pages;
}

async function loadMessagePageBatchForDay(pageNumbers, jumpVersion, expectedContentVersion) {
  if (favoriteTimelineSyncState !== "idle") return false;
  const pagesToLoad = [...new Set(pageNumbers)].filter((p) => p >= 1 && !loadedMessagePages.has(p));
  if (!pagesToLoad.length) return true;
  if (!(await waitForMessagePageIdle(jumpVersion))) return false;
  if (jumpVersion !== dayJumpVersion || expectedContentVersion !== contentVersion) return false;

  const version = contentVersion;
  const controller = new AbortController();
  dayJumpAbort = controller;
  contentAbort = controller;
  setPageLoading(true);
  try {
    const results = await Promise.all(pagesToLoad.map(async (pageNumber) => {
      const data = await api(buildMessageUrl(pageNumber), { signal: controller.signal });
      return { pageNumber, data };
    }));
    if (version !== contentVersion || jumpVersion !== dayJumpVersion) return false;
    if (results.some(({ data }) => !data || !data.ok)) {
      const failed = results.find(({ data }) => !data || !data.ok);
      const errors = failed && failed.data && failed.data.errors;
      showEmpty("加载失败：" + (errors || ["消息接口返回无效数据"]).join("；"));
      return false;
    }

    // 按页码写入，保证消息顺序与逐页加载一致；每页使用 fragment，避免
    // 50 个卡片逐个 append 导致浏览器反复布局。
    results.sort((a, b) => a.pageNumber - b.pageNumber);
    for (const { pageNumber, data } of results) {
      if (version !== contentVersion || jumpVersion !== dayJumpVersion) return false;
      const responseTotalPages = Number(data.total_pages) || totalPages;
      totalPages = responseTotalPages;
      // 估算页码可能因异常时间戳略微偏大；接口返回越界页时不要把
      // 当前页推进到不存在的页，保持“加载更多”仍可重试的状态。
      if (pageNumber > responseTotalPages) continue;
      updateMessageStats(data);
      renderMessageBatch(data.messages || []);
      loadedMessagePages.add(pageNumber);
      page = Math.max(page, pageNumber);
    }
    $("loadMore").hidden = page >= totalPages;
    return true;
  } catch (e) {
    if (e.name !== "AbortError" && version === contentVersion) {
      showEmpty("加载失败：" + e.message);
    }
    return false;
  } finally {
    if (dayJumpAbort === controller) dayJumpAbort = null;
    if (version === contentVersion) setPageLoading(false);
  }
}

async function loadNextMessagePageForDay(dateKey, jumpVersion, expectedContentVersion) {
  if (favoriteTimelineSyncState !== "idle") {
    return { found: false, complete: false, cancelled: true };
  }
  if (hasDaySeparator(dateKey)) return { found: true, complete: page >= totalPages };
  if (!(await waitForMessagePageIdle(jumpVersion))) {
    return { found: false, complete: false, cancelled: true };
  }

  const estimatedPage = Math.max(page + 1, estimateMessagePageForDay(dateKey));
  let nextPage = page + 1;
  while (
    jumpVersion === dayJumpVersion &&
    expectedContentVersion === contentVersion &&
    !hasDaySeparator(dateKey) &&
    nextPage <= Math.max(totalPages, estimatedPage)
  ) {
    const batchEnd = Math.min(
      Math.max(totalPages, estimatedPage),
      Math.max(nextPage, Math.min(estimatedPage, nextPage + DAY_JUMP_BATCH_SIZE - 1)),
    );
    const batchPages = messagePageRange(nextPage, batchEnd);
    const loaded = await loadMessagePageBatchForDay(batchPages, jumpVersion, expectedContentVersion);
    if (jumpVersion !== dayJumpVersion || expectedContentVersion !== contentVersion) {
      return { found: false, complete: false, cancelled: true };
    }
    if (!loaded) {
      return { found: false, complete: false, failed: true };
    }
    if (hasDaySeparator(dateKey)) return { found: true, complete: page >= totalPages };
    nextPage = batchEnd + 1;
  }
  return { found: hasDaySeparator(dateKey), complete: page >= totalPages };
}

function scrollToDay(dateKey, jumpVersion, expectedContentVersion) {
  // ── 滚动定位 + 短时布局校正 ──
  // 图片是 lazy 的，加载时会撑高 DOM 把目标位置往下推。只在时间线尺寸
  // 实际变化时校正，替代固定的多次 setTimeout，避免无变化时重复强制布局。
  let cancelled = false;
  let observer = null;
  let correctionFrame = 0;
  let lastTop = null;
  const cancel = () => { cancelled = true; };
  const valid = () => !cancelled && jumpVersion === dayJumpVersion && expectedContentVersion === contentVersion;
  window.addEventListener("wheel", cancel, { once: true, passive: true });
  window.addEventListener("touchstart", cancel, { once: true, passive: true });
  window.addEventListener("pointerdown", cancel, { once: true, passive: true });
  window.addEventListener("keydown", cancel, { once: true, passive: true });

  const pin = () => {
    if (!valid()) return false;
    const sep = document.querySelector('.day-sep[data-date="' + dateKey + '"]');
    if (!sep) return false;
    const top = sep.getBoundingClientRect().top;
    if (lastTop !== null && Math.abs(top - lastTop) < 2) return true;
    lastTop = top;
    sep.scrollIntoView({ block: "start", behavior: "instant" });
    return true;
  };

  pin();
  if (typeof ResizeObserver === "function") {
    const timeline = $("timeline");
    if (timeline) {
      observer = new ResizeObserver(() => {
        if (!valid() || correctionFrame) return;
        correctionFrame = requestAnimationFrame(() => {
          correctionFrame = 0;
          pin();
        });
      });
      observer.observe(timeline);
    }
  }
  requestAnimationFrame(pin);
  setTimeout(() => {
    if (observer) observer.disconnect();
    if (correctionFrame) cancelAnimationFrame(correctionFrame);
    const sep = document.querySelector('.day-sep[data-date="' + dateKey + '"]');
    if (pin() && sep && valid()) {
      sep.classList.add("flash");
      setTimeout(() => sep.classList.remove("flash"), 1800);
    }
  }, 1400);

  // 清理监听器（最多保留 2 秒）
  setTimeout(() => {
    window.removeEventListener("wheel", cancel);
    window.removeEventListener("touchstart", cancel);
    window.removeEventListener("pointerdown", cancel);
    window.removeEventListener("keydown", cancel);
  }, 2000);
}

async function jumpToDay(dateKey) {
  if (curMode === "msg" && favoriteTimelineSyncState !== "idle") {
    if (favoriteTimelineSyncState === "error") {
      showToast("收藏筛选同步失败，请点击“加载更多”重试", "error");
    }
    return;
  }
  const jumpVersion = ++dayJumpVersion;
  // 连续点击不同日期时取消仍在网络中的旧批次，避免旧批次回包被丢弃
  // 后，新批次又重复请求相同页面。
  if (dayJumpAbort) dayJumpAbort.abort();
  const [y, m] = dateKey.split("-").map(Number);
  const keepMessageSearch = curMode === "msg" && Boolean(searchQuery);
  const keepBlogSearch = curMode === "blog" && Boolean(searchQuery);
  if (!keepMessageSearch && !keepBlogSearch) searchQuery = "";
  syncSearchInput();

  if (curMode === "blog") {
    // 博客模式下的日期跳转：重置页码为 1，切换/锁定指定日期（搜索模式下保留关键词）
    page = 1;
    curBlogDate = (curBlogDate === dateKey) ? "" : dateKey;
    renderCalendar();
    await loadBlogPage(1);

    // 平滑滚动至博客列表顶部
    const targetSection = $("blogCards").parentElement || $("blogCards");
    targetSection.scrollIntoView({ block: "start", behavior: "smooth" });
    return;
  }

  const sameMonth = sameMessageMonth(y, m);
  if (!sameMonth) await selectMonth(y, m);
  if (jumpVersion !== dayJumpVersion) return;
  const jumpContentVersion = contentVersion;

  // 当前月份已经渲染目标日期时，只做定位，不重新请求第一页。
  const jumpResult = await loadNextMessagePageForDay(dateKey, jumpVersion, jumpContentVersion);
  if (jumpVersion !== dayJumpVersion || jumpContentVersion !== contentVersion) return;
  $("loadMore").hidden = jumpResult.complete;
  // 兜底：当前类型筛选下该日期没有消息 → 自动切回「全部」重载
  if (!jumpResult.found && jumpResult.complete && curType && !keepMessageSearch) {
    curType = "";
    $("typeChips").querySelectorAll(".chip").forEach((c, i) =>
      c.classList.toggle("active", TYPES[i][0] === ""));
    loadCalendar();
    await selectMonth(y, m);
    if (jumpVersion !== dayJumpVersion) return;
    const fallbackContentVersion = contentVersion;
    const fallbackResult = await loadNextMessagePageForDay(dateKey, jumpVersion, fallbackContentVersion);
    if (jumpVersion !== dayJumpVersion || fallbackContentVersion !== contentVersion) return;
    $("loadMore").hidden = fallbackResult.complete;
  }
  if (hasDaySeparator(dateKey)) scrollToDay(dateKey, jumpVersion, contentVersion);
}

// ── 模式切换与记忆 ─────────────────────────────────────
function getDefaultNogiMember() {
  if (!members || !members.length) return "冨里奈央";
  const nogi = members.find(m => inferMemberGroup(m) === "nogizaka");
  return nogi ? nogi.name : members[0].name;
}

function setHtmlViewClass(mode) {
  const root = document.documentElement;
  root.classList.remove("view-home", "view-msg", "view-blog", "view-letter", "view-gallery");
  if (mode) root.classList.add("view-" + mode);
  updateArchiveDocumentTitle(mode);
}

function syncNavTabs(activeTabName) {
  const tabs = {
    home: $("tabHome"),
    msg: $("tabMsg"),
    blog: $("tabBlog"),
    gallery: $("tabGallery"),
    letter: $("tabLetter")
  };
  Object.entries(tabs).forEach(([k, el]) => {
    if (el) el.classList.toggle("active", k === activeTabName);
  });
}

let _membersLoadPromise = null;
function ensureMembersLoaded(skipSelect = true) {
  if (members && members.length) return Promise.resolve();
  if (!_membersLoadPromise) {
    _membersLoadPromise = loadMembers(skipSelect).finally(() => {
      _membersLoadPromise = null;
    });
  }
  return _membersLoadPromise;
}

let _auxiliaryPreloadStarted = false;
function scheduleAuxiliaryPreload() {
  if (_auxiliaryPreloadStarted) return;
  _auxiliaryPreloadStarted = true;
  const run = () => {
    loadBlogGroupChips();
    loadGalleryMembers();
  };
  if (typeof requestIdleCallback === "function") {
    requestIdleCallback(run, { timeout: 3500 });
  } else {
    setTimeout(run, 1200);
  }
}

async function switchMainTab(mode, keepHash) {
  beginArchiveReadingRouteLoad();
  curMode = mode;
  setHtmlViewClass(mode);
  archiveStorageSet("localStorage", "archive_last_main_tab", mode);
  syncNavTabs(mode);
  if (mode !== "msg") {
    if ($("emptyHint")) $("emptyHint").hidden = true;
    if ($("loadMore")) $("loadMore").hidden = true;
  }

  if (mode === "home") {
    if (!keepHash) goHome();
  } else if (mode === "msg") {
    _enterMemberMode();
    if (!members.length) {
      await ensureMembersLoaded(true);
    }
    if (!keepHash) {
      let saved = null;
      saved = archiveStorageGet("localStorage", "archive_last_msg_member");
      const wanted = (saved && members.some(m => m.name === saved))
        ? saved
        : (curMember && members.some(m => m.name === curMember))
          ? curMember
          : getDefaultNogiMember();
      selectMember(wanted);
    }
  } else if (mode === "gallery") {
    if (!galleryMembers.length) {
      loadGalleryMembers();
    }
    let saved = null;
    saved = archiveStorageGet("localStorage", "archive_last_gallery_member");
    const activeList = galleryMembers.length ? galleryMembers : members;
    const wanted = (saved !== null && (saved === "" || activeList.some(m => m.name === saved || m.display === saved)))
      ? saved
      : (curGalleryMember || "");
    selectGalleryMember(wanted);
  } else if (mode === "blog") {
    if (!blogGroups.length) {
      loadBlogGroupChips();
    }
    let savedGroup = null;
    let savedAuthor = "";
    try {
      savedGroup = archiveStorageGet("localStorage", "archive_last_blog_group");
      savedAuthor = archiveStorageGet("localStorage", "archive_last_blog_author") || "";
    } catch (_) {}
    const gKey = (savedGroup && blogGroups.some(g => g.key === savedGroup)) ? savedGroup : (curBlogGroup || "nogizaka");
    selectBlogGroup(gKey, savedAuthor);
  } else if (mode === "letter") {
    if (!window._isArchiveAdmin) {
      switchMainTab("msg", keepHash);
      return;
    }
    if (!members.length) {
      await ensureMembersLoaded(true);
    }
    let saved = null;
    saved = archiveStorageGet("localStorage", "archive_last_letter_member");
    const wanted = (saved && members.some(m => m.name === saved))
      ? saved
      : (curLetterMember && members.some(m => m.name === curLetterMember))
        ? curLetterMember
        : getDefaultNogiMember();
    selectLetterMember(wanted);
  }
}

if ($("tabHome")) $("tabHome").addEventListener("click", () => goHome());
if ($("tabMsg")) {
  $("tabMsg").addEventListener("mouseenter", () => ensureMembersLoaded(true), { once: true });
  $("tabMsg").addEventListener("click", () => switchMainTab("msg"));
}
if ($("tabBlog")) {
  $("tabBlog").addEventListener("mouseenter", () => loadBlogGroupChips(), { once: true });
  $("tabBlog").addEventListener("click", () => switchMainTab("blog"));
}
if ($("tabGallery")) {
  $("tabGallery").addEventListener("mouseenter", () => loadGalleryMembers(), { once: true });
  $("tabGallery").addEventListener("click", () => switchMainTab("gallery"));
}
if ($("tabLetter")) $("tabLetter").addEventListener("click", () => switchMainTab("letter"));

// ── 数据加载 ─────────────────────────────────────
async function loadMembers(skipSelect = false) {
  const data = await api("/api/archive/members");
  if (!data.ok) { showEmpty("加载失败：" + (data.errors || []).join("；")); return; }
  members = data.members;
  monitorMembers = Array.isArray(data.monitor_members)
    ? data.monitor_members.filter((member) => member && member.name)
    : [];
  if (!members.length) {
    showEmpty("还没有任何归档。确认 config.json 的 archive.enabled 已开启，" +
              "新消息会自动归档；历史消息用 python tools/backfill_archive.py 回填。");
    return;
  }
  // 渲染成员 chips & popover
  renderMemberChips();
  renderMemberPopover("");
  
  // 闲时或按需异步预热相册成员与博客分组，避免开屏堵塞 HTTP 管道
  scheduleAuxiliaryPreload();

  // skipSelect=true 或非消息模式时只渲染 chips，不自动跳转
  if (skipSelect || curMode !== "msg") return;
  let saved = null;
  saved = archiveStorageGet("localStorage", "archive_last_msg_member");
  const wanted = (curMember && members.some(m => m.name === curMember))
    ? curMember
    : (saved && members.some(m => m.name === saved))
      ? saved
      : getDefaultNogiMember();
  await selectMember(wanted, true);
}

function renderMemberChips() {
  const box = $("memberChips");
  if (!box) return;
  box.innerHTML = "";
  for (const m of members) {
    const b = document.createElement("button");
    b.className = "chip";
    if (m.name === curMember && curMode === "msg") b.classList.add("active");
    b.dataset.key = m.name;
    const numStr = m.total >= 1000 ? (m.total / 1000).toFixed(1).replace(/\.0$/, '') + "k" : m.total;
    b.innerHTML = '<span class="chip-name">' + esc(m.display) + '</span>' +
                  '<span class="chip-num" title="' + (m.total || 0).toLocaleString() + ' 条消息">' + numStr + '</span>';
    b.addEventListener("click", () => {
      hideHome();
      selectMember(m.name);
    });
    box.appendChild(b);
  }
}

// 成员选择器、信件和相册共用坂道分组折叠状态。
// 默认全部展开；仅在当前标签页内记忆，避免一次折叠永久影响后续访问。
const POPOVER_GROUP_STATE_KEY = "archive_popover_collapsed_groups_v1";
const POPOVER_GROUP_KEYS = new Set(["nogizaka", "sakurazaka", "hinatazaka", "yodel", "other"]);

function loadCollapsedPopoverGroups() {
  try {
    const raw = archiveStorageGet("sessionStorage", POPOVER_GROUP_STATE_KEY);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return new Set();
    return new Set(parsed.filter(key => POPOVER_GROUP_KEYS.has(key)));
  } catch (_) {
    // 隐私模式、禁用存储或旧数据异常时回退到默认全部展开。
    return new Set();
  }
}

function persistCollapsedPopoverGroups() {
  try {
    archiveStorageSet("sessionStorage", POPOVER_GROUP_STATE_KEY, JSON.stringify([...collapsedPopoverGroups]));
  } catch (_) {
    // 存储不可用不影响当前页面内的折叠操作。
  }
}

const collapsedPopoverGroups = loadCollapsedPopoverGroups();

function updatePopoverExpandAllControl(scope, groupKeys) {
  const control = document.querySelector('.popover-expand-all[data-popover-scope="' + scope + '"]');
  if (!control) return;
  const canExpand = (groupKeys || []).some(key => collapsedPopoverGroups.has(key));
  control.hidden = !canExpand;
  control.setAttribute("aria-hidden", String(!canExpand));
}

function expandPopoverGroups(scope) {
  const groupKeys = {
    msg: ["nogizaka", "sakurazaka", "hinatazaka", "yodel", "other"],
    letter: ["nogizaka", "sakurazaka", "hinatazaka"],
    gallery: ["nogizaka", "sakurazaka", "hinatazaka"],
  }[scope] || [];
  let changed = false;
  groupKeys.forEach(key => {
    if (collapsedPopoverGroups.delete(key)) changed = true;
  });
  if (!changed) return;
  persistCollapsedPopoverGroups();

  if (scope === "msg") {
    renderMemberPopover($("memberSearchInput")?.value || "");
  } else if (scope === "letter") {
    renderLetterMemberPopover($("letterMemberSearchInput")?.value || "");
  } else if (scope === "gallery") {
    renderGalleryMemberPopover($("galleryMemberSearchInput")?.value || "");
  }
}
function createPopoverGroupHeader(group, count, onToggle, options = {}) {
  // 搜索期间只临时展开当前结果所属分组，不改写用户记忆的折叠状态。
  // 清空搜索后重新渲染即可恢复原来的展开/收起选择。
  const searchExpanded = Boolean(options.forceExpanded);
  const collapsed = !searchExpanded && collapsedPopoverGroups.has(group.key);
  const head = document.createElement("button");
  head.type = "button";
  head.className = "popover-group-header " + group.cls + (searchExpanded ? " search-expanded" : "");
  head.setAttribute("aria-expanded", String(!collapsed));
  head.setAttribute("aria-label", searchExpanded
    ? group.name + "，搜索结果已自动展开"
    : group.name + (collapsed ? "，展开成员" : "，收起成员"));
  if (searchExpanded) {
    head.title = "搜索时自动展开，清空搜索后恢复折叠状态";
  }
  head.innerHTML = '<span class="pgh-title">' + group.icon + ' ' + group.name + '</span>' +
                   '<span class="pgh-meta"><span class="pgh-cnt">' + count + ' 人</span>' +
                   '<span class="pgh-chevron" aria-hidden="true">▾</span></span>';
  head.addEventListener("click", (event) => {
    // 重绘会替换当前按钮节点；阻止旧节点继续冒泡到文档级“点击外部关闭”监听。
    event.stopPropagation();
    if (searchExpanded) return;
    if (collapsedPopoverGroups.has(group.key)) collapsedPopoverGroups.delete(group.key);
    else collapsedPopoverGroups.add(group.key);
    persistCollapsedPopoverGroups();
    onToggle();
  });
  return { head, collapsed };
}

function renderMemberPopover(filterKeyword = "") {
  const list = $("memberPopoverList");
  if (!list) return;
  list.setAttribute("role", "listbox");
  const searchInput = $("memberSearchInput");
  if (searchInput) searchInput.setAttribute("aria-label", "搜索成员");
  list.innerHTML = "";
  const kw = filterKeyword.toLowerCase().trim();
  const filtered = members.filter(m => !kw || m.display.toLowerCase().includes(kw) || m.name.toLowerCase().includes(kw));
  
  if ($("memberTotalBadge")) {
    $("memberTotalBadge").textContent = "共 " + members.length + " 人" + (kw ? " · 匹配 " + filtered.length + " 人" : "");
  }

  if (!filtered.length) {
    updatePopoverExpandAllControl("msg", []);
    const empty = document.createElement("div");
    empty.style.cssText = "text-align:center; padding:20px 0; color:var(--muted); font-size:12.5px;";
    empty.textContent = "未找到匹配成员";
    list.appendChild(empty);
    return;
  }

  // 按坂道与 yodel 分组（全量遍历，绝不遗漏任何成员）
  const groups = [
    { key: "nogizaka", name: "乃木坂46", icon: "💜", cls: "nogi" },
    { key: "sakurazaka", name: "樱坂46", icon: "🌸", cls: "sakura" },
    { key: "hinatazaka", name: "日向坂46", icon: "🩵", cls: "hinata" },
    { key: "yodel", name: "yodel", icon: "🐙", cls: "yodel" },
    { key: "other", name: "其他成员", icon: "👤", cls: "other" },
  ];

  const visibleGroupKeys = [];
  groups.forEach(g => {
    const grpMems = filtered.filter(m => {
      const gK = inferMemberGroup(m);
      return g.key === "other" ? (!gK || !["nogizaka", "sakurazaka", "hinatazaka", "yodel"].includes(gK)) : gK === g.key;
    });

    if (!grpMems.length) return;
    visibleGroupKeys.push(g.key);

    const groupHeader = createPopoverGroupHeader(g, grpMems.length, () => renderMemberPopover(filterKeyword), { forceExpanded: Boolean(kw) });
    list.appendChild(groupHeader.head);
    if (groupHeader.collapsed) return;

    grpMems.forEach(m => {
      let avatarText = (m.display || "").replace(/[\s_　]/g, "");
      if (avatarText.length > 2) avatarText = avatarText.slice(-2);
      if (!avatarText) avatarText = "💬";
      if (m.name.includes("マネダコ")) avatarText = "🐙";

      let avatarHTML = '';
      if (m.avatar) {
        avatarHTML = '<img class="mpi-avatar-img" src="' + esc(m.avatar) + '" loading="lazy" decoding="async" alt="" onerror="this.style.display=\'none\';if(this.nextElementSibling)this.nextElementSibling.style.display=\'inline-flex\';" /><span class="mpi-avatar ' + g.cls + '" style="display:none;">' + esc(avatarText) + '</span>';
      } else {
        avatarHTML = '<span class="mpi-avatar ' + g.cls + '">' + esc(avatarText) + '</span>';
      }

      const item = document.createElement("div");
      item.className = "member-popover-item " + g.cls + (m.name === curMember && curMode === "msg" ? " active" : "");
      item.setAttribute("role", "option");
      item.tabIndex = 0;
      item.setAttribute("aria-selected", String(m.name === curMember && curMode === "msg"));
      item.setAttribute("aria-label", (m.display || m.name) + "，" + (m.total || 0).toLocaleString() + " 条消息");
      item.innerHTML = '<div class="m-name-txt">' +
                       avatarHTML +
                       '<span class="mpi-name">' + esc(m.display) + '</span>' +
                       '</div>' +
                       '<span class="m-cnt">' + (m.total || 0).toLocaleString() + ' 条</span>';
      item.addEventListener("click", () => {
        closeMemberPopover();
        hideHome();
        selectMember(m.name);
      });
      item.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          item.click();
        } else if (event.key === "Escape") {
          closeMemberPopover();
        }
      });
      list.appendChild(item);
    });
  });
  updatePopoverExpandAllControl("msg", visibleGroupKeys);
}

function toggleMemberPopover() {
  const pop = $("memberPopover");
  const btn = $("btnMemberDropdown");
  if (!pop) return;
  const isOpen = pop.style.display !== "none";
  if (isOpen) {
    closeMemberPopover();
  } else {
    pop.style.display = "flex";
    if (btn) btn.classList.add("active");
    if ($("memberSearchInput")) {
      $("memberSearchInput").value = "";
      if ($("btnMemberSearchClear")) $("btnMemberSearchClear").style.display = "none";
      renderMemberPopover("");
      setTimeout(() => $("memberSearchInput").focus(), 50);
    }
  }
}

function closeMemberPopover() {
  const pop = $("memberPopover");
  const btn = $("btnMemberDropdown");
  if (pop) pop.style.display = "none";
  if (btn) btn.classList.remove("active");
}

async function loadBlogGroupChips() {
  try {
    const bg = await api("/api/archive/blog_groups");
    if (!bg.ok || !Array.isArray(bg.groups)) throw new Error("博客分组接口返回无效数据");
    blogGroupsError = "";
    if ($("blogGroupSegment")) $("blogGroupSegment").removeAttribute("title");
    blogGroups = bg.groups;
    blogGroups.forEach(g => {
      const numStr = g.total >= 1000 ? (g.total / 1000).toFixed(1).replace(/\.0$/, '') + "k" : g.total;
      if (g.key === "nogizaka" && $("bgNogiBadge")) $("bgNogiBadge").textContent = "(" + numStr + ")";
      if (g.key === "sakurazaka" && $("bgSakuraBadge")) $("bgSakuraBadge").textContent = "(" + numStr + ")";
      if (g.key === "hinatazaka" && $("bgHinataBadge")) $("bgHinataBadge").textContent = "(" + numStr + ")";
    });
    syncChipHighlight();
  } catch(e) {
    // 分组接口失败不能让导航失去作用；保留固定分组并给出可见提示。
    blogGroupsError = "博客分组统计暂不可用";
    if ($("blogGroupSegment")) $("blogGroupSegment").setAttribute("title", blogGroupsError);
    if (!blogGroups.length) blogGroups = BLOG_GROUP_KEYS.map(key => ({ key, total: 0 }));
    const badgeMap = { nogizaka: "bgNogiBadge", sakurazaka: "bgSakuraBadge", hinatazaka: "bgHinataBadge" };
    BLOG_GROUP_KEYS.forEach(key => { if ($(badgeMap[key])) $(badgeMap[key]).textContent = "(暂不可用)"; });
    syncChipHighlight();
  }
}

function _enterMemberMode() {
  curMode = "msg";
  setHtmlViewClass("msg");
  curBlogGroup = "";
  hideMessageMonthFooter();
  syncNavTabs("msg");

  $('archiveHome').classList.remove('active');
  $('backTop').style.display = ''; $('backTop').classList.remove('force-hide');
  document.querySelector('.layout').style.display = '';
  $("archiveSide").style.display = "";
  $("blogGrid").style.display = "none";
  if ($("letterGrid")) $("letterGrid").style.display = "none";
  if ($("galleryGrid")) $("galleryGrid").style.display = "none";
  $("timeline").style.display = "";
  const msgTb = document.querySelector(".msg-toolbar");
  if (msgTb) msgTb.style.display = "";
  const searchTb = $("searchBox") ? $("searchBox").closest(".toolbar") : null;
  if (searchTb) searchTb.style.display = "";
  $("tagToggle").parentElement.style.display = "";
  $("searchBox").style.display = $("searchSubmit").style.display = $("searchClear").style.display = "";
}

// 根据 curMember / curBlogGroup 同步状态与主选择器显示
function syncChipHighlight() {
  if (curMode === "msg" && curMember) {
    const normalizeMemberKey = (value) => String(value || "").replace(/[\s_　]/g, "");
    const curKey = normalizeMemberKey(curMember);
    const curObj = members.find(m =>
      m.name === curMember ||
      normalizeMemberKey(m.name) === curKey ||
      normalizeMemberKey(m.display) === curKey
    );
    if ($("curMemberDisplay")) $("curMemberDisplay").textContent = curObj ? curObj.display : curMember;
    if ($("curMemberCount")) {
      $("curMemberCount").textContent = curObj ? "（" + (curObj.total || 0).toLocaleString() + "）" : "";
    }
  }
  // 同步博客分组 Segmented Control
  document.querySelectorAll("#blogGroupSegment .seg-btn").forEach(btn => {
    const active = curMode === "blog" && btn.dataset.key === curBlogGroup;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
}

