/* admin_core.js — 状态管理、弹窗提示、前端校验、API 封装与 Tab 路由 */
"use strict";
// ── 状态 ─────────────────────────────────────────
let config = null;        // 当前编辑中的配置对象（新格式）
let credStatus = {};      // 账号凭证状态
let qqBotStatus = [];     // QQ 官方 Bot 凭证状态
let envStatus = {};       // 常用凭证与每个 Telegram Bot 专属 Token 的配置状态
let igSessionConfigured = null; // Instagram Cookies 状态：null 表示尚未完成探测
let dirty = false;
let configSaveInFlight = false;
let secretSaveInFlight = false;
let configRevision = null;
let secretRevision = null;
let configRevisionStale = true;
let configConflictDraft = null;
let pendingSecretsReentryRequired = false;
let configApplicationId = null;
let configApplicationLatest = null;
let configApplicationRefreshAvailable = false;
let configApplicationPollTimer = null;
let configApplicationPollDeadline = 0;
let configApplicationPollGeneration = 0;
let configReloadInFlight = false;
let configApplicationPageActive = true;
const CONFIG_APPLICATION_CONFIRM_TIMEOUT_MS = 15000;
const CONFIG_APPLICATION_POLL_INTERVAL_MS = 1000;
// Bot 凭证与配置一起提交；值只保留在当前页面内存，不进入 config/raw JSON/localStorage。

// Bot 凭证与配置一起提交；值只保留在当前页面内存，不进入 config/raw JSON/localStorage。
let pendingBotSecretUpdates = Object.create(null);
let pendingBotSecretRemoves = new Set();
let pendingBotSecretRenames = [];
const secretsWritten = new Set();
// 清理旧版保存在 localStorage 中的静态 Token；Token 模式改用 HttpOnly 会话 Cookie。
try { localStorage.removeItem("webAdminToken"); } catch (_) {}

const $ = (id) => document.getElementById(id);
const CHANNELS = [["napcat", "OneBot QQ"], ["tg", "Telegram Bot"], ["qq_official", "QQ 官方 Bot"]];

let baseline = "";   // 最近一次加载/保存时的配置快照（JSON 串）

function hasPendingBotSecrets() {
  return Object.keys(pendingBotSecretUpdates).length > 0
    || pendingBotSecretRemoves.size > 0
    || pendingBotSecretRenames.length > 0;
}

function queueBotSecretUpdate(env, value) {
  if (!env || !value) return;
  const migrated = pendingBotSecretRenames.find((item) => item.to === env);
  if (migrated) {
    // 用户在改名后又填写了新密钥：转成“写新变量 + 删除旧变量”，
    // 避免组合请求同时携带 rename 与 update 而被后端拒绝。
    pendingBotSecretRenames = pendingBotSecretRenames.filter((item) => item !== migrated);
    pendingBotSecretRemoves.add(migrated.from);
  }
  pendingBotSecretUpdates[env] = value;
  pendingBotSecretRemoves.delete(env);
  pendingBotSecretRenames = pendingBotSecretRenames.filter((item) => item.to !== env);
}

function queueBotSecretRemove(env) {
  if (!env) return;
  const related = pendingBotSecretRenames.filter((item) => item.from === env || item.to === env);
  for (const item of related) {
    pendingBotSecretRemoves.add(item.from);
    pendingBotSecretRemoves.add(item.to);
  }
  delete pendingBotSecretUpdates[env];
  pendingBotSecretRemoves.add(env);
  pendingBotSecretRenames = pendingBotSecretRenames.filter((item) => item.from !== env && item.to !== env);
}

function queueBotSecretRename(from, to) {
  rebaseBotSecretRename(from, from, to);
}

function rebaseBotSecretRename(from, previousTo, to) {
  // 名称输入可能连续变化多次；把尚未提交的值和迁移目标一起重定位，
  // 避免 old→new1→new2 后仍携带 new1 的密钥操作。
  if (!from) return;
  const carried = previousTo && Object.prototype.hasOwnProperty.call(pendingBotSecretUpdates, previousTo)
    ? pendingBotSecretUpdates[previousTo] : undefined;
  if (!to || !/^[A-Z][A-Z0-9_]*_(?:TOKEN|CLIENT_SECRET)$/.test(to)) return;
  if (carried !== undefined) delete pendingBotSecretUpdates[previousTo];
  pendingBotSecretRenames = pendingBotSecretRenames.filter((item) =>
    item.from !== from && item.to !== previousTo && item.to !== to);
  if (to === from) {
    if (carried !== undefined && previousTo && previousTo !== from) {
      pendingBotSecretUpdates[from] = carried;
      pendingBotSecretRemoves.add(previousTo);
    }
    pendingBotSecretRemoves.delete(from);
    return;
  }
  if (carried !== undefined) {
    pendingBotSecretUpdates[to] = carried;
    pendingBotSecretRemoves.add(from);
    pendingBotSecretRemoves.delete(to);
    return;
  }
  pendingBotSecretRenames.push({ from, to });
}

function botSecretIsConfigured(env) {
  return Object.prototype.hasOwnProperty.call(pendingBotSecretUpdates, env)
    || pendingBotSecretRenames.some((item) => item.to === env);
}

function pendingBotSecretPayload() {
  return {
    secret_updates: { ...pendingBotSecretUpdates },
    secret_removes: Array.from(pendingBotSecretRemoves),
    secret_renames: pendingBotSecretRenames.map((item) => ({ ...item })),
  };
}

function clearPendingBotSecrets() {
  pendingBotSecretUpdates = Object.create(null);
  pendingBotSecretRemoves.clear();
  pendingBotSecretRenames = [];
  secretsWritten.clear();
}

function clearSubmittedBotSecrets(submitted) {
  for (const [key, value] of Object.entries(submitted.secret_updates || {})) {
    if (pendingBotSecretUpdates[key] === value) delete pendingBotSecretUpdates[key];
  }
  for (const key of submitted.secret_removes || []) pendingBotSecretRemoves.delete(key);
  for (const item of submitted.secret_renames || []) {
    pendingBotSecretRenames = pendingBotSecretRenames.filter((current) =>
      current.from !== item.from || current.to !== item.to);
  }
}

// 动态监控摘要卡 → 平台独立详情弹窗；关闭时把焦点还给触发按钮。
function bindMonitorSettingsDialogs() {
  const returnFocus = new Map();
  document.querySelectorAll("[data-monitor-dialog-target]").forEach((button) => {
    button.addEventListener("click", () => {
      const dialog = $(button.dataset.monitorDialogTarget);
      if (!dialog) return;
      returnFocus.set(dialog, button);
      document.querySelectorAll(".monitor-settings-dialog[open]").forEach((openDialog) => {
        if (openDialog !== dialog) openDialog.close();
      });
      try {
        dialog.showModal();
      } catch (e) {
        console.warn("打开监控设置弹窗失败:", e);
        return;
      }
      const focusSection = button.dataset.monitorDialogFocus;
      const section = focusSection
        ? dialog.querySelector('[data-monitor-dialog-section="' + focusSection + '"]')
        : null;
      if (section) section.scrollIntoView({ block: "start" });
      const focusRoot = section || dialog;
      const firstControl = focusRoot.querySelector("input:not([type=hidden]), textarea, select")
        || dialog.querySelector("input:not([type=hidden]), textarea, select");
      if (firstControl) firstControl.focus();
    });
  });
  document.querySelectorAll("[data-monitor-dialog-close]").forEach((button) => {
    button.addEventListener("click", () => {
      const dialog = button.closest("dialog");
      if (dialog) dialog.close();
    });
  });
  document.querySelectorAll(".monitor-settings-dialog").forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener("close", () => {
      const trigger = returnFocus.get(dialog);
      if (trigger && document.contains(trigger)) trigger.focus();
    });
  });
}
bindMonitorSettingsDialogs();

// 统一管理普通设置弹窗的焦点：打开后进入第一个可操作控件，关闭后回到触发按钮。
// 监控弹窗已有专用绑定，这里只补齐其余 dialog，避免重复注册关闭逻辑。
function bindAdminDialogAccessibility() {
  const returnFocus = new WeakMap();
  const dialogs = Array.from(document.querySelectorAll("dialog:not(.monitor-settings-dialog)"));
  dialogs.forEach((dialog) => {
    dialog.addEventListener("close", () => {
      const trigger = returnFocus.get(dialog);
      if (trigger && document.contains(trigger)) trigger.focus();
      returnFocus.delete(dialog);
    });
    dialog.addEventListener("cancel", (event) => {
      if (dialog.dataset.busy === "true") event.preventDefault();
    });
  });
  document.addEventListener("click", (event) => {
    const trigger = event.target.closest?.("button, [role=button], a");
    if (!trigger || trigger.closest("dialog")) return;
    requestAnimationFrame(() => {
      const dialog = dialogs.find((candidate) => candidate.open);
      if (!dialog) return;
      returnFocus.set(dialog, trigger);
      const target = dialog.querySelector("[autofocus], input:not([type=hidden]), textarea, select, button:not([disabled])") || dialog;
      if (target === dialog && !dialog.hasAttribute("tabindex")) dialog.tabIndex = -1;
      if (!dialog.contains(document.activeElement)) target.focus();
    });
  }, true);
}
bindAdminDialogAccessibility();

function cloneConfigValue(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
}

function updateConfigSaveAvailability() {
  const button = $("btnSave");
  if (button) button.disabled = !config || !dirty || !configRevision || configRevisionStale || configSaveInFlight;
}

function acceptDirectSecretRevision(data, submittedRevision) {
  if (typeof data?.revision === "string" && data.revision) {
    secretRevision = data.revision;
    if (!configRevisionStale && configRevision === submittedRevision) configRevision = data.revision;
  } else {
    configRevisionStale = true;
  }
  updateConfigSaveAvailability();
}

function setConfigReloadButtonMode(conflict = false) {
  const button = $("btnReloadFile");
  if (!button) return;
  button.textContent = conflict ? "载入最新版并合并草稿" : "↺ 放弃修改并重新载入";
  button.title = conflict
    ? "载入服务器最新版，并把本页草稿合并到新版本"
    : "放弃页面未保存的修改，重新读取已保存的配置";
}

const CONFIG_REVIEW_SECRET_SEGMENT = /(?:secret|token|cookie|password|passwd|passphrase|credential|authorization|private[_-]?key|access[_-]?key|api[_-]?key|session(?:id|[_-]?id)?)/i;
const CONFIG_REVIEW_LABELS = Object.freeze({
  accounts: "账号配置", monitor: "监控成员", channels: "推送通道", napcat_api: "OneBot API",
  napcat_api_base: "OneBot API 基地址", napcat_api_token: "OneBot API 凭证",
  napcat_routes: "OneBot 路由", tg_bots: "Telegram Bot", qq_official_bots: "QQ 官方 Bot",
  qq_official: "QQ 官方 Bot", social: "社媒配置", napcat_inbound: "OneBot 入站设置",
  day_interval: "白天间隔", night_interval: "夜间间隔", sleep_hours: "休眠时段",
  alert_cooldown: "告警间隔", translate: "翻译设置", enable_voice_transcription: "语音识别翻译", gemini_min_interval: "翻译间隔",
  gemini_primary_models: "付费主用模型序列", gemini_primary_blog_models: "付费主用博客模型序列",
  gemini_models: "备用模型序列", gemini_blog_models: "备用博客模型序列",
});
const CONFIG_APPLICATION_LABELS = Object.freeze({
  loggers: "日志", accounts: "账号凭证", telegram_bots: "Telegram Bot",
  qq_official_bots: "QQ 官方 Bot", social_config: "社媒配置",
  qq_command_listener: "QQ 指令监听", napcat_inbound_listener: "OneBot 入站监听",
});
const CONFIG_APPLICATION_REASONS = Object.freeze({
  component_exception: "组件处理器报告异常", component_reported_failure: "组件报告更新失败",
  listener_start_failed: "监听器未能启动", missing_event_token: "缺少入站事件 Token",
  no_event_loop: "主事件循环不可用", event_loop_closed: "主事件循环已关闭",
  confirmation_timeout: "等待组件确认超时", callback_unavailable: "没有配置重载回调",
  callback_dispatch_failed: "组件更新未能派发", component_confirmation_unavailable: "组件确认能力不可用",
  listener_disabled: "该监听器未启用", listener_task_ended: "监听器任务已结束",
  listener_superseded: "后续配置已替代本次更新",
});

function configReviewLabel(path) {
  const parts = Array.isArray(path) ? path : String(path || "").split(".").filter(Boolean);
  if (parts.some((part) => CONFIG_REVIEW_SECRET_SEGMENT.test(String(part)))) return "凭证内容（已隐藏）";
  const leaf = String(parts[parts.length - 1] || "");
  return CONFIG_REVIEW_LABELS[leaf] || CONFIG_REVIEW_LABELS[String(parts[0] || "")] || "其他设置项";
}

function configReviewGroup(path) {
  const root = String(path[0] || "");
  if (["channels", "napcat_routes", "tg_bots", "qq_official_bots", "napcat_api", "napcat_api_base", "napcat_api_token"].includes(root)) return "推送通道";
  if (["accounts", "monitor"].includes(root)) return "监控配置";
  if (["social", "napcat_inbound"].includes(root)) return "社媒配置";
  return "其他配置";
}

function configReviewChanges(before, after) {
  const changes = [];
  const walk = (left, right, path, leftExists = true, rightExists = true) => {
    if (leftExists === rightExists && (!leftExists || deepEqual(left, right))) return;
    if (!leftExists || !rightExists) {
      changes.push({ path, kind: leftExists ? "removed" : "added" });
      return;
    }
    const leftRecord = left && typeof left === "object" && !Array.isArray(left);
    const rightRecord = right && typeof right === "object" && !Array.isArray(right);
    if (leftRecord && rightRecord) {
      const keys = new Set([...Object.keys(left), ...Object.keys(right)]);
      if (!keys.size) changes.push({ path, kind: "changed" });
      for (const key of keys) walk(left[key], right[key], path.concat(key),
        Object.prototype.hasOwnProperty.call(left, key), Object.prototype.hasOwnProperty.call(right, key));
      return;
    }
    changes.push({ path, kind: "changed" });
  };
  walk(before, after, []);
  return changes;
}

function buildConfigReviewText(before, after, secrets) {
  const grouped = new Map();
  for (const change of configReviewChanges(before, after)) {
    if (!change.path.length) continue;
    const group = configReviewGroup(change.path);
    if (!grouped.has(group)) grouped.set(group, []);
    grouped.get(group).push((change.kind === "added" ? "新增" : change.kind === "removed" ? "移除" : "修改")
      + " · " + configReviewLabel(change.path));
  }
  const secretCount = Object.keys(secrets?.secret_updates || {}).length
    + (secrets?.secret_removes || []).length + (secrets?.secret_renames || []).length;
  if (secretCount) {
    if (!grouped.has("推送通道")) grouped.set("推送通道", []);
    grouped.get("推送通道").push("修改 · Bot 凭证内容（已隐藏）");
  }
  const lines = ["本次提交的差异预览只显示分组和字段类型，不显示文本值、网址或凭证内容。"];
  if (!grouped.size) lines.push("没有可列出的配置差异。");
  for (const [group, rows] of grouped) lines.push("", group + "：", ...rows.slice(0, 120).map((row) => "  · " + row));
  if (pendingSecretsReentryRequired && !secretCount) {
    lines.push("", "凭证修改未随本次保存提交；如需更新，请在对应凭证窗口重新输入。");
  }
  lines.push("", "确认后才会保存；取消可返回继续编辑。");
  return lines.join("\n");
}

function captureConfigConflictDraft() {
  flushDirtyStateNow();
  let base = {};
  try { base = JSON.parse(baseline || "{}"); } catch (_) {}
  let rawJsonWasUnapplied = false;
  const rawJson = $("rawJson")?.value || "";
  try { rawJsonWasUnapplied = !deepEqual(JSON.parse(rawJson), base); } catch (_) { rawJsonWasUnapplied = true; }
  return {
    base,
    local: cloneConfigValue(config || {}),
    secrets: pendingBotSecretPayload(),
    secretReentryRequired: pendingSecretsReentryRequired,
    revision: configRevision,
    rawJson,
    rawJsonWasUnapplied,
  };
}

function stableConfigArrayKey(path, item) {
  if (!item || typeof item !== "object" || Array.isArray(item)) return null;
  const root = path[0];
  if (root === "monitor" && path.length === 1 && item.account != null && item.id != null) return "member:" + item.account + ":" + item.id;
  if ((root === "qq_official_bots" || root === "tg_bots") && path.length === 1 && item.name != null) return "name:" + item.name;
  if (root === "napcat_routes" && path.length === 1 && item.group_id != null) return "group:" + item.group_id;
  if (item.id != null) return "id:" + item.id;
  if (item.name != null) return "name:" + item.name;
  if (item.group_id != null) return "group:" + item.group_id;
  return null;
}

function mergeConfigThreeWay(base, local, latest) {
  const conflicts = [];
  const isRecord = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
  const same = (leftExists, left, rightExists, right) => leftExists === rightExists && (!leftExists || deepEqual(left, right));
  const copy = (exists, value) => ({ exists, value: exists ? cloneConfigValue(value) : undefined });
  const merge = (baseExists, baseValue, localExists, localValue, latestExists, latestValue, path) => {
    const localChanged = !same(localExists, localValue, baseExists, baseValue);
    const latestChanged = !same(latestExists, latestValue, baseExists, baseValue);
    if (!localChanged) return copy(latestExists, latestValue);
    if (!latestChanged) return copy(localExists, localValue);
    if (same(localExists, localValue, latestExists, latestValue)) return copy(localExists, localValue);

    const arrays = localExists && latestExists && Array.isArray(localValue) && Array.isArray(latestValue)
      && baseExists && Array.isArray(baseValue);
    if (arrays) {
      const all = [baseValue, localValue, latestValue].flat();
      const keys = [baseValue, localValue, latestValue].map((items) => items.map((item) => stableConfigArrayKey(path, item)));
      const keyed = all.length === 0 || keys.every((items) => items.every((key) => key !== null)
        && new Set(items).size === items.length);
      if (keyed) {
        const baseMap = new Map(baseValue.map((item, index) => [keys[0][index], item]));
        const localMap = new Map(localValue.map((item, index) => [keys[1][index], item]));
        const latestMap = new Map(latestValue.map((item, index) => [keys[2][index], item]));
        const orderedKeys = [...new Set([...keys[1], ...keys[2], ...keys[0]])];
        const result = [];
        for (const key of orderedKeys) {
          const child = merge(baseMap.has(key), baseMap.get(key), localMap.has(key), localMap.get(key),
            latestMap.has(key), latestMap.get(key), path.concat("[项目]"));
          if (child.exists) result.push(child.value);
        }
        return { exists: true, value: result };
      }
    }

    if (localExists && latestExists && isRecord(localValue) && isRecord(latestValue)
      && (!baseExists || isRecord(baseValue))) {
      const baseRecord = baseExists ? baseValue : {};
      const merged = {};
      const keys = new Set([...Object.keys(baseRecord), ...Object.keys(localValue), ...Object.keys(latestValue)]);
      for (const key of keys) {
        const child = merge(Object.prototype.hasOwnProperty.call(baseRecord, key), baseRecord[key],
          Object.prototype.hasOwnProperty.call(localValue, key), localValue[key],
          Object.prototype.hasOwnProperty.call(latestValue, key), latestValue[key], path.concat(key));
        if (child.exists) merged[key] = child.value;
      }
      return { exists: true, value: merged };
    }

    conflicts.push({ path });
    return copy(localExists, localValue);
  };
  return { config: merge(true, base, true, local, true, latest, []).value, conflicts };
}

function renderConfigSaveOutcome(data, operation = "配置保存") {
  const box = $("saveOutcome");
  const states = $("saveOutcomeStates");
  const detail = $("configApplicationDetail");
  const disclosure = $("configSaveDisclosure");
  const next = $("saveOutcomeNext");
  if (!box || !states || !detail || !next) return;
  if (disclosure) disclosure.open = false;
  states.replaceChildren();
  const addState = (text, level) => {
    const item = document.createElement("span");
    item.className = "config-save-state " + level;
    item.textContent = text;
    states.appendChild(item);
  };
  const reload = data?.reload || {};
  addState(data?.saved === true ? "已保存" : "保存状态未知", data?.saved === true ? "ok" : "warn");
  addState(reload.config === "loaded" ? "配置已加载" : reload.config === "failed" ? "配置未加载" : "配置加载状态未知",
    reload.config === "loaded" ? "ok" : reload.config === "failed" ? "err" : "warn");
  const report = reload.application && typeof reload.application === "object" ? reload.application : null;
  const state = report?.state || (reload.components === "pending" ? "pending"
    : ["not_started", "not_scheduled"].includes(reload.components) ? "not_started" : "unconfirmed");
  const summary = ({
    pending: ["运行组件重配待确认", "warn"], completed: ["组件已完成重配", "ok"],
    partial_failure: ["部分组件重配失败", "err"], unconfirmed: ["配置已保存，尚未收到组件确认", "warn"],
    not_started: ["未启动组件重配", "err"],
  })[state] || ["组件状态未知", "warn"];
  addState(summary[0], summary[1]);
  configApplicationLatest = report || { id: reload.id || null, config: reload.config || null, state, components: {} };
  configApplicationId = reload.id || report?.id || null;
  configApplicationRefreshAvailable = !!configApplicationId && state !== "completed" && state !== "partial_failure";
  renderConfigApplicationDetail(configApplicationLatest);
  next.textContent = "组件状态仅代表进程内重配确认；外部服务健康和消息投递需另行检查。";
  if (reload.config === "failed") next.textContent = "配置已写入磁盘但未加载；请查看主程序日志后重试。";
  if (pendingSecretsReentryRequired) next.textContent += " 凭证修改未随本次提交，请在对应窗口重新输入。";
  box.hidden = false;
  updateConfigOutcomeViewButton();
  document.querySelector("footer.savebar")?.classList.add("show");
  updateConfigRetryButton();
  if (state === "pending" && configApplicationId) startConfigApplicationPolling();
}

function clearConfigSaveOutcome() {
  stopConfigApplicationPolling();
  configApplicationId = null;
  configApplicationLatest = null;
  configApplicationRefreshAvailable = false;
  const box = $("saveOutcome"), states = $("saveOutcomeStates"), detail = $("configApplicationDetail");
  const disclosure = $("configSaveDisclosure");
  if (box) box.hidden = true;
  states?.replaceChildren();
  detail?.replaceChildren();
  if (detail) detail.hidden = true;
  if (disclosure) { disclosure.open = false; disclosure.hidden = true; }
  updateConfigOutcomeViewButton();
  updateConfigRetryButton();
}

function renderConfigApplicationDetail(report) {
  const detail = $("configApplicationDetail");
  const disclosure = $("configSaveDisclosure");
  if (!detail) return;
  detail.replaceChildren();
  if (!report || typeof report !== "object") {
    detail.hidden = true;
    if (disclosure) disclosure.hidden = true;
    return;
  }
  detail.hidden = false;
  if (disclosure) disclosure.hidden = false;
  const title = document.createElement("div");
  title.className = "config-save-application-title";
  title.textContent = "进程内组件重配状态：" + (({
    pending: "待确认", completed: "已完成重配", partial_failure: "部分失败", unconfirmed: "尚未确认", not_started: "未启动",
  })[report.state] || "状态未知");
  detail.appendChild(title);
  const components = report.components && typeof report.components === "object" ? report.components : {};
  for (const id of Object.keys(CONFIG_APPLICATION_LABELS)) {
    const component = components[id];
    if (!component) continue;
    const row = document.createElement("div");
    row.className = "config-save-component";
    const name = document.createElement("span");
    name.textContent = CONFIG_APPLICATION_LABELS[id] + "：";
    const result = document.createElement("span");
    const tone = component.state === "completed" || component.state === "not_required" ? "ok"
      : component.state === "failed" ? "err" : "warn";
    result.className = "config-save-component-status " + tone;
    result.textContent = ({ completed: "已完成重配", not_required: "无需重配", pending: "待确认", failed: "重配失败", unconfirmed: "尚未收到确认" })[component.state] || "状态未知";
    row.append(name, result);
    const reason = CONFIG_APPLICATION_REASONS[component.reason_code];
    if (reason) { const note = document.createElement("span"); note.textContent = "（" + reason + "）"; row.appendChild(note); }
    if (component.progress && Number.isFinite(component.progress.ready) && Number.isFinite(component.progress.expected)) {
      const progress = document.createElement("span"); progress.textContent = "（" + component.progress.ready + "/" + component.progress.expected + " 已就绪）"; row.appendChild(progress);
    }
    detail.appendChild(row);
  }
}

function updateConfigOutcomeViewButton() {
  const button = $("btnViewSaveOutcome");
  const box = $("saveOutcome");
  if (button) button.disabled = !box || box.hidden;
}

function updateConfigRetryButton() {
  const button = $("btnRetryReload");
  if (!button) return;
  button.hidden = !configApplicationRefreshAvailable || !configApplicationId;
  const canRetryLoad = configApplicationLatest?.config === "failed" || configApplicationLatest?.state === "not_started";
  button.dataset.action = canRetryLoad ? "reload" : "status";
  button.textContent = canRetryLoad ? "↻ 重试加载配置" : "↻ 刷新组件状态";
  button.disabled = configReloadInFlight || configSaveInFlight;
}

function updateConfigApplicationSummary(report) {
  const items = $("saveOutcomeStates")?.querySelectorAll(".config-save-state");
  if (!items || items.length < 3 || !report || typeof report !== "object") return;
  if (report.config === "loaded" || report.config === "failed") {
    items[1].textContent = report.config === "loaded" ? "配置已加载" : "配置未加载";
    items[1].className = "config-save-state " + (report.config === "loaded" ? "ok" : "err");
  }
  const summary = ({
    pending: ["运行组件重配待确认", "warn"], completed: ["组件已完成重配", "ok"],
    partial_failure: ["部分组件重配失败", "err"], unconfirmed: ["配置已保存，尚未收到组件确认", "warn"],
    not_started: ["未启动组件重配", "err"],
  })[report.state];
  if (summary) {
    items[2].textContent = summary[0];
    items[2].className = "config-save-state " + summary[1];
  }
}

function stopConfigApplicationPolling() {
  configApplicationPollGeneration += 1;
  if (configApplicationPollTimer !== null) clearTimeout(configApplicationPollTimer);
  configApplicationPollTimer = null;
}

function startConfigApplicationPolling() {
  if (!configApplicationPageActive) return;
  if (configApplicationPollTimer !== null) clearTimeout(configApplicationPollTimer);
  const generation = ++configApplicationPollGeneration;
  configApplicationPollDeadline = Date.now() + CONFIG_APPLICATION_CONFIRM_TIMEOUT_MS;
  const poll = async () => {
    if (generation !== configApplicationPollGeneration || !configApplicationPageActive) return;
    configApplicationPollTimer = null;
    if (!configApplicationId || document.hidden) return;
    if (Date.now() >= configApplicationPollDeadline) {
      configApplicationLatest = { ...(configApplicationLatest || {}), state: "unconfirmed" };
      configApplicationRefreshAvailable = true;
      renderConfigApplicationDetail(configApplicationLatest);
      updateConfigApplicationSummary(configApplicationLatest);
      updateConfigRetryButton();
      return;
    }
    try {
      const data = await api("/api/status?reload_id=" + encodeURIComponent(configApplicationId), { cache: "no-store" });
      if (generation !== configApplicationPollGeneration || !configApplicationPageActive) return;
      if (data.config_application && data.config_application.id === configApplicationId) {
        configApplicationLatest = data.config_application;
        renderConfigApplicationDetail(configApplicationLatest);
        updateConfigApplicationSummary(configApplicationLatest);
        if (["completed", "partial_failure", "unconfirmed", "not_started"].includes(configApplicationLatest.state)) {
          configApplicationRefreshAvailable = configApplicationLatest.state === "unconfirmed";
          updateConfigRetryButton();
          return;
        }
      }
    } catch (_) { /* 下次轮询重试；页面仍可手动刷新。 */ }
    if (generation === configApplicationPollGeneration && configApplicationPageActive) {
      configApplicationPollTimer = setTimeout(poll, CONFIG_APPLICATION_POLL_INTERVAL_MS);
    }
  };
  configApplicationPollTimer = setTimeout(poll, CONFIG_APPLICATION_POLL_INTERVAL_MS);
}

async function refreshConfigApplicationStatus() {
  if (!configApplicationId || configReloadInFlight) return;
  configReloadInFlight = true;
  updateConfigRetryButton();
  try {
    const data = await api("/api/status?reload_id=" + encodeURIComponent(configApplicationId), { cache: "no-store" });
    const report = data.config_application;
    if (!report || report.id !== configApplicationId) throw new Error("本次组件确认记录暂不可用");
    configApplicationLatest = report;
    renderConfigApplicationDetail(report);
    updateConfigApplicationSummary(report);
    configApplicationRefreshAvailable = report.state === "unconfirmed" || report.state === "pending"
      || report.state === "not_started" || report.config === "failed";
    msg("组件状态已刷新：" + report.state, report.state === "completed" ? "ok" : report.state === "partial_failure" || report.state === "not_started" ? "err" : "");
  } catch (error) {
    msg("刷新组件状态失败：" + error.message, "err");
    configApplicationRefreshAvailable = true;
  } finally {
    configReloadInFlight = false;
    updateConfigRetryButton();
  }
}

async function retrySavedConfigReload() {
  if (configReloadInFlight || configSaveInFlight) return;
  configReloadInFlight = true;
  updateConfigRetryButton();
  msg("正在重新加载已保存配置…", "");
  try {
    const data = await api("/api/reload", { method: "POST" });
    if (!data.ok) throw new Error((data.errors || []).join("；") || "配置重载失败");
    renderConfigSaveOutcome({ ...data, saved: true }, "配置重载重试");
    msg(data.reload?.config === "loaded" ? "已重新加载已保存配置；进程内组件状态见下方。" : "配置仍未加载，请查看主程序日志。",
      data.reload?.config === "loaded" ? "ok" : "err");
  } catch (error) {
    msg("重新加载配置失败：" + error.message, "err");
  } finally {
    configReloadInFlight = false;
    updateConfigRetryButton();
  }
}

// 基于内容对比的脏标记：加了又删、改了又改回去，会自动恢复"无修改"状态。
// 输入事件只安排一帧刷新，避免大配置在每个按键上重复收集与深比较。

function setDirty(v) {
  dirty = v;
  document.title = (v ? "● " : "") + "坂道监控 · 配置管理";
  const bar = document.querySelector("footer.savebar");
  if (bar) {
    bar.style.display = "";
    if (v) {
      bar.classList.add("show");
    } else if (!window.saveMsgTimer) {
      bar.classList.remove("show");
    }
  }
  updateConfigSaveAvailability();
}

function deepEqual(a, b) {
  if (a === b) return true;
  if (a == null || typeof a !== "object" || b == null || typeof b !== "object") return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  if (Array.isArray(a)) {
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) {
      if (!deepEqual(a[i], b[i])) return false;
    }
    return true;
  }
  let keysA = Object.keys(a).filter(k => a[k] !== undefined);
  let keysB = Object.keys(b).filter(k => b[k] !== undefined);
  if (keysA.length !== keysB.length) return false;
  for (let key of keysA) {
    if (!keysB.includes(key) || !deepEqual(a[key], b[key])) return false;
  }
  return true;
}

// 基于内容对比的脏标记：加了又删、改了又改回去，会自动恢复"无修改"状态。
// 输入事件只安排一帧刷新，避免大配置在每个按键上重复收集与深比较。
let dirtyFrameHandle = null;
function flushDirtyState() {
  dirtyFrameHandle = null;
  // 初始路由解析可能早于配置请求完成；没有配置快照时不要收集表单。
  if (!config) return;
  collectGeneral();
  collectChannels();
  collectSocial();
  let baseObj = {};
  try { baseObj = JSON.parse(baseline); } catch(e){}
  setDirty(!deepEqual(config, baseObj) || hasPendingBotSecrets());
  if (config) renderMonitorSummaries();
}

function flushDirtyStateNow() {
  if (dirtyFrameHandle !== null) {
    if (typeof cancelAnimationFrame === "function") cancelAnimationFrame(dirtyFrameHandle);
    else clearTimeout(dirtyFrameHandle);
    dirtyFrameHandle = null;
  }
  flushDirtyState();
}

function markDirty() {
  // 先显示保护性脏状态，防止用户在下一帧前关闭页面丢失输入。
  setDirty(true);
  if (dirtyFrameHandle !== null) return;
  const run = () => flushDirtyState();
  dirtyFrameHandle = typeof requestAnimationFrame === "function"
    ? requestAnimationFrame(run)
    : setTimeout(run, 0);
}

// ── 页面内确认 / 提示（替代原生 confirm/alert）────
let _confirmResolve = null;
let _confirmResult = false;
function _settleConfirm(v) {
  if (_confirmResolve) {
    const r = _confirmResolve;
    _confirmResolve = null;
    try { r(v); } catch(e) {}
  }
}
function _openConfirm(message, { title, yesText, danger, alertOnly } = {}) {
  return new Promise((resolve) => {
    _settleConfirm(false); // 安全结算可能未关闭的前一次 Promise
    _confirmResolve = resolve;
    _confirmResult = false;
    const dlg = $("confirmDialog");
    if (!dlg) {
      const ok = alertOnly ? (alert(message), true) : confirm(message);
      _settleConfirm(ok);
      return;
    }
    $("confirmTitle").textContent = title || (alertOnly ? "提示" : "确认操作");
    $("confirmBody").textContent = message;
    $("confirmNo").hidden = !!alertOnly;
    const yes = $("confirmYes");
    yes.textContent = yesText || (alertOnly ? "知道了" : "确定");
    yes.className = "btn " + (danger ? "danger-solid" : "primary");
    try {
      if (dlg.open) dlg.close();
      dlg.showModal();
      yes.focus();
    } catch (e) {
      console.warn("showModal 失败，回退原生对话框:", e);
      const ok = alertOnly ? (alert(message), true) : confirm(message);
      _settleConfirm(ok);
    }
  });
}
function uiConfirm(message, opts) {
  return _openConfirm(message, opts || {});
}
function uiAlert(message, titleOrOpts) {
  const opts = (typeof titleOrOpts === "object" && titleOrOpts !== null)
    ? Object.assign({ alertOnly: true }, titleOrOpts)
    : { title: titleOrOpts, alertOnly: true };
  return _openConfirm(message, opts);
}
$("confirmYes").addEventListener("click", () => {
  _confirmResult = true;
  try { $("confirmDialog").close(); } catch(e){}
});
$("confirmNo").addEventListener("click", () => {
  _confirmResult = false;
  try { $("confirmDialog").close(); } catch(e){}
});
$("confirmDialog").addEventListener("close", () => {
  const res = _confirmResult;
  _confirmResult = false;
  _settleConfirm(res);
  if ($("toolSocialUrl")?.classList.contains("admin-field-invalid")) {
    clearAdminFieldValidation($("toolSocialUrl"));
  }
});
function msg(text, cls) {
  const el = $("saveMsg"); el.textContent = text; el.className = "msg " + (cls || "");
  const bar = document.querySelector("footer.savebar");
  bar.classList.add("show");
  clearTimeout(window.saveMsgTimer);
  window.saveMsgTimer = setTimeout(() => {
    window.saveMsgTimer = null;
    if (!dirty) bar.classList.remove("show");
  }, 4000);
}

// ── 管理端前端校验 ─────────────────────────────────
// 浏览器原生 min/max 只负责提示，不能阻止脚本直接 PUT；这里统一做严格
// 的数字、区间、URL 和账号列表校验，并把错误定位到具体控件。后端 Schema
// 仍是最终防线，校验器不改变 config 的字段结构。
const ADMIN_NUMBER_RULES = Object.freeze({
  scheduleDayStart: { label: "日间开始", min: 0, max: 23, integer: true },
  scheduleNightStart: { label: "深夜开始", min: 0, max: 23, integer: true },
  sleepStart: { label: "休眠开始", min: 0, max: 23, integer: true },
  sleepEnd: { label: "休眠结束", min: 0, max: 23, integer: true },
  dayMin: { label: "Message 日间最小间隔", min: 1, integer: true },
  dayMax: { label: "Message 日间最大间隔", min: 1, integer: true },
  nightMin: { label: "Message 深夜最小间隔", min: 1, integer: true },
  nightMax: { label: "Message 深夜最大间隔", min: 1, integer: true },
  blogDayMin: { label: "博客日间最小间隔", min: 1, integer: true },
  blogDayMax: { label: "博客日间最大间隔", min: 1, integer: true },
  blogNightMin: { label: "博客深夜最小间隔", min: 1, integer: true },
  blogNightMax: { label: "博客深夜最大间隔", min: 1, integer: true },
  socialXInterval: { label: "X 日间间隔", min: 10, integer: true },
  socialXNightInterval: { label: "X 深夜间隔", min: 10, integer: true },
  socialIgInterval: { label: "Instagram 日间最小间隔", min: 60, integer: true },
  socialIgIntervalMax: { label: "Instagram 日间最大间隔", min: 60, integer: true },
  socialIgNightInterval: { label: "Instagram 深夜最小间隔", min: 60, integer: true },
  socialIgNightIntervalMax: { label: "Instagram 深夜最大间隔", min: 60, integer: true },
  socialTiktokInterval: { label: "TikTok 间隔", min: 30, integer: true },
  socialLiveInterval: { label: "TikTok Live 探测间隔", min: 5, integer: true },
  alertCooldown: { label: "告警重复通知冷却", min: 0, integer: true },
  qqSendInterval: { label: "QQ / OneBot 发送节流间隔", min: 0, step: 0.1, integer: false },
  napcatSendTimeout: { label: "OneBot 单路发送超时", min: 1, max: 300, integer: true },
  geminiMinInterval: { label: "AI 调用限速间隔", min: 0, step: 0.5, integer: false },
  translateTimeout: { label: "翻译单次超时", min: 1, integer: true },
  summaryHour: { label: "每日摘要时间", min: 0, max: 23, integer: true },
  webAdminPort: { label: "Web 管理端口", min: 1, max: 65535, integer: true },
  inboundPort: { label: "OneBot 入站监听端口", min: 1, max: 65535, integer: true },
  inboundMaxLinks: { label: "入站单条消息最大链接数", min: 1, max: 4, integer: true },
  inboundWorkers: { label: "入站 Worker 线程数", min: 1, max: 8, integer: true },
  inboundCooldown: { label: "入站用户冷却间隔", min: 0, integer: true },
  aiChatCooldownUser: { label: "AI 聊天用户冷却", min: 0, step: 0.5, integer: false },
  aiChatCooldownGroup: { label: "AI 聊天群冷却", min: 0, step: 0.5, integer: false },
  aiChatMaxTurns: { label: "AI 聊天最大记忆轮数", min: 1, max: 20, integer: true },
  aiChatContextTtl: { label: "AI 聊天上下文 TTL", min: 10, integer: true },
  aiChatMaxQueryLength: { label: "AI 聊天最大字数", min: 50, max: 2000, integer: true },
  aiChatWorkers: { label: "AI 聊天 Worker 线程数", min: 1, max: 4, integer: true },
});

const ADMIN_SOCIAL_ACCOUNT_RULES = Object.freeze({
  socialXAccounts: { label: "X 账号", pattern: /^[A-Za-z0-9_]{1,15}$/, example: "字母、数字、下划线（最多 15 位）" },
  socialIgAccounts: { label: "Instagram 账号", pattern: /^[A-Za-z0-9._]{1,30}$/, example: "字母、数字、点和下划线（最多 30 位）" },
  socialTiktokAccounts: { label: "TikTok 账号", pattern: /^[A-Za-z0-9._]{1,50}$/, example: "字母、数字、点和下划线（最多 50 位）" },
  socialLiveAccounts: { label: "TikTok Live 账号", pattern: /^[A-Za-z0-9._]{1,50}$/, example: "字母、数字、点和下划线（最多 50 位）" },
});

function clearAdminFieldValidation(element) {
  if (!element) return;
  element.classList.remove("invalid");
  element.removeAttribute("aria-invalid");
  const field = element.closest(".field, .secret-field, td") || element.parentElement;
  if (!field) return;
  const error = field.querySelector(".admin-field-error[data-admin-error]");
  if (error) error.remove();
}

function clearAdminValidation() {
  document.querySelectorAll(".admin-field-error[data-admin-error]").forEach((node) => node.remove());
  document.querySelectorAll("input.invalid, select.invalid, textarea.invalid").forEach((element) => {
    element.classList.remove("invalid");
    element.removeAttribute("aria-invalid");
  });
}

function markAdminFieldInvalid(element, message) {
  if (!element) return;
  element.classList.add("invalid");
  element.setAttribute("aria-invalid", "true");
  const field = element.closest(".field, .secret-field, td") || element.parentElement;
  if (!field) return;
  let error = field.querySelector(".admin-field-error[data-admin-error]");
  if (!error) {
    error = document.createElement("div");
    error.className = "admin-field-error";
    error.dataset.adminError = "true";
    field.appendChild(error);
  }
  error.textContent = message;
}

function strictAdminNumber(raw, { min, max, step, integer = true } = {}) {
  const text = String(raw ?? "").trim();
  if (!text) return { value: null, error: "不能为空" };
  // Number("12abc") 会返回 NaN，但 parseInt("12abc") 会误读成 12；
  // 只接受普通十进制，避免保存时静默截断用户输入。
  if (!/^[+-]?(?:\d+|\d*\.\d+)$/.test(text)) return { value: null, error: "必须是有效数字" };
  const value = Number(text);
  if (!Number.isFinite(value)) return { value: null, error: "必须是有效数字" };
  if (integer && !Number.isInteger(value)) return { value: null, error: "必须为整数" };
  if (min !== undefined && value < min) return { value: null, error: "不能小于 " + min };
  if (max !== undefined && value > max) return { value: null, error: "不能大于 " + max };
  if (step !== undefined) {
    const base = min !== undefined ? min : 0;
    const quotient = (value - base) / step;
    if (Math.abs(quotient - Math.round(quotient)) > 1e-8) {
      return { value: null, error: "必须按 " + step + " 的步长填写" };
    }
  }
  return { value, error: "" };
}

function adminValidationError(errors, element, message) {
  markAdminFieldInvalid(element, message);
  errors.push(message);
}

function validateAdminNumberField(id, errors) {
  const element = $(id);
  if (!element) return null;
  const rule = ADMIN_NUMBER_RULES[id] || {
    label: id,
    min: element.min === "" ? undefined : Number(element.min),
    max: element.max === "" ? undefined : Number(element.max),
    step: element.step && element.step !== "any" ? Number(element.step) : undefined,
    integer: !element.step || element.step === "1",
  };
  const result = strictAdminNumber(element.value, rule);
  if (result.error) adminValidationError(errors, element, rule.label + result.error);
  return result.value;
}

function validateAdminRange(minId, maxId, label, errors) {
  const min = validateAdminNumberField(minId, errors);
  const max = validateAdminNumberField(maxId, errors);
  if (min !== null && max !== null && min > max) {
    const maxElement = $(maxId);
    adminValidationError(errors, maxElement, label + "的最小值不能大于最大值");
  }
  return [min, max];
}

function validAdminUrl(raw, { protocols = ["http:", "https:"], allowRelative = false } = {}) {
  const value = String(raw ?? "").trim();
  if (!value) return true;
  if (/\s/.test(value)) return false;
  if (allowRelative && value.startsWith("/") && !value.startsWith("//")) return true;
  try {
    // API、代理和账号端点必须是绝对 URL；不使用 base URL，避免把
    // "api.example" 或 "//host/path" 静默解析成当前站点的相对地址。
    const parsed = new URL(value);
    return protocols.includes(parsed.protocol) && !!parsed.hostname;
  } catch (_) {
    return false;
  }
}

function validAdminPath(raw, maxLength = 128) {
  const value = String(raw ?? "").trim();
  return value.length > 0 && value.length <= maxLength
    && /^\/[^\s\u0000-\u001f\u007f]*$/.test(value);
}

function validateAdminSingleLineElement(element, label, maxLength, errors) {
  if (!element) return;
  const value = String(element.value || "");
  if (value.length > maxLength || /[\r\n\u0000-\u001f\u007f]/.test(value)) {
    adminValidationError(errors, element, label + "不能换行或包含控制字符，且最多 " + maxLength + " 个字符");
  }
}

function validateAdminSingleLine(id, label, maxLength, errors) {
  validateAdminSingleLineElement($(id), label, maxLength, errors);
}

// OneBot 旧版配置曾把动作路径和 access_token 一起写进一个 URL。管理端
// 读取时做一次无损拆分，保存时只写入基地址与独立 Token。
function splitNapcatApiValue(raw) {
  const value = String(raw ?? "").trim();
  if (!value) return { base: "", token: "" };
  try {
    const parsed = new URL(value);
    const segments = parsed.pathname.replace(/\/+$/, "").split("/");
    const endpoint = segments[segments.length - 1] || "";
    if (["send_group_msg", "send_group_forward_msg", "get_status"].includes(endpoint)) segments.pop();
    parsed.pathname = segments.join("/") || "/";
    const token = parsed.searchParams.get("access_token") || parsed.searchParams.get("token") || "";
    parsed.search = "";
    parsed.hash = "";
    return { base: parsed.toString().replace(/\/$/, ""), token };
  } catch (_) {
    return { base: value, token: "" };
  }
}

function validNapcatBaseUrl(raw) {
  const value = String(raw ?? "").trim();
  if (!value) return true;
  if (!validAdminUrl(value, { protocols: ["http:", "https:"] })) return false;
  try {
    const parsed = new URL(value);
    if (parsed.search || parsed.hash || parsed.username || parsed.password) return false;
    const endpoint = parsed.pathname.replace(/\/+$/, "").split("/").pop() || "";
    return !["send_group_msg", "send_group_forward_msg", "get_status"].includes(endpoint);
  } catch (_) {
    return false;
  }
}

function validNapcatToken(raw) {
  const value = String(raw ?? "");
  return value.length <= 512 && !/[\r\n\x00]/.test(value) && !/\s/.test(value);
}

function validAdminHost(raw) {
  const value = String(raw ?? "").trim();
  if (!value || value.length > 253 || /[\s/\\]/.test(value)) return false;
  if (value === "localhost" || /^[0-9A-Fa-f:]+$/.test(value)) return true;
  return /^[A-Za-z0-9](?:[A-Za-z0-9._:-]*[A-Za-z0-9])?$/.test(value);
}

function validateAdminSocialUrl(raw) {
  const value = String(raw ?? "").trim();
  if (!value) return "请输入 X / Instagram / TikTok / 抖音链接";
  if (value.length > 4096) return "链接过长（最多 4096 个字符）";
  if (/\s/.test(value)) return "链接不能包含空格";
  let parsed;
  try { parsed = new URL(value); } catch (_) { return "请输入完整的 http(s) 链接"; }
  if (!["http:", "https:"].includes(parsed.protocol)) return "链接必须使用 http 或 https 协议";
  if (parsed.username || parsed.password) return "链接不能包含账号或密码";
  const host = parsed.hostname.toLowerCase().replace(/^www\./, "");
  const path = parsed.pathname;
  const supportedHosts = new Set([
    "x.com", "twitter.com", "vxtwitter.com", "fixupx.com",
    "instagram.com", "tiktok.com", "vm.tiktok.com", "vt.tiktok.com",
    "douyin.com", "v.douyin.com",
  ]);
  if (!supportedHosts.has(host)) return "不支持的社媒链接域名";
  // 服务端按平台域名接收并继续解析，前端只阻止无内容路径和未知域名，
  // 这样也兼容 vxtwitter/fixupx、TikTok/Douyin 短链接等分享格式。
  if (path && path !== "/") return "";
  return "链接需要包含具体的动态或视频路径";
}

function validateAdminSocialAccounts(id, errors) {
  const element = $(id);
  const rule = ADMIN_SOCIAL_ACCOUNT_RULES[id];
  if (!element || !rule) return;
  const seen = new Set();
  const values = String(element.value || "").split(/[\n,]+/).map((value) => value.trim().replace(/^@/, "")).filter(Boolean);
  for (const value of values) {
    if (!rule.pattern.test(value)) {
      adminValidationError(errors, element, rule.label + "格式不正确（" + rule.example + "）");
      break;
    }
    if (seen.has(value.toLowerCase())) {
      adminValidationError(errors, element, rule.label + "不能重复填写：" + value);
      break;
    }
    seen.add(value.toLowerCase());
  }
}

function validateAdminConfig() {
  clearAdminValidation();
  const errors = [];
  // 仅接受最近加载/保存快照中的原有脱敏值；真实的新输入仍须通过格式校验。
  let saved = {};
  try { saved = JSON.parse(baseline || "{}"); } catch (_) {}
  const unchangedMask = (value, previous) => value.includes("****") && value === previous;
  const savedBots = Array.isArray(saved.qq_official_bots) ? saved.qq_official_bots : [];
  const savedCommandOpenids = (Array.isArray(saved.qq_commands?.allow_openids) ? saved.qq_commands.allow_openids : [])
    .map(item => typeof item === "string" ? item : item?.openid);

  // 所有可见数字输入均走同一套严格规则；区间再做一次跨字段校验。
  for (const id of Object.keys(ADMIN_NUMBER_RULES)) validateAdminNumberField(id, errors);
  validateAdminRange("dayMin", "dayMax", "Message 日间巡查间隔", errors);
  validateAdminRange("nightMin", "nightMax", "Message 深夜巡查间隔", errors);
  validateAdminRange("blogDayMin", "blogDayMax", "博客日间巡查间隔", errors);
  validateAdminRange("blogNightMin", "blogNightMax", "博客深夜巡查间隔", errors);
  validateAdminRange("socialIgInterval", "socialIgIntervalMax", "Instagram 日间巡查间隔", errors);
  validateAdminRange("socialIgNightInterval", "socialIgNightIntervalMax", "Instagram 深夜巡查间隔", errors);
  for (const id of Object.keys(ADMIN_SOCIAL_ACCOUNT_RULES)) validateAdminSocialAccounts(id, errors);

  const addTextError = (id, message) => adminValidationError(errors, $(id), message);
  const napcatApi = $("napcatApi")?.value.trim() || "";
  if (napcatApi && !validNapcatBaseUrl(napcatApi)) {
    addTextError("napcatApi", "OneBot API 基地址必须是有效的 http(s) 链接，且不能包含接口路径、查询参数或密钥");
  }
  const napcatToken = $("napcatApiToken")?.value || "";
  if (napcatToken && !validNapcatToken(napcatToken)) {
    addTextError("napcatApiToken", "OneBot 访问密钥不能包含空格/换行，且最多 512 个字符");
  }
  const mediaBase = $("napcatMediaBaseUrl")?.value.trim() || "";
  if (mediaBase && !validAdminUrl(mediaBase, { allowRelative: true })) {
    addTextError("napcatMediaBaseUrl", "媒体访问基地址必须是有效的 http(s) 链接或相对路径");
  }
  const proxy = $("sysProxy")?.value.trim() || "";
  if (proxy && !validAdminUrl(proxy, { protocols: ["http:", "https:", "socks5:", "socks5h:"] })) {
    addTextError("sysProxy", "代理地址必须是有效的 HTTP、HTTPS 或 SOCKS5 链接");
  }
  const host = $("webAdminHost")?.value.trim() || "";
  if (!validAdminHost(host)) addTextError("webAdminHost", "监听地址只能填写有效的主机名、IP 或 localhost");

  const forwardUidStr = $("napcatForwardUserId")?.value.trim() || "";
  if (forwardUidStr) {
    const res = strictAdminNumber(forwardUidStr, { min: 10000, integer: true });
    if (res.error) addTextError("napcatForwardUserId", "全局合并转发卡片 QQ 号" + res.error);
  }
  const inboundHost = $("inboundHost")?.value.trim() || "";
  if (inboundHost && !validAdminHost(inboundHost)) {
    addTextError("inboundHost", "入站监听地址只能填写有效的主机名、IP 或 0.0.0.0");
  }
  const inboundPath = $("inboundEventPath")?.value.trim() || "";
  if (!validAdminPath(inboundPath, 128)) {
    addTextError("inboundEventPath", "入站事件路径必须以 / 开头，最多 128 个字符且不能包含空白或控制字符");
  }

  for (const [selector, label] of [
    ["#qqBotRows input.admin-table-input--remark", "QQ Bot 备注"],
    ["#tgBotRows input.admin-table-input--tg-remark", "TG Bot 备注"],
    ["#napcatRows input.admin-table-input--napcat-remark", "OneBot 群备注"],
  ]) {
    document.querySelectorAll(selector).forEach((element) =>
      validateAdminSingleLineElement(element, label, 128, errors));
  }

  const accounts = config && config.accounts;
  if (!accounts || typeof accounts !== "object" || Array.isArray(accounts)) {
    errors.push("账号池必须是对象");
  } else {
    for (const [id, account] of Object.entries(accounts)) {
      if (!/^[a-z0-9_]{1,64}$/.test(id)) errors.push("账号 ID「" + id + "」只能使用小写字母、数字和下划线（最多 64 位）");
      if (!account || typeof account !== "object") { errors.push("账号「" + id + "」配置无效"); continue; }
      if (!["nogizaka46", "hinatazaka46", "sakurazaka46", "yodel"].includes(account.group)) {
        errors.push("账号「" + id + "」必须选择受支持的团体");
      }
      if (account.auth !== undefined && !["web", "mobile"].includes(account.auth)) {
        errors.push("账号「" + id + "」登录方式无效");
      }
      if (account.api_base && !validAdminUrl(account.api_base, { protocols: ["http:", "https:"] })) {
        errors.push("账号「" + id + "」的 API Base 不是有效 URL");
      }
      if (account.web_origin && !validAdminUrl(account.web_origin, { protocols: ["http:", "https:"] })) {
        errors.push("账号「" + id + "」的 Web Origin 不是有效 URL");
      }
    }
  }

  if (!Array.isArray(config?.monitor)) errors.push("监控成员列表必须是数组");
  const monitor = Array.isArray(config?.monitor) ? config.monitor : [];
  const monitorSeen = new Set();
  monitor.forEach((member, index) => {
    const label = String(member?.name || "#" + (index + 1)).trim();
    const id = String(member?.id ?? "").trim();
    const account = String(member?.account ?? "").trim();
    if (!id) errors.push("成员「" + label + "」缺少官方成员 ID，请从 Message 账号重新拉取");
    if (!label || label.startsWith("#")) errors.push("第 " + (index + 1) + " 个成员缺少官方姓名");
    if (!account || !accounts || !accounts[account]) errors.push("成员「" + label + "」绑定了未定义的账号");
    const key = account + ":" + id;
    if (id && monitorSeen.has(key)) errors.push("成员「" + label + "」与同账号下其他成员重复");
    if (id) monitorSeen.add(key);
  });

  const qqBots = config?.qq_official_bots;
  if (qqBots !== undefined && !Array.isArray(qqBots)) errors.push("QQ 官方 Bot 列表必须是数组");
  const qqNames = new Set();
  (Array.isArray(qqBots) ? qqBots : []).forEach((bot, index) => {
    const row = document.querySelectorAll("#qqBotRows .admin-table-input--id")[index];
    const name = String(bot?.name || "").trim();
    if (!/^[a-z0-9_]{1,64}$/.test(name)) adminValidationError(errors, row, "QQ Bot 名称只能使用小写字母、数字和下划线（最多 64 位）");
    if (name && qqNames.has(name)) adminValidationError(errors, row, "QQ Bot 名称不能重复：" + name);
    if (name) qqNames.add(name);
    if (bot?.remark && (String(bot.remark).length > 128 || /[\r\n\u0000-\u001f\u007f]/.test(String(bot.remark)))) {
      adminValidationError(errors, document.querySelectorAll("#qqBotRows .admin-table-input--remark")[index], "QQ Bot 备注不能换行或包含控制字符，且最多 128 个字符");
    }
    if (bot?.app_id && !/^\d{1,20}$/.test(String(bot.app_id).trim())) {
      const app = document.querySelectorAll("#qqBotRows .admin-table-input--app")[index];
      adminValidationError(errors, app, "App ID 只能是 1–20 位数字");
    }
    for (const [key, label] of [["target_openid", "个人 OpenID"], ["group_openid", "群 OpenID"]]) {
      const value = String(bot?.[key] || "").trim();
      const previous = savedBots.find(item => item?.name === name)?.[key];
      if (value && !unchangedMask(value, previous) && !/^[A-Za-z0-9_-]{4,256}$/.test(value)) {
        const input = document.querySelectorAll("#qqBotRows .admin-table-input--" + (key === "target_openid" ? "openid" : "group-openid"))[index];
        adminValidationError(errors, input, label + "只能包含字母、数字、下划线或连字符（4–256 位）");
      }
    }
  });

  const napcatRoutes = config?.napcat_routes;
  if (napcatRoutes !== undefined && !Array.isArray(napcatRoutes)) errors.push("OneBot 路由列表必须是数组");
  (Array.isArray(napcatRoutes) ? napcatRoutes : []).forEach((route, index) => {
    const raw = String(route?.group_id ?? "").trim();
    if (!/^\d+$/.test(raw) || Number(raw) <= 0) {
      const input = document.querySelectorAll("#napcatRows .admin-table-input--napcat-id")[index];
      adminValidationError(errors, input, "OneBot 群号必须是正整数");
    }
    if (route?.remark && (String(route.remark).length > 128 || /[\r\n\u0000-\u001f\u007f]/.test(String(route.remark)))) {
      adminValidationError(errors, document.querySelectorAll("#napcatRows .admin-table-input--napcat-remark")[index], "OneBot 群备注不能换行或包含控制字符，且最多 128 个字符");
    }
  });
  const tgBots = config?.tg_bots;
  if (tgBots !== undefined && !Array.isArray(tgBots)) errors.push("Telegram Bot 列表必须是数组");
  (Array.isArray(tgBots) ? tgBots : []).forEach((bot, index) => {
    const name = String(bot?.name || "").trim();
    const nameInput = document.querySelectorAll("#tgBotRows .admin-table-input--tg-name")[index];
    if (!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(name)) adminValidationError(errors, nameInput, "Telegram Bot 名称只能使用字母、数字、点、下划线或连字符（最多 64 位）");
    const chat = String(bot?.target_chat || "").trim();
    if (chat && (/[\s]/.test(chat) || chat.length > 128)) {
      const chatInput = document.querySelectorAll("#tgBotRows .admin-table-input--tg-chat")[index];
      adminValidationError(errors, chatInput, "Target Chat ID 不能包含空格且最多 128 位");
    }
    if (bot?.remark && (String(bot.remark).length > 128 || /[\r\n\u0000-\u001f\u007f]/.test(String(bot.remark)))) {
      adminValidationError(errors, document.querySelectorAll("#tgBotRows .admin-table-input--tg-remark")[index], "TG Bot 备注不能换行或包含控制字符，且最多 128 个字符");
    }
  });

  const commandOpenids = window._cmdOpenids || [];
  commandOpenids.forEach((item, index) => {
    const value = String(item?.openid || "").trim();
    if (!savedCommandOpenids.some(previous => unchangedMask(value, previous)) && !/^[A-Za-z0-9_-]{4,256}$/.test(value)) errors.push("第 " + (index + 1) + " 个指令授权 OpenID 格式无效");
  });
  return Array.from(new Set(errors));
}

function focusAdminValidationError() {
  const element = document.querySelector("input.invalid, select.invalid, textarea.invalid");
  if (!element) return;
  const dialog = element.closest("dialog");
  if (dialog && !dialog.open) {
    try { dialog.showModal(); } catch (_) { /* 仅用于定位，失败时继续滚动 */ }
  }
  try { element.scrollIntoView({ block: "center", behavior: "smooth" }); } catch (_) { element.scrollIntoView(); }
  setTimeout(() => element.focus(), 0);
}

window.addEventListener("beforeunload", (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });

// ── API ─────────────────────────────────────────
let _refreshingAdminPromise = null;

async function silentRefreshAdminToken() {
  if (!_refreshingAdminPromise) {
    _refreshingAdminPromise = (async () => {
      try {
        const attempt = async () => {
          const me = await (await fetch("/api/auth/me", { cache: "no-store" })).json();
          if (me.user) return true;
          if (!me.refresh_available) return false;
          const resp = await fetch("/api/auth/refresh", {
            method: "POST", cache: "no-store",
          });
          if (resp.ok) return true;
          const after = await (await fetch("/api/auth/me", { cache: "no-store" })).json();
          return !!after.user;
        };
        return navigator.locks?.request
          ? await navigator.locks.request("sakamichi-auth-refresh", attempt)
          : await attempt();
      } catch (_) {
        return false;
      } finally {
        _refreshingAdminPromise = null;
      }
    })();
  }
  return _refreshingAdminPromise;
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

async function api(path, opts = {}) {
  opts.headers = Object.assign({}, opts.headers);
  const resp = await fetch(path, opts);

  if (resp.status === 401 && !opts._retried && path !== "/api/auth/refresh" && path !== "/api/auth/login") {
    const refreshed = await silentRefreshAdminToken();
    if (refreshed) {
      return api(path, Object.assign({}, opts, { _retried: true }));
    }
  }

  let data = null;
  try { data = await resp.json(); } catch (_) { /* 保底 */ }
  if (resp.status === 401) {
    const errMsg = (data && data.errors && data.errors[0]) || "";
    // 账号系统未登录（session 彻底过期）→ 跳登录页
    if (errMsg.includes("未登录") || errMsg.includes("失效")) {
      window.location.href = "/login?next=" + encodeURIComponent(window.location.pathname + window.location.search);
      throw new Error("未登录");
    }
    // WEB_ADMIN_TOKEN 模式 → 弹出令牌输入框
    const t = prompt("需要访问令牌（.env 的 WEB_ADMIN_TOKEN）：");
    if (t && await establishApiTokenSession(t.trim())) {
      return api(path, opts);
    }
    throw new Error("未授权");
  }
  if (!data) throw new Error("服务端返回异常（HTTP " + resp.status + "）");
  if (!resp.ok && !data.errors && !data.error) throw new Error("HTTP " + resp.status);
  return data;
}

let subscriptions = {};
async function loadSubscriptions() {
  try {
    const res = await api("/api/subscriptions");
    if (res && res.ok) {
      subscriptions = res.subscriptions || {};
      renderMembers();
    }
  } catch (e) {
    console.warn("加载订阅状态异常:", e);
  }
}

function restorePendingBotSecretPayload(payload) {
  pendingBotSecretUpdates = Object.assign(Object.create(null), payload?.secret_updates || {});
  pendingBotSecretRemoves = new Set(payload?.secret_removes || []);
  pendingBotSecretRenames = (payload?.secret_renames || []).map((item) => ({ ...item }));
}

function renderConfigConflictStatus(conflicts, message) {
  const box = $("saveOutcome"), states = $("saveOutcomeStates"), detail = $("configApplicationDetail");
  const disclosure = $("configSaveDisclosure");
  if (!box || !states || !detail) return;
  states.replaceChildren();
  for (const [text, level] of [["本次未提交", "err"], ["页面草稿已保留", "ok"],
    [conflicts ? "同项冲突保留本页值" : "服务器的其它改动已合并", conflicts ? "warn" : "ok"]]) {
    const item = document.createElement("span"); item.className = "config-save-state " + level; item.textContent = text; states.appendChild(item);
  }
  detail.hidden = true;
  if (disclosure) { disclosure.open = false; disclosure.hidden = true; }
  $("saveOutcomeNext").textContent = message;
  box.hidden = false;
  updateConfigOutcomeViewButton();
  document.querySelector("footer.savebar")?.classList.add("show");
}

async function reloadLatestAndMergeConflictDraft() {
  const draft = configConflictDraft || captureConfigConflictDraft();
  try {
    const data = await api("/api/config", { cache: "no-store" });
    if (!data.ok || !data.config || typeof data.revision !== "string" || !data.revision) throw new Error("服务端未返回可确认的配置版本");
    const latest = cloneConfigValue(data.config);
    const merged = mergeConfigThreeWay(draft.base, draft.local, latest);
    config = merged.config;
    configRevision = data.revision;
    secretRevision = data.revision;
    configRevisionStale = false;
    configConflictDraft = null;
    credStatus = data.cred_status || {};
    qqBotStatus = data.qq_bot_status || [];
    envStatus = data.env_status || {};
    $("btnRestart").hidden = !data.can_restart;
    $("btnPollNow").hidden = !data.can_poll;
    $("btnTestPush").hidden = !data.can_test_push;
    canCaptureOpenid = !!data.can_test_push;
    baseline = JSON.stringify(latest);
    if (draft.secretReentryRequired) {
      clearPendingBotSecrets();
      pendingSecretsReentryRequired = true;
    } else {
      restorePendingBotSecretPayload(draft.secrets);
    }
    renderAll();
    if (draft.rawJsonWasUnapplied) {
      $("rawJson").value = draft.rawJson;
      updateRawJsonSyncStatus();
    } else {
      refreshRawJson();
    }
    flushDirtyStateNow();
    setConfigReloadButtonMode(false);
    updateConfigSaveAvailability();
    renderConfigConflictStatus(merged.conflicts.length > 0,
      (merged.conflicts.length
        ? "双方都修改的 " + merged.conflicts.length + " 项设置保留了本页值；服务器的其它改动已合并。"
        : "服务器与本页修改了不同设置，已合并双方草稿。")
      + "保存前会再次显示不含文本值和凭证的差异预览。草稿只保存在当前页面内存中。"
      + (pendingSecretsReentryRequired ? "凭证旧操作已清除，请在对应窗口重新输入。" : ""));
    msg(merged.conflicts.length ? "最新版已载入；同项冲突保留本页值，请检查预览后保存。" : "最新版已载入；本页草稿已合并，请检查预览后保存。", merged.conflicts.length ? "" : "ok");
    return true;
  } catch (error) {
    configRevisionStale = true;
    setConfigReloadButtonMode(true);
    updateConfigSaveAvailability();
    renderConfigConflictStatus(false, "无法载入最新版；本页草稿仍保留。请稍后重试，刷新或关闭页面会清除草稿。" + (draft.secretReentryRequired ? "旧凭证操作已清除，需重新输入。" : ""));
    msg("无法载入最新版：" + error.message + "；页面草稿仍保留。", "err");
    return false;
  }
}

async function handleConfigRevisionFailure(error, operation) {
  const code = error?.data?.error;
  if (code !== "revision_conflict" && code !== "expected_revision_required") return false;
  if (typeof error?.data?.revision === "string") secretRevision = error.data.revision;
  const draft = captureConfigConflictDraft();
  draft.secretReentryRequired = draft.secretReentryRequired || hasPendingBotSecrets();
  if (draft.secretReentryRequired) {
    draft.secrets = { secret_updates: {}, secret_removes: [], secret_renames: [] };
    clearPendingBotSecrets();
    pendingSecretsReentryRequired = true;
  }
  configConflictDraft = draft;
  configRevisionStale = true;
  setConfigReloadButtonMode(true);
  updateConfigSaveAvailability();
  const message = "服务器配置或凭证在本页载入后发生变化；“" + operation + "”未提交。普通配置草稿仍留在本页内存中。\n\n"
    + (draft.secretReentryRequired ? "旧凭证操作已清除，需重新输入。\n" : "")
    + "可以载入最新版并合并双方改动；同一项都改过时保留本页值。也可以继续编辑后再合并。刷新或关闭页面会清除草稿。";
  renderConfigConflictStatus(false, message.replace(/\n/g, " "));
  const merge = await uiConfirm(message, {
    title: code === "revision_conflict" ? "配置已在其他地方更新" : "暂时无法确认配置状态",
    yesText: "载入最新版并合并",
    noText: "保留草稿继续编辑",
  });
  if (merge) await reloadLatestAndMergeConflictDraft();
  return true;
}

function safeHistoryPreview(preview) {
  const lines = ["与当前已保存配置相比的差异："];
  const groups = Array.isArray(preview?.groups) ? preview.groups : [];
  if (!groups.length) lines.push("没有可列出的字段差异。");
  for (const group of groups) {
    const root = typeof group?.label === "string" ? group.label : "";
    lines.push("", CONFIG_REVIEW_LABELS[root] || root || "其他配置", "：");
    for (const item of Array.isArray(group?.changes) ? group.changes : []) {
      const path = typeof item?.path === "string" ? item.path.split(".").filter(Boolean) : [];
      const action = item?.kind === "added" ? "新增" : item?.kind === "removed" ? "移除" : "修改";
      lines.push("  · " + action + " · " + configReviewLabel(path));
    }
  }
  lines.push("", "预览只显示设置范围，不含文本值、网址或凭证内容；恢复操作使用服务端保存的历史快照。");
  return lines.join("\n");
}

async function loadConfig() {
  clearConfigSaveOutcome();
  configRevisionStale = true;
  updateConfigSaveAvailability();
  msg("加载中…", "");
  try {
    const data = await api("/api/config", { cache: "no-store" });
    config = data.config;
    window.config = data.config;
    configRevision = typeof data.revision === "string" && data.revision.trim() ? data.revision : null;
    secretRevision = configRevision;
    configRevisionStale = !configRevision;
    configConflictDraft = null;
    setConfigReloadButtonMode(false);
    clearPendingBotSecrets();
    pendingSecretsReentryRequired = false;
    credStatus = data.cred_status || {};
    qqBotStatus = data.qq_bot_status || [];
    envStatus = data.env_status || {};
    $("btnRestart").hidden = !data.can_restart;
    $("btnPollNow").hidden = !data.can_poll;
    $("btnTestPush").hidden = !data.can_test_push;
    canCaptureOpenid = !!data.can_test_push;
    renderAll();
    collectGeneral();
    collectChannels();
    collectSocial();
    refreshRawJson();
    baseline = JSON.stringify(config);
    setDirty(false);
    loadPushTargets();
    loadSubscriptions();
    const configLabel = (typeof data.config_path === "string" && data.config_path.trim())
      ? data.config_path.trim() : "config.json";
    msg(configRevisionStale ? "已载入 " + configLabel + "，暂时无法确认保存状态；请重新载入。" : "已载入 " + configLabel, configRevisionStale ? "err" : "ok");
    return true;
  } catch (e) {
    msg("载入失败：" + e.message, "err");
    updateConfigSaveAvailability();
    return false;
  }
}

async function saveConfig() {
  if (configSaveInFlight) return;
  flushDirtyStateNow();
  if (!configRevision || configRevisionStale) { msg("配置版本尚未确认，草稿仍保留；请载入最新版并合并后再保存。", "err"); return; }
  if (!dirty) { msg("当前没有未保存修改。", ""); return; }
  configSaveInFlight = true;
  updateConfigSaveAvailability();
  const lockedControls = [$("btnSave"), $("btnReloadFile"), $("btnRestart"), $("rawJson")].filter(Boolean);
  const previousDisabled = lockedControls.map((control) => control.disabled);
  lockedControls.forEach((control) => { control.disabled = true; });
  try {
    collectGeneral();
    collectChannels();
    collectSocial();
    const errors = validateAdminConfig();
    if (errors.length > 0) {
      msg("保存失败，请修正以下配置：\n" + errors.join("\n"), "err");
      focusAdminValidationError();
      return;
    }
    if (document.getElementById("tab-advanced").classList.contains("active")) {
      let rawParsed = null;
      try { rawParsed = JSON.stringify(JSON.parse($("rawJson").value)); } catch (e) {}
      if (rawParsed !== JSON.stringify(config) && !(await uiConfirm("高级页的 JSON 有未「应用到表单」的修改，保存将忽略这些修改。继续？"))) return;
    }
    const submittedConfig = cloneConfigValue(config);
    const submittedJson = JSON.stringify(submittedConfig);
    const submittedBotSecrets = pendingBotSecretPayload();
    const hasSubmittedBotSecrets = submittedBotSecrets.secret_renames.length > 0
      || submittedBotSecrets.secret_removes.length > 0 || Object.keys(submittedBotSecrets.secret_updates).length > 0;
    const before = JSON.parse(baseline || "{}");
    const preview = buildConfigReviewText(before, submittedConfig, submittedBotSecrets);
    if (!(await uiConfirm(preview, { title: "保存前检查", yesText: "确认保存", noText: "返回继续编辑" }))) return;
    const submittedRevision = configRevision;
    const body = hasSubmittedBotSecrets
      ? { config: submittedConfig, ...submittedBotSecrets, expected_revision: submittedRevision }
      : { ...submittedConfig, expected_revision: submittedRevision };
    msg("保存中…", "");
    const data = await api(hasSubmittedBotSecrets ? "/api/config/commit" : "/api/config", {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!data.ok) {
      if (await handleConfigRevisionFailure({ data }, "保存")) return;
      msg("❌ 校验失败：\n" + (data.errors || [data.message || "保存失败"]).join("\n"), "err");
      return;
    }
    credStatus = data.cred_status || credStatus;
    if (data.qq_bot_status) qqBotStatus = data.qq_bot_status;
    if (data.env_status) envStatus = data.env_status;
    if (hasSubmittedBotSecrets) {
      clearSubmittedBotSecrets(submittedBotSecrets);
      pendingSecretsReentryRequired = false;
    }
    baseline = submittedJson;
    if (typeof data.revision === "string" && data.revision) configRevision = data.revision;
    secretRevision = configRevision;
    configRevisionStale = !configRevision;
    renderAccounts(); renderMembers(); renderChannels(); renderSocial(); refreshRawJson();
    flushDirtyStateNow();
    renderConfigSaveOutcome(data, "配置保存");
    if (dirty) {
      msg("已保存本次提交；新修改尚未保存。运行状态见下方。", "");
    } else {
      msg(data.reload?.config === "loaded" ? "已保存；配置已加载，进程内组件状态见下方。"
        : data.reload?.config === "failed" ? "已保存，但配置未加载；请查看主程序日志。" : "已保存；配置和运行状态见下方。",
      data.reload?.config === "loaded" ? "ok" : "err");
    }
  } catch (e) {
    if (await handleConfigRevisionFailure(e, "保存")) return;
    msg("保存失败：" + e.message, "err");
  } finally {
    configSaveInFlight = false;
    lockedControls.forEach((control, index) => { control.disabled = previousDisabled[index]; });
    updateConfigSaveAvailability();
    updateConfigRetryButton();
  }
}

// ── Tab 切换与 URL 路由（统一承载于顶栏 Header 中间） ────────
let selfAdminHashUpdate = false;

function switchAdminTab(targetTab, updateHash = true) {
  if (!targetTab) return;
  flushDirtyStateNow();
  const btn = document.querySelector(`.header-nav .nav-tab[data-tab="${targetTab}"], nav.tabs button[data-tab="${targetTab}"]`);
  if (!btn) return;

  document.querySelectorAll(".monitor-settings-dialog[open]").forEach((dialog) => dialog.close());

  if (targetTab === "advanced") {
    collectGeneral();
    collectChannels(); 
    collectSocial();
    refreshRawJson(); 
    refreshHistory(); 
    startLogPolling();
  } else {
    stopLogPolling();
  }

  if (targetTab === "users") {
    refreshUsers();
  }
  
  if (targetTab === "status") {
    startStatusPolling();
  } else {
    stopStatusPolling();
  }
  if (targetTab === "social") {
    startInstagramMonitorPolling();
  } else {
    stopInstagramMonitorPolling();
  }
  
  document.querySelectorAll(".header-nav .nav-tab, nav.tabs button").forEach((b) => b.classList.toggle("active", b === btn));
  document.querySelectorAll("section.tab").forEach((s) => s.classList.toggle("active", s.id === "tab-" + targetTab));
  window.syncArchiveTaskPolling?.(targetTab === "tasks");

  // 保存条仅在存在未保存修改或提示消息时通过 .show 展示；
  // users 页包含可保存的「游客免登录」开关，不再按标签页强行 display:none。
  const savebarEl = document.querySelector("footer.savebar");
  if (savebarEl) {
    savebarEl.style.display = "";
    if (!dirty && !window.saveMsgTimer) {
      savebarEl.classList.remove("show");
    }
  }

  // L-01: 每页标题增加栏目名区分
  const tabTitles = {
    status: "运行状态",
    monitors: "账号与成员",
    channels: "推送通道",
    social: "动态监控",
    system: "系统设置",
    users: "用户权限",
    tasks: "后台任务",
    advanced: "高级配置",
  };
  const subTitle = tabTitles[targetTab] || "管理控制台";
  document.title = (typeof hasUnsavedChanges !== "undefined" && hasUnsavedChanges ? "● " : "") + `${subTitle} · 坂道监控`;


  if (updateHash) {
    selfAdminHashUpdate = true;
    location.hash = targetTab === "status" ? "" : "tab=" + targetTab;
    setTimeout(() => { selfAdminHashUpdate = false; }, 0);
  }
}

document.querySelectorAll(".header-nav .nav-tab, nav.tabs button").forEach((btn) => {
  btn.addEventListener("click", () => {
    switchAdminTab(btn.dataset.tab, true);
  });
});

function formatDateTime(val) {
  if (!val) return "—";
  let d;
  if (typeof val === "number") {
    d = new Date(val > 1e11 ? val : val * 1000);
  } else {
    d = new Date(val);
  }
  if (isNaN(d.getTime())) return String(val);
  const pad = (n) => String(n).padStart(2, "0");
  const y = d.getFullYear();
  const m = pad(d.getMonth() + 1);
  const day = pad(d.getDate());
  const h = pad(d.getHours());
  const min = pad(d.getMinutes());
  const s = pad(d.getSeconds());
  return `${y}-${m}-${day} ${h}:${min}:${s}`;
}

function handleAdminRoute() {
  const rawHash = (location.hash || "").replace(/^#/, "");
  if (!rawHash) {
    switchAdminTab("status", false);
    return;
  }
  const p = new URLSearchParams(rawHash);
  const tabFromQuery = new URLSearchParams(location.search).get("tab");
  const tab = p.get("tab") || rawHash.replace(/^tab=/, "") || tabFromQuery;
  const validTabs = ["status", "monitors", "channels", "social", "system", "users", "tasks", "advanced"];
  if (validTabs.includes(tab)) {
    switchAdminTab(tab, false);
    return;
  }
  // 未知管理端 Tab 路由，跳转至 404
  location.replace("/404?from=" + encodeURIComponent(location.pathname + location.search + location.hash));
}

window.addEventListener("hashchange", () => {
  if (selfAdminHashUpdate) return;
  handleAdminRoute();
});

