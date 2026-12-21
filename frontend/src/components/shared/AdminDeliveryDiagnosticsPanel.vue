<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Activity, ShieldAlert, Copy, CheckCircle2, AlertTriangle, X } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";
import { resolveMonitorMemberLabel } from "@/core/utils/monitorMembers";
import { resolveAccountDisplayName } from "@/core/utils/accounts";

const store = useAdminStore();

const busy = ref(false);
const diagMsg = ref("");

// Styled Delivery Intent Resolution Modal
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

// Member Delivery Intents
const deliveryIntents = ref<Array<Record<string, unknown>>>([]);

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

function diagAccountLabel(row: Record<string, unknown>): string {
  const fa = row.fetch_account as Record<string, unknown> | undefined;
  const rawId = String(fa?.account_id || row.account || "").trim();
  if (!rawId) return "未配置";
  return resolveAccountDisplayName(store.config?.accounts, rawId);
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

const filteredDiagnostics = computed(() => {
  const q = diagSearch.value.trim().toLowerCase();
  return routeDiagnostics.value.filter((row) => {
    if (diagOnlyIssues.value && !diagHasIssue(row)) return false;
    if (q) {
      const hay = `${diagMemberName(row)} ${diagAccountLabel(row)} ${diagAccountId(row)} ${diagIssueReasons(row).join(" ")}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
});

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
  const fallback = intent.member_name || intent.member || (mid != null ? `成员 #${mid}` : undefined);
  return resolveMonitorMemberLabel(store.config, mid, intent.group_type, fallback);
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
    diagMsg.value = "该意图记录缺少恢复令牌";
    store.showToast(diagMsg.value);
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

onMounted(() => {
  void loadDiagnostics();
  void loadDeliveryIntents();
});
</script>

<template>
  <div class="space-y-5 text-xs">
    <div v-if="diagMsg" class="font-mono text-[11px] text-[var(--skin-accent)]">{{ diagMsg }}</div>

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

        <div class="space-y-1.5 max-h-96 overflow-y-auto">
          <div
            v-for="(row, idx) in filteredDiagnostics"
            :key="idx"
            class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-1.5"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="flex items-center justify-between gap-2">
              <div class="min-w-0">
                <div class="font-semibold truncate">{{ diagMemberName(row) }}</div>
                <div class="text-[11px] text-[var(--skin-muted)] truncate" :title="diagAccountId(row)">
                  账号：{{ diagAccountLabel(row) }} · 命中路由：{{ diagApplicableCount(row) }} 条 · {{ diagSubLabel(row) }}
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
        <div class="space-y-2 max-h-96 overflow-y-auto">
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
    </div>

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
