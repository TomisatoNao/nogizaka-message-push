<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { KeyRound, Sparkles, ShieldCheck, Plus, Trash2, CheckCircle2, Users, Pencil, Eye, EyeOff, RefreshCw, X, ChevronDown } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";
import { buildMonitorMemberEntry, isMonitorMemberPresent } from "@/core/utils/monitorMembers";
import {
  ACCOUNT_GROUP_PREFIX,
  generateUniqueAccountId,
  isValidAccountId,
  resolveAccountDisplayName,
  validateAccountDisplayName,
} from "@/core/utils/accounts";

const store = useAdminStore();

function formatHealthLabel(raw?: string): { text: string; cls: string } {
  const s = (raw || "").toLowerCase();
  if (s === "normal" || s === "ok" || s === "valid") return { text: "✓ 正常", cls: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30" };
  if (s === "expiring" || s === "refreshing") return { text: "即将自动续期", cls: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/30" };
  if (s === "expired" || s === "error" || s === "invalid") return { text: "已失效", cls: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/30" };
  if (s === "configured") return { text: "已配置", cls: "bg-[var(--skin-surface)] text-[var(--skin-muted)] border-[var(--skin-border)]" };
  return { text: "待检测", cls: "bg-[var(--skin-surface)] text-[var(--skin-muted)] border-[var(--skin-border)]" };
}

function formatTokenRemaining(sec?: number | null): string {
  if (sec === null || sec === undefined || Number.isNaN(sec)) return "";
  if (sec <= 0) return "已过期";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m ${s}s`;
}

interface AccountEntry {
  id: string;
  displayName: string;
  hasCustomName: boolean;
  group: string;
  auth: "web" | "mobile";
  isDraft: boolean;
  tokenEnv: string;
  cookieEnv: string;
  refreshTokenEnv: string;
  healthText: string;
  healthCls: string;
  remainingText: string;
}

const ACCOUNT_ID_RE = /^[a-z][a-z0-9_]{0,31}$/;

function validateAccountId(rawId: string, opts?: { ignoreName?: string }): string | null {
  const id = rawId.trim();
  if (!id) return "请输入账号 ID";
  if (!ACCOUNT_ID_RE.test(id)) {
    return "账号 ID 仅支持小写字母开头，由小写字母、数字和下划线组成（最多 32 位）";
  }
  const accs = store.config?.accounts;
  if (accs && typeof accs === "object") {
    const existing = Object.keys(accs as Record<string, unknown>);
    if (existing.some((k) => k === id && k !== opts?.ignoreName)) {
      return `账号 ${id} 已存在`;
    }
  }
  return null;
}

const accountEntries = computed<AccountEntry[]>(() => {
  const raw = store.config?.accounts;
  if (!raw || typeof raw !== "object") return [];
  const accountsObj = raw as Record<string, Record<string, unknown>>;
  return Object.entries(accountsObj).map(([id, info]) => {
    const tokenHealth = store.statusSnapshot?.tokens?.[id];
    const credInfo = store.credStatus?.[id] as Record<string, unknown> | undefined;
    const statusRaw = tokenHealth?.status || (credInfo?.ok ? "configured" : "unknown");
    const badge = formatHealthLabel(statusRaw);
    const auth: "web" | "mobile" = String(info?.auth || "web") === "mobile" ? "mobile" : "web";
    const expected = Array.isArray(credInfo?.expected) ? (credInfo?.expected as string[]) : [];
    const upper = id.toUpperCase();
    const tokenEnv = String(info?.token_env || (auth === "web" ? expected[0] : "") || `${upper}_TOKEN`);
    const cookieEnv = String(info?.cookie_env || (auth === "web" ? expected[1] : "") || `${upper}_COOKIE`);
    const refreshTokenEnv = String(info?.refresh_token_env || (auth === "mobile" ? expected[0] : "") || `${upper}_REFRESH_TOKEN`);
    const displayName = resolveAccountDisplayName(accountsObj, id);
    return {
      id,
      displayName,
      hasCustomName: displayName !== id,
      group: String(info?.group || info?.type || "nogizaka46"),
      auth,
      isDraft: !store.isAccountSaved(id),
      tokenEnv,
      cookieEnv,
      refreshTokenEnv,
      healthText: badge.text,
      healthCls: badge.cls,
      remainingText: formatTokenRemaining(tokenHealth?.remaining),
    };
  });
});

// Unified Create Account + Credential Modal (Option A)
const createModalOpen = ref(false);
const createAccName = ref("");
const createAccId = ref("");
const createAccAdvancedOpen = ref(false);
const createAccGroup = ref<"nogizaka46" | "sakurazaka46" | "hinatazaka46" | "yodel">("nogizaka46");
const createAccAuth = ref<"web" | "mobile">("web");
const createSmartOpen = ref(true);
const createSmartRaw = ref("");
const createSmartMsg = ref("");
const createSmartBusy = ref(false);
const createTokenVal = ref("");
const createCookieVal = ref("");
const createRefreshVal = ref("");
const createShowToken = ref(false);
const createShowCookie = ref(false);
const createShowRefresh = ref(false);
const createSaveMsg = ref("");
const createSaveBusy = ref(false);

const createNameValidationError = computed(() => {
  if (!createAccName.value.trim()) return "";
  return validateAccountDisplayName(createAccName.value) ?? "";
});

const createIdValidationError = computed(() => {
  const trimmed = createAccId.value.trim();
  if (!trimmed) return "";
  if (!isValidAccountId(trimmed)) {
    return "账号 ID 仅支持小写字母开头，由小写字母、数字和下划线组成（最多 32 位）";
  }
  return validateAccountId(trimmed) ?? "";
});

const createEnvPreview = computed(() => {
  const prefixId = `${ACCOUNT_GROUP_PREFIX[createAccGroup.value] || "acc"}_xxxxxx`;
  const upper = (createAccId.value.trim() || prefixId).toUpperCase();
  return {
    tokenEnv: `${upper}_TOKEN`,
    cookieEnv: `${upper}_COOKIE`,
    refreshTokenEnv: `${upper}_REFRESH_TOKEN`,
  };
});

const createHasCredentials = computed(() => {
  if (createAccAuth.value === "mobile") {
    return Boolean(cleanPastedToken(createRefreshVal.value).trim());
  }
  return Boolean(
    cleanPastedToken(createTokenVal.value, true).trim() || cleanPastedToken(createCookieVal.value).trim(),
  );
});

function openCreateAccountModal() {
  createModalOpen.value = true;
  createAccName.value = "";
  createAccId.value = "";
  createAccAdvancedOpen.value = false;
  createAccGroup.value = "nogizaka46";
  createAccAuth.value = "web";
  createSmartOpen.value = true;
  createSmartRaw.value = "";
  createSmartMsg.value = "";
  createSmartBusy.value = false;
  createTokenVal.value = "";
  createCookieVal.value = "";
  createRefreshVal.value = "";
  createShowToken.value = false;
  createShowCookie.value = false;
  createShowRefresh.value = false;
  createSaveMsg.value = "";
}

function closeCreateAccountModal() {
  if (createSaveBusy.value) return;
  createModalOpen.value = false;
}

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
  credSmartOpen.value = acc.isDraft;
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

async function parseCredentialSnippet(
  raw: string,
  opts: { account: string; group: string; auth: "web" | "mobile" },
): Promise<{
  token: string;
  cookie: string;
  refreshToken: string;
  details: string[];
  filled: number;
}> {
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
      body: {
        raw,
        account: opts.account,
        group: opts.group,
      },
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
  if (opts.auth === "mobile") {
    if (rtVal) filled++;
  } else {
    if (tokenVal) filled++;
    if (cookieVal) filled++;
  }

  return { token: tokenVal, cookie: cookieVal, refreshToken: rtVal, details, filled };
}

async function runCreateSmartParse() {
  const raw = createSmartRaw.value.trim();
  if (!raw) {
    createSmartMsg.value = "请先粘贴抓包 cURL 或 HTTP Header 文本";
    return;
  }
  createSmartBusy.value = true;
  createSmartMsg.value = "正在深度解析凭证与会话...";
  const parsed = await parseCredentialSnippet(raw, {
    account: createAccId.value.trim(),
    group: createAccGroup.value,
    auth: createAccAuth.value,
  });
  if (createAccAuth.value === "mobile") {
    if (parsed.refreshToken) createRefreshVal.value = parsed.refreshToken;
  } else {
    if (parsed.token) createTokenVal.value = parsed.token;
    if (parsed.cookie) createCookieVal.value = parsed.cookie;
  }
  createSmartBusy.value = false;
  if (parsed.filled > 0) {
    const suffix = parsed.details.length ? `（${Array.from(new Set(parsed.details)).join("、")}）` : "";
    createSmartMsg.value = `✓ 已自动提取并填充 ${parsed.filled} 项凭证${suffix}`;
  } else {
    createSmartMsg.value = "未识别出有效 Token 或 Cookie，请检查粘贴内容或手动填写下方字段";
  }
}

async function submitCreateAccount(autoVerify = true) {
  const nameErr = validateAccountDisplayName(createAccName.value);
  if (nameErr) {
    createSaveMsg.value = nameErr;
    return;
  }
  const displayName = createAccName.value.trim();
  const existingAccounts =
    store.config?.accounts && typeof store.config.accounts === "object"
      ? (store.config.accounts as Record<string, unknown>)
      : {};
  const customId = createAccId.value.trim();
  let id: string;
  if (customId) {
    const idErr = validateAccountId(customId);
    if (idErr) {
      createSaveMsg.value = idErr;
      return;
    }
    id = customId;
  } else {
    id = generateUniqueAccountId(createAccGroup.value, Object.keys(existingAccounts));
  }
  const upper = id.toUpperCase();
  const values: Record<string, string> = {};
  if (createAccAuth.value === "mobile") {
    const rt = cleanPastedToken(createRefreshVal.value).trim();
    if (rt) values[`${upper}_REFRESH_TOKEN`] = rt;
  } else {
    const tok = cleanPastedToken(createTokenVal.value, true).trim();
    const ck = cleanPastedToken(createCookieVal.value).trim();
    if (tok) values[`${upper}_TOKEN`] = tok;
    if (ck) values[`${upper}_COOKIE`] = ck;
  }

  createSaveBusy.value = true;
  createSaveMsg.value = Object.keys(values).length
    ? "正在原子写入账号配置与凭证并热重载..."
    : "正在保存账号配置并热重载...";
  try {
    const res = await store.commitAccountWithSecrets(
      id,
      { name: displayName, group: createAccGroup.value, auth: createAccAuth.value },
      values,
    );
    if (!res.ok) {
      createSaveMsg.value = res.error || "创建账号失败";
      return;
    }
    createTokenVal.value = "";
    createCookieVal.value = "";
    createRefreshVal.value = "";
    createSmartRaw.value = "";
    const updatedCount = res.updated?.length ?? Object.keys(values).length;
    store.showToast(
      updatedCount > 0
        ? `已创建账号「${displayName}」（ID: ${id}）并写入凭证（${(res.updated ?? Object.keys(values)).join(", ")}）`
        : `已创建账号「${displayName}」（ID: ${id}）`,
    );
    if (autoVerify && Object.keys(values).length > 0) {
      createSaveMsg.value = "账号与凭证已保存，正在自动握手验证...";
      await verifyAccount(id);
    }
    await store.refreshRuntimeStatus();
    createModalOpen.value = false;
  } catch (err) {
    createSaveMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    createSaveBusy.value = false;
  }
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
  const parsed = await parseCredentialSnippet(raw, {
    account: acc.id,
    group: acc.group,
    auth: acc.auth,
  });
  if (acc.auth === "mobile") {
    if (parsed.refreshToken) credRefreshVal.value = parsed.refreshToken;
  } else {
    if (parsed.token) credTokenVal.value = parsed.token;
    if (parsed.cookie) credCookieVal.value = parsed.cookie;
  }
  credSmartBusy.value = false;
  if (parsed.filled > 0) {
    const suffix = parsed.details.length ? `（${Array.from(new Set(parsed.details)).join("、")}）` : "";
    credSmartMsg.value = `✓ 已自动提取并填充 ${parsed.filled} 项凭证${suffix}`;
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
  credSaveMsg.value = acc.isDraft
    ? "检测到账号尚未落盘，正在原子写入账号配置与凭证..."
    : "正在安全写入 .env 并热重载...";
  try {
    if (acc.isDraft) {
      const rawAccCfg =
        ((store.config?.accounts as Record<string, Record<string, unknown>> | undefined)?.[acc.id]) ?? {
          name: acc.displayName,
          group: acc.group,
          auth: acc.auth,
        };
      const res = await store.commitAccountWithSecrets(acc.id, rawAccCfg, values);
      if (!res.ok) {
        credSaveMsg.value = res.error || "写入账号与凭证失败";
        return;
      }
      store.showToast(`已保存账号「${acc.displayName}」并写入凭证（${(res.updated ?? Object.keys(values)).join(", ")}）`);
    } else {
      const res = await apiRequest<{
        ok: boolean;
        revision?: string;
        updated?: string[];
        cred_status?: Record<string, unknown>;
        env_status?: Record<string, unknown>;
      }>("/api/secrets", {
        method: "POST",
        body: {
          values,
          account: acc.id,
          expected_revision: store.revision || undefined,
        },
      });
      if (res.revision) store.revision = res.revision;
      if (res.cred_status) store.credStatus = res.cred_status;
      if (res.env_status) store.envStatus = res.env_status;
      store.showToast(`已写入「${acc.displayName}」凭证（${(res.updated ?? Object.keys(values)).join(", ")}）`);
    }

    credTokenVal.value = "";
    credCookieVal.value = "";
    credRefreshVal.value = "";
    if (autoVerify) {
      credSaveMsg.value = "凭证已写入，正在自动握手验证...";
      await verifyAccount(acc.id);
    }
    await store.refreshRuntimeStatus();
    credModalAcc.value = null;
  } catch (err) {
    credSaveMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    credSaveBusy.value = false;
  }
}

// Styled Rename Account Modal (updates mutable display name only; immutable ID stays intact)
const renameTargetId = ref<string | null>(null);
const renameNewName = ref("");
const renameErr = ref("");

function openRenameModal(acc: AccountEntry) {
  renameTargetId.value = acc.id;
  renameNewName.value = acc.displayName;
  renameErr.value = "";
}

function confirmRenameAccount() {
  const id = renameTargetId.value;
  if (!id) return;
  const err = validateAccountDisplayName(renameNewName.value);
  if (err) {
    renameErr.value = err;
    return;
  }
  const trimmedName = renameNewName.value.trim();
  if (store.config?.accounts && typeof store.config.accounts === "object") {
    const accs = store.config.accounts as Record<string, unknown>;
    const existing = accs[id];
    if (existing && typeof existing === "object") {
      (existing as Record<string, unknown>).name = trimmedName;
    }
  }
  store.showToast(`账号名称已更新为「${trimmedName}」（点击底部保存生效）`);
  renameTargetId.value = null;
}

// Styled Confirm Modal (for Delete Account / Clear IG Cookie)
const confirmDialog = ref<{
  title: string;
  message: string;
  confirmLabel: string;
  danger?: boolean;
  onConfirm: () => void | Promise<void>;
} | null>(null);

function requestDeleteAccount(acc: AccountEntry) {
  if (!store.config?.accounts || typeof store.config.accounts !== "object") return;
  const usedCount = monitorList.value.filter(
    (m) => typeof m === "object" && m !== null && String(m.account || m.account_id || "").trim() === acc.id,
  ).length;
  const boundHint =
    usedCount > 0 ? ` 当前有 ${usedCount} 个监控成员绑定了此账号，删除后需同步移除或改绑这些成员。` : "";
  confirmDialog.value = {
    title: "确认删除账号",
    message: `确认从配置草稿中移除账号「${acc.displayName}」（ID: ${acc.id}）吗？${boundHint}移除后需点击底部「保存并重载」才会生效。`,
    confirmLabel: "确认移除",
    danger: true,
    onConfirm: () => {
      if (store.config?.accounts && typeof store.config.accounts === "object") {
        delete (store.config.accounts as Record<string, unknown>)[acc.id];
        store.showToast(`已移除账号「${acc.displayName}」（ID: ${acc.id}）（点击底部保存生效）`);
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

async function verifyAccount(accountId: string) {
  if (!store.isAccountSaved(accountId)) {
    verifyMsg.value[accountId] = "账号尚未保存，请先点击「凭证 / 续期」写入";
    return;
  }
  verifyingAcc.value = accountId;
  verifyMsg.value[accountId] = "验证中...";
  try {
    const res = await apiRequest<{ ok: boolean; msg?: string }>("/api/accounts/verify", {
      method: "POST",
      body: { account: accountId },
    });
    verifyMsg.value[accountId] = res.msg || (res.ok ? "凭证有效" : "验证失败");
  } catch (err) {
    verifyMsg.value[accountId] = err instanceof Error ? err.message : String(err);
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
let pickerFetchSeq = 0;

async function fetchAccountMembers(account: string) {
  if (!account) {
    pickerFetchSeq += 1;
    pickerMembers.value = [];
    pickerLoading.value = false;
    return;
  }
  const seq = ++pickerFetchSeq;
  pickerAccount.value = account;
  pickerLoading.value = true;
  pickerErr.value = "";
  try {
    const res = await apiRequest<{
      ok: boolean;
      members?: Array<Record<string, unknown>>;
      errors?: string[];
    }>(`/api/members?account=${encodeURIComponent(account)}`);
    if (seq !== pickerFetchSeq) return;
    const raw = Array.isArray(res.members) ? res.members : [];
    const accGroup = accountEntries.value.find((a) => a.id === account)?.group || "";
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
    if (seq !== pickerFetchSeq) return;
    pickerErr.value = err instanceof Error ? err.message : "拉取成员目录失败";
    pickerMembers.value = [];
  } finally {
    if (seq === pickerFetchSeq) {
      pickerLoading.value = false;
    }
  }
}

function openMemberPicker() {
  memberPickerOpen.value = true;
  pickerSearch.value = "";
  pickerFilter.value = "all";
  const defaultAcc = pickerAccount.value || accountEntries.value[0]?.id || "";
  if (defaultAcc) {
    void fetchAccountMembers(defaultAcc);
  }
}

const filteredPickerMembers = computed(() => {
  const q = pickerSearch.value.trim().toLowerCase();
  return pickerMembers.value.filter((m) => {
    const cleanName = String(m.name || "").trim();
    if (!cleanName || cleanName === "(无名)" || cleanName === "无名" || cleanName === "未知成员") {
      return false;
    }
    if (pickerFilter.value === "subscribed" && !m.is_subscribed) return false;
    if (pickerFilter.value === "past" && !m.is_past_subscribed) return false;
    if (q && !cleanName.toLowerCase().includes(q) && !String(m.id).includes(q)) return false;
    return true;
  });
});

function isMemberMonitored(name: string, id?: number | string, account?: string): boolean {
  return isMonitorMemberPresent(monitorList.value, { name, id, account });
}

function memberEntryAccount(item: Record<string, unknown> | string): string {
  return typeof item === "string" ? "默认" : String(item.account || item.account_id || "默认");
}

function memberEntryAccountLabel(item: Record<string, unknown> | string): string {
  const accId = typeof item === "string" ? "" : String(item.account || item.account_id || "").trim();
  if (!accId) return "默认";
  return resolveAccountDisplayName(store.config?.accounts, accId);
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
      return { text: `✓ 已订阅(不续订)${endLabel}`, cls: "text-amber-700 dark:text-amber-400" };
    }
    return { text: `✓ 已订阅${endLabel}`, cls: "text-emerald-700 dark:text-emerald-400" };
  }
  if (isExpired || (isCancelled && endDt && now >= endDt)) {
    return { text: "曾订阅 (离线)", cls: "text-amber-700 dark:text-amber-400" };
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
  const resolvedAccount = String(m.account || selectedMonitorAccount.value || accountEntries.value[0]?.id || "").trim();
  if (isMonitorMemberPresent(list, { id: m.id, name: m.name, account: resolvedAccount })) {
    store.showToast(`${m.name} 已在该账号监控列表中`);
    return;
  }
  const entry = buildMonitorMemberEntry(m, resolvedAccount);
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

// Member Social Binding Editor (Phase R2: monitor[i].social)
const editingSocialIdx = ref<number | null>(null);
const socialDraft = ref({ x: "", instagram: "", tiktok: "", showroom: "" });

function openMemberSocial(idx: number) {
  const item = monitorList.value[idx];
  if (!item || typeof item === "string") return;
  const soc = (item.social as Record<string, unknown>) ?? {};
  socialDraft.value = {
    x: String(soc.x || ""),
    instagram: String(soc.instagram || ""),
    tiktok: String(soc.tiktok || soc.tiktok_live || ""),
    showroom: String(soc.showroom || soc.live || ""),
  };
  editingSocialIdx.value = idx;
}

function saveMemberSocial() {
  if (editingSocialIdx.value === null || !Array.isArray(store.config?.monitor)) return;
  const item = store.config.monitor[editingSocialIdx.value];
  if (!item || typeof item !== "object") return;
  const cleanHandle = (v: string) => v.trim().replace(/^@+/, "");
  const nextSocial: Record<string, string> = {};
  if (cleanHandle(socialDraft.value.x)) nextSocial.x = cleanHandle(socialDraft.value.x);
  if (cleanHandle(socialDraft.value.instagram)) nextSocial.instagram = cleanHandle(socialDraft.value.instagram);
  if (cleanHandle(socialDraft.value.tiktok)) nextSocial.tiktok = cleanHandle(socialDraft.value.tiktok);
  if (cleanHandle(socialDraft.value.showroom)) nextSocial.showroom = cleanHandle(socialDraft.value.showroom);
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
        <button
          type="button"
          class="inline-flex items-center gap-1 px-3 py-1.5 text-white font-medium"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
          @click="openCreateAccountModal"
        >
          <Plus class="w-3.5 h-3.5" />
          <span>新增账号</span>
        </button>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        <div
          v-for="acc in accountEntries"
          :key="acc.id"
          class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="flex items-start justify-between gap-2">
            <div class="min-w-0">
              <div class="font-semibold truncate">{{ acc.displayName }}</div>
              <div class="font-mono text-[10px] text-[var(--skin-muted)] truncate">
                {{ acc.group }} · {{ acc.auth === "mobile" ? "mobile (Refresh Token)" : "web (JWT + Cookie)" }}
              </div>
              <div class="font-mono text-[10px] text-[var(--skin-muted)]/80 truncate">
                ID: {{ acc.id }}
              </div>
            </div>
            <div class="flex items-center gap-1 shrink-0">
              <span
                v-if="acc.isDraft"
                class="inline-flex items-center text-[10.5px] font-medium px-2 py-0.5 rounded-full border border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-300"
              >
                未保存草稿
              </span>
              <span class="inline-flex items-center text-[10.5px] font-medium px-2 py-0.5 rounded-full border" :class="acc.healthCls">
                {{ acc.healthText }}<span v-if="acc.remainingText" class="font-mono ml-1">({{ acc.remainingText }})</span>
              </span>
            </div>
          </div>
          <div v-if="verifyMsg[acc.id]" class="text-[11px] font-mono text-[var(--skin-accent)]">
            {{ verifyMsg[acc.id] }}
          </div>
          <div class="flex flex-wrap items-center gap-1.5 pt-1">
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="verifyingAcc === acc.id || acc.isDraft"
              :title="acc.isDraft ? '账号尚未保存，请先点击「凭证 / 续期」写入或保存草稿' : undefined"
              @click="verifyAccount(acc.id)"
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
              @click="openRenameModal(acc)"
            >
              <Pencil class="w-3 h-3" />
              <span>改名</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-0.5 px-2 py-0.5 border border-rose-500/30 text-rose-700 dark:text-rose-400 bg-[var(--skin-surface)] hover:bg-rose-500/10"
              style="border-radius: var(--skin-radius-sm);"
              @click="requestDeleteAccount(acc)"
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

      <template v-if="monitorList.length">
        <!-- Mobile Stacked Cards (zero horizontal clipping, comfortable touch targets) -->
        <div class="sm:hidden space-y-2">
          <div
            v-for="(m, idx) in monitorList"
            :key="`mcard-${idx}`"
            class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0">
                <div class="font-semibold text-[13px] truncate">{{ memberEntryName(m) }}</div>
                <div class="text-[11px] text-[var(--skin-muted)] truncate" :title="memberEntryAccount(m)">{{ memberEntryAccountLabel(m) }}</div>
              </div>
              <span class="text-[11px] shrink-0" :class="memberSubBadge(m).cls">{{ memberSubBadge(m).text }}</span>
            </div>
            <div class="text-[11px] text-[var(--skin-muted)] break-words">
              社媒：{{ memberSocialSummary(m) }}
            </div>
            <div class="flex items-center justify-between gap-2 pt-0.5">
              <button
                v-if="typeof m === 'object'"
                type="button"
                class="inline-flex items-center gap-1 min-h-[32px] px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[11px] text-[var(--skin-accent)] font-medium hover:border-[var(--skin-accent)]"
                style="border-radius: var(--skin-radius-sm);"
                @click="openMemberSocial(idx)"
              >
                <Pencil class="w-3 h-3 shrink-0" />
                <span>社媒绑定</span>
              </button>
              <button
                type="button"
                class="inline-flex items-center gap-1 min-h-[32px] px-2.5 py-1.5 border border-rose-500/30 bg-[var(--skin-surface)] text-[11px] text-rose-700 dark:text-rose-400 hover:bg-rose-500/10"
                style="border-radius: var(--skin-radius-sm);"
                @click="removeMonitorMember(idx)"
              >
                <Trash2 class="w-3 h-3 shrink-0" />
                <span>删除</span>
              </button>
            </div>
          </div>
        </div>

        <!-- Desktop Table -->
        <div class="hidden sm:block overflow-x-auto">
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
                <td class="py-2 pr-3 font-medium whitespace-nowrap">{{ memberEntryName(m) }}</td>
                <td class="py-2 pr-3 text-[11px] text-[var(--skin-muted)] whitespace-nowrap" :title="memberEntryAccount(m)">{{ memberEntryAccountLabel(m) }}</td>
                <td class="py-2 pr-3 text-[11px] whitespace-nowrap" :class="memberSubBadge(m).cls">{{ memberSubBadge(m).text }}</td>
                <td class="py-2 pr-3 text-[11px] text-[var(--skin-muted)] max-w-[260px] truncate">{{ memberSocialSummary(m) }}</td>
                <td class="py-2 text-right whitespace-nowrap space-x-2">
                  <button
                    v-if="typeof m === 'object'"
                    type="button"
                    class="text-[11px] text-[var(--skin-accent)] hover:underline"
                    @click="openMemberSocial(idx)"
                  >
                    社媒绑定
                  </button>
                  <button type="button" class="text-[11px] text-rose-700 dark:text-rose-400 hover:underline" @click="removeMonitorMember(idx)">
                    删除
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <div v-else class="text-[var(--skin-muted)] py-3">暂无监控成员</div>

      <div v-if="filteredCatalog.length" class="pt-2 border-t border-[var(--skin-border)] space-y-1.5">
        <div class="text-[11px] text-[var(--skin-muted)]">点击快速加入监控草稿：</div>
        <div class="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
          <button
            v-for="m in filteredCatalog"
            :key="`${m.account || m.group}-${m.id ?? ''}-${m.name}`"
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

    <!-- Unified Create Account + Credential Modal -->
    <Teleport to="body">
      <div
        v-if="createModalOpen"
        class="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        role="dialog"
        aria-modal="true"
        aria-label="新增监控账号"
        @click.self="closeCreateAccountModal"
      >
        <div
          class="sk-admin-modal w-full max-w-xl border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] flex items-center justify-between gap-3 bg-[var(--skin-surface-2)]">
            <div class="min-w-0">
              <div class="text-sm font-semibold flex items-center gap-1.5">
                <ShieldCheck class="w-4 h-4 text-[var(--skin-accent)]" />
                <span>新增监控账号</span>
              </div>
              <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">
                配置账号信息并可选直接导入抓包凭证，一步原子保存并完成握手
              </div>
            </div>
            <button
              type="button"
              class="shrink-0 inline-flex items-center justify-center min-h-[34px] min-w-[34px] rounded-skin-sm border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)] hover:text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition"
              aria-label="关闭弹窗"
              :disabled="createSaveBusy"
              @click="closeCreateAccountModal"
            >
              <X class="w-4 h-4" />
            </button>
          </div>

          <div class="p-5 space-y-4 max-h-[75vh] overflow-y-auto">
            <!-- Account Basic Info -->
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div class="space-y-1.5 sm:col-span-2">
                <label class="font-medium block">账号名称 <span class="text-rose-700 dark:text-rose-400">*</span></label>
                <input
                  v-model="createAccName"
                  type="text"
                  autocomplete="off"
                  placeholder="如：乃木坂主号 / 小川彩专用号"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
              <div class="space-y-1.5">
                <label class="font-medium block">所属团体</label>
                <select
                  v-model="createAccGroup"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                  style="border-radius: var(--skin-radius-sm);"
                >
                  <option value="nogizaka46">乃木坂46 (nogizaka46)</option>
                  <option value="sakurazaka46">櫻坂46 (sakurazaka46)</option>
                  <option value="hinatazaka46">日向坂46 (hinatazaka46)</option>
                  <option value="yodel">Yodel</option>
                </select>
              </div>
              <div class="space-y-1.5">
                <label class="font-medium block">鉴权模式</label>
                <select
                  v-model="createAccAuth"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                  style="border-radius: var(--skin-radius-sm);"
                >
                  <option value="web">web (JWT + Cookie)</option>
                  <option value="mobile">mobile (Refresh Token)</option>
                </select>
              </div>
            </div>
            <div class="text-[11px] text-[var(--skin-muted)]">
              账号名称支持中文与任意字符，可随时修改；系统默认自动分配不可变唯一 ID 供成员绑定与 .env 凭证使用。
            </div>
            <div class="border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
              <button
                type="button"
                class="w-full px-3.5 py-2 flex items-center justify-between text-left text-[11px] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
                @click="createAccAdvancedOpen = !createAccAdvancedOpen"
              >
                <span>高级选项：自定义唯一 ID（可选）</span>
                <span class="inline-flex items-center gap-1">
                  <span>{{ createAccAdvancedOpen ? "收起" : "展开" }}</span>
                  <ChevronDown class="w-3.5 h-3.5 transition-transform" :class="{ 'rotate-180': createAccAdvancedOpen }" />
                </span>
              </button>
              <div v-if="createAccAdvancedOpen" class="px-3.5 pb-3.5 pt-2.5 border-t border-[var(--skin-border)] space-y-1.5">
                <input
                  v-model="createAccId"
                  type="text"
                  autocomplete="off"
                  placeholder="留空自动生成，仅限小写字母、数字、下划线"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
                <div class="text-[10px] text-[var(--skin-muted)]">
                  唯一 ID 创建后不可修改，决定 .env 凭证变量名前缀。
                </div>
              </div>
            </div>
            <div v-if="createNameValidationError" class="text-[11px] font-mono text-rose-700 dark:text-rose-400">
              {{ createNameValidationError }}
            </div>
            <div v-if="createIdValidationError" class="text-[11px] font-mono text-rose-700 dark:text-rose-400">
              {{ createIdValidationError }}
            </div>

            <!-- Collapsible Smart Parse Box (expanded by default for onboarding) -->
            <div class="border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
              <button
                type="button"
                class="w-full px-3.5 py-2.5 flex items-center justify-between text-left font-medium hover:text-[var(--skin-accent)]"
                @click="createSmartOpen = !createSmartOpen"
              >
                <span class="inline-flex items-center gap-1.5">
                  <Sparkles class="w-3.5 h-3.5 text-[var(--skin-accent)]" />
                  <span>抓包智能解析（粘贴 signin cURL / HTTP Header 自动提取）</span>
                </span>
                <span class="inline-flex items-center gap-1 text-[11px] text-[var(--skin-muted)]">
                  <span>{{ createSmartOpen ? "收起" : "展开" }}</span>
                  <ChevronDown class="w-3.5 h-3.5 transition-transform" :class="{ 'rotate-180': createSmartOpen }" />
                </span>
              </button>
              <div v-if="createSmartOpen" class="px-3.5 pb-3.5 space-y-2 border-t border-[var(--skin-border)] pt-2.5">
                <textarea
                  v-model="createSmartRaw"
                  rows="3"
                  placeholder="粘贴浏览器 DevTools 复制的 signin cURL (bash/cmd) 或请求头，自动提取 JWT Token / Cookie / Refresh Token..."
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono text-[11px]"
                  style="border-radius: var(--skin-radius-sm);"
                ></textarea>
                <div class="flex items-center justify-between gap-2">
                  <span class="text-[11px] text-[var(--skin-muted)]">{{ createSmartMsg }}</span>
                  <button
                    type="button"
                    class="px-3 py-1 font-medium shrink-0 disabled:opacity-50"
                    style="background: var(--skin-accent); color: var(--skin-accent-fg, #fff); border-radius: var(--skin-radius-sm);"
                    :disabled="createSmartBusy"
                    @click="runCreateSmartParse"
                  >
                    {{ createSmartBusy ? "解析中..." : "一键解析填入" }}
                  </button>
                </div>
              </div>
            </div>

            <!-- Mobile Auth Fields -->
            <template v-if="createAccAuth === 'mobile'">
              <div class="space-y-1.5">
                <div class="flex items-center justify-between gap-2">
                  <label class="font-medium">Refresh Token <span class="text-[var(--skin-muted)] font-normal">（可留空稍后填写）</span></label>
                  <span class="font-mono text-[10px] px-2 py-0.5 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
                    .env · {{ createEnvPreview.refreshTokenEnv }}
                  </span>
                </div>
                <div class="flex gap-1.5">
                  <input
                    v-model="createRefreshVal"
                    :type="createShowRefresh ? 'text' : 'password'"
                    autocomplete="off"
                    placeholder="粘贴 Refresh Token（UUID 格式）"
                    class="flex-1 min-w-0 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                  <button
                    type="button"
                    class="px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
                    style="border-radius: var(--skin-radius-sm);"
                    title="显示 / 隐藏"
                    @click="createShowRefresh = !createShowRefresh"
                  >
                    <EyeOff v-if="createShowRefresh" class="w-3.5 h-3.5" />
                    <Eye v-else class="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </template>

            <!-- Web Auth Fields -->
            <template v-else>
              <div class="space-y-1.5">
                <div class="flex items-center justify-between gap-2">
                  <label class="font-medium">Access Token (JWT) <span class="text-[var(--skin-muted)] font-normal">（自动去除 Bearer 前缀）</span></label>
                  <span class="font-mono text-[10px] px-2 py-0.5 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
                    .env · {{ createEnvPreview.tokenEnv }}
                  </span>
                </div>
                <div class="flex gap-1.5">
                  <input
                    v-model="createTokenVal"
                    :type="createShowToken ? 'text' : 'password'"
                    autocomplete="off"
                    placeholder="eyJhbGciOi...（可留空稍后填写）"
                    class="flex-1 min-w-0 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                  <button
                    type="button"
                    class="px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
                    style="border-radius: var(--skin-radius-sm);"
                    title="显示 / 隐藏"
                    @click="createShowToken = !createShowToken"
                  >
                    <EyeOff v-if="createShowToken" class="w-3.5 h-3.5" />
                    <Eye v-else class="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              <div class="space-y-1.5">
                <div class="flex items-center justify-between gap-2">
                  <label class="font-medium">Cookie <span class="text-[var(--skin-muted)] font-normal">（用于自动续期，强烈建议一并填写）</span></label>
                  <span class="font-mono text-[10px] px-2 py-0.5 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
                    .env · {{ createEnvPreview.cookieEnv }}
                  </span>
                </div>
                <div class="flex gap-1.5">
                  <input
                    v-model="createCookieVal"
                    :type="createShowCookie ? 'text' : 'password'"
                    autocomplete="off"
                    placeholder="粘贴 session Cookie（可留空稍后填写）"
                    class="flex-1 min-w-0 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                  <button
                    type="button"
                    class="px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
                    style="border-radius: var(--skin-radius-sm);"
                    title="显示 / 隐藏"
                    @click="createShowCookie = !createShowCookie"
                  >
                    <EyeOff v-if="createShowCookie" class="w-3.5 h-3.5" />
                    <Eye v-else class="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </template>

            <div class="text-[11px] text-[var(--skin-muted)] bg-[var(--skin-surface-2)] px-3 py-2 border border-[var(--skin-border)]" style="border-radius: var(--skin-radius-sm);">
              账号配置与凭证将一次性原子写入服务端 <code class="font-mono">config.json</code> 与 <code class="font-mono">.env</code> 并立即热重载，绝不明文回显；无需再点击底部保存栏。
            </div>
            <div v-if="createSaveMsg" class="font-mono text-[11px] text-[var(--skin-accent)]">{{ createSaveMsg }}</div>
          </div>

          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="createSaveBusy"
              @click="closeCreateAccountModal"
            >
              取消
            </button>
            <template v-if="createHasCredentials">
              <button
                type="button"
                class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] disabled:opacity-50"
                style="border-radius: var(--skin-radius-sm);"
                :disabled="createSaveBusy"
                @click="submitCreateAccount(false)"
              >
                仅创建并写入凭证
              </button>
              <button
                type="button"
                class="px-4 py-1.5 font-medium disabled:opacity-50"
                style="background: var(--skin-accent); color: var(--skin-accent-fg, #fff); border-radius: var(--skin-radius-sm);"
                :disabled="createSaveBusy"
                @click="submitCreateAccount(true)"
              >
                {{ createSaveBusy ? "提交中..." : "创建并自动握手" }}
              </button>
            </template>
            <button
              v-else
              type="button"
              class="px-4 py-1.5 font-medium disabled:opacity-50"
              style="background: var(--skin-accent); color: var(--skin-accent-fg, #fff); border-radius: var(--skin-radius-sm);"
              :disabled="createSaveBusy"
              @click="submitCreateAccount(false)"
            >
              {{ createSaveBusy ? "提交中..." : "创建账号（稍后填凭证）" }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- In-Place Credential Renewal Modal (V1 Parity: JWT + Cookie / Refresh Token + Smart Parse) -->
    <Teleport to="body">
      <div
        v-if="credModalAcc"
        class="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        role="dialog"
        aria-modal="true"
        @click.self="closeCredModal"
      >
        <div
          class="sk-admin-modal w-full max-w-xl border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] flex items-center justify-between gap-3 bg-[var(--skin-surface-2)]">
            <div class="min-w-0">
              <div class="text-sm font-semibold flex items-center gap-1.5">
                <KeyRound class="w-4 h-4 text-[var(--skin-accent)]" />
                <span>更新账号凭证 · {{ credModalAcc.displayName }}</span>
              </div>
              <div class="text-[11px] text-[var(--skin-muted)] mt-0.5 font-mono">
                ID: {{ credModalAcc.id }} · {{ credModalAcc.group }} · {{ credModalAcc.auth === "mobile" ? "mobile (Refresh Token)" : "web (JWT Token + Cookie)" }}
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
                <span class="inline-flex items-center gap-1 text-[11px] text-[var(--skin-muted)]">
                  <span>{{ credSmartOpen ? "收起" : "展开" }}</span>
                  <ChevronDown class="w-3.5 h-3.5 transition-transform" :class="{ 'rotate-180': credSmartOpen }" />
                </span>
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
                  <label class="font-medium">Refresh Token <span class="text-rose-700 dark:text-rose-400">*</span></label>
                  <span class="font-mono text-[10px] px-2 py-0.5 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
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
                  <span class="font-mono text-[10px] px-2 py-0.5 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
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
                  <span class="font-mono text-[10px] px-2 py-0.5 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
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

    <!-- Styled Rename Account Modal (Display Name only) -->
    <Teleport to="body">
      <div
        v-if="renameTargetId"
        class="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        role="dialog"
        aria-modal="true"
        @click.self="renameTargetId = null"
      >
        <div
          class="sk-admin-modal w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between">
            <span class="text-sm font-semibold">修改账号名称</span>
            <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" @click="renameTargetId = null">
              <X class="w-4 h-4" />
            </button>
          </div>
          <div class="p-5 space-y-3">
            <div class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[11px] text-[var(--skin-muted)]" style="border-radius: var(--skin-radius-sm);">
              唯一 ID：{{ renameTargetId }}（永久不变，不影响已绑定成员与 .env 凭证）
            </div>
            <label class="block text-[var(--skin-muted)]">账号名称（支持中文与任意字符，最多 64 字）：</label>
            <input
              v-model="renameNewName"
              type="text"
              class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
              @keyup.enter="confirmRenameAccount"
            />
            <div v-if="renameErr" class="text-rose-700 dark:text-rose-400 font-mono text-[11px]">{{ renameErr }}</div>
          </div>
          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="renameTargetId = null"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              @click="confirmRenameAccount"
            >
              确认修改
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- V1-Parity Add Monitor Member Modal (by Account -> /api/members?account=...) -->
    <Teleport to="body">
      <div
        v-if="memberPickerOpen"
        class="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        role="dialog"
        aria-modal="true"
        @click.self="memberPickerOpen = false"
      >
        <div
          class="sk-admin-modal w-full max-w-2xl max-h-[82vh] flex flex-col border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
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
                <option v-for="acc in accountEntries" :key="acc.id" :value="acc.id">
                  {{ acc.hasCustomName ? `${acc.displayName} (${acc.id} · ${acc.group})` : `${acc.displayName} (${acc.group})` }}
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
            <div v-if="pickerErr" class="text-rose-700 dark:text-rose-400 font-mono text-[11px]">{{ pickerErr }}</div>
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
                    <span :class="m.is_subscribed ? 'text-emerald-700 dark:text-emerald-400' : m.is_past_subscribed ? 'text-amber-700 dark:text-amber-400' : ''">
                      {{ m.is_subscribed ? "✓ 当前订阅" : m.is_past_subscribed ? "曾订阅(可离线归档)" : "未订阅" }}
                    </span>
                  </div>
                </div>
                <span v-if="isMemberMonitored(m.name, m.id, m.account)" class="text-[11px] text-emerald-700 dark:text-emerald-400 shrink-0 font-medium">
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

    <!-- Member Social Binding Modal -->
    <Teleport to="body">
      <div
        v-if="editingSocialIdx !== null && monitorList[editingSocialIdx]"
        class="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        role="dialog"
        aria-modal="true"
        :aria-label="`社媒绑定 · ${memberEntryName(monitorList[editingSocialIdx])}`"
        @click.self="editingSocialIdx = null"
      >
        <div
          class="sk-admin-modal w-full max-w-md max-h-[85dvh] flex flex-col border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="shrink-0 px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2">
            <div class="text-sm font-semibold truncate">
              社媒绑定 · {{ memberEntryName(monitorList[editingSocialIdx]) }}
            </div>
            <button
              type="button"
              class="p-1 text-[var(--skin-muted)] hover:text-[var(--skin-text)] shrink-0"
              aria-label="关闭"
              @click="editingSocialIdx = null"
            >
              <X class="w-4 h-4" />
            </button>
          </div>
          <div class="p-5 space-y-3 overflow-y-auto">
            <div class="space-y-1">
              <label class="block text-[11px] text-[var(--skin-muted)]">X / Twitter 用户名</label>
              <input
                v-model="socialDraft.x"
                type="text"
                autocomplete="off"
                autocapitalize="none"
                spellcheck="false"
                placeholder="例如：nogizaka46（不含 @）"
                class="w-full px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @keyup.enter="saveMemberSocial"
              />
            </div>
            <div class="space-y-1">
              <label class="block text-[11px] text-[var(--skin-muted)]">Instagram 用户名</label>
              <input
                v-model="socialDraft.instagram"
                type="text"
                autocomplete="off"
                autocapitalize="none"
                spellcheck="false"
                placeholder="例如：nao.tomisato_official（不含 @）"
                class="w-full px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @keyup.enter="saveMemberSocial"
              />
            </div>
            <div class="space-y-1">
              <label class="block text-[11px] text-[var(--skin-muted)]">TikTok 用户名（短视频与 Live 共用）</label>
              <input
                v-model="socialDraft.tiktok"
                type="text"
                autocomplete="off"
                autocapitalize="none"
                spellcheck="false"
                placeholder="TikTok 用户名（不含 @）"
                class="w-full px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @keyup.enter="saveMemberSocial"
              />
            </div>
            <div class="space-y-1">
              <label class="block text-[11px] text-[var(--skin-muted)]">SHOWROOM 直播房间</label>
              <input
                v-model="socialDraft.showroom"
                type="text"
                autocomplete="off"
                autocapitalize="none"
                spellcheck="false"
                placeholder="SHOWROOM 房间名或链接"
                class="w-full px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @keyup.enter="saveMemberSocial"
              />
            </div>
          </div>
          <div class="shrink-0 px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="editingSocialIdx = null"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              @click="saveMemberSocial"
            >
              应用社媒绑定到草稿
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Styled Confirm Modal (Delete Account / Clear IG Cookie) -->
    <Teleport to="body">
      <div
        v-if="confirmDialog"
        class="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        role="dialog"
        aria-modal="true"
        @click.self="confirmDialog = null"
      >
        <div
          class="sk-admin-modal w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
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
