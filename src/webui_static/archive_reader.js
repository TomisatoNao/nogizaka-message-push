/* archive_reader.js — 消息时间线渲染、标签、灯箱交互、复合筛选、收藏与账号菜单 */
"use strict";
// ── 标签开关 ─────────────────────────────────────
let showTags = archiveStorageGet("localStorage", "archiveShowTags") !== "false";
$("tagToggle").checked = showTags;
if (!showTags) document.body.classList.add("hide-tags");
$("tagToggle").addEventListener("change", () => {
  showTags = $("tagToggle").checked;
  archiveStorageSet("localStorage", "archiveShowTags", showTags ? "true" : "false");
  document.body.classList.toggle("hide-tags", !showTags);
});

function showEmpty(text) {
  $("emptyHint").textContent = text;
  $("emptyHint").hidden = false;
  $("loadMore").hidden = true;
  $("stats").textContent = "";
}

// ── 渲染 ─────────────────────────────────────────
function createMessageDaySeparator(msg) {
  const separator = document.createElement("div");
  separator.className = "day-sep";
  separator.dataset.date = fmtDateKey(msg.published_at); // 日历跳转定位锚点
  separator.innerHTML = "<span>" + esc(fmtDay(msg.published_at)) + "</span>";
  return separator;
}

function renderBubble(msg, container = $("timeline"), suppressDaySeparator = false) {
  const tl = container;
  const day = fmtDay(msg.published_at);
  if (!suppressDaySeparator && day !== lastDay) {
    lastDay = day;
    tl.appendChild(createMessageDaySeparator(msg));
  }
  const b = document.createElement("div");
  b.className = "bubble virtual-card";
  if (msg.id) b.dataset.msgId = String(msg.id);
  b.__archiveMessage = msg;

  const pubTimeStr = fmtTime(msg.published_at);
  let uploadBadgeHtml = "";
  if (msg.media_url && msg.upload_at) {
    const uDt = toJst(msg.upload_at);
    const pDt = toJst(msg.published_at);
    const diffSec = Math.round((pDt.getTime() - uDt.getTime()) / 1000);
    const uFormatted = fmtUploadTime(msg.upload_at, msg.published_at);
    const durStr = Number.isFinite(diffSec) && diffSec >= 0 ? fmtDelayDuration(diffSec) : "";
    const tooltip = "📤 媒体上传时间 (JST): " + fmtCopyTime(msg.upload_at) + "\n" +
      "📢 消息发布时间 (JST): " + fmtCopyTime(msg.published_at) +
      (durStr ? "\n⏱️ 上传至发布间隔: " + durStr : "");
    uploadBadgeHtml = '<span class="upload-badge" title="' + esc(tooltip) + '">' +
      '<span class="ub-icon">📤 真实上传</span> ' +
      '<span class="ub-time">' + esc(uFormatted) + '</span> ' +
      (durStr ? '<span class="ub-delay">(+' + esc(durStr) + ')</span>' : '') +
      '</span>';
  }

  const hasText = Boolean((msg.text && msg.text.trim()) || (msg.translation && msg.translation.trim()));
  let jumpHtml = "";
  if (searchQuery && msg.year) {
    const dateKey = fmtDateKey(msg.published_at);
    jumpHtml = '<a href="#" class="jump" data-date="' + dateKey + '" style="color:var(--accent); text-decoration:none; font-size:12px;">查看当日 →</a>';
  }
  let copyHtml = hasText ? '<button type="button" class="copy-btn" title="复制整条消息与译文">📋 复制</button>' : '';

  let favHtml = "";
  if (window._isLoggedIn) {
    const isFav = Boolean(msg.is_favorite);
    const favLabel = isFav ? "取消收藏" : "收藏";
    favHtml =
      '<button type="button" class="msg-action-btn fav-btn' + (isFav ? ' active' : '') + '" title="' + favLabel + '" aria-label="' + favLabel + '" aria-pressed="' + (isFav ? 'true' : 'false') + '">' +
        '<span class="btn-icon">' + (isFav ? '⭐' : '☆') + '</span>' +
      '</button>';
  }

  let html = '<div class="msg-header">' +
    '<div class="msg-meta-left">' +
      '<span class="pub-time" title="消息发布时间 (JST): ' + fmtCopyTime(msg.published_at) + '">' + pubTimeStr + '</span>' +
      '<span class="msg-type-pill type-' + esc(msg.type) + '">' + esc(msg.type) + '</span>' +
      uploadBadgeHtml +
    '</div>' +
    '<div class="msg-meta-right">' +
      jumpHtml +
      copyHtml +
      favHtml +
    '</div>' +
  '</div>';



  if (msg.media_url) {
    const url = mediaUrl(msg.media_url);
    const dim = (msg.w && msg.h) ? ' width="' + msg.w + '" height="' + msg.h + '"' : "";
    if (msg.type === "video") {
      html += '<video controls preload="metadata" src="' + esc(url) + '"></video>';
    } else if (msg.type === "voice") {
      html += '<audio controls preload="metadata" src="' + esc(url) + '"></audio>';
    } else {
      images.push({
        url: url,
        caption: (msg.text || "").slice(0, 80),
        source: "message",
        messageId: msg.id,
        memberName: msg.member_name || curMember,
        memberDir: msg.member_dir || curMember,
        year: msg.year || (curYM && curYM.year),
        month: msg.month || (curYM && curYM.month),
      });
      html += '<img loading="lazy"' + dim + ' data-lb="' + (images.length - 1) + '" src="' + esc(url) + '" alt="">';
    }
  } else if (msg.download_failed) {
    html += '<div class="miss">⚠️ 媒体文件下载失败 ' +
      (window._isArchiveAdmin ? '<button type="button" class="btn small retry-dl-btn" style="margin-left:8px; padding:2px 8px; font-size:12px; vertical-align:middle;">🔄 重试下载</button>' : '（可用回填工具重试）') +
      '</div>';
  }
  const isCanceled = msg.state === "canceled" || (!msg.text && !msg.translation && !msg.media_url && !msg.download_failed);
  if (isCanceled) {
    b.classList.add("is-canceled");
    html += '<div class="canceled-msg-hint" style="padding:10px 14px; font-size:13px; color:var(--muted); display:flex; align-items:center; gap:8px; font-style:italic;">' +
      '<span style="font-size:15px; opacity:0.8;">🚫</span><span>该消息已被发送者撤回</span>' +
      '</div>';
  } else {
    if (msg.text) html += '<div class="text">' + formatMessageText(msg.text, searchQuery) + "</div>";
    if (msg.translation) html += '<div class="trans">' + formatMessageText(msg.translation, searchQuery) + "</div>";
  }
  b.innerHTML = html;

  const retryBtn = b.querySelector(".retry-dl-btn");
  if (retryBtn) {
    retryBtn.addEventListener("click", async () => {
      retryBtn.disabled = true;
      retryBtn.textContent = "⏳ 下载中…";
      const msgId = msg.id;
      const msgYear = msg.year || curYM.year;
      const msgMonth = msg.month || curYM.month;
      try {
        const resp = await fetch("/api/archive/retry_download?member=" + encodeURIComponent(curMember), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: msgId, year: msgYear, month: msgMonth }),
        });
        const data = await resp.json();
        if (data.ok && data.media_url) {
          showToast("🎉 媒体文件下载成功！", "ok");
          msg.download_failed = false;
          msg.media_url = data.media_url;
          const missDiv = b.querySelector(".miss");
          if (missDiv) {
            const url = mediaUrl(data.media_url);
            let mediaEl;
            if (msg.type === "video") {
              mediaEl = document.createElement("video");
              mediaEl.controls = true;
              mediaEl.preload = "metadata";
              mediaEl.src = url;
            } else if (msg.type === "voice") {
              mediaEl = document.createElement("audio");
              mediaEl.controls = true;
              mediaEl.preload = "metadata";
              mediaEl.src = url;
            } else {
              images.push({
                url: url,
                caption: (msg.text || "").slice(0, 80),
                source: "message",
                messageId: msg.id,
                memberName: msg.member_name || curMember,
                memberDir: msg.member_dir || curMember,
                year: msg.year || (curYM && curYM.year),
                month: msg.month || (curYM && curYM.month),
              });
              mediaEl = document.createElement("img");
              mediaEl.loading = "lazy";
              mediaEl.dataset.lb = String(images.length - 1);
              mediaEl.src = url;
            }
            missDiv.replaceWith(mediaEl);
            if (mediaEl.tagName === "VIDEO" || mediaEl.tagName === "AUDIO") {
              observeArchiveMedia(mediaEl);
            }
          }
        } else {
          showToast("重试失败：" + (data.errors || []).join("；"), "error");
          retryBtn.disabled = false;
          retryBtn.textContent = "🔄 重试下载";
        }
      } catch (e) {
        showToast("重试失败：" + e.message, "error");
        retryBtn.disabled = false;
        retryBtn.textContent = "🔄 重试下载";
      }
    });
  }

  // ── 标签 ──
  const allTags = [];
  if (msg.tags) for (const t of msg.tags.split(" ").filter(Boolean)) allTags.push({ text: t, type: "auto" });
  if (msg.custom_tags) for (const t of msg.custom_tags.split(" ").filter(Boolean)) allTags.push({ text: t, type: "custom" });

  if (allTags.length > 0 || !searchQuery) {
    const tagsDiv = document.createElement("div");
    tagsDiv.className = "tags";
    for (const { text, type } of allTags) {
      const chip = document.createElement(type === "auto" ? "button" : "span");
      chip.className = "tag-chip" + (type === "custom" ? " custom" : "");
      chip.textContent = (type === "auto" ? "🔍 " : "🏷 ") + text;
      chip.title = type === "auto" ? "搜索「" + text + "」" : "自定义标签「" + text + "」";
      if (type === "auto") {
        chip.type = "button";
        chip.setAttribute("aria-label", "搜索标签「" + text + "」");
        chip.addEventListener("click", () => { $("searchBox").value = text; startSearch(text); });
      }
      tagsDiv.appendChild(chip);
    }

    // 编辑自定义标签（仅管理员可见）
    if (window._isArchiveAdmin) {
    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "tag-edit";
    editBtn.textContent = msg.custom_tags ? "✎ 编辑" : "+ 加标签";
    editBtn.title = "添加或编辑自定义标签";
    const input = document.createElement("input");
    input.className = "tag-input";
    input.value = msg.custom_tags || "";
    input.placeholder = "自定义标签，空格分隔";
    input.hidden = true;

    const msgId = msg.id;
    const msgYear = msg.year || curYM.year;
    const msgMonth = msg.month || curYM.month;

    editBtn.addEventListener("click", () => {
      if (input.hidden) {
        input.hidden = false; editBtn.hidden = true; input.focus();
      }
    });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") saveTags();
      if (e.key === "Escape") { input.hidden = true; editBtn.hidden = false; input.value = msg.custom_tags || ""; }
    });
    input.addEventListener("blur", () => {
      setTimeout(() => { if (!input.matches(":focus")) { input.hidden = true; editBtn.hidden = false; } }, 150);
    });

    async function saveTags() {
      const val = input.value.trim();
      try {
        const data = await api("/api/archive/tags?member=" + encodeURIComponent(curMember), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: msgId, year: msgYear, month: msgMonth, custom_tags: val }),
        });
        if (data.ok) {
          msg.custom_tags = val;
          // 重建标签区
          while (tagsDiv.firstChild) tagsDiv.removeChild(tagsDiv.firstChild);
          const tags = [];
          if (msg.tags) for (const t of msg.tags.split(" ").filter(Boolean)) tags.push({ text: t, type: "auto" });
          if (msg.custom_tags) for (const t of msg.custom_tags.split(" ").filter(Boolean)) tags.push({ text: t, type: "custom" });
          for (const { text, type } of tags) {
            const chip = document.createElement(type === "auto" ? "button" : "span");
            chip.className = "tag-chip" + (type === "custom" ? " custom" : "");
            chip.textContent = (type === "auto" ? "🔍 " : "🏷 ") + text;
            chip.title = type === "auto" ? "搜索「" + text + "」" : "自定义标签「" + text + "」";
            if (type === "auto") {
              chip.type = "button";
              chip.setAttribute("aria-label", "搜索标签「" + text + "」");
              chip.addEventListener("click", () => { $("searchBox").value = text; startSearch(text); });
            }
            tagsDiv.appendChild(chip);
          }
          tagsDiv.appendChild(editBtn);
          tagsDiv.appendChild(input);
          editBtn.textContent = val ? "✎ 编辑" : "+ 加标签";
          editBtn.hidden = false; input.hidden = true;
        } else {
          showToast("保存失败：" + (data.errors || []).join("；"), "error");
        }
      } catch (e) { showToast("保存失败：" + e.message, "error"); }
    }

    tagsDiv.appendChild(editBtn);
    tagsDiv.appendChild(input);
    }
    b.appendChild(tagsDiv);
  }

  if (window._isLoggedIn) {
    const favBtn = b.querySelector(".fav-btn");
    if (favBtn) {
      favBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleMessageFavorite(msg, favBtn);
      });
    }
  }

  const copyBtn = b.querySelector(".copy-btn");
  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      let parts = [];
      const mObj = members.find(x => x.name === curMember);
      const mName = (mObj ? mObj.display : curMember) || "成员";
      const timeStr = fmtCopyTime(msg.published_at);
      let headerStr = mName + " " + timeStr;
      if (msg.upload_at) {
        headerStr += " [真实上传: " + fmtCopyTime(msg.upload_at) + "]";
      }
      parts.push(headerStr);

      if (msg.text && msg.text.trim()) {
        parts.push(msg.text.trim());
      }

      if (msg.translation && msg.translation.trim()) {
        parts.push("----------------------------------------");
        parts.push(msg.translation.trim());
      }

      const textToCopy = parts.join("\n\n");
      try {
        const copied = await copyTextToClipboard(textToCopy);
        if (copied) {
          showToast("📋 已复制整条消息与译文", "success");
        } else {
          showToast("⚠️ 当前浏览器禁止复制，请手动选择文本复制", "error");
        }
      } catch (err) {
        showToast("⚠️ 复制失败：" + (err && err.message ? err.message : "未知错误"), "error");
      }
    });
  }


  const img = b.querySelector("img[data-lb]");
  if (img) img.addEventListener("click", () => openLightbox(parseInt(img.dataset.lb, 10), img, null, null, "message"));
  const jump = b.querySelector("a.jump");
  if (jump) jump.addEventListener("click", (e) => {
    e.preventDefault();
    searchQuery = "";
    syncSearchInput();
    jumpToDay(jump.dataset.date);
  });
  tl.appendChild(b);
  b.querySelectorAll("video, audio").forEach(observeArchiveMedia);
  return b;
}

// toast notifications unified in showToast(msg, type)


// ── 灯箱手势与缩放交互控制 ─────────────────────────
let lbIndex = 0;
let lbImageLoadVersion = 0;
let lbScale = 1;
let lbPanX = 0;
let lbPanY = 0;
let lbIsPinching = false;
let lbIsDragging = false;
let lbStartDist = 0;
let lbStartScale = 1;
let lbStartPanX = 0;
let lbStartPanY = 0;
let lbStartX = 0;
let lbStartY = 0;
let lbTouchStartTime = 0;
let lbMoved = false;
let lbLastTapTime = 0;
let lbSingleTapTimer = null;
let lbLastTouchEndTime = 0;
let lbSuppressClickUntil = 0;
let lbTouchOnImage = false;
// 导航只允许发生在当前图片已完成加载后；加载中的预览/空白区域不能触发切图。
let lbImageReady = false;
let lbTouchCanNavigate = false;
// 来源跳转只属于混合来源的相册页；消息/博客阅读页不显示回到自身的入口。
let lbContext = "gallery";

function setLightboxNavigationReady(ready) {
  lbImageReady = Boolean(ready);
  const canShowNav = lbImageReady && images.length > 1;
  ["lbPrev", "lbNext"].forEach((id) => {
    const btn = $(id);
    if (!btn) return;
    btn.style.display = canShowNav ? "" : "none";
    btn.disabled = !canShowNav;
    btn.setAttribute("aria-disabled", String(!canShowNav));
  });
}

function applyLightboxTransform(animate = false) {
  const img = $("lbImg");
  if (!img) return;
  if (animate) {
    img.style.transition = "transform 0.24s cubic-bezier(0.2, 0, 0.2, 1)";
  } else {
    img.style.transition = "none";
  }
  if (lbScale === 1 && lbPanX === 0 && lbPanY === 0) {
    img.style.transform = "";
  } else {
    img.style.transform = `translate3d(${lbPanX}px, ${lbPanY}px, 0) scale(${lbScale})`;
  }
}

function resetLightboxTransform(animate = false) {
  lbScale = 1;
  lbPanX = 0;
  lbPanY = 0;
  lbIsPinching = false;
  lbIsDragging = false;
  lbMoved = false;
  if (lbSingleTapTimer) {
    clearTimeout(lbSingleTapTimer);
    lbSingleTapTimer = null;
  }
  applyLightboxTransform(animate);
}

function clampLightboxPan(animate = true) {
  const img = $("lbImg");
  if (!img) return;
  if (lbScale <= 1.02) {
    lbScale = 1;
    lbPanX = 0;
    lbPanY = 0;
    applyLightboxTransform(animate);
    return;
  }
  const rect = img.getBoundingClientRect();
  const unscaledW = img.offsetWidth || (rect.width / lbScale);
  const unscaledH = img.offsetHeight || (rect.height / lbScale);
  const scaledW = unscaledW * lbScale;
  const scaledH = unscaledH * lbScale;
  const vw = window.innerWidth;
  const vh = window.innerHeight;

  const maxPanX = Math.max(0, (scaledW - vw) / 2 + 30);
  const maxPanY = Math.max(0, (scaledH - vh) / 2 + 30);

  lbPanX = Math.min(Math.max(lbPanX, -maxPanX), maxPanX);
  lbPanY = Math.min(Math.max(lbPanY, -maxPanY), maxPanY);
  applyLightboxTransform(animate);
}

function zoomLightboxAtPoint(clientX, clientY, targetScale) {
  const img = $("lbImg");
  if (!img) return;
  if (targetScale <= 1.02) {
    resetLightboxTransform(true);
    return;
  }
  const cx = window.innerWidth / 2;
  const cy = window.innerHeight / 2;
  const x = (typeof clientX === "number") ? clientX : cx;
  const y = (typeof clientY === "number") ? clientY : cy;
  const dx = cx - x;
  const dy = cy - y;

  lbScale = targetScale;
  lbPanX = dx * (targetScale - 1) * 0.5;
  lbPanY = dy * (targetScale - 1) * 0.5;
  clampLightboxPan(true);
}

function resetMobileViewport() {
  const meta = document.querySelector('meta[name="viewport"]');
  if (!meta) return;
  const original = meta.getAttribute("content") || "width=device-width, initial-scale=1";
  // 临时注入 maximum-scale=1 强制移动端 Safari / Chrome 视口平滑复位至 1.0
  meta.setAttribute("content", "width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no");
  if (window.visualViewport && window.visualViewport.scale > 1.01) {
    if (window.scrollX !== 0) window.scrollTo(0, window.scrollY);
  }
  setTimeout(() => {
    meta.setAttribute("content", original);
  }, 250);
}

function buildLightboxSourceAction(item) {
  if (lbContext !== "gallery" || !item || !item.source) return null;
  const params = new URLSearchParams();
  let label = "";
  let title = "";

  if (item.source === "blog" && item.blogId) {
    params.set("blog", item.groupKey || "nogizaka");
    params.set("id", String(item.blogId));
    label = "📄 前往对应博客";
    title = "在新标签页打开对应博客";
  } else if (
    item.source === "message" && item.messageId &&
    (item.memberDir || item.memberName) &&
    Number(item.year) > 0 && Number(item.month) > 0
  ) {
    // message_name 可能是带空格/展示用的名称，成员路由必须优先使用
    // messages.member_dir，才能让新标签页稳定命中同一个成员。
    params.set("member", item.memberDir || item.memberName);
    params.set("y", String(item.year));
    params.set("m", String(item.month));
    params.set("msg_id", String(item.messageId));
    label = "💬 前往对应消息";
    title = "在新标签页打开并定位到对应消息";
  } else {
    return null;
  }

  const url = new URL(window.location.href);
  url.hash = params.toString();
  return { href: url.toString(), label, title };
}

function syncLightboxSourceAction(item) {
  const btn = $("lbSourceBtn");
  if (!btn) return;
  const action = buildLightboxSourceAction(item);
  if (!action) {
    btn.removeAttribute("href");
    btn.removeAttribute("title");
    btn.textContent = "";
    btn.style.display = "none";
    return;
  }
  btn.href = action.href;
  btn.textContent = action.label;
  btn.title = action.title;
  btn.style.display = "inline-flex";
}

function openLightbox(i, opener, caption, placeholderUrl, context) {
  if (context) lbContext = context;
  const currentVersion = ++lbImageLoadVersion;
  if (typeof i === "string") {
    if (opener) lightboxOpener = opener;
    resetLightboxTransform(false);
    setLightboxNavigationReady(false);
    lbTouchOnImage = false;
    lbTouchCanNavigate = false;
    document.body.style.overflow = "hidden";
    document.documentElement.classList.add("lightbox-open");
    $("lbImg").src = i;
    $("lbImg").alt = caption || "图片预览";
    $("lbImg").classList.remove("lb-preview");
    $("lbImg").classList.add("lb-full");
    $("lbCounter").style.display = "none";
    $("lbPrev").style.display = "none";
    $("lbNext").style.display = "none";
    syncLightboxSourceAction(null);
    if ($("lbStatus")) $("lbStatus").style.display = "none";
    $("lightbox").classList.add("open");
    $("lightbox").setAttribute("aria-hidden", "false");
    $("lbClose").focus();
    return;
  }
  const idx = Number(i);
  if (isNaN(idx) || idx < 0 || idx >= images.length) return;
  if (opener) lightboxOpener = opener;
  resetLightboxTransform(false);
  setLightboxNavigationReady(false);
  lbTouchOnImage = false;
  lbTouchCanNavigate = false;
  document.body.style.overflow = "hidden";
  document.documentElement.classList.add("lightbox-open");
  lbIndex = idx;
  const item = images[idx];
  const targetUrl = item.url;
  const targetPlaceholder = placeholderUrl || item.thumbUrl || "";

  // 1. 按页面上下文设置来源跳转；来源仅在相册页新标签页打开。
  syncLightboxSourceAction(item);

  $("lbImg").alt = item.caption || "归档图片";

  // 2. 优先使用当前已加载的缩略图立即占位展示（0ms秒开，彻底杜绝上一张旧图残留与黑屏等待）
  if (targetPlaceholder) {
    $("lbImg").src = targetPlaceholder;
    $("lbImg").classList.add("lb-preview");
    $("lbImg").classList.remove("lb-full");
  } else {
    $("lbImg").removeAttribute("src");
    $("lbImg").classList.remove("lb-preview", "lb-full");
  }

  // 3. 后台加载原图并平滑替换，确保 100% 触发且无事件竞态遗漏
  if (targetUrl) {
    if (targetUrl !== targetPlaceholder && $("lbStatus")) {
      $("lbStatus").innerHTML = '<span class="sync-icon" style="display:inline-block;animation:spin 1s linear infinite;">🔄</span> 正在加载高清原图...';
      $("lbStatus").style.display = "inline-flex";
    }

    const preloader = new Image();
    const onDone = () => {
      if (currentVersion !== lbImageLoadVersion) return;
      $("lbImg").src = targetUrl;
      $("lbImg").classList.remove("lb-preview");
      $("lbImg").classList.add("lb-full");
      setLightboxNavigationReady(true);
      if ($("lbStatus") && targetUrl !== targetPlaceholder) {
        $("lbStatus").innerHTML = '✓ 已加载高清原图';
        setTimeout(() => {
          if (currentVersion === lbImageLoadVersion && $("lbStatus")) {
            $("lbStatus").style.display = "none";
          }
        }, 1200);
      } else if ($("lbStatus")) {
        $("lbStatus").style.display = "none";
      }
    };

    preloader.onload = onDone;
    preloader.onerror = () => {
      if (currentVersion !== lbImageLoadVersion) return;
      // 原图失败时仍保留当前缩略图，但不再把失败的加载状态当成切图竞态。
      setLightboxNavigationReady(true);
      if ($("lbStatus")) {
        $("lbStatus").innerHTML = '⚠️ 原图加载受阻，当前显示预览图';
        setTimeout(() => {
          if (currentVersion === lbImageLoadVersion && $("lbStatus")) {
            $("lbStatus").style.display = "none";
          }
        }, 2500);
      }
    };

    // 先绑定事件回调再赋值 src，杜绝内存缓存同步完成导致事件丢失。
    preloader.src = targetUrl;
    if (preloader.complete && preloader.naturalWidth > 0) {
      onDone();
    }
  } else {
    // 没有独立原图地址时，当前缩略图就是唯一可用图片；仍允许正常切图。
    setLightboxNavigationReady(true);
  }

  if (images.length > 1) {
    $("lbCounter").style.display = "";
    $("lbCounter").textContent = (idx + 1) + " / " + images.length;
  } else {
    $("lbCounter").style.display = "none";
  }
  $("lightbox").classList.add("open");
  $("lightbox").setAttribute("aria-hidden", "false");
  $("lbClose").focus();
}
function closeLightbox() {
  const box = $("lightbox");
  if (!box.classList.contains("open")) return;
  // Android Chrome 会在 touchend 后补发一次 click；灯箱若已关闭，该 click
  // 会落到下面的相册卡片，造成“点击背景却打开另一张图”。仅在触摸关闭窗口
  // 的短时间内拦截下一次合成 click，不影响键盘或正常鼠标操作。
  if (Date.now() - lbLastTouchEndTime < 700) {
    lbSuppressClickUntil = Date.now() + 700;
  }
  box.classList.remove("open");
  box.setAttribute("aria-hidden", "true");
  if ($("blogReader") && $("blogReader").style.display !== "none") {
    document.body.style.overflow = "hidden";
  } else {
    document.body.style.overflow = "";
  }
  document.documentElement.classList.remove("lightbox-open");
  resetLightboxTransform(false);
  setLightboxNavigationReady(false);
  lbTouchOnImage = false;
  lbTouchCanNavigate = false;
  resetMobileViewport();
  ++lbImageLoadVersion;
  if ($("lbImg")) {
    $("lbImg").removeAttribute("src");
    $("lbImg").classList.remove("lb-preview", "lb-full");
  }
  if ($("lbStatus")) $("lbStatus").style.display = "none";
  if (lightboxOpener && document.contains(lightboxOpener)) lightboxOpener.focus();
  lightboxOpener = null;
  lbContext = "gallery";
}
function lbMove(delta) {
  if (!lbImageReady) return;
  const next = lbIndex + delta;
  if (next < 0 || next >= images.length) return;
  resetLightboxTransform(false);
  openLightbox(next);
}

const lbBox = $("lightbox");
if (lbBox) {
  lbBox.addEventListener("touchstart", (e) => {
    if (!lbBox.classList.contains("open")) return;
    if (e.target.closest("#lbActions, #lbPrev, #lbNext")) {
      lbTouchOnImage = false;
      lbTouchCanNavigate = false;
      return;
    }
    // 只有命中真实 <img> 元素且当前图片已加载完成，才允许缩放、拖拽或左右切图；
    // 灯箱其它空白区域始终是“返回相册”的安全点击区。lbStage 本身不接收指针事件，
    // 这样 Chrome Android 桌面站点在图片加载期间也不会把空白误判为图片。
    const image = $("lbImg");
    const firstTouch = e.touches[0];
    const pointTarget = firstTouch ? document.elementFromPoint(firstTouch.clientX, firstTouch.clientY) : null;
    lbTouchOnImage = e.target === image && pointTarget === image;
    lbTouchCanNavigate = lbTouchOnImage && lbImageReady;

    if (e.touches.length === 2) {
      lbIsPinching = lbTouchCanNavigate;
      lbIsDragging = false;
      lbMoved = lbTouchCanNavigate;
      lbStartDist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY
      );
      lbStartScale = lbScale;
      lbStartPanX = lbPanX;
      lbStartPanY = lbPanY;
      if (lbSingleTapTimer) {
        clearTimeout(lbSingleTapTimer);
        lbSingleTapTimer = null;
      }
    } else if (e.touches.length === 1) {
      lbIsPinching = false;
      lbStartX = e.touches[0].clientX;
      lbStartY = e.touches[0].clientY;
      lbStartPanX = lbPanX;
      lbStartPanY = lbPanY;
      lbTouchStartTime = Date.now();
      lbMoved = false;
      lbIsDragging = lbTouchCanNavigate && (lbScale > 1.05);
    }
  }, { passive: false });

  lbBox.addEventListener("touchmove", (e) => {
    if (!lbBox.classList.contains("open")) return;
    if (e.target.closest("#lbActions, #lbPrev, #lbNext")) return;

    // 关键：杜绝移动端浏览器对底层页面的全局视口缩放与滚动
    e.preventDefault();

    if (!lbTouchCanNavigate) return;

    if (lbIsPinching && e.touches.length === 2) {
      const curDist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY
      );
      if (lbStartDist > 0) {
        const factor = curDist / lbStartDist;
        lbScale = Math.min(Math.max(lbStartScale * factor, 0.85), 4.5);
        applyLightboxTransform(false);
      }
    } else if (e.touches.length === 1) {
      const dx = e.touches[0].clientX - lbStartX;
      const dy = e.touches[0].clientY - lbStartY;
      if (Math.hypot(dx, dy) > 8) {
        lbMoved = true;
      }
      if (lbIsDragging) {
        lbPanX = lbStartPanX + dx;
        lbPanY = lbStartPanY + dy;
        applyLightboxTransform(false);
      }
    }
  }, { passive: false });

  lbBox.addEventListener("touchend", (e) => {
    if (!lbBox.classList.contains("open")) return;
    if (e.target.closest("#lbActions, #lbPrev, #lbNext")) return;
    lbLastTouchEndTime = Date.now();

    if (lbIsPinching) {
      if (e.touches.length === 0) {
        lbIsPinching = false;
        if (lbScale < 1.05) {
          resetLightboxTransform(true);
        } else if (lbScale > 4.0) {
          lbScale = 4.0;
          clampLightboxPan(true);
        } else {
          clampLightboxPan(true);
        }
      }
      return;
    }

    if (e.touches.length === 0) {
      if (!lbTouchOnImage) {
        // 空白区域的轻微横向位移不能被误判为上一张/下一张。
        lbIsDragging = false;
        closeLightbox();
        lbTouchOnImage = false;
        return;
      }
      if (!lbTouchCanNavigate) {
        // 图片仍在加载时，点击图片本身不关闭、不切换，等待当前图完成即可。
        lbIsDragging = false;
        lbTouchOnImage = false;
        lbTouchCanNavigate = false;
        return;
      }
      if (!lbMoved) {
        // 轻触点击识别
        const touch = e.changedTouches[0];
        const isBackdrop = (e.target === lbBox);
        if (isBackdrop) {
          if (lbSingleTapTimer) {
            clearTimeout(lbSingleTapTimer);
            lbSingleTapTimer = null;
          }
          closeLightbox();
          return;
        }

        const now = Date.now();
        if (now - lbLastTapTime < 300) {
          // 双击快速缩放 / 复位
          if (lbSingleTapTimer) {
            clearTimeout(lbSingleTapTimer);
            lbSingleTapTimer = null;
          }
          lbLastTapTime = 0;
          if (lbScale > 1.2) {
            resetLightboxTransform(true);
          } else {
            zoomLightboxAtPoint(touch ? touch.clientX : 0, touch ? touch.clientY : 0, 2.5);
          }
        } else {
          // 单击图片：延迟 240ms，若无后续点击则关闭灯箱回到相册
          lbLastTapTime = now;
          lbSingleTapTimer = setTimeout(() => {
            lbSingleTapTimer = null;
            closeLightbox();
          }, 240);
        }
      } else if (lbIsDragging) {
        lbIsDragging = false;
        clampLightboxPan(true);
      } else if (lbScale <= 1.05) {
        // 1x 状态下单指滑动切图与下拉关闭
        const dx = e.changedTouches[0].clientX - lbStartX;
        const dy = e.changedTouches[0].clientY - lbStartY;
        const dt = Date.now() - lbTouchStartTime;
        if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5 && dt < 400) {
          if (dx < 0) lbMove(1);
          else lbMove(-1);
        } else if (dy > 120 && Math.abs(dy) > Math.abs(dx) * 1.5 && dt < 400) {
          closeLightbox();
        }
      }
      lbTouchOnImage = false;
      lbTouchCanNavigate = false;
    }
  }, { passive: false });

  lbBox.addEventListener("touchcancel", () => {
    lbTouchOnImage = false;
    lbTouchCanNavigate = false;
    if (lbScale < 1.05) resetLightboxTransform(true);
    else clampLightboxPan(true);
  });

  lbBox.addEventListener("gesturestart", (e) => e.preventDefault());
  lbBox.addEventListener("gesturechange", (e) => e.preventDefault());
  lbBox.addEventListener("gestureend", (e) => e.preventDefault());
}

// 必须使用捕获阶段：合成 click 的目标已经是灯箱下面的相册卡片，事件不会再经过
// #lightbox 自身，所以仅在灯箱上的 click 监听器里无法阻止穿透。
document.addEventListener("click", (e) => {
  if (Date.now() > lbSuppressClickUntil) return;
  lbSuppressClickUntil = 0;
  e.preventDefault();
  e.stopPropagation();
}, true);

window.addEventListener("resize", () => {
  if ($("lightbox") && $("lightbox").classList.contains("open")) {
    clampLightboxPan(false);
  }
});

$("lightbox").addEventListener("click", (e) => {
  if (Date.now() - lbLastTouchEndTime < 500) return;
  // 操作栏与左右箭头是交互控件；仅灯箱背景或真实图片本身可以关闭。
  // stage 可能在部分移动浏览器中成为事件目标，不能把它误当成背景，
  // 否则加载中的原图点击会把事件继续交给底层相册卡片。
  const interactive = e.target.closest("#lbActions, #lbPrev, #lbNext");
  const onImage = e.target === $("lbImg");
  const isBackdrop = e.target === e.currentTarget;
  if (!interactive && (isBackdrop || onImage)) closeLightbox();
});

if ($("lbImg")) {
  $("lbImg").addEventListener("dblclick", (e) => {
    e.stopPropagation();
    if (lbScale > 1.2) {
      resetLightboxTransform(true);
    } else {
      zoomLightboxAtPoint(e.clientX, e.clientY, 2.5);
    }
  });
}

$("lightbox").addEventListener("wheel", (e) => {
  if (!$("lightbox").classList.contains("open")) return;
  if (e.target.closest("#lbActions")) return;
  e.preventDefault();
  const delta = e.deltaY < 0 ? 0.25 : -0.25;
  const nextScale = Math.min(Math.max(lbScale + delta, 1), 4.5);
  if (nextScale <= 1.02) {
    resetLightboxTransform(true);
  } else {
    lbScale = nextScale;
    clampLightboxPan(true);
  }
}, { passive: false });
if ($("lbActions")) {
  $("lbActions").addEventListener("click", (e) => e.stopPropagation());
}

$("lbClose").addEventListener("click", closeLightbox);
$("lbPrev").addEventListener("click", (e) => { e.stopPropagation(); lbMove(-1); });
$("lbNext").addEventListener("click", (e) => { e.stopPropagation(); lbMove(1); });
document.addEventListener("keydown", (e) => {
  // 1. 灯箱模式优先处理
  if ($("lightbox").classList.contains("open")) {
    if (e.key === "Escape") closeLightbox();
    if (e.key === "ArrowLeft") lbMove(-1);
    if (e.key === "ArrowRight") lbMove(1);
    if (e.key === "Tab") {
      const focusable = [$("lbSourceBtn"), $("lbClose"), $("lbPrev"), $("lbNext")].filter(el => el && el.style.display !== "none" && !el.disabled);
      if (focusable.length) {
        const index = focusable.indexOf(document.activeElement);
        e.preventDefault();
        focusable[(index + (e.shiftKey ? focusable.length - 1 : 1)) % focusable.length].focus();
      }
    }
    return;
  }

  // 2. 如果焦点在输入框/文本域，不触发全局热键（Esc 除外）
  const isInput = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
  if (isInput) {
    if (e.key === "Escape") {
      document.activeElement.blur();
    }
    return;
  }

  // 3. 全局键盘热键
  if (curMode === "msg" && searchQuery && (e.key === "[" || e.key === "]")) return;
  if (e.key === "[") {
    e.preventDefault();
    $("prevMonth").click();
    showToast("📅 切换至上一月");
  } else if (e.key === "]") {
    e.preventDefault();
    $("nextMonth").click();
    showToast("📅 切换至下一月");
  } else if (e.key === "/") {
    e.preventDefault();
    $("searchBox").focus();
    $("searchBox").select();
    showToast("🔍 聚焦搜索框 (按 Esc 退出)");
  }
});


// ── 控件 ─────────────────────────────────────────
// ── 复合筛选协同更新（月份选择器、日历与消息列表全同步） ─────────────
async function refreshFilteredView() {
  page = 1;
  resetContent();
  syncHash();
  // 并行更新月份下拉框计数值与日历标记
  await Promise.all([
    loadMonths(true),
    loadCalendar(),
  ]);
  if (searchQuery) {
    startSearch(searchQuery, false);
  } else {
    await loadPage();
  }
}

function syncFavoriteButton(msg, button) {
  if (!button) return;
  const isFavorite = Boolean(msg.is_favorite);
  button.classList.toggle("active", isFavorite);
  button.title = isFavorite ? "取消收藏" : "收藏";
  button.setAttribute("aria-label", button.title);
  button.setAttribute("aria-pressed", isFavorite ? "true" : "false");
  const icon = button.querySelector(".btn-icon");
  if (icon) icon.textContent = isFavorite ? "⭐" : "☆";
}

function findTimelineBubble(messageId) {
  const wanted = String(messageId);
  return Array.from($("timeline").children).find((node) =>
    node.classList.contains("bubble") && node.dataset.msgId === wanted
  ) || null;
}

function captureTimelineAnchor(excludedMessageId = "") {
  const excluded = excludedMessageId === "" ? "" : String(excludedMessageId);
  for (const bubble of $("timeline").querySelectorAll(".bubble[data-msg-id]")) {
    if (bubble.dataset.msgId === excluded) continue;
    const rect = bubble.getBoundingClientRect();
    if (rect.bottom > 0 && rect.top < window.innerHeight) {
      return { id: bubble.dataset.msgId, top: rect.top, scrollY: window.scrollY };
    }
  }
  return { id: "", top: 0, scrollY: window.scrollY };
}

function applyTimelineAnchor(anchor, expectedContentVersion) {
  if (!anchor || expectedContentVersion !== contentVersion) return;
  const bubble = anchor.id ? findTimelineBubble(anchor.id) : null;
  let top = anchor.scrollY;
  if (bubble) {
    const rect = bubble.getBoundingClientRect();
    top = window.scrollY + rect.top - anchor.top;
  }
  try {
    window.scrollTo({ top: Math.max(0, top), behavior: "instant" });
  } catch (_) {
    window.scrollTo(0, Math.max(0, top));
  }
}

async function restoreTimelineAnchor(anchor, expectedContentVersion = contentVersion) {
  if (!anchor) return;
  const nextFrame = () => new Promise((resolve) => {
    if (typeof window.requestAnimationFrame === "function") window.requestAnimationFrame(resolve);
    else window.setTimeout(resolve, 0);
  });
  await nextFrame();
  applyTimelineAnchor(anchor, expectedContentVersion);
  await nextFrame();
  applyTimelineAnchor(anchor, expectedContentVersion);
}

function removeFavoriteTimelineBubble(messageId) {
  const bubble = findTimelineBubble(messageId);
  const anchor = captureTimelineAnchor(messageId);
  if (!bubble) return { bubble: null, anchor };

  const timeline = $("timeline");
  const nextSibling = bubble.nextSibling;
  const separator = bubble.previousElementSibling && bubble.previousElementSibling.classList.contains("day-sep")
    ? bubble.previousElementSibling
    : null;
  clearArchiveMediaObservers(bubble);
  bubble.remove();

  let removedSeparator = null;
  if (separator && (!separator.nextElementSibling || separator.nextElementSibling.classList.contains("day-sep"))) {
    removedSeparator = separator;
    separator.remove();
  }
  return { bubble, separator: removedSeparator, nextSibling, anchor, timeline };
}

function restoreFavoriteTimelineBubble(removal) {
  if (!removal || !removal.bubble || !removal.timeline) return;
  const { bubble, separator, nextSibling, timeline } = removal;
  const before = nextSibling && nextSibling.parentNode === timeline ? nextSibling : null;
  if (separator) timeline.insertBefore(separator, before);
  timeline.insertBefore(bubble, before);
  bubble.querySelectorAll("video, audio").forEach(observeArchiveMedia);
}

function makeMessageBubbleForReconcile(msg) {
  const fragment = document.createDocumentFragment();
  const previousLastDay = lastDay;
  lastDay = fmtDay(msg.published_at);
  renderBubble(msg, fragment, true);
  lastDay = previousLastDay;
  return fragment.firstElementChild;
}

function rebuildMessageImageIndex(bubbles) {
  images = [];
  for (const bubble of bubbles) {
    const msg = bubble.__archiveMessage;
    if (!msg) continue;
    for (const image of bubble.querySelectorAll("img[data-lb]")) {
      images.push({
        url: image.getAttribute("src") || image.src,
        caption: (msg.text || "").slice(0, 80),
        source: "message",
        messageId: msg.id,
        memberName: msg.member_name || curMember,
        memberDir: msg.member_dir || curMember,
        year: msg.year || (curYM && curYM.year),
        month: msg.month || (curYM && curYM.month),
      });
      image.dataset.lb = String(images.length - 1);
    }
  }
}

function reconcileFavoriteTimelineMessages(messages) {
  const timeline = $("timeline");
  const existingById = new Map();
  const measuredHeights = new Map();
  const duplicateBubbles = [];
  for (const node of Array.from(timeline.children)) {
    if (!node.classList.contains("bubble") || !node.dataset.msgId) continue;
    const id = node.dataset.msgId;
    const height = node.getBoundingClientRect().height;
    if (Number.isFinite(height) && height > 0) measuredHeights.set(id, height);
    if (existingById.has(id)) duplicateBubbles.push(node);
    else existingById.set(id, node);
  }

  const desiredBubbles = [];
  const newlyCreatedBubbles = [];
  const desiredIds = new Set();
  for (const msg of messages) {
    const id = String(msg.id);
    desiredIds.add(id);
    let bubble = existingById.get(id);
    if (bubble) {
      const existingMessage = bubble.__archiveMessage || msg;
      Object.assign(existingMessage, msg);
      bubble.__archiveMessage = existingMessage;
      const measuredHeight = measuredHeights.get(id);
      if (measuredHeight) bubble.style.containIntrinsicSize = measuredHeight + "px";
      syncFavoriteButton(existingMessage, bubble.querySelector(".fav-btn"));
    } else {
      bubble = makeMessageBubbleForReconcile(msg);
      newlyCreatedBubbles.push(bubble);
    }
    desiredBubbles.push(bubble);
  }

  for (const bubble of duplicateBubbles) {
    clearArchiveMediaObservers(bubble);
    bubble.remove();
  }
  for (const [id, bubble] of existingById) {
    if (desiredIds.has(id)) continue;
    clearArchiveMediaObservers(bubble);
    bubble.remove();
  }
  for (const node of Array.from(timeline.children)) {
    if (node.classList.contains("day-sep")) node.remove();
  }

  // 对页面边界新增的卡片只做插入；已存在的 bubble 节点保持原样，保留虚拟化测量缓存。
  let cursor = timeline.firstElementChild;
  for (const bubble of desiredBubbles) {
    if (bubble === cursor) cursor = cursor.nextElementSibling;
    else timeline.insertBefore(bubble, cursor);
  }

  let previousDay = "";
  for (const bubble of desiredBubbles) {
    const msg = bubble.__archiveMessage;
    const day = fmtDay(msg.published_at);
    if (day !== previousDay) {
      timeline.insertBefore(createMessageDaySeparator(msg), bubble);
      previousDay = day;
    }
  }
  lastDay = previousDay;
  stabilizeTimelineBubbleIntrinsicSizes(newlyCreatedBubbles);
  rebuildMessageImageIndex(desiredBubbles);
}

async function waitForFavoriteTimelinePageIdle(expectedContentVersion) {
  while (pageLoading) {
    if (expectedContentVersion !== contentVersion) return false;
    await new Promise((resolve) => window.setTimeout(resolve, 16));
  }
  return expectedContentVersion === contentVersion;
}

async function refreshFavoriteTimelineInPlace(expectedContentVersion = contentVersion) {
  if (expectedContentVersion !== contentVersion || !isFavFilter || curMode !== "msg") return false;
  setFavoriteTimelineSyncState("syncing");
  if (!(await waitForFavoriteTimelinePageIdle(expectedContentVersion))) return false;

  const requestedPages = [...loadedMessagePages].filter((value) => Number.isInteger(value) && value >= 1).sort((a, b) => a - b);
  if (!requestedPages.length) {
    setFavoriteTimelineSyncState("error");
    showToast("收藏筛选同步失败，点击“加载更多”重试：没有可同步的已加载页", "error");
    return false;
  }

  const controller = new AbortController();
  favoriteTimelineAbort = controller;
  try {
    const results = await Promise.all(requestedPages.map(async (pageNumber) => ({
      pageNumber,
      data: await api(buildMessageUrl(pageNumber), { signal: controller.signal }),
    })));
    if (expectedContentVersion !== contentVersion || favoriteTimelineSyncState !== "syncing") return false;
    const failed = results.find(({ data }) => !data || !data.ok);
    if (failed) {
      const detail = failed.data && Array.isArray(failed.data.errors) ? failed.data.errors.join("；") : "消息接口返回无效数据";
      throw new Error(detail || "消息接口返回无效数据");
    }

    const pageCounts = new Set(results.map(({ data }) => Number(data.total_pages) || totalPages));
    if (pageCounts.size > 1) throw new Error("分页结果发生变化");
    const refreshedTotalPages = Math.max(1, [...pageCounts][0] || totalPages);
    const messages = [];
    const seenIds = new Set();
    for (const { pageNumber, data } of results) {
      if (pageNumber > refreshedTotalPages) continue;
      for (const msg of data.messages || []) {
        if (!msg || msg.id === undefined || msg.id === null || String(msg.id) === "") {
          throw new Error("分页结果缺少消息 ID");
        }
        const id = String(msg.id);
        if (favoriteTimelineSyncTargetId && id === favoriteTimelineSyncTargetId) {
          throw new Error("取消收藏结果尚未同步到列表");
        }
        if (seenIds.has(id)) throw new Error("分页结果包含重复消息");
        seenIds.add(id);
        messages.push(msg);
      }
    }

    const validPages = requestedPages.filter((pageNumber) => pageNumber <= refreshedTotalPages);
    totalPages = refreshedTotalPages;
    loadedMessagePages = new Set(validPages);
    page = validPages.length ? validPages[validPages.length - 1] : 1;
    const statsPage = results.find(({ pageNumber }) => pageNumber === 1) || results[0];
    if (statsPage) updateMessageStats(statsPage.data, 1);
    reconcileFavoriteTimelineMessages(messages);
    $("emptyHint").hidden = messages.length > 0;
    $("loadMore").hidden = page >= totalPages;
    await restoreTimelineAnchor(favoriteTimelineSyncAnchor, expectedContentVersion);
    setFavoriteTimelineSyncState("idle");
    favoriteTimelineSyncAnchor = null;
    favoriteTimelineSyncTargetId = "";
    return true;
  } catch (error) {
    if (expectedContentVersion === contentVersion && favoriteTimelineSyncState === "syncing") {
      setFavoriteTimelineSyncState("error");
      showToast("收藏筛选同步失败，点击“加载更多”重试：" + error.message, "error");
    }
    return false;
  } finally {
    if (favoriteTimelineAbort === controller) favoriteTimelineAbort = null;
  }
}

// ── 消息收藏互动控制（仅登录用户可见与操作） ─────────────────
async function toggleMessageFavorite(msg, btn) {
  if (!window._isLoggedIn || favoriteTimelineSyncState !== "idle") return;
  const currentVal = Boolean(msg.is_favorite);
  const newVal = !currentVal;
  const expectedContentVersion = contentVersion;
  const shouldSyncFavoriteTimeline = currentVal && !newVal && isFavFilter && curMode === "msg";
  const removal = shouldSyncFavoriteTimeline ? removeFavoriteTimelineBubble(msg.id) : null;
  if (removal) {
    favoriteTimelineSyncAnchor = removal.anchor;
    favoriteTimelineSyncTargetId = String(msg.id);
    setFavoriteTimelineSyncState("syncing");
  }

  btn.classList.add("anim-pop");
  setTimeout(() => btn.classList.remove("anim-pop"), 400);

  msg.is_favorite = newVal;
  btn.disabled = true;
  syncFavoriteButton(msg, btn);

  try {
    const interactionRequest = api("/api/archive/message/interaction", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message_id: msg.id,
        member: curMember || msg.member || "",
        action: "favorite",
        value: newVal,
      }),
    });
    if (removal) await restoreTimelineAnchor(removal.anchor, expectedContentVersion);
    const res = await interactionRequest;
    if (res && res.ok) {
      msg.is_favorite = Boolean(res.is_favorite);
      syncFavoriteButton(msg, btn);
      showToast(newVal ? "⭐ 已加入收藏" : "已取消收藏", "ok");
      // 实时同步更新月份选择器条数与日历标记，清空旧缓存
      msgCalendarCache.clear();
      memberMonthsCache.clear();
      loadMonths(true);
      loadCalendar();
      if (removal && expectedContentVersion === contentVersion && isFavFilter && !msg.is_favorite) {
        await refreshFavoriteTimelineInPlace(expectedContentVersion);
      } else if (removal && expectedContentVersion === contentVersion) {
        restoreFavoriteTimelineBubble(removal);
        await restoreTimelineAnchor(removal.anchor, expectedContentVersion);
        favoriteTimelineSyncAnchor = null;
        favoriteTimelineSyncTargetId = "";
        setFavoriteTimelineSyncState("idle");
      }
      btn.disabled = false;
    } else {
      msg.is_favorite = currentVal;
      syncFavoriteButton(msg, btn);
      btn.disabled = false;
      if (removal && expectedContentVersion === contentVersion) {
        restoreFavoriteTimelineBubble(removal);
        await restoreTimelineAnchor(removal.anchor, expectedContentVersion);
        favoriteTimelineSyncAnchor = null;
        favoriteTimelineSyncTargetId = "";
        setFavoriteTimelineSyncState("idle");
      }
      showToast("操作失败：" + ((res && res.errors) ? res.errors.join("；") : "网络异常"), "error");
    }
  } catch (e) {
    msg.is_favorite = currentVal;
    syncFavoriteButton(msg, btn);
    btn.disabled = false;
    if (removal && expectedContentVersion === contentVersion) {
      restoreFavoriteTimelineBubble(removal);
      await restoreTimelineAnchor(removal.anchor, expectedContentVersion);
      favoriteTimelineSyncAnchor = null;
      favoriteTimelineSyncTargetId = "";
      setFavoriteTimelineSyncState("idle");
    }
    showToast("操作失败：" + e.message, "error");
  }
}

function initInteractionChips() {
  const chipFav = $("chipFav");
  if (chipFav) {
    chipFav.addEventListener("click", () => {
      isFavFilter = !isFavFilter;
      chipFav.classList.toggle("active", isFavFilter);
      refreshFilteredView();
    });
  }
}

function initTypeChips() {
  const box = $("typeChips");
  for (const [val, label] of TYPES) {
    const b = document.createElement("button");
    b.className = "chip" + (val === curType ? " active" : "");
    b.textContent = label;
    b.addEventListener("click", () => {
      curType = val;
      box.querySelectorAll(".chip").forEach((c, i) => c.classList.toggle("active", TYPES[i][0] === val));
      refreshFilteredView();
    });
    box.appendChild(b);
  }
}

function initMessageOrder() {
  document.querySelectorAll("#messageOrderToggle [data-order]").forEach((button) => {
    button.onclick = () => setMessageOrder(button.dataset.order);
  });
  syncMessageOrderControls();
}

$("monthSelect").addEventListener("change", () => {
  if (curMode === "msg" && searchQuery) return;
  const [y, m] = $("monthSelect").value.split("-").map(Number);
  selectMonth(y, m);
});
$("prevMonth").addEventListener("click", () => {
  navigateAdjacentMonth(1);
});
$("nextMonth").addEventListener("click", () => {
  navigateAdjacentMonth(-1);
});
$("prevMonthBottom").addEventListener("click", () => {
  navigateAdjacentMonth(1, { scrollToTop: true });
});
$("nextMonthBottom").addEventListener("click", () => {
  navigateAdjacentMonth(-1, { scrollToTop: true });
});
$("loadMore").addEventListener("click", () => {
  if (curMode !== "msg") return;
  if (favoriteTimelineSyncState === "error") {
    refreshFavoriteTimelineInPlace(contentVersion);
    return;
  }
  if (favoriteTimelineSyncState !== "idle") return;
  if (pageLoading || page >= totalPages) return;
  page++;
  loadPage();
});
$("calendarToggle").addEventListener("click", () => {
  const side = $("archiveSide");
  const expanded = side.classList.toggle("expanded");
  $("calendarToggle").setAttribute("aria-expanded", String(expanded));
  $("calendarToggle").textContent = expanded ? "▾ 收起日期跳转" : "▦ 按日期跳转";
});

// ── 回到顶部 ─────────────────────────────────────
const backTop = $("backTop");

function handleBackTopScroll() {
  if (backTop.classList.contains('force-hide')) return;
  if ($("blogReader").style.display === "") {
    backTop.classList.toggle("show", $("blogReader").scrollTop > 400);
  } else {
    backTop.classList.toggle("show", window.scrollY > 400);
  }
}

window.addEventListener("scroll", handleBackTopScroll, { passive: true });
$("blogReader").addEventListener("scroll", handleBackTopScroll, { passive: true });

backTop.addEventListener("click", () => {
  if ($("blogReader").style.display === "") {
    $("blogReader").scrollTo({ top: 0, behavior: "smooth" });
  } else {
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
});
initInfiniteScroll();


function _updateAdminUI(isAdmin) {
  window._isArchiveAdmin = !!isAdmin;
  const tabLetter = $("tabLetter");
  if (tabLetter) {
    tabLetter.hidden = !isAdmin;
    tabLetter.style.display = isAdmin ? "inline-flex" : "none";
  }
  const adminIds = ["archiveToolsDropdown", "btnArchiveMember", "btnArchiveMessage"];
  adminIds.forEach(id => {
    const el = $(id);
    if (el) {
      el.hidden = !isAdmin;
      el.style.display = isAdmin ? (el.classList.contains("header-dropdown") ? "inline-block" : "inline-flex") : "none";
    }
  });
}

// ── 成员工具下拉菜单（桌面端下拉 / 移动端底部 Action Sheet 抽屉） ────────────────
const archiveDropdownEl = $("archiveToolsDropdown");
const archiveBtnEl = $("btnArchiveMenu");
const archiveSheetEl = $("archiveToolsSheet");
const closeArchiveSheet = () => {
  if (archiveSheetEl) archiveSheetEl.style.display = "none";
};

if (archiveBtnEl) {
  archiveBtnEl.addEventListener("click", (e) => {
    e.stopPropagation();
    if (window.innerWidth <= 768) {
      if (archiveSheetEl) archiveSheetEl.style.display = "flex";
    } else if (archiveDropdownEl) {
      archiveDropdownEl.classList.toggle("open");
    }
  });
}

if (archiveDropdownEl) {
  document.addEventListener("click", (e) => {
    if (!archiveDropdownEl.contains(e.target)) {
      archiveDropdownEl.classList.remove("open");
    }
  });
}

if ($("archiveToolsBackdrop")) $("archiveToolsBackdrop").addEventListener("click", closeArchiveSheet);
if ($("sheetBtnCancel")) $("sheetBtnCancel").addEventListener("click", closeArchiveSheet);
if ($("sheetBtnArchiveMember")) {
  $("sheetBtnArchiveMember").addEventListener("click", () => {
    closeArchiveSheet();
    promptArchiveGroups();
  });
}
if ($("sheetBtnArchiveMessage")) {
  $("sheetBtnArchiveMessage").addEventListener("click", () => {
    closeArchiveSheet();
    promptArchiveMessage();
  });
}

// ── 成员快捷下拉选择器与横向滚动控制 ───────────────
if ($("btnMemberDropdown")) {
  $("btnMemberDropdown").addEventListener("click", (e) => {
    e.stopPropagation();
    toggleMemberPopover();
  });
}
document.addEventListener("click", (e) => {
  const wrap = $("memberDropdownWrap");
  if (wrap && !wrap.contains(e.target)) {
    closeMemberPopover();
  }
});
if ($("memberSearchInput")) {
  $("memberSearchInput").addEventListener("input", (e) => {
    const val = e.target.value;
    if ($("btnMemberSearchClear")) $("btnMemberSearchClear").style.display = val ? "block" : "none";
    renderMemberPopover(val);
  });
}
if ($("btnMemberSearchClear")) {
  $("btnMemberSearchClear").addEventListener("click", () => {
    $("memberSearchInput").value = "";
    $("btnMemberSearchClear").style.display = "none";
    renderMemberPopover("");
    $("memberSearchInput").focus();
  });
}
document.querySelectorAll(".popover-expand-all").forEach((control) => {
  control.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    expandPopoverGroups(control.dataset.popoverScope || "");
  });
});
// ── 博客三坂分组分段控制器点击事件 ───────────────
document.querySelectorAll("#blogGroupSegment .seg-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    const k = btn.dataset.key;
    if (k) selectBlogGroup(k);
  });
});

// ── 博客作者下拉选择器控制 ───────────────
if ($("btnBlogAuthorDropdown")) {
  $("btnBlogAuthorDropdown").addEventListener("click", (e) => {
    e.stopPropagation();
    toggleBlogAuthorPopover();
  });
}
document.addEventListener("click", (e) => {
  const wrap = $("blogAuthorDropdownWrap");
  if (wrap && !wrap.contains(e.target)) {
    closeBlogAuthorPopover();
  }
});
if ($("blogAuthorSearchInput")) {
  $("blogAuthorSearchInput").addEventListener("input", (e) => {
    const val = e.target.value;
    if ($("btnBlogAuthorSearchClear")) $("btnBlogAuthorSearchClear").style.display = val ? "block" : "none";
    renderBlogAuthorPopover(val);
  });
}
if ($("btnBlogAuthorSearchClear")) {
  $("btnBlogAuthorSearchClear").addEventListener("click", () => {
    $("blogAuthorSearchInput").value = "";
    $("btnBlogAuthorSearchClear").style.display = "none";
    renderBlogAuthorPopover("");
    $("blogAuthorSearchInput").focus();
  });
}

// ── 登录状态 ─────────────────────────────────────
window._isLoggedIn = false;
window._canDownloadBlogCard = false;
let _authInitPromise = null;
let _authRequestVersion = 0;
let _authRefreshInFlight = false;
let _archiveAuthInvalidatedForLogout = false;

function isArchiveAuthRequestCurrent(requestVersion) {
  return requestVersion === _authRequestVersion && !_archiveAuthInvalidatedForLogout;
}

function invalidateArchiveAuthRequestsForLogout() {
  _archiveAuthInvalidatedForLogout = true;
  _authRequestVersion += 1;
  _authInitPromise = null;
  _authRefreshInFlight = false;
  hideArchiveHomeWhileIdentityIsUnconfirmed();
}

function resumeArchiveAuthAfterLogoutFailure() {
  _archiveAuthInvalidatedForLogout = false;
  _authInitPromise = null;
  _authRefreshInFlight = false;
}

function hideArchiveHomeWhileIdentityIsUnconfirmed() {
  _homeRequestVersion += 1;
  archiveCacheIdentity = null;
  _portalHomeCached = null;
  _portalHomeCacheScopeKey = "";
  setArchiveHomeCacheNotice("");
  if (curMode === "home") {
    const portalContent = $("portalContent");
    const homeSkeleton = $("homeSkeleton");
    if (portalContent) portalContent.style.display = "none";
    if (homeSkeleton) homeSkeleton.classList.add("active");
  }
}

async function initAuth({ refresh = false } = {}) {
  if (_archiveAuthInvalidatedForLogout) return Promise.resolve();
  if (refresh && _authRefreshInFlight && _authInitPromise) return _authInitPromise;
  const previousIdentity = refresh ? (archiveCacheIdentity || lastConfirmedIdentity) : null;
  if (refresh) {
    hideArchiveHomeWhileIdentityIsUnconfirmed();
    _authInitPromise = null;
  }
  if (_authInitPromise) return _authInitPromise;
  const requestVersion = ++_authRequestVersion;
  _authRefreshInFlight = refresh;
  _authInitPromise = (async () => {
    try {
      let me = await (await fetch("/api/auth/me", { cache: "no-store" })).json();
      if (!isArchiveAuthRequestCurrent(requestVersion)) return;
      if (me.auth_enabled && !me.user && me.refresh_available && await silentRefreshToken()) {
        if (!isArchiveAuthRequestCurrent(requestVersion)) return;
        me = await (await fetch("/api/auth/me", { cache: "no-store" })).json();
      }
      if (!isArchiveAuthRequestCurrent(requestVersion)) return;
      setArchiveCacheIdentity(me);
      if (previousIdentity && (!archiveCacheIdentity || previousIdentity.key !== archiveCacheIdentity.key)) {
        clearArchiveHomeCache(previousIdentity);
        clearArchiveReadingScroll(previousIdentity);
      }
      window._canDownloadBlogCard = !!(me.auth_enabled && me.user);
      updateBlogCardDownloadVisibility(window._canDownloadBlogCard);
      const isAdmin = !me.auth_enabled || (me.user && me.user.role === "admin");
      const userCaps = me.user?.capabilities || (isAdmin ? ["archive.blog.translate"] : []);
      window._canTranslateBlog = isAdmin || userCaps.includes("archive.blog.translate");
      window._translationQuota = me.user?.translation_quota || null;
      const adminLink = $("adminLink");
      if (!me.auth_enabled) { 
        window._isLoggedIn = true; 
        const ichips = $("interactionChips");
        if (ichips) { ichips.hidden = false; ichips.style.display = "inline-flex"; }
        _updateAdminUI(true);
        if (adminLink) {
          adminLink.hidden = false;
          adminLink.style.display = "inline-flex";
          adminLink.href = "/";
          adminLink.title = "进入系统管理后台";
          adminLink.innerHTML = "<span>⚙️</span><span>管理后台</span>";
        }
        $("logoutBtn").hidden = true;
        $("logoutBtn").style.display = "none";
        return; 
      }
      if (me.user) {
        window._isLoggedIn = true;
        const ichips = $("interactionChips");
        if (ichips) { ichips.hidden = false; ichips.style.display = "inline-flex"; }
        $("whoami").textContent = me.user.username;
        if ($("userMenuName")) $("userMenuName").textContent = "👤 " + me.user.username;
        if ($("userMenuRole")) {
          let roleText = me.user.role === "admin" ? "系统管理员" : "普通用户";
          if (me.user.role !== "admin" && window._canTranslateBlog) {
            roleText = "普通用户 · 可翻译博客";
          }
          $("userMenuRole").textContent = roleText;
        }
        if ($("userDropdown")) { $("userDropdown").hidden = false; $("userDropdown").style.display = "inline-block"; }
        $("logoutBtn").hidden = false;
        $("logoutBtn").style.display = "flex";
        if ($("changePwBtn")) { $("changePwBtn").hidden = false; $("changePwBtn").style.display = "flex"; }
        const isAdmin = me.user.role === "admin";
        _updateAdminUI(isAdmin);
        if (adminLink) {
          adminLink.hidden = !isAdmin;
          adminLink.style.display = isAdmin ? "inline-flex" : "none";
          adminLink.href = "/";
          adminLink.title = "进入系统管理后台";
          adminLink.innerHTML = "<span>⚙️</span><span>管理后台</span>";
        }
      } else {
        window._isLoggedIn = false;
        const ichips = $("interactionChips");
        if (ichips) { ichips.hidden = true; ichips.style.display = "none"; }
        $("whoami").textContent = "";
        if ($("userDropdown")) { $("userDropdown").hidden = true; $("userDropdown").style.display = "none"; }
        $("logoutBtn").hidden = true;
        $("logoutBtn").style.display = "none";
        if ($("changePwBtn")) { $("changePwBtn").hidden = true; $("changePwBtn").style.display = "none"; }
        _updateAdminUI(false);
        // 未登录 / 游客免登录模式下：展示「管理后台」按钮，点击前往登录页 /login
        if (adminLink) {
          adminLink.hidden = false;
          adminLink.style.display = "inline-flex";
          adminLink.href = "/login?next=/";
          adminLink.title = "登录管理员账号以进入后台";
          adminLink.innerHTML = "<span>⚙️</span><span>管理后台</span>";
        }
      }
    } catch (e) {
      if (isArchiveAuthRequestCurrent(requestVersion)) setArchiveCacheIdentity(null);
    } finally {
      if (isArchiveAuthRequestCurrent(requestVersion)) _authRefreshInFlight = false;
    }
  })();
  return _authInitPromise;
}
initAuth();
// ── 修改个人密码 ──────────────────────────────────
function bindChangePwDialog() {
  const dlg = $("changePwDialog");
  const btn = $("changePwBtn");
  if (!btn) return;

  const toggleEye = (input, eye) => {
    if (!input || !eye) return;
    if (input.classList.contains("masked")) {
      input.classList.remove("masked");
      eye.textContent = "🙈";
    } else {
      input.classList.add("masked");
      eye.textContent = "👁";
    }
  };

  if ($("cpOldPwEye")) $("cpOldPwEye").onclick = () => toggleEye($("cpOldPw"), $("cpOldPwEye"));
  if ($("cpNewPwEye")) $("cpNewPwEye").onclick = () => toggleEye($("cpNewPw"), $("cpNewPwEye"));
  if ($("cpConfirmPwEye")) $("cpConfirmPwEye").onclick = () => toggleEye($("cpConfirmPw"), $("cpConfirmPwEye"));

  btn.onclick = (e) => {
    if (e) e.preventDefault();
    if ($("userDropdown")) $("userDropdown").classList.remove("open");
    const d = $("changePwDialog");
    if (!d) return;
    const oldPw = $("cpOldPw"), newPw = $("cpNewPw"), confirmPw = $("cpConfirmPw"), err = $("cpError");
    if (oldPw) { oldPw.value = ""; oldPw.classList.add("masked"); }
    if (newPw) { newPw.value = ""; newPw.classList.add("masked"); }
    if (confirmPw) { confirmPw.value = ""; confirmPw.classList.add("masked"); }
    if ($("cpOldPwEye")) $("cpOldPwEye").textContent = "👁";
    if ($("cpNewPwEye")) $("cpNewPwEye").textContent = "👁";
    if ($("cpConfirmPwEye")) $("cpConfirmPwEye").textContent = "👁";
    if (err) err.style.display = "none";
    try {
      if (typeof d.showModal === "function") d.showModal();
      else d.setAttribute("open", "");
    } catch (_) {
      d.setAttribute("open", "");
    }
    if (oldPw) oldPw.focus();
  };

  if ($("cpCancel")) $("cpCancel").onclick = () => {
    if ($("userDropdown")) $("userDropdown").classList.remove("open");
    const d = $("changePwDialog");
    if (d && typeof d.close === "function") d.close();
    else if (d) d.removeAttribute("open");
  };

  if ($("cpSave")) $("cpSave").onclick = async () => {
    const oldPw = $("cpOldPw"), newPw = $("cpNewPw"), confirmPw = $("cpConfirmPw"), err = $("cpError");
    const d = $("changePwDialog");
    const o = (oldPw ? oldPw.value : "").trim();
    const n = (newPw ? newPw.value : "").trim();
    const c = (confirmPw ? confirmPw.value : "").trim();
    if (err) err.style.display = "none";
    if (!o) { if (err) { err.textContent = "请输入当前原密码"; err.style.display = "block"; } return; }
    if (!n || n.length < 8) { if (err) { err.textContent = "新密码至少需要 8 位"; err.style.display = "block"; } return; }
    if (n === o) { if (err) { err.textContent = "新密码不能与当前原密码相同"; err.style.display = "block"; } return; }
    if (c && c !== n) { if (err) { err.textContent = "两次输入的新密码不一致"; err.style.display = "block"; } return; }

    $("cpSave").disabled = true;
    try {
      const resp = await fetch("/api/auth/change_password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ old_password: o, new_password: n, confirm_password: c }),
      });
      const data = await resp.json();
      if (!data.ok) {
        if (err) {
          err.textContent = (data.errors || []).join("；") || "修改失败";
          err.style.display = "block";
        }
        return;
      }
      if (d && typeof d.close === "function") d.close();
      else if (d) d.removeAttribute("open");
      if (typeof showToast === "function") {
        showToast("✅ 密码修改成功！当前会话已自动续期", "success");
      } else {
        alert("✅ 密码修改成功！当前会话已自动续期");
      }
    } catch (e) {
      if (err) {
        err.textContent = "网络请求失败: " + e.message;
        err.style.display = "block";
      }
    } finally {
      $("cpSave").disabled = false;
    }
  };
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", bindChangePwDialog);
} else {
  bindChangePwDialog();
}

function beginArchiveLogout(logoutButton) {
  const identity = archiveCacheIdentity || lastConfirmedIdentity;
  invalidateArchiveAuthRequestsForLogout();
  clearArchiveBrowserStateForLogout(identity);
  archiveStorageRemove("localStorage", "webAdminToken");
  if (logoutButton) {
    logoutButton.disabled = true;
    logoutButton.setAttribute("aria-busy", "true");
    logoutButton.textContent = "⏳ 正在退出…";
  }
  return identity;
}

async function requestArchiveLogout(logoutButton) {
  if (!logoutButton || logoutButton.disabled) return;
  const logoutIdentity = beginArchiveLogout(logoutButton);
  let response = null;
  try {
    response = await fetch("/api/auth/logout", { method: "POST", cache: "no-store" });
  } catch (_) { /* 服务器状态未确认；本地归档状态已先清理 */ }
  if (response && response.ok) {
    location.href = "/login";
    return;
  }
  resumeArchiveAuthAfterLogoutFailure();
  logoutButton.disabled = false;
  logoutButton.removeAttribute("aria-busy");
  logoutButton.textContent = "⚠️ 服务器退出未确认，可重试";
  try { await revalidateArchiveIdentity({ previousIdentity: logoutIdentity }); } catch (_) {}
}

const logoutBtn = $("logoutBtn");
if (logoutBtn) {
  logoutBtn.addEventListener("click", (e) => {
    e.preventDefault();
    requestArchiveLogout(logoutBtn);
  });
}

