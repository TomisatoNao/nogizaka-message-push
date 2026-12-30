<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import NumberFlow from "@number-flow/vue";
import { useSlidingIndicator } from "@/core/composables/useSlidingIndicator";
import {
  Activity,
  AlertTriangle,
  Ban,
  CheckCircle2,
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
  X,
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
type VisitorDays = 0 | 1 | 7 | 30 | 90;
type SecurityScope = "exclude_admin" | "archive_only" | "all";
type RankCardKey = "modules" | "active_users" | "top_members" | "geo_top" | "top_ips" | "top_blocked_ips";

const DEFAULT_RANK_LIMIT = 8;

const props = withDefaults(
  defineProps<{
    activeSubTab?: SecuritySubTab;
    hideInternalSubTabs?: boolean;
  }>(),
  {
    activeSubTab: undefined,
    hideInternalSubTabs: false,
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

const VISITOR_DAY_OPTIONS: Array<{ value: VisitorDays; label: string }> = [
  { value: 1, label: "24h" },
  { value: 7, label: "7d" },
  { value: 30, label: "30d" },
  { value: 90, label: "90d" },
  { value: 0, label: "全部" },
];

const SCOPE_OPTIONS: Array<{ value: SecurityScope; label: string }> = [
  { value: "exclude_admin", label: "排除后台" },
  { value: "archive_only", label: "仅归档站" },
  { value: "all", label: "全部请求" },
];

const BLOCK_DURATION_OPTIONS: Array<{ label: string; value: number | null }> = [
  { label: "30 分钟", value: 1800 },
  { label: "2 小时", value: 7200 },
  { label: "24 小时", value: 86400 },
  { label: "7 天", value: 604800 },
  { label: "永久封禁", value: null },
];

const ALLOW_DURATION_OPTIONS: Array<{ label: string; value: number | null }> = [
  { label: "永久生效", value: null },
  { label: "24 小时", value: 86400 },
  { label: "7 天", value: 604800 },
  { label: "30 天", value: 2592000 },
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
const secSubTabsRef = ref<HTMLElement | null>(null);
const { indicatorStyle: secSubTabStyle, indicatorReady: secSubTabReady } = useSlidingIndicator(
  secSubTabsRef,
  () => `${isSakamichiSkin.value}:${subTab.value}`,
);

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

// ── Shared Noise Filters & Session Context ──
const selectedScope = ref<SecurityScope>("exclude_admin");
const scopeSegRef = ref<HTMLElement | null>(null);
const { indicatorStyle: scopePillStyle, indicatorReady: scopePillReady } = useSlidingIndicator(
  scopeSegRef,
  () => `${subTab.value}:${selectedScope.value}`,
);
const excludePrivate = ref(true);
const sessionContext = ref<{ resolved_ip: string; peer_ip: string }>({
  resolved_ip: "",
  peer_ip: "",
});

// ── 1. Overview state ──
const selectedDays = ref<OverviewDays>(7);
const overviewLoading = ref(false);
const overviewError = ref("");
const overview = ref<SecurityOverviewResponse | null>(null);
const expandedCards = ref<Record<RankCardKey, boolean>>({
  modules: false,
  active_users: false,
  top_members: false,
  geo_top: false,
  top_ips: false,
  top_blocked_ips: false,
});

function toggleRankCard(key: RankCardKey) {
  expandedCards.value[key] = !expandedCards.value[key];
}

// ── 2. Visitors state ──
const visitorsLoading = ref(false);
const visitorsError = ref("");
const visitors = ref<SecurityVisitorsResponse | null>(null);
const visitorDays = ref<VisitorDays>(7);
const filterIp = ref("");
const filterActor = ref("");
const filterModule = ref("");
const filterStatusClass = ref("");
const filterBlockedOnly = ref(false);
const visitorPage = ref(1);
const visitorLimit = ref<20 | 50 | 100>(20);
const jumpPageInput = ref("");

// ── 3. Rules & Bans state ──
const rulesLoading = ref(false);
const rulesError = ref("");
const rules = ref<SecurityRuleItem[]>([]);
const bans = ref<SecurityAutoBanItem[]>([]);
const rulesLoadedOnce = ref(false);
const ruleSubmitting = ref(false);
const ruleBusyId = ref<number | null>(null);
const banBusyIp = ref<string | null>(null);
const quickIpBusy = ref<string | null>(null);

const quickRuleModal = ref<{
  open: boolean;
  ip: string;
  action: "block" | "allow";
  geoLabel: string;
  durationSeconds: number | null;
  note: string;
  confirmPrivate: boolean;
  error: string;
}>({
  open: false,
  ip: "",
  action: "block",
  geoLabel: "",
  durationSeconds: 7200,
  note: "",
  confirmPrivate: false,
  error: "",
});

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

// ── Geo & IP Safety Helpers ──
function formatGeoEntry(g: {
  label?: string;
  geo_country?: string;
  geo_province?: string;
  geo_city?: string;
}): string {
  const lbl = String(g.label || "").trim();
  if (lbl) return lbl;
  const parts: string[] = [];
  for (const raw of [g.geo_country, g.geo_province, g.geo_city]) {
    const val = String(raw || "").trim();
    if (val && !parts.includes(val)) parts.push(val);
  }
  return parts.join(" · ") || "未知地区";
}

function normalizeIpKey(raw: string): string {
  const text = String(raw || "").trim();
  if (!text) return "";
  return text.toLowerCase().startsWith("::ffff:") ? text.slice(7) : text;
}

function ipv4ToInt(ip: string): number | null {
  const parts = ip.split(".");
  if (parts.length !== 4) return null;
  let num = 0;
  for (const part of parts) {
    if (!/^\d{1,3}$/.test(part)) return null;
    const n = Number(part);
    if (n < 0 || n > 255) return null;
    num = (num << 8) | n;
  }
  return num >>> 0;
}

function isLoopbackIp(raw: string): boolean {
  const ip = normalizeIpKey(raw);
  if (!ip) return false;
  if (ip === "::1" || ip === "localhost") return true;
  const v4 = ipv4ToInt(ip);
  return v4 !== null && ((v4 >>> 24) & 0xff) === 127;
}

function isPrivateLanIp(raw: string): boolean {
  const ip = normalizeIpKey(raw);
  if (!ip) return false;
  if (isLoopbackIp(ip)) return true;
  const v4 = ipv4ToInt(ip);
  if (v4 !== null) {
    const b1 = (v4 >>> 24) & 0xff;
    const b2 = (v4 >>> 16) & 0xff;
    if (b1 === 10) return true;
    if (b1 === 172 && b2 >= 16 && b2 <= 31) return true;
    if (b1 === 192 && b2 === 168) return true;
    if (b1 === 169 && b2 === 254) return true;
    if (b1 === 0) return true;
    return false;
  }
  const low = ip.toLowerCase();
  if (low.includes(":")) {
    return (
      low.startsWith("fc") ||
      low.startsWith("fd") ||
      low.startsWith("fe80:") ||
      low.startsWith("fe9") ||
      low.startsWith("fea") ||
      low.startsWith("feb")
    );
  }
  return false;
}

function ipMatchesRuleTarget(rawIp: string, rawRuleTarget: string): boolean {
  const ip = normalizeIpKey(rawIp);
  const target = normalizeIpKey(rawRuleTarget);
  if (!ip || !target) return false;
  if (!target.includes("/")) return ip === target;
  const [netAddr, prefixStr] = target.split("/");
  const prefix = Number(prefixStr);
  const ipInt = ipv4ToInt(ip);
  const netInt = ipv4ToInt(netAddr);
  if (ipInt !== null && netInt !== null && Number.isInteger(prefix) && prefix >= 0 && prefix <= 32) {
    if (prefix === 0) return true;
    const mask = (0xffffffff << (32 - prefix)) >>> 0;
    return (ipInt & mask) === (netInt & mask);
  }
  return ip === netAddr;
}

interface IpSafetyInfo {
  normIp: string;
  isCurrentSession: boolean;
  isPeerGateway: boolean;
  isLoopback: boolean;
  isPrivate: boolean;
  cannotBlockReason: string;
  matchedAllowRule: SecurityRuleItem | null;
  matchedBlockRule: SecurityRuleItem | null;
  activeAutoBan: SecurityAutoBanItem | null;
}

function getIpSafetyInfo(rawIp: string): IpSafetyInfo {
  const normIp = normalizeIpKey(rawIp);
  const resolvedKey = normalizeIpKey(sessionContext.value.resolved_ip);
  const peerKey = normalizeIpKey(sessionContext.value.peer_ip);
  const isCurrentSession = Boolean(normIp && resolvedKey && normIp === resolvedKey);
  const isPeerGateway = Boolean(normIp && peerKey && normIp === peerKey);
  const isLoopback = isLoopbackIp(normIp);
  const isPrivate = isPrivateLanIp(normIp);

  let cannotBlockReason = "";
  if (isLoopback) {
    cannotBlockReason = "回环地址不可封禁";
  } else if (isCurrentSession) {
    cannotBlockReason = "当前管理员会话 IP，禁止封禁以防自锁";
  } else if (isPeerGateway) {
    cannotBlockReason = "当前反代/网关连接 IP，禁止封禁以防失联";
  }

  const now = nowSec.value;
  let matchedAllowRule: SecurityRuleItem | null = null;
  let matchedBlockRule: SecurityRuleItem | null = null;
  for (const r of rules.value) {
    if (r.expires_at != null && r.expires_at <= now) continue;
    if (!ipMatchesRuleTarget(normIp, r.cidr_or_ip)) continue;
    if (r.action === "allow" && !matchedAllowRule) matchedAllowRule = r;
    if (r.action === "block" && !matchedBlockRule) matchedBlockRule = r;
  }
  const activeAutoBan =
    bans.value.find((b) => b.expires_at > now && normalizeIpKey(b.ip) === normIp) ?? null;

  return {
    normIp,
    isCurrentSession,
    isPeerGateway,
    isLoopback,
    isPrivate,
    cannotBlockReason,
    matchedAllowRule,
    matchedBlockRule,
    activeAutoBan,
  };
}

const modalSafetyInfo = computed(() => getIpSafetyInfo(quickRuleModal.value.ip));

// ── Responsive Dual-Y-Axis SVG Trend Chart Geometry ──
interface TrendPoint {
  key: string;
  label: string;
  fullLabel: string;
  pv: number;
  uv: number;
  blocked: number;
  err4xx: number;
  err5xx: number;
}

const trendSeries = computed<TrendPoint[]>(() => {
  const tr = overview.value?.trend;
  if (!tr) return [];
  if (selectedDays.value === 1 && Array.isArray(tr.hourly) && tr.hourly.length > 0) {
    return tr.hourly.map((h) => ({
      key: h.hour_key,
      label: h.hour_key.slice(-5),
      fullLabel: h.hour_key,
      pv: Number(h.pv ?? 0),
      uv: Number(h.unique_ips ?? 0),
      blocked: Number(h.blocked_count ?? 0),
      err4xx: Number(h.error_4xx ?? 0),
      err5xx: Number(h.error_5xx ?? 0),
    }));
  }
  if (Array.isArray(tr.daily) && tr.daily.length > 0) {
    return tr.daily.map((d) => ({
      key: d.date_key,
      label: d.date_key.slice(5),
      fullLabel: d.date_key,
      pv: Number(d.pv ?? 0),
      uv: Number(d.uv ?? 0),
      blocked: Number(d.blocked_count ?? 0),
      err4xx: Number(d.error_4xx ?? 0),
      err5xx: Number(d.error_5xx ?? 0),
    }));
  }
  if (Array.isArray(tr.hourly) && tr.hourly.length > 0) {
    return tr.hourly.map((h) => ({
      key: h.hour_key,
      label: h.hour_key.slice(-5),
      fullLabel: h.hour_key,
      pv: Number(h.pv ?? 0),
      uv: Number(h.unique_ips ?? 0),
      blocked: Number(h.blocked_count ?? 0),
      err4xx: Number(h.error_4xx ?? 0),
      err5xx: Number(h.error_5xx ?? 0),
    }));
  }
  return [];
});

const chartContainerRef = ref<HTMLElement | null>(null);
const chartWidth = ref(960);
const hoveredChartIdx = ref<number | null>(null);
let chartResizeObserver: ResizeObserver | null = null;

const CHART_H = 220;
const PAD_L = 46;
const PAD_R = 44;
const PAD_T = 22;
const PAD_B = 28;

function niceAxisMax(rawMax: number): number {
  const safe = Math.max(1, Math.ceil(rawMax));
  if (safe <= 4) return 4;
  const padded = Math.ceil(safe * 1.15);
  return padded % 2 === 0 ? padded : padded + 1;
}

const chartGeometry = computed(() => {
  const pts = trendSeries.value;
  const width = Math.max(320, chartWidth.value);
  const innerW = Math.max(80, width - PAD_L - PAD_R);
  const innerH = CHART_H - PAD_T - PAD_B;
  const baseY = PAD_T + innerH;

  if (!pts.length) {
    return {
      width,
      innerH,
      baseY,
      maxPv: 10,
      midPv: 5,
      maxBlocked: 4,
      midBlocked: 2,
      pvPolyline: "",
      pvArea: "",
      blockedPolyline: "",
      coords: [] as Array<
        TrendPoint & { x: number; yPv: number; yBlocked: number; stripX: number; stripW: number }
      >,
      xTicks: [] as Array<{ x: number; label: string }>,
    };
  }

  const maxPv = niceAxisMax(Math.max(1, ...pts.map((p) => p.pv)));
  const midPv = Math.round(maxPv / 2);
  const maxBlocked = niceAxisMax(Math.max(1, ...pts.map((p) => p.blocked)));
  const midBlocked = Math.round(maxBlocked / 2);

  const stepW = pts.length > 1 ? innerW / (pts.length - 1) : innerW;
  const coords = pts.map((p, idx) => {
    const x = pts.length === 1 ? PAD_L + innerW / 2 : PAD_L + (idx / (pts.length - 1)) * innerW;
    const yPv = baseY - (p.pv / maxPv) * innerH;
    const yBlocked = baseY - (p.blocked / maxBlocked) * innerH;
    const halfStep = Math.max(8, stepW / 2);
    const stripX = pts.length === 1 ? PAD_L : Math.max(PAD_L, x - halfStep);
    const stripRight = pts.length === 1 ? PAD_L + innerW : Math.min(width - PAD_R, x + halfStep);
    return {
      ...p,
      x: Number(x.toFixed(1)),
      yPv: Number(yPv.toFixed(1)),
      yBlocked: Number(yBlocked.toFixed(1)),
      stripX: Number(stripX.toFixed(1)),
      stripW: Number(Math.max(8, stripRight - stripX).toFixed(1)),
    };
  });

  const pvPolyline = coords.map((c) => `${c.x},${c.yPv}`).join(" ");
  const blockedPolyline = coords.map((c) => `${c.x},${c.yBlocked}`).join(" ");
  const pvArea =
    coords.length > 1
      ? `${coords[0].x},${baseY} ${pvPolyline} ${coords[coords.length - 1].x},${baseY}`
      : "";

  const maxTicks = Math.max(3, Math.min(pts.length, Math.floor(innerW / 72)));
  const tickSet = new Set<number>();
  if (coords.length <= maxTicks) {
    coords.forEach((_, idx) => tickSet.add(idx));
  } else {
    tickSet.add(0);
    tickSet.add(coords.length - 1);
    const segments = maxTicks - 1;
    for (let s = 1; s < segments; s++) {
      const idx = Math.round((s * (coords.length - 1)) / segments);
      if (coords[coords.length - 1].x - coords[idx].x >= 52 && coords[idx].x - coords[0].x >= 52) {
        tickSet.add(idx);
      }
    }
  }
  const xTicks = Array.from(tickSet)
    .sort((a, b) => a - b)
    .map((i) => ({ x: coords[i].x, label: coords[i].label }));

  return {
    width,
    innerH,
    baseY,
    maxPv,
    midPv,
    maxBlocked,
    midBlocked,
    pvPolyline,
    pvArea,
    blockedPolyline,
    coords,
    xTicks,
  };
});

const hoveredChartPoint = computed(() => {
  if (hoveredChartIdx.value === null) return null;
  return chartGeometry.value.coords[hoveredChartIdx.value] ?? null;
});

const hoveredTooltipStyle = computed(() => {
  const pt = hoveredChartPoint.value;
  if (!pt) return {};
  const pct = (pt.x / chartGeometry.value.width) * 100;
  const alignRight = pct > 64;
  return alignRight
    ? { right: `${Math.max(2, 100 - pct + 2).toFixed(1)}%`, top: "8px" }
    : { left: `${Math.min(70, pct + 2).toFixed(1)}%`, top: "8px" };
});

const maxModuleHits = computed(() => {
  const mods = overview.value?.modules ?? [];
  return Math.max(1, ...mods.map((m) => Number(m.hits ?? 0)));
});

const totalVisitorPages = computed(() => {
  const total = visitors.value?.total ?? 0;
  return Math.max(1, Math.ceil(total / visitorLimit.value));
});

const isOverviewEmptyWithFilters = computed(() => {
  if (!overview.value) return false;
  const hasTraffic =
    Number(overview.value.summary?.pv ?? 0) > 0 ||
    Number(overview.value.summary?.blocked_count ?? 0) > 0 ||
    (overview.value.top_ips?.length ?? 0) > 0;
  return !hasTraffic && (selectedScope.value !== "all" || excludePrivate.value);
});

const hasActiveDenoiseFilters = computed(
  () => selectedScope.value !== "all" || excludePrivate.value,
);

// ── Ranked Card Slice Helpers ──
const visibleModules = computed(() => {
  const list = overview.value?.modules ?? [];
  return expandedCards.value.modules ? list : list.slice(0, DEFAULT_RANK_LIMIT);
});
const visibleActiveUsers = computed(() => {
  const list = overview.value?.active_users ?? [];
  return expandedCards.value.active_users ? list : list.slice(0, DEFAULT_RANK_LIMIT);
});
const visibleTopMembers = computed(() => {
  const list = overview.value?.top_members ?? [];
  return expandedCards.value.top_members ? list : list.slice(0, DEFAULT_RANK_LIMIT);
});
const visibleGeoTop = computed(() => {
  const list = overview.value?.geo_top ?? [];
  return expandedCards.value.geo_top ? list : list.slice(0, DEFAULT_RANK_LIMIT);
});
const visibleTopIps = computed(() => {
  const list = overview.value?.top_ips ?? [];
  return expandedCards.value.top_ips ? list : list.slice(0, DEFAULT_RANK_LIMIT);
});
const visibleTopBlockedIps = computed(() => {
  const list = overview.value?.top_blocked_ips ?? [];
  return expandedCards.value.top_blocked_ips ? list : list.slice(0, DEFAULT_RANK_LIMIT);
});

// ── API Loaders ──
function applySessionContext(ctx?: { resolved_ip?: string; peer_ip?: string } | null) {
  if (!ctx) return;
  if (ctx.resolved_ip || ctx.peer_ip) {
    sessionContext.value = {
      resolved_ip: String(ctx.resolved_ip || sessionContext.value.resolved_ip || ""),
      peer_ip: String(ctx.peer_ip || sessionContext.value.peer_ip || ""),
    };
  }
}

async function loadOverview() {
  overviewLoading.value = true;
  overviewError.value = "";
  hoveredChartIdx.value = null;
  try {
    const params = new URLSearchParams();
    params.set("days", String(selectedDays.value));
    params.set("scope", selectedScope.value);
    params.set("exclude_private", excludePrivate.value ? "true" : "false");
    const res = await apiRequest<SecurityOverviewResponse>(
      `/api/security/overview?${params.toString()}`,
    );
    overview.value = res;
    applySessionContext(res.session_context);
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
    params.set("limit", String(visitorLimit.value));
    params.set("days", String(visitorDays.value));
    params.set("scope", selectedScope.value);
    params.set("exclude_private", excludePrivate.value ? "true" : "false");
    if (filterIp.value.trim()) params.set("ip", filterIp.value.trim());
    if (filterActor.value.trim()) params.set("actor", filterActor.value.trim());
    if (filterModule.value) params.set("module", filterModule.value);
    if (filterStatusClass.value) params.set("status_class", filterStatusClass.value);
    if (filterBlockedOnly.value) params.set("blocked_only", "true");
    const res = await apiRequest<SecurityVisitorsResponse>(
      `/api/security/visitors?${params.toString()}`,
    );
    visitors.value = res;
    applySessionContext(res.session_context);
  } catch (err) {
    visitorsError.value = extractApiError(err);
  } finally {
    visitorsLoading.value = false;
  }
}

async function loadRulesAndBans(opts: { silent?: boolean } = {}) {
  if (!opts.silent) {
    rulesLoading.value = true;
    rulesError.value = "";
  }
  try {
    const [rRes, bRes] = await Promise.all([
      apiRequest<SecurityRulesResponse>("/api/security/rules"),
      apiRequest<SecurityBansResponse>("/api/security/bans"),
    ]);
    rules.value = rRes.rules ?? [];
    bans.value = bRes.bans ?? [];
    rulesLoadedOnce.value = true;
  } catch (err) {
    if (!opts.silent) rulesError.value = extractApiError(err);
  } finally {
    if (!opts.silent) rulesLoading.value = false;
  }
}

async function loadDiagnostic() {
  diagLoading.value = true;
  diagError.value = "";
  try {
    const res = await apiRequest<SecurityIpDiagnosticResponse>("/api/security/ip-diagnostic");
    diag.value = res;
    applySessionContext({ resolved_ip: res.resolved_ip, peer_ip: res.peer_ip });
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

function setScopeFilter(scope: SecurityScope) {
  selectedScope.value = scope;
  if (subTab.value === "overview") void loadOverview();
  else if (subTab.value === "visitors") void loadVisitors(true);
}

function toggleExcludePrivate() {
  excludePrivate.value = !excludePrivate.value;
  if (subTab.value === "overview") void loadOverview();
  else if (subTab.value === "visitors") void loadVisitors(true);
}

function includeAllTrafficAndReload() {
  selectedScope.value = "all";
  excludePrivate.value = false;
  if (subTab.value === "overview") void loadOverview();
  else if (subTab.value === "visitors") void loadVisitors(true);
}

function selectVisitorDays(days: VisitorDays) {
  visitorDays.value = days;
  void loadVisitors(true);
}

function onVisitorLimitChange() {
  void loadVisitors(true);
}

function resetVisitorFilters() {
  filterIp.value = "";
  filterActor.value = "";
  filterModule.value = "";
  filterStatusClass.value = "";
  filterBlockedOnly.value = false;
  visitorDays.value = 7;
  selectedScope.value = "exclude_admin";
  excludePrivate.value = true;
  jumpPageInput.value = "";
  void loadVisitors(true);
}

function changeVisitorPage(next: number) {
  if (next < 1 || next > totalVisitorPages.value) return;
  visitorPage.value = next;
  void loadVisitors(false);
}

function submitJumpPage() {
  const raw = Math.trunc(Number(jumpPageInput.value));
  if (!Number.isFinite(raw)) return;
  const clamped = Math.max(1, Math.min(totalVisitorPages.value, raw));
  jumpPageInput.value = String(clamped);
  changeVisitorPage(clamped);
}

// ── Drill-down from Overview -> Visitors ──
function drillDownByIp(ip: string, blockedOnly = false) {
  if (!ip) return;
  filterIp.value = ip;
  filterActor.value = "";
  filterModule.value = "";
  filterStatusClass.value = "";
  filterBlockedOnly.value = blockedOnly;
  visitorDays.value = selectedDays.value;
  visitorPage.value = 1;
  selectSubTab("visitors");
}

function drillDownByActor(actor: string) {
  if (!actor) return;
  filterActor.value = actor;
  filterIp.value = "";
  filterModule.value = "";
  filterStatusClass.value = "";
  filterBlockedOnly.value = false;
  visitorDays.value = selectedDays.value;
  visitorPage.value = 1;
  selectSubTab("visitors");
}

function drillDownByModule(mod: string) {
  if (!mod) return;
  filterModule.value = mod;
  filterIp.value = "";
  filterActor.value = "";
  filterStatusClass.value = "";
  filterBlockedOnly.value = false;
  visitorDays.value = selectedDays.value;
  visitorPage.value = 1;
  selectSubTab("visitors");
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

function openQuickRuleModal(ip: string, action: "block" | "allow", geoLabel = "") {
  if (!ip) return;
  const info = getIpSafetyInfo(ip);
  if (action === "block" && info.cannotBlockReason) {
    actionFeedback.value = { type: "err", text: info.cannotBlockReason };
    return;
  }
  quickRuleModal.value = {
    open: true,
    ip,
    action,
    geoLabel,
    durationSeconds: action === "block" ? 7200 : null,
    note: action === "block" ? "管理台快速封禁" : "管理台快速加白",
    confirmPrivate: false,
    error: "",
  };
}

function closeQuickRuleModal() {
  quickRuleModal.value.open = false;
  quickRuleModal.value.error = "";
}

async function confirmQuickRule() {
  const modal = quickRuleModal.value;
  if (!modal.ip) return;
  const info = getIpSafetyInfo(modal.ip);
  if (modal.action === "block" && info.cannotBlockReason) {
    modal.error = info.cannotBlockReason;
    return;
  }
  if (modal.action === "block" && info.isPrivate && !modal.confirmPrivate) {
    modal.error = "请先勾选确认已知悉内网/网关封禁风险";
    return;
  }

  quickIpBusy.value = `${modal.ip}:${modal.action}`;
  modal.error = "";
  actionFeedback.value = null;
  try {
    await apiRequest("/api/security/rules", {
      method: "POST",
      body: {
        cidr_or_ip: modal.ip,
        action: modal.action,
        note: modal.note.trim() || (modal.action === "block" ? "管理台快速封禁" : "管理台快速加白"),
        expires_seconds: modal.durationSeconds,
        confirm_private: modal.confirmPrivate,
      },
    });
    const durLabel =
      modal.durationSeconds === null
        ? "永久"
        : (modal.action === "block" ? BLOCK_DURATION_OPTIONS : ALLOW_DURATION_OPTIONS).find(
            (o) => o.value === modal.durationSeconds,
          )?.label ?? `${Math.round(modal.durationSeconds / 60)} 分钟`;
    const msg = `已将 ${modal.ip} 加入${modal.action === "block" ? `封禁黑名单（${durLabel}）` : `放行白名单（${durLabel}）`}`;
    closeQuickRuleModal();
    actionFeedback.value = { type: "ok", text: msg };
    adminStore.showToast(msg);
    const refreshes: Promise<unknown>[] = [loadRulesAndBans(), loadOverview()];
    if (subTab.value === "visitors") refreshes.push(loadVisitors(false));
    await Promise.all(refreshes);
  } catch (err) {
    const msg = extractApiError(err);
    modal.error = msg;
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

function handleGlobalKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && quickRuleModal.value.open) {
    closeQuickRuleModal();
  }
}

function setupChartResizeObserver() {
  if (chartResizeObserver) {
    chartResizeObserver.disconnect();
    chartResizeObserver = null;
  }
  const el = chartContainerRef.value;
  if (!el) return;
  const w = el.clientWidth;
  if (w >= 320) chartWidth.value = Math.round(w);
  if (typeof ResizeObserver !== "undefined") {
    chartResizeObserver = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const nextW = Math.round(entry.contentRect.width);
        if (nextW >= 320 && Math.abs(nextW - chartWidth.value) >= 2) {
          chartWidth.value = nextW;
        }
      }
    });
    chartResizeObserver.observe(el);
  }
}

watch(chartContainerRef, () => {
  setupChartResizeObserver();
});

watch(subTab, (tab) => {
  if (tab === "overview") {
    void loadOverview();
    if (!rulesLoadedOnce.value) void loadRulesAndBans({ silent: true });
  }
  if (tab === "visitors") {
    void loadVisitors(false);
    if (!rulesLoadedOnce.value) void loadRulesAndBans({ silent: true });
  }
  if (tab === "rules") void loadRulesAndBans();
  if (tab === "diagnostic") void loadDiagnostic();
});

onMounted(() => {
  if (subTab.value === "overview") {
    void loadOverview();
    void loadRulesAndBans({ silent: true });
  } else if (subTab.value === "visitors") {
    void loadVisitors(false);
    void loadRulesAndBans({ silent: true });
  } else if (subTab.value === "rules") {
    void loadRulesAndBans();
  } else if (subTab.value === "diagnostic") {
    void loadDiagnostic();
  }
  setupChartResizeObserver();
  if (typeof window !== "undefined") {
    window.addEventListener("keydown", handleGlobalKeydown);
  }
  countdownTimer = setInterval(() => {
    nowSec.value = Math.floor(Date.now() / 1000);
  }, 1000);
});

onUnmounted(() => {
  if (countdownTimer) {
    clearInterval(countdownTimer);
    countdownTimer = null;
  }
  if (chartResizeObserver) {
    chartResizeObserver.disconnect();
    chartResizeObserver = null;
  }
  if (typeof window !== "undefined") {
    window.removeEventListener("keydown", handleGlobalKeydown);
  }
});
</script>

<template>
  <div class="w-full min-w-0 space-y-5 text-xs" data-testid="security-panel">
    <!-- Sub-tab Navigation (hidden when hosted under unified AdminView bar) -->
    <div v-if="!props.hideInternalSubTabs" class="flex flex-wrap items-center justify-between gap-3">
      <div
        v-if="isSakamichiSkin"
        ref="secSubTabsRef"
        class="sk-admin-subtabs has-slider max-w-full overflow-x-auto no-scrollbar"
        role="tablist"
        aria-label="安全与访客子导航"
      >
        <span
          class="sk-admin-subtab-slider"
          :class="{ 'is-ready': secSubTabReady }"
          :style="secSubTabStyle"
          aria-hidden="true"
        />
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
      <!-- Range Selector, Noise Filters & Refresh -->
      <div class="flex flex-wrap items-center justify-between gap-2.5">
        <div class="flex flex-wrap items-center gap-2">
          <div class="flex items-center gap-1.5 flex-wrap">
            <span class="text-[11px] text-[var(--skin-muted)]">统计窗口：</span>
            <button
              v-for="d in DAY_OPTIONS"
              :key="d.value"
              type="button"
              :data-overview-days="d.value"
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

          <!-- Scope segmented buttons -->
          <div
            ref="scopeSegRef"
            class="relative inline-flex items-center border border-[var(--skin-border)] bg-[var(--skin-surface)] p-0.5 gap-0.5"
            style="border-radius: var(--skin-radius-sm);"
            role="group"
            aria-label="统计口径"
          >
            <span
              class="sk-pill-indicator"
              :class="{ 'is-ready': scopePillReady }"
              :style="scopePillStyle"
              style="border-radius: calc(var(--skin-radius-sm) - 2px);"
              aria-hidden="true"
            />
            <button
              v-for="sc in SCOPE_OPTIONS"
              :key="sc.value"
              type="button"
              :data-scope="sc.value"
              class="relative z-10 min-h-[30px] sm:min-h-0 px-2.5 py-1 text-[11px] transition-colors duration-200"
              style="border-radius: calc(var(--skin-radius-sm) - 2px);"
              :class="
                selectedScope === sc.value
                  ? 'active text-white font-medium bg-transparent'
                  : 'text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
              "
              @click="setScopeFilter(sc.value)"
            >
              {{ sc.label }}
            </button>
          </div>

          <!-- Exclude Private IP toggle -->
          <button
            type="button"
            data-test="toggle-exclude-private"
            :aria-pressed="excludePrivate"
            class="inline-flex items-center gap-1.5 min-h-[34px] sm:min-h-0 px-2.5 py-1 border text-[11px] transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="
              excludePrivate
                ? 'border-[var(--skin-accent)] bg-[var(--skin-accent)]/12 text-[var(--skin-accent)] font-medium'
                : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
            "
            @click="toggleExcludePrivate"
          >
            <span>{{ excludePrivate ? "✓ 已排除内网 IP" : "包含内网 IP" }}</span>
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

      <div
        v-if="isOverviewEmptyWithFilters"
        class="px-3.5 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)]"
        style="border-radius: var(--skin-radius-sm);"
      >
        <span>当前口径（{{ SCOPE_OPTIONS.find((s) => s.value === selectedScope)?.label }}{{ excludePrivate ? " · 已排除内网 IP" : "" }}）下暂无外网访客记录。</span>
        <button
          type="button"
          data-test="include-all-traffic-btn"
          class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] hover:border-[var(--skin-accent)]"
          style="border-radius: var(--skin-radius-sm);"
          @click="includeAllTrafficAndReload"
        >
          包含后台与内网查看全部
        </button>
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
            <template v-if="overview?.summary">
              <NumberFlow :value="Number(overview.summary.pv ?? 0)" />
              <span class="sr-only">{{ formatNumber(overview.summary.pv) }}</span>
            </template>
            <template v-else>—</template>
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
            <template v-if="overview?.summary">
              <NumberFlow :value="Number(overview.summary.uv ?? 0)" />
              <span class="sr-only">{{ formatNumber(overview.summary.uv) }}</span>
            </template>
            <template v-else>—</template>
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
            <template v-if="overview?.summary">
              <NumberFlow :value="Number(overview.summary.blocked_count ?? 0)" />
              <span class="sr-only">{{ formatNumber(overview.summary.blocked_count) }}</span>
            </template>
            <template v-else>—</template>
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
            <template v-if="overview?.summary">
              <NumberFlow :value="Number(overview.summary.active_bans ?? 0)" />
              <span class="sr-only">{{ formatNumber(overview.summary.active_bans) }}</span>
            </template>
            <template v-else>—</template>
          </div>
          <div class="text-[11px] text-[var(--skin-muted)]">
            黑白名单规则 {{ formatNumber(overview?.summary?.active_rules) }} 条
          </div>
        </div>
      </div>

      <!-- Responsive Dual-Y-Axis SVG Trend Chart -->
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold">访问与拦截趋势（{{ selectedDays === 1 ? "按小时" : "按天" }}）</h3>
          <div class="flex items-center gap-4 text-[11px]">
            <span class="inline-flex items-center gap-1.5">
              <span class="inline-block w-3 h-0.5 bg-[var(--skin-accent)]" />
              <span>访问 PV（左轴）</span>
            </span>
            <span class="inline-flex items-center gap-1.5">
              <span class="inline-block w-3 h-0.5 bg-rose-500" />
              <span>拦截次数（右轴）</span>
            </span>
          </div>
        </div>

        <div v-if="trendSeries.length" ref="chartContainerRef" class="relative w-full overflow-hidden">
          <svg
            data-testid="security-trend-svg"
            :viewBox="`0 0 ${chartGeometry.width} ${CHART_H}`"
            class="w-full h-[220px] block select-none"
            role="img"
            aria-label="访问与拦截趋势双轴折线图"
            @mouseleave="hoveredChartIdx = null"
          >
            <!-- Y Gridlines -->
            <line
              :x1="PAD_L"
              :y1="PAD_T"
              :x2="chartGeometry.width - PAD_R"
              :y2="PAD_T"
              stroke="var(--skin-border)"
              stroke-dasharray="3 3"
            />
            <line
              :x1="PAD_L"
              :y1="PAD_T + chartGeometry.innerH / 2"
              :x2="chartGeometry.width - PAD_R"
              :y2="PAD_T + chartGeometry.innerH / 2"
              stroke="var(--skin-border)"
              stroke-dasharray="3 3"
            />
            <line
              :x1="PAD_L"
              :y1="chartGeometry.baseY"
              :x2="chartGeometry.width - PAD_R"
              :y2="chartGeometry.baseY"
              stroke="var(--skin-border)"
            />

            <!-- Left Y Labels (PV) -->
            <text :x="PAD_L - 6" :y="PAD_T - 7" text-anchor="end" font-size="9.5" fill="var(--skin-accent)">
              PV
            </text>
            <text :x="PAD_L - 6" :y="PAD_T + 4" text-anchor="end" font-size="10" fill="var(--skin-muted)">
              {{ chartGeometry.maxPv }}
            </text>
            <text
              :x="PAD_L - 6"
              :y="PAD_T + chartGeometry.innerH / 2 + 4"
              text-anchor="end"
              font-size="10"
              fill="var(--skin-muted)"
            >
              {{ chartGeometry.midPv }}
            </text>
            <text :x="PAD_L - 6" :y="chartGeometry.baseY + 4" text-anchor="end" font-size="10" fill="var(--skin-muted)">
              0
            </text>

            <!-- Right Y Labels (Blocked) -->
            <text
              :x="chartGeometry.width - PAD_R + 6"
              :y="PAD_T - 7"
              text-anchor="start"
              font-size="9.5"
              fill="#e11d48"
            >
              拦截
            </text>
            <text
              :x="chartGeometry.width - PAD_R + 6"
              :y="PAD_T + 4"
              text-anchor="start"
              font-size="10"
              fill="#e11d48"
            >
              {{ chartGeometry.maxBlocked }}
            </text>
            <text
              :x="chartGeometry.width - PAD_R + 6"
              :y="PAD_T + chartGeometry.innerH / 2 + 4"
              text-anchor="start"
              font-size="10"
              fill="#e11d48"
            >
              {{ chartGeometry.midBlocked }}
            </text>
            <text
              :x="chartGeometry.width - PAD_R + 6"
              :y="chartGeometry.baseY + 4"
              text-anchor="start"
              font-size="10"
              fill="#e11d48"
            >
              0
            </text>

            <!-- PV Area -->
            <polygon
              v-if="chartGeometry.pvArea"
              :points="chartGeometry.pvArea"
              fill="var(--skin-accent)"
              fill-opacity="0.12"
            />

            <!-- PV Line (Left Axis) -->
            <polyline
              fill="none"
              stroke="var(--skin-accent)"
              stroke-width="2.2"
              stroke-linecap="round"
              stroke-linejoin="round"
              :points="chartGeometry.pvPolyline"
            />

            <!-- Blocked Line (Right Axis) -->
            <polyline
              fill="none"
              stroke="#e11d48"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
              :points="chartGeometry.blockedPolyline"
            />

            <!-- Hover Crosshair -->
            <line
              v-if="hoveredChartPoint"
              :x1="hoveredChartPoint.x"
              :y1="PAD_T"
              :x2="hoveredChartPoint.x"
              :y2="chartGeometry.baseY"
              stroke="var(--skin-muted)"
              stroke-width="1"
              stroke-dasharray="3 3"
            />

            <!-- Data points & wide hit strips -->
            <g v-for="(pt, idx) in chartGeometry.coords" :key="pt.key">
              <circle
                :cx="pt.x"
                :cy="pt.yPv"
                :r="hoveredChartIdx === idx ? 5 : 3"
                fill="var(--skin-accent)"
              >
                <title>{{ pt.fullLabel }} · PV: {{ pt.pv }} · 拦截: {{ pt.blocked }}</title>
              </circle>
              <circle
                :cx="pt.x"
                :cy="pt.yBlocked"
                :r="hoveredChartIdx === idx ? 4.5 : 2.5"
                fill="#e11d48"
              >
                <title>{{ pt.fullLabel }} · 拦截: {{ pt.blocked }}</title>
              </circle>
              <rect
                :x="pt.stripX"
                :y="PAD_T"
                :width="pt.stripW"
                :height="chartGeometry.innerH"
                fill="transparent"
                class="cursor-pointer"
                :data-chart-point="pt.key"
                @mouseenter="hoveredChartIdx = idx"
                @click="hoveredChartIdx = idx"
              />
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

          <!-- Floating Hover Tooltip -->
          <div
            v-if="hoveredChartPoint"
            data-testid="security-trend-tooltip"
            class="pointer-events-none absolute z-10 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)]/92 text-[11px] space-y-0.5 min-w-[148px]"
            style="border-radius: var(--skin-radius-sm); box-shadow: var(--shadow-elevated); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); transition: left 0.14s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1)), right 0.14s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1)), top 0.14s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1));"
            :style="hoveredTooltipStyle"
          >
            <div class="font-mono font-semibold">{{ hoveredChartPoint.fullLabel }}</div>
            <div class="flex items-center justify-between gap-3">
              <span class="text-[var(--skin-muted)]">访问 PV</span>
              <span class="font-mono font-semibold text-[var(--skin-accent)]">{{ formatNumber(hoveredChartPoint.pv) }}</span>
            </div>
            <div class="flex items-center justify-between gap-3">
              <span class="text-[var(--skin-muted)]">独立访客/IP</span>
              <span class="font-mono">{{ formatNumber(hoveredChartPoint.uv) }}</span>
            </div>
            <div class="flex items-center justify-between gap-3">
              <span class="text-[var(--skin-muted)]">拦截请求</span>
              <span class="font-mono font-semibold text-rose-600 dark:text-rose-400">{{ formatNumber(hoveredChartPoint.blocked) }}</span>
            </div>
            <div class="flex items-center justify-between gap-3">
              <span class="text-[var(--skin-muted)]">4xx / 5xx</span>
              <span class="font-mono">{{ formatNumber(hoveredChartPoint.err4xx) }} / {{ formatNumber(hoveredChartPoint.err5xx) }}</span>
            </div>
          </div>
        </div>
        <div v-else class="py-8 text-center text-[var(--skin-muted)]">
          当前统计窗口内暂无趋势数据
        </div>
      </section>

      <!-- Row 1: Module Distribution + Active Users (balanced pairing) -->
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
        <!-- Module Distribution -->
        <section
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-sm font-semibold">业务模块访问分布</h3>
            <button
              v-if="(overview?.modules?.length ?? 0) > DEFAULT_RANK_LIMIT"
              type="button"
              class="text-[11px] text-[var(--skin-accent)] hover:underline"
              @click="toggleRankCard('modules')"
            >
              {{ expandedCards.modules ? "收起" : `展开全部 (${overview?.modules?.length})` }}
            </button>
          </div>
          <div
            v-if="visibleModules.length"
            class="space-y-2.5"
            :class="expandedCards.modules ? 'max-h-[380px] overflow-y-auto pr-1' : ''"
          >
            <button
              v-for="m in visibleModules"
              :key="m.module"
              type="button"
              class="w-full text-left space-y-1 group"
              :title="`查看 ${moduleLabel(m.module)} 模块明细`"
              @click="drillDownByModule(m.module)"
            >
              <div class="flex items-center justify-between gap-2 text-[11px]">
                <span class="font-medium truncate group-hover:text-[var(--skin-accent)] group-hover:underline">
                  {{ moduleLabel(m.module) }}
                </span>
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
            </button>
          </div>
          <div v-else class="py-5 text-center text-[var(--skin-muted)]">暂无模块访问记录</div>
        </section>

        <!-- Active Users -->
        <section
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-sm font-semibold">活跃登录用户</h3>
            <button
              v-if="(overview?.active_users?.length ?? 0) > DEFAULT_RANK_LIMIT"
              type="button"
              class="text-[11px] text-[var(--skin-accent)] hover:underline"
              @click="toggleRankCard('active_users')"
            >
              {{ expandedCards.active_users ? "收起" : `展开全部 (${overview?.active_users?.length})` }}
            </button>
          </div>
          <div
            v-if="visibleActiveUsers.length"
            class="space-y-2"
            :class="expandedCards.active_users ? 'max-h-[380px] overflow-y-auto pr-1' : ''"
          >
            <button
              v-for="u in visibleActiveUsers"
              :key="`${u.actor}-${u.role}`"
              type="button"
              :data-drill-actor="u.actor"
              class="w-full text-left px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] transition flex items-center justify-between gap-2"
              style="border-radius: var(--skin-radius-sm);"
              :title="`点击查看账号 ${u.actor} 访问明细`"
              @click="drillDownByActor(u.actor)"
            >
              <div class="flex items-center gap-2 min-w-0">
                <span class="font-medium truncate hover:underline">{{ u.actor }}</span>
                <span class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)] rounded-full shrink-0">
                  {{ u.role === "admin" ? "管理员" : u.role || "访客" }}
                </span>
              </div>
              <span class="font-mono text-[11px] text-[var(--skin-muted)] shrink-0">
                {{ formatNumber(u.hits) }} 次 · {{ formatTs(u.last_seen) }}
              </span>
            </button>
          </div>
          <div v-else class="py-5 text-center text-[var(--skin-muted)]">暂无已登录用户活跃记录</div>
        </section>
      </div>

      <!-- Row 2: Top Members + Geo Distribution (balanced pairing) -->
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
        <!-- Top Members -->
        <section
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-sm font-semibold">热门成员访问榜</h3>
            <button
              v-if="(overview?.top_members?.length ?? 0) > DEFAULT_RANK_LIMIT"
              type="button"
              class="text-[11px] text-[var(--skin-accent)] hover:underline"
              @click="toggleRankCard('top_members')"
            >
              {{ expandedCards.top_members ? "收起" : `展开全部 (${overview?.top_members?.length})` }}
            </button>
          </div>
          <div
            v-if="visibleTopMembers.length"
            class="space-y-2"
            :class="expandedCards.top_members ? 'max-h-[380px] overflow-y-auto pr-1' : ''"
          >
            <div
              v-for="(mem, idx) in visibleTopMembers"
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
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-sm font-semibold flex items-center gap-1.5">
              <Globe class="w-4 h-4" />
              访客地区分布 Top
            </h3>
            <button
              v-if="(overview?.geo_top?.length ?? 0) > DEFAULT_RANK_LIMIT"
              type="button"
              class="text-[11px] text-[var(--skin-accent)] hover:underline"
              @click="toggleRankCard('geo_top')"
            >
              {{ expandedCards.geo_top ? "收起" : `展开全部 (${overview?.geo_top?.length})` }}
            </button>
          </div>
          <div
            v-if="visibleGeoTop.length"
            class="space-y-2"
            :class="expandedCards.geo_top ? 'max-h-[380px] overflow-y-auto pr-1' : ''"
          >
            <div
              v-for="(g, idx) in visibleGeoTop"
              :key="`${g.geo_country}-${g.geo_province}-${g.geo_city}-${idx}`"
              class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
              style="border-radius: var(--skin-radius-sm);"
            >
              <span class="truncate">{{ formatGeoEntry(g) }}</span>
              <span class="font-mono text-[11px] text-[var(--skin-muted)] shrink-0">
                {{ formatNumber(g.hits) }} 次 · {{ formatNumber(g.unique_ips) }} IP
              </span>
            </div>
          </div>
          <div v-else class="py-5 text-center text-[var(--skin-muted)]">
            暂无地区分布数据（可选挂载离线 ip2region 库后自动解析）
          </div>
        </section>
      </div>

      <!-- Row 3: Top IPs & Top Blocked IPs -->
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
        <section
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-sm font-semibold">高频访客 IP Top</h3>
            <button
              v-if="(overview?.top_ips?.length ?? 0) > DEFAULT_RANK_LIMIT"
              type="button"
              class="text-[11px] text-[var(--skin-accent)] hover:underline"
              @click="toggleRankCard('top_ips')"
            >
              {{ expandedCards.top_ips ? "收起" : `展开全部 (${overview?.top_ips?.length})` }}
            </button>
          </div>
          <div
            v-if="visibleTopIps.length"
            class="space-y-2"
            :class="expandedCards.top_ips ? 'max-h-[380px] overflow-y-auto pr-1' : ''"
          >
            <div
              v-for="item in visibleTopIps"
              :key="item.ip"
              class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="min-w-0 space-y-0.5">
                <div class="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    :data-drill-ip="item.ip"
                    class="font-mono font-semibold break-all text-left hover:text-[var(--skin-accent)] hover:underline"
                    :title="`点击查看 ${item.ip} 访问明细`"
                    @click="drillDownByIp(item.ip, false)"
                  >
                    {{ item.ip }}
                  </button>
                  <span
                    v-if="getIpSafetyInfo(item.ip).isCurrentSession"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-sky-500/35 bg-sky-500/10 text-sky-600 dark:text-sky-400"
                  >
                    当前会话
                  </span>
                  <span
                    v-if="getIpSafetyInfo(item.ip).isPeerGateway && !getIpSafetyInfo(item.ip).isCurrentSession"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                  >
                    反代/网关
                  </span>
                  <span
                    v-if="getIpSafetyInfo(item.ip).isPrivate && !getIpSafetyInfo(item.ip).isCurrentSession && !getIpSafetyInfo(item.ip).isPeerGateway"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]"
                  >
                    内网
                  </span>
                  <span
                    v-if="getIpSafetyInfo(item.ip).matchedAllowRule"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-emerald-500/35 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                  >
                    已加白
                  </span>
                  <span
                    v-if="getIpSafetyInfo(item.ip).matchedBlockRule"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-400"
                  >
                    已封禁
                  </span>
                  <span
                    v-else-if="getIpSafetyInfo(item.ip).activeAutoBan"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                  >
                    自动封禁中
                  </span>
                </div>
                <div class="text-[11px] text-[var(--skin-muted)]">
                  {{ item.geo_label || "地区未知" }} · 请求 {{ formatNumber(item.hits) }}
                  <template v-if="item.blocked_hits"> · 拦截 {{ formatNumber(item.blocked_hits) }}</template>
                </div>
              </div>
              <div class="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  class="px-2.5 py-1 border border-emerald-500/35 text-emerald-600 dark:text-emerald-400 bg-[var(--skin-surface)] disabled:opacity-45 disabled:cursor-not-allowed"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="quickIpBusy === `${item.ip}:allow` || Boolean(getIpSafetyInfo(item.ip).matchedAllowRule)"
                  :title="getIpSafetyInfo(item.ip).matchedAllowRule ? '该 IP 已在白名单中' : '将此 IP 加入白名单'"
                  @click="openQuickRuleModal(item.ip, 'allow', item.geo_label)"
                >
                  加白
                </button>
                <button
                  type="button"
                  class="px-2.5 py-1 border border-rose-500/35 text-rose-600 dark:text-rose-400 bg-[var(--skin-surface)] disabled:opacity-45 disabled:cursor-not-allowed"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="
                    quickIpBusy === `${item.ip}:block` ||
                    Boolean(getIpSafetyInfo(item.ip).cannotBlockReason) ||
                    Boolean(getIpSafetyInfo(item.ip).matchedBlockRule)
                  "
                  :title="
                    getIpSafetyInfo(item.ip).cannotBlockReason ||
                    (getIpSafetyInfo(item.ip).matchedBlockRule ? '该 IP 已在黑名单中' : '封禁此 IP（需二次确认）')
                  "
                  @click="openQuickRuleModal(item.ip, 'block', item.geo_label)"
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
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-sm font-semibold">高频被拦截 IP Top</h3>
            <button
              v-if="(overview?.top_blocked_ips?.length ?? 0) > DEFAULT_RANK_LIMIT"
              type="button"
              class="text-[11px] text-[var(--skin-accent)] hover:underline"
              @click="toggleRankCard('top_blocked_ips')"
            >
              {{ expandedCards.top_blocked_ips ? "收起" : `展开全部 (${overview?.top_blocked_ips?.length})` }}
            </button>
          </div>
          <div
            v-if="visibleTopBlockedIps.length"
            class="space-y-2"
            :class="expandedCards.top_blocked_ips ? 'max-h-[380px] overflow-y-auto pr-1' : ''"
          >
            <div
              v-for="item in visibleTopBlockedIps"
              :key="item.ip"
              class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="min-w-0 space-y-0.5">
                <div class="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    :data-drill-blocked-ip="item.ip"
                    class="font-mono font-semibold break-all text-left hover:text-[var(--skin-accent)] hover:underline"
                    :title="`点击查看 ${item.ip} 被拦截明细`"
                    @click="drillDownByIp(item.ip, true)"
                  >
                    {{ item.ip }}
                  </button>
                  <span
                    v-if="item.last_reason"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-rose-500/30 bg-rose-500/10 text-rose-600 dark:text-rose-400"
                  >
                    {{ item.last_reason }}
                  </span>
                  <span
                    v-if="getIpSafetyInfo(item.ip).matchedAllowRule"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-emerald-500/35 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                  >
                    已加白
                  </span>
                  <span
                    v-if="getIpSafetyInfo(item.ip).matchedBlockRule"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-400"
                  >
                    已封禁
                  </span>
                  <span
                    v-else-if="getIpSafetyInfo(item.ip).activeAutoBan"
                    class="px-1.5 py-0.5 text-[10px] rounded-full border border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                  >
                    自动封禁中
                  </span>
                </div>
                <div class="text-[11px] text-[var(--skin-muted)]">
                  {{ item.geo_label || "地区未知" }} · 拦截 {{ formatNumber(item.hits) }} 次 · {{ formatTs(item.last_seen) }}
                </div>
              </div>
              <div class="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  class="px-2.5 py-1 border border-emerald-500/35 text-emerald-600 dark:text-emerald-400 bg-[var(--skin-surface)] disabled:opacity-45 disabled:cursor-not-allowed"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="quickIpBusy === `${item.ip}:allow` || Boolean(getIpSafetyInfo(item.ip).matchedAllowRule)"
                  :title="getIpSafetyInfo(item.ip).matchedAllowRule ? '该 IP 已在白名单中' : '将此 IP 加入白名单'"
                  @click="openQuickRuleModal(item.ip, 'allow', item.geo_label)"
                >
                  加白
                </button>
                <button
                  type="button"
                  class="px-2.5 py-1 border border-rose-500/35 text-rose-600 dark:text-rose-400 bg-[var(--skin-surface)] disabled:opacity-45 disabled:cursor-not-allowed"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="
                    quickIpBusy === `${item.ip}:block` ||
                    Boolean(getIpSafetyInfo(item.ip).cannotBlockReason) ||
                    Boolean(getIpSafetyInfo(item.ip).matchedBlockRule)
                  "
                  :title="
                    getIpSafetyInfo(item.ip).cannotBlockReason ||
                    (getIpSafetyInfo(item.ip).matchedBlockRule ? '该 IP 已在黑名单中' : '封禁此 IP（可选时长或永久）')
                  "
                  @click="openQuickRuleModal(item.ip, 'block', item.geo_label)"
                >
                  封禁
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
        <!-- Top Bar: Time range + Shared noise filters + Refresh -->
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-2">
            <div class="flex items-center gap-1 flex-wrap">
              <span class="text-[11px] text-[var(--skin-muted)]">时间：</span>
              <button
                v-for="d in VISITOR_DAY_OPTIONS"
                :key="d.value"
                type="button"
                :data-visitor-days="d.value"
                class="min-h-[30px] sm:min-h-0 px-2.5 py-1 border text-[11px] font-mono transition"
                style="border-radius: var(--skin-radius-sm);"
                :class="
                  visitorDays === d.value
                    ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium'
                    : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
                "
                @click="selectVisitorDays(d.value)"
              >
                {{ d.label }}
              </button>
            </div>

            <div
              class="inline-flex items-center border border-[var(--skin-border)] bg-[var(--skin-surface-2)] p-0.5 gap-0.5"
              style="border-radius: var(--skin-radius-sm);"
              role="group"
              aria-label="明细统计口径"
            >
              <button
                v-for="sc in SCOPE_OPTIONS"
                :key="sc.value"
                type="button"
                :data-visitors-scope="sc.value"
                class="min-h-[28px] sm:min-h-0 px-2 py-1 text-[11px] transition"
                style="border-radius: calc(var(--skin-radius-sm) - 2px);"
                :class="
                  selectedScope === sc.value
                    ? 'bg-[var(--skin-accent)] text-white font-medium'
                    : 'text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
                "
                @click="setScopeFilter(sc.value)"
              >
                {{ sc.label }}
              </button>
            </div>

            <button
              type="button"
              data-test="visitors-toggle-exclude-private"
              :aria-pressed="excludePrivate"
              class="inline-flex items-center gap-1.5 min-h-[30px] sm:min-h-0 px-2.5 py-1 border text-[11px] transition"
              style="border-radius: var(--skin-radius-sm);"
              :class="
                excludePrivate
                  ? 'border-[var(--skin-accent)] bg-[var(--skin-accent)]/12 text-[var(--skin-accent)] font-medium'
                  : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
              "
              @click="toggleExcludePrivate"
            >
              <span>{{ excludePrivate ? "✓ 已排除内网 IP" : "包含内网 IP" }}</span>
            </button>
          </div>

          <button
            type="button"
            data-test="visitors-refresh-btn"
            class="inline-flex items-center gap-1.5 min-h-[32px] sm:min-h-0 px-3 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="visitorsLoading"
            @click="loadVisitors(false)"
          >
            <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': visitorsLoading }" />
            <span>{{ visitorsLoading ? "刷新中..." : "刷新明细" }}</span>
          </button>
        </div>

        <div class="grid grid-cols-2 lg:grid-cols-5 gap-2">
          <input
            v-model="filterIp"
            data-test="visitors-filter-ip"
            type="text"
            placeholder="筛选 IP 地址..."
            class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @keyup.enter="loadVisitors(true)"
          />
          <input
            v-model="filterActor"
            data-test="visitors-filter-actor"
            type="text"
            placeholder="筛选登录账号..."
            class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @keyup.enter="loadVisitors(true)"
          />
          <select
            v-model="filterModule"
            data-test="visitors-filter-module"
            class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option v-for="m in MODULE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
          </select>
          <select
            v-model="filterStatusClass"
            data-test="visitors-filter-status"
            class="w-full min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option value="">全部状态码</option>
            <option value="2xx">2xx 成功</option>
            <option value="3xx">3xx 重定向</option>
            <option value="4xx">4xx 客户端异常</option>
            <option value="5xx">5xx 服务端异常</option>
          </select>
          <label class="col-span-2 lg:col-span-1 inline-flex items-center gap-2 px-2 py-1.5 cursor-pointer select-none">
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
          <table class="w-full min-w-[780px] text-left border-collapse">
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
                  <div class="flex flex-wrap items-center gap-1.5">
                    <span class="font-mono font-medium">{{ ev.ip }}</span>
                    <span
                      v-if="getIpSafetyInfo(ev.ip).isCurrentSession"
                      class="px-1.5 py-0.5 text-[10px] rounded-full border border-sky-500/35 bg-sky-500/10 text-sky-600 dark:text-sky-400"
                    >
                      当前会话
                    </span>
                    <span
                      v-if="getIpSafetyInfo(ev.ip).isPeerGateway && !getIpSafetyInfo(ev.ip).isCurrentSession"
                      class="px-1.5 py-0.5 text-[10px] rounded-full border border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                    >
                      反代/网关
                    </span>
                    <span
                      v-if="getIpSafetyInfo(ev.ip).isPrivate && !getIpSafetyInfo(ev.ip).isCurrentSession && !getIpSafetyInfo(ev.ip).isPeerGateway"
                      class="px-1.5 py-0.5 text-[10px] rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]"
                    >
                      内网
                    </span>
                    <span
                      v-if="getIpSafetyInfo(ev.ip).matchedAllowRule"
                      class="px-1.5 py-0.5 text-[10px] rounded-full border border-emerald-500/35 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                    >
                      已加白
                    </span>
                    <span
                      v-if="getIpSafetyInfo(ev.ip).matchedBlockRule"
                      class="px-1.5 py-0.5 text-[10px] rounded-full border border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-400"
                    >
                      已封禁
                    </span>
                    <span
                      v-else-if="getIpSafetyInfo(ev.ip).activeAutoBan"
                      class="px-1.5 py-0.5 text-[10px] rounded-full border border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                    >
                      自动封禁中
                    </span>
                  </div>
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
                      :data-quick-allow="ev.ip"
                      class="px-2 py-1 border border-emerald-500/35 text-emerald-600 dark:text-emerald-400 bg-[var(--skin-surface)] disabled:opacity-45 disabled:cursor-not-allowed"
                      style="border-radius: var(--skin-radius-sm);"
                      :disabled="quickIpBusy === `${ev.ip}:allow` || Boolean(getIpSafetyInfo(ev.ip).matchedAllowRule)"
                      :title="getIpSafetyInfo(ev.ip).matchedAllowRule ? '该 IP 已在白名单中' : '将此 IP 加入白名单'"
                      @click="openQuickRuleModal(ev.ip, 'allow', ev.geo_label)"
                    >
                      加白
                    </button>
                    <button
                      type="button"
                      :data-quick-block="ev.ip"
                      class="px-2 py-1 border border-rose-500/35 text-rose-600 dark:text-rose-400 bg-[var(--skin-surface)] disabled:opacity-45 disabled:cursor-not-allowed"
                      style="border-radius: var(--skin-radius-sm);"
                      :disabled="
                        quickIpBusy === `${ev.ip}:block` ||
                        Boolean(getIpSafetyInfo(ev.ip).cannotBlockReason) ||
                        Boolean(getIpSafetyInfo(ev.ip).matchedBlockRule)
                      "
                      :title="
                        getIpSafetyInfo(ev.ip).cannotBlockReason ||
                        (getIpSafetyInfo(ev.ip).matchedBlockRule ? '该 IP 已在黑名单中' : '封禁此 IP（需二次确认）')
                      "
                      @click="openQuickRuleModal(ev.ip, 'block', ev.geo_label)"
                    >
                      封禁
                    </button>
                  </div>
                </td>
              </tr>
              <tr v-if="!visitorsLoading && !(visitors?.items?.length)">
                <td colspan="6" class="px-4 py-8 text-center text-[var(--skin-muted)] space-y-2">
                  <div>暂无符合筛选条件的访客记录</div>
                  <button
                    v-if="hasActiveDenoiseFilters"
                    type="button"
                    class="px-3 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)]"
                    style="border-radius: var(--skin-radius-sm);"
                    @click="includeAllTrafficAndReload"
                  >
                    包含后台与内网查看全部
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="px-4 py-2.5 border-t border-[var(--skin-border)] flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div class="flex flex-wrap items-center gap-2 text-[var(--skin-muted)]">
            <span>第 {{ visitorPage }} / {{ totalVisitorPages }} 页（共 {{ formatNumber(visitors?.total) }} 条）</span>
            <label class="inline-flex items-center gap-1">
              <span>每页</span>
              <select
                v-model.number="visitorLimit"
                data-test="visitors-limit-select"
                class="px-1.5 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @change="onVisitorLimitChange"
              >
                <option :value="20">20</option>
                <option :value="50">50</option>
                <option :value="100">100</option>
              </select>
              <span>条</span>
            </label>
          </div>
          <div class="flex flex-wrap items-center gap-2">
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
            <div class="inline-flex items-center gap-1">
              <input
                v-model="jumpPageInput"
                data-test="visitors-jump-input"
                type="number"
                min="1"
                :max="totalVisitorPages"
                placeholder="页码"
                class="w-14 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @keyup.enter="submitJumpPage"
              />
              <button
                type="button"
                data-test="visitors-jump-btn"
                class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] disabled:opacity-45"
                style="border-radius: var(--skin-radius-sm);"
                :disabled="visitorsLoading || totalVisitorPages <= 1"
                @click="submitJumpPage"
              >
                跳转
              </button>
            </div>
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
            @click="loadRulesAndBans()"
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
          请求头时，后端才采信转发 IP，防止代理旁路伪造。密钥仅写入服务端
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
    </div>

    <!-- Quick Rule Confirmation Modal -->
    <Teleport to="body">
      <div
        v-if="quickRuleModal.open"
        data-testid="quick-rule-confirm-modal"
        role="dialog"
        aria-modal="true"
        aria-label="IP 名单操作确认"
        class="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="closeQuickRuleModal"
      >
        <div
          class="sk-admin-modal w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl p-5 space-y-4 text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-start justify-between gap-3">
            <div>
              <h3 class="text-sm font-semibold">
                {{ quickRuleModal.action === "block" ? "确认封禁 IP" : "确认加入白名单" }}
              </h3>
              <p class="text-[11px] text-[var(--skin-muted)] mt-0.5">
                {{ quickRuleModal.action === "block" ? "请选择封禁时长与备注后提交" : "放行白名单将跳过限流、WAF 与地区封禁" }}
              </p>
            </div>
            <button
              type="button"
              class="inline-flex items-center justify-center min-w-[36px] min-h-[36px] rounded-skin-sm border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition"
              aria-label="关闭弹窗"
              @click="closeQuickRuleModal"
            >
              <X :size="15" />
            </button>
          </div>

        <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-1.5" style="border-radius: var(--skin-radius-sm);">
          <div class="flex flex-wrap items-center gap-1.5">
            <span class="font-mono font-semibold text-sm">{{ quickRuleModal.ip }}</span>
            <span
              v-if="modalSafetyInfo.isPrivate"
              class="px-1.5 py-0.5 text-[10px] rounded-full border border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300"
            >
              内网 / 网关段
            </span>
            <span
              v-if="modalSafetyInfo.matchedAllowRule"
              class="px-1.5 py-0.5 text-[10px] rounded-full border border-emerald-500/35 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
            >
              已在白名单
            </span>
            <span
              v-if="modalSafetyInfo.matchedBlockRule"
              class="px-1.5 py-0.5 text-[10px] rounded-full border border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-400"
            >
              已在黑名单
            </span>
          </div>
          <div class="text-[11px] text-[var(--skin-muted)]">
            归属地：{{ quickRuleModal.geoLabel || "地区未知" }}
          </div>
        </div>

        <div class="space-y-1.5">
          <div class="text-[11px] text-[var(--skin-muted)]">
            {{ quickRuleModal.action === "block" ? "封禁时长" : "生效时长" }}
          </div>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="opt in quickRuleModal.action === 'block' ? BLOCK_DURATION_OPTIONS : ALLOW_DURATION_OPTIONS"
              :key="String(opt.value)"
              type="button"
              :data-duration="opt.value === null ? 'permanent' : String(opt.value)"
              class="px-2.5 py-1.5 border text-[11px] transition"
              style="border-radius: var(--skin-radius-sm);"
              :class="
                quickRuleModal.durationSeconds === opt.value
                  ? quickRuleModal.action === 'block'
                    ? 'border-rose-500/50 bg-rose-500/15 text-rose-600 dark:text-rose-300 font-semibold'
                    : 'border-emerald-500/50 bg-emerald-500/15 text-emerald-600 dark:text-emerald-300 font-semibold'
                  : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
              "
              @click="quickRuleModal.durationSeconds = opt.value"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>

        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">备注说明</label>
          <input
            v-model="quickRuleModal.note"
            data-test="quick-rule-note-input"
            type="text"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
        </div>

        <div
          v-if="quickRuleModal.action === 'block' && modalSafetyInfo.isPrivate"
          class="p-3 border border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300 space-y-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="flex items-start gap-2">
            <AlertTriangle class="w-4 h-4 shrink-0 mt-0.5" />
            <span>
              该 IP 属于局域网或 Docker 容器网段（如反代网关），封禁后可能导致所有经由此网段转发的访客或管理会话被中断。
            </span>
          </div>
          <label class="inline-flex items-center gap-2 cursor-pointer font-medium">
            <input
              v-model="quickRuleModal.confirmPrivate"
              data-test="confirm-private-block"
              type="checkbox"
              class="accent-amber-600"
            />
            <span>我已知悉风险，确认封禁该内网 IP</span>
          </label>
        </div>

        <div
          v-if="quickRuleModal.error"
          class="px-3 py-2 border border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-400"
          style="border-radius: var(--skin-radius-sm);"
        >
          {{ quickRuleModal.error }}
        </div>

        <div class="flex items-center justify-end gap-2 pt-1">
          <button
            type="button"
            class="px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="closeQuickRuleModal"
          >
            取消
          </button>
          <button
            type="button"
            data-test="quick-rule-confirm-submit"
            class="px-4 py-1.5 font-medium disabled:opacity-45 disabled:cursor-not-allowed"
            :style="{
              background: quickRuleModal.action === 'block' ? '#e11d48' : 'var(--skin-accent)',
              color: quickRuleModal.action === 'block' ? '#ffffff' : 'var(--skin-accent-fg, #fff)',
              borderRadius: 'var(--skin-radius-sm)',
            }"
            :disabled="
              quickIpBusy === `${quickRuleModal.ip}:${quickRuleModal.action}` ||
              (quickRuleModal.action === 'block' && modalSafetyInfo.isPrivate && !quickRuleModal.confirmPrivate)
            "
            @click="confirmQuickRule"
          >
            {{
              quickIpBusy === `${quickRuleModal.ip}:${quickRuleModal.action}`
                ? "提交中..."
                : quickRuleModal.action === "block"
                  ? "确认封禁"
                  : "确认加白"
            }}
          </button>
        </div>
      </div>
    </div>
    </Teleport>
  </div>
</template>
