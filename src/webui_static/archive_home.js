/* archive_home.js — 归档首页概览与骨架卡片渲染 */
"use strict";
// ── 首页 ─────────────────────────────────────────
function parseDateSafe(utc) {
  if (!utc) return null;
  const s = String(utc).trim();
  let d = new Date(s);
  if (!isNaN(d.getTime())) return d;
  let iso = s.replace(" ", "T");
  if (!iso.endsWith("Z") && !iso.includes("+") && !iso.includes("-", 10)) {
    iso += "Z";
  }
  d = new Date(iso);
  if (!isNaN(d.getTime())) return d;
  return null;
}

function fmtDate(utc) {
  const d = parseDateSafe(utc);
  if (!d) return String(utc || "").slice(0, 16);
  return (d.getMonth() + 1) + "月" + d.getDate() + "日 " +
    String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}

function fmtDateShort(utc) {
  const d = parseDateSafe(utc);
  if (!d) return String(utc || "").slice(0, 10);
  return (d.getMonth() + 1) + "月" + d.getDate() + "日";
}

async function openBlogReaderById(blogId) {
  if ($("blogReader") && $("blogReader").style.display === "none") {
    blogReaderSavedScroll = window.scrollY || document.documentElement.scrollTop || document.body.scrollTop || 0;
  }
  try {
    const res = await api("/api/archive/blogs?id=" + encodeURIComponent(blogId));
    if (res.ok && res.post) {
      openBlogReader(res.post);
    } else {
      showToast("⚠️ 博客加载失败");
    }
  } catch (e) {
    showToast("⚠️ 加载博客异常: " + e.message);
  }
}

function jumpToMessage(member, year, month, msgId) {
  if (!member) return;
  curMode = "msg";
  switchMainTab("msg", true);
  hideHome();
  curMember = member;
  archiveStorageSet("localStorage", "archive_last_msg_member", member);
  curType = "";
  searchQuery = "";
  syncSearchInput();
  targetMsgId = msgId ? String(msgId) : "";
  selfHashUpdate = true;
  const y = parseInt(year, 10), m = parseInt(month, 10);
  if (y && m) {
    location.hash = "member=" + encodeURIComponent(member) + "&y=" + y + "&m=" + m;
  } else {
    location.hash = "member=" + encodeURIComponent(member);
  }
  setTimeout(() => { selfHashUpdate = false; }, 100);
  selectMember(member, true);
}

let _portalHomeCached = null;
let _portalHomeCacheScopeKey = "";
let _homeRequestVersion = 0;
let _homeRenderVersion = 0;
let _homePhotoCleanup = null;

function setArchiveHomeCacheNotice(message) {
  const notice = $("homeCacheNotice");
  if (!notice) return;
  notice.textContent = message || "";
  notice.hidden = !message;
}

function readArchivePortalHomeCache(cacheKey) {
  if (!cacheKey || !archiveCacheIdentity) return null;
  for (const storageName of ["localStorage", "sessionStorage"]) {
    const raw = archiveStorageGet(storageName, cacheKey);
    if (!raw) continue;
    try {
      const parsed = JSON.parse(raw);
      const age = Date.now() - Number(parsed && parsed.ts);
      if (parsed && parsed.version === ARCHIVE_HOME_CACHE_VERSION &&
          parsed.scope === archiveCacheIdentity.key && parsed.data && typeof parsed.data === "object" &&
          Number.isFinite(age) && age >= 0 && age < ARCHIVE_HOME_CACHE_TTL_MS) return parsed.data;
    } catch (_) {}
  }
  return null;
}

function writeArchivePortalHomeCache(cacheKey, data) {
  if (!cacheKey || cacheKey !== archiveHomeCacheKey() || !archiveCacheIdentity || !data || typeof data !== "object") return;
  const serialized = JSON.stringify({
    version: ARCHIVE_HOME_CACHE_VERSION,
    scope: archiveCacheIdentity.key,
    ts: Date.now(),
    data,
  });
  archiveStorageSet("localStorage", cacheKey, serialized);
  archiveStorageSet("sessionStorage", cacheKey, serialized);
}

async function showHome() {
  beginArchiveReadingRouteLoad();
  const requestVersion = ++_homeRequestVersion;
  const routeAtStart = location.hash;
  curMode = "home";
  await initAuth();
  if (requestVersion !== _homeRequestVersion || curMode !== "home" || location.hash !== routeAtStart) return;
  const cacheKey = archiveHomeCacheKey();
  if (_portalHomeCacheScopeKey !== cacheKey) {
    _portalHomeCached = null;
    _portalHomeCacheScopeKey = cacheKey;
  }
  hideMessageMonthFooter();
  setHtmlViewClass("home");
  syncNavTabs("home");

  document.querySelector('.layout').style.display = 'none';
  if ($("letterGrid")) $("letterGrid").style.display = "none";
  if ($("galleryGrid")) $("galleryGrid").style.display = "none";
  if ($("blogGrid")) $("blogGrid").style.display = "none";
  if ($("timeline")) $("timeline").style.display = "none";
  $('backTop').classList.remove('show'); $('backTop').classList.add('force-hide');
  $('archiveHome').classList.add('active');
  
  // 1. 如果已有内存或本地持久缓存，优先秒出（0ms 首屏响应，SWR 策略）
  let hasRenderedCache = false;
  if (!_portalHomeCached) _portalHomeCached = readArchivePortalHomeCache(cacheKey);
  
  if (_portalHomeCached) {
    renderHome(_portalHomeCached);
    $('homeSkeleton').classList.remove('active');
    $('portalContent').style.display = '';
    hasRenderedCache = true;
    setArchiveHomeCacheNotice("当前显示的是本浏览器保存的归档首页缓存，正在更新。");
  } else {
    // 骨架屏
    $('homeSkeleton').classList.add('active');
    $('portalContent').style.display = 'none';
  }
  
  try {
    const data = await api("/api/archive/home");
    // 首页请求可能在用户切换到其它路由后才返回，避免旧响应覆盖当前视图。
    if (requestVersion !== _homeRequestVersion || curMode !== "home" || location.hash !== routeAtStart) return;
    if (!data.ok || (!data.members.length && !data.blog_groups.length)) {
      if (!hasRenderedCache) {
        $('homeSkeleton').classList.remove('active');
        $('archiveHome').innerHTML =
          '<div class="home-empty active"><div class="ee-icon">📭</div>' +
          '<div class="ee-title">还没有归档数据</div>' +
          '<div class="ee-desc">确认 config.json 的 archive.enabled 已开启。<br>新消息会自动归档；历史消息用 <code>python tools/backfill_archive.py</code> 回填。<br><br><a href="/">⚙️ 前往管理端</a></div></div>';
      } else {
        setArchiveHomeCacheNotice("最新请求未返回归档内容，当前仍显示本浏览器缓存。");
      }
      return;
    }
    _portalHomeCached = data;
    writeArchivePortalHomeCache(cacheKey, data);
    renderHome(data);
    $('homeSkeleton').classList.remove('active');
    $('portalContent').style.display = '';
    setArchiveHomeCacheNotice("");
  } catch (e) {
    if (!hasRenderedCache) {
      $('homeSkeleton').classList.remove('active');
      $('archiveHome').innerHTML = '<div style="text-align:center;color:var(--err);padding:60px 20px">加载失败：' + esc(e.message) + '</div>';
    } else setArchiveHomeCacheNotice("暂时无法更新，当前显示的是本浏览器缓存。");
  }
}

function renderHome(data) {
  const renderVersion = ++_homeRenderVersion;
  if (_homePhotoCleanup) _homePhotoCleanup();
  const summary = data.summary || {};
  const members = data.members || [];
  const blogGroups = data.blog_groups || [];
  const recentPics = data.recent_pics || [];
  const recentFeed = data.recent_feed || [];

  // 1. Portal Hero 顶级数字看板
  const heroDiv = $("portalHero");
  let heroHTML = '';
  heroHTML += '<div class="portal-hero-top">';
  heroHTML += '<div class="portal-hero-brand">';
  heroHTML += '<div class="portal-hero-icon"><img src="/static/archive_icon.svg" alt="坂道时光归档"></div>';
  heroHTML += '<div class="portal-hero-title-box">';
  heroHTML += '<div class="portal-hero-badge-row">';
  heroHTML += '<span class="portal-pill-brand nogi">乃木坂46</span>';
  heroHTML += '<span class="portal-pill-brand sakura">樱坂46</span>';
  heroHTML += '<span class="portal-pill-brand hinata">日向坂46</span>';
  heroHTML += '<span class="portal-status-live"><span class="pulse-dot"></span> 实时监控中</span>';
  heroHTML += '</div>';
  heroHTML += '<h1 class="portal-hero-title">坂道时光归档</h1>';
  heroHTML += '<div class="portal-hero-sub">乃木坂46 · 樱坂46 · 日向坂46 · 官方 Message 私信与博客全景收录</div>';
  heroHTML += '</div></div>';
  heroHTML += '</div>';

  // 4 个 Bento Metric 卡片
  heroHTML += '<div class="portal-metric-grid">';
  heroHTML += '<div class="portal-metric-card" id="heroCardMsg" title="点击直达 Message 时间线">';
  heroHTML += '<div class="pm-top"><span class="pm-icon msg">💬</span><span class="pm-tag">Message 消息</span></div>';
  heroHTML += '<div class="pm-val">' + (summary.total_messages || 0).toLocaleString() + ' <small>条</small></div>';
  heroHTML += '<div class="pm-sub">' + (summary.member_count || 0) + ' 位重点监控成员 ↗</div>';
  heroHTML += '</div>';

  heroHTML += '<div class="portal-metric-card" id="heroCardBlog" title="点击直达官方博客中心">';
  heroHTML += '<div class="pm-top"><span class="pm-icon blog">📝</span><span class="pm-tag">官方博客</span></div>';
  heroHTML += '<div class="pm-val">' + (summary.total_blogs || 0).toLocaleString() + ' <small>篇</small></div>';
  heroHTML += '<div class="pm-sub">3 团全量 · ' + (summary.blog_author_count || 0) + ' 位作者 ↗</div>';
  heroHTML += '</div>';

  const messageMedia = Number.isFinite(Number(summary.message_media_total))
    ? Number(summary.message_media_total)
    : (summary.total_pictures || 0) + (summary.total_videos || 0) + (summary.total_voices || 0);
  const blogImagesValue = Number(summary.blog_images_total || 0);
  const blogImages = Number.isFinite(blogImagesValue) ? blogImagesValue : 0;
  const totalMedia = Number.isFinite(Number(summary.total_media))
    ? Number(summary.total_media)
    : messageMedia + blogImages;
  heroHTML += '<div class="portal-metric-card">';
  heroHTML += '<div class="pm-top"><span class="pm-icon media">📸</span><span class="pm-tag">全站媒体</span></div>';
  heroHTML += '<div class="pm-val">' + totalMedia.toLocaleString() + ' <small>项</small></div>';
  heroHTML += '<div class="pm-sub">Message ' + messageMedia.toLocaleString() + ' (含图片/视频/语音) · 博客图片 ' +
    blogImages.toLocaleString() + '</div>';
  heroHTML += '</div>';

  const lu = summary.last_updated ? fmtDate(summary.last_updated) : '—';
  heroHTML += '<div class="portal-metric-card">';
  heroHTML += '<div class="pm-top"><span class="pm-icon clock">⏳</span><span class="pm-tag">归档年谱</span></div>';
  heroHTML += '<div class="pm-val" style="font-size:16px; margin-top:2px;">' + (summary.first_date || '2012/02') + ' — ' + (summary.last_date || '2026/08') + '</div>';
  heroHTML += '<div class="pm-sub">最近更新: ' + lu + '</div>';
  heroHTML += '</div>';
  heroHTML += '</div>';

  const today = summary.today_stats || {};
  let actionHTML = '';
  if (today.total > 0) {
    actionHTML += '<button class="portal-today-btn" id="portalTodayBtn">🔥 今日收录 <b>' + today.total + '</b> 条动态（Message ' + (today.messages || 0) + ' · 博客 ' + (today.blogs || 0) + '）· 点击速览 →</button>';
  } else {
    actionHTML += '<span style="font-size:12.5px;color:var(--muted)">✨ 历史消息与官方博客已全部同步就绪</span>';
  }
  heroHTML += '<div class="portal-hero-banner">' + actionHTML + '<span style="font-size:12px;color:var(--muted)">📅 ' + (summary.first_date || '2012/02') + ' 至今</span></div>';
  heroDiv.innerHTML = heroHTML;

  // 快捷跳转
  $("heroCardMsg")?.addEventListener("click", () => switchMainTab("msg"));
  $("heroCardBlog")?.addEventListener("click", () => switchMainTab("blog"));
  $("portalTodayBtn")?.addEventListener("click", () => {
    const feedSec = $("homeFeedList");
    if (feedSec) {
      const topY = feedSec.getBoundingClientRect().top + window.scrollY - 80;
      window.scrollTo({ top: topY, behavior: "smooth" });
    }
  });

  // 2. 综合写真画廊
  const strip = $("photoStrip");
  if (recentPics.length) {
    strip.innerHTML = recentPics.map(p =>
      '<div class="photo-card" data-type="' + p.type + '" data-member="' + esc(p.member || '') + '" data-group="' + esc(p.group_key || '') + '" data-id="' + p.id + '" data-year="' + (p.year || '') + '" data-month="' + (p.month || '') + '">' +
        '<span class="pc-member">' + esc(p.member_display) + '</span>' +
        '<img src="' + mediaUrl(p.thumb_url || p.url) + '" loading="lazy" decoding="async" data-src="' + esc(p.url) + '" alt="" onerror="handleImgError(this)" onload="this.classList.add(\'loaded\')">' +
        (p.text ? '<div class="pc-overlay"><div class="pc-cap">' + formatMessageText(p.text) + '</div></div>' : '') +
      '</div>'
    ).join('');

    strip.querySelectorAll('.photo-card').forEach(el => {
      el.addEventListener('click', () => {
        if (dragMoved) return;
        const pType = el.dataset.type;
        if (pType === "blog") {
          openBlogReaderById(el.dataset.id);
        } else {
          jumpToMessage(el.dataset.member, el.dataset.year, el.dataset.month, el.dataset.id);
        }
      });
    });
  } else {
    strip.innerHTML = '<div style="color:var(--muted);padding:30px 10px;text-align:center">暂无图片</div>';
  }

  // 图片条自动滚动与拖拽交互
  let photoTimer = null;
  let photoScrolling = false;
  let photoDisposed = false;
  function photoAdvance() {
    if (photoScrolling) return;
    if (strip.scrollWidth <= strip.clientWidth) return;
    const step = (strip.querySelector('.photo-card')?.offsetWidth || 180) + 14;
    let target;
    if (strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 10) {
      target = 0;
    } else {
      target = strip.scrollLeft + step;
    }
    photoScrolling = true;
    strip.scrollTo({ left: target, behavior: 'smooth' });
    setTimeout(() => { photoScrolling = false; }, 700);
  }
  function startPhotoScroll() {
    if (photoDisposed || photoTimer) return;
    photoTimer = setInterval(photoAdvance, 2400);
  }
  function stopPhotoScroll() { clearInterval(photoTimer); photoTimer = null; photoScrolling = false; }
  startPhotoScroll();
  strip.addEventListener("touchstart", stopPhotoScroll, { once: true });
  strip.addEventListener("wheel", stopPhotoScroll, { once: true });
  strip.addEventListener("mouseenter", stopPhotoScroll);
  strip.addEventListener("mouseleave", startPhotoScroll);

  let dragOn = false, dragStartX = 0, dragStartScroll = 0;
  let dragTrail = [];
  let dragMoved = false;
  let inertiaRaf = null;
  function cancelInertia() { if (inertiaRaf) { cancelAnimationFrame(inertiaRaf); inertiaRaf = null; } }
  function startInertia(pxPerFrame) {
    cancelInertia();
    if (Math.abs(pxPerFrame) < 0.3) return;
    let v = pxPerFrame;
    const friction = 0.94;
    function step() {
      v *= friction;
      strip.scrollLeft -= v;
      if (Math.abs(v) > 0.25 && strip.scrollLeft > 0 &&
          strip.scrollLeft < strip.scrollWidth - strip.clientWidth) {
        inertiaRaf = requestAnimationFrame(step);
      } else { cancelInertia(); }
    }
    inertiaRaf = requestAnimationFrame(step);
  }
  strip.addEventListener("mousedown", (e) => {
    dragOn = true; dragStartX = e.clientX; dragStartScroll = strip.scrollLeft;
    dragTrail = []; dragMoved = false;
    cancelInertia(); stopPhotoScroll();
    strip.style.cursor = "grabbing";
  });
  window.addEventListener("mousemove", (e) => {
    if (!dragOn) return;
    if (Math.abs(e.clientX - dragStartX) > 5) {
      dragMoved = true;
      strip.scrollLeft = dragStartScroll + (dragStartX - e.clientX);
    }
    dragTrail.push({ t: performance.now(), x: e.clientX });
    const cutoff = performance.now() - 100;
    dragTrail = dragTrail.filter(p => p.t > cutoff);
  });
  window.addEventListener("mouseup", () => {
    if (!dragOn) return;
    dragOn = false;
    strip.style.cursor = "";
    if (dragTrail.length >= 2) {
      const a = dragTrail[0], b = dragTrail[dragTrail.length - 1];
      const dt = b.t - a.t;
      if (dt > 5) startInertia((b.x - a.x) / dt * 16);
    }
    dragTrail = [];
    setTimeout(() => { if (!dragOn) startPhotoScroll(); }, 3000);
    setTimeout(() => { dragMoved = false; }, 50);
  });
  strip.addEventListener("click", (e) => {
    if (dragMoved) { e.stopPropagation(); e.stopImmediatePropagation(); e.preventDefault(); }
  }, true);
  _homePhotoCleanup = () => {
    photoDisposed = true;
    stopPhotoScroll();
    cancelInertia();
  };

  // 3. 核心归档专区入口：三坂官方频道便当卡 + 成员快捷入口
  const renderSecondary = () => {
  const secDiv = $("portalSections");
  let secHTML = '';

  // 3.1 三坂官方频道卡片 (3-Group Channel Bento Cards)
  secHTML += '<div class="portal-channels-grid">';
  
  // 乃木坂46
  const nogiBlog = blogGroups.find(g => g.key === "nogizaka") || {};
  const nogiMsgCount = members.filter(m => (m.group || '').includes('nogi')).reduce((acc, x) => acc + (x.stats?.total || 0), 0);
  secHTML += '<div class="channel-bento-card nogi" data-group="nogizaka">';
  secHTML += '<div class="cbc-header"><div class="cbc-brand"><span class="cbc-icon">💜</span><div><div class="cbc-name">乃木坂46 频道</div><div class="cbc-meta">Message & 官方博客总库</div></div></div><span class="cbc-jump">进入频道 →</span></div>';
  secHTML += '<div class="cbc-stats"><div class="cbc-stat"><span class="cs-label">💬 Message</span><span class="cs-val">' + nogiMsgCount.toLocaleString() + ' <small>条</small></span></div><div class="cbc-stat"><span class="cs-label">📝 官方博客</span><span class="cs-val">' + (nogiBlog.total || 0).toLocaleString() + ' <small>篇</small></span></div></div>';
  secHTML += '<div class="cbc-actions"><button class="cbc-btn msg" data-action="msg" data-target="冨里奈央">进入消息</button><button class="cbc-btn blog" data-action="blog" data-group="nogizaka">浏览博客</button></div>';
  secHTML += '</div>';

  // 樱坂46
  const sakuraBlog = blogGroups.find(g => g.key === "sakurazaka") || {};
  const sakuraMsgCount = members.filter(m => (m.group || '').includes('sakura')).reduce((acc, x) => acc + (x.stats?.total || 0), 0);
  secHTML += '<div class="channel-bento-card sakura" data-group="sakurazaka">';
  secHTML += '<div class="cbc-header"><div class="cbc-brand"><span class="cbc-icon">🌸</span><div><div class="cbc-name">樱坂46 频道</div><div class="cbc-meta">Message & 官方博客总库</div></div></div><span class="cbc-jump">进入频道 →</span></div>';
  secHTML += '<div class="cbc-stats"><div class="cbc-stat"><span class="cs-label">💬 Message</span><span class="cs-val">' + sakuraMsgCount.toLocaleString() + ' <small>条</small></span></div><div class="cbc-stat"><span class="cs-label">📝 官方博客</span><span class="cs-val">' + (sakuraBlog.total || 0).toLocaleString() + ' <small>篇</small></span></div></div>';
  secHTML += '<div class="cbc-actions"><button class="cbc-btn msg" data-action="msg" data-target="石森_璃花">进入消息</button><button class="cbc-btn blog" data-action="blog" data-group="sakurazaka">浏览博客</button></div>';
  secHTML += '</div>';

  // 日向坂46
  const hinataBlog = blogGroups.find(g => g.key === "hinatazaka") || {};
  const hinataMsgCount = members.filter(m => inferMemberGroup(m) === "hinatazaka").reduce((acc, x) => acc + (x.stats?.total || 0), 0);
  secHTML += '<div class="channel-bento-card hinata" data-group="hinatazaka">';
  secHTML += '<div class="cbc-header"><div class="cbc-brand"><span class="cbc-icon">🩵</span><div><div class="cbc-name">日向坂46 频道</div><div class="cbc-meta">Message & 官方博客总库</div></div></div><span class="cbc-jump">进入频道 →</span></div>';
  secHTML += '<div class="cbc-stats"><div class="cbc-stat"><span class="cs-label">💬 Message</span><span class="cs-val">' + hinataMsgCount.toLocaleString() + ' <small>条</small></span></div><div class="cbc-stat"><span class="cs-label">📝 官方博客</span><span class="cs-val">' + (hinataBlog.total || 0).toLocaleString() + ' <small>篇</small></span></div></div>';
  secHTML += '<div class="cbc-actions"><button class="cbc-btn msg" data-action="msg" data-target="佐藤_優羽">进入消息</button><button class="cbc-btn blog" data-action="blog" data-group="hinatazaka">浏览博客</button></div>';
  secHTML += '</div>';

  secHTML += '</div>'; // End portal-channels-grid

  // 3.2 监控成员快捷入口网格 (Member Quick Bento Grid)
  secHTML += '<div class="portal-member-section">';
  secHTML += '<div class="pms-header"><span>👥 归档成员快捷通道（共 ' + members.length + ' 位 · 含历史归档与毕业成员）</span><span class="pms-sub">点击直达对应成员消息时间线</span></div>';
  secHTML += '<div class="portal-members-grid">';
  members.forEach(m => {
    const gKey = inferMemberGroup(m);
    let grpClass = "other";
    let grpName = "其他";
    if (gKey === "nogizaka") { grpClass = "nogi"; grpName = "乃木坂"; }
    else if (gKey === "sakurazaka") { grpClass = "sakura"; grpName = "樱坂"; }
    else if (gKey === "hinatazaka") { grpClass = "hinata"; grpName = "日向坂"; }
    else if (gKey === "yodel") { grpClass = "yodel"; grpName = "yodel"; }
    
    let avatarText = (m.display || "").replace(/[\s_　]/g, "");
    if (avatarText.length > 2) avatarText = avatarText.slice(-2);
    if (!avatarText) avatarText = "💬";
    if (m.name.includes("マネダコ")) avatarText = "🐙";
    let avHTML = '';
    if (m.avatar) {
      avHTML = '<img class="mbc-avatar-img" src="' + esc(m.avatar) + '" loading="lazy" decoding="async" alt="" onerror="this.style.display=\'none\';if(this.nextElementSibling)this.nextElementSibling.style.display=\'flex\';" /><div class="mbc-avatar ' + grpClass + '" style="display:none;">' + esc(avatarText) + '</div>';
    } else {
      avHTML = '<div class="mbc-avatar ' + grpClass + '">' + esc(avatarText) + '</div>';
    }

    secHTML += '<div class="member-bento-card ' + grpClass + '" data-name="' + esc(m.name) + '">';
    secHTML += avHTML;
    secHTML += '<div class="mbc-info">';
    secHTML += '<div class="mbc-top"><span class="mbc-name">' + esc(m.display) + '</span><span class="mbc-pill ' + grpClass + '">' + grpName + '</span></div>';
    secHTML += '<div class="mbc-meta">' + (m.stats?.total || 0).toLocaleString() + ' 条归档 · ' + (m.stats?.months || 0) + ' 个月</div>';
    secHTML += '</div>';
    secHTML += '<span class="mbc-arrow">↗</span>';
    secHTML += '</div>';
  });
  secHTML += '</div></div>';

  secDiv.innerHTML = secHTML;

  // 专区卡片与按钮点击交互
  secDiv.querySelectorAll('.channel-bento-card .cbc-btn').forEach(btn => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const action = btn.dataset.action;
      if (action === "blog") {
        const gKey = btn.dataset.group;
        hideHome();
        selectBlogGroup(gKey);
      } else {
        const target = btn.dataset.target;
        curMode = "msg";
        switchMainTab("msg", true);
        hideHome();
        selectMember(target);
      }
    });
  });

  secDiv.querySelectorAll('.channel-bento-card').forEach(card => {
    card.addEventListener("click", () => {
      const gKey = card.dataset.group;
      hideHome();
      selectBlogGroup(gKey);
    });
  });

  secDiv.querySelectorAll('.member-bento-card').forEach(card => {
    card.addEventListener("click", () => {
      const mName = card.dataset.name;
      jumpToMessage(mName);
    });
  });

  };

  // 4. 最新动态聚合流 (Message + Blog 双列网格排版，严格对齐)
  const renderTertiary = () => {
  const feedDiv = $("homeFeedList");
  // 保证偶数个卡片，使双列底部完美平齐
  const evenRecentFeed = recentFeed.length % 2 === 0 ? recentFeed : recentFeed.slice(0, recentFeed.length - 1);
  if (evenRecentFeed.length) {
    let cardsHTML = '';
    evenRecentFeed.forEach((item, i) => {
      let cardHTML = '';
      const dateStr = fmtDate(item.published_at);
      if (item.type === "blog") {
        cardHTML += '<div class="home-msg-card" style="animation-delay:' + (i * .03) + 's" onclick="openBlogReaderById(\'' + item.id + '\')">';
        cardHTML += '<div class="hmc-header">';
        cardHTML += '<div class="hmc-meta-left">';
        cardHTML += '<span class="hmc-mem-badge" style="background:rgba(167,139,250,0.12);color:#a78bfa;">' + esc(item.member_display) + '</span>';
        cardHTML += '<span class="hmc-time">' + dateStr + '</span>';
        cardHTML += '</div>';
        cardHTML += '<span class="hmc-jump">阅读博客 ↗</span>';
        cardHTML += '</div>';
        cardHTML += '<div class="hmc-text" style="font-weight:600;">' + esc(item.text) + '</div>';
        cardHTML += '</div>';
      } else {
        cardHTML += '<div class="home-msg-card" style="animation-delay:' + (i * .03) + 's" data-member="' + esc(item.member) + '" data-year="' + item.year + '" data-month="' + item.month + '" data-id="' + item.id + '">';
        cardHTML += '<div class="hmc-header">';
        cardHTML += '<div class="hmc-meta-left">';
        cardHTML += '<span class="hmc-mem-badge">' + esc(item.member_display) + '</span>';
        cardHTML += '<span class="hmc-time">' + dateStr + '</span>';
        cardHTML += '</div>';
        cardHTML += '<span class="hmc-jump">查看消息 →</span>';
        cardHTML += '</div>';
        cardHTML += '<div class="hmc-text">' + formatCardText(item.text) + '</div>';
        if (item.translation) {
          cardHTML += '<div class="hmc-trans">' + formatCardText(item.translation) + '</div>';
        }
        cardHTML += '</div>';
      }
      cardsHTML += cardHTML;
    });
    feedDiv.innerHTML = cardsHTML;
    feedDiv.querySelectorAll('.home-msg-card[data-member]').forEach(el => {
      el.addEventListener('click', () => {
        jumpToMessage(el.dataset.member, el.dataset.year, el.dataset.month, el.dataset.id);
      });
    });
  } else {
    feedDiv.innerHTML = '<div style="text-align:center;color:var(--muted);padding:24px 10px;grid-column:1/-1;">暂无最新动态</div>';
  }

  };

  const renderIfCurrent = (callback) => {
    if (renderVersion !== _homeRenderVersion || curMode !== "home") return;
    callback();
  };
  const scheduleIdle = (callback) => {
    if (typeof window.requestIdleCallback === "function") {
      window.requestIdleCallback(callback, { timeout: 300 });
    } else {
      window.setTimeout(callback, 0);
    }
  };
  window.requestAnimationFrame(() => {
    renderIfCurrent(() => {
      renderSecondary();
      scheduleIdle(() => renderIfCurrent(renderTertiary));
    });
  });
}

function goHome() {
  curMember = ""; curBlogGroup = "";
  curType = ""; searchQuery = "";
  ++blogSelectionVersion;
  ++blogPageVersion;
  if (blogPageAbort) blogPageAbort.abort();
  syncSearchInput();
  writeArchiveHash("");
  switchMainTab("home", true);
  showHome();
}

function hideHome() {
  _homeRequestVersion++;
  $('archiveHome').classList.remove('active');
  $('backTop').classList.remove('force-hide');
  document.querySelector('.layout').style.display = '';
  _enterMemberMode();
}

