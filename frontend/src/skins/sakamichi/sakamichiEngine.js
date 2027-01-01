/* eslint-disable */
// 1:1 Vue 3 Skin Engine ported verbatim from sakamichi-time-spa v1.7.12
import { buildBlogImgMapper } from "../../core/utils/blogMedia";
import { isMemberBirthdayToday } from "./sakamichiBirthdays.js";
import { archiveMonthsUrl } from "@/core/api/archiveMonths";
import { archiveSection } from "@/core/utils/archiveNavigation";

export function mountSakamichiEngine(assets = {}, options = {}) {
  const lifecycleAC = new AbortController();
  const _origWinAdd = window.addEventListener.bind(window);
  const _origDocAdd = document.addEventListener.bind(document);
  const _trackedListeners = [];
  function trackWin(type, fn, opts) {
    _origWinAdd(type, fn, opts);
    _trackedListeners.push([window, type, fn, opts]);
  }
  function trackDoc(type, fn, opts) {
    _origDocAdd(type, fn, opts);
    _trackedListeners.push([document, type, fn, opts]);
  }


  const THEME_BOOT = window.__SAKAMICHI_THEME__ || {};
  const state = {
    section: "home",
    user: null,
    isAdmin: false,
    home: null,
    members: [],
    homeGalleryGroup: "all",
    onThisDay: null,
    onThisDayExpanded: false,
    onThisDayLoaded: false,
    lbFlipped: false,
    // Messages
    selectedMember: "",
    months: [],
    selectedMonth: "",
    railOpenYears: {},
    selectedDate: "",
    jumpMsgId: "",
    msgType: "",
    msgFavOnly: false,
    msgOrder: "desc",
    msgQuery: "",
    messages: [],
    msgPage: 1,
    msgTotalPages: 1,
    msgHasMore: false,
    // Blogs
    blogGroup: "all",
    blogAuthor: "",
    blogAuthors: [],
    blogAuthorsLoading: false,
    membersLoading: false,
    galleryMembersLoading: false,
    blogDate: "",
    blogQuery: "",
    blogs: [],
    blogPage: 1,
    blogHasMore: false,
    // Gallery
    gallerySource: "all",
    galleryMember: "",
    galleryYear: "",
    galleryOrder: "desc",
    galleryLayout: "masonry",
    galleryMembers: [],
    galleryYears: [],
    galleryItems: [],
    galleryPage: 1,
    galleryHasMore: false,
    galleryReqVer: 0,
    blogReqVer: 0,
    msgReqVer: 0,
    dayJumpVer: 0,
    loadingMore: false,
    loadMoreVer: 0,
    lastLoadMoreError: false,
    monthsCache: {},
    msgCalendarCache: {},
    blogAuthorsCache: {},
    // Letters
    letters: [],
    // Carousel & Calendar & Modals
    spreadPage: 0,
    heroIssueTimer: null,
    heroIssueIdx: 0,
    heroIssuePaused: false,
    carouselTimer: null,
    carouselPaused: false,
    carouselIdx: 0,
    calMode: "messages",
    calYear: new Date().getFullYear(),
    calMonth: new Date().getMonth() + 1,
    calDays: {},
    lbItems: [],
    lbIndex: 0,
    lbZoom: 1,
    activeBlog: null,
    blogReadMode: "ja-zh",
    blogFontSize: (typeof localStorage !== "undefined" && localStorage.getItem("st_blog_fs")) || "md",
    furiganaOn: false,
    furiganaHtml: "",
    furiganaTitleHtml: "",
    furiganaBlocks: [],
  };

  let _toastTimer = null;
  let lastSyncedSection = null;
  let suppressUrlSync = false;
  let isInitialNavSync = true;
  function showToast(text, isError = false) {
    const el = document.getElementById("appToast");
    if (!el) return;
    el.textContent = String(text || "");
    el.classList.toggle("err", Boolean(isError));
    el.classList.remove("hidden");
    if (_toastTimer) clearTimeout(_toastTimer);
    _toastTimer = setTimeout(() => el.classList.add("hidden"), isError ? 3600 : 2400);
  }

  // Persistent user filter & member preferences (localStorage)
  const PREFS_KEY = "sakamichi_time_spa_prefs_v1";
  function loadPrefs() {
    try {
      const raw = localStorage.getItem(PREFS_KEY);
      if (!raw) return;
      const p = JSON.parse(raw);
      if (!p || typeof p !== "object") return;
      if (typeof p.selectedMember === "string" && p.selectedMember) state.selectedMember = p.selectedMember;
      if (p.msgOrder === "asc" || p.msgOrder === "desc") state.msgOrder = p.msgOrder;
      if (typeof p.msgType === "string") state.msgType = p.msgType;
      if (typeof p.blogGroup === "string" && p.blogGroup) state.blogGroup = p.blogGroup;
      if (typeof p.blogAuthor === "string") state.blogAuthor = p.blogAuthor;
      if (p.blogReadMode === "ja-zh" || p.blogReadMode === "ja" || p.blogReadMode === "zh") state.blogReadMode = p.blogReadMode;
      if (typeof p.gallerySource === "string" && p.gallerySource) state.gallerySource = p.gallerySource;
      if (typeof p.galleryMember === "string") state.galleryMember = p.galleryMember;
      if (p.galleryOrder === "asc" || p.galleryOrder === "desc") state.galleryOrder = p.galleryOrder;
      if (p.galleryLayout === "masonry" || p.galleryLayout === "grid") state.galleryLayout = p.galleryLayout;
      if (typeof p.letterMember === "string" && p.letterMember) state.letterMember = p.letterMember;
    } catch {}
  }
  function savePrefs() {
    try {
      localStorage.setItem(PREFS_KEY, JSON.stringify({
        selectedMember: state.selectedMember || "",
        msgOrder: state.msgOrder || "desc",
        msgType: state.msgType || "",
        blogGroup: state.blogGroup || "all",
        blogAuthor: state.blogAuthor || "",
        blogReadMode: state.blogReadMode || "ja-zh",
        gallerySource: state.gallerySource || "all",
        galleryMember: state.galleryMember || "",
        galleryOrder: state.galleryOrder || "desc",
        galleryLayout: state.galleryLayout || "masonry",
        letterMember: state.letterMember || "",
      }));
    } catch {}
  }
  loadPrefs();

  // Apply backend theme settings (accent & radius)
  function applyThemeSettings() {
    const s = THEME_BOOT.settings || {};
    if (s.accent) document.documentElement.style.setProperty("--accent", s.accent);
    if (s.radius) document.documentElement.style.setProperty("--radius", s.radius);
    if (THEME_BOOT.preview) {
      const banner = document.getElementById("previewBanner");
      const nameEl = document.getElementById("previewThemeName");
      if (banner) banner.classList.remove("hidden");
      if (nameEl && THEME_BOOT.name) nameEl.textContent = THEME_BOOT.name;
    }
  }

  function withViewTransition(fn) {
    try {
      const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (typeof document.startViewTransition === "function" && !reduced) {
        document.startViewTransition(() => fn());
        return;
      }
    } catch (_) {}
    fn();
  }

  // Color scheme toggle
  function initColorScheme() {
    const saved = localStorage.getItem("sakamichi_v2_color_scheme");
    if (saved === "dark") document.documentElement.setAttribute("data-theme", "dark");
    document.getElementById("themeToggle")?.addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      withViewTransition(() => {
        document.documentElement.setAttribute("data-theme", next);
        if (typeof options.onThemeChange === "function") options.onThemeChange(next);
        localStorage.setItem("sakamichi_v2_color_scheme", next);
      });
    });
  }

  async function api(url, opts) {
    const res = await fetch(url, Object.assign({ credentials: "same-origin" }, opts || {}));
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try {
        const errData = await res.json();
        if (errData) {
          if (Array.isArray(errData.errors) && errData.errors[0]) msg = String(errData.errors[0]);
          else if (errData.msg) msg = String(errData.msg);
          else if (errData.message) msg = String(errData.message);
        }
      } catch {}
      throw new Error(msg);
    }
    return await res.json();
  }

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function cleanArchiveText(str) {
    return String(str == null ? "" : str).replace(/%%%/g, "");
  }

  function formatArchiveCode(groupKey, rawDate, rawId) {
    const g = normGroup(groupKey);
    const prefix = g === "nogizaka" ? "N46" : g === "sakurazaka" ? "S46" : g === "hinatazaka" ? "H46" : "SKM";
    const ymMatch = String(rawDate || "").match(/(\d{4})/);
    const year = ymMatch ? ymMatch[1] : "2026";
    const numMatch = String(rawId || "").replace(/^(?:blog|msg)_/i, "").match(/(\d+)$/);
    const seq = numMatch ? numMatch[1].slice(-4).padStart(4, "0") : "0001";
    return `${prefix}-${year}-${seq}`;
  }

  const ICO_CAL = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>';
  const ICO_EXPAND = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/></svg>';
  const ICO_ARROW_UR = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17 17 7M7 7h10v10"/></svg>';
  const ICO_CLOSE = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';
  const ICO_STAR_OUTLINE = '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>';
  const ICO_STAR_SOLID = '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" aria-hidden="true"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>';
  const ICO_TAG = '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z"/><circle cx="7.5" cy="7.5" r=".75" fill="currentColor"/></svg>';
  const ICO_COPY = '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>';
  const ICO_CHECK = '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12 5 5L20 7"/></svg>';
  const ICO_PLAY = '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>';
  const ICO_PAUSE = '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/></svg>';
  const ICO_MORE_H = '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="5" cy="12" r="1.2" fill="currentColor"/><circle cx="12" cy="12" r="1.2" fill="currentColor"/><circle cx="19" cy="12" r="1.2" fill="currentColor"/></svg>';
  const ICO_DOWNLOAD = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12m0 0-4-4m4 4 4-4"/><path d="M4 19h16"/></svg>';

  function triggerFileDownload(url, filename) {
    const a = document.createElement("a");
    a.href = url;
    if (filename) a.download = filename;
    a.rel = "noopener";
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(() => a.remove(), 1200);
  }

  function buildEmptyStateHtml(title = "当前条件下暂无归档内容", sub = "NO ARCHIVED ENTRIES · 2017—2026") {
    const triHtml = assets.triSlash
      ? `<img src="${esc(assets.triSlash)}" alt="" />`
      : '<svg viewBox="0 0 24 14" fill="none"><line x1="5.2" y1="1.5" x2="1.8" y2="12.5" stroke="#7c4da8" stroke-width="2.4" stroke-linecap="round"/><line x1="12.4" y1="1.5" x2="9" y2="12.5" stroke="#d96b98" stroke-width="2.4" stroke-linecap="round"/><line x1="19.6" y1="1.5" x2="16.2" y2="12.5" stroke="#3b99d4" stroke-width="2.4" stroke-linecap="round"/></svg>';
    return `
      <div class="empty-state-archival">
        <div class="empty-archival-mark">${triHtml}</div>
        <div class="empty-archival-rule" aria-hidden="true"></div>
        <div class="empty-archival-title">${esc(title)}</div>
        <div class="empty-archival-sub">${esc(sub)}</div>
      </div>
    `;
  }

  function setPageAura(aura) {
    const k = normGroup(aura);
    const val = (k === "nogizaka" || k === "sakurazaka" || k === "hinatazaka") ? k : "tri";
    document.documentElement.setAttribute("data-aura", val);
  }

  function normGroup(raw) {
    const s = String(raw || "").toLowerCase();
    if (s.includes("nogi") || s.includes("乃木")) return "nogizaka";
    if (s.includes("saku") || s.includes("櫻") || s.includes("樱")) return "sakurazaka";
    if (s.includes("hina") || s.includes("日向")) return "hinatazaka";
    return "other";
  }

  function groupLabel(g) {
    const k = normGroup(g);
    if (k === "nogizaka") return "乃木坂46";
    if (k === "sakurazaka") return "櫻坂46";
    if (k === "hinatazaka") return "日向坂46";
    return g || "坂道";
  }

  function groupColor(g) {
    const k = normGroup(g);
    if (k === "nogizaka") return "#7c4da8";
    if (k === "sakurazaka") return "#e27ba6";
    if (k === "hinatazaka") return "#4aa8e0";
    return "#767087";
  }

  function fmtNum(n) {
    return Number(n || 0).toLocaleString("zh-CN");
  }

  function toThumbUrl(url) {
    const s = String(url || "").trim();
    if (!s) return "";
    if (!/^\/api\/archive\/(media|blog_media)\//i.test(s)) return s;
    if (/[?&]thumb=/.test(s)) return s;
    return s + (s.includes("?") ? "&thumb=1" : "?thumb=1");
  }

  function resolveBlogImg(pathOrUrl) {
    const s = String(pathOrUrl || "").trim();
    if (!s) return "";
    if (/^(https?:\/\/|\/api\/|\/blog_media\/|\/media\/)/i.test(s)) return s;
    const clean = s.replace(/\\/g, "/").replace(/^data\/blog_images\//i, "").replace(/^\/+/, "");
    return "/api/archive/blog_media/" + clean.split("/").map(encodeURIComponent).join("/");
  }

  let tokyoClockTimer = null;
  let petalRafId = 0;
  let petalTimerId = null;
  let pinnedAudioEl = null;
  let pinnedAudioMeta = null;

  function prefersReducedMotion() {
    try {
      return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    } catch {
      return false;
    }
  }

  function syncNavSpringLine(immediate = false) {
    ["topNavDesktop", "topNavMobile"].forEach((navId) => {
      const nav = document.getElementById(navId);
      if (!nav) return;
      const line = nav.querySelector(".nav-spring-line");
      const active = nav.querySelector(".nav-item.active");
      if (!line || !active) return;
      const navRect = nav.getBoundingClientRect();
      const btnRect = active.getBoundingClientRect();
      if (!navRect.width || !btnRect.width) return;
      const left = btnRect.left - navRect.left + nav.scrollLeft;
      if (immediate) line.style.transition = "none";
      line.style.width = `${Math.round(btnRect.width)}px`;
      line.style.transform = `translateX(${Math.round(left)}px)`;
      line.classList.add("is-ready");
      nav.classList.add("has-spring-line");
      if (immediate) {
        void line.offsetWidth;
        line.style.transition = "";
      }
    });
  }

  function syncSpringCapsule(container, immediate = false) {
    if (!container) return;
    let bg = container.querySelector(".spring-pill-bg");
    const active = container.querySelector(".pill-btn.active, .chip-btn.active");
    if (!active) {
      if (bg) bg.style.opacity = "0";
      return;
    }
    if (!bg) {
      bg = document.createElement("span");
      bg.className = "spring-pill-bg";
      bg.setAttribute("aria-hidden", "true");
      container.insertBefore(bg, container.firstChild);
    }
    const cRect = container.getBoundingClientRect();
    const aRect = active.getBoundingClientRect();
    if (!cRect.width || !aRect.width) return;
    const x = aRect.left - cRect.left + container.scrollLeft;
    const y = aRect.top - cRect.top + container.scrollTop;
    if (immediate) bg.style.transition = "none";
    bg.style.width = `${Math.round(aRect.width)}px`;
    bg.style.height = `${Math.round(aRect.height)}px`;
    bg.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
    bg.style.opacity = "1";
    container.classList.add("has-spring-pill");
    if (immediate) {
      void bg.offsetWidth;
      bg.style.transition = "";
    }
  }

  function syncVisibleSpringCapsules(root = document, immediate = false) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll(".pill-group, .filter-chip-strip-3, .filter-chip-strip-4, .filter-chip-strip-5, .gal-layout-seg").forEach((el) => {
      syncSpringCapsule(el, immediate);
    });
  }

  function stopTokyoClock() {
    if (tokyoClockTimer) {
      clearInterval(tokyoClockTimer);
      tokyoClockTimer = null;
    }
  }

  function getTokyoClockInfo() {
    const nowJst = new Date(Date.now() + 9 * 60 * 60 * 1000);
    const hh = nowJst.getUTCHours();
    const mm = String(nowJst.getUTCMinutes()).padStart(2, "0");
    const ss = String(nowJst.getUTCSeconds()).padStart(2, "0");
    const timeStr = `${String(hh).padStart(2, "0")}:${mm}:${ss}`;
    let greeting = "こんばんは";
    if (hh >= 5 && hh < 11) {
      greeting = "おはようございます";
    } else if (hh >= 11 && hh < 18) {
      greeting = "こんにちは";
    }
    return { timeStr, greeting };
  }

  function formatRelativeAgo(raw) {
    const s = String(raw || "").trim();
    if (!s) return "";
    const normalized = s.includes("T") ? s : s.replace(" ", "T");
    const dt = new Date(normalized);
    if (Number.isNaN(dt.getTime())) return "";
    const diffMin = Math.max(0, Math.floor((Date.now() - dt.getTime()) / 60000));
    if (diffMin < 2) return "刚刚";
    if (diffMin < 60) return `${diffMin} 分钟前`;
    const diffHr = Math.floor(diffMin / 60);
    if (diffHr < 24) return `${diffHr} 小时前`;
    const diffDay = Math.floor(diffHr / 24);
    if (diffDay < 30) return `${diffDay} 天前`;
    return fmtTime(s).slice(0, 10);
  }

  function updateFooterColophon() {
    const el = document.getElementById("footerColophon");
    if (!el) return;
    const sum = (state.home && state.home.summary) || {};
    const msgs = Number(sum.total_messages || 0);
    const blogs = Number(sum.total_blogs || 0);
    const span = sum.first_date && sum.last_date ? `${sum.first_date}—${sum.last_date}` : "";
    if (!msgs && !blogs) {
      el.classList.add("hidden");
      return;
    }
    const parts = [];
    if (msgs) parts.push(`${fmtNum(msgs)} 条消息`);
    if (blogs) parts.push(`${fmtNum(blogs)} 篇博客`);
    if (span) parts.push(span);
    el.textContent = `· ${parts.join(" · ")}`;
    el.classList.remove("hidden");
  }

  function stopBirthdayPetals() {
    if (petalRafId) {
      try { cancelAnimationFrame(petalRafId); } catch {}
      petalRafId = 0;
    }
    if (petalTimerId) {
      clearTimeout(petalTimerId);
      petalTimerId = null;
    }
    const cv = document.getElementById("birthdayPetalCanvas");
    if (cv && cv.getContext) {
      const ctx = cv.getContext("2d");
      if (ctx) ctx.clearRect(0, 0, cv.width, cv.height);
    }
  }

  function launchBirthdayPetals(groupKey) {
    if (prefersReducedMotion()) {
      showToast("🎂 Happy Birthday！");
      return;
    }
    const cv = document.getElementById("birthdayPetalCanvas");
    if (!cv || !cv.getContext) return;
    stopBirthdayPetals();
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = window.innerWidth || 1280;
    const h = window.innerHeight || 720;
    cv.width = Math.round(w * dpr);
    cv.height = Math.round(h * dpr);
    const ctx = cv.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const g = normGroup(groupKey);
    const palette = g === "sakurazaka"
      ? ["#f472b6", "#f9a8d4", "#fbcfe8"]
      : g === "hinatazaka"
        ? ["#38bdf8", "#7dd3fc", "#bae6fd"]
        : ["#a78bfa", "#c4b5fd", "#e9d5ff"];
    const petals = Array.from({ length: 28 }, (_, i) => ({
      x: Math.random() * w,
      y: -14 - Math.random() * 80,
      vx: -0.7 + Math.random() * 1.4,
      vy: 2.2 + Math.random() * 2.4,
      rot: Math.random() * Math.PI * 2,
      vr: -0.06 + Math.random() * 0.12,
      rx: 5 + Math.random() * 4,
      ry: 3 + Math.random() * 2.5,
      color: palette[i % palette.length],
    }));
    const startTs = performance.now();
    const duration = 1500;
    const tick = (now) => {
      const elapsed = now - startTs;
      const t = Math.min(1, elapsed / duration);
      ctx.clearRect(0, 0, w, h);
      const alpha = t < 0.65 ? 0.9 : Math.max(0, (1 - t) / 0.35) * 0.9;
      ctx.globalAlpha = alpha;
      for (const p of petals) {
        p.x += p.vx + Math.sin((elapsed + p.y) * 0.008) * 0.5;
        p.y += p.vy;
        p.rot += p.vr;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot);
        ctx.fillStyle = p.color;
        ctx.beginPath();
        ctx.ellipse(0, 0, p.rx, p.ry, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
      if (t < 1) {
        petalRafId = requestAnimationFrame(tick);
      } else {
        ctx.clearRect(0, 0, w, h);
        petalRafId = 0;
      }
    };
    petalRafId = requestAnimationFrame(tick);
    petalTimerId = setTimeout(stopBirthdayPetals, duration + 120);
  }

  function spawnFavBurst(btnEl) {
    if (!btnEl || prefersReducedMotion()) return;
    const host = btnEl.closest(".msg-card") || btnEl.parentElement;
    if (!host) return;
    const hRect = host.getBoundingClientRect();
    const bRect = btnEl.getBoundingClientRect();
    const cx = bRect.left - hRect.left + bRect.width / 2;
    const cy = bRect.top - hRect.top + bRect.height / 2;
    const burst = document.createElement("span");
    burst.className = "fav-spark-burst";
    burst.style.left = `${cx}px`;
    burst.style.top = `${cy}px`;
    burst.setAttribute("aria-hidden", "true");
    for (let i = 0; i < 6; i++) {
      const dot = document.createElement("i");
      dot.className = "fav-spark-dot";
      dot.style.setProperty("--ang", `${i * 60}deg`);
      burst.appendChild(dot);
    }
    host.appendChild(burst);
    setTimeout(() => burst.remove(), 580);
  }

  function syncMiniTurntableUi() {
    const bar = document.getElementById("miniTurntableBar");
    if (!bar) return;
    if (!pinnedAudioEl || !pinnedAudioMeta) {
      bar.classList.add("hidden");
      bar.classList.remove("is-playing");
      return;
    }
    bar.classList.remove("hidden");
    bar.setAttribute("data-group", normGroup(pinnedAudioMeta.group) || "hinatazaka");
    const playing = !pinnedAudioEl.paused && !pinnedAudioEl.ended;
    bar.classList.toggle("is-playing", playing);
    const titleEl = document.getElementById("mtbTitle");
    const subEl = document.getElementById("mtbSub");
    const fillEl = document.getElementById("mtbProgFill");
    const btnEl = document.getElementById("mtbToggleBtn");
    if (titleEl) titleEl.textContent = pinnedAudioMeta.title || "成员语音";
    if (subEl) subEl.textContent = playing ? `跟听中 · ${groupLabel(pinnedAudioMeta.group)}` : `已暂停 · ${groupLabel(pinnedAudioMeta.group)}`;
    if (btnEl) btnEl.textContent = playing ? "❚❚" : "▶";
    if (fillEl) {
      const dur = Number(pinnedAudioEl.duration || 0);
      const cur = Number(pinnedAudioEl.currentTime || 0);
      fillEl.style.width = dur > 0 ? `${Math.min(100, (cur / dur) * 100).toFixed(1)}%` : "0%";
    }
  }

  function teardownPinnedAudio() {
    if (pinnedAudioEl) {
      try { pinnedAudioEl.pause(); } catch {}
      try { pinnedAudioEl.removeAttribute("src"); pinnedAudioEl.load(); } catch {}
      pinnedAudioEl = null;
    }
    pinnedAudioMeta = null;
    syncMiniTurntableUi();
  }

  function pinVoiceAudio(srcUrl, meta, fromAudioEl) {
    if (!srcUrl) return;
    const startTime = fromAudioEl ? Number(fromAudioEl.currentTime || 0) : 0;
    if (fromAudioEl) {
      try { fromAudioEl.pause(); } catch {}
    }
    teardownPinnedAudio();
    const audio = new Audio();
    audio.preload = "metadata";
    audio.src = srcUrl;
    if (startTime > 0) {
      audio.addEventListener("loadedmetadata", () => {
        try { audio.currentTime = startTime; } catch {}
      }, { once: true });
    }
    audio.addEventListener("play", () => {
      pauseAllActiveMedia(audio, { force: true });
      syncMiniTurntableUi();
    });
    audio.addEventListener("pause", syncMiniTurntableUi);
    audio.addEventListener("ended", syncMiniTurntableUi);
    audio.addEventListener("timeupdate", syncMiniTurntableUi);
    pinnedAudioEl = audio;
    pinnedAudioMeta = meta || { title: "成员语音", group: "" };
    audio.play().catch(() => syncMiniTurntableUi());
    syncMiniTurntableUi();
    showToast("已固定到底部跟听条，切页不中断");
  }

  function renderOnThisDaySlot() {
    const slot = document.getElementById("onThisDaySlot");
    if (!slot) return;
    const data = state.onThisDay;
    const items = data && Array.isArray(data.items) ? data.items : [];
    if (!items.length) {
      slot.innerHTML = "";
      slot.classList.add("hidden");
      return;
    }
    slot.classList.remove("hidden");
    const expanded = Boolean(state.onThisDayExpanded);
    const mmddLabel = String(data.mmdd || "").replace("-", "月") + "日";
    slot.innerHTML = `
      <section class="otd-strip ${expanded ? "is-open" : ""}">
        <button type="button" class="otd-head" id="otdToggleBtn" aria-expanded="${expanded ? "true" : "false"}">
          <span class="otd-title-wrap">
            <span class="otd-badge">ON THIS DAY</span>
            <span class="otd-title">那年今日 · ${esc(mmddLabel)}</span>
            <span class="otd-count">${items.length} 条记忆</span>
          </span>
          <span class="otd-caret" aria-hidden="true">${expanded ? "收起 ▴" : "展开 ▾"}</span>
        </button>
        ${expanded ? `
          <div class="otd-list">
            ${items.map((it, idx) => {
              const g = normGroup(it.group_key);
              const yrAgo = Number(it.years_ago || 0);
              const name = it.type === "blog" ? `${it.author || ""}` : cleanMemberLabel(it.member_display || it.member || "");
              const snippet = cleanArchiveText(it.translation || it.text || it.title_zh || it.title || "[媒体记忆]");
              return `
                <button type="button" class="otd-card" data-group="${esc(g)}" data-otd-idx="${idx}">
                  <div class="otd-card-top">
                    <span class="otd-yr">${esc(String(it.year || ""))} · ${yrAgo > 0 ? `${yrAgo}年前` : "往年"}</span>
                    <span class="otd-kind">${it.type === "blog" ? "博客" : "消息"}</span>
                  </div>
                  <div class="otd-author"><span class="gdot" style="background:${groupColor(g)}"></span>${esc(name)}</div>
                  <div class="otd-text">${esc(snippet.slice(0, 64))}</div>
                </button>
              `;
            }).join("")}
          </div>
        ` : ""}
      </section>
    `;
    slot.querySelector("#otdToggleBtn")?.addEventListener("click", () => {
      state.onThisDayExpanded = !state.onThisDayExpanded;
      renderOnThisDaySlot();
    });
    slot.querySelectorAll("[data-otd-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const it = items[Number(btn.getAttribute("data-otd-idx") || 0)];
        if (!it) return;
        jumpToMemoryItem(it);
      });
    });
  }

  async function fetchOnThisDay() {
    if (state.onThisDayLoaded) {
      if (state.section === "home") renderOnThisDaySlot();
      return;
    }
    state.onThisDayLoaded = true;
    try {
      const res = await api("/api/archive/on_this_day");
      state.onThisDay = res && res.ok ? res : { items: [] };
      if (state.section === "home") renderOnThisDaySlot();
    } catch {
      state.onThisDay = { items: [] };
    }
  }

  function jumpToMemoryItem(it) {
    if (!it) return;
    if (it.type === "blog") {
      if (it.id) void openBlogById(it.id);
      return;
    }
    const ts = fmtTime(it.published_at || "");
    const resolved = resolveMemberName(it.member || it.member_display || "");
    if (resolved) state.selectedMember = resolved;
    state.selectedMonth = ts.length >= 7 ? ts.slice(0, 7) : "";
    state.selectedDate = ts.length >= 10 ? ts.slice(0, 10) : "";
    state.msgType = "";
    state.msgQuery = "";
    state.msgFavOnly = false;
    state.jumpMsgId = String(it.id || "");
    void loadMessages(true);
  }

  function setActiveNav(sec) {
    state.section = sec;
    document.querySelectorAll(".topnav .nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-nav") === sec);
    });
    if (sec !== "home") stopTokyoClock();
    if (isInitialNavSync) {
      isInitialNavSync = false;
      syncNavSpringLine(true);
    } else {
      requestAnimationFrame(() => syncNavSpringLine());
    }
    if (!suppressUrlSync && sec !== lastSyncedSection) {
      lastSyncedSection = sec;
      options.onSectionChange?.(sec);
    }
  }

  function isFilterCollapsed(pageKey) {
    try {
      const saved = sessionStorage.getItem("st_spa_fc_" + pageKey);
      if (saved === "1") return true;
      if (saved === "0") return false;
      return true;
    } catch {
      return true;
    }
  }
  function toggleFilterCollapsed(pageKey) {
    const next = !isFilterCollapsed(pageKey);
    try { sessionStorage.setItem("st_spa_fc_" + pageKey, next ? "1" : "0"); } catch {}
    return next;
  }

  function fmtTime(raw) {
    const s = String(raw || "").trim();
    if (!s) return "";
    if (/^\d{4}-\d{2}-\d{2}T/.test(s)) {
      const d = new Date(s);
      if (!isNaN(d.getTime())) {
        const pad = (n) => String(n).padStart(2, "0");
        return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
      }
    }
    return s.replace("T", " ").slice(0, 16);
  }

  function parseMsgDate(raw) {
    const s = String(raw || "").trim();
    if (!s) return null;
    if (/^\d{4}-\d{2}-\d{2}T/.test(s)) {
      const d = new Date(s);
      return Number.isNaN(d.getTime()) ? null : d;
    }
    const m = s.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[ T](\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?/);
    if (!m) return null;
    const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4] || 0), Number(m[5] || 0), Number(m[6] || 0));
    return Number.isNaN(d.getTime()) ? null : d;
  }

  function buildUploadTimeInfo(pubRaw, uploadRaw) {
    if (!uploadRaw) return null;
    const pubDate = parseMsgDate(pubRaw);
    const upDate = parseMsgDate(uploadRaw);
    if (!pubDate || !upDate) return null;
    const diffSec = Math.round((pubDate.getTime() - upDate.getTime()) / 1000);
    if (Math.abs(diffSec) < 120) return null;
    const pubText = fmtTime(pubRaw);
    const uploadText = fmtTime(uploadRaw);
    if (!pubText || !uploadText || pubText === uploadText) return null;
    const absMin = Math.round(Math.abs(diffSec) / 60);
    let dur = "";
    if (absMin >= 1440) {
      const days = Math.floor(absMin / 1440);
      const hrs = Math.floor((absMin % 1440) / 60);
      dur = hrs ? `${days}天 ${hrs}h` : `${days}天`;
    } else if (absMin >= 60) {
      const hrs = Math.floor(absMin / 60);
      const mins = absMin % 60;
      dur = mins ? `${hrs}h ${mins}m` : `${hrs}h`;
    } else {
      dur = `${absMin}分`;
    }
    return {
      pubText,
      uploadText,
      uploadShort: uploadText.length >= 16 ? uploadText.slice(5) : uploadText,
      deltaLabel: diffSec > 0 ? `提前 ${dur}` : `延后 ${dur}`,
    };
  }

  function parseCustomTags(raw) {
    const out = [];
    const seen = new Set();
    for (const part of String(raw || "").split(/[,，\n]+/)) {
      const clean = part.trim().replace(/^#+/, "").trim();
      if (clean && !seen.has(clean)) {
        seen.add(clean);
        out.push(clean);
      }
    }
    return out;
  }

  function extractMsgYearMonth(m) {
    const ts = String(m.published_at || m.time || m.created_at || "");
    const hit = ts.match(/(\d{4})[-/](\d{1,2})/);
    if (hit) return { year: Number(hit[1]), month: Number(hit[2]) };
    if (state.selectedMonth && state.selectedMonth.includes("-")) {
      const [y, mo] = state.selectedMonth.split("-");
      const yn = Number(y);
      const mn = Number(mo);
      if (yn > 2000 && mn >= 1 && mn <= 12) return { year: yn, month: mn };
    }
    const now = new Date();
    return { year: now.getFullYear(), month: now.getMonth() + 1 };
  }

  async function copyMessageContent(m, triggerBtn = null) {
    const memberName = String(m.member_display || m.member || state.selectedMember || "成员").replace(/_/g, " ");
    const timeStr = fmtTime(m.published_at || m.time || m.created_at || "");
    const parts = [timeStr ? `${memberName} ${timeStr}` : memberName];
    const orig = cleanArchiveText(m.text || "").trim();
    const trans = cleanArchiveText(m.translated_text || m.translation || "").trim();
    if (!orig && !trans) return;
    if (orig) parts.push(orig);
    if (trans) {
      parts.push("----------------------------------------");
      parts.push(trans);
    }
    const fullText = parts.join("\n\n");
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(fullText);
      } else {
        const ta = document.createElement("textarea");
        ta.value = fullText;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
      }
      if (triggerBtn) {
        const prevHtml = triggerBtn.dataset.origHtml || triggerBtn.innerHTML;
        triggerBtn.dataset.origHtml = prevHtml;
        triggerBtn.classList.add("is-copied");
        if (triggerBtn.classList.contains("msg-copy-btn")) {
          triggerBtn.innerHTML = ICO_CHECK;
        }
        clearTimeout(triggerBtn._copyTimer);
        triggerBtn._copyTimer = setTimeout(() => {
          triggerBtn.classList.remove("is-copied");
          if (triggerBtn.classList.contains("msg-copy-btn")) {
            triggerBtn.innerHTML = prevHtml;
          }
        }, 1400);
      }
      showToast("已复制原文与译文");
    } catch {
      showToast("复制失败，请手动选中复制", true);
    }
  }

  function normMember(m) {
    return {
      name: m.name || "",
      display: String(m.display || m.name || "").replace(/_/g, " "),
      group: m.group || "",
      count: (m.stats && m.stats.total != null ? m.stats.total : (m.total != null ? m.total : m.count)) || 0,
      letters_total: m.letters_total || 0,
    };
  }

  function resolveMemberName(raw) {
    const clean = (s) => String(s || "").replace(/[\s　_]+/g, "").toLowerCase();
    const target = clean(raw);
    if (!target) return "";
    const hit = (state.members || []).find((m) => clean(m.name) === target || clean(m.display) === target);
    return hit ? hit.name : String(raw || "");
  }

  function cleanMemberLabel(raw) {
    return String(raw || "")
      .replace(/_/g, " ")
      .replace(/^.*?(?:乃木坂46|櫻坂46|樱坂46|日向坂46)\s*[·•・]\s*/u, "")
      .trim();
  }

  function normPic(p, memberGroupMap) {
    const rawMem = p.member || p.author || "";
    const mem = cleanMemberLabel(p.member_name || p.member_display || rawMem);
    const grp = p.group || p.group_key || memberGroupMap.get(rawMem) || memberGroupMap.get(mem) || "";
    const fullUrl = p.url || p.thumb_url || p.thumb || "";
    return {
      id: p.id != null ? String(p.id) : "",
      blog_id: p.blog_id != null ? String(p.blog_id) : "",
      url: fullUrl,
      thumb: p.thumb_url || p.thumb || toThumbUrl(fullUrl),
      member: mem,
      member_dir: p.member_dir || rawMem || mem,
      group: grp,
      source: p.source || (p.type === "blog" || p.blog_id ? "blog" : "message"),
      caption: p.caption || p.title || p.text || "",
      published_at: fmtTime(p.published_at || p.date || p.time || ""),
      w: Number(p.w || p.width || 0),
      h: Number(p.h || p.height || 0),
    };
  }

  function stopHeroIssueTimer() {
    if (state.heroIssueTimer) {
      clearInterval(state.heroIssueTimer);
      state.heroIssueTimer = null;
    }
  }

  function stopCarouselTimer() {
    if (state.carouselTimer) {
      clearInterval(state.carouselTimer);
      state.carouselTimer = null;
    }
  }

  function carouselCardWidth(ratio) {
    const isDesktop = window.innerWidth >= 769;
    const isSmall = window.innerWidth <= 640;
    const thumbH = isDesktop ? 250 : 236;
    const padX = isSmall ? 10 : 14;
    const safeRatio = ratio > 0 ? ratio : 0.78;
    const px = Math.max(168, Math.round(thumbH * safeRatio) + padX);
    return isDesktop ? `min(440px, ${px}px)` : `min(82vw, ${px}px)`;
  }

  function carouselWidthStyle(p) {
    const ratio = p && p.w > 0 && p.h > 0 ? p.w / p.h : 0.78;
    return carouselCardWidth(ratio);
  }

  function monthKey(mo) {
    if (!mo) return "";
    if (typeof mo === "string") return mo;
    if (mo.ym) return String(mo.ym);
    if (mo.value) return String(mo.value);
    if (mo.year && mo.month) return `${mo.year}-${String(mo.month).padStart(2, "0")}`;
    return "";
  }

  let pageAbortCtrl = null;
  let loadMoreAbortCtrl = null;
  function resetAbortSignal() {
    if (pageAbortCtrl) {
      try { pageAbortCtrl.abort(); } catch {}
    }
    if (loadMoreAbortCtrl) {
      try { loadMoreAbortCtrl.abort(); } catch {}
      loadMoreAbortCtrl = null;
    }
    state.loadingMore = false;
    state.lastLoadMoreError = false;
    pageAbortCtrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    return pageAbortCtrl ? pageAbortCtrl.signal : undefined;
  }

  function resetLoadMoreAbortSignal() {
    if (loadMoreAbortCtrl) {
      try { loadMoreAbortCtrl.abort(); } catch {}
    }
    loadMoreAbortCtrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    return loadMoreAbortCtrl ? loadMoreAbortCtrl.signal : undefined;
  }

  function renderSlotSkeleton(slotEl, kind) {
    if (!slotEl) return;
    slotEl.classList.remove("is-slot-loading");
    if (kind === "gallery") {
      slotEl.innerHTML = `
        <div class="gallery-grid">
          ${[1,2,3,4,5,6,7,8].map(() => `<div class="photo-card"><div class="sk-box" style="aspect-ratio:3/4;border-radius:0;"></div><div class="photo-meta"><div class="sk-box sk-line" style="width:60%;margin:0;"></div></div></div>`).join("")}
        </div>
      `;
      return;
    }
    slotEl.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:12px;">
        ${[1,2,3,4,5].map(() => `
          <div class="sk-card-shell">
            <div style="display:flex;justify-content:space-between;margin-bottom:12px;">
              <div class="sk-box" style="width:140px;height:14px;"></div>
              <div class="sk-box" style="width:90px;height:12px;"></div>
            </div>
            <div class="sk-box sk-line" style="width:92%;"></div>
            <div class="sk-box sk-line" style="width:74%;margin:0;"></div>
          </div>
        `).join("")}
      </div>
    `;
  }

  function renderSkeleton(kind) {
    const main = document.getElementById("appMain");
    if (!main) return;
    if (kind === "home") {
      main.innerHTML = `
        <div class="sk-card-shell sk-hero">
          <div class="sk-hero-left">
            <div class="sk-box sk-line" style="width:min(60%,140px);height:12px;"></div>
            <div class="sk-box sk-line" style="width:min(88%,260px);height:34px;margin:12px 0;"></div>
            <div class="sk-box sk-line" style="width:90%;height:14px;"></div>
            <div class="sk-box" style="width:min(55%,130px);height:38px;margin-top:18px;"></div>
          </div>
          <div class="sk-box sk-hero-art"></div>
        </div>
        <div class="stats-card" style="padding:20px;">
          <div class="stats-grid" style="gap:16px;">
            ${[1,2,3,4].map(() => `<div><div class="sk-box sk-line" style="width:min(60%,80px);"></div><div class="sk-box sk-line" style="width:min(80%,120px);height:28px;"></div><div class="sk-box sk-line" style="width:min(70%,100px);height:11px;margin:0;"></div></div>`).join("")}
          </div>
        </div>
        <div class="sk-carousel-row">
          ${[1,2,3,4,5].map(() => `<div class="sk-carousel-card"><div class="sk-box" style="aspect-ratio:3/4;border-radius:0;"></div><div class="photo-meta"><div class="sk-box sk-line" style="width:65%;"></div><div class="sk-box sk-line" style="width:90%;height:11px;margin:0;"></div></div></div>`).join("")}
        </div>
      `;
      return;
    }
    if (kind === "gallery") {
      main.innerHTML = `
        <div class="sk-card-shell" style="height:64px;margin-bottom:18px;display:flex;align-items:center;gap:10px;">
          <div class="sk-box" style="width:80px;height:32px;"></div>
          <div class="sk-box" style="width:80px;height:32px;"></div>
          <div class="sk-box" style="width:150px;height:32px;"></div>
        </div>
        <div class="gallery-grid">
          ${[1,2,3,4,5,6,7,8].map(() => `<div class="photo-card"><div class="sk-box" style="aspect-ratio:3/4;border-radius:0;"></div><div class="photo-meta"><div class="sk-box sk-line" style="width:60%;margin:0;"></div></div></div>`).join("")}
        </div>
      `;
      return;
    }
    main.innerHTML = `
      <div class="sk-card-shell" style="height:64px;margin-bottom:18px;display:flex;align-items:center;gap:10px;">
        <div class="sk-box" style="width:140px;height:34px;"></div>
        <div class="sk-box" style="width:110px;height:34px;"></div>
        <div class="sk-box" style="width:90px;height:34px;"></div>
      </div>
      <div style="display:flex;flex-direction:column;gap:12px;">
        ${[1,2,3,4,5].map(() => `
          <div class="sk-card-shell">
            <div style="display:flex;justify-content:space-between;margin-bottom:12px;">
              <div class="sk-box" style="width:140px;height:14px;"></div>
              <div class="sk-box" style="width:90px;height:12px;"></div>
            </div>
            <div class="sk-box sk-line" style="width:92%;"></div>
            <div class="sk-box sk-line" style="width:74%;margin:0;"></div>
          </div>
        `).join("")}
      </div>
    `;
  }

  // ---------------- HOME ----------------
  async function loadHome() {
    setActiveNav("home");
    if (state.homeLoading) return state.homeLoading;
    const HOME_CACHE_KEY = "sakamichi_time_spa_home_v1";
    if (!state.home) {
      let hydratedFromCache = false;
      try {
        const cachedRaw = localStorage.getItem(HOME_CACHE_KEY);
        if (cachedRaw) {
          const cached = JSON.parse(cachedRaw);
          if (cached && cached.summary) {
            state.home = cached;
            state.members = (cached.members || []).map(normMember);
            if (!state.selectedMember && state.members.length) {
              const first = state.members.find((m) => (m.count || 0) > 0) || state.members[0];
              state.selectedMember = first.name;
            }
            renderHome();
            hydratedFromCache = true;
          }
        }
      } catch {}
      if (!hydratedFromCache) renderSkeleton("home");

      state.homeLoading = (async () => {
        try {
          const homeData = await api("/api/archive/home");
          state.home = homeData;
          try { localStorage.setItem(HOME_CACHE_KEY, JSON.stringify(homeData)); } catch {}
          const rawMembers = Array.isArray(homeData.members) ? homeData.members : [];
          if (rawMembers.length) {
            state.members = rawMembers.map(normMember);
          }
          if (!state.selectedMember && state.members.length) {
            const first = state.members.find((m) => (m.count || 0) > 0) || state.members[0];
            state.selectedMember = first.name;
          }
          if (state.section === "home") renderHome();
        } catch (err) {
          if (!hydratedFromCache) {
            document.getElementById("appMain").innerHTML = `<div class="loading-box">加载首页失败：${esc(err && err.message ? err.message : "网络错误")}</div>`;
          }
        } finally {
          state.homeLoading = null;
        }
      })();
      return state.homeLoading;
    }
    renderHome();
  }

  function renderHome() {
    setPageAura(state.homeGalleryGroup === "all" ? "tri" : state.homeGalleryGroup);
    const main = document.getElementById("appMain");
    const h = state.home || {};
    const sum = h.summary || {};
    const fallbackStats = h.stats || {};
    const totalMessages = sum.total_messages != null ? sum.total_messages : (fallbackStats.messages || 0);
    const totalBlogs = sum.total_blogs != null ? sum.total_blogs : (fallbackStats.blogs || 0);
    const totalMedia = sum.total_media != null ? sum.total_media : (fallbackStats.photos || 0);
    const memberCount = sum.member_count != null ? sum.member_count : (fallbackStats.members || state.members.length);
    const todayMsgs = (sum.today_stats && sum.today_stats.messages) || 0;
    const todayBlogs = (sum.today_stats && sum.today_stats.blogs) || 0;
    const dateSpan = sum.first_date && sum.last_date ? `${sum.first_date} — ${sum.last_date}` : (sum.date_span || "持续收录中");
    const lastUpdated = fmtTime(sum.last_updated || "");

    const memberGroupMap = new Map();
    (state.members || []).forEach((m) => {
      if (m.group) {
        memberGroupMap.set(m.name, m.group);
        memberGroupMap.set(m.display, m.group);
      }
    });

    const rawPics = Array.isArray(h.recent_pics) && h.recent_pics.length
      ? h.recent_pics
      : (Array.isArray(h.latest_photos) ? h.latest_photos : []);
    const allPhotos = rawPics.map((p) => normPic(p, memberGroupMap));
    const photos = allPhotos.filter((p) => {
      if (state.homeGalleryGroup === "all") return true;
      return normGroup(p.group) === state.homeGalleryGroup;
    });
    const rawHeroPics = Array.isArray(h.hero_pics) && h.hero_pics.length ? h.hero_pics : [];
    const fallbackHeroPool = allPhotos.length > 12
      ? allPhotos.slice(12)
      : (allPhotos.length > 4 ? allPhotos.slice(4) : allPhotos);
    const heroCandidates = rawHeroPics.length
      ? rawHeroPics.map((p) => normPic(p, memberGroupMap))
      : fallbackHeroPool;
    const issueCovers = [];
    const pickedHeroUrls = new Set();
    for (const gk of ["nogizaka", "sakurazaka", "hinatazaka"]) {
      const hit = heroCandidates.find((p) => p && p.url && !pickedHeroUrls.has(p.url) && normGroup(p.group) === gk);
      if (hit) {
        issueCovers.push(hit);
        pickedHeroUrls.add(hit.url);
      }
    }
    for (const cand of heroCandidates) {
      if (issueCovers.length >= 3) break;
      if (cand && cand.url && !pickedHeroUrls.has(cand.url)) {
        issueCovers.push(cand);
        pickedHeroUrls.add(cand.url);
      }
    }
    const heroUrlSet = new Set(issueCovers.map((p) => p.url).filter(Boolean));
    state.heroIssueIdx = Math.max(0, Math.min(state.heroIssueIdx || 0, Math.max(0, issueCovers.length - 1)));
    const buildHeroDeskMeta = (cov, idx) => {
      const rawGk = normGroup(cov.group);
      const gk = (rawGk === "nogizaka" || rawGk === "sakurazaka" || rawGk === "hinatazaka") ? rawGk : "nogizaka";
      const tabLbl = rawGk === "nogizaka" ? "乃木" : rawGk === "sakurazaka" ? "櫻坂" : rawGk === "hinatazaka" ? "日向" : "归档";
      const gname = groupLabel(rawGk === "other" ? gk : rawGk);
      const srcLabel = cov.source === "blog" ? "官方博客" : "消息写真";
      const member = cleanMemberLabel(cov.member || "") || gname;
      const pubRaw = String(cov.published_at || "").trim();
      const timeText = pubRaw ? pubRaw.slice(0, 16) : "";
      const caption = cleanArchiveText(String(cov.caption || "")).trim();
      const w = Number(cov.w || 0);
      const h = Number(cov.h || 0);
      const orient = (w > 0 && h > 0) ? (w / h < 0.92 ? "竖构图" : (w / h > 1.08 ? "横构图" : "方构图")) : "";
      const specDim = (w > 0 && h > 0) ? `原图 ${w} × ${h} · ${orient}` : "高清原图 · 点击放大";
      const normMemKey = (cov.member_dir || cov.member || "").replace(/[\s_　]+/g, "");
      const memRec = (state.members || []).find((m) => {
        const mk = String(m.name || m.display || "").replace(/[\s_　]+/g, "");
        return normMemKey && mk === normMemKey;
      });
      const code = formatArchiveCode(rawGk === "other" ? gk : rawGk, pubRaw, cov.id || cov.blog_id || (idx + 1));
      const specMeta = memRec && Number(memRec.count) > 0 ? `已收录 ${fmtNum(memRec.count)} 条 · ${code}` : code;
      const yrMatch = pubRaw.match(/(\d{4})[-/](\d{2})/);
      const stamp = yrMatch ? `VOL.${yrMatch[1].slice(2)} · ${yrMatch[2]}` : "ARCHIVE";
      const idxText = `${String(idx + 1).padStart(2, "0")} / ${String(issueCovers.length).padStart(2, "0")}`;
      const dynamicHtml = caption
        ? `<p class="hfl-cap">${esc(caption)}</p>`
        : `<div class="hfl-spec"><div class="hfl-spec-pill">${esc(specDim)}</div><div class="hfl-spec-meta">${esc(specMeta)}</div></div>`;
      return { gk, tabLbl, gname, srcLabel, member, timeText, caption, specDim, specMeta, stamp, idxText, dynamicHtml };
    };
    const heroDeskMetas = issueCovers.map((cov, idx) => buildHeroDeskMeta(cov, idx));
    const curDesk = heroDeskMetas[state.heroIssueIdx] || heroDeskMetas[0];
    const heroArtHtml = issueCovers.length
      ? `
        <div class="hero-art hero-sleeve-desk" id="heroArtbookStage" data-active="${state.heroIssueIdx}">
          <div class="hero-folio-label" id="heroFolioLabel" data-group="${esc(curDesk.gk)}">
            <div class="hfl-top">
              <span class="hfl-grp"><span class="gdot" data-hfl-dot style="background:${groupColor(curDesk.gk)}"></span><span data-hfl="gname">${esc(curDesk.gname)}</span> · <span data-hfl="src">${esc(curDesk.srcLabel)}</span></span>
              <span class="hfl-idx" data-hfl="code">${esc(curDesk.idxText)}</span>
            </div>
            <div class="hfl-name" data-hfl="member">${esc(curDesk.member)}</div>
            <div class="hfl-time${curDesk.timeText ? "" : " hidden"}" data-hfl="time">${esc(curDesk.timeText)}</div>
            <div class="hfl-dynamic" data-hfl="dynamic">${curDesk.dynamicHtml}</div>
            <button type="button" class="hfl-cta" id="heroFolioOpenBtn">查看高清原图 ↗</button>
          </div>
          <div class="hero-sleeve-stage" id="heroSleeveStage">
            ${issueCovers.map((cov, idx) => {
              const meta = heroDeskMetas[idx];
              const depth = (idx - state.heroIssueIdx + issueCovers.length) % issueCovers.length;
              return `
                <div class="hero-sleeve tab-slot-${idx}" data-depth="${depth}" data-hero-idx="${idx}" data-group="${esc(meta.gk)}">
                  <button type="button" class="hero-sleeve-body" data-hero-idx="${idx}" title="查看高清大图 · ${esc(meta.gname)} ${esc(meta.member)}">
                    <div class="hero-sleeve-photo">
                      <img src="${esc(cov.thumb || cov.url)}" alt="${esc(meta.member)}" />
                      <div class="hero-sleeve-sheen" aria-hidden="true"></div>
                      <span class="hero-sleeve-stamp">${esc(meta.stamp)}</span>
                      <div class="hero-sleeve-mobile-scrim">
                        <span class="gdot" style="background:${groupColor(meta.gk)}"></span>
                        <span class="hero-sleeve-mobile-name">${esc(meta.member)}</span>
                      </div>
                    </div>
                  </button>
                  <button type="button" class="hero-sleeve-tab g-tab-${esc(meta.gk)}" data-hero-tab="${idx}" aria-label="切换至 ${esc(meta.gname)}">
                    <span>${esc(meta.tabLbl)}</span>
                  </button>
                </div>
              `;
            }).join("")}
          </div>
        </div>
      `
      : `<div class="hero-art"><img src="${assets.heroCards || ""}" alt="三坂46典藏票根" /></div>`;

    let activeShowPhotos = [];
    const computeHomeGalleryPhotos = () => {
      const filtered = allPhotos.filter((p) => {
        if (state.homeGalleryGroup === "all") return true;
        return normGroup(p.group) === state.homeGalleryGroup;
      });
      const pool = filtered.filter((p) => !heroUrlSet.has(p.url));
      return (pool.length ? pool : filtered).slice(0, 12);
    };
    let showPhotos = computeHomeGalleryPhotos();
    activeShowPhotos = showPhotos;
    const buildCarouselHtml = (list = activeShowPhotos) => {
      if (!list.length) {
        return '<div class="loading-box" style="width:100%">该团体暂无最新写真</div>';
      }
      return `
        <div class="carousel-track gallery-showcase-track" id="homePhotoGrid">
          ${list.map((p, idx) => `
              <article class="showcase-card carousel-card deal-in" data-group="${esc(normGroup(p.group))}" data-pidx="${idx}" style="width:${carouselWidthStyle(p)};--deal-i:${idx}">
                <div class="toploader-sleeve">
                  <div class="showcase-thumb">
                    <img src="${esc(p.thumb || p.url)}" alt="" loading="lazy" />
                    <span class="toploader-glint" aria-hidden="true"></span>
                    <span class="toploader-sweep" aria-hidden="true"></span>
                    ${buildWashiStickerHtml(p)}
                    <span class="showcase-zoom" aria-hidden="true">${ICO_EXPAND}</span>
                  </div>
                </div>
              </article>
            `).join("")}
        </div>
      `;
    };

    const bgMap = {};
    (h.blog_groups || []).forEach((g) => {
      bgMap[normGroup(g.key || g.name)] = g;
    });
    const msgByGroup = { nogizaka: 0, sakurazaka: 0, hinatazaka: 0 };
    (state.members || []).forEach((m) => {
      const k = normGroup(m.group);
      if (k in msgByGroup) msgByGroup[k] += Number(m.count || 0);
    });

    const feed = Array.isArray(h.recent_feed) ? h.recent_feed : [];
    const latestMsgs = (
      feed.filter((x) => x.type === "msg").length
        ? feed.filter((x) => x.type === "msg")
        : (h.recent_messages || h.latest_messages || [])
    ).slice(0, 6);
    const latestBlogs = (
      Array.isArray(h.recent_blogs) && h.recent_blogs.length
        ? h.recent_blogs
        : (feed.filter((x) => x.type === "blog").length ? feed.filter((x) => x.type === "blog") : (h.latest_blogs || []))
    ).slice(0, 6);

    const msgDeltaHtml = todayMsgs > 0
      ? `持续归档 <span class="stat-delta-pill">+${todayMsgs} 今日</span>`
      : `今日 +${todayMsgs}`;
    const blogDeltaHtml = todayBlogs > 0
      ? `3 个团体 <span class="stat-delta-pill">+${todayBlogs} 今日</span>`
      : `3 个团体 · 今日 +${todayBlogs}`;

    main.innerHTML = `
      <div class="hero-vault">
      <section class="hero-card">
        <div class="hero-vertical-marginalia" aria-hidden="true">SAKAMICHI · VOL. ${esc(dateSpan.replace(/\s+/g, ""))}</div>
        <div class="hero-left">
          <div class="hero-kicker"><img src="${assets.triSlash || ''}" alt="" /><span>SAKAMICHI ARCHIVE</span></div>
          <div class="home-time-bar" id="homeTimeBar">
            <span class="home-clock-dot" aria-hidden="true"></span>
            <span class="home-jst-time" id="homeJstTime">${esc(getTokyoClockInfo().timeStr)} JST</span>
            <span class="home-jst-greet" id="homeJstGreet">${esc(getTokyoClockInfo().greeting)}</span>
            ${formatRelativeAgo(sum.last_updated || "") ? `<span class="home-heartbeat">最近入档 · ${esc(formatRelativeAgo(sum.last_updated || ""))}</span>` : ""}
          </div>
          <h1 class="hero-title">坂道<span class="hl">时光</span>归档</h1>
          <p class="hero-desc">收藏<span class="nowrap">乃木坂46</span>、<span class="nowrap">櫻坂46</span>与<span class="nowrap">日向坂46</span>的成员消息、官方博客与写真。</p>
          <div class="hero-actions">
            <button type="button" class="btn-primary" id="heroGalleryBtn">浏览写真 →</button>
            <button type="button" class="btn-link" id="heroChannelBtn">进入归档频道 ›</button>
          </div>
        </div>
        ${heroArtHtml}
      </section>

      <section class="stats-card">
        <div class="stats-grid">
          <div class="stat-cell" data-jump="messages">
            <div class="stat-label"><span class="stat-dot" style="background:#7c4da8"></span><span>Message 消息</span></div>
            <div class="stat-val">${fmtNum(totalMessages)}<span class="stat-unit">条</span></div>
            <div class="stat-sub">${memberCount} 位归档成员 · ${msgDeltaHtml}</div>
          </div>
          <div class="stat-cell" data-jump="blogs">
            <div class="stat-label"><span class="stat-dot" style="background:#e27ba6"></span><span>官方博客</span></div>
            <div class="stat-val">${fmtNum(totalBlogs)}<span class="stat-unit">篇</span></div>
            <div class="stat-sub">${blogDeltaHtml}</div>
          </div>
          <div class="stat-cell" data-jump="gallery">
            <div class="stat-label"><span class="stat-dot" style="background:#4aa8e0"></span><span>全域媒体</span></div>
            <div class="stat-val">${fmtNum(totalMedia)}<span class="stat-unit">项</span></div>
            <div class="stat-sub">消息媒体与官方博客高清写真</div>
          </div>
          <div class="stat-cell" data-jump="blogs">
            <div class="stat-label"><span class="stat-dot" style="background:var(--muted)"></span><span>归档年谱</span></div>
            <div class="stat-val span-val">${esc(dateSpan)}</div>
            <div class="stat-sub">最近更新 ${esc(lastUpdated || "实时同步")}</div>
          </div>
        </div>
        <div class="stats-foot">
          <span class="live-dot"></span>
          <span>实时监控中 · 历史消息与官方博客已同步</span>
        </div>
      </section>
      </div>

      <div id="onThisDaySlot" class="otd-slot hidden"></div>

      <section>
        <div class="sec-head">
          <div class="sec-title-wrap">
            <h2 class="sec-title"><img src="${assets.triSlash || ''}" alt="" /><span>综合写真画廊</span></h2>
            <span class="sec-en">Photo Gallery</span>
          </div>
          <div class="sec-tools">
            <div class="pill-group" id="homePhotoGroupPills">
              <button type="button" class="pill-btn ${state.homeGalleryGroup === "all" ? "active" : ""}" data-g="all">全部</button>
              <button type="button" class="pill-btn ${state.homeGalleryGroup === "nogizaka" ? "active" : ""}" data-g="nogizaka"><span class="gdot" style="background:#7c4da8"></span>乃木坂</button>
              <button type="button" class="pill-btn ${state.homeGalleryGroup === "sakurazaka" ? "active" : ""}" data-g="sakurazaka"><span class="gdot" style="background:#e27ba6"></span>櫻坂</button>
              <button type="button" class="pill-btn ${state.homeGalleryGroup === "hinatazaka" ? "active" : ""}" data-g="hinatazaka"><span class="gdot" style="background:#4aa8e0"></span>日向坂</button>
            </div>
            <div class="spread-nav-arrows${showPhotos.length > 1 ? "" : " hidden"}" id="homeSpreadArrows">
              <button type="button" class="spread-arrow" id="carPrev" aria-label="上一张">‹</button>
              <button type="button" class="spread-arrow" id="carNext" aria-label="下一张">›</button>
            </div>
            <button type="button" class="more-link" id="homeMoreGallery">查看相册 ↗</button>
          </div>
        </div>
        <div class="carousel-wrap" id="homeCarouselWrap">
          ${buildCarouselHtml(showPhotos)}
        </div>
        <div class="carousel-dots${showPhotos.length > 1 ? "" : " hidden"}" id="homeCarouselDots">${showPhotos.map((_, i) => `<button type="button" class="carousel-dot ${i === 0 ? "active" : ""}" data-dot="${i}" aria-label="第 ${i + 1} 张"></button>`).join("")}</div>
      </section>

      <section id="channelSection">
        <div class="sec-head">
          <div class="sec-title-wrap">
            <h2 class="sec-title"><img src="${assets.triSlash || ''}" alt="" /><span>三坂归档频道</span></h2>
            <span class="sec-en">GROUP CHANNELS</span>
          </div>
        </div>
        <div class="channel-grid">
          <article class="channel-card nogi" data-channel="nogizaka">
            <span class="channel-arrow" aria-hidden="true">${ICO_ARROW_UR}</span>
            <div>
              <div class="channel-en">NOGIZAKA46</div>
              <div class="channel-name">乃木坂46</div>
            </div>
            <div class="channel-stats">Message ${fmtNum(msgByGroup.nogizaka)} · 博客 ${fmtNum(bgMap.nogizaka?.total)}</div>
          </article>
          <article class="channel-card saku" data-channel="sakurazaka">
            <span class="channel-arrow" aria-hidden="true">${ICO_ARROW_UR}</span>
            <div>
              <div class="channel-en">SAKURAZAKA46</div>
              <div class="channel-name">櫻坂46</div>
            </div>
            <div class="channel-stats">Message ${fmtNum(msgByGroup.sakurazaka)} · 博客 ${fmtNum(bgMap.sakurazaka?.total)}</div>
          </article>
          <article class="channel-card hina" data-channel="hinatazaka">
            <span class="channel-arrow" aria-hidden="true">${ICO_ARROW_UR}</span>
            <div>
              <div class="channel-en">HINATAZAKA46</div>
              <div class="channel-name">日向坂46</div>
            </div>
            <div class="channel-stats">Message ${fmtNum(msgByGroup.hinatazaka)} · 博客 ${fmtNum(bgMap.hinatazaka?.total)}</div>
          </article>
        </div>
      </section>

      <section class="dual-grid">
        <div class="panel-card">
          <div class="panel-head">
            <h3 class="panel-title">最新消息动态 <span class="panel-title-en">Messages</span></h3>
            <button type="button" class="more-link" data-jump="messages">更多 →</button>
          </div>
          ${latestMsgs.map((m, idx) => {
            const mName = String(m.member_display || m.member || "").replace(/_/g, " ");
            const mGrp = m.group || memberGroupMap.get(m.member || "") || "";
            const mTime = fmtTime(m.published_at || m.time || m.date || "").slice(5, 16);
            const mText = cleanArchiveText(m.translation || m.translated_text || m.text || m.preview || "[媒体消息]");
            return `
            <div class="feed-row" data-home-midx="${idx}">
              <div class="feed-top">
                <span class="feed-author">${esc(mName)} <span style="color:var(--muted);font-weight:400">${esc(groupLabel(mGrp))}</span></span>
                <span class="feed-time">${esc(mTime)}</span>
              </div>
              <div class="feed-text">${esc(mText)}</div>
            </div>
          `;
          }).join("")}
        </div>
        <div class="panel-card">
          <div class="panel-head">
            <h3 class="panel-title">最新公式博客 <span class="panel-title-en">Blog</span></h3>
            <button type="button" class="more-link" data-jump="blogs">更多 →</button>
          </div>
          ${latestBlogs.map((b) => {
            const rawT = String(b.title || "无标题").trim();
            const zhT = String(b.title_zh || "").trim();
            const hasZh = Boolean(zhT && zhT !== rawT);
            return `
            <div class="feed-row" data-blog-id="${esc(b.id)}">
              ${hasZh ? `<div class="blog-row-title-jp">${esc(rawT)}</div>` : ""}
              <div class="feed-top">
                <span class="feed-author">${esc(hasZh ? zhT : rawT)}</span>
                <span class="feed-time">${esc(fmtTime(b.date || b.published_at || "").slice(5, 16))}</span>
              </div>
              <div class="feed-text">${esc(groupLabel(b.group || b.group_key))} · ${esc(b.author || "")}</div>
            </div>
          `;
          }).join("")}
        </div>
      </section>
    `;

    updateFooterColophon();
    renderOnThisDaySlot();
    void fetchOnThisDay();
    stopTokyoClock();
    tokyoClockTimer = setInterval(() => {
      if (state.section !== "home") { stopTokyoClock(); return; }
      const info = getTokyoClockInfo();
      const tEl = document.getElementById("homeJstTime");
      const gEl = document.getElementById("homeJstGreet");
      if (tEl) tEl.textContent = `${info.timeStr} JST`;
      if (gEl) gEl.textContent = info.greeting;
    }, 1000);
    requestAnimationFrame(() => {
      syncSpringCapsule(document.getElementById("homePhotoGroupPills"), true);
    });
    if (window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches && !prefersReducedMotion()) {
      main.querySelectorAll(".channel-card").forEach((card) => {
        card.addEventListener("pointermove", (e) => {
          const r = card.getBoundingClientRect();
          if (!r.width || !r.height) return;
          const px = (((e.clientX - r.left) / r.width) - 0.5) * 10;
          const py = (((e.clientY - r.top) / r.height) - 0.5) * 8;
          card.style.setProperty("--ch-px", `${px.toFixed(1)}px`);
          card.style.setProperty("--ch-py", `${py.toFixed(1)}px`);
        });
        card.addEventListener("pointerleave", () => {
          card.style.removeProperty("--ch-px");
          card.style.removeProperty("--ch-py");
        });
      });
    }

    document.getElementById("heroGalleryBtn")?.addEventListener("click", () => loadGallery());
    document.getElementById("heroChannelBtn")?.addEventListener("click", () => {
      document.getElementById("channelSection")?.scrollIntoView({ behavior: "smooth" });
    });
    document.getElementById("homeMoreGallery")?.addEventListener("click", () => loadGallery());
    main.querySelectorAll("[data-jump]").forEach((el) => {
      el.addEventListener("click", () => navigate(el.getAttribute("data-jump")));
    });
    const bindHomeCarousel = () => {
      stopCarouselTimer();
      const track = document.getElementById("homePhotoGrid");
      const wrap = document.getElementById("homeCarouselWrap");
      const dotsWrap = document.getElementById("homeCarouselDots");
      const arrowsEl = document.getElementById("homeSpreadArrows");
      const list = activeShowPhotos;
      if (arrowsEl) arrowsEl.classList.toggle("hidden", list.length <= 1);
      if (dotsWrap) {
        dotsWrap.classList.toggle("hidden", list.length <= 1);
        dotsWrap.innerHTML = list.length > 1
          ? list.map((_, i) => `<button type="button" class="carousel-dot ${i === 0 ? "active" : ""}" data-dot="${i}" aria-label="第 ${i + 1} 张"></button>`).join("")
          : "";
      }
      const dots = Array.from(document.querySelectorAll("#homeCarouselDots .carousel-dot"));
      state.carouselIdx = 0;
      const syncDots = (idx) => {
        state.carouselIdx = idx;
        dots.forEach((d, i) => d.classList.toggle("active", i === idx));
      };
      const scrollToCard = (idx) => {
        if (!track) return;
        const cards = track.querySelectorAll(".carousel-card");
        const target = cards[idx];
        if (!target) return;
        track.scrollTo({ left: Math.max(0, target.offsetLeft), behavior: "smooth" });
        syncDots(idx);
      };
      main.querySelectorAll("#homePhotoGrid .carousel-card").forEach((card) => {
        card.addEventListener("click", () => {
          const idx = Number(card.getAttribute("data-pidx") || 0);
          openLightbox(list, idx, card.querySelector("img") || card);
        });
        const img = card.querySelector(".showcase-thumb img");
        if (img) {
          const syncNaturalWidth = () => {
            if (img.naturalWidth > 0 && img.naturalHeight > 0) {
              card.style.width = carouselCardWidth(img.naturalWidth / img.naturalHeight);
            }
          };
          if (img.complete && img.naturalWidth > 0) {
            syncNaturalWidth();
          } else {
            img.addEventListener("load", syncNaturalWidth, { once: true });
          }
        }
      });
      if (track && list.length > 1) {
        track.addEventListener("scroll", () => {
          const cards = Array.from(track.querySelectorAll(".carousel-card"));
          let best = 0;
          let bestDist = Infinity;
          cards.forEach((c, i) => {
            const dist = Math.abs(c.offsetLeft - track.scrollLeft);
            if (dist < bestDist) { bestDist = dist; best = i; }
          });
          syncDots(best);
        }, { passive: true });
        dots.forEach((d) => d.addEventListener("click", () => scrollToCard(Number(d.getAttribute("data-dot") || 0))));
        if (wrap) {
          wrap.onmouseenter = () => { state.carouselPaused = true; };
          wrap.onmouseleave = () => { state.carouselPaused = false; };
          wrap.ontouchstart = () => { state.carouselPaused = true; };
          wrap.ontouchend = () => { state.carouselPaused = false; };
        }
        state.carouselTimer = setInterval(() => {
          if (state.section !== "home" || state.carouselPaused || document.hidden) return;
          if (!document.getElementById("lightbox").classList.contains("hidden")) return;
          const atEnd = track.scrollLeft + track.clientWidth >= track.scrollWidth - 8;
          scrollToCard(atEnd ? 0 : Math.min(list.length - 1, state.carouselIdx + 1));
        }, 4500);
      }
      const prevBtn = document.getElementById("carPrev");
      const nextBtn = document.getElementById("carNext");
      if (prevBtn) {
        prevBtn.onclick = () => {
          if (!track || list.length <= 1) return;
          if (track.scrollLeft <= 4) {
            track.scrollTo({ left: Math.max(0, track.scrollWidth - track.clientWidth), behavior: "smooth" });
          } else {
            scrollToCard(Math.max(0, state.carouselIdx - 1));
          }
        };
      }
      if (nextBtn) {
        nextBtn.onclick = () => {
          if (!track || list.length <= 1) return;
          const atEnd = track.scrollLeft + track.clientWidth >= track.scrollWidth - 8;
          scrollToCard(atEnd ? 0 : Math.min(list.length - 1, state.carouselIdx + 1));
        };
      }
    };

    const updateHomeGalleryCarousel = () => {
      activeShowPhotos = computeHomeGalleryPhotos();
      const wrap = document.getElementById("homeCarouselWrap");
      if (wrap) wrap.innerHTML = buildCarouselHtml(activeShowPhotos);
      bindHomeCarousel();
    };

    main.querySelectorAll("#homePhotoGroupPills .pill-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextGroup = btn.getAttribute("data-g") || "all";
        state.homeGalleryGroup = nextGroup;
        state.carouselIdx = 0;
        setPageAura(nextGroup === "all" ? "tri" : nextGroup);
        const pillsEl = document.getElementById("homePhotoGroupPills");
        if (pillsEl) {
          pillsEl.querySelectorAll(".pill-btn").forEach((el) => el.classList.toggle("active", el === btn));
          syncSpringCapsule(pillsEl, false);
        }
        updateHomeGalleryCarousel();
      });
    });

    // Hero Option D1: Curator's Label + Archival Acrylic Sleeve Stack
    stopHeroIssueTimer();
    const heroStage = document.getElementById("heroArtbookStage");
    const heroLabel = document.getElementById("heroFolioLabel");
    const heroSleeveStage = document.getElementById("heroSleeveStage");
    let heroDrawTimer = 0;
    let heroRecedeTimer = 0;
    let heroLabelSwapTimer = 0;
    const applyHeroLabelMeta = (m) => {
      if (!heroLabel || !m) return;
      heroLabel.dataset.group = m.gk;
      const dotEl = heroLabel.querySelector("[data-hfl-dot]");
      if (dotEl) dotEl.style.background = groupColor(m.gk);
      const setTxt = (k, val) => {
        const el = heroLabel.querySelector(`[data-hfl="${k}"]`);
        if (el) el.textContent = val;
      };
      setTxt("gname", m.gname);
      setTxt("src", m.srcLabel);
      setTxt("code", m.idxText);
      setTxt("member", m.member);
      const timeEl = heroLabel.querySelector('[data-hfl="time"]');
      if (timeEl) {
        timeEl.textContent = m.timeText;
        timeEl.classList.toggle("hidden", !m.timeText);
      }
      const dynEl = heroLabel.querySelector('[data-hfl="dynamic"]');
      if (dynEl) dynEl.innerHTML = m.dynamicHtml;
    };
    const activateHeroSleeve = (nextIdx, animatePull = true) => {
      if (!heroStage || !issueCovers.length) return;
      const total = issueCovers.length;
      const target = ((nextIdx % total) + total) % total;
      const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const shouldAnimate = animatePull && !reduceMotion;
      const isMobile = window.innerWidth <= 768;
      const stepX = isMobile ? -14 : -16;
      const stepY = isMobile ? -8 : -9;

      if (heroDrawTimer) { clearTimeout(heroDrawTimer); heroDrawTimer = 0; }
      if (heroRecedeTimer) { clearTimeout(heroRecedeTimer); heroRecedeTimer = 0; }
      if (heroLabelSwapTimer) { clearTimeout(heroLabelSwapTimer); heroLabelSwapTimer = 0; }

      const sleeves = Array.from(heroStage.querySelectorAll(".hero-sleeve"));
      const prevDepths = new Map();
      sleeves.forEach((slv) => {
        prevDepths.set(slv, Number(slv.dataset.depth || 0));
        slv.classList.remove("is-drawing", "is-receding");
      });

      state.heroIssueIdx = target;
      heroStage.dataset.active = String(target);

      let drawingSlv = null;
      sleeves.forEach((slv) => {
        const sIdx = Number(slv.getAttribute("data-hero-idx") || 0);
        const prevDepth = prevDepths.get(slv) || 0;
        const newDepth = (sIdx - target + total) % total;
        slv.dataset.depth = String(newDepth);
        if (shouldAnimate && sIdx === target && prevDepth > 0) {
          slv.style.setProperty("--pull-from-x", `${stepX * prevDepth}px`);
          slv.style.setProperty("--pull-from-y", `${stepY * prevDepth}px`);
          drawingSlv = slv;
        } else if (shouldAnimate && prevDepth === 0 && sIdx !== target) {
          slv.classList.add("is-receding");
        }
      });

      if (drawingSlv) {
        void drawingSlv.offsetWidth;
        drawingSlv.classList.add("is-drawing");
        const cleanupDraw = () => {
          drawingSlv.classList.remove("is-drawing");
          drawingSlv.style.removeProperty("--pull-from-x");
          drawingSlv.style.removeProperty("--pull-from-y");
        };
        drawingSlv.addEventListener("animationend", (ev) => {
          if (ev.animationName === "heroSleeveDrawIn") cleanupDraw();
        }, { once: true });
        heroDrawTimer = setTimeout(() => {
          heroDrawTimer = 0;
          cleanupDraw();
        }, 620);
        heroRecedeTimer = setTimeout(() => {
          heroRecedeTimer = 0;
          sleeves.forEach((s) => s.classList.remove("is-receding"));
        }, 600);
      }

      const nextMeta = heroDeskMetas[target];
      if (heroLabel && nextMeta) {
        if (shouldAnimate) {
          heroLabel.classList.add("is-swapping");
          heroLabelSwapTimer = setTimeout(() => {
            heroLabelSwapTimer = 0;
            applyHeroLabelMeta(nextMeta);
            requestAnimationFrame(() => heroLabel.classList.remove("is-swapping"));
          }, 110);
        } else {
          heroLabel.classList.remove("is-swapping");
          applyHeroLabelMeta(nextMeta);
        }
      }
    };
    const openActiveHeroLightbox = () => {
      if (!issueCovers.length) return;
      const curIdx = state.heroIssueIdx || 0;
      const activeImg = heroStage?.querySelector(`.hero-sleeve[data-hero-idx="${curIdx}"] img`) || heroStage;
      openLightbox(issueCovers, curIdx, activeImg);
    };
    main.querySelectorAll("#heroArtbookStage .hero-sleeve-tab").forEach((tab) => {
      tab.addEventListener("click", (e) => {
        e.stopPropagation();
        const idx = Number(tab.getAttribute("data-hero-tab") || 0);
        if (idx !== state.heroIssueIdx) {
          activateHeroSleeve(idx, true);
        }
      });
    });
    main.querySelectorAll("#heroArtbookStage .hero-sleeve-body").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.getAttribute("data-hero-idx") || 0);
        if (idx === state.heroIssueIdx) {
          openLightbox(issueCovers, idx, btn.querySelector("img") || btn);
        } else {
          activateHeroSleeve(idx, true);
        }
      });
    });
    const heroFolioOpenBtn = document.getElementById("heroFolioOpenBtn");
    if (heroFolioOpenBtn) heroFolioOpenBtn.addEventListener("click", openActiveHeroLightbox);
    if (heroSleeveStage) {
      let swipeStartX = null;
      heroSleeveStage.addEventListener("pointerdown", (e) => { swipeStartX = e.clientX; });
      heroSleeveStage.addEventListener("pointerup", (e) => {
        if (swipeStartX === null) return;
        const dx = e.clientX - swipeStartX;
        swipeStartX = null;
        if (Math.abs(dx) > 38) {
          activateHeroSleeve((state.heroIssueIdx || 0) + (dx < 0 ? 1 : -1), true);
        }
      });
      heroSleeveStage.querySelectorAll("img").forEach((imgEl, idx) => {
        const syncSpecDim = () => {
          const cov = issueCovers[idx];
          const meta = heroDeskMetas[idx];
          if (!cov || !meta || (cov.w > 0 && cov.h > 0) || !imgEl.naturalWidth || !imgEl.naturalHeight) return;
          cov.w = imgEl.naturalWidth;
          cov.h = imgEl.naturalHeight;
          const refreshed = buildHeroDeskMeta(cov, idx);
          heroDeskMetas[idx] = refreshed;
          if (idx === state.heroIssueIdx && heroLabel) {
            const dynEl = heroLabel.querySelector('[data-hfl="dynamic"]');
            if (dynEl) dynEl.innerHTML = refreshed.dynamicHtml;
          }
        };
        if (imgEl.complete && imgEl.naturalWidth > 0) syncSpecDim();
        else imgEl.addEventListener("load", syncSpecDim, { once: true });
      });
    }

    // Equal-height variable-width moving carousel wiring
    bindHomeCarousel();
    main.querySelectorAll("[data-channel]").forEach((el) => {
      el.addEventListener("click", () => {
        state.blogGroup = el.getAttribute("data-channel") || "all";
        state.blogAuthor = "";
        loadBlogs(true);
      });
    });
    main.querySelectorAll("[data-home-midx]").forEach((el) => {
      el.addEventListener("click", () => {
        const m = latestMsgs[Number(el.getAttribute("data-home-midx"))];
        if (!m) return;
        const resolved = resolveMemberName(m.member || m.member_display || "");
        const ts = fmtTime(m.published_at || m.time || m.date || "");
        if (resolved) state.selectedMember = resolved;
        state.selectedMonth = ts.length >= 7 ? ts.slice(0, 7) : "";
        state.selectedDate = "";
        state.msgType = "";
        state.msgQuery = "";
        state.jumpMsgId = String(m.id || "");
        loadMessages(true);
      });
    });
    main.querySelectorAll("[data-blog-id]").forEach((el) => {
      el.addEventListener("click", () => openBlogById(el.getAttribute("data-blog-id")));
    });
  }

  // ---------------- GROUPED MEMBER / AUTHOR PICKER ----------------
  let activeGmCleanup = null;
  function closeActiveGm() {
    if (activeGmCleanup) { activeGmCleanup(); activeGmCleanup = null; }
  }

  function mountGroupedSelect(containerId, cfg) {
    const host = document.getElementById(containerId);
    if (!host) return;
    const {
      options = [],
      value = "",
      allowAll = false,
      allLabel = "全部成员",
      unit = "",
      triggerText = "",
      loading = false,
      loadingLabel = "正在加载…",
      onChange = () => {},
    } = cfg;

    const oldPop = host.querySelector("[data-gm-pop]");
    const oldSearch = host.querySelector("[data-gm-search]");
    const wasOpen = Boolean(oldPop && !oldPop.classList.contains("hidden"));
    const prevQuery = oldSearch ? oldSearch.value : "";
    if (wasOpen) closeActiveGm();

    const currentOpt = options.find((o) => o.value === value);
    const displayLabel = triggerText || (
      currentOpt
        ? `${currentOpt.label}${currentOpt.count ? ` (${currentOpt.count}${unit})` : ""}`
        : allLabel
    );

    host.innerHTML = `
      <div class="gm-wrap">
        <button type="button" class="gm-trigger" data-gm-btn>
          <span class="gm-trigger-label">${esc(displayLabel)}</span>
          <span style="opacity:.65;font-size:11px;">▾</span>
        </button>
        <div class="gm-pop hidden" data-gm-pop>
          <div class="gm-search-box">
            <input type="search" class="gm-search-input" data-gm-search placeholder="搜索成员 / 作者…" />
          </div>
          <div class="gm-list" data-gm-list></div>
        </div>
      </div>
    `;

    const btn = host.querySelector("[data-gm-btn]");
    const pop = host.querySelector("[data-gm-pop]");
    const searchInput = host.querySelector("[data-gm-search]");
    const listEl = host.querySelector("[data-gm-list]");
    const collapsedGroups = {};

    function renderList(kw) {
      if (loading && options.length === 0) {
        listEl.innerHTML = `<div style="padding:18px;text-align:center;color:var(--muted);font-size:12px;">${esc(loadingLabel)}</div>`;
        return;
      }
      const q = (kw || "").trim().toLowerCase();
      const buckets = { nogizaka: [], sakurazaka: [], hinatazaka: [], other: [] };
      options.forEach((o) => {
        if (q && !o.label.toLowerCase().includes(q) && !o.value.toLowerCase().includes(q)) return;
        const g = normGroup(o.group);
        (buckets[g] || buckets.other).push(o);
      });
      const groupDefs = [
        ["nogizaka", "乃木坂46", "#7c4da8"],
        ["sakurazaka", "櫻坂46", "#e27ba6"],
        ["hinatazaka", "日向坂46", "#4aa8e0"],
        ["other", "运营 / 其他", "#767087"],
      ];
      let html = "";
      if (allowAll && !q) {
        html += `<button type="button" class="gm-opt ${!value ? "active" : ""}" data-gm-val=""><span>${esc(allLabel)}</span><span class="gm-opt-cnt">${options.length}</span></button>`;
      }
      let any = false;
      groupDefs.forEach(([gk, glabel, gcol]) => {
        const arr = buckets[gk];
        if (!arr.length) return;
        any = true;
        const isCol = !q && Boolean(collapsedGroups[gk]);
        html += `
          <button type="button" class="gm-group-hd" data-gm-g="${gk}">
            <span class="gm-group-left"><span class="gdot" style="background:${gcol}"></span><span>${glabel} (${arr.length})</span></span>
            <span>${isCol ? "▸" : "▾"}</span>
          </button>
        `;
        if (!isCol) {
          arr.forEach((o) => {
            html += `<button type="button" class="gm-opt ${o.value === value ? "active" : ""}" data-gm-val="${esc(o.value)}"><span>${esc(o.label)}</span>${o.count ? `<span class="gm-opt-cnt">${o.count}${unit}</span>` : ""}</button>`;
          });
        }
      });
      if (!any) {
        html += '<div style="padding:18px;text-align:center;color:var(--muted);font-size:12px;">无匹配结果</div>';
      }
      listEl.innerHTML = html;
      listEl.querySelectorAll("[data-gm-g]").forEach((gh) => {
        gh.addEventListener("click", (e) => {
          e.stopPropagation();
          const gk = gh.getAttribute("data-gm-g");
          collapsedGroups[gk] = !collapsedGroups[gk];
          renderList(searchInput.value);
        });
      });
      listEl.querySelectorAll("[data-gm-val]").forEach((optEl) => {
        optEl.addEventListener("click", () => {
          const picked = optEl.getAttribute("data-gm-val") || "";
          closeActiveGm();
          onChange(picked);
        });
      });
    }

    function openPopover(initialQuery) {
      closeActiveGm();
      pop.classList.remove("hidden");
      btn.classList.add("open");
      if (typeof initialQuery === "string") searchInput.value = initialQuery;
      renderList(searchInput.value);
      setTimeout(() => searchInput.focus(), 20);
      const onDocClick = (ev) => {
        if (!host.contains(ev.target)) closeActiveGm();
      };
      const onKey = (ev) => {
        if (ev.key === "Escape") closeActiveGm();
      };
      trackDoc("click", onDocClick);
      trackDoc("keydown", onKey);
      activeGmCleanup = () => {
        pop.classList.add("hidden");
        btn.classList.remove("open");
        document.removeEventListener("click", onDocClick);
        document.removeEventListener("keydown", onKey);
      };
    }

    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = pop.classList.contains("hidden");
      if (!willOpen) { closeActiveGm(); return; }
      openPopover("");
    });

    searchInput.addEventListener("input", () => renderList(searchInput.value));
    if (wasOpen) openPopover(prevQuery);
  }

  // ---------------- INFINITE SCROLL LAZY LOADER ----------------
  let scrollObserver = null;
  let scrollObserverTarget = null;
  function setLoadMoreButtonState(btnId, mode, defaultLabel) {
    const btn = document.getElementById(btnId);
    if (!btn) return;
    if (mode === "loading") {
      btn.disabled = true;
      btn.classList.add("is-loading");
      btn.setAttribute("aria-busy", "true");
      btn.textContent = "加载中…";
    } else if (mode === "error") {
      btn.disabled = false;
      btn.classList.remove("is-loading");
      btn.removeAttribute("aria-busy");
      btn.textContent = "加载失败，点击重试";
    } else {
      btn.disabled = false;
      btn.classList.remove("is-loading");
      btn.removeAttribute("aria-busy");
      btn.textContent = defaultLabel;
    }
  }
  function attachInfiniteScroll(sentinelId, onHit) {
    if (scrollObserver) { scrollObserver.disconnect(); scrollObserver = null; }
    scrollObserverTarget = null;
    const el = document.getElementById(sentinelId);
    if (!el || typeof IntersectionObserver === "undefined") return;
    scrollObserverTarget = { sentinelId, onHit };
    scrollObserver = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting) && !state.loadingMore && !state.lastLoadMoreError) {
        onHit();
      }
    }, { rootMargin: "320px" });
    scrollObserver.observe(el);
  }
  function recheckInfiniteScroll() {
    if (!scrollObserver || !scrollObserverTarget || state.loadingMore || state.lastLoadMoreError) return;
    const sentinelId = scrollObserverTarget.sentinelId;
    const raf = typeof window.requestAnimationFrame === "function"
      ? window.requestAnimationFrame.bind(window)
      : (cb) => window.setTimeout(cb, 16);
    raf(() => {
      if (!scrollObserver || !scrollObserverTarget || state.loadingMore || state.lastLoadMoreError) return;
      if (scrollObserverTarget.sentinelId !== sentinelId) return;
      const el = document.getElementById(sentinelId);
      if (!el) return;
      try {
        scrollObserver.unobserve(el);
        scrollObserver.observe(el);
      } catch (_) {}
    });
  }

  // ---------------- MEDIA FOCUS & VISIBILITY AUTO-PAUSE ----------------
  const MEDIA_VISIBILITY_THRESHOLD = 0.25;
  let mediaObserver = null;
  let videoPreloadObserver = null;
  const observedMediaTargets = new Map();
  let mediaFallbackBound = false;
  let mediaFallbackFrame = 0;

  function ensureVideoPreloadObserver() {
    if (typeof IntersectionObserver !== "function") return null;
    if (!videoPreloadObserver) {
      videoPreloadObserver = new IntersectionObserver((entries, obs) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const video = entry.target;
          if (video && video.tagName === "VIDEO" && video.getAttribute("data-lazy-video") === "1") {
            try { video.preload = "metadata"; } catch (_) {}
            video.removeAttribute("data-lazy-video");
          }
          try { obs.unobserve(video); } catch (_) {}
        }
      }, { rootMargin: "400px" });
    }
    return videoPreloadObserver;
  }

  function observeLazyVideo(video) {
    if (!video || video.tagName !== "VIDEO" || video.getAttribute("data-lazy-video") !== "1") return;
    const observer = ensureVideoPreloadObserver();
    if (observer) {
      observer.observe(video);
    } else {
      try { video.preload = "metadata"; } catch (_) {}
      video.removeAttribute("data-lazy-video");
    }
  }

  function isMediaInFullscreenOrPiP(media) {
    if (!media) return false;
    const fsEl = document.fullscreenElement || document.webkitFullscreenElement || null;
    if (fsEl && (fsEl === media || (typeof fsEl.contains === "function" && fsEl.contains(media)))) {
      return true;
    }
    if (document.pictureInPictureElement && document.pictureInPictureElement === media) {
      return true;
    }
    return false;
  }

  function pauseMediaEl(media, { force = false } = {}) {
    if (!media || typeof media.pause !== "function" || media.paused) return;
    if (!force && isMediaInFullscreenOrPiP(media)) return;
    try {
      media.pause();
    } catch (_) {}
  }

  function pauseAllActiveMedia(except = null, { force = false } = {}) {
    const scope = document.getElementById("appMain") || document;
    scope.querySelectorAll("video, audio").forEach((media) => {
      if (media !== except) pauseMediaEl(media, { force });
    });
    for (const media of observedMediaTargets.values()) {
      if (media !== except) pauseMediaEl(media, { force });
    }
  }

  function isElementMostlyVisible(el) {
    if (!el || typeof el.getBoundingClientRect !== "function") return false;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return false;
    const vw = window.innerWidth || document.documentElement.clientWidth || 0;
    const vh = window.innerHeight || document.documentElement.clientHeight || 0;
    const visW = Math.max(0, Math.min(rect.right, vw) - Math.max(rect.left, 0));
    const visH = Math.max(0, Math.min(rect.bottom, vh) - Math.max(rect.top, 0));
    return (visW * visH) / (rect.width * rect.height) >= MEDIA_VISIBILITY_THRESHOLD;
  }

  function scheduleMediaVisibilityFallback() {
    if (mediaFallbackFrame) return;
    const raf = typeof window.requestAnimationFrame === "function"
      ? window.requestAnimationFrame.bind(window)
      : (cb) => window.setTimeout(cb, 16);
    mediaFallbackFrame = raf(() => {
      mediaFallbackFrame = 0;
      for (const [target, media] of observedMediaTargets.entries()) {
        if (!isElementMostlyVisible(target)) {
          pauseMediaEl(media);
        }
      }
    });
  }

  function ensureMediaObserver() {
    if (typeof IntersectionObserver === "function") {
      if (!mediaObserver) {
        mediaObserver = new IntersectionObserver((entries) => {
          for (const entry of entries) {
            if (!entry.isIntersecting || entry.intersectionRatio < MEDIA_VISIBILITY_THRESHOLD) {
              const media = observedMediaTargets.get(entry.target);
              if (media) pauseMediaEl(media);
            }
          }
        }, { threshold: [0, MEDIA_VISIBILITY_THRESHOLD] });
      }
      return mediaObserver;
    }
    if (!mediaFallbackBound) {
      mediaFallbackBound = true;
      trackWin("scroll", scheduleMediaVisibilityFallback, { passive: true });
      trackWin("resize", scheduleMediaVisibilityFallback, { passive: true });
    }
    return null;
  }

  function observeMessageMedia(media) {
    if (!media || (media.tagName !== "VIDEO" && media.tagName !== "AUDIO")) return;
    const target = media.tagName === "AUDIO" ? (media.closest(".msg-voice-card") || media) : media;
    if (observedMediaTargets.has(target)) return;
    observedMediaTargets.set(target, media);
    const observer = ensureMediaObserver();
    if (observer) {
      observer.observe(target);
    } else {
      scheduleMediaVisibilityFallback();
    }
  }

  function clearMediaObservers() {
    if (mediaObserver) {
      for (const target of observedMediaTargets.keys()) {
        try { mediaObserver.unobserve(target); } catch (_) {}
      }
    }
    observedMediaTargets.clear();
    if (videoPreloadObserver) {
      try { videoPreloadObserver.disconnect(); } catch (_) {}
      videoPreloadObserver = null;
    }
  }

  let msgTimelineScrollCleanup = null;
  let timelinePinKey = "";
  let timelinePinUntil = 0;
  function clearTimelineScrollSpy() {
    if (msgTimelineScrollCleanup) {
      msgTimelineScrollCleanup();
      msgTimelineScrollCleanup = null;
    }
  }

  trackDoc("visibilitychange", () => {
    if (document.hidden || document.visibilityState !== "visible") {
      pauseAllActiveMedia(null, { force: true });
    }
  });
  trackWin("pagehide", () => pauseAllActiveMedia(null, { force: true }));
  trackWin("blur", () => pauseAllActiveMedia(null, { force: false }));

  // ---------------- MESSAGES ----------------
  function getMsgCalendarCacheKey() {
    return `${state.selectedMember}::${state.msgType || "all"}::${state.msgFavOnly ? "fav" : "all"}`;
  }

  function invalidateFavCalendarCache(member) {
    const prefix = `${member}::`;
    Object.keys(state.msgCalendarCache).forEach((k) => {
      if (k.startsWith(prefix) && k.endsWith("::fav")) {
        delete state.msgCalendarCache[k];
      }
    });
  }

  async function fetchMsgCalendarDays(signal) {
    if (!state.selectedMember || state.msgQuery.trim()) return null;
    const key = getMsgCalendarCacheKey();
    if (state.msgCalendarCache[key]) return state.msgCalendarCache[key];
    const tp = state.msgType ? `&type=${encodeURIComponent(state.msgType)}` : "";
    const favParam = state.msgFavOnly ? "&favorite=1" : "";
    const url = `/api/archive/calendar?member=${encodeURIComponent(state.selectedMember)}${tp}${favParam}`;
    try {
      const res = await api(url, signal ? { signal } : undefined);
      const days = res && res.days && typeof res.days === "object" ? res.days : {};
      state.msgCalendarCache[key] = days;
      return days;
    } catch {
      return null;
    }
  }

  function buildMessagesPageUrl(pageNum, perPage = 30) {
    const parts = state.selectedMonth.split("-");
    const ym = `&year=${Number(parts[0])}&month=${Number(parts[1])}`;
    const tp = state.msgType ? `&type=${encodeURIComponent(state.msgType)}` : "";
    const favParam = state.msgFavOnly ? "&favorite=1" : "";
    return `/api/archive/messages?member=${encodeURIComponent(state.selectedMember)}&page=${pageNum}&per_page=${perPage}&order=${state.msgOrder}${ym}${tp}${favParam}`;
  }

  function buildMonthRailDays(loadedAnchors) {
    if (state.msgQuery.trim() || state.selectedDate || !state.selectedMonth) return loadedAnchors;
    const daysMap = state.msgCalendarCache[getMsgCalendarCacheKey()];
    if (!daysMap) return loadedAnchors;
    const merged = new Map();
    const prefix = `${state.selectedMonth}-`;
    Object.entries(daysMap).forEach(([isoKey, cnt]) => {
      if (!isoKey.startsWith(prefix) || Number(cnt) <= 0) return;
      const dotKey = isoKey.replace(/-/g, ".");
      merged.set(dotKey, { key: dotKey, shortLabel: dotKey.slice(5), count: Number(cnt) || 0 });
    });
    (loadedAnchors || []).forEach((d) => {
      if (d && d.key && !merged.has(d.key)) merged.set(d.key, d);
    });
    const list = Array.from(merged.values());
    if (!list.length) return loadedAnchors;
    list.sort((a, b) => (state.msgOrder === "asc" ? a.key.localeCompare(b.key) : b.key.localeCompare(a.key)));
    return list;
  }

  function setActiveTimelineDay(key) {
    if (!key) return;
    const rail = document.getElementById("msgTimelineRail");
    if (!rail) return;
    rail.querySelectorAll(".tl-day").forEach((el) => {
      const isMatch = (el.getAttribute("data-tl-day") || "") === key;
      el.classList.toggle("active", isMatch);
      if (isMatch && rail.scrollHeight > rail.clientHeight) {
        el.scrollIntoView({ block: "nearest" });
      }
    });
  }

  function findClosestDateAnchor(main, targetKey) {
    const exact = main.querySelector(`.msg-day-group[data-msg-date-anchor="${targetKey}"]`)
      || main.querySelector(`[data-msg-date-anchor="${targetKey}"]`);
    if (exact) return exact;
    const all = Array.from(main.querySelectorAll(".msg-day-group[data-msg-date-anchor]"));
    if (!all.length) return null;
    const isAsc = state.msgOrder === "asc";
    for (const el of all) {
      const k = el.getAttribute("data-msg-date-anchor") || "";
      if (isAsc ? k >= targetKey : k <= targetKey) return el;
    }
    return all[all.length - 1];
  }

  async function jumpToTimelineDay(targetKey, btnEl) {
    if (!targetKey) return;
    const main = document.getElementById("appMain");
    if (!main) return;
    const exact = main.querySelector(`.msg-day-group[data-msg-date-anchor="${targetKey}"]`)
      || main.querySelector(`[data-msg-date-anchor="${targetKey}"]`);
    if (exact) {
      timelinePinKey = targetKey;
      timelinePinUntil = Date.now() + 2000;
      exact.scrollIntoView({ behavior: "smooth", block: "start" });
      setActiveTimelineDay(targetKey);
      return;
    }
    if (!state.msgHasMore || state.msgQuery.trim() || state.selectedDate) {
      const closest = findClosestDateAnchor(main, targetKey);
      const resolvedKey = closest?.getAttribute("data-msg-date-anchor") || targetKey;
      timelinePinKey = resolvedKey;
      timelinePinUntil = Date.now() + 2000;
      closest?.scrollIntoView({ behavior: "smooth", block: "start" });
      setActiveTimelineDay(resolvedKey);
      return;
    }

    const jumpVer = ++state.dayJumpVer;
    const reqVer = state.msgReqVer;
    const lmToken = ++state.loadMoreVer;
    const prevLen = state.messages.length;
    document.querySelectorAll("#msgTimelineRail .tl-day.is-loading").forEach((el) => {
      el.classList.remove("is-loading");
      el.removeAttribute("aria-busy");
    });
    if (btnEl) {
      btnEl.classList.add("is-loading");
      btnEl.setAttribute("aria-busy", "true");
    }
    state.loadingMore = true;
    state.lastLoadMoreError = false;

    try {
      const daysMap = state.msgCalendarCache[getMsgCalendarCacheKey()];
      let estPage = state.msgPage + 1;
      if (daysMap && state.selectedMonth) {
        const prefix = `${state.selectedMonth}-`;
        const targetIso = targetKey.replace(/\./g, "-");
        const sortedDays = Object.entries(daysMap)
          .filter(([k, cnt]) => k.startsWith(prefix) && Number(cnt) > 0)
          .sort(([a], [b]) => (state.msgOrder === "asc" ? a.localeCompare(b) : b.localeCompare(a)));
        let cumCount = 0;
        for (const [k, cnt] of sortedDays) {
          cumCount += Number(cnt) || 0;
          if (k === targetIso || (state.msgOrder === "asc" ? k > targetIso : k < targetIso)) {
            break;
          }
        }
        if (cumCount > 0) {
          estPage = Math.max(state.msgPage + 1, Math.min(state.msgTotalPages, Math.ceil(cumCount / 30)));
        }
      }

      const loadedHasTargetOrPassed = () => {
        if (!state.messages.length) return false;
        let lastKey = "";
        for (const m of state.messages) {
          const dk = formatMsgDateDivider(m.published_at || m.time || m.created_at || "").key;
          if (dk === targetKey) return true;
          if (dk) lastKey = dk;
        }
        if (!lastKey) return false;
        return state.msgOrder === "asc" ? lastKey > targetKey : lastKey < targetKey;
      };

      const fetchPagesBatch = async (startPage, endPage, chunkSize) => {
        for (let p = startPage; p <= endPage; p += chunkSize) {
          if (!state.msgHasMore) break;
          const pages = [];
          for (let pg = p; pg <= Math.min(endPage, p + chunkSize - 1); pg += 1) {
            pages.push(pg);
          }
          const results = await Promise.all(pages.map((pg) => api(buildMessagesPageUrl(pg, 30))));
          if (jumpVer !== state.dayJumpVer || reqVer !== state.msgReqVer) return false;
          for (let i = 0; i < results.length; i += 1) {
            const res = results[i] || {};
            const rows = res.messages || res.items || res.results || [];
            state.messages = state.messages.concat(rows);
            state.msgPage = pages[i];
            if (res.total_pages) {
              state.msgTotalPages = Math.max(state.msgTotalPages, Number(res.total_pages) || 1);
            }
            state.msgHasMore = Boolean((res.total_pages && res.total_pages > state.msgPage) || res.has_more);
            if (!state.msgHasMore) break;
          }
        }
        return true;
      };

      const okInitial = await fetchPagesBatch(state.msgPage + 1, estPage, 4);
      if (!okInitial) return;

      while (state.msgHasMore && !loadedHasTargetOrPassed() && state.msgPage < state.msgTotalPages) {
        const okExtra = await fetchPagesBatch(state.msgPage + 1, Math.min(state.msgTotalPages, state.msgPage + 2), 2);
        if (!okExtra) return;
      }

      if (jumpVer !== state.dayJumpVer || reqVer !== state.msgReqVer) return;
      const prevY = window.scrollY;
      if (main.querySelector(".msg-list") && state.messages.length >= prevLen) {
        appendMessages(state.messages.slice(prevLen), prevLen);
      } else {
        renderMessages();
      }
      window.scrollTo({ top: prevY, behavior: "instant" });

      const nextMain = document.getElementById("appMain");
      const targetEl = nextMain ? findClosestDateAnchor(nextMain, targetKey) : null;
      const resolvedKey = targetEl?.getAttribute("data-msg-date-anchor") || targetKey;
      timelinePinKey = resolvedKey;
      timelinePinUntil = Date.now() + 2000;
      targetEl?.scrollIntoView({ behavior: "smooth", block: "start" });
      setActiveTimelineDay(resolvedKey);
    } catch {
      if (jumpVer === state.dayJumpVer && reqVer === state.msgReqVer) {
        showToast("加载目标日期消息失败，请重试", true);
      }
    } finally {
      if (jumpVer === state.dayJumpVer && lmToken === state.loadMoreVer) {
        state.loadingMore = false;
      }
      if (btnEl) {
        btnEl.classList.remove("is-loading");
        btnEl.removeAttribute("aria-busy");
      }
      document.querySelectorAll("#msgTimelineRail .tl-day.is-loading").forEach((el) => {
        el.classList.remove("is-loading");
        el.removeAttribute("aria-busy");
      });
    }
  }

  async function loadMessages(reset = true) {
    setActiveNav("messages");
    if (!reset && state.loadingMore) return;
    const ver = ++state.msgReqVer;
    const lmToken = ++state.loadMoreVer;
    const nextPage = reset ? 1 : state.msgPage + 1;
    const main = document.getElementById("appMain");
    if (reset) {
      state.dayJumpVer += 1;
      state.msgTotalPages = 1;
      timelinePinUntil = 0;
      const slot = ensureMessagesShell();
      if (!state.members.length) {
        state.membersLoading = true;
      }
      syncMessagesFilterBar(false);
      if (slot) {
        if (!slot.querySelector(".msg-layout")) {
          renderSlotSkeleton(slot, "messages");
        } else {
          slot.classList.add("is-slot-loading");
        }
      }
    } else {
      state.loadingMore = true;
      state.lastLoadMoreError = false;
      setLoadMoreButtonState("msgMoreBtn", "loading", "加载更多消息");
    }
    const signal = reset ? resetAbortSignal() : resetLoadMoreAbortSignal();
    try {
      if (!state.members.length) {
        state.membersLoading = true;
        try {
          const m = await api("/api/archive/members").catch(() => ({ members: [] }));
          state.members = (m.members || []).map(normMember);
        } finally {
          state.membersLoading = false;
          if (state.section === "messages") {
            syncMessagesFilterBar(true);
          }
        }
      }
      if (!state.selectedMember && state.members.length) {
        const first = state.members.find((m) => (m.count || 0) > 0) || state.members[0];
        state.selectedMember = first.name;
      }
      if (reset) {
        state.msgPage = 1;
        state.messages = [];
        const monthsUrl = archiveMonthsUrl(state.selectedMember, state.msgType, state.msgFavOnly);
        const cachedMonths = state.monthsCache[monthsUrl];
        if (cachedMonths) {
          state.months = cachedMonths;
        } else {
          const mo = await api(monthsUrl, signal ? { signal } : undefined).catch((err) => {
            if (err && err.name === "AbortError") throw err;
            return { months: [] };
          });
          if (ver !== state.msgReqVer) return;
          state.months = mo.months || [];
          state.monthsCache[monthsUrl] = state.months;
        }
        const availableKeys = state.months.map(monthKey).filter(Boolean);
        if (!state.selectedMonth || !availableKeys.includes(state.selectedMonth)) {
          state.selectedMonth = availableKeys[0] || "";
        }
        syncMessagesFilterBar(true);
      }
      if (!state.msgQuery.trim() && !state.selectedMonth) {
        state.msgPage = 1;
        state.messages = [];
        state.msgHasMore = false;
        renderMessages();
        return;
      }
      let url;
      const favParam = state.msgFavOnly ? "&favorite=1" : "";
      if (state.msgQuery.trim()) {
        const tp = state.msgType ? `&type=${encodeURIComponent(state.msgType)}` : "";
        url = `/api/archive/search?member=${encodeURIComponent(state.selectedMember)}&q=${encodeURIComponent(state.msgQuery.trim())}&page=${nextPage}&order=${state.msgOrder}${tp}${favParam}`;
      } else {
        url = buildMessagesPageUrl(nextPage, state.selectedDate ? 120 : 30);
      }
      let data;
      if (reset && !state.msgQuery.trim() && !state.selectedDate) {
        [data] = await Promise.all([api(url, signal ? { signal } : undefined), fetchMsgCalendarDays(signal)]);
      } else {
        data = await api(url, signal ? { signal } : undefined);
      }
      if (ver !== state.msgReqVer) return;
      let rows = data.messages || data.items || data.results || [];
      if (state.selectedDate) {
        rows = rows.filter((m) => String(m.published_at || m.time || m.created_at || "").startsWith(state.selectedDate));
      }
      const prevLen = reset ? 0 : state.messages.length;
      state.msgPage = nextPage;
      state.messages = reset ? rows : state.messages.concat(rows);
      state.msgTotalPages = Math.max(1, Number(data.total_pages) || state.msgTotalPages || 1);
      state.msgHasMore = !state.selectedDate && Boolean((data.total_pages && data.total_pages > state.msgPage) || data.has_more);
      if (reset) {
        if (!state._restoreFocusId && !state.jumpMsgId) {
          window.scrollTo({ top: 0, behavior: "instant" });
        }
        state._restoreFocusId = "";
        renderMessages();
      } else {
        appendMessages(rows, prevLen);
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (ver !== state.msgReqVer) return;
      if (!reset) {
        state.lastLoadMoreError = true;
        setLoadMoreButtonState("msgMoreBtn", "error", "加载更多消息");
        showToast("加载更多消息失败，请点击重试", true);
        return;
      }
      const slot = document.getElementById("msgContentSlot") || main;
      if (slot) {
        slot.classList.remove("is-slot-loading");
        slot.innerHTML = `<div class="loading-box">加载消息失败：${esc(err && err.message ? err.message : "网络错误")}</div>`;
      }
    } finally {
      if (lmToken === state.loadMoreVer) {
        state.loadingMore = false;
      }
    }
  }

  function formatMsgDateDivider(rawTime) {
    const m = String(rawTime || "").match(/(\d{4})[-/](\d{2})[-/](\d{2})/);
    if (!m) return { key: "", label: "" };
    const key = `${m[1]}.${m[2]}.${m[3]}`;
    const dt = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
    const weekdays = ["星期日", "星期一", "星期二", "星期三", "星期四", "星期五", "星期六"];
    const w = Number.isNaN(dt.getTime()) ? "" : weekdays[dt.getDay()];
    return { key, label: w ? `${key} · ${w}` : key };
  }

  function groupVoiceBadge(group) {
    const k = normGroup(group);
    if (k === "nogizaka") return "NOGIZAKA46 VOICE";
    if (k === "sakurazaka") return "SAKURAZAKA46 VOICE";
    if (k === "hinatazaka") return "HINATAZAKA46 VOICE";
    return "MEMBER VOICE";
  }

  function groupFilmBadge(group) {
    const k = normGroup(group);
    if (k === "nogizaka") return "NOGIZAKA46 FILM";
    if (k === "sakurazaka") return "SAKURAZAKA46 FILM";
    if (k === "hinatazaka") return "HINATAZAKA46 FILM";
    return "MEMBER FILM";
  }

  function groupPhotoBadge(group) {
    const k = normGroup(group);
    if (k === "nogizaka") return "PHOTO · 乃木坂46";
    if (k === "sakurazaka") return "PHOTO · 櫻坂46";
    if (k === "hinatazaka") return "PHOTO · 日向坂46";
    return "PHOTO · 成员写真";
  }

  function buildVinylStageHtml(group, uid) {
    const k = normGroup(group) || "hinatazaka";
    const palettes = {
      nogizaka: ["#8f65c4", "#5c3690", "#cbb2f0", "N46"],
      sakurazaka: ["#ee9fc0", "#c95384", "#f8d4e3", "S46"],
      hinatazaka: ["#72c3f2", "#328ec9", "#c8ebfc", "H46"],
    };
    const [cLight, cDark, cRing, code] = palettes[k] || palettes.hinatazaka;
    const gid = `v-${esc(k)}-${esc(String(uid))}`;
    return `
      <div class="voice-vinyl-stage" aria-hidden="true">
        <svg class="voice-vinyl-disc" viewBox="0 0 88 88" fill="none">
          <defs>
            <radialGradient id="vd-${gid}" cx="45%" cy="40%" r="55%">
              <stop offset="0%" stop-color="#35384a"/>
              <stop offset="55%" stop-color="#181924"/>
              <stop offset="100%" stop-color="#0d0e15"/>
            </radialGradient>
            <linearGradient id="vs-${gid}" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#ffffff" stop-opacity="0.22"/>
              <stop offset="45%" stop-color="#ffffff" stop-opacity="0"/>
              <stop offset="100%" stop-color="#ffffff" stop-opacity="0.14"/>
            </linearGradient>
          </defs>
          <circle cx="44" cy="44" r="41" fill="url(#vd-${gid})" stroke="rgba(255,255,255,0.18)" stroke-width="0.9"/>
          <circle cx="44" cy="44" r="36.5" stroke="rgba(255,255,255,0.09)" stroke-width="0.6"/>
          <circle cx="44" cy="44" r="32" stroke="rgba(255,255,255,0.08)" stroke-width="0.6"/>
          <circle cx="44" cy="44" r="27.5" stroke="rgba(255,255,255,0.09)" stroke-width="0.6"/>
          <circle cx="44" cy="44" r="23" stroke="rgba(255,255,255,0.07)" stroke-width="0.6"/>
          <path d="M 15,24 A 34,34 0 0 1 64,15 L 44,44 Z" fill="url(#vs-${gid})"/>
          <path d="M 73,64 A 34,34 0 0 1 24,73 L 44,44 Z" fill="url(#vs-${gid})"/>
          <circle cx="44" cy="44" r="15.5" fill="${cLight}"/>
          <circle cx="44" cy="44" r="13" stroke="${cRing}" stroke-opacity="0.65" stroke-width="0.8"/>
          <text x="44" y="48" text-anchor="middle" fill="#ffffff" font-family="Georgia, serif" font-size="10.5" font-style="italic" font-weight="700">46</text>
          <circle cx="44" cy="44" r="3.2" fill="#181924" stroke="#ffffff" stroke-opacity="0.7" stroke-width="0.8"/>
        </svg>
        <svg class="voice-tonearm" viewBox="0 0 36 68" fill="none" aria-hidden="true">
          <circle cx="28" cy="10" r="5" fill="#d4d4d8" stroke="rgba(15,15,25,0.45)" stroke-width="1"/>
          <circle cx="28" cy="10" r="2" fill="#52525b"/>
          <path d="M28 10 L17 48 L12 56" stroke="#e4e4e7" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>
          <rect x="9" y="54" width="6" height="8" rx="1.4" fill="${cLight}" transform="rotate(24 12 58)"/>
        </svg>
        <div class="voice-sleeve" style="background:linear-gradient(135deg, ${cLight}, ${cDark});">
          <span class="voice-sleeve-kicker">ON AIR</span>
          <span class="voice-sleeve-code">${code}</span>
        </div>
      </div>
    `;
  }

  function ensureMessagesShell() {
    const main = document.getElementById("appMain");
    if (!main) return null;
    const existing = main.querySelector('[data-page-shell="messages"]');
    if (existing) return document.getElementById("msgContentSlot");
    main.innerHTML = `
      <div data-page-shell="messages">
        <section class="filter-bar" id="msgFilterBar">
          <div class="filter-collapse-hd" id="msgCollapseHd">
            <span class="filter-collapse-summary" id="msgCollapseSummary">消息筛选条件</span>
            <button type="button" class="filter-collapse-btn" id="msgCollapseBtn" aria-expanded="true">收起 ▴</button>
          </div>
          <div class="filter-body" id="msgFilterBody">
            <div class="filter-row filter-row-msg-primary">
              <div id="msgMemberMount" class="gm-host gm-host-full"></div>
              <div class="filter-inline-pair">
                <select class="ctrl-select" id="msgMonthSel"></select>
                <button type="button" class="chip-btn filter-cal-btn" id="msgCalBtn">${ICO_CAL} <span id="msgCalBtnLabel">月历定位</span></button>
                <button type="button" class="chip-btn filter-clear-btn hidden" id="msgCalClear" aria-label="清除日期">${ICO_CLOSE}</button>
              </div>
              <div class="filter-chip-strip filter-chip-strip-5" id="msgTypeStrip">
                ${[["", "全部"], ["text", "文字"], ["picture", "图片"], ["voice", "语音"], ["video", "视频"]].map(([k, lbl]) =>
                  `<button type="button" class="chip-btn" data-mtype="${k}">${lbl}</button>`
                ).join("")}
              </div>
            </div>
            <div class="filter-row filter-row-search-pair">
              <button type="button" class="chip-btn filter-fav-btn" id="msgFavBtn" aria-pressed="false" title="仅看收藏消息">${ICO_STAR_OUTLINE}<span>收藏</span></button>
              <button type="button" class="chip-btn msg-bday-btn hidden" id="msgBdayBtn"></button>
              <button type="button" class="chip-btn filter-order-btn" id="msgOrderBtn">↓ 最新优先</button>
              <input type="search" class="ctrl-input" id="msgSearchInput" placeholder="${window.innerWidth <= 640 ? "搜索消息…" : "检索当前成员消息…"}" />
            </div>
          </div>
        </section>
        <div id="msgContentSlot"></div>
      </div>
    `;
    document.getElementById("msgCollapseHd")?.addEventListener("click", () => {
      toggleFilterCollapsed("messages");
      syncMessagesFilterBar(!isFilterCollapsed("messages"));
    });
    document.getElementById("msgMonthSel")?.addEventListener("change", (e) => {
      state.selectedMonth = e.target.value;
      state.selectedDate = "";
      syncMessagesFilterBar(false);
      loadMessages(true);
    });
    document.getElementById("msgCalBtn")?.addEventListener("click", () => openCalendarModal("messages"));
    document.getElementById("msgCalClear")?.addEventListener("click", () => {
      state.selectedDate = "";
      syncMessagesFilterBar(false);
      loadMessages(true);
    });
    document.getElementById("msgBdayBtn")?.addEventListener("click", () => {
      const curMemObj = state.members.find((m) => m.name === state.selectedMember);
      launchBirthdayPetals(curMemObj?.group || "");
    });
    document.getElementById("msgFavBtn")?.addEventListener("click", () => {
      state.msgFavOnly = !state.msgFavOnly;
      state.selectedDate = "";
      syncMessagesFilterBar(false);
      loadMessages(true);
    });
    document.getElementById("msgOrderBtn")?.addEventListener("click", () => {
      state.msgOrder = state.msgOrder === "desc" ? "asc" : "desc";
      savePrefs();
      syncMessagesFilterBar(false);
      loadMessages(true);
    });
    const strip = document.getElementById("msgTypeStrip");
    strip?.querySelectorAll("[data-mtype]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextType = btn.getAttribute("data-mtype") || "";
        strip.querySelectorAll("[data-mtype]").forEach((el) => el.classList.toggle("active", el === btn));
        syncSpringCapsule(strip, false);
        state.msgType = nextType;
        savePrefs();
        syncMessagesFilterBar(false);
        loadMessages(true);
      });
    });
    const msgSearchEl = document.getElementById("msgSearchInput");
    if (msgSearchEl) {
      let composing = false;
      msgSearchEl.addEventListener("compositionstart", () => { composing = true; });
      msgSearchEl.addEventListener("compositionend", () => {
        composing = false;
        const val = msgSearchEl.value;
        if (val !== state.msgQuery) {
          state.msgQuery = val;
          clearTimeout(state._msgSearchTimer);
          state._msgSearchTimer = setTimeout(() => { state._restoreFocusId = "msgSearchInput"; loadMessages(true); }, 280);
        }
      });
      msgSearchEl.addEventListener("input", () => {
        if (composing) return;
        const val = msgSearchEl.value;
        state.msgQuery = val;
        clearTimeout(state._msgSearchTimer);
        state._msgSearchTimer = setTimeout(() => { state._restoreFocusId = "msgSearchInput"; loadMessages(true); }, val.trim() ? 320 : 80);
      });
      msgSearchEl.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          clearTimeout(state._msgSearchTimer);
          state.msgQuery = msgSearchEl.value;
          state._restoreFocusId = "msgSearchInput";
          loadMessages(true);
        }
      });
    }
    return document.getElementById("msgContentSlot");
  }

  function syncMessagesFilterBar(immediate = false) {
    const bar = document.getElementById("msgFilterBar");
    if (!bar) return;
    const msgCollapsed = isFilterCollapsed("messages");
    const curMemObj = state.members.find((m) => m.name === state.selectedMember);
    setPageAura(curMemObj && curMemObj.group ? curMemObj.group : "tri");
    const msgTypeLabels = { "": "全部类型", text: "文字", picture: "图片", voice: "语音", video: "视频" };
    const msgTypeLabel = msgTypeLabels[state.msgType] || state.msgType || "全部类型";
    const isBdayToday = Boolean(curMemObj && isMemberBirthdayToday(curMemObj.display || curMemObj.name));
    const msgSummary = [curMemObj ? curMemObj.display : state.selectedMember, state.selectedDate || state.selectedMonth || "全部时间", msgTypeLabel].filter(Boolean).join(" · ");

    bar.classList.toggle("is-collapsed-bar", msgCollapsed);
    const sumEl = document.getElementById("msgCollapseSummary");
    if (sumEl) {
      sumEl.classList.toggle("is-summary", msgCollapsed);
      sumEl.textContent = msgCollapsed ? msgSummary : "消息筛选条件";
    }
    const colBtn = document.getElementById("msgCollapseBtn");
    if (colBtn) {
      colBtn.setAttribute("aria-expanded", String(!msgCollapsed));
      colBtn.textContent = msgCollapsed ? "筛选 ▾" : "收起 ▴";
    }
    const bodyEl = document.getElementById("msgFilterBody");
    if (bodyEl) bodyEl.classList.toggle("is-collapsed", msgCollapsed);

    const memberMount = document.getElementById("msgMemberMount");
    if (memberMount) {
      const mKey = `${state.members.length}:${state.selectedMember}:${state.membersLoading ? 1 : 0}`;
      if (memberMount.dataset.facetKey !== mKey) {
        memberMount.dataset.facetKey = mKey;
        mountGroupedSelect("msgMemberMount", {
          options: state.members.map((m) => ({ value: m.name, label: m.display || m.name, group: m.group, count: m.count || 0 })),
          value: state.selectedMember,
          allowAll: false,
          allLabel: "选择成员",
          unit: "条",
          loading: Boolean(state.membersLoading),
          loadingLabel: "正在加载成员列表…",
          onChange: (picked) => {
            state.selectedMember = picked;
            state.selectedMonth = "";
            state.selectedDate = "";
            savePrefs();
            syncMessagesFilterBar(false);
            loadMessages(true);
          },
        });
      }
    }

    const monthSel = document.getElementById("msgMonthSel");
    if (monthSel) {
      const moKey = `${(state.months || []).map((mo) => `${monthKey(mo)}:${mo?.count ?? ""}`).join(",")}|${state.selectedMonth}`;
      if (monthSel.dataset.facetKey !== moKey) {
        monthSel.dataset.facetKey = moKey;
        monthSel.innerHTML = (state.months || []).length
          ? (state.months || []).map((mo) => {
              const val = monthKey(mo);
              const cnt = typeof mo?.count === "number" ? ` (${mo.count})` : "";
              if (!val) return "";
              return `<option value="${esc(val)}" ${val === state.selectedMonth ? "selected" : ""}>${esc(val)}${cnt}</option>`;
            }).filter(Boolean).join("")
          : '<option value="">暂无月份</option>';
      }
      if (monthSel.value !== state.selectedMonth && state.selectedMonth) {
        monthSel.value = state.selectedMonth;
      }
    }

    const calBtn = document.getElementById("msgCalBtn");
    if (calBtn) calBtn.classList.toggle("active", Boolean(state.selectedDate));
    const calLbl = document.getElementById("msgCalBtnLabel");
    if (calLbl) calLbl.textContent = state.selectedDate || "月历定位";
    document.getElementById("msgCalClear")?.classList.toggle("hidden", !state.selectedDate);

    const favBtn = document.getElementById("msgFavBtn");
    if (favBtn) {
      favBtn.classList.toggle("active", Boolean(state.msgFavOnly));
      favBtn.setAttribute("aria-pressed", state.msgFavOnly ? "true" : "false");
      favBtn.innerHTML = `${state.msgFavOnly ? ICO_STAR_SOLID : ICO_STAR_OUTLINE}<span>收藏</span>`;
    }
    const bdayBtn = document.getElementById("msgBdayBtn");
    if (bdayBtn) {
      bdayBtn.classList.toggle("hidden", !isBdayToday);
      if (isBdayToday) {
        bdayBtn.setAttribute("data-group", normGroup(curMemObj?.group || ""));
        bdayBtn.setAttribute("title", `今天是 ${curMemObj?.display || ""} 的生日`);
        bdayBtn.textContent = "🎂 Happy Birthday";
      }
    }
    const orderBtn = document.getElementById("msgOrderBtn");
    if (orderBtn) orderBtn.textContent = state.msgOrder === "desc" ? "↓ 最新优先" : "↑ 最早优先";

    const msgSearchEl = document.getElementById("msgSearchInput");
    if (msgSearchEl && document.activeElement !== msgSearchEl && msgSearchEl.value !== state.msgQuery) {
      msgSearchEl.value = state.msgQuery;
    }

    const strip = document.getElementById("msgTypeStrip");
    if (strip) {
      strip.querySelectorAll("[data-mtype]").forEach((el) => {
        el.classList.toggle("active", (el.getAttribute("data-mtype") || "") === state.msgType);
      });
      requestAnimationFrame(() => syncSpringCapsule(strip, immediate));
    }
  }

  function buildMessageCardHtml(m, idx, curMemObj) {
    const mediaUrl = m.media_url || m.url || m.file_url || "";
    const mtype = String(m.type || "").toLowerCase();
    const rawMsgText = cleanArchiveText(m.text || "");
    const zhText = cleanArchiveText(m.translated_text || m.translation || "");
    const timeText = fmtTime(m.published_at || m.time || m.created_at || "");
    const mGroup = normGroup(m.group || (curMemObj && curMemObj.group) || "") || "hinatazaka";
    let mediaHtml = "";
    if (mediaUrl) {
      const isExplicitVoice = mtype === "voice" || mtype === "audio";
      const isExplicitVideo = mtype === "video" || mtype === "movie";
      if (isExplicitVoice || (!isExplicitVideo && /\.(m4a|mp3|ogg|wav|aac)(\?|$)/i.test(mediaUrl))) {
        let hash = 2166136261;
        const seedStr = String(mediaUrl || idx);
        for (let i = 0; i < seedStr.length; i++) {
          hash ^= seedStr.charCodeAt(i);
          hash = Math.imul(hash, 16777619);
        }
        const barsHtml = Array.from({ length: 28 }, (_, i) => {
          const x = Math.sin((hash >>> 0) * 0.0001 + i * 0.72) * 0.5 + 0.5;
          const y = Math.cos(i * 0.37 + (hash & 15)) * 0.35 + 0.65;
          const h = Math.round(24 + x * y * 70);
          const delay = (i % 6) * 75;
          return `<span class="voice-wave-bar" style="height:${h}%;animation-delay:${delay}ms"></span>`;
        }).join("");
        mediaHtml = `
              <div class="msg-media">
                <div class="msg-voice-card" data-group="${esc(mGroup)}">
                  ${buildVinylStageHtml(mGroup, idx)}
                  <div class="voice-deck">
                    <div class="voice-deck-head">
                      <span class="voice-eyebrow">
                        <span class="voice-live-dot"></span>
                        <span class="voice-state-text">ON AIR · 成员语音</span>
                        <span class="voice-eq" aria-hidden="true"><span></span><span></span><span></span></span>
                      </span>
                      <div class="voice-head-right">
                        <button type="button" class="voice-pin-btn" data-voice-pin="${idx}" title="固定到底部跟听条，切页不中断">📌 跟听</button>
                        <span class="voice-group-badge">${esc(groupVoiceBadge(mGroup))}</span>
                      </div>
                    </div>
                    <div class="voice-wave-player">
                      <button type="button" class="voice-wave-play" aria-label="播放语音">${ICO_PLAY}</button>
                      <div class="voice-wave-track" role="slider" aria-label="语音播放进度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" tabindex="0">${barsHtml}</div>
                      <span class="voice-wave-time">0:00</span>
                    </div>
                    <audio class="voice-audio-native" src="${esc(mediaUrl)}" controls preload="none"></audio>
                  </div>
                </div>
              </div>`;
      } else if (isExplicitVideo || /\.(mp4|mov|webm)(\?|$)/i.test(mediaUrl)) {
        mediaHtml = `
              <div class="msg-media">
                <div class="msg-video-card" data-group="${esc(mGroup)}">
                  <div class="msg-video-head">
                    <span class="video-eyebrow">
                      <span class="video-live-dot"></span>
                      <span class="video-state-text">FILM · 成员影像</span>
                    </span>
                    <span class="video-sprockets" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>
                    <span class="video-group-badge">${esc(groupFilmBadge(mGroup))}</span>
                  </div>
                  <div class="msg-video-screen">
                    <video src="${esc(mediaUrl)}#t=0.001" controls playsinline preload="none" data-lazy-video="1"></video>
                  </div>
                </div>
              </div>`;
      } else {
        const mw = Number(m.w || 0);
        const mh = Number(m.h || 0);
        let stageStyleAttr = "";
        if (mw > 0 && mh > 0) {
          const scale = Math.min(1, 558 / mw, 460 / mh);
          const estW = Math.max(120, Math.round(mw * scale));
          stageStyleAttr = ` style="--msg-stage-w:${estW}px;aspect-ratio:${mw}/${mh};"`;
        }
        mediaHtml = `
              <div class="msg-media">
                <figure class="msg-photo-frame" data-group="${esc(mGroup)}">
                  <div class="msg-photo-stage is-loading"${stageStyleAttr}>
                    <img src="${esc(mediaUrl)}" alt="" loading="lazy" data-msg-img="${idx}" />
                    <span class="toploader-glint" aria-hidden="true"></span>
                    <span class="toploader-sweep" aria-hidden="true"></span>
                    <button type="button" class="msg-photo-dl-fab" data-msg-dl="${idx}" aria-label="下载原图" title="下载原图">${ICO_DOWNLOAD}</button>
                  </div>
                </figure>
              </div>`;
      }
    }
    const isJumpHit = state.jumpMsgId && String(m.id || "") === String(state.jumpMsgId);
    const isFav = Boolean(m.is_favorite ?? m.favorited);
    const customTags = parseCustomTags(m.custom_tags);
    const uploadInfo = buildUploadTimeInfo(m.published_at || m.time || m.created_at || "", m.upload_at);
    const hasCopy = Boolean(rawMsgText || zhText);
    const canTag = Boolean(state.isAdmin);
    const shortTimeText = timeText.length >= 16 ? timeText.slice(5) : timeText;
    const authorDisplay = String(m.member_display || m.member || state.selectedMember).replace(/_/g, " ");
    const tagsRowHtml = customTags.length
      ? `<div class="msg-tags-row" data-msg-tags-row="${idx}">${customTags.map((t) => `<button type="button" class="msg-tag-pill"${canTag ? ` data-msg-tag="${idx}" title="点击编辑标签"` : ""}>#${esc(t)}</button>`).join("")}</div>`
      : "";
    return `
          <article class="msg-card deal-in ${isFav ? "is-fav-card" : ""} ${isJumpHit ? "highlight-jump" : ""} __BURST_CLS__" data-group="${esc(mGroup)}" data-msgid="${esc(m.id || "")}" data-msg-card="${idx}" style="--deal-i:${Math.min(idx, 12)}">
            <span class="msg-fav-ribbon" aria-hidden="true"></span>
            <div class="msg-head">
              <span class="feed-author">${esc(authorDisplay)}</span>
              <div class="msg-head-right">
                <div class="msg-actions ${isFav ? "has-starred" : ""}">
                  <button type="button" class="msg-act-btn msg-fav-btn ${isFav ? "is-starred" : ""}" data-msg-fav="${idx}" aria-label="${isFav ? "取消收藏" : "收藏消息"}" title="${isFav ? "取消收藏" : "收藏消息"}">${isFav ? ICO_STAR_SOLID : ICO_STAR_OUTLINE}</button>
                  ${canTag ? `<button type="button" class="msg-act-btn msg-tag-btn" data-msg-tag="${idx}" aria-label="编辑标签" title="编辑标签">${ICO_TAG}</button>` : ""}
                  ${hasCopy ? `<button type="button" class="msg-act-btn msg-copy-btn" data-msg-copy="${idx}" aria-label="复制原文与译文" title="复制原文与译文">${ICO_COPY}</button>` : ""}
                </div>
                ${(canTag || hasCopy) ? `
                  <div class="msg-more-wrap">
                    <button type="button" class="msg-act-btn msg-more-btn" data-msg-more="${idx}" aria-label="更多操作" aria-expanded="false">${ICO_MORE_H}</button>
                    <div class="msg-more-menu hidden" data-msg-menu="${idx}">
                      ${canTag ? `<button type="button" class="msg-more-item" data-msg-tag="${idx}">${ICO_TAG}<span>编辑标签</span></button>` : ""}
                      ${hasCopy ? `<button type="button" class="msg-more-item" data-msg-copy="${idx}">${ICO_COPY}<span>复制全文</span></button>` : ""}
                    </div>
                  </div>` : ""}
                <span class="msg-time-wrap ${uploadInfo ? "has-diff" : ""}">
                  ${uploadInfo
                    ? `<button type="button" class="feed-time msg-time-btn has-diff" data-msg-time="${idx}" title="查看真实上传时间"><span class="msg-time-full">${esc(timeText)}</span><span class="msg-time-short">${esc(shortTimeText)}</span></button>
                       <div class="msg-time-popover" role="tooltip">
                         <div class="mtp-row"><span class="mtp-lbl">官方发布</span><span class="mtp-val">${esc(uploadInfo.pubText)}</span></div>
                         <div class="mtp-row"><span class="mtp-lbl">真实上传</span><span class="mtp-val">${esc(uploadInfo.uploadText)}</span><span class="mtp-badge">${esc(uploadInfo.deltaLabel)}</span></div>
                       </div>`
                    : `<span class="feed-time"><span class="msg-time-full">${esc(timeText)}</span><span class="msg-time-short">${esc(shortTimeText)}</span></span>`
                  }
                </span>
              </div>
            </div>
            ${uploadInfo ? `<div class="msg-time-inline-strip hidden" data-msg-time-strip="${idx}"><span>真实上传 <strong>${esc(uploadInfo.uploadShort)}</strong></span><span class="mtp-inline-badge">${esc(uploadInfo.deltaLabel)}</span></div>` : ""}
            ${rawMsgText ? `<div class="msg-text ${zhText ? "" : "solo"}">${escHighlight(rawMsgText, state.msgQuery)}</div>` : ""}
            ${zhText ? `<div class="msg-zh">${escHighlight(zhText, state.msgQuery)}</div>` : ""}
            ${mediaHtml}
            ${tagsRowHtml}
            <div class="msg-tag-editor-slot" data-msg-editor="${idx}"></div>
          </article>
        `;
  }

  function closeAllMsgMenus(scope) {
    const root = scope || document.getElementById("msgContentSlot") || document;
    root.querySelectorAll(".msg-more-menu:not(.hidden)").forEach((menu) => menu.classList.add("hidden"));
    root.querySelectorAll(".msg-more-btn[aria-expanded='true']").forEach((btn) => btn.setAttribute("aria-expanded", "false"));
  }

  function openMsgTagEditor(main, idx) {
    const m = state.messages[idx];
    const slot = main.querySelector(`[data-msg-editor="${idx}"]`);
    const card = main.querySelector(`[data-msg-card="${idx}"]`);
    if (!m || !slot || !card) return;
    closeAllMsgMenus(main);
    card.classList.add("is-editing-tags");
    slot.innerHTML = `
        <div class="msg-tag-editor">
          <input type="text" class="msg-tag-input" placeholder="输入标签，逗号分隔…" value="${esc(m.custom_tags || "")}" maxlength="500" />
          <button type="button" class="msg-tag-save">保存</button>
          <button type="button" class="msg-tag-cancel">取消</button>
        </div>
      `;
    const input = slot.querySelector(".msg-tag-input");
    const closeEditor = () => {
      slot.innerHTML = "";
      card.classList.remove("is-editing-tags");
    };
    const submitTags = async () => {
      const nextVal = String(input?.value || "").trim();
      const { year, month } = extractMsgYearMonth(m);
      const saveBtn = slot.querySelector(".msg-tag-save");
      if (saveBtn) saveBtn.disabled = true;
      try {
        await api(`/api/archive/tags?member=${encodeURIComponent(state.selectedMember)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: m.id, custom_tags: nextVal, year, month }),
        });
        m.custom_tags = nextVal;
        const tags = parseCustomTags(nextVal);
        let rowEl = card.querySelector(`[data-msg-tags-row="${idx}"]`);
        if (tags.length) {
          if (!rowEl) {
            rowEl = document.createElement("div");
            rowEl.className = "msg-tags-row";
            rowEl.setAttribute("data-msg-tags-row", String(idx));
            slot.before(rowEl);
          }
          rowEl.innerHTML = tags.map((t) => `<button type="button" class="msg-tag-pill" data-msg-tag="${idx}" title="点击编辑标签">#${esc(t)}</button>`).join("");
          rowEl.querySelectorAll("[data-msg-tag]").forEach((pbtn) => {
            pbtn.addEventListener("click", (ev) => {
              ev.stopPropagation();
              openMsgTagEditor(main, idx);
            });
          });
        } else if (rowEl) {
          rowEl.remove();
        }
        closeEditor();
        showToast("标签已保存");
      } catch (err) {
        if (saveBtn) saveBtn.disabled = false;
        showToast(`保存标签失败：${err && err.message ? err.message : "请重试"}`, true);
      }
    };
    slot.querySelector(".msg-tag-save")?.addEventListener("click", (ev) => { ev.stopPropagation(); void submitTags(); });
    slot.querySelector(".msg-tag-cancel")?.addEventListener("click", (ev) => { ev.stopPropagation(); closeEditor(); });
    input?.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); void submitTags(); }
      else if (ev.key === "Escape") { ev.preventDefault(); closeEditor(); }
    });
    input?.focus();
    try { input?.setSelectionRange(input.value.length, input.value.length); } catch {}
  }

  function setupTimelineScrollSpy(main) {
    clearTimelineScrollSpy();
    const daySections = Array.from(main.querySelectorAll(".msg-day-group[data-msg-date-anchor]"));
    if (!daySections.length) return;
    let scrollRaf = 0;
    const syncActiveTimelineDay = () => {
      scrollRaf = 0;
      if (timelinePinKey && Date.now() < timelinePinUntil) {
        setActiveTimelineDay(timelinePinKey);
        return;
      }
      const atBottom = (window.innerHeight + window.scrollY) >= (document.documentElement.scrollHeight - 4);
      let activeKey = atBottom
        ? (daySections[daySections.length - 1].getAttribute("data-msg-date-anchor") || "")
        : (daySections[0].getAttribute("data-msg-date-anchor") || "");
      if (!atBottom) {
        for (const sec of daySections) {
          const rect = sec.getBoundingClientRect();
          if (rect.top <= 136) {
            activeKey = sec.getAttribute("data-msg-date-anchor") || activeKey;
          } else {
            break;
          }
        }
      }
      setActiveTimelineDay(activeKey);
    };
    const onTimelineScroll = () => {
      if (!scrollRaf) {
        scrollRaf = window.requestAnimationFrame(syncActiveTimelineDay);
      }
    };
    const clearPin = () => {
      timelinePinUntil = 0;
      timelinePinKey = "";
    };
    window.addEventListener("scroll", onTimelineScroll, { passive: true });
    window.addEventListener("wheel", clearPin, { passive: true });
    window.addEventListener("touchstart", clearPin, { passive: true });
    msgTimelineScrollCleanup = () => {
      window.removeEventListener("scroll", onTimelineScroll);
      window.removeEventListener("wheel", clearPin);
      window.removeEventListener("touchstart", clearPin);
      if (scrollRaf) {
        window.cancelAnimationFrame(scrollRaf);
        scrollRaf = 0;
      }
    };
    syncActiveTimelineDay();
  }

  function bindMessageCards(targets, main, curMemObj) {
    const roots = Array.isArray(targets) ? targets : [targets];
    const fmtVoiceTime = (sec) => {
      if (!Number.isFinite(sec) || sec < 0) return "0:00";
      const s = Math.floor(sec);
      return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    };

    main.querySelectorAll(".msg-list video, .msg-list audio").forEach((media) => {
      if (media.dataset.mediaBound === "1") return;
      media.dataset.mediaBound = "1";
      observeMessageMedia(media);
      if (media.tagName === "VIDEO" && media.getAttribute("data-lazy-video") === "1") {
        observeLazyVideo(media);
      }
      const isAudio = media.tagName === "AUDIO";
      const card = isAudio ? media.closest(".msg-voice-card") : media.closest(".msg-video-card");
      const labelEl = card?.querySelector(isAudio ? ".voice-state-text" : ".video-state-text");
      const playingText = isAudio ? "ON AIR · 播放中" : "NOW PLAYING · 正在放映";
      const idleText = isAudio ? "ON AIR · 成员语音" : "FILM · 成员影像";
      const playBtn = isAudio ? card?.querySelector(".voice-wave-play") : null;
      const trackEl = isAudio ? card?.querySelector(".voice-wave-track") : null;
      const timeEl = isAudio ? card?.querySelector(".voice-wave-time") : null;
      const bars = trackEl ? Array.from(trackEl.querySelectorAll(".voice-wave-bar")) : [];

      const syncWave = () => {
        if (!isAudio || !bars.length) return;
        const dur = Number.isFinite(media.duration) && media.duration > 0 ? media.duration : 0;
        const ratio = dur ? Math.min(1, Math.max(0, media.currentTime / dur)) : 0;
        const passedCount = Math.round(ratio * bars.length);
        bars.forEach((b, i) => b.classList.toggle("is-passed", i < passedCount));
        if (trackEl) trackEl.setAttribute("aria-valuenow", String(Math.round(ratio * 100)));
        if (timeEl) {
          timeEl.textContent = dur
            ? `${fmtVoiceTime(media.currentTime)} / ${fmtVoiceTime(dur)}`
            : fmtVoiceTime(media.currentTime);
        }
      };

      media.addEventListener("play", () => {
        pauseAllActiveMedia(media, { force: true });
        if (card) card.classList.add("is-playing");
        if (labelEl) labelEl.textContent = playingText;
        if (playBtn) {
          playBtn.innerHTML = ICO_PAUSE;
          playBtn.setAttribute("aria-label", "暂停语音");
        }
      });
      const stop = () => {
        card?.classList.remove("is-playing");
        if (labelEl) labelEl.textContent = idleText;
        if (playBtn) {
          playBtn.innerHTML = ICO_PLAY;
          playBtn.setAttribute("aria-label", "播放语音");
        }
      };
      media.addEventListener("pause", stop);
      media.addEventListener("ended", () => {
        stop();
        syncWave();
      });
      if (isAudio) {
        media.addEventListener("loadedmetadata", syncWave);
        media.addEventListener("timeupdate", syncWave);
        media.addEventListener("error", () => {
          card?.classList.add("has-audio-error");
        });
        playBtn?.addEventListener("click", (ev) => {
          ev.stopPropagation();
          if (media.paused) {
            media.play().catch(() => {});
          } else {
            media.pause();
          }
        });
        if (trackEl) {
          const seekFromEvent = (ev) => {
            const rect = trackEl.getBoundingClientRect();
            if (!rect.width) return;
            const ratio = Math.min(1, Math.max(0, (ev.clientX - rect.left) / rect.width));
            if (Number.isFinite(media.duration) && media.duration > 0) {
              media.currentTime = ratio * media.duration;
              syncWave();
            }
          };
          let scrubbing = false;
          trackEl.addEventListener("pointerdown", (ev) => {
            scrubbing = true;
            trackEl.setPointerCapture?.(ev.pointerId);
            seekFromEvent(ev);
          });
          trackEl.addEventListener("pointermove", (ev) => {
            if (scrubbing) seekFromEvent(ev);
          });
          trackEl.addEventListener("pointerup", () => { scrubbing = false; });
          trackEl.addEventListener("pointercancel", () => { scrubbing = false; });
          trackEl.addEventListener("keydown", (ev) => {
            if (!Number.isFinite(media.duration) || media.duration <= 0) return;
            if (ev.key === "ArrowRight") {
              ev.preventDefault();
              media.currentTime = Math.min(media.duration, media.currentTime + 5);
              syncWave();
            } else if (ev.key === "ArrowLeft") {
              ev.preventDefault();
              media.currentTime = Math.max(0, media.currentTime - 5);
              syncWave();
            }
          });
        }
      }
    });

    const openMsgLightboxAt = (idx) => {
      const m = state.messages[Number(idx)];
      if (!m) return;
      const originEl = main.querySelector(`[data-msg-img="${idx}"]`) || null;
      openLightbox([{
        url: m.media_url || m.url || m.file_url,
        member: m.member_display || m.member || (curMemObj && curMemObj.display) || state.selectedMember,
        group: m.group || (curMemObj && curMemObj.group) || "",
        caption: m.text || "",
        translation: m.translated_text || m.translation || "",
        published_at: m.published_at || m.time || m.created_at || "",
        custom_tags: m.custom_tags || "",
        id: m.id || "",
        _allowSource: false,
      }], 0, originEl);
    };

    roots.forEach((root) => {
      if (!root) return;
      root.querySelectorAll("[data-voice-pin]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          const idx = Number(btn.getAttribute("data-voice-pin"));
          const m = state.messages[idx];
          const card = btn.closest(".msg-voice-card");
          const audioEl = card?.querySelector("audio");
          const url = (m && (m.media_url || m.url || m.file_url)) || (audioEl && audioEl.currentSrc) || "";
          pinVoiceAudio(url, {
            title: `${String((m && (m.member_display || m.member)) || state.selectedMember).replace(/_/g, " ")} · 语音`,
            group: (m && m.group) || (curMemObj && curMemObj.group) || "",
          }, audioEl);
        });
      });

      root.querySelectorAll("[data-msg-fav]").forEach((btn) => {
        btn.addEventListener("click", async (e) => {
          e.stopPropagation();
          const idx = Number(btn.getAttribute("data-msg-fav"));
          const m = state.messages[idx];
          if (!m) return;
          const prev = Boolean(m.is_favorite ?? m.favorited);
          const next = !prev;
          m.is_favorite = next;
          m.favorited = next;
          btn.classList.toggle("is-starred", next);
          btn.innerHTML = next ? ICO_STAR_SOLID : ICO_STAR_OUTLINE;
          btn.setAttribute("aria-label", next ? "取消收藏" : "收藏消息");
          btn.setAttribute("title", next ? "取消收藏" : "收藏消息");
          btn.closest(".msg-actions")?.classList.toggle("has-starred", next);
          btn.closest(".msg-card")?.classList.toggle("is-fav-card", next);
          if (next) spawnFavBurst(btn);
          try {
            await api("/api/archive/message/interaction", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ member: state.selectedMember, message_id: m.id, action: "favorite", value: next }),
            });
            delete state.monthsCache[`${state.selectedMember}::fav`];
            invalidateFavCalendarCache(state.selectedMember);
            showToast(next ? "已收藏消息" : "已取消收藏");
            if (state.msgFavOnly && !next) {
              loadMessages(true);
            }
          } catch {
            m.is_favorite = prev;
            m.favorited = prev;
            btn.classList.toggle("is-starred", prev);
            btn.innerHTML = prev ? ICO_STAR_SOLID : ICO_STAR_OUTLINE;
            btn.setAttribute("aria-label", prev ? "取消收藏" : "收藏消息");
            btn.setAttribute("title", prev ? "取消收藏" : "收藏消息");
            btn.closest(".msg-actions")?.classList.toggle("has-starred", prev);
            btn.closest(".msg-card")?.classList.toggle("is-fav-card", prev);
            showToast("收藏操作失败（需登录账号）", true);
          }
        });
      });

      root.querySelectorAll("[data-msg-copy]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          closeAllMsgMenus(main);
          const m = state.messages[Number(btn.getAttribute("data-msg-copy"))];
          if (m) void copyMessageContent(m, btn);
        });
      });

      root.querySelectorAll("[data-msg-more]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          const idx = btn.getAttribute("data-msg-more");
          const menu = main.querySelector(`[data-msg-menu="${idx}"]`);
          const willOpen = Boolean(menu && menu.classList.contains("hidden"));
          closeAllMsgMenus(main);
          if (menu && willOpen) {
            menu.classList.remove("hidden");
            btn.setAttribute("aria-expanded", "true");
          }
        });
      });

      root.querySelectorAll("[data-msg-time]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          const idx = btn.getAttribute("data-msg-time");
          if (window.innerWidth <= 640) {
            const strip = main.querySelector(`[data-msg-time-strip="${idx}"]`);
            if (strip) strip.classList.toggle("hidden");
          } else {
            const wrap = btn.closest(".msg-time-wrap");
            const wasPinned = Boolean(wrap && wrap.classList.contains("is-time-pinned"));
            main.querySelectorAll(".msg-time-wrap.is-time-pinned").forEach((el) => el.classList.remove("is-time-pinned"));
            if (wrap && !wasPinned) wrap.classList.add("is-time-pinned");
          }
        });
      });

      root.querySelectorAll("[data-msg-tag]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          openMsgTagEditor(main, Number(btn.getAttribute("data-msg-tag")));
        });
      });

      root.querySelectorAll("[data-msg-img]").forEach((img) => {
        const markLoaded = () => {
          img.classList.add("is-loaded");
          const stage = img.closest(".msg-photo-stage");
          if (stage) {
            stage.classList.remove("is-loading");
            stage.style.removeProperty("aspect-ratio");
          }
        };
        if (img.complete && img.naturalWidth > 0) {
          markLoaded();
        } else {
          img.addEventListener("load", markLoaded, { once: true });
          img.addEventListener("error", markLoaded, { once: true });
        }
        img.addEventListener("click", () => openMsgLightboxAt(img.getAttribute("data-msg-img")));
      });

      root.querySelectorAll("[data-msg-zoom]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          openMsgLightboxAt(btn.getAttribute("data-msg-zoom"));
        });
      });

      root.querySelectorAll("[data-msg-dl]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          const m = state.messages[Number(btn.getAttribute("data-msg-dl"))];
          const rawUrl = m ? (m.media_url || m.url || m.file_url || "") : "";
          if (!rawUrl) return;
          const cleanPath = rawUrl.split("?")[0];
          const baseName = decodeURIComponent(cleanPath.slice(cleanPath.lastIndexOf("/") + 1) || "");
          const fallbackName = `${(m.member || state.selectedMember || "photo").replace(/\s+/g, "_")}-${m.id || "image"}.jpg`;
          triggerFileDownload(rawUrl, baseName || fallbackName);
        });
      });
    });
  }

  function ensureMsgMoreButton(streamCol) {
    if (!state.msgHasMore) {
      if (scrollObserver && scrollObserverTarget?.sentinelId === "msgMoreBtn") {
        scrollObserver.disconnect();
        scrollObserver = null;
        scrollObserverTarget = null;
      }
      document.getElementById("msgMoreWrap")?.remove();
      return;
    }
    let moreWrap = document.getElementById("msgMoreWrap");
    if (!moreWrap && streamCol) {
      moreWrap = document.createElement("div");
      moreWrap.className = "load-more-wrap";
      moreWrap.id = "msgMoreWrap";
      moreWrap.innerHTML = '<button type="button" class="btn-primary" id="msgMoreBtn">加载更多消息</button>';
      streamCol.appendChild(moreWrap);
      document.getElementById("msgMoreBtn")?.addEventListener("click", () => {
        if (state.loadingMore) return;
        state.lastLoadMoreError = false;
        loadMessages(false);
      });
      attachInfiniteScroll("msgMoreBtn", () => {
        loadMessages(false);
      });
    } else {
      setLoadMoreButtonState("msgMoreBtn", "idle", "加载更多消息");
      if (!scrollObserver || scrollObserverTarget?.sentinelId !== "msgMoreBtn") {
        attachInfiniteScroll("msgMoreBtn", () => {
          loadMessages(false);
        });
      } else {
        recheckInfiniteScroll();
      }
    }
  }

  function appendMessages(newRows, startIdx) {
    const slot = document.getElementById("msgContentSlot");
    const listEl = slot?.querySelector(".msg-list");
    if (!slot || !listEl) { renderMessages(); return; }
    const curMemObj = state.members.find((m) => m.name === state.selectedMember);
    if (newRows.length) {
      const appendedCards = [];
      let lastGroup = listEl.querySelector(".msg-day-group:last-of-type");
      newRows.forEach((m, offset) => {
        const idx = startIdx + offset;
        const timeText = fmtTime(m.published_at || m.time || m.created_at || "");
        const { key: dateKey, label: dateLabel } = formatMsgDateDivider(m.published_at || m.time || m.created_at || timeText);
        if (!lastGroup || (dateKey && lastGroup.getAttribute("data-msg-date-anchor") !== dateKey)) {
          const sec = document.createElement("section");
          sec.className = "msg-day-group";
          if (dateKey) sec.setAttribute("data-msg-date-anchor", dateKey);
          if (dateLabel) {
            sec.innerHTML = `<div class="msg-date-divider"><span class="msg-date-pill">${esc(dateLabel)}</span></div>`;
          }
          listEl.appendChild(sec);
          lastGroup = sec;
        }
        const tmp = document.createElement("div");
        tmp.innerHTML = buildMessageCardHtml(m, idx, curMemObj).replace("__BURST_CLS__", "").trim();
        const card = tmp.firstElementChild;
        if (card) {
          lastGroup.appendChild(card);
          appendedCards.push(card);
        }
      });
      bindMessageCards(appendedCards, slot, curMemObj);
      setupTimelineScrollSpy(slot);
    }
    ensureMsgMoreButton(slot.querySelector(".msg-stream-col"));
  }

  function renderMessagesContent() {
    pauseAllActiveMedia(null, { force: true });
    clearMediaObservers();
    clearTimelineScrollSpy();
    const slot = document.getElementById("msgContentSlot");
    if (!slot) return;
    slot.classList.remove("is-slot-loading");
    const curMemObj = state.members.find((m) => m.name === state.selectedMember);

    const msgDateAnchors = [];
    const seenDateAnchors = new Set();
    const msgListHtml = state.messages.length ? (() => {
      const dayGroups = [];
      let currentGroup = null;
      state.messages.forEach((m, idx) => {
        const mediaUrl = m.media_url || m.url || m.file_url || "";
        const mtype = String(m.type || "").toLowerCase();
        const timeText = fmtTime(m.published_at || m.time || m.created_at || "");
        const { key: dateKey, label: dateLabel } = formatMsgDateDivider(m.published_at || m.time || m.created_at || timeText);
        if (!currentGroup || (dateKey && dateKey !== currentGroup.key)) {
          if (dateKey && !seenDateAnchors.has(dateKey)) {
            seenDateAnchors.add(dateKey);
            msgDateAnchors.push({ key: dateKey, shortLabel: dateKey.slice(5), count: 0 });
          }
          currentGroup = { key: dateKey || "", label: dateLabel || "", cards: [], entries: [] };
          dayGroups.push(currentGroup);
        }
        const _curAnchor = msgDateAnchors.find((a) => a.key === dateKey);
        if (_curAnchor) _curAnchor.count += 1;
        const authorDisplay = String(m.member_display || m.member || state.selectedMember).replace(/_/g, " ");
        const _rawPub = String(m.published_at || m.time || m.created_at || "");
        const _pubTs = Date.parse(_rawPub.includes("T") ? _rawPub : _rawPub.replace(" ", "T"));
        const _isAv = Boolean(mediaUrl && (mtype === "video" || mtype === "voice" || mtype === "audio" || /\.(mp4|mov|webm|m4a|mp3|ogg|wav)(\?|$)/i.test(mediaUrl)));
        const _burstMeta = { author: authorDisplay, ts: Number.isNaN(_pubTs) ? 0 : _pubTs, canBurst: !_isAv && Boolean(authorDisplay) };
        const _prevEntry = currentGroup.entries[currentGroup.entries.length - 1];
        const _isBurstFollow = Boolean(
          _prevEntry && _prevEntry.canBurst && _burstMeta.canBurst &&
          _prevEntry.author === _burstMeta.author &&
          _prevEntry.ts > 0 && _burstMeta.ts > 0 &&
          Math.abs(_burstMeta.ts - _prevEntry.ts) <= 180000
        );
        if (_isBurstFollow) {
          if (!_prevEntry.burstPos) _prevEntry.burstPos = "head";
          else if (_prevEntry.burstPos === "tail") _prevEntry.burstPos = "mid";
          _burstMeta.burstPos = "tail";
        } else {
          _burstMeta.burstPos = "";
        }
        currentGroup.entries.push(_burstMeta);
        currentGroup.cards.push(buildMessageCardHtml(m, idx, curMemObj));
      });
      return dayGroups.map((g) => `
        <section class="msg-day-group" ${g.key ? `data-msg-date-anchor="${esc(g.key)}"` : ""}>
          ${g.label ? `<div class="msg-date-divider"><span class="msg-date-pill">${esc(g.label)}</span></div>` : ""}
          ${g.cards.map((html, i) => {
            const bp = (g.entries[i] && g.entries[i].burstPos) || "";
            const cls = bp === "head" ? "is-burst-head" : bp === "mid" ? "is-burst-follow" : bp === "tail" ? "is-burst-follow is-burst-tail" : "";
            return html.replace("__BURST_CLS__", cls);
          }).join("")}
        </section>
      `).join("");
    })() : buildEmptyStateHtml(state.msgFavOnly ? "当前条件下暂无已收藏消息" : "暂无匹配成员消息");

    const allRailMonths = (state.months || []).filter((mo) => Boolean(monthKey(mo)));
    const railYearGroups = [];
    const railYearMap = new Map();
    allRailMonths.forEach((mo) => {
      const val = monthKey(mo);
      const yr = val.slice(0, 4) || "其他";
      if (!railYearMap.has(yr)) {
        const grp = { year: yr, items: [] };
        railYearMap.set(yr, grp);
        railYearGroups.push(grp);
      }
      railYearMap.get(yr).items.push(mo);
    });
    const activeRailYear = (state.selectedMonth || "").slice(0, 4) || (railYearGroups[0] && railYearGroups[0].year) || "";
    const memberKeyPrefix = state.selectedMember || "__all__";
    if (activeRailYear) {
      state.railOpenYears[`${memberKeyPrefix}::${activeRailYear}`] = true;
    }
    const railDays = buildMonthRailDays(msgDateAnchors);
    const railItemsHtml = railYearGroups.map((grp) => {
      const yr = grp.year;
      const yKey = `${memberKeyPrefix}::${yr}`;
      const isOpen = allRailMonths.length <= 14 || yr === activeRailYear || Boolean(state.railOpenYears[yKey]);
      const monthsHtml = grp.items.map((mo) => {
        const val = monthKey(mo);
        const monLabel = `${Number(val.slice(5, 7)) || val.slice(5, 7)}月`;
        const cnt = typeof mo === "object" && mo && mo.count != null ? mo.count : "";
        const isAct = val === state.selectedMonth;
        const daysHtml = isAct && railDays.length
          ? `<div class="tl-days">${railDays.map((d, i) => {
              const cnt = Number(d.count || 0);
              const tierCls = cnt >= 7 ? "tl-tier-high" : cnt >= 3 ? "tl-tier-mid" : "tl-tier-low";
              return `<button type="button" class="tl-day ${tierCls} ${i === 0 ? "active" : ""}" data-tl-day="${esc(d.key)}" title="${esc(d.key)}${cnt ? ` · ${cnt} 条` : ""}">${esc(d.shortLabel)}</button>`;
            }).join("")}</div>`
          : "";
        return `<button type="button" class="tl-month ${isAct ? "active" : ""}" data-tl-month="${esc(val)}"><span>${esc(monLabel)}</span>${cnt !== "" ? `<span>${esc(String(cnt))}</span>` : ""}</button>${daysHtml}`;
      }).join("");
      return `
        <div class="tl-year-group ${isOpen ? "" : "is-collapsed"}" data-tl-year-group="${esc(yr)}">
          <button type="button" class="tl-year-btn" data-tl-year="${esc(yr)}" aria-expanded="${isOpen ? "true" : "false"}">
            <span class="tl-year-lbl">${esc(yr)}</span>
            <span class="tl-year-meta">${grp.items.length}个月 <span class="tl-year-caret" aria-hidden="true">${isOpen ? "▾" : "▸"}</span></span>
          </button>
          <div class="tl-year-months">${monthsHtml}</div>
        </div>
      `;
    }).filter(Boolean).join("");
    const hasRail = Boolean(railItemsHtml);

    slot.innerHTML = `
      <div class="msg-layout ${hasRail ? "" : "no-rail"}">
        <div class="msg-stream-col">
          <div class="msg-list">${msgListHtml}</div>
          ${state.msgHasMore ? '<div class="load-more-wrap" id="msgMoreWrap"><button type="button" class="btn-primary" id="msgMoreBtn">加载更多消息</button></div>' : ""}
        </div>
        ${hasRail ? `<aside class="timeline-rail" id="msgTimelineRail" aria-label="时间标尺">${railItemsHtml}</aside>` : ""}
      </div>
    `;
    const main = slot;

    main.querySelectorAll("#msgTimelineRail [data-tl-year]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const yr = btn.getAttribute("data-tl-year") || "";
        if (!yr) return;
        const yKey = `${state.selectedMember || "__all__"}::${yr}`;
        const grpEl = main.querySelector(`#msgTimelineRail [data-tl-year-group="${yr}"]`);
        const nextOpen = grpEl ? grpEl.classList.contains("is-collapsed") : !state.railOpenYears[yKey];
        state.railOpenYears[yKey] = nextOpen;
        if (grpEl) grpEl.classList.toggle("is-collapsed", !nextOpen);
        btn.setAttribute("aria-expanded", String(nextOpen));
        const caret = btn.querySelector(".tl-year-caret");
        if (caret) caret.textContent = nextOpen ? "▾" : "▸";
      });
    });
    main.querySelectorAll("#msgTimelineRail [data-tl-month]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const ym = btn.getAttribute("data-tl-month") || "";
        if (!ym) return;
        const yr = ym.slice(0, 4);
        if (yr) state.railOpenYears[`${state.selectedMember || "__all__"}::${yr}`] = true;
        state.selectedMonth = ym;
        state.selectedDate = "";
        window.scrollTo({ top: 0, behavior: "instant" });
        loadMessages(true);
      });
    });
    const activeRailMonthEl = document.querySelector("#msgTimelineRail .tl-month.active");
    const railContainerEl = document.getElementById("msgTimelineRail");
    if (activeRailMonthEl && railContainerEl && railContainerEl.scrollHeight > railContainerEl.clientHeight) {
      activeRailMonthEl.scrollIntoView({ block: "nearest" });
    }
    main.querySelectorAll("#msgTimelineRail [data-tl-day]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-tl-day") || "";
        void jumpToTimelineDay(key, btn);
      });
    });

    setupTimelineScrollSpy(main);
    bindMessageCards(main.querySelector(".msg-list") || main, main, curMemObj);

    document.getElementById("msgMoreBtn")?.addEventListener("click", () => {
      if (state.loadingMore) return;
      state.lastLoadMoreError = false;
      loadMessages(false);
    });
    if (state.msgHasMore) {
      attachInfiniteScroll("msgMoreBtn", () => {
        loadMessages(false);
      });
    }

    // If jumped from Global Search, scroll smoothly to the exact target message
    if (state.jumpMsgId) {
      const targetEl = main.querySelector(`[data-msgid="${CSS.escape(String(state.jumpMsgId))}"]`);
      if (targetEl) {
        setTimeout(() => targetEl.scrollIntoView({ behavior: "smooth", block: "center" }), 60);
      }
      state.jumpMsgId = "";
    }
  }

  function renderMessages() {
    ensureMessagesShell();
    syncMessagesFilterBar(true);
    renderMessagesContent();
  }

  // ---------------- BLOGS ----------------
  async function loadBlogs(pageOrReset = true) {
    setActiveNav("blogs");
    const ver = ++state.blogReqVer;
    const main = document.getElementById("appMain");
    const groups = state.blogGroup === "all" ? ["nogizaka", "sakurazaka", "hinatazaka"] : [state.blogGroup];
    const targetPage = typeof pageOrReset === "number" ? Math.max(1, Math.floor(pageOrReset)) : 1;
    const isReset = pageOrReset === true || targetPage === 1;
    const signal = resetAbortSignal();
    state.blogPage = targetPage;
    state.blogs = [];
    const slot = ensureBlogsShell();
    const authorCacheKey = state.blogGroup;
    if (state.blogAuthorsCache[authorCacheKey]) {
      state.blogAuthors = state.blogAuthorsCache[authorCacheKey];
      state.blogAuthorsLoading = false;
    } else if (isReset) {
      state.blogAuthors = [];
      state.blogAuthorsLoading = true;
    }
    syncBlogsFilterBar(false);
    if (slot) {
      if (!slot.querySelector(".blog-list")) {
        renderSlotSkeleton(slot, "blogs");
      } else {
        slot.classList.add("is-slot-loading");
      }
    }
    if (isReset && state.blogAuthorsCache[state.blogGroup]) {
      state.blogAuthors = state.blogAuthorsCache[state.blogGroup];
      state.blogAuthorsLoading = false;
    }
    try {
      const ap = state.blogAuthor ? `&author=${encodeURIComponent(state.blogAuthor)}` : "";
      const qp = state.blogQuery.trim() ? `&q=${encodeURIComponent(state.blogQuery.trim())}` : "";
      const dp = state.blogDate ? `&date=${encodeURIComponent(state.blogDate)}` : "";
      const matchedAuthorObj = state.blogAuthor
        ? (state.blogAuthors || state.blogAuthorsCache.all || []).find((a) => a.name === state.blogAuthor && a.group)
        : null;
      const fetchGroups = (state.blogGroup === "all" && matchedAuthorObj)
        ? [matchedAuthorObj.group]
        : groups;
      const perPage = state.blogDate ? 50 : ((fetchGroups.length > 1 && !state.blogAuthor) ? 4 : 12);
      const results = await Promise.all(
        fetchGroups.map((g) =>
          api(`/api/archive/blogs?group=${encodeURIComponent(g)}&page=${state.blogPage}&per_page=${perPage}${ap}${qp}${dp}`, signal ? { signal } : undefined)
            .catch(() => ({ posts: [], total_pages: 1, total: 0 }))
        )
      );
      if (ver !== state.blogReqVer) return;
      let batch = [];
      let maxPages = 1;
      results.forEach((r) => {
        const list = r.posts || r.blogs || r.items || [];
        list.forEach((p) => batch.push(p));
        const tp = Math.max(1, Number(r.total_pages || 1));
        if (tp > maxPages) maxPages = tp;
      });
      if (state.blogDate) {
        batch = batch.filter((p) => fmtTime(p.date || p.published_at || "").startsWith(state.blogDate));
      }
      batch.sort((a, b) => String(b.date || b.published_at || "").localeCompare(String(a.date || a.published_at || "")));
      state.blogs = batch;
      state.blogTotalPages = state.blogDate ? 1 : Math.max(state.blogPage, maxPages);
      state.blogHasMore = !state.blogDate && state.blogPage < state.blogTotalPages;
      state._restoreFocusId = "";
      renderBlogs();
      if (typeof pageOrReset === "number") {
        window.scrollTo({ top: 0, behavior: "smooth" });
      }

      // Defer author list until AFTER first-page blogs are painted (never compete for browser connections!)
      const cacheKey = state.blogGroup;
      if (!state.blogAuthorsCache[cacheKey]) {
        state.blogAuthorsLoading = true;
        syncBlogsFilterBar(true);
        api(`/api/archive/blog_authors?group=${encodeURIComponent(cacheKey)}`)
          .then((r) => {
            const fetchOk = Boolean(r && r.ok !== false && Array.isArray(r.authors));
            const rawAuthors = fetchOk ? r.authors : [];
            const mergedAuthors = [];
            const seenA = new Set();
            rawAuthors.forEach((a) => {
              const name = typeof a === "string" ? a : (a.name || a.author || "");
              if (name && !seenA.has(name)) {
                seenA.add(name);
                mergedAuthors.push({
                  name,
                  group: (typeof a === "object" && (a.group || a.group_key)) || (cacheKey === "all" ? "" : cacheKey),
                  total: typeof a === "object" ? (a.total || a.count || 0) : 0,
                });
              }
            });
            if (fetchOk) {
              state.blogAuthorsCache[cacheKey] = mergedAuthors;
            }
            if (state.blogGroup === cacheKey && state.section === "blogs") {
              state.blogAuthorsLoading = false;
              state.blogAuthors = mergedAuthors;
              syncBlogsFilterBar(true);
            }
          })
          .catch(() => {
            if (state.blogGroup === cacheKey && state.section === "blogs") {
              state.blogAuthorsLoading = false;
              syncBlogsFilterBar(true);
            }
          });
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (ver !== state.blogReqVer) return;
      const errSlot = document.getElementById("blogContentSlot") || main;
      if (errSlot) {
        errSlot.classList.remove("is-slot-loading");
        errSlot.innerHTML = `<div class="loading-box">加载博客失败：${esc(err && err.message ? err.message : "网络错误")}</div>`;
      }
    }
  }

  function buildBlogPagerHtml() {
    const total = Math.max(1, Number(state.blogTotalPages || 1));
    const cur = Math.max(1, Number(state.blogPage || 1));
    if (state.blogDate || total <= 1) return "";
    const tokens = [];
    if (total <= 7) {
      for (let i = 1; i <= total; i++) tokens.push(i);
    } else {
      tokens.push(1);
      const start = Math.max(2, cur - 1);
      const end = Math.min(total - 1, cur + 1);
      if (start > 2) tokens.push("...");
      for (let p = start; p <= end; p++) tokens.push(p);
      if (end < total - 1) tokens.push("...");
      tokens.push(total);
    }
    return `
      <nav class="pager-bar" aria-label="博客分页导航">
        <button type="button" class="pager-btn" data-bpage="${cur - 1}" ${cur <= 1 ? "disabled" : ""}>‹ 上一页</button>
        ${tokens.map((tk) => tk === "..."
          ? '<span class="pager-dots">…</span>'
          : `<button type="button" class="pager-btn ${tk === cur ? "active" : ""}" data-bpage="${tk}">${tk}</button>`
        ).join("")}
        <button type="button" class="pager-btn" data-bpage="${cur + 1}" ${cur >= total ? "disabled" : ""}>下一页 ›</button>
        <form class="pager-jump" id="blogJumpForm">
          <span>跳至</span>
          <input type="number" class="pager-input" id="blogJumpInput" min="1" max="${total}" placeholder="${cur}" aria-label="跳转页码" />
          <span>/ ${total} 页</span>
          <button type="submit" class="pager-btn">跳转</button>
        </form>
      </nav>
    `;
  }

  function ensureBlogsShell() {
    const main = document.getElementById("appMain");
    if (!main) return null;
    const existing = main.querySelector('[data-page-shell="blogs"]');
    if (existing) return document.getElementById("blogContentSlot");
    main.innerHTML = `
      <div data-page-shell="blogs">
        <section class="filter-bar" id="blogFilterBar">
          <div class="filter-collapse-hd" id="blogCollapseHd">
            <span class="filter-collapse-summary" id="blogCollapseSummary">博客筛选条件</span>
            <button type="button" class="filter-collapse-btn" id="blogCollapseBtn" aria-expanded="true">收起 ▴</button>
          </div>
          <div class="filter-body" id="blogFilterBody">
            <div class="filter-row filter-row-blog-primary">
              <div class="filter-chip-strip filter-chip-strip-4" id="blogGroupStrip">
                ${[["all", "全部团体"], ["nogizaka", "乃木坂46"], ["sakurazaka", "櫻坂46"], ["hinatazaka", "日向坂46"]].map(([k, lbl]) =>
                  `<button type="button" class="chip-btn" data-bgroup="${k}">${lbl}</button>`
                ).join("")}
              </div>
              <div class="filter-inline-pair">
                <div id="blogAuthorMount" class="gm-host gm-host-grow"></div>
                <button type="button" class="chip-btn filter-cal-btn" id="blogCalBtn">${ICO_CAL} <span id="blogCalBtnLabel">博客月历</span></button>
                <button type="button" class="chip-btn filter-clear-btn hidden" id="blogCalClear" aria-label="清除日期">${ICO_CLOSE}</button>
              </div>
            </div>
            <div class="filter-row">
              <input type="search" class="ctrl-input" id="blogSearchInput" placeholder="检索博客标题或正文…" />
            </div>
          </div>
        </section>
        <div id="blogContentSlot"></div>
      </div>
    `;
    document.getElementById("blogCollapseHd")?.addEventListener("click", () => {
      toggleFilterCollapsed("blogs");
      syncBlogsFilterBar(!isFilterCollapsed("blogs"));
    });
    const strip = document.getElementById("blogGroupStrip");
    strip?.querySelectorAll("[data-bgroup]").forEach((btn) => {
      btn.addEventListener("click", () => {
        strip.querySelectorAll("[data-bgroup]").forEach((el) => el.classList.toggle("active", el === btn));
        syncSpringCapsule(strip, false);
        state.blogGroup = btn.getAttribute("data-bgroup") || "all";
        state.blogAuthor = "";
        state.blogDate = "";
        savePrefs();
        syncBlogsFilterBar(false);
        loadBlogs(true);
      });
    });
    document.getElementById("blogCalBtn")?.addEventListener("click", () => openCalendarModal("blogs"));
    document.getElementById("blogCalClear")?.addEventListener("click", () => {
      state.blogDate = "";
      syncBlogsFilterBar(false);
      loadBlogs(true);
    });
    const blogSearchEl = document.getElementById("blogSearchInput");
    if (blogSearchEl) {
      let composing = false;
      blogSearchEl.addEventListener("compositionstart", () => { composing = true; });
      blogSearchEl.addEventListener("compositionend", () => {
        composing = false;
        const val = blogSearchEl.value;
        if (val !== state.blogQuery) {
          state.blogQuery = val;
          clearTimeout(state._blogSearchTimer);
          state._blogSearchTimer = setTimeout(() => { state._restoreFocusId = "blogSearchInput"; loadBlogs(true); }, 280);
        }
      });
      blogSearchEl.addEventListener("input", () => {
        if (composing) return;
        const val = blogSearchEl.value;
        state.blogQuery = val;
        clearTimeout(state._blogSearchTimer);
        state._blogSearchTimer = setTimeout(() => { state._restoreFocusId = "blogSearchInput"; loadBlogs(true); }, val.trim() ? 320 : 80);
      });
      blogSearchEl.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          clearTimeout(state._blogSearchTimer);
          state.blogQuery = blogSearchEl.value;
          state._restoreFocusId = "blogSearchInput";
          loadBlogs(true);
        }
      });
    }
    return document.getElementById("blogContentSlot");
  }

  function syncBlogsFilterBar(immediate = false) {
    const bar = document.getElementById("blogFilterBar");
    if (!bar) return;
    setPageAura(state.blogGroup === "all" ? "tri" : state.blogGroup);
    const blogCollapsed = isFilterCollapsed("blogs");
    const blogSummary = [state.blogGroup === "all" ? "全部团体" : groupLabel(state.blogGroup), state.blogAuthor || "全部作者", state.blogDate || "全部日期"].join(" · ");
    bar.classList.toggle("is-collapsed-bar", blogCollapsed);
    const sumEl = document.getElementById("blogCollapseSummary");
    if (sumEl) {
      sumEl.classList.toggle("is-summary", blogCollapsed);
      sumEl.textContent = blogCollapsed ? blogSummary : "博客筛选条件";
    }
    const colBtn = document.getElementById("blogCollapseBtn");
    if (colBtn) {
      colBtn.setAttribute("aria-expanded", String(!blogCollapsed));
      colBtn.textContent = blogCollapsed ? "筛选 ▾" : "收起 ▴";
    }
    const bodyEl = document.getElementById("blogFilterBody");
    if (bodyEl) bodyEl.classList.toggle("is-collapsed", blogCollapsed);

    const strip = document.getElementById("blogGroupStrip");
    if (strip) {
      strip.querySelectorAll("[data-bgroup]").forEach((el) => {
        el.classList.toggle("active", (el.getAttribute("data-bgroup") || "all") === state.blogGroup);
      });
      requestAnimationFrame(() => syncSpringCapsule(strip, immediate));
    }
    const authorMount = document.getElementById("blogAuthorMount");
    if (authorMount) {
      const aKey = `${state.blogGroup}:${(state.blogAuthors || []).length}:${state.blogAuthor}:${state.blogAuthorsLoading ? 1 : 0}`;
      if (authorMount.dataset.facetKey !== aKey) {
        authorMount.dataset.facetKey = aKey;
        mountGroupedSelect("blogAuthorMount", {
          options: (state.blogAuthors || []).map((a) => ({ value: a.name, label: a.name, group: a.group || "", count: a.total || 0 })),
          value: state.blogAuthor,
          allowAll: true,
          allLabel: (state.blogAuthors || []).length ? `全部作者 (${state.blogAuthors.length})` : "全部作者",
          unit: "篇",
          loading: Boolean(state.blogAuthorsLoading),
          loadingLabel: "正在加载作者列表…",
          onChange: (picked) => {
            state.blogAuthor = picked;
            state.blogDate = "";
            savePrefs();
            syncBlogsFilterBar(false);
            loadBlogs(true);
          },
        });
      }
    }
    const calBtn = document.getElementById("blogCalBtn");
    if (calBtn) calBtn.classList.toggle("active", Boolean(state.blogDate));
    const calLbl = document.getElementById("blogCalBtnLabel");
    if (calLbl) calLbl.textContent = state.blogDate || "博客月历";
    document.getElementById("blogCalClear")?.classList.toggle("hidden", !state.blogDate);

    const blogSearchEl = document.getElementById("blogSearchInput");
    if (blogSearchEl && document.activeElement !== blogSearchEl && blogSearchEl.value !== state.blogQuery) {
      blogSearchEl.value = state.blogQuery;
    }
  }

  function renderBlogsContent() {
    const slot = document.getElementById("blogContentSlot");
    if (!slot) return;
    slot.classList.remove("is-slot-loading");
    slot.innerHTML = `
      <div class="blog-list">
        ${state.blogs.length ? (() => {
          return state.blogs.map((b) => {
            const cover = b.cover ? toThumbUrl(resolveBlogImg(b.cover)) : "";
            const cleanExcerpt = cleanArchiveText(String(b.excerpt || b.preview || "").replace(/【图片\d+】/g, "")).trim();
            const imgCount = Number(b.image_count || (Array.isArray(b.images) ? b.images.length : 0) || 0);
            const gKey = normGroup(b.group || b.group_key);
            return `
              <article class="blog-row-card ${cover ? "has-cover" : ""}" data-group="${esc(gKey)}" data-open-blog="${esc(b.id)}">
                <div class="blog-row-meta">
                  <span class="blog-meta-who">
                    <span class="gdot" style="background:${groupColor(gKey)}"></span>
                    <span class="blog-meta-group">${esc(groupLabel(gKey))}</span>
                    <span class="blog-meta-sep" aria-hidden="true">·</span>
                    <strong class="blog-meta-author">${esc(b.author || "")}</strong>
                  </span>
                  <span class="blog-meta-sep blog-meta-sep-mid" aria-hidden="true">·</span>
                  <span class="blog-meta-tail">
                    <span class="blog-meta-date">${esc(b.date || b.published_at || "")}</span>
                    ${b.has_translation || b.translated ? `<span class="tag-trans" data-group="${esc(gKey)}">訳 · 已翻译</span>` : ""}
                  </span>
                </div>
                <div class="blog-row-main">
                  ${b.title_zh && b.title_zh !== b.title ? `<div class="blog-row-title-jp">${escHighlight(b.title || "", state.blogQuery)}</div>` : ""}
                  <h3 class="blog-row-title">${escHighlight((b.title_zh && b.title_zh !== b.title) ? b.title_zh : (b.title || "无标题"), state.blogQuery)}</h3>
                  <div class="blog-row-excerpt">${escHighlight(cleanExcerpt, state.blogQuery)}</div>
                </div>
                ${cover ? `<div class="blog-cover-wrap"><img class="blog-row-cover" src="${esc(cover)}" alt="" loading="lazy" />${imgCount > 0 ? `<span class="blog-img-badge" aria-label="含 ${imgCount} 张图片"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect x="2" y="3" width="12" height="10" rx="2"/><circle cx="5.8" cy="6.5" r="1"/><path d="M2.5 11.5l3.2-3 2.5 2.2 2.2-1.8 3.1 2.6"/></svg>${imgCount}</span>` : ""}</div>` : ""}
              </article>
            `;
          }).join("");
        })() : buildEmptyStateHtml("暂无匹配官方博客")}
      </div>
      ${buildBlogPagerHtml()}
    `;

    slot.querySelectorAll("[data-bpage]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = Number(btn.getAttribute("data-bpage") || 1);
        if (p >= 1 && p <= (state.blogTotalPages || 1) && p !== state.blogPage) {
          loadBlogs(p);
        }
      });
    });
    document.getElementById("blogJumpForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      const raw = Number.parseInt((document.getElementById("blogJumpInput")?.value || "").trim(), 10);
      if (!Number.isFinite(raw) || raw < 1) return;
      const clamped = Math.min(state.blogTotalPages || 1, raw);
      loadBlogs(clamped);
    });
    slot.querySelectorAll("[data-open-blog]").forEach((el) => {
      el.addEventListener("click", () => openBlogById(el.getAttribute("data-open-blog")));
    });
  }

  function renderBlogs() {
    ensureBlogsShell();
    syncBlogsFilterBar(true);
    renderBlogsContent();
  }

  function updateBlogReadProgress() {
    const bodyEl = document.getElementById("bmBody");
    const fillEl = document.getElementById("bmReadProgressFill");
    if (!bodyEl || !fillEl) return;
    const maxScroll = Math.max(0, bodyEl.scrollHeight - bodyEl.clientHeight);
    const ratio = maxScroll > 0 ? Math.min(1, Math.max(0, bodyEl.scrollTop / maxScroll)) : 0;
    fillEl.style.transform = `scaleX(${ratio.toFixed(4)})`;
  }

  const MODAL_LOCK_IDS = ["blogModal", "calModal", "searchModal", "confirmModal", "lightbox"];
  let modalLockObserver = null;

  function syncModalScrollLock() {
    const hasOpenModal = MODAL_LOCK_IDS.some((id) => {
      const el = document.getElementById(id);
      return Boolean(el && !el.classList.contains("hidden"));
    });
    const root = document.documentElement;
    const isLocked = root.classList.contains("sakamichi-modal-open");
    if (hasOpenModal && !isLocked) {
      const sbWidth = Math.max(0, window.innerWidth - root.clientWidth);
      root.style.setProperty("--sakamichi-scrollbar-comp", `${sbWidth}px`);
      root.classList.add("sakamichi-modal-open");
    } else if (!hasOpenModal && isLocked) {
      root.classList.remove("sakamichi-modal-open");
      root.style.removeProperty("--sakamichi-scrollbar-comp");
    }
  }

  function setupModalScrollLock() {
    if (typeof MutationObserver === "undefined") return;
    if (modalLockObserver) {
      try { modalLockObserver.disconnect(); } catch (_) {}
    }
    modalLockObserver = new MutationObserver(() => syncModalScrollLock());
    for (const id of MODAL_LOCK_IDS) {
      const el = document.getElementById(id);
      if (el) {
        modalLockObserver.observe(el, { attributes: true, attributeFilter: ["class"] });
      }
    }
    syncModalScrollLock();
  }

  async function openBlogById(id) {
    if (!id) return;
    pauseAllActiveMedia(null, { force: true });
    const modal = document.getElementById("blogModal");
    const body = document.getElementById("bmBody");
    const progEl = document.getElementById("bmReadProgress");
    const fillEl = document.getElementById("bmReadProgressFill");
    if (progEl) progEl.setAttribute("data-group", "");
    if (fillEl) fillEl.style.transform = "scaleX(0)";
    body.scrollTop = 0;
    const metaEl = document.getElementById("bmMeta");
    const titleEl = document.getElementById("bmTitle");
    const titleJpEl = document.getElementById("bmTitleJp");
    if (metaEl) metaEl.textContent = "";
    if (titleEl) titleEl.textContent = "";
    if (titleJpEl) { titleJpEl.textContent = ""; titleJpEl.classList.add("hidden"); }
    modal.classList.remove("hidden");
    syncModalScrollLock();
    body.innerHTML = `
      <div class="sk-blog-modal" role="status" aria-label="正在加载博客正文">
        <div class="sk-box sk-line" style="width:min(45%,180px);height:12px;"></div>
        <div class="sk-box sk-line" style="width:min(80%,360px);height:26px;margin-bottom:6px;"></div>
        <div class="sk-box sk-line" style="width:96%;"></div>
        <div class="sk-box sk-line" style="width:92%;"></div>
        <div class="sk-box sk-line" style="width:84%;"></div>
        <div class="sk-box" style="width:min(100%,420px);height:200px;margin:6px 0;"></div>
        <div class="sk-box sk-line" style="width:90%;"></div>
        <div class="sk-box sk-line" style="width:72%;"></div>
      </div>
    `;
    try {
      state.furiganaOn = false;
      state.furiganaHtml = "";
      state.furiganaTitleHtml = "";
      state.furiganaBlocks = [];
      document.getElementById("bmFuriganaBtn")?.classList.remove("active");
      const _fgSpan = document.querySelector("#bmFuriganaBtn span");
      if (_fgSpan) _fgSpan.textContent = "振假名";
      const data = await api(`/api/archive/blogs?id=${encodeURIComponent(id)}`);
      state.activeBlog = data.post || data.blog || data;
      renderBlogModal();
      body.scrollTop = 0;
      updateBlogReadProgress();
    } catch {
      body.innerHTML = '<div class="loading-box">加载博客失败</div>';
    }
  }

  function sanitizeInlineBlogStyle(rawStyle) {
    const out = [];
    for (const part of String(rawStyle || "").split(";")) {
      const colon = part.indexOf(":");
      if (colon <= 0) continue;
      const prop = part.slice(0, colon).trim().toLowerCase();
      const val = part.slice(colon + 1).trim();
      if (prop === "color" && /^(?:#[0-9a-f]{3,8}|rgba?\(\s*\d+(?:\.\d+)?\s*(?:,\s*\d+(?:\.\d+)?\s*){2,3}\)|[a-z]{3,20})$/i.test(val)) {
        out.push(`color:${val}`);
      } else if (prop === "text-align" && /^(?:left|center|right)$/i.test(val)) {
        out.push(`text-align:${val.toLowerCase()}`);
      } else if (prop === "font-weight" && /^(?:bold|normal|[1-9]00)$/i.test(val)) {
        out.push(`font-weight:${val.toLowerCase()}`);
      }
    }
    return out.join(";");
  }

  function buildBlogImgTagHtml(src) {
    const isGif = /\.gif(?:[?#]|$)/i.test(src);
    const cls = isGif ? ' class="blog-inline-emoji"' : "";
    return `<img src="${esc(src)}"${cls} alt="" loading="lazy" />`;
  }

  function sanitizeOriginalBlogHtml(rawHtml, imgMapper) {
    const raw = String(rawHtml || "");
    if (!raw) return "";
    let input = raw;
    if (!/<img\b/i.test(input) && /【图片\d+】/.test(input)) {
      input = input.replace(/【图片(\d+)】/g, (_, num) => {
        const src = imgMapper.resolveSlot(Number(num) - 1, "");
        return src ? `<img src="${esc(src)}" />` : "";
      });
    }
    const hasBlockOrBr = /<(?:br|p|div)\b/i.test(input);
    const normalized = hasBlockOrBr ? input : input.replace(/\r?\n/g, "<br>");
    if (typeof DOMParser === "undefined") {
      return normalized.replace(/<(?!\/?(?:br|p|div|span|em|strong|b|i|u|ruby|rt|rp|img)\b)[^>]*>/gi, "");
    }
    const ALLOWED = new Set([
      "P", "DIV", "BR", "HR", "SPAN", "FONT", "B", "STRONG", "I", "EM", "U",
      "CENTER", "RUBY", "RT", "RP", "A", "IMG", "BLOCKQUOTE", "UL", "OL", "LI",
    ]);
    const doc = new DOMParser().parseFromString(normalized, "text/html");
    let imgSlot = 0;

    function walk(node) {
      if (node.nodeType === Node.TEXT_NODE) {
        return esc(node.nodeValue || "");
      }
      if (node.nodeType !== Node.ELEMENT_NODE) return "";
      const tag = node.tagName.toUpperCase();
      if (tag === "SCRIPT" || tag === "STYLE" || tag === "NOSCRIPT") return "";
      if (tag === "BR" || tag === "HR") return `<${tag.toLowerCase()}>`;
      if (tag === "IMG") {
        const src = imgMapper.resolveSlot(imgSlot, node.getAttribute("src") || "");
        imgSlot += 1;
        return src ? buildBlogImgTagHtml(src) : "";
      }
      const inner = Array.from(node.childNodes).map(walk).join("");
      if (!ALLOWED.has(tag)) return inner;
      if (tag === "A") {
        const hasImgChild = Boolean(node.querySelector("img"));
        const visibleText = (node.textContent || "").replace(/\s+/g, "");
        if (hasImgChild && !visibleText) return inner;
        const href = String(node.getAttribute("href") || "").trim();
        if (!/^https?:\/\//i.test(href)) return inner;
        return `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer">${inner}</a>`;
      }
      if (tag === "FONT") {
        const c = String(node.getAttribute("color") || "").trim();
        const safeColor = /^(?:#[0-9a-f]{3,8}|[a-z]{3,20})$/i.test(c) ? ` style="color:${esc(c)}"` : "";
        return `<span${safeColor}>${inner}</span>`;
      }
      const safeStyle = sanitizeInlineBlogStyle(node.getAttribute("style") || "");
      const styleAttr = safeStyle ? ` style="${esc(safeStyle)}"` : "";
      return `<${tag.toLowerCase()}${styleAttr}>${inner}</${tag.toLowerCase()}>`;
    }

    return Array.from(doc.body.childNodes).map(walk).join("");
  }

  function renderBlogModal() {
    const b = state.activeBlog;
    if (!b) return;
    const gKey = normGroup(b.group || b.group_key);
    const catalogCode = formatArchiveCode(gKey, b.date || b.published_at || "", b.id);
    const progEl = document.getElementById("bmReadProgress");
    if (progEl) progEl.setAttribute("data-group", gKey);
    const margEl = document.getElementById("bmLeftMarginalia");
    if (margEl) {
      const gEn = gKey === "nogizaka" ? "NOGIZAKA46" : gKey === "sakurazaka" ? "SAKURAZAKA46" : gKey === "hinatazaka" ? "HINATAZAKA46" : "SAKAMICHI";
      const dtShort = fmtTime(b.date || b.published_at || "").slice(0, 10).replace(/-/g, ".");
      margEl.textContent = [catalogCode, dtShort, b.author || "", gEn].filter(Boolean).join(" · ");
    }
    const metaEl = document.getElementById("bmMeta");
    if (metaEl) {
      metaEl.innerHTML = `${esc(groupLabel(gKey))} · <span class="bm-meta-author">${esc(b.author || "")}</span> · <span class="bm-meta-time">${esc(fmtTime(b.date || b.published_at || ""))}</span> · <span class="bm-meta-code">${esc(catalogCode)}</span>`;
    }
    const rawT = String(b.title || "无标题").trim();
    const zhT = String(b.title_zh || "").trim();
    const hasZh = Boolean(zhT && zhT !== rawT);
    const titleJpEl = document.getElementById("bmTitleJp");
    const titleEl = document.getElementById("bmTitle");
    const safeTitleRuby = state.furiganaOn && state.furiganaTitleHtml
      ? state.furiganaTitleHtml.replace(/<(?!\/?(?:ruby|rt|rp)\b)[^>]*>/gi, "")
      : "";
    if (hasZh && state.blogReadMode !== "ja") {
      if (titleJpEl) {
        if (safeTitleRuby) titleJpEl.innerHTML = safeTitleRuby;
        else titleJpEl.textContent = rawT;
        titleJpEl.classList.toggle("hidden", state.blogReadMode === "zh");
      }
      if (titleEl) {
        titleEl.setAttribute("data-lang", "zh");
        titleEl.textContent = zhT;
      }
    } else {
      if (titleJpEl) {
        titleJpEl.textContent = "";
        titleJpEl.classList.add("hidden");
      }
      if (titleEl) {
        titleEl.setAttribute("data-lang", "ja");
        if (safeTitleRuby) titleEl.innerHTML = safeTitleRuby;
        else titleEl.textContent = rawT;
      }
    }
    let rawImgs = b.resolved_images || b.images || [];
    if (!rawImgs.length && b.image_paths_json) {
      try { rawImgs = JSON.parse(b.image_paths_json); } catch {}
    }
    if (!rawImgs.length && b.images_json) {
      try { rawImgs = JSON.parse(b.images_json); } catch {}
    }
    const imgs = (Array.isArray(rawImgs) ? rawImgs : []).map(resolveBlogImg).filter(Boolean);

    const origHtml = b.body_html || b.body_text || b.content || "";
    const transText = b.translation || b.translated_content || "";
    let baseBlocks = [];
    if (b.content_json) {
      try {
        const parsed = typeof b.content_json === "string" ? JSON.parse(b.content_json) : b.content_json;
        if (Array.isArray(parsed) && parsed.length) baseBlocks = parsed;
      } catch {}
    }

    const activeBlocks = (state.furiganaOn && Array.isArray(state.furiganaBlocks) && state.furiganaBlocks.length)
      ? state.furiganaBlocks
      : baseBlocks;

    const hasTranslation = Boolean(
      String(transText || "").trim() ||
      baseBlocks.some((blk) => blk && blk.type === "text" && String(blk.zh || "").trim())
    );
    const effectiveMode = hasTranslation ? state.blogReadMode : "ja";

    document.getElementById("bmModeGroup")?.classList.toggle("hidden", !hasTranslation);
    document.getElementById("bmTranslateBtn")?.classList.toggle("hidden", hasTranslation || !state.canTranslateBlog);
    const showDel = Boolean(hasTranslation && state.isAdmin);
    document.getElementById("bmDelTransBtn")?.classList.toggle("hidden", !showDel);
    document.getElementById("bmMoreDangerSep")?.classList.toggle("hidden", !showDel);
    document.getElementById("bmMoreMenu")?.classList.add("hidden");
    document.getElementById("bmMoreBtn")?.setAttribute("aria-expanded", "false");
    document.querySelectorAll("#bmModeGroup .seg-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-mode") === state.blogReadMode);
    });

    let renderedHtml = "";
    if (activeBlocks.length && effectiveMode !== "ja") {
      const totalImgSlots = activeBlocks.filter((blk) => blk && blk.type === "img").length;
      const imgMapper = buildBlogImgMapper(b, imgs, totalImgSlots);
      const parts = [];
      let imgIdx = 0;
      for (const blk of activeBlocks) {
        if (blk && blk.type === "img") {
          const src = imgMapper.resolveSlot(imgIdx, blk.src || "");
          imgIdx += 1;
          if (src) parts.push(buildBlogImgTagHtml(src));
          continue;
        }
        const jpRaw = cleanArchiveText((blk && blk.jp) || "");
        const jpSafe = state.furiganaOn
          ? jpRaw.replace(/<(?!\/?(?:br|p|em|strong|b|i|ruby|rt|rp)\b)[^>]*>/gi, "").replace(/\r?\n/g, "<br>")
          : esc(jpRaw).replace(/\r?\n/g, "<br>");
        const zhSafe = esc(cleanArchiveText((blk && blk.zh) || "").trim()).replace(/\r?\n/g, "<br>");
        if (effectiveMode === "zh") {
          parts.push(zhSafe ? `<div>${zhSafe}</div>` : (jpSafe ? `<em>${jpSafe}</em>` : ""));
        } else {
          parts.push(zhSafe ? `<em>${jpSafe}</em><div>${zhSafe}</div>` : (jpSafe ? `<em>${jpSafe}</em>` : ""));
        }
      }
      for (const extra of imgMapper.getUnplacedImgs()) {
        parts.push(buildBlogImgTagHtml(extra));
      }
      renderedHtml = parts.filter(Boolean).join("");
    } else if (effectiveMode === "ja") {
      const rawJa = (state.furiganaOn && state.furiganaHtml) ? state.furiganaHtml : origHtml;
      const totalImgSlots = (rawJa.match(/<img\b/gi) || []).length;
      const imgMapper = buildBlogImgMapper(b, imgs, totalImgSlots);
      renderedHtml = sanitizeOriginalBlogHtml(rawJa, imgMapper);
      const extraHtml = imgMapper.getUnplacedImgs().map((u) => buildBlogImgTagHtml(u)).join("");
      renderedHtml += extraHtml;
    } else {
      const rawFallback = effectiveMode === "zh"
        ? (transText || origHtml).replace(/<em>[\s\S]*?<\/em>/gi, "")
        : (transText || origHtml);
      let safe = rawFallback
        .replace(/<(?!\/?(?:br|p|em|strong|b|i|ruby|rt|rp|img)\b)[^>]*>/gi, "")
        .replace(/\r?\n/g, "<br>")
        .replace(/(<\/em>)(?:\s*<br\s*\/?>)+/gi, "$1")
        .replace(/(?:<br\s*\/?>\s*)+(<em\b)/gi, "$1")
        .replace(/^(?:\s*<br\s*\/?>)+/i, "")
        .replace(/(?:<br\s*\/?>\s*){3,}/gi, "<br><br>");
      const usedIdx = new Set();
      safe = safe.replace(/【图片(\d+)】/g, (_, num) => {
        const i = Number(num) - 1;
        if (imgs[i]) {
          usedIdx.add(i);
          return buildBlogImgTagHtml(imgs[i]);
        }
        return "";
      });
      const extraImgs = /<img\b/i.test(safe)
        ? ""
        : imgs.filter((_, i) => !usedIdx.has(i)).map((u) => buildBlogImgTagHtml(u)).join("");
      renderedHtml = safe + extraImgs;
    }

    const body = document.getElementById("bmBody");
    body.setAttribute("data-read-mode", effectiveMode);
    body.setAttribute("data-font-size", state.blogFontSize || "md");
    body.innerHTML = renderedHtml;
    body.querySelectorAll("img").forEach((imgEl) => {
      imgEl.addEventListener("error", () => {
        imgEl.style.display = "none";
      });
      imgEl.addEventListener("load", () => {
        const nw = imgEl.naturalWidth || 0;
        const nh = imgEl.naturalHeight || 0;
        if (nw > 0 && nh > 0 && (Math.min(nw, nh) <= 60 || (nw <= 64 && nh <= 64))) {
          imgEl.classList.add("blog-inline-emoji");
        }
      });
      imgEl.addEventListener("click", () => {
        if (imgEl.classList.contains("blog-inline-emoji")) return;
        const galleryImgs = Array.from(body.querySelectorAll("img:not(.blog-inline-emoji)"))
          .filter((x) => x.style.display !== "none");
        const clickedIdx = Math.max(0, galleryImgs.indexOf(imgEl));
        const all = galleryImgs.map((x) => ({ url: x.src, member: b.author, caption: b.title, _allowSource: false }));
        openLightbox(all, clickedIdx);
      });
    });
  }

  // ---------------- GALLERY ----------------
  async function loadGallery(reset = true) {
    setActiveNav("gallery");
    if (!reset && state.loadingMore) return;
    const ver = ++state.galleryReqVer;
    const lmToken = ++state.loadMoreVer;
    const nextPage = reset ? 1 : state.galleryPage + 1;
    const main = document.getElementById("appMain");
    const signal = reset ? resetAbortSignal() : resetLoadMoreAbortSignal();
    if (reset) {
      state.galleryPage = 1;
      state.galleryItems = [];
      const slot = ensureGalleryShell();
      syncGalleryFilterBar(false);
      refreshGalleryFilterFacets();
      if (slot) {
        if (!slot.querySelector("#galGrid")) {
          renderSlotSkeleton(slot, "gallery");
        } else {
          slot.classList.add("is-slot-loading");
        }
      }
    } else {
      state.loadingMore = true;
      state.lastLoadMoreError = false;
      setLoadMoreButtonState("galMoreBtn", "loading", "加载更多写真");
    }
    try {
      const p = new URLSearchParams({
        source: state.gallerySource,
        page: String(nextPage),
        per_page: "18",
        order: state.galleryOrder,
      });
      if (state.galleryMember) p.set("member", state.galleryMember);
      if (state.galleryYear) p.set("year", state.galleryYear);
      const facetsPromise = reset ? fetchGalleryFacets() : null;
      const [data] = await Promise.all([
        api(`/api/archive/gallery?${p.toString()}`, signal ? { signal } : undefined),
        facetsPromise ? facetsPromise.catch(() => null) : Promise.resolve(null),
      ]);
      if (ver !== state.galleryReqVer) return;
      const rows = (data.photos || data.items || []).map((item) => {
        const fullUrl = item.url || item.thumb_url || item.thumb || "";
        const rawMem = item.member_dir || item.member || item.author || "";
        return {
          id: item.id != null ? String(item.id) : "",
          blog_id: item.blog_id != null ? String(item.blog_id) : "",
          source: item.source || (item.blog_id ? "blog" : "message"),
          group: item.group || item.group_key || "",
          url: fullUrl,
          thumb: item.thumb_url || item.thumb || toThumbUrl(fullUrl),
          member: cleanMemberLabel(item.member_name || item.member_display || rawMem),
          member_dir: rawMem,
          published_at: fmtTime(item.published_at || item.date || ""),
          caption: item.caption || item.title || item.text || "",
          w: Number(item.w || item.width || 0),
          h: Number(item.h || item.height || 0),
        };
      });
      const prevLen = reset ? 0 : state.galleryItems.length;
      state.galleryPage = nextPage;
      state.galleryItems = reset ? rows : state.galleryItems.concat(rows);
      state.galleryHasMore = Boolean(data.has_more);
      if (reset) {
        renderGallery();
      } else {
        appendGalleryItems(rows, prevLen);
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (ver !== state.galleryReqVer) return;
      if (!reset) {
        state.lastLoadMoreError = true;
        setLoadMoreButtonState("galMoreBtn", "error", "加载更多写真");
        showToast("加载更多写真失败，请点击重试", true);
        return;
      }
      const errSlot = document.getElementById("galContentSlot") || main;
      if (errSlot) {
        errSlot.classList.remove("is-slot-loading");
        errSlot.innerHTML = `<div class="loading-box">加载相册失败：${esc(err && err.message ? err.message : "网络错误")}</div>`;
      }
    } finally {
      if (lmToken === state.loadMoreVer) {
        state.loadingMore = false;
      }
    }
  }

  let galleryFacetsVer = 0;
  function fetchGalleryFacets() {
    const fver = ++galleryFacetsVer;
    const needMembers = !state.galleryMembers.length;
    const src = state.gallerySource;
    const mem = state.galleryMember;
    if (needMembers) {
      state.galleryMembersLoading = true;
      refreshGalleryFilterFacets();
    }
    return Promise.all([
      needMembers ? api("/api/archive/gallery_members").catch(() => null) : Promise.resolve(null),
      api(`/api/archive/gallery_years?source=${encodeURIComponent(src)}${mem ? `&member=${encodeURIComponent(mem)}` : ""}`).catch(() => null),
    ]).then(([gm, gy]) => {
      if (needMembers) {
        state.galleryMembersLoading = false;
      }
      if (gm && Array.isArray(gm.members) && gm.members.length) {
        state.galleryMembers = gm.members;
      }
      if (fver === galleryFacetsVer && gy && Array.isArray(gy.years)) {
        state.galleryYears = gy.years;
      }
      if (state.section === "gallery") {
        refreshGalleryFilterFacets();
      }
    }).catch(() => {
      if (needMembers) {
        state.galleryMembersLoading = false;
        if (state.section === "gallery") {
          refreshGalleryFilterFacets();
        }
      }
    });
  }

  function estMasonryWeight(p) {
    const ratio = (p.w && p.h) ? Math.min(2.4, Math.max(0.45, p.h / p.w)) : 1.25;
    return ratio + 0.22;
  }

  function bindMasonryImgLoad(root) {
    if (!root) return;
    root.querySelectorAll(".masonry-card img.is-loading").forEach((img) => {
      const done = () => img.classList.remove("is-loading");
      if (img.complete) {
        done();
      } else {
        img.addEventListener("load", done, { once: true });
        img.addEventListener("error", done, { once: true });
      }
    });
  }

  function buildWashiStickerHtml(p) {
    const isBlog = p.source === "blog" || Boolean(p.blog_id);
    const fullDate = String(p.published_at || "").slice(0, 10);
    const curYear = String(new Date().getFullYear());
    const shortDate = fullDate ? (fullDate.startsWith(curYear) ? fullDate.slice(5, 10) : fullDate.slice(2, 10)) : "";
    const srcLbl = isBlog ? "博客" : "消息";
    const gk = resolveItemGroupKey(p) || p.group || "";
    const titleText = [p.member, fullDate, srcLbl].filter(Boolean).join(" · ");
    return `<span class="toploader-washi-sticker" title="${esc(titleText)}"><span class="gdot" style="background:${groupColor(gk)}"></span><span class="washi-name">${esc(p.member)}</span>${shortDate ? `<span class="washi-date"><span class="washi-sep">·</span>${esc(shortDate)}</span>` : ""}</span>`;
  }

  function buildGalleryCardHtml(p, idx, isMasonry) {
    const loadAttr = idx < 8 ? 'loading="eager"' : 'loading="lazy"';
    const prioAttr = idx < 4 ? ' fetchpriority="high"' : "";
    if (isMasonry) {
      const hasDim = Boolean(p.w && p.h);
      const arStyle = hasDim ? ` style="aspect-ratio:${p.w}/${p.h};"` : "";
      const clsAttr = hasDim ? "" : ' class="is-loading"';
      return `
        <article class="masonry-card" data-gidx="${idx}">
          <div class="toploader-sleeve">
            <div class="photo-thumb-wrap">
              <img src="${esc(p.thumb || p.url)}" alt=""${clsAttr} ${loadAttr}${prioAttr} decoding="async"${arStyle} />
              <span class="toploader-glint" aria-hidden="true"></span>
              <span class="toploader-sweep" aria-hidden="true"></span>
              ${buildWashiStickerHtml(p)}
            </div>
          </div>
        </article>
      `;
    }
    return `
      <article class="photo-card" data-gidx="${idx}">
        <div class="toploader-sleeve">
          <div class="photo-thumb-wrap">
            <img src="${esc(p.thumb || p.url)}" alt="" ${loadAttr}${prioAttr} decoding="async" />
            <span class="toploader-glint" aria-hidden="true"></span>
            <span class="toploader-sweep" aria-hidden="true"></span>
            ${buildWashiStickerHtml(p)}
            <span class="photo-zoom" aria-hidden="true">${ICO_EXPAND}</span>
          </div>
        </div>
      </article>
    `;
  }

  function refreshGalleryFilterFacets() {
    const memberMount = document.getElementById("galMemberMount");
    if (memberMount) {
      const mKey = `${(state.galleryMembers || []).length}:${state.galleryMember}:${state.galleryMembersLoading ? 1 : 0}`;
      if (memberMount.dataset.facetKey !== mKey) {
        memberMount.dataset.facetKey = mKey;
        mountGroupedSelect("galMemberMount", {
          options: (state.galleryMembers || []).map((m) => ({
            value: m.name,
            label: cleanMemberLabel(m.display || m.name),
            group: m.group || "",
            count: m.total_photos || m.count || 0,
          })),
          value: state.galleryMember,
          allowAll: true,
          allLabel: (state.galleryMembers || []).length ? `全部成员 (${state.galleryMembers.length})` : "全部成员",
          unit: "张",
          loading: Boolean(state.galleryMembersLoading),
          loadingLabel: "正在加载成员列表…",
          onChange: (picked) => {
            state.galleryMember = picked;
            state.galleryYear = "";
            savePrefs();
            syncGalleryFilterBar(false);
            loadGallery(true);
          },
        });
      }
    }
    const yearsRow = document.getElementById("galYearsRow");
    if (yearsRow) {
      const prevScrollLeft = yearsRow.scrollLeft;
      const yListKey = (state.galleryYears || []).slice(0, 12).map((y) => {
        const yv = String(typeof y === "object" ? y.year : y);
        const cnt = typeof y === "object" && y.count ? y.count : "";
        return `${yv}:${cnt}`;
      }).join(",");
      if (yearsRow.dataset.facetKey !== yListKey) {
        yearsRow.dataset.facetKey = yListKey;
        const yearBtns = (state.galleryYears || []).slice(0, 12).map((y) => {
          const yv = String(typeof y === "object" ? y.year : y);
          const cnt = typeof y === "object" && y.count ? ` (${y.count})` : "";
          return `<button type="button" class="chip-btn ${state.galleryYear === yv ? "active" : ""}" data-gyear="${esc(yv)}">${esc(yv)}${cnt}</button>`;
        }).join("");
        yearsRow.innerHTML = yearBtns;
        yearsRow.style.display = yearBtns ? "" : "none";
        yearsRow.querySelectorAll("[data-gyear]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const y = btn.getAttribute("data-gyear") || "";
            state.galleryYear = state.galleryYear === y ? "" : y;
            yearsRow.querySelectorAll("[data-gyear]").forEach((el) => {
              el.classList.toggle("active", (el.getAttribute("data-gyear") || "") === state.galleryYear);
            });
            syncGalleryFilterBar(false);
            loadGallery(true);
          });
        });
        yearsRow.scrollLeft = prevScrollLeft;
      } else {
        yearsRow.querySelectorAll("[data-gyear]").forEach((el) => {
          el.classList.toggle("active", (el.getAttribute("data-gyear") || "") === state.galleryYear);
        });
      }
    }
  }

  function appendGalleryItems(newRows, startIdx) {
    const grid = document.getElementById("galGrid");
    if (!grid || !newRows.length) {
      const moreWrap = document.getElementById("galMoreWrap");
      if (moreWrap && !state.galleryHasMore) moreWrap.remove();
      return;
    }
    const isMasonry = state.galleryLayout === "masonry";
    if (isMasonry) {
      const cols = Array.from(grid.querySelectorAll(".masonry-col"));
      if (!cols.length) { renderGallery(); return; }
      // Calibrate column heights from real rendered DOM heights so bottoms stay balanced across pages
      const colWidth = Math.max(120, cols[0].clientWidth || 220);
      const colHeights = cols.map((c) => (c.offsetHeight || 0) / colWidth);
      newRows.forEach((p, offset) => {
        const idx = startIdx + offset;
        let minCol = 0;
        for (let c = 1; c < cols.length; c++) {
          if (colHeights[c] < colHeights[minCol]) minCol = c;
        }
        const col = cols[minCol];
        const tmp = document.createElement("div");
        tmp.innerHTML = buildGalleryCardHtml(p, idx, true).trim();
        const card = tmp.firstElementChild;
        if (card) {
          bindMasonryImgLoad(card);
          card.addEventListener("click", () => openLightbox(state.galleryItems, idx));
          col.appendChild(card);
        }
        colHeights[minCol] += estMasonryWeight(p);
      });
    } else {
      const frag = document.createDocumentFragment();
      newRows.forEach((p, offset) => {
        const idx = startIdx + offset;
        const tmp = document.createElement("div");
        tmp.innerHTML = buildGalleryCardHtml(p, idx, false).trim();
        const card = tmp.firstElementChild;
        if (card) {
          card.addEventListener("click", () => openLightbox(state.galleryItems, idx));
          frag.appendChild(card);
        }
      });
      grid.appendChild(frag);
    }
    const moreWrap = document.getElementById("galMoreWrap");
    if (!state.galleryHasMore) {
      if (scrollObserver && scrollObserverTarget?.sentinelId === "galMoreBtn") {
        scrollObserver.disconnect();
        scrollObserver = null;
        scrollObserverTarget = null;
      }
      if (moreWrap) moreWrap.remove();
    } else {
      setLoadMoreButtonState("galMoreBtn", "idle", "加载更多写真");
      recheckInfiniteScroll();
    }
  }

  function ensureGalleryShell() {
    const main = document.getElementById("appMain");
    if (!main) return null;
    const existing = main.querySelector('[data-page-shell="gallery"]');
    if (existing) return document.getElementById("galContentSlot");
    main.innerHTML = `
      <div data-page-shell="gallery">
        <section class="filter-bar" id="galFilterBar">
          <div class="filter-collapse-hd" id="galCollapseHd">
            <span class="filter-collapse-summary" id="galCollapseSummary">相册筛选条件</span>
            <button type="button" class="filter-collapse-btn" id="galCollapseBtn" aria-expanded="true">收起 ▴</button>
          </div>
          <div class="filter-body" id="galFilterBody">
            <div class="filter-row filter-row-gal-primary">
              <div class="filter-chip-strip filter-chip-strip-3" id="galSourceStrip">
                ${[["all", "全部图片"], ["message", "消息配图"], ["blog", "博客配图"]].map(([k, lbl]) =>
                  `<button type="button" class="chip-btn" data-gsrc="${k}">${lbl}</button>`
                ).join("")}
              </div>
              <div id="galMemberMount" class="gm-host gm-host-full"></div>
            </div>
            <div class="filter-row filter-row-gal-tools">
              <button type="button" class="chip-btn filter-order-btn" id="galOrderBtn">↓ 最新优先</button>
              <div class="gal-layout-seg" id="galLayoutSeg" role="group" aria-label="相册布局">
                <button type="button" class="chip-btn" data-glayout="masonry">瀑布流</button>
                <button type="button" class="chip-btn" data-glayout="grid">网格</button>
              </div>
            </div>
            <div class="filter-row filter-years-row" id="galYearsRow" style="width:100%;display:none;"></div>
          </div>
        </section>
        <div id="galContentSlot"></div>
      </div>
    `;
    document.getElementById("galCollapseHd")?.addEventListener("click", () => {
      toggleFilterCollapsed("gallery");
      syncGalleryFilterBar(!isFilterCollapsed("gallery"));
    });
    const srcStrip = document.getElementById("galSourceStrip");
    srcStrip?.querySelectorAll("[data-gsrc]").forEach((btn) => {
      btn.addEventListener("click", () => {
        srcStrip.querySelectorAll("[data-gsrc]").forEach((el) => el.classList.toggle("active", el === btn));
        syncSpringCapsule(srcStrip, false);
        state.gallerySource = btn.getAttribute("data-gsrc") || "all";
        state.galleryYear = "";
        savePrefs();
        syncGalleryFilterBar(false);
        loadGallery(true);
      });
    });
    document.getElementById("galOrderBtn")?.addEventListener("click", () => {
      state.galleryOrder = state.galleryOrder === "desc" ? "asc" : "desc";
      savePrefs();
      syncGalleryFilterBar(false);
      loadGallery(true);
    });
    const layoutSeg = document.getElementById("galLayoutSeg");
    layoutSeg?.querySelectorAll("[data-glayout]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextLayout = btn.getAttribute("data-glayout") || "masonry";
        if (state.galleryLayout === nextLayout) return;
        state.galleryLayout = nextLayout;
        savePrefs();
        layoutSeg.querySelectorAll("[data-glayout]").forEach((el) => el.classList.toggle("active", el === btn));
        syncSpringCapsule(layoutSeg, false);
        renderGalleryContent();
      });
    });
    return document.getElementById("galContentSlot");
  }

  function syncGalleryFilterBar(immediate = false) {
    const bar = document.getElementById("galFilterBar");
    if (!bar) return;
    const curGalMem = (state.galleryMembers || []).find((m) => (typeof m === "object" ? (m.name === state.galleryMember || m.display === state.galleryMember) : false));
    setPageAura((curGalMem && curGalMem.group) ? curGalMem.group : "tri");
    const galCollapsed = isFilterCollapsed("gallery");
    const galSummary = [state.gallerySource === "all" ? "全部图片" : state.gallerySource === "blog" ? "博客配图" : "消息配图", state.galleryMember ? cleanMemberLabel(state.galleryMember) : "全部成员", state.galleryYear || "全部年份"].join(" · ");

    bar.classList.toggle("is-collapsed-bar", galCollapsed);
    const sumEl = document.getElementById("galCollapseSummary");
    if (sumEl) {
      sumEl.classList.toggle("is-summary", galCollapsed);
      sumEl.textContent = galCollapsed ? galSummary : "相册筛选条件";
    }
    const colBtn = document.getElementById("galCollapseBtn");
    if (colBtn) {
      colBtn.setAttribute("aria-expanded", String(!galCollapsed));
      colBtn.textContent = galCollapsed ? "筛选 ▾" : "收起 ▴";
    }
    const bodyEl = document.getElementById("galFilterBody");
    if (bodyEl) bodyEl.classList.toggle("is-collapsed", galCollapsed);

    const srcStrip = document.getElementById("galSourceStrip");
    if (srcStrip) {
      srcStrip.querySelectorAll("[data-gsrc]").forEach((el) => {
        el.classList.toggle("active", (el.getAttribute("data-gsrc") || "all") === state.gallerySource);
      });
      requestAnimationFrame(() => syncSpringCapsule(srcStrip, immediate));
    }
    const orderBtn = document.getElementById("galOrderBtn");
    if (orderBtn) orderBtn.textContent = state.galleryOrder === "desc" ? "↓ 最新优先" : "↑ 最早优先";

    const layoutSeg = document.getElementById("galLayoutSeg");
    if (layoutSeg) {
      layoutSeg.querySelectorAll("[data-glayout]").forEach((el) => {
        el.classList.toggle("active", (el.getAttribute("data-glayout") || "masonry") === state.galleryLayout);
      });
      requestAnimationFrame(() => syncSpringCapsule(layoutSeg, immediate));
    }
  }

  function renderGalleryContent() {
    const slot = document.getElementById("galContentSlot");
    if (!slot) return;
    slot.classList.remove("is-slot-loading");
    const colCount = window.innerWidth >= 1024 ? 4 : window.innerWidth >= 640 ? 3 : 2;
    let galleryBodyHtml = buildEmptyStateHtml("暂无匹配写真照片");
    if (state.galleryItems.length) {
      if (state.galleryLayout === "masonry") {
        const cols = Array.from({ length: colCount }, () => []);
        const colHeights = Array.from({ length: colCount }, () => 0);
        state.galleryItems.forEach((p, idx) => {
          let minCol = 0;
          for (let c = 1; c < colCount; c++) {
            if (colHeights[c] < colHeights[minCol]) minCol = c;
          }
          cols[minCol].push({ p, idx });
          colHeights[minCol] += estMasonryWeight(p);
        });
        galleryBodyHtml = `
          <div class="masonry-wrap" id="galGrid">
            ${cols.map((col) => `
              <div class="masonry-col">
                ${col.map(({ p, idx }) => buildGalleryCardHtml(p, idx, true)).join("")}
              </div>
            `).join("")}
          </div>
        `;
      } else {
        galleryBodyHtml = `
          <div class="gallery-grid" id="galGrid">
            ${state.galleryItems.map((p, idx) => buildGalleryCardHtml(p, idx, false)).join("")}
          </div>
        `;
      }
    }
    slot.innerHTML = `
      ${galleryBodyHtml}
      ${state.galleryHasMore ? '<div class="load-more-wrap" id="galMoreWrap"><button type="button" class="btn-primary" id="galMoreBtn">加载更多写真</button></div>' : ""}
    `;
    if (scrollObserver) { scrollObserver.disconnect(); scrollObserver = null; scrollObserverTarget = null; }
    document.getElementById("galMoreBtn")?.addEventListener("click", () => {
      if (state.loadingMore) return;
      state.lastLoadMoreError = false;
      loadGallery(false);
    });
    if (state.galleryHasMore) {
      attachInfiniteScroll("galMoreBtn", () => {
        loadGallery(false);
      });
    }
    if (state.galleryLayout === "masonry") {
      bindMasonryImgLoad(document.getElementById("galGrid"));
    }
    slot.querySelectorAll("[data-gidx]").forEach((c) => {
      c.addEventListener("click", () => openLightbox(state.galleryItems, Number(c.getAttribute("data-gidx") || 0)));
    });
  }

  function renderGallery() {
    ensureGalleryShell();
    syncGalleryFilterBar(true);
    refreshGalleryFilterFacets();
    renderGalleryContent();
  }

  // ---------------- LETTERS ----------------
  async function loadLetters(autoPickFirst = false) {
    setActiveNav("letters");
    const slot = ensureLettersShell();
    if (!state.members.length) {
      state.membersLoading = true;
    }
    syncLettersFilterBar();
    if (slot) {
      if (!slot.querySelector(".letter-grid")) {
        renderSlotSkeleton(slot, "letters");
      } else {
        slot.classList.add("is-slot-loading");
      }
    }
    const signal = resetAbortSignal();
    if (!state.lettersMembersLoaded || !state.members.length) {
      if (!state.members.length) {
        state.membersLoading = true;
        syncLettersFilterBar();
      }
      try {
        const m = await api("/api/archive/members").catch(() => null);
        if (m && Array.isArray(m.members) && m.members.length) {
          state.members = m.members.map(normMember);
          state.lettersMembersLoaded = true;
        }
      } finally {
        state.membersLoading = false;
        if (state.section === "letters") {
          syncLettersFilterBar();
        }
      }
    }
    const curObj = state.members.find((m) => m.name === state.letterMember);
    if (!state.letterMember || (autoPickFirst && (!curObj || !(curObj.letters_total > 0)))) {
      const firstWithLetters = state.members.find((m) => (m.letters_total || 0) > 0);
      state.letterMember = firstWithLetters
        ? firstWithLetters.name
        : (state.letterMember || state.selectedMember || (state.members[0] ? state.members[0].name : ""));
    }
    const targetMember = state.letterMember || state.selectedMember;
    const url = targetMember
      ? `/api/archive/letters?member=${encodeURIComponent(targetMember)}`
      : "/api/archive/letters";
    const data = await api(url, signal ? { signal } : undefined).catch(() => ({ letters: [] }));
    state.letters = data.letters || [];
    if (targetMember) {
      const mObj = state.members.find((m) => m.name === targetMember);
      if (mObj && state.letters.length > (mObj.letters_total || 0)) {
        mObj.letters_total = state.letters.length;
      }
    }
    renderLetters();
  }

  function ensureWebFontStylesheet(id, href) {
    try {
      if (document.getElementById(id)) return;
      const link = document.createElement("link");
      link.id = id;
      link.rel = "stylesheet";
      link.href = href;
      document.head.appendChild(link);
    } catch (_) {}
  }

  function buildLetterPostmarkSvg(groupKey, rawTime) {
    const g = normGroup(groupKey);
    const palette = g === "nogizaka"
      ? { color: "#a78bfa", label: "NOGIZAKA" }
      : g === "sakurazaka"
        ? { color: "#f472b6", label: "SAKURAZAKA" }
        : g === "hinatazaka"
          ? { color: "#38bdf8", label: "HINATAZAKA" }
          : { color: "#a78bfa", label: "SAKAMICHI" };
    const dt = (rawTime ? rawTime.replace(/-/g, ".").slice(0, 10) : "2026.12") || "2026.12";
    return `
      <svg class="letter-postmark" viewBox="0 0 110 110" fill="none" aria-hidden="true">
        <circle cx="55" cy="55" r="46" stroke="${palette.color}" stroke-width="2.2" stroke-dasharray="5 2.5"/>
        <circle cx="55" cy="55" r="38" stroke="${palette.color}" stroke-width="1"/>
        <line x1="17" y1="46" x2="93" y2="46" stroke="${palette.color}" stroke-width="1"/>
        <line x1="17" y1="64" x2="93" y2="64" stroke="${palette.color}" stroke-width="1"/>
        <text x="55" y="34" text-anchor="middle" fill="${palette.color}" font-family="ui-monospace, monospace" font-size="6.8" font-weight="700" letter-spacing="0.8">${palette.label}</text>
        <text x="55" y="58.5" text-anchor="middle" fill="${palette.color}" font-family="ui-monospace, monospace" font-size="9.2" font-weight="700">${esc(dt)}</text>
        <text x="55" y="79" text-anchor="middle" fill="${palette.color}" font-family="ui-monospace, monospace" font-size="6.8" font-weight="700" letter-spacing="0.9">POST · 46</text>
      </svg>
    `;
  }

  function ensureLettersShell() {
    const main = document.getElementById("appMain");
    if (!main) return null;
    const existing = main.querySelector('[data-page-shell="letters"]');
    if (existing) return document.getElementById("letContentSlot");
    main.innerHTML = `
      <div data-page-shell="letters">
        <section class="filter-bar filter-bar-letters" id="letFilterBar">
          <div class="filter-row filter-inline-pair">
            <div id="letMemberMount" class="gm-host gm-host-grow"></div>
            <button type="button" class="btn-primary let-sync-btn" id="letSyncBtn">同步信件</button>
          </div>
          <span class="letter-count-info" id="letCountInfo">共 0 封信件</span>
        </section>
        <div id="letContentSlot"></div>
      </div>
    `;
    document.getElementById("letSyncBtn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      const activeMember = state.letterMember || state.selectedMember;
      btn.disabled = true;
      btn.textContent = "同步中…";
      try {
        await api(`/api/archive/letters_sync?member=${encodeURIComponent(activeMember)}`, { method: "POST" });
        state.lettersMembersLoaded = false;
        showToast("信件同步完成", "ok");
        await loadLetters(false);
      } catch (err) {
        showToast(`信件同步失败：${err.message || err}`, "err");
      } finally {
        btn.disabled = false;
        btn.textContent = "同步信件";
      }
    });
    return document.getElementById("letContentSlot");
  }

  function syncLettersFilterBar() {
    const activeMember = state.letterMember || state.selectedMember;
    const curMem = state.members.find((m) => m.name === activeMember);
    const curLabel = `${curMem ? curMem.display : (activeMember || "选择成员")} (${state.letters.length})`;
    const countEl = document.getElementById("letCountInfo");
    if (countEl) countEl.textContent = `共 ${state.letters.length} 封信件`;
    const memberMount = document.getElementById("letMemberMount");
    if (memberMount) {
      const mKey = `${state.members.length}:${activeMember}:${state.letters.length}:${state.membersLoading ? 1 : 0}`;
      if (memberMount.dataset.facetKey !== mKey) {
        memberMount.dataset.facetKey = mKey;
        mountGroupedSelect("letMemberMount", {
          options: state.members.map((m) => ({ value: m.name, label: m.display || m.name, group: m.group, count: m.letters_total || 0 })),
          value: activeMember,
          allowAll: false,
          allLabel: "选择成员",
          unit: "封",
          loading: Boolean(state.membersLoading),
          loadingLabel: "正在加载成员列表…",
          triggerText: curLabel,
          onChange: (picked) => {
            state.letterMember = picked;
            savePrefs();
            loadLetters(false);
          },
        });
      }
    }
  }

  function renderLettersContent() {
    setPageAura("tri");
    ensureWebFontStylesheet("sakamichi-letter-fonts", "https://fontsapi.zeoseven.com/292/main/result.css");
    const slot = document.getElementById("letContentSlot");
    if (!slot) return;
    slot.classList.remove("is-slot-loading");
    const activeMember = state.letterMember || state.selectedMember;
    const curMem = state.members.find((m) => m.name === activeMember);
    const activeLetterGroup = (curMem && curMem.group) || "";
    const letterLightboxItems = state.letters
      .map((l) => {
        const u = l.media_url || l.file_url || l.url || l.thumbnail_url || (Array.isArray(l.images) && l.images[0]) || "";
        const thumb = l.media_url ? toThumbUrl(l.media_url) : (l.thumbnail_url || toThumbUrl(u));
        return u ? {
          url: u,
          thumb,
          member: String(l.member_name || l.member || activeMember).replace(/_/g, " "),
          caption: fmtTime(l.created_at || l.published_at || l.updated_at || l.date || ""),
          _allowSource: false,
          _id: l.id,
        } : null;
      })
      .filter(Boolean);

    slot.innerHTML = state.letters.length ? `<div class="letter-grid">
        ${state.letters.map((l, idx) => {
          const imgUrl = l.media_url || l.file_url || l.url || l.thumbnail_url || (Array.isArray(l.images) && l.images[0]) || "";
          const thumbUrl = l.media_url ? toThumbUrl(l.media_url) : (l.thumbnail_url || toThumbUrl(imgUrl));
          const rawTime = fmtTime(l.created_at || l.published_at || l.updated_at || l.date || "");
          const lTime = rawTime ? rawTime.slice(0, 10) : "";
          const lGrp = l.group || l.group_key || activeLetterGroup;
          const bodyText = cleanArchiveText(String(l.text || l.body || "")).trim();
          const charCount = bodyText.replace(/\s+/g, "").length;
          const codeTag = formatArchiveCode(lGrp, rawTime, l.id);
          const statText = [codeTag, charCount ? `${charCount}字` : ""].filter(Boolean).join(" · ");
          const fav = Boolean(l.is_favorite);
          const needsExpand = bodyText.length > 130 || (bodyText.match(/\n/g) || []).length >= 4;
          return `
          <article class="letter-card">
            ${imgUrl ? `
              <div class="letter-img-wrap" data-limg="${idx}">
                <img src="${esc(thumbUrl)}" alt="" loading="lazy" decoding="async" />
                <span class="letter-zoom-pill"><span class="letter-zoom-dot"></span>查看大图</span>
              </div>
            ` : ""}
            <div class="letter-card-body">
              ${buildLetterPostmarkSvg(lGrp, rawTime)}
              <div class="letter-meta">
                <span class="letter-time">${lTime ? `${ICO_CAL} ${esc(lTime)}` : ""}</span>
                <div class="letter-meta-right">
                  <button type="button" class="letter-fav-btn ${fav ? "active" : ""}" data-lfav="${idx}" title="${fav ? "取消收藏" : "收藏信件"}" aria-label="${fav ? "取消收藏" : "收藏信件"}">${fav ? "★" : "☆"}</button>
                  ${statText ? `<span class="letter-stat-pill">${esc(statText)}</span>` : ""}
                </div>
              </div>
              ${bodyText ? `<div class="letter-text-box ${needsExpand ? "is-clamped" : ""}" data-ltxt="${idx}">${esc(bodyText)}</div>${needsExpand ? `<button type="button" class="letter-expand-btn" data-lexpand="${idx}">展开全文 ⌄</button>` : ""}` : ""}
            </div>
          </article>
        `;
        }).join("")}
      </div>` : buildEmptyStateHtml("暂无归档信件");

    slot.querySelectorAll("[data-lexpand]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = btn.getAttribute("data-lexpand");
        const box = slot.querySelector(`[data-ltxt="${idx}"]`);
        if (!box) return;
        const clamped = box.classList.toggle("is-clamped");
        btn.textContent = clamped ? "展开全文 ⌄" : "收起 ⌃";
      });
    });
    slot.querySelectorAll("[data-limg]").forEach((el) => {
      el.addEventListener("click", () => {
        const l = state.letters[Number(el.getAttribute("data-limg"))];
        if (!l) return;
        const lbIdx = letterLightboxItems.findIndex((x) => x._id === l.id);
        openLightbox(letterLightboxItems, lbIdx >= 0 ? lbIdx : 0);
      });
    });
    slot.querySelectorAll("[data-lfav]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const idx = Number(btn.getAttribute("data-lfav"));
        const l = state.letters[idx];
        if (!l) return;
        const prev = Boolean(l.is_favorite);
        const next = !prev;
        l.is_favorite = next;
        btn.classList.toggle("active", next);
        btn.textContent = next ? "★" : "☆";
        btn.title = next ? "取消收藏" : "收藏信件";
        try {
          await api("/api/archive/letters/favorite", {
            method: "POST",
            body: JSON.stringify({
              id: l.id,
              member: l.member_name || l.member || activeMember || "",
              is_favorite: next,
            }),
          });
        } catch (err) {
          l.is_favorite = prev;
          btn.classList.toggle("active", prev);
          btn.textContent = prev ? "★" : "☆";
          showToast(`收藏更新失败：${err.message || err}`, "err");
        }
      });
    });
  }

  function renderLetters() {
    ensureLettersShell();
    syncLettersFilterBar();
    renderLettersContent();
  }

  // ---------------- CALENDAR MODAL ----------------
  function syncCalendarSelects() {
    const ySel = document.getElementById("calYearSelect");
    const mSel = document.getElementById("calMonthSelect");
    const maxY = Math.max(new Date().getFullYear(), state.calYear || 2026);
    const minY = 2011;
    if (ySel) {
      if (!ySel.options.length) {
        let opts = "";
        for (let y = maxY; y >= minY; y--) opts += `<option value="${y}">${y} 年</option>`;
        ySel.innerHTML = opts;
      }
      ySel.value = String(state.calYear);
    }
    if (mSel) {
      if (!mSel.options.length) {
        let opts = "";
        for (let m = 1; m <= 12; m++) opts += `<option value="${m}">${m} 月</option>`;
        mSel.innerHTML = opts;
      }
      mSel.value = String(state.calMonth);
    }
    const clearBtn = document.getElementById("calClearDate");
    if (clearBtn) {
      const hasSel = Boolean(state.calMode === "messages" ? state.selectedDate : state.blogDate);
      clearBtn.classList.toggle("hidden", !hasSel);
    }
  }

  async function openCalendarModal(mode) {
    state.calMode = mode;
    if (mode === "messages" && state.selectedMonth && state.selectedMonth.includes("-")) {
      const [y, m] = state.selectedMonth.split("-");
      state.calYear = Number(y);
      state.calMonth = Number(m);
    } else if (mode === "blogs" && state.blogDate && state.blogDate.includes("-")) {
      const [y, m] = state.blogDate.split("-");
      state.calYear = Number(y);
      state.calMonth = Number(m);
    } else if (mode === "blogs" && state.blogs && state.blogs.length) {
      const firstDate = fmtTime(state.blogs[0].date || state.blogs[0].published_at || "");
      const m = firstDate.match(/^(\d{4})-(\d{2})/);
      if (m) {
        state.calYear = Number(m[1]);
        state.calMonth = Number(m[2]);
      } else {
        const now = new Date();
        state.calYear = now.getFullYear();
        state.calMonth = now.getMonth() + 1;
      }
    } else {
      const now = new Date();
      state.calYear = now.getFullYear();
      state.calMonth = now.getMonth() + 1;
    }
    syncCalendarSelects();
    document.getElementById("calModal").classList.remove("hidden");
    await fetchAndRenderCalendar();
  }

  async function fetchAndRenderCalendar() {
    syncCalendarSelects();
    const titleEl = document.getElementById("calTitle");
    if (titleEl) {
      const scope = state.calMode === "messages"
        ? (cleanMemberLabel(state.selectedMember) || "当前成员")
        : (state.blogAuthor || (state.blogGroup === "all" ? "全部团体" : groupLabel(state.blogGroup)));
      titleEl.textContent = `${scope} · ${state.calYear}年${state.calMonth}月`;
    }
    const grid = document.getElementById("calGrid");
    grid.innerHTML = '<div style="grid-column:1/-1;text-align:center;padding:24px;color:var(--muted);font-size:12px;">加载月历中…</div>';
    let daysMap = {};
    if (state.calMode === "messages" && state.selectedMember) {
      const favParam = state.msgFavOnly ? "&favorite=1" : "";
      const res = await api(`/api/archive/calendar?member=${encodeURIComponent(state.selectedMember)}&year=${state.calYear}&month=${state.calMonth}${favParam}`).catch(() => ({ days: {} }));
      daysMap = res.days || {};
    } else if (state.calMode === "blogs") {
      const groups = state.blogGroup === "all" ? ["nogizaka", "sakurazaka", "hinatazaka"] : [state.blogGroup];
      const ap = state.blogAuthor ? `&author=${encodeURIComponent(state.blogAuthor)}` : "";
      const qp = state.blogQuery.trim() ? `&q=${encodeURIComponent(state.blogQuery.trim())}` : "";
      const list = await Promise.all(
        groups.map((g) => api(`/api/archive/blog_calendar?group=${encodeURIComponent(g)}&year=${state.calYear}&month=${state.calMonth}${ap}${qp}`).catch(() => ({ days: {} })))
      );
      list.forEach((r) => {
        Object.entries(r.days || {}).forEach(([k, v]) => {
          daysMap[k] = (daysMap[k] || 0) + Number(v || 0);
        });
      });
    }
    state.calDays = daysMap;
    const firstDow = new Date(state.calYear, state.calMonth - 1, 1).getDay();
    const daysInMonth = new Date(state.calYear, state.calMonth, 0).getDate();
    const selectedDay = state.calMode === "messages" ? state.selectedDate : state.blogDate;
    const unit = state.calMode === "messages" ? "条" : "篇";
    let html = "";
    for (let i = 0; i < firstDow; i++) html += "<div></div>";
    for (let d = 1; d <= daysInMonth; d++) {
      const key = `${state.calYear}-${String(state.calMonth).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
      const cnt = daysMap[key] || daysMap[String(d)] || 0;
      const isSel = selectedDay === key;
      html += `<button type="button" class="cal-day ${cnt > 0 ? "has-data" : ""} ${isSel ? "selected" : ""}" data-cday="${key}" ${cnt > 0 ? "" : "disabled"}><span>${d}</span>${cnt > 0 ? `<span class="cal-cnt">${cnt}${unit}</span>` : ""}</button>`;
    }
    grid.innerHTML = html;
    grid.querySelectorAll(".cal-day.has-data").forEach((btn) => {
      btn.addEventListener("click", () => {
        const picked = btn.getAttribute("data-cday") || "";
        document.getElementById("calModal").classList.add("hidden");
        if (state.calMode === "messages") {
          state.selectedMonth = picked.slice(0, 7);
          state.selectedDate = picked;
          loadMessages(true);
        } else {
          state.blogDate = picked;
          loadBlogs(true);
        }
      });
    });
  }

  // ---------------- GLOBAL SEARCH ----------------
  function buildSearchTerms(query) {
    const raw = String(query || "").trim();
    if (!raw) return [];
    const parts = raw.split(/\s+/).filter(Boolean);
    const out = [];
    if (parts.length > 1) out.push(raw);
    parts.forEach((p) => { if (!out.includes(p)) out.push(p); });
    return out.sort((a, b) => b.length - a.length);
  }

  function escHighlight(text, query) {
    const raw = String(text == null ? "" : text);
    const terms = buildSearchTerms(query);
    if (!terms.length || !raw) return esc(raw);
    const escapedTerms = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const rx = new RegExp(`(${escapedTerms.join("|")})`, "gi");
    return raw.split(rx).map((part, i) => (i % 2 === 1 ? `<mark class="hl-mark">${esc(part)}</mark>` : esc(part))).join("");
  }

  function extractMatchSnippet(text, query, radius = 68) {
    const cleaned = cleanArchiveText(text || "")
      .replace(/【图片\d+】/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (!cleaned) return "";
    const terms = buildSearchTerms(query);
    if (!terms.length) return cleaned.length > radius * 2 ? cleaned.slice(0, radius * 2) + "…" : cleaned;
    const lower = cleaned.toLowerCase();
    let bestIdx = -1;
    let bestLen = 0;
    for (const t of terms) {
      const pos = lower.indexOf(t.toLowerCase());
      if (pos !== -1) {
        bestIdx = pos;
        bestLen = t.length;
        break;
      }
    }
    if (bestIdx === -1) {
      return cleaned.length > radius * 2 ? cleaned.slice(0, radius * 2) + "…" : cleaned;
    }
    const start = Math.max(0, bestIdx - radius);
    const end = Math.min(cleaned.length, bestIdx + bestLen + radius);
    return (start > 0 ? "…" : "") + cleaned.slice(start, end) + (end < cleaned.length ? "…" : "");
  }

  const gsState = {
    q: "",
    tab: "all",
    blogs: [],
    blogTotal: 0,
    blogPages: { nogizaka: 1, sakurazaka: 1, hinatazaka: 1 },
    blogHasMore: { nogizaka: false, sakurazaka: false, hinatazaka: false },
    msgs: [],
    msgTotal: 0,
    msgMemberStates: [],
    loadingMoreBlogs: false,
    loadingMoreMsgs: false,
  };
  let _gsTimer = null;

  function pickBestMsgSnippet(m, q) {
    const zh = String(m.translation || m.translated_text || "").trim();
    const jp = String(m.text || "").trim();
    const terms = buildSearchTerms(q).map((t) => t.toLowerCase());
    const hasHit = (s) => terms.some((t) => s.toLowerCase().includes(t));
    if (zh && hasHit(zh)) return extractMatchSnippet(zh, q, 72);
    if (jp && hasHit(jp)) return extractMatchSnippet(jp, q, 72);
    return extractMatchSnippet(zh || jp, q, 72);
  }

  function renderGlobalSearchResults() {
    const box = document.getElementById("globalSearchResults");
    if (!box) return;
    const q = gsState.q;
    const totalAll = gsState.blogTotal + gsState.msgTotal;
    if (!gsState.blogs.length && !gsState.msgs.length) {
      box.innerHTML = buildEmptyStateHtml("未找到匹配的消息或博客", "NO MATCHING ENTRIES");
      return;
    }
    const anyMoreBlogs = Object.values(gsState.blogHasMore).some(Boolean);
    const anyMoreMsgs = gsState.msgMemberStates.some((ms) => ms.hasMore);
    const showBlogs = gsState.tab === "all" || gsState.tab === "blogs";
    const showMsgs = gsState.tab === "all" || gsState.tab === "messages";

    box.innerHTML = `
      <div class="gs-tabs">
        <button type="button" class="gs-tab ${gsState.tab === "all" ? "active" : ""}" data-gs-tab="all">全部 (${totalAll})</button>
        <button type="button" class="gs-tab ${gsState.tab === "blogs" ? "active" : ""}" data-gs-tab="blogs">官方博客 (${gsState.blogTotal})</button>
        <button type="button" class="gs-tab ${gsState.tab === "messages" ? "active" : ""}" data-gs-tab="messages">成员消息 (${gsState.msgTotal})</button>
      </div>
      ${showBlogs && gsState.blogs.length ? `
        <div class="gs-sec-head">官方博客 · 已显示 ${gsState.blogs.length} / ${gsState.blogTotal}</div>
        ${gsState.blogs.map((b) => {
          const rawT = String(b.title || "无标题").trim();
          const zhT = String(b.title_zh || "").trim();
          const hasZh = Boolean(zhT && zhT !== rawT);
          const snippet = extractMatchSnippet(b.excerpt || "", q, 72);
          return `
            <div class="feed-row gs-item" data-gs-blog="${esc(b.id)}">
              ${hasZh ? `<div class="blog-row-title-jp">${escHighlight(rawT, q)}</div>` : ""}
              <div class="feed-top">
                <span class="feed-author">${escHighlight(hasZh ? zhT : rawT, q)}</span>
                <span class="feed-time">${esc(fmtTime(b.date || "").slice(0, 10))}</span>
              </div>
              <div class="gs-meta">${esc(groupLabel(b.group || b.group_key))} · ${esc(b.author || "")}</div>
              ${snippet ? `<div class="gs-snippet">${escHighlight(snippet, q)}</div>` : ""}
            </div>
          `;
        }).join("")}
        ${anyMoreBlogs ? `<div class="gs-more-wrap"><button type="button" class="gs-more-btn" id="gsMoreBlogs">${gsState.loadingMoreBlogs ? "加载中…" : `加载更多博客 (剩余 ${Math.max(0, gsState.blogTotal - gsState.blogs.length)} 篇)`}</button></div>` : ""}
      ` : ""}
      ${showMsgs && gsState.msgs.length ? `
        <div class="gs-sec-head" style="margin-top:14px;">成员消息 · 已显示 ${gsState.msgs.length} / ${gsState.msgTotal}</div>
        ${gsState.msgs.map((m, idx) => {
          const snippet = pickBestMsgSnippet(m, q);
          return `
            <div class="feed-row gs-item" data-gs-midx="${idx}">
              <div class="feed-top">
                <span class="feed-author">${esc(cleanMemberLabel(m._memberDisplay || m.member_display || m.member || ""))} <span style="color:var(--muted);font-weight:400">${esc(groupLabel(m._group || m.group))}</span></span>
                <span class="feed-time">${esc(fmtTime(m.published_at || m.time || "").slice(0, 16))}</span>
              </div>
              <div class="gs-snippet">${escHighlight(snippet, q)}</div>
            </div>
          `;
        }).join("")}
        ${anyMoreMsgs ? `<div class="gs-more-wrap"><button type="button" class="gs-more-btn" id="gsMoreMsgs">${gsState.loadingMoreMsgs ? "加载中…" : `加载更多消息 (剩余 ${Math.max(0, gsState.msgTotal - gsState.msgs.length)} 条)`}</button></div>` : ""}
      ` : ""}
    `;
    const firstItem = box.querySelector(".gs-item");
    if (firstItem) firstItem.classList.add("active");

    box.querySelectorAll("[data-gs-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        gsState.tab = btn.getAttribute("data-gs-tab") || "all";
        renderGlobalSearchResults();
      });
    });
    document.getElementById("gsMoreBlogs")?.addEventListener("click", loadMoreGlobalBlogs);
    document.getElementById("gsMoreMsgs")?.addEventListener("click", loadMoreGlobalMsgs);
    box.querySelectorAll("[data-gs-blog]").forEach((el) => {
      el.addEventListener("click", () => {
        document.getElementById("searchModal").classList.add("hidden");
        openBlogById(el.getAttribute("data-gs-blog"));
      });
    });
    box.querySelectorAll("[data-gs-midx]").forEach((el) => {
      el.addEventListener("click", () => {
        const hit = gsState.msgs[Number(el.getAttribute("data-gs-midx"))];
        document.getElementById("searchModal").classList.add("hidden");
        if (!hit) return;
        const ts = fmtTime(hit.published_at || hit.time || "");
        state.selectedMember = hit._member || hit.member || state.selectedMember;
        state.selectedMonth = ts.length >= 7 ? ts.slice(0, 7) : "";
        state.selectedDate = ts.length >= 10 ? ts.slice(0, 10) : "";
        state.msgType = "";
        state.msgQuery = "";
        state.jumpMsgId = String(hit.id || "");
        loadMessages(true);
      });
    });
  }

  async function loadMoreGlobalBlogs() {
    if (gsState.loadingMoreBlogs) return;
    const activeGroups = ["nogizaka", "sakurazaka", "hinatazaka"].filter((g) => gsState.blogHasMore[g]);
    if (!activeGroups.length) return;
    gsState.loadingMoreBlogs = true;
    renderGlobalSearchResults();
    const resList = await Promise.all(activeGroups.map((g) => {
      const nextPage = (gsState.blogPages[g] || 1) + 1;
      return api(`/api/archive/blogs?group=${g}&page=${nextPage}&per_page=25&q=${encodeURIComponent(gsState.q)}`)
        .then((r) => ({ g, nextPage, r }))
        .catch(() => ({ g, nextPage, r: { posts: [], total_pages: 1 } }));
    }));
    const seen = new Set(gsState.blogs.map((b) => String(b.id)));
    resList.forEach(({ g, nextPage, r }) => {
      gsState.blogPages[g] = nextPage;
      gsState.blogHasMore[g] = nextPage < Number(r.total_pages || 1);
      (r.posts || []).forEach((p) => {
        if (!seen.has(String(p.id))) {
          seen.add(String(p.id));
          gsState.blogs.push(p);
        }
      });
    });
    gsState.blogs.sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
    gsState.loadingMoreBlogs = false;
    renderGlobalSearchResults();
  }

  async function loadMoreGlobalMsgs() {
    if (gsState.loadingMoreMsgs) return;
    const targets = gsState.msgMemberStates.filter((ms) => ms.hasMore);
    if (!targets.length) return;
    gsState.loadingMoreMsgs = true;
    renderGlobalSearchResults();
    const resList = await Promise.all(targets.map((ms) => {
      const nextPage = ms.page + 1;
      return api(`/api/archive/search?member=${encodeURIComponent(ms.member.name)}&q=${encodeURIComponent(gsState.q)}&page=${nextPage}&per_page=25`)
        .then((r) => ({ ms, nextPage, r }))
        .catch(() => ({ ms, nextPage, r: { messages: [], total_pages: 1 } }));
    }));
    const seen = new Set(gsState.msgs.map((m) => `${m._member}:${m.id}`));
    resList.forEach(({ ms, nextPage, r }) => {
      ms.page = nextPage;
      ms.hasMore = nextPage < Number(r.total_pages || 1);
      (r.messages || r.results || []).forEach((item) => {
        const key = `${ms.member.name}:${item.id}`;
        if (!seen.has(key)) {
          seen.add(key);
          gsState.msgs.push(Object.assign({}, item, {
            _member: ms.member.name,
            _memberDisplay: ms.member.display || ms.member.name,
            _group: ms.member.group || "",
          }));
        }
      });
    });
    gsState.msgs.sort((a, b) => String(b.published_at || b.time || "").localeCompare(String(a.published_at || a.time || "")));
    gsState.loadingMoreMsgs = false;
    renderGlobalSearchResults();
  }

  async function runGlobalSearch() {
    const input = document.getElementById("globalSearchInput");
    const box = document.getElementById("globalSearchResults");
    const q = (input.value || "").trim();
    if (!q) return;
    gsState.q = q;
    gsState.tab = "all";
    gsState.blogs = [];
    gsState.blogTotal = 0;
    gsState.blogPages = { nogizaka: 1, sakurazaka: 1, hinatazaka: 1 };
    gsState.blogHasMore = { nogizaka: false, sakurazaka: false, hinatazaka: false };
    gsState.msgs = [];
    gsState.msgTotal = 0;
    gsState.msgMemberStates = [];
    gsState.loadingMoreBlogs = false;
    gsState.loadingMoreMsgs = false;

    box.innerHTML = '<div class="loading-box" style="padding:28px;">正在全站检索消息与官方博客…</div>';
    if (!state.members.length) {
      const mRes = await api("/api/archive/members").catch(() => ({ members: [] }));
      state.members = (mRes.members || []).map(normMember);
    }
    const membersWithMsgs = state.members.filter((m) => (m.count || 0) > 0);
    const targetMembers = membersWithMsgs.length ? membersWithMsgs : state.members;

    const [blogResList, msgResList] = await Promise.all([
      Promise.all(["nogizaka", "sakurazaka", "hinatazaka"].map((g) =>
        api(`/api/archive/blogs?group=${g}&page=1&per_page=25&q=${encodeURIComponent(q)}`)
          .then((r) => ({ g, r }))
          .catch(() => ({ g, r: { posts: [], total: 0, total_pages: 1 } }))
      )),
      Promise.all(targetMembers.map((m) =>
        api(`/api/archive/search?member=${encodeURIComponent(m.name)}&q=${encodeURIComponent(q)}&page=1&per_page=20`)
          .then((r) => ({ m, r }))
          .catch(() => ({ m, r: { messages: [], total: 0, total_pages: 1 } }))
      )),
    ]);
    if (gsState.q !== q) return;

    blogResList.forEach(({ g, r }) => {
      gsState.blogTotal += Number(r.total || (r.posts || []).length || 0);
      gsState.blogHasMore[g] = 1 < Number(r.total_pages || 1);
      (r.posts || []).forEach((p) => gsState.blogs.push(p));
    });
    gsState.blogs.sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));

    msgResList.forEach(({ m, r }) => {
      const list = r.messages || r.results || [];
      const total = Number(r.total || list.length || 0);
      gsState.msgTotal += total;
      if (total > 0) {
        gsState.msgMemberStates.push({
          member: m,
          page: 1,
          hasMore: 1 < Number(r.total_pages || 1),
        });
      }
      list.forEach((item) => {
        gsState.msgs.push(Object.assign({}, item, {
          _member: m.name,
          _memberDisplay: m.display || m.name,
          _group: m.group || "",
        }));
      });
    });
    gsState.msgs.sort((a, b) => String(b.published_at || b.time || "").localeCompare(String(a.published_at || a.time || "")));

    renderGlobalSearchResults();
  }

  // ---------------- LIGHTBOX ----------------
  let lbLoadVer = 0;
  function resolveLightboxBlogId(it) {
    if (!it) return "";
    if (it.blog_id) return String(it.blog_id);
    if (it.source === "blog" && it.id) {
      const m = String(it.id).match(/^blog_(\d+)/i);
      if (m) return m[1];
      if (/^\d+$/.test(String(it.id))) return String(it.id);
    }
    return "";
  }
  let lbFlipCleanupTimer = null;

  function resolveItemGroupKey(it) {
    if (!it) return "";
    const direct = normGroup(it.group || it.group_key || "");
    if (direct === "nogizaka" || direct === "sakurazaka" || direct === "hinatazaka") return direct;
    const rawMem = String(it.member_dir || it.member || it.author || "").replace(/[\s　_]+/g, "").toLowerCase();
    if (rawMem) {
      const pools = [
        ...(Array.isArray(state.members) ? state.members : []),
        ...(Array.isArray(state.galleryMembers) ? state.galleryMembers : []),
      ];
      const hit = pools.find((m) => {
        const mn = String(m.name || "").replace(/[\s　_]+/g, "").toLowerCase();
        const md = String(m.display || "").replace(/[\s　_]+/g, "").toLowerCase();
        return (mn && mn === rawMem) || (md && md === rawMem);
      });
      if (hit) {
        const g = normGroup(hit.group);
        if (g === "nogizaka" || g === "sakurazaka" || g === "hinatazaka") return g;
      }
    }
    return "";
  }

  function syncLightboxCardSize(itemHint = null, opts = null) {
    const inner = document.getElementById("lbFlipInner");
    const imgEl = document.getElementById("lbImg");
    if (!inner || !imgEl) return;
    const useMetaOnly = Boolean(opts && opts.useMetaOnly);
    const it = itemHint && typeof itemHint === "object" ? itemHint : (state.lbItems[state.lbIndex] || null);
    const natW = useMetaOnly ? Number((it && it.w) || 0) : Number(imgEl.naturalWidth || (it && it.w) || 0);
    const natH = useMetaOnly ? Number((it && it.h) || 0) : Number(imgEl.naturalHeight || (it && it.h) || 0);
    if (natW <= 0 || natH <= 0) return;
    const sleevePad = 12; // 5px padding * 2 + 1px border * 2 (box-sizing: border-box)
    const isMobile = window.innerWidth <= 640;
    const maxW = Math.min(window.innerWidth * (isMobile ? 0.92 : 0.88), 980);
    const maxH = isMobile ? Math.max(200, window.innerHeight - 210) : Math.max(220, window.innerHeight * 0.86 - 140);
    const maxImgW = Math.max(120, maxW - sleevePad);
    const maxImgH = Math.max(120, maxH - sleevePad);
    const ratio = natW / natH;
    let h = Math.min(maxImgH, natH);
    let w = h * ratio;
    if (w > maxImgW) {
      w = maxImgW;
      h = w / ratio;
    }
    if (w < 220) {
      w = Math.min(maxImgW, 220);
      h = Math.min(maxImgH, Math.round(w / ratio));
    }
    inner.style.setProperty("--lb-w", `${Math.round(w) + sleevePad}px`);
    inner.style.setProperty("--lb-h", `${Math.round(h) + sleevePad}px`);
  }

  function setLightboxFlipped(next) {
    const shouldFlip = Boolean(next);
    if (shouldFlip) {
      syncLightboxCardSize();
    }
    state.lbFlipped = shouldFlip;
    const scene = document.getElementById("lbFlipScene");
    const inner = document.getElementById("lbFlipInner");
    const btn = document.getElementById("lbFlipBtn");
    if (scene) {
      scene.style.transform = "";
      scene.style.transition = "";
      scene.style.opacity = "";
      scene.style.transformOrigin = "";
      if (inner) void inner.offsetWidth;
      scene.classList.toggle("is-flipped", state.lbFlipped);
    }
    if (btn) btn.textContent = state.lbFlipped ? "↺ 正面" : "↻ 背面";
  }

  function openLightbox(items, idx, originEl = null) {
    if (!items || !items.length) return;
    pauseAllActiveMedia(null, { force: true });
    state.lbItems = items;
    state.lbIndex = Math.max(0, Math.min(idx, items.length - 1));
    if (lbFlipCleanupTimer) {
      clearTimeout(lbFlipCleanupTimer);
      lbFlipCleanupTimer = null;
    }
    setLightboxFlipped(false);
    renderLightbox();
    const lb = document.getElementById("lightbox");
    lb.classList.remove("hidden");
    const scene = document.getElementById("lbFlipScene");
    if (scene && originEl && typeof originEl.getBoundingClientRect === "function" && !prefersReducedMotion()) {
      const o = originEl.getBoundingClientRect();
      if (o.width > 12 && o.height > 12) {
        requestAnimationFrame(() => {
          const t = scene.getBoundingClientRect();
          if (!t.width || !t.height) return;
          const dx = (o.left + o.width / 2) - (t.left + t.width / 2);
          const dy = (o.top + o.height / 2) - (t.top + t.height / 2);
          const sx = Math.max(0.18, Math.min(1.5, o.width / t.width));
          const sy = Math.max(0.18, Math.min(1.5, o.height / t.height));
          scene.style.transition = "none";
          scene.style.transformOrigin = "center center";
          scene.style.transform = `translate(${dx.toFixed(1)}px, ${dy.toFixed(1)}px) scale(${sx.toFixed(3)}, ${sy.toFixed(3)})`;
          scene.style.opacity = "0.75";
          void scene.offsetWidth;
          scene.style.transition = "transform 0.34s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.24s ease";
          scene.style.transform = "";
          scene.style.opacity = "";
          lbFlipCleanupTimer = setTimeout(() => {
            scene.style.transition = "";
            scene.style.transform = "";
            scene.style.opacity = "";
            scene.style.transformOrigin = "";
            lbFlipCleanupTimer = null;
          }, 380);
        });
      }
    }
  }
  function setLightboxGlowRgb(rgbStr) {
    const glowEl = document.getElementById("lbAmbientGlow");
    if (glowEl && rgbStr) glowEl.style.setProperty("--lb-glow-rgb", rgbStr);
  }

  function updateLightboxAmbientGlow(imgEl, groupKey) {
    const g = normGroup(groupKey);
    const fallback = g === "nogizaka"
      ? "139, 92, 246"
      : g === "sakurazaka"
        ? "236, 72, 153"
        : g === "hinatazaka"
          ? "56, 189, 248"
          : "167, 139, 250";
    setLightboxGlowRgb(fallback);
    if (!imgEl) return;
    const sample = () => {
      try {
        if (!imgEl.naturalWidth || !imgEl.naturalHeight) return;
        const cv = document.createElement("canvas");
        cv.width = 16;
        cv.height = 16;
        const ctx = cv.getContext("2d", { willReadFrequently: true });
        if (!ctx) return;
        ctx.drawImage(imgEl, 0, 0, 16, 16);
        const data = ctx.getImageData(0, 0, 16, 16).data;
        let r = 0, gr = 0, b = 0, wSum = 0;
        for (let i = 0; i < data.length; i += 4) {
          const pr = data[i], pg = data[i + 1], pb = data[i + 2];
          const maxc = Math.max(pr, pg, pb);
          const minc = Math.min(pr, pg, pb);
          const w = 1 + (maxc - minc) / 128;
          r += pr * w;
          gr += pg * w;
          b += pb * w;
          wSum += w;
        }
        if (wSum > 0) {
          const ar = Math.min(245, Math.max(45, Math.round(r / wSum)));
          const ag = Math.min(245, Math.max(45, Math.round(gr / wSum)));
          const ab = Math.min(245, Math.max(45, Math.round(b / wSum)));
          setLightboxGlowRgb(`${ar}, ${ag}, ${ab}`);
        }
      } catch (_) {}
    };
    if (imgEl.complete && imgEl.naturalWidth > 0) sample();
    else imgEl.addEventListener("load", sample, { once: true });
  }

  function renderLightboxFilmstrip() {
    const stripEl = document.getElementById("lbFilmstrip");
    if (!stripEl) return;
    if (!Array.isArray(state.lbItems) || state.lbItems.length <= 1) {
      stripEl.innerHTML = "";
      stripEl.classList.add("hidden");
      return;
    }
    const total = state.lbItems.length;
    const win = 9;
    let start = Math.max(0, state.lbIndex - Math.floor(win / 2));
    let end = Math.min(total, start + win);
    if (end - start < win) start = Math.max(0, end - win);
    const buttons = [];
    for (let i = start; i < end; i++) {
      const item = state.lbItems[i];
      if (!item) continue;
      buttons.push(`<button type="button" class="lb-strip-btn ${i === state.lbIndex ? "active" : ""}" data-lb-jump="${i}" aria-label="第 ${i + 1} 张"><img src="${esc(item.thumb || item.url)}" alt="" loading="lazy" /></button>`);
    }
    stripEl.innerHTML = buttons.join("");
    stripEl.classList.remove("hidden");
    stripEl.querySelectorAll("[data-lb-jump]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        state.lbIndex = Number(btn.getAttribute("data-lb-jump") || 0);
        renderLightbox();
      });
    });
  }

  function applyLightboxZoom() {
    const imgEl = document.getElementById("lbImg");
    const z = Math.max(1, Math.min(3, Number(state.lbZoom || 1)));
    state.lbZoom = z;
    if (imgEl) {
      imgEl.style.transform = z === 1 ? "" : `scale(${z.toFixed(2)})`;
      imgEl.classList.toggle("is-zoomed", z > 1.05);
    }
  }

  let lbSlideDir = 0;

  function renderLightbox() {
    const it = state.lbItems[state.lbIndex];
    if (!it) return;
    state.lbZoom = 1;
    applyLightboxZoom();
    const myVer = ++lbLoadVer;
    const imgEl = document.getElementById("lbImg");
    const badgeEl = document.getElementById("lbHdBadge");
    const innerEl = document.getElementById("lbFlipInner");
    if (innerEl) {
      if (it.w && it.h) {
        syncLightboxCardSize(it, { useMetaOnly: true });
      } else {
        innerEl.style.removeProperty("--lb-w");
        innerEl.style.removeProperty("--lb-h");
      }
    }
    if (imgEl && lbSlideDir !== 0) {
      const cls = lbSlideDir > 0 ? "is-slide-next" : "is-slide-prev";
      imgEl.classList.remove("is-slide-next", "is-slide-prev");
      void imgEl.offsetWidth;
      imgEl.classList.add(cls);
      lbSlideDir = 0;
    }
    const fullUrl = it.url || it.thumb || "";
    const thumbUrl = it.thumb || "";

    // Progressive preview: display cached WebP thumbnail in 0ms, then upgrade to full-res with fetchPriority="high"
    if (thumbUrl && fullUrl && thumbUrl !== fullUrl) {
      imgEl.src = thumbUrl;
      badgeEl?.classList.remove("hidden");
      const loader = new Image();
      try { loader.fetchPriority = "high"; } catch {}
      loader.decoding = "async";
      loader.onload = () => {
        if (myVer !== lbLoadVer) return;
        imgEl.src = fullUrl;
        badgeEl?.classList.add("hidden");
        updateLightboxAmbientGlow(imgEl, it.group);
        requestAnimationFrame(() => syncLightboxCardSize(it));
      };
      loader.onerror = () => {
        if (myVer !== lbLoadVer) return;
        badgeEl?.classList.add("hidden");
      };
      loader.src = fullUrl;
    } else {
      try { imgEl.fetchPriority = "high"; } catch {}
      imgEl.src = fullUrl;
      badgeEl?.classList.add("hidden");
    }
    if (imgEl.complete && imgEl.naturalWidth > 0) requestAnimationFrame(() => syncLightboxCardSize(it));
    else imgEl.addEventListener("load", () => { if (myVer === lbLoadVer) requestAnimationFrame(() => syncLightboxCardSize(it)); }, { once: true });
    updateLightboxAmbientGlow(imgEl, resolveItemGroupKey(it) || it.group);
    renderLightboxFilmstrip();

    const hasMany = state.lbItems.length > 1;
    const pagerEl = document.getElementById("lbPager");
    const countEl = document.getElementById("lbCount");
    const prevBtnEl = document.getElementById("lbPrev");
    const nextBtnEl = document.getElementById("lbNext");
    if (countEl) {
      if (hasMany) {
        countEl.textContent = `${state.lbIndex + 1} / ${state.lbItems.length}`;
        countEl.classList.remove("hidden");
      } else {
        countEl.textContent = "";
        countEl.classList.add("hidden");
      }
    }
    pagerEl?.classList.toggle("hidden", !hasMany);
    prevBtnEl?.classList.toggle("hidden", !hasMany);
    nextBtnEl?.classList.toggle("hidden", !hasMany);

    const code = formatArchiveCode(it.group || it.group_key, it.published_at || it.caption || "", it.id || it.blog_id || (state.lbIndex + 1));
    const codeEl = document.getElementById("lbArchiveId");
    if (codeEl) {
      codeEl.textContent = code;
      codeEl.classList.remove("hidden");
    }
    const bGrpKey = resolveItemGroupKey(it);
    const bGrpName = bGrpKey ? groupLabel(bGrpKey) : "SAKAMICHI ARCHIVE";
    const bStampColor = bGrpKey ? groupColor(bGrpKey) : "#63438f";
    const bDateStr = fmtTime(it.published_at || "");
    const bYr = bDateStr.length >= 4 ? bDateStr.slice(0, 4) : "ARCHIVE";
    const bMd = bDateStr.length >= 10 ? bDateStr.slice(5, 10).replace("-", ".") : "—";
    const bBackEl = document.querySelector(".lb-face-back");
    if (bBackEl) bBackEl.style.setProperty("--stamp-color", bStampColor);
    const bgEl = document.getElementById("lbBackGroup");
    if (bgEl) bgEl.textContent = bGrpName;
    const yrEl = document.getElementById("lbBackStampYr");
    if (yrEl) yrEl.textContent = bYr;
    const mdEl = document.getElementById("lbBackStampMd");
    if (mdEl) mdEl.textContent = bMd;
    const bmEl = document.getElementById("lbBackMember");
    if (bmEl) bmEl.textContent = cleanMemberLabel(it.member || it.author || "坂道归档");
    const btEl = document.getElementById("lbBackTime");
    if (btEl) btEl.textContent = bDateStr || "归档日期未知";
    const jpTxt = cleanArchiveText(String(it.caption || it.title || it.text || "")).trim();
    const zhTxt = cleanArchiveText(String(it.translation || it.translated_text || "")).trim();
    const bJpEl = document.getElementById("lbBackJp");
    if (bJpEl) {
      bJpEl.textContent = jpTxt;
      bJpEl.classList.toggle("hidden", !jpTxt);
    }
    const bZhEl = document.getElementById("lbBackZh");
    if (bZhEl) {
      bZhEl.textContent = zhTxt;
      bZhEl.classList.toggle("hidden", !zhTxt || zhTxt === jpTxt);
    }
    const bTagsEl = document.getElementById("lbBackTags");
    if (bTagsEl) {
      const tags = parseCustomTags(it.custom_tags);
      if (tags.length) {
        bTagsEl.innerHTML = tags.map((t) => `<span class="lb-back-tag">#${esc(t)}</span>`).join("");
        bTagsEl.classList.remove("hidden");
      } else {
        bTagsEl.innerHTML = "";
        bTagsEl.classList.add("hidden");
      }
    }
    const bMetaEl = document.getElementById("lbBackMeta");
    if (bMetaEl) bMetaEl.textContent = `${code} · L-PRINT ARCHIVE`;

    const cap = [it.member || it.author || "", cleanArchiveText(String(it.caption || it.title || "")).trim()]
      .filter(Boolean).join(" · ");
    document.getElementById("lbCaption").textContent = cap;

    const srcBtn = document.getElementById("lbSourceBtn");
    if (srcBtn) {
      const blogModalOpen = !document.getElementById("blogModal")?.classList.contains("hidden");
      const allowSource = it._allowSource !== false && !blogModalOpen && (state.section === "gallery" || state.section === "home");
      const blogId = resolveLightboxBlogId(it);
      const hasMsgTarget = Boolean(it.member_dir || it.member);
      if (allowSource && (blogId || hasMsgTarget)) {
        srcBtn.textContent = blogId ? "↗ 前往原博客" : "↗ 前往原消息";
        srcBtn.classList.remove("hidden");
      } else {
        srcBtn.classList.add("hidden");
      }
    }
  }
  async function goToLightboxSource() {
    const it = state.lbItems[state.lbIndex];
    if (!it) return;
    document.getElementById("lightbox")?.classList.add("hidden");
    const blogId = resolveLightboxBlogId(it);
    if (blogId) {
      await openBlogById(blogId);
      return;
    }
    const rawMem = it.member_dir || it.member || "";
    if (!rawMem) return;
    if (!state.members.length) {
      const m = await api("/api/archive/members").catch(() => ({ members: [] }));
      state.members = (m.members || []).map(normMember);
    }
    const resolved = resolveMemberName(rawMem);
    const ts = fmtTime(it.published_at || "");
    if (resolved) state.selectedMember = resolved;
    state.selectedMonth = ts.length >= 7 ? ts.slice(0, 7) : "";
    state.selectedDate = ts.length >= 10 ? ts.slice(0, 10) : "";
    state.msgType = "";
    state.msgQuery = "";
    state.jumpMsgId = it.id ? String(it.id).replace(/^msg_/i, "") : "";
    await loadMessages(true);
  }

  function navigate(sec) {
    pauseAllActiveMedia(pinnedAudioEl, { force: true });
    clearMediaObservers();
    clearTimelineScrollSpy();
    stopHeroIssueTimer();
    stopCarouselTimer();
    if (scrollObserver) { scrollObserver.disconnect(); scrollObserver = null; scrollObserverTarget = null; }
    if (loadMoreAbortCtrl) { try { loadMoreAbortCtrl.abort(); } catch {} loadMoreAbortCtrl = null; }
    state.loadingMore = false;
    state.lastLoadMoreError = false;
    window.scrollTo({ top: 0, behavior: "instant" });
    if (sec === "messages") {
      if (state.messages.length) { setActiveNav("messages"); renderMessages(); return; }
      return loadMessages(true);
    }
    if (sec === "blogs") {
      if (state.blogs.length) { setActiveNav("blogs"); renderBlogs(); return; }
      return loadBlogs(true);
    }
    if (sec === "gallery") {
      if (state.galleryItems.length) {
        setActiveNav("gallery");
        renderGallery();
        if (!state.galleryMembers.length || !state.galleryYears.length) {
          fetchGalleryFacets();
        }
        return;
      }
      return loadGallery(true);
    }
    if (sec === "letters") {
      if (state.letters.length && state.lettersMembersLoaded) { setActiveNav("letters"); renderLetters(); return; }
      return loadLetters(true);
    }
    return loadHome();
  }

  async function init() {
    ensureWebFontStylesheet(
      "sakamichi-editorial-fonts",
      "https://fonts.loli.net/css2?family=Cormorant+Garamond:ital,wght@1,500;1,600&family=JetBrains+Mono:wght@500;600;700&family=Noto+Serif+SC:wght@400;500;700&family=Shippori+Mincho:wght@400;500;700&display=swap"
    );
    applyThemeSettings();
    initColorScheme();

    // Wire top navigation
    document.querySelectorAll("[data-nav]").forEach((el) => {
      el.addEventListener("click", (e) => {
        e.preventDefault();
        navigate(el.getAttribute("data-nav"));
      });
    });

    // User account dropdown & change-password modal are managed by the shared Vue <AuthUserMenu /> component.

    // Wire modals
    setupModalScrollLock();
    document.getElementById("bmClose")?.addEventListener("click", () => {
      document.getElementById("blogModal").classList.add("hidden");
      syncModalScrollLock();
    });
    document.getElementById("blogModal")?.addEventListener("click", (e) => {
      if (e.target.id === "blogModal") {
        e.target.classList.add("hidden");
        syncModalScrollLock();
      }
    });
    document.querySelectorAll("#bmModeGroup .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.blogReadMode = btn.getAttribute("data-mode") || "ja-zh";
        savePrefs();
        document.querySelectorAll("#bmModeGroup .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
        renderBlogModal();
      });
    });
    document.getElementById("bmFuriganaBtn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      const lbl = btn.querySelector("span") || btn;
      const b = state.activeBlog;
      if (!b) return;
      if (state.furiganaOn) {
        state.furiganaOn = false;
        btn.classList.remove("active");
        lbl.textContent = "振假名";
        renderBlogModal();
        return;
      }
      btn.disabled = true;
      lbl.textContent = "注音中…";
      try {
        const res = await api("/api/archive/blogs/furigana", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: b.id, title: b.title }),
        });
        state.furiganaHtml = res.furigana_html || res.html || "";
        state.furiganaTitleHtml = res.title || "";
        state.furiganaBlocks = [];
        if (res.furigana_content_json) {
          try {
            const parsed = JSON.parse(res.furigana_content_json);
            if (Array.isArray(parsed)) state.furiganaBlocks = parsed;
          } catch {}
        }
        if (state.furiganaHtml || state.furiganaBlocks.length) {
          state.furiganaOn = true;
          btn.classList.add("active");
          lbl.textContent = "振假名 · 已开启";
          renderBlogModal();
        } else {
          lbl.textContent = "振假名";
        }
      } catch {
        lbl.textContent = state.furiganaOn ? "振假名 · 已开启" : "振假名";
      } finally {
        btn.disabled = false;
      }
    });
    document.getElementById("bmTranslateBtn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      const b = state.activeBlog;
      if (!b) return;
      btn.disabled = true;
      btn.textContent = "翻译中…";
      try {
        const res = await api("/api/archive/blogs/translate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: b.id }),
        });
        if (state.activeBlog && String(state.activeBlog.id) === String(b.id)) {
          if (res.html || res.translation) state.activeBlog.translation = res.html || res.translation;
          if (res.content_json) state.activeBlog.content_json = res.content_json;
          if (res.title_zh) state.activeBlog.title_zh = res.title_zh;
          state.activeBlog.has_translation = true;
          state.furiganaOn = false;
          state.furiganaBlocks = [];
          document.getElementById("bmFuriganaBtn")?.classList.remove("active");
      const _fgSpan = document.querySelector("#bmFuriganaBtn span");
      if (_fgSpan) _fgSpan.textContent = "振假名";
          state.blogReadMode = "ja-zh";
          renderBlogModal();
          const listHit = (state.blogs || []).find((x) => String(x.id) === String(b.id));
          if (listHit) {
            listHit.has_translation = true;
            if (res.title_zh) listHit.title_zh = res.title_zh;
          }
        }
        showToast("翻译已完成");
      } catch (err) {
        showToast(`翻译失败：${err && err.message ? err.message : "请稍后重试"}`, true);
      } finally {
        btn.disabled = false;
        btn.innerHTML = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6 5.6 18.4" /></svg><span>翻译</span>';
      }
    });
    const bmFontLevels = ["sm", "md", "lg"];
    const applyBlogFontSize = (next) => {
      state.blogFontSize = next;
      try { localStorage.setItem("st_blog_fs", next); } catch {}
      document.getElementById("bmBody")?.setAttribute("data-font-size", next);
    };
    document.getElementById("bmFontDec")?.addEventListener("click", () => {
      const i = bmFontLevels.indexOf(state.blogFontSize || "md");
      applyBlogFontSize(bmFontLevels[Math.max(0, i - 1)]);
    });
    document.getElementById("bmFontInc")?.addEventListener("click", () => {
      const i = bmFontLevels.indexOf(state.blogFontSize || "md");
      applyBlogFontSize(bmFontLevels[Math.min(bmFontLevels.length - 1, (i < 0 ? 1 : i) + 1)]);
    });
    document.getElementById("bmMoreBtn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      const menu = document.getElementById("bmMoreMenu");
      if (!menu) return;
      const open = !menu.classList.toggle("hidden");
      e.currentTarget.setAttribute("aria-expanded", String(open));
    });
    trackDoc("click", (e) => {
      const menu = document.getElementById("bmMoreMenu");
      if (menu && !menu.classList.contains("hidden") && !e.target?.closest?.(".bm-more-wrap")) {
        menu.classList.add("hidden");
        document.getElementById("bmMoreBtn")?.setAttribute("aria-expanded", "false");
      }
    });
    let _confirmResolve = null;
    function closeConfirm(val) {
      document.getElementById("confirmModal")?.classList.add("hidden");
      if (_confirmResolve) {
        const fn = _confirmResolve;
        _confirmResolve = null;
        fn(Boolean(val));
      }
    }
    function showConfirm({ title = "确认操作", message = "", confirmText = "确认", danger = false } = {}) {
      const mask = document.getElementById("confirmModal");
      const titleEl = document.getElementById("confirmTitle");
      const msgEl = document.getElementById("confirmMsg");
      const okBtn = document.getElementById("confirmOk");
      if (!mask || !titleEl || !msgEl || !okBtn) return Promise.resolve(false);
      titleEl.textContent = title;
      msgEl.textContent = message;
      okBtn.textContent = confirmText;
      okBtn.className = danger ? "btn-danger" : "btn-primary";
      mask.classList.remove("hidden");
      return new Promise((resolve) => {
        _confirmResolve = resolve;
      });
    }
    document.getElementById("confirmCancel")?.addEventListener("click", () => closeConfirm(false));
    document.getElementById("confirmClose")?.addEventListener("click", () => closeConfirm(false));
    document.getElementById("confirmOk")?.addEventListener("click", () => closeConfirm(true));
    document.getElementById("confirmModal")?.addEventListener("click", (e) => {
      if (e.target && e.target.id === "confirmModal") closeConfirm(false);
    });
    trackDoc("keydown", (e) => {
      if (e.key === "Escape" && _confirmResolve) closeConfirm(false);
    });

    document.getElementById("bmDelTransBtn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      const b = state.activeBlog;
      if (!b) return;
      const confirmed = await showConfirm({
        title: "确认删除译文",
        message: `确认删除「${(b.title || "该篇博客").slice(0, 40)}」的中文翻译吗？删除后如需译文将需要重新触发 AI 翻译。`,
        confirmText: "确认删除",
        danger: true,
      });
      if (!confirmed) return;
      btn.disabled = true;
      btn.textContent = "删除中…";
      try {
        await api("/api/archive/blogs/delete_translation", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: b.id }),
        });
        if (state.activeBlog && String(state.activeBlog.id) === String(b.id)) {
          state.activeBlog.translation = "";
          state.activeBlog.translated_content = "";
          state.activeBlog.content_json = "";
          state.activeBlog.title_zh = "";
          state.activeBlog.has_translation = false;
          state.furiganaOn = false;
          state.furiganaBlocks = [];
          document.getElementById("bmFuriganaBtn")?.classList.remove("active");
      const _fgSpan = document.querySelector("#bmFuriganaBtn span");
      if (_fgSpan) _fgSpan.textContent = "振假名";
          renderBlogModal();
          const listHit = (state.blogs || []).find((x) => String(x.id) === String(b.id));
          if (listHit) {
            listHit.has_translation = false;
            listHit.title_zh = "";
          }
        }
        showToast("已删除译文");
      } catch (err) {
        showToast(`删除失败：${err && err.message ? err.message : "请稍后重试"}`, true);
      } finally {
        btn.disabled = false;
        const delLbl = btn.querySelector("span") || btn;
        delLbl.textContent = "删除译文";
      }
    });
    document.getElementById("bmCardBtn")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      const lbl = btn.querySelector("span") || btn;
      const b = state.activeBlog;
      if (!b) return;
      btn.disabled = true;
      lbl.textContent = "生成中…";
      const isDark = document.documentElement.getAttribute("data-theme") === "dark";
      const apiMode = state.blogReadMode === "ja" ? "ja-only" : (state.blogReadMode === "zh" ? "zh-only" : "ja-zh");
      try {
        const created = await api("/api/archive/blogs/card", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: b.id, mode: apiMode, style: isDark ? "editorial-dark" : "editorial" }),
        });
        if (!created.job_id) throw new Error(created.error || "未返回任务 ID");
        const downloadUrl = `/api/archive/blogs/card_file?job_id=${encodeURIComponent(created.job_id)}`;
        if (created.status === "ready" || created.status === "done") {
          triggerFileDownload(downloadUrl, `blog-${b.id}.jpg`);
          showToast("博客长图已开始下载");
          return;
        }
        for (let i = 0; i < 40; i++) {
          await new Promise((r) => setTimeout(r, 900));
          const st = await api(`/api/archive/blogs/card_status?job_id=${encodeURIComponent(created.job_id)}`);
          if (st.status === "done" || st.status === "ready") {
            triggerFileDownload(downloadUrl, `blog-${b.id}.jpg`);
            showToast("博客长图已开始下载");
            return;
          }
          if (st.status === "failed" || st.status === "error") {
            throw new Error(st.error || "长图生成失败");
          }
        }
        throw new Error("长图生成超时，请稍后重试");
      } catch (err) {
        showToast(`长图下载失败：${err && err.message ? err.message : "请稍后重试"}`, true);
      } finally {
        btn.disabled = false;
        lbl.textContent = "下载长图";
        document.getElementById("bmMoreMenu")?.classList.add("hidden");
        document.getElementById("bmMoreBtn")?.setAttribute("aria-expanded", "false");
      }
    });

    const bmBodyEl = document.getElementById("bmBody");
    if (bmBodyEl) {
      bmBodyEl.addEventListener("scroll", updateBlogReadProgress, { passive: true });
      _trackedListeners.push([bmBodyEl, "scroll", updateBlogReadProgress, { passive: true }]);
    }

    // Calendar modal wiring
    document.getElementById("calClose")?.addEventListener("click", () => document.getElementById("calModal").classList.add("hidden"));
    document.getElementById("calModal")?.addEventListener("click", (e) => {
      if (e.target.id === "calModal") document.getElementById("calModal").classList.add("hidden");
    });
    document.getElementById("calPrev")?.addEventListener("click", () => {
      state.calMonth -= 1;
      if (state.calMonth < 1) { state.calMonth = 12; state.calYear -= 1; }
      fetchAndRenderCalendar();
    });
    document.getElementById("calNext")?.addEventListener("click", () => {
      state.calMonth += 1;
      if (state.calMonth > 12) { state.calMonth = 1; state.calYear += 1; }
      fetchAndRenderCalendar();
    });
    document.getElementById("calYearSelect")?.addEventListener("change", (e) => {
      state.calYear = Number(e.target.value) || state.calYear;
      fetchAndRenderCalendar();
    });
    document.getElementById("calMonthSelect")?.addEventListener("change", (e) => {
      state.calMonth = Number(e.target.value) || state.calMonth;
      fetchAndRenderCalendar();
    });
    document.getElementById("calClearDate")?.addEventListener("click", () => {
      document.getElementById("calModal").classList.add("hidden");
      if (state.calMode === "messages") {
        state.selectedDate = "";
        loadMessages(true);
      } else {
        state.blogDate = "";
        loadBlogs(true);
      }
    });

    // Global Search modal wiring
    const renderSearchEmptyCommands = () => {
      const box = document.getElementById("globalSearchResults");
      if (!box) return;
      box.innerHTML = `
        <div class="gs-sec-head">快捷操作</div>
        <button type="button" class="feed-row gs-item gs-cmd-item active" data-gs-cmd="random">
          <div class="feed-top"><span class="feed-author">✦ 随机漫游一条记忆</span><span class="feed-time">RANDOM</span></div>
          <div class="gs-snippet">从历史消息与官方博客中随机抽取一条打开</div>
        </button>
        <button type="button" class="feed-row gs-item gs-cmd-item" data-gs-cmd="favorites">
          <div class="feed-top"><span class="feed-author">★ 查看我的收藏消息</span><span class="feed-time">FAVORITES</span></div>
          <div class="gs-snippet">跳转至消息页并筛选已收藏内容</div>
        </button>
        <div class="loading-box" style="padding:18px 12px 10px;font-size:12px;">输入关键词实时检索 · 支持直接输入成员名或月份 (如 2025-08)</div>
      `;
      box.querySelector('[data-gs-cmd="random"]')?.addEventListener("click", async () => {
        document.getElementById("searchModal")?.classList.add("hidden");
        try {
          const res = await api("/api/archive/random");
          if (res && res.item) jumpToMemoryItem(res.item);
          else showToast("归档中暂时没有可漫游的记忆");
        } catch {
          showToast("随机漫游失败，请稍后重试", true);
        }
      });
      box.querySelector('[data-gs-cmd="favorites"]')?.addEventListener("click", () => {
        document.getElementById("searchModal")?.classList.add("hidden");
        state.msgFavOnly = true;
        state.selectedDate = "";
        state.msgQuery = "";
        void loadMessages(true);
      });
    };
    const renderSearchQuickMatches = (rawQ) => {
      const box = document.getElementById("globalSearchResults");
      if (!box) return;
      const q = String(rawQ || "").trim();
      const qNorm = q.replace(/[\s　_]+/g, "").toLowerCase();
      const quick = [];
      const ymMatch = q.match(/^(\d{4})[-/.]?(0[1-9]|1[0-2])$/);
      if (ymMatch) {
        const ym = `${ymMatch[1]}-${ymMatch[2]}`;
        quick.push({ type: "month", ym, label: `跳转到 ${ym} 月份消息`, sub: "快速定位至该月归档" });
      }
      if (qNorm.length >= 1) {
        const hits = (state.members || []).filter((m) => {
          const dn = String(m.display || m.name || "").replace(/[\s　_]+/g, "").toLowerCase();
          return dn.includes(qNorm);
        }).slice(0, 3);
        hits.forEach((m) => quick.push({ type: "member", member: m, label: `前往成员：${cleanMemberLabel(m.display || m.name)}`, sub: `${groupLabel(m.group)} · ${m.count || 0} 条消息` }));
      }
      if (!quick.length) return;
      const existing = box.querySelector(".gs-quick-wrap");
      if (existing) existing.remove();
      const wrap = document.createElement("div");
      wrap.className = "gs-quick-wrap";
      wrap.innerHTML = `<div class="gs-sec-head">直达</div>` + quick.map((item, i) => `
        <button type="button" class="feed-row gs-item gs-cmd-item" data-gs-qidx="${i}">
          <div class="feed-top"><span class="feed-author">${esc(item.label)}</span><span class="feed-time">JUMP</span></div>
          <div class="gs-snippet">${esc(item.sub)}</div>
        </button>
      `).join("");
      wrap.querySelectorAll("[data-gs-qidx]").forEach((el) => {
        el.addEventListener("click", () => {
          const item = quick[Number(el.getAttribute("data-gs-qidx") || 0)];
          document.getElementById("searchModal")?.classList.add("hidden");
          if (!item) return;
          if (item.type === "month") {
            state.selectedMonth = item.ym;
            state.selectedDate = "";
            void loadMessages(true);
          } else if (item.type === "member") {
            state.selectedMember = item.member.name;
            state.selectedMonth = "";
            state.selectedDate = "";
            void loadMessages(true);
          }
        });
      });
      box.insertBefore(wrap, box.firstChild);
    };
    const openSearch = () => {
      document.getElementById("searchModal").classList.remove("hidden");
      const inp = document.getElementById("globalSearchInput");
      if (inp && !(inp.value || "").trim()) renderSearchEmptyCommands();
      setTimeout(() => inp?.focus(), 40);
    };
    document.getElementById("searchFab")?.addEventListener("click", openSearch);
    document.getElementById("searchClose")?.addEventListener("click", () => document.getElementById("searchModal").classList.add("hidden"));
    document.getElementById("searchModal")?.addEventListener("click", (e) => {
      if (e.target.id === "searchModal") document.getElementById("searchModal").classList.add("hidden");
    });
    document.getElementById("globalSearchGo")?.addEventListener("click", runGlobalSearch);
    const gsInputEl = document.getElementById("globalSearchInput");
    if (gsInputEl) {
      let gsComposing = false;
      gsInputEl.addEventListener("compositionstart", () => { gsComposing = true; });
      gsInputEl.addEventListener("compositionend", () => {
        gsComposing = false;
        if (_gsTimer) clearTimeout(_gsTimer);
        _gsTimer = setTimeout(() => { if ((gsInputEl.value || "").trim()) void runGlobalSearch(); }, 220);
      });
      gsInputEl.addEventListener("input", () => {
        if (gsComposing) return;
        if (_gsTimer) clearTimeout(_gsTimer);
        const val = (gsInputEl.value || "").trim();
        if (!val) {
          renderSearchEmptyCommands();
          return;
        }
        _gsTimer = setTimeout(() => {
          void runGlobalSearch().then(() => {
            if ((gsInputEl.value || "").trim() === val) renderSearchQuickMatches(val);
          });
        }, 300);
      });
      gsInputEl.addEventListener("keydown", (e) => {
        const items = Array.from(document.querySelectorAll("#globalSearchResults .gs-item"));
        if (e.key === "ArrowDown" && items.length) {
          e.preventDefault();
          const curIdx = items.findIndex((el) => el.classList.contains("active"));
          items.forEach((el) => el.classList.remove("active"));
          const next = items[(curIdx + 1) % items.length];
          next.classList.add("active");
          next.scrollIntoView({ block: "nearest" });
          return;
        }
        if (e.key === "ArrowUp" && items.length) {
          e.preventDefault();
          const curIdx = items.findIndex((el) => el.classList.contains("active"));
          items.forEach((el) => el.classList.remove("active"));
          const prev = items[(curIdx <= 0 ? items.length - 1 : curIdx - 1)];
          prev.classList.add("active");
          prev.scrollIntoView({ block: "nearest" });
          return;
        }
        if (e.key === "Enter") {
          const act = document.querySelector("#globalSearchResults .gs-item.active");
          if (act && gsState.q === (gsInputEl.value || "").trim()) {
            e.preventDefault();
            act.click();
          } else {
            if (_gsTimer) clearTimeout(_gsTimer);
            void runGlobalSearch();
          }
        }
        if (e.key === "Escape") {
          document.getElementById("searchModal")?.classList.add("hidden");
        }
      });
    }
    trackWin("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openSearch();
      }
    });

    document.getElementById("lbImg")?.addEventListener("dblclick", (e) => { e.stopPropagation(); state.lbZoom = state.lbZoom > 1.05 ? 1 : 1.75; applyLightboxZoom(); });
    document.getElementById("mtbToggleBtn")?.addEventListener("click", () => {
      if (!pinnedAudioEl) return;
      if (pinnedAudioEl.paused) pinnedAudioEl.play().catch(() => {});
      else pinnedAudioEl.pause();
    });
    document.getElementById("mtbCloseBtn")?.addEventListener("click", teardownPinnedAudio);
    document.getElementById("lbFlipBtn")?.addEventListener("click", (e) => { e.stopPropagation(); setLightboxFlipped(!state.lbFlipped); });
    document.getElementById("lbFlipBackBtn")?.addEventListener("click", (e) => { e.stopPropagation(); setLightboxFlipped(false); });
    trackWin("resize", () => syncNavSpringLine(true), { passive: true });
    document.fonts?.ready?.then(() => { if (!lifecycleAC.signal.aborted) syncNavSpringLine(true); });
    document.getElementById("lbClose")?.addEventListener("click", () => { state.lbZoom = 1; setLightboxFlipped(false); applyLightboxZoom(); document.getElementById("lightbox").classList.add("hidden"); });
    document.getElementById("lbSourceBtn")?.addEventListener("click", () => { void goToLightboxSource(); });
    document.getElementById("lightbox")?.addEventListener("click", (e) => {
      if (e.target.id === "lightbox") e.target.classList.add("hidden");
    });
    const stepLightbox = (delta) => {
      if (!state.lbItems.length) return;
      lbSlideDir = delta;
      setLightboxFlipped(false);
      state.lbIndex = (state.lbIndex + delta + state.lbItems.length) % state.lbItems.length;
      renderLightbox();
    };
    document.getElementById("lbPrev")?.addEventListener("click", () => stepLightbox(-1));
    document.getElementById("lbNext")?.addEventListener("click", () => stepLightbox(1));
    document.getElementById("lbBarPrev")?.addEventListener("click", (e) => { e.stopPropagation(); stepLightbox(-1); });
    document.getElementById("lbBarNext")?.addEventListener("click", (e) => { e.stopPropagation(); stepLightbox(1); });
    trackWin("keydown", (e) => {
      const lb = document.getElementById("lightbox");
      const bm = document.getElementById("blogModal");
      if (!lb.classList.contains("hidden")) {
        if (e.key === "Escape") { setLightboxFlipped(false); lb.classList.add("hidden"); }
        if (e.key === "ArrowLeft") { setLightboxFlipped(false); document.getElementById("lbPrev").click(); }
        if (e.key === "ArrowRight") { setLightboxFlipped(false); document.getElementById("lbNext").click(); }
        if (e.key.toLowerCase() === "i" && !e.ctrlKey && !e.metaKey) setLightboxFlipped(!state.lbFlipped);
      } else if (!bm.classList.contains("hidden") && e.key === "Escape") {
        bm.classList.add("hidden");
        syncModalScrollLock();
      }
    });

    const initParams = new URLSearchParams(window.location.search);
    const initial = archiveSection(initParams.get("section"));
    lastSyncedSection = initial;
    options.registerNavigate?.((sec) => {
      const target = archiveSection(sec);
      if (target === state.section && target === lastSyncedSection) return;
      suppressUrlSync = true;
      lastSyncedSection = target;
      try {
        void navigate(target);
      } finally {
        suppressUrlSync = false;
      }
    });
    const initMember = (initParams.get("member") || "").trim();
    const initGroup = (initParams.get("group") || "").trim();
    const initQuery = (initParams.get("q") || "").trim();
    const initDate = (initParams.get("date") || "").trim();
    if (initial === "messages") {
      if (initMember) state.selectedMember = initMember;
      if (initQuery) state.msgQuery = initQuery;
      if (initDate) state.selectedDate = initDate;
    } else if (initial === "blogs") {
      if (initGroup) state.blogGroup = initGroup;
      if (initQuery) state.blogQuery = initQuery;
      if (initDate) state.blogDate = initDate;
    } else if (initial === "gallery") {
      if (initMember) state.galleryMember = initMember;
    }
    const hadInitialAuth = Boolean(options.initialAuth);
    if (hadInitialAuth) {
      const ia = options.initialAuth;
      const u = ia.user || null;
      state.user = u;
      state.isAdmin = Boolean(ia.isAdmin) || Boolean(u && u.role === "admin") || ia.auth_enabled === false;
      state.canTranslateBlog = Boolean(
        state.isAdmin ||
        (Array.isArray(ia.capabilities) && ia.capabilities.includes("archive.blog.translate")) ||
        (u && Array.isArray(u.capabilities) && u.capabilities.includes("archive.blog.translate"))
      );
      if (state.isAdmin) {
        document.getElementById("adminBtn")?.classList.remove("hidden");
        document.getElementById("navRecapDesktop")?.classList.remove("hidden");
        document.getElementById("navRecapMobile")?.classList.remove("hidden");
        document.getElementById("navLettersDesktop")?.classList.remove("hidden");
        document.getElementById("navLettersMobile")?.classList.remove("hidden");
      } else if (!u) {
        document.getElementById("loginBtn")?.classList.remove("hidden");
      }
      syncNavSpringLine(true);
    }

    const initialJob =
      initial === "letters"
        ? (state.isAdmin ? navigate("letters") : null)
        : initial === "home"
          ? loadHome()
          : navigate(initial);

    // Load auth user in parallel without blocking first paint
    const authJob = api("/api/auth/me").then((me) => {
      const u = me.user || null;
      state.user = u;
      state.isAdmin = Boolean(u && u.role === "admin") || me.auth_enabled === false;
      state.canTranslateBlog = Boolean(
        state.isAdmin ||
        (Array.isArray(me.capabilities) && me.capabilities.includes("archive.blog.translate")) ||
        (u && Array.isArray(u.capabilities) && u.capabilities.includes("archive.blog.translate"))
      );
      if (state.isAdmin) {
        document.getElementById("adminBtn")?.classList.remove("hidden");
        document.getElementById("navRecapDesktop")?.classList.remove("hidden");
        document.getElementById("navRecapMobile")?.classList.remove("hidden");
        document.getElementById("navLettersDesktop")?.classList.remove("hidden");
        document.getElementById("navLettersMobile")?.classList.remove("hidden");
        requestAnimationFrame(() => syncNavSpringLine(true));
        if (state.section === "messages" && !hadInitialAuth) renderMessages();
      } else if (!u) {
        document.getElementById("loginBtn")?.classList.remove("hidden");
      }
    }).catch(() => {
      document.getElementById("adminBtn").classList.remove("hidden");
    });

    trackWin("resize", () => requestAnimationFrame(() => {
      syncNavSpringLine(true);
      syncVisibleSpringCapsules(document.getElementById("appMain") || document, true);
    }), { passive: true });
    requestAnimationFrame(() => syncNavSpringLine(true));

    trackDoc("click", (e) => {
      if (!e.target?.closest?.(".msg-more-wrap")) {
        document.querySelectorAll(".msg-more-menu:not(.hidden)").forEach((menu) => menu.classList.add("hidden"));
        document.querySelectorAll(".msg-more-btn[aria-expanded='true']").forEach((btn) => btn.setAttribute("aria-expanded", "false"));
      }
      if (!e.target?.closest?.(".msg-time-wrap")) {
        document.querySelectorAll(".msg-time-wrap.is-time-pinned").forEach((el) => el.classList.remove("is-time-pinned"));
      }
    });
    // Dim floating search FAB while actively scrolling + show Back-to-Top after 360px
    let fabTimer = null;
    const fabEl = document.getElementById("searchFab");
    const backTopEl = document.getElementById("backTopFab");
    backTopEl?.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    trackWin("scroll", () => {
      if (backTopEl) {
        backTopEl.classList.toggle("show", (window.scrollY || 0) > 360);
      }
      if (!fabEl) return;
      fabEl.classList.add("scrolling");
      clearTimeout(fabTimer);
      fabTimer = setTimeout(() => fabEl.classList.remove("scrolling"), 420);
    }, { passive: true });

    // Specular Silk Rim-Light pointer tracking on fine-pointer desktop devices
    if (window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches) {
      let lastRimCard = null;
      trackDoc("pointermove", (e) => {
        const targetEl = e.target && typeof e.target.closest === "function"
          ? e.target.closest(".showcase-card, .channel-card, .blog-row-card, .msg-card, .panel-card")
          : null;
        if (lastRimCard && lastRimCard !== targetEl) {
          lastRimCard.style.removeProperty("--rim-x");
          lastRimCard.style.removeProperty("--rim-y");
        }
        lastRimCard = targetEl;
        if (!targetEl) return;
        const r = targetEl.getBoundingClientRect();
        targetEl.style.setProperty("--rim-x", `${Math.round(e.clientX - r.left)}px`);
        targetEl.style.setProperty("--rim-y", `${Math.round(e.clientY - r.top)}px`);
      }, { passive: true });
    }

    // Touch swipe (horizontal prev/next + vertical swipe-down close) for lightbox on mobile
    let lbTouchX = 0;
    let lbTouchY = 0;
    const lbMask = document.getElementById("lightbox");
    lbMask?.addEventListener("touchstart", (e) => {
      lbTouchX = e.changedTouches[0].clientX;
      lbTouchY = e.changedTouches[0].clientY;
    }, { passive: true });
    lbMask?.addEventListener("touchend", (e) => {
      const dx = e.changedTouches[0].clientX - lbTouchX;
      const dy = e.changedTouches[0].clientY - lbTouchY;
      if (dy > 90 && Math.abs(dx) < 60 && state.lbZoom <= 1.05) {
        setLightboxFlipped(false);
        lbMask.classList.add("hidden");
        return;
      }
      if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy)) {
        setLightboxFlipped(false);
        document.getElementById(dx > 0 ? "lbPrev" : "lbNext")?.click();
      }
    }, { passive: true });

    if (initial === "letters") {
      await authJob;
      if (!lifecycleAC.signal.aborted && state.section === "home") {
        await navigate(state.isAdmin ? "letters" : "home");
      }
    } else {
      await initialJob;
    }
  }


  init();

  return function unmountSakamichiEngine() {
    document.documentElement.removeAttribute("data-aura");
    pauseAllActiveMedia(null, { force: true });
    clearMediaObservers();
    clearTimelineScrollSpy();
    stopHeroIssueTimer();
    stopCarouselTimer();
    stopTokyoClock();
    stopBirthdayPetals();
    teardownPinnedAudio();
    if (mediaObserver) {
      try { mediaObserver.disconnect(); } catch (_) {}
      mediaObserver = null;
    }
    if (scrollObserver) {
      try { scrollObserver.disconnect(); } catch (_) {}
      scrollObserver = null;
      scrollObserverTarget = null;
    }
    if (modalLockObserver) {
      try { modalLockObserver.disconnect(); } catch (_) {}
      modalLockObserver = null;
    }
    document.documentElement.classList.remove("sakamichi-modal-open");
    document.documentElement.style.removeProperty("--sakamichi-scrollbar-comp");
    lifecycleAC.abort();
    try { resetAbortSignal(); } catch (_) {}
    _trackedListeners.forEach(([target, type, fn, opts]) => {
      try { target.removeEventListener(type, fn, opts); } catch (_) {}
    });
    _trackedListeners.length = 0;
  };
}
