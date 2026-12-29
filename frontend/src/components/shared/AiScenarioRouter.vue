<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { DragDropProvider } from "@dnd-kit/vue";
import { isSortable } from "@dnd-kit/vue/sortable";
import { useSlidingIndicator } from "@/core/composables/useSlidingIndicator";
import AiRouteSortableItem from "@/components/shared/AiRouteSortableItem.vue";
import {
  Activity,
  ArrowDown,
  ArrowUp,
  Copy,
  GitBranch,
  GripVertical,
  Loader2,
  Plus,
  RefreshCw,
  Sparkles,
  Square,
  Trash2,
} from "lucide-vue-next";
import {
  useAdminStore,
  type AiDiscoveredModel,
  type AiProviderConfig,
  type AiRouteEntry,
  type AiScenarioKey,
  type AiThinkingMode,
} from "@/core/stores/admin";
import {
  SCENARIO_RANK_STRATEGIES,
  isVoiceCapableProvider,
  smartRankScenarioRoutes,
  type RouteProbeStatus,
} from "@/core/utils/aiRanking";

const store = useAdminStore();

const SCENARIO_TABS: Array<{ key: AiScenarioKey; label: string; hint: string }> = [
  { key: "message", label: "消息翻译", hint: "成员消息实时翻译与多语种处理" },
  { key: "blog", label: "博客翻译", hint: "长文官方博客分段翻译与语境还原" },
  { key: "chat", label: "QQ 群聊", hint: "NapCat 群聊 @ 问答与上下文对话" },
  { key: "tagging", label: "图片打标", hint: "需要具备视觉识图 (Vision) 能力的模型" },
  { key: "voice", label: "语音转写", hint: "支持 DeepSeek 官方 ASR 与 Gemini 原生音频模型（其余中转渠道将在运行时自动跳过）" },
];

const THINKING_OPTIONS: Array<{ value: AiThinkingMode; label: string }> = [
  { value: "auto", label: "自动阶梯 (auto)" },
  { value: "none", label: "关闭 (none)" },
  { value: "low", label: "低 (low)" },
  { value: "high", label: "高 (high)" },
];

const activeScenario = ref<AiScenarioKey>("message");
const selectedProviderId = ref<string>("");
const selectedDiscoveredModel = ref<string>("");
const customModelInput = ref<string>("");
const newThinking = ref<AiThinkingMode>("auto");
const fetchingModels = ref(false);
interface ExtendedProbeStatus extends RouteProbeStatus {
  kind: "ok" | "dead" | "transient";
}

const testingRouteKey = ref<string>("");
const routeTestResults = ref<Record<string, ExtendedProbeStatus>>({});
const testingNewModel = ref(false);
const newModelTestFeedback = ref<{ ok: boolean; text: string } | null>(null);
const batchTesting = ref(false);
const batchAbortRequested = ref(false);
const batchProgress = ref({ done: 0, total: 0 });
const draggingIdx = ref<number | null>(null);
const dragOverIdx = ref<number | null>(null);
const scenarioTabsRef = ref<HTMLElement | null>(null);
const { indicatorStyle: scenarioPillStyle, indicatorReady: scenarioPillReady } = useSlidingIndicator(
  scenarioTabsRef,
  () => activeScenario.value,
);

function routeKeyFor(providerId: string, model: string): string {
  return `${providerId}::${model}`;
}

function stableRouteItemKey(entry: AiRouteEntry, idx: number): string {
  const base = routeKeyFor(entry.provider_id, entry.model);
  let seen = 0;
  for (let i = 0; i < idx; i += 1) {
    const prev = currentEntries.value[i];
    if (prev && prev.provider_id === entry.provider_id && prev.model === entry.model) {
      seen += 1;
    }
  }
  return seen > 0 ? `${base}::${seen}` : base;
}

function summarizeProbeResult(res: {
  ok: boolean;
  latency_ms?: number;
  message?: string;
  error_code?: string;
}): ExtendedProbeStatus {
  const ms = res.latency_ms ? `${res.latency_ms}ms` : "";
  if (res.ok) {
    return {
      ok: true,
      kind: "ok",
      label: ms ? `✓ ${ms}` : "✓ 可用",
      detail: res.message || `可用 (${ms || "ok"})`,
    };
  }
  const msg = String(res.message || "");
  const code = String(res.error_code || "").toLowerCase();
  if (/limit\s*:\s*0/i.test(msg)) {
    return { ok: false, kind: "dead", label: "✗ 零配额", detail: msg };
  }
  if (code === "http_429" || /\b429\b/.test(msg)) {
    return { ok: false, kind: "transient", label: "✗ 429 限流", detail: msg };
  }
  if (code === "http_404" || /\b404\b/.test(msg)) {
    return { ok: false, kind: "dead", label: "✗ 404 不存在", detail: msg };
  }
  if (code === "http_401" || code === "http_403") {
    return { ok: false, kind: "dead", label: "✗ 无权限", detail: msg };
  }
  if (code === "http_400" || /\b400\b/.test(msg)) {
    return { ok: false, kind: "dead", label: "✗ 400 参数不兼容", detail: msg };
  }
  if (/^http_5\d\d$/.test(code) || /\b50[0234]\b/.test(msg)) {
    return { ok: false, kind: "transient", label: "✗ 5xx 过载", detail: msg };
  }
  if (code.includes("timeout") || /timeout|timed out/i.test(msg)) {
    return { ok: false, kind: "transient", label: "✗ 超时", detail: msg };
  }
  if (code.includes("connect") || code.includes("network") || code.includes("dns")) {
    return { ok: false, kind: "transient", label: "✗ 网络不通", detail: msg };
  }
  return { ok: false, kind: "transient", label: "✗ 失败", detail: msg || code || "探测失败" };
}

function showProbeDetail(entry: AiRouteEntry) {
  const status = routeTestResults.value[routeKeyFor(entry.provider_id, entry.model)];
  if (!status) return;
  const snippet = status.detail.length > 220 ? `${status.detail.slice(0, 220)}...` : status.detail;
  store.showToast(`${entry.model} [${status.label}]: ${snippet}`);
}

async function testSingleRoute(entry: AiRouteEntry) {
  const key = routeKeyFor(entry.provider_id, entry.model);
  testingRouteKey.value = key;
  try {
    const res = await store.testAiProvider({
      provider_id: entry.provider_id,
      model: entry.model,
    });
    routeTestResults.value = {
      ...routeTestResults.value,
      [key]: summarizeProbeResult(res),
    };
  } finally {
    if (testingRouteKey.value === key) testingRouteKey.value = "";
  }
}

async function toggleBatchTest() {
  if (batchTesting.value) {
    batchAbortRequested.value = true;
    return;
  }
  const uniqueTargets: AiRouteEntry[] = [];
  const seen = new Set<string>();
  for (const entry of currentEntries.value) {
    if (!isEntryEffectivelyEnabled(entry)) continue;
    const key = routeKeyFor(entry.provider_id, entry.model);
    if (seen.has(key)) continue;
    seen.add(key);
    uniqueTargets.push(entry);
  }
  if (!uniqueTargets.length) {
    store.showToast("当前场景没有已启用的待测活模型");
    return;
  }
  batchTesting.value = true;
  batchAbortRequested.value = false;
  batchProgress.value = { done: 0, total: uniqueTargets.length };
  let okCount = 0;
  let deadCount = 0;
  let transientCount = 0;
  try {
    for (const entry of uniqueTargets) {
      if (batchAbortRequested.value) break;
      const key = routeKeyFor(entry.provider_id, entry.model);
      testingRouteKey.value = key;
      try {
        const res = await store.testAiProvider({
          provider_id: entry.provider_id,
          model: entry.model,
        });
        const summary = summarizeProbeResult(res);
        routeTestResults.value = {
          ...routeTestResults.value,
          [key]: summary,
        };
        if (summary.ok) okCount += 1;
        else if (summary.kind === "dead") deadCount += 1;
        else transientCount += 1;
      } finally {
        batchProgress.value = { done: batchProgress.value.done + 1, total: uniqueTargets.length };
        if (testingRouteKey.value === key) testingRouteKey.value = "";
      }
    }
    const prefix = batchAbortRequested.value ? "已中止批量测活" : "一键测活完成";
    store.showToast(
      `${prefix}：可用 ${okCount} 个 · 404/零配额 ${deadCount} 个 · 临时异常 ${transientCount} 个`,
    );
  } finally {
    batchTesting.value = false;
    batchAbortRequested.value = false;
    testingRouteKey.value = "";
  }
}

async function testCandidateBeforeAdd() {
  const pid = selectedProviderId.value.trim();
  const model = (customModelInput.value.trim() || selectedDiscoveredModel.value.trim());
  if (!pid || !model) return;
  testingNewModel.value = true;
  newModelTestFeedback.value = null;
  try {
    const res = await store.testAiProvider({ provider_id: pid, model });
    const summary = summarizeProbeResult(res);
    newModelTestFeedback.value = {
      ok: summary.ok,
      text: `${model}: ${summary.label}${summary.detail && !summary.ok ? ` — ${summary.detail.slice(0, 140)}` : ""}`,
    };
    routeTestResults.value = {
      ...routeTestResults.value,
      [routeKeyFor(pid, model)]: summary,
    };
  } finally {
    testingNewModel.value = false;
  }
}

const providers = computed<AiProviderConfig[]>(() => {
  const raw = store.config?.ai_providers;
  return Array.isArray(raw) ? (raw as AiProviderConfig[]) : [];
});

watch(
  providers,
  (list) => {
    if (!list.length) {
      selectedProviderId.value = "";
      return;
    }
    const firstEnabled = list.find((p) => p.enabled !== false) ?? list[0];
    if (!list.some((p) => p.id === selectedProviderId.value)) {
      selectedProviderId.value = firstEnabled.id;
    }
  },
  { immediate: true },
);

function isProviderDisabled(providerId: string): boolean {
  const found = providers.value.find((p) => p.id === providerId);
  return found?.enabled === false;
}

function isEntryEffectivelyEnabled(entry: AiRouteEntry): boolean {
  return entry.enabled !== false && !isProviderDisabled(entry.provider_id);
}

const selectedProviderDisabled = computed<boolean>(() =>
  Boolean(selectedProviderId.value && isProviderDisabled(selectedProviderId.value)),
);

const discoveredForSelected = computed<AiDiscoveredModel[]>(() => {
  if (!selectedProviderId.value) return [];
  return store.aiDiscoveredModels[selectedProviderId.value] ?? [];
});

watch(selectedProviderId, () => {
  selectedDiscoveredModel.value = "";
});

function providerDisplayName(providerId: string): string {
  const found = providers.value.find((p) => p.id === providerId);
  return found?.name || found?.id || providerId;
}

function isUnsupportedVoiceEntry(entry: AiRouteEntry): boolean {
  if (activeScenario.value !== "voice") return false;
  const prov = providers.value.find((p) => p.id === entry.provider_id);
  if (prov && prov.enabled === false) return false;
  return !isVoiceCapableProvider(prov, entry.model);
}

const selectedProviderUnsupportedForVoice = computed<boolean>(() => {
  if (activeScenario.value !== "voice" || !selectedProviderId.value) return false;
  const prov = providers.value.find((p) => p.id === selectedProviderId.value);
  if (!prov || prov.enabled === false) return false;
  return !isVoiceCapableProvider(prov, customModelInput.value || selectedDiscoveredModel.value);
});

function ensureRouteList(scenario: AiScenarioKey): AiRouteEntry[] {
  if (!store.config) return [];
  if (!store.config.ai_routes || typeof store.config.ai_routes !== "object" || Array.isArray(store.config.ai_routes)) {
    store.config.ai_routes = {};
  }
  const routes = store.config.ai_routes as Record<string, unknown>;
  if (!Array.isArray(routes[scenario])) {
    routes[scenario] = [];
  }
  return routes[scenario] as AiRouteEntry[];
}

const currentEntries = computed<AiRouteEntry[]>(() => {
  const routes = store.config?.ai_routes as Record<string, unknown> | undefined;
  const arr = routes?.[activeScenario.value];
  return Array.isArray(arr) ? (arr as AiRouteEntry[]) : [];
});

function scenarioCount(scenario: AiScenarioKey): number {
  const routes = store.config?.ai_routes as Record<string, unknown> | undefined;
  const arr = routes?.[scenario];
  return Array.isArray(arr) ? arr.length : 0;
}

function scenarioActiveCount(scenario: AiScenarioKey): number {
  const routes = store.config?.ai_routes as Record<string, unknown> | undefined;
  const arr = routes?.[scenario];
  if (!Array.isArray(arr)) return 0;
  return (arr as AiRouteEntry[]).filter((e) => isEntryEffectivelyEnabled(e)).length;
}

const activeTabMeta = computed(
  () => SCENARIO_TABS.find((t) => t.key === activeScenario.value) ?? SCENARIO_TABS[0],
);

function handlePickDiscovered(modelId: string) {
  selectedDiscoveredModel.value = modelId;
  if (modelId) {
    customModelInput.value = modelId;
  }
}

async function handleQuickFetchModels() {
  if (!selectedProviderId.value) return;
  fetchingModels.value = true;
  try {
    const res = await store.fetchAiProviderModels(
      { provider_id: selectedProviderId.value },
      selectedProviderId.value,
    );
    if (!res.ok) {
      store.showToast(`拉取模型失败：${res.error || "未知错误"}`);
    }
  } finally {
    fetchingModels.value = false;
  }
}

function addRouteEntry() {
  const pid = selectedProviderId.value.trim();
  const model = (customModelInput.value.trim() || selectedDiscoveredModel.value.trim());
  if (!pid || !model || isProviderDisabled(pid)) return;
  const list = ensureRouteList(activeScenario.value);
  list.push({
    provider_id: pid,
    model,
    thinking: newThinking.value,
    enabled: true,
  });
  customModelInput.value = "";
  selectedDiscoveredModel.value = "";
}

function moveEntry(idx: number, dir: -1 | 1) {
  const list = ensureRouteList(activeScenario.value);
  const target = idx + dir;
  if (target < 0 || target >= list.length) return;
  const [item] = list.splice(idx, 1);
  list.splice(target, 0, item);
}

function setThinking(idx: number, val: string) {
  const list = ensureRouteList(activeScenario.value);
  if (!list[idx]) return;
  const mode = (["auto", "none", "low", "high"].includes(val) ? val : "auto") as AiThinkingMode;
  list[idx].thinking = mode;
}

function setEnabled(idx: number, checked: boolean) {
  const list = ensureRouteList(activeScenario.value);
  if (!list[idx]) return;
  list[idx].enabled = checked;
}

function removeEntry(idx: number) {
  const list = ensureRouteList(activeScenario.value);
  list.splice(idx, 1);
}

function syncFromMessageScenario() {
  if (!store.config || activeScenario.value === "message") return;
  const routes = store.config.ai_routes as Record<string, unknown> | undefined;
  const msgList = Array.isArray(routes?.message) ? (routes.message as AiRouteEntry[]) : [];
  if (!msgList.length) return;
  let sourceList = msgList;
  let skippedVoice = 0;
  if (activeScenario.value === "voice") {
    sourceList = msgList.filter((entry) => {
      const prov = providers.value.find((p) => p.id === entry.provider_id);
      return isVoiceCapableProvider(prov, entry.model);
    });
    skippedVoice = msgList.length - sourceList.length;
    if (!sourceList.length) {
      store.showToast("「消息翻译」中没有支持语音转写的渠道（需 DeepSeek 官方或 Gemini 渠道）");
      return;
    }
  }
  const target = ensureRouteList(activeScenario.value);
  target.splice(
    0,
    target.length,
    ...sourceList.map((entry) => ({
      provider_id: entry.provider_id,
      model: entry.model,
      thinking: entry.thinking || "auto",
      enabled: entry.enabled !== false,
    })),
  );
  const skipNote = skippedVoice > 0 ? `，已自动跳过 ${skippedVoice} 个不支持音频的模型` : "";
  store.showToast(`已从「消息翻译」同步 ${sourceList.length} 个模型到「${activeTabMeta.value.label}」${skipNote}（请点击底部保存生效）`);
}

const activeStrategy = computed(() => SCENARIO_RANK_STRATEGIES[activeScenario.value]);

const failedProbeCount = computed(() =>
  currentEntries.value.filter((entry) => {
    const st = routeTestResults.value[routeKeyFor(entry.provider_id, entry.model)];
    return Boolean(st && !st.ok && entry.enabled !== false);
  }).length,
);

const deadProbeCount = computed(() =>
  currentEntries.value.filter((entry) => {
    const st = routeTestResults.value[routeKeyFor(entry.provider_id, entry.model)];
    return Boolean(st && st.kind === "dead");
  }).length,
);

function applySmartRanking() {
  const list = ensureRouteList(activeScenario.value);
  if (list.length <= 1) return;
  const ranked = smartRankScenarioRoutes(
    activeScenario.value,
    list,
    providers.value,
    routeTestResults.value,
  );
  list.splice(0, list.length, ...ranked.entries);
  store.showToast(
    `已按「${ranked.strategyLabel}」重排「${activeTabMeta.value.label}」的 ${list.length} 个模型（可继续拖拽微调，底部保存生效）`,
  );
}

function disableFailedRoutes() {
  const list = ensureRouteList(activeScenario.value);
  let count = 0;
  for (const entry of list) {
    const st = routeTestResults.value[routeKeyFor(entry.provider_id, entry.model)];
    if (st && !st.ok && entry.enabled !== false) {
      entry.enabled = false;
      count += 1;
    }
  }
  if (count > 0) {
    store.showToast(`已停用 ${count} 个测活失败的模型（保留记录，底部保存生效）`);
  }
}

function removeDeadRoutes() {
  const list = ensureRouteList(activeScenario.value);
  const kept = list.filter((entry) => {
    const st = routeTestResults.value[routeKeyFor(entry.provider_id, entry.model)];
    return !(st && st.kind === "dead");
  });
  const removed = list.length - kept.length;
  if (removed > 0) {
    list.splice(0, list.length, ...kept);
    store.showToast(`已移除 ${removed} 个 404/零配额/无权限模型（临时限流项已保留，底部保存生效）`);
  }
}

function onDragStart(idx: number, event: DragEvent) {
  draggingIdx.value = idx;
  dragOverIdx.value = idx;
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", String(idx));
  }
}

function onDragOver(idx: number, event: DragEvent) {
  if (draggingIdx.value === null) return;
  event.preventDefault();
  if (event.dataTransfer) {
    event.dataTransfer.dropEffect = "move";
  }
  dragOverIdx.value = idx;
}

function onDrop(targetIdx: number, event: DragEvent) {
  event.preventDefault();
  const fromIdx = draggingIdx.value;
  draggingIdx.value = null;
  dragOverIdx.value = null;
  if (fromIdx === null || fromIdx === targetIdx) return;
  const list = ensureRouteList(activeScenario.value);
  if (fromIdx < 0 || fromIdx >= list.length || targetIdx < 0 || targetIdx >= list.length) return;
  const [moved] = list.splice(fromIdx, 1);
  list.splice(targetIdx, 0, moved);
}

function onDragEnd() {
  draggingIdx.value = null;
  dragOverIdx.value = null;
}

function onDndDragEnd(event: {
  canceled: boolean;
  operation: { source?: unknown; target?: unknown };
}) {
  if (event.canceled) return;
  const source = event.operation?.source;
  if (!source || !isSortable(source as Parameters<typeof isSortable>[0])) return;
  const sortableSrc = source as { initialIndex: number; index: number };
  const fromIdx = sortableSrc.initialIndex;
  const toIdx = sortableSrc.index;
  if (typeof fromIdx !== "number" || typeof toIdx !== "number" || fromIdx === toIdx) return;
  const list = ensureRouteList(activeScenario.value);
  if (fromIdx < 0 || fromIdx >= list.length || toIdx < 0 || toIdx >= list.length) return;
  const [moved] = list.splice(fromIdx, 1);
  list.splice(toIdx, 0, moved);
}
</script>

<template>
  <div class="space-y-3 text-xs">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex items-center gap-1.5 font-semibold text-sm">
        <GitBranch class="w-4 h-4 shrink-0" />
        <span>各场景模型接力顺序</span>
      </div>
      <span class="text-[11px] text-[var(--skin-muted)]">自上而下依次接力回退</span>
    </div>

    <!-- 5 Scenario Tabs -->
    <div ref="scenarioTabsRef" class="relative inline-flex flex-wrap gap-1.5 max-w-full">
      <span
        class="sk-pill-indicator"
        :class="{ 'is-ready': scenarioPillReady }"
        :style="scenarioPillStyle"
        aria-hidden="true"
      />
      <button
        v-for="tab in SCENARIO_TABS"
        :key="tab.key"
        type="button"
        :data-testid="`ai-scenario-tab-${tab.key}`"
        class="relative z-10 px-2.5 py-1 border text-[11px] transition-colors duration-200 inline-flex items-center gap-1"
        style="border-radius: var(--skin-radius-sm);"
        :class="
          activeScenario === tab.key
            ? 'active text-white border-transparent font-medium bg-transparent'
            : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'
        "
        @click="activeScenario = tab.key"
      >
        <span>{{ tab.label }}</span>
        <span class="font-mono text-[10px] opacity-80">
          ({{
            scenarioActiveCount(tab.key) < scenarioCount(tab.key)
              ? `${scenarioActiveCount(tab.key)}/${scenarioCount(tab.key)}`
              : scenarioCount(tab.key)
          }})
        </span>
      </button>
    </div>

    <div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)]">
      <span>{{ activeTabMeta.hint }}（支持拖拽卡片调整接力顺序）</span>
      <div class="w-full sm:w-auto max-w-full min-w-0 flex flex-wrap items-center gap-1.5">
        <button
          v-if="currentEntries.length > 0"
          type="button"
          data-testid="ai-route-batch-test"
          class="inline-flex items-center gap-1 px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-fg)] hover:opacity-85 transition"
          style="border-radius: var(--skin-radius-sm);"
          title="依次对当前场景已启用模型发轻量测活（每次耗 1 次 RPD，随时可中止）"
          @click="toggleBatchTest"
        >
          <Square v-if="batchTesting" class="w-3 h-3 text-rose-500" />
          <Activity v-else class="w-3 h-3" />
          <span>
            {{
              batchTesting
                ? `停止测活 (${batchProgress.done}/${batchProgress.total})`
                : "一键测活"
            }}
          </span>
        </button>
        <button
          v-if="currentEntries.length > 1"
          type="button"
          data-testid="ai-route-smart-sort"
          class="inline-flex items-center gap-1 px-2 py-0.5 border border-[var(--skin-accent)] text-[var(--skin-accent)] bg-[var(--skin-surface-2)] hover:opacity-85 transition"
          style="border-radius: var(--skin-radius-sm);"
          :title="`${activeStrategy.label}：${activeStrategy.hint}`"
          @click="applySmartRanking"
        >
          <Sparkles class="w-3 h-3" />
          <span>智能排位（{{ activeStrategy.label }}）</span>
        </button>
        <button
          v-if="activeScenario !== 'message' && scenarioCount('message') > 0"
          type="button"
          data-testid="ai-route-sync-from-message"
          class="inline-flex items-center gap-1 max-w-full text-left px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-fg)] hover:opacity-85 transition"
          style="border-radius: var(--skin-radius-sm);"
          @click="syncFromMessageScenario"
        >
          <Copy class="w-3 h-3" />
          <span>同步「消息翻译」全部模型 ({{ scenarioCount("message") }})</span>
        </button>
      </div>
    </div>

    <!-- Conditional cleanup bar when failed probes exist -->
    <div
      v-if="failedProbeCount > 0 || deadProbeCount > 0"
      data-testid="ai-route-failed-cleanup-bar"
      class="px-3 py-2 border border-amber-500/30 bg-amber-500/5 flex flex-wrap items-center justify-between gap-2 text-[11px]"
      style="border-radius: var(--skin-radius-sm);"
    >
      <span class="text-[var(--skin-muted)]">
        检测到不可用模型（点击红色标签可查看完整报错；404/零配额建议停用或移除，429 限流为临时现象可保留）
      </span>
      <div class="w-full sm:w-auto max-w-full min-w-0 flex flex-wrap items-center gap-1.5">
        <button
          v-if="failedProbeCount > 0"
          type="button"
          data-testid="ai-route-disable-failed"
          class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:opacity-85 transition"
          style="border-radius: var(--skin-radius-sm);"
          @click="disableFailedRoutes"
        >
          一键停用失败项 ({{ failedProbeCount }})
        </button>
        <button
          v-if="deadProbeCount > 0"
          type="button"
          data-testid="ai-route-remove-dead"
          class="px-2 py-0.5 border border-rose-500/40 text-rose-500 bg-[var(--skin-surface)] hover:opacity-85 transition"
          style="border-radius: var(--skin-radius-sm);"
          @click="removeDeadRoutes"
        >
          一键清理 404/零配额 ({{ deadProbeCount }})
        </button>
      </div>
    </div>

    <!-- Ordered Route Entries (flow layout on mobile to avoid scroll traps; bounded scroll on desktop) -->
    <DragDropProvider @drag-end="onDndDragEnd">
      <TransitionGroup
        name="sk-sort-list"
        tag="div"
        class="space-y-2 sm:space-y-1.5 sm:max-h-[420px] sm:overflow-y-auto sm:pr-1 relative"
      >
        <AiRouteSortableItem
          v-for="(entry, idx) in currentEntries"
          :key="stableRouteItemKey(entry, idx)"
          :id="stableRouteItemKey(entry, idx)"
          :index="idx"
          :is-dimmed="!isEntryEffectivelyEnabled(entry)"
          :is-native-dragging="draggingIdx === idx"
          :drop-position="
            dragOverIdx === idx && draggingIdx !== null && draggingIdx > idx
              ? 'above'
              : dragOverIdx === idx && draggingIdx !== null && draggingIdx < idx
                ? 'below'
                : null
          "
          @dragstart="onDragStart(idx, $event)"
          @dragover="onDragOver(idx, $event)"
          @drop="onDrop(idx, $event)"
          @dragend="onDragEnd"
        >
          <template #default="{ handleRef }">
            <div class="flex flex-wrap sm:flex-nowrap items-center gap-1.5 sm:gap-2 min-w-0 flex-1">
              <button
                :ref="handleRef"
                type="button"
                class="inline-flex items-center justify-center min-w-[28px] min-h-[28px] sm:min-w-0 sm:min-h-0 cursor-grab active:cursor-grabbing text-[var(--skin-muted)] hover:text-[var(--skin-fg)] shrink-0 touch-none"
                title="按住拖拽调整顺序（支持手机触控）"
                aria-label="拖拽排序"
              >
                <GripVertical class="w-3.5 h-3.5" />
              </button>
          <span class="font-mono text-[11px] text-[var(--skin-muted)] sm:w-5 sm:text-right shrink-0">{{ idx + 1 }}.</span>
          <span
            class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)] shrink-0"
            style="border-radius: var(--skin-radius-sm);"
          >
            {{ providerDisplayName(entry.provider_id) }}
          </span>
          <span
            class="font-mono font-semibold break-all sm:truncate min-w-0"
            :class="{ 'line-through text-[var(--skin-muted)]': isProviderDisabled(entry.provider_id) }"
          >
            {{ entry.model }}
          </span>
          <span
            v-if="isProviderDisabled(entry.provider_id)"
            :data-testid="`ai-route-provider-disabled-${idx}`"
            class="px-1.5 py-0.5 text-[10px] bg-amber-500/15 text-amber-600 dark:text-amber-400 shrink-0"
            style="border-radius: var(--skin-radius-sm);"
            title="所属渠道已在「渠道仓库」中关闭，该模型当前不会参与任何请求"
          >
            渠道已关闭
          </span>
          <span
            v-else-if="isUnsupportedVoiceEntry(entry)"
            :data-testid="`ai-route-voice-unsupported-${idx}`"
            class="px-1.5 py-0.5 text-[10px] bg-amber-500/15 text-amber-600 dark:text-amber-400 shrink-0"
            style="border-radius: var(--skin-radius-sm);"
            title="该渠道既非 Gemini 原生音频协议，也非 DeepSeek 官方 ASR，语音转写运行时将自动跳过（点测活仅测试文本接口）"
          >
            不支持语音（运行时跳过）
          </span>
          <button
            v-if="routeTestResults[routeKeyFor(entry.provider_id, entry.model)]"
            type="button"
            :title="routeTestResults[routeKeyFor(entry.provider_id, entry.model)].detail"
            class="px-1.5 py-0.5 text-[10px] font-mono shrink-0 cursor-pointer hover:opacity-80"
            :class="
              routeTestResults[routeKeyFor(entry.provider_id, entry.model)].ok
                ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400'
                : 'bg-rose-500/15 text-rose-500'
            "
            style="border-radius: var(--skin-radius-sm);"
            @click.stop="showProbeDetail(entry)"
          >
            {{ routeTestResults[routeKeyFor(entry.provider_id, entry.model)].label }}
          </button>
        </div>

        <div class="w-full sm:w-auto flex flex-col sm:flex-row sm:items-center sm:justify-end gap-1.5 min-w-0">
          <select
            :data-testid="`ai-route-thinking-${idx}`"
            :value="entry.thinking || 'auto'"
            aria-label="思考档位"
            class="w-full sm:w-auto sm:flex-none min-w-0 max-w-full px-2 py-1.5 sm:px-1.5 sm:py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[11px] disabled:opacity-40"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="isProviderDisabled(entry.provider_id)"
            @change="setThinking(idx, ($event.target as HTMLSelectElement).value)"
          >
            <option v-for="opt in THINKING_OPTIONS" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </select>

          <div class="w-full sm:w-auto flex items-center justify-between sm:justify-end gap-1.5 min-w-0">
            <button
              type="button"
              :data-testid="`ai-route-test-${idx}`"
              class="inline-flex items-center justify-center gap-1 min-h-[36px] min-w-[58px] sm:min-h-0 px-2 sm:px-1.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[11px] sm:text-[10px] disabled:opacity-50 transition active:scale-95"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="testingRouteKey === routeKeyFor(entry.provider_id, entry.model) || isProviderDisabled(entry.provider_id)"
              :title="
                isProviderDisabled(entry.provider_id)
                  ? '所属渠道已关闭，无法测活'
                  : '仅对该模型发一次轻量测活，确认当前 Key 是否有配额'
              "
              @click="testSingleRoute(entry)"
            >
              <Loader2
                v-if="testingRouteKey === routeKeyFor(entry.provider_id, entry.model)"
                class="w-3.5 h-3.5 sm:w-3 sm:h-3 animate-spin"
              />
              <Activity v-else class="w-3.5 h-3.5 sm:w-3 sm:h-3" />
              <span>{{ testingRouteKey === routeKeyFor(entry.provider_id, entry.model) ? "测活中" : "测活" }}</span>
            </button>

            <label
              class="inline-flex items-center gap-1.5 min-h-[36px] sm:min-h-0 px-1 text-[11px] select-none"
              :class="isProviderDisabled(entry.provider_id) ? 'cursor-not-allowed opacity-50' : 'cursor-pointer'"
              :title="isProviderDisabled(entry.provider_id) ? '所属渠道已关闭，请先在「渠道仓库」重新开启该渠道' : ''"
            >
              <input
                :data-testid="`ai-route-enabled-${idx}`"
                type="checkbox"
                :checked="isEntryEffectivelyEnabled(entry)"
                :disabled="isProviderDisabled(entry.provider_id)"
                class="sr-only"
                @change="setEnabled(idx, ($event.target as HTMLInputElement).checked)"
              />
              <span
                class="sk-spring-switch"
                :class="{
                  'is-checked': isEntryEffectivelyEnabled(entry),
                  'is-disabled': isProviderDisabled(entry.provider_id),
                }"
                aria-hidden="true"
              />
              <span>启用</span>
            </label>

            <button
              type="button"
              :data-testid="`ai-route-move-up-${idx}`"
              class="inline-flex items-center justify-center min-w-[36px] min-h-[36px] sm:min-w-0 sm:min-h-0 p-1.5 sm:p-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] disabled:opacity-40"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="idx === 0"
              title="上移"
              aria-label="上移"
              @click="moveEntry(idx, -1)"
            >
              <ArrowUp class="w-3.5 h-3.5 sm:w-3 sm:h-3" />
            </button>
            <button
              type="button"
              :data-testid="`ai-route-move-down-${idx}`"
              class="inline-flex items-center justify-center min-w-[36px] min-h-[36px] sm:min-w-0 sm:min-h-0 p-1.5 sm:p-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] disabled:opacity-40"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="idx === currentEntries.length - 1"
              title="下移"
              aria-label="下移"
              @click="moveEntry(idx, 1)"
            >
              <ArrowDown class="w-3.5 h-3.5 sm:w-3 sm:h-3" />
            </button>
            <button
              type="button"
              :data-testid="`ai-route-delete-${idx}`"
              class="inline-flex items-center justify-center min-w-[36px] min-h-[36px] sm:min-w-0 sm:min-h-0 p-1.5 sm:p-1 border border-rose-500/30 text-rose-500"
              style="border-radius: var(--skin-radius-sm);"
              title="移除"
              aria-label="移除"
              @click="removeEntry(idx)"
            >
              <Trash2 class="w-3.5 h-3.5 sm:w-3 sm:h-3" />
            </button>
          </div>
        </div>
          </template>
        </AiRouteSortableItem>
      </TransitionGroup>
    </DragDropProvider>

    <div
      v-if="!currentEntries.length"
      class="py-4 px-3 border border-dashed border-[var(--skin-border)] text-center text-[var(--skin-muted)]"
      style="border-radius: var(--skin-radius-sm);"
    >
      当前场景尚未配置显式接力模型（将回退至消息路由或兼容默认顺序）
    </div>

    <!-- + Add Model Picker -->
    <div
      class="pt-3 border-t border-[var(--skin-border)] space-y-2"
    >
      <div class="font-medium text-[11px] text-[var(--skin-muted)]">+ 添加模型到「{{ activeTabMeta.label }}」</div>

      <div v-if="!providers.length" class="text-[11px] text-[var(--skin-muted)]">
        请先在上方「AI 渠道仓库」新增或迁移至少一个 AI 渠道。
      </div>

      <div v-else class="space-y-2">
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <select
            v-model="selectedProviderId"
            data-testid="ai-route-provider-select"
            aria-label="选择 AI 渠道"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option v-for="p in providers" :key="p.id" :value="p.id">
              {{ p.name || p.id }} ({{ p.id }}){{ p.enabled === false ? " [已关闭]" : "" }}
            </option>
          </select>

          <div class="flex gap-1">
            <select
              :value="selectedDiscoveredModel"
              data-testid="ai-route-discovered-select"
              aria-label="从已发现模型选择"
              class="flex-1 min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @change="handlePickDiscovered(($event.target as HTMLSelectElement).value)"
            >
              <option value="">
                {{ discoveredForSelected.length ? `从已发现模型选择 (${discoveredForSelected.length})` : "未拉取模型列表（可手动输入）" }}
              </option>
              <option v-for="m in discoveredForSelected" :key="m.id" :value="m.id">
                {{ m.id }}
              </option>
            </select>
            <button
              type="button"
              class="px-2 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] shrink-0 disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              title="拉取该渠道可用模型"
              :disabled="fetchingModels || !selectedProviderId"
              @click="handleQuickFetchModels"
            >
              <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': fetchingModels }" />
            </button>
          </div>
        </div>

        <div class="flex flex-col sm:flex-row sm:flex-wrap gap-2 sm:gap-1.5">
          <input
            v-model="customModelInput"
            data-testid="ai-route-model-input"
            type="text"
            placeholder="或直接输入模型 ID，如 gpt-5-mini / deepseek-chat / gemini-2.5-flash"
            class="w-full sm:flex-1 sm:min-w-[180px] px-2.5 py-2 sm:py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @keyup.enter="addRouteEntry"
          />
          <div class="flex flex-wrap items-center gap-1.5">
            <select
              v-model="newThinking"
              aria-label="新增模型思考档位"
              class="flex-1 sm:flex-none min-w-0 px-2 py-2 sm:py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[11px]"
              style="border-radius: var(--skin-radius-sm);"
            >
              <option v-for="opt in THINKING_OPTIONS" :key="opt.value" :value="opt.value">
                {{ opt.label }}
              </option>
            </select>
            <button
              type="button"
              data-testid="ai-route-new-test-btn"
              class="inline-flex items-center justify-center gap-1 min-h-[38px] sm:min-h-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] shrink-0 disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              title="先测一次该模型在当前渠道下是否有可用配额"
              :disabled="testingNewModel || !selectedProviderId || selectedProviderDisabled || !(customModelInput.trim() || selectedDiscoveredModel.trim())"
              @click="testCandidateBeforeAdd"
            >
              <Activity class="w-3.5 h-3.5" :class="{ 'animate-pulse': testingNewModel }" />
              <span>{{ testingNewModel ? "测活中..." : "先测活" }}</span>
            </button>
            <button
              type="button"
              data-testid="ai-route-add-btn"
              class="inline-flex items-center justify-center gap-1 min-h-[38px] sm:min-h-0 px-3 py-1.5 text-white font-medium shrink-0 disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="!selectedProviderId || selectedProviderDisabled || !(customModelInput.trim() || selectedDiscoveredModel.trim())"
              @click="addRouteEntry"
            >
              <Plus class="w-3.5 h-3.5" />
              <span>添加</span>
            </button>
          </div>
        </div>
        <div
          v-if="selectedProviderDisabled"
          class="text-[11px] text-amber-600 dark:text-amber-400"
        >
          所选渠道已关闭，请先在「渠道仓库」中重新开启后再添加或测活其模型。
        </div>
        <div
          v-else-if="selectedProviderUnsupportedForVoice"
          data-testid="ai-route-voice-provider-hint"
          class="text-[11px] text-amber-600 dark:text-amber-400"
        >
          当前所选渠道不支持原生音频或 DeepSeek ASR，添加到「语音转写」后在运行时会被自动跳过。
        </div>
        <div
          v-if="newModelTestFeedback"
          data-testid="ai-route-new-test-result"
          class="text-[11px] font-mono break-all"
          :class="newModelTestFeedback.ok ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-500'"
        >
          {{ newModelTestFeedback.text }}
        </div>
      </div>
    </div>
  </div>
</template>
