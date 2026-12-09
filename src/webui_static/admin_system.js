/* admin_system.js — 日志、OpenID、用户/历史、高级 JSON、实用工具与入口初始化 */
// ── 日志 ─────────────────────────────────────────
const LOG_SOURCES = [["live", "实时"], ["system", "系统日志文件"], ["error", "错误日志文件"], ["audit", "管理审计日志"], ["response", "响应日志文件"]];
let logSource = "live";
let logSeq = 0;
let logTimer = null;

let logEntries = [];   // live 源累积（未过滤，供筛选重渲染）
let logLines = [];     // 文件源当前内容
let logErrOnly = false, logKeyword = "";
let logPaused = false;
let isSelectingLog = false;
let logNeedsFullRender = false;
let lastRenderedFileKey = "";

function hasLogSelection() {
  const view = $("logView");
  if (!view) return false;
  const sel = window.getSelection();
  if (!sel || sel.isCollapsed || sel.rangeCount === 0) return false;
  const anchorNode = sel.anchorNode;
  const focusNode = sel.focusNode;
  return (anchorNode && view.contains(anchorNode)) || (focusNode && view.contains(focusNode));
}

function isUserBusyWithLog() {
  return isSelectingLog || hasLogSelection();
}

function flashBtn(btn, text, ms = 1800) {
  if (!btn) return;
  const orig = btn.dataset.origText || btn.textContent;
  btn.dataset.origText = orig;
  btn.textContent = text;
  setTimeout(() => {
    btn.textContent = orig;
  }, ms);
}

function updateLogFilterInfo(shown, total) {
  const filterPart = (logErrOnly || logKeyword) ? `显示 ${shown} / ${total} 条` : "";
  const pausePart = logPaused ? "⏸ 刷新已暂停" : "";
  if (filterPart && pausePart) {
    $("logFilterInfo").textContent = `${filterPart}（${pausePart}）`;
  } else if (filterPart) {
    $("logFilterInfo").textContent = filterPart;
  } else if (pausePart) {
    $("logFilterInfo").textContent = pausePart;
  } else {
    $("logFilterInfo").textContent = "";
  }
}

function setLogSource(src) {
  logSource = src;
  logSeq = 0;
  logEntries = [];
  logLines = [];
  lastRenderedFileKey = "";
  logNeedsFullRender = false;
  $("logView").innerHTML = "";
  $("logSourceChips").querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c.dataset.src === src));
  if ($("btnClearLog")) {
    $("btnClearLog").style.display = (src === "live" ? "" : "none");
  }
  fetchLogs();
}

function createLogDiv(text, cls) {
  const div = document.createElement("div");
  if (cls) div.className = cls;
  div.textContent = text;
  return div;
}

function fullRenderLogs() {
  const view = $("logView");
  const kw = logKeyword.toLowerCase();
  const wasNearBottom = (view.scrollHeight - view.scrollTop - view.clientHeight) <= 60;
  view.innerHTML = "";
  let shown = 0, total = 0;

  if (logSource === "live") {
    total = logEntries.length;
    for (const e of logEntries) {
      if (logErrOnly && e.level !== "ERROR") continue;
      const line = e.ts + " [" + e.level + "] " + e.text;
      if (kw && !line.toLowerCase().includes(kw)) continue;
      view.appendChild(createLogDiv(line, "lg-" + e.level));
      shown++;
    }
  } else {
    total = logLines.length;
    for (const line of logLines) {
      if (logErrOnly && !line.includes("ERROR")) continue;
      if (kw && !line.toLowerCase().includes(kw)) continue;
      view.appendChild(createLogDiv(line, line.includes("ERROR") ? "lg-ERROR" : ""));
      shown++;
    }
  }

  updateLogFilterInfo(shown, total);
  if ($("logFollow").checked && (wasNearBottom || view.scrollTop === 0)) {
    view.scrollTop = view.scrollHeight;
  }
}

function appendLiveEntries(newEntries) {
  const view = $("logView");
  const kw = logKeyword.toLowerCase();
  const wasNearBottom = (view.scrollHeight - view.scrollTop - view.clientHeight) <= 60;

  for (const e of newEntries) {
    if (logErrOnly && e.level !== "ERROR") continue;
    const line = e.ts + " [" + e.level + "] " + e.text;
    if (kw && !line.toLowerCase().includes(kw)) continue;
    view.appendChild(createLogDiv(line, "lg-" + e.level));
  }

  while (view.childElementCount > 600) {
    view.removeChild(view.firstElementChild);
  }

  const total = logEntries.length;
  const shown = view.childElementCount;
  updateLogFilterInfo(shown, total);

  if ($("logFollow").checked && wasNearBottom) {
    view.scrollTop = view.scrollHeight;
  }
}

function renderLogs(forceFull = false) {
  if (forceFull || logSource !== "live") {
    fullRenderLogs();
  }
}

$("logErrOnly").addEventListener("change", () => {
  logErrOnly = $("logErrOnly").checked;
  fullRenderLogs();
});

$("logKeyword").addEventListener("input", () => {
  logKeyword = $("logKeyword").value.trim();
  fullRenderLogs();
});

$("logFollow").addEventListener("change", () => {
  if ($("logFollow").checked) {
    $("logView").scrollTop = $("logView").scrollHeight;
  }
});

const logViewEl = $("logView");
if (logViewEl) {
  logViewEl.addEventListener("mousedown", () => {
    isSelectingLog = true;
  });
}

window.addEventListener("mouseup", () => {
  if (isSelectingLog) {
    isSelectingLog = false;
    setTimeout(() => {
      if (!hasLogSelection() && logNeedsFullRender) {
        logNeedsFullRender = false;
        fullRenderLogs();
      }
    }, 100);
  }
});

document.addEventListener("selectionchange", () => {
  if (!isSelectingLog && !hasLogSelection() && logNeedsFullRender) {
    logNeedsFullRender = false;
    fullRenderLogs();
  }
});

if ($("btnPauseLog")) {
  $("btnPauseLog").addEventListener("click", () => {
    logPaused = !logPaused;
    if (logPaused) {
      $("btnPauseLog").textContent = "▶ 继续刷新";
      $("btnPauseLog").classList.add("active");
    } else {
      $("btnPauseLog").textContent = "⏸ 暂停刷新";
      $("btnPauseLog").classList.remove("active");
      fetchLogs();
    }
    updateLogFilterInfo($("logView").childElementCount, logSource === "live" ? logEntries.length : logLines.length);
  });
}

if ($("btnCopyLog")) {
  $("btnCopyLog").addEventListener("click", async () => {
    const view = $("logView");
    const sel = window.getSelection();
    let textToCopy = "";
    let isSel = false;

    if (sel && !sel.isCollapsed && hasLogSelection()) {
      textToCopy = sel.toString();
      isSel = true;
    } else {
      const divs = view.querySelectorAll("div");
      if (divs.length === 0) {
        flashBtn($("btnCopyLog"), "⚠️ 无可复制内容", 1500);
        return;
      }
      textToCopy = Array.from(divs).map(d => d.textContent).join("\n");
    }

    if (!textToCopy) {
      flashBtn($("btnCopyLog"), "⚠️ 无可复制内容", 1500);
      return;
    }

    try {
      await navigator.clipboard.writeText(textToCopy);
      const msg = isSel ? `已复制选中 (${textToCopy.length}字)` : `已复制全部 (${textToCopy.split("\n").length}行)`;
      flashBtn($("btnCopyLog"), "✅ " + msg, 1800);
    } catch (e) {
      const ta = document.createElement("textarea");
      ta.value = textToCopy;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
        flashBtn($("btnCopyLog"), "✅ 已复制到剪贴板", 1800);
      } catch (err) {
        flashBtn($("btnCopyLog"), "❌ 复制失败，请手动 Ctrl+C", 2000);
      }
      document.body.removeChild(ta);
    }
  });
}

if ($("btnClearLog")) {
  $("btnClearLog").addEventListener("click", () => {
    if (logSource === "live") {
      logEntries = [];
      logNeedsFullRender = false;
      $("logView").innerHTML = "";
      $("logFilterInfo").textContent = "已清空实时视图（仅展示后续新日志）";
    }
  });
}

function initLogChips() {
  const box = $("logSourceChips");
  if (box.childElementCount) return;
  for (const [src, label] of LOG_SOURCES) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip" + (src === logSource ? " active" : "");
    b.dataset.src = src;
    b.textContent = label;
    b.addEventListener("click", () => setLogSource(src));
    box.appendChild(b);
  }
}

async function fetchLogs() {
  if (logPaused) return;
  if (document.hidden) {
    $("logHint").textContent = "⏸ 页面在后台，已暂停刷新（回到前台自动恢复）";
    return;
  }
  let data;
  try {
    const url = logSource === "live"
      ? "/api/logs?source=live&after=" + logSeq
      : "/api/logs?source=" + logSource + "&tail=300";
    data = await api(url);
  } catch (e) { return; }        // 主程序重启间隙等场景，静默跳过这轮
  if (!data.ok) return;

  if (logSource === "live") {
    const newItems = data.entries || [];
    logSeq = data.seq;

    if (newItems.length > 0) {
      logEntries.push(...newItems);
      if (logEntries.length > 600) logEntries = logEntries.slice(-600);  // 防内存无限膨胀

      if (isUserBusyWithLog()) {
        logNeedsFullRender = true;
      } else if (logNeedsFullRender) {
        logNeedsFullRender = false;
        fullRenderLogs();
      } else {
        appendLiveEntries(newItems);
      }
    } else if (logNeedsFullRender && !isUserBusyWithLog()) {
      logNeedsFullRender = false;
      fullRenderLogs();
    }

    $("logHint").textContent = logEntries.length ? "" :
      "（暂无实时日志。独立模式下这里只有管理端进程自己的输出，主程序日志请切换到「系统日志文件」或「错误日志文件」。）";
  } else {
    logLines = data.lines || [];
    const currentKey = logLines.length + ":" + (logLines[logLines.length - 1] || "");
    const changed = (currentKey !== lastRenderedFileKey);
    lastRenderedFileKey = currentKey;

    $("logHint").textContent = !logLines.length ? "（日志文件为空或不存在）"
      : (data.file ? "文件: " + data.file + "（末尾 300 行）" : "");

    if (changed || logNeedsFullRender) {
      if (isUserBusyWithLog()) {
        logNeedsFullRender = true;
      } else {
        logNeedsFullRender = false;
        fullRenderLogs();
      }
    }
  }
}

function startLogPolling() {
  initLogChips();
  fetchLogs();
  if (logTimer === null) logTimer = setInterval(fetchLogs, 2000);
}
function stopLogPolling() {
  if (logTimer !== null) { clearInterval(logTimer); logTimer = null; }
}

// ── QQ openid 自动捕获 ───────────────────────────
let openidCtx = null;      // {bot, input}
let openidTimer = null;
// 本次会话里已暂存 Bot 密钥。新加的 Bot 还没保存进 config.json，
// 服务端返回的 qq_bot_status 里查不到它，只能前端自己记着。

async function openOpenidDialog(bot, personalInput, groupInput) {
  openidCtx = { bot: bot, personalInput: personalInput, groupInput: groupInput || personalInput, mode: "user" };
  $("openidBotName").textContent = bot.name || "(未命名)";
  $("openidAppId").textContent = "App ID: " + (bot.app_id || "（未填，请先在表格里填写）");
  $("openidSecret").value = "";
  $("openidSecret").classList.add("masked");
  $("openidSecretEye").textContent = "👁";
  chipGroup("openidMode", [["user", "单聊（用户 OpenID）→ 个人 OpenID"], ["group", "群聊（群 OpenID）→ 群 OpenID"]], "user");
  $("openidMode").querySelectorAll(".chip").forEach(c => {
    c.addEventListener("click", () => { openidCtx.mode = $("openidMode").dataset.value; });
  });
  $("openidNote").innerHTML = '选择「单聊」模式：<b>让目标用户给 Bot 发一条私聊消息</b>，结果填入个人 OpenID。<br>选择「群聊」模式：先把 Bot 拉进目标群，<b>在群里 @机器人 发一条消息</b>，结果填入群 OpenID。';
  const st = (qqBotStatus || []).find((s) => s.name === bot.name);
  const hasSecret = (st && st.client_secret) || secretsWritten.has(bot.name);
  $("openidSecretField").hidden = hasSecret;
  $("openidStatus").innerHTML = hasSecret
    ? '<span style="color:var(--muted)">将使用 .env 里已配置的 Client Secret。</span>'
    : "";
  $("openidStart").hidden = false;
  $("openidStop").hidden = true;
  $("openidDialog").showModal();
}

$("openidSecretEye").addEventListener("click", () => {
  const el = $("openidSecret");
  $("openidSecretEye").textContent = el.classList.toggle("masked") ? "👁" : "🚫";
});
$("openidClose").addEventListener("click", () => {
  stopOpenidPolling();
  $("openidDialog").close();
});

function setOpenidStatus(html, color) {
  $("openidStatus").innerHTML = '<span style="color:' + (color || "var(--text)") + '">' + html + "</span>";
}

$("openidStart").addEventListener("click", async () => {
  const bot = openidCtx.bot;
  clearAdminFieldValidation($("openidSecret"));
  if (!/^\d{1,20}$/.test(String(bot.app_id || "").trim())) {
    uiAlert("请先在表格里填写有效的 Bot App ID（1–20 位数字）");
    return;
  }
  const secretValue = $("openidSecret").value.trim();
  const secretRequired = !$("openidSecretField").hidden;
  if (secretRequired && (!secretValue || /[\r\n]/.test(secretValue) || secretValue.length > 16384)) {
    markAdminFieldInvalid($("openidSecret"), "Client Secret 必填，不能换行且最多 16384 位");
    uiAlert("请填写有效的 Client Secret");
    return;
  }
  const btn = $("openidStart");
  btn.disabled = true; btn.textContent = "连接中…";
  try {
    const data = await api("/api/qq_openid/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        app_id: bot.app_id,
        client_secret: $("openidSecret").value,
        bot_name: bot.name || "",
        mode: openidCtx.mode || "user",
      }),
    });
    if (!data.ok) { setOpenidStatus("❌ " + (data.errors || []).join("；"), "var(--err)"); return; }
    $("openidStart").hidden = true;
    $("openidStop").hidden = false;
    setOpenidStatus("⏳ 正在监听… " + openidListenInstruction(), "var(--accent)");
    startOpenidPolling();
  } catch (e) {
    setOpenidStatus("请求失败：" + e.message, "var(--err)");
  } finally {
    btn.disabled = false; btn.textContent = "开始监听";
  }
});

$("openidStop").addEventListener("click", async () => {
  stopOpenidPolling();
  try { await api("/api/qq_openid/stop", { method: "POST" }); } catch (e) { /* 忽略 */ }
  $("openidStart").hidden = false;
  $("openidStop").hidden = true;
  setOpenidStatus("已停止监听。", "var(--muted)");
});

function openidListenInstruction() {
  return (openidCtx?.mode || "user") === "group"
    ? "<b>请在目标群里 @机器人 发一条消息</b>"
    : "<b>请让目标用户现在给 Bot 发一条私聊消息</b>";
}

function startOpenidPolling() {
  stopOpenidPolling();
  openidTimer = setInterval(async () => {
    let st;
    try { st = await api("/api/qq_openid/status"); } catch (e) { return; }
    if (!st.ok) return;
    if (st.state === "captured") {
      stopOpenidPolling();
      if (!/^[A-Za-z0-9_-]{4,256}$/.test(String(st.openid || "").trim())) {
        setOpenidStatus("❌ 服务端返回的 OpenID 格式异常，未写入表格。", "var(--err)");
        return;
      }
      const isGroup = (openidCtx.mode || "user") === "group";
      if (isGroup) {
        openidCtx.bot.group_openid = st.openid;
        if (openidCtx.groupInput) openidCtx.groupInput.value = st.openid;
        markDirty();
        renderQqBots();
        $("openidStart").hidden = false; $("openidStop").hidden = true;
        setOpenidStatus("✅ 已捕获群 OpenID" + (st.sender ? "（来自 " + esc(st.sender) + "）" : "") +
          "<br><code>" + esc(st.openid) + "</code><br>已填入 <b>群 OpenID</b>，别忘了点底部「保存并热重载」。", "var(--ok)");
        msg("✅ 已获取群 OpenID 并填入群 OpenID 列，记得保存", "ok");
      } else {
        openidCtx.bot.target_openid = st.openid;
        if (openidCtx.personalInput) openidCtx.personalInput.value = st.openid;
        markDirty();
        renderQqBots();
        $("openidStart").hidden = false; $("openidStop").hidden = true;
        setOpenidStatus("✅ 已捕获" + (st.sender ? "（来自 " + esc(st.sender) + "）" : "") +
          "<br><code>" + esc(st.openid) + "</code><br>已填入 <b>个人 OpenID</b>，别忘了点底部「保存并热重载」。", "var(--ok)");
        msg("✅ 已获取 OpenID 并填入个人 OpenID 列，记得保存", "ok");
      }
    } else if (st.state === "error") {
      stopOpenidPolling();
      $("openidStart").hidden = false;
      $("openidStop").hidden = true;
      setOpenidStatus("❌ " + esc(st.error || "监听失败"), "var(--err)");
    } else if (st.state === "waiting" || st.state === "connecting") {
      setOpenidStatus("⏳ 正在监听… " + openidListenInstruction() +
        (st.seconds_left ? "<br><span style='color:var(--muted)'>剩余 " + st.seconds_left + " 秒</span>" : ""),
        "var(--accent)");
    }
  }, 2000);
}
function stopOpenidPolling() {
  if (openidTimer !== null) { clearInterval(openidTimer); openidTimer = null; }
}

// ── Bot 智能指令授权 OpenID 管理 ───────────────────────────
window._cmdOpenids = [];
let _editingCmdOpenidIdx = -1;

function renderCmdOpenids() {
  const container = $("cmdOpenidList");
  if (!container) return;
  container.innerHTML = "";

  const mode = ($("cmdMode") && $("cmdMode").value) || "configured";
  const countBadge = $("cmdWhitelistCountBadge");
  if (countBadge) countBadge.textContent = `${(window._cmdOpenids || []).length} 个授权`;

  const banner = $("cmdModeHintBanner");
  if (banner) {
    if (mode === "configured") {
      banner.innerHTML = "🎯 <b>自动授权模式（推荐）</b>：系统会自动允许上方【QQ 官方 Bot】列表中所有已配置的群聊与私聊对象使用指令，无需在此手动添加。下方白名单将作为额外补充授权。";
      banner.style.borderColor = "var(--ok)";
    } else if (mode === "whitelist") {
      banner.innerHTML = "🔒 <b>严格白名单模式</b>：仅允许下方列表中明确登记的 OpenID 响应指令与社媒解析，其他未登记的群聊或私聊将静默忽略。";
      banner.style.borderColor = "var(--accent)";
    } else if (mode === "all") {
      banner.innerHTML = "🌐 <b>全开放模式</b>：任何人在任意群聊 @机器人 或私聊 Bot 时均可使用指令与社媒自动解析。";
      banner.style.borderColor = "var(--border)";
    }
  }

  const list = window._cmdOpenids || [];
  if (list.length === 0) {
    const emptyDiv = document.createElement("div");
    emptyDiv.style.cssText = "padding: 16px; text-align: center; color: var(--muted); font-size: 13px; border: 1px dashed var(--border); border-radius: 8px;";
    emptyDiv.innerHTML = mode === "configured"
      ? "暂无额外白名单（当前为自动模式，上方 Bot 列表中的所有群/用户已自动授权）。点击右上角「＋ 添加授权 OpenID」可补充额外授权。"
      : "暂无授权 OpenID。点击右上角「＋ 添加授权 OpenID」或「⚡ 一键导入上方 Bot 目标」添加。";
    container.appendChild(emptyDiv);
    return;
  }

  list.forEach((item, idx) => {
    const card = document.createElement("div");
    card.className = "cmd-openid-card";

    const left = document.createElement("div");
    left.className = "cmd-openid-main";

    const typeTag = document.createElement("span");
    const isGroup = item.type === "group";
    typeTag.className = "sub-filter-tag cmd-openid-type " + (isGroup ? "" : "all");
    typeTag.textContent = isGroup ? "👥 群聊" : "👤 私聊";

    const nameSpan = document.createElement("span");
    nameSpan.className = "cmd-openid-name";
    nameSpan.textContent = item.name || (isGroup ? "未命名群聊" : "未命名用户");
    nameSpan.title = item.name || "";

    const code = document.createElement("code");
    code.className = "cmd-openid-code";
    code.textContent = item.openid;
    code.title = "点击复制 OpenID";
    code.onclick = () => {
      copyText(item.openid);
      msg("已复制 OpenID: " + item.openid, "ok");
    };

    left.append(typeTag, nameSpan, code);

    const right = document.createElement("div");
    right.className = "cmd-openid-actions";

    const btnCopy = document.createElement("button");
    btnCopy.className = "btn small";
    btnCopy.type = "button";
    btnCopy.textContent = "📋 复制";
    btnCopy.onclick = () => {
      copyText(item.openid);
      msg("已复制 OpenID: " + item.openid, "ok");
    };

    const btnEdit = document.createElement("button");
    btnEdit.className = "btn small";
    btnEdit.type = "button";
    btnEdit.textContent = "✏️ 编辑";
    btnEdit.onclick = () => openCmdOpenidDialog(idx);

    const btnDel = mkDelBtn(() => {
      window._cmdOpenids.splice(idx, 1);
      markDirty();
      renderCmdOpenids();
    });
    btnDel.title = "删除此授权";

    right.append(btnCopy, btnEdit, btnDel);
    card.append(left, right);
    container.appendChild(card);
  });
}

function bindQqCommandSettingsDialog() {
  const dialog = $("qqCommandSettingsDialog");
  const trigger = $("btnQqCommandSettings");
  if (!dialog || !trigger) return;
  trigger.addEventListener("click", () => {
    try {
      dialog.showModal();
      $("cmdSocialTranslate")?.focus();
    } catch (e) {
      console.warn("打开 QQ Bot 设置失败:", e);
    }
  });
  document.querySelectorAll("[data-qq-command-dialog-close]").forEach((button) => {
    button.addEventListener("click", () => dialog.close());
  });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => {
    if (document.contains(trigger)) trigger.focus();
  });
}
bindQqCommandSettingsDialog();

function openCmdOpenidDialog(idx = -1) {
  _editingCmdOpenidIdx = idx;
  const isEdit = idx >= 0;
  const item = isEdit ? window._cmdOpenids[idx] : { openid: "", name: "", type: "group" };

  $("cmdOpenidDlgTitle").textContent = isEdit ? "编辑授权 OpenID" : "添加授权 OpenID";
  $("cmdOpenidInput").value = item.openid || "";
  $("cmdOpenidName").value = item.name || "";

  const radios = document.getElementsByName("cmdOpenidType");
  for (const r of radios) {
    r.checked = r.value === (item.type || "group");
  }

  $("cmdOpenidDialog").showModal();
}

function initCmdOpenidEvents() {
  $("cmdMode")?.addEventListener("change", () => {
    renderCmdOpenids();
  });

  $("btnAddCmdOpenid")?.addEventListener("click", () => {
    openCmdOpenidDialog(-1);
  });

  $("cmdOpenidCancel")?.addEventListener("click", () => {
    $("cmdOpenidDialog").close();
  });

  $("cmdOpenidSave")?.addEventListener("click", () => {
    const rawOpenid = ($("cmdOpenidInput").value || "").trim().toUpperCase();
    clearAdminFieldValidation($("cmdOpenidInput"));
    clearAdminFieldValidation($("cmdOpenidName"));
    const isMaskedOpenid = rawOpenid.includes("****");
    if (!/^[A-Z0-9_-]{4,256}$/.test(rawOpenid) && !isMaskedOpenid) {
      markAdminFieldInvalid($("cmdOpenidInput"), "OpenID 只能包含字母、数字、下划线或连字符（4–256 位）");
      uiAlert("请输入有效的 OpenID（4–256 位字母、数字或下划线）");
      return;
    }
    const name = ($("cmdOpenidName").value || "").trim();
    if (name.length > 128 || /[\r\n]/.test(name)) {
      markAdminFieldInvalid($("cmdOpenidName"), "备注最多 128 位且不能换行");
      uiAlert("备注最多 128 位且不能换行");
      return;
    }
    let type = "group";
    const radios = document.getElementsByName("cmdOpenidType");
    for (const r of radios) {
      if (r.checked) type = r.value;
    }

    const newItem = { openid: rawOpenid, name: name, type: type };
    if (_editingCmdOpenidIdx >= 0) {
      window._cmdOpenids[_editingCmdOpenidIdx] = newItem;
    } else {
      const exists = window._cmdOpenids.some(x => x.openid === rawOpenid);
      if (exists) {
        msg("该 OpenID 已在列表中，已更新其信息", "ok");
        const i = window._cmdOpenids.findIndex(x => x.openid === rawOpenid);
        window._cmdOpenids[i] = newItem;
      } else {
        window._cmdOpenids.push(newItem);
      }
    }
    $("cmdOpenidDialog").close();
    markDirty();
    renderCmdOpenids();
    msg("已保存授权 OpenID", "ok");
  });

  $("btnSyncBotOpenids")?.addEventListener("click", () => {
    const bots = config.qq_official_bots || [];
    let count = 0;
    bots.forEach(bot => {
      const bName = bot.remark || bot.name || "Bot";
      if (bot.target_openid && bot.target_openid.trim()) {
        const oid = bot.target_openid.trim().toUpperCase();
        if (!window._cmdOpenids.some(x => x.openid === oid)) {
          window._cmdOpenids.push({
            openid: oid,
            name: `${bName}-私聊`,
            type: "user"
          });
          count++;
        }
      }
      if (bot.group_openid && bot.group_openid.trim()) {
        const gid = bot.group_openid.trim().toUpperCase();
        if (!window._cmdOpenids.some(x => x.openid === gid)) {
          window._cmdOpenids.push({
            openid: gid,
            name: `${bName}-群聊`,
            type: "group"
          });
          count++;
        }
      }
    });
    if (count > 0) {
      markDirty();
      renderCmdOpenids();
      msg(`✅ 已从上方 Bot 列表成功导入 ${count} 个目标 OpenID`, "ok");
    } else {
      msg("上方 Bot 列表中的 OpenID 已全部存在于白名单中", "ok");
    }
  });
}

// ── 用户管理 ─────────────────────────────────────
let minPwLen = 8;

let currentPermUser = null;
let currentPermRevision = null;

function updatePermFieldStates() {
  const enabled = $("permBlogTranslateEnabled").checked;
  $("permDailyLimit").disabled = !enabled;
  $("permExpiryForever").disabled = !enabled;
  $("permExpiryCustom").disabled = !enabled;
  $("permExpiresAt").disabled = !enabled;
  $("permQuotaSection").style.opacity = enabled ? "1" : "0.5";
  $("permExpirySection").style.opacity = enabled ? "1" : "0.5";
}

function openUserPermissionDialog(u) {
  currentPermUser = u;
  const grants = u.permission_grants || {};
  const transGrant = grants["archive.blog.translate"];
  currentPermRevision = transGrant ? transGrant.revision : null;

  $("permTargetUser").textContent = u.username;
  $("permTargetRole").textContent = u.role;
  const isEnabled = !!transGrant;
  $("permBlogTranslateEnabled").checked = isEnabled;
  $("permDailyLimit").value = transGrant ? (transGrant.daily_limit || 10) : 10;

  if (transGrant && transGrant.expires_at) {
    $("permExpiryCustom").checked = true;
    $("permExpiryForever").checked = false;
    $("permExpiryCustomWrap").hidden = false;
    const dt = new Date(transGrant.expires_at * 1000);
    const pad = (n) => String(n).padStart(2, "0");
    const localIso = `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
    $("permExpiresAt").value = localIso;
  } else {
    $("permExpiryForever").checked = true;
    $("permExpiryCustom").checked = false;
    $("permExpiryCustomWrap").hidden = true;
    $("permExpiresAt").value = "";
  }
  updatePermFieldStates();
  $("userPermissionDialog").showModal();
}

$("permBlogTranslateEnabled").addEventListener("change", updatePermFieldStates);
$("permExpiryForever").addEventListener("change", () => {
  $("permExpiryCustomWrap").hidden = true;
});
$("permExpiryCustom").addEventListener("change", () => {
  $("permExpiryCustomWrap").hidden = false;
});
$("userPermCancel").addEventListener("click", () => {
  $("userPermissionDialog").close();
});
$("userPermSave").addEventListener("click", async () => {
  if (!currentPermUser) return;
  const enabled = $("permBlogTranslateEnabled").checked;
  const dailyLimit = parseInt($("permDailyLimit").value, 10);
  if (enabled && (!dailyLimit || dailyLimit <= 0)) {
    msg("每日上限必须是有效正整数", "warn");
    return;
  }
  let expiresAt = null;
  if (enabled && $("permExpiryCustom").checked) {
    const val = $("permExpiresAt").value;
    if (!val) {
      msg("请指定有效的到期时间", "warn");
      return;
    }
    const ts = new Date(val).getTime() / 1000;
    if (isNaN(ts)) {
      msg("到期时间格式无效", "warn");
      return;
    }
    expiresAt = ts;
  }

  const payload = {
    action: "set_permissions",
    username: currentPermUser.username,
    permission: "archive.blog.translate",
    enabled: enabled,
    daily_limit: dailyLimit || 10,
    expires_at: expiresAt,
  };
  if (currentPermRevision !== null) {
    payload.expected_revision = currentPermRevision;
  }

  $("userPermSave").disabled = true;
  try {
    const res = await api("/api/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      msg("❌ " + (res.errors || []).join("；"), "err");
      return;
    }
    msg("✅ 权限已更新", "ok");
    $("userPermissionDialog").close();
    refreshUsers();
  } catch (e) {
    msg("保存权限失败: " + e.message, "err");
  } finally {
    $("userPermSave").disabled = false;
  }
});

async function refreshUsers() {
  const tbody = $("userRows");
  // 显示骨架屏 loading 状态
  tbody.innerHTML = '<tr><td colspan="5" class="admin-table-state">⏳ 加载用户列表中...</td></tr>';
  let data;
  try {
    data = await api("/api/users");
  } catch (e) {
    console.error("[refreshUsers] API 请求失败:", e);
    tbody.innerHTML = '<tr><td colspan="5" class="admin-table-state admin-table-state--error">❌ 加载失败：' + esc(e.message) + '</td></tr>';
    return;
  }
  if (!data.ok) {
    const errMsg = (data.errors || ["接口返回 ok=false"]).join("；");
    console.error("[refreshUsers] API 返回错误:", errMsg);
    tbody.innerHTML = '<tr><td colspan="5" class="admin-table-state admin-table-state--error">❌ ' + esc(errMsg) + '</td></tr>';
    return;
  }
  minPwLen = data.min_password_len || 8;
  tbody.innerHTML = "";
  if (!data.users || data.users.length === 0) {
    tbody.innerHTML = '<tr><td colspan="5" class="admin-table-state">暂无用户数据</td></tr>';
    return;
  }
  const adminCount = data.users.filter((u) => u.role === "admin").length;
  for (const u of data.users) {
    const tr = document.createElement("tr");
    const when = u.created_at ? formatDateTime(u.created_at) : "—";
    
    // 附加权限列展示
    let permsHtml = '<span class="admin-status-badge muted">无</span>';
    if (u.role === "admin") {
      permsHtml = '<span class="admin-status-badge ok" title="管理员默认拥有全部功能权限">全部功能</span>';
    } else {
      const grants = u.permission_grants || {};
      const transGrant = grants["archive.blog.translate"];
      if (transGrant) {
        const nowSec = Date.now() / 1000;
        const isExpired = transGrant.expires_at && nowSec > transGrant.expires_at;
        if (isExpired) {
          const expStr = formatDateTime(transGrant.expires_at);
          permsHtml = '<span class="admin-status-badge muted" title="已于 ' + esc(expStr) + ' 到期">博客翻译 (已到期)</span>';
        } else {
          const expTitle = transGrant.expires_at
            ? "每日上限 " + (transGrant.daily_limit || 10) + " 次，到期时间：" + formatDateTime(transGrant.expires_at)
            : "每日上限 " + (transGrant.daily_limit || 10) + " 次，长期有效";
          permsHtml = '<span class="admin-status-badge ok" title="' + esc(expTitle) + '">博客翻译</span>';
        }
      }
    }

    tr.innerHTML = "<td><b>" + esc(u.username) + "</b>" +
      (u.is_me ? ' <span class="admin-status-badge ok admin-user-current">当前登录</span>' : "") + "</td>" +
      "<td>" + (u.role === "admin" ? '<span class="admin-status-badge ok">admin</span>'
                                   : '<span class="admin-status-badge muted">viewer</span>') +
      "</td><td>" + permsHtml + "</td><td>" + esc(when) + "</td>";
    const td = document.createElement("td");
    td.className = "admin-table-actions-cell admin-nowrap";
    const actions = document.createElement("div");
    actions.className = "admin-row-actions";
    actions.appendChild(mkBtn("改密码", () => openSecretDialog(
      "重置密码：" + u.username,
      "保存后该用户所有已登录会话立即失效，需用新密码重新登录。",
      [{ env: "__password__", label: "新密码", required: true,
         help: "至少 " + minPwLen + " 位。" }],
      null, { userAction: { action: "passwd", username: u.username } })));

    if (u.role !== "admin") {
      actions.appendChild(mkBtn("权限设置", () => openUserPermissionDialog(u)));
    }

    // 最后一个 admin 不给降级入口；其余可切换角色
    const canToggle = !(u.role === "admin" && adminCount <= 1);
    if (canToggle) {
      const target = u.role === "admin" ? "viewer" : "admin";
      actions.appendChild(mkBtn("改为 " + target, async () => {
        if (!(await uiConfirm("把 " + u.username + " 的角色改为 " + target + "？",
                              { title: "修改角色", yesText: "确定" }))) return;
        await userAction({ action: "role", username: u.username, role: target });
      }));
    }
    if (!u.is_me && canToggle) {
      actions.appendChild(mkDelBtn(async () => {
        if (!(await uiConfirm("删除用户 " + u.username + "？该账号将立即失去访问权限。",
                              { title: "删除用户", yesText: "删除", danger: true }))) return;
        await userAction({ action: "delete", username: u.username });
      }));
    }
    td.appendChild(actions);
    tr.appendChild(td);
    tbody.appendChild(tr);
  }
}

async function userAction(payload) {
  try {
    const data = await api("/api/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!data.ok) { msg("❌ " + (data.errors || []).join("；"), "err"); return false; }
    msg("✅ " + (data.message || "已完成"), "ok");
    refreshUsers();
    return true;
  } catch (e) {
    msg("操作失败：" + e.message, "err");
    return false;
  }
}

$("btnAddUser").addEventListener("click", () => {
  $("newUserName").value = "";
  $("newUserPw").value = "";
  $("newUserPw").classList.add("masked");
  $("newUserPwEye").textContent = "👁";
  $("btnCopyPw").hidden = true;
  $("genPwHint").textContent = "";
  $("pwLenHint").textContent = "至少 " + minPwLen + " 位";
  chipGroup("newUserRole", [["viewer", "viewer（只看归档）"], ["admin", "admin（完整权限）"]], "viewer");
  $("newUserRoleHelp").textContent = "访客选 viewer：他们只能打开消息归档，碰不到配置和凭证。";
  $("userDialog").showModal();
  $("newUserName").focus();
});
$("userCancel").addEventListener("click", () => $("userDialog").close());
$("newUserPwEye").addEventListener("click", () => {
  const el = $("newUserPw");
  $("newUserPwEye").textContent = el.classList.toggle("masked") ? "👁" : "🚫";
});

// 一键生成强随机密码：不必在输入框里打字，绕开密码管理器浮层的干扰
function randomPassword(len) {
  // 去掉容易混淆的 0/O/1/l/I，方便口头或抄写转达
  const set = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789!@#%&*-_=+";
  const buf = new Uint32Array(len);
  crypto.getRandomValues(buf);
  return [...buf].map((n) => set[n % set.length]).join("");
}
$("btnGenPw").addEventListener("click", () => {
  const pw = randomPassword(16);
  const el = $("newUserPw");
  el.value = pw;
  el.classList.remove("masked");          // 生成后直接显示，方便记录
  $("newUserPwEye").textContent = "🚫";
  $("btnCopyPw").hidden = false;
  $("genPwHint").textContent = "已生成，请复制并转告对方（此后不再显示）";
});
$("btnCopyPw").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("newUserPw").value);
    $("genPwHint").textContent = "✅ 已复制到剪贴板";
  } catch (e) {
    $("newUserPw").select();
    $("genPwHint").textContent = "已选中，按 Ctrl+C 复制";
  }
});
$("userSave").addEventListener("click", async () => {
  clearAdminFieldValidation($("newUserName"));
  clearAdminFieldValidation($("newUserPw"));
  const username = $("newUserName").value.trim();
  const password = $("newUserPw").value;
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(username)) {
    markAdminFieldInvalid($("newUserName"), "用户名只能使用字母、数字、下划线和连字符（最多 64 位）");
    uiAlert("用户名只能使用字母、数字、下划线和连字符（最多 64 位）");
    return;
  }
  if (password.length < minPwLen) {
    markAdminFieldInvalid($("newUserPw"), "密码至少 " + minPwLen + " 位");
    uiAlert("密码至少 " + minPwLen + " 位");
    return;
  }
  if (password.length > 256 || /[\r\n]/.test(password)) {
    markAdminFieldInvalid($("newUserPw"), "密码不能换行且最多 256 位");
    uiAlert("密码不能换行且最多 256 位");
    return;
  }
  const btn = $("userSave");
  btn.disabled = true; btn.textContent = "创建中…";
  const ok = await userAction({
    action: "add", username: username, password: password,
    role: $("newUserRole").dataset.value,
  });
  btn.disabled = false; btn.textContent = "创建";
  if (ok) { $("newUserPw").value = ""; $("userDialog").close(); }
});

// ── 配置历史 ─────────────────────────────────────
async function restoreHistory(name, when) {
  if (!(await uiConfirm("恢复到 " + when + " 的配置？\n当前版本会先快照，之后可再撤销。",
                        { title: "恢复历史版本", yesText: "恢复" }))) return;
  const submittedRevision = configRevision;
  if (!submittedRevision || configRevisionStale) {
    msg("配置版本尚未确认；请载入最新版后重新恢复。", "err");
    return;
  }
  try {
    const res = await api("/api/config/restore", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name, expected_revision: submittedRevision }),
    });
    if (!res.ok) {
      if (await handleConfigRevisionFailure({ data: res }, "恢复历史配置")) return;
      msg("❌ " + (res.errors || [res.message || "恢复失败"]).join("\n"), "err");
      return;
    }
    configRevision = res.revision || null;
    secretRevision = configRevision;
    configRevisionStale = !configRevision;
    await loadConfig();
    renderConfigSaveOutcome(res, "历史配置恢复");
    msg(res.reload?.config === "loaded" ? "✅ 历史配置已恢复并加载" : "⚠️ 已恢复；运行状态见下方",
        res.reload?.config === "loaded" ? "ok" : "err");
    document.querySelector('[data-tab="advanced"]').click();
  } catch (e) {
    if (await handleConfigRevisionFailure(e, "恢复历史配置")) return;
    msg("恢复失败：" + e.message, "err");
  }
}

async function viewHistory(name, when) {
  let data;
  try { data = await api("/api/config/history?name=" + encodeURIComponent(name)); }
  catch (e) { msg("读取快照失败：" + e.message, "err"); return; }
  if (!data.ok) { msg("❌ " + (data.errors || []).join("；"), "err"); return; }
  $("historyViewTitle").textContent = "历史快照 · " + when;
  $("historyViewContent").textContent = safeHistoryPreview(data.preview);
  const restoreBtn = $("historyViewRestore");
  restoreBtn.onclick = () => { $("historyViewDialog").close(); restoreHistory(name, when); };
  $("historyViewDialog").showModal();
}
$("historyViewClose").addEventListener("click", () => $("historyViewDialog").close());

async function refreshHistory() {
  let data;
  try { data = await api("/api/config/history"); } catch (e) { return; }
  if (!data.ok) return;
  const tbody = $("historyRows");
  tbody.innerHTML = "";
  $("historyEmpty").hidden = data.history.length > 0;
  for (const h of data.history) {
    const tr = document.createElement("tr");
    const when = formatDateTime(h.mtime_epoch);
    tr.innerHTML = "<td>" + esc(when) + "</td><td>" + (h.size / 1024).toFixed(1) + " KB</td>";
    const td = document.createElement("td");
    td.className = "admin-table-actions-cell admin-nowrap";
    const actions = document.createElement("div");
    actions.className = "admin-row-actions";
    actions.append(
      mkBtn("查看", () => viewHistory(h.name, when)),
      mkBtn("恢复", () => restoreHistory(h.name, when)),
    );
    td.appendChild(actions);
    tr.appendChild(td);
    tbody.appendChild(tr);
  }
}

// ── 高级 JSON ────────────────────────────────────
function updateRawJsonSyncStatus() {
  const status = $("rawJsonSyncStatus");
  const raw = $("rawJson");
  if (!status || !raw) return;
  let same = false;
  try {
    const parsed = JSON.parse(raw.value);
    same = deepEqual(parsed, config);
  } catch (_) {}
  status.textContent = same ? "与表单一致" : "有未应用修改";
  status.className = "admin-status-badge " + (same ? "muted" : "warn");
}
function refreshRawJson() {
  $("rawJson").value = JSON.stringify(config, null, 2);
  updateRawJsonSyncStatus();
}
$("btnResetJson").addEventListener("click", () => {
  collectGeneral();
  collectChannels();
  collectSocial();
  refreshRawJson();
});
$("btnApplyJson").addEventListener("click", () => {
  try {
    const obj = JSON.parse($("rawJson").value);
    if (typeof obj !== "object" || obj === null || Array.isArray(obj)) throw new Error("必须是 JSON 对象");
    config = obj;
    markDirty(); renderAll();
    msg("已应用到表单（尚未保存）", "ok");
  } catch (e) {
    msg("JSON 解析失败：" + e.message, "err");
  }
});
$("rawJson").addEventListener("input", updateRawJsonSyncStatus);

// ── 小工具 ───────────────────────────────────────
function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
function mkBtn(text, onClick, extraCls) {
  const b = document.createElement("button");
  b.className = "btn small" + (extraCls ? " " + extraCls : "");
  b.type = "button";
  if (typeof text === "string" && text.includes("<")) b.innerHTML = text;
  else b.textContent = text;
  b.addEventListener("click", onClick);
  return b;
}
function mkDelBtn(onClick, label = "删除") {
  const b = document.createElement("button");
  b.className = "btn small danger";
  b.type = "button";
  b.innerHTML = '<span class="admin-button-icon">🗑️</span><span>' + esc(label) + '</span>';
  b.title = label;
  b.addEventListener("click", onClick);
  return b;
}
function mkInput(value, onChange, placeholder, style) {
  const input = document.createElement("input");
  input.type = "text";
  input.value = value;
  if (placeholder) input.placeholder = placeholder;
  if (style) input.style.cssText = style;
  // 脏状态由文档级 input/change 委托统一更新，避免控件事件重复收集配置。
  input.addEventListener("input", () => { onChange(input.value, input); });
  return input;
}
function mkTableInput(value, onChange, placeholder, className) {
  const input = mkInput(value, onChange, placeholder);
  input.className = "admin-table-input" + (className ? " " + className : "");
  return input;
}

function renderAll() { renderGeneral(); renderChannels(); renderSocial(); renderAccounts(); renderMembers(); refreshRawJson(); }

["scheduleDayStart", "scheduleNightStart", "sleepStart", "sleepEnd", "schedulePause"].forEach((id) => {
  const el = $(id);
  if (el) el.addEventListener("input", updateScheduleState);
  if (el) el.addEventListener("change", updateScheduleState);
});

// ── 入口 ─────────────────────────────────────────
$("btnSave").addEventListener("click", saveConfig);
$("btnReloadFile").addEventListener("click", async () => {
  flushDirtyStateNow();
  if (configRevisionStale || configConflictDraft) {
    await reloadLatestAndMergeConflictDraft();
    return;
  }
  if (dirty && !(await uiConfirm("有未保存的修改，确定放弃并重新读取？",
                                 { yesText: "放弃修改", danger: true }))) return;
  loadConfig();
});
$("btnRetryReload")?.addEventListener("click", () => {
  if ($("btnRetryReload").dataset.action === "reload") retrySavedConfigReload();
  else refreshConfigApplicationStatus();
});
$("btnCloseSaveOutcome")?.addEventListener("click", () => {
  const outcome = $("saveOutcome");
  if (outcome) outcome.hidden = true;
});
$("btnViewSaveOutcome")?.addEventListener("click", () => {
  const outcome = $("saveOutcome");
  if (!outcome) return;
  outcome.hidden = false;
  outcome.classList.remove("pulse");
  void outcome.offsetWidth;
  outcome.classList.add("pulse");
  outcome.focus({ preventScroll: true });
});
$("btnRestart").addEventListener("click", async () => {
  flushDirtyStateNow();
  if (dirty && !(await uiConfirm(
    "有未保存的修改，重启将放弃它们。\n要先保存的话请点「取消」回去保存。",
    { title: "重启主程序", yesText: "放弃修改并继续", danger: true }))) return;
  if (!(await uiConfirm("确定重启主程序？\n推送轮询会中断几秒，重启后 .env 里的新凭证会生效。",
                        { title: "重启主程序", yesText: "重启" }))) return;
  try {
    const data = await api("/api/restart", { method: "POST" });
    if (!data.ok) { msg("❌ " + (data.errors || []).join("\n"), "err"); return; }
  } catch (e) {
    msg("重启请求失败：" + e.message, "err");
    return;
  }
  msg("🔁 主程序重启中，等待恢复…", "");
  setDirty(false);
  const t0 = Date.now();
  while (Date.now() - t0 < 60000) {
    await new Promise((r) => setTimeout(r, 1500));
    try {
      const resp = await fetch("/api/config", {
        cache: "no-store",
      });
      if (resp.ok) {
        await loadConfig();
        msg("✅ 主程序已重启完成", "ok");
        return;
      }
    } catch (e) { /* 服务还没起来，继续等 */ }
  }
  msg("⚠️ 等待超时（60s）：请到终端检查主程序是否成功重启", "err");
});
// 标签页从后台切回时立即刷新（轮询在 document.hidden 时是暂停的）
document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  if (statusTimer !== null) fetchStatus();
  if (instagramMonitorTimer !== null) refreshInstagramMonitorRuntime();
  if (logTimer !== null) fetchLogs();
});
window.addEventListener("pagehide", () => {
  configApplicationPageActive = false;
  stopConfigApplicationPolling();
});
window.addEventListener("pageshow", () => {
  if (configApplicationPageActive) return;
  configApplicationPageActive = true;
  if (configApplicationId && configApplicationLatest?.state === "pending") {
    startConfigApplicationPolling();
  }
});

// ── 登录状态 ─────────────────────────────────────
window.webAdminRole = "pending";
(async function initAuth() {
  try {
    let me = await (await fetch("/api/auth/me", { cache: "no-store" })).json();
    if (me.auth_enabled && !me.user && me.refresh_available && await silentRefreshAdminToken()) {
      me = await (await fetch("/api/auth/me", { cache: "no-store" })).json();
    }
    const role = me.auth_enabled && me.user ? me.user.role : null;
    const isAdmin = role === "admin" || !me.auth_enabled;
    window.webAdminRole = isAdmin ? "admin" : role;
    if (me.auth_enabled && me.user) {
      $("whoami").textContent = me.user.username;
      if ($("userMenuName")) $("userMenuName").textContent = "👤 " + me.user.username;
      if ($("userMenuRole")) $("userMenuRole").textContent = me.user.role === "admin" ? "系统管理员" : "普通用户";
      if ($("userDropdown")) { $("userDropdown").hidden = false; $("userDropdown").style.display = "inline-block"; }
      $("btnLogout").hidden = false;
      if ($("btnChangePw")) $("btnChangePw").hidden = false;
    } else {
      if ($("userDropdown")) { $("userDropdown").hidden = true; $("userDropdown").style.display = "none"; }
    }
    if ($("tabUsers")) $("tabUsers").hidden = role !== "admin";
    if ($("tabTasks")) $("tabTasks").hidden = !isAdmin;
    if ($("tab-tasks")) $("tab-tasks").hidden = !isAdmin;
    window.dispatchEvent(new Event("webadminauthready"));
  } catch (e) {
    window.webAdminRole = null;
    if ($("tabTasks")) $("tabTasks").hidden = true;
    if ($("tab-tasks")) $("tab-tasks").hidden = true;
    window.dispatchEvent(new Event("webadminauthready"));
  }
})();
$("btnLogout").addEventListener("click", async () => {
  if (dirty && !(await uiConfirm("有未保存的修改，确定登出？", { yesText: "登出", danger: true }))) return;
  try { await fetch("/api/auth/logout", { method: "POST" }); } catch (e) { /* 忽略 */ }
  try { localStorage.removeItem("webAdminToken"); } catch (e) { /* 主题偏好保留 */ }
  setDirty(false);
  location.href = "/login";
});

// ── 修改个人密码 ──────────────────────────────────
(function bindChangePwDialog() {
  const dlg = $("changePwDialog");
  const btn = $("btnChangePw");
  if (!dlg || !btn) return;
  const oldPw = $("cpOldPw"), newPw = $("cpNewPw"), confirmPw = $("cpConfirmPw"), err = $("cpError");
  const toggleEye = (input, eye) => {
    if (input.classList.contains("masked")) {
      input.classList.remove("masked");
      eye.textContent = "🙈";
    } else {
      input.classList.add("masked");
      eye.textContent = "👁";
    }
  };
  $("cpOldPwEye").onclick = () => toggleEye(oldPw, $("cpOldPwEye"));
  $("cpNewPwEye").onclick = () => toggleEye(newPw, $("cpNewPwEye"));
  $("cpConfirmPwEye").onclick = () => toggleEye(confirmPw, $("cpConfirmPwEye"));

  btn.onclick = () => {
    if ($("userDropdown")) $("userDropdown").classList.remove("open");
    oldPw.value = ""; newPw.value = ""; confirmPw.value = "";
    oldPw.classList.add("masked"); newPw.classList.add("masked"); confirmPw.classList.add("masked");
    $("cpOldPwEye").textContent = "👁"; $("cpNewPwEye").textContent = "👁"; $("cpConfirmPwEye").textContent = "👁";
    err.style.display = "none";
    try { dlg.showModal(); } catch (_) { dlg.show(); }
    oldPw.focus();
  };
  $("cpCancel").onclick = () => {
    if ($("userDropdown")) $("userDropdown").classList.remove("open");
    dlg.close();
  };
  $("cpSave").onclick = async () => {
    [oldPw, newPw, confirmPw].forEach((input) => clearAdminFieldValidation(input));
    const o = oldPw.value.trim(), n = newPw.value.trim(), c = confirmPw.value.trim();
    err.style.display = "none";
    if (!o) { markAdminFieldInvalid(oldPw, "请输入当前原密码"); err.textContent = "请输入当前原密码"; err.style.display = "block"; return; }
    if (!n || n.length < 8) { markAdminFieldInvalid(newPw, "新密码至少需要 8 位"); err.textContent = "新密码至少需要 8 位"; err.style.display = "block"; return; }
    if (n.length > 256 || /[\r\n]/.test(n)) { markAdminFieldInvalid(newPw, "新密码不能换行且最多 256 位"); err.textContent = "新密码不能换行且最多 256 位"; err.style.display = "block"; return; }
    if (n === o) { markAdminFieldInvalid(newPw, "新密码不能与当前原密码相同"); err.textContent = "新密码不能与当前原密码相同"; err.style.display = "block"; return; }
    if (c && c !== n) { markAdminFieldInvalid(confirmPw, "两次输入的新密码不一致"); err.textContent = "两次输入的新密码不一致"; err.style.display = "block"; return; }

    $("cpSave").disabled = true;
    try {
      const resp = await fetch("/api/auth/change_password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ old_password: o, new_password: n, confirm_password: c }),
      });
      const data = await resp.json();
      if (!data.ok) {
        err.textContent = (data.errors || []).join("；") || "修改失败";
        err.style.display = "block";
        return;
      }
      dlg.close();
      msg("✅ 密码修改成功！当前会话已自动续期", "ok");
    } catch (e) {
      err.textContent = "网络请求失败: " + e.message;
      err.style.display = "block";
    } finally {
      $("cpSave").disabled = false;
    }
  };
})();


// ── 实用工具：社媒单链接解析与手动推送 ──────────────
$("btnToolSocialPaste").addEventListener("click", async () => {
  try {
    const text = await navigator.clipboard.readText();
    if (text) {
      $("toolSocialUrl").value = text.trim();
      clearAdminFieldValidation($("toolSocialUrl"));
    }
  } catch (e) {
    uiAlert("无法读取剪贴板，请手动粘贴");
  }
});

$("btnToolSocialParse").addEventListener("click", async () => {
  const url = $("toolSocialUrl").value.trim();
  const urlError = validateAdminSocialUrl(url);
  if (urlError) {
    markAdminFieldInvalid($("toolSocialUrl"), urlError);
    uiAlert(urlError);
    return;
  }
  const btn = $("btnToolSocialParse");
  const loading = $("toolSocialLoading");
  const resultDiv = $("toolSocialResult");
  btn.disabled = true;
  loading.style.display = "inline-block";
  loading.textContent = "⏳ 正在解析社媒内容…";
  resultDiv.style.display = "none";

  try {
    const res = await api("/api/social/parse_post", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: url,
        translate: $("toolSocialTranslate").checked,
      }),
    });
    if (!res.ok) throw new Error((res.errors || []).join("；") || "解析失败");

    renderSocialToolResult(res);
    msg("✅ 链接解析成功！", "ok");
  } catch (err) {
    msg("解析失败：" + err.message, "err");
  } finally {
    btn.disabled = false;
    loading.style.display = "none";
  }
});

function renderSocialPushTargets() {
  const container = $("toolSocialChannelList");
  if (!container) return;

  const ch = (config.channels || {});
  const enable_qq = ch.qq_official !== false;
  const enable_nap = ch.napcat === true;
  const enable_tg = ch.tg === true;

  const targets = [];

  // 1. QQ 官方 Bot
  if (enable_qq) {
    const bots = config.qq_official_bots || [];
    bots.forEach(b => {
      const bname = b.name || b.app_id || "official_bot";
      const remark = (b.remark || "").trim();
      const displayBase = remark ? `${remark} (${bname})` : bname;
      const t_openid = (b.target_openid || "").trim();
      const g_openid = (b.group_openid || "").trim();

      if (t_openid) {
        const shortOid = t_openid.length > 10 ? `${t_openid.slice(0, 6)}...${t_openid.slice(-4)}` : t_openid;
        targets.push({
          id: `official:${bname}:private`,
          name: `🤖 ${displayBase} · 私聊 (${shortOid})`,
        });
      }
      if (g_openid) {
        const shortGid = g_openid.length > 10 ? `${g_openid.slice(0, 6)}...${g_openid.slice(-4)}` : g_openid;
        targets.push({
          id: `official:${bname}:group`,
          name: `👥 ${displayBase} · 群聊 (${shortGid})`,
        });
      }
    });
  }

  // 2. OneBot QQ
  if (enable_nap) {
    const routes = config.napcat_routes || [];
    routes.forEach(r => {
      const gid = String(r.group_id || "").trim();
      const remark = (r.remark || "").trim();
      if (gid) {
        const display = remark ? `${remark} (${gid})` : `QQ群 ${gid}`;
        targets.push({
          id: `napcat:${gid}`,
          name: `🐾 OneBot · ${display}`,
        });
      }
    });
    if (routes.length === 0) {
      targets.push({
        id: "napcat",
        name: "🐾 OneBot QQ 群广播",
      });
    }
  }

  // 3. Telegram
  if (enable_tg) {
    const tg_bots = config.tg_bots || [];
    tg_bots.forEach(b => {
      const bname = b.name || b.target_chat || "tg_bot";
      const remark = (b.remark || "").trim();
      const tchat = String(b.target_chat || "").trim();
      const display = remark ? `${remark} (${bname} · ${tchat})` : (tchat && tchat !== bname ? `${bname} (${tchat})` : bname);
      targets.push({
        id: `tg:${tchat || bname}`,
        name: `✈️ Telegram · ${display}`,
      });
    });
    if (tg_bots.length === 0) {
      targets.push({
        id: "tg",
        name: "✈️ Telegram 广播",
      });
    }
  }

  if (targets.length === 0) {
    container.innerHTML = `<span class="admin-social-no-targets">⚠️ 当前未配置或未启用任何推送通道，可在下方通道设置中开启</span>`;
    return;
  }

  // 保持之前选中的状态，若首次加载则默认全选
  const previouslySelected = new Set(
    Array.from(document.querySelectorAll('input[name="toolSocialChannel"]:checked')).map(cb => cb.value)
  );
  const isFirstRender = document.querySelectorAll('input[name="toolSocialChannel"]').length === 0;

  container.innerHTML = targets.map(t => {
    const isChecked = isFirstRender || previouslySelected.has(t.id);
      return `
      <label class="admin-social-channel-option admin-social-channel-option--target">
        <input type="checkbox" name="toolSocialChannel" value="${t.id}" ${isChecked ? 'checked' : ''} />
        <span>${esc(t.name)}</span>
      </label>
    `;
  }).join("");
}

async function loadPushTargets() {
  renderSocialPushTargets();
}

$("btnToolSocialToggleAllChannels").addEventListener("click", () => {
  const cbs = document.querySelectorAll('input[name="toolSocialChannel"]');
  const anyChecked = Array.from(cbs).some(cb => cb.checked);
  cbs.forEach(cb => { cb.checked = !anyChecked; });
});

$("btnToolSocialPush").addEventListener("click", async () => {
  const url = $("toolSocialUrl").value.trim();
  const urlError = validateAdminSocialUrl(url);
  if (urlError) {
    markAdminFieldInvalid($("toolSocialUrl"), urlError);
    uiAlert(urlError);
    return;
  }
  const selectedChannels = Array.from(document.querySelectorAll('input[name="toolSocialChannel"]:checked')).map(cb => cb.value);
  if (selectedChannels.length === 0) {
    uiAlert("请至少勾选一个推送目标通道！");
    return;
  }
  const btn = $("btnToolSocialPush");
  const loading = $("toolSocialLoading");
  btn.disabled = true;
  loading.style.display = "inline-block";
  loading.textContent = "🚀 正在解析并推送至已选通道，请稍候…";

  try {
    const res = await api("/api/social/manual_push", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: url,
        translate: $("toolSocialTranslate").checked,
        archive: $("toolSocialArchive").checked,
        channels: selectedChannels,
      }),
    });
    if (!res.ok) throw new Error((res.errors || []).join("；") || "推送失败");
    renderSocialToolResult(res);
    msg("🎉 社媒动态已成功推送至已选通道并完成归档！", "ok");
  } catch (err) {
    msg("推送失败：" + err.message, "err");
  } finally {
    btn.disabled = false;
    loading.style.display = "none";
  }
});

function renderSocialToolResult(data) {
  const resultDiv = $("toolSocialResult");
  resultDiv.style.display = "block";
  
  const pMap = { x: "𝕏 Twitter", instagram: "📸 Instagram", tiktok: "🎵 TikTok" };
  $("tsResPlatform").textContent = pMap[data.platform] || data.platform.toUpperCase();
  $("tsResAuthor").textContent = data.author || "社媒作者";
  $("tsResTime").textContent = data.timestamp || "";
  $("tsResLink").href = (data.extra && data.extra.url) || $("toolSocialUrl").value.trim();

  $("tsResText").textContent = data.text || "（无正文）";
  if (data.translation) {
    $("tsResTransBox").style.display = "block";
    $("tsResTranslation").textContent = data.translation;
  } else {
    $("tsResTransBox").style.display = "none";
  }

  const mediaDiv = $("tsResMedia");
  mediaDiv.innerHTML = "";
  if (data.media && data.media.length) {
    data.media.forEach(m => {
      if (m.type === "image") {
        const img = document.createElement("img");
        img.referrerPolicy = "no-referrer";
        img.src = m.preview_url || m.url;
        img.className = "admin-social-result-image";
        mediaDiv.appendChild(img);
      } else if (m.type === "video") {
        const vTag = document.createElement("div");
        vTag.className = "admin-social-video-link";
        const safeMediaUrl = (m.url && /^https?:\/\//i.test(String(m.url).trim())) ? String(m.url).trim() : "";
        vTag.innerHTML = '🎬 视频媒体 (' + (safeMediaUrl ? '<a href="' + esc(safeMediaUrl) + '" target="_blank" rel="noopener noreferrer">直链</a>' : '本地已下载') + ')';
        mediaDiv.appendChild(vTag);
      }
    });
  }
}

initCmdOpenidEvents();
loadConfig();
handleAdminRoute();

$("botSubClose").addEventListener("click", () => {
  $("botSubscribeDialog").close();
});

// ── OneBot 高级与扩展功能弹窗与状态交互 ──
function updateNapcatAdvancedStatus() {
  const inPill = $("napcatInboundPill");
  const photoPill = $("napcatPhotoPill");
  const aiPill = $("napcatAiChatPill");
  if (inPill) {
    const isOn = $("inboundOn") ? $("inboundOn").checked : false;
    const isWs = $("inboundTransport") ? $("inboundTransport").value === "reverse_ws" : false;
    const scope = $("inboundGroupScope") ? $("inboundGroupScope").value : "routes";
    const selected = document.querySelectorAll(".inbound-group-chk:checked").length;
    const suffix = scope === "selected" ? " · " + selected + "群" : "";
    if (isOn) {
      inPill.className = "napcat-status-pill active";
      inPill.innerHTML = "📥 入站解析: <em>已启用 (" + (isWs ? "反向WS" : "HTTP") + ")" + suffix + "</em>";
    } else {
      inPill.className = "napcat-status-pill";
      inPill.innerHTML = "📥 入站解析: <em>未启用</em>";
    }
  }
  if (photoPill) {
    const isOn = $("photoCommandOn") ? $("photoCommandOn").checked : false;
    const listenerOn = $("inboundOn") ? $("inboundOn").checked : false;
    const scope = $("photoGroupScope") ? $("photoGroupScope").value : "routes";
    const selected = document.querySelectorAll(".photo-group-chk:checked").length;
    const suffix = scope === "selected" ? ` · ${selected}群` : "";
    if (isOn && listenerOn) {
      photoPill.className = "napcat-status-pill active";
      photoPill.innerHTML = "🎲 美图指令: <em>已启用" + suffix + "</em>";
    } else if (isOn) {
      photoPill.className = "napcat-status-pill";
      photoPill.innerHTML = "🎲 美图指令: <em>待入站监听" + suffix + "</em>";
    } else {
      photoPill.className = "napcat-status-pill";
      photoPill.innerHTML = "🎲 美图指令: <em>未启用</em>";
    }
  }
  if (aiPill) {
    const isOn = $("aiChatOn") ? $("aiChatOn").checked : false;
    let routeLabel = "待配置 AI Key";
    if (envStatus.GEMINI_PRIMARY_API_KEY && !envStatus.gemini_primary_cooling) {
      routeLabel = "付费 Gemini 旗舰优先";
    } else if (envStatus.GEMINI_API_KEY) {
      routeLabel = envStatus.gemini_primary_cooling ? "免费 Gemini (已回退)" : "免费 Gemini";
    } else if (envStatus.ZHIPU_API_KEY) {
      routeLabel = "智谱 GLM";
    }
    if (isOn) {
      aiPill.className = "napcat-status-pill active";
      aiPill.innerHTML = "💬 AI 拟人群聊: <em>已启用 (" + routeLabel + ")</em>";
    } else {
      aiPill.className = "napcat-status-pill";
      aiPill.innerHTML = "💬 AI 拟人群聊: <em>未启用</em>";
    }
  }
}

function switchNapcatSubtab(tabName) {
  const btnInbound = $("btnSubtabInbound");
  const btnPhoto = $("btnSubtabPhoto");
  const btnAi = $("btnSubtabAiChat");
  const panelInbound = $("subtabPanelInbound");
  const panelPhoto = $("subtabPanelPhoto");
  const panelAi = $("subtabPanelAiChat");
  if (!btnInbound || !btnPhoto || !btnAi || !panelInbound || !panelPhoto || !panelAi) return;

  const isPhoto = tabName === "photo";
  const isAi = tabName === "aichat";
  [btnInbound, btnPhoto, btnAi].forEach((btn, index) => {
    const active = index === 0 ? !isPhoto && !isAi : index === 1 ? isPhoto : isAi;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
  [panelInbound, panelPhoto, panelAi].forEach((panel, index) => {
    const active = index === 0 ? !isPhoto && !isAi : index === 1 ? isPhoto : isAi;
    panel.classList.toggle("active", active);
  });
}

function openNapcatAdvancedDialog(targetSubtab) {
  const dlg = $("napcatAdvancedDialog");
  if (!dlg) return;
  if (targetSubtab) switchNapcatSubtab(targetSubtab);
  renderNapcatFeatureGroups("inbound", config.napcat_inbound?.allowed_groups || []);
  renderNapcatFeatureGroups("photo", config.napcat_photo?.allowed_groups || []);
  renderAiChatAllowedGroups();
  dlg.showModal();
}

function bindNapcatAdvancedEvents() {
  $("btnSubtabInbound")?.addEventListener("click", () => switchNapcatSubtab("inbound"));
  $("btnSubtabPhoto")?.addEventListener("click", () => switchNapcatSubtab("photo"));
  $("btnSubtabAiChat")?.addEventListener("click", () => switchNapcatSubtab("aichat"));
  $("btnNapcatAdvanced")?.addEventListener("click", () => openNapcatAdvancedDialog());

  $("inboundOn")?.addEventListener("change", updateNapcatAdvancedStatus);
  $("inboundTransport")?.addEventListener("change", updateNapcatAdvancedStatus);
  $("inboundGroupScope")?.addEventListener("change", updateNapcatAdvancedStatus);
  $("photoCommandOn")?.addEventListener("change", updateNapcatAdvancedStatus);
  $("photoGroupScope")?.addEventListener("change", updateNapcatAdvancedStatus);
  $("aiChatOn")?.addEventListener("change", updateNapcatAdvancedStatus);
  $("aiChatModel")?.addEventListener("input", updateNapcatAdvancedStatus);

  $("btnSelectAllInboundGroups")?.addEventListener("click", () => setNapcatFeatureGroups("inbound", true));
  $("btnClearInboundGroups")?.addEventListener("click", () => setNapcatFeatureGroups("inbound", false));
  $("btnSelectAllPhotoGroups")?.addEventListener("click", () => setNapcatFeatureGroups("photo", true));
  $("btnClearPhotoGroups")?.addEventListener("click", () => setNapcatFeatureGroups("photo", false));

  document.querySelectorAll("[data-napcat-dialog-close]").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("napcatAdvancedDialog")?.close();
      updateNapcatAdvancedStatus();
    });
  });

  const napcatAdvDlg = $("napcatAdvancedDialog");
  if (napcatAdvDlg) {
    napcatAdvDlg.addEventListener("click", (e) => {
      if (e.target === napcatAdvDlg) {
        napcatAdvDlg.close();
        updateNapcatAdvancedStatus();
      }
    });
  }
}

bindNapcatAdvancedEvents();

// ── 高级页查看明文密钥与二次确认（H-01） ─────────────────
$("btnRevealSecrets")?.addEventListener("click", async () => {
  const ok = await uiConfirm("查看完整明文密钥与 OpenID 将在服务端记录安全审计日志，确认查看？", {
    title: "敏感凭证查看确认",
    yesText: "确认查看",
    danger: true,
  });
  if (!ok) return;
  try {
    const res = await api("/api/config/reveal", { method: "POST" });
    if (res && res.ok && res.config) {
      config = res.config;
      $("rawJson").value = JSON.stringify(config, null, 2);
      updateRawJsonSyncStatus();
      msg("✅ 已载入完整明文配置并记录审计日志", "ok");
      $("btnRevealSecrets").textContent = "🔒 敏感信息已解锁";
      $("btnRevealSecrets").disabled = true;
    }
  } catch (err) {
    uiAlert("获取明文配置失败：" + (err.message || "未知错误"));
  }
});

// H-03: 平滑滚动到磁盘存储卡片
$("btnScrollToStorage")?.addEventListener("click", () => {
  const target = $("stStorageGrid")?.closest(".admin-module");
  if (target) {
    target.scrollIntoView({ behavior: "smooth", block: "start" });
    target.style.transition = "outline 0.3s ease";
    target.style.outline = "2px solid var(--warn)";
    setTimeout(() => { target.style.outline = "none"; }, 2000);
  }
});

// L-03 / V2-08: 社媒单链接输入与聚焦变动自动清除错误样式
const socialUrlInput = $("toolSocialUrl");
if (socialUrlInput) {
  ["input", "focus", "keydown", "paste"].forEach((evt) => {
    socialUrlInput.addEventListener(evt, () => {
      clearAdminFieldValidation(socialUrlInput);
    });
  });
}
