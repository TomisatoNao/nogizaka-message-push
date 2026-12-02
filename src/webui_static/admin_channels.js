/* admin_channels.js — 推送通道、订阅过滤弹窗与成员选择器 */
// ── Channels (OneBot & TG) ──────────────────────────────

// ── Member Selector Dialog ──────────────────────
let _currentMemberSelectCallback = null;

function openMemberSelect(currentListStr, callback) {
  _currentMemberSelectCallback = callback;
  const grid = $("memberSelectGrid");
  grid.innerHTML = "";
  
  const currentSet = new Set(currentListStr.split(",").map(s => s.trim()).filter(Boolean));
  const allMembers = config.monitor || [];
  
  if (allMembers.length === 0) {
    grid.innerHTML = '<div class="empty" style="grid-column: 1/-1">暂无监控成员</div>';
  } else {
    allMembers.forEach(m => {
      const lbl = document.createElement("label");
      lbl.className = "switch";
      lbl.style.display = "flex";
      lbl.style.alignItems = "center";
      
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.value = m.name;
      cb.checked = currentSet.has(m.name);
      
      const span = document.createElement("span");
      span.className = "track";
      span.style.marginRight = "8px";
      
      const txt = document.createTextNode(m.name);
      lbl.append(cb, span, txt);
      grid.appendChild(lbl);
    });
  }
  
  $("dialog-member-select").showModal();
}

$("btnSaveMemberSelect").addEventListener("click", () => {
  const checkboxes = document.querySelectorAll("#memberSelectGrid input[type='checkbox']");
  const selected = [];
  checkboxes.forEach(cb => {
    if (cb.checked) selected.push(cb.value);
  });
  
  if (_currentMemberSelectCallback) {
    _currentMemberSelectCallback(selected.join(","));
  }
  $("dialog-member-select").close();
});

function mkBlogInput(initialArr, onChangeCallback) {
  const wrapper = document.createElement("div");
  wrapper.style.display = "flex";
  wrapper.style.gap = "8px";
  wrapper.style.alignItems = "center";
  
  let currentArr = [...(initialArr || [])];
  
  const groups = [
    { key: "hinatazaka", label: "日向坂" },
    { key: "nogizaka", label: "乃木坂" },
    { key: "sakurazaka", label: "樱坂" }
  ];
  groups.forEach(g => {
    const lbl = document.createElement("label");
    lbl.style.display = "flex";
    lbl.style.alignItems = "center";
    lbl.style.gap = "2px";
    lbl.style.cursor = "pointer";
    const chk = document.createElement("input");
    chk.type = "checkbox";
    chk.checked = currentArr.includes(g.key);
    chk.onchange = () => {
      if (chk.checked && !currentArr.includes(g.key)) currentArr.push(g.key);
      else if (!chk.checked) currentArr = currentArr.filter(x => x !== g.key);
      onChangeCallback(currentArr);
    };
    lbl.append(chk, document.createTextNode(g.label));
    wrapper.appendChild(lbl);
  });
  return wrapper;
}

function mkAlertSwitch(checked, onChangeCallback) {
  const lab = document.createElement("label");
  lab.className = "switch";
  lab.style.margin = "0";
  const inp = document.createElement("input");
  inp.type = "checkbox";
  inp.checked = !!checked;
  inp.onchange = () => onChangeCallback(inp.checked);
  const trk = document.createElement("span");
  trk.className = "track";
  lab.append(inp, trk);
  return lab;
}

function mkMemberInput(value, onChangeCallback) {
  const wrapper = document.createElement("div");
  wrapper.style.display = "flex";
  wrapper.style.gap = "4px";
  
  const inp = document.createElement("input");
  inp.type = "text";
  inp.value = value;
  inp.placeholder = "留空全收";
  inp.style.flex = "1";
  inp.onchange = (e) => onChangeCallback(e.target.value);
  
  const btn = document.createElement("button");
  btn.className = "btn";
  btn.style.padding = "4px 8px";
  btn.textContent = "选择";
  btn.onclick = (e) => {
    if (e) e.preventDefault();
    openMemberSelect(inp.value, (newVal) => {
      inp.value = newVal;
      onChangeCallback(newVal);
      markDirty();
    });
  };
  
  wrapper.append(inp, btn);
  return wrapper;
}

// ── Pub/Sub 订阅与过滤规则弹窗 ──────────────────
let currentSubTarget = null;
let currentSubCallback = null;

// 这些默认值与后端各通道的订阅判定保持一致。配置中缺少字段时，仍按兼容默认值展示。
const SUBSCRIPTION_DEFINITIONS = [
  { key: "push_message", inputId: "subMsg", label: "Msg", def: true },
  { key: "push_blog", inputId: "subBlog", label: "博", def: false },
  { key: "push_x", inputId: "subX", label: "𝕏", def: true },
  { key: "push_instagram", inputId: "subIg", label: "IG", def: true },
  { key: "push_tiktok", inputId: "subTiktok", label: "TT", def: true },
  { key: "push_live", inputId: "subLive", label: "Live", def: true },
  { key: "push_alert", inputId: "subAlert", label: "告警", def: false }
];

function subscriptionValue(item, definition) {
  return item && item[definition.key] !== undefined
    ? !!item[definition.key]
    : definition.def;
}

function enabledSubscriptions(item) {
  return SUBSCRIPTION_DEFINITIONS.filter(definition => subscriptionValue(item, definition));
}

function updateChannelSubStatus() {
  const status = $("channelSubStatus");
  if (!status) return;

  const active = SUBSCRIPTION_DEFINITIONS.filter(definition => {
    const input = $(definition.inputId);
    return !!input && input.checked;
  });
  if (!active.length) {
    status.textContent = "⏸ 已暂停自动推送；测试推送和手动指定目标不受此规则影响。";
    status.style.color = "var(--warn)";
    return;
  }

  const filters = [];
  const memberFilter = $("subMemberFilter")?.value.split(/[\n,]+/).map(s => s.trim()).filter(Boolean) || [];
  const socialFilter = $("subSocialFilter")?.value.split(/[\n,]+/).map(s => s.trim()).filter(Boolean) || [];
  const blogFilter = Array.from(document.querySelectorAll("#subBlogFilterWrap input:checked"));
  if (memberFilter.length) filters.push(`成员 ${memberFilter.length}`);
  if (socialFilter.length) filters.push(`社媒 ${socialFilter.length}`);
  if (blogFilter.length) filters.push(`博客 ${blogFilter.length}`);

  status.textContent = `✅ 自动推送 ${active.length} 类内容 · ${filters.length ? "已设置 " + filters.join("、") + " 过滤" : "未设置过滤（接收全部）"}`;
  status.style.color = "var(--muted)";
}

function openChannelSubDialog(item, title, onSave) {
  currentSubTarget = item;
  currentSubCallback = onSave;
  $("channelSubTitle").textContent = "📢 订阅与过滤规则 - " + title;

  $("subMsg").checked = item.push_message !== false;
  $("subBlog").checked = !!item.push_blog;
  $("subX").checked = item.push_x !== false;
  $("subIg").checked = item.push_instagram !== false;
  $("subTiktok").checked = item.push_tiktok !== false;
  $("subLive").checked = item.push_live !== false;
  $("subAlert").checked = !!item.push_alert;

  $("subMemberFilter").value = (item.member_filter || []).join(", ");
  $("subSocialFilter").value = (item.social_filter || []).join(", ");
  $("subBlogCardMode").value = item.blog_card_mode || "card_and_images";

  const isNapcat = Boolean(item && (item.group_id !== undefined || (title && (title.includes("NapCat") || title.includes("OneBot")))));
  const fwdWrap = $("subNapcatForwardWrap");
  if (fwdWrap) fwdWrap.style.display = isNapcat ? "block" : "none";
  if ($("subForwardNickname")) $("subForwardNickname").value = item.forward_nickname || "";
  if ($("subForwardUserId")) $("subForwardUserId").value = item.forward_user_id ?? "";

  const wrap = $("subBlogFilterWrap");
  wrap.innerHTML = "";
  let bFilter = [...(item.blog_filter || [])];
  const groups = [
    { key: "hinatazaka", label: "日向坂" },
    { key: "nogizaka", label: "乃木坂" },
    { key: "sakurazaka", label: "樱坂" }
  ];
  groups.forEach(g => {
    const lbl = document.createElement("label");
    lbl.style.display = "flex";
    lbl.style.alignItems = "center";
    lbl.style.gap = "4px";
    lbl.style.cursor = "pointer";
    lbl.style.fontSize = "12.5px";
    const chk = document.createElement("input");
    chk.type = "checkbox";
    chk.value = g.key;
    chk.checked = bFilter.includes(g.key);
    chk.id = "subBlogGroup_" + g.key;
    chk.addEventListener("change", updateChannelSubStatus);
    lbl.append(chk, document.createTextNode(g.label));
    wrap.appendChild(lbl);
  });

  ["subMsg", "subBlog", "subX", "subIg", "subTiktok", "subLive", "subAlert"].forEach(id => {
    const input = $(id);
    if (input) input.onchange = updateChannelSubStatus;
  });
  ["subMemberFilter", "subSocialFilter"].forEach(id => {
    const input = $(id);
    if (input) input.oninput = updateChannelSubStatus;
  });
  updateChannelSubStatus();
  $("channelSubscriptionDialog").showModal();
}

$("btnSubPickMember").addEventListener("click", () => {
  openMemberSelect($("subMemberFilter").value, (newVal) => {
    $("subMemberFilter").value = newVal;
    updateChannelSubStatus();
  });
});

$("subCancel").addEventListener("click", () => {
  $("channelSubscriptionDialog").close();
});

$("subSave").addEventListener("click", () => {
  if (!currentSubTarget) return;
  currentSubTarget.push_message = $("subMsg").checked;
  currentSubTarget.push_blog = $("subBlog").checked;
  currentSubTarget.push_x = $("subX").checked;
  currentSubTarget.push_instagram = $("subIg").checked;
  currentSubTarget.push_tiktok = $("subTiktok").checked;
  currentSubTarget.push_live = $("subLive").checked;
  currentSubTarget.push_alert = $("subAlert").checked;

  currentSubTarget.member_filter = Array.from(new Set($("subMemberFilter").value.split(/[\n,]+/).map(s => s.trim()).filter(Boolean)));
  currentSubTarget.social_filter = Array.from(new Set($("subSocialFilter").value.split(/[\n,]+/).map(s => s.trim().replace(/^@/, "")).filter(Boolean)));

  const bFilters = [];
  ["hinatazaka", "nogizaka", "sakurazaka"].forEach(k => {
    const el = $("subBlogGroup_" + k);
    if (el && el.checked) bFilters.push(k);
  });
  currentSubTarget.blog_filter = bFilters;
  currentSubTarget.blog_card_mode = $("subBlogCardMode").value;

  if ($("subNapcatForwardWrap") && $("subNapcatForwardWrap").style.display !== "none") {
    const fNick = $("subForwardNickname") ? $("subForwardNickname").value.trim() : "";
    if (fNick) currentSubTarget.forward_nickname = fNick;
    else delete currentSubTarget.forward_nickname;

    const fUidStr = $("subForwardUserId") ? $("subForwardUserId").value.trim() : "";
    if (fUidStr && !isNaN(Number(fUidStr))) currentSubTarget.forward_user_id = Number(fUidStr);
    else delete currentSubTarget.forward_user_id;
  }

  markDirty();
  if (typeof currentSubCallback === "function") currentSubCallback();
  $("channelSubscriptionDialog").close();
});

function renderSubSummary(item, onOpenDialog) {
  const wrap = document.createElement("div");
  wrap.className = "sub-summary-wrap";

  const activeSubscriptions = enabledSubscriptions(item);
  const allSubLabels = SUBSCRIPTION_DEFINITIONS.map(p => {
    const active = subscriptionValue(item, p);
    return `${active ? "✓" : "✗"} ${p.label}`;
  }).join("\n");

  const filterDesc = [];
  const mems = item.member_filter || [];
  const socs = item.social_filter || [];
  const blogs = item.blog_filter || [];

  if (mems.length) filterDesc.push(`成员 ${mems.length}`);
  if (socs.length) filterDesc.push(`社媒 ${socs.length}`);
  if (blogs.length) filterDesc.push(`博客 ${blogs.length}`);
  if (item.forward_nickname || item.forward_user_id) filterDesc.push("卡片定制");

  const btn = document.createElement("button");
  btn.className = "btn-sub-config";
  btn.type = "button";

  let tagHtml = "";
  if (!activeSubscriptions.length) {
    tagHtml = '<span class="sub-filter-tag paused">已暂停</span>';
  } else if (filterDesc.length) {
    tagHtml = filterDesc.map(t => `<span class="sub-filter-tag">${esc(t)}</span>`).join(" ");
  } else {
    tagHtml = '<span class="sub-filter-tag all">全量</span>';
  }

  const countText = activeSubscriptions.length ? `${activeSubscriptions.length} 项` : "0 项";
  btn.innerHTML = `<span class="gear-icon">⚙️</span><span class="sub-summary-count">${countText}</span> ${tagHtml}`;
  btn.title = `【订阅状态】\n${allSubLabels}\n\n【过滤规则】\n${filterDesc.join(", ") || "全量订阅"}\n（点击进入配置面板）`;
  btn.onclick = (e) => {
    e.preventDefault();
    onOpenDialog();
  };

  wrap.append(btn);
  return wrap;
}

function renderChannels() {
  renderNapcat();
  renderTGBots();
  if (typeof renderQqBots === 'function') renderQqBots();
}

// 与 config.config.tg_token_env_key 保持一致：Bot 名称决定唯一的专属 Token 变量。
function tgTokenEnvKey(name) {
  let normalized = String(name || "").trim().toUpperCase()
    .replace(/[^A-Z0-9_]/g, "_")
    .replace(/_+/g, "_")
    .replace(/^_+|_+$/g, "");
  if (!normalized) return "";
  if (!/^[A-Z]/.test(normalized)) normalized = "TG_BOT_" + normalized;
  if (normalized === "TG_BOT") normalized = "TG_BOT_INSTANCE";
  return normalized + "_TOKEN";
}

function collectChannels() {
  // Config collected on save button click or dialog save. 
  // Arrays are manipulated in place.
}

function renderNapcat() {
  const tbody = $("napcatRows");
  tbody.innerHTML = "";
  const routes = config.napcat_routes || [];
  
  routes.forEach((r, idx) => {
    const tr = document.createElement("tr");
    
    const tdId = document.createElement("td");
    tdId.appendChild(mkTableInput(r.group_id || "", (v) => {
      const raw = v.trim();
      const n = Number(raw);
      // 保留非法原文，保存前校验才能阻止 12abc 被 parseInt 静默截成 12。
      r.group_id = /^\d+$/.test(raw) && Number.isSafeInteger(n) && n > 0 ? n : (raw || null);
    }, "12345678", "admin-table-input--napcat-id"));

    const tdRemark = document.createElement("td");
    tdRemark.appendChild(mkTableInput(r.remark || "", (v) => {
      const t = v.trim();
      if (t) r.remark = t; else delete r.remark;
      renderSocialPushTargets();
    }, "例如：乃木坂主群", "admin-table-input--napcat-remark"));
    
    const tdSub = document.createElement("td");
    const rLabel = r.remark ? `${r.remark} (${r.group_id || '#' + (idx + 1)})` : (r.group_id || "#" + (idx + 1));
    tdSub.appendChild(renderSubSummary(r, () => {
      openChannelSubDialog(r, "OneBot 群: " + rLabel, renderNapcat);
    }));

    const tdAct = document.createElement("td");
    tdAct.className = "admin-table-actions-cell";
    const actWrap = document.createElement("div");
    actWrap.className = "admin-row-actions";
    const btnDel = mkDelBtn(() => {
      const curIdx = (config.napcat_routes || []).indexOf(r);
      if (curIdx >= 0) config.napcat_routes.splice(curIdx, 1);
      else config.napcat_routes.splice(idx, 1);
      markDirty(); renderNapcat();
    });
    actWrap.appendChild(btnDel);
    tdAct.appendChild(actWrap);
    
    tr.append(tdId, tdRemark, tdSub, tdAct);
    tbody.appendChild(tr);
  });
  renderAiChatAllowedGroups();
}

function renderTGBots() {
  const tbody = $("tgBotRows");
  tbody.innerHTML = "";
  const bots = config.tg_bots || [];
  const statusByName = (envStatus && envStatus.tg_bots) || {};

  bots.forEach((b, idx) => {
    const tr = document.createElement("tr");
    const tdName = document.createElement("td");
    const originalName = b.name;
    let previousName = originalName;
    tdName.appendChild(mkTableInput(b.name || "", (v) => {
      b.name = v.trim().toLowerCase();
      if (originalName) {
        rebaseBotSecretRename(tgTokenEnvKey(originalName), tgTokenEnvKey(previousName), tgTokenEnvKey(b.name));
        if (b.name && b.name !== originalName) {
          msg("已暂存 TG Bot Token 迁移，保存时会自动从旧名称迁移到新名称。", "");
        }
      }
      if (tgTokenEnvKey(b.name)) previousName = b.name;
    }, "tg_main", "admin-table-input--tg-name"));

    const tdRemark = document.createElement("td");
    tdRemark.appendChild(mkTableInput(b.remark || "", (v) => {
      const t = v.trim();
      if (t) b.remark = t; else delete b.remark;
      renderSocialPushTargets();
    }, "例如：频道A", "admin-table-input--tg-remark"));
    
    const tdChat = document.createElement("td");
    tdChat.appendChild(mkTableInput(b.target_chat || "", (v) => {
      b.target_chat = v.trim();
    }, "-10012345678", "admin-table-input--tg-chat"));
    
    const secretVar = tgTokenEnvKey(b.name);
    const tdSecret = document.createElement("td");
    tdSecret.className = "admin-nowrap";
    const tokenState = statusByName[b.name] || {};
    const isConfigured = !pendingBotSecretRemoves.has(secretVar)
      && (!!tokenState.configured || botSecretIsConfigured(secretVar));
    tdSecret.title = secretVar ? ("写入 .env: " + secretVar) : "先填写有效 Bot 名称";

    const secBtn = document.createElement("button");
    secBtn.className = "btn-secret-status " + (isConfigured ? "configured" : "unconfigured");
    secBtn.type = "button";
    secBtn.disabled = !secretVar;
    secBtn.title = secretVar ? ("写入 .env: " + secretVar) : "先填写有效 Bot 名称";
    if (isConfigured) {
      secBtn.innerHTML = '<span class="secret-dot"></span><span>✓ 专属 Token</span><span class="secret-action">修改</span>';
    } else {
      secBtn.innerHTML = '<span class="secret-dot"></span><span>✗ 未配置</span><span class="secret-action">填写</span>';
    }
    secBtn.onclick = (e) => {
      e.preventDefault();
      const currentSecretVar = tgTokenEnvKey(b.name);
      if (!currentSecretVar) return;
      openSecretDialog(
        "填写 TG Bot Token：" + (b.name || "未命名"),
        "写入 <code>" + esc(currentSecretVar) + "</code>（该 Bot 的唯一凭证），保存后重启生效。",
        [{ env: currentSecretVar, label: "专属 Bot Token", required: true, placeholder: "123456:ABC-DEF...",
           help: "Telegram 找 @BotFather → /newbot 创建后获得。每个 Bot 必须填写自己的 Token，不会继承其他 Bot 的凭证。" }],
        null, { deferCommit: true, onDone: () => { renderTGBots(); } });
    };
    tdSecret.appendChild(secBtn);
    if (isConfigured) {
      const clearBtn = document.createElement("button");
      clearBtn.className = "btn small danger";
      clearBtn.type = "button";
      clearBtn.className = "btn small danger admin-secret-clear";
      clearBtn.textContent = "清空";
      clearBtn.onclick = async (e) => {
        e.preventDefault();
        queueBotSecretRemove(secretVar);
        markDirty();
        msg("已暂存清空 TG Bot 凭证，保存配置后生效。", "");
        renderTGBots();
      };
      tdSecret.appendChild(clearBtn);
    }

    const tdSub = document.createElement("td");
    const bLabel = b.remark ? `${b.remark} (${b.name || '#' + (idx + 1)})` : (b.name || "#" + (idx + 1));
    tdSub.appendChild(renderSubSummary(b, () => {
      openChannelSubDialog(b, "TG Bot: " + bLabel, renderTGBots);
    }));
    
    const tdAct = document.createElement("td");
    tdAct.className = "admin-table-actions-cell";
    const actWrap = document.createElement("div");
    actWrap.className = "admin-row-actions";
    const btnDel = mkDelBtn(() => {
      queueBotSecretRemove(tgTokenEnvKey(b.name));
      const curIdx = (config.tg_bots || []).indexOf(b);
      if (curIdx >= 0) config.tg_bots.splice(curIdx, 1);
      else config.tg_bots.splice(idx, 1);
      markDirty(); renderTGBots();
    });
    actWrap.appendChild(btnDel);
    tdAct.appendChild(actWrap);
    
    tr.append(tdName, tdRemark, tdChat, tdSecret, tdSub, tdAct);
    tbody.appendChild(tr);
  });
}

// 新建路由/Bot 采用增量授权：显式写入全部 false，避免缺字段的旧配置兼容默认值造成误订阅。
const INCREMENTAL_SUBSCRIPTION_DEFAULTS = Object.freeze({
  push_message: false,
  push_blog: false,
  push_x: false,
  push_instagram: false,
  push_tiktok: false,
  push_live: false,
  push_alert: false,
});

function createIncrementalSubscriptionDefaults() {
  return { ...INCREMENTAL_SUBSCRIPTION_DEFAULTS };
}

$("btnAddNapcat").addEventListener("click", () => {
  config.napcat_routes = config.napcat_routes || [];
  config.napcat_routes.push({
    ...createIncrementalSubscriptionDefaults(),
    group_id: null,
    member_filter: [],
    blog_filter: [],
    social_filter: []
  });
  markDirty(); renderNapcat();
});

$("btnAddTGBot").addEventListener("click", () => {
  config.tg_bots = config.tg_bots || [];
  config.tg_bots.push({
    ...createIncrementalSubscriptionDefaults(),
    name: "tg_bot" + (config.tg_bots.length+1),
    target_chat: "",
    member_filter: [],
    blog_filter: [],
    social_filter: []
  });
  markDirty(); renderTGBots();
});

// ── Members ──────────────────────────────────
// 成员姓名、成员 ID 和 Message 账号均由官方目录同步；ID 只保留在配置中供抓取/订阅使用。
const MEMBER_SOCIAL_FIELDS = [
  ["x", "X", "memberSocialX", "socialXAccounts"],
  ["instagram", "IG", "memberSocialInstagram", "socialIgAccounts"],
  ["tiktok", "TikTok", "memberSocialTiktok", "socialTiktokAccounts"],
];
let editingSocialMember = null;

function openMemberSocialDialog(member) {
  editingSocialMember = member;
  $("memberSocialTitle").textContent = "绑定社媒账号 · " + (member.name || "未命名成员");
  const legacyConflicts = [];
  for (const [platform, label, id] of MEMBER_SOCIAL_FIELDS) {
    const field = $(id);
    clearAdminFieldValidation(field);
    const values = memberSocialValues(member, platform);
    field.value = values.length === 1 ? values[0] : "";
    field.dataset.legacyConflict = values.length > 1 ? "true" : "";
    if (values.length > 1) legacyConflicts.push(label + "：" + values.map((value) => "@" + value).join("、"));
  }
  const note = $("memberSocialLegacyNote");
  note.hidden = !legacyConflicts.length;
  note.textContent = legacyConflicts.length
    ? "旧绑定包含多个账号，请在对应输入框填写要保留的一个，再确认修改。" + legacyConflicts.join("；") : "";
  $("memberSocialDialog").showModal();
}

$("memberSocialCancel").addEventListener("click", () => $("memberSocialDialog").close());
$("memberSocialDialog").addEventListener("close", () => { editingSocialMember = null; });
$("memberSocialConfirm").addEventListener("click", () => {
  const member = editingSocialMember;
  if (!member || !(config.monitor || []).includes(member)) {
    $("memberSocialDialog").close();
    msg("成员目录已变化，请重新打开绑定设置", "err");
    return;
  }
  const updated = member.social && typeof member.social === "object" && !Array.isArray(member.social)
    ? { ...member.social } : {};
  let firstInvalid = null;
  for (const [platform, label, id, ruleId] of MEMBER_SOCIAL_FIELDS) {
    const field = $(id);
    clearAdminFieldValidation(field);
    const raw = String(field.value || "").trim();
    const values = socialAccountValues(raw);
    const rule = ADMIN_SOCIAL_ACCOUNT_RULES[ruleId];
    if (!raw && field.dataset.legacyConflict === "true") {
      markAdminFieldInvalid(field, label + " 存在多个旧绑定，请填写要保留的一个账号");
      if (!firstInvalid) firstInvalid = field;
    }
    for (const account of values) {
      const identity = account.toLowerCase();
      let error = "";
      if (!rule.pattern.test(account)) error = label + " 账号格式不正确（" + rule.example + "）";
      else if ((config.monitor || []).some((other) => other !== member &&
        memberSocialValues(other, platform).some((value) => value.toLowerCase() === identity))) {
        error = label + " 账号 " + account + " 已绑定其他成员";
      }
      if (error) {
        markAdminFieldInvalid(field, error);
        if (!firstInvalid) firstInvalid = field;
        break;
      }
    }
    if (values.length) updated[platform] = values;
    else delete updated[platform];
    if (platform === "tiktok") delete updated.tiktok_live;
  }
  if (firstInvalid) { firstInvalid.focus(); return; }
  if (Object.keys(updated).length) member.social = updated;
  else delete member.social;
  $("memberSocialDialog").close();
  markDirty();
  renderMembers();
  renderMonitorSummaries();
  msg("社媒绑定已更新，请点击页面底部保存", "ok");
});

function renderMembers() {
  const tbody = $("memberRows");
  tbody.innerHTML = "";
  const monitor = config.monitor || [];
  $("memberEmpty").hidden = monitor.length > 0;
  monitor.forEach((m, idx) => {
    const tr = document.createElement("tr");

    const tdName = document.createElement("td");
    tdName.dataset.label = "姓名";
    const nameSpan = document.createElement("span");
    nameSpan.className = "admin-member-readonly admin-member-name";
    nameSpan.textContent = String(m.name || "").trim() || "未同步成员";
    if (!String(m.name || "").trim()) nameSpan.title = "请从 Message 账号官方目录重新拉取成员";
    tdName.appendChild(nameSpan);

    const tdAcc = document.createElement("td");
    tdAcc.className = "admin-member-account-cell";
    tdAcc.dataset.label = "Message 账号";
    const accWrap = document.createElement("div");
    accWrap.className = "admin-member-account";
    const accountSpan = document.createElement("span");
    accountSpan.className = "admin-member-readonly admin-member-account-readonly";
    accountSpan.textContent = String(m.account || "").trim() || "未关联账号";
    if (!String(m.account || "").trim()) accountSpan.title = "请从支持的 Message 账号官方目录添加成员";
    accWrap.appendChild(accountSpan);

    const tdSub = document.createElement("td");
    tdSub.className = "admin-member-subscription-cell";
    tdSub.dataset.label = "订阅状态";
    const subBadge = document.createElement("div");
    subBadge.className = "member-sub-badge admin-member-sub-badge";

    function updateSubBadge() {
      const accId = String(m.account || "").trim();
      const mid = String(m.id != null ? m.id : "").trim();
      if (!accId) {
        subBadge.innerHTML = '<span class="is-neutral">⚠️ 未关联 Message 账号</span>';
        return;
      }
      if (!mid) {
        subBadge.innerHTML = '<span class="is-neutral">⚠️ 未同步官方 ID</span>';
        return;
      }
      const s = (subscriptions || {})[accId + ":" + mid];
      if (!s) {
        subBadge.innerHTML = '<span class="is-neutral" title="未检测到活跃订阅，抓取引擎将跳过日常轮询">⚪ 未订阅</span>';
      } else {
        const isCancelled = s.state === "cancelled" || s.state === "canceled";
        const isExpired = s.state === "expired";
        let endDt = null;
        if (s.end_at) {
          try {
            const d = new Date(s.end_at);
            if (!isNaN(d.getTime())) endDt = d;
          } catch(_) {}
        }
        const now = new Date();
        const isStillValid = isCancelled && endDt && now < endDt;
        const isActive = s.is_active !== undefined ? s.is_active : (s.state === "active" || isStillValid);

        if (isActive) {
          let renewTxt = "";
          if (endDt) {
            renewTxt = " · 至 " + (endDt.getMonth() + 1) + "/" + endDt.getDate();
          }
          if (isCancelled || s.auto_renewing === false) {
            subBadge.innerHTML = '<span class="is-cancelled-active" title="已取消自动续订，但在到期前仍处于付费有效期内，抓取引擎将正常抓取实时消息">⏳ 已订阅(不续订)' + renewTxt + '</span>';
          } else {
            subBadge.innerHTML = '<span class="is-active">🌟 已订阅' + renewTxt + '</span>';
          }
        } else if (isExpired || (isCancelled && endDt && now >= endDt)) {
          subBadge.innerHTML = '<span class="is-expired" title="离线模式：跳过日常实时轮询，保留历史归档与社媒监控">⏳ 曾订阅 (离线)</span>';
        } else if (s.state === "closed") {
          subBadge.innerHTML = '<span class="is-neutral" title="已毕业/关闭">⚫ 离线/已关闭</span>';
        } else {
          subBadge.innerHTML = '<span class="is-neutral" title="未订阅，跳过日常抓取">⚪ ' + esc(s.state || "未订阅") + '</span>';
        }
      }
    }
    updateSubBadge();
    tdAcc.appendChild(accWrap);
    tdSub.appendChild(subBadge);

    const tdSocial = document.createElement("td");
    tdSocial.className = "admin-member-social-cell";
    tdSocial.dataset.label = "社媒账号";
    const socialList = document.createElement("div");
    socialList.className = "admin-member-social-list";
    for (const [platform, label] of MEMBER_SOCIAL_FIELDS) {
      socialAccountValues(m.social?.[platform]).forEach((account) => {
        const item = document.createElement("span");
        item.className = "admin-member-social-item";
        item.textContent = label + " @" + account;
        socialList.appendChild(item);
      });
    }
    const tiktokAccounts = new Set(socialAccountValues(m.social?.tiktok).map((value) => value.toLowerCase()));
    socialAccountValues(m.social?.tiktok_live).forEach((account) => {
      if (tiktokAccounts.has(account.toLowerCase())) return;
      const item = document.createElement("span");
      item.className = "admin-member-social-item";
      item.textContent = "Live 旧绑定 @" + account;
      socialList.appendChild(item);
    });
    if (!socialList.childElementCount) {
      const empty = document.createElement("span");
      empty.className = "admin-member-social-empty";
      empty.textContent = "未绑定";
      socialList.appendChild(empty);
    }
    tdSocial.appendChild(socialList);

    const tdOps = document.createElement("td");
    tdOps.className = "admin-member-actions-cell";
    tdOps.dataset.label = "操作";
    const opsWrap = document.createElement("div");
    opsWrap.className = "admin-row-actions";
    const editSocial = document.createElement("button");
    editSocial.className = "btn small";
    editSocial.type = "button";
    editSocial.textContent = "编辑社媒";
    editSocial.setAttribute("aria-label", "编辑「" + (m.name || "未命名成员") + "」的社媒账号");
    editSocial.addEventListener("click", () => openMemberSocialDialog(m));
    opsWrap.appendChild(editSocial);
    opsWrap.appendChild(mkDelBtn(async () => {
      const displayName = m.name || m.id || "未命名成员";
      if (!(await uiConfirm("确定删除监控成员「" + displayName + "」吗？",
                            { title: "删除成员", yesText: "删除", danger: true }))) return;
      const curIdx = (config.monitor || []).indexOf(m);
      if (curIdx >= 0) config.monitor.splice(curIdx, 1);
      else config.monitor.splice(idx, 1);
      markDirty(); renderMembers();
    }));
    tdOps.appendChild(opsWrap);

    tr.append(tdName, tdAcc, tdSub, tdSocial, tdOps);
    tbody.appendChild(tr);
  });
  // 成员变动后同步刷新 Bot 的推送成员选择面板
  renderQqBots();
}
// ── 成员选择器 ───────────────────────────────────
const SUPPORTED_MEMBER_GROUPS = [
  ["nogizaka46", "乃木坂46"],
  ["hinatazaka46", "日向坂46"],
  ["sakurazaka46", "樱坂46"],
  ["yodel", "yodel"],
];
const SUPPORTED_MEMBER_GROUP_SET = new Set(SUPPORTED_MEMBER_GROUPS.map(([value]) => value));
function getMemberAccountGroup(accountId) {
  const acc = (config.accounts || {})[accountId] || {};
  return String(acc.group || acc.group_type || "").trim().toLowerCase();
}
function getSupportedMemberAccounts(group) {
  return Object.keys(config.accounts || {})
    .filter((id) => SUPPORTED_MEMBER_GROUP_SET.has(getMemberAccountGroup(id)))
    .filter((id) => !group || getMemberAccountGroup(id) === group);
}
function monitorEntryFromFetchedMember(member) {
  const id = String(member && member.id != null ? member.id : "").trim();
  const name = String(member && member.name != null ? member.name : "").trim();
  if (!id || !name || !_currentFetchedAccount ||
      !SUPPORTED_MEMBER_GROUP_SET.has(getMemberAccountGroup(_currentFetchedAccount))) return null;
  return { id, name, account: _currentFetchedAccount, groups: [] };
}
function addFetchedMembers(members) {
  const existing = new Set((config.monitor || []).map((m) => String(m.account || "") + ":" + String(m.id || "")));
  const entries = [];
  for (const member of members || []) {
    const entry = monitorEntryFromFetchedMember(member);
    if (!entry) continue;
    const key = entry.account + ":" + entry.id;
    if (existing.has(key)) continue;
    existing.add(key);
    entries.push(entry);
  }
  if (entries.length) {
    config.monitor = config.monitor || [];
    config.monitor.push(...entries);
    markDirty();
    renderMembers();
  }
  return entries;
}
let _currentFetchedMembers = [];
let _currentFetchedAccount = "";
let _currentFetchedGroup = "";
let _memberPickFilter = "all"; // "subscribed" | "past_subscribed" | "open" | "all"

function renderMemberPickItems() {
  const list = $("memberPickList");
  list.innerHTML = "";
  const already = new Set((config.monitor || []).map((m) => m.account + ":" + m.id));

  let filtered = _currentFetchedMembers.slice();
  if (_memberPickFilter === "subscribed") {
    filtered = filtered.filter(m => m.is_subscribed);
  } else if (_memberPickFilter === "past_subscribed") {
    filtered = filtered.filter(m => m.is_past_subscribed);
  } else if (_memberPickFilter === "open") {
    filtered = filtered.filter(m => m.state === "open");
  }

  // 排序规则：当前订阅置顶 > 曾订阅/离线 > 在籍 > 毕业；同级按 ID 升序
  filtered.sort((a, b) => {
    const aPri = a.is_subscribed ? 3 : (a.is_past_subscribed ? 2 : (a.state === "open" ? 1 : 0));
    const bPri = b.is_subscribed ? 3 : (b.is_past_subscribed ? 2 : (b.state === "open" ? 1 : 0));
    if (aPri !== bPri) return bPri - aPri;
    const an = /^\d+$/.test(a.id) ? parseInt(a.id, 10) : 1e9;
    const bn = /^\d+$/.test(b.id) ? parseInt(b.id, 10) : 1e9;
    return an - bn;
  });

  if (!filtered.length) {
    const emptyDiv = document.createElement("div");
    emptyDiv.className = "member-pick-empty";
    emptyDiv.textContent = _memberPickFilter === "subscribed"
      ? "🌟 当前账号下暂无正在订阅中的成员"
      : (_memberPickFilter === "past_subscribed" ? "⏳ 当前账号下暂无曾经订阅/离线记录" : "暂无符合条件的成员");
    list.appendChild(emptyDiv);
    return;
  }

  for (const m of filtered) {
    const row = document.createElement("div");
    const isSub = !!m.is_subscribed;
    const isPastSub = !!m.is_past_subscribed;
    const isOpen = m.state === "open";
    row.className = "member-pick-row" + (isSub ? " is-subscribed" : (isPastSub ? " is-past-subscribed" : ""));
    row.dataset.memberId = String(m.id || "");
    row.dataset.state = m.state || "";

    // 头像 Thumbnail
    const avatar = document.createElement("img");
    avatar.className = "member-pick-avatar";
    avatar.alt = String(m.name || "成员头像");
    if (m.thumbnail) {
      avatar.src = m.thumbnail;
      avatar.onerror = () => { avatar.classList.add("is-hidden"); };
    } else {
      avatar.classList.add("is-hidden");
    }

    // 信息容器
    const info = document.createElement("div");
    info.className = "member-pick-info";

    const nameRow = document.createElement("div");
    nameRow.className = "member-pick-name-row";

    const nameSpan = document.createElement("span");
    nameSpan.className = "member-pick-name";
    nameSpan.textContent = String(m.name || "未命名成员");

    nameRow.append(nameSpan);
    // 状态 Badge 标签
    if (isSub) {
      const subBadge = document.createElement("span");
      const isAutoRenewing = m.auto_renewing !== false;
      const isCancelled = m.sub_state === "cancelled" || m.sub_state === "canceled";
      if (isCancelled || !isAutoRenewing) {
        subBadge.className = "member-pick-status-badge is-subscribed is-cancelled-active";
        subBadge.textContent = "⏳ 已订阅(不续订)";
        subBadge.title = "已取消自动续订，但在到期前仍处于有效订阅期";
      } else {
        subBadge.className = "member-pick-status-badge is-subscribed";
        subBadge.textContent = "🌟 当前订阅";
      }
      nameRow.appendChild(subBadge);
    } else if (isPastSub) {
      const expBadge = document.createElement("span");
      expBadge.className = "member-pick-status-badge is-past-subscribed";
      expBadge.textContent = "⏳ 曾订阅 (离线可归档)";
      nameRow.appendChild(expBadge);
    } else if (isOpen) {
      const openBadge = document.createElement("span");
      openBadge.className = "member-pick-status-badge is-open";
      openBadge.textContent = "🟢 在籍";
      nameRow.appendChild(openBadge);
    } else {
      const gradBadge = document.createElement("span");
      gradBadge.className = "member-pick-status-badge is-closed";
      gradBadge.textContent = "⚫ 离线/已关闭";
      nameRow.appendChild(gradBadge);
    }

    // 副信息（期数、到期时间/历史订阅起止等）
    const metaRow = document.createElement("div");
    metaRow.className = "member-pick-meta";
    if (m.tags && m.tags.length) {
      const tagSpan = document.createElement("span");
      tagSpan.className = "member-pick-tags";
      tagSpan.textContent = m.tags.join(" · ");
      metaRow.appendChild(tagSpan);
    }
    if (isSub && m.sub_end) {
      try {
        const d = new Date(m.sub_end);
        if (!isNaN(d.getTime())) {
          const endSpan = document.createElement("span");
          endSpan.className = "member-pick-date--active";
          const isCancelled = m.sub_state === "cancelled" || m.sub_state === "canceled" || m.auto_renewing === false;
          endSpan.textContent = (isCancelled ? "📅 有效期至 " : "📅 续费期至 ") + (d.getMonth() + 1) + "月" + d.getDate() + "日";
          metaRow.appendChild(endSpan);
        }
      } catch(_) {}
    } else if (isPastSub) {
      try {
        const parts = [];
        if (m.sub_start) {
          const d1 = new Date(m.sub_start);
          if (!isNaN(d1.getTime())) parts.push(d1.getFullYear() + "/" + (d1.getMonth()+1) + "/" + d1.getDate());
        }
        if (m.sub_end) {
          const d2 = new Date(m.sub_end);
          if (!isNaN(d2.getTime())) parts.push(d2.getFullYear() + "/" + (d2.getMonth()+1) + "/" + d2.getDate());
        }
        if (parts.length) {
          const timeSpan = document.createElement("span");
          timeSpan.className = "member-pick-date--past";
          timeSpan.textContent = "📅 曾订阅区间: " + parts.join(" ~ ");
          metaRow.appendChild(timeSpan);
        }
      } catch(_) {}
    }
    info.append(nameRow, metaRow);

    // 操作按钮
    const isAdded = already.has(_currentFetchedAccount + ":" + m.id);
    const btn = mkBtn(isAdded ? "✓ 已添加" : "+ 添加", () => {
      const added = addFetchedMembers([m]);
      if (!added.length) return;
      btn.textContent = "✓ 已添加"; btn.disabled = true; btn.className = "btn small member-pick-add";
    });
    btn.className = isAdded ? "btn small member-pick-add" : (isSub ? "btn primary small member-pick-add" : "btn small member-pick-add");
    if (isAdded) btn.disabled = true;

    row.append(avatar, info, btn);
    list.appendChild(row);
  }
}

function renderMemberPickAccountChips(group) {
  const accountBox = $("pickAccountChips");
  const ids = getSupportedMemberAccounts(group);
  accountBox.innerHTML = "";
  accountBox.dataset.value = ids[0] || "";
  if (ids.length) {
    chipGroup("pickAccountChips", ids.map((id) => [id, id]), ids[0]);
  } else {
    const empty = document.createElement("span");
    empty.className = "member-pick-account-empty";
    empty.textContent = "该团体尚未配置 Message 账号";
    accountBox.appendChild(empty);
  }
  $("btnFetchMembers").disabled = ids.length === 0;
  _currentFetchedAccount = "";
  _currentFetchedMembers = [];
  $("memberPickList").innerHTML = "";
  $("memberPickToolbar").style.display = "none";
  $("memberPickHint").textContent = ids.length
    ? "选择该团体的 Message 账号后点「拉取」；成员信息来自官方目录。"
    : "该团体暂无可用的 Message 账号，请先在账号池添加并配置凭证。";
}

function markUnavailableMemberGroupChips() {
  const box = $("pickGroupChips");
  if (!box) return;
  box.querySelectorAll(".chip").forEach((chip) => {
    const available = getSupportedMemberAccounts(chip.dataset.value).length > 0;
    chip.classList.toggle("is-unavailable", !available);
    chip.dataset.available = String(available);
    if (available) {
      chip.removeAttribute("title");
    } else {
      chip.title = "该团体尚未配置 Message 账号";
    }
  });
}

$("btnPickMember").addEventListener("click", () => {
  const ids = getSupportedMemberAccounts();
  if (!ids.length) {
    uiAlert("请先在账号池添加乃木坂46、日向坂46、樱坂46或 yodel 的 Message 账号", "暂时无法拉取成员");
    return;
  }
  const availableGroups = SUPPORTED_MEMBER_GROUPS.filter(([group]) => getSupportedMemberAccounts(group).length);
  _currentFetchedGroup = availableGroups[0][0];
  chipGroup("pickGroupChips", SUPPORTED_MEMBER_GROUPS, _currentFetchedGroup, (group) => {
    _currentFetchedGroup = group;
    renderMemberPickAccountChips(group);
    markUnavailableMemberGroupChips();
  });
  markUnavailableMemberGroupChips();
  renderMemberPickAccountChips(_currentFetchedGroup);
  $("memberPickList").innerHTML = "";
  $("memberPickToolbar").style.display = "none";
  $("memberPickHint").textContent = "选择团体和对应账号后点「拉取」；成员信息来自官方目录。";
  $("memberPickDialog").showModal();
});
$("memberPickClose").addEventListener("click", () => $("memberPickDialog").close());

$("btnAddAllSubscribed").addEventListener("click", () => {
  const toAdd = _currentFetchedMembers.filter(m => m.is_subscribed);
  const added = addFetchedMembers(toAdd);
  if (!added.length) {
    uiAlert("所有已订阅成员均已在监控列表中！", "无需重复添加");
    return;
  }
  renderMemberPickItems();
  msg("✅ 已成功添加 " + added.length + " 位已订阅成员到监控列表！", "ok");
});

$("btnAddAllPastSubscribed").addEventListener("click", () => {
  const toAdd = _currentFetchedMembers.filter(m => m.is_past_subscribed);
  const added = addFetchedMembers(toAdd);
  if (!added.length) {
    uiAlert("所有曾订阅/离线成员均已在监控列表中！", "无需重复添加");
    return;
  }
  renderMemberPickItems();
  msg("✅ 已成功添加 " + added.length + " 位曾订阅成员（用于离线历史归档）！", "ok");
});

$("btnFetchMembers").addEventListener("click", async () => {
  const group = $("pickGroupChips").dataset.value || "";
  const account = $("pickAccountChips").dataset.value;
  const list = $("memberPickList");
  list.innerHTML = "";
  $("memberPickToolbar").style.display = "none";
  if (!SUPPORTED_MEMBER_GROUP_SET.has(group)) {
    $("memberPickHint").textContent = "请先选择受支持的团体。";
    return;
  }
  if (!account || getMemberAccountGroup(account) !== group) {
    $("memberPickHint").textContent = "请选择该团体下的 Message 账号。";
    return;
  }
  _currentFetchedGroup = group;
  $("memberPickHint").textContent = "正在拉取成员目录与订阅状态…";
  let data;
  try {
    data = await api("/api/members?account=" + encodeURIComponent(account));
  } catch (e) {
    $("memberPickHint").textContent = "拉取失败：" + e.message;
    return;
  }
  if (!data.ok) {
    $("memberPickHint").textContent = "❌ " + (data.errors || []).join("；");
    return;
  }

  _currentFetchedMembers = (data.members || []).map((m) => {
    let isSub = !!m.is_subscribed;
    if (!isSub) {
      if (m.sub_state === "active" || (m.subscription && m.subscription.state === "active")) {
        isSub = true;
      } else {
        const subState = m.sub_state || (m.subscription && m.subscription.state);
        const subEnd = m.sub_end || (m.subscription && m.subscription.end_at);
        if ((subState === "cancelled" || subState === "canceled") && subEnd) {
          try {
            const d = new Date(subEnd);
            if (!isNaN(d.getTime()) && Date.now() < d.getTime()) {
              isSub = true;
            }
          } catch(_) {}
        }
      }
    }
    const isPastSub = !isSub && !!(m.is_past_subscribed || m.sub_state === "expired" || m.sub_state);
    return Object.assign({}, m, { is_subscribed: isSub, is_past_subscribed: isPastSub });
  });
  _currentFetchedAccount = account;

  const subCount = data.subscribed_count !== undefined ? data.subscribed_count : _currentFetchedMembers.filter((m) => m.is_subscribed).length;
  const pastCount = data.past_subscribed_count !== undefined ? data.past_subscribed_count : _currentFetchedMembers.filter((m) => m.is_past_subscribed).length;
  const openCount = data.open_count !== undefined ? data.open_count : _currentFetchedMembers.filter((m) => m.state === "open").length;
  const totalCount = data.total !== undefined ? data.total : _currentFetchedMembers.length;

  $("memberPickHint").innerHTML = "📊 <b>" + account + "</b>：共 " + totalCount + " 项 · " +
    "<span class=\"member-pick-stat--subscribed\">🌟 当前订阅 " + subCount + " 人</span> · " +
    "<span class=\"member-pick-stat--past\">⏳ 曾订阅(离线归档) " + pastCount + " 人</span> · " +
    "🟢 在籍 " + openCount + " 人。<br><span class=\"member-pick-hint-detail\">💡 曾订阅成员亦可添加用于离线归档同步历史消息。</span>";

  // 渲染筛选 Chips
  const filterChips = $("memberPickFilterChips");
  filterChips.innerHTML = "";
  const filterOpts = [
    ["subscribed", "🌟 当前订阅 (" + subCount + ")"],
    ["past_subscribed", "⏳ 曾订阅/离线 (" + pastCount + ")"],
    ["open", "🟢 全部在籍 (" + openCount + ")"],
    ["all", "📋 全部 (" + totalCount + ")"],
  ];
  _memberPickFilter = subCount > 0 ? "subscribed" : (pastCount > 0 ? "past_subscribed" : "open");

  for (const [val, label] of filterOpts) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip" + (val === _memberPickFilter ? " active" : "");
    btn.textContent = label;
    btn.addEventListener("click", () => {
      filterChips.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      _memberPickFilter = val;
      renderMemberPickItems();
    });
    filterChips.appendChild(btn);
  }

  // 是否显示「一键添加所有已订阅」和「一键添加曾订阅」按钮
  const btnAddAll = $("btnAddAllSubscribed");
  if (subCount > 0) {
    btnAddAll.style.display = "inline-block";
    btnAddAll.textContent = "✨ 一键添加当前已订阅 (" + subCount + ")";
  } else {
    btnAddAll.style.display = "none";
  }

  const btnAddAllPast = $("btnAddAllPastSubscribed");
  if (pastCount > 0) {
    btnAddAllPast.style.display = "inline-block";
    btnAddAllPast.textContent = "📥 一键添加曾订阅 (" + pastCount + ")";
  } else {
    btnAddAllPast.style.display = "none";
  }

  $("memberPickToolbar").style.display = "flex";
  renderMemberPickItems();
});

$("btnSyncSubs").addEventListener("click", async () => {
  const btn = $("btnSyncSubs");
  btn.disabled = true;
  const oldText = btn.textContent;
  btn.textContent = "⏳ 正在同步…";
  try {
    msg("正在从各账号官方服务器同步最新订阅状态…", "");
    const res = await api("/api/subscriptions/sync", { method: "POST" });
    if (res.ok) {
      subscriptions = res.subscriptions || {};
      renderMembers();
      if (res.partial) {
        const detail = Object.entries(res.warnings || {}).map(([acc, reason]) => `${acc}: ${reason}`).join("；");
        msg("⚠️ 已完成部分账号订阅同步：" + detail, "warn");
      } else {
        msg("✅ 已成功同步各账号最新订阅状态！", "ok");
      }
    } else {
      msg("❌ 同步失败：" + (res.errors || []).join("；"), "err");
    }
  } catch (e) {
    msg("❌ 同步异常：" + e.message, "err");
  } finally {
    btn.disabled = false;
    btn.textContent = oldText;
  }
});

