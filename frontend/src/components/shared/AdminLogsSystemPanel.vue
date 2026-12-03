<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Terminal, HardDrive, RefreshCw, Power, Trash2, Activity } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

// Logs state
type LogSource = "live" | "system" | "error" | "audit" | "response";
const logSource = ref<LogSource>("live");
const logLevel = ref<"ALL" | "INFO" | "WARN" | "ERROR">("ALL");
const logKeyword = ref("");
const autoRefresh = ref(false);
const logLines = ref<string[]>([]);
const logLoading = ref(false);
let logTimer: ReturnType<typeof setInterval> | null = null;

// Storage state
interface StorageCategory {
  key: string;
  label: string;
  bytes?: number;
  formatted?: string;
  count?: number;
  cleanable?: boolean;
}
const storageCategories = ref<StorageCategory[]>([]);
const storageTotal = ref<string>("—");
const storageLoading = ref(false);
const sysMsg = ref("");
const sysBusy = ref(false);

const filteredLogs = computed(() => {
  const kw = logKeyword.value.trim().toLowerCase();
  return logLines.value.filter((line) => {
    const up = line.toUpperCase();
    if (logLevel.value === "ERROR" && !up.includes("ERROR") && !up.includes("FAIL") && !line.includes("✗") && !line.includes("❌")) {
      return false;
    }
    if (logLevel.value === "WARN" && !up.includes("WARN") && !line.includes("⚠")) {
      return false;
    }
    if (kw && !line.toLowerCase().includes(kw)) return false;
    return true;
  });
});

async function fetchLogs() {
  logLoading.value = true;
  try {
    const url =
      logSource.value === "live"
        ? "/api/logs?source=live&after=0"
        : `/api/logs?source=${logSource.value}&tail=200`;
    const res = await apiRequest<{
      ok: boolean;
      entries?: Array<{ ts?: string; level?: string; text?: string }>;
      lines?: string[];
    }>(url);
    if (Array.isArray(res.entries)) {
      logLines.value = res.entries.map((e) => `${e.ts ? `[${e.ts}] ` : ""}${e.text ?? ""}`);
    } else if (Array.isArray(res.lines)) {
      logLines.value = res.lines;
    }
  } catch {
    logLines.value = ["[错误] 无法加载日志流"];
  } finally {
    logLoading.value = false;
  }
}

function toggleAutoRefresh() {
  autoRefresh.value = !autoRefresh.value;
  if (logTimer) {
    clearInterval(logTimer);
    logTimer = null;
  }
  if (autoRefresh.value) {
    logTimer = setInterval(fetchLogs, 4000);
  }
}

async function fetchStorage(refresh = false) {
  storageLoading.value = true;
  try {
    const res = await apiRequest<{
      ok: boolean;
      total_formatted?: string;
      categories?: Record<string, { label?: string; bytes?: number; formatted?: string; count?: number; cleanable?: boolean }> | StorageCategory[];
      storage?: {
        total_formatted?: string;
        categories?: Record<string, { label?: string; bytes?: number; formatted?: string; count?: number; cleanable?: boolean }> | StorageCategory[];
      };
    }>(`/api/system/storage${refresh ? "?refresh=1" : ""}`);
    const data = res.storage ?? res;
    storageTotal.value = data.total_formatted ?? "—";
    const cats = data.categories;
    if (Array.isArray(cats)) {
      storageCategories.value = cats;
    } else if (cats && typeof cats === "object") {
      storageCategories.value = Object.entries(cats).map(([key, val]) => ({
        key,
        label: val.label || key,
        bytes: val.bytes,
        formatted: val.formatted,
        count: val.count,
        cleanable: val.cleanable !== false,
      }));
    }
  } catch {
    storageCategories.value = [];
  } finally {
    storageLoading.value = false;
  }
}

async function cleanCategory(key: string) {
  sysBusy.value = true;
  sysMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; msg?: string; message?: string; freed_formatted?: string }>(
      "/api/system/storage/clean",
      { method: "POST", body: { category: key } },
    );
    sysMsg.value = `${res.message || res.msg || "清理完成"}${res.freed_formatted ? `（释放 ${res.freed_formatted}）` : ""}`;
    await fetchStorage(true);
  } catch (err) {
    sysMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    sysBusy.value = false;
  }
}

async function hotReload() {
  sysBusy.value = true;
  sysMsg.value = "";
  try {
    await apiRequest("/api/reload", { method: "POST" });
    sysMsg.value = "配置热重载已完成";
    store.showToast("配置热重载已完成");
    await store.loadOverview();
  } catch (err) {
    sysMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    sysBusy.value = false;
  }
}

async function gracefulRestart() {
  if (!window.confirm("确认执行服务优雅重启？重启期间推送将短暂中断数秒。")) return;
  sysBusy.value = true;
  sysMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/restart", { method: "POST" });
    sysMsg.value = res.message || "已触发服务优雅重启";
    store.showToast("已触发服务优雅重启");
  } catch (err) {
    sysMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    sysBusy.value = false;
  }
}

onMounted(() => {
  fetchLogs();
  fetchStorage(false);
});

onBeforeUnmount(() => {
  if (logTimer) clearInterval(logTimer);
});
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Runtime Status & System Controls -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-3">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Activity class="w-4 h-4" />
          运行状态与服务控制
        </h3>
        <div class="flex flex-wrap items-center gap-2">
          <button
            type="button"
            class="inline-flex items-center gap-1 px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="sysBusy"
            @click="hotReload"
          >
            <RefreshCw class="w-3.5 h-3.5" />
            <span>热重载配置</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-3 py-1.5 border border-rose-500/40 text-rose-500 bg-rose-500/10 disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="sysBusy"
            @click="gracefulRestart"
          >
            <Power class="w-3.5 h-3.5" />
            <span>优雅重启服务</span>
          </button>
        </div>
      </div>

      <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
          <div class="text-[11px] text-[var(--skin-muted)]">待补偿投递积压</div>
          <div class="text-base font-mono font-semibold mt-1">
            {{ store.statusSnapshot?.delivery_backlog?.messages ?? 0 }} 条 / {{ store.statusSnapshot?.delivery_backlog?.routes ?? 0 }} 路由
          </div>
        </div>
        <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
          <div class="text-[11px] text-[var(--skin-muted)]">已暂停补偿路由</div>
          <div class="text-base font-mono font-semibold mt-1">
            {{ store.statusSnapshot?.delivery_backlog?.suspended_routes ?? 0 }}
          </div>
        </div>
        <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
          <div class="text-[11px] text-[var(--skin-muted)]">Instagram 监控</div>
          <div class="text-base font-mono font-semibold mt-1">
            {{ store.statusSnapshot?.instagram_monitor?.running ? "RUNNING" : "IDLE" }}
          </div>
        </div>
        <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
          <div class="text-[11px] text-[var(--skin-muted)]">X / Twitter 监控</div>
          <div class="text-base font-mono font-semibold mt-1">
            {{ store.statusSnapshot?.x_monitor?.running ? "RUNNING" : "IDLE" }}
          </div>
        </div>
      </div>

      <div v-if="sysMsg" class="text-[11px] font-mono text-[var(--skin-accent)]">{{ sysMsg }}</div>
    </div>

    <!-- Storage Breakdown -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <HardDrive class="w-4 h-4" />
          存储空间统计与缓存清理（总计：{{ storageTotal }}）
        </h3>
        <button
          type="button"
          class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
          :disabled="storageLoading"
          @click="fetchStorage(true)"
        >
          {{ storageLoading ? "扫描中..." : "刷新统计" }}
        </button>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
        <div
          v-for="cat in storageCategories"
          :key="cat.key"
          class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="min-w-0">
            <div class="font-medium truncate">{{ cat.label }}</div>
            <div class="font-mono text-[11px] text-[var(--skin-muted)]">
              {{ cat.formatted || "0 B" }}<span v-if="cat.count !== undefined"> · {{ cat.count }} 项</span>
            </div>
          </div>
          <button
            v-if="cat.cleanable"
            type="button"
            class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] hover:text-rose-500 shrink-0"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="sysBusy"
            @click="cleanCategory(cat.key)"
          >
            <Trash2 class="w-3 h-3" />
            <span>清理</span>
          </button>
        </div>
        <div v-if="!storageCategories.length" class="text-[var(--skin-muted)] py-3">暂无存储分项数据</div>
      </div>
    </div>

    <!-- Real-Time Log Viewer -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Terminal class="w-4 h-4" />
          实时日志查看器（{{ filteredLogs.length }} / {{ logLines.length }}）
        </h3>
        <div class="flex flex-wrap items-center gap-2">
          <select
            v-model="logSource"
            class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @change="fetchLogs"
          >
            <option value="live">内存实时流 (live)</option>
            <option value="system">系统日志 (system)</option>
            <option value="error">错误日志 (error)</option>
            <option value="audit">审计日志 (audit)</option>
            <option value="response">接口响应 (response)</option>
          </select>
          <select
            v-model="logLevel"
            class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option value="ALL">全部级别</option>
            <option value="WARN">仅警告</option>
            <option value="ERROR">仅错误</option>
          </select>
          <input
            v-model="logKeyword"
            type="search"
            placeholder="过滤关键词..."
            class="w-36 sm:w-48 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
          <button
            type="button"
            class="px-2.5 py-1 border border-[var(--skin-border)]"
            style="border-radius: var(--skin-radius-sm);"
            :class="autoRefresh ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'bg-[var(--skin-surface-2)]'"
            @click="toggleAutoRefresh"
          >
            {{ autoRefresh ? "自动刷新: 开" : "自动刷新: 关" }}
          </button>
          <button
            type="button"
            class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="logLoading"
            @click="fetchLogs"
          >
            刷新
          </button>
        </div>
      </div>

      <div
        class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[11px] leading-relaxed max-h-80 overflow-y-auto space-y-0.5"
        style="border-radius: var(--skin-radius-sm);"
      >
        <div
          v-for="(line, i) in filteredLogs.slice(-200)"
          :key="i"
          class="whitespace-pre-wrap break-all"
          :class="
            line.includes('ERROR') || line.includes('✗') || line.includes('❌')
              ? 'text-rose-500'
              : line.includes('WARN') || line.includes('⚠')
                ? 'text-amber-500'
                : 'text-[var(--skin-text)]'
          "
        >
          {{ line }}
        </div>
        <div v-if="!filteredLogs.length" class="text-[var(--skin-muted)] py-6 text-center">暂无匹配日志</div>
      </div>
    </div>
  </div>
</template>
