<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import NumberFlow from "@number-flow/vue";
import { ArrowRight, RefreshCw, Zap } from "lucide-vue-next";
import { ApiError, apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";
import { resolveAccountDisplayName } from "@/core/utils/accounts";
import AdminRevisionPill from "@/components/shared/AdminRevisionPill.vue";
import triSlashUrl from "./assets/tri-slash.svg";

const store = useAdminStore();
const router = useRouter();

interface DiagSummary {
  total: number;
  issues: number;
}
const diagSummary = ref<DiagSummary | null>(null);
const storageHuman = ref<string>("—");
const appVersion = ref<string>("");
const appGitSha = ref<string>("");
const refreshing = ref(false);
const polling = ref(false);

const displayAppVersion = computed(() => appVersion.value || String(store.health?.version || "").trim());
const displayAppGitSha = computed(() => appGitSha.value || String(store.health?.git_sha || "").trim());

const startupAlert = computed(() => {
  const h = store.health;
  if (!h) {
    return { active: false, state: "", title: "", badge: "", reasons: [] as string[] };
  }
  const startupState = String(h.startup_state || "").toUpperCase();
  const status = String(h.status || "").toLowerCase();
  const isDegraded = startupState === "DEGRADED" || status === "degraded";
  const isStarting = startupState === "STARTING" || status === "starting";
  if (!isDegraded && !isStarting) {
    return { active: false, state: startupState, title: "", badge: "", reasons: [] as string[] };
  }
  const reasons = Array.isArray(h.reasons)
    ? h.reasons.map((item) => String(item || "").trim()).filter(Boolean)
    : [];
  return {
    active: true,
    state: isDegraded ? "DEGRADED" : "STARTING",
    title: isDegraded ? "服务处于降级状态" : "服务正在启动自检",
    badge: isDegraded ? "DEGRADED" : "STARTING",
    reasons,
  };
});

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
): { text: string; tone: "ok" | "warn" | "err" | "muted"; remainingText: string } {
  const s = (status || "").toLowerCase();
  const hasRemaining = typeof remaining === "number" && !Number.isNaN(remaining);
  if (s === "normal" || s === "ok" || s === "valid") {
    return { text: "正常", tone: "ok", remainingText: formatRemaining(remaining) };
  }
  if (s === "expiring" || s === "refreshing") {
    return { text: "即将续期", tone: "warn", remainingText: formatRemaining(remaining) };
  }
  if (s === "expired" || s === "error" || s === "invalid") {
    return { text: "已失效", tone: "err", remainingText: formatRemaining(remaining) };
  }
  if (hasRemaining && remaining <= 0) {
    return { text: "已过期", tone: "err", remainingText: "已过期" };
  }
  if (hasRemaining && remaining > 0) {
    return { text: "正常", tone: "ok", remainingText: formatRemaining(remaining) };
  }
  return { text: "检测中…", tone: "muted", remainingText: "—" };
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
    const displayName = resolveAccountDisplayName(accounts, id);
    return {
      id,
      displayName,
      hasCustomName: displayName !== id,
      group: String(accounts[id]?.group || accounts[id]?.type || "—"),
      remaining: st.remainingText,
      statusText: st.text,
      tone: st.tone,
      message: t?.message || "",
    };
  });
});

const healthyTokenCount = computed(() => tokenRows.value.filter((r) => r.tone === "ok").length);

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

const issueCountSummary = computed(() => {
  const errCount = store.logStats?.error ?? store.recentIssues.filter((e) => e.level === "ERROR").length;
  const warnCount = store.logStats?.warn ?? store.recentIssues.filter((e) => e.level === "WARN").length;
  return { errCount, warnCount };
});

function openLogsTab(preferIssues = false) {
  router.replace({
    query: preferIssues ? { tab: "system", logSource: "issues" } : { tab: "system" },
  });
}

async function handleQuickPoll() {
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

const enabledChannelCount = computed(() => store.channels.filter((c) => c.enabled).length);

const igMonitorStatus = computed(() => {
  const platforms = (store.config?.platforms as Record<string, Record<string, unknown>>) ?? {};
  const enabled = Boolean(platforms.instagram?.enabled);
  if (!enabled) return { text: "未启用", tone: "muted" as const };
  return store.statusSnapshot?.instagram_monitor?.running
    ? { text: "运行中", tone: "ok" as const }
    : { text: "待命", tone: "warn" as const };
});

const xMonitorStatus = computed(() => {
  const platforms = (store.config?.platforms as Record<string, Record<string, unknown>>) ?? {};
  const enabled = Boolean(platforms.x?.enabled);
  if (!enabled) return { text: "未启用", tone: "muted" as const };
  return store.statusSnapshot?.x_monitor?.running
    ? { text: "运行中", tone: "ok" as const }
    : { text: "待命", tone: "warn" as const };
});

const backlogCount = computed(() => store.statusSnapshot?.delivery_backlog?.messages ?? 0);
const suspendedRouteCount = computed(() => store.statusSnapshot?.delivery_backlog?.suspended_routes ?? 0);

async function loadExtraStats() {
  try {
    const d = await apiRequest<{
      diagnostics?: Array<Record<string, unknown>>;
      routes?: Array<{ health_state?: string }>;
      summary?: { total?: number; issues?: number };
    }>("/api/route-diagnostics");
    if (d?.summary && typeof d.summary.total === "number") {
      diagSummary.value = { total: d.summary.total, issues: d.summary.issues ?? 0 };
    } else if (Array.isArray(d?.diagnostics)) {
      const issues = d.diagnostics.filter((r) => {
        const rs = r.route_summary as Record<string, unknown> | undefined;
        return rs?.status === "no_applicable_route" || Boolean(r.has_issue);
      }).length;
      diagSummary.value = { total: d.diagnostics.length, issues };
    } else if (Array.isArray(d?.routes)) {
      const issues = d.routes.filter((r) => r.health_state && r.health_state !== "healthy").length;
      diagSummary.value = { total: d.routes.length, issues };
    }
  } catch {
    diagSummary.value = null;
  }

  if (store.storageHuman) {
    storageHuman.value = store.storageHuman;
  } else if (!store.storageLoading) {
    void store.loadStorageSummary(false);
  }

  try {
    const h = await apiRequest<{ version?: string; git_sha?: string }>("/api/health/status");
    if (h?.version) appVersion.value = String(h.version).trim();
    if (h?.git_sha) appGitSha.value = String(h.git_sha).trim();
  } catch (err) {
    if (err instanceof ApiError && err.payload) {
      if (err.payload.version) appVersion.value = String(err.payload.version).trim();
      if (err.payload.git_sha) appGitSha.value = String(err.payload.git_sha).trim();
    }
  }
}

async function handleRefresh() {
  refreshing.value = true;
  try {
    await Promise.all([store.loadOverview(), loadExtraStats()]);
  } finally {
    refreshing.value = false;
  }
}

onMounted(() => {
  loadExtraStats();
});
</script>

<template>
  <div class="space-y-5">
    <!-- Hero Status Banner (100% aligned with Archive Home Hero) -->
    <section class="sk-ov-hero">
      <div class="min-w-0 flex-1">
        <div class="sk-ov-kicker">
          <img :src="triSlashUrl" alt="" />
          <span>SAKAMICHI ADMIN</span>
        </div>
        <h1 class="sk-ov-title">运行状态总览</h1>
        <p class="sk-ov-sub">统一监控坂道三团账号凭证、推送通道、归档存储与路由健康</p>
        <div class="sk-ov-meta-row">
          <span class="sk-ov-meta-group">
            <span class="sk-ov-meta-label">配置快照</span>
            <AdminRevisionPill :revision="store.revision" variant="sakamichi" />
          </span>
          <span
            v-if="displayAppVersion"
            class="sk-ov-pill"
            :title="displayAppGitSha ? `运行镜像提交：${displayAppGitSha}` : `当前运行版本：${displayAppVersion}`"
          >
            <span class="opacity-65">运行版本</span>
            <span>{{ displayAppVersion }}</span>
          </span>
        </div>
      </div>

      <div class="sk-ov-actions">
        <button type="button" class="sk-ov-btn-primary" :disabled="refreshing" @click="handleRefresh">
          <RefreshCw :size="14" :class="{ 'animate-spin': refreshing }" aria-hidden="true" />
          <span>{{ refreshing ? "刷新中…" : "刷新状态" }}</span>
        </button>
        <button type="button" class="sk-ov-btn-ghost" :disabled="polling" @click="handleQuickPoll">
          <Zap :size="14" aria-hidden="true" />
          <span>{{ polling ? "巡查中…" : "立即巡查" }}</span>
        </button>
        <button type="button" class="sk-ov-btn-ghost" @click="openLogsTab(false)">
          <span>查看日志</span>
          <ArrowRight :size="14" aria-hidden="true" />
        </button>
      </div>
    </section>

    <!-- 4-Column Clickable Stats Card (1:1 Archive Home stats-card geometry) -->
    <section class="stats-card">
      <div class="stats-grid">
        <button type="button" class="stat-cell text-left bg-transparent w-full text-[var(--skin-text)]" @click="router.replace({ query: { tab: 'channels' } })">
          <div class="stat-label"><span class="stat-dot" style="background:#7c4da8;" />推送通道</div>
          <div class="stat-val"><NumberFlow :value="enabledChannelCount" /><span class="stat-unit"> / {{ store.channels.length }} 启用</span></div>
          <div class="stat-sub">QQ / NapCat / Telegram 推送路由</div>
        </button>

        <button type="button" class="stat-cell text-left bg-transparent w-full text-[var(--skin-text)]" @click="router.replace({ query: { tab: 'monitor' } })">
          <div class="stat-label"><span class="stat-dot" style="background:#d96b98;" />账号与监控</div>
          <div class="stat-val">
            <template v-if="tokenChecking">…</template>
            <NumberFlow v-else :value="healthyTokenCount" /><span class="stat-unit"> / {{ tokenRows.length }} 正常</span>
          </div>
          <div class="stat-sub">IG：{{ igMonitorStatus.text }} · X：{{ xMonitorStatus.text }}</div>
        </button>

        <button type="button" class="stat-cell text-left bg-transparent w-full text-[var(--skin-text)]" @click="router.replace({ query: { tab: 'archive', sub: 'storage' } })">
          <div class="stat-label"><span class="stat-dot" style="background:#3b99d4;" />归档存储</div>
          <div class="stat-val">{{ store.storageHuman || storageHuman }}</div>
          <div class="stat-sub">消息、博客数据库与高清媒体</div>
        </button>

        <button type="button" class="stat-cell text-left bg-transparent w-full text-[var(--skin-text)]" @click="router.replace({ query: { tab: 'channels', sub: 'diagnostics' } })">
          <div class="stat-label"><span class="stat-dot" :style="{ background: diagSummary && diagSummary.issues > 0 ? '#d97706' : 'var(--skin-muted)' }" />路由与积压</div>
          <div class="stat-val">
            <template v-if="!diagSummary">—</template>
            <template v-else-if="diagSummary.issues === 0">全部正常</template>
            <template v-else><NumberFlow :value="diagSummary.issues" /><span class="stat-unit"> 项待关注</span></template>
          </div>
          <div class="stat-sub">待补偿 {{ backlogCount }} 条 · 暂停路由 {{ suspendedRouteCount }} 条</div>
        </button>
      </div>
    </section>

    <!-- Progressive-disclosure Startup Degraded/Starting Alert -->
    <section
      v-if="startupAlert.active"
      class="sk-ov-card border border-amber-500/35 bg-amber-500/8"
      aria-label="系统启动降级状态"
    >
      <div class="sk-ov-card-hd">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="sk-ov-card-title text-amber-700 dark:text-amber-300">{{ startupAlert.title }}</h2>
          <span class="sk-ov-log-badge is-warn">{{ startupAlert.badge }}</span>
        </div>
        <button type="button" class="sk-ov-card-link" @click="openLogsTab(true)">
          查看异常日志 →
        </button>
      </div>
      <div v-if="startupAlert.reasons.length" class="flex flex-wrap gap-2 text-[12px]">
        <span
          v-for="reason in startupAlert.reasons"
          :key="reason"
          class="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] bg-[var(--skin-surface)] border border-amber-500/25"
        >
          {{ reason }}
        </span>
      </div>
      <p v-else class="text-[12px] text-[var(--skin-muted)]">
        部分启动依赖尚未就绪，恢复在线后健康状态将自动更新。
      </p>
    </section>

    <!-- Progressive-disclosure Translator Cooldown Alert (only visible when cooling) -->
    <section
      v-if="translatorCooldown.active"
      class="sk-ov-card border border-amber-500/35 bg-amber-500/8"
      aria-label="AI 翻译模型冷却状态"
    >
      <div class="sk-ov-card-hd">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="sk-ov-card-title text-amber-700 dark:text-amber-300">AI 翻译冷却保护中</h2>
          <span class="sk-ov-log-badge is-warn">自动跳过受限节点</span>
        </div>
        <button type="button" class="sk-ov-card-link" @click="router.replace({ query: { tab: 'ai', sub: 'routes' } })">
          模型配置 →
        </button>
      </div>
      <div class="space-y-2 text-[12px]">
        <div
          v-if="translatorCooldown.primaryCooling"
          class="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-[var(--skin-surface)] border border-amber-500/25"
        >
          <span class="font-medium">
            主用付费 Gemini Key 已暂停 · <span class="text-[var(--skin-muted)]">{{ translatorCooldown.primaryReason }}</span>
          </span>
          <span class="font-mono text-[11px] tabular-nums text-amber-700 dark:text-amber-300">
            剩余 {{ translatorCooldown.primaryRemaining }}
          </span>
        </div>
        <div v-if="translatorCooldown.models.length" class="flex flex-wrap gap-2">
          <span
            v-for="m in translatorCooldown.models"
            :key="m.name"
            class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] bg-[var(--skin-surface)] border border-[var(--skin-border)] font-mono"
          >
            <span class="font-semibold">{{ m.name }}</span>
            <span class="text-[var(--skin-muted)]">{{ m.reason }}</span>
            <span class="tabular-nums text-amber-700 dark:text-amber-300">{{ m.remainingText }}</span>
          </span>
        </div>
      </div>
    </section>

    <!-- Dual-Column Status & Recent Errors (1:1 Archive Home dual-grid) -->
    <section class="dual-grid">
      <div class="sk-ov-card">
        <div class="sk-ov-card-hd">
          <h2 class="sk-ov-card-title">账号凭证健康状态</h2>
          <button type="button" class="sk-ov-card-link" @click="router.replace({ query: { tab: 'monitor', sub: 'accounts' } })">
            管理账号 →
          </button>
        </div>

        <div v-if="tokenChecking" class="text-xs text-[var(--skin-muted)] py-6 text-center">
          正在检测账号凭证状态…
        </div>
        <div v-else-if="!tokenRows.length" class="text-xs text-[var(--skin-muted)] py-6 text-center">
          暂未配置坂道账号，可前往「账号」页添加
        </div>
        <div v-else>
          <div v-for="row in tokenRows" :key="row.id" class="sk-ov-row">
            <div class="min-w-0">
              <div class="font-semibold truncate" :title="row.id">
                {{ row.displayName }}
                <span v-if="row.hasCustomName" class="ml-1 font-mono text-[10px] font-normal text-[var(--skin-muted)]">({{ row.id }})</span>
              </div>
              <div class="text-[11.5px] text-[var(--skin-muted)]">
                {{ row.group }} · 剩余 {{ row.remaining }}
              </div>
            </div>
            <span
              class="shrink-0 px-2.5 py-0.5 rounded-full text-[11.5px] font-semibold"
              :class="
                row.tone === 'ok'
                  ? 'bg-emerald-500/12 text-emerald-600 dark:text-emerald-400'
                  : row.tone === 'warn'
                    ? 'bg-amber-500/12 text-amber-600 dark:text-amber-400'
                    : row.tone === 'err'
                      ? 'bg-rose-500/12 text-rose-600 dark:text-rose-400'
                      : 'bg-slate-500/12 text-[var(--skin-muted)]'
              "
            >
              {{ row.statusText }}
            </span>
          </div>
        </div>
      </div>

      <div class="sk-ov-card">
        <div class="sk-ov-card-hd">
          <div class="flex flex-wrap items-center gap-2">
            <h2 class="sk-ov-card-title">最近异常日志速览</h2>
            <span
              v-if="issueCountSummary.errCount > 0"
              class="sk-ov-log-badge is-error"
            >
              {{ issueCountSummary.errCount }} 错误
            </span>
            <span
              v-if="issueCountSummary.warnCount > 0"
              class="sk-ov-log-badge is-warn"
            >
              {{ issueCountSummary.warnCount }} 警告
            </span>
          </div>
          <button
            type="button"
            class="sk-ov-card-link"
            @click="openLogsTab(recentIssueEntries.length > 0)"
          >
            完整日志 →
          </button>
        </div>

        <div v-if="!recentIssueEntries.length" class="text-xs text-[var(--skin-muted)] py-8 text-center">
          运行平稳，最近暂无异常或告警日志
        </div>
        <div v-else>
          <div
            v-for="entry in recentIssueEntries"
            :key="entry.key"
            class="sk-ov-log-line"
            :class="entry.level === 'ERROR' ? 'is-error' : 'is-warn'"
          >
            <span v-if="entry.ts" class="sk-ov-log-ts">{{ entry.ts }}</span>
            <span class="sk-ov-log-badge" :class="entry.level === 'ERROR' ? 'is-error' : 'is-warn'">
              {{ entry.level }}
            </span>
            <span
              v-if="entry.count && entry.count > 1"
              class="shrink-0 inline-flex items-center px-1.5 rounded text-[10px] font-mono font-semibold tabular-nums bg-[var(--skin-surface-2)] border border-[var(--skin-border)] text-[var(--skin-muted)]"
              :title="`相同日志已折叠 ${entry.count} 次`"
            >×{{ entry.count }}</span>
            <span class="sk-ov-log-msg">{{ entry.text }}</span>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>
