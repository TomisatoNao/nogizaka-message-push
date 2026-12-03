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
const storageDiskSummary = ref<string>("");
const storageLoading = ref(false);
const storageError = ref<string>("");
const logError = ref<string>("");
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
  logError.value = "";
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
    } else {
      logLines.value = [];
    }
  } catch (err) {
    logError.value = err instanceof Error ? err.message : "加载日志失败";
    logLines.value = [];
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

interface RawStoragePayload {
  total_formatted?: string;
  app_total?: { bytes?: number; human?: string };
  disk?: { total_human?: string; used_human?: string; free_human?: string; used_percent?: number };
  categories?:
    | Record<string, { name?: string; label?: string; bytes?: number; human?: string; formatted?: string; count?: number; cleanable?: boolean }>
    | StorageCategory[];
}

async function fetchStorage(refresh = false) {
  storageLoading.value = true;
  storageError.value = "";
  try {
    const res = await apiRequest<RawStoragePayload & { ok: boolean; storage?: RawStoragePayload }>(
      `/api/system/storage${refresh ? "?refresh=1" : ""}`,
    );
    const data: RawStoragePayload = res.storage ?? res;
    storageTotal.value = data.app_total?.human || data.total_formatted || "—";
    if (data.disk?.total_human) {
      storageDiskSummary.value = `磁盘已用 ${data.disk.used_human || "—"} / ${data.disk.total_human}（可用 ${data.disk.free_human || "—"} · ${data.disk.used_percent ?? 0}%）`;
    } else {
      storageDiskSummary.value = "";
    }
    const cats = data.categories;
    if (Array.isArray(cats)) {
      storageCategories.value = cats;
    } else if (cats && typeof cats === "object") {
      storageCategories.value = Object.entries(cats).map(([key, val]) => ({
        key,
        label: val.name || val.label || key,
        bytes: val.bytes,
        formatted: val.human || val.formatted || "0 B",
        count: val.count,
        cleanable: val.cleanable !== false && key !== "databases",
      }));
    }
  } catch (err) {
    storageError.value = err instanceof Error ? err.message : "获取存储统计失败";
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

const PROTECTED_STORAGE_KEYS = new Set([
  "archive_media",
  "message_media",
  "messages",
  "msg_media",
  "blog_images",
  "blog_media",
  "blogs",
  "databases",
  "sqlite",
  "db",
]);

function isProtectedStorageCategory(cat: StorageCategory): boolean {
  const k = (cat.key || "").toLowerCase();
  const l = (cat.label || "").toLowerCase();
  if (PROTECTED_STORAGE_KEYS.has(k)) return true;
  if (l.includes("message") && l.includes("媒体")) return true;
  if (l.includes("博客原图") || l.includes("sqlite")) return true;
  return false;
}

const restartConfirmOpen = ref(false);

function gracefulRestart() {
  restartConfirmOpen.value = true;
}

async function confirmGracefulRestart() {
  restartConfirmOpen.value = false;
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
    <!-- Quick Service Controls Bar (without duplicating Overview metrics) -->
    <div
      class="px-4 py-3 border border-[var(--skin-border)] bg-[var(--skin-surface)] flex flex-wrap items-center justify-between gap-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex items-center gap-2">
        <Activity class="w-4 h-4 text-[var(--skin-accent)]" />
        <span class="font-semibold">服务控制</span>
        <span v-if="sysMsg" class="font-mono text-[11px] text-[var(--skin-accent)]">· {{ sysMsg }}</span>
      </div>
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

    <!-- Storage Breakdown -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <HardDrive class="w-4 h-4" />
            存储空间统计与缓存清理（应用占用：{{ storageTotal }}）
          </h3>
          <div v-if="storageDiskSummary" class="text-[11px] text-[var(--skin-muted)] mt-0.5 font-mono">
            {{ storageDiskSummary }}
          </div>
        </div>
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

      <div v-if="storageError" class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-500 flex items-center justify-between gap-2">
        <span>{{ storageError }}</span>
        <button type="button" class="underline shrink-0" @click="fetchStorage(false)">重试</button>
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
            v-if="cat.cleanable && !isProtectedStorageCategory(cat)"
            type="button"
            class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] hover:text-rose-500 shrink-0"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="sysBusy"
            @click="cleanCategory(cat.key)"
          >
            <Trash2 class="w-3 h-3" />
            <span>清理</span>
          </button>
          <span
            v-else-if="isProtectedStorageCategory(cat)"
            class="text-[10px] font-mono text-[var(--skin-muted)] shrink-0"
          >
            核心归档受保护
          </span>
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

    <!-- Graceful Restart Confirm Modal -->
    <Teleport to="body">
      <div
        v-if="restartConfirmOpen"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="restartConfirmOpen = false"
      >
        <div
          class="w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-semibold text-sm">
            确认执行服务优雅重启
          </div>
          <div class="p-5 leading-relaxed">
            重启期间消息抓取与推送将短暂中断数秒，确认立即执行优雅重启吗？
          </div>
          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="restartConfirmOpen = false"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium"
              style="background: #dc2626; border-radius: var(--skin-radius-sm);"
              @click="confirmGracefulRestart"
            >
              确认重启
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
