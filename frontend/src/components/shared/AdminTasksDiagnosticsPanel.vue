<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ListChecks, RotateCw, Activity, ShieldAlert, Play, Copy, CheckCircle2, AlertTriangle, MessageSquare, BookOpen, X } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

interface ArchiveTask {
  id: string;
  kind: string;
  status: string;
  scope?: string;
  phase?: string;
  done: number;
  total: number;
  failure_count: number;
  error?: string;
  updated_at?: string;
}

const tasks = ref<ArchiveTask[]>([]);
const tasksLoading = ref(true);
const taskTypeFilter = ref<"all" | "message_backfill" | "blog_backfill" | "archive_integrity">("all");
const taskStatusFilter = ref<"all" | "running" | "failed" | "completed">("all");
const selectedTask = ref<{ task: ArchiveTask; items: Array<Record<string, unknown>>; retry_supported: boolean } | null>(null);
const taskMsg = ref("");
const busy = ref(false);

// V1-Parity Message Backfill Modal
const msgBackfillOpen = ref(false);
const selectedBackfillMembers = ref<string[]>([]);
const backfillMode = ref<"incremental" | "smart_full" | "custom">("incremental");
const backfillFromDate = ref("");
const msgBackfillErr = ref("");

const monitorMemberNames = computed<string[]>(() => {
  const list = Array.isArray(store.config?.monitor)
    ? (store.config.monitor as Array<Record<string, unknown> | string>)
    : [];
  const names = list
    .map((item) => (typeof item === "string" ? item : String(item?.name || item?.member || "").trim()))
    .filter(Boolean);
  return Array.from(new Set(names));
});

function openMsgBackfillModal() {
  msgBackfillErr.value = "";
  msgBackfillOpen.value = true;
}

function toggleBackfillMember(name: string) {
  const idx = selectedBackfillMembers.value.indexOf(name);
  if (idx >= 0) selectedBackfillMembers.value.splice(idx, 1);
  else selectedBackfillMembers.value.push(name);
}

// V1-Parity Blog Backfill Modal
const blogBackfillOpen = ref(false);
const selectedBlogGroups = ref<string[]>(["nogizaka"]);
const backfillBlogUrl = ref("");
const blogSkipImages = ref(false);
const blogBackfillErr = ref("");

const BLOG_GROUP_OPTIONS = [
  { id: "nogizaka", label: "乃木坂46" },
  { id: "sakurazaka", label: "櫻坂46" },
  { id: "hinatazaka", label: "日向坂46" },
] as const;

function openBlogBackfillModal() {
  blogBackfillErr.value = "";
  blogBackfillOpen.value = true;
}

function toggleBlogGroup(gid: string) {
  const idx = selectedBlogGroups.value.indexOf(gid);
  if (idx >= 0) selectedBlogGroups.value.splice(idx, 1);
  else selectedBlogGroups.value.push(gid);
}

// Styled Delivery Intent Resolution Modal (replaces window.prompt + window.confirm)
const intentModal = ref<{
  token: string;
  label: string;
  action: "authorize_resend" | "mark_delivered";
  reason: string;
  ackDuplicate: boolean;
  err: string;
} | null>(null);

// Structured Route Diagnostics
const routeDiagnostics = ref<Array<Record<string, unknown>>>([]);
const diagLoading = ref(true);
const diagSearch = ref("");
const diagOnlyIssues = ref(false);
const diagError = ref("");
const tasksError = ref("");
const integrityError = ref("");

// Member Delivery Intents
const deliveryIntents = ref<Array<Record<string, unknown>>>([]);

// Structured Archive Integrity
const integrityOverview = ref<Record<string, unknown> | null>(null);
const integrityLoading = ref(true);
const integrityBusy = ref(false);

const INTEGRITY_CHECK_LABELS: Record<string, string> = {
  dirty_marker: "消息索引状态标记",
  message_json_scan: "消息 JSON 结构与本地媒体引用",
  archive_db_quick_check: "消息数据库 quick_check",
  message_index_comparison: "消息 JSON 与数据库索引对照",
  blog_db_quick_check: "博客数据库 quick_check",
  blog_media_references: "博客图片本地文件引用",
  integrity_worker: "完整性检查进程",
};

const DIAG_REASON_LABELS: Record<string, string> = {
  applicable_route: "符合当前路由配置条件",
  channel_disabled: "推送通道已关闭",
  route_disabled: "该路由已停用",
  no_target: "该路由未配置目标",
  member_filter_miss: "成员筛选条件未匹配",
  no_applicable_route: "无任何命中路由",
  missing_fetch_account: "抓取账号未配置",
  unknown_member_id: "成员编号不可用",
  subscription_active: "订阅有效",
  subscription_inactive: "订阅已失效",
  subscription_not_synced_or_unavailable: "订阅未同步",
  subscription_read_failed: "订阅读取失败",
  subscription_state_unknown: "订阅状态未知",
};

function diagMemberName(row: Record<string, unknown>): string {
  return String(row.member_name || row.member || row.name || "未知成员");
}

function diagAccountId(row: Record<string, unknown>): string {
  const fa = row.fetch_account as Record<string, unknown> | undefined;
  return String(fa?.account_id || row.account || "未配置");
}

function diagApplicableRoutes(row: Record<string, unknown>): Array<Record<string, unknown>> {
  if (Array.isArray(row.routes)) {
    return (row.routes as Array<Record<string, unknown>>).filter((r) => r && r.status === "applicable");
  }
  return [];
}

function diagApplicableCount(row: Record<string, unknown>): number {
  const rs = row.route_summary as Record<string, unknown> | undefined;
  if (rs && typeof rs.applicable_route_count === "number") return rs.applicable_route_count;
  if (Array.isArray(row.routes)) return diagApplicableRoutes(row).length;
  return Number(row.route_count ?? 0);
}

function diagFormatRouteLabel(r: Record<string, unknown>): string {
  const remark = String(r.remark || "").trim();
  const rawLabel = String(r.label || "").trim();
  const targetType = String(r.target_type || "").toLowerCase();
  const typeLabel = targetType === "private" ? "私聊" : targetType === "group" ? "群聊" : "";
  if (remark) return typeLabel ? `${remark} · ${typeLabel}` : remark;
  return rawLabel || "已配置路由";
}

function diagIssueReasons(row: Record<string, unknown>): string[] {
  const reasons: string[] = [];
  const fa = row.fetch_account as Record<string, unknown> | undefined;
  const hasAccount = fa ? (fa.status === "configured" || fa.status === "ok" || fa.status === "ready") && Boolean(fa.account_id) : true;
  if (!hasAccount) reasons.push("抓取账号未配置");

  if (diagApplicableCount(row) === 0) {
    reasons.push("无任何命中路由");
  }

  const sub = row.subscription as Record<string, unknown> | undefined;
  const subState = String(sub?.state || sub?.status || "").toLowerCase();
  if (subState === "inactive" || subState === "expired") {
    reasons.push("订阅已失效");
  }
  return reasons;
}

function diagSubLabel(row: Record<string, unknown>): string {
  const sub = row.subscription as Record<string, unknown> | undefined;
  const st = String(sub?.state || sub?.status || "unknown").toLowerCase();
  if (st === "active" || st === "subscribed") return "订阅有效";
  if (st === "inactive" || st === "expired") return "订阅已失效";
  const reason = String(sub?.reason || "");
  return DIAG_REASON_LABELS[reason] || "订阅状态未同步";
}

function diagHasIssue(row: Record<string, unknown>): boolean {
  return diagIssueReasons(row).length > 0;
}

const filteredTasks = computed(() =>
  tasks.value.filter((t) => {
    if (taskTypeFilter.value !== "all" && t.kind !== taskTypeFilter.value) return false;
    if (taskStatusFilter.value === "running" && !["queued", "running"].includes(t.status)) return false;
    if (taskStatusFilter.value === "failed" && !["failed", "interrupted", "partial"].includes(t.status) && t.failure_count === 0) return false;
    if (taskStatusFilter.value === "completed" && t.status !== "completed") return false;
    return true;
  }),
);

const filteredDiagnostics = computed(() => {
  const q = diagSearch.value.trim().toLowerCase();
  return routeDiagnostics.value.filter((row) => {
    if (diagOnlyIssues.value && !diagHasIssue(row)) return false;
    if (q) {
      const hay = `${diagMemberName(row)} ${diagAccountId(row)} ${diagIssueReasons(row).join(" ")}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
});

function taskKindLabel(kind: string): string {
  if (kind === "message_backfill") return "消息补档";
  if (kind === "blog_backfill") return "博客回填";
  if (kind === "archive_integrity") return "完整性检查";
  return kind;
}

async function loadTasks() {
  tasksLoading.value = true;
  tasksError.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; tasks?: ArchiveTask[] }>("/api/archive/tasks?limit=30");
    tasks.value = res.tasks ?? [];
  } catch (err) {
    tasksError.value = err instanceof Error ? err.message : "加载归档任务失败";
    tasks.value = [];
  } finally {
    tasksLoading.value = false;
  }
}

async function inspectTask(id: string) {
  try {
    const res = await apiRequest<{ ok: boolean; task: ArchiveTask; items?: Array<Record<string, unknown>>; retry_supported?: boolean }>(
      `/api/archive/tasks/${id}`,
    );
    selectedTask.value = {
      task: res.task,
      items: res.items ?? [],
      retry_supported: Boolean(res.retry_supported),
    };
  } catch (err) {
    taskMsg.value = err instanceof Error ? err.message : String(err);
  }
}

async function retryTask(id: string) {
  busy.value = true;
  try {
    await apiRequest(`/api/archive/tasks/${id}/retry`, { method: "POST", body: {} });
    taskMsg.value = `已提交任务 ${id} 失败项重试`;
    store.showToast(taskMsg.value);
    await loadTasks();
  } catch (err) {
    taskMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

async function startMessageBackfill() {
  msgBackfillErr.value = "";
  if (backfillMode.value === "custom" && !backfillFromDate.value.trim()) {
    msgBackfillErr.value = "请先选择起始日期";
    return;
  }
  busy.value = true;
  try {
    const memberStr = selectedBackfillMembers.value.join(",");
    await apiRequest("/api/archive/messages/backfill", {
      method: "POST",
      body: {
        member: memberStr || undefined,
        from_date: backfillMode.value === "custom" ? backfillFromDate.value.trim() : "",
        reset: backfillMode.value === "smart_full",
      },
    });
    const scopeLabel = selectedBackfillMembers.value.length
      ? `${selectedBackfillMembers.value.length} 位成员`
      : "全部监控成员";
    const modeLabel =
      backfillMode.value === "smart_full"
        ? "智能全量扫描"
        : backfillMode.value === "custom"
          ? `自 ${backfillFromDate.value} 起`
          : "断点续传";
    taskMsg.value = `已启动消息历史补档（${scopeLabel} · ${modeLabel}）`;
    store.showToast(taskMsg.value);
    msgBackfillOpen.value = false;
    await loadTasks();
  } catch (err) {
    msgBackfillErr.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

async function startBlogBackfill(mode: "groups" | "member") {
  blogBackfillErr.value = "";
  if (mode === "groups" && !selectedBlogGroups.value.length) {
    blogBackfillErr.value = "请至少选择一个团体";
    return;
  }
  if (mode === "member" && !backfillBlogUrl.value.trim()) {
    blogBackfillErr.value = "请填写单成员博客主页 URL";
    return;
  }
  busy.value = true;
  try {
    if (mode === "groups") {
      await apiRequest("/api/archive/blogs/archive_groups", {
        method: "POST",
        body: { groups: [...selectedBlogGroups.value], download_images: !blogSkipImages.value },
      });
      const labels = selectedBlogGroups.value.map(
        (id) => BLOG_GROUP_OPTIONS.find((g) => g.id === id)?.label || id,
      );
      taskMsg.value = `已启动博客回填任务（${labels.join("、")}${blogSkipImages.value ? " · 仅官方 CDN 图" : ""}）`;
    } else {
      await apiRequest("/api/archive/blogs/archive_member", {
        method: "POST",
        body: { url: backfillBlogUrl.value.trim(), download_images: !blogSkipImages.value },
      });
      taskMsg.value = `已启动单成员博客回填任务${blogSkipImages.value ? "（仅官方 CDN 图）" : ""}`;
    }
    store.showToast(taskMsg.value);
    blogBackfillOpen.value = false;
    await loadTasks();
  } catch (err) {
    blogBackfillErr.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

async function loadDiagnostics() {
  diagLoading.value = true;
  diagError.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; diagnostics?: unknown }>("/api/route-diagnostics");
    const d = res.diagnostics;
    if (Array.isArray(d)) {
      routeDiagnostics.value = d as Array<Record<string, unknown>>;
    } else if (d && typeof d === "object" && Array.isArray((d as Record<string, unknown>).members)) {
      routeDiagnostics.value = (d as Record<string, unknown>).members as Array<Record<string, unknown>>;
    } else {
      routeDiagnostics.value = [];
    }
  } catch (err) {
    diagError.value = err instanceof Error ? err.message : "加载推送配置诊断失败";
    routeDiagnostics.value = [];
  } finally {
    diagLoading.value = false;
  }
}

async function copyDiagnosticsSummary() {
  const lines = routeDiagnostics.value.map((r) => {
    const name = diagMemberName(r);
    const issues = diagIssueReasons(r);
    const st = issues.length ? `需处理（${issues.join("、")}）` : `配置正常（${diagApplicableCount(r)} 条命中路由）`;
    return `- ${name}: ${st}`;
  });
  const text = lines.length ? `成员推送配置检查摘要（${lines.length} 位）\n${lines.join("\n")}` : "当前无异常诊断项";
  try {
    await navigator.clipboard.writeText(text);
    store.showToast("已复制脱敏诊断摘要");
  } catch {
    store.showToast("复制失败，请检查浏览器剪贴板权限");
  }
}

async function loadDeliveryIntents() {
  try {
    const res = await apiRequest<{ ok: boolean; intents?: Array<Record<string, unknown>>; items?: Array<Record<string, unknown>> }>(
      "/api/member-delivery/intents",
    );
    deliveryIntents.value = res.intents ?? res.items ?? [];
  } catch {
    deliveryIntents.value = [];
  }
}

function intentMemberLabel(intent: Record<string, unknown>): string {
  const mid = intent.member_id;
  const gtype = String(intent.group_type || "");
  if (mid != null && Array.isArray(store.config?.monitor)) {
    const hit = (store.config.monitor as Array<Record<string, unknown> | string>).find((entry) => {
      if (!entry || typeof entry !== "object") return false;
      const entryId = entry.m_id ?? entry.member_id ?? entry.id;
      if (String(entryId ?? "") !== String(mid)) return false;
      if (entry.group_type && gtype && String(entry.group_type) !== gtype) return false;
      return true;
    }) as Record<string, unknown> | undefined;
    if (hit) return String(hit.m_name || hit.name || hit.member || `成员 ${mid}`);
  }
  return String(intent.member_name || intent.member || (mid != null ? `成员 #${mid}` : "未知成员"));
}

function intentTargetLabel(intent: Record<string, unknown>): string {
  const route = String(intent.route_id || intent.route || "");
  if (!route) return "未知目标通道";
  if (route.startsWith("napcat:")) return `OneBot 群 ${route.slice(7)}`;
  if (route.startsWith("tg:")) return `Telegram · ${route.slice(3)}`;
  if (route.startsWith("official:")) return `官方 QQ · ${route.slice(9)}`;
  return route;
}

function intentStateLabel(intent: Record<string, unknown>): string {
  const st = String(intent.state || intent.status || "").toLowerCase();
  if (st === "held") return "送达未确认（等待核实）";
  if (st === "in_flight" || st === "sending") return "正在发送中，请等待";
  if (st === "pending") return "待核实";
  return st || "待核实";
}

function openIntentModal(intent: Record<string, unknown>, action: "authorize_resend" | "mark_delivered") {
  const token = String(intent.recovery_token || intent.token || intent.intent_token || "").trim();
  if (!token) {
    taskMsg.value = "该意图记录缺少恢复令牌";
    store.showToast(taskMsg.value);
    return;
  }
  const msgPart = intent.message_id != null ? ` · 消息 #${intent.message_id}` : "";
  intentModal.value = {
    token,
    label: `${intentMemberLabel(intent)}${msgPart} → ${intentTargetLabel(intent)}`,
    action,
    reason: action === "authorize_resend" ? "管理员人工确认授权重发" : "管理员人工确认已送达",
    ackDuplicate: false,
    err: "",
  };
}

async function submitIntentModal() {
  const m = intentModal.value;
  if (!m) return;
  const reason = m.reason.trim();
  if (!reason) {
    m.err = "请填写操作原因";
    return;
  }
  if (m.action === "authorize_resend" && !m.ackDuplicate) {
    m.err = "请先勾选重复投递风险确认";
    return;
  }
  busy.value = true;
  m.err = "";
  try {
    await apiRequest("/api/member-delivery/resolve", {
      method: "POST",
      body: {
        token: m.token,
        action: m.action,
        reason,
        acknowledge_duplicate_risk: m.action === "authorize_resend" ? true : undefined,
      },
    });
    store.showToast("已提交投递恢复处理");
    intentModal.value = null;
    await loadDeliveryIntents();
  } catch (err) {
    m.err = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

async function loadIntegrity() {
  integrityLoading.value = true;
  integrityError.value = "";
  try {
    const res = await apiRequest<Record<string, unknown>>("/api/archive/integrity");
    integrityOverview.value = res;
  } catch (err) {
    integrityError.value = err instanceof Error ? err.message : "加载完整性检查结果失败";
    integrityOverview.value = null;
  } finally {
    integrityLoading.value = false;
  }
}

async function startIntegrityCheck() {
  integrityBusy.value = true;
  try {
    await apiRequest("/api/archive/integrity/check", { method: "POST", body: {} });
    store.showToast("已启动归档完整性只读检查");
    await Promise.all([loadIntegrity(), loadTasks()]);
  } catch (err) {
    taskMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    integrityBusy.value = false;
  }
}

const integrityChecks = computed(() => {
  const report = (integrityOverview.value?.latest_report ?? integrityOverview.value?.report) as Record<string, unknown> | undefined;
  const checks = report?.checks;
  if (Array.isArray(checks)) {
    return checks
      .filter((v): v is Record<string, unknown> => Boolean(v && typeof v === "object"))
      .map((v, idx) => {
        const code = String(v.code || v.name || idx);
        const checked = Number(v.checked ?? v.checked_count ?? v.total ?? 0);
        const invalid = Number(v.invalid ?? v.invalid_count ?? v.missing ?? v.issue_count ?? 0);
        return {
          code,
          name: INTEGRITY_CHECK_LABELS[code] || String(v.label || v.title || code),
          status: String(v.status || "healthy"),
          checked,
          invalid,
        };
      });
  }
  if (checks && typeof checks === "object") {
    return Object.entries(checks as Record<string, Record<string, unknown>>).map(([k, v]) => ({
      code: k,
      name: INTEGRITY_CHECK_LABELS[k] || String(v?.label || k),
      status: String(v?.status || "healthy"),
      checked: Number(v?.checked ?? 0),
      invalid: Number(v?.invalid ?? 0),
    }));
  }
  return [];
});

onMounted(() => {
  loadTasks();
  loadDiagnostics();
  loadDeliveryIntents();
  loadIntegrity();
});
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Task Center & Manual Backfill -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <ListChecks class="w-4 h-4" />
          归档任务中心（{{ filteredTasks.length }} / {{ tasks.length }}）
        </h3>
        <button type="button" class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @click="loadTasks">
          刷新任务
        </button>
      </div>

      <!-- V1-Parity Backfill Launchers -->
      <div class="flex flex-wrap items-center justify-between gap-3 p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
        <div class="text-[11px] text-[var(--skin-muted)]">
          支持按监控成员多选与三种模式（断点续传 / 智能全量扫描 / 指定起始日期）补档消息，或按三坂团体 / 单成员主页 URL 回填历史博客。
        </div>
        <div class="flex flex-wrap items-center gap-2 shrink-0">
          <button
            type="button"
            class="inline-flex items-center gap-1.5 px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] font-medium transition disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="busy"
            @click="openMsgBackfillModal"
          >
            <MessageSquare class="w-3.5 h-3.5" />
            <span>发起消息补档</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1.5 px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] font-medium transition disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="busy"
            @click="openBlogBackfillModal"
          >
            <BookOpen class="w-3.5 h-3.5" />
            <span>发起博客回填</span>
          </button>
        </div>
      </div>

      <!-- Task Filters -->
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap gap-1">
          <button v-for="t in ([['all','全部类型'],['message_backfill','消息补档'],['blog_backfill','博客回填'],['archive_integrity','完整性检查']] as const)" :key="t[0]" type="button" class="px-2 py-0.5 border text-[11px]" style="border-radius: var(--skin-radius-sm);" :class="taskTypeFilter === t[0] ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'" @click="taskTypeFilter = t[0]">
            {{ t[1] }}
          </button>
        </div>
        <div class="flex flex-wrap gap-1">
          <button v-for="s in ([['all','全部状态'],['running','执行中'],['failed','失败/中断'],['completed','已完成']] as const)" :key="s[0]" type="button" class="px-2 py-0.5 border text-[11px]" style="border-radius: var(--skin-radius-sm);" :class="taskStatusFilter === s[0] ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'" @click="taskStatusFilter = s[0]">
            {{ s[1] }}
          </button>
        </div>
      </div>

      <div v-if="tasksError" class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-500 flex items-center justify-between gap-2">
        <span>{{ tasksError }}</span>
        <button type="button" class="underline shrink-0" @click="loadTasks">重试</button>
      </div>
      <div v-if="taskMsg" class="font-mono text-[11px] text-[var(--skin-accent)]">{{ taskMsg }}</div>

      <div class="space-y-1.5 max-h-60 overflow-y-auto">
        <div
          v-for="t in filteredTasks"
          :key="t.id"
          class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="min-w-0">
            <div class="font-semibold">
              {{ taskKindLabel(t.kind) }} · <span class="text-[var(--skin-accent)] font-mono">{{ t.status }}</span>
              <span class="text-[var(--skin-muted)] font-mono ml-1">({{ t.done }}/{{ t.total }}, 失败 {{ t.failure_count }})</span>
            </div>
            <div class="text-[11px] text-[var(--skin-muted)] truncate">
              编号 {{ t.id }} {{ t.phase ? `· ${t.phase}` : "" }} {{ t.error ? `· ${t.error}` : "" }}
            </div>
          </div>
          <div class="flex items-center gap-1.5 shrink-0">
            <button type="button" class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]" @click="inspectTask(t.id)">详情</button>
            <button v-if="t.failure_count > 0" type="button" class="inline-flex items-center gap-0.5 px-2 py-0.5 border border-amber-500/40 text-amber-500 bg-[var(--skin-surface)]" :disabled="busy" @click="retryTask(t.id)">
              <RotateCw class="w-3 h-3" />
              <span>仅重试失败项</span>
            </button>
          </div>
        </div>
        <div v-if="tasksLoading && !filteredTasks.length" class="text-[var(--skin-muted)] py-3 text-center">正在加载归档任务...</div>
        <div v-else-if="!filteredTasks.length" class="text-[var(--skin-muted)] py-3 text-center">暂无匹配的归档任务</div>
      </div>

      <div v-if="selectedTask" class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2" style="border-radius: var(--skin-radius-sm);">
        <div class="flex items-center justify-between">
          <span class="font-semibold">任务详情：{{ selectedTask.task.id }}（失败明细 {{ selectedTask.items.length }} 条）</span>
          <button type="button" class="px-2 py-0.5 border border-[var(--skin-border)]" @click="selectedTask = null">关闭</button>
        </div>
        <div v-if="selectedTask.items.length" class="max-h-36 overflow-y-auto space-y-1 font-mono text-[11px]">
          <div v-for="(it, idx) in selectedTask.items" :key="idx" class="text-rose-500 break-all">
            {{ it.item_key }} — {{ it.error_message || it.status }}
          </div>
        </div>
        <div v-else class="text-[var(--skin-muted)]">无失败明细记录</div>
      </div>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <!-- Structured Route Diagnostics -->
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Activity class="w-4 h-4" />
            成员推送配置检查（{{ filteredDiagnostics.length }}）
          </h3>
          <div class="flex gap-1.5">
            <button type="button" class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @click="copyDiagnosticsSummary">
              <Copy class="w-3 h-3" />
              <span>复制摘要</span>
            </button>
            <button type="button" class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @click="loadDiagnostics">刷新</button>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <input v-model="diagSearch" type="search" placeholder="搜索成员姓名..." class="flex-1 min-w-[140px] px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);" />
          <label class="inline-flex items-center gap-1.5 cursor-pointer">
            <input v-model="diagOnlyIssues" type="checkbox" class="accent-[var(--skin-accent)]" />
            <span>仅看需处理</span>
          </label>
        </div>

        <div v-if="diagError" class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-500 flex items-center justify-between gap-2">
          <span>{{ diagError }}</span>
          <button type="button" class="underline shrink-0" @click="loadDiagnostics">重试</button>
        </div>

        <div class="space-y-1.5 max-h-56 overflow-y-auto">
          <div
            v-for="(row, idx) in filteredDiagnostics"
            :key="idx"
            class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-1.5"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="flex items-center justify-between gap-2">
              <div class="min-w-0">
                <div class="font-semibold truncate">{{ diagMemberName(row) }}</div>
                <div class="text-[11px] text-[var(--skin-muted)] truncate">
                  账号：{{ diagAccountId(row) }} · 命中路由：{{ diagApplicableCount(row) }} 条 · {{ diagSubLabel(row) }}
                  <span v-if="diagIssueReasons(row).length" class="text-amber-500"> · {{ diagIssueReasons(row).join("、") }}</span>
                </div>
              </div>
              <span
                class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] shrink-0"
                :class="diagHasIssue(row) ? 'bg-amber-500/15 text-amber-500' : 'bg-emerald-500/15 text-emerald-500'"
              >
                <AlertTriangle v-if="diagHasIssue(row)" class="w-3 h-3" />
                <CheckCircle2 v-else class="w-3 h-3" />
                <span>{{ diagHasIssue(row) ? "需处理" : "配置正常" }}</span>
              </span>
            </div>
            <div v-if="diagApplicableRoutes(row).length" class="flex flex-wrap gap-1 pt-0.5">
              <span
                v-for="(rt, rIdx) in diagApplicableRoutes(row)"
                :key="rIdx"
                class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]"
                style="border-radius: var(--skin-radius-sm);"
              >
                {{ diagFormatRouteLabel(rt) }}
              </span>
            </div>
          </div>
          <div v-if="diagLoading && !filteredDiagnostics.length" class="text-[var(--skin-muted)] py-6 text-center">
            正在加载成员推送配置诊断...
          </div>
          <div v-else-if="!filteredDiagnostics.length" class="text-[var(--skin-muted)] py-6 text-center">
            当前没有可诊断或需处理的监控成员
          </div>
        </div>
      </div>

      <!-- Member Delivery Intents -->
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <ShieldAlert class="w-4 h-4" />
            需要核实的成员投递（{{ deliveryIntents.length }}）
          </h3>
          <button type="button" class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @click="loadDeliveryIntents">刷新</button>
        </div>
        <div class="space-y-2 max-h-56 overflow-y-auto">
          <div
            v-for="(intent, idx) in deliveryIntents"
            :key="idx"
            class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="min-w-0 space-y-0.5">
              <div class="font-semibold truncate">
                {{ intentMemberLabel(intent) }}
                <span v-if="intent.message_id != null" class="font-mono text-[11px] font-normal text-[var(--skin-muted)]">· 消息 #{{ intent.message_id }}</span>
              </div>
              <div class="text-[11px] text-[var(--skin-muted)] truncate">
                投递目标：{{ intentTargetLabel(intent) }} · {{ intentStateLabel(intent) }}
              </div>
              <div v-if="intent.reason || intent.last_error" class="font-mono text-[10px] text-amber-500 truncate">
                原因：{{ intent.reason || intent.last_error }}
              </div>
            </div>
            <div v-if="String(intent.state || 'held') !== 'in_flight'" class="flex gap-1.5 shrink-0">
              <button
                type="button"
                class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] transition disabled:opacity-50"
                style="border-radius: var(--skin-radius-sm);"
                :disabled="busy"
                @click="openIntentModal(intent, 'authorize_resend')"
              >
                授权重发
              </button>
              <button
                type="button"
                class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-emerald-500 hover:text-emerald-600 dark:hover:text-emerald-400 transition disabled:opacity-50"
                style="border-radius: var(--skin-radius-sm);"
                :disabled="busy"
                @click="openIntentModal(intent, 'mark_delivered')"
              >
                标记已送达
              </button>
            </div>
          </div>
          <div v-if="!deliveryIntents.length" class="text-[var(--skin-muted)] py-6 text-center">
            当前无待恢复的成员投递意图（所有路由健康）
          </div>
        </div>
      </div>

      <!-- Structured Archive Integrity Self-Check -->
      <div
        class="lg:col-span-2 p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold">归档完整性只读检查</h3>
          <div class="flex gap-1.5">
            <button type="button" class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @click="loadIntegrity">刷新结果</button>
            <button type="button" class="px-3 py-1 text-white font-medium disabled:opacity-50" style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);" :disabled="integrityBusy" @click="startIntegrityCheck">
              {{ integrityBusy ? "检查中..." : "开始只读检查" }}
            </button>
          </div>
        </div>

        <div v-if="integrityChecks.length" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
          <div
            v-for="chk in integrityChecks"
            :key="chk.name"
            class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-1"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="font-medium truncate">{{ chk.name }}</div>
            <div class="font-mono text-[11px]" :class="chk.invalid > 0 ? 'text-amber-500' : 'text-emerald-500'">
              已检 {{ chk.checked }} · 异常 {{ chk.invalid }}
            </div>
          </div>
        </div>
        <div v-else-if="integrityLoading" class="text-[var(--skin-muted)] py-4 text-center">
          正在加载归档完整性检查结果...
        </div>
        <div v-else class="text-[var(--skin-muted)] py-4 text-center">
          尚未执行过归档完整性检查，点击右上角「开始只读检查」即可扫描数据库与媒体索引。
        </div>
      </div>
    </div>

    <!-- V1-Parity Message Backfill Modal -->
    <Teleport to="body">
      <div
        v-if="msgBackfillOpen"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="!busy && (msgBackfillOpen = false)"
      >
        <div
          class="w-full max-w-xl border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between">
            <div class="text-sm font-semibold flex items-center gap-1.5">
              <MessageSquare class="w-4 h-4 text-[var(--skin-accent)]" />
              <span>历史消息补档</span>
            </div>
            <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" :disabled="busy" @click="msgBackfillOpen = false">
              <X class="w-4 h-4" />
            </button>
          </div>

          <div class="p-5 space-y-4 max-h-[75vh] overflow-y-auto">
            <!-- Member Multi-Select Chips -->
            <div class="space-y-2">
              <div class="flex items-center justify-between gap-2">
                <span class="font-medium">
                  目标监控成员
                  <span class="text-[var(--skin-muted)] font-normal">
                    （{{ selectedBackfillMembers.length ? `已选 ${selectedBackfillMembers.length} 位` : "未选 = 全部监控成员" }}）
                  </span>
                </span>
                <div class="flex items-center gap-1.5">
                  <button
                    type="button"
                    class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)]"
                    style="border-radius: var(--skin-radius-sm);"
                    @click="selectedBackfillMembers = [...monitorMemberNames]"
                  >
                    全选
                  </button>
                  <button
                    type="button"
                    class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)]"
                    style="border-radius: var(--skin-radius-sm);"
                    @click="selectedBackfillMembers = []"
                  >
                    清空
                  </button>
                </div>
              </div>
              <div v-if="monitorMemberNames.length" class="flex flex-wrap gap-1.5 p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] max-h-36 overflow-y-auto" style="border-radius: var(--skin-radius-sm);">
                <button
                  v-for="name in monitorMemberNames"
                  :key="name"
                  type="button"
                  class="px-2.5 py-1 border text-[11px] transition-colors"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="
                    selectedBackfillMembers.includes(name)
                      ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium'
                      : 'bg-[var(--skin-surface)] border-[var(--skin-border)] text-[var(--skin-text)] hover:border-[var(--skin-accent)]'
                  "
                  @click="toggleBackfillMember(name)"
                >
                  {{ name }}
                </button>
              </div>
              <div v-else class="text-[var(--skin-muted)]">当前暂无监控成员配置，将回填所有可访问订阅成员。</div>
            </div>

            <!-- Backfill Mode Radio Cards -->
            <div class="space-y-2">
              <div class="font-medium">归档方式</div>
              <div class="space-y-2">
                <label
                  class="flex items-start gap-2.5 p-3 border cursor-pointer transition-colors"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="backfillMode === 'incremental' ? 'border-[var(--skin-accent)] bg-[var(--skin-surface-2)]' : 'border-[var(--skin-border)] bg-[var(--skin-surface)]'"
                >
                  <input v-model="backfillMode" type="radio" value="incremental" class="mt-0.5 accent-[var(--skin-accent)]" />
                  <div>
                    <div class="font-medium">断点续传（推荐）</div>
                    <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">
                      从上次归档中断处或已有最早消息继续向前补齐，速度快且不重复拉取。
                    </div>
                  </div>
                </label>

                <label
                  class="flex items-start gap-2.5 p-3 border cursor-pointer transition-colors"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="backfillMode === 'smart_full' ? 'border-[var(--skin-accent)] bg-[var(--skin-surface-2)]' : 'border-[var(--skin-border)] bg-[var(--skin-surface)]'"
                >
                  <input v-model="backfillMode" type="radio" value="smart_full" class="mt-0.5 accent-[var(--skin-accent)]" />
                  <div>
                    <div class="font-medium">智能全量扫描（换号 / 漏期推荐）</div>
                    <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">
                      重置游标进度，从最新消息完整扫描全部在期历史并自动去重，适合更换账号或怀疑中间漏归档时使用。
                    </div>
                  </div>
                </label>

                <label
                  class="flex items-start gap-2.5 p-3 border cursor-pointer transition-colors"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="backfillMode === 'custom' ? 'border-[var(--skin-accent)] bg-[var(--skin-surface-2)]' : 'border-[var(--skin-border)] bg-[var(--skin-surface)]'"
                >
                  <input v-model="backfillMode" type="radio" value="custom" class="mt-0.5 accent-[var(--skin-accent)]" />
                  <div class="flex-1 space-y-2">
                    <div>
                      <div class="font-medium">指定起始日期回填</div>
                      <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">
                        仅回填指定日期（含）之后产生的历史消息。
                      </div>
                    </div>
                    <input
                      v-if="backfillMode === 'custom'"
                      v-model="backfillFromDate"
                      type="date"
                      class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                      style="border-radius: var(--skin-radius-sm);"
                    />
                  </div>
                </label>
              </div>
            </div>

            <div v-if="msgBackfillErr" class="text-rose-500 font-mono text-[11px]">{{ msgBackfillErr }}</div>
          </div>

          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="busy"
              @click="msgBackfillOpen = false"
            >
              取消
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 px-4 py-1.5 text-white font-medium disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="busy"
              @click="startMessageBackfill"
            >
              <Play class="w-3.5 h-3.5" />
              <span>{{ busy ? "启动中..." : "开始补档" }}</span>
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- V1-Parity Blog Backfill Modal -->
    <Teleport to="body">
      <div
        v-if="blogBackfillOpen"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="!busy && (blogBackfillOpen = false)"
      >
        <div
          class="w-full max-w-lg border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between">
            <div class="text-sm font-semibold flex items-center gap-1.5">
              <BookOpen class="w-4 h-4 text-[var(--skin-accent)]" />
              <span>历史博客回填</span>
            </div>
            <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" :disabled="busy" @click="blogBackfillOpen = false">
              <X class="w-4 h-4" />
            </button>
          </div>

          <div class="p-5 space-y-4">
            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <span class="font-medium">按团体回填（支持多选）</span>
                <button
                  type="button"
                  class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)]"
                  style="border-radius: var(--skin-radius-sm);"
                  @click="selectedBlogGroups = BLOG_GROUP_OPTIONS.map((g) => g.id)"
                >
                  全选三坂
                </button>
              </div>
              <div class="grid grid-cols-3 gap-2">
                <label
                  v-for="g in BLOG_GROUP_OPTIONS"
                  :key="g.id"
                  class="flex items-center justify-center gap-1.5 px-3 py-2.5 border cursor-pointer transition-colors"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="
                    selectedBlogGroups.includes(g.id)
                      ? 'border-[var(--skin-accent)] bg-[var(--skin-surface-2)] font-medium'
                      : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'
                  "
                >
                  <input
                    type="checkbox"
                    class="accent-[var(--skin-accent)]"
                    :checked="selectedBlogGroups.includes(g.id)"
                    @change="toggleBlogGroup(g.id)"
                  />
                  <span>{{ g.label }}</span>
                </label>
              </div>
              <label class="flex items-start gap-2 p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] cursor-pointer" style="border-radius: var(--skin-radius-sm);">
                <input v-model="blogSkipImages" type="checkbox" class="mt-0.5 accent-[var(--skin-accent)]" />
                <div>
                  <div class="font-medium">不抓取本地图片（仅使用官方 CDN 图片）</div>
                  <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">
                    勾选后仅归档博客正文与官方图片 URL，不向服务器硬盘下载原图，可大幅节省存储空间（同时适用于按团与单成员回填）。
                  </div>
                </div>
              </label>
              <div class="flex justify-end pt-1">
                <button
                  type="button"
                  class="inline-flex items-center gap-1.5 px-4 py-1.5 text-white font-medium disabled:opacity-50"
                  style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
                  :disabled="busy"
                  @click="startBlogBackfill('groups')"
                >
                  <Play class="w-3.5 h-3.5" />
                  <span>{{ busy ? "启动中..." : "按已选团体回填" }}</span>
                </button>
              </div>
            </div>

            <details class="border border-[var(--skin-border)] bg-[var(--skin-surface-2)] p-3" style="border-radius: var(--skin-radius-sm);">
              <summary class="cursor-pointer font-medium select-none">高级：单成员博客主页 URL 回填</summary>
              <div class="mt-3 space-y-2">
                <input
                  v-model="backfillBlogUrl"
                  type="url"
                  placeholder="粘贴成员公式博客列表页 URL（如 https://www.nogizaka46.com/s/n46/diary/MEMBER/list?ct=...）"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
                <div class="flex justify-end">
                  <button
                    type="button"
                    class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] disabled:opacity-50"
                    style="border-radius: var(--skin-radius-sm);"
                    :disabled="busy"
                    @click="startBlogBackfill('member')"
                  >
                    按单成员 URL 回填
                  </button>
                </div>
              </div>
            </details>

            <div v-if="blogBackfillErr" class="text-rose-500 font-mono text-[11px]">{{ blogBackfillErr }}</div>
          </div>

          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="busy"
              @click="blogBackfillOpen = false"
            >
              关闭
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Styled Delivery Intent Resolution Modal -->
    <Teleport to="body">
      <div
        v-if="intentModal"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="!busy && (intentModal = null)"
      >
        <div
          class="w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between">
            <span class="text-sm font-semibold">
              {{ intentModal.action === "authorize_resend" ? "授权重发确认" : "标记已送达确认" }} · {{ intentModal.label }}
            </span>
            <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" :disabled="busy" @click="intentModal = null">
              <X class="w-4 h-4" />
            </button>
          </div>
          <div class="p-5 space-y-3">
            <div class="space-y-1.5">
              <label class="block text-[var(--skin-muted)]">请填写操作原因（写入审计记录）：</label>
              <input
                v-model="intentModal.reason"
                type="text"
                class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
            <label
              v-if="intentModal.action === 'authorize_resend'"
              class="flex items-start gap-2 p-3 border border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400 cursor-pointer"
              style="border-radius: var(--skin-radius-sm);"
            >
              <input v-model="intentModal.ackDuplicate" type="checkbox" class="mt-0.5 accent-[var(--skin-accent)]" />
              <span class="leading-relaxed">
                重复投递风险确认：我已核实该条投递状态，知晓授权重发可能导致部分群聊收到重复消息。
              </span>
            </label>
            <div v-if="intentModal.err" class="text-rose-500 font-mono text-[11px]">{{ intentModal.err }}</div>
          </div>
          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="busy"
              @click="intentModal = null"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="busy"
              @click="submitIntentModal"
            >
              {{ busy ? "提交中..." : "确认提交" }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
