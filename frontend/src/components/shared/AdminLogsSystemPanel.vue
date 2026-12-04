<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Terminal, HardDrive, RefreshCw, Power, Trash2, Activity, ImageOff, X } from "lucide-vue-next";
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
const STORAGE_CACHE_KEY = "sakamichi_v2_storage_cache";
const STORAGE_CACHE_TTL_MS = 10 * 60 * 1000;

interface StorageCacheSnapshot {
  total: string;
  diskSummary: string;
  categories: StorageCategory[];
  updatedAt: number;
}

function readStorageCache(): StorageCacheSnapshot | null {
  try {
    if (typeof window === "undefined") return null;
    const raw = window.localStorage.getItem(STORAGE_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StorageCacheSnapshot;
    if (parsed && Array.isArray(parsed.categories) && typeof parsed.updatedAt === "number") {
      return parsed;
    }
  } catch {
    // Ignore storage parse errors.
  }
  return null;
}

const initialStorage = readStorageCache();
const storageCategories = ref<StorageCategory[]>(initialStorage?.categories ?? []);
const storageTotal = ref<string>(initialStorage?.total ?? "—");
const storageDiskSummary = ref<string>(initialStorage?.diskSummary ?? "");
const storageUpdatedAt = ref<number>(initialStorage?.updatedAt ?? 0);
const storageLoading = ref(false);
const storageError = ref<string>("");

const storageUpdatedLabel = computed(() => {
  if (!storageUpdatedAt.value) return "";
  const d = new Date(storageUpdatedAt.value);
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return `上次统计 ${hh}:${mm}`;
});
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
    storageUpdatedAt.value = Date.now();
    try {
      if (typeof window !== "undefined") {
        window.localStorage.setItem(
          STORAGE_CACHE_KEY,
          JSON.stringify({
            total: storageTotal.value,
            diskSummary: storageDiskSummary.value,
            categories: storageCategories.value,
            updatedAt: storageUpdatedAt.value,
          } satisfies StorageCacheSnapshot),
        );
      }
    } catch {
      // Ignore storage quota errors.
    }
  } catch (err) {
    storageError.value = err instanceof Error ? err.message : "获取存储统计失败";
  } finally {
    storageLoading.value = false;
  }
}

const cleanTargetCat = ref<StorageCategory | null>(null);
const cleaningKey = ref<string | null>(null);
const storageFeedback = ref<string>("");

function requestCleanCategory(cat: StorageCategory) {
  cleanTargetCat.value = cat;
}

async function confirmCleanCategory() {
  const cat = cleanTargetCat.value;
  if (!cat) return;
  cleanTargetCat.value = null;
  cleaningKey.value = cat.key;
  sysBusy.value = true;
  storageFeedback.value = `正在清理「${cat.label}」...`;
  try {
    const res = await apiRequest<{ ok: boolean; msg?: string; message?: string; freed_formatted?: string }>(
      "/api/system/storage/clean",
      { method: "POST", body: { category: cat.key } },
    );
    const msg = `${res.message || res.msg || `已清理「${cat.label}」`}${res.freed_formatted ? `（释放 ${res.freed_formatted}）` : ""}`;
    storageFeedback.value = msg;
    sysMsg.value = msg;
    store.showToast(msg);
    await fetchStorage(true);
  } catch (err) {
    const errMsg = err instanceof Error ? err.message : String(err);
    storageFeedback.value = `清理失败：${errMsg}`;
    sysMsg.value = errMsg;
  } finally {
    cleaningKey.value = null;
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

function isBlogImagesCategory(cat: StorageCategory): boolean {
  const k = (cat.key || "").toLowerCase();
  const l = (cat.label || "").toLowerCase();
  return k === "blog_images" || k === "blog_media" || l.includes("博客原图");
}

// Per-member local blog image slimming modal (Issue #34: deletes local files only, preserves text & official CDN URLs)
interface BlogLocalImgMember {
  group_key: string;
  author: string;
  post_count: number;
  file_count: number;
  total_bytes: number;
  human_size: string;
  roster_index: number;
}

const blogPurgeOpen = ref(false);
const blogPurgeLoading = ref(false);
const blogPurgeBusy = ref(false);
const blogPurgeErr = ref("");
const blogPurgeItems = ref<BlogLocalImgMember[]>([]);
const blogPurgeSelected = ref<string[]>([]);
const blogPurgeGroup = ref<"all" | "nogizaka" | "sakurazaka" | "hinatazaka">("all");
const blogPurgeSearch = ref("");
const blogPurgeSort = ref<"size" | "roster">("size");
const blogPurgeAck = ref(false);

const BLOG_GROUP_LABELS: Record<string, string> = {
  nogizaka: "乃木坂46",
  sakurazaka: "櫻坂46",
  hinatazaka: "日向坂46",
};

function blogTargetKey(item: { group_key: string; author: string }): string {
  return `${item.group_key}::${item.author}`;
}

function formatHumanBytes(bytes: number): string {
  let val = Math.max(0, bytes);
  const units = ["B", "KB", "MB", "GB", "TB"];
  for (const unit of units) {
    if (val < 1024 || unit === "TB") {
      return unit === "B" ? `${Math.round(val)} B` : `${val.toFixed(1)} ${unit}`;
    }
    val /= 1024;
  }
  return "0 B";
}

const filteredBlogPurgeItems = computed(() => {
  const q = blogPurgeSearch.value.trim().toLowerCase();
  const list = blogPurgeItems.value.filter((it) => {
    if (blogPurgeGroup.value !== "all" && it.group_key !== blogPurgeGroup.value) return false;
    if (q && !it.author.toLowerCase().includes(q)) return false;
    return true;
  });
  return [...list].sort((a, b) =>
    blogPurgeSort.value === "roster"
      ? a.roster_index - b.roster_index
      : b.total_bytes - a.total_bytes || a.roster_index - b.roster_index,
  );
});

const blogPurgeSelectedSummary = computed(() => {
  const sel = new Set(blogPurgeSelected.value);
  let files = 0;
  let posts = 0;
  let bytes = 0;
  for (const it of blogPurgeItems.value) {
    if (sel.has(blogTargetKey(it))) {
      files += it.file_count;
      posts += it.post_count;
      bytes += it.total_bytes;
    }
  }
  return { count: sel.size, files, posts, bytes, human: formatHumanBytes(bytes) };
});

async function openBlogPurgeModal() {
  blogPurgeOpen.value = true;
  blogPurgeSelected.value = [];
  blogPurgeAck.value = false;
  blogPurgeErr.value = "";
  blogPurgeLoading.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; items?: BlogLocalImgMember[] }>(
      "/api/archive/blogs/local_images_summary",
    );
    blogPurgeItems.value = res.items ?? [];
  } catch (err) {
    blogPurgeErr.value = err instanceof Error ? err.message : "加载本地博客原图统计失败";
    blogPurgeItems.value = [];
  } finally {
    blogPurgeLoading.value = false;
  }
}

function toggleBlogPurgeItem(it: BlogLocalImgMember) {
  const key = blogTargetKey(it);
  const idx = blogPurgeSelected.value.indexOf(key);
  if (idx >= 0) blogPurgeSelected.value.splice(idx, 1);
  else blogPurgeSelected.value.push(key);
}

function selectAllVisibleBlogPurge() {
  const next = new Set(blogPurgeSelected.value);
  for (const it of filteredBlogPurgeItems.value) next.add(blogTargetKey(it));
  blogPurgeSelected.value = Array.from(next);
}

async function submitBlogPurge() {
  if (!blogPurgeSelected.value.length || !blogPurgeAck.value) return;
  blogPurgeBusy.value = true;
  blogPurgeErr.value = "";
  const targets = blogPurgeSelected.value.map((k) => {
    const sep = k.indexOf("::");
    return { group_key: k.slice(0, sep), author: k.slice(sep + 2) };
  });
  try {
    const res = await apiRequest<{
      ok: boolean;
      deleted_files?: number;
      freed_human?: string;
      affected_posts?: number;
    }>("/api/archive/blogs/purge_local_images", {
      method: "POST",
      body: { targets, dry_run: false },
    });
    const summaryText = `已释放 ${res.deleted_files ?? 0} 张本地博客原图（${res.freed_human || "0 B"}），正文与官方 CDN 链接已完整保留`;
    sysMsg.value = summaryText;
    store.showToast(summaryText);
    blogPurgeSelected.value = [];
    blogPurgeAck.value = false;
    await Promise.all([openBlogPurgeModal(), fetchStorage(true)]);
  } catch (err) {
    blogPurgeErr.value = err instanceof Error ? err.message : String(err);
  } finally {
    blogPurgeBusy.value = false;
  }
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
  const stale = !storageCategories.value.length || Date.now() - storageUpdatedAt.value > STORAGE_CACHE_TTL_MS;
  if (stale) {
    fetchStorage(false);
  }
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
          <div v-if="storageDiskSummary || storageUpdatedLabel" class="text-[11px] text-[var(--skin-muted)] mt-0.5 font-mono">
            <span>{{ storageDiskSummary }}</span>
            <span v-if="storageUpdatedLabel">{{ storageDiskSummary ? " · " : "" }}{{ storageUpdatedLabel }}</span>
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
      <div v-if="storageFeedback" class="p-2.5 border border-emerald-500/35 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 font-mono text-[11px] flex items-center justify-between gap-2" style="border-radius: var(--skin-radius-sm);">
        <span>{{ storageFeedback }}</span>
        <button type="button" class="underline shrink-0" @click="storageFeedback = ''">关闭</button>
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
            class="inline-flex items-center gap-1 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-rose-500/50 hover:text-rose-500 transition shrink-0 disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="sysBusy"
            @click="requestCleanCategory(cat)"
          >
            <Trash2 class="w-3 h-3" />
            <span>{{ cleaningKey === cat.key ? "清理中..." : "清理" }}</span>
          </button>
          <div v-else-if="isProtectedStorageCategory(cat)" class="flex items-center gap-1.5 shrink-0">
            <button
              v-if="isBlogImagesCategory(cat)"
              type="button"
              class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] transition"
              style="border-radius: var(--skin-radius-sm);"
              @click="openBlogPurgeModal"
            >
              <ImageOff class="w-3 h-3" />
              <span>按成员瘦身</span>
            </button>
            <span v-else class="text-[10px] font-mono text-[var(--skin-muted)]">
              核心归档受保护
            </span>
          </div>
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
        class="p-3.5 border border-[var(--skin-border)] bg-[#161522] text-[#e4e2f0] font-mono text-[11px] leading-relaxed max-h-96 overflow-y-auto space-y-0.5"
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

    <!-- Storage Clean Confirmation Modal -->
    <Teleport to="body">
      <div
        v-if="cleanTargetCat"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="cleanTargetCat = null"
      >
        <div
          class="w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-semibold text-sm flex items-center justify-between">
            <span>确认清理缓存 · {{ cleanTargetCat.label }}</span>
            <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" @click="cleanTargetCat = null">
              <X class="w-4 h-4" />
            </button>
          </div>
          <div class="p-5 leading-relaxed space-y-2">
            <p>
              确认清理「<strong>{{ cleanTargetCat.label }}</strong>」下的全部缓存文件吗？
            </p>
            <p class="font-mono text-[11px] text-[var(--skin-muted)]">
              当前占用：{{ cleanTargetCat.formatted || "0 B" }}<span v-if="cleanTargetCat.count !== undefined"> · 共 {{ cleanTargetCat.count }} 项</span>
            </p>
          </div>
          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="cleanTargetCat = null"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium"
              style="background: #dc2626; border-radius: var(--skin-radius-sm);"
              @click="confirmCleanCategory"
            >
              确认清理
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Per-Member Blog Local Image Slimming Modal (Issue #34) -->
    <Teleport to="body">
      <div
        v-if="blogPurgeOpen"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="!blogPurgeBusy && (blogPurgeOpen = false)"
      >
        <div
          class="w-full max-w-2xl max-h-[84vh] flex flex-col border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2">
            <div class="text-sm font-semibold flex items-center gap-1.5">
              <ImageOff class="w-4 h-4 text-[var(--skin-accent)]" />
              <span>按成员释放本地博客原图（保留正文与官方 CDN）</span>
            </div>
            <button
              type="button"
              class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
              :disabled="blogPurgeBusy"
              @click="blogPurgeOpen = false"
            >
              <X class="w-4 h-4" />
            </button>
          </div>

          <div class="p-4 border-b border-[var(--skin-border)] space-y-2.5">
            <div class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[11px] text-[var(--skin-muted)] leading-relaxed" style="border-radius: var(--skin-radius-sm);">
              仅删除所选成员已落盘到服务器硬盘的博客原图文件，并自动切换回官方 CDN 链接加载；<strong class="text-[var(--skin-text)]">博客正文、AI 译文、评论检索记录均完整保留</strong>。
            </div>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-1">
                <button
                  v-for="g in ([['all','全部三坂'],['nogizaka','乃木坂46'],['sakurazaka','櫻坂46'],['hinatazaka','日向坂46']] as const)"
                  :key="g[0]"
                  type="button"
                  class="px-2 py-1 border text-[11px]"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="blogPurgeGroup === g[0] ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]'"
                  @click="blogPurgeGroup = g[0]"
                >
                  {{ g[1] }}
                </button>
              </div>
              <div class="flex flex-wrap items-center gap-1.5">
                <input
                  v-model="blogPurgeSearch"
                  type="search"
                  placeholder="搜索成员名..."
                  class="w-32 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                  style="border-radius: var(--skin-radius-sm);"
                />
                <select
                  v-model="blogPurgeSort"
                  class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                  style="border-radius: var(--skin-radius-sm);"
                >
                  <option value="size">按占用从大到小</option>
                  <option value="roster">按组合期别五十音</option>
                </select>
                <button type="button" class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);" @click="selectAllVisibleBlogPurge">全选</button>
                <button type="button" class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);" @click="blogPurgeSelected = []">清空</button>
              </div>
            </div>
          </div>

          <div class="p-4 overflow-y-auto flex-1 space-y-1.5">
            <div v-if="blogPurgeLoading" class="py-10 text-center text-[var(--skin-muted)]">正在扫描每位成员的本地博客原图占用...</div>
            <div v-else-if="!filteredBlogPurgeItems.length" class="py-10 text-center text-[var(--skin-muted)]">当前没有已落盘本地原图的匹配成员</div>
            <label
              v-for="it in filteredBlogPurgeItems"
              :key="blogTargetKey(it)"
              class="flex items-center justify-between gap-3 px-3 py-2 border cursor-pointer transition-colors"
              style="border-radius: var(--skin-radius-sm);"
              :class="blogPurgeSelected.includes(blogTargetKey(it)) ? 'border-[var(--skin-accent)] bg-[var(--skin-surface-2)]' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] hover:bg-[var(--skin-surface-2)]/60'"
            >
              <span class="flex items-center gap-2.5 min-w-0">
                <input
                  type="checkbox"
                  class="accent-[var(--skin-accent)] shrink-0"
                  :checked="blogPurgeSelected.includes(blogTargetKey(it))"
                  @change="toggleBlogPurgeItem(it)"
                />
                <span class="font-medium truncate">{{ it.author }}</span>
                <span class="text-[10px] px-1.5 py-0.5 border border-[var(--skin-border)] text-[var(--skin-muted)] shrink-0">
                  {{ BLOG_GROUP_LABELS[it.group_key] || it.group_key }}
                </span>
              </span>
              <span class="font-mono text-[11px] text-[var(--skin-muted)] shrink-0">
                {{ it.post_count }} 篇 · {{ it.file_count }} 张 · <strong class="text-[var(--skin-text)]">{{ it.human_size }}</strong>
              </span>
            </label>
          </div>

          <div class="px-5 py-3.5 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2.5">
            <div v-if="blogPurgeErr" class="text-rose-500 font-mono text-[11px]">{{ blogPurgeErr }}</div>
            <label v-if="blogPurgeSelectedSummary.count" class="flex items-center gap-2 cursor-pointer text-[11px]">
              <input v-model="blogPurgeAck" type="checkbox" class="accent-[var(--skin-accent)]" />
              <span>
                我已确认：释放所选 <strong>{{ blogPurgeSelectedSummary.count }}</strong> 位成员的
                <strong>{{ blogPurgeSelectedSummary.files }}</strong> 张本地原图（预计释放
                <strong class="font-mono text-rose-500">{{ blogPurgeSelectedSummary.human }}</strong>），保留正文与官方 CDN 链接。
              </span>
            </label>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="text-[11px] font-mono text-[var(--skin-muted)]">
                已选 {{ blogPurgeSelectedSummary.count }} 位成员 · {{ blogPurgeSelectedSummary.files }} 张 · 预计释放 {{ blogPurgeSelectedSummary.human }}
              </span>
              <div class="flex items-center gap-2">
                <button
                  type="button"
                  class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="blogPurgeBusy"
                  @click="blogPurgeOpen = false"
                >
                  关闭
                </button>
                <button
                  type="button"
                  class="px-4 py-1.5 text-white font-medium disabled:opacity-40"
                  style="background: #dc2626; border-radius: var(--skin-radius-sm);"
                  :disabled="blogPurgeBusy || !blogPurgeSelectedSummary.count || !blogPurgeAck"
                  @click="submitBlogPurge"
                >
                  {{ blogPurgeBusy ? "释放中..." : "确认释放本地原图" }}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
