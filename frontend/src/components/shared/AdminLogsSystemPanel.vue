<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import {
  Terminal,
  HardDrive,
  RefreshCw,
  Power,
  Trash2,
  Activity,
  ImageOff,
  X,
  Download,
  Eraser,
  ArrowDownToLine,
} from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";
import {
  LOG_LEVEL_OPTIONS,
  LOG_SOURCE_OPTIONS,
  countEntriesByLevel,
  filterLogEntries,
  formatLogEntryPlain,
  isLogSource,
  isStreamableLogSource,
  normalizeMemoryLogEntry,
  parseFileLogLine,
  type LogEntry,
  type LogLevelFilter,
  type LogSource,
  type LogStats,
  type RawMemoryLogEntry,
} from "@/core/utils/logFormat";

const store = useAdminStore();
const route = useRoute();

// Logs state
const MAX_BUFFERED_ENTRIES = 1000;
const initialQuerySource = typeof route.query.logSource === "string" && isLogSource(route.query.logSource)
  ? route.query.logSource
  : "live";
const logSource = ref<LogSource>(initialQuerySource);
const logLevel = ref<LogLevelFilter>("ALL");
const logKeyword = ref("");
const logTail = ref<number>(200);
const liveStreamEnabled = ref(true);
const streamMode = ref<"sse" | "connecting" | "reconnecting" | "polling" | "paused">("paused");
const autoScroll = ref(true);
const logEntries = ref<LogEntry[]>([]);
const logStats = ref<LogStats | null>(null);
const logSeq = ref<number>(0);
const logLoading = ref(false);
const logExportBusy = ref(false);
const logViewportEl = ref<HTMLElement | null>(null);

let logEventSource: EventSource | null = null;
let logPollTimer: ReturnType<typeof setInterval> | null = null;
let sseReconnectTimer: ReturnType<typeof setTimeout> | null = null;
let sseReconnectAttempt = 0;
let fileFilterDebounceTimer: ReturnType<typeof setTimeout> | null = null;
let sseUnsupported = false;
let fetchGeneration = 0;
const SSE_RECONNECT_DELAYS_MS = [2000, 4000, 8000, 12000, 15000] as const;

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

const currentSourceMeta = computed(
  () => LOG_SOURCE_OPTIONS.find((opt) => opt.value === logSource.value) ?? LOG_SOURCE_OPTIONS[0],
);

const isStreamableSource = computed(() => isStreamableLogSource(logSource.value));

const visibleLevelOptions = computed(() =>
  logSource.value === "issues"
    ? LOG_LEVEL_OPTIONS.filter((opt) => opt.value === "ALL" || opt.value === "ERROR" || opt.value === "WARN")
    : LOG_LEVEL_OPTIONS,
);

const levelCounts = computed(() => {
  const local = countEntriesByLevel(logEntries.value);
  if (logSource.value === "live" && logStats.value) {
    return {
      ALL: logEntries.value.length,
      ERROR: local.ERROR,
      WARN: local.WARN,
      INFO: local.INFO,
      DEBUG: local.DEBUG,
    };
  }
  return {
    ALL: logEntries.value.length,
    ERROR: local.ERROR,
    WARN: local.WARN,
    INFO: local.INFO,
    DEBUG: local.DEBUG,
  };
});

const filteredLogs = computed(() =>
  filterLogEntries(logEntries.value, {
    level: logLevel.value,
    keyword: logKeyword.value,
  }),
);

const renderedLogs = computed(() => filteredLogs.value.slice(-400));

const streamStatusBadge = computed(() => {
  if (!liveStreamEnabled.value) {
    return { label: "已暂停", tone: "muted" as const };
  }
  if (!isStreamableSource.value) {
    return streamMode.value === "polling"
      ? { label: "自动刷新", tone: "accent" as const }
      : { label: "手动刷新", tone: "muted" as const };
  }
  if (streamMode.value === "sse") return { label: "SSE 实时", tone: "ok" as const };
  if (streamMode.value === "reconnecting") return { label: "重连中", tone: "warn" as const };
  if (streamMode.value === "connecting") return { label: "连接中", tone: "warn" as const };
  if (streamMode.value === "polling") return { label: "轮询降级", tone: "accent" as const };
  return { label: "已暂停", tone: "muted" as const };
});

function scrollLogsToBottom() {
  if (!autoScroll.value) return;
  void nextTick(() => {
    const el = logViewportEl.value;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  });
}

function handleLogViewportScroll() {
  const el = logViewportEl.value;
  if (!el) return;
  const distanceToBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
  autoScroll.value = distanceToBottom <= 32;
}

function stopLiveTransport() {
  if (logEventSource) {
    logEventSource.close();
    logEventSource = null;
  }
  if (logPollTimer) {
    clearInterval(logPollTimer);
    logPollTimer = null;
  }
  if (sseReconnectTimer) {
    clearTimeout(sseReconnectTimer);
    sseReconnectTimer = null;
  }
  sseReconnectAttempt = 0;
  streamMode.value = "paused";
}

function appendMemoryEntries(rawList: RawMemoryLogEntry[]) {
  if (!rawList.length) return;
  const next = [...logEntries.value];
  let maxSeq = logSeq.value;
  let appended = false;

  for (let i = 0; i < rawList.length; i += 1) {
    const entry = normalizeMemoryLogEntry(rawList[i], next.length + i);
    if (entry.seq !== undefined && entry.seq <= maxSeq) continue;
    if (entry.seq !== undefined && entry.seq > maxSeq) maxSeq = entry.seq;
    next.push(entry);
    appended = true;
    if (logStats.value) {
      logStats.value = {
        ...logStats.value,
        total: logStats.value.total + 1,
        error: logStats.value.error + (entry.level === "ERROR" ? 1 : 0),
        warn: logStats.value.warn + (entry.level === "WARN" ? 1 : 0),
        info: logStats.value.info + (entry.level === "INFO" ? 1 : 0),
        debug: logStats.value.debug + (entry.level === "DEBUG" ? 1 : 0),
      };
    }
  }

  if (appended) {
    logSeq.value = maxSeq;
    logEntries.value = next.length > MAX_BUFFERED_ENTRIES ? next.slice(-MAX_BUFFERED_ENTRIES) : next;
    scrollLogsToBottom();
  }
}

function buildLogsUrl(options: {
  source: LogSource;
  after?: number;
  tail?: number;
  level?: LogLevelFilter;
  keyword?: string;
  redactPii?: boolean;
}): string {
  const params = new URLSearchParams();
  params.set("source", options.source);
  if (isStreamableLogSource(options.source)) {
    params.set("after", String(options.after ?? 0));
    if (options.source === "issues") {
      params.set("tail", String(options.tail ?? 200));
    }
  } else {
    params.set("tail", String(options.tail ?? logTail.value));
    if (options.level && options.level !== "ALL") {
      params.set("level", options.level);
    }
    if (options.keyword && options.keyword.trim()) {
      params.set("q", options.keyword.trim());
    }
  }
  if (options.redactPii) {
    params.set("redact_pii", "1");
  }
  return `/api/logs?${params.toString()}`;
}

async function pollIncrementalMemoryLogs(source: LogSource, gen: number) {
  try {
    const res = await apiRequest<{
      ok: boolean;
      entries?: RawMemoryLogEntry[];
      seq?: number;
      stats?: LogStats;
    }>(buildLogsUrl({ source, after: logSeq.value }));
    if (gen !== fetchGeneration || logSource.value !== source) return;
    if (res.stats) logStats.value = res.stats;
    if (Array.isArray(res.entries) && res.entries.length) {
      appendMemoryEntries(res.entries);
    }
    if (typeof res.seq === "number" && res.seq > logSeq.value) {
      logSeq.value = res.seq;
    }
  } catch {
    // Keep existing buffer; next poll tick will retry.
  }
}

function startPollingFallback(source: LogSource, gen: number) {
  stopLiveTransport();
  if (!liveStreamEnabled.value) return;
  streamMode.value = "polling";
  const intervalMs = isStreamableLogSource(source) ? 4000 : 5000;
  logPollTimer = setInterval(() => {
    if (gen !== fetchGeneration || logSource.value !== source) {
      stopLiveTransport();
      return;
    }
    if (isStreamableLogSource(source)) {
      void pollIncrementalMemoryLogs(source, gen);
    } else {
      void fetchLogs({ preserveTransport: true });
    }
  }, intervalMs);
}

function scheduleSseReconnect(source: LogSource, gen: number) {
  if (sseReconnectTimer) {
    clearTimeout(sseReconnectTimer);
    sseReconnectTimer = null;
  }
  if (gen !== fetchGeneration || logSource.value !== source || !liveStreamEnabled.value) {
    return;
  }
  const attemptIdx = sseReconnectAttempt;
  if (attemptIdx >= SSE_RECONNECT_DELAYS_MS.length) {
    startPollingFallback(source, gen);
    return;
  }
  sseReconnectAttempt += 1;
  streamMode.value = "reconnecting";
  const delayMs = SSE_RECONNECT_DELAYS_MS[attemptIdx];
  sseReconnectTimer = setTimeout(() => {
    sseReconnectTimer = null;
    if (gen !== fetchGeneration || logSource.value !== source || !liveStreamEnabled.value) {
      return;
    }
    startLiveTransport(gen, { isReconnect: true });
  }, delayMs);
}

function startLiveTransport(gen: number, options: { isReconnect?: boolean } = {}) {
  const isReconnect = Boolean(options.isReconnect);
  const preservedAttempt = isReconnect ? sseReconnectAttempt : 0;
  stopLiveTransport();
  sseReconnectAttempt = preservedAttempt;
  if (!liveStreamEnabled.value) return;
  const source = logSource.value;

  if (!isStreamableLogSource(source)) {
    startPollingFallback(source, gen);
    return;
  }

  if (typeof window === "undefined" || typeof window.EventSource === "undefined" || sseUnsupported) {
    startPollingFallback(source, gen);
    return;
  }

  const params = new URLSearchParams();
  params.set("source", source);
  params.set("after", String(logSeq.value));
  const streamUrl = `/api/logs/stream?${params.toString()}`;
  const es = new window.EventSource(streamUrl);
  logEventSource = es;
  streamMode.value = isReconnect ? "reconnecting" : "connecting";

  let openedOnce = isReconnect;

  es.onopen = () => {
    if (gen !== fetchGeneration || logEventSource !== es) {
      es.close();
      return;
    }
    const recovering = isReconnect || sseReconnectAttempt > 0;
    openedOnce = true;
    sseReconnectAttempt = 0;
    streamMode.value = "sse";
    if (recovering) {
      void pollIncrementalMemoryLogs(source, gen);
    }
  };

  es.addEventListener("log", (ev: MessageEvent) => {
    if (gen !== fetchGeneration || logEventSource !== es) return;
    try {
      const parsed = JSON.parse(String(ev.data)) as RawMemoryLogEntry;
      appendMemoryEntries([parsed]);
    } catch {
      // Ignore malformed frame.
    }
  });

  es.onerror = () => {
    if (gen !== fetchGeneration || logEventSource !== es) {
      es.close();
      return;
    }
    es.close();
    logEventSource = null;

    if (!openedOnce) {
      // Initial connect failed: distinguish legacy backend (404 on stream, /api/logs works)
      // from transient restart/network outage (/api/logs also unreachable -> auto-reconnect).
      void apiRequest<{ ok: boolean }>(buildLogsUrl({ source, after: logSeq.value }))
        .then(() => {
          if (gen !== fetchGeneration || logSource.value !== source) return;
          sseUnsupported = true;
          startPollingFallback(source, gen);
        })
        .catch(() => {
          if (gen !== fetchGeneration || logSource.value !== source) return;
          scheduleSseReconnect(source, gen);
        });
      return;
    }

    scheduleSseReconnect(source, gen);
  };
}

async function fetchLogs(options: { preserveTransport?: boolean } = {}) {
  const gen = options.preserveTransport ? fetchGeneration : ++fetchGeneration;
  if (!options.preserveTransport) {
    stopLiveTransport();
  }
  const source = logSource.value;
  logLoading.value = true;
  logError.value = "";
  try {
    const url = buildLogsUrl({
      source,
      after: 0,
      tail: logTail.value,
      level: logLevel.value,
      keyword: logKeyword.value,
    });
    const res = await apiRequest<{
      ok: boolean;
      entries?: RawMemoryLogEntry[];
      lines?: string[];
      seq?: number;
      stats?: LogStats;
    }>(url);
    if (gen !== fetchGeneration || logSource.value !== source) return;

    logStats.value = res.stats ?? null;
    if (Array.isArray(res.entries)) {
      const normalized = res.entries.map((e, idx) => normalizeMemoryLogEntry(e, idx));
      logEntries.value = normalized.slice(-MAX_BUFFERED_ENTRIES);
      const tailSeq = normalized.reduce((acc, item) => (item.seq !== undefined && item.seq > acc ? item.seq : acc), 0);
      logSeq.value = typeof res.seq === "number" ? Math.max(res.seq, tailSeq) : tailSeq;
    } else if (Array.isArray(res.lines)) {
      logEntries.value = res.lines.map((line, idx) => parseFileLogLine(line, source, idx));
      logSeq.value = 0;
    } else {
      logEntries.value = [];
      logSeq.value = typeof res.seq === "number" ? res.seq : 0;
    }
    scrollLogsToBottom();
    if (!options.preserveTransport && liveStreamEnabled.value && isStreamableLogSource(source)) {
      startLiveTransport(gen);
    }
  } catch (err) {
    if (gen !== fetchGeneration) return;
    logError.value = err instanceof Error ? err.message : "加载日志失败";
    logEntries.value = [];
  } finally {
    if (gen === fetchGeneration) {
      logLoading.value = false;
    }
  }
}

function handleSourceChange() {
  if (logSource.value === "issues" && (logLevel.value === "INFO" || logLevel.value === "DEBUG")) {
    logLevel.value = "ALL";
  }
  liveStreamEnabled.value = isStreamableLogSource(logSource.value);
  autoScroll.value = true;
  void fetchLogs();
}

function handleLevelSelect(level: LogLevelFilter) {
  logLevel.value = level;
  if (!isStreamableSource.value) {
    void fetchLogs();
  }
}

function toggleLiveStream() {
  liveStreamEnabled.value = !liveStreamEnabled.value;
  if (liveStreamEnabled.value) {
    startLiveTransport(fetchGeneration);
  } else {
    stopLiveTransport();
  }
}

function clearLogView() {
  logEntries.value = [];
  store.showToast("已清屏（仅清空当前视图，不影响服务端日志）");
}

function toggleAutoScroll() {
  autoScroll.value = !autoScroll.value;
  if (autoScroll.value) {
    scrollLogsToBottom();
  }
}

async function exportRedactedLogs() {
  logExportBusy.value = true;
  try {
    const source = logSource.value;
    const url = buildLogsUrl({
      source,
      after: 0,
      tail: Math.max(logTail.value, 500),
      level: logLevel.value,
      keyword: logKeyword.value,
      redactPii: true,
    });
    const res = await apiRequest<{
      ok: boolean;
      entries?: RawMemoryLogEntry[];
      lines?: string[];
    }>(url);

    let exportLines: string[] = [];
    if (Array.isArray(res.entries)) {
      const normalized = filterLogEntries(
        res.entries.map((e, idx) => normalizeMemoryLogEntry(e, idx)),
        { level: logLevel.value, keyword: logKeyword.value },
      );
      exportLines = normalized.map((e) => formatLogEntryPlain(e));
    } else if (Array.isArray(res.lines)) {
      exportLines = res.lines;
    }

    const content = exportLines.join("\n") + (exportLines.length ? "\n" : "");
    const stamp = new Date().toISOString().replace(/[:T]/g, "-").slice(0, 19);
    const filename = `sakamichi-${source}-${stamp}.log`;
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const href = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = href;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(href);
    store.showToast(`已脱敏导出 ${exportLines.length} 行日志`);
  } catch (err) {
    logError.value = err instanceof Error ? err.message : "导出脱敏日志失败";
  } finally {
    logExportBusy.value = false;
  }
}

watch(logKeyword, () => {
  if (isStreamableSource.value) return;
  if (fileFilterDebounceTimer) clearTimeout(fileFilterDebounceTimer);
  fileFilterDebounceTimer = setTimeout(() => {
    void fetchLogs();
  }, 300);
});

watch(
  () => route.query.logSource,
  (next) => {
    if (typeof next === "string" && isLogSource(next) && next !== logSource.value) {
      logSource.value = next;
      handleSourceChange();
    }
  },
);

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
  liveStreamEnabled.value = isStreamableLogSource(logSource.value);
  void fetchLogs();
  const stale = !storageCategories.value.length || Date.now() - storageUpdatedAt.value > STORAGE_CACHE_TTL_MS;
  if (stale) {
    fetchStorage(false);
  }
});

onBeforeUnmount(() => {
  stopLiveTransport();
  if (fileFilterDebounceTimer) clearTimeout(fileFilterDebounceTimer);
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
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="space-y-1 min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <h3 class="text-sm font-semibold flex items-center gap-1.5">
              <Terminal class="w-4 h-4" />
              <span>实时日志查看器</span>
            </h3>
            <span class="font-mono text-[11px] text-[var(--skin-muted)] tabular-nums">
              {{ filteredLogs.length }} / {{ logEntries.length }}
            </span>
            <span
              class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10.5px] font-semibold"
              :class="
                streamStatusBadge.tone === 'ok'
                  ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                  : streamStatusBadge.tone === 'warn'
                    ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                    : streamStatusBadge.tone === 'accent'
                      ? 'bg-sky-500/15 text-sky-700 dark:text-sky-300'
                      : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)]'
              "
            >
              <span
                class="w-1.5 h-1.5 rounded-full"
                :class="
                  streamStatusBadge.tone === 'ok'
                    ? 'bg-emerald-500'
                    : streamStatusBadge.tone === 'warn'
                      ? 'bg-amber-500'
                      : streamStatusBadge.tone === 'accent'
                        ? 'bg-sky-500'
                        : 'bg-slate-400'
                "
              />
              <span>{{ streamStatusBadge.label }}</span>
            </span>
          </div>
          <div class="text-[11px] text-[var(--skin-muted)]">
            {{ currentSourceMeta.description }}
            <span v-if="logStats && isStreamableSource" class="font-mono ml-1.5 tabular-nums">
              · 启动累计 {{ logStats.total }} 条（{{ logStats.error }} 错 / {{ logStats.warn }} 警）
            </span>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <select
            v-model="logSource"
            aria-label="日志来源"
            class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @change="handleSourceChange"
          >
            <option v-for="opt in LOG_SOURCE_OPTIONS" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </select>
          <select
            v-if="!isStreamableSource"
            v-model.number="logTail"
            aria-label="读取行数"
            class="px-2 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @change="fetchLogs()"
          >
            <option :value="200">末尾 200 行</option>
            <option :value="500">末尾 500 行</option>
            <option :value="1000">末尾 1000 行</option>
          </select>
          <input
            v-model="logKeyword"
            type="search"
            aria-label="过滤日志关键词"
            placeholder="过滤关键词..."
            class="w-36 sm:w-48 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
          <button
            type="button"
            class="px-2.5 py-1.5 border border-[var(--skin-border)] transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="liveStreamEnabled ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'bg-[var(--skin-surface-2)]'"
            @click="toggleLiveStream"
          >
            {{ isStreamableSource ? (liveStreamEnabled ? "实时推流: 开" : "实时推流: 关") : (liveStreamEnabled ? "自动刷新: 开" : "自动刷新: 关") }}
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="autoScroll ? 'border-[var(--skin-accent)] text-[var(--skin-accent)] bg-[var(--skin-surface-2)]' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)]'"
            title="有新日志到达时自动滚到底部"
            @click="toggleAutoScroll"
          >
            <ArrowDownToLine class="w-3.5 h-3.5" />
            <span>锁定底部</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            title="仅清空当前屏幕视图"
            @click="clearLogView"
          >
            <Eraser class="w-3.5 h-3.5" />
            <span>清屏</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="logExportBusy"
            title="下载服务端自动脱敏后的纯文本日志"
            @click="exportRedactedLogs"
          >
            <Download class="w-3.5 h-3.5" />
            <span>{{ logExportBusy ? "导出中..." : "脱敏导出" }}</span>
          </button>
          <button
            type="button"
            class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="logLoading"
            @click="fetchLogs()"
          >
            {{ logLoading ? "加载中..." : "刷新" }}
          </button>
        </div>
      </div>

      <!-- Standardized Level Filter Chips -->
      <div class="flex flex-wrap items-center gap-1.5" role="group" aria-label="日志级别筛选">
        <button
          v-for="opt in visibleLevelOptions"
          :key="opt.value"
          type="button"
          class="inline-flex items-center gap-1.5 px-2.5 py-1 border text-[11px] font-medium transition"
          style="border-radius: 999px;"
          :class="
            logLevel === opt.value
              ? opt.value === 'ERROR'
                ? 'bg-rose-600 text-white border-transparent'
                : opt.value === 'WARN'
                  ? 'bg-amber-600 text-white border-transparent'
                  : 'bg-[var(--skin-accent)] text-white border-transparent'
              : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
          "
          @click="handleLevelSelect(opt.value)"
        >
          <span>{{ opt.label }}</span>
          <span class="font-mono text-[10px] opacity-80 tabular-nums">{{ levelCounts[opt.value] }}</span>
        </button>
      </div>

      <div
        v-if="logError"
        class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-600 dark:text-rose-400 flex items-center justify-between gap-2"
        style="border-radius: var(--skin-radius-sm);"
      >
        <span>{{ logError }}</span>
        <button type="button" class="underline shrink-0" @click="fetchLogs()">重试</button>
      </div>

      <div
        ref="logViewportEl"
        class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[11px] leading-relaxed max-h-96 overflow-y-auto space-y-0.5"
        style="border-radius: var(--skin-radius-sm);"
        @scroll="handleLogViewportScroll"
      >
        <div
          v-for="entry in renderedLogs"
          :key="entry.key"
          class="flex items-start gap-2 px-2 py-0.5 rounded hover:bg-[var(--skin-surface)]/70"
        >
          <span
            v-if="entry.ts"
            class="shrink-0 text-[var(--skin-muted)] tabular-nums"
          >{{ entry.ts }}</span>
          <span
            class="shrink-0 inline-flex items-center justify-center min-w-[44px] px-1.5 rounded text-[10px] font-bold tracking-wide"
            :class="
              entry.level === 'ERROR'
                ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300'
                : entry.level === 'WARN'
                  ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                  : entry.level === 'DEBUG'
                    ? 'bg-slate-500/15 text-[var(--skin-muted)]'
                    : 'bg-sky-500/12 text-sky-700 dark:text-sky-300'
            "
          >{{ entry.level }}</span>
          <span
            v-if="entry.count && entry.count > 1"
            class="shrink-0 inline-flex items-center px-1.5 rounded text-[10px] font-mono font-semibold tabular-nums bg-[var(--skin-surface)] border border-[var(--skin-border)] text-[var(--skin-muted)]"
            :title="`相同日志已折叠 ${entry.count} 次`"
          >×{{ entry.count }}</span>
          <span
            class="min-w-0 flex-1 whitespace-pre-wrap break-words"
            :class="
              entry.level === 'ERROR'
                ? 'text-rose-700 dark:text-rose-300'
                : entry.level === 'WARN'
                  ? 'text-amber-800 dark:text-amber-300'
                  : entry.level === 'DEBUG'
                    ? 'text-[var(--skin-muted)]'
                    : 'text-[var(--skin-text)]'
            "
          >{{ entry.text }}</span>
        </div>
        <div v-if="!renderedLogs.length" class="text-[var(--skin-muted)] py-8 text-center">
          {{ logLoading ? "正在加载日志..." : "暂无匹配日志" }}
        </div>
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
