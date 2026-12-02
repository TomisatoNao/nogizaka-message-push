/* archive.js — 归档站路由分发、启动入口、身份重验与回填弹窗 */
"use strict";
// ── 路由与视图分发 ─────────────────────────────────────
async function handleRoute(isInitial = false, restoreScrollPos = null) {
  const rawHash = (location.hash || "").replace(/^#/, "");
  const p = new URLSearchParams(rawHash);

  // 0. 相册画廊模式：#gallery, #gallery=..., #source=..., #year=..., #order=...
  if (p.has("gallery") || rawHash === "gallery") {
    let saved = null;
    saved = archiveStorageGet("localStorage", "archive_last_gallery_member");
    const mem = p.get("gallery") || (saved !== null ? saved : curGalleryMember) || "";
    const source = p.get("source") || curGallerySource || "all";
    const year = p.get("year") || "";
    const order = p.get("order") || "desc";
    curGallerySource = source;
    curGalleryYear = year;
    curGalleryOrder = order === "asc" ? "asc" : "desc";
    await selectGalleryMember(mem, false);
    return;
  }

  // 1. 博客模式：#blog, #blog=nogizaka, #id=..., #blog_id=...
  const blogId = p.get("id") || p.get("blog_id") || p.get("post");
  if (p.has("blog") || rawHash === "blog" || blogId) {
    let savedGroup = null;
    let savedAuthor = "";
    try {
      savedGroup = archiveStorageGet("localStorage", "archive_last_blog_group");
      savedAuthor = archiveStorageGet("localStorage", "archive_last_blog_author") || "";
    } catch (_) {}
    const requestedGroup = p.get("blog") || "";
    const knownGroups = new Set(BLOG_GROUP_KEYS);
    let group = requestedGroup ||
      (savedGroup && knownGroups.has(savedGroup) ? savedGroup : curBlogGroup) || "nogizaka";
    if (group === "true" || group === "1" || group === "") group = "nogizaka";
    if (!knownGroups.has(group)) {
      showToast("未知博客分组，已切换到乃木坂46", "error");
      group = "nogizaka";
    }
    // 只要 URL 明确指定博客路由，就不能把上一次的作者筛选偷偷带入。
    const author = p.has("author") ? (p.get("author") || "") :
      (p.has("blog") || rawHash === "blog" || blogId ? "" : savedAuthor);
    const date = p.get("date") || "";
    const q = normalizedQuery(p.get("q"));
    const requestedPage = Math.max(1, parseInt(p.get("page"), 10) || 1);

    if (blogId) {
      // 若当前已经打开了同一篇博客且阅读器处于显示状态，无需重复拉取
      if (currentBlogReaderPost && String(currentBlogReaderPost.id) === String(blogId) && $("blogReader").style.display !== "none") {
        return;
      }
      try {
        const res = await api("/api/archive/blogs?id=" + encodeURIComponent(blogId));
        if (res.ok && res.post) {
          const post = res.post;
          const targetGroup = post.group_key || group || "nogizaka";
          const targetAuthor = post.author || author || "";
          const returnHash = buildBlogHash({
            group: targetGroup, author: targetAuthor, date, query: q, pageNum: requestedPage,
          });
          openBlogReader(post, undefined, returnHash);
          await selectBlogGroup(targetGroup, targetAuthor, false, {
            date, q, page: requestedPage,
          });
        } else {
          showToast("未找到该博客或已被移除", "error");
          await selectBlogGroup(group, author, false, { date, q, page: requestedPage });
        }
      } catch (err) {
        showToast("加载博客失败: " + err.message, "error");
        await selectBlogGroup(group, author, false, { date, q, page: requestedPage });
      }
      return;
    }

    const targetScroll = restoreScrollPos !== null ? restoreScrollPos :
      (blogReaderSavedScrollReady ? blogReaderSavedScroll : null);

    // 未指定博客 ID：若阅读器正开着，关闭它并回到列表
    const readerWasOpen = $("blogReader").style.display !== "none";
    if (readerWasOpen) {
      $("blogReader").style.display = "none";
      document.documentElement.classList.remove("modal-open");
      document.body.classList.remove("modal-open");
      document.body.style.overflow = "";
      $("brContent").innerHTML = "";
      currentBlogReaderPost = null;
      blogReaderReturnHash = null;
      blogReaderSavedScrollReady = false;
    }

    const isAlreadyMatchingBlogList = (
      curMode === "blog" &&
      curBlogGroup === group &&
      curBlogAuthor === author &&
      curBlogDate === date &&
      searchQuery === q &&
      page === requestedPage &&
      $("blogGrid") && $("blogGrid").style.display !== "none" &&
      $("blogCards") && $("blogCards").children.length > 0
    );

    if (isAlreadyMatchingBlogList) {
      restoreWindowScroll(targetScroll);
      if (typeof handleBackTopScroll === "function") handleBackTopScroll();
      return;
    }

    await selectBlogGroup(group, author, false, { date, q, page: requestedPage });
    restoreWindowScroll(targetScroll);
    return;
  }

  // 1.5 信件模式：#letter, #letter=...
  if (p.has("letter") || rawHash === "letter") {
    if (window._isArchiveAdmin === false) {
      switchMainTab("msg", true);
      return;
    }
    let saved = null;
    saved = archiveStorageGet("localStorage", "archive_last_letter_member");
    const mem = p.get("letter") || (saved && members.some(m => m.name === saved) ? saved : curLetterMember) || getDefaultNogiMember();
    if (mem) {
      await selectLetterMember(mem);
    }
    return;
  }

  // 2. 消息模式：#msg, #member=..., #y=..., #msg_id=...
  if (p.has("member") || p.has("y") || p.has("m") || p.has("msg_id") || p.has("msg") || rawHash === "msg") {
    let saved = null;
    saved = archiveStorageGet("localStorage", "archive_last_msg_member");
    const mem = p.get("member") || (saved && members.some(m => m.name === saved) ? saved : curMember) || getDefaultNogiMember();
    const t = p.get("t") || "";
    const q = normalizedQuery(p.get("q"));
    const msgId = p.get("msg_id") || p.get("msg") || "";
    const requestedOrder = p.get("order") || p.get("o");
    if (requestedOrder === "asc" || requestedOrder === "desc") {
      setMessageOrder(requestedOrder, { persist: false, reload: false });
    }
    if (msgId) targetMsgId = String(msgId);
    curType = t;
    searchQuery = q;
    syncSearchInput();
    if (mem) {
      await selectMember(mem, true);
    }
    return;
  }

  // 3. 首页模式（默认无 hash 或 #home）
  if (!rawHash || rawHash === "home") {
    const targetScroll = restoreScrollPos !== null ? restoreScrollPos :
      (blogReaderSavedScrollReady ? blogReaderSavedScroll : null);
    const readerWasOpen = $("blogReader").style.display !== "none";
    if (readerWasOpen) {
      $("blogReader").style.display = "none";
      document.documentElement.classList.remove("modal-open");
      document.body.classList.remove("modal-open");
      document.body.style.overflow = "";
      $("brContent").innerHTML = "";
      currentBlogReaderPost = null;
      blogReaderReturnHash = null;
      blogReaderSavedScrollReady = false;
    }

    const isAlreadyMatchingHome = (
      curMode === "home" &&
      $('archiveHome') && $('archiveHome').classList.contains('active') &&
      $('portalContent') && $('portalContent').style.display !== 'none' &&
      $('portalContent').children.length > 0
    );

    if (isAlreadyMatchingHome) {
      restoreWindowScroll(targetScroll);
      if (typeof handleBackTopScroll === "function") handleBackTopScroll();
      return;
    }

    await showHome();
    restoreWindowScroll(targetScroll);
    return;
  }

  // 4. 未知非法 Hash 路由：严格跳转至 404 页面
  location.replace("/404?from=" + encodeURIComponent(location.pathname + location.search + location.hash));
}

function prepareArchiveReadingRouteChange() {
  const params = new URLSearchParams((location.hash || "").replace(/^#/, ""));
  const hasBlogId = Boolean(params.get("id") || params.get("blog_id") || params.get("post"));
  if (hasBlogId) {
    saveCompletedArchiveReadingScroll();
    return;
  }
  const nextRouteKey = archiveReadingRouteKey();
  if (nextRouteKey !== activeReadingRouteKey) {
    beginArchiveReadingRouteLoad();
    if (!nextRouteKey) blogReaderSavedScrollReady = false;
  }
}

// ── 启动入口 ─────────────────────────────────────
async function boot() {
  const searchParams = new URLSearchParams(location.search);
  if (searchParams.has("id") || searchParams.has("blog") || searchParams.has("member") || searchParams.has("letter")) {
    const targetHash = searchParams.toString();
    history.replaceState(null, "", location.pathname + "#" + targetHash);
  }

  const p = new URLSearchParams((location.hash || "").replace(/^#/, ""));
  // 极速预处理：如果 URL 包含博客 ID 或博客路由，0ms 同步打开视图骨架，彻底消除任何闪烁
  const earlyBlogId = p.get("id") || p.get("blog_id") || p.get("post");
  if (earlyBlogId || p.has("blog") || (location.hash || "").replace(/^#/, "") === "blog") {
    setHtmlViewClass("blog");
    syncNavTabs("blog");
    if ($("archiveHome")) $("archiveHome").classList.remove("active");
    const layout = document.querySelector('.layout');
    if (layout) layout.style.display = '';
    if ($("blogGrid")) $("blogGrid").style.display = "";
    if ($("timeline")) $("timeline").style.display = "none";
    if ($("galleryGrid")) $("galleryGrid").style.display = "none";
    if ($("letterGrid")) $("letterGrid").style.display = "none";
    const msgTb = document.querySelector(".msg-toolbar");
    if (msgTb) msgTb.style.display = "none";
    if ($("tagToggleWrap")) $("tagToggleWrap").style.display = "none";
    if (earlyBlogId) {
      const reader = $("blogReader");
      if (reader) {
        reader.style.display = "";
        $("brTitle").textContent = "正在打开博客...";
        $("brContent").innerHTML = '<div class="home-skeleton" style="padding:32px 16px;"><div class="sk-hero" style="height:40px;width:65%;margin-bottom:20px;"></div><div class="sk-strip"><div></div><div></div><div></div></div><div class="sk-msg" style="margin-top:20px;"><div></div><div></div><div></div></div></div>';
        document.documentElement.classList.add("modal-open");
        document.body.classList.add("modal-open");
        document.body.style.overflow = "hidden";
      }
    }
  }

  // 极速预处理：如果 URL 包含相册路由 #gallery，0ms 同步隔离隐藏消息专属控件
  if (p.has("gallery") || (location.hash || "").replace(/^#/, "") === "gallery") {
    setHtmlViewClass("gallery");
    syncNavTabs("gallery");
    if ($("archiveHome")) $("archiveHome").classList.remove("active");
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
  }

  // 极速预处理：如果 URL 包含信件路由 #letter，0ms 同步切换至信件视图骨架，杜绝页面抖动
  if (p.has("letter") || (location.hash || "").replace(/^#/, "") === "letter") {
    setHtmlViewClass("letter");
    syncNavTabs("letter");
    if ($("tabLetter")) {
      $("tabLetter").hidden = false;
      $("tabLetter").style.display = "inline-flex";
    }
    if ($("archiveHome")) $("archiveHome").classList.remove("active");
    const layout = document.querySelector('.layout');
    if (layout) layout.style.display = '';
    if ($("timeline")) $("timeline").style.display = "none";
    if ($("blogGrid")) $("blogGrid").style.display = "none";
    if ($("galleryGrid")) $("galleryGrid").style.display = "none";
    if ($("letterGrid")) $("letterGrid").style.display = "block";
    if ($("archiveSide")) $("archiveSide").style.display = "none";
    const msgTb = document.querySelector(".msg-toolbar");
    if (msgTb) msgTb.style.display = "none";
    const searchTb = $("searchBox") ? $("searchBox").closest(".toolbar") : null;
    if (searchTb) searchTb.style.display = "none";
  }

  curType = p.get("t") || "";
  isFavFilter = p.get("fav") === "1";
  const initialChipFav = $("chipFav");
  if (initialChipFav) initialChipFav.classList.toggle("active", isFavFilter);
  searchQuery = normalizedQuery(p.get("q"));
  syncSearchInput();
  initTypeChips();
  initInteractionChips();
  initMessageOrder();

  // 首页数据不依赖成员选择器，避免首屏多接口并发抢占 HTTP 连接。
  const initialHome = !location.hash || location.hash === "#home";
  const authPromise = initAuth();
  const membersPromise = initialHome ? null : ensureMembersLoaded(true);
  const homePromise = initialHome ? showHome() : null;
  await Promise.all([authPromise, membersPromise, homePromise].filter(Boolean));
  if (initialHome) {
    // 首页首屏极速呈现后，在空闲时段调度成员名册与周边预加载
    if (typeof requestIdleCallback === "function") {
      requestIdleCallback(() => ensureMembersLoaded(true), { timeout: 2000 });
    } else {
      setTimeout(() => ensureMembersLoaded(true), 400);
    }
  } else {
    await handleRoute(true);
  }
}

boot();
window.addEventListener("scroll", scheduleArchiveReadingScrollSave, { passive: true });
window.addEventListener("pagehide", saveCompletedArchiveReadingScroll);
async function revalidateArchiveIdentity({
  reboot = false,
  previousIdentity = archiveCacheIdentity || lastConfirmedIdentity,
} = {}) {
  if (_archiveAuthInvalidatedForLogout) return;
  await initAuth({ refresh: true });
  if (_archiveAuthInvalidatedForLogout) return;
  const previousScope = previousIdentity && previousIdentity.key ? previousIdentity.key : "";
  const currentScope = archiveCacheIdentity && archiveCacheIdentity.key ? archiveCacheIdentity.key : "";
  if (reboot || previousScope !== currentScope) {
    await boot();
  } else if (curMode === "home") {
    await showHome();
  }
}
// 从 bfcache 恢复、切回可见标签或旧版 auth token storage 改变时重新确认身份。
window.addEventListener("pageshow", (e) => {
  if (e.persisted) revalidateArchiveIdentity({ reboot: true });
});
window.addEventListener("focus", () => {
  if (!document.hidden) revalidateArchiveIdentity();
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && document.visibilityState === "visible") revalidateArchiveIdentity();
});
window.addEventListener("storage", (e) => {
  if (e.key === "webAdminToken") revalidateArchiveIdentity();
});

// hash 变化时统一由 handleRoute 分发视图
window.addEventListener("hashchange", () => {
  if (selfHashUpdate) return;
  prepareArchiveReadingRouteChange();
  handleRoute(false);
});

function customPrompt({ title = "请输入", message = "", placeholder = "", defaultValue = "", icon = "📥", confirmText = "提交", showCheckbox = false, checkText = "", inputType = "text", validate = null } = {}) {
  return new Promise((resolve) => {
    const modal = $("customPromptModal");
    if (!modal) return resolve(null);
    
    $("pmIcon").textContent = icon;
    $("pmTitle").textContent = title;
    $("pmMessage").textContent = message;
    $("pmConfirm").textContent = confirmText;

    const input = $("pmInput");
    input.type = inputType;
    input.placeholder = placeholder;
    input.value = defaultValue;
    input.removeAttribute("aria-invalid");
    const errorEl = $("pmError");
    if (errorEl) {
      errorEl.hidden = true;
      errorEl.textContent = "";
    }
    
    const checkLabel = $("pmCheckLabel");
    const checkbox = $("pmCheckbox");
    if (showCheckbox) {
      checkLabel.style.display = "flex";
      $("pmCheckText").textContent = checkText;
      checkbox.checked = false;
    } else {
      checkLabel.style.display = "none";
    }
    
    const opener = document.activeElement;
    modal.style.display = "flex";
    setTimeout(() => { input.focus(); input.select(); }, 60);

    const clearValidationError = () => {
      input.removeAttribute("aria-invalid");
      if (errorEl) {
        errorEl.hidden = true;
        errorEl.textContent = "";
      }
    };
    const onConfirm = () => {
      const val = input.value.trim();
      const validationMessage = typeof validate === "function" ? validate(val) : "";
      if (validationMessage) {
        input.setAttribute("aria-invalid", "true");
        if (errorEl) {
          errorEl.hidden = false;
          errorEl.textContent = validationMessage;
        }
        input.focus();
        return;
      }
      const checked = checkbox.checked;
      cleanup();
      resolve({ value: val, checked: checked });
    };
    const onCancel = () => {
      cleanup();
      resolve(null);
    };
    const onKeydown = (e) => {
      if (e.key === "Enter") onConfirm();
      if (e.key === "Escape") {
        e.preventDefault();
        onCancel();
      }
    };
    const onDocumentKeydown = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onCancel();
      }
    };
    const cleanup = () => {
      modal.style.display = "none";
      $("pmConfirm").removeEventListener("click", onConfirm);
      $("pmCancel").removeEventListener("click", onCancel);
      input.removeEventListener("keydown", onKeydown);
      input.removeEventListener("input", clearValidationError);
      document.removeEventListener("keydown", onDocumentKeydown);
      if (opener && opener !== document.body && document.contains(opener)) opener.focus();
    };

    $("pmConfirm").addEventListener("click", onConfirm);
    $("pmCancel").addEventListener("click", onCancel);
    input.addEventListener("keydown", onKeydown);
    input.addEventListener("input", clearValidationError);
    document.addEventListener("keydown", onDocumentKeydown);
  });
}

const BLOG_BACKFILL_GROUPS = [
  { id: "bgbNogizaka", key: "nogizaka" },
  { id: "bgbSakurazaka", key: "sakurazaka" },
  { id: "bgbHinatazaka", key: "hinatazaka" },
];

function selectedBlogBackfillGroups() {
  return BLOG_BACKFILL_GROUPS
    .filter(({ id }) => $(id)?.checked)
    .map(({ key }) => key);
}

function syncBlogBackfillGroupUI() {
  const selected = selectedBlogBackfillGroups();
  const confirm = $("bgbConfirm");
  const selectAll = $("bgbSelectAll");
  if (confirm) confirm.disabled = selected.length === 0;
  if (selectAll) selectAll.textContent = selected.length === BLOG_BACKFILL_GROUPS.length ? "清空" : "全选";
  BLOG_BACKFILL_GROUPS.forEach(({ id }) => {
    const input = $(id);
    const option = input?.closest(".blog-group-option");
    if (option) option.classList.toggle("selected", !!input.checked);
  });
}

function closeBlogBackfillGroupModal() {
  const modal = $("blogGroupBackfillModal");
  if (modal) modal.style.display = "none";
}

function promptArchiveGroups() {
  const modal = $("blogGroupBackfillModal");
  if (!modal) return;
  BLOG_BACKFILL_GROUPS.forEach(({ id }) => {
    const input = $(id);
    if (input) input.checked = false;
  });
  syncBlogBackfillGroupUI();
  modal.style.display = "flex";
  const first = $(BLOG_BACKFILL_GROUPS[0].id);
  setTimeout(() => first?.focus(), 60);
}

if ($("blogGroupBackfillModal")) {
  BLOG_BACKFILL_GROUPS.forEach(({ id }) => {
    $(id)?.addEventListener("change", syncBlogBackfillGroupUI);
  });
  $("bgbSelectAll")?.addEventListener("click", () => {
    const selectAll = selectedBlogBackfillGroups().length !== BLOG_BACKFILL_GROUPS.length;
    BLOG_BACKFILL_GROUPS.forEach(({ id }) => {
      const input = $(id);
      if (input) input.checked = selectAll;
    });
    syncBlogBackfillGroupUI();
  });
  $("bgbCancel")?.addEventListener("click", closeBlogBackfillGroupModal);
  $("bgbAdvanced")?.addEventListener("click", () => {
    closeBlogBackfillGroupModal();
    promptArchiveMemberUrl();
  });
  $("blogGroupBackfillModal").addEventListener("click", (event) => {
    if (event.target === event.currentTarget) closeBlogBackfillGroupModal();
  });
  $("blogGroupBackfillModal").addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeBlogBackfillGroupModal();
  });
  $("bgbConfirm")?.addEventListener("click", async () => {
    const groups = selectedBlogBackfillGroups();
    if (!groups.length) return;
    const confirm = $("bgbConfirm");
    if (confirm) confirm.disabled = true;
    closeBlogBackfillGroupModal();
    try {
      const res = await fetch("/api/archive/blogs/archive_groups", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ groups }),
      });
      const data = await res.json();
      const ok = res.ok && data.ok;
      const error = Array.isArray(data.errors) ? data.errors.join("；") : "";
      showToast(
        data.msg || error || (ok ? "已成功启动后台博客归档任务！" : `归档请求失败（HTTP ${res.status}）`),
        ok ? "success" : "error",
      );
    } catch (error) {
      showToast("请求异常: " + error, "error");
    } finally {
      syncBlogBackfillGroupUI();
    }
  });
}

async function promptArchiveMemberUrl() {
  const result = await customPrompt({
    title: "📥 归档成员博客",
    message: "请输入任意坂道成员博客列表页 URL（支持乃木坂46 / 樱坂46 / 日向坂46）：",
    placeholder: "例：https://sakurazaka46.com/s/s46/diary/blog/list?ima=0000&ct=59",
    icon: "📝",
    confirmText: "开始归档",
    showCheckbox: true,
    checkText: "开启 Gemini AI 中日双语翻译（勾选将较慢）",
    inputType: "url",
    validate: (value) => isValidArchiveMemberBlogUrl(value)
      ? ""
      : "请输入三坂官方成员博客列表页链接，并确认包含数字 ct 成员编号。"
  });

  if (!result || !result.value) return;

  try {
    const res = await fetch("/api/archive/blogs/archive_member", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: result.value, translate: result.checked })
    });
    const data = await res.json();
    const ok = res.ok && data.ok;
    const error = Array.isArray(data.errors) ? data.errors.join("；") : "";
    showToast(data.msg || error || (ok ? "已成功启动后台博客归档任务！" : `归档请求失败（HTTP ${res.status}）`), ok ? "success" : "error");
  } catch(e) {
    showToast("请求异常: " + e, "error");
  }
}

// 兼容旧版书签、脚本及外部页面调用；新入口使用 promptArchiveGroups()。
async function promptArchiveMember() {
  return promptArchiveMemberUrl();
}

const BACKFILL_GROUP_LABELS = {
  nogizaka46: "乃木坂",
  hinatazaka46: "日向坂",
  sakurazaka46: "樱坂",
  yodel: "yodel",
};

function backfillMemberOptions() {
  return Array.from($('bmMemberOptions')?.querySelectorAll('input[type="checkbox"]') || []);
}

function selectedBackfillMembers() {
  return backfillMemberOptions()
    .filter((input) => input.checked)
    .map((input) => input.value)
    .filter(Boolean);
}

function syncBackfillMemberSelection() {
  const options = backfillMemberOptions();
  const selected = selectedBackfillMembers();
  const hidden = $("bmMemberInput");
  const summary = $("bmMemberSelectionSummary");
  const toggle = $("bmMemberSelectAll");
  if (hidden) hidden.value = selected.join(", ");
  if (summary) {
    summary.textContent = selected.length
      ? `已选择 ${selected.length} 位成员`
      : "未选择：全部监控成员";
  }
  if (toggle) {
    toggle.disabled = options.length === 0;
    toggle.textContent = options.length && selected.length === options.length ? "清空选择" : "全选";
  }
}

function renderBackfillMemberOptions(selectedNames = []) {
  const box = $("bmMemberOptions");
  if (!box) return;
  const available = (Array.isArray(monitorMembers) ? monitorMembers : []).filter((member) => member && member.name);
  const selected = new Set(selectedNames);
  box.innerHTML = "";
  if (!available.length) {
    box.innerHTML = '<div class="bm-member-empty">暂无当前监控成员；请先在管理端配置 Message 监控成员。</div>';
    syncBackfillMemberSelection();
    return;
  }
  available.forEach((member) => {
    const label = document.createElement("label");
    label.className = "bm-member-option";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.value = member.name;
    input.checked = selected.has(member.name);
    input.setAttribute("aria-label", `选择 ${member.display || member.name}`);
    const name = document.createElement("span");
    name.className = "bm-member-option-name";
    name.textContent = member.display || member.name;
    const group = document.createElement("span");
    group.className = "bm-member-option-group";
    group.textContent = BACKFILL_GROUP_LABELS[member.group] || member.group || "成员";
    label.append(input, name, group);
    box.appendChild(label);
  });
  syncBackfillMemberSelection();
}

function backfillMemberSelectionForOpen() {
  const normalize = (value) => String(value || "").replace(/[ _　]/g, "");
  const currentMember = curMember && curMember !== "__all__"
    ? monitorMembers.find((member) => normalize(member.name) === normalize(curMember))
    : null;
  const current = currentMember ? [currentMember.name] : [];
  renderBackfillMemberOptions(current);
}

$("bmMemberOptions")?.addEventListener("change", syncBackfillMemberSelection);
$("bmMemberSelectAll")?.addEventListener("click", () => {
  const options = backfillMemberOptions();
  const selectAll = selectedBackfillMembers().length !== options.length;
  options.forEach((input) => { input.checked = selectAll; });
  syncBackfillMemberSelection();
});

function isValidArchiveMemberBlogUrl(value) {
  const rules = {
    "nogizaka46.com": "/s/n46/diary/",
    "sakurazaka46.com": "/s/s46/diary/",
    "hinatazaka46.com": "/s/official/diary/",
  };
  try {
    const url = new URL(String(value || "").trim());
    const host = url.hostname.toLowerCase().replace(/^www\./, "");
    const pathPrefix = rules[host];
    const port = url.port;
    const ct = url.searchParams.get("ct") || "";
    if (!pathPrefix || !["http:", "https:"].includes(url.protocol)) return false;
    if (url.username || url.password || (port && port !== "80" && port !== "443")) return false;
    return url.pathname.startsWith(pathPrefix) && /^\d+$/.test(ct);
  } catch (_) {
    return false;
  }
}

async function promptArchiveMessage() {
  const modal = $("backfillMessageModal");
  if (!modal) return;

  const memberInput = $("bmMemberInput");
  const modeRadios = document.querySelectorAll('input[name="bmMode"]');
  const customDateRow = $("bmCustomDateRow");
  const fromDateInput = $("bmFromDateInput");
  const cancelBtn = $("bmCancel");
  const confirmBtn = $("bmConfirm");

  // 若当前正在查看某位成员，默认勾选该成员；不勾选则保持“全部监控成员”的旧语义。
  backfillMemberSelectionForOpen();

  // 默认断点续传模式
  for (const r of modeRadios) {
    if (r.value === "incremental") r.checked = true;
  }
  customDateRow.style.display = "none";
  fromDateInput.value = "";

  const onModeChange = () => {
    const selected = document.querySelector('input[name="bmMode"]:checked');
    customDateRow.style.display = (selected && selected.value === "custom") ? "block" : "none";
  };

  for (const r of modeRadios) {
    r.addEventListener("change", onModeChange);
  }

  return new Promise((resolve) => {
    const cleanup = () => {
      modal.style.display = "none";
      for (const r of modeRadios) {
        r.removeEventListener("change", onModeChange);
      }
      cancelBtn.removeEventListener("click", onCancel);
      confirmBtn.removeEventListener("click", onConfirm);
      document.removeEventListener("keydown", onKeydown);
    };

    const onCancel = () => {
      cleanup();
      resolve();
    };

    const onKeydown = (e) => {
      if (e.key === "Escape") onCancel();
    };

    const onConfirm = async () => {
      const memberVal = selectedBackfillMembers().join(", ");
      if (memberInput) memberInput.value = memberVal;
      const selectedMode = (document.querySelector('input[name="bmMode"]:checked') || {}).value || "incremental";

      let payload = { member: memberVal, reset: false };
      if (selectedMode === "smart_full") {
        payload.reset = true;
      } else if (selectedMode === "custom") {
        const fromVal = (fromDateInput.value || "").trim();
        if (!fromVal) {
          showToast("请选择或输入有效的起始日期 (YYYY-MM-DD)", "warning");
          return;
        }
        payload.reset = true;
        payload.from_date = fromVal;
      }

      cleanup();
      resolve();

      try {
        const res = await fetch("/api/archive/messages/backfill", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (res.status === 409) {
          showToast(data.msg || "已有消息回填任务正在执行中，请勿重复启动！", "warning");
        } else if (res.ok && data.ok) {
          showToast(data.msg || "已成功启动消息归档回填任务，可在管理后台系统日志中查看进度。", "success");
        } else {
          const error = Array.isArray(data.errors) ? data.errors.join("；") : data.msg;
          showToast(error || `回填请求失败（HTTP ${res.status}）`, "error");
        }
      } catch (e) {
        showToast("请求异常: " + e, "error");
      }
    };

    cancelBtn.addEventListener("click", onCancel);
    confirmBtn.addEventListener("click", onConfirm);
    document.addEventListener("keydown", onKeydown);

    modal.style.display = "flex";
    setTimeout(() => {
      const firstOption = backfillMemberOptions()[0];
      (firstOption || $("bmMemberSelectAll") || confirmBtn).focus();
    }, 60);
  });
}
