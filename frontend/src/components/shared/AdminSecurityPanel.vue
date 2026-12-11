<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import {
  Activity,
  AlertTriangle,
  Ban,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Eye,
  EyeOff,
  Globe,
  KeyRound,
  Lock,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
  Unlock,
  Users,
} from "lucide-vue-next";
import { ApiError, apiRequest } from "@/core/api/client";
import type { components as ApiComponents } from "@/core/api/openapi.generated";
import { useAdminStore } from "@/core/stores/admin";
import { useSkinStore } from "@/core/stores/skin";
import AdminUsersPanel from "@/components/shared/AdminUsersPanel.vue";

type ApiSchemas = ApiComponents["schemas"];
type SecurityOverviewResponse = ApiSchemas["SecurityOverviewResponse"];
type SecurityVisitorsResponse = ApiSchemas["SecurityVisitorsResponse"];
type SecurityRulesResponse = ApiSchemas["SecurityRulesResponse"];
type SecurityRuleItem = ApiSchemas["SecurityRuleItem"];
type SecurityBansResponse = ApiSchemas["SecurityBansResponse"];
type SecurityAutoBanItem = ApiSchemas["SecurityAutoBanItem"];
type SecurityIpDiagnosticResponse = ApiSchemas["SecurityIpDiagnosticResponse"];

type SecuritySubTab = "overview" | "visitors" | "rules" | "users" | "diagnostic";
type OverviewDays = 1 | 7 | 30 | 90;

const props = withDefaults(
  defineProps<{
    activeSubTab?: SecuritySubTab;
  }>(),
  {
    activeSubTab: undefined,
  },
);

const emit = defineEmits<{
  (e: "update:subTab", val: SecuritySubTab): void;
}>();

const SUB_TABS: Array<{ id: SecuritySubTab; label: string }> = [
  { id: "overview", label: "访客总览" },
  { id: "visitors", label: "访客明细" },
  { id: "rules", label: "封禁名单" },
  { id: "users", label: "用户权限" },
  { id: "diagnostic", label: "代理策略" },
];

const DAY_OPTIONS: Array<{ value: OverviewDays; label: string }> = [
  { value: 1, label: "24h" },
  { value: 7, label: "7d" },
  { value: 30, label: "30d" },
  { value: 90, label: "90d" },
];

const MODULE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "", label: "全部模块" },
  { value: "home", label: "归档首页 (home)" },
  { value: "messages", label: "消息 (messages)" },
  { value: "blogs", label: "博客 (blogs)" },
  { value: "gallery", label: "图库 (gallery)" },
  { value: "letters", label: "来信 (letters)" },
  { value: "search", label: "搜索 (search)" },
  { value: "admin", label: "管理后台 (admin)" },
  { value: "auth", label: "认证 (auth)" },
  { value: "other", label: "其他 (other)" },
];

const BLOCKED_REASON_LABELS: Record<string, string> = {
  waf_probe: "WAF 高危探测 (waf_probe)",
  waf_ssrf: "WAF SSRF 探针 (waf_ssrf)",
  waf_traversal: "WAF 路径穿越 (waf_traversal)",
  waf_injection: "WAF 注入探针 (waf_injection)",
  waf_scanner_ua: "WAF 扫描器指纹 (waf_scanner_ua)",
  geo_block: "地区访问拦截 (geo_block)",
  scan_404: "404 高频扫描 (scan_404)",
  probe_path: "高危路径探测 (probe_path)",
  probe_404: "高危路径探测 (probe_404)",
  auto_ban: "自动封禁 (auto_ban)",
  blocklist: "黑名单封禁 (blocklist)",
  rate_limit: "触发限流 (rate_limit)",
};

const COMMON_COUNTRY_PRESETS: Array<{ code: string; name: string }> = [
  { code: "JP", name: "日本" },
  { code: "US", name: "美国" },
  { code: "TR", name: "土耳其" },
  { code: "RU", name: "俄罗斯" },
  { code: "KR", name: "韩国" },
  { code: "GB", name: "英国" },
  { code: "SG", name: "新加坡" },
  { code: "DE", name: "德国" },
];

const DEFAULT_TRUSTED_PROXIES = [
  "127.0.0.0/8",
  "::1/128",
  "10.0.0.0/8",
  "172.16.0.0/12",
  "192.168.0.0/16",
  "fc00::/7",
  "fe80::/10",
];

const adminStore = useAdminStore();
const skinStore = useSkinStore();
const isSakamichiSkin = computed(() => skinStore.activeSkinId === "sakamichi");

const subTab = ref<SecuritySubTab>(props.activeSubTab ?? "overview");
const actionFeedback = ref<{ type: "ok" | "err"; text: string } | null>(null);

watch(
  () => props.activeSubTab,
  (next) => {
    if (next && SUB_TABS.some((t) => t.id === next) && next !== subTab.value) {
      subTab.value = next;
    }
  },
);

function selectSubTab(next: SecuritySubTab) {
  subTab.value = next;
  emit("update:subTab", next);
}

// ── 1. Overview state ──
const selectedDays = ref<OverviewDays>(7);
const overviewLoading = ref(false);
const overviewError = ref("");
const overview = ref<SecurityOverviewResponse | null>(null);

// ── 2. Visitors state ──
const visitorsLoading = ref(false);
const visitorsError = ref("");
const visitors = ref<SecurityVisitorsResponse | null>(null);
const filterIp = ref("");
const filterActor = ref("");
const filterModule = ref("");
const filterStatusClass = ref("");
const filterBlockedOnly = ref(false);
const visitorPage = ref(1);
const visitorLimit = 20;

// ── 3. Rules & Bans state ──
const rulesLoading = ref(false);
const rulesError = ref("");
const rules = ref<SecurityRuleItem[]>([]);
const bans = ref<SecurityAutoBanItem[]>([]);
const ruleSubmitting = ref(false);
const ruleBusyId = ref<number | null>(null);
const banBusyIp = ref<string | null>(null);
const quickIpBusy = ref<string | null>(null);

const newRuleCidr = ref("");
const newRuleAction = ref<"block" | "allow">("block");
const newRuleNote = ref("");
const newRuleExpireMinutes = ref("");
const ruleFormError = ref("");

// Live clock tick for ban countdowns
const nowSec = ref(Math.floor(Date.now() / 1000));
let countdownTimer: ReturnType<typeof setInterval> | null = null;

// ── 4. Diagnostic & Policy state ──
const diagLoading = ref(false);
const diagError = ref("");
const diag = ref<SecurityIpDiagnosticResponse | null>(null);
const guideOpen = ref(false);

const proxySecretInput = ref("");
const proxySecretShow = ref(false);
const proxySecretBusy = ref(false);
const proxySecretMsg = ref<{ type: "ok" | "err"; text: string } | null>(null);

// ── Format helpers ──
function formatNumber(val: number | undefined | null): string {
  return Number(val ?? 0).toLocaleString("en-US");
}

function formatBytes(bytes: number | undefined | null): string {
  const n = Number(bytes ?? 0);
  if (!Number.isFinite(n) || n <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let idx = 0;
  let cur = n;
  while (cur >= 1024 && idx < units.length - 1) {
    cur /= 1024;
    idx += 1;
  }
  return `${cur >= 100 || idx === 0 ? Math.round(cur) : cur.toFixed(1)} ${units[idx]}`;
}

function formatTs(ts: number | undefined | null): string {
  const n = Number(ts ?? 0);
  if (!Number.isFinite(n) || n <= 0) return "—";
  const d = new Date(n * 1000);
  const pad = (v: number) => String(v).padStart(2, "0");
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

function formatCountdown(expiresAt: number | undefined | null): string {
  if (!expiresAt) return "永久";
  const rem = Math.max(0, Math.floor(expiresAt - nowSec.value));
  if (rem <= 0) return "即将过期";
  const h = Math.floor(rem / 3600);
  const m = Math.floor((rem % 3600) / 60);
  const s = rem % 60;
  if (h > 0) return `${h}时 ${m}分`;
  if (m > 0) return `${m}分 ${s}秒`;
  return `${s}秒`;
}

function moduleLabel(mod: string): string {
  const hit = MODULE_OPTIONS.find((m) => m.value === mod);
  return hit ? hit.label.split(" ")[0] : mod || "other";
}

function blockedReasonLabel(reason: string): string {
  const key = String(reason || "").trim();
  if (!key) return "";
  return BLOCKED_REASON_LABELS[key] ?? key;
}

function statusBadgeClass(status: number): string {
  if (status >= 500) return "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/30";
  if (status >= 400) return "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30";
  if (status >= 300) return "bg-sky-500/15 text-sky-600 dark:text-sky-400 border-sky-500/30";
  return "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30";
}

function extractApiError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.errors.length) return err.errors.join("；");
    return err.message;
  }
  return err instanceof Error ? err.message : String(err);
}

// ── Inline SVG dual-line trend chart geometry ──
interface TrendPoint {
  label: string;
  pv: number;
  blocked: number;
}

const trendSeries = computed<TrendPoint[]>(() => {
  const tr = overview.value?.trend;
  if (!tr) return [];
  if (selectedDays.value === 1 && Array.isArray(tr.hourly) && tr.hourly.length > 0) {
    return tr.hourly.map((h) => ({
      label: h.hour_key.slice(-5),
      pv: Number(h.pv ?? 0),
      blocked: Number(h.blocked_count ?? 0),
    }));
  }
  if (Array.isArray(tr.daily) && tr.daily.length > 0) {
    return tr.daily.map((d) => ({
      label: d.date_key.slice(5),
      pv: Number(d.pv ?? 0),
      blocked: Number(d.blocked_count ?? 0),
    }));
  }
  if (Array.isArray(tr.hourly) && tr.hourly.length > 0) {
    return tr.hourly.map((h) => ({
      label: h.hour_key.slice(-5),
      pv: Number(h.pv ?? 0),
      blocked: Number(h.blocked_count ?? 0),
    }));
  }
  return [];
});

const CHART_W = 640;
const CHART_H = 180;
const PAD_L = 40;
const PAD_R = 16;
const PAD_T = 14;
const PAD_B = 26;

const chartGeometry = computed(() => {
  const pts = trendSeries.value;
  if (!pts.length) {
    return {
      maxVal: 10,
      midVal: 5,
      pvPolyline: "",
      pvArea: "",
      blockedPolyline: "",
      coords: [] as Array<{ x: number; yPv: number; yBlocked: number; label: string; pv: number; blocked: number }>,
      xTicks: [] as Array<{ x: number; label: string }>,
    };
  }
  const rawMax = Math.max(1, ...pts.map((p) => Math.max(p.pv, p.blocked)));
  const maxVal = rawMax <= 4 ? 4 : Math.ceil(rawMax * 1.15);
  const midVal = Math.round(maxVal / 2);
  const innerW = CHART_W - PAD_L - PAD_R;
  const innerH = CHART_H - PAD_T - PAD_B;
  const baseY = PAD_T + innerH;

  const coords = pts.map((p, idx) => {
    const x = pts.length === 1 ? PAD_L + innerW / 2 : PAD_L + (idx / (pts.length - 1)) * innerW;
    const yPv = baseY - (p.pv / maxVal) * innerH;
    const yBlocked = baseY - (p.blocked / maxVal) * innerH;
    return { x: Number(x.toFixed(1)), yPv: Number(yPv.toFixed(1)), yBlocked: Number(yBlocked.toFixed(1)), ...p };
  });

  const pvPolyline = coords.map((c) => `${c.x},${c.yPv}`).join(" ");
  const blockedPolyline = coords.map((c) => `${c.x},${c.yBlocked}`).join(" ");
  const pvArea =
    coords.length > 1
      ? `${coords[0].x},${baseY} ${pvPolyline} ${coords[coords.length - 1].x},${baseY}`
      : "";

  const tickIndices =
    coords.length === 1
      ? [0]
      : coords.length <= 3
        ? coords.map((_, i) => i)
        : [0, Math.floor((coords.length - 1) / 2), coords.length - 1];
  const xTicks = Array.from(new Set(tickIndices)).map((i) => ({ x: coords[i].x, label: coords[i].label }));

  return { maxVal, midVal, pvPolyline, pvArea, blockedPolyline, coords, xTicks };
});

const maxModuleHits = computed(() => {
  const mods = overview.value?.modules ?? [];
  return Math.max(1, ...mods.map((m) => Number(m.hits ?? 0)));
});

const totalVisitorPages = computed(() => {
  const total = visitors.value?.total ?? 0;
  return Math.max(1, Math.ceil(total / visitorLimit));
});

// ── API Loaders ──
async function loadOverview() {
  overviewLoading.value = true;
  overviewError.value = "";
  try {
    overview.value = await apiRequest<SecurityOverviewResponse>(
      `/api/security/overview?days=${selectedDays.value}`,
    );
  } catch (err) {
    overviewError.value = extractApiError(err);
  } finally {
    overviewLoading.value = false;
  }
}

async function loadVisitors(resetPage = false) {
  if (resetPage) visitorPage.value = 1;
  visitorsLoading.value = true;
  visitorsError.value = "";
  try {
    const params = new URLSearchParams();
    params.set("page", String(visitorPage.value));
    params.set("limit", String(visitorLimit));
    if (filterIp.value.trim()) params.set("ip", filterIp.value.trim());
    if (filterActor.value.trim()) params.set("actor", filterActor.value.trim());
    if (filterModule.value) params.set("module", filterModule.value);
    if (filterStatusClass.value) params.set("status_class", filterStatusClass.value);
    if (filterBlockedOnly.value) params.set("blocked_only", "true");
    visitors.value = await apiRequest<SecurityVisitorsResponse>(
      `/api/security/visitors?${params.toString()}`,
    );
  } catch (err) {
    visitorsError.value = extractApiError(err);
  } finally {
    visitorsLoading.value = false;
  }
}

async function loadRulesAndBans() {
  rulesLoading.value = true;
  rulesError.value = "";
  try {
    const [rRes, bRes] = await Promise.all([
      apiRequest<SecurityRulesResponse>("/api/security/rules"),
      apiRequest<SecurityBansResponse>("/api/security/bans"),
    ]);
    rules.value = rRes.rules ?? [];
    bans.value = bRes.bans ?? [];
  } catch (err) {
    rulesError.value = extractApiError(err);
  } finally {
    rulesLoading.value = false;
  }
}

async function loadDiagnostic() {
  diagLoading.value = true;
  diagError.value = "";
  try {
    diag.value = await apiRequest<SecurityIpDiagnosticResponse>("/api/security/ip-diagnostic");
  } catch (err) {
    diagError.value = extractApiError(err);
  } finally {
    diagLoading.value = false;
  }
}

function selectDays(days: OverviewDays) {
  selectedDays.value = days;
  void loadOverview();
}

function resetVisitorFilters() {
  filterIp.value = "";
  filterActor.value = "";
  filterModule.value = "";
  filterStatusClass.value = "";
  filterBlockedOnly.value = false;
  void loadVisitors(true);
}

function changeVisitorPage(next: number) {
  if (next < 1 || next > totalVisitorPages.value) return;
  visitorPage.value = next;
  void loadVisitors(false);
}

// ── Rules & Bans Actions ──
function isLikelyIpOrCidr(raw: string): boolean {
  const text = raw.trim();
  if (!text) return false;
  const parts = text.split("/");
  if (parts.length > 2) return false;
  const [addr, prefix] = parts;
  if (parts.length === 2) {
    if (!prefix || !/^\d{1,3}$/.test(prefix)) return false;
  }
  const ipv4Re = /^(\d{1,3}\.){3}\d{1,3}$/;
  if (ipv4Re.test(addr)) {
    const validOctets = addr.split(".").every((n) => Number(n) >= 0 && Number(n) <= 255);
    if (!validOctets) return false;
    if (parts.length === 2) {
      const p = Number(prefix);
      return p >= 0 && p <= 32;
    }
    return true;
  }
  if (addr.includes(":")) {
    if (parts.length === 2) {
      const p = Number(prefix);
      return p >= 0 && p <= 128;
    }
    return true;
  }
  return false;
}

async function submitNewRule() {
  ruleFormError.value = "";
  const cidr = newRuleCidr.value.trim();
  if (!cidr) {
    ruleFormError.value = "请输入 IP 地址或 CIDR 网段";
    return;
  }
  if (!isLikelyIpOrCidr(cidr)) {
    ruleFormError.value = "请输入合法的 IPv4 / IPv6 地址或 CIDR 网段（如 198.51.100.0/24）";
    return;
  }
  let expiresSeconds: number | null = null;
  const expText = String(newRuleExpireMinutes.value ?? "").trim();
  if (expText) {
    const mins = Number(expText);
    if (!Number.isFinite(mins) || mins <= 0 || !Number.isInteger(mins)) {
      ruleFormError.value = "过期分钟数必须是正整数（留空表示永久）";
      return;
    }
    expiresSeconds = mins * 60;
  }

  ruleSubmitting.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; rule: SecurityRuleItem }>("/api/security/rules", {
      method: "POST",
      body: {
        cidr_or_ip: cidr,
        action: newRuleAction.value,
        note: newRuleNote.value.trim(),
        expires_seconds: expiresSeconds,
      },
    });
    newRuleCidr.value = "";
    newRuleNote.value = "";
    newRuleExpireMinutes.value = "";
    const msg = `已添加${res.rule.action === "block" ? "封禁" : "白名单"}规则：${res.rule.cidr_or_ip}`;
    actionFeedback.value = { type: "ok", text: msg };
    adminStore.showToast(msg);
    await Promise.all([loadRulesAndBans(), loadOverview()]);
  } catch (err) {
    const msg = extractApiError(err);
    ruleFormError.value = msg;
    actionFeedback.value = { type: "err", text: msg };
  } finally {
    ruleSubmitting.value = false;
  }
}

async function quickRuleForIp(ip: string, action: "block" | "allow") {
  if (!ip) return;
  quickIpBusy.value = `${ip}:${action}`;
  actionFeedback.value = null;
  try {
    await apiRequest("/api/security/rules", {
      method: "POST",
      body: {
        cidr_or_ip: ip,
        action,
        note: action === "block" ? "管理台快速封禁" : "管理台快速加白",
        expires_seconds: null,
      },
    });
    const msg = `已将 ${ip} 加入${action === "block" ? "封禁黑名单" : "放行白名单"}`;
    actionFeedback.value = { type: "ok", text: msg };
    adminStore.showToast(msg);
    await Promise.all([loadOverview(), loadRulesAndBans()]);
  } catch (err) {
    const msg = extractApiError(err);
    actionFeedback.value = { type: "err", text: msg };
  } finally {
    quickIpBusy.value = null;
  }
}

async function removeRule(ruleId: number, label: string) {
  ruleBusyId.value = ruleId;
  actionFeedback.value = null;
  try {
    await apiRequest(`/api/security/rules/${ruleId}`, { method: "DELETE" });
    const msg = `已删除规则 ${label}`;
    actionFeedback.value = { type: "ok", text: msg };
    adminStore.showToast(msg);
    await Promise.all([loadRulesAndBans(), loadOverview()]);
  } catch (err) {
    actionFeedback.value = { type: "err", text: extractApiError(err) };
  } finally {
    ruleBusyId.value = null;
  }
}

async function releaseBan(ip: string) {
  banBusyIp.value = ip;
  actionFeedback.value = null;
  try {
    await apiRequest(`/api/security/bans/${encodeURIComponent(ip)}`, { method: "DELETE" });
    const msg = `已解封 IP ${ip}`;
    actionFeedback.value = { type: "ok", text: msg };
    adminStore.showToast(msg);
    await Promise.all([loadRulesAndBans(), loadOverview()]);
  } catch (err) {
    actionFeedback.value = { type: "err", text: extractApiError(err) };
  } finally {
    banBusyIp.value = null;
  }
}

// ── Security Policy Binding (store.config.security -> AdminSaveBar) ──
function readSecurityRoot(): Record<string, unknown> {
  const sec = adminStore.config?.security;
  return sec && typeof sec === "object" && !Array.isArray(sec)
    ? (sec as Record<string, unknown>)
    : {};
}

function readNestedSection(section: string): Record<string, unknown> {
  const sec = readSecurityRoot();
  const sub = sec[section];
  return sub && typeof sub === "object" && !Array.isArray(sub)
    ? (sub as Record<string, unknown>)
    : {};
}

function ensureSecurityRoot(): Record<string, unknown> | null {
  if (!adminStore.config) return null;
  if (
    !adminStore.config.security ||
    typeof adminStore.config.security !== "object" ||
    Array.isArray(adminStore.config.security)
  ) {
    adminStore.config.security = {};
  }
  return adminStore.config.security as Record<string, unknown>;
}

function setSecurityTopBool(key: string, val: boolean) {
  const sec = ensureSecurityRoot();
  if (!sec) return;
  sec[key] = val;
}

function setSecurityNested(section: string, key: string, val: unknown) {
  const sec = ensureSecurityRoot();
  if (!sec) return;
  if (!sec[section] || typeof sec[section] !== "object" || Array.isArray(sec[section])) {
    sec[section] = {};
  }
  (sec[section] as Record<string, unknown>)[key] = val;
}

function setSecurityNestedInt(section: string, key: string, raw: string, minVal: number) {
  const n = Math.trunc(Number(raw));
  if (!Number.isFinite(n) || n < minVal) return;
  setSecurityNested(section, key, n);
}

const secCfg = computed(() => readSecurityRoot());
const ipResCfg = computed(() => readNestedSection("ip_resolution"));
const rateCfg = computed(() => readNestedSection("rate_limit"));
const autoBanCfg = computed(() => readNestedSection("auto_ban"));
const retentionCfg = computed(() => readNestedSection("retention"));
const alertsCfg = computed(() => readNestedSection("alerts"));
const wafCfg = computed(() => readNestedSection("waf"));
const geoBlockCfg = computed(() => readNestedSection("geo_block"));

function parseCountryCodes(raw: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const part of raw.split(/[\s,;，；]+/)) {
    const code = part.trim().toUpperCase();
    if (/^[A-Z]{2}$/.test(code) && !seen.has(code)) {
      seen.add(code);
      out.push(code);
    }
  }
  return out;
}

const blockedCountryList = computed<string[]>(() => {
  const raw = geoBlockCfg.value.blocked_countries;
  if (!Array.isArray(raw)) return [];
  return parseCountryCodes(raw.map(String).join(","));
});

const blockedCountriesFocused = ref(false);
const blockedCountriesDraft = ref(blockedCountryList.value.join(", "));

watch(
  [blockedCountryList, () => adminStore.revision],
  ([list]) => {
    if (blockedCountriesFocused.value) return;
    const currentParsed = parseCountryCodes(blockedCountriesDraft.value);
    const same =
      currentParsed.length === list.length && currentParsed.every((v, i) => v === list[i]);
    if (!same) {
      blockedCountriesDraft.value = list.join(", ");
    }
  },
  { immediate: true },
);

function updateBlockedCountries(raw: string) {
  setSecurityNested("geo_block", "blocked_countries", parseCountryCodes(raw));
}

function toggleBlockedCountry(code: string) {
  const norm = code.trim().toUpperCase();
  const next = blockedCountryList.value.includes(norm)
    ? blockedCountryList.value.filter((c) => c !== norm)
    : [...blockedCountryList.value, norm];
  setSecurityNested("geo_block", "blocked_countries", next);
  blockedCountriesDraft.value = next.join(", ");
}

function parseTrustedProxies(raw: string): string[] {
  return raw
    .split(/[\n,]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function formatTrustedProxies(list: unknown): string {
  const arr = Array.isArray(list) ? list.map(String) : DEFAULT_TRUSTED_PROXIES;
  return arr.join("\n");
}

const trustedProxiesFocused = ref(false);
const trustedProxiesDraft = ref(formatTrustedProxies(ipResCfg.value.trusted_proxies));

watch(
  [() => ipResCfg.value.trusted_proxies, () => adminStore.revision],
  ([list]) => {
    if (trustedProxiesFocused.value) return;
    const arr = Array.isArray(list) ? list.map(String) : DEFAULT_TRUSTED_PROXIES;
    const currentParsed = parseTrustedProxies(trustedProxiesDraft.value);
    const sameAsDraft =
      currentParsed.length === arr.length && currentParsed.every((v, i) => v === arr[i]);
    if (!sameAsDraft) {
      trustedProxiesDraft.value = arr.join("\n");
    }
  },
  { immediate: true },
);

function updateTrustedProxies(raw: string) {
  setSecurityNested("ip_resolution", "trusted_proxies", parseTrustedProxies(raw));
}

async function saveProxySecret() {
  const val = proxySecretInput.value.trim();
  if (!val) {
    proxySecretMsg.value = { type: "err", text: "请输入 WEBUI_PROXY_SECRET 密钥值" };
    return;
  }
  proxySecretBusy.value = true;
  proxySecretMsg.value = null;
  try {
    const res = await apiRequest<{ ok: boolean; revision?: string }>("/api/secrets", {
      method: "POST",
      body: {
        values: { WEBUI_PROXY_SECRET: val },
        expected_revision: adminStore.revision || undefined,
      },
    });
    if (res.revision) adminStore.revision = res.revision;
    proxySecretInput.value = "";
    proxySecretShow.value = false;
    proxySecretMsg.value = { type: "ok", text: "已安全写入 .env（WEBUI_PROXY_SECRET）并触发热重载" };
    adminStore.showToast("代理密钥已写入并重载");
    await loadDiagnostic();
  } catch (err) {
    proxySecretMsg.value = { type: "err", text: extractApiError(err) };
  } finally {
    proxySecretBusy.value = false;
  }
}

async function clearProxySecret() {
  proxySecretBusy.value = true;
  proxySecretMsg.value = null;
  try {
    const res = await apiRequest<{ ok: boolean; revision?: string }>("/api/secrets", {
      method: "POST",
      body: {
        remove: ["WEBUI_PROXY_SECRET"],
        expected_revision: adminStore.revision || undefined,
      },
    });
    if (res.revision) adminStore.revision = res.revision;
    proxySecretInput.value = "";
    proxySecretMsg.value = { type: "ok", text: "已清除 WEBUI_PROXY_SECRET 并重载" };
    await loadDiagnostic();
  } catch (err) {
    proxySecretMsg.value = { type: "err", text: extractApiError(err) };
  } finally {
    proxySecretBusy.value = false;
  }
}

watch(subTab, (tab) => {
  if (tab === "overview" && !overview.value) void loadOverview();
  if (tab === "visitors") void loadVisitors(false);
  if (tab === "rules") void loadRulesAndBans();
  if (tab === "diagnostic") void loadDiagnostic();
});

onMounted(() => {
  if (subTab.value === "overview") void loadOverview();
  else if (subTab.value === "visitors") void loadVisitors(false);
  else if (subTab.value === "rules") void loadRulesAndBans();
  else if (subTab.value === "diagnostic") void loadDiagnostic();
  countdownTimer = setInterval(() => {
    nowSec.value = Math.floor(Date.now() / 1000);
  }, 1000);
});

onUnmounted(() => {
  if (countdownTimer) {
    clearInterval(countdownTimer);
    countdownTimer = null;
  }
});
</script>

<template>
  <div class="w-full min-w-0 space-y-5 text-xs" data-testid="security-panel">
    <!-- Sub-tab Navigation -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div
        v-if="isSakamichiSkin"
        class="sk-admin-subtabs max-w-full overflow-x-auto no-scrollbar"
        role="tablist"
        aria-label="安全与访客子导航"
      >
        <button
          v-for="t in SUB_TABS"
          :key="t.id"
          type="button"
          role="tab"
          :data-subtab="t.id"
          :aria-selected="subTab === t.id"
          class="sk-admin-subtab"
          :class="{ active: subTab === t.id }"
          @click="selectSubTab(t.id)"
        >
          {{ t.label }}
        </button>
      </div>
      <div
        v-else
        class="inline-flex max-w-full overflow-x-auto no-scrollbar border border-[var(--skin-border)] text-xs"
        style="border-radius: var(--skin-radius-sm);"
        role="tablist"
        aria-label="安全与访客子导航"
      >
        <button
          v-for="t in SUB_TABS"
          :key="t.id"
          type="button"
          role="tab"
          :data-subtab="t.id"
          :aria-selected="subTab === t.id"
          class="shrink-0 whitespace-nowrap min-h-[38px] md:min-h-0 px-2 sm:px-3.5 py-2 md:py-1.5 text-[11.5px] sm:text-xs transition"
          :class="
            subTab === t.id
              ? 'bg-[var(--skin-accent)] text-white font-medium'
              : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
          "
          @click="selectSubTab(t.id)"
        >
          {{ t.label }}
        </button>
      </div>
    </div>

    <!-- Action Feedback Banner -->
    <div
      v-if="actionFeedback"
      class="px-3.5 py-2.5 border flex items-center justify-between gap-2"
      style="border-radius: var(--skin-radius-sm);"
      :class="
        actionFeedback.type === 'ok'
          ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
          : 'border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-400'
      "
    >
      <span class="flex items-center gap-1.5">
        <CheckCircle2 v-if="actionFeedback.type === 'ok'" class="w-4 h-4 shrink-0" />
        <AlertTriangle v-else class="w-4 h-4 shrink-0" />
        <span>{{ actionFeedback.text }}</span>
      </span>
      <button type="button" class="underline shrink-0" @click="actionFeedback = null">关闭</button>
    </div>

    <!-- ═══════════════════════════════════════════════════════ -->
    <!-- SUB-TAB 1: OVERVIEW (总览与统计)                        -->
    <!-- ═══════════════════════════════════════════════════════ -->
    <div v-if="subTab === 'overview'" class="space-y-5 min-w-0" data-testid="security-overview-view">
      <!-- Range Selector & Refresh -->
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex items-center gap-1.5 flex-wrap">
          <span class="text-[11px] text-[var(--skin-muted)] mr-1">统计窗口：</span>
          <button
            v-for="d in DAY_OPTIONS"
            :key="d.value"
            type="button"
            class="min-h-[34px] sm:min-h-0 px-3 py-1 border transition font-mono"
            style="border-radius: var(--skin-radius-sm);"
            :class="
              selectedDays === d.value
                ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium'
                : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
            "
            @click="selectDays(d.value)"
          >
            {{ d.label }}
          </button>
        </div>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 min-h-[34px] sm:min-h-0 px-3 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] disabled:opacity-50"
          style="border-radius: var(--skin-radius-sm);"
          :disabled="overviewLoading"
          @click="loadOverview"
        >
          <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': overviewLoading }" />
          <span>{{ overviewLoading ? "加载中..." : "刷新统计" }}</span>
        </button>
      </div>

      <div
        v-if="overviewError"
        class="p-3 border border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-400 flex items-center justify-between gap-2"
        style="border-radius: var(--skin-radius-sm);"
      >
        <span>{{ overviewError }}</span>
        <button type="button" class="underline shrink-0" @click="loadOverview">重试</button>
      </div>

      <!-- KPI Grid -->
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-1"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between text-[11px] text-[var(--skin-muted)]">
            <span>总访问量 (PV)</span>
            <Activity class="w-3.5 h-3.5 text-[var(--skin-accent)]" />
          </div>
          <div class="text-xl font-semibold font-mono tabular-nums">
            {{ formatNumber(overview?.summary?.pv) }}
          </div>
          <div class="text-[11px] text-[var(--skin-muted)]">
            响应流量 {{ formatBytes(overview?.summary?.bytes_sent) }}
          </div>
        </div>

        <div
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-1"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between text-[11px] text-[var(--skin-muted)]">
            <span>独立访客 (UV)</span>
            <Users class="w-3.5 h-3.5 text-sky-500" />
          </div>
          <div class="text-xl font-semibold font-mono tabular-nums">
            {{ formatNumber(overview?.summary?.uv) }}
          </div>
          <div class="text-[11px] text-[var(--skin-muted)]">
            覆盖地区 {{ formatNumber(overview?.summary?.unique_regions) }} 个
          </div>
        </div>

        <div
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-1"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between text-[11px] text-[var(--skin-muted)]">
            <span>拦截请求</span>
            <ShieldAlert class="w-3.5 h-3.5 text-rose-500" />
          </div>
          <div class="text-xl font-semibold font-mono tabular-nums text-rose-600 dark:text-rose-400">
            {{ formatNumber(overview?.summary?.blocked_count) }}
          </div>
          <div class="text-[11px] text-[var(--skin-muted)]">
            限流 {{ formatNumber(overview?.summary?.rate_limited_count) }} · 4xx {{ formatNumber(overview?.summary?.error_4xx) }}
          </div>
        </div>

        <div
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-1"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between text-[11px] text-[var(--skin-muted)]">
            <span>生效自动封禁</span>
            <Ban class="w-3.5 h-3.5 text-amber-500" />
          </div>
          <div class="text-xl font-semibold font-mono tabular-nums">
            {{ formatNumber(overview?.summary?.active_bans) }}
          </div>
          <div class="text-[11px] text-[var(--skin-muted)]">
            黑白名单规则 {{ formatNumber(overview?.summary?.active_rules) }} 条
          </div>
        </div>
      </div>

      <!-- Inline SVG Dual-line Trend Chart -->
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold">访问与拦截趋势（{{ selectedDays === 1 ? "按小时" : "按天" }}）</h3>
          <div class="flex items-center gap-4 text-[11px]">
            <span class="inline-flex items-center gap-1.5">
              <span class="inline-block w-3 h-0.5 bg-[var(--skin-accent)]" />
              <span>访问 PV</span>
            </span>
            <span class="inline-flex items-center gap-1.5">
              <span class="inline-block w-3 h-0.5 bg-rose-500" />
              <span>拦截次数</span>
            </span>
          </div>
        </div>

        <div v-if="trendSeries.length" class="w-full overflow-hidden">
          <svg
            data-testid="security-trend-svg"
            :viewBox="`0 0 ${CHART_W} ${CHART_H}`"
            class="w-full h-44 block"
            role="img"
            aria-label="访问与拦截趋势双线图"
          >
            <!-- Y Gridlines -->
            <line :x1="PAD_L" :y1="PAD_T" :x2="CHART_W - PAD_R" :y2="PAD_T" stroke="var(--skin-border)" stroke-dasharray="3 3" />
            <line
              :x1="PAD_L"
              :y1="PAD_T + (CHART_H - PAD_T - PAD_B) / 2"
              :x2="CHART_W - PAD_R"
              :y2="PAD_T + (CHART_H - PAD_T - PAD_B) / 2"
              stroke="var(--skin-border)"
              stroke-dasharray="3 3"
            />
            <line
              :x1="PAD_L"
              :y1="CHART_H - PAD_B"
              :x2="CHART_W - PAD_R"
              :y2="CHART_H - PAD_B"
              stroke="var(--skin-border)"
            />

            <!-- Y Labels -->
            <text :x="PAD_L - 6" :y="PAD_T + 4" text-anchor="end" font-size="10" fill="var(--skin-muted)">
              {{ chartGeometry.maxVal }}
            </text>
            <text
              :x="PAD_L - 6"
              :y="PAD_T + (CHART_H - PAD_T - PAD_B) / 2 + 4"
              text-anchor="end"
              font-size="10"
              fill="var(--skin-muted)"
            >
              {{ chartGeometry.midVal }}
            </text>
            <text :x="PAD_L - 6" :y="CHART_H - PAD_B + 4" text-anchor="end" font-size="10" fill="var(--skin-muted)">
              0
            </text>

            <!-- PV Area -->
            <polygon
              v-if="chartGeometry.pvArea"
              :points="chartGeometry.pvArea"
              fill="var(--skin-accent)"
              fill-opacity="0.12"
            />

            <!-- PV Line -->
            <polyline
              fill="none"
              stroke="var(--skin-accent)"
              stroke-width="2.2"
              stroke-linecap="round"
              stroke-linejoin="round"
              :points="chartGeometry.pvPolyline"
            />

            <!-- Blocked Line -->
            <polyline
              fill="none"
              stroke="#e11d48"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
              :points="chartGeometry.blockedPolyline"
            />

            <!-- Data points with native SVG tooltips -->
            <g v-for="(pt, idx) in chartGeometry.coords" :key="`${idx}-${pt.label}`">
              <circle :cx="pt.x" :cy="pt.yPv" r="3" fill="var(--skin-accent)">
                <title>{{ pt.label }} · PV: {{ pt.pv }} · 拦截: {{ pt.blocked }}</title>
              </circle>
              <circle :cx="pt.x" :cy="pt.yBlocked" r="2.5" fill="#e11d48">
                <title>{{ pt.label }} · 拦截: {{ pt.blocked }}</title>
              </circle>
            </g>

            <!-- X Axis Ticks -->
            <text
              v-for="(tk, idx) in chartGeometry.xTicks"
              :key="`tick-${idx}-${tk.label}`"
              :x="tk.x"
              :y="CHART_H - 6"
              text-anchor="middle"
              font-size="10"
              fill="var(--skin-muted)"
            >
              {{ tk.label }}
            </text>
          </svg>
        </div>
        <div v-else class="py-8 text-center text-[var(--skin-muted)]">
          当前统计窗口内暂无趋势数据
        </div>
      </section>

      <!-- Distribution & Rankings (Modules / Members / Geo / Active Users) -->
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <!-- Module Distribution -->
        <section
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
          style="border-radius: var(--skin-radius);"
        >
          <h3 class="text-sm font-semibold">业务模块访问分布</h3>
          <div v-if="overview?.modules?.length" class="space-y-2.5">
            <div v-for="m in overview.modules" :key="m.module" class="space-y-1">
              <div class="flex items-center justify-between gap-2 text-[11px]">
                <span class="font-medium truncate">{{ moduleLabel(m.module) }}</span>
                <span class="font-mono text-[var(--skin-muted)] shrink-0">
                  {{ formatNumber(m.hits) }} 次 · {{ formatNumber(m.unique_ips) }} IP
                </span>
              </div>
              <div class="w-full h-2 bg-[var(--skin-surface-2)] overflow-hidden rounded-full">
                <div
                  class="h-full bg-[var(--skin-accent)] rounded-full transition-all"
                  :style="{ width: `${Math.max(4, Math.round((m.hits / maxModuleHits) * 100))}%` }"
                />
              </div>
            </div>
          </div>
          <div v-else class="py-5 text-center text-[var(--skin-muted)]">暂无模块访问记录</div>
        </section>

        <!-- Top Members -->
        <section
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
          style="border-radius: var(--skin-radius);"
        >
          <h3 class="text-sm font-semibold">热门成员访问榜</h3>
          <div v-if="overview?.top_members?.length" class="space-y-2">
            <div
              v-for="(mem, idx) in overview.top_members"
              :key="mem.member_name"
              class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="flex items-center gap-2 min-w-0">
                <span class="font-mono text-[11px] text-[var(--skin-muted)] w-5 shrink-0">#{{ idx + 1 }}</span>
                <span class="font-medium truncate">{{ mem.member_name }}</span>
              </div>
              <span class="font-mono text-[11px] text-[var(--skin-muted)] shrink-0">
                {{ formatNumber(mem.hits) }} 次 · {{ formatNumber(mem.unique_ips) }} IP
              </span>
            </div>
          </div>
          <div v-else class="py-5 text-center text-[var(--skin-muted)]">暂无成员访问热度数据</div>
        </section>

        <!-- Geo Distribution -->
        <section
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
          style="border-radius: var(--skin-radius);"
        >
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Globe class="w-4 h-4" />
            访客地区分布 Top
          </h3>
          <div v-if="overview?.geo_top?.length" class="space-y-2">
            <div
              v-for="(g, idx) in overview.geo_top"
              :key="`${g.geo_country}-${g.geo_province}-${g.geo_city}-${idx}`"
              class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
              style="border-radius: var(--skin-radius-sm);"
            >
              <span class="truncate">
                {{ [g.geo_country, g.geo_province, g.geo_city].filter(Boolean).join(" · ") || "未知地区" }}
              </span>
              <span class="font-mono text-[11px] text-[var(--skin-muted)] shrink-0">
                {{ formatNumber(g.hits) }} 次 · {{ formatNumber(g.unique_ips) }} IP
              </span>
            </div>
          </div>
          <div v-else class="py-5 text-center text-[var(--skin-muted)]">
            暂无地区分布数据（可选挂载离线 ip2region 库后自动解析）
          </div>
        </section>

        <!-- Active Users -->
        <section
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
          style="border-radius: var(--skin-radius);"
        >
          <h3 class="text-sm font-semibold">活跃登录用户</h3>
          <div v-if="overview?.active_users?.length" class="space-y-2">
            <div
              v-for="u in overview.active_users"
              :key="u.actor"
              class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="flex items-center gap-2 min-w-0">
                <span class="font-medium truncate">{{ u.actor }}</span>
                <span class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)] rounded-full shrink-0">
                  {{ u.role === "admin" ? "管理员" : u.role || "访客" }}
                </span>
              </div>
              <span class="font-mono text-[11px] text-[var(--skin-muted)] shrink-0">
                {{ formatNumber(u.hits) }} 次 · {{ formatTs(u.last_seen) }}
              </span>
            </div>
          </div>
          <div v-else class="py-5 text-center text-[var(--skin-muted)]">暂无已登录用户活跃记录</div>
        </section>
      </div>

      <!-- Top IPs & Top Blocked IPs -->
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
          style="border-radius: var(--skin-radius);"
        >
          <h3 class="text-sm font-semibold">高频访客 IP Top</h3>
          <div v-if="overview?.top_ips?.length" class="space-y-2">
            <div
              v-for="item in overview.top_ips"
              :key="item.ip"
              class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="min-w-0">
                <div class="font-mono font-semibold break-all">{{ item.ip }}</div>
                <div class="text-[11px] text-[var(--skin-muted)]">
                  {{ item.geo_label || "地区未知" }} · 请求 {{ formatNumber(item.hits) }}
                  <template v-if="item.blocked_hits"> · 拦截 {{ formatNumber(item.blocked_hits) }}</template>
                </div>
              </div>
              <div class="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  class="px-2.5 py-1 border border-emerald-500/35 text-emerald-600 dark:text-emerald-400 bg-[var(--skin-surface)] disabled:opacity-50"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="quickIpBusy === `${item.ip}:allow`"
                  @click="quickRuleForIp(item.ip, 'allow')"
                >
                  加白
                </button>
                <button
                  type="button"
                  class="px-2.5 py-1 border border-rose-500/35 text-rose-600 dark:text-rose-400 bg-[var(--skin-surface)] disabled:opacity-50"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="quickIpBusy === `${item.ip}:block`"
                  @click="quickRuleForIp(item.ip, 'block')"
                >
                  封禁
                </button>
              </div>
            </div>
          </div>
          <div v-else class="py-5 text-center text-[var(--skin-muted)]">暂无访客 IP 记录</div>
        </section>

        <section
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
          style="border-radius: var(--skin-radius);"
        >
          <h3 class="text-sm font-semibold">高频被拦截 IP Top</h3>
          <div v-if="overview?.top_blocked_ips?.length" class="space-y-2">
            <div
              v-for="item in overview.top_blocked_ips"
              :key="item.ip"
              class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="min-w-0">
                <div class="flex flex-wrap items-center gap-1.5">
                  <span class="font-mono font-semibold break-all">{{ item.ip }}</span>
                  <span
                    v-if="item.last_reason"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-rose-500/30 bg-rose-500/10 text-rose-600 dark:text-rose-400"
                  >
                    {{ item.last_reason }}
                  </span>
                </div>
                <div class="text-[11px] text-[var(--skin-muted)]">
                  {{ item.geo_label || "地区未知" }} · 拦截 {{ formatNumber(item.hits) }} 次 · {{ formatTs(item.last_seen) }}
                </div>
              </div>
              <div class="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  class="px-2.5 py-1 border border-emerald-500/35 text-emerald-600 dark:text-emerald-400 bg-[var(--skin-surface)] disabled:opacity-50"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="quickIpBusy === `${item.ip}:allow`"
                  @click="quickRuleForIp(item.ip, 'allow')"
                >
                  加白
                </button>
                <button
                  type="button"
                  class="px-2.5 py-1 border border-rose-500/35 text-rose-600 dark:text-rose-400 bg-[var(--skin-surface)] disabled:opacity-50"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="quickIpBusy === `${item.ip}:block`"
                  @click="quickRuleForIp(item.ip, 'block')"
                >
                  永久拉黑
                </button>
              </div>
            </div>
          </div>
          <div v-else class="py-5 text-center text-[var(--skin-muted)]">近期无被拦截 IP</div>
        </section>
      </div>
    </div>

    <!-- ═══════════════════════════════════════════════════════ -->
    <!-- SUB-TAB 2: VISITORS (访客明细)                          -->
    <!-- ═══════════════════════════════════════════════════════ -->
    <div v-else-if="subTab === 'visitors'" class="space-y-4 min-w-0" data-testid="security-visitors-view">
      <!-- Filter Bar -->
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          <input
            v-model="filterIp"
            type="text"
            placeholder="筛选 IP 地址..."
            class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @keyup.enter="loadVisitors(true)"
          />
          <input
            v-model="filterActor"
            type="text"
            placeholder="筛选登录账号..."
            class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @keyup.enter="loadVisitors(true)"
          />
          <select
            v-model="filterModule"
            class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option v-for="m in MODULE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
          </select>
          <select
            v-model="filterStatusClass"
            class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option value="">全部状态码</option>
            <option value="2xx">2xx 成功</option>
            <option value="3xx">3xx 重定向</option>
            <option value="4xx">4xx 客户端异常</option>
            <option value="5xx">5xx 服务端异常</option>
          </select>
          <label class="inline-flex items-center gap-2 px-2 py-1.5 cursor-pointer select-none">
            <input v-model="filterBlockedOnly" type="checkbox" class="accent-[var(--skin-accent)]" />
            <span>仅看已拦截请求</span>
          </label>
        </div>

        <div class="flex flex-wrap items-center justify-between gap-2">
          <span class="text-[11px] text-[var(--skin-muted)]">
            共 {{ formatNumber(visitors?.total) }} 条访问明细
          </span>
          <div class="flex items-center gap-2">
            <button
              type="button"
              class="px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="resetVisitorFilters"
            >
              重置
            </button>
            <button
              type="button"
              class="px-3.5 py-1.5 text-white font-medium disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="visitorsLoading"
              @click="loadVisitors(true)"
            >
              {{ visitorsLoading ? "查询中..." : "查询" }}
            </button>
          </div>
        </div>
      </section>

      <div
        v-if="visitorsError"
        class="p-3 border border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-400"
        style="border-radius: var(--skin-radius-sm);"
      >
        {{ visitorsError }}
      </div>

      <!-- Visitors Table (horizontal scroll confined inside wrapper) -->
      <section
        class="border border-[var(--skin-border)] bg-[var(--skin-surface)] overflow-hidden"
        style="border-radius: var(--skin-radius);"
      >
        <div class="w-full overflow-x-auto">
          <table class="w-full min-w-[760px] text-left border-collapse">
            <thead>
              <tr class="border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[11px] text-[var(--skin-muted)]">
                <th class="px-3 py-2.5 font-medium whitespace-nowrap">时间</th>
                <th class="px-3 py-2.5 font-medium whitespace-nowrap">访客 IP / 地区</th>
                <th class="px-3 py-2.5 font-medium whitespace-nowrap">账号</th>
                <th class="px-3 py-2.5 font-medium whitespace-nowrap">请求路径与模块</th>
                <th class="px-3 py-2.5 font-medium whitespace-nowrap">状态 / 拦截</th>
                <th class="px-3 py-2.5 font-medium whitespace-nowrap text-right">快捷操作</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[var(--skin-border)]">
              <tr v-for="ev in visitors?.items ?? []" :key="ev.id" class="hover:bg-[var(--skin-surface-2)]/50">
                <td class="px-3 py-2.5 font-mono text-[11px] whitespace-nowrap text-[var(--skin-muted)]">
                  {{ formatTs(ev.ts) }}
                </td>
                <td class="px-3 py-2.5 whitespace-nowrap">
                  <div class="font-mono font-medium">{{ ev.ip }}</div>
                  <div class="text-[10.5px] text-[var(--skin-muted)]">
                    {{ ev.geo_label || "地区未知" }} · {{ ev.ua_family || ev.device_type || "未知终端" }}
                  </div>
                </td>
                <td class="px-3 py-2.5 whitespace-nowrap">
                  <span v-if="ev.actor" class="font-medium">{{ ev.actor }}</span>
                  <span v-else class="text-[var(--skin-muted)]">匿名</span>
                </td>
                <td class="px-3 py-2.5 max-w-[280px]">
                  <div class="font-mono text-[11px] truncate" :title="ev.raw_path">
                    <span class="font-semibold">{{ ev.method }}</span> {{ ev.raw_path }}
                  </div>
                  <div class="text-[10.5px] text-[var(--skin-muted)]">
                    {{ moduleLabel(ev.module) }}
                    <template v-if="ev.member_name"> · {{ ev.member_name }}</template>
                    · {{ Number(ev.latency_ms ?? 0).toFixed(1) }}ms
                  </div>
                </td>
                <td class="px-3 py-2.5 whitespace-nowrap">
                  <div class="flex items-center gap-1.5">
                    <span
                      class="px-1.5 py-0.5 text-[10.5px] font-mono rounded-full border"
                      :class="statusBadgeClass(ev.status)"
                    >
                      {{ ev.status }}
                    </span>
                    <span
                      v-if="ev.blocked_reason"
                      class="px-1.5 py-0.5 text-[10.5px] rounded-full border border-rose-500/30 bg-rose-500/10 text-rose-600 dark:text-rose-400"
                    >
                      {{ blockedReasonLabel(ev.blocked_reason) }}
                    </span>
                  </div>
                </td>
                <td class="px-3 py-2.5 whitespace-nowrap text-right">
                  <div class="inline-flex items-center gap-1">
                    <button
                      type="button"
                      class="px-2 py-1 border border-emerald-500/35 text-emerald-600 dark:text-emerald-400 bg-[var(--skin-surface)]"
                      style="border-radius: var(--skin-radius-sm);"
                      :disabled="quickIpBusy === `${ev.ip}:allow`"
                      @click="quickRuleForIp(ev.ip, 'allow')"
                    >
                      加白
                    </button>
                    <button
                      type="button"
                      class="px-2 py-1 border border-rose-500/35 text-rose-600 dark:text-rose-400 bg-[var(--skin-surface)]"
                      style="border-radius: var(--skin-radius-sm);"
                      :disabled="quickIpBusy === `${ev.ip}:block`"
                      @click="quickRuleForIp(ev.ip, 'block')"
                    >
                      封禁
                    </button>
                  </div>
                </td>
              </tr>
              <tr v-if="!visitorsLoading && !(visitors?.items?.length)">
                <td colspan="6" class="px-4 py-8 text-center text-[var(--skin-muted)]">
                  暂无符合筛选条件的访客记录
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="px-4 py-2.5 border-t border-[var(--skin-border)] flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <span class="text-[var(--skin-muted)]">
            第 {{ visitorPage }} / {{ totalVisitorPages }} 页（共 {{ formatNumber(visitors?.total) }} 条）
          </span>
          <div class="flex items-center gap-2">
            <button
              type="button"
              class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] disabled:opacity-45"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="visitorPage <= 1 || visitorsLoading"
              @click="changeVisitorPage(visitorPage - 1)"
            >
              上一页
            </button>
            <button
              type="button"
              class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] disabled:opacity-45"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="visitorPage >= totalVisitorPages || visitorsLoading"
              @click="changeVisitorPage(visitorPage + 1)"
            >
              下一页
            </button>
          </div>
        </div>
      </section>
    </div>

    <!-- ═══════════════════════════════════════════════════════ -->
    <!-- SUB-TAB 3: RULES & BANS (封禁与名单)                    -->
    <!-- ═══════════════════════════════════════════════════════ -->
    <div v-else-if="subTab === 'rules'" class="space-y-5 min-w-0" data-testid="security-rules-view">
      <!-- Add Rule Form -->
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Plus class="w-4 h-4" />
          新增 IP / CIDR 黑白名单规则
        </h3>
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">IP 或 CIDR 网段</label>
            <input
              v-model="newRuleCidr"
              data-test="rule-cidr-input"
              type="text"
              placeholder="例如 198.51.100.77 或 203.0.113.0/24"
              class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">规则动作</label>
            <select
              v-model="newRuleAction"
              data-test="rule-action-select"
              class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            >
              <option value="block">封禁拦截 (block)</option>
              <option value="allow">放行白名单 (allow)</option>
            </select>
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">有效期（分钟，留空永久）</label>
            <input
              v-model="newRuleExpireMinutes"
              data-test="rule-expire-input"
              type="number"
              min="1"
              placeholder="留空表示永久生效"
              class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">备注说明</label>
            <input
              v-model="newRuleNote"
              data-test="rule-note-input"
              type="text"
              placeholder="用途或来源说明"
              class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            />
          </div>
        </div>

        <div v-if="ruleFormError" class="text-[11px] text-rose-600 dark:text-rose-400">
          {{ ruleFormError }}
        </div>

        <div class="flex justify-end">
          <button
            type="button"
            data-test="rule-submit-btn"
            class="px-4 py-1.5 text-white font-medium disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="ruleSubmitting"
            @click="submitNewRule"
          >
            {{ ruleSubmitting ? "提交中..." : "添加规则" }}
          </button>
        </div>
      </section>

      <div
        v-if="rulesError"
        class="p-3 border border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-400"
        style="border-radius: var(--skin-radius-sm);"
      >
        {{ rulesError }}
      </div>

      <!-- Active Auto Bans -->
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Ban class="w-4 h-4 text-rose-500" />
            自动封禁列表（{{ bans.length }}）
          </h3>
          <button
            type="button"
            class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="rulesLoading"
            @click="loadRulesAndBans"
          >
            刷新
          </button>
        </div>

        <div v-if="bans.length" class="space-y-2">
          <div
            v-for="b in bans"
            :key="b.ip"
            class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="min-w-0 space-y-0.5">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-mono font-semibold">{{ b.ip }}</span>
                <span class="px-2 py-0.5 text-[10.5px] rounded-full border border-rose-500/30 bg-rose-500/10 text-rose-600 dark:text-rose-400">
                  {{ blockedReasonLabel(b.reason) }} · 命中 {{ b.hit_count }} 次
                </span>
                <span class="px-2 py-0.5 text-[10.5px] rounded-full border border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300 font-mono">
                  剩余 {{ formatCountdown(b.expires_at) }}
                </span>
              </div>
              <div class="text-[11px] text-[var(--skin-muted)] break-all">
                最近路径：<span class="font-mono">{{ b.last_path || "—" }}</span>
                <template v-if="b.sample_ua"> · UA: {{ b.sample_ua }}</template>
              </div>
            </div>
            <button
              type="button"
              :data-release-ban="b.ip"
              class="inline-flex items-center gap-1 px-3 py-1.5 border border-emerald-500/35 text-emerald-600 dark:text-emerald-400 bg-[var(--skin-surface)] disabled:opacity-50 shrink-0"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="banBusyIp === b.ip"
              @click="releaseBan(b.ip)"
            >
              <Unlock class="w-3.5 h-3.5" />
              <span>{{ banBusyIp === b.ip ? "解封中..." : "解封" }}</span>
            </button>
          </div>
        </div>
        <div v-else class="py-4 text-center text-[var(--skin-muted)]">
          当前无生效中的自动封禁 IP
        </div>
      </section>

      <!-- Manual Rules List -->
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Lock class="w-4 h-4" />
          黑白名单规则（{{ rules.length }}）
        </h3>

        <div v-if="rules.length" class="space-y-2">
          <div
            v-for="r in rules"
            :key="r.id"
            class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="min-w-0 space-y-0.5">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-mono font-semibold">{{ r.cidr_or_ip }}</span>
                <span
                  class="px-2 py-0.5 text-[10.5px] rounded-full border font-medium"
                  :class="
                    r.action === 'allow'
                      ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
                      : 'border-rose-500/30 bg-rose-500/10 text-rose-600 dark:text-rose-400'
                  "
                >
                  {{ r.action === "allow" ? "✓ 白名单放行" : "✕ 黑名单封禁" }}
                </span>
                <span class="text-[11px] font-mono text-[var(--skin-muted)]">
                  {{ r.expires_at ? `到期 ${formatTs(r.expires_at)}` : "永久生效" }}
                </span>
              </div>
              <div class="text-[11px] text-[var(--skin-muted)]">
                {{ r.note || "无备注" }}
                <template v-if="r.created_by"> · 创建人：{{ r.created_by }}</template>
                · {{ formatTs(r.created_at) }}
              </div>
            </div>
            <button
              type="button"
              :data-delete-rule="r.id"
              class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-rose-500/30 text-rose-600 dark:text-rose-400 bg-[var(--skin-surface)] disabled:opacity-50 shrink-0"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="ruleBusyId === r.id"
              @click="removeRule(r.id, r.cidr_or_ip)"
            >
              <Trash2 class="w-3.5 h-3.5" />
              <span>删除</span>
            </button>
          </div>
        </div>
        <div v-else class="py-4 text-center text-[var(--skin-muted)]">
          暂无手动配置的黑白名单规则
        </div>
      </section>
    </div>

    <!-- ═══════════════════════════════════════════════════════ -->
    <!-- SUB-TAB 4: USERS & PERMISSIONS (用户权限)               -->
    <!-- ═══════════════════════════════════════════════════════ -->
    <div v-else-if="subTab === 'users'" class="min-w-0" data-testid="security-users-view">
      <AdminUsersPanel />
    </div>

    <!-- ═══════════════════════════════════════════════════════ -->
    <!-- SUB-TAB 5: DIAGNOSTIC & POLICY (代理诊断与策略)          -->
    <!-- ═══════════════════════════════════════════════════════ -->
    <div v-else class="space-y-5 min-w-0" data-testid="security-diagnostic-view">
      <!-- Real IP Diagnostic Card -->
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold">当前请求真实 IP 链路自检</h3>
          <button
            type="button"
            data-test="refresh-diag-btn"
            class="inline-flex items-center gap-1.5 px-3 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="diagLoading"
            @click="loadDiagnostic"
          >
            <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': diagLoading }" />
            <span>{{ diagLoading ? "自检中..." : "刷新诊断" }}</span>
          </button>
        </div>

        <div v-if="diagError" class="text-rose-600 dark:text-rose-400">{{ diagError }}</div>

        <div v-if="diag" class="space-y-3">
          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
            <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
              <div class="text-[11px] text-[var(--skin-muted)]">最终采信真实 IP</div>
              <div class="font-mono font-semibold text-sm mt-1 break-all">{{ diag.resolved_ip || "—" }}</div>
              <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">
                来源：<span class="font-mono">{{ diag.resolution_source }}</span>
                <template v-if="diag.geo_label"> · {{ diag.geo_label }}</template>
              </div>
            </div>

            <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
              <div class="text-[11px] text-[var(--skin-muted)]">底层对端 IP (Peer)</div>
              <div class="font-mono font-semibold text-sm mt-1 break-all">{{ diag.peer_ip || "—" }}</div>
              <div class="mt-1">
                <span
                  class="px-2 py-0.5 text-[10.5px] rounded-full border"
                  :class="
                    diag.peer_trusted
                      ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
                      : 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300'
                  "
                >
                  {{ diag.peer_trusted ? "✓ 命中可信代理段" : "! 非可信对端（未展开转发头）" }}
                </span>
              </div>
            </div>

            <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
              <div class="text-[11px] text-[var(--skin-muted)]">反代共享密钥校验</div>
              <div class="mt-1.5 flex flex-wrap gap-1.5">
                <span
                  class="px-2 py-0.5 text-[10.5px] rounded-full border"
                  :class="
                    !diag.secret_configured
                      ? 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'
                      : diag.secret_matched
                        ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
                        : 'border-rose-500/30 bg-rose-500/10 text-rose-600 dark:text-rose-400'
                  "
                >
                  {{
                    !diag.secret_configured
                      ? "未配置 WEBUI_PROXY_SECRET"
                      : diag.secret_matched
                        ? "✓ 已配置且已匹配"
                        : "✕ 已配置但未匹配"
                  }}
                </span>
              </div>
            </div>

            <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
              <div class="text-[11px] text-[var(--skin-muted)]">转发请求头快照</div>
              <div v-if="diag.raw_headers && Object.keys(diag.raw_headers).length" class="mt-1 space-y-0.5 font-mono text-[10.5px]">
                <div v-for="(val, key) in diag.raw_headers" :key="key" class="truncate" :title="`${key}: ${val}`">
                  <span class="text-[var(--skin-muted)]">{{ key }}:</span> {{ val }}
                </div>
              </div>
              <div v-else class="text-[11px] text-[var(--skin-muted)] mt-1">无转发头（直连）</div>
            </div>
          </div>

          <div v-if="diag.warnings?.length" class="space-y-1.5">
            <div
              v-for="(w, idx) in diag.warnings"
              :key="idx"
              class="px-3 py-2 border border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300 flex items-start gap-2"
              style="border-radius: var(--skin-radius-sm);"
            >
              <AlertTriangle class="w-4 h-4 shrink-0 mt-0.5" />
              <span>{{ w }}</span>
            </div>
          </div>
        </div>
      </section>

      <!-- Security Policy Config Form (bound to adminStore.config.security -> AdminSaveBar) -->
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-4"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold">安全防护与代理策略（修改后由底部保存栏原子提交）</h3>
          <span class="text-[11px] text-[var(--skin-muted)]">配置键：config.security</span>
        </div>

        <div class="flex flex-wrap gap-4">
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              :checked="secCfg.enabled !== false"
              class="accent-[var(--skin-accent)]"
              @change="setSecurityTopBool('enabled', ($event.target as HTMLInputElement).checked)"
            />
            <span>启用 IP 安全防护与拦截</span>
          </label>
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              :checked="secCfg.analytics_enabled !== false"
              class="accent-[var(--skin-accent)]"
              @change="setSecurityTopBool('analytics_enabled', ($event.target as HTMLInputElement).checked)"
            />
            <span>启用访客访问分析采集</span>
          </label>
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              :checked="secCfg.daily_summary_stats !== false"
              class="accent-[var(--skin-accent)]"
              @change="setSecurityTopBool('daily_summary_stats', ($event.target as HTMLInputElement).checked)"
            />
            <span>每日汇总附带访客安全简报</span>
          </label>
        </div>

        <!-- IP Resolution -->
        <div class="pt-3 border-t border-[var(--skin-border)] space-y-3">
          <div class="text-xs font-semibold">真实 IP 解析策略</div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">header_mode</label>
              <select
                data-test="sec-header-mode"
                :value="String(ipResCfg.header_mode || 'auto')"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @change="setSecurityNested('ip_resolution', 'header_mode', ($event.target as HTMLSelectElement).value)"
              >
                <option value="auto">auto（自动优先）</option>
                <option value="x_forwarded_for">x_forwarded_for</option>
                <option value="x_real_ip">x_real_ip</option>
                <option value="cf_connecting_ip">cf_connecting_ip</option>
              </select>
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">trusted_hops（跳过反代跳数）</label>
              <input
                type="number"
                min="1"
                :value="Number(ipResCfg.trusted_hops ?? 1)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setSecurityNestedInt('ip_resolution', 'trusted_hops', ($event.target as HTMLInputElement).value, 1)"
              />
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">proxy_secret_header</label>
              <input
                type="text"
                :value="String(ipResCfg.proxy_secret_header || 'X-Proxy-Secret')"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setSecurityNested('ip_resolution', 'proxy_secret_header', ($event.target as HTMLInputElement).value)"
              />
            </div>
          </div>

          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              :checked="Boolean(ipResCfg.trust_cf_header)"
              class="accent-[var(--skin-accent)]"
              @change="setSecurityNested('ip_resolution', 'trust_cf_header', ($event.target as HTMLInputElement).checked)"
            />
            <span>信任 CF-Connecting-IP 请求头（仅在前方接入 Cloudflare 时勾选）</span>
          </label>

          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">
              trusted_proxies（可信代理 CIDR / IP，每行一条或逗号分隔）
            </label>
            <textarea
              v-model="trustedProxiesDraft"
              data-test="sec-trusted-proxies"
              rows="3"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono leading-relaxed"
              style="border-radius: var(--skin-radius-sm);"
              @focus="trustedProxiesFocused = true"
              @blur="trustedProxiesFocused = false"
              @input="updateTrustedProxies(trustedProxiesDraft)"
            />
          </div>
        </div>

        <!-- Rate Limit & Auto Ban -->
        <div class="pt-3 border-t border-[var(--skin-border)] space-y-3">
          <div class="flex flex-wrap gap-4">
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                :checked="rateCfg.enabled !== false"
                class="accent-[var(--skin-accent)]"
                @change="setSecurityNested('rate_limit', 'enabled', ($event.target as HTMLInputElement).checked)"
              />
              <span>启用速率限制</span>
            </label>
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                :checked="autoBanCfg.enabled !== false"
                class="accent-[var(--skin-accent)]"
                @change="setSecurityNested('auto_ban', 'enabled', ($event.target as HTMLInputElement).checked)"
              />
              <span>启用扫描/探测自动封禁</span>
            </label>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">API 限流阈值（次/分钟）</label>
              <input
                type="number"
                min="1"
                :value="Number(rateCfg.api_per_minute ?? 240)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setSecurityNestedInt('rate_limit', 'api_per_minute', ($event.target as HTMLInputElement).value, 1)"
              />
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">登录接口限流（次/分钟）</label>
              <input
                type="number"
                min="1"
                :value="Number(rateCfg.auth_per_minute ?? 20)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setSecurityNestedInt('rate_limit', 'auth_per_minute', ($event.target as HTMLInputElement).value, 1)"
              />
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">自动封禁时长（秒）</label>
              <input
                type="number"
                min="1"
                :value="Number(autoBanCfg.ban_seconds ?? 1800)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setSecurityNestedInt('auto_ban', 'ban_seconds', ($event.target as HTMLInputElement).value, 1)"
              />
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">高频扫描阈值（次）</label>
              <input
                type="number"
                min="1"
                :value="Number(autoBanCfg.scan_threshold ?? 30)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setSecurityNestedInt('auto_ban', 'scan_threshold', ($event.target as HTMLInputElement).value, 1)"
              />
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">敏感路径探测阈值（次）</label>
              <input
                type="number"
                min="1"
                :value="Number(autoBanCfg.probe_threshold ?? 5)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setSecurityNestedInt('auto_ban', 'probe_threshold', ($event.target as HTMLInputElement).value, 1)"
              />
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">访问明细保留天数</label>
              <input
                type="number"
                min="1"
                :value="Number(retentionCfg.detail_days ?? 30)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setSecurityNestedInt('retention', 'detail_days', ($event.target as HTMLInputElement).value, 1)"
              />
            </div>
          </div>
        </div>

        <!-- Lightweight Pre-Routing WAF -->
        <div class="pt-3 border-t border-[var(--skin-border)] space-y-3" data-testid="security-waf-policy">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="text-xs font-semibold">轻量 WAF 前置防护</div>
            <span class="text-[11px] text-[var(--skin-muted)]">
              已登录用户、内网与白名单默认豁免，零误伤正常浏览与搜索
            </span>
          </div>
          <div class="flex flex-wrap gap-4">
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                data-test="sec-waf-enabled"
                :checked="wafCfg.enabled !== false"
                class="accent-[var(--skin-accent)]"
                @change="setSecurityNested('waf', 'enabled', ($event.target as HTMLInputElement).checked)"
              />
              <span>启用前置 WAF 规则（SSRF / 路径穿越 / 敏感探测 / 注入）</span>
            </label>
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                data-test="sec-waf-auto-ban"
                :checked="wafCfg.auto_ban_on_hit !== false"
                class="accent-[var(--skin-accent)]"
                @change="setSecurityNested('waf', 'auto_ban_on_hit', ($event.target as HTMLInputElement).checked)"
              />
              <span>命中 WAF 规则自动封禁 IP</span>
            </label>
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                data-test="sec-waf-scanner-ua"
                :checked="wafCfg.block_scanner_ua !== false"
                class="accent-[var(--skin-accent)]"
                @change="setSecurityNested('waf', 'block_scanner_ua', ($event.target as HTMLInputElement).checked)"
              />
              <span>拦截常见漏洞扫描器 User-Agent</span>
            </label>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">WAF 处置模式</label>
              <select
                data-test="sec-waf-mode"
                :value="String(wafCfg.mode || 'block')"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @change="setSecurityNested('waf', 'mode', ($event.target as HTMLSelectElement).value)"
              >
                <option value="block">block（立即拦截 403）</option>
                <option value="observe">observe（仅记审计放行）</option>
              </select>
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">命中几枪触发封禁</label>
              <input
                type="number"
                min="1"
                data-test="sec-waf-threshold"
                :value="Number(wafCfg.ban_threshold ?? 1)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setSecurityNestedInt('waf', 'ban_threshold', ($event.target as HTMLInputElement).value, 1)"
              />
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">WAF 自动封禁时长（秒）</label>
              <input
                type="number"
                min="1"
                data-test="sec-waf-ban-seconds"
                :value="Number(wafCfg.ban_seconds ?? 1800)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setSecurityNestedInt('waf', 'ban_seconds', ($event.target as HTMLInputElement).value, 1)"
              />
            </div>
          </div>
        </div>

        <!-- GeoIP Country Blocking -->
        <div class="pt-3 border-t border-[var(--skin-border)] space-y-3" data-testid="security-geoblock-policy">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="text-xs font-semibold">按国家 / 地区封禁（离线 GeoIP）</div>
            <span class="text-[11px] text-[var(--skin-muted)]">
              白名单与内网始终优先放行；开启国家封禁前请确认自己未挂对应地区代理
            </span>
          </div>
          <div class="flex flex-wrap gap-4">
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                data-test="sec-geoblock-enabled"
                :checked="Boolean(geoBlockCfg.enabled)"
                class="accent-[var(--skin-accent)]"
                @change="setSecurityNested('geo_block', 'enabled', ($event.target as HTMLInputElement).checked)"
              />
              <span>启用按国家 / 地区访问拦截</span>
            </label>
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                data-test="sec-geoblock-exempt-auth"
                :checked="geoBlockCfg.exempt_authenticated !== false"
                class="accent-[var(--skin-accent)]"
                @change="setSecurityNested('geo_block', 'exempt_authenticated', ($event.target as HTMLInputElement).checked)"
              />
              <span>豁免已登录用户（仍允许海外登录账号访问）</span>
            </label>
          </div>
          <div class="space-y-2">
            <div class="text-[11px] text-[var(--skin-muted)]">常用国家 / 地区快捷勾选：</div>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="item in COMMON_COUNTRY_PRESETS"
                :key="item.code"
                type="button"
                :data-geo-country="item.code"
                class="px-2.5 py-1 border text-[11px] transition"
                style="border-radius: var(--skin-radius-sm);"
                :class="
                  blockedCountryList.includes(item.code)
                    ? 'border-rose-500/45 bg-rose-500/15 text-rose-600 dark:text-rose-300 font-semibold'
                    : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
                "
                @click="toggleBlockedCountry(item.code)"
              >
                {{ item.code }} {{ item.name }}
              </button>
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">
                已封禁国家 / 地区代码（2 位 ISO 代码，逗号或空格分隔，如 JP, US）
              </label>
              <input
                v-model="blockedCountriesDraft"
                data-test="sec-geo-countries"
                type="text"
                placeholder="留空不封禁任何国家；例如 JP, TR"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono uppercase"
                style="border-radius: var(--skin-radius-sm);"
                @focus="blockedCountriesFocused = true"
                @blur="blockedCountriesFocused = false"
                @input="updateBlockedCountries(blockedCountriesDraft)"
              />
            </div>
          </div>
        </div>

        <!-- Alerts -->
        <div class="pt-3 border-t border-[var(--skin-border)] space-y-3">
          <div class="flex flex-wrap gap-4">
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                :checked="alertsCfg.enabled !== false"
                class="accent-[var(--skin-accent)]"
                @change="setSecurityNested('alerts', 'enabled', ($event.target as HTMLInputElement).checked)"
              />
              <span>启用安全事件推送告警</span>
            </label>
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                :checked="alertsCfg.on_auto_ban !== false"
                class="accent-[var(--skin-accent)]"
                @change="setSecurityNested('alerts', 'on_auto_ban', ($event.target as HTMLInputElement).checked)"
              />
              <span>自动封禁触发时告警</span>
            </label>
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                :checked="alertsCfg.on_admin_new_ip !== false"
                class="accent-[var(--skin-accent)]"
                @change="setSecurityNested('alerts', 'on_admin_new_ip', ($event.target as HTMLInputElement).checked)"
              />
              <span>管理员新 IP 登录告警</span>
            </label>
          </div>
        </div>
      </section>

      <!-- Write-only WEBUI_PROXY_SECRET Management -->
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <KeyRound class="w-4 h-4" />
            反代共享密钥（WEBUI_PROXY_SECRET，只写不回显）
          </h3>
          <span
            class="px-2 py-0.5 text-[10.5px] rounded-full border"
            :class="
              diag?.secret_configured
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
                : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]'
            "
          >
            {{ diag?.secret_configured ? "✓ 已配置" : "未配置" }}
          </span>
        </div>
        <p class="text-[11px] text-[var(--skin-muted)]">
          启用后仅当反向代理同时发送匹配的
          <span class="font-mono">{{ String(ipResCfg.proxy_secret_header || "X-Proxy-Secret") }}</span>
          请求头时，后端才采信转发 IP，防止局域网/frp 旁路伪造。密钥仅写入服务端
          <span class="font-mono">.env</span>，绝不回显或存入浏览器存储。
        </p>
        <div class="flex flex-wrap items-center gap-2">
          <div class="relative flex-1 min-w-[220px]">
            <input
              v-model="proxySecretInput"
              data-test="proxy-secret-input"
              :type="proxySecretShow ? 'text' : 'password'"
              autocomplete="new-password"
              placeholder="输入新的 WEBUI_PROXY_SECRET（提交后清空）"
              class="w-full pl-3 pr-9 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
            />
            <button
              type="button"
              class="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
              :aria-label="proxySecretShow ? '隐藏密钥' : '显示密钥'"
              @click="proxySecretShow = !proxySecretShow"
            >
              <EyeOff v-if="proxySecretShow" class="w-4 h-4" />
              <Eye v-else class="w-4 h-4" />
            </button>
          </div>
          <button
            type="button"
            data-test="proxy-secret-submit"
            class="px-3.5 py-1.5 text-white font-medium disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="proxySecretBusy"
            @click="saveProxySecret"
          >
            {{ proxySecretBusy ? "写入中..." : "保存代理密钥" }}
          </button>
          <button
            v-if="diag?.secret_configured"
            type="button"
            class="px-3 py-1.5 border border-rose-500/30 text-rose-600 dark:text-rose-400 bg-[var(--skin-surface-2)] disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="proxySecretBusy"
            @click="clearProxySecret"
          >
            清除密钥
          </button>
        </div>
        <div
          v-if="proxySecretMsg"
          class="text-[11px]"
          :class="proxySecretMsg.type === 'ok' ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'"
        >
          {{ proxySecretMsg.text }}
        </div>
      </section>

      <!-- Collapsible GCP Lucky + frps Configuration Reference -->
      <section
        class="border border-[var(--skin-border)] bg-[var(--skin-surface)] overflow-hidden"
        style="border-radius: var(--skin-radius);"
      >
        <button
          type="button"
          class="w-full px-4 py-3 flex items-center justify-between gap-2 text-left font-semibold hover:bg-[var(--skin-surface-2)]/60 transition"
          :aria-expanded="guideOpen"
          @click="guideOpen = !guideOpen"
        >
          <span>《GCP Lucky + frps 配置参考》</span>
          <ChevronUp v-if="guideOpen" class="w-4 h-4 text-[var(--skin-muted)]" />
          <ChevronDown v-else class="w-4 h-4 text-[var(--skin-muted)]" />
        </button>
        <div v-if="guideOpen" class="px-4 pb-4 pt-1 border-t border-[var(--skin-border)] space-y-2.5 text-[11px] leading-relaxed">
          <p class="text-[var(--skin-muted)]">
            典型链路：公网访客 → GCP Lucky（TLS 终结 + 反代）→ frps / frpc 内网穿透 → NAS Docker WebUI。
          </p>
          <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono whitespace-pre-wrap break-all" style="border-radius: var(--skin-radius-sm);">
# 1. Lucky 反向代理自定义请求头
X-Real-IP: $remote_addr
X-Forwarded-For: $proxy_add_x_forwarded_for
X-Forwarded-Proto: https
X-Proxy-Secret: &lt;与上方 WEBUI_PROXY_SECRET 一致&gt;

# 2. 若 frpc 仅转发 HTTP 到 NAS：
#    - trusted_proxies 保留内网/frps 网段（如 127.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16）
#    - trusted_hops 设为 1（若中间多加了一层 Nginx/Caddy 则设为 2）
#    - header_mode 建议 auto 或 x_forwarded_for
          </div>
        </div>
      </section>
    </div>
  </div>
</template>
