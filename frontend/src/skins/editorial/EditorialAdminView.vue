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
const revExpanded = ref(false);
const revCopied = ref(false);
const polling = ref(false);

async function triggerQuickPoll() {
  polling.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/poll", { method: "POST" });
    store.showToast(res.message || "已触发立即巡查");
  } catch (err) {
    store.showToast(err instanceof Error ? err.message : "触发巡查失败");
  } finally {
    polling.value = false;
  }
}

const fullRevision = computed(() => String(store.revision || "").trim());
const shortRevision = computed(() => {
  if (!fullRevision.value) return "readonly";
  return fullRevision.value.length > 8 ? fullRevision.value.slice(0, 8) : fullRevision.value;
});

async function copyRevision() {
  if (!fullRevision.value) return;
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(fullRevision.value);
    } else {
      const ta = document.createElement("textarea");
      ta.value = fullRevision.value;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    revCopied.value = true;
    setTimeout(() => {
      revCopied.value = false;
    }, 1500);
  } catch {
    // Ignore copy error.
  }
}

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

function resolveTokenRowState(
  status?: string,
  remaining?: number | null,
): { text: string; cls: string; remainingText: string } {
  const s = (status || "").toLowerCase();
  const hasRemaining = typeof remaining === "number" && !Number.isNaN(remaining);
  if (s === "normal" || s === "ok" || s === "valid") {
    return { text: "✓ 正常", cls: "text-emerald-500", remainingText: formatRemaining(remaining) };
  }
  if (s === "expiring" || s === "refreshing") {
    return { text: "即将自动续期", cls: "text-amber-500", remainingText: formatRemaining(remaining) };
  }
  if (s === "expired" || s === "error" || s === "invalid") {
    return { text: "已失效/异常", cls: "text-rose-500", remainingText: formatRemaining(remaining) };
  }
  if (hasRemaining && remaining <= 0) {
    return { text: "已失效/异常", cls: "text-rose-500", remainingText: "已过期" };
  }
  if (hasRemaining && remaining > 0) {
    return { text: "✓ 正常", cls: "text-emerald-500", remainingText: formatRemaining(remaining) };
  }
  return { text: "检测中…", cls: "text-[var(--skin-muted)]", remainingText: "—" };
}

const tokenChecking = computed(() => !store.statusSnapshot);

const tokenRows = computed(() => {
  if (!store.statusSnapshot) return [];
  const tokens = store.statusSnapshot?.tokens ?? {};
  const accounts = (store.config?.accounts as Record<string, Record<string, unknown>>) ?? {};
  const ids = Array.from(new Set([...Object.keys(accounts), ...Object.keys(tokens)]));
  return ids.map((id) => {
    const t = tokens[id];
    const st = resolveTokenRowState(t?.status ?? undefined, t?.remaining);
    return {
      id,
      group: String(accounts[id]?.group || accounts[id]?.type || "—"),
      remaining: st.remainingText,
      statusText: st.text,
      statusCls: st.cls,
      message: t?.message || "",
    };
  });
});

const recentIssueEntries = computed(() => store.recentIssues.slice(-6).reverse());

const translatorCooldown = computed(() => {
  const snap = store.statusSnapshot?.translator_cooldowns;
  const models = Array.isArray(snap?.models) ? snap.models : [];
  const primaryCooling = Boolean(snap?.primary_key_cooling);
  return {
    active: primaryCooling || models.length > 0,
    primaryCooling,
    primaryRemaining: formatRemaining(snap?.primary_key_remaining_seconds),
    primaryReason: snap?.primary_key_reason || "鉴权或配额异常",
    models: models.map((m) => ({
      name: m.name,
      reason: m.reason || "请求受阻",
      remainingText: formatRemaining(m.remaining_seconds),
    })),
  };
});

const enabledChannelCount = computed(() => store.channels.filter((c) => c.enabled).length);

const igMonitorStatus = computed(() => {
  const platforms = (store.config?.platforms as Record<string, Record<string, unknown>>) ?? {};
  const enabled = Boolean(platforms.instagram?.enabled);
  if (!enabled) return { text: "未启用", cls: "text-[var(--skin-muted)]" };
  return store.statusSnapshot?.instagram_monitor?.running
    ? { text: "运行中", cls: "text-emerald-500" }
    : { text: "空闲 / 等待中", cls: "text-[var(--skin-muted)]" };
});

const xMonitorStatus = computed(() => {
  const platforms = (store.config?.platforms as Record<string, Record<string, unknown>>) ?? {};
  const enabled = Boolean(platforms.x?.enabled);
  if (!enabled) return { text: "未启用", cls: "text-[var(--skin-muted)]" };
  return store.statusSnapshot?.x_monitor?.running
    ? { text: "运行中", cls: "text-emerald-500" }
    : { text: "空闲 / 等待中", cls: "text-[var(--skin-muted)]" };
});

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
  <div class="w-full min-w-0 space-y-6 md:space-y-7 text-xs">
    <div class="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--skin-border)] pb-3">
      <div class="min-w-0 flex-1 space-y-1">
        <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] font-mono tracking-[0.14em] md:tracking-[0.2em] uppercase text-[var(--skin-muted)]">
          <span>EDITION CONTROL · 运行状态总览</span>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-1.5 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] normal-case tracking-normal transition"
            style="border-radius: var(--skin-radius-sm);"
            :title="fullRevision ? '点击展开或收起完整 REV 哈希' : ''"
            @click="revExpanded = !revExpanded"
          >
            <span>rev: {{ shortRevision }}</span>
          </button>
          <button
            v-if="fullRevision"
            type="button"
            class="text-[10px] underline normal-case tracking-normal text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
            @click="copyRevision"
          >
            {{ revCopied ? "已复制" : "复制" }}
          </button>
        </div>
        <div
          v-if="revExpanded && fullRevision"
          class="font-mono text-[10px] text-[var(--skin-muted)] bg-[var(--skin-surface-2)] px-2 py-1 border border-[var(--skin-border)] break-all"
          style="border-radius: var(--skin-radius-sm);"
        >
          {{ fullRevision }}
        </div>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <button
          type="button"
          class="shrink-0 min-h-[38px] md:min-h-0 px-3.5 py-1.5 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition tracking-wider disabled:opacity-50"
          style="border-radius: var(--skin-radius-sm);"
          :disabled="polling"
          @click="triggerQuickPoll"
        >
          {{ polling ? "巡查中…" : "立即巡查" }}
        </button>
        <button
          type="button"
          class="sk-btn-primary shrink-0 min-h-[38px] md:min-h-0 px-4 py-1.5 text-xs bg-[var(--skin-accent)] text-white font-medium hover:opacity-90 transition tracking-wider"
          style="border-radius: var(--skin-radius-sm);"
          @click="refreshAll"
        >
          刷新状态
        </button>
      </div>
    </div>

    <!-- Top 6 KPI Strip -->
    <div
      class="sk-card grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 border-y border-[var(--skin-border)] divide-y sm:divide-y-0 sm:divide-x divide-[var(--skin-border)]"
      style="border-radius: var(--skin-radius);"
    >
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

    <!-- Progressive-disclosure Translator Cooldown Alert (only visible when cooling) -->
    <section
      v-if="translatorCooldown.active"
      class="sk-card border border-amber-500/35 bg-amber-500/8 p-4 space-y-2.5"
      style="border-radius: var(--skin-radius);"
      aria-label="AI 翻译模型冷却状态"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex items-center gap-2">
          <h3 class="text-sm font-semibold text-amber-700 dark:text-amber-300">AI 翻译冷却保护中</h3>
          <span class="px-1.5 py-0.5 rounded text-[10px] font-medium bg-amber-500/15 text-amber-700 dark:text-amber-300">
            自动跳过受限节点
          </span>
        </div>
        <button
          type="button"
          class="text-[11px] text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline"
          @click="router.replace({ query: { tab: 'ai', sub: 'routes' } })"
        >
          模型配置 →
        </button>
      </div>
      <div
        v-if="translatorCooldown.primaryCooling"
        class="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border border-amber-500/25 bg-[var(--skin-surface)]"
        style="border-radius: var(--skin-radius-sm);"
      >
        <span>
          主用付费 Gemini Key 已暂停 · <span class="text-[var(--skin-muted)]">{{ translatorCooldown.primaryReason }}</span>
        </span>
        <span class="font-mono tabular-nums text-amber-700 dark:text-amber-300">
          剩余 {{ translatorCooldown.primaryRemaining }}
        </span>
      </div>
      <div v-if="translatorCooldown.models.length" class="flex flex-wrap gap-1.5">
        <span
          v-for="m in translatorCooldown.models"
          :key="m.name"
          class="inline-flex items-center gap-1.5 px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono text-[10.5px]"
          style="border-radius: var(--skin-radius-sm);"
        >
          <span class="font-semibold">{{ m.name }}</span>
          <span class="text-[var(--skin-muted)]">{{ m.reason }}</span>
          <span class="tabular-nums text-amber-700 dark:text-amber-300">{{ m.remainingText }}</span>
        </span>
      </div>
    </section>

    <!-- Token Remaining Table + Health & Route Diagnostics Summary -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <section
        class="sk-card lg:col-span-7 border border-[var(--skin-border)] bg-[var(--skin-surface)] p-4 space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between">
          <h3 class="text-sm font-semibold">账号凭证与 Token 剩余时间（{{ tokenRows.length }}）</h3>
          <button type="button" class="text-[11px] text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline" @click="router.replace({ query: { tab: 'monitor', sub: 'accounts' } })">
            管理账号 →
          </button>
        </div>
        <div v-if="tokenChecking" class="py-6 text-center text-[var(--skin-muted)] font-mono">
          凭证状态检测中…
        </div>
        <div v-else-if="tokenRows.length" class="overflow-x-auto">
          <table class="w-full text-left border-collapse">
            <thead>
              <tr class="border-b border-[var(--skin-border)] text-[11px] text-[var(--skin-muted)]">
                <th class="py-2 pr-3 font-normal whitespace-nowrap">账号</th>
                <th class="py-2 pr-3 font-normal whitespace-nowrap">分组</th>
                <th class="py-2 pr-3 font-normal whitespace-nowrap">状态</th>
                <th class="py-2 font-normal text-right whitespace-nowrap">剩余有效时间</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[var(--skin-border)]">
              <tr v-for="row in tokenRows" :key="row.id">
                <td class="py-2 pr-3 font-mono font-medium break-anywhere">{{ row.id }}</td>
                <td class="py-2 pr-3 text-[var(--skin-muted)] whitespace-nowrap">{{ row.group }}</td>
                <td class="py-2 pr-3 font-medium whitespace-nowrap" :class="row.statusCls">{{ row.statusText }}</td>
                <td class="py-2 text-right font-mono tabular-nums whitespace-nowrap">{{ row.remaining }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="py-4 text-[var(--skin-muted)]">暂无已配置的抓取账号</div>
      </section>

      <section
        class="sk-card lg:col-span-5 border border-[var(--skin-border)] bg-[var(--skin-surface)] p-4 space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold">运维健康与诊断摘要</h3>
        <div class="grid grid-cols-2 gap-2.5">
          <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
            <div class="text-[11px] text-[var(--skin-muted)]">Instagram 监控</div>
            <div class="font-medium mt-1" :class="igMonitorStatus.cls">{{ igMonitorStatus.text }}</div>
          </div>
          <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
            <div class="text-[11px] text-[var(--skin-muted)]">X / Twitter 监控</div>
            <div class="font-medium mt-1" :class="xMonitorStatus.cls">{{ xMonitorStatus.text }}</div>
          </div>
          <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
            <div class="text-[11px] text-[var(--skin-muted)]">暂停补偿路由</div>
            <div class="font-mono font-medium mt-1">{{ store.statusSnapshot?.delivery_backlog?.suspended_routes ?? 0 }} 条</div>
          </div>
          <button
            type="button"
            class="text-left p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] transition"
            style="border-radius: var(--skin-radius-sm);"
            @click="router.replace({ query: { tab: 'channels', sub: 'diagnostics' } })"
          >
            <div class="text-[11px] text-[var(--skin-muted)]">成员推送配置检查</div>
            <div class="font-medium mt-1" :class="diagSummary && diagSummary.issues > 0 ? 'text-amber-500' : 'text-emerald-500'">
              {{ diagSummary ? (diagSummary.issues > 0 ? `${diagSummary.issues} / ${diagSummary.total} 需处理` : `${diagSummary.total} 位全部正常`) : "查看详情 →" }}
            </div>
          </button>
        </div>

        <div class="pt-2 border-t border-[var(--skin-border)] flex items-center justify-between text-[11px]">
          <span class="text-[var(--skin-muted)]">推送通道配置（已启用 {{ enabledChannelCount }} / {{ store.channels.length }}）</span>
          <button type="button" class="underline text-[var(--skin-accent)] hover:opacity-80" @click="router.replace({ query: { tab: 'channels' } })">
            前往推送通道与 Bot →
          </button>
        </div>

        <div class="pt-2 border-t border-[var(--skin-border)] space-y-1.5">
          <div class="flex items-center justify-between text-[11px] text-[var(--skin-muted)]">
            <span>近期异常与告警（{{ recentIssueEntries.length }}）</span>
            <button
              type="button"
              class="underline hover:text-[var(--skin-text)]"
              @click="router.replace({ query: recentIssueEntries.length ? { tab: 'system', logSource: 'issues' } : { tab: 'system' } })"
            >
              查看完整日志
            </button>
          </div>
          <div v-if="recentIssueEntries.length" class="space-y-1 max-h-32 overflow-y-auto font-mono text-[10px]">
            <div
              v-for="entry in recentIssueEntries"
              :key="entry.key"
              class="flex items-baseline gap-1.5 min-w-0"
              :class="entry.level === 'ERROR' ? 'text-rose-500' : 'text-amber-600 dark:text-amber-400'"
            >
              <span v-if="entry.ts" class="shrink-0 text-[var(--skin-muted)] tabular-nums">{{ entry.ts }}</span>
              <span
                class="shrink-0 px-1 rounded text-[9px] font-bold"
                :class="entry.level === 'ERROR' ? 'bg-rose-500/15 text-rose-600 dark:text-rose-400' : 'bg-amber-500/15 text-amber-700 dark:text-amber-300'"
              >
                {{ entry.level }}
              </span>
              <span
                v-if="entry.count && entry.count > 1"
                class="shrink-0 px-1 rounded text-[9px] font-semibold tabular-nums bg-[var(--skin-surface-2)] border border-[var(--skin-border)] text-[var(--skin-muted)]"
                :title="`相同日志已折叠 ${entry.count} 次`"
              >×{{ entry.count }}</span>
              <span class="truncate">{{ entry.text }}</span>
            </div>
          </div>
          <div v-else class="text-[11px] text-emerald-500">✓ 近期运行日志无异常告警</div>
        </div>
      </section>
    </div>
  </div>
</template>
