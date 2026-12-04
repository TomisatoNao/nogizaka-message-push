<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { KeyRound, Sparkles, ShieldCheck, Plus, Trash2, CheckCircle2, Users, Pencil, Eye, EyeOff, RefreshCw, X } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

function formatHealthLabel(raw?: string): { text: string; cls: string } {
  const s = (raw || "").toLowerCase();
  if (s === "normal" || s === "ok" || s === "valid") return { text: "✓ 正常", cls: "text-emerald-500 border-emerald-500/30" };
  if (s === "expiring" || s === "refreshing") return { text: "即将自动续期", cls: "text-amber-500 border-amber-500/30" };
  if (s === "expired" || s === "error" || s === "invalid") return { text: "已失效", cls: "text-rose-500 border-rose-500/30" };
  if (s === "configured") return { text: "已配置", cls: "text-[var(--skin-muted)] border-[var(--skin-border)]" };
  return { text: "待检测", cls: "text-[var(--skin-muted)] border-[var(--skin-border)]" };
}

function formatTokenRemaining(sec?: number | null): string {
  if (sec === null || sec === undefined || Number.isNaN(sec)) return "";
  if (sec <= 0) return "已过期";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m ${s}s`;
}

interface AccountEntry {
  name: string;
  group: string;
  auth: "web" | "mobile";
  tokenEnv: string;
  cookieEnv: string;
  refreshTokenEnv: string;
  healthText: string;
  healthCls: string;
  remainingText: string;
}

const accountEntries = computed<AccountEntry[]>(() => {
  const raw = store.config?.accounts;
  if (!raw || typeof raw !== "object") return [];
  return Object.entries(raw as Record<string, Record<string, unknown>>).map(([name, info]) => {
    const tokenHealth = store.statusSnapshot?.tokens?.[name];
    const credInfo = store.credStatus?.[name] as Record<string, unknown> | undefined;
    const statusRaw = tokenHealth?.status || (credInfo?.ok ? "configured" : "unknown");
    const badge = formatHealthLabel(statusRaw);
    const auth: "web" | "mobile" = String(info?.auth || "web") === "mobile" ? "mobile" : "web";
    const expected = Array.isArray(credInfo?.expected) ? (credInfo?.expected as string[]) : [];
    const upper = name.toUpperCase();
    const tokenEnv = String(info?.token_env || (auth === "web" ? expected[0] : "") || `${upper}_TOKEN`);
    const cookieEnv = String(info?.cookie_env || (auth === "web" ? expected[1] : "") || `${upper}_COOKIE`);
    const refreshTokenEnv = String(info?.refresh_token_env || (auth === "mobile" ? expected[0] : "") || `${upper}_REFRESH_TOKEN`);
    return {
      name,
      group: String(info?.group || info?.type || "nogizaka46"),
      auth,
      tokenEnv,
      cookieEnv,
      refreshTokenEnv,
      healthText: badge.text,
      healthCls: badge.cls,
      remainingText: formatTokenRemaining(tokenHealth?.remaining),
    };
  });
});

// Add / Rename / Delete / Verify account
const newAccName = ref("");
const newAccGroup = ref<"nogizaka46" | "sakurazaka46" | "hinatazaka46" | "yodel">("nogizaka46");
const newAccAuth = ref<"web" | "mobile">("web");
const verifyMsg = ref<Record<string, string>>({});
const verifyingAcc = ref<string | null>(null);

// In-place Credential Renewal Modal (V1 parity: JWT + Cookie or Refresh Token + Smart Parse)
const credModalAcc = ref<AccountEntry | null>(null);
const credTokenVal = ref("");
const credCookieVal = ref("");
const credRefreshVal = ref("");
const credShowToken = ref(false);
const credShowCookie = ref(false);
const credShowRefresh = ref(false);
const credSmartRaw = ref("");
const credSmartOpen = ref(false);
const credSmartMsg = ref("");
const credSmartBusy = ref(false);
const credSaveMsg = ref("");
const credSaveBusy = ref(false);

function openCredModal(acc: AccountEntry) {
  credModalAcc.value = acc;
  credTokenVal.value = "";
  credCookieVal.value = "";
  credRefreshVal.value = "";
  credShowToken.value = false;
  credShowCookie.value = false;
  credShowRefresh.value = false;
  credSmartRaw.value = "";
  credSmartOpen.value = false;
  credSmartMsg.value = "";
  credSaveMsg.value = "";
}

function closeCredModal() {
  if (credSaveBusy.value) return;
  credModalAcc.value = null;
}

function cleanPastedToken(val: string, stripBearer = false): string {
  let v = val.replace(/[\r\n]+/g, " ");
  if (stripBearer) v = v.replace(/^\s*Bearer\s+/i, "");
  return v;
}

async function runModalSmartParse() {
  const acc = credModalAcc.value;
  const raw = credSmartRaw.value.trim();
  if (!acc || !raw) {
    credSmartMsg.value = "请先粘贴抓包 cURL 或 HTTP Header 文本";
    return;
  }
  credSmartBusy.value = true;
  credSmartMsg.value = "正在深度解析凭证与会话...";
  let tokenVal = "";
  let cookieVal = "";
  let rtVal = "";
  const details: string[] = [];

  try {
    const res = await apiRequest<{
      ok: boolean;
      token?: string;
      cookie?: string;
      refresh_token?: string;
      extracted?: string[];
      parsed?: Record<string, string>;
    }>("/api/accounts/smart_parse", {
      method: "POST",
      body: { raw, account: acc.name },
    });
    if (res.token || res.parsed?.token) tokenVal = res.token || res.parsed?.token || "";
    if (res.cookie || res.parsed?.cookie) cookieVal = res.cookie || res.parsed?.cookie || "";
    if (res.refresh_token || res.parsed?.refresh_token) rtVal = res.refresh_token || res.parsed?.refresh_token || "";
    if (Array.isArray(res.extracted)) details.push(...res.extracted);
  } catch {
    // Fallback to local regex parsing just like V1
  }

  const cleaned = raw
    .replace(/\^\\\^"/g, '"')
    .replace(/\\\^"/g, '"')
    .replace(/\^\^/g, "^")
    .replace(/\^"/g, '"')
    .replace(/\^\{/g, "{")
    .replace(/\^\}/g, "}")
    .replace(/\^&/g, "&")
    .replace(/\^\|/g, "|")
    .replace(/\^\$/g, "$");

  if (!tokenVal) {
    const m =
      cleaned.match(/(?:authorization|bearer)\s*[:=]?\s*(?:bearer\s+)?([a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_+/=-]+)/i) ||
      cleaned.match(/['"]?(?:authorization|auth|access_token)['"]?\s*:\s*['"](?:bearer\s+)?([a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_+/=-]+)['"]/i);
    if (m?.[1]) {
      tokenVal = m[1].trim();
      details.push("JWT Token");
    }
  }
  if (!cookieVal) {
    const m =
      cleaned.match(/(?:-b|--cookie)\s+['"]([^'"]+)['"]/i) ||
      cleaned.match(/(?:-H|--header)\s+['"]cookie:\s*([^'"]+)['"]/i) ||
      cleaned.match(/^cookie:\s*(.+)$/im) ||
      cleaned.match(/['"]cookie['"]\s*:\s*['"]([^'"]+)['"]/i) ||
      cleaned.match(/set-cookie:\s*([^;\r\n]+)/i);
    if (m?.[1]) {
      cookieVal = m[1].trim();
      details.push("Cookie");
    }
  }
  if (!rtVal) {
    const m = cleaned.match(/['"]?refresh_token['"]?\s*[:=]\s*['"]([a-f0-9-]{32,36})['"]/i);
    if (m?.[1]) {
      rtVal = m[1].trim();
      details.push("Refresh Token");
    }
  }

  let filled = 0;
  if (acc.auth === "mobile") {
    if (rtVal) {
      credRefreshVal.value = rtVal;
      filled++;
    }
  } else {
    if (tokenVal) {
      credTokenVal.value = tokenVal;
      filled++;
    }
    if (cookieVal) {
      credCookieVal.value = cookieVal;
      filled++;
    }
  }

  credSmartBusy.value = false;
  if (filled > 0) {
    const suffix = details.length ? `（${Array.from(new Set(details)).join("、")}）` : "";
    credSmartMsg.value = `✓ 已自动提取并填充 ${filled} 项凭证${suffix}`;
  } else {
    credSmartMsg.value = "未识别出有效 Token 或 Cookie，请检查粘贴内容或手动填写下方字段";
  }
}

async function submitCredModal(autoVerify = true) {
  const acc = credModalAcc.value;
  if (!acc) return;
  const values: Record<string, string> = {};
  if (acc.auth === "mobile") {
    const rt = cleanPastedToken(credRefreshVal.value).trim();
    if (rt) values[acc.refreshTokenEnv] = rt;
  } else {
    const tok = cleanPastedToken(credTokenVal.value, true).trim();
    const ck = cleanPastedToken(credCookieVal.value).trim();
    if (tok) values[acc.tokenEnv] = tok;
    if (ck) values[acc.cookieEnv] = ck;
  }
  if (!Object.keys(values).length) {
    credSaveMsg.value = "请至少填写一项新凭证再提交";
    return;
  }
  credSaveBusy.value = true;
  credSaveMsg.value = "正在安全写入 .env 并热重载...";
  try {
    const res = await apiRequest<{ ok: boolean; revision?: string; updated?: string[] }>("/api/secrets", {
      method: "POST",
      body: {
        values,
        account: acc.name,
        expected_revision: store.revision || undefined,
      },
    });
    if (res.revision) store.revision = res.revision;
    credTokenVal.value = "";
    credCookieVal.value = "";
    credRefreshVal.value = "";
    store.showToast(`已写入 ${acc.name} 凭证（${(res.updated ?? Object.keys(values)).join(", ")}）`);
    if (autoVerify) {
      credSaveMsg.value = "凭证已写入，正在自动握手验证...";
      await verifyAccount(acc.name);
      await store.loadOverview();
    }
    credModalAcc.value = null;
  } catch (err) {
    credSaveMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    credSaveBusy.value = false;
  }
}

// Styled Rename Account Modal
const renameOldId = ref<string | null>(null);
const renameNewId = ref("");
const renameBusy = ref(false);
const renameErr = ref("");

function openRenameModal(oldId: string) {
  renameOldId.value = oldId;
  renameNewId.value = oldId;
  renameErr.value = "";
}

async function confirmRenameAccount() {
  const oldId = renameOldId.value;
  const newId = renameNewId.value.trim();
  if (!oldId || !newId || newId === oldId) {
    renameOldId.value = null;
    return;
  }
  renameBusy.value = true;
  renameErr.value = "";
  try {
    await apiRequest("/api/accounts/rename", {
      method: "POST",
      body: { old_id: oldId, new_id: newId },
    });
    if (store.config?.accounts && typeof store.config.accounts === "object") {
      const accs = store.config.accounts as Record<string, unknown>;
      if (accs[oldId]) {
        accs[newId] = accs[oldId];
        delete accs[oldId];
      }
    }
    store.showToast(`账号已重命名：${oldId} → ${newId}`);
    renameOldId.value = null;
  } catch (err) {
    renameErr.value = err instanceof Error ? err.message : String(err);
  } finally {
    renameBusy.value = false;
  }
}

// Styled Confirm Modal (for Delete Account / Clear IG Cookie)
const confirmDialog = ref<{
  title: string;
  message: string;
  confirmLabel: string;
  danger?: boolean;
  onConfirm: () => void | Promise<void>;
} | null>(null);

function requestDeleteAccount(name: string) {
  if (!store.config?.accounts || typeof store.config.accounts !== "object") return;
  confirmDialog.value = {
    title: "确认删除账号",
    message: `确认从配置草稿中移除账号「${name}」吗？移除后需点击底部「保存并热重载」才会生效。`,
    confirmLabel: "确认移除",
    danger: true,
    onConfirm: () => {
      if (store.config?.accounts && typeof store.config.accounts === "object") {
        delete (store.config.accounts as Record<string, unknown>)[name];
        store.showToast(`已移除账号 ${name}（点击底部保存生效）`);
      }
      confirmDialog.value = null;
    },
  };
}

// Monitor members CRUD
const availableMembers = ref<Array<{ id?: number | string; name: string; group: string; account?: string }>>([]);
const memberFilter = ref("");
const selectedMonitorAccount = ref("");
const monitorList = computed(() =>
  Array.isArray(store.config?.monitor) ? (store.config.monitor as Array<Record<string, unknown> | string>) : [],
);

// Write-only secret writer (for generic env keys like GEMINI_API_KEY)
const secretKey = ref("");
const secretVal = ref("");
const secretMsg = ref("");
const secretBusy = ref(false);

// IG session status & management
const igStatus = ref<string>("未检测");
const igCookieInput = ref("");
const igBusy = ref(false);

function addAccount() {
  const id = newAccName.value.trim();
  if (!id || !store.config) return;
  if (!store.config.accounts || typeof store.config.accounts !== "object") {
    store.config.accounts = {};
  }
  const accs = store.config.accounts as Record<string, Record<string, unknown>>;
  if (accs[id]) {
    store.showToast("账号已存在");
    return;
  }
  accs[id] = { group: newAccGroup.value, auth: newAccAuth.value };
  newAccName.value = "";
  store.showToast(`已新增账号草稿 ${id}（点击底部保存生效）`);
}

async function verifyAccount(name: string) {
  verifyingAcc.value = name;
  verifyMsg.value[name] = "验证中...";
  try {
    const res = await apiRequest<{ ok: boolean; msg?: string }>("/api/accounts/verify", {
      method: "POST",
      body: { account: name },
    });
    verifyMsg.value[name] = res.msg || (res.ok ? "凭证有效" : "验证失败");
  } catch (err) {
    verifyMsg.value[name] = err instanceof Error ? err.message : String(err);
  } finally {
    verifyingAcc.value = null;
  }
}

// V1-Parity Add Monitor Member Modal (/api/members?account=...)
interface FetchedAccountMember {
  id: number | string;
  name: string;
  group: string;
  account: string;
  state?: string;
  is_subscribed: boolean;
  is_past_subscribed: boolean;
}
const memberPickerOpen = ref(false);
const pickerAccount = ref("");
const pickerLoading = ref(false);
const pickerErr = ref("");
const pickerSearch = ref("");
const pickerFilter = ref<"all" | "subscribed" | "past">("all");
const pickerMembers = ref<FetchedAccountMember[]>([]);

async function fetchAccountMembers(account: string) {
  if (!account) {
    pickerMembers.value = [];
    return;
  }
  pickerAccount.value = account;
  pickerLoading.value = true;
  pickerErr.value = "";
  try {
    const res = await apiRequest<{
      ok: boolean;
      members?: Array<Record<string, unknown>>;
      errors?: string[];
    }>(`/api/members?account=${encodeURIComponent(account)}`);
    const raw = Array.isArray(res.members) ? res.members : [];
    const accGroup = accountEntries.value.find((a) => a.name === account)?.group || "";
    pickerMembers.value = raw.map((m) => {
      const subObj = m.subscription as Record<string, unknown> | undefined;
      const subState = String(m.sub_state || subObj?.state || "").toLowerCase();
      const subEnd = String(m.sub_end || subObj?.end_at || "");
      let isSub = Boolean(m.is_subscribed) || subState === "active";
      if (!isSub && (subState === "cancelled" || subState === "canceled") && subEnd) {
        const d = new Date(subEnd);
        if (!Number.isNaN(d.getTime()) && Date.now() < d.getTime()) isSub = true;
      }
      const isPast = !isSub && (Boolean(m.is_past_subscribed) || subState === "expired" || Boolean(subState));
      return {
        id: (m.id ?? m.member_id ?? "") as number | string,
        name: String(m.name || m.member || "未知成员"),
        group: String(m.group || accGroup),
        account,
        state: String(m.state || ""),
        is_subscribed: isSub,
        is_past_subscribed: isPast,
      };
    });
  } catch (err) {
    pickerErr.value = err instanceof Error ? err.message : "拉取成员目录失败";
    pickerMembers.value = [];
  } finally {
    pickerLoading.value = false;
  }
}

function openMemberPicker() {
  memberPickerOpen.value = true;
  pickerSearch.value = "";
  pickerFilter.value = "all";
  const defaultAcc = pickerAccount.value || accountEntries.value[0]?.name || "";
  if (defaultAcc) {
    void fetchAccountMembers(defaultAcc);
  }
}

const filteredPickerMembers = computed(() => {
  const q = pickerSearch.value.trim().toLowerCase();
  return pickerMembers.value.filter((m) => {
    if (pickerFilter.value === "subscribed" && !m.is_subscribed) return false;
    if (pickerFilter.value === "past" && !m.is_past_subscribed) return false;
    if (q && !m.name.toLowerCase().includes(q) && !String(m.id).includes(q)) return false;
    return true;
  });
});

function isMemberMonitored(name: string, id?: number | string): boolean {
  const norm = name.replace(/\s+/g, "");
  return monitorList.value.some((item) => {
    if (typeof item === "string") return item.replace(/\s+/g, "") === norm;
    const itemName = String(item.name || item.member || "").replace(/\s+/g, "");
    const itemId = item.id ?? item.member_id ?? item.m_id;
    return itemName === norm || (id !== undefined && id !== "" && String(itemId ?? "") === String(id));
  });
}

function memberEntryAccount(item: Record<string, unknown> | string): string {
  return typeof item === "string" ? "默认" : String(item.account || item.account_id || "默认");
}

function memberSocialSummary(item: Record<string, unknown> | string): string {
  if (typeof item !== "object" || !item) return "未绑定";
  const soc = (item.social as Record<string, unknown>) ?? {};
  const parts: string[] = [];
  if (soc.x || soc.twitter) parts.push(`X:@${soc.x || soc.twitter}`);
  if (soc.instagram || soc.ig) parts.push(`IG:@${soc.instagram || soc.ig}`);
  if (soc.tiktok) parts.push(`TT:@${soc.tiktok}`);
  if (soc.live || soc.showroom) parts.push(`直播:${soc.live || soc.showroom}`);
  return parts.length ? parts.join(" · ") : "未绑定";
}

function memberSubBadge(item: Record<string, unknown> | string): { text: string; cls: string } {
  const name = memberEntryName(item);
  const normName = name.replace(/\s+/g, "");
  const acc = typeof item === "object" && item ? String(item.account || item.account_id || "").trim() : "";
  const mid = typeof item === "object" && item ? String(item.member_id ?? item.id ?? "").trim() : "";

  // 1. Exact V1 key lookup: account_id + member_id
  let hit: Record<string, unknown> | undefined;
  if (acc && mid) {
    hit = subscriptionsMap.value[`${acc}:${mid}`];
  }
  // 2. Fallback: match by account_id + normalized member_name first (avoids picking another account's expired record)
  if (!hit && acc) {
    hit = subscriptions.value.find((s) => {
      if (String(s.account_id || "").trim() !== acc) return false;
      if (mid && String(s.member_id ?? "").trim() === mid) return true;
      const sn = String(s.member_name || s.member || s.name || "");
      return Boolean(sn && (sn === name || sn.replace(/\s+/g, "") === normName));
    });
  }
  // 3. Final fallback: match by member_name, preferring active subscription over expired
  if (!hit) {
    const matches = subscriptions.value.filter((s) => {
      const sn = String(s.member_name || s.member || s.name || "");
      return Boolean(sn && (sn === name || sn.replace(/\s+/g, "") === normName));
    });
    hit = matches.find((s) => s.is_active === true || s.state === "active") ?? matches[0];
  }

  if (!hit) return { text: "未同步/未订阅", cls: "text-[var(--skin-muted)]" };

  const st = String(hit.state || hit.status || "").toLowerCase();
  const isCancelled = st === "cancelled" || st === "canceled";
  const isExpired = st === "expired";
  let endDt: Date | null = null;
  if (hit.end_at) {
    const d = new Date(String(hit.end_at));
    if (!Number.isNaN(d.getTime())) endDt = d;
  }
  const now = new Date();
  const isStillValid = Boolean(isCancelled && endDt && now < endDt);
  const isActive =
    hit.is_active !== undefined
      ? Boolean(hit.is_active)
      : st === "active" || st === "subscribed" || st === "valid" || isStillValid;

  if (isActive) {
    const endLabel = endDt ? ` · 至 ${endDt.getMonth() + 1}/${endDt.getDate()}` : "";
    if (isCancelled || hit.auto_renewing === false) {
      return { text: `✓ 已订阅(不续订)${endLabel}`, cls: "text-amber-500" };
    }
    return { text: `✓ 已订阅${endLabel}`, cls: "text-emerald-500" };
  }
  if (isExpired || (isCancelled && endDt && now >= endDt)) {
    return { text: "曾订阅 (离线)", cls: "text-amber-500" };
  }
  if (st === "closed") {
    return { text: "已毕业/关闭", cls: "text-[var(--skin-muted)]" };
  }
  return { text: st || "未订阅", cls: "text-[var(--skin-muted)]" };
}

function memberEntryName(item: Record<string, unknown> | string): string {
  return typeof item === "string" ? item : String(item.name || item.member || "未知成员");
}

function addMonitorMember(m: { id?: number | string; name: string; group: string; account?: string }) {
  if (!store.config) return;
  if (!Array.isArray(store.config.monitor)) store.config.monitor = [];
  const list = store.config.monitor as Array<Record<string, unknown> | string>;
  if (list.some((item) => memberEntryName(item) === m.name)) {
    store.showToast(`${m.name} 已在监控列表中`);
    return;
  }
  const entry: Record<string, unknown> = { name: m.name };
  if (m.id !== undefined) entry.id = m.id;
  const acc = selectedMonitorAccount.value || m.account || accountEntries.value[0]?.name;
  if (acc) entry.account = acc;
  list.push(entry);
  store.showToast(`已添加监控成员 ${m.name}`);
}

function removeMonitorMember(idx: number) {
  if (!Array.isArray(store.config?.monitor)) return;
  (store.config.monitor as unknown[]).splice(idx, 1);
}

const filteredCatalog = computed(() => {
  const q = memberFilter.value.trim().toLowerCase();
  if (!q) return availableMembers.value.slice(0, 30);
  return availableMembers.value.filter((m) => m.name.toLowerCase().includes(q) || m.group.toLowerCase().includes(q)).slice(0, 30);
});

async function writeSecret() {
  if (!secretKey.value.trim() || !secretVal.value.trim()) {
    secretMsg.value = "请填写环境变量名和凭证值";
    return;
  }
  secretBusy.value = true;
  secretMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; revision?: string; updated?: string[] }>("/api/secrets", {
      method: "POST",
      body: {
        values: { [secretKey.value.trim()]: secretVal.value.trim() },
        expected_revision: store.revision || undefined,
      },
    });
    if (res.revision) store.revision = res.revision;
    secretVal.value = "";
    secretMsg.value = `已安全写入 .env（${(res.updated ?? [secretKey.value]).join(", ")}）并热重载`;
  } catch (err) {
    secretMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    secretBusy.value = false;
  }
}

async function checkIgSession(deepCheck = false) {
  igBusy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; valid?: boolean; configured?: boolean; message?: string; status?: string }>(
      deepCheck ? "/api/social/ig_session/check" : "/api/social/ig_session",
      deepCheck ? { method: "POST", body: {} } : undefined,
    );
    igStatus.value = res.message || res.status || (res.valid || res.configured ? "已配置/有效" : "未配置");
  } catch {
    igStatus.value = "状态不可用";
  } finally {
    igBusy.value = false;
  }
}

async function saveIgCookie() {
  if (!igCookieInput.value.trim()) return;
  igBusy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; revision?: string; message?: string }>("/api/social/ig_session", {
      method: "POST",
      body: {
        cookies: igCookieInput.value.trim(),
        expected_revision: store.revision || undefined,
      },
    });
    if (res.revision) store.revision = res.revision;
    igCookieInput.value = "";
    igStatus.value = res.message || "Instagram Cookie 已保存";
  } catch (err) {
    igStatus.value = err instanceof Error ? err.message : String(err);
  } finally {
    igBusy.value = false;
  }
}

function requestClearIgCookie() {
  confirmDialog.value = {
    title: "清空 Instagram Cookie",
    message: "确认清除已保存的 Instagram Cookie 吗？清空后将暂停 Feed 定时发现与 Story 抓取。",
    confirmLabel: "确认清空",
    danger: true,
    onConfirm: async () => {
      confirmDialog.value = null;
      igBusy.value = true;
      try {
        const res = await apiRequest<{ ok: boolean; revision?: string; message?: string }>("/api/social/ig_session/clear", {
          method: "POST",
          body: { expected_revision: store.revision || undefined },
        });
        if (res.revision) store.revision = res.revision;
        igStatus.value = res.message || "已清除";
        store.showToast("Instagram Cookie 已清除");
      } catch (err) {
        igStatus.value = err instanceof Error ? err.message : String(err);
      } finally {
        igBusy.value = false;
      }
    },
  };
}

// Member Social Binding Editor (Phase R2: monitor[i].social)
const editingSocialIdx = ref<number | null>(null);
const socialDraft = ref({ x: "", instagram: "", tiktok: "", live: "" });

function openMemberSocial(idx: number) {
  const item = monitorList.value[idx];
  if (!item || typeof item === "string") return;
  const soc = (item.social as Record<string, unknown>) ?? {};
  socialDraft.value = {
    x: String(soc.x || ""),
    instagram: String(soc.instagram || ""),
    tiktok: String(soc.tiktok || ""),
    live: String(soc.live || ""),
  };
  editingSocialIdx.value = idx;
}

function saveMemberSocial() {
  if (editingSocialIdx.value === null || !Array.isArray(store.config?.monitor)) return;
  const item = store.config.monitor[editingSocialIdx.value];
  if (!item || typeof item !== "object") return;
  const nextSocial: Record<string, string> = {};
  if (socialDraft.value.x.trim()) nextSocial.x = socialDraft.value.x.trim();
  if (socialDraft.value.instagram.trim()) nextSocial.instagram = socialDraft.value.instagram.trim();
  if (socialDraft.value.tiktok.trim()) nextSocial.tiktok = socialDraft.value.tiktok.trim();
  if (socialDraft.value.live.trim()) nextSocial.live = socialDraft.value.live.trim();
  (item as Record<string, unknown>).social = nextSocial;
  editingSocialIdx.value = null;
  store.showToast("成员社媒绑定已更新到草稿（点击底部保存生效）");
}

// Social Subscriptions Sync (Phase R2: /api/subscriptions & /sync)
const subscriptions = ref<Array<Record<string, unknown>>>([]);
const subscriptionsMap = ref<Record<string, Record<string, unknown>>>({});
const subSyncBusy = ref(false);
const subSyncMsg = ref("");

function applySubscriptionsPayload(
  raw: Array<Record<string, unknown>> | Record<string, Record<string, unknown>> | undefined,
) {
  if (Array.isArray(raw)) {
    subscriptions.value = raw;
    const map: Record<string, Record<string, unknown>> = {};
    for (const s of raw) {
      if (s.account_id && s.member_id != null) map[`${s.account_id}:${s.member_id}`] = s;
    }
    subscriptionsMap.value = map;
  } else if (raw && typeof raw === "object") {
    subscriptionsMap.value = raw;
    subscriptions.value = Object.values(raw);
  }
}

async function loadSubscriptions() {
  try {
    const res = await apiRequest<{
      ok: boolean;
      subscriptions?: Array<Record<string, unknown>> | Record<string, Record<string, unknown>>;
    }>("/api/subscriptions");
    if (res.subscriptions) {
      applySubscriptionsPayload(res.subscriptions);
    }
  } catch {
    // Keep last known subscription snapshot instead of wiping badges to "未订阅" on transient failure.
  }
}

async function syncSubscriptions() {
  subSyncBusy.value = true;
  subSyncMsg.value = "";
  try {
    const res = await apiRequest<{
      ok: boolean;
      message?: string;
      subscriptions?: Array<Record<string, unknown>> | Record<string, Record<string, unknown>>;
    }>("/api/subscriptions/sync", { method: "POST", body: {} });
    if (res.subscriptions) {
      applySubscriptionsPayload(res.subscriptions);
    } else {
      await loadSubscriptions();
    }
    subSyncMsg.value = res.message || "订阅状态同步完成";
    store.showToast(subSyncMsg.value);
  } catch (err) {
    subSyncMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    subSyncBusy.value = false;
  }
}

onMounted(() => {
  checkIgSession(false);
  loadSubscriptions();
});
</script>

<template>
  <div class="space-y-6 text-xs">
    <!-- Account Pool CRUD -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <ShieldCheck class="w-4 h-4" />
          账号池管理（{{ accountEntries.length }}）
        </h3>
        <div class="flex flex-wrap items-center gap-1.5">
          <input
            v-model="newAccName"
            type="text"
            placeholder="新账号 ID（如 nogi_main）"
            class="w-36 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
          <select
            v-model="newAccGroup"
            class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option value="nogizaka46">乃木坂46 (nogizaka46)</option>
            <option value="sakurazaka46">櫻坂46 (sakurazaka46)</option>
            <option value="hinatazaka46">日向坂46 (hinatazaka46)</option>
            <option value="yodel">Yodel</option>
          </select>
          <select
            v-model="newAccAuth"
            class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option value="web">web</option>
            <option value="mobile">mobile</option>
          </select>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1 text-white"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            @click="addAccount"
          >
            <Plus class="w-3.5 h-3.5" />
            <span>新增</span>
          </button>
        </div>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        <div
          v-for="acc in accountEntries"
          :key="acc.name"
          class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="flex items-start justify-between gap-2">
            <div class="min-w-0">
              <div class="font-semibold truncate">{{ acc.name }}</div>
              <div class="font-mono text-[10px] text-[var(--skin-muted)] truncate">
                {{ acc.group }} · {{ acc.auth === "mobile" ? "mobile (Refresh Token)" : "web (JWT + Cookie)" }}
              </div>
            </div>
            <span class="text-[10px] px-1.5 py-0.5 border shrink-0" :class="acc.healthCls">
              {{ acc.healthText }}<span v-if="acc.remainingText" class="font-mono ml-1">({{ acc.remainingText }})</span>
            </span>
          </div>
          <div v-if="verifyMsg[acc.name]" class="text-[11px] font-mono text-[var(--skin-accent)]">
            {{ verifyMsg[acc.name] }}
          </div>
          <div class="flex flex-wrap items-center gap-1.5 pt-1">
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)]"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="verifyingAcc === acc.name"
              @click="verifyAccount(acc.name)"
            >
              <CheckCircle2 class="w-3 h-3" />
              <span>验证</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2 py-0.5 text-white"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              @click="openCredModal(acc)"
            >
              <KeyRound class="w-3 h-3" />
              <span>凭证 / 续期</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-0.5 px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="openRenameModal(acc.name)"
            >
              <Pencil class="w-3 h-3" />
              <span>改名</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-0.5 px-2 py-0.5 border border-rose-500/30 text-rose-500 bg-[var(--skin-surface)] hover:bg-rose-500/10"
              style="border-radius: var(--skin-radius-sm);"
              @click="requestDeleteAccount(acc.name)"
            >
              <Trash2 class="w-3 h-3" />
              <span>删除</span>
            </button>
          </div>
        </div>
        <div v-if="!accountEntries.length" class="text-[var(--skin-muted)] py-4">暂无已配置账号</div>
      </div>
    </div>

    <!-- Monitor Members CRUD -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap items-center gap-2">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Users class="w-4 h-4" />
            监控成员列表（{{ monitorList.length }}）
          </h3>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="subSyncBusy"
            @click="syncSubscriptions"
          >
            <RefreshCw class="w-3 h-3" :class="subSyncBusy ? 'animate-spin' : ''" />
            <span>{{ subSyncBusy ? "同步中..." : "同步订阅状态" }}</span>
          </button>
          <span v-if="subSyncMsg" class="font-mono text-[11px] text-[var(--skin-accent)]">{{ subSyncMsg }}</span>
        </div>
        <button
          type="button"
          class="inline-flex items-center gap-1 px-3 py-1 text-white font-medium"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
          @click="openMemberPicker"
        >
          <Plus class="w-3.5 h-3.5" />
          <span>添加监控成员</span>
        </button>
      </div>

      <div v-if="monitorList.length" class="space-y-2">
        <!-- Desktop Table -->
        <div class="hidden md:block overflow-x-auto">
          <table class="w-full text-left border-collapse">
            <thead>
              <tr class="border-b border-[var(--skin-border)] text-[11px] text-[var(--skin-muted)]">
                <th class="py-2 pr-3 font-normal">成员姓名</th>
                <th class="py-2 pr-3 font-normal">MESSAGE 账号</th>
                <th class="py-2 pr-3 font-normal">订阅状态</th>
                <th class="py-2 pr-3 font-normal">社媒账号绑定</th>
                <th class="py-2 font-normal text-right">操作</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[var(--skin-border)]">
              <tr v-for="(m, idx) in monitorList" :key="idx" class="hover:bg-[var(--skin-surface-2)]/60">
                <td class="py-2.5 pr-3 font-medium whitespace-nowrap">{{ memberEntryName(m) }}</td>
                <td class="py-2.5 pr-3 font-mono text-[11px] text-[var(--skin-muted)] whitespace-nowrap">{{ memberEntryAccount(m) }}</td>
                <td class="py-2.5 pr-3 text-[11px] whitespace-nowrap" :class="memberSubBadge(m).cls">{{ memberSubBadge(m).text }}</td>
                <td class="py-2.5 pr-3 text-[11px] text-[var(--skin-muted)] max-w-[260px] truncate">{{ memberSocialSummary(m) }}</td>
                <td class="py-2.5 text-right whitespace-nowrap space-x-2">
                  <button
                    v-if="typeof m === 'object'"
                    type="button"
                    class="text-[11px] text-[var(--skin-accent)] hover:underline"
                    @click="openMemberSocial(idx)"
                  >
                    社媒绑定
                  </button>
                  <button type="button" class="text-[11px] text-rose-500 hover:underline" @click="removeMonitorMember(idx)">
                    删除
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- Mobile Responsive Cards (<768px, zero horizontal overflow) -->
        <div class="md:hidden space-y-2">
          <div
            v-for="(m, idx) in monitorList"
            :key="'mob-' + idx"
            class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]/70 space-y-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="font-semibold text-xs truncate">{{ memberEntryName(m) }}</span>
              <span class="text-[11px] shrink-0" :class="memberSubBadge(m).cls">{{ memberSubBadge(m).text }}</span>
            </div>
            <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[var(--skin-muted)]">
              <span class="font-mono">{{ memberEntryAccount(m) }}</span>
              <span class="truncate">{{ memberSocialSummary(m) }}</span>
            </div>
            <div class="flex items-center justify-end gap-2 pt-1.5 border-t border-[var(--skin-border)]/70">
              <button
                v-if="typeof m === 'object'"
                type="button"
                class="px-2.5 py-1 text-[11px] border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-accent)]"
                style="border-radius: 6px;"
                @click="openMemberSocial(idx)"
              >
                社媒绑定
              </button>
              <button
                type="button"
                class="px-2.5 py-1 text-[11px] border border-rose-500/30 bg-rose-500/10 text-rose-500"
                style="border-radius: 6px;"
                @click="removeMonitorMember(idx)"
              >
                删除
              </button>
            </div>
          </div>
        </div>
      </div>
      <div v-else class="text-[var(--skin-muted)] py-3">暂无监控成员</div>

      <!-- Inline Member Social Binding Editor -->
      <div v-if="editingSocialIdx !== null" class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2" style="border-radius: var(--skin-radius-sm);">
        <div class="flex items-center justify-between font-medium">
          <span>编辑成员社媒账号绑定（{{ memberEntryName(monitorList[editingSocialIdx]) }}）</span>
          <button type="button" class="text-[var(--skin-muted)]" @click="editingSocialIdx = null">关闭</button>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
          <input v-model="socialDraft.x" type="text" placeholder="X / Twitter 用户名" class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono" />
          <input v-model="socialDraft.instagram" type="text" placeholder="Instagram 用户名" class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono" />
          <input v-model="socialDraft.tiktok" type="text" placeholder="TikTok 用户名" class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono" />
          <input v-model="socialDraft.live" type="text" placeholder="SHOWROOM / 直播房间" class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono" />
        </div>
        <button type="button" class="px-3 py-1 text-white" style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);" @click="saveMemberSocial">
          应用社媒绑定到草稿
        </button>
      </div>

      <div v-if="filteredCatalog.length" class="pt-2 border-t border-[var(--skin-border)] space-y-1.5">
        <div class="text-[11px] text-[var(--skin-muted)]">点击快速加入监控草稿：</div>
        <div class="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
          <button
            v-for="m in filteredCatalog"
            :key="`${m.group}-${m.name}`"
            type="button"
            class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="addMonitorMember(m)"
          >
            + {{ m.name }}
          </button>
        </div>
      </div>
    </div>

    <!-- Secondary Secrets: IG Session & Generic .env Writer -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Sparkles class="w-4 h-4" />
            Instagram 会话 Cookie
          </h3>
          <div class="flex items-center gap-1.5">
            <button
              type="button"
              class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="igBusy"
              @click="checkIgSession(true)"
            >
              深度检测
            </button>
            <button
              type="button"
              class="px-2 py-0.5 border border-rose-500/30 text-rose-500 hover:bg-rose-500/10 disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="igBusy"
              @click="requestClearIgCookie"
            >
              清除
            </button>
          </div>
        </div>
        <div class="text-[var(--skin-muted)]">
          当前状态：<strong class="text-[var(--skin-text)]">{{ igStatus }}</strong>
        </div>
        <div class="flex gap-2">
          <input
            v-model="igCookieInput"
            type="password"
            autocomplete="off"
            placeholder="粘贴新的 Instagram Cookie / sessionid..."
            class="flex-1 min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
          <button
            type="button"
            class="px-3 py-1.5 text-white shrink-0 disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="igBusy"
            @click="saveIgCookie"
          >
            写入 Cookie
          </button>
        </div>
      </div>

      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <KeyRound class="w-4 h-4" />
          其他环境变量写入（如 AI API Key）
        </h3>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <input
            v-model="secretKey"
            type="text"
            autocomplete="off"
            placeholder="环境变量名，如 GEMINI_API_KEY"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
          <input
            v-model="secretVal"
            type="password"
            autocomplete="off"
            placeholder="新凭证值（只上行不回显）"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
        </div>
        <div class="flex items-center justify-between gap-2">
          <span class="text-[11px] text-[var(--skin-muted)] truncate">{{ secretMsg || "账号凭证请直接点击上方账号卡「凭证 / 续期」" }}</span>
          <button
            type="button"
            class="px-3.5 py-1.5 text-white font-medium shrink-0 disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="secretBusy"
            @click="writeSecret"
          >
            {{ secretBusy ? "写入中..." : "安全写入" }}
          </button>
        </div>
      </div>
    </div>

    <!-- In-Place Credential Renewal Modal (V1 Parity: JWT + Cookie / Refresh Token + Smart Parse) -->
    <Teleport to="body">
      <div
        v-if="credModalAcc"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="closeCredModal"
      >
        <div
          class="w-full max-w-xl border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] flex items-center justify-between gap-3 bg-[var(--skin-surface-2)]">
            <div class="min-w-0">
              <div class="text-sm font-semibold flex items-center gap-1.5">
                <KeyRound class="w-4 h-4 text-[var(--skin-accent)]" />
                <span>更新账号凭证 · {{ credModalAcc.name }}</span>
              </div>
              <div class="text-[11px] text-[var(--skin-muted)] mt-0.5 font-mono">
                {{ credModalAcc.group }} · {{ credModalAcc.auth === "mobile" ? "mobile (Refresh Token)" : "web (JWT Token + Cookie)" }}
              </div>
            </div>
            <button
              type="button"
              class="p-1 text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
              :disabled="credSaveBusy"
              @click="closeCredModal"
            >
              <X class="w-4 h-4" />
            </button>
          </div>

          <div class="p-5 space-y-4 max-h-[75vh] overflow-y-auto">
            <!-- Collapsible Smart Parse Box (matches V1 secretSmartBox) -->
            <div class="border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
              <button
                type="button"
                class="w-full px-3.5 py-2.5 flex items-center justify-between text-left font-medium hover:text-[var(--skin-accent)]"
                @click="credSmartOpen = !credSmartOpen"
              >
                <span class="inline-flex items-center gap-1.5">
                  <Sparkles class="w-3.5 h-3.5 text-[var(--skin-accent)]" />
                  <span>抓包智能解析（粘贴 signin cURL / HTTP Header 自动提取）</span>
                </span>
                <span class="text-[11px] text-[var(--skin-muted)]">{{ credSmartOpen ? "收起 ▲" : "展开 ▼" }}</span>
              </button>
              <div v-if="credSmartOpen" class="px-3.5 pb-3.5 space-y-2 border-t border-[var(--skin-border)] pt-2.5">
                <textarea
                  v-model="credSmartRaw"
                  rows="3"
                  placeholder="粘贴浏览器 DevTools 复制的 cURL (bash/cmd) 或请求头，自动提取 JWT Token / Cookie / Refresh Token..."
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono text-[11px]"
                  style="border-radius: var(--skin-radius-sm);"
                ></textarea>
                <div class="flex items-center justify-between gap-2">
                  <span class="text-[11px] text-[var(--skin-muted)]">{{ credSmartMsg }}</span>
                  <button
                    type="button"
                    class="px-3 py-1 text-white shrink-0 disabled:opacity-50"
                    style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
                    :disabled="credSmartBusy"
                    @click="runModalSmartParse"
                  >
                    {{ credSmartBusy ? "解析中..." : "一键解析填入" }}
                  </button>
                </div>
              </div>
            </div>

            <!-- Mobile Auth Fields -->
            <template v-if="credModalAcc.auth === 'mobile'">
              <div class="space-y-1.5">
                <div class="flex items-center justify-between gap-2">
                  <label class="font-medium">Refresh Token <span class="text-rose-500">*</span></label>
                  <span class="font-mono text-[10px] px-1.5 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
                    .env · {{ credModalAcc.refreshTokenEnv }}
                  </span>
                </div>
                <div class="flex gap-1.5">
                  <input
                    v-model="credRefreshVal"
                    :type="credShowRefresh ? 'text' : 'password'"
                    autocomplete="off"
                    placeholder="粘贴新的 Refresh Token（UUID 格式）"
                    class="flex-1 min-w-0 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                  <button
                    type="button"
                    class="px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
                    style="border-radius: var(--skin-radius-sm);"
                    title="显示 / 隐藏"
                    @click="credShowRefresh = !credShowRefresh"
                  >
                    <EyeOff v-if="credShowRefresh" class="w-3.5 h-3.5" />
                    <Eye v-else class="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </template>

            <!-- Web Auth Fields (JWT + Cookie) -->
            <template v-else>
              <div class="space-y-1.5">
                <div class="flex items-center justify-between gap-2">
                  <label class="font-medium">Access Token (JWT) <span class="text-[var(--skin-muted)] font-normal">（自动去除 Bearer 前缀）</span></label>
                  <span class="font-mono text-[10px] px-1.5 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
                    .env · {{ credModalAcc.tokenEnv }}
                  </span>
                </div>
                <div class="flex gap-1.5">
                  <input
                    v-model="credTokenVal"
                    :type="credShowToken ? 'text' : 'password'"
                    autocomplete="off"
                    placeholder="eyJhbGciOi...（留空则保持原值不变）"
                    class="flex-1 min-w-0 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                  <button
                    type="button"
                    class="px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
                    style="border-radius: var(--skin-radius-sm);"
                    title="显示 / 隐藏"
                    @click="credShowToken = !credShowToken"
                  >
                    <EyeOff v-if="credShowToken" class="w-3.5 h-3.5" />
                    <Eye v-else class="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              <div class="space-y-1.5">
                <div class="flex items-center justify-between gap-2">
                  <label class="font-medium">Cookie <span class="text-[var(--skin-muted)] font-normal">（用于自动续期，强烈建议一并填写）</span></label>
                  <span class="font-mono text-[10px] px-1.5 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
                    .env · {{ credModalAcc.cookieEnv }}
                  </span>
                </div>
                <div class="flex gap-1.5">
                  <input
                    v-model="credCookieVal"
                    :type="credShowCookie ? 'text' : 'password'"
                    autocomplete="off"
                    placeholder="粘贴 session Cookie（留空则保持原值不变）"
                    class="flex-1 min-w-0 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                  <button
                    type="button"
                    class="px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
                    style="border-radius: var(--skin-radius-sm);"
                    title="显示 / 隐藏"
                    @click="credShowCookie = !credShowCookie"
                  >
                    <EyeOff v-if="credShowCookie" class="w-3.5 h-3.5" />
                    <Eye v-else class="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </template>

            <div class="text-[11px] text-[var(--skin-muted)] bg-[var(--skin-surface-2)] px-3 py-2 border border-[var(--skin-border)]" style="border-radius: var(--skin-radius-sm);">
              凭证只上行写入服务端 <code class="font-mono">.env</code> 并立即热重载，绝不明文回显；无需再点击底部保存栏。
            </div>
            <div v-if="credSaveMsg" class="font-mono text-[11px] text-[var(--skin-accent)]">{{ credSaveMsg }}</div>
          </div>

          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="credSaveBusy"
              @click="closeCredModal"
            >
              取消
            </button>
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="credSaveBusy"
              @click="submitCredModal(false)"
            >
              仅写入凭证
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="credSaveBusy"
              @click="submitCredModal(true)"
            >
              {{ credSaveBusy ? "提交中..." : "保存并自动握手" }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Styled Rename Account Modal -->
    <Teleport to="body">
      <div
        v-if="renameOldId"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="!renameBusy && (renameOldId = null)"
      >
        <div
          class="w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between">
            <span class="text-sm font-semibold">重命名账号 · {{ renameOldId }}</span>
            <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" :disabled="renameBusy" @click="renameOldId = null">
              <X class="w-4 h-4" />
            </button>
          </div>
          <div class="p-5 space-y-3">
            <label class="block text-[var(--skin-muted)]">新账号 ID（仅限小写字母、数字、下划线）：</label>
            <input
              v-model="renameNewId"
              type="text"
              class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @keyup.enter="confirmRenameAccount"
            />
            <div v-if="renameErr" class="text-rose-500 font-mono text-[11px]">{{ renameErr }}</div>
          </div>
          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="renameBusy"
              @click="renameOldId = null"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="renameBusy"
              @click="confirmRenameAccount"
            >
              {{ renameBusy ? "重命名中..." : "确认重命名" }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- V1-Parity Add Monitor Member Modal (by Account -> /api/members?account=...) -->
    <Teleport to="body">
      <div
        v-if="memberPickerOpen"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="memberPickerOpen = false"
      >
        <div
          class="w-full max-w-2xl max-h-[82vh] flex flex-col border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between">
            <div class="text-sm font-semibold flex items-center gap-1.5">
              <Users class="w-4 h-4 text-[var(--skin-accent)]" />
              <span>从账号目录添加监控成员</span>
            </div>
            <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" @click="memberPickerOpen = false">
              <X class="w-4 h-4" />
            </button>
          </div>

          <div class="p-4 border-b border-[var(--skin-border)] space-y-2.5">
            <div class="flex flex-wrap items-center gap-2">
              <select
                :value="pickerAccount"
                class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @change="fetchAccountMembers(($event.target as HTMLSelectElement).value)"
              >
                <option v-for="acc in accountEntries" :key="acc.name" :value="acc.name">
                  {{ acc.name }} ({{ acc.group }})
                </option>
              </select>
              <input
                v-model="pickerSearch"
                type="search"
                placeholder="搜索成员姓名或 ID..."
                class="flex-1 min-w-[140px] px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                style="border-radius: var(--skin-radius-sm);"
              />
              <div class="flex gap-1">
                <button
                  v-for="tab in ([['all','全部'],['subscribed','当前订阅'],['past','曾订阅']] as const)"
                  :key="tab[0]"
                  type="button"
                  class="px-2 py-1 border text-[11px]"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="pickerFilter === tab[0] ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]'"
                  @click="pickerFilter = tab[0]"
                >
                  {{ tab[1] }}
                </button>
              </div>
            </div>
            <div v-if="pickerErr" class="text-rose-500 font-mono text-[11px]">{{ pickerErr }}</div>
          </div>

          <div class="p-4 overflow-y-auto flex-1">
            <div v-if="pickerLoading" class="py-10 text-center text-[var(--skin-muted)]">正在拉取账号成员目录与订阅状态...</div>
            <div v-else-if="!filteredPickerMembers.length" class="py-10 text-center text-[var(--skin-muted)]">暂无匹配的成员</div>
            <div v-else class="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <div
                v-for="m in filteredPickerMembers"
                :key="`${m.account}-${m.id}-${m.name}`"
                class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
                style="border-radius: var(--skin-radius-sm);"
              >
                <div class="min-w-0">
                  <div class="font-medium truncate">{{ m.name }}</div>
                  <div class="text-[10px] font-mono text-[var(--skin-muted)]">
                    ID: {{ m.id }} ·
                    <span :class="m.is_subscribed ? 'text-emerald-500' : m.is_past_subscribed ? 'text-amber-500' : ''">
                      {{ m.is_subscribed ? "✓ 当前订阅" : m.is_past_subscribed ? "曾订阅(可离线归档)" : "未订阅" }}
                    </span>
                  </div>
                </div>
                <span v-if="isMemberMonitored(m.name, m.id)" class="text-[11px] text-emerald-500 shrink-0 font-medium">
                  ✓ 已监控
                </span>
                <button
                  v-else
                  type="button"
                  class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] shrink-0"
                  style="border-radius: var(--skin-radius-sm);"
                  @click="addMonitorMember({ id: m.id, name: m.name, group: m.group, account: m.account })"
                >
                  + 添加
                </button>
              </div>
            </div>
          </div>

          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between">
            <span class="text-[11px] text-[var(--skin-muted)]">添加后需点击底部「保存并热重载」生效</span>
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="memberPickerOpen = false"
            >
              完成
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Styled Confirm Modal (Delete Account / Clear IG Cookie) -->
    <Teleport to="body">
      <div
        v-if="confirmDialog"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="confirmDialog = null"
      >
        <div
          class="w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between">
            <span class="text-sm font-semibold">{{ confirmDialog.title }}</span>
            <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" @click="confirmDialog = null">
              <X class="w-4 h-4" />
            </button>
          </div>
          <div class="p-5 text-[var(--skin-text)] leading-relaxed">
            {{ confirmDialog.message }}
          </div>
          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="confirmDialog = null"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium"
              :style="{
                background: confirmDialog.danger ? '#dc2626' : 'var(--skin-accent)',
                borderRadius: 'var(--skin-radius-sm)',
              }"
              @click="confirmDialog.onConfirm()"
            >
              {{ confirmDialog.confirmLabel }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
