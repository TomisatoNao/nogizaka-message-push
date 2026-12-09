<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import {
  Terminal,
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
const logError = ref("");
const logViewportEl = ref<HTMLElement | null>(null);

let logEventSource: EventSource | null = null;
let logPollTimer: ReturnType<typeof setInterval> | null = null;
let sseReconnectTimer: ReturnType<typeof setTimeout> | null = null;
let sseReconnectAttempt = 0;
let fileFilterDebounceTimer: ReturnType<typeof setTimeout> | null = null;
let sseUnsupported = false;
let fetchGeneration = 0;
const SSE_RECONNECT_DELAYS_MS = [2000, 4000, 8000, 12000, 15000] as const;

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

onMounted(() => {
  liveStreamEnabled.value = isStreamableLogSource(logSource.value);
  void fetchLogs();
});

onBeforeUnmount(() => {
  stopLiveTransport();
  if (fileFilterDebounceTimer) clearTimeout(fileFilterDebounceTimer);
});
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Real-Time Log Viewer (Primary Screen for System -> Logs) -->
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
        class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[11px] leading-relaxed max-h-[32rem] overflow-y-auto space-y-0.5"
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
  </div>
</template>
