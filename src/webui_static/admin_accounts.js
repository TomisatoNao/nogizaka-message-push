/* admin_accounts.js — 凭证写入、Instagram Cookie、社媒监控与账号池 */
// ── 凭证填写（值只上行，服务端写入 .env，绝不回显）──
let secretCtx = null;
function setSecretDialogBusy(busy) {
  secretSaveInFlight = busy;
  ["secretSave", "secretCancel", "secretDelete", "btnSecretSmartParse"].forEach((id) => {
    const control = $(id);
    if (control) control.disabled = busy;
  });
  $("secretFields")?.querySelectorAll("input, textarea, button").forEach((control) => {
    control.disabled = busy;
  });
  const smartInput = $("secretSmartInput");
  if (smartInput) smartInput.disabled = busy;
}

function openSecretDialog(title, hint, fields, account, opts) {
  if (secretSaveInFlight) return;
  const showSmartParse = Boolean((opts || {}).showSmartParse);
  secretCtx = { fields, account, userAction: (opts || {}).userAction || null,
                onDone: (opts || {}).onDone || null,
                deferCommit: Boolean((opts || {}).deferCommit) };
  // 同一弹窗也承载管理员重置密码；该流程走 /api/users，不会写入凭证或执行握手。
  // 按操作上下文显示按钮文案，避免把密码修改误导成凭证握手。
  const isPasswordAction = secretCtx.userAction && secretCtx.userAction.action === "passwd";
  if ($("secretSave")) {
    $("secretSave").textContent = isPasswordAction ? "确认修改" : "🔐 保存并自动握手";
  }
  $("secretDialogTitle").textContent = title;
  $("secretDialogHint").innerHTML = hint || "";
  $("secretDialogHint").hidden = !hint;
  if ($("secretSmartInput")) $("secretSmartInput").value = "";
  if ($("secretSmartFeedback")) $("secretSmartFeedback").textContent = "";
  if ($("secretSmartBox")) {
    $("secretSmartBox").open = false;
    // 仅账号 Token/Cookie 支持 signin cURL 智能解析；CPA、OneBot
    // 事件 Token 等独立密钥不应出现无关的 DevTools/Cookie 教程。
    $("secretSmartBox").hidden = !showSmartParse;
  }
  const box = $("secretFields");
  box.innerHTML = "";
  for (const f of fields) {
    const wrap = document.createElement("div");
    wrap.className = "secret-field";

    const labelRow = document.createElement("div");
    labelRow.className = "flabel";
    const name = document.createElement("span");
    name.className = "fname";
    name.innerHTML = esc(f.label) + (f.required ? '<span class="req">*</span>'
                                                : ' <span style="color:var(--muted);font-weight:400">（可选）</span>');
    labelRow.appendChild(name);
    if (f.env !== "__password__") {   // 账号密码不涉及 .env，不显示变量名标签
      const envChip = document.createElement("span");
      envChip.className = "fenv";
      envChip.textContent = ".env · " + f.env;
      labelRow.appendChild(envChip);
    }

    const group = document.createElement("div");
    group.className = "input-group";
    const input = document.createElement("input");
    // 不用 type=password：Bitwarden 等密码管理器会把它当登录框弹自动填充。
    // 改用 type=text + CSS 掩码（不支持 -webkit-text-security 的浏览器退回 password）。
    const cssMask = CSS.supports("-webkit-text-security", "disc");
    if (cssMask) {
      input.type = "text";
      input.classList.add("masked");
    } else {
      input.type = "password";
    }
    input.autocomplete = "off";
    input.setAttribute("data-bwignore", "true");   // Bitwarden
    input.setAttribute("data-1p-ignore", "true");  // 1Password
    input.setAttribute("data-lpignore", "true");   // LastPass
    input.setAttribute("data-form-type", "other"); // Dashlane
    input.placeholder = f.placeholder || "";
    input.dataset.env = f.env;
    // 粘贴自动清理：去掉换行和 Bearer 前缀（从 DevTools 复制常带这些）
    input.addEventListener("input", () => {
      let v = input.value.replace(/[\r\n]+/g, " ");
      if (f.stripBearer) v = v.replace(/^\s*Bearer\s+/i, "");
      if (v !== input.value) input.value = v;
    });
    const eye = document.createElement("button");
    eye.type = "button";
    eye.className = "eye";
    eye.setAttribute("aria-label", "显示或隐藏 " + String(f.label || "凭证"));
    eye.textContent = "👁";
    eye.title = "显示 / 隐藏";
    eye.addEventListener("click", () => {
      if (cssMask) {
        eye.textContent = input.classList.toggle("masked") ? "👁" : "🚫";
      } else {
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        eye.textContent = show ? "🚫" : "👁";
      }
    });
    group.append(input, eye);

    wrap.append(labelRow, group);
    if (f.help) {
      const help = document.createElement("div");
      help.className = "fhelp";
      help.textContent = f.help;
      wrap.appendChild(help);
    }
    box.appendChild(wrap);
  }
  const singleField = fields.length === 1 ? fields[0] : null;
  const canDelete = singleField && singleField.env !== "__password__" &&
    (envStatus[singleField.env] || Object.prototype.hasOwnProperty.call(pendingBotSecretUpdates, singleField.env));
  if ($("secretDelete")) {
    $("secretDelete").style.display = canDelete ? "inline-block" : "none";
    $("secretDelete").textContent = "🗑️ 清空此凭证";
    const deleteCtx = secretCtx;
    $("secretDelete").onclick = async () => {
      if (deleteCtx && deleteCtx.deferCommit) {
        queueBotSecretRemove(singleField.env);
        markDirty();
        $("secretDialog").close();
        msg("已暂存清空凭证，点击页面底部保存后生效。", "");
        if (deleteCtx.onDone) { try { deleteCtx.onDone(); } catch (e) {} }
      } else {
        $("secretDialog").close();
        await clearEnvSecret(singleField.env, singleField.label);
        if (deleteCtx && deleteCtx.onDone) { try { deleteCtx.onDone(); } catch (e) {} }
      }
    };
  }
  $("secretPersistenceHint").textContent = secretCtx.deferCommit
    ? "Bot 凭证只暂存于当前页面，点击底部保存后与 Bot 配置一起写入。"
    : secretCtx.userAction
    ? "此操作提交后立即生效，不走页面底部配置保存。"
    : "提交后立即写入凭证并尝试热重载；无需点击页面底部保存栏。";
  $("secretDialog").showModal();
  const first = box.querySelector("input");
  if (first) first.focus();
}

if ($("btnSecretSmartParse")) {
  $("btnSecretSmartParse").addEventListener("click", async () => {
    const raw = ($("secretSmartInput").value || "").trim();
    if (!raw) {
      $("secretSmartFeedback").textContent = "⚠️ 请先粘贴 signin cURL（必须包含请求体）";
      $("secretSmartFeedback").style.color = "var(--warn, #f59e0b)";
      return;
    }
    const parseBtn = $("btnSecretSmartParse");
    parseBtn.disabled = true;
    const oldBtnTxt = parseBtn.textContent;
    parseBtn.textContent = "解析中…";
    $("secretSmartFeedback").textContent = "🔄 正在深度解析凭证与会话…";
    $("secretSmartFeedback").style.color = "var(--muted, #888)";

    let tokenVal = "";
    let cookieVal = "";
    let rtVal = "";
    let extractedDetails = [];

    // 1. 优先调用后端智能解析接口（支持自动捕获 signin 接口下发的长期 session Cookie）
    try {
      const res = await api("/api/accounts/smart_parse", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ raw: raw, account: (secretCtx || {}).account || "" }),
      });
      if (res.ok) {
        if (res.token) tokenVal = res.token;
        if (res.cookie) cookieVal = res.cookie;
        if (res.refresh_token) rtVal = res.refresh_token;
        if (res.extracted && res.extracted.length) extractedDetails = res.extracted;
      }
    } catch (e) {
      console.warn("后端 smart_parse 失败，退回本地正则提取", e);
    }

    const cleaned = raw.replace(/\^\\\^"/g, '"')
                       .replace(/\\\^"/g, '"')
                       .replace(/\^\^/g, "^")
                       .replace(/\^"/g, '"')
                       .replace(/\^\{/g, '{')
                       .replace(/\^\}/g, '}')
                       .replace(/\^&/g, "&")
                       .replace(/\^\|/g, "|")
                       .replace(/\^\$/g, "$");
    if (!tokenVal) {
      const authMatch = cleaned.match(/(?:authorization|bearer)\s*[:=]?\s*(?:bearer\s+)?([a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-+/=]+)/i)
                     || cleaned.match(/['"]?(?:authorization|auth|access_token)['"]?\s*:\s*['"](?:bearer\s+)?([a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-+/=]+)['"]/i);
      if (authMatch) {
        tokenVal = authMatch[1].trim();
        extractedDetails.push("Token (JWT)");
      }
    }
    if (!cookieVal) {
      const cookieMatch = cleaned.match(/(?:-b|--cookie)\s+['"]([^'"]+)['"]/i)
                       || cleaned.match(/(?:-H|--header)\s+['"]cookie:\s*([^'"]+)['"]/i)
                       || cleaned.match(/^cookie:\s*(.+)$/im)
                       || cleaned.match(/['"]cookie['"]\s*:\s*['"]([^'"]+)['"]/i)
                       || cleaned.match(/set-cookie:\s*([^;\r\n]+)/i);
      if (cookieMatch) {
        cookieVal = cookieMatch[1].trim();
        extractedDetails.push("Cookie");
      }
    }
    if (!rtVal) {
      const rtMatch = cleaned.match(/['"]?refresh_token['"]?\s*[:=]\s*['"]([a-f0-9\-]{32,36})['"]/i);
      if (rtMatch) {
        rtVal = rtMatch[1].trim();
        extractedDetails.push("Refresh Token");
      }
    }

    // 3. 填入当前弹窗对应的表单输入框中
    let found = 0;
    const inputs = $("secretFields").querySelectorAll("input");
    for (const input of inputs) {
      const env = input.dataset.env || "";
      if (env === "INSTAGRAM_SESSIONID") {
        let sid = "";
        const m = cleaned.match(/sessionid[\s=:\t]+([^\s;'"&]+)/i) || cleaned.match(/(?:^|[\s\t])([0-9]{5,15}%3A[a-zA-Z0-9_\-]+%3A[a-zA-Z0-9_\-]+)(?:$|[\s\t\r\n])/);
        if (m) sid = m[1] || m[0];
        if (sid || cleaned.includes("Netscape") || cleaned.includes("sessionid")) {
          input.value = sid || cleaned;
          found++;
          extractedDetails.push("Instagram Session Cookie");
        }
      } else if (env.endsWith("_TOKEN") && !env.endsWith("_REFRESH_TOKEN") && tokenVal) {
        input.value = tokenVal;
        found++;
      } else if (env.endsWith("_COOKIE") && cookieVal) {
        input.value = cookieVal;
        found++;
      } else if (env.endsWith("_REFRESH_TOKEN") && rtVal) {
        input.value = rtVal;
        found++;
      }
    }

    parseBtn.disabled = false;
    parseBtn.textContent = oldBtnTxt;

    if (found > 0) {
      const detailStr = extractedDetails.length ? "（" + extractedDetails.join("、") + "）" : "";
      $("secretSmartFeedback").textContent = "✅ 已自动提取并填充 " + found + " 项凭证字段 " + detailStr;
      $("secretSmartFeedback").style.color = "var(--ok, #10b981)";
    } else {
      $("secretSmartFeedback").textContent = "⚠️ 未能识别出有效 Token 或 Cookie，请检查粘贴格式";
      $("secretSmartFeedback").style.color = "var(--warn, #f59e0b)";
    }
  });
}

$("secretCancel").addEventListener("click", () => $("secretDialog").close());
$("secretDialog").addEventListener("cancel", (event) => {
  if (secretSaveInFlight) event.preventDefault();
});
$("secretSave").addEventListener("click", async () => {
  if (secretSaveInFlight || !secretCtx) return;
  const submitCtx = secretCtx;
  const values = {};
  let missing = null;
  let invalid = null;
  for (const input of $("secretFields").querySelectorAll("input")) {
    const f = submitCtx.fields.find((x) => x.env === input.dataset.env);
    const v = input.value.trim();
    clearAdminFieldValidation(input);
    if (v && (/\r|\n/.test(v) || v.length > 16384) && !invalid) {
      invalid = { input, message: "凭证不能包含换行且最多 16384 位" };
    }
    if (v) values[input.dataset.env] = v;
    else if (f && f.required && !missing) missing = f.label;
  }
  if (invalid) {
    markAdminFieldInvalid(invalid.input, invalid.message);
    uiAlert(invalid.message);
    return;
  }
  if (missing) {
    const missingInput = Array.from($("secretFields").querySelectorAll("input")).find((input) => {
      const f = submitCtx.fields.find((x) => x.env === input.dataset.env);
      return f && f.required && !input.value.trim();
    });
    markAdminFieldInvalid(missingInput, "请填写：" + missing);
    uiAlert("请填写：" + missing);
    return;
  }
  if (!Object.keys(values).length) { uiAlert("没有填写任何值"); return; }

  // 账号密码走用户管理接口（不写 .env）
  if (submitCtx.userAction) {
    const pw = values["__password__"] || "";
    if (pw.length < minPwLen) { uiAlert("密码至少 " + minPwLen + " 位"); return; }
    if (pw.length > 256 || /[\r\n]/.test(pw)) {
      const pwInput = $("secretFields").querySelector('input[data-env="__password__"]');
      markAdminFieldInvalid(pwInput, "密码不能换行且最多 256 位");
      uiAlert("密码不能换行且最多 256 位");
      return;
    }
    setSecretDialogBusy(true);
    try {
      const ok = await userAction({ ...submitCtx.userAction, password: pw });
      if (ok) $("secretDialog").close();
    } finally {
      setSecretDialogBusy(false);
    }
    return;
  }

  if (submitCtx.deferCommit) {
    for (const [env, value] of Object.entries(values)) queueBotSecretUpdate(env, value);
    markDirty();
    $("secretDialog").close();
    if (submitCtx.onDone) { try { submitCtx.onDone(); } catch (e) {} }
    msg("✅ Bot 凭证已暂存，点击底部「保存并热重载」后生效", "ok");
    return;
  }

  const saveBtn = $("secretSave");
  const submittedRevision = secretRevision;
  if (!submittedRevision || configRevisionStale) {
    msg("配置版本尚未确认；请载入最新版后重新提交凭证。", "err");
    return;
  }
  setSecretDialogBusy(true);
  const origText = saveBtn.textContent;
  saveBtn.textContent = "写入并握手中…";
  try {
    msg("写入 .env 并执行自动握手…", "");
    const data = await api("/api/secrets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ values: values, account: submitCtx.account || undefined,
        expected_revision: submittedRevision }),
    });
    if (!data.ok) {
      if (await handleConfigRevisionFailure({ data }, "保存凭证")) return;
      msg("❌ " + (data.errors || [data.message || "保存失败"]).join("\n"), "err");
      return;
    }
    acceptDirectSecretRevision(data, submittedRevision);
    renderConfigSaveOutcome(data, "独立凭证保存");
    if (data.cred_status) credStatus = data.cred_status;
    if (data.qq_bot_status) qqBotStatus = data.qq_bot_status;
    if (data.env_status) envStatus = data.env_status;
    $("secretDialog").close();
    if (submitCtx.onDone) { try { submitCtx.onDone(); } catch (e) { /* 忽略 */ } }
    renderGeneral(); renderAccounts();

    if (data.handshake) {
      const isWarn = (data.handshake.details && data.handshake.details.warning) || (data.handshake.msg && data.handshake.msg.startsWith("⚠️"));
      if (data.handshake.ok && !isWarn) {
        uiAlert(data.handshake.msg, { title: "✅ 凭证自动握手成功" });
      } else if (data.handshake.ok && isWarn) {
        uiAlert(data.handshake.msg, { title: "⚠️ 握手提醒（Token 可用但缺少自动续期会话）", danger: true });
      } else {
        uiAlert(data.handshake.msg, { title: "❌ 握手失败", danger: true });
      }
    }

    msg("✅ 已写入 .env（" + (data.updated || []).join(", ") + "）" +
        (submitCtx.account ? "，账号已就绪" : "") +
        (data.reloaded ? "" : "；⚠️ 热重载失败，详见主程序日志"),
        data.reloaded ? "ok" : "err");
  } catch (e) {
    msg("写入失败：" + e.message, "err");
  } finally {
    setSecretDialogBusy(false);
    saveBtn.textContent = origText;
  }
});

function openAccountCredDialog(accId) {
  if (!credStatus[accId]) {
    uiAlert("请先「保存并热重载」把该账号写进 config.json，再填凭证。");
    return;
  }
  const acc = (config.accounts || {})[accId] || {};
  const prefix = accId.toUpperCase();
  const fields = acc.auth === "mobile"
    ? [{ env: prefix + "_REFRESH_TOKEN", label: "Refresh Token", required: true,
         placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
         help: "手机抓包拦截 update_token 请求，取请求体里的 refresh_token（UUID 格式）。" },
       { env: prefix + "_TOKEN", label: "Access Token", required: false, stripBearer: true,
         placeholder: "eyJ...",
         help: "留空即可，保存后系统将自动用 Refresh Token 刷新获取。" }]
    : [{ env: prefix + "_TOKEN", label: "Token（JWT）", required: true, stripBearer: true,
         placeholder: "eyJ...",
         help: "浏览器登录时 DevTools → Network → signin 请求 → authorization（Bearer 后的内容）。不要用 profile / timeline 替代，后续接口不包含登录响应下发的完整会话。" },
       { env: prefix + "_COOKIE", label: "Cookie", required: true,
         placeholder: "session=xxx; S5SI=yyy...",
         help: "优先使用 signin 登录响应下发的 Set-Cookie；如手动填写，请从 Application → Cookies 复制 session。不要用 profile / timeline 代替完整登录凭证。" }];
  openSecretDialog("填写账号凭证：" + accId,
    "💡 <b>首次登录免等 1 小时自动握手</b>：请使用初次登录流程中的 <code>signin</code> 请求提取 Token 与登录响应的 Set-Cookie（或手动从 Application → Cookies 复制 session）；不要使用 profile / timeline 代替。系统保存后会<b>立刻调用 update_token 完成握手</b>，但凭据失效时仍需重新配置。",
    fields, accId, { showSmartParse: true });
}

async function clearEnvSecret(envKey, name) {
  const ok = await uiConfirm(`确定要清空【${name}】吗？\n\n清空后将从 .env 移除该项配置，系统热重载后立即生效。`, {
    title: `清空【${name}】确认`,
    danger: true,
    yesText: "确认清空",
  });
  if (!ok) return;
  const submittedRevision = secretRevision;
  if (!submittedRevision || configRevisionStale) {
    msg("配置版本尚未确认；请载入最新版后重新清空凭证。", "err");
    return;
  }
  try {
    msg(`正在移除 ${name}…`, "");
    const data = await api("/api/secrets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ remove: [envKey], expected_revision: submittedRevision }),
    });
    if (!data.ok) {
      if (await handleConfigRevisionFailure({ data }, "清空凭证")) return;
      msg("❌ " + (data.errors || [data.message || "清空失败"]).join("\n"), "err");
      return;
    }
    acceptDirectSecretRevision(data, submittedRevision);
    renderConfigSaveOutcome(data, "独立凭证清理");
    if (data.env_status) envStatus = data.env_status;
    renderGeneral();
    renderSocial();
    if (typeof renderChannels === "function") renderChannels();
    msg(`✅ 已成功清空 ${name}` + (data.reload?.config === "loaded" ? "（配置已加载）" : "（运行状态见下方）"),
      data.reload?.config === "loaded" ? "ok" : "err");
  } catch (e) {
    msg("清空失败：" + e.message, "err");
  }
}

if ($("btnFillGeminiPrimaryKey")) {
  $("btnFillGeminiPrimaryKey").addEventListener("click", () => openSecretDialog(
    "填写付费主用 Gemini API Key", "保存并热重载后立即生效（翻译、语音识别与 AI 群聊均优先使用此 Key，失效自动回退原 Key/CPA）。",
    [{ env: "GEMINI_PRIMARY_API_KEY", label: "主用 API Key", required: true, placeholder: "AQ... 或 AIza...",
       help: "付费 Gemini Token；若失效或触发 401/403，系统将自动冷却并无感回退至备用 Key 与 CPA 网关。" }], null));
}
if ($("btnClearGeminiPrimaryKey")) $("btnClearGeminiPrimaryKey").addEventListener("click", () => clearEnvSecret("GEMINI_PRIMARY_API_KEY", "付费主用 Gemini Key"));

$("btnFillGeminiKey").addEventListener("click", () => openSecretDialog(
  "填写 Gemini API Key", "保存并热重载后立即生效（翻译每次调用时读取最新值）。",
  [{ env: "GEMINI_API_KEY", label: "API Key", required: true, placeholder: "AIza...",
     help: "Google AI Studio（aistudio.google.com/apikey）创建，免费额度即可用。" }], null));
if ($("btnClearGeminiKey")) $("btnClearGeminiKey").addEventListener("click", () => clearEnvSecret("GEMINI_API_KEY", "Google Gemini Key"));

if ($("btnFillZhipuKey")) {
  $("btnFillZhipuKey").addEventListener("click", () => openSecretDialog(
    "填写智谱开放平台 API Key", "保存并热重载后立即生效（与 Gemini 模型智能轮番交替调用）。",
    [{ env: "ZHIPU_API_KEY", label: "API Key", required: true, placeholder: "xxx.yyy...",
       help: "在智谱开放平台（open.bigmodel.cn）控制台创建，GLM-4-Flash 永久免费。" }], null));
}
if ($("btnClearZhipuKey")) $("btnClearZhipuKey").addEventListener("click", () => clearEnvSecret("ZHIPU_API_KEY", "智谱开放平台 Key"));

if ($("btnFillCpaKey")) {
  $("btnFillCpaKey").addEventListener("click", () => openSecretDialog(
    "填写 CPA API Key", "保存并热重载后立即生效（用于请求 CPA 反代网关认证）。",
    [{ env: "CPA_API_KEY", label: "CPA API Key", required: true, placeholder: "sk-...",
       help: "部署于群晖/本地的 CLIProxyAPI (CPA) 访问密钥；若 CPA 未开启鉴权可任意填写或留空。" }], null));
}
if ($("btnClearCpaKey")) $("btnClearCpaKey").addEventListener("click", () => clearEnvSecret("CPA_API_KEY", "CPA API Key"));

if ($("btnFillNapcatEventToken")) {
  $("btnFillNapcatEventToken").addEventListener("click", () => openSecretDialog(
    "填写 OneBot 事件上报 Token", "保存并热重载后立即生效（用于校验 OneBot HTTP POST / 反向 WS 传来的 X-OneBot-Token / Authorization）。",
    [{ env: "NAPCAT_EVENT_TOKEN", label: "Event Token", required: true, placeholder: "OneBot 上报 Token",
       help: "需与网关端配置的 access_token / secret 保持一致。" }], null));
}
if ($("btnClearNapcatEventToken")) $("btnClearNapcatEventToken").addEventListener("click", () => clearEnvSecret("NAPCAT_EVENT_TOKEN", "OneBot 事件上报 Token"));

if ($("btnResetAiPrompt")) {
  $("btnResetAiPrompt").addEventListener("click", async () => {
    const ok = await uiConfirm("确定要将 Prompt 恢复为乃木坂46冨里奈央专属高保真预设吗？当前文本将被覆盖。", {
      title: "恢复预设 Prompt 确认",
      yesText: "恢复预设",
    });
    if (ok) {
      $("aiChatSystemPrompt").value = DEFAULT_TOMISATO_NAO_PROMPT;
      markDirty();
    }
  });
}

// ── Instagram Cookie 管理 ─────────────────────────
async function fetchIgSessionStatus() {
  try {
    const data = await api("/api/social/ig_session");
    if (!data.ok) return null;
    return data;
  } catch (e) {
    return null;
  }
}

async function renderIgSessionUI() {
  const igStatusEl = $("igSessionStatus");
  const igDetailEl = $("igSessionDetail");
  const btnClear = $("btnClearIgSession");
  const btnCheck = $("btnCheckIgSession");
  if (!igStatusEl) return;

  const data = await fetchIgSessionStatus();
  if (data && data.configured) {
    igSessionConfigured = true;
    const isGood = data.assessment && data.assessment.safe_enough;
    const levelStr = isGood ? "完整度: " + (data.assessment.level === "full" ? "满分完整" : "良好") : "仅基础会话";
    const userStr = data.user_id ? " (UID: " + data.user_id + ")" : "";
    igStatusEl.innerHTML = '<span class="admin-status-badge ok">✓ 凭证已就绪</span>';
    if (igDetailEl) {
      igDetailEl.textContent = `已载入 ${data.cookie_names.length} 项 Cookie (${levelStr})${userStr}，Story 与图集已就绪`;
    }
    if (btnClear) btnClear.style.display = "inline-block";
    if (btnCheck) btnCheck.style.display = "inline-block";
  } else {
    igSessionConfigured = data ? false : null;
    igStatusEl.innerHTML = '<span class="admin-status-badge err">✗ 未配置</span>';
    if (igDetailEl) {
      igDetailEl.textContent = "未配置 Cookies。Feed 定时发现和 Story 暂停；已知公开单帖链接仍可尝试匿名解析。";
    }
    if (btnClear) btnClear.style.display = "none";
    if (btnCheck) btnCheck.style.display = "none";
  }
  renderMonitorSummaries();
}

function openIgCookieDialog() {
  const dlg = $("igCookieDialog");
  const ta = $("igCookieTextarea");
  const fb = $("igCookieFeedback");
  if (!dlg || !ta) return;
  ta.value = "";
  if (fb) fb.textContent = "";
  try {
    if (dlg.open) dlg.close();
    dlg.showModal();
    ta.focus();
  } catch (e) {
    console.error(e);
  }
}

if ($("igCookieTextarea")) {
  $("igCookieTextarea").addEventListener("input", () => {
    const val = $("igCookieTextarea").value.trim();
    const fb = $("igCookieFeedback");
    if (!fb) return;
    if (!val) {
      fb.textContent = "";
      return;
    }
    const hasSid = /sessionid/i.test(val) || /[0-9]{5,15}%3A/i.test(val);
    const hasMid = /mid/i.test(val);
    const hasDid = /ig_did/i.test(val);
    if (hasSid && hasMid && hasDid) {
      fb.textContent = "🛡️ 识别为完整 Netscape / JSON Cookies（含设备指纹与 CSRF，最佳抗风控）";
      fb.style.color = "var(--ok, #10b981)";
    } else if (hasSid) {
      fb.textContent = "ℹ️ 已识别 sessionid。建议若有完整 Cookies 尽量整段粘贴";
      fb.style.color = "var(--accent, #60a5fa)";
    } else {
      fb.textContent = "⚠️ 正在输入... 保存时将自动尝试智能解析";
      fb.style.color = "var(--muted)";
    }
  });
}

if ($("btnFillIgSession")) {
  $("btnFillIgSession").addEventListener("click", openIgCookieDialog);
}

if ($("btnIgCookieCancel")) {
  $("btnIgCookieCancel").addEventListener("click", () => {
    try { $("igCookieDialog").close(); } catch(e){}
  });
}

if ($("btnIgCookieSave")) {
  $("btnIgCookieSave").addEventListener("click", async () => {
    const ta = $("igCookieTextarea");
    const fb = $("igCookieFeedback");
    const saveBtn = $("btnIgCookieSave");
    const val = (ta ? ta.value : "").trim();
    if (!val) {
      if (fb) { fb.textContent = "❌ 请先粘贴 Cookie 内容"; fb.style.color = "var(--danger, #ef4444)"; }
      return;
    }
    saveBtn.disabled = true;
    const origText = saveBtn.textContent;
    saveBtn.textContent = "正在验证并存库…";
    const submittedRevision = secretRevision;
    if (!submittedRevision || configRevisionStale) {
      saveBtn.disabled = false;
      saveBtn.textContent = origText;
      if (fb) { fb.textContent = "配置版本尚未确认，请载入最新版后重新提交 Cookie。"; fb.style.color = "var(--danger, #ef4444)"; }
      return;
    }
    try {
      const resp = await api("/api/social/ig_session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cookies: val, expected_revision: submittedRevision }),
      });
      if (!resp.ok) {
        if (await handleConfigRevisionFailure({ data: resp }, "保存 Instagram Cookie")) {
          if (fb) { fb.textContent = "配置已变化；Cookie 未提交。请载入最新版后重新提交。"; fb.style.color = "var(--danger, #ef4444)"; }
          return;
        }
        if (fb) { fb.textContent = "❌ " + (resp.errors || []).join("; "); fb.style.color = "var(--danger, #ef4444)"; }
        return;
      }
      acceptDirectSecretRevision(resp, submittedRevision);
      renderConfigSaveOutcome({ ...resp, saved: true, reload: { ...(resp.reload || {}), config: resp.reload?.config || (resp.reloaded ? "loaded" : "unknown") } }, "Instagram Cookie 保存");
      try { $("igCookieDialog").close(); } catch(e){}
      renderIgSessionUI();
      const healthMsg = (resp.health && resp.health.detail) ? resp.health.detail : "Cookie 已成功保存至数据库并热重载！";
      uiAlert(healthMsg, { title: (resp.health && resp.health.valid) ? "✅ Instagram 凭证配置成功" : "ℹ️ 凭证已就绪" });
      msg("✅ Instagram Cookies 已更新并生效", "ok");
    } catch (e) {
      if (fb) { fb.textContent = "❌ 保存异常: " + e.message; fb.style.color = "var(--danger, #ef4444)"; }
    } finally {
      saveBtn.disabled = false;
      saveBtn.textContent = origText;
    }
  });
}

if ($("btnCheckIgSession")) {
  $("btnCheckIgSession").addEventListener("click", async () => {
    const btn = $("btnCheckIgSession");
    btn.disabled = true;
    const origText = btn.textContent;
    btn.textContent = "检测中…";
    try {
      const resp = await api("/api/social/ig_session/check", { method: "POST" });
      if (!resp.ok) {
        uiAlert("❌ 检测失败：" + (resp.errors || []).join("; "), { danger: true });
        return;
      }
      const h = resp.health || {};
      const title = h.valid ? "✅ Instagram 连通正常" : (h.valid === false ? "⚠️ 登录态已失效" : "ℹ️ 接口反馈");
      uiAlert(h.detail || "检测完成", { title: title, danger: !h.valid });
      renderIgSessionUI();
    } catch (e) {
      uiAlert("网络检测异常: " + e.message, { danger: true });
    } finally {
      btn.disabled = false;
      btn.textContent = origText;
    }
  });
}

if ($("btnClearIgSession") || $("btnIgCookieClear")) {
  const doClear = async () => {
    const ok = await uiConfirm("确定要清空 Instagram Cookies 吗？\n\n清空后将从系统磁盘和环境变量移除，Feed 定时发现与 Story 将暂停，部分受限图集也无法抓取。", {
      title: "清空 Instagram Cookies 确认",
      danger: true,
      yesText: "确认清空",
    });
    if (!ok) return;
    const submittedRevision = secretRevision;
    if (!submittedRevision || configRevisionStale) {
      msg("配置版本尚未确认；请载入最新版后重新清空 Instagram Cookie。", "err");
      return;
    }
    try {
      const resp = await api("/api/social/ig_session/clear", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_revision: submittedRevision }),
      });
      if (!resp.ok) {
        if (await handleConfigRevisionFailure({ data: resp }, "清空 Instagram Cookie")) return;
        msg("清空失败：" + (resp.errors || [resp.message || "请求失败"]).join("；"), "err");
        return;
      }
      acceptDirectSecretRevision(resp, submittedRevision);
      renderConfigSaveOutcome({ ...resp, saved: true, reload: { ...(resp.reload || {}), config: resp.reload?.config || (resp.reloaded ? "loaded" : "unknown") } }, "Instagram Cookie 清理");
      try { $("igCookieDialog").close(); } catch(e){}
      renderIgSessionUI();
      msg(resp.reload?.config === "loaded" ? "✅ 已清空 Instagram Cookies，配置已加载" : "✅ 已清空 Instagram Cookies；运行状态见下方", resp.reload?.config === "loaded" ? "ok" : "err");
    } catch (e) {
      msg("清空失败: " + e.message, "err");
    }
  };
  if ($("btnClearIgSession")) $("btnClearIgSession").addEventListener("click", doClear);
  if ($("btnIgCookieClear")) $("btnIgCookieClear").addEventListener("click", doClear);
}

// ── 社交媒体监控 ──────────────────────────────────
function renderSocial() {
  const p = config.platforms || {};
  const px = p.x || {};
  $("socialXOn").checked = !!px.enabled;
  $("socialXInterval").value = px.interval_seconds || 60;
  $("socialXNightInterval").value = px.night_interval_seconds || 300;
  $("socialXAccounts").value = (px.accounts || []).join("\n");

  const pig = p.instagram || {};
  $("socialIgOn").checked = !!pig.enabled;
  $("socialIgFeed").checked = pig.include_feed !== false;
  $("socialIgStories").checked = pig.include_stories !== false;
  const igDay = pig.interval_range_seconds || (pig.interval_seconds ? [pig.interval_seconds, pig.interval_seconds] : [1800, 3600]);
  const igNight = pig.night_interval_range_seconds || (pig.night_interval_seconds ? [pig.night_interval_seconds, pig.night_interval_seconds] : [5400, 10800]);
  $("socialIgInterval").value = igDay[0];
  $("socialIgIntervalMax").value = igDay[1];
  $("socialIgNightInterval").value = igNight[0];
  $("socialIgNightIntervalMax").value = igNight[1];
  $("socialIgAccounts").value = (pig.accounts || []).join("\n");

  const ptt = p.tiktok || {};
  $("socialTiktokOn").checked = !!ptt.enabled;
  $("socialTiktokInterval").value = ptt.interval_seconds || 120;
  $("socialTiktokAccounts").value = (ptt.accounts || []).join("\n");

  const pttl = p.tiktok_live || {};
  $("socialLiveOn").checked = !!pttl.enabled;
  $("socialLiveInterval").value = pttl.interval_seconds || 8;
  $("socialLiveAccounts").value = (pttl.accounts || []).join("\n");

  renderIgSessionUI();
  renderMonitorSummaries();
}

function collectSocial() {
  config.platforms = config.platforms || {};
  const parseAccs = (val) => Array.from(new Set(val.split(/[\n,]+/).map(s => s.trim().replace(/^@/, "")).filter(Boolean)));
  const numeric = (id, fallback, float = false) => {
    const parsed = parseNum($(id)?.value, float);
    return typeof parsed === "number" ? parsed : fallback;
  };

  config.platforms.x = {
    ...(config.platforms.x || {}),
    enabled: $("socialXOn").checked,
    interval_seconds: numeric("socialXInterval", 60),
    night_interval_seconds: numeric("socialXNightInterval", 300),
    accounts: parseAccs($("socialXAccounts").value),
    display_names: (config.platforms.x && config.platforms.x.display_names) || {}
  };

  const igDayMin = numeric("socialIgInterval", 1800);
  const igDayMax = numeric("socialIgIntervalMax", igDayMin);
  const igNightMin = numeric("socialIgNightInterval", 5400);
  const igNightMax = numeric("socialIgNightIntervalMax", igNightMin);
  config.platforms.instagram = {
    ...(config.platforms.instagram || {}),
    enabled: $("socialIgOn").checked,
    include_feed: $("socialIgFeed").checked,
    include_stories: $("socialIgStories").checked,
    interval_seconds: igDayMin,
    night_interval_seconds: igNightMin,
    interval_range_seconds: [igDayMin, igDayMax],
    night_interval_range_seconds: [igNightMin, igNightMax],
    accounts: parseAccs($("socialIgAccounts").value),
    display_names: (config.platforms.instagram && config.platforms.instagram.display_names) || {}
  };

  config.platforms.tiktok = {
    ...(config.platforms.tiktok || {}),
    enabled: $("socialTiktokOn").checked,
    interval_seconds: numeric("socialTiktokInterval", 120),
    accounts: parseAccs($("socialTiktokAccounts").value),
    display_names: (config.platforms.tiktok && config.platforms.tiktok.display_names) || {}
  };

  config.platforms.tiktok_live = {
    ...(config.platforms.tiktok_live || {}),
    enabled: $("socialLiveOn").checked,
    interval_seconds: numeric("socialLiveInterval", 8),
    accounts: parseAccs($("socialLiveAccounts").value),
    display_names: (config.platforms.tiktok_live && config.platforms.tiktok_live.display_names) || {}
  };
}

// ── 账号池 ───────────────────────────────────────
function renderAccounts() {
  const tbody = $("accountRows");
  tbody.innerHTML = "";
  const accounts = config.accounts || {};
  const ids = Object.keys(accounts);
  $("accountEmpty").hidden = ids.length > 0;
  for (const id of ids) {
    const acc = accounts[id];
    const tr = document.createElement("tr");

    // 账号 ID
    const tdId = document.createElement("td");
    tdId.innerHTML = '<span class="admin-cell-id">' + esc(id) + '</span>';

    // 团体
    const tdGroup = document.createElement("td");
    tdGroup.innerHTML = '<span class="sub-filter-tag all">' + esc(acc.group || "nogizaka46") + '</span>';

    // 登录方式
    const tdAuth = document.createElement("td");
    tdAuth.innerHTML = '<span class="admin-cell-meta">' + esc(acc.auth || "web") + '</span>';

    // App 标签
    const tdTag = document.createElement("td");
    tdTag.innerHTML = '<span class="admin-cell-label">' + esc(acc.app_tag || "—") + '</span>';

    // 凭证 (.env) 专属状态操作胶囊按钮
    const st = credStatus[id];
    const tdCred = document.createElement("td");
    tdCred.className = "admin-nowrap";
    const credBtn = document.createElement("button");
    credBtn.type = "button";

    if (!st) {
      credBtn.className = "btn-secret-status unconfigured";
      credBtn.innerHTML = '<span class="secret-dot"></span><span>未保存</span><span class="secret-action">先保存</span>';
      credBtn.onclick = () => uiAlert("请先「保存并热重载」把该账号写进 config.json，再填凭证。");
    } else {
      const isOk = !!st.ok;
      const missing = (st.expected || []).filter((name, i) => {
        if ("refresh_token" in st) return !st.refresh_token;
        return i === 0 ? !st.token : !st.cookie;
      });
      credBtn.className = "btn-secret-status " + (isOk ? "configured" : "unconfigured");
      credBtn.title = isOk ? "凭证正常，点击修改" : ("缺失: " + missing.join(", "));
      credBtn.innerHTML = isOk
        ? '<span class="secret-dot"></span><span>✓ 凭证已配置</span><span class="secret-action">修改</span>'
        : '<span class="secret-dot"></span><span>✗ 缺失凭证</span><span class="secret-action">去填写</span>';
      credBtn.onclick = (e) => {
        e.preventDefault();
        openAccountCredDialog(id);
      };
    }
    tdCred.appendChild(credBtn);

    // 操作列：横向整齐排列
    const tdOps = document.createElement("td");
    tdOps.className = "admin-nowrap";

    const opsWrap = document.createElement("div");
    opsWrap.className = "admin-row-actions admin-row-actions--account";

    // 1. 握手测试
    const btnVerify = document.createElement("button");
    btnVerify.className = "btn small";
    btnVerify.type = "button";
    btnVerify.innerHTML = '<span class="admin-button-icon">⚡</span><span>握手测试</span>';
    btnVerify.onclick = async () => {
      btnVerify.disabled = true;
      const oldHtml = btnVerify.innerHTML;
      btnVerify.innerHTML = '<span>⏳</span><span>测试中…</span>';
      try {
        msg("正在与 " + id + " 鉴权服务握手测试…", "");
        const res = await api("/api/accounts/verify", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ account: id }),
        });
        if (res.ok) {
          const isWarn = (res.details && res.details.warning) || (res.msg && res.msg.startsWith("⚠️"));
          if (isWarn) {
            uiAlert(res.msg, { title: "⚠️ 握手提醒（Token 可用但缺少自动续期会话）", danger: true });
            msg(res.msg || "⚠️ 握手提醒", "warn");
          } else {
            uiAlert(res.msg || "✅ 握手测试成功！", { title: "账号握手成功" });
            msg(res.msg || "✅ 账号握手成功", "ok");
          }
        } else {
          uiAlert(res.msg || ("❌ 验证失败：" + (res.errors || []).join("\n")), { title: "握手失败", danger: true });
          msg(res.msg || "❌ 验证失败", "err");
        }
      } catch (e) {
        uiAlert("测试请求失败：" + e.message, { title: "网络错误", danger: true });
      } finally {
        btnVerify.disabled = false;
        btnVerify.innerHTML = oldHtml;
      }
    };

    // 2. 编辑
    const btnEdit = document.createElement("button");
    btnEdit.className = "btn small";
    btnEdit.type = "button";
    btnEdit.innerHTML = '<span class="admin-button-icon">✏️</span><span>编辑</span>';
    btnEdit.onclick = () => openAccountDialog(id);

    // 3. 删除
    const btnDel = mkDelBtn(async () => {
      try {
        const used = (config.monitor || []).filter((m) => m.account === id);
        let confirmed = false;
        if (used.length > 0) {
          const names = used.map((m) => m.name || m.id).join("、");
          confirmed = await uiConfirm(
            "账号「" + id + "」下还有 " + used.length + " 个监控成员：\n" + names +
            "\n\n确定删除该账号并连同这些成员一起移除吗？",
            { title: "删除账号", yesText: "连同成员一起删除", danger: true }
          );
          if (!confirmed) return;
          config.monitor = (config.monitor || []).filter((m) => m.account !== id);
        } else {
          confirmed = await uiConfirm("确定删除账号「" + id + "」吗？",
                                { title: "删除账号", yesText: "删除", danger: true });
          if (!confirmed) return;
        }

        if (config.accounts && config.accounts[id]) {
          delete config.accounts[id];
        }
        if (credStatus && credStatus[id]) {
          delete credStatus[id];
        }

        markDirty();
        renderAccounts();
        renderMembers();
        msg("已删除账号 " + id + "，点下方「保存并热重载」生效", "ok");
      } catch (e) {
        console.error("删除账号异常:", e);
        uiAlert("删除账号失败: " + e.message, "错误");
      }
    });

    opsWrap.append(btnVerify, btnEdit, btnDel);
    tdOps.appendChild(opsWrap);

    tr.append(tdId, tdGroup, tdAuth, tdTag, tdCred, tdOps);
    tbody.appendChild(tr);
  }
}

// 单选按钮组（替代 <dialog> 里的原生 <select> —— 其弹出层在部分 Chrome 版本点不开）
function chipGroup(containerId, options, value, onChange) {
  const box = $(containerId);
  box.innerHTML = "";
  box.dataset.value = value;
  for (const [val, label] of options) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip" + (val === value ? " active" : "");
    b.dataset.value = val;
    b.textContent = label;
    b.addEventListener("click", () => {
      box.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
      b.classList.add("active");
      box.dataset.value = val;
      if (typeof onChange === "function") onChange(val);
    });
    box.appendChild(b);
  }
}

let editingAccountId = null;
function openAccountDialog(id) {
  editingAccountId = id;
  const acc = id ? (config.accounts || {})[id] || {} : {};
  $("accountDialogTitle").textContent = id ? "编辑账号 " + id : "添加账号";
  $("accId").value = id || "";
  $("accId").disabled = false;
  chipGroup("accGroupChips", [
    ["nogizaka46", "nogizaka46"], ["hinatazaka46", "hinatazaka46"],
    ["sakurazaka46", "sakurazaka46"], ["yodel", "yodel"],
  ], acc.group || "nogizaka46");
  chipGroup("accAuthChips", [
    ["web", "web（token+cookie）"], ["mobile", "mobile（refresh_token）"],
  ], acc.auth || "web");
  $("accAppTag").value = acc.app_tag || "";
  $("accApiBase").value = acc.api_base || "";
  $("accWebOrigin").value = acc.web_origin || "";
  $("accountDialog").showModal();
}
$("btnAddAccount").addEventListener("click", () => openAccountDialog(null));
$("accCancel").addEventListener("click", () => $("accountDialog").close());
$("accSave").addEventListener("click", async () => {
  ["accId", "accAppTag", "accApiBase", "accWebOrigin"].forEach((id) => clearAdminFieldValidation($(id)));
  const newId = $("accId").value.trim();
  if (!/^[a-z0-9_]{1,64}$/.test(newId)) {
    markAdminFieldInvalid($("accId"), "账号 ID 只能用小写字母、数字、下划线（最多 64 位）");
    uiAlert("账号 ID 只能用小写字母、数字、下划线（最多 64 位）");
    return;
  }
  if ((!editingAccountId || editingAccountId !== newId) && config.accounts && config.accounts[newId]) {
    uiAlert("账号 ID「" + newId + "」已存在，请换一个名称");
    return;
  }
  const appTag = $("accAppTag").value.trim();
  if (appTag.length > 64 || /[\r\n]/.test(appTag)) {
    markAdminFieldInvalid($("accAppTag"), "App 标签最多 64 位且不能换行");
    uiAlert("App 标签最多 64 位且不能换行");
    return;
  }
  const apiBase = $("accApiBase").value.trim();
  if (apiBase && !validAdminUrl(apiBase, { protocols: ["http:", "https:"] })) {
    markAdminFieldInvalid($("accApiBase"), "API Base 必须是有效的 http(s) URL");
    uiAlert("API Base 必须是有效的 http(s) URL");
    return;
  }
  const webOrigin = $("accWebOrigin").value.trim();
  if (webOrigin && !validAdminUrl(webOrigin, { protocols: ["http:", "https:"] })) {
    markAdminFieldInvalid($("accWebOrigin"), "Web Origin 必须是有效的 http(s) URL");
    uiAlert("Web Origin 必须是有效的 http(s) URL");
    return;
  }
  const group = $("accGroupChips").dataset.value;
  const auth = $("accAuthChips").dataset.value;
  if (!["nogizaka46", "hinatazaka46", "sakurazaka46", "yodel"].includes(group)) {
    uiAlert("请选择受支持的团体");
    return;
  }
  if (!["web", "mobile"].includes(auth)) {
    uiAlert("请选择有效的登录方式");
    return;
  }
  const acc = { group: group };
  if (auth === "mobile") acc.auth = "mobile";
  if (appTag) acc.app_tag = appTag;
  if (apiBase) acc.api_base = apiBase;
  if (webOrigin) acc.web_origin = webOrigin;
  
  config.accounts = config.accounts || {};

  if (editingAccountId && editingAccountId !== newId) {
    const oldId = editingAccountId;
    delete config.accounts[oldId];
    // 1. 同步更新监控成员列表中绑定的账号 ID
    (config.monitor || []).forEach((m) => {
      if (m.account === oldId) {
        m.account = newId;
      }
    });
    // 2. 通知后端同步重命名数据库凭证与内存缓存
    try {
      await api("/api/accounts/rename", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ old_id: oldId, new_id: newId }),
      });
    } catch (e) {
      console.warn("重命名账号凭证请求异常:", e);
    }
  }

  config.accounts[newId] = acc;
  $("accountDialog").close();
  markDirty();
  renderAccounts();
  renderMembers();
  if (editingAccountId && editingAccountId !== newId) {
    msg("已将账号重命名为 " + newId + "，关联成员已自动同步！", "ok");
  }
});


