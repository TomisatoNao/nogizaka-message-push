/* archive_letters_gallery.js — 粉丝信件与纯享美图画廊交互 */
"use strict";
// ── 粉丝信件 (Fan Letters) 交互逻辑 ───────────────────────
let curLetterMember = "";
let curLetterImages = [];

function openLetterLightbox(idx) {
  if (idx < 0 || idx >= curLetterImages.length) return;
  images = curLetterImages;
  openLightbox(idx, null, null, null, "letter");
}

async function selectLetterMember(mName) {
  curMode = "letter";
  hideMessageMonthFooter();
  setHtmlViewClass("letter");
  curLetterMember = mName;
  archiveStorageSet("localStorage", "archive_last_letter_member", mName);
  const mObj = members.find(m => m.name === mName) || { name: mName, display: mName };
  const disp = $("curLetterMemberDisplay");
  if (disp) disp.textContent = mObj.display || mName;
  const letterCount = Number(mObj.letters_total || 0);
  if ($("curLetterMemberCount")) $("curLetterMemberCount").textContent = "（" + letterCount.toLocaleString() + "）";
  syncNavTabs("letter");

  $('archiveHome').classList.remove('active');
  $('backTop').style.display = ''; $('backTop').classList.remove('force-hide');
  document.querySelector('.layout').style.display = '';
  $("timeline").style.display = "none";
  $("blogGrid").style.display = "none";
  if ($("galleryGrid")) $("galleryGrid").style.display = "none";
  if ($("letterGrid")) $("letterGrid").style.display = "block";
  $("archiveSide").style.display = "none";

  const msgTb = document.querySelector(".msg-toolbar");
  if (msgTb) msgTb.style.display = "none";
  const searchTb = $("searchBox") ? $("searchBox").closest(".toolbar") : null;
  if (searchTb) searchTb.style.display = "none";

  const p = new URLSearchParams({ letter: mName });
  selfHashUpdate = true;
  location.hash = p.toString();
  setTimeout(() => { selfHashUpdate = false; }, 0);

  renderLetterMemberPopover();
  await loadLetters(mName);
}

async function loadLetters(mName) {
  const cardsBox = $("letterCards");
  const statsBox = $("letterStats");
  if (!cardsBox) return;

  let skelHTML = '<div class="letter-status-msg"><span class="sync-icon" style="display:inline-block;animation:spin 1s linear infinite;font-size:24px;">🔄</span><div class="letter-status-title">正在加载信件...</div><div class="letter-status-sub">获取信件归档记录与精美信纸中</div></div>';
  for (let i = 0; i < 3; i++) {
    skelHTML += '<div class="letter-card skeleton" aria-hidden="true">' +
      '<div class="letter-skeleton-thumb"><span style="opacity:0.25;font-size:28px;">✉️</span></div>' +
      '<div class="letter-skeleton-body">' +
        '<div class="letter-skeleton-line" style="width:45%;"></div>' +
        '<div class="letter-skeleton-line" style="width:88%;"></div>' +
        '<div class="letter-skeleton-line" style="width:68%;"></div>' +
      '</div>' +
    '</div>';
  }
  cardsBox.innerHTML = skelHTML;
  if (statsBox) statsBox.textContent = "";

  try {
    const data = await api("/api/archive/letters?member=" + encodeURIComponent(mName));
    if (!data.ok) {
      cardsBox.innerHTML = '<div style="grid-column:1/-1;text-align:center;padding:40px;color:var(--muted);">加载失败：' + esc((data.errors || []).join("; ")) + '</div>';
      return;
    }

    const list = data.letters || [];
    if (statsBox) {
      statsBox.textContent = "共 " + list.length + " 封信件";
    }

    if (!list.length) {
      cardsBox.innerHTML = '<div style="grid-column:1/-1;text-align:center;padding:60px 20px;color:var(--muted);background:var(--card);border:1px dashed var(--border);border-radius:16px;">' +
        '<div style="font-size:36px;margin-bottom:12px;">✉️</div>' +
        '<div style="font-size:15px;font-weight:600;color:var(--text-strong);">暂无已归档信件</div>' +
        '<div style="font-size:13px;margin-top:6px;">可点击上方「🔄 同步信件」从官方接口拉取最新信件</div>' +
        '</div>';
      return;
    }

    curLetterImages = list.map(letter => {
      const u = letter.media_url || letter.file_url || letter.thumbnail_url || "";
      let dStr = letter.created_at || "";
      try {
        const dt = new Date(letter.created_at);
        if (!isNaN(dt.getTime())) {
          dStr = dt.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Tokyo" });
        }
      } catch (_) {}
      return {
        url: u,
        caption: "【" + (letter.member_name || mName) + " 粉丝信件】" + dStr + " · " + (letter.text || "").slice(0, 50)
      };
    });

    cardsBox.innerHTML = "";
    list.forEach((letter, idx) => {
      const card = document.createElement("div");
      card.className = "letter-card";
      
      let dateStr = letter.created_at || "";
      try {
        const dt = new Date(letter.created_at);
        if (!isNaN(dt.getTime())) {
          dateStr = dt.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Tokyo" });
        }
      } catch (_) {}

      const imgUrl = letter.media_url || letter.file_url || letter.thumbnail_url || "";
      const isFavorite = Boolean(letter.is_favorite);
      const favHTML = '<button type="button" class="letter-fav-toggle' + (isFavorite ? ' active' : '') + '"' +
        ' aria-label="' + (isFavorite ? '取消信件收藏' : '收藏信件') + '"' +
        ' aria-pressed="' + isFavorite + '" title="' + (isFavorite ? '取消收藏' : '收藏') + '">' +
        '<span class="letter-fav-star" aria-hidden="true">' + (isFavorite ? '★' : '☆') + '</span></button>';
      
      const textContent = letter.text || "(无正文文字)";
      const textLen = (letter.text || "").length;

      let thumbHTML = '';
      if (imgUrl) {
        thumbHTML = '<div class="letter-thumb-wrap" role="button" tabindex="0" title="点击查看大图">' +
                    '<img src="' + esc(imgUrl) + '" loading="lazy" decoding="async" alt="信纸卡片" onerror="this.parentElement.style.display=\'none\';" />' +
                    '<span class="letter-zoom-hint">🔍 查看大图</span>' +
                    '</div>';
      }

      card.innerHTML = thumbHTML +
        '<div class="letter-body">' +
          '<div class="letter-header-row">' +
            '<span class="letter-date">📅 ' + esc(dateStr) + '</span>' +
            '<div style="display:flex;align-items:center;gap:6px;">' +
              favHTML +
              '<span class="letter-badge-id">#' + esc(letter.id) + ' · ' + textLen + '字</span>' +
            '</div>' +
          '</div>' +
          '<div class="letter-text">' + esc(textContent) + '</div>' +
        '</div>';

      const thumbEl = card.querySelector(".letter-thumb-wrap");
      if (thumbEl) {
        thumbEl.addEventListener("click", () => openLetterLightbox(idx));
        thumbEl.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            openLetterLightbox(idx);
          }
        });
      }

      const favoriteButton = card.querySelector(".letter-fav-toggle");
      if (favoriteButton) {
        favoriteButton.addEventListener("click", () => toggleLetterFavorite(letter, favoriteButton, mName));
      }

      cardsBox.appendChild(card);
    });
  } catch (err) {
    cardsBox.innerHTML = '<div style="grid-column:1/-1;text-align:center;padding:40px;color:var(--muted);">加载异常：' + esc(err) + '</div>';
  }
}

async function toggleLetterFavorite(letter, button, memberName) {
  if (button.disabled) return;
  const currentValue = Boolean(letter.is_favorite);
  const nextValue = !currentValue;
  const star = button.querySelector(".letter-fav-star");
  const applyState = (value) => {
    letter.is_favorite = value;
    button.classList.toggle("active", value);
    button.setAttribute("aria-pressed", String(value));
    button.setAttribute("aria-label", value ? "取消信件收藏" : "收藏信件");
    button.title = value ? "取消收藏" : "收藏";
    if (star) star.textContent = value ? "★" : "☆";
  };

  button.disabled = true;
  applyState(nextValue);
  try {
    const result = await api("/api/archive/letters/favorite", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: letter.id, member: memberName, is_favorite: nextValue }),
    });
    if (!result || !result.ok) throw new Error("收藏状态未能保存");
    applyState(Boolean(result.is_favorite));
    showToast(nextValue ? "★ 已收藏信件" : "已取消信件收藏", "success");
  } catch (error) {
    applyState(currentValue);
    showToast("操作失败：" + (error.message || error), "error");
  } finally {
    button.disabled = false;
  }
}

function renderLetterMemberPopover(filterKeyword = "") {
  const list = $("letterMemberPopoverList");
  if (!list) return;
  list.innerHTML = "";
  const kw = filterKeyword.toLowerCase().trim();
  const filtered = members.filter(m => !kw || m.display.toLowerCase().includes(kw) || m.name.toLowerCase().includes(kw));

  if ($("letterMemberTotalBadge")) {
    $("letterMemberTotalBadge").textContent = "共 " + members.length + " 人" + (kw ? " · 匹配 " + filtered.length + " 人" : "");
  }

  if (!filtered.length) {
    updatePopoverExpandAllControl("letter", []);
    const empty = document.createElement("div");
    empty.style.cssText = "text-align:center; padding:20px 0; color:var(--muted); font-size:12.5px;";
    empty.textContent = "未找到匹配成员";
    list.appendChild(empty);
    return;
  }

  // 按坂道分组
  const groups = [
    { key: "nogizaka", name: "乃木坂46", icon: "💜", cls: "nogi" },
    { key: "sakurazaka", name: "樱坂46", icon: "🌸", cls: "sakura" },
    { key: "hinatazaka", name: "日向坂46", icon: "🩵", cls: "hinata" }
  ];

  const visibleGroupKeys = [];
  groups.forEach(g => {
    const grpMems = filtered.filter(m => inferMemberGroup(m) === g.key);
    if (!grpMems.length) return;
    visibleGroupKeys.push(g.key);

    const groupHeader = createPopoverGroupHeader(g, grpMems.length, () => renderLetterMemberPopover(filterKeyword), { forceExpanded: Boolean(kw) });
    list.appendChild(groupHeader.head);
    if (groupHeader.collapsed) return;

    grpMems.forEach(m => {
      let avatarText = (m.display || "").replace(/[\s_　]/g, "");
      if (avatarText.length > 2) avatarText = avatarText.slice(-2);
      if (!avatarText) avatarText = "✉️";
      if (m.name.includes("マネダコ")) avatarText = "🐙";

      let avatarHTML = '';
      if (m.avatar) {
        avatarHTML = '<img class="mpi-avatar-img" src="' + esc(m.avatar) + '" loading="lazy" decoding="async" alt="" onerror="this.style.display=\'none\';if(this.nextElementSibling)this.nextElementSibling.style.display=\'inline-flex\';" /><span class="mpi-avatar ' + g.cls + '" style="display:none;">' + esc(avatarText) + '</span>';
      } else {
        avatarHTML = '<span class="mpi-avatar ' + g.cls + '">' + esc(avatarText) + '</span>';
      }

      const item = document.createElement("div");
      item.className = "member-popover-item " + g.cls + (m.name === curLetterMember ? " active" : "");
      item.innerHTML = '<div class="m-name-txt">' +
                       avatarHTML +
                       '<span class="mpi-name">' + esc(m.display) + '</span>' +
                       '</div>' +
                       '<span class="m-cnt">' + Number(m.letters_total || 0).toLocaleString() + ' 封</span>';
      item.addEventListener("click", () => {
        closeLetterMemberPopover();
        selectLetterMember(m.name);
      });
      list.appendChild(item);
    });
  });
  updatePopoverExpandAllControl("letter", visibleGroupKeys);
}

function toggleLetterMemberPopover() {
  const pop = $("letterMemberPopover");
  const btn = $("btnLetterMemberDropdown");
  if (!pop) return;
  const isOpen = pop.style.display !== "none";
  if (isOpen) {
    pop.style.display = "none";
    if (btn) btn.classList.remove("active");
  } else {
    pop.style.display = "flex";
    if (btn) btn.classList.add("active");
    renderLetterMemberPopover();
  }
}

function closeLetterMemberPopover() {
  const pop = $("letterMemberPopover");
  const btn = $("btnLetterMemberDropdown");
  if (pop) pop.style.display = "none";
  if (btn) btn.classList.remove("active");
}

if ($("btnLetterMemberDropdown")) {
  $("btnLetterMemberDropdown").addEventListener("click", (e) => {
    e.stopPropagation();
    toggleLetterMemberPopover();
  });
}

if ($("letterMemberSearchInput")) {
  $("letterMemberSearchInput").addEventListener("input", (e) => {
    const kw = e.target.value;
    if ($("btnLetterMemberSearchClear")) {
      $("btnLetterMemberSearchClear").style.display = kw ? "block" : "none";
    }
    renderLetterMemberPopover(kw);
  });
}

if ($("btnLetterMemberSearchClear")) {
  $("btnLetterMemberSearchClear").addEventListener("click", () => {
    $("letterMemberSearchInput").value = "";
    $("btnLetterMemberSearchClear").style.display = "none";
    renderLetterMemberPopover("");
  });
}

document.addEventListener("click", (e) => {
  const wrap = $("letterMemberDropdownWrap");
  if (wrap && !wrap.contains(e.target)) {
    closeLetterMemberPopover();
  }
});

if ($("btnSyncLetters")) {
  $("btnSyncLetters").addEventListener("click", async () => {
    if (!curLetterMember) return;
    const btnSync = $("btnSyncLetters");
    btnSync.classList.add("loading");
    btnSync.disabled = true;
    try {
      const resp = await api("/api/archive/letters_sync", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ member: curLetterMember })
      });
      if (resp.ok) {
        if (resp.new > 0) {
          showToast("信件同步完成！新增 " + resp.new + " 封新信件（总计 " + (resp.total || 0) + " 封）。" + (resp.media_failed ? "其中 " + resp.media_failed + " 张信纸图片下载失败，再次同步可重试。" : ""), resp.media_failed ? "info" : "success");
        } else {
          showToast("信件已是最新（共 " + (resp.total || 0) + " 封），无新增信件。" + (resp.media_failed ? "其中 " + resp.media_failed + " 张信纸图片下载失败，再次同步可重试。" : ""), "info");
        }
        await loadLetters(curLetterMember);
      } else {
        showToast("同步信件失败: " + (resp.errors || []).join("; "), "error");
      }
    } catch (ex) {
      showToast("同步异常: " + ex, "error");
    } finally {
      btnSync.classList.remove("loading");
      btnSync.disabled = false;
    }
  });
}

// ══════════════════════════════════════════════════════════════════
// 📷 纯享美图画廊 (Photo Gallery) 交互逻辑
// ══════════════════════════════════════════════════════════════════
let curGalleryMember = "";
let curGallerySource = "all";
let curGalleryYear = "";
let curGalleryOrder = "desc";
let curGalleryPage = 1;
let curGalleryTotal = 0;
let curGalleryHasMore = false;
let curGalleryLoading = false;
let curGalleryImages = [];
let galleryMembers = [];
let galleryMembersLoading = false;
let galleryYears = [];
let galleryYearsVersion = 0;

function syncGallerySourceChips() {
  const wrap = $("gallerySourceChips");
  if (!wrap) return;
  const chips = wrap.querySelectorAll(".chip");
  chips.forEach(c => {
    const s = c.getAttribute("data-source") || "all";
    c.classList.toggle("active", s === curGallerySource);
  });
}

let curGalleryLayout = (function() {
  return archiveStorageGet("localStorage", "archive_gallery_layout") || "masonry";
})();

function getMasonryColCount() {
  const w = window.innerWidth;
  if (w <= 768) return 2;
  return 4; // 桌面端固定 4 列，保证 100% 严密无空档
}

function syncGalleryLayoutToggle() {
  const btnMasonry = $("btnLayoutMasonry");
  const btnGrid = $("btnLayoutGrid");
  const isMasonry = curGalleryLayout === "masonry";
  if (btnMasonry) btnMasonry.classList.toggle("active", isMasonry);
  if (btnGrid) btnGrid.classList.toggle("active", !isMasonry);
  const cardsBox = $("galleryCards");
  if (cardsBox) {
    cardsBox.classList.toggle("layout-masonry", isMasonry);
    cardsBox.style.setProperty("--gallery-cols", 4);
  }
}

function rebalanceMasonry(cardsBox) {
  if (!cardsBox) cardsBox = $("galleryCards");
  if (!cardsBox) return;
  const cards = Array.from(cardsBox.querySelectorAll(".gallery-card"));
  if (!cards.length) return;

  cardsBox.innerHTML = "";
  cardsBox.classList.add("layout-masonry");
  const colCount = getMasonryColCount();
  const cols = [];
  for (let i = 0; i < colCount; i++) {
    const c = document.createElement("div");
    c.className = "masonry-col";
    cardsBox.appendChild(c);
    cols.push(c);
  }
  const colHeights = new Array(colCount).fill(0);
  const colW = cols[0].clientWidth || 220;
  cards.forEach(card => {
    let minIdx = 0;
    for (let i = 1; i < colCount; i++) {
      if (colHeights[i] < colHeights[minIdx]) minIdx = i;
    }
    cols[minIdx].appendChild(card);
    let h = card.offsetHeight;
    if (!h || h <= 100) {
      const ratioStr = card.style.getPropertyValue("--photo-ratio");
      if (ratioStr && ratioStr.includes("/")) {
        const parts = ratioStr.split("/").map(Number);
        if (parts[0] && parts[1]) {
          h = (parts[1] / parts[0]) * colW;
        }
      }
    }
    colHeights[minIdx] += (h || 250) + 14;
  });
}

function switchGalleryLayout(newLayout) {
  if (newLayout !== "masonry" && newLayout !== "grid") return;
  if (curGalleryLayout === newLayout) return;
  curGalleryLayout = newLayout;
  archiveStorageSet("localStorage", "archive_gallery_layout", curGalleryLayout);
  syncGalleryLayoutToggle();

  const cardsBox = $("galleryCards");
  if (!cardsBox) return;

  const cards = Array.from(cardsBox.querySelectorAll(".gallery-card"));
  if (!cards.length) return;

  if (curGalleryLayout === "masonry") {
    rebalanceMasonry(cardsBox);
  } else {
    cardsBox.innerHTML = "";
    cardsBox.classList.remove("layout-masonry");
    cardsBox.style.setProperty("--gallery-cols", 4);
    const frag = document.createDocumentFragment();
    cards.forEach(card => {
      card.style.position = "";
      card.style.left = "";
      card.style.top = "";
      card.style.width = "";
      card.style.height = "";
      frag.appendChild(card);
    });
    cardsBox.appendChild(frag);
  }
}

function syncGallerySortButton() {
  const btn = $("btnGallerySortOrder");
  const txt = $("gallerySortOrderText");
  const icon = $("gallerySortIcon");
  if (!btn) return;
  if (curGalleryOrder === "asc") {
    btn.classList.add("order-asc");
    btn.setAttribute("title", "当前最早优先（时间正序），点击切换为最新优先");
    if (txt) txt.textContent = "最早优先";
    if (icon) icon.textContent = "↑";
  } else {
    btn.classList.remove("order-asc");
    btn.setAttribute("title", "当前最新优先（时间倒序），点击切换为最早优先");
    if (txt) txt.textContent = "最新优先";
    if (icon) icon.textContent = "↓";
  }
}

function syncGalleryHash() {
  const params = new URLSearchParams();
  params.set("gallery", curGalleryMember);
  if (curGallerySource && curGallerySource !== "all") params.set("source", curGallerySource);
  if (curGalleryYear) params.set("year", curGalleryYear);
  if (curGalleryOrder && curGalleryOrder !== "desc") params.set("order", curGalleryOrder);
  selfHashUpdate = true;
  location.hash = params.toString();
  setTimeout(() => { selfHashUpdate = false; }, 0);
}

async function loadGalleryYears() {
  const container = $("galleryYearChips");
  if (!container) return false;
  const myVersion = ++galleryYearsVersion;
  try {
    let url = "/api/archive/gallery_years?source=" + encodeURIComponent(curGallerySource);
    if (curGalleryMember) url += "&member=" + encodeURIComponent(curGalleryMember);
    const res = await api(url);
    if (myVersion !== galleryYearsVersion) return false;
    if (res && res.ok && Array.isArray(res.years)) {
      galleryYears = res.years;
      if (curGalleryYear && !galleryYears.some(item => String(item.year) === String(curGalleryYear))) {
        curGalleryYear = "";
        syncGalleryHash();
      }
      renderGalleryYearChips();
      return true;
    }
  } catch (_) {}
  return false;
}

function renderGalleryYearChips() {
  const container = $("galleryYearChips");
  if (!container) return;
  container.innerHTML = "";

  if (curGalleryYear && !galleryYears.some(item => String(item.year) === String(curGalleryYear))) {
    curGalleryYear = "";
    syncGalleryHash();
  }

  // 全部年份 chip
  const allChip = document.createElement("button");
  allChip.type = "button";
  allChip.className = "chip" + (!curGalleryYear ? " active" : "");
  allChip.setAttribute("data-year", "");
  allChip.textContent = "全部年份";
  allChip.addEventListener("click", () => {
    if (curGalleryYear === "") return;
    curGalleryYear = "";
    container.querySelectorAll(".chip").forEach(c => c.classList.toggle("active", c === allChip));
    syncGalleryHash();
    loadGalleryPhotos(true);
  });
  container.appendChild(allChip);

  if (!galleryYears.length) return;

  galleryYears.forEach(item => {
    const yStr = String(item.year);
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip" + (curGalleryYear === yStr ? " active" : "");
    chip.setAttribute("data-year", yStr);
    chip.innerHTML = esc(yStr) + '年<span class="year-cnt">(' + Number(item.count).toLocaleString() + ')</span>';
    chip.addEventListener("click", () => {
      if (curGalleryYear === yStr) return;
      curGalleryYear = yStr;
      container.querySelectorAll(".chip").forEach(c => c.classList.toggle("active", c === chip));
      syncGalleryHash();
      loadGalleryPhotos(true);
    });
    container.appendChild(chip);
  });
}

function openGalleryLightbox(idx, placeholderUrl) {
  if (idx < 0 || idx >= curGalleryImages.length) return;
  images = curGalleryImages;
  const item = curGalleryImages[idx];
  openLightbox(idx, null, null, placeholderUrl || (item ? item.thumbUrl : ""), "gallery");
}

async function loadGalleryMembers() {
  if (galleryMembers.length) return galleryMembers;
  if (galleryMembersLoading) return [];
  galleryMembersLoading = true;
  try {
    const res = await api("/api/archive/gallery_members");
    if (res && res.ok && Array.isArray(res.members)) {
      galleryMembers = res.members;
      updateGalleryMemberButtonDisplay();
      renderGalleryMemberPopover();
      return galleryMembers;
    }
  } catch (_) {}
  finally {
    galleryMembersLoading = false;
  }
  return [];
}

function findGalleryMemberObj(nameOrDisplay) {
  if (!nameOrDisplay) return null;
  const list = galleryMembers.length ? galleryMembers : members;
  const norm = nameOrDisplay.replace(/[\s_　]/g, "");
  return list.find(m => {
    const mNorm = (m.name || "").replace(/[\s_　]/g, "");
    const dNorm = (m.display || "").replace(/[\s_　]/g, "");
    return mNorm === norm || dNorm === norm;
  }) || null;
}

function getGalleryMemberCountNum(m) {
  if (!m) return 0;
  if (curGallerySource === "blog") {
    return m.blog_photos !== undefined ? m.blog_photos : (m.total || 0);
  } else if (curGallerySource === "message") {
    return m.msg_photos !== undefined ? m.msg_photos : (m.total || 0);
  } else {
    return m.total_photos !== undefined ? m.total_photos : (m.total || 0);
  }
}

function updateGalleryMemberButtonDisplay() {
  const disp = $("curGalleryMemberDisplay");
  const countDisp = $("curGalleryMemberCount");
  if (!disp) return;
  if (!curGalleryMember) {
    disp.textContent = "全部成员 (聚合)";
    if (countDisp) countDisp.textContent = "";
    return;
  }
  const mObj = findGalleryMemberObj(curGalleryMember);
  disp.textContent = (mObj && mObj.display) ? mObj.display : curGalleryMember;
  if (countDisp) {
    const cnt = mObj ? getGalleryMemberCountNum(mObj) : 0;
    countDisp.textContent = cnt ? "（" + Number(cnt).toLocaleString() + " 张）" : "";
  }
}

let gallerySelectionVersion = 0;

async function selectGalleryMember(mName, updateHash = true) {
  const selectionVersion = ++gallerySelectionVersion;
  curMode = "gallery";
  hideMessageMonthFooter();
  setHtmlViewClass("gallery");
  curGalleryMember = mName || "";
  archiveStorageSet("localStorage", "archive_last_gallery_member", curGalleryMember);

  updateGalleryMemberButtonDisplay();
  syncGallerySourceChips();
  syncGallerySortButton();
  syncGalleryLayoutToggle();

  syncNavTabs("gallery");

  $('archiveHome').classList.remove('active');
  $('backTop').style.display = ''; $('backTop').classList.remove('force-hide');
  const layout = document.querySelector('.layout');
  if (layout) layout.style.display = '';
  if ($("timeline")) $("timeline").style.display = "none";
  if ($("blogGrid")) $("blogGrid").style.display = "none";
  if ($("letterGrid")) $("letterGrid").style.display = "none";
  if ($("galleryGrid")) $("galleryGrid").style.display = "block";
  if ($("archiveSide")) $("archiveSide").style.display = "none";

  const msgTb = document.querySelector(".msg-toolbar");
  if (msgTb) msgTb.style.display = "none";
  const searchTb = $("searchBox") ? $("searchBox").closest(".toolbar") : null;
  if (searchTb) searchTb.style.display = "none";

  if (!galleryMembers.length) {
    loadGalleryMembers();
  } else {
    renderGalleryMemberPopover();
  }
  // Only an active year needs validation before fetching pictures. With no
  // year selected, metadata must not add a serial round-trip to the first page.
  const photosTask = curGalleryYear ? null : loadGalleryPhotos(true);
  await loadGalleryYears();
  if (selectionVersion !== gallerySelectionVersion || curMode !== "gallery") return;
  if (updateHash) {
    syncGalleryHash();
  }
  if (photosTask) await photosTask;
  else await loadGalleryPhotos(true);
}

function getGalleryGridCols() {
  const w = window.innerWidth;
  if (w <= 768) return 2;
  return getMasonryColCount();
}

function getGalleryPerPage() {
  const cols = getMasonryColCount();
  const isMobile = window.innerWidth <= 768;
  const targetCards = isMobile ? 16 : 20;
  if (isMobile) return 16;
  if (cols === 5) return 20; // 4 行整整 20 张
  if (cols === 4) return 20; // 5 行整整 20 张
  if (cols === 3) return 21; // 7 行整整 21 张
  return targetCards;
}

let curGalleryPerPage = 20;
let galleryLoadVersion = 0;
let galleryObserver = null;

function checkGallerySentinelInView() {
  const sentinel = $("galleryLoadMore");
  const grid = $("galleryGrid");
  if (!sentinel || !grid || grid.style.display === "none") return;
  if (curGalleryLoading || !curGalleryHasMore) return;
  const rect = sentinel.getBoundingClientRect();
  const vh = window.innerHeight || document.documentElement.clientHeight;
  if (rect.top <= vh + 350) {
    curGalleryPage += 1;
    loadGalleryPhotos(false);
  }
}

function initGalleryObserver() {
  const sentinel = $("galleryLoadMore");
  if (!sentinel || typeof IntersectionObserver === "undefined") return;
  if (galleryObserver) return;
  galleryObserver = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting && !curGalleryLoading && curGalleryHasMore) {
        const grid = $("galleryGrid");
        if (!grid || grid.style.display === "none") return;
        curGalleryPage += 1;
        loadGalleryPhotos(false);
      }
    });
  }, {
    root: null,
    rootMargin: "350px 0px",
    threshold: 0.01,
  });
  galleryObserver.observe(sentinel);
}

async function loadGalleryPhotos(reset = true) {
  if (!reset && curGalleryLoading) return;
  const myVersion = reset ? ++galleryLoadVersion : galleryLoadVersion;
  curGalleryLoading = true;

  const cardsBox = $("galleryCards");
  const statsBox = $("galleryStats");
  const loadMoreBtn = $("galleryLoadMore");
  const endHint = $("galleryEndHint");
  if (!cardsBox) {
    curGalleryLoading = false;
    return;
  }

  if (reset) {
    curGalleryPage = 1;
    curGalleryImages = [];
    curGalleryPerPage = getGalleryPerPage();
    cardsBox.classList.remove("layout-masonry");
    let skelHTML = '<div class="gallery-status-msg" style="grid-column:1/-1;width:100%;text-align:center;padding:32px 20px;color:var(--muted);"><span class="sync-icon" style="display:inline-block;animation:spin 1s linear infinite;font-size:24px;">🔄</span><div style="margin-top:10px;font-weight:600;font-size:14px;color:var(--text);">正在加载相册图片...</div><div style="font-size:12px;margin-top:4px;opacity:0.8;">高分辨率写真索引检索中</div></div>';
    for (let i = 0; i < 8; i++) {
      skelHTML += '<div class="gallery-card skeleton" style="min-height:220px;background:color-mix(in srgb, var(--card-soft) 80%, transparent);border-radius:var(--radius-sm);border:1px solid var(--border-soft);display:flex;align-items:center;justify-content:center;"><span style="opacity:0.25;font-size:26px;">📷</span></div>';
    }
    cardsBox.innerHTML = skelHTML;
    if (statsBox) statsBox.textContent = "";
    if (loadMoreBtn) {
      loadMoreBtn.style.display = "none";
      loadMoreBtn.disabled = false;
      loadMoreBtn.textContent = "加载更多图片 ↓";
    }
    if (endHint) endHint.style.display = "none";
  } else {
    if (loadMoreBtn) {
      loadMoreBtn.disabled = true;
      loadMoreBtn.innerHTML = '<span class="sync-icon" style="display:inline-block;animation:spin 1s linear infinite;">🔄</span> 正在加载更多图片...';
      loadMoreBtn.style.display = "block";
    }
    if (endHint) endHint.style.display = "none";
  }

  try {
    let url = "/api/archive/gallery?page=" + curGalleryPage + "&per_page=" + curGalleryPerPage + "&source=" + encodeURIComponent(curGallerySource) + "&order=" + encodeURIComponent(curGalleryOrder);
    if (curGalleryMember) {
      url += "&member=" + encodeURIComponent(curGalleryMember);
    }
    if (curGalleryYear) {
      url += "&year=" + encodeURIComponent(curGalleryYear);
    }
    const data = await api(url);
    if (myVersion !== galleryLoadVersion) return;
    if (!data.ok) {
      if (reset) {
        cardsBox.classList.remove("layout-masonry");
        cardsBox.innerHTML = '<div class="gallery-status-msg" style="grid-column:1/-1;width:100%;text-align:center;padding:40px;color:var(--muted);">加载失败：' + esc((data.errors || []).join("; ")) + '</div>';
      } else {
        curGalleryPage = Math.max(1, curGalleryPage - 1);
        if (loadMoreBtn) {
          loadMoreBtn.disabled = false;
          loadMoreBtn.textContent = "加载失败，点击重试 🔄";
          loadMoreBtn.style.display = "block";
        }
      }
      return;
    }

    const list = data.photos || [];
    curGalleryTotal = data.total || 0;
    curGalleryHasMore = !!data.has_more;
    if (!reset && (!list.length || list.length < curGalleryPerPage)) {
      curGalleryHasMore = false;
    }

    if (statsBox) {
      statsBox.textContent = "共 " + curGalleryTotal.toLocaleString() + " 张图片" + "（写真与博客插图；全站媒体另包含语音与视频）";
    }

    if (reset && !list.length) {
      cardsBox.classList.remove("layout-masonry");
      cardsBox.innerHTML = '<div class="gallery-status-msg" style="grid-column:1/-1;width:100%;text-align:center;padding:60px 20px;color:var(--muted);background:var(--card);border:1px dashed var(--border);border-radius:16px;">' +
        '<div style="font-size:38px;margin-bottom:12px;">📷</div>' +
        '<div style="font-size:15px;font-weight:600;color:var(--text-strong);">暂无匹配的图片</div>' +
        '<div style="font-size:13px;margin-top:6px;">未在当前筛选条件下找到本地图片，可尝试切换成员或来源。</div>' +
        '</div>';
      if (loadMoreBtn) loadMoreBtn.style.display = "none";
      if (endHint) endHint.style.display = "none";
      return;
    }

    if (reset) {
      cardsBox.innerHTML = "";
    }

    const isMasonry = curGalleryLayout === "masonry";
    let masonryCols = [];
    let colHeights = [];
    if (isMasonry) {
      cardsBox.classList.add("layout-masonry");
      masonryCols = Array.from(cardsBox.querySelectorAll(".masonry-col"));
      const colCount = getMasonryColCount();
      if (masonryCols.length !== colCount) {
        cardsBox.innerHTML = "";
        masonryCols = [];
        for (let i = 0; i < colCount; i++) {
          const c = document.createElement("div");
          c.className = "masonry-col";
          cardsBox.appendChild(c);
          masonryCols.push(c);
        }
      }
      colHeights = masonryCols.map(c => c.offsetHeight);
    } else {
      cardsBox.classList.remove("layout-masonry");
    }

    const fragment = document.createDocumentFragment();
    const existingUrls = new Set(curGalleryImages.map(img => img.url));

    list.forEach((photo) => {
      if (!photo || !photo.url) return;
      if (existingUrls.has(photo.url)) return;
      existingUrls.add(photo.url);

      const globalIdx = curGalleryImages.length;
      let dateStr = photo.published_at || "";
      try {
        const dt = new Date(photo.published_at);
        if (!isNaN(dt.getTime())) {
          dateStr = dt.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });
        }
      } catch (_) {}

      let thumbUrl = photo.url;
      if (photo.url && (photo.url.startsWith("/api/archive/media/") || photo.url.startsWith("/api/archive/blog_media/"))) {
        thumbUrl += (photo.url.includes("?") ? "&thumb=1" : "?thumb=1");
      }

      curGalleryImages.push({
        url: photo.url,
        thumbUrl: thumbUrl,
        caption: "【" + (photo.member_name || "") + "】" + dateStr + (photo.text ? " · " + photo.text.slice(0, 60) : ""),
        source: photo.source,
        blogId: photo.blog_id,
        groupKey: photo.group_key,
        messageId: photo.source === "message" ? photo.id : "",
        memberName: photo.member_name,
        memberDir: photo.member_dir || "",
        year: photo.year,
        month: photo.month,
      });

      const card = document.createElement("div");
      card.className = "gallery-card";
      card.setAttribute("role", "button");
      card.setAttribute("tabindex", "0");
      card.setAttribute("title", (photo.member_name ? "【" + photo.member_name + "】" : "") + (photo.text || "点击查看大图"));

      if (photo.w && photo.h) {
        card.style.setProperty("--photo-ratio", photo.w + " / " + photo.h);
      }

      const isBlog = photo.source === "blog";
      const badgeText = isBlog ? "📄 博客" : "💬 消息";
      const badgeClass = isBlog ? "gallery-badge blog" : "gallery-badge msg";

      card.innerHTML =
        '<div class="' + badgeClass + '">' + badgeText + '</div>' +
        '<img src="' + esc(thumbUrl) + '" loading="lazy" decoding="async" referrerpolicy="no-referrer" alt="图片" onload="this.classList.add(\'loaded\');this.parentElement.classList.add(\'has-loaded\');if(!this.parentElement.style.getPropertyValue(\'--photo-ratio\')&&this.naturalWidth&&this.naturalHeight){this.parentElement.style.setProperty(\'--photo-ratio\',this.naturalWidth+\' / \'+this.naturalHeight);}" onerror="this.classList.add(\'img-broken\');this.parentElement.classList.add(\'is-broken\');this.onerror=null;" />' +
        '<div class="gallery-overlay">' +
          '<div class="gallery-meta">' + esc(photo.member_name || "") + ' · ' + esc(dateStr) + '</div>' +
          (photo.text ? '<div class="gallery-caption">' + esc(photo.text) + '</div>' : '') +
        '</div>';

      const imgEl = card.querySelector("img");
      if (imgEl && imgEl.complete && imgEl.naturalWidth) {
        imgEl.classList.add("loaded");
        card.classList.add("has-loaded");
        if (!card.style.getPropertyValue("--photo-ratio")) {
          card.style.setProperty("--photo-ratio", imgEl.naturalWidth + " / " + imgEl.naturalHeight);
        }
      }

      card.addEventListener("click", () => openGalleryLightbox(globalIdx, thumbUrl));
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openGalleryLightbox(globalIdx, thumbUrl);
        }
      });

      if (isMasonry) {
        let minIdx = 0;
        for (let i = 1; i < masonryCols.length; i++) {
          if (colHeights[i] < colHeights[minIdx]) minIdx = i;
        }
        masonryCols[minIdx].appendChild(card);
        const colW = masonryCols[minIdx].clientWidth || 220;
        const estH = (photo.w && photo.h) ? ((photo.h / photo.w) * colW) : (colW * 1.33);
        colHeights[minIdx] += estH + 14;
      } else {
        fragment.appendChild(card);
      }
    });

    if (!isMasonry) {
      cardsBox.appendChild(fragment);
    }

    if (loadMoreBtn) {
      if (curGalleryHasMore) {
        loadMoreBtn.style.display = "block";
        loadMoreBtn.disabled = false;
        loadMoreBtn.textContent = "加载更多图片 ↓";
      } else {
        loadMoreBtn.style.display = "none";
      }
    }
    if (endHint) {
      endHint.style.display = (!curGalleryHasMore && curGalleryImages.length > 0) ? "block" : "none";
    }
    initGalleryObserver();
  } catch (err) {
    if (myVersion !== galleryLoadVersion) return;
    if (reset) {
      cardsBox.classList.remove("layout-masonry");
      cardsBox.innerHTML = '<div class="gallery-status-msg" style="grid-column:1/-1;width:100%;text-align:center;padding:40px;color:var(--muted);">加载异常：' + esc(err) + '</div>';
    } else {
      curGalleryPage = Math.max(1, curGalleryPage - 1);
      if (loadMoreBtn) {
        loadMoreBtn.disabled = false;
        loadMoreBtn.textContent = "加载失败，点击重试 🔄";
        loadMoreBtn.style.display = "block";
      }
    }
  } finally {
    if (myVersion === galleryLoadVersion) {
      curGalleryLoading = false;
      if (curGalleryHasMore) {
        requestAnimationFrame(() => {
          checkGallerySentinelInView();
        });
      }
    }
  }
}

function renderGalleryMemberPopover(filterKeyword = "") {
  const list = $("galleryMemberPopoverList");
  if (!list) return;
  list.innerHTML = "";
  const kw = filterKeyword.toLowerCase().trim();

  const activeList = galleryMembers.length ? galleryMembers : members;

  // 1. 顶部固定选项：全部成员 (聚合)
  const allItem = document.createElement("div");
  allItem.className = "member-popover-item" + (!curGalleryMember ? " active" : "");
  allItem.innerHTML =
    '<div class="m-name-txt">' +
    '<span class="mpi-avatar" style="background:var(--accent);color:#fff;">👥</span>' +
    '<span class="mpi-name">全部成员 (聚合)</span>' +
    '</div>' +
    '<span class="m-cnt">' + activeList.length + ' 人</span>';
  allItem.addEventListener("click", () => {
    closeGalleryMemberPopover();
    selectGalleryMember("");
  });
  list.appendChild(allItem);

  const filtered = activeList.filter(m => !kw || m.display.toLowerCase().includes(kw) || m.name.toLowerCase().includes(kw));
  if ($("galleryMemberTotalBadge")) {
    $("galleryMemberTotalBadge").textContent = "共 " + activeList.length + " 人" + (kw ? " · 匹配 " + filtered.length + " 人" : "");
  }

  const groups = [
    { key: "nogizaka", name: "乃木坂46", icon: "💜", cls: "nogi" },
    { key: "sakurazaka", name: "樱坂46", icon: "🌸", cls: "sakura" },
    { key: "hinatazaka", name: "日向坂46", icon: "🩵", cls: "hinata" }
  ];

  const visibleGroupKeys = [];
  groups.forEach(g => {
    const grpMems = filtered.filter(m => inferMemberGroup(m) === g.key);
    if (!grpMems.length) return;
    visibleGroupKeys.push(g.key);

    const groupHeader = createPopoverGroupHeader(g, grpMems.length, () => renderGalleryMemberPopover(filterKeyword), { forceExpanded: Boolean(kw) });
    list.appendChild(groupHeader.head);
    if (groupHeader.collapsed) return;

    grpMems.forEach(m => {
      let avatarText = (m.display || "").replace(/[\s_　]/g, "");
      if (avatarText.length > 2) avatarText = avatarText.slice(-2);
      if (!avatarText) avatarText = "📷";

      let avatarHTML = '';
      if (m.avatar) {
        avatarHTML = '<img class="mpi-avatar-img" src="' + esc(m.avatar) + '" loading="lazy" decoding="async" alt="" onerror="this.style.display=\'none\';if(this.nextElementSibling)this.nextElementSibling.style.display=\'inline-flex\';" /><span class="mpi-avatar ' + g.cls + '" style="display:none;">' + esc(avatarText) + '</span>';
      } else {
        avatarHTML = '<span class="mpi-avatar ' + g.cls + '">' + esc(avatarText) + '</span>';
      }

      const curNorm = (curGalleryMember || "").replace(/[\s_　]/g, "");
      const mNorm = (m.name || "").replace(/[\s_　]/g, "");
      const dNorm = (m.display || "").replace(/[\s_　]/g, "");
      const isCur = curNorm && (curNorm === mNorm || curNorm === dNorm);

      const countNum = getGalleryMemberCountNum(m);
      const countText = countNum.toLocaleString() + " 张";

      const item = document.createElement("div");
      item.className = "member-popover-item " + g.cls + (isCur ? " active" : "");
      item.innerHTML = '<div class="m-name-txt">' +
                       avatarHTML +
                       '<span class="mpi-name">' + esc(m.display) + '</span>' +
                       '</div>' +
                       '<span class="m-cnt">' + esc(countText) + '</span>';

      item.addEventListener("click", () => {
        closeGalleryMemberPopover();
        selectGalleryMember(m.name);
      });
      list.appendChild(item);
    });
  });
  updatePopoverExpandAllControl("gallery", visibleGroupKeys);
}

function openGalleryMemberPopover() {
  const popover = $("galleryMemberPopover");
  if (!popover) return;
  popover.style.display = "block";
  const btn = $("btnGalleryMemberDropdown");
  if (btn) btn.classList.add("open");
  const input = $("galleryMemberSearchInput");
  if (input) {
    input.value = "";
    setTimeout(() => input.focus(), 60);
  }
  const clearBtn = $("btnGalleryMemberSearchClear");
  if (clearBtn) clearBtn.style.display = "none";
  if (!galleryMembers.length) {
    loadGalleryMembers();
  }
  renderGalleryMemberPopover("");
}

function closeGalleryMemberPopover() {
  const popover = $("galleryMemberPopover");
  if (!popover) return;
  popover.style.display = "none";
  const btn = $("btnGalleryMemberDropdown");
  if (btn) btn.classList.remove("open");
}

// 绑定相册交互事件
if ($("btnGalleryMemberDropdown")) {
  $("btnGalleryMemberDropdown").addEventListener("click", (e) => {
    e.stopPropagation();
    const pop = $("galleryMemberPopover");
    if (pop && pop.style.display !== "none") {
      closeGalleryMemberPopover();
    } else {
      openGalleryMemberPopover();
    }
  });
}

if ($("galleryMemberSearchInput")) {
  $("galleryMemberSearchInput").addEventListener("input", (e) => {
    const val = e.target.value;
    const clearBtn = $("btnGalleryMemberSearchClear");
    if (clearBtn) clearBtn.style.display = val ? "inline-flex" : "none";
    renderGalleryMemberPopover(val);
  });
}

if ($("btnGalleryMemberSearchClear")) {
  $("btnGalleryMemberSearchClear").addEventListener("click", (e) => {
    e.stopPropagation();
    const input = $("galleryMemberSearchInput");
    if (input) {
      input.value = "";
      input.focus();
    }
    $("btnGalleryMemberSearchClear").style.display = "none";
    renderGalleryMemberPopover("");
  });
}

document.addEventListener("click", (e) => {
  const wrap = $("galleryMemberDropdownWrap");
  if (wrap && !wrap.contains(e.target)) {
    closeGalleryMemberPopover();
  }
});

if ($("gallerySourceChips")) {
  const chips = $("gallerySourceChips").querySelectorAll(".chip");
  chips.forEach(chip => {
    chip.addEventListener("click", async () => {
      const src = chip.getAttribute("data-source") || "all";
      if (curGallerySource === src) return;
      curGallerySource = src;
      chips.forEach(c => c.classList.toggle("active", c === chip));
      updateGalleryMemberButtonDisplay();
      renderGalleryMemberPopover();
      await selectGalleryMember(curGalleryMember);
    });
  });
}

if ($("btnGallerySortOrder")) {
  $("btnGallerySortOrder").addEventListener("click", () => {
    curGalleryOrder = curGalleryOrder === "desc" ? "asc" : "desc";
    syncGallerySortButton();
    syncGalleryHash();
    loadGalleryPhotos(true);
  });
}

if ($("galleryLoadMore")) {
  $("galleryLoadMore").addEventListener("click", () => {
    if (!curGalleryLoading) {
      if (curGalleryHasMore || $("galleryLoadMore").textContent.includes("重试")) {
        curGalleryPage += 1;
        loadGalleryPhotos(false);
      } else {
        $("galleryLoadMore").style.display = "none";
        if ($("galleryEndHint")) $("galleryEndHint").style.display = "block";
      }
    }
  });
  initGalleryObserver();
}

if ($("btnLayoutMasonry")) {
  $("btnLayoutMasonry").addEventListener("click", () => switchGalleryLayout("masonry"));
}
if ($("btnLayoutGrid")) {
  $("btnLayoutGrid").addEventListener("click", () => switchGalleryLayout("grid"));
}

let lastMasonryCols = getMasonryColCount();
let galleryResizeTimer = null;
window.addEventListener("resize", () => {
  if (curGalleryLayout !== "masonry") return;
  clearTimeout(galleryResizeTimer);
  galleryResizeTimer = setTimeout(() => {
    const newCols = getMasonryColCount();
    if (newCols !== lastMasonryCols) {
      lastMasonryCols = newCols;
      rebalanceMasonry();
    }
  }, 150);
});


function updateArchiveDocumentTitle(mode) {
  const titles = {
    home: "归档总览",
    msg: "消息归档",
    blog: "博客归档",
    gallery: "媒体写真",
    letter: "信件归档",
  };
  const pageName = titles[mode] || "归档总览";
  document.title = `坂道监控 · ${pageName}`;
}
