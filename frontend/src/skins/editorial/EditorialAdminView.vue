<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
const router = useRouter();

interface DiagSummary {
  total: number;
  issues: number;
}
const diagSummary = ref<DiagSummary | null>(null);
const storageHuman = ref<string>("—");

function formatRemaining(sec: number | null | undefined): string {
  if (sec === null || sec === undefined || Number.isNaN(sec)) return "—";
  if (sec <= 0) return "已过期";
  const mins = Math.floor(sec / 60);
  const remSec = Math.floor(sec % 60);
  if (mins >= 60) {
    const hrs = Math.floor(mins / 60);
    return `${hrs} 小时 ${mins % 60} 分`;
  }
  return `${mins} 分 ${remSec} 秒`;
}

function tokenStatusLabel(status?: string): { text: string; cls: string } {
  const s = (status || "").toLowerCase();
  if (s === "normal" || s === "ok" || s === "valid") return { text: "✓ 正常", cls: "text-emerald-500" };
  if (s === "expiring" || s === "refreshing") return { text: "即将自动续期", cls: "text-amber-500" };
  if (s === "expired" || s === "error" || s === "invalid") return { text: "已失效/异常", cls: "text-rose-500" };
  return { text: "待检测", cls: "text-[var(--skin-muted)]" };
}

const tokenRows = computed(() => {
  const tokens = store.statusSnapshot?.tokens ?? {};
  const accounts = (store.config?.accounts as Record<string, Record<string, unknown>>) ?? {};
  const ids = Array.from(new Set([...Object.keys(accounts), ...Object.keys(tokens)]));
  return ids.map((id) => {
    const t = tokens[id];
    const st = tokenStatusLabel(t?.status);
    return {
      id,
      group: String(accounts[id]?.group || accounts[id]?.type || "—"),
      remaining: formatRemaining(t?.remaining),
      statusText: st.text,
      statusCls: st.cls,
      message: t?.message || "",
    };
  });
});

const recentErrorLogs = computed(() =>
  store.recentLogs
    .filter((line) => /ERROR|FAIL|✗|❌/i.test(line))
    .slice(-6)
    .reverse(),
);

const enabledChannelCount = computed(() => store.channels.filter((c) => c.enabled).length);

async function loadExtraOverview() {
  const [diagRes, storRes] = await Promise.all([
    apiRequest<{ ok: boolean; diagnostics?: Array<Record<string, unknown>> }>("/api/route-diagnostics").catch(() => null),
    apiRequest<{ ok: boolean; storage?: { app_total?: { human?: string } }; app_total?: { human?: string } }>("/api/system/storage").catch(() => null),
  ]);
  if (diagRes && Array.isArray(diagRes.diagnostics)) {
    const issues = diagRes.diagnostics.filter((r) => {
      const rs = r.route_summary as Record<string, unknown> | undefined;
      return rs?.status === "no_applicable_route" || Boolean(r.has_issue);
    }).length;
    diagSummary.value = { total: diagRes.diagnostics.length, issues };
  }
  if (storRes) {
    storageHuman.value = storRes.storage?.app_total?.human || storRes.app_total?.human || "—";
  }
}

async function refreshAll() {
  await Promise.all([store.loadOverview(), loadExtraOverview()]);
}

onMounted(() => {
  void loadExtraOverview();
});
</script>

<template>
  <div class="space-y-7 text-xs">
    <div class="flex flex-wrap items-baseline justify-between gap-4 border-b border-[var(--skin-border)] pb-3">
      <div class="text-[11px] font-mono tracking-[0.2em] uppercase text-[var(--skin-muted)]">
        EDITION CONTROL · 运行状态总览（rev: {{ store.revision || "readonly" }}）
      </div>
      <button
        type="button"
        class="px-4 py-1.5 text-xs bg-[var(--skin-text)] text-[var(--skin-bg)] tracking-wider"
        @click="refreshAll"
      >
        刷新状态
      </button>
    </div>

    <!-- Top 6 KPI Strip -->
    <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 border-y border-[var(--skin-border)] divide-y sm:divide-y-0 sm:divide-x divide-[var(--skin-border)]">
      <div class="py-4 px-3.5">
        <div class="text-[11px] tracking-widest text-[var(--skin-muted)]">容器状态</div>
        <div class="text-lg font-semibold mt-1.5" style="font-family: var(--skin-serif);">
          {{ store.health?.ready === false ? "启动中" : "运行正常" }}
        </div>
      </div>
      <div class="py-4 px-3.5">
        <div class="text-[11px] tracking-widest text-[var(--skin-muted)]">运行版本</div>
        <div class="text-sm mt-2 font-mono truncate">{{ store.health?.version || "local" }}</div>
      </div>
      <div class="py-4 px-3.5">
        <div class="text-[11px] tracking-widest text-[var(--skin-muted)]">账号 / 成员</div>
        <div class="text-lg font-semibold mt-1.5 font-mono">{{ store.accountCount }} / {{ store.monitorCount }}</div>
      </div>
      <div class="py-4 px-3.5">
        <div class="text-[11px] tracking-widest text-[var(--skin-muted)]">启用通道</div>
        <div class="text-lg font-semibold mt-1.5 font-mono">{{ enabledChannelCount }} / {{ store.channels.length }}</div>
      </div>
      <div class="py-4 px-3.5">
        <div class="text-[11px] tracking-widest text-[var(--skin-muted)]">待补偿积压</div>
        <div class="text-lg font-semibold mt-1.5 font-mono">
          {{ store.statusSnapshot?.delivery_backlog?.messages ?? 0 }} 条
        </div>
      </div>
      <div class="py-4 px-3.5">
        <div class="text-[11px] tracking-widest text-[var(--skin-muted)]">归档存储占用</div>
        <div class="text-lg font-semibold mt-1.5 font-mono">
          {{ store.storageHuman || (store.storageLoading ? "扫描中..." : storageHuman) }}
        </div>
      </div>
    </div>

    <!-- Token Remaining Table + Health & Route Diagnostics Summary -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <section class="lg:col-span-7 border border-[var(--skin-border)] bg-[var(--skin-surface)] p-4 space-y-3">
        <div class="flex items-center justify-between">
          <h3 class="text-sm font-semibold">账号凭证与 Token 剩余时间（{{ tokenRows.length }}）</h3>
          <button type="button" class="text-[11px] text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline" @click="router.replace({ query: { tab: 'accounts' } })">
            管理账号 →
          </button>
        </div>
        <div v-if="tokenRows.length" class="overflow-x-auto">
          <table class="w-full text-left border-collapse">
            <thead>
              <tr class="border-b border-[var(--skin-border)] text-[11px] text-[var(--skin-muted)]">
                <th class="py-2 pr-3 font-normal">账号</th>
                <th class="py-2 pr-3 font-normal">分组</th>
                <th class="py-2 pr-3 font-normal">状态</th>
                <th class="py-2 font-normal text-right">剩余有效时间</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[var(--skin-border)]">
              <tr v-for="row in tokenRows" :key="row.id">
                <td class="py-2 pr-3 font-mono font-medium">{{ row.id }}</td>
                <td class="py-2 pr-3 text-[var(--skin-muted)]">{{ row.group }}</td>
                <td class="py-2 pr-3 font-medium" :class="row.statusCls">{{ row.statusText }}</td>
                <td class="py-2 text-right font-mono">{{ row.remaining }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="py-4 text-[var(--skin-muted)]">暂无已配置的抓取账号</div>
      </section>

      <section class="lg:col-span-5 border border-[var(--skin-border)] bg-[var(--skin-surface)] p-4 space-y-3">
        <h3 class="text-sm font-semibold">运维健康与诊断摘要</h3>
        <div class="grid grid-cols-2 gap-2.5">
          <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]">
            <div class="text-[11px] text-[var(--skin-muted)]">Instagram 监控</div>
            <div class="font-medium mt-1">{{ store.statusSnapshot?.instagram_monitor?.running ? "运行中" : "空闲 / 未启用" }}</div>
          </div>
          <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]">
            <div class="text-[11px] text-[var(--skin-muted)]">X / Twitter 监控</div>
            <div class="font-medium mt-1">{{ store.statusSnapshot?.x_monitor?.running ? "运行中" : "空闲 / 未启用" }}</div>
          </div>
          <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]">
            <div class="text-[11px] text-[var(--skin-muted)]">暂停补偿路由</div>
            <div class="font-mono font-medium mt-1">{{ store.statusSnapshot?.delivery_backlog?.suspended_routes ?? 0 }} 条</div>
          </div>
          <button
            type="button"
            class="text-left p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] transition"
            @click="router.replace({ query: { tab: 'tasks' } })"
          >
            <div class="text-[11px] text-[var(--skin-muted)]">成员推送配置检查</div>
            <div class="font-medium mt-1" :class="diagSummary && diagSummary.issues > 0 ? 'text-amber-500' : 'text-emerald-500'">
              {{ diagSummary ? (diagSummary.issues > 0 ? `${diagSummary.issues} / ${diagSummary.total} 需处理` : `${diagSummary.total} 位全部正常`) : "查看详情 →" }}
            </div>
          </button>
        </div>

        <div class="pt-2 border-t border-[var(--skin-border)] space-y-1.5">
          <div class="flex items-center justify-between text-[11px] text-[var(--skin-muted)]">
            <span>近期错误日志（{{ recentErrorLogs.length }}）</span>
            <button type="button" class="underline hover:text-[var(--skin-text)]" @click="router.replace({ query: { tab: 'logs' } })">查看完整日志</button>
          </div>
          <div v-if="recentErrorLogs.length" class="space-y-1 max-h-28 overflow-y-auto font-mono text-[10px] text-rose-500">
            <div v-for="(line, i) in recentErrorLogs" :key="i" class="truncate">{{ line }}</div>
          </div>
          <div v-else class="text-[11px] text-emerald-500">✓ 近期运行日志无异常报错</div>
        </div>
      </section>
    </div>

    <!-- Channels Directory -->
    <div>
      <div class="flex items-center justify-between mb-3">
        <div class="text-[11px] tracking-[0.2em] text-[var(--skin-muted)] uppercase font-mono">
          CHANNELS · 推送通道名录（{{ store.channels.length }}）
        </div>
        <button type="button" class="text-[11px] text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline" @click="router.replace({ query: { tab: 'channels' } })">
          完整通道管理 →
        </button>
      </div>
      <div class="divide-y divide-[var(--skin-border)] border-y border-[var(--skin-border)]">
        <div v-for="c in store.channels" :key="c.id" class="py-3.5 flex items-center justify-between gap-4">
          <div class="min-w-0">
            <div class="text-sm font-medium truncate" style="font-family: var(--skin-serif);">{{ c.name }}</div>
            <div class="text-[11px] text-[var(--skin-muted)] font-mono mt-0.5">
              {{ c.protocol }} · {{ c.subscriptions.join(" / ") || "未订阅任何内容" }}
            </div>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <button
              type="button"
              class="text-xs px-2.5 py-1 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
              @click="store.openSubFilter(c.id)"
            >
              推送规则
            </button>
            <button
              type="button"
              class="text-xs px-3 py-1 border shrink-0 transition"
              :class="c.enabled ? 'border-[var(--skin-text)] bg-[var(--skin-text)] text-[var(--skin-bg)]' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
              @click="store.toggleChannelPreview(c.id)"
            >
              {{ c.enabled ? "已启用" : "已暂停" }}
            </button>
          </div>
        </div>
        <div v-if="!store.channels.length" class="py-6 text-xs text-[var(--skin-muted)]">当前配置未声明推送通道或需管理员登录查看。</div>
      </div>
    </div>
  </div>
</template>
