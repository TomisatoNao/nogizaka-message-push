<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ListChecks, RotateCw, Activity, ShieldAlert, Play, Copy, CheckCircle2, AlertTriangle } from "lucide-vue-next";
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

// Manual Backfill (with from_date & reset)
const backfillMember = ref("");
const backfillFromDate = ref("");
const backfillReset = ref(false);
const backfillBlogGroup = ref("nogizaka");
const backfillBlogUrl = ref("");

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

function diagMemberName(row: Record<string, unknown>): string {
  return String(row.member_name || row.member || row.name || "未知成员");
}

function diagAccountId(row: Record<string, unknown>): string {
  const fa = row.fetch_account as Record<string, unknown> | undefined;
  return String(fa?.account_id || row.account || "默认");
}

function diagApplicableCount(row: Record<string, unknown>): number {
  const rs = row.route_summary as Record<string, unknown> | undefined;
  if (rs && typeof rs.applicable_route_count === "number") return rs.applicable_route_count;
  if (Array.isArray(row.routes)) return row.routes.length;
  return Number(row.route_count ?? 0);
}

function diagReasons(row: Record<string, unknown>): string[] {
  const rs = row.route_summary as Record<string, unknown> | undefined;
  if (rs && Array.isArray(rs.reasons)) return rs.reasons.map(String);
  if (Array.isArray(row.issues)) return row.issues.map(String);
  return [];
}

function diagHasIssue(row: Record<string, unknown>): boolean {
  const rs = row.route_summary as Record<string, unknown> | undefined;
  if (rs?.status === "no_applicable_route") return true;
  const sub = row.subscription as Record<string, unknown> | undefined;
  if (sub && sub.status && sub.status !== "active" && sub.status !== "subscribed") return true;
  const fa = row.fetch_account as Record<string, unknown> | undefined;
  if (fa && fa.status && fa.status !== "ok" && fa.status !== "ready" && fa.status !== "normal") return true;
  return Boolean(row.has_issue || row.warning || row.status === "warning" || row.status === "error" || (Array.isArray(row.issues) && row.issues.length > 0));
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
      const hay = `${diagMemberName(row)} ${diagAccountId(row)} ${diagReasons(row).join(" ")}`.toLowerCase();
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
  busy.value = true;
  try {
    await apiRequest("/api/archive/messages/backfill", {
      method: "POST",
      body: {
        member: backfillMember.value.trim() || undefined,
        from_date: backfillFromDate.value.trim() || undefined,
        reset: backfillReset.value,
      },
    });
    taskMsg.value = "已启动消息历史补档任务";
    store.showToast(taskMsg.value);
    await loadTasks();
  } catch (err) {
    taskMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

async function startBlogBackfill(mode: "groups" | "member") {
  busy.value = true;
  try {
    if (mode === "groups") {
      await apiRequest("/api/archive/blogs/archive_groups", {
        method: "POST",
        body: { groups: [backfillBlogGroup.value] },
      });
      taskMsg.value = `已启动 ${backfillBlogGroup.value} 团体博客回填任务`;
    } else {
      if (!backfillBlogUrl.value.trim()) return;
      await apiRequest("/api/archive/blogs/archive_member", {
        method: "POST",
        body: { url: backfillBlogUrl.value.trim() },
      });
      taskMsg.value = "已启动单成员博客回填任务";
    }
    store.showToast(taskMsg.value);
    await loadTasks();
  } catch (err) {
    taskMsg.value = err instanceof Error ? err.message : String(err);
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
    const st = diagHasIssue(r) ? `需处理（${diagReasons(r).join(", ") || "配置异常"}）` : `配置正常（${diagApplicableCount(r)} 路由）`;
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

async function resolveIntent(intent: Record<string, unknown>, action: "authorize_resend" | "mark_delivered") {
  const token = String(intent.token || intent.intent_token || "").trim();
  if (!token) {
    taskMsg.value = "该意图记录缺少恢复令牌";
    return;
  }
  const reason = window.prompt(`请填写操作原因：`, "管理员人工确认恢复")?.trim();
  if (!reason) return;
  if (action === "authorize_resend") {
    const ack = window.confirm("重复投递风险确认：授权重发可能导致部分群聊收到重复消息，确认继续？");
    if (!ack) return;
  }
  busy.value = true;
  try {
    await apiRequest("/api/member-delivery/resolve", {
      method: "POST",
      body: {
        token,
        action,
        reason,
        acknowledge_duplicate_risk: action === "authorize_resend" ? true : undefined,
      },
    });
    store.showToast("已提交投递恢复处理");
    await loadDeliveryIntents();
  } catch (err) {
    taskMsg.value = err instanceof Error ? err.message : String(err);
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

      <!-- Backfill Launchers -->
      <div class="grid grid-cols-1 md:grid-cols-3 gap-2.5 p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
        <div class="space-y-1.5">
          <div class="flex gap-1.5">
            <input v-model="backfillMember" type="text" placeholder="成员名（留空=全部）" class="flex-1 min-w-0 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]" />
            <button type="button" class="inline-flex items-center gap-1 px-2.5 py-1 text-white shrink-0" style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);" :disabled="busy" @click="startMessageBackfill">
              <Play class="w-3 h-3" />
              <span>消息补档</span>
            </button>
          </div>
          <div class="flex items-center gap-2 text-[11px]">
            <input v-model="backfillFromDate" type="text" placeholder="起始日期 YYYY-MM-DD" class="flex-1 min-w-0 px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono" />
            <label class="inline-flex items-center gap-1 shrink-0 cursor-pointer">
              <input v-model="backfillReset" type="checkbox" class="accent-[var(--skin-accent)]" />
              <span>重置进度</span>
            </label>
          </div>
        </div>

        <div class="flex gap-1.5 self-start">
          <select v-model="backfillBlogGroup" class="flex-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]">
            <option value="nogizaka">乃木坂46 博客</option>
            <option value="sakurazaka">櫻坂46 博客</option>
            <option value="hinatazaka">日向坂46 博客</option>
          </select>
          <button type="button" class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] shrink-0" :disabled="busy" @click="startBlogBackfill('groups')">
            按团回填
          </button>
        </div>

        <div class="flex gap-1.5 self-start">
          <input v-model="backfillBlogUrl" type="url" placeholder="单成员博客主页 URL..." class="flex-1 min-w-0 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]" />
          <button type="button" class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] shrink-0" :disabled="busy" @click="startBlogBackfill('member')">
            按成员回填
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
            class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="min-w-0">
              <div class="font-semibold truncate">{{ diagMemberName(row) }}</div>
              <div class="text-[11px] text-[var(--skin-muted)] truncate">
                账号：{{ diagAccountId(row) }} · 可用路由：{{ diagApplicableCount(row) }} 条
                <span v-if="diagReasons(row).length"> · {{ diagReasons(row).join(", ") }}</span>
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
            <div class="min-w-0">
              <div class="font-semibold truncate">{{ intent.member || intent.route || `记录 #${idx + 1}` }}</div>
              <div class="font-mono text-[10px] text-[var(--skin-muted)] truncate">
                状态：{{ intent.status || "pending" }} · 待发：{{ intent.pending_count ?? intent.count ?? 0 }}
              </div>
            </div>
            <div class="flex gap-1.5 shrink-0">
              <button type="button" class="px-2 py-0.5 text-white" style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);" :disabled="busy" @click="resolveIntent(intent, 'authorize_resend')">授权重发</button>
              <button type="button" class="px-2 py-0.5 border border-[var(--skin-border)]" :disabled="busy" @click="resolveIntent(intent, 'mark_delivered')">标记已送达</button>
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
  </div>
</template>
