<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ListChecks, RotateCw, Activity, ShieldAlert, Play } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

// Task Center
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
const selectedTask = ref<{ task: ArchiveTask; items: Array<Record<string, unknown>>; retry_supported: boolean } | null>(null);
const taskMsg = ref("");
const busy = ref(false);

// Manual Backfill
const backfillMember = ref("");
const backfillBlogGroup = ref("nogizaka");
const backfillBlogUrl = ref("");

// Route Diagnostics
const routeDiagnostics = ref<Record<string, unknown> | null>(null);

// Member Delivery Intents
const deliveryIntents = ref<Array<Record<string, unknown>>>([]);

// Archive Integrity Self-Check (Phase R2)
const integrityData = ref<Record<string, unknown> | null>(null);
const integrityBusy = ref(false);

async function loadIntegrity() {
  try {
    const res = await apiRequest<Record<string, unknown>>("/api/archive/integrity");
    integrityData.value = res;
  } catch {
    integrityData.value = null;
  }
}

async function startIntegrityCheck() {
  integrityBusy.value = true;
  try {
    await apiRequest("/api/archive/integrity/check", { method: "POST", body: {} });
    store.showToast("已启动归档完整性自检任务");
    await Promise.all([loadIntegrity(), loadTasks()]);
  } catch (err) {
    taskMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    integrityBusy.value = false;
  }
}

async function loadTasks() {
  try {
    const res = await apiRequest<{ ok: boolean; tasks?: ArchiveTask[] }>("/api/archive/tasks?limit=20");
    tasks.value = res.tasks ?? [];
  } catch {
    tasks.value = [];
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
      body: { member: backfillMember.value.trim() || undefined },
    });
    taskMsg.value = "已启动消息历史回填任务";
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
  try {
    const res = await apiRequest<{ ok: boolean; diagnostics?: unknown }>("/api/route-diagnostics");
    routeDiagnostics.value = (res.diagnostics ?? res) as Record<string, unknown>;
  } catch {
    routeDiagnostics.value = null;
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
    taskMsg.value = "该意图记录缺少恢复令牌 token";
    return;
  }
  const reason = window.prompt(`请填写操作原因（${action}）：`, "管理员人工确认恢复")?.trim();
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
    store.showToast(`已执行恢复操作 (${action})`);
    await loadDeliveryIntents();
  } catch (err) {
    taskMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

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
          持久化任务中心与手动回填（{{ tasks.length }}）
        </h3>
        <button type="button" class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @click="loadTasks">
          刷新任务
        </button>
      </div>

      <!-- Backfill Launchers -->
      <div class="grid grid-cols-1 md:grid-cols-3 gap-2.5 p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
        <div class="flex gap-1.5">
          <input
            v-model="backfillMember"
            type="text"
            placeholder="成员名（留空=全部）"
            class="flex-1 min-w-0 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
          />
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1 text-white shrink-0"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="busy"
            @click="startMessageBackfill"
          >
            <Play class="w-3 h-3" />
            <span>消息回填</span>
          </button>
        </div>
        <div class="flex gap-1.5">
          <select v-model="backfillBlogGroup" class="flex-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]">
            <option value="nogizaka">乃木坂46 博客</option>
            <option value="sakurazaka">櫻坂46 博客</option>
            <option value="hinatazaka">日向坂46 博客</option>
          </select>
          <button
            type="button"
            class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] shrink-0"
            :disabled="busy"
            @click="startBlogBackfill('groups')"
          >
            按团回填
          </button>
        </div>
        <div class="flex gap-1.5">
          <input
            v-model="backfillBlogUrl"
            type="url"
            placeholder="单成员博客主页 URL..."
            class="flex-1 min-w-0 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
          />
          <button
            type="button"
            class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] shrink-0"
            :disabled="busy"
            @click="startBlogBackfill('member')"
          >
            按成员回填
          </button>
        </div>
      </div>

      <div v-if="taskMsg" class="font-mono text-[11px] text-[var(--skin-accent)]">{{ taskMsg }}</div>

      <div class="space-y-1.5 max-h-60 overflow-y-auto">
        <div
          v-for="t in tasks"
          :key="t.id"
          class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="min-w-0">
            <div class="font-mono font-semibold">
              {{ t.kind }} · <span class="text-[var(--skin-accent)]">{{ t.status }}</span>
              <span class="text-[var(--skin-muted)] ml-1">({{ t.done }}/{{ t.total }}, 失败 {{ t.failure_count }})</span>
            </div>
            <div class="text-[11px] text-[var(--skin-muted)] truncate">
              ID: {{ t.id }} {{ t.phase ? `· ${t.phase}` : "" }} {{ t.error ? `· ${t.error}` : "" }}
            </div>
          </div>
          <div class="flex items-center gap-1.5 shrink-0">
            <button type="button" class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]" @click="inspectTask(t.id)">详情</button>
            <button
              v-if="t.failure_count > 0"
              type="button"
              class="inline-flex items-center gap-0.5 px-2 py-0.5 border border-amber-500/40 text-amber-500 bg-[var(--skin-surface)]"
              :disabled="busy"
              @click="retryTask(t.id)"
            >
              <RotateCw class="w-3 h-3" />
              <span>仅重试失败项</span>
            </button>
          </div>
        </div>
        <div v-if="!tasks.length" class="text-[var(--skin-muted)] py-3 text-center">暂无持久化归档任务</div>
      </div>

      <!-- Task Detail Drawer -->
      <div v-if="selectedTask" class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2" style="border-radius: var(--skin-radius-sm);">
        <div class="flex items-center justify-between">
          <span class="font-mono font-semibold">任务详情：{{ selectedTask.task.id }}（失败明细 {{ selectedTask.items.length }} 条）</span>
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
      <!-- Route Diagnostics -->
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Activity class="w-4 h-4" />
            路由诊断面板（只读快照）
          </h3>
          <button type="button" class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" :disabled="busy" @click="loadDiagnostics">刷新诊断</button>
        </div>
        <pre class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] max-h-52 overflow-y-auto font-mono text-[11px] whitespace-pre-wrap break-all">{{ routeDiagnostics ? JSON.stringify(routeDiagnostics, null, 2) : "暂无诊断数据" }}</pre>
      </div>

      <!-- Member Delivery Intents & Recovery -->
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <ShieldAlert class="w-4 h-4" />
            成员发送意图与补偿恢复（{{ deliveryIntents.length }}）
          </h3>
          <button type="button" class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @click="loadDeliveryIntents">刷新</button>
        </div>
        <div class="space-y-2 max-h-52 overflow-y-auto">
          <div
            v-for="(intent, idx) in deliveryIntents"
            :key="idx"
            class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="min-w-0">
              <div class="font-semibold truncate">{{ intent.member || intent.route || `Intent #${idx + 1}` }}</div>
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
      <!-- Archive Integrity Self-Check Panel -->
      <div
        class="lg:col-span-2 p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold">归档完整性只读自检（<code>/api/archive/integrity</code>）</h3>
          <div class="flex gap-1.5">
            <button type="button" class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @click="loadIntegrity">刷新</button>
            <button
              type="button"
              class="px-3 py-1 text-white font-medium disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="integrityBusy"
              @click="startIntegrityCheck"
            >
              {{ integrityBusy ? "自检中..." : "立即启动完整性自检" }}
            </button>
          </div>
        </div>
        <pre class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] max-h-48 overflow-y-auto font-mono text-[11px] whitespace-pre-wrap break-all">{{ integrityData ? JSON.stringify(integrityData, null, 2) : "暂无自检记录" }}</pre>
      </div>
    </div>
  </div>
</template>
