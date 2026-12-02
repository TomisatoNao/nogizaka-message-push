/* archive_blogs.js — 博客网格、博客阅读器、振假名与博客日历交互 */
"use strict";
// ── 博客相关逻辑 ─────────────────────────────────────
let curGroupAuthors = [];

function writeArchiveHash(hash) {
  selfHashUpdate = true;
  location.hash = hash || "";
  setTimeout(() => { selfHashUpdate = false; }, 0);
}

function buildBlogHash({ group = curBlogGroup, author = curBlogAuthor, date = curBlogDate,
                        query = searchQuery, pageNum = page, id = "" } = {}) {
  const p = new URLSearchParams();
  if (group) p.set("blog", group);
  if (author) p.set("author", author);
  if (date) p.set("date", date);
  if (query) p.set("q", normalizedQuery(query));
  if (pageNum && pageNum > 1) p.set("page", String(pageNum));
  if (id !== "" && id !== null && id !== undefined) p.set("id", String(id));
  return p.toString();
}

function syncBlogHash(pageNum = page) {
  writeArchiveHash(buildBlogHash({ pageNum }));
}

async function selectBlogGroup(key, author = "", updateHash = true, routeState = {}) {
  beginArchiveReadingRouteLoad();
  blogListLoadedRouteKey = "";
  const selectionVersion = ++blogSelectionVersion;
  curMode = "blog";
  setHtmlViewClass("blog");
  curMember = "";
  curBlogGroup = key;
  hideMessageMonthFooter();
  curBlogAuthor = author || "";
  try {
    archiveStorageSet("localStorage", "archive_last_blog_group", key);
    archiveStorageSet("localStorage", "archive_last_blog_author", curBlogAuthor);
  } catch (_) {}
  curBlogDate = Object.prototype.hasOwnProperty.call(routeState, "date")
    ? String(routeState.date || "").slice(0, 10) : "";
  calYM = null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(curBlogDate)) {
    const dateYear = Number(curBlogDate.slice(0, 4));
    const dateMonth = Number(curBlogDate.slice(5, 7));
    const dateDay = Number(curBlogDate.slice(8, 10));
    const maxDay = new Date(Date.UTC(dateYear, dateMonth, 0)).getUTCDate();
    if (dateMonth >= 1 && dateMonth <= 12 && dateDay >= 1 && dateDay <= maxDay) {
      calYM = { year: dateYear, month: dateMonth };
    } else {
      curBlogDate = "";
    }
  }
  dayCounts = {};
  blogCalendarError = "";
  renderCalendar();
  searchQuery = Object.prototype.hasOwnProperty.call(routeState, "q")
    ? normalizedQuery(routeState.q) : "";
  syncSearchInput();
  syncChipHighlight();
  syncNavTabs("blog");

  const requestedPage = Math.max(1, parseInt(routeState.page, 10) || 1);
  if (updateHash) syncBlogHash(1);

  $('archiveHome').classList.remove('active');
  $('backTop').style.display = ''; $('backTop').classList.remove('force-hide');
  document.querySelector('.layout').style.display = '';
  $("timeline").style.display = "none";
  $("blogGrid").style.display = "";
  if ($("letterGrid")) $("letterGrid").style.display = "none";
  if ($("galleryGrid")) $("galleryGrid").style.display = "none";
  $("archiveSide").style.display = "";

  const msgTb = document.querySelector(".msg-toolbar");
  if (msgTb) msgTb.style.display = "none";
  const searchTb = $("searchBox") ? $("searchBox").closest(".toolbar") : null;
  if (searchTb) searchTb.style.display = "";
  $("tagToggle").parentElement.style.display = "none";
  
  // 三路完全并行并发：作者列表、日历分布、文章卡片首屏并发，彻底消除瀑布流白屏
  await Promise.all([
    loadBlogAuthors(key, selectionVersion),
    loadBlogCalendar(),
    loadBlogPage(requestedPage, updateHash),
  ]);
}

async function loadBlogAuthors(key, selectionVersion = blogSelectionVersion) {
  // SWR: 命中内存缓存时立即同步渲染，消除切换等待
  if (blogAuthorsCache.has(key)) {
    curGroupAuthors = blogAuthorsCache.get(key) || [];
    renderBlogAuthorChips();
    renderBlogAuthorPopover("");
    updateBlogAuthorDisplay();
  }
  try {
    const data = await api("/api/archive/blog_authors?group=" + encodeURIComponent(key));
    if (selectionVersion !== blogSelectionVersion || curMode !== "blog" || curBlogGroup !== key) return;
    if (!data.ok || !Array.isArray(data.authors)) throw new Error("博客作者接口返回无效数据");
    curGroupAuthors = data.authors.filter(a => a && a.name && a.name.trim());
    blogAuthorsCache.set(key, curGroupAuthors);
    renderBlogAuthorChips();
    renderBlogAuthorPopover("");
    updateBlogAuthorDisplay();
  } catch (e) {
    if (e.name === "AbortError" || selectionVersion !== blogSelectionVersion) return;
    if (!blogAuthorsCache.has(key)) {
      curGroupAuthors = [];
      renderBlogAuthorChips();
      renderBlogAuthorPopover("");
      updateBlogAuthorDisplay();
    }
  }
}

function renderBlogAuthorChips() {
  const box = $("blogAuthorChips");
  if (!box) return;
  box.innerHTML = "";

  // 全部成员
  const allBtn = document.createElement("button");
  allBtn.className = "chip" + (!curBlogAuthor ? " active" : "");
  allBtn.innerHTML = '<span class="chip-name">全部成员</span><span class="chip-num">' + curGroupAuthors.length + '人</span>';
  allBtn.onclick = () => selectBlogAuthor("");
  box.appendChild(allBtn);

  curGroupAuthors.forEach(a => {
    const btn = document.createElement("button");
    const isMatch = curBlogAuthor && (a.name === curBlogAuthor || a.name.replace(/[\s　_]+/g, "") === curBlogAuthor.replace(/[\s　_]+/g, ""));
    btn.className = "chip" + (isMatch ? " active" : "");
    btn.dataset.author = a.name;
    const authorCount = Number(a.total ?? a.count ?? 0);
    const cntStr = '<span class="chip-num" title="' + authorCount.toLocaleString() + ' 篇博客">' + (authorCount >= 1000 ? (authorCount / 1000).toFixed(1).replace(/\.0$/, '') + 'k' : authorCount) + '</span>';
    btn.innerHTML = '<span class="chip-name">' + esc(a.name) + '</span>' + cntStr;
    btn.onclick = () => selectBlogAuthor(a.name);
    box.appendChild(btn);
  });
}

function renderBlogAuthorPopover(filterKeyword = "") {
  const list = $("blogAuthorPopoverList");
  if (!list) return;
  list.setAttribute("role", "listbox");
  const searchInput = $("blogAuthorSearchInput");
  if (searchInput) searchInput.setAttribute("aria-label", "搜索博客作者");
  list.innerHTML = "";
  const kw = filterKeyword.toLowerCase().trim();
  const filtered = curGroupAuthors.filter(a => !kw || a.name.toLowerCase().includes(kw));

  if ($("blogAuthorTotalBadge")) {
    $("blogAuthorTotalBadge").textContent = "共 " + curGroupAuthors.length + " 位" + (kw ? " · 匹配 " + filtered.length + " 位" : "");
  }

  let grpClass = "hinata";
  if (curBlogGroup.includes("nogi")) grpClass = "nogi";
  else if (curBlogGroup.includes("sakura")) grpClass = "sakura";

  // 全部成员选项
  if (!kw) {
    const allItem = document.createElement("div");
    allItem.className = "author-popover-item" + (!curBlogAuthor ? " active" : "");
    allItem.setAttribute("role", "option");
    allItem.tabIndex = 0;
    allItem.setAttribute("aria-selected", String(!curBlogAuthor));
    allItem.innerHTML = '<div class="a-name-txt"><span class="mpi-avatar ' + grpClass + '">👥</span><span class="mpi-name">全部作者</span></div><span class="a-cnt">' + curGroupAuthors.length + ' 人</span>';
    allItem.addEventListener("click", () => {
      closeBlogAuthorPopover();
      selectBlogAuthor("");
    });
    allItem.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        allItem.click();
      } else if (event.key === "Escape") {
        closeBlogAuthorPopover();
      }
    });
    list.appendChild(allItem);
  }

  if (!filtered.length) {
    const empty = document.createElement("div");
    empty.style.cssText = "text-align:center; padding:16px 0; color:var(--muted); font-size:12px;";
    empty.textContent = "未找到匹配作者";
    list.appendChild(empty);
    return;
  }

  for (const a of filtered) {
    const isMatch = curBlogAuthor && (a.name === curBlogAuthor || a.name.replace(/[\s　_]+/g, "") === curBlogAuthor.replace(/[\s　_]+/g, ""));
    const authorCount = Number(a.total ?? a.count ?? 0);
    const cntTxt = authorCount.toLocaleString() + ' 篇';
    const item = document.createElement("div");
    item.className = "author-popover-item" + (isMatch ? " active" : "");
    item.setAttribute("role", "option");
    item.tabIndex = 0;
    item.setAttribute("aria-selected", String(!!isMatch));
    item.setAttribute("aria-label", (a.name || "") + "，" + cntTxt);
    let avText = (a.name || "").replace(/[\s_　]/g, "");
    if (avText.length > 2) avText = avText.slice(-2);
    if (!avText) avText = "✍️";

    let avHTML = '';
    if (a.avatar) {
      avHTML = '<img class="mpi-avatar-img" src="' + esc(a.avatar) + '" loading="lazy" decoding="async" alt="" onerror="this.style.display=\'none\';if(this.nextElementSibling)this.nextElementSibling.style.display=\'inline-flex\';" /><span class="mpi-avatar ' + grpClass + '" style="display:none;">' + esc(avText) + '</span>';
    } else {
      avHTML = '<span class="mpi-avatar ' + grpClass + '">' + esc(avText) + '</span>';
    }

    item.innerHTML = '<div class="a-name-txt">' +
                     avHTML +
                     '<span class="mpi-name">' + esc(a.name) + '</span>' +
                     '</div>' +
                     '<span class="a-cnt">' + cntTxt + '</span>';
    item.addEventListener("click", () => {
      closeBlogAuthorPopover();
      selectBlogAuthor(a.name);
    });
    item.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        item.click();
      } else if (event.key === "Escape") {
        closeBlogAuthorPopover();
      }
    });
    list.appendChild(item);
  }
}

function updateBlogAuthorDisplay() {
  if ($("curBlogAuthorDisplay")) {
    $("curBlogAuthorDisplay").textContent = curBlogAuthor || "全部作者";
  }
  const normalizedAuthor = (curBlogAuthor || "").replace(/[\s　_]+/g, "");
  const count = curBlogAuthor
    ? Number((curGroupAuthors.find(a => a.name === curBlogAuthor || (a.name || "").replace(/[\s　_]+/g, "") === normalizedAuthor) || {}).total || 0)
    : Number((blogGroups.find(g => g.key === curBlogGroup) || {}).total || 0);
  if ($("curBlogAuthorCount")) $("curBlogAuthorCount").textContent = "（" + count.toLocaleString() + "）";
}

function toggleBlogAuthorPopover() {
  const pop = $("blogAuthorPopover");
  const btn = $("btnBlogAuthorDropdown");
  if (!pop) return;
  const isOpen = pop.style.display !== "none";
  if (isOpen) {
    closeBlogAuthorPopover();
  } else {
    pop.style.display = "flex";
    if (btn) btn.classList.add("active");
    if ($("blogAuthorSearchInput")) {
      $("blogAuthorSearchInput").value = "";
      if ($("btnBlogAuthorSearchClear")) $("btnBlogAuthorSearchClear").style.display = "none";
      renderBlogAuthorPopover("");
      setTimeout(() => $("blogAuthorSearchInput").focus(), 50);
    }
  }
}

function closeBlogAuthorPopover() {
  const pop = $("blogAuthorPopover");
  const btn = $("btnBlogAuthorDropdown");
  if (pop) pop.style.display = "none";
  if (btn) btn.classList.remove("active");
}

function selectBlogAuthor(author) {
  ++blogSelectionVersion;
  curBlogAuthor = author;
  archiveStorageSet("localStorage", "archive_last_blog_author", author || "");
  curBlogDate = "";
  dayCounts = {};
  blogCalendarError = "";
  calYM = null;
  updateBlogAuthorDisplay();
  renderCalendar();
  
  const chips = $("blogAuthorChips") ? $("blogAuthorChips").querySelectorAll(".chip") : [];
  chips.forEach(b => {
    const isAll = (!author && b.textContent.includes("全部成员"));
    const isMatch = author && b.dataset.author && (b.dataset.author === author || b.dataset.author.replace(/[\s　_]+/g, "") === author.replace(/[\s　_]+/g, ""));
    const act = !!(isAll || isMatch);
    b.classList.toggle("active", act);
    if (act) {
      b.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" });
    }
  });
  
  syncBlogHash(1);
  
  loadBlogCalendar();
  loadBlogPage(1);
}

// ── 渲染博客网格 ─────────────────────────────────────
async function loadBlogPage(pageNum, updateHash = true) {
  const requestedPage = Math.max(1, parseInt(pageNum, 10) || 1);
  beginArchiveReadingRouteLoad();
  const version = ++blogPageVersion;
  if (blogPageAbort) blogPageAbort.abort();
  blogPageAbort = new AbortController();
  page = requestedPage;
  if (updateHash && curMode === "blog") syncBlogHash(requestedPage);
  $("blogCards").innerHTML = "";
  $("blogHero").style.display = "none";
  $("blogHero").innerHTML = "";
  $("emptyHint").hidden = true;
  $("blogPagination").style.display = "none";
  $("blogPagination").innerHTML = "";
  $("loadMore").hidden = true;
  
  setPageLoading(true);
  try {
    let perPage = 24;
    let url = "/api/archive/blogs?group=" + encodeURIComponent(curBlogGroup) + "&page=" + requestedPage + "&per_page=" + perPage;
    if (curBlogAuthor) url += "&author=" + encodeURIComponent(curBlogAuthor);
    if (curBlogDate) url += "&date=" + encodeURIComponent(curBlogDate);
    if (searchQuery) url += "&q=" + encodeURIComponent(searchQuery);
    
    const data = await api(url, { signal: blogPageAbort.signal });
    if (version !== blogPageVersion || curMode !== "blog") return;
    if (!data.ok) throw new Error("加载失败");
    
    totalPages = Math.max(1, Number(data.total_pages) || 1);
    const postsData = Array.isArray(data.posts) ? data.posts : [];
    const blogStats = $("blogStats");
    if (blogStats) {
      blogStats.textContent = (blogGroupsError ? blogGroupsError + " · " : "") +
        (data.total || 0).toLocaleString() + " 篇" +
        (curBlogAuthor ? " · " + curBlogAuthor : "");
    }
    if (postsData.length === 0) {
      $("emptyHint").textContent = curBlogDate ? (curBlogDate + " 暂无符合条件的博客") : "没有找到博客";
      $("emptyHint").hidden = false;
    } else {
      let posts = postsData;
      if (requestedPage === 1 && posts.length > 0 && !searchQuery && !curBlogDate) {
        renderBlogHero(posts[0]);
        posts = posts.slice(1);
      }
      posts.forEach(p => {
        renderBlogMiniCard(p, $("blogCards"));
      });
      renderBlogPagination(requestedPage, totalPages);
      
      if (requestedPage > 1) {
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    }
    const listRouteKey = "blog:" + buildBlogHash({
      group: curBlogGroup, author: curBlogAuthor, date: curBlogDate,
      query: searchQuery, pageNum: requestedPage,
    });
    blogListLoadedRouteKey = listRouteKey;
    const routeParams = new URLSearchParams((location.hash || "").replace(/^#/, ""));
    if (!routeParams.has("id") && !routeParams.has("blog_id") && !routeParams.has("post")) {
      markArchiveReadingContentLoaded(listRouteKey);
    }
  } catch (e) {
    if (e.name !== "AbortError" && version === blogPageVersion && curMode === "blog") {
      $("emptyHint").textContent = "加载错误: " + e.message;
      $("emptyHint").hidden = false;
    }
  } finally {
    if (version === blogPageVersion) setPageLoading(false);
  }
}

function renderBlogPagination(curPage, total) {
  const container = $("blogPagination");
  if (total <= 1) return;
  container.style.display = "flex";
  
  let html = '';
  
  if (curPage > 1) {
    html += '<button class="bp-btn" onclick="loadBlogPage(' + (curPage - 1) + ')">‹</button>';
  } else {
    html += '<button class="bp-btn" disabled>‹</button>';
  }
  
  const pages = [];
  if (total <= 7) {
    for (let i = 1; i <= total; i++) pages.push(i);
  } else {
    if (curPage <= 4) {
      pages.push(1, 2, 3, 4, 5, '...', total);
    } else if (curPage >= total - 3) {
      pages.push(1, '...', total - 4, total - 3, total - 2, total - 1, total);
    } else {
      pages.push(1, '...', curPage - 1, curPage, curPage + 1, '...', total);
    }
  }
  
  for (const p of pages) {
    if (p === '...') {
      html += '<span class="bp-ellipsis">...</span>';
    } else {
      if (p === curPage) {
        html += '<button class="bp-btn active">' + p + '</button>';
      } else {
        html += '<button class="bp-btn" onclick="loadBlogPage(' + p + ')">' + p + '</button>';
      }
    }
  }
  
  if (curPage < total) {
    html += '<button class="bp-btn" onclick="loadBlogPage(' + (curPage + 1) + ')">›</button>';
  } else {
    html += '<button class="bp-btn" disabled>›</button>';
  }
  
  container.innerHTML = html;
}

function _getBlogThumbUrl(url) {
  if (!url) return "";
  if (url.startsWith("/api/archive/blog_media/") || url.startsWith("/api/archive/media/")) {
    return url + (url.includes("?") ? "&thumb=1" : "?thumb=1");
  }
  return url;
}

function renderBlogHero(post) {
  const hero = $("blogHero");
  hero.style.display = "block";
  hero.dataset.date = (post.date || "").substring(0, 10);
  const dateStr = (post.date || "").substring(0, 16);

  // 列表接口只返回摘要和封面；正文在打开详情时按需加载。
  let bodyHtml = post.body_html || "";
  let coverUrl = post.cover || _getCoverUrl(bodyHtml);
  let coverThumbUrl = _getBlogThumbUrl(coverUrl);
  const excerptText = post.excerpt || bodyHtml.replace(/<[^>]+>/g, "");

  let coverHtml = '';
  if (coverUrl) {
    coverHtml = '<div class="bh-cover" style="background-image: url(\'' + esc(coverThumbUrl) + '\')"><img src="' + esc(coverThumbUrl) + '" data-full-src="' + esc(coverUrl) + '" data-orig-src="' + esc(post.cover_original || "") + '" loading="lazy" decoding="async" alt=""></div>';
  } else {
    // 无封面链接：保留原有无封面样式（📝 占位）
    coverHtml = '<div class="bh-cover no-pic" style="font-size:48px; color:var(--muted)">📝</div>';
  }

  hero.innerHTML =
    coverHtml +
    '<div class="bh-info">' +
      '<div class="bh-meta"><span class="bh-author">' + esc(post.author) + '</span><span class="bh-date">' + esc(dateStr) + '</span></div>' +
      '<h2 class="bh-title">' + highlightQuery(post.title || '无题', searchQuery) + '</h2>' +
      '<div class="bh-excerpt">' + esc(excerptText.substring(0, 150)) + (excerptText.length > 150 ? '...' : '') + '</div>' +
    '</div>';

  // 封面图加载失败：先回退到本地原图，若仍失败回退到官方远程，最后降级为 📝 占位
  const heroCoverImg = hero.querySelector('.bh-cover img');
  if (heroCoverImg) {
    heroCoverImg.addEventListener('error', () => {
      const fullSrc = heroCoverImg.dataset.fullSrc;
      if (fullSrc && heroCoverImg.src !== fullSrc && heroCoverImg.dataset.triedFull !== "1") {
        heroCoverImg.dataset.triedFull = "1";
        heroCoverImg.src = fullSrc;
        const coverBox = hero.querySelector('.bh-cover');
        if (coverBox) coverBox.style.backgroundImage = 'url(\'' + esc(fullSrc) + '\')';
        return;
      }
      if (post.cover_original && heroCoverImg.dataset.fallback !== "1") {
        heroCoverImg.dataset.fallback = "1";
        heroCoverImg.src = post.cover_original;
        const coverBox = hero.querySelector('.bh-cover');
        if (coverBox) coverBox.style.backgroundImage = 'url(\'' + esc(post.cover_original) + '\')';
        return;
      }
      const cover = heroCoverImg.parentElement;
      if (cover) {
        cover.outerHTML = '<div class="bh-cover no-pic" style="font-size:48px; color:var(--muted)">📝</div>';
      }
    });
  }

  hero.onclick = function(e) {
    if (e.target.tagName === 'A') return;
    openBlogReaderById(post.id);
  };
}

function renderBlogMiniCard(post, container) {
  const grid = container || $("blogCards");
  const dateStr = (post.date || "").substring(0, 16);

  const coverUrl = post.cover || _getCoverUrl(post.body_html || "");
  const coverThumbUrl = _getBlogThumbUrl(coverUrl);

  const card = document.createElement("div");
  card.className = "bmc-card blog-card-mini";
  card.dataset.date = (post.date || "").substring(0, 10);

  let html = '';
  if (coverUrl) {
    html += '<div class="bc-cover"><img src="' + esc(coverThumbUrl) + '" data-full-src="' + esc(coverUrl) + '" data-orig-src="' + esc(post.cover_original || "") + '" alt="" loading="lazy"></div>';
  } else {
    // 无封面链接：保留原有无封面样式（📝 占位）
    html += '<div class="bc-cover no-pic">📝</div>';
  }

  let excerpt = "";
  if (searchQuery) {
    const fullText = post.excerpt || "";
    const lowerText = fullText.toLowerCase();
    const terms = searchQuery.split(/\s+/).filter(Boolean);
    const hasMatch = terms.some(t => lowerText.includes(t.toLowerCase()));
    if (hasMatch) {
      excerpt = '<div class="bc-excerpt">' + highlightQuery(fullText, searchQuery) + '</div>';
    } else {
      excerpt = '<div class="bc-excerpt"><span style="color:var(--muted)">原文/译文包含关键词</span></div>';
    }
  }

  html += '<div class="bc-info">' +
            '<div class="bc-meta">' + esc(post.author) + ' · ' + esc(dateStr) + '</div>' +
            '<div class="bc-title">' + highlightQuery(post.title || '无题', searchQuery) + '</div>' +
            excerpt +
          '</div>';
    
  card.innerHTML = html;

  // 缩略图加载失败：先回退到本地原图，若仍失败回退到官方远程，最后降级为 📝 占位
  const coverImg = card.querySelector('.bc-cover img');
  if (coverImg) {
    coverImg.addEventListener('error', () => {
      const fullSrc = coverImg.dataset.fullSrc;
      if (fullSrc && coverImg.src !== fullSrc && coverImg.dataset.triedFull !== "1") {
        coverImg.dataset.triedFull = "1";
        coverImg.src = fullSrc;
        return;
      }
      if (post.cover_original && coverImg.dataset.fallback !== "1") {
        coverImg.dataset.fallback = "1";
        coverImg.src = post.cover_original;
        return;
      }
      const cover = coverImg.parentElement;
      if (cover) {
        cover.outerHTML = '<div class="bc-cover no-pic">📝</div>';
      }
    });
  }

  card.onclick = function(e) {
    if (e.target.tagName === 'A') return;
    openBlogReaderById(post.id);
  };

  grid.appendChild(card);
}

let currentBlogReaderPost = null;
let blogReaderReturnHash = null;
let currentTransMode = "ja-zh";
let blogReaderSavedScroll = 0;
let blogReaderSavedScrollReady = false;
let blogListLoadedRouteKey = "";
let blogCardDownloadAbort = null;

function resetBlogCardDownloadButton() {
  const button = $("brDownloadCard");
  if (!button) return;
  button.disabled = false;
  button.innerHTML = '<span class="btn-icon">⬇️</span><span>下载卡片</span>';
}

function updateBlogCardDownloadVisibility(canDownload) {
  const button = $("brDownloadCard");
  if (button) button.hidden = !canDownload;
}

function restoreWindowScroll(pos) {
  if (typeof pos === "number" && pos > 0) {
    window.scrollTo({ top: pos, behavior: "instant" });
    requestAnimationFrame(() => {
      window.scrollTo({ top: pos, behavior: "instant" });
      setTimeout(() => {
        const cur = window.scrollY || document.documentElement.scrollTop || 0;
        if (Math.abs(cur - pos) > 10) {
          window.scrollTo({ top: pos, behavior: "instant" });
        }
      }, 50);
    });
  }
}

function restoreWindowScroll(pos) {
  if (typeof pos !== "number" || !Number.isFinite(pos) || pos < 0) return;
  const scrollToPosition = () => {
    try { window.scrollTo(0, pos); } catch (_) {}
  };
  scrollToPosition();
  const nextFrame = window.requestAnimationFrame || ((callback) => setTimeout(callback, 16));
  nextFrame(() => {
    scrollToPosition();
    setTimeout(() => {
      const current = window.scrollY || document.documentElement.scrollTop || document.body.scrollTop || 0;
      if (Math.abs(current - pos) > 10) scrollToPosition();
    }, 50);
  });
}

function archiveReadingRouteKey() {
  const rawHash = (location.hash || "").replace(/^#/, "");
  const params = new URLSearchParams(rawHash);
  const blogId = params.get("id") || params.get("blog_id") || params.get("post");
  if (params.has("blog") || rawHash === "blog" || blogId) {
    if (blogId) return "";
    const group = params.get("blog") || (curMode === "blog" ? curBlogGroup : "") || "nogizaka";
    const author = params.has("author")
      ? (params.get("author") || "")
      : (curMode === "blog" && group === curBlogGroup ? curBlogAuthor : "");
    const date = params.get("date") || (curMode === "blog" ? curBlogDate : "");
    const query = params.has("q") ? normalizedQuery(params.get("q")) : (curMode === "blog" ? searchQuery : "");
    const routePage = Math.max(1, parseInt(params.get("page"), 10) || (curMode === "blog" ? page : 1));
    return "blog:" + buildBlogHash({ group, author, date, query, pageNum: routePage });
  }

  if (params.has("member") || params.has("y") || params.has("m") || params.has("msg_id") || params.has("msg") || rawHash === "msg") {
    const member = params.get("member") || (curMode === "msg" ? curMember : "");
    if (!member) return "";
    const year = parseInt(params.get("y") || params.get("year"), 10) ||
      (curMode === "msg" && curMember === member && curYM ? curYM.year : 0);
    const month = parseInt(params.get("m") || params.get("month"), 10) ||
      (curMode === "msg" && curMember === member && curYM ? curYM.month : 0);
    return "msg:" + JSON.stringify([
      member, year, month, params.get("t") || "", params.get("fav") === "1",
      params.get("order") || params.get("o") || MESSAGE_ORDER_DEFAULT,
      normalizedQuery(params.get("q")),
    ]);
  }
  return "";
}

function archiveReadingScrollEntries() {
  const storageKey = archiveReadingScrollStorageKey();
  if (!storageKey) return {};
  const raw = archiveStorageGet("sessionStorage", storageKey);
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || parsed.version !== 1 || !parsed.entries || typeof parsed.entries !== "object") return {};
    const now = Date.now();
    const entries = {};
    Object.keys(parsed.entries).forEach((key) => {
      const entry = parsed.entries[key];
      if (entry && Number.isFinite(entry.y) && entry.y >= 0 && Number.isFinite(entry.ts) &&
          now - entry.ts <= ARCHIVE_READING_SCROLL_MAX_AGE_MS) entries[key] = entry;
    });
    return entries;
  } catch (_) { return {}; }
}

function saveCompletedArchiveReadingScroll() {
  if (!activeReadingRouteKey || !activeReadingRouteLoaded || !archiveCacheIdentity) return;
  const y = Number(window.scrollY || document.documentElement.scrollTop || document.body.scrollTop || 0);
  if (!Number.isFinite(y) || y < 0) return;
  const memoryKey = archiveCacheIdentity.key + "\u001f" + activeReadingRouteKey;
  const entry = { y, ts: Date.now() };
  readingScrollMemory.set(memoryKey, entry);
  const entries = archiveReadingScrollEntries();
  entries[activeReadingRouteKey] = entry;
  const ordered = Object.entries(entries).sort((a, b) => b[1].ts - a[1].ts).slice(0, ARCHIVE_READING_SCROLL_MAX_ENTRIES);
  const boundedEntries = {};
  ordered.forEach(([routeKey, value]) => { boundedEntries[routeKey] = value; });
  archiveStorageSet("sessionStorage", archiveReadingScrollStorageKey(), JSON.stringify({
    version: 1, entries: boundedEntries,
  }));
}

function beginArchiveReadingRouteLoad() {
  saveCompletedArchiveReadingScroll();
  if (readingScrollSaveTimer !== null) {
    clearTimeout(readingScrollSaveTimer);
    readingScrollSaveTimer = null;
  }
  activeReadingRouteKey = "";
  activeReadingRouteLoaded = false;
  blogReaderSavedScrollReady = false;
}

function scheduleArchiveReadingScrollSave() {
  if (!activeReadingRouteKey || !activeReadingRouteLoaded || readingScrollSaveTimer !== null) return;
  readingScrollSaveTimer = setTimeout(() => {
    readingScrollSaveTimer = null;
    saveCompletedArchiveReadingScroll();
  }, 180);
}

function markArchiveReadingContentLoaded(routeKey = archiveReadingRouteKey(), { restore = true } = {}) {
  if (!routeKey) return;
  activeReadingRouteKey = routeKey;
  activeReadingRouteLoaded = true;
  if (!archiveCacheIdentity || !restore) return;
  const memoryKey = archiveCacheIdentity.key + "\u001f" + routeKey;
  const memoryEntry = readingScrollMemory.get(memoryKey);
  const entry = memoryEntry || archiveReadingScrollEntries()[routeKey];
  if (entry && Number.isFinite(entry.y) && entry.y >= 0 && Date.now() - entry.ts <= ARCHIVE_READING_SCROLL_MAX_AGE_MS) {
    restoreWindowScroll(entry.y);
  } else if (entry) {
    readingScrollMemory.delete(memoryKey);
  }
}

function getStructuredBlocks(post) {
  if (!post) return null;
  const raw = post.content_json;
  if (!raw || raw === "[]") return null;
  try {
    const blocks = JSON.parse(raw);
    return (Array.isArray(blocks) && blocks.length) ? blocks : null;
  } catch (e) {
    return null;
  }
}

function hasTranslation(post) {
  return getStructuredBlocks(post) !== null;
}

let isFuriganaActive = archiveStorageGet("localStorage", "archive_furigana") === "true";

function renderBlocks(blocks, mode) {
  const parts = [];
  for (const b of blocks) {
    if (b.type === "img") {
      parts.push('<img src="' + esc(b.src || "") + '" referrerpolicy="no-referrer" loading="lazy">');
      continue;
    }
    let jp = b.jp || "";
    if (jp.includes("<ruby>")) {
      jp = sanitizeHtml(jp).replace(/\n/g, "<br>");
    } else {
      jp = esc(jp).replace(/\n/g, "<br>");
    }
    const zh = (b.zh || "").trim();
    const zhHtml = esc(zh).replace(/\n/g, "<br>");
    if (mode === "zh-only") {
      // 中文：有译文显示译文，无译文降级显示原文（严禁丢弃该段）
      parts.push(zh ? '<span>' + zhHtml + '</span>' : '<em>' + jp + '</em>');
    } else {
      // 日中对照：日文斜体 + 中文常规体（zh 空则仅日文）
      parts.push(zh ? '<em>' + jp + '</em><br><span>' + zhHtml + '</span>' : '<em>' + jp + '</em>');
    }
  }
  return parts.join("<br><br>");
}

function updateTranslateButtonUI(post) {
  const transBtn = $("brTranslate");
  if (!transBtn || !post) return;

  const canTranslate = !!(window._isArchiveAdmin || window._canTranslateBlog);
  let quotaHint = "";
  if (window._translationQuota && !window._isArchiveAdmin) {
    const q = window._translationQuota;
    quotaHint = "（今日剩余 " + q.remaining + "/" + q.daily_limit + " 次）";
  }

  // 统一通过 data-status 状态属性与 hidden 控制显隐，移除内联 style.display
  transBtn.style.display = "";

  if (!canTranslate) {
    if (hasTranslation(post)) {
      transBtn.dataset.status = "hidden";
      transBtn.hidden = true;
      transBtn.disabled = true;
    } else {
      transBtn.dataset.status = "no-perm";
      transBtn.hidden = false;
      transBtn.disabled = true;
      transBtn.innerHTML = '<span class="btn-icon">🔒</span><span>需翻译权限</span>';
      transBtn.title = "暂无译文，发起翻译需要管理员授予博客翻译权限";
      transBtn.classList.remove("primary");
    }
    return;
  }

  transBtn.hidden = false;
  transBtn.classList.add("primary");

  if (hasTranslation(post) && post.translation_status !== "partial") {
    transBtn.dataset.status = "completed";
    transBtn.disabled = true;
    transBtn.innerHTML = '<span class="btn-icon">✓</span><span>已翻译</span>';
    transBtn.title = "该博客已包含完整译文";
  } else if (hasTranslation(post)) {
    transBtn.dataset.status = "partial";
    transBtn.disabled = false;
    transBtn.innerHTML = '<span class="btn-icon">↻</span><span>补齐翻译</span>';
    transBtn.title = "补齐未翻译段落" + quotaHint;
  } else {
    transBtn.dataset.status = "untranslated";
    transBtn.disabled = false;
    transBtn.innerHTML = '<span class="btn-icon">🌐</span><span>翻译为中文</span>';
    transBtn.title = "触发智能模型翻译" + quotaHint;
  }
}

function updateModeSelectorUI() {
  const selector = $("brModeSelector");
  const delBtn = $("brDeleteTranslate");
  const hasTrans = hasTranslation(currentBlogReaderPost);
  
  if (selector) {
    if (hasTrans) {
      selector.style.display = "";
      const btns = selector.querySelectorAll(".brm-btn");
      btns.forEach(btn => {
        btn.classList.toggle("active", btn.dataset.mode === currentTransMode);
      });
    } else {
      selector.style.display = "none";
    }
  }

  if (delBtn) {
    if (window._isArchiveAdmin && hasTrans) {
      delBtn.style.display = "";
    } else {
      delBtn.style.display = "none";
    }
  }
  updateFuriganaUI();
  updateTranslateButtonUI(currentBlogReaderPost);
}

function updateFuriganaUI() {
  const btn = $("brFuriganaBtn");
  if (!btn) return;
  btn.classList.toggle("active", isFuriganaActive);
  btn.innerHTML = `<span class="btn-icon" style="font-weight:750; font-size:13.5px;">ふ</span><span>${isFuriganaActive ? "已注音" : "注音"}</span>`;
}

async function ensureFuriganaLoaded(post) {
  if (!post || post._furigana_html || post._loading_furigana) return;
  post._loading_furigana = true;
  const btn = $("brFuriganaBtn");
  if (btn && isFuriganaActive) {
    btn.innerHTML = '<span class="btn-icon">⏳</span><span>注音中…</span>';
  }
  try {
    const res = await api("/api/archive/blogs/furigana", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id: post.id,
        html: post.body_html,
        title: post.title,
      }),
    });
    if (res && res.ok) {
      post._furigana_html = res.furigana_html;
      post._furigana_title = res.title;
      if (res.furigana_content_json) {
        try {
          post._furigana_blocks = JSON.parse(res.furigana_content_json);
        } catch (e) {}
      }
      if (currentBlogReaderPost && currentBlogReaderPost.id === post.id) {
        renderCurrentBlogContent();
      }
    }
  } catch (e) {
    console.warn("Furigana loading failed:", e);
  } finally {
    post._loading_furigana = false;
    updateFuriganaUI();
  }
}

async function toggleFurigana() {
  if (!currentBlogReaderPost) return;
  isFuriganaActive = !isFuriganaActive;
  archiveStorageSet("localStorage", "archive_furigana", isFuriganaActive ? "true" : "false");
  updateFuriganaUI();
  
  if (isFuriganaActive && !currentBlogReaderPost._furigana_html) {
    await ensureFuriganaLoaded(currentBlogReaderPost);
  } else {
    renderCurrentBlogContent();
  }
}

function renderCurrentBlogContent() {
  if (!currentBlogReaderPost) return;
  const blocks = (isFuriganaActive && currentBlogReaderPost._furigana_blocks)
    ? currentBlogReaderPost._furigana_blocks
    : getStructuredBlocks(currentBlogReaderPost);
  const images = JSON.parse(currentBlogReaderPost.images_json || "[]");
  const paths = JSON.parse(currentBlogReaderPost.image_paths_json || "[]");

  let bodyHtml = "";
  if (blocks && currentTransMode !== "ja-only") {
    // 中文 / 日中对照：从解耦的结构化数据渲染（日中对照按 jp/zh 插值）
    bodyHtml = _replaceImgUrls(renderBlocks(blocks, currentTransMode), images, paths);
  } else {
    // 日文（或暂无结构化译文）：直接渲染原始日文 body_html，经过 DOM 净化确保安全
    const rawJa = (isFuriganaActive && currentBlogReaderPost._furigana_html)
      ? currentBlogReaderPost._furigana_html
      : (currentBlogReaderPost.body_html || "");
    bodyHtml = sanitizeHtml(_replaceImgUrls(rawJa, images, paths));
  }

  // 翻译模型标记：仅在「日中对照/中文」视图且存在译文时展示，右对齐次级灰字
  const modelName = currentBlogReaderPost.translation_model || "";
  const showModel = blocks && currentTransMode !== "ja-only" && modelName;
  const modelTag = showModel
    ? '<div class="br-model-tag">翻译模型：' + esc(modelName) + '</div>'
    : '';

  const displayTitle = (isFuriganaActive && currentBlogReaderPost._furigana_title)
    ? sanitizeHtml(currentBlogReaderPost._furigana_title)
    : esc(currentBlogReaderPost.title || "无题");

  $("brContent").innerHTML =
    '<div class="br-meta">' +
      '<div><span class="br-author">' + esc(currentBlogReaderPost.author) + '</span><span style="margin-left:12px">' + esc((currentBlogReaderPost.date || "").substring(0, 16)) + '</span></div>' +
      '<a class="br-link" href="' + esc(safeHref(currentBlogReaderPost.url)) + '" target="_blank" rel="noopener noreferrer">阅读原文 ↗</a>' +
    '</div>' +
    modelTag +
    '<h1 style="margin-top:0; font-size:24px;">' + displayTitle + '</h1>' +
    bodyHtml;

  // 博客正文图片保持正文阅读语义，仅处理加载失败自动重试与兜底
  const brImgs = $("brContent").querySelectorAll("img");
  brImgs.forEach((img) => {
    img.onerror = () => handleImgError(img);
    if (img.complete && img.naturalWidth === 0) {
      handleImgError(img);
    }
  });

  updateModeSelectorUI();
  if (searchQuery && $("blogReader") && $("blogReader").style.display !== "none") {
    highlightBlogReaderSearch(false);
  }
}

function highlightBlogReaderSearch(scrollIntoView = true) {

  if (!searchQuery) return;

  const contentDiv = $("brContent");

  if (!contentDiv) return;

  const terms = searchQuery.split(/\s+/).map(t => t.trim()).filter(Boolean);

  if (!terms.length) return;

  const re = new RegExp("(" + terms.map(escRegex).join("|") + ")", "gi");

  const walker = document.createTreeWalker(contentDiv, NodeFilter.SHOW_TEXT, {

    acceptNode: (n) => {

      if (!n.nodeValue || !n.nodeValue.trim()) return NodeFilter.FILTER_REJECT;

      const parent = n.parentNode;

      if (parent && (parent.nodeName === "SCRIPT" || parent.nodeName === "STYLE" || parent.classList?.contains("br-search-target"))) {

        return NodeFilter.FILTER_REJECT;

      }

      return NodeFilter.FILTER_ACCEPT;

    }

  }, false);



  const textNodes = [];

  let curr;

  while ((curr = walker.nextNode())) {

    re.lastIndex = 0;

    if (re.test(curr.nodeValue)) {

      textNodes.push(curr);

    }

  }



  let firstMark = null;

  textNodes.forEach(node => {

    const parent = node.parentNode;

    if (!parent) return;

    const parts = node.nodeValue.split(re);

    if (parts.length <= 1) return;

    const frag = document.createDocumentFragment();

    parts.forEach(part => {

      if (!part) return;

      re.lastIndex = 0;

      if (re.test(part)) {

        const mark = document.createElement("mark");

        mark.className = "br-search-target";

        mark.style.background = "var(--accent-soft)";

        mark.style.color = "var(--accent)";

        mark.textContent = part;

        frag.appendChild(mark);

        if (!firstMark) firstMark = mark;

      } else {

        frag.appendChild(document.createTextNode(part));

      }

    });

    parent.replaceChild(frag, node);

  });



  if (scrollIntoView && firstMark) {

    setTimeout(() => {

      const reader = $("blogReader");

      if (reader && firstMark) {

        const topPos = firstMark.getBoundingClientRect().top + reader.scrollTop - (window.innerHeight / 2);

        reader.scrollTo({ top: Math.max(0, topPos), behavior: "smooth" });

      }

    }, 100);

  }

}



function openBlogReader(post, bodyHtml, returnHash) {
  if (blogCardDownloadAbort) blogCardDownloadAbort.abort();
  resetBlogCardDownloadButton();
  const readerWasHidden = $("blogReader").style.display === "none";
  if (readerWasHidden) {
    saveCompletedArchiveReadingScroll();
    const routeKey = archiveReadingRouteKey();
    blogReaderSavedScrollReady = Boolean(routeKey && routeKey === blogListLoadedRouteKey);
    blogReaderSavedScroll = blogReaderSavedScrollReady
      ? (window.scrollY || document.documentElement.scrollTop || document.body.scrollTop || 0)
      : 0;
  }
  if (returnHash !== undefined) {
    blogReaderReturnHash = returnHash || "";
  } else if (readerWasHidden) {
    // 记录打开来源：首页博客卡片应回到首页，列表卡片应回到原筛选/分页。
    blogReaderReturnHash = location.hash ? location.hash.slice(1) : "";
  }
  currentBlogReaderPost = post;
  // 进入博客时，若已有译文则默认选中「日中对照」
  if (hasTranslation(post)) {
    currentTransMode = "ja-zh";
  }
  $("brTitle").textContent = post.title || "无题";
  const authorBadge = $("brAuthorBadge");
  if (authorBadge) {
    const gKey = post.group_key || curBlogGroup || "nogizaka";
    const gIcon = gKey === "sakurazaka" ? "🌸" : gKey === "hinatazaka" ? "🩵" : "💜";
    const gClass = gKey === "sakurazaka" ? "sakura" : gKey === "hinatazaka" ? "hinata" : "nogi";
    authorBadge.className = "portal-pill-brand " + gClass;
    authorBadge.textContent = gIcon + " " + (post.author || "成员博客");
    authorBadge.style.display = "";
  }
  
  updateTranslateButtonUI(post);

  renderCurrentBlogContent();
  if (isFuriganaActive && !post._furigana_html) {
    ensureFuriganaLoaded(post);
  }
  $("blogReader").style.display = "";
  $("blogReader").scrollTop = 0;
  
  document.documentElement.classList.add("modal-open");
  document.body.classList.add("modal-open");
  document.body.style.overflow = "hidden";
  if (typeof handleBackTopScroll === "function") handleBackTopScroll();

  // 同步 URL Hash 路由，便于直接分享定位单篇博客
  const p = new URLSearchParams();
  p.set("blog", post.group_key || curBlogGroup || "nogizaka");
  if (post.author) p.set("author", post.author);
  p.set("id", post.id);
  writeArchiveHash(p.toString());

  if (searchQuery) {
    setTimeout(() => {
      highlightBlogReaderSearch(true);
    }, 100);
  }
}

function closeBlogReader() {
  if (blogCardDownloadAbort) blogCardDownloadAbort.abort();
  resetBlogCardDownloadButton();
  const savedScroll = blogReaderSavedScroll;
  const restoreSavedScroll = blogReaderSavedScrollReady ? savedScroll : null;
  $("blogReader").style.display = "none";
  document.documentElement.classList.remove("modal-open");
  document.body.classList.remove("modal-open");
  document.body.style.overflow = "";
  $("brContent").innerHTML = "";
  currentBlogReaderPost = null;
  if (typeof handleBackTopScroll === "function") handleBackTopScroll();

  if (restoreSavedScroll !== null) restoreWindowScroll(savedScroll);

  // 恢复打开前的路由：首页卡片关闭后必须回到首页，而不是博客列表。
  const returnHash = blogReaderReturnHash !== null
    ? blogReaderReturnHash
    : buildBlogHash({ pageNum: page });
  blogReaderReturnHash = null;
  blogReaderSavedScrollReady = false;
  writeArchiveHash(returnHash);
  // writeArchiveHash 会抑制同一轮 hashchange；主动分发一次，确保视觉状态与 URL 一致。
  setTimeout(() => handleRoute(false, restoreSavedScroll), 0);
}

const brCloseBtn = $("brClose");
if (brCloseBtn) {
  brCloseBtn.addEventListener("click", closeBlogReader);
}

const brShareBtn = $("brShare");
if (brShareBtn) {
  brShareBtn.addEventListener("click", () => {
    if (!currentBlogReaderPost) return;
    const p = new URLSearchParams();
    p.set("blog", currentBlogReaderPost.group_key || curBlogGroup || "nogizaka");
    if (currentBlogReaderPost.author) p.set("author", currentBlogReaderPost.author);
    p.set("id", currentBlogReaderPost.id);
    const url = location.origin + location.pathname + "#" + p.toString();
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(() => {
        showToast("已复制博客分享链接！", "success");
      }).catch(() => {
        customPrompt({ title: "博客分享链接", message: "请复制下方链接直接分享：", defaultValue: url, confirmText: "完成", icon: "🔗" });
      });
    } else {
      customPrompt({ title: "博客分享链接", message: "请复制下方链接直接分享：", defaultValue: url, confirmText: "完成", icon: "🔗" });
    }
  });
}

const brDownloadCardBtn = $("brDownloadCard");
if (brDownloadCardBtn) {
  brDownloadCardBtn.addEventListener("click", async () => {
    if (!currentBlogReaderPost || brDownloadCardBtn.disabled) return;
    const blogId = currentBlogReaderPost.id;
    const mode = hasTranslation(currentBlogReaderPost) ? currentTransMode : "ja-only";
    const controller = new AbortController();
    blogCardDownloadAbort = controller;
    brDownloadCardBtn.disabled = true;
    brDownloadCardBtn.innerHTML = '<span class="btn-icon">⏳</span><span>生成中…</span>';
    try {
      const request = await api("/api/archive/blogs/card", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: blogId, mode }),
        signal: controller.signal,
      });
      const jobId = request.job_id;
      let state = request;
      for (let attempt = 0; state.status !== "ready" && attempt < 75; attempt++) {
        if (controller.signal.aborted) return;
        if (state.status === "failed") throw new Error(state.error || "生成失败");
        await new Promise(resolve => setTimeout(resolve, 1200));
        if (controller.signal.aborted) return;
        state = await api("/api/archive/blogs/card_status?job_id=" + encodeURIComponent(jobId), {
          signal: controller.signal,
        });
      }
      if (state.status !== "ready") throw new Error("生成超时，请稍后重试");
      const downloadPath = "/api/archive/blogs/card_file?job_id=" + encodeURIComponent(jobId);
      let response = await fetch(downloadPath, {
        cache: "no-store", signal: controller.signal,
      });
      if (response.status === 401 && await silentRefreshToken()) {
        response = await fetch(downloadPath, { cache: "no-store", signal: controller.signal });
      }
      if (!response.ok || !(response.headers.get("Content-Type") || "").includes("image/jpeg")) {
        throw new Error("卡片下载失败，请重试");
      }
      const blob = await response.blob();
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "blog-card-" + blogId + ".jpg";
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      showToast("博客卡片已下载（一张长图）", "success");
    } catch (error) {
      if (!controller.signal.aborted) showToast(error.message || "卡片生成失败，请重试", "error");
    } finally {
      if (blogCardDownloadAbort === controller) {
        blogCardDownloadAbort = null;
        resetBlogCardDownloadButton();
      }
    }
  });
}

const brFuriganaBtn = $("brFuriganaBtn");
if (brFuriganaBtn) {
  brFuriganaBtn.addEventListener("click", toggleFurigana);
}

// 绑定全局 Esc 键退出博客阅读器
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("blogReader") && $("blogReader").style.display !== "none") {
    const lb = $("lightbox");
    if (!lb || lb.getAttribute("aria-hidden") === "true") {
      closeBlogReader();
    }
  }
});

const brModeSelector = $("brModeSelector");
if (brModeSelector) {
  brModeSelector.addEventListener("click", (e) => {
    const btn = e.target.closest(".brm-btn");
    if (!btn || !btn.dataset.mode) return;
    currentTransMode = btn.dataset.mode;
    renderCurrentBlogContent();
  });
}

function customConfirm({ title = "确认操作", message = "确定继续吗？", confirmText = "确认删除", icon = "🗑️" } = {}) {
  return new Promise((resolve) => {
    const modal = $("customConfirmModal");
    if (!modal) {
      resolve(confirm(message));
      return;
    }
    $("cmTitle").textContent = title;
    $("cmMessage").textContent = message;
    $("cmConfirm").textContent = confirmText;
    modal.querySelector(".cm-icon").textContent = icon;
    const opener = document.activeElement;

    modal.style.display = "flex";

    const onConfirm = () => {
      cleanup();
      resolve(true);
    };
    const onCancel = () => {
      cleanup();
      resolve(false);
    };
    const onKeydown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCancel();
      }
    };
    const cleanup = () => {
      modal.style.display = "none";
      $("cmConfirm").removeEventListener("click", onConfirm);
      $("cmCancel").removeEventListener("click", onCancel);
      document.removeEventListener("keydown", onKeydown);
      if (opener && opener !== document.body && document.contains(opener)) opener.focus();
    };

    $("cmConfirm").addEventListener("click", onConfirm);
    $("cmCancel").addEventListener("click", onCancel);
    document.addEventListener("keydown", onKeydown);
    setTimeout(() => $("cmConfirm")?.focus(), 0);
  });
}

function showToast(msg, type = "info") {
  let container = $("toastContainer");
  if (!container) {
    container = document.createElement("div");
    container.id = "toastContainer";
    container.className = "toast-container";
    document.body.appendChild(container);
  }
  const normType = (type === "ok" || type === "success") ? "success" : (type === "error" ? "error" : "info");
  let icon = normType === "success" ? "✅" : (normType === "error" ? "❌" : "");
  if (!icon) {
    const hasEmoji = /^\p{Emoji}/u.test(String(msg).trim());
    if (!hasEmoji) {
      icon = "ℹ️";
    }
  }
  const toast = document.createElement("div");
  toast.className = `custom-toast ${normType}`;
  toast.innerHTML = (icon ? `<span>${icon}</span>` : '') + `<span>${esc(msg)}</span>`;
  container.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transform = "translateY(-10px)";
    setTimeout(() => toast.remove(), 300);
  }, 2500);
}

function legacyCopyText(text) {
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.top = "0";
  textarea.style.left = "-9999px";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);

  const selection = document.getSelection ? document.getSelection() : null;
  const ranges = [];
  if (selection) {
    for (let i = 0; i < selection.rangeCount; i += 1) {
      ranges.push(selection.getRangeAt(i));
    }
    selection.removeAllRanges();
  }

  textarea.focus({ preventScroll: true });
  textarea.select();
  textarea.setSelectionRange(0, textarea.value.length);

  let copied = false;
  try {
    copied = typeof document.execCommand === "function" && document.execCommand("copy");
  } catch (_) {
    copied = false;
  } finally {
    textarea.remove();
    if (selection) {
      selection.removeAllRanges();
      ranges.forEach((range) => selection.addRange(range));
    }
  }
  return copied;
}

async function copyTextToClipboard(text) {
  if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (_) {
      // Permission-denied or unavailable Clipboard API: try the user-gesture fallback below.
    }
  }
  return legacyCopyText(text);
}

const brDeleteTranslateBtn = $("brDeleteTranslate");
if (brDeleteTranslateBtn) {
  brDeleteTranslateBtn.addEventListener("click", async () => {
    if (!currentBlogReaderPost || !hasTranslation(currentBlogReaderPost)) return;

    const ok = await customConfirm({
      title: "清除翻译确认",
      message: "确认要删除该博客的 Gemini 翻译结果并恢复为原始状态吗？",
      confirmText: "确认删除",
      icon: "🗑️"
    });
    if (!ok) return;

    try {
      const res = await fetch("/api/archive/blogs/delete_translation", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: currentBlogReaderPost.id })
      });
      const data = await res.json();
      if (data.ok) {
        currentBlogReaderPost.translation = null;
        currentBlogReaderPost.content_json = null;
        const transBtn = $("brTranslate");
        if (transBtn) {
          transBtn.innerHTML = '<span class="btn-icon">🌐</span><span>翻译</span>';
          transBtn.disabled = false;
        }
        renderCurrentBlogContent();
        showToast("已成功删除翻译", "success");
      } else {
        showToast(data.msg || "删除失败", "error");
      }
    } catch(err) {
      showToast("网络异常: " + err, "error");
    }
  });
}

const brTranslateBtn = $("brTranslate");
if (brTranslateBtn) {
  brTranslateBtn.addEventListener("click", async () => {
    if (!currentBlogReaderPost || brTranslateBtn.disabled) return;
    
    const targetPost = currentBlogReaderPost;
    const reqBlogId = targetPost.id;
    
    if (!archiveStorageGet("localStorage", "blog_translate_notice_ack")) {
      archiveStorageSet("localStorage", "blog_translate_notice_ack", "1");
      showToast("翻译结果将保存到公共归档供所有读者查看", "info", 4500);
    }

    brTranslateBtn.dataset.status = "translating";
    brTranslateBtn.innerHTML = '<span class="btn-icon">⏳</span><span>正在翻译...</span>';
    brTranslateBtn.disabled = true;
    
    try {
      const res = await fetch("/api/archive/blogs/translate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: reqBlogId })
      });
      const data = await res.json();
      if (data.quota) {
        window._translationQuota = data.quota;
      }

      if (res.status === 409) {
        showToast(data.msg || "该博客正在翻译中，完成后刷新即可查看", "info", 4000);
        if (currentBlogReaderPost && currentBlogReaderPost.id === reqBlogId) {
          brTranslateBtn.dataset.status = "other-translating";
          brTranslateBtn.innerHTML = '<span class="btn-icon">⏳</span><span>他人翻译中</span>';
          brTranslateBtn.disabled = false;
        }
        return;
      }

      if (res.status === 429) {
        showToast(data.msg || "今日翻译配额已用完或已有进行中的翻译任务", "warning", 5000);
        if (currentBlogReaderPost && currentBlogReaderPost.id === reqBlogId) {
          brTranslateBtn.dataset.status = "retry";
          brTranslateBtn.innerHTML = '<span class="btn-icon">🌐</span><span>重试翻译</span>';
          brTranslateBtn.disabled = false;
        }
        return;
      }

      if (res.status === 403) {
        showToast(data.msg || (data.errors ? data.errors.join("；") : "无权执行此操作"), "error", 4000);
        probeCurrentAuth().then((me) => {
          if (me.user) {
            const caps = me.user.capabilities || [];
            window._canTranslateBlog = (me.user.role === "admin") || caps.includes("archive.blog.translate");
            if (!window._canTranslateBlog && !window._isArchiveAdmin) {
              brTranslateBtn.style.display = "none";
            }
          }
        });
        return;
      }

      if (data.ok && data.html) {
        targetPost.translation = data.html;
        if (data.content_json) targetPost.content_json = data.content_json;
        if (data.translation_model) targetPost.translation_model = data.translation_model;
        if (data.translation_status) targetPost.translation_status = data.translation_status;
        
        // 若当前仍在该博客阅读器界面，立即渲染并切换为日中对照
        if (currentBlogReaderPost && currentBlogReaderPost.id === reqBlogId && $("blogReader").style.display !== "none") {
          currentTransMode = "ja-zh";
          renderCurrentBlogContent();
          updateTranslateButtonUI(targetPost);
          if (data.translation_status === "partial" || data.translation_complete === false) {
            showToast("部分段落翻译成功，可再次点击补齐", "info");
          }
        }
      } else {
        const traceHint = data.request_id ? `（请求 ${data.request_id}）` : "";
        showToast((data.msg || "翻译服务暂未返回有效结果，请稍后重试") + traceHint, "error");
        if (currentBlogReaderPost && currentBlogReaderPost.id === reqBlogId) {
          brTranslateBtn.innerHTML = '<span class="btn-icon">🌐</span><span>重试翻译</span>';
          brTranslateBtn.disabled = false;
        }
      }
    } catch(err) {
      showToast("网络异常: " + err, "error");
      if (currentBlogReaderPost && currentBlogReaderPost.id === reqBlogId) {
        brTranslateBtn.innerHTML = '<span class="btn-icon">🌐</span><span>重试翻译</span>';
        brTranslateBtn.disabled = false;
      }
    }
  });
}

function _getCoverUrl(html) {
  if (!html) return "";
  const match = html.match(/<img[^>]+src=(?:"([^"]+)"|'([^']+)'|([^\s>]+))/i);
  if (match) return match[1] || match[2] || match[3] || "";
  return "";
}

function _replaceImgUrls(html, images, paths) {
  if (!html || !images || !images.length) return html || "";
  let result = html;
  for (let i = 0; i < images.length; i++) {
    const orig = images[i];
    if (!orig) continue;
    let localPath = (paths && paths[i]) ? paths[i] : "";
    if (localPath) {
      localPath = localPath.replace(/\\/g, '/');
    }
    const encodedPath = localPath ? localPath.split('/').map(encodeURIComponent).join('/') : "";
    const local = encodedPath ? "/api/archive/blog_media/" + encodedPath : orig;
    
    // 1. 若存在本地缓存路径，将完整的原图绝对 URL 替换为本地 API 路径
    if (local !== orig) {
      result = result.split(orig).join(local);
      try { result = result.split(esc(orig)).join(local); } catch(e) {}
    }

    // 2. 乃木坂/樱坂的原始 body_html 含相对路径（如 src="/files/46/..."），安全替换
    try {
      const u = new URL(orig, "https://dummy.com");
      const relPath = u.pathname + u.search;
      if (relPath && relPath !== orig && relPath !== '/') {
        const target = (local !== orig) ? local : orig;
        const origAttr = ' data-orig-src="' + esc(orig) + '"';
        // 使用正则限定在 src="..." 或 src='...' 中精准替换相对路径，避免匹配到已带有域名的完整 URL
        const safeRel = relPath.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const relRe = new RegExp('((?:src|href)=["\'])' + safeRel + '(["\'])', 'gi');
        result = result.replace(relRe, '$1' + target + '$2' + origAttr);
        const safeEscRel = esc(relPath).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const relEscRe = new RegExp('((?:src|href)=["\'])' + safeEscRel + '(["\'])', 'gi');
        result = result.replace(relEscRe, '$1' + target + '$2' + origAttr);
      }
    } catch(e) {}
  }
  return result;
}

// Removed old renderBlogBubble

async function loadMonths(preserveSelected = true) {
  if (!curMember) return [];
  const version = memberVersion;
  const cacheKey = `${curMember}:${curType}:${isFavFilter ? 1 : 0}`;

  if (memberMonthsCache.has(cacheKey)) {
    months = memberMonthsCache.get(cacheKey) || [];
    syncMessageMonthFooter();
    const sel = $("monthSelect");
    const prevVal = sel ? sel.value : "";
    if (sel) {
      sel.innerHTML = "";
      for (const m of months) {
        const opt = document.createElement("option");
        opt.value = m.year + "-" + m.month;
        opt.textContent = m.year + " 年 " + m.month + " 月（" + m.count + "）";
        sel.appendChild(opt);
      }
      if (preserveSelected && prevVal && months.some(m => (m.year + "-" + m.month) === prevVal)) {
        sel.value = prevVal;
      } else if (curYM && months.some(m => (m.year + "-" + m.month) === (curYM.year + "-" + curYM.month))) {
        sel.value = curYM.year + "-" + curYM.month;
      }
    }
    syncMessageMonthNavigation();
  }

  try {
    let mUrl = "/api/archive/months?member=" + encodeURIComponent(curMember);
    if (curType) mUrl += "&type=" + encodeURIComponent(curType);
    if (isFavFilter) mUrl += "&favorite=1";
    const data = await api(mUrl);
    if (version !== memberVersion) return [];
    months = data.ok ? data.months : [];
    memberMonthsCache.set(cacheKey, months);
    syncMessageMonthFooter();
    const sel = $("monthSelect");
    const prevVal = sel ? sel.value : "";
    if (sel) {
      sel.innerHTML = "";
      for (const m of months) {
        const opt = document.createElement("option");
        opt.value = m.year + "-" + m.month;
        opt.textContent = m.year + " 年 " + m.month + " 月（" + m.count + "）";
        sel.appendChild(opt);
      }
      if (preserveSelected && prevVal && months.some(m => (m.year + "-" + m.month) === prevVal)) {
        sel.value = prevVal;
      } else if (curYM && months.some(m => (m.year + "-" + m.month) === (curYM.year + "-" + curYM.month))) {
        sel.value = curYM.year + "-" + curYM.month;
      }
    }
    syncMessageMonthNavigation();
    return months;
  } catch (e) {
    if (e.name === "AbortError" || version !== memberVersion) return [];
    syncMessageMonthNavigation();
    return memberMonthsCache.get(cacheKey) || [];
  }
}

async function selectMember(name, keepHash) {
  beginArchiveReadingRouteLoad();
  const version = ++memberVersion;
  curMode = "msg";
  ++blogSelectionVersion;
  if (blogPageAbort) blogPageAbort.abort();
  _enterMemberMode();
  curMember = name;
  archiveStorageSet("localStorage", "archive_last_msg_member", name);
  curBlogGroup = "";     // 切换到成员模式，清空博客分组
  hideMessageMonthFooter();
  if (!members.length) {
    await ensureMembersLoaded(true);
  }
  syncChipHighlight();  // 同步 chip 高亮
  if (!keepHash) {
    searchQuery = "";
  }
  syncSearchInput();

  const cacheKey = `${name}:${curType}:${isFavFilter ? 1 : 0}`;
  const cachedMonths = memberMonthsCache.get(cacheKey);
  const wanted = keepHash ? readHashYM() : null;
  const initialPick = (wanted && cachedMonths ? cachedMonths.find((m) => m.year === wanted.year && m.month === wanted.month) : null) || wanted || (cachedMonths && cachedMonths.length ? cachedMonths[0] : null);

  loadCalendar();   // 后台拉全档按天计数（SQLite 极速原生聚合返回，不阻塞时间线）

  if (initialPick) {
    // 命中预判/缓存/URL Hash：并行发起月份列表校验与第一页消息加载，节省一次网络 RTT 串行等待
    const monthsPromise = loadMonths(false);
    await selectMonth(initialPick.year, initialPick.month);
    if (version !== memberVersion) return;
    const loadedMonths = await monthsPromise;
    if (version !== memberVersion) return;
    if (!loadedMonths.length) {
      hideMessageMonthFooter();
      resetContent();
      $("stats").textContent = "";
      $("emptyHint").textContent = "成员「" + name + "」还没有归档内容。请从成员列表重新选择。";
      $("emptyHint").hidden = false;
      return;
    }
  } else {
    // 首次冷访问该成员且无 Hash：串行加载月份列表后再选定最新月
    const loadedMonths = await loadMonths(false);
    if (version !== memberVersion) return;
    if (!loadedMonths.length) {
      hideMessageMonthFooter();
      resetContent();
      $("stats").textContent = "";
      $("emptyHint").textContent = "成员「" + name + "」还没有归档内容。请从成员列表重新选择。";
      $("emptyHint").hidden = false;
      return;
    }
    const pick = loadedMonths[0];
    await selectMonth(pick.year, pick.month);
  }
  if (searchQuery) startSearch(searchQuery, false);
}

function readHashYM() {
  const p = new URLSearchParams(location.hash.slice(1));
  const y = parseInt(p.get("y"), 10), m = parseInt(p.get("m"), 10);
  return (y && m) ? { year: y, month: m } : null;
}

let selfHashUpdate = false;   // 区分"自己写的 hash"和"用户粘贴/前进后退"

function syncHash() {
  if (!curYM) return;
  const p = new URLSearchParams({ member: curMember, y: curYM.year, m: curYM.month });
  // 深链接打开时保留目标消息 ID，确保新标签页加载和刷新后仍可精确定位。
  if (targetMsgId) p.set("msg_id", targetMsgId);
  if (curType) p.set("t", curType);
  if (isFavFilter) p.set("fav", "1");
  if (searchQuery) p.set("q", searchQuery);
  // asc 不是默认值时写入路由，分享链接能恢复用户的阅读顺序；desc 保持旧链接简洁。
  if (messageOrder !== MESSAGE_ORDER_DEFAULT) p.set("order", messageOrder);
  writeArchiveHash(p.toString());
}

function currentMessageMonthIndex() {
  if (!curYM) return -1;
  return months.findIndex((m) => m.year === curYM.year && m.month === curYM.month);
}

function hideMessageMonthFooter() {
  const footer = $("messageMonthFooter");
  if (footer) footer.hidden = true;
}

function syncMessageMonthFooter() {
  const footer = $("messageMonthFooter");
  if (!footer) return;

  const monthIndex = currentMessageMonthIndex();
  const visible = curMode === "msg" && !!curMember && !searchQuery && monthIndex >= 0;
  footer.hidden = !visible;
  if (!visible) return;

  $("messageMonthFooterCurrent").textContent = curYM.year + " 年 " + curYM.month + " 月";
  $("prevMonthBottom").disabled = monthIndex >= months.length - 1;
  $("nextMonthBottom").disabled = monthIndex <= 0;
}

function navigateAdjacentMonth(offset, { scrollToTop = false } = {}) {
  if (curMode === "msg" && searchQuery) return;
  const monthIndex = currentMessageMonthIndex();
  const target = monthIndex >= 0 ? months[monthIndex + offset] : null;
  if (!target) return;

  selectMonth(target.year, target.month);
  if (scrollToTop) {
    try {
      window.scrollTo({ top: 0, behavior: "instant" });
    } catch (_) {
      window.scrollTo(0, 0);
    }
  }
}


async function selectMonth(year, month) {
  curYM = { year, month };
  calYM = { year, month };
  renderCalendar();
  $("monthSelect").value = year + "-" + month;
  syncMessageMonthFooter();
  const idx = currentMessageMonthIndex();
  $("prevMonth").disabled = idx >= months.length - 1;
  $("nextMonth").disabled = idx <= 0;
  syncMessageMonthNavigation();
  resetContent();
  if (!curBlogGroup) syncHash();
  await loadPage();
}

function buildMessageUrl(requestPage = page) {
  const favParam = isFavFilter ? "&favorite=1" : "";
  if (searchQuery) {
    return "/api/archive/search?member=" + encodeURIComponent(curMember) +
      "&q=" + encodeURIComponent(searchQuery) +
      "&type=" + curType +
      favParam +
      "&order=" + messageOrder + "&page=" + requestPage + "&per_page=" + MESSAGE_PAGE_SIZE;
  }
  return "/api/archive/messages?member=" + encodeURIComponent(curMember) +
    "&year=" + curYM.year + "&month=" + curYM.month +
    "&type=" + curType +
    favParam +
    "&order=" + messageOrder + "&page=" + requestPage + "&per_page=" + MESSAGE_PAGE_SIZE;
}

function updateMessageStats(data, requestPage = page) {
  if (searchQuery) {
    $("stats").textContent = "搜索「" + searchQuery + "」· " + data.total + " 条" +
      " · 全历史 · " + messageOrderLabel() +
      (data.capped ? "（已达上限，仅显示" + (messageOrder === "asc" ? "最早" : "最新") + " 500 条）" : "");
    if (!data.messages.length && requestPage === 1) showEmpty("没有匹配「" + searchQuery + "」的消息");
    return;
  }

  const typeMap = { text: "文字", picture: "图片", video: "视频", voice: "语音" };
  const filterParts = [];
  if (curType && typeMap[curType]) filterParts.push(typeMap[curType]);
  if (isFavFilter) filterParts.push("已收藏");
  const filterDesc = filterParts.join(" · ");
  const filterSuffix = filterDesc ? "（" + filterDesc + "）" : "";
  $("stats").textContent = curYM.year + "/" + curYM.month + filterSuffix + " · " + data.total + " 条 · " + messageOrderLabel();
  if (!data.messages.length && requestPage === 1) {
    showEmpty("本月没有" + (filterDesc ? filterDesc + "的" : "") + "消息");
  }
}

function renderMessageBatch(messages) {
  if (!messages || !messages.length) return;
  const fragment = document.createDocumentFragment();
  const bubbles = [];
  for (const msg of messages) {
    const bubble = renderBubble(msg, fragment);
    if (bubble) bubbles.push(bubble);
  }
  $("timeline").appendChild(fragment);
  stabilizeTimelineBubbleIntrinsicSizes(bubbles);
}

function stabilizeTimelineBubbleIntrinsicSizes(bubbles) {
  const pending = [];
  for (const bubble of bubbles) {
    if (!bubble || !bubble.classList.contains("virtual-card")) continue;
    const contentVisibility = bubble.style.contentVisibility;
    bubble.style.contentVisibility = "visible";
    pending.push({ bubble, contentVisibility });
  }
  const heights = pending.map(({ bubble }) => bubble.getBoundingClientRect().height);
  pending.forEach(({ bubble, contentVisibility }, index) => {
    const height = heights[index];
    if (Number.isFinite(height) && height > 0) bubble.style.containIntrinsicSize = height + "px";
    bubble.style.contentVisibility = contentVisibility;
  });
}

function applyMessagePage(data, requestPage) {
  totalPages = Number(data.total_pages) || totalPages;
  updateMessageStats(data, requestPage);
  renderMessageBatch(data.messages || []);
  loadedMessagePages.add(requestPage);
  page = requestPage;
  $("loadMore").hidden = page >= totalPages;
}

async function loadPage() {
  if (curMode !== "msg" || !curMember || favoriteTimelineSyncState !== "idle") return false;
  const version = contentVersion;
  const requestPage = page;
  contentAbort = new AbortController();
  setPageLoading(true);
  let data;
  try {
    data = await api(buildMessageUrl(requestPage), { signal: contentAbort.signal });
  } catch (e) {
    if (e.name !== "AbortError" && version === contentVersion) showEmpty("加载失败：" + e.message);
    return false;
  } finally {
    if (version === contentVersion) setPageLoading(false);
  }
  if (version !== contentVersion) return false;
  if (!data.ok) { showEmpty("加载失败：" + (data.errors || []).join("；")); return false; }
  applyMessagePage(data, requestPage);
  if (requestPage === 1 && !targetMsgId) markArchiveReadingContentLoaded();

  // 首页跳转：滚动到目标消息（跨页查找）
  if (targetMsgId) {
    const tid = targetMsgId;
    const findAndScroll = () => {
      const target = document.querySelector('.bubble[data-msg-id="' + tid + '"]');
      if (target) {
        // content-visibility:auto 阻止了屏外元素的布局计算，先强制渲染
        target.style.contentVisibility = "visible";
        void target.offsetHeight;
        // 手动计算居中位置：元素顶部 - 视口一半 + 元素一半 = 居中
        const rect = target.getBoundingClientRect();
        const top = rect.top + window.scrollY - (window.innerHeight / 2) + (rect.height / 2);
        window.scrollTo({ top: Math.max(0, top), behavior: "instant" });
        // 高亮动画
        target.style.boxShadow = "0 0 0 4px var(--accent), 0 0 20px var(--accent-ring)";
        target.style.borderRadius = "16px";
        target.style.transition = "box-shadow 0.3s ease-out";
        setTimeout(() => { target.style.boxShadow = ""; }, 2500);
        return true;
      }
      return false;
    };
    // 渲染完成后稍等一下再查找（content-visibility 延迟渲染）
    setTimeout(async () => {
      if (findAndScroll()) {
        targetMsgId = "";
        markArchiveReadingContentLoaded(archiveReadingRouteKey(), { restore: false });
        return;
      }
      // 没找到，继续加载后续页
      while (page < totalPages) {
        page++;
        await loadPage();
        if (findAndScroll()) {
          targetMsgId = "";
          markArchiveReadingContentLoaded(archiveReadingRouteKey(), { restore: false });
          return;
        }
      }
      targetMsgId = "";
      markArchiveReadingContentLoaded(archiveReadingRouteKey(), { restore: false });
    }, 400);
  }
  return true;
}

function startSearch(q, updateHash = true) {
  searchQuery = normalizedQuery(q);
  syncSearchInput();
  syncMessageMonthFooter();
  resetContent();
  if (curMode === "blog") {
    loadBlogCalendar();
    loadBlogPage(1, updateHash);
    return;
  }
  if (curMode !== "msg") return;
  if (updateHash) syncHash();
  if (!searchQuery) {
    loadCalendar();
    if (curYM) { selectMonth(curYM.year, curYM.month); return; }
    return;
  }
  loadCalendar();
  loadPage();
}
let searchDebounceTimer = null;
$("searchBox").addEventListener("input", () => {
  const val = $("searchBox").value.trim();
  $("searchClear").hidden = !val;
  clearTimeout(searchDebounceTimer);
  searchDebounceTimer = setTimeout(() => {
    const q = normalizedQuery($("searchBox").value);
    if (q !== searchQuery) {
      if (q) startSearch(q);
      else if (searchQuery) clearSearch();
    }
  }, 350);
});
$("searchBox").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && $("searchBox").value.trim()) {
    clearTimeout(searchDebounceTimer);
    startSearch($("searchBox").value.trim());
  }
  if (e.key === "Escape") { 
    clearTimeout(searchDebounceTimer);
    $("searchBox").value = ""; 
    if (searchQuery) clearSearch(); 
  }
});
$("searchSubmit").addEventListener("click", () => {
  clearTimeout(searchDebounceTimer);
  const q = normalizedQuery($("searchBox").value);
  if (q) startSearch(q);
  else $("searchBox").focus();
});
function clearSearch() {
  searchQuery = "";
  syncSearchInput();
  syncMessageMonthFooter();
  if (curMode === "blog") {
    loadBlogCalendar();
    loadBlogPage(1, true);
    return;
  }
  if (curMode !== "msg") return;
  loadCalendar();
  if (curYM) selectMonth(curYM.year, curYM.month);
}
$("searchClear").addEventListener("click", clearSearch);

