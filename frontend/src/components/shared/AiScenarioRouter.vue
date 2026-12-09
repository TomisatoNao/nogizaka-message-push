<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Activity, ArrowDown, ArrowUp, Copy, GitBranch, Plus, RefreshCw, Trash2 } from "lucide-vue-next";
import {
  useAdminStore,
  type AiDiscoveredModel,
  type AiProviderConfig,
  type AiRouteEntry,
  type AiScenarioKey,
  type AiThinkingMode,
} from "@/core/stores/admin";

const store = useAdminStore();

const SCENARIO_TABS: Array<{ key: AiScenarioKey; label: string; hint: string }> = [
  { key: "message", label: "消息翻译", hint: "成员消息实时翻译与多语种处理" },
  { key: "blog", label: "博客翻译", hint: "长文官方博客分段翻译与语境还原" },
  { key: "chat", label: "QQ 群聊", hint: "NapCat 群聊 @ 问答与上下文对话" },
  { key: "tagging", label: "图片打标", hint: "需要具备视觉识图 (Vision) 能力的模型" },
  { key: "voice", label: "语音转写", hint: "需要具备原生音频理解能力的模型（如 Gemini）" },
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
const testingRouteKey = ref<string>("");
const routeTestResults = ref<Record<string, { ok: boolean; label: string; detail: string }>>({});
const testingNewModel = ref(false);
const newModelTestFeedback = ref<{ ok: boolean; text: string } | null>(null);

function routeKeyFor(providerId: string, model: string): string {
  return `${providerId}::${model}`;
}

function summarizeProbeResult(res: { ok: boolean; latency_ms?: number; message?: string; error_code?: string }): {
  ok: boolean;
  label: string;
  detail: string;
} {
  const ms = res.latency_ms ? `${res.latency_ms}ms` : "";
  if (res.ok) {
    return {
      ok: true,
      label: ms ? `✓ ${ms}` : "✓ 可用",
      detail: res.message || `可用 (${ms || "ok"})`,
    };
  }
  const msg = String(res.message || "");
  const code = String(res.error_code || "");
  if (/limit\s*:\s*0/i.test(msg)) {
    return { ok: false, label: "✗ 零配额", detail: msg };
  }
  if (code === "http_429" || /\b429\b/.test(msg)) {
    return { ok: false, label: "✗ 429 限流", detail: msg };
  }
  if (code === "http_404" || /\b404\b/.test(msg)) {
    return { ok: false, label: "✗ 404 不可用", detail: msg };
  }
  if (code === "http_401" || code === "http_403") {
    return { ok: false, label: "✗ 无权限", detail: msg };
  }
  return { ok: false, label: "✗ 失败", detail: msg || code || "探测失败" };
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
    if (!list.some((p) => p.id === selectedProviderId.value)) {
      selectedProviderId.value = list[0].id;
    }
  },
  { immediate: true },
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
  if (!pid || !model) return;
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
  const target = ensureRouteList(activeScenario.value);
  target.splice(
    0,
    target.length,
    ...msgList.map((entry) => ({
      provider_id: entry.provider_id,
      model: entry.model,
      thinking: entry.thinking || "auto",
      enabled: entry.enabled !== false,
    })),
  );
  store.showToast(`已从「消息翻译」同步 ${msgList.length} 个模型到「${activeTabMeta.value.label}」（请点击底部保存生效）`);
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
    <div class="flex flex-wrap gap-1.5">
      <button
        v-for="tab in SCENARIO_TABS"
        :key="tab.key"
        type="button"
        :data-testid="`ai-scenario-tab-${tab.key}`"
        class="px-2.5 py-1 border text-[11px] transition inline-flex items-center gap-1"
        style="border-radius: var(--skin-radius-sm);"
        :class="
          activeScenario === tab.key
            ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium'
            : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]'
        "
        @click="activeScenario = tab.key"
      >
        <span>{{ tab.label }}</span>
        <span class="font-mono text-[10px] opacity-80">({{ scenarioCount(tab.key) }})</span>
      </button>
    </div>

    <div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)]">
      <span>{{ activeTabMeta.hint }}</span>
      <button
        v-if="activeScenario !== 'message' && scenarioCount('message') > 0"
        type="button"
        data-testid="ai-route-sync-from-message"
        class="inline-flex items-center gap-1 px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-fg)] hover:opacity-85 transition shrink-0"
        style="border-radius: var(--skin-radius-sm);"
        @click="syncFromMessageScenario"
      >
        <Copy class="w-3 h-3" />
        <span>同步「消息翻译」全部模型 ({{ scenarioCount("message") }})</span>
      </button>
    </div>

    <!-- Ordered Route Entries (scrollable when list is long) -->
    <div class="space-y-1.5 max-h-[380px] overflow-y-auto pr-1">
      <div
        v-for="(entry, idx) in currentEntries"
        :key="`${entry.provider_id}-${entry.model}-${idx}`"
        class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap sm:flex-nowrap items-center justify-between gap-2"
        :class="{ 'opacity-60': entry.enabled === false }"
        style="border-radius: var(--skin-radius-sm);"
      >
        <div class="flex items-center gap-2 min-w-0 flex-1">
          <span class="font-mono text-[11px] text-[var(--skin-muted)] w-5 text-right shrink-0">{{ idx + 1 }}.</span>
          <span
            class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)] shrink-0"
            style="border-radius: var(--skin-radius-sm);"
          >
            {{ providerDisplayName(entry.provider_id) }}
          </span>
          <span class="font-mono font-semibold truncate">{{ entry.model }}</span>
          <span
            v-if="routeTestResults[routeKeyFor(entry.provider_id, entry.model)]"
            :title="routeTestResults[routeKeyFor(entry.provider_id, entry.model)].detail"
            class="px-1.5 py-0.5 text-[10px] font-mono shrink-0"
            :class="
              routeTestResults[routeKeyFor(entry.provider_id, entry.model)].ok
                ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400'
                : 'bg-rose-500/15 text-rose-500'
            "
            style="border-radius: var(--skin-radius-sm);"
          >
            {{ routeTestResults[routeKeyFor(entry.provider_id, entry.model)].label }}
          </span>
        </div>

        <div class="flex flex-wrap items-center gap-1.5 shrink-0">
          <button
            type="button"
            :data-testid="`ai-route-test-${idx}`"
            class="inline-flex items-center gap-0.5 px-1.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[10px] disabled:opacity-40"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="testingRouteKey === routeKeyFor(entry.provider_id, entry.model)"
            title="仅对该模型发一次轻量测活，确认当前 Key 是否有配额"
            @click="testSingleRoute(entry)"
          >
            <Activity class="w-3 h-3" :class="{ 'animate-pulse': testingRouteKey === routeKeyFor(entry.provider_id, entry.model) }" />
            <span>{{ testingRouteKey === routeKeyFor(entry.provider_id, entry.model) ? "测活中" : "测活" }}</span>
          </button>
          <select
            :data-testid="`ai-route-thinking-${idx}`"
            :value="entry.thinking || 'auto'"
            aria-label="思考档位"
            class="px-1.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[11px]"
            style="border-radius: var(--skin-radius-sm);"
            @change="setThinking(idx, ($event.target as HTMLSelectElement).value)"
          >
            <option v-for="opt in THINKING_OPTIONS" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </select>

          <label class="inline-flex items-center gap-1 cursor-pointer text-[11px]">
            <input
              :data-testid="`ai-route-enabled-${idx}`"
              type="checkbox"
              :checked="entry.enabled !== false"
              class="accent-[var(--skin-accent)]"
              @change="setEnabled(idx, ($event.target as HTMLInputElement).checked)"
            />
            <span>启用</span>
          </label>

          <button
            type="button"
            :data-testid="`ai-route-move-up-${idx}`"
            class="p-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] disabled:opacity-40"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="idx === 0"
            title="上移"
            @click="moveEntry(idx, -1)"
          >
            <ArrowUp class="w-3 h-3" />
          </button>
          <button
            type="button"
            :data-testid="`ai-route-move-down-${idx}`"
            class="p-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] disabled:opacity-40"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="idx === currentEntries.length - 1"
            title="下移"
            @click="moveEntry(idx, 1)"
          >
            <ArrowDown class="w-3 h-3" />
          </button>
          <button
            type="button"
            :data-testid="`ai-route-delete-${idx}`"
            class="p-1 border border-rose-500/30 text-rose-500"
            style="border-radius: var(--skin-radius-sm);"
            title="移除"
            @click="removeEntry(idx)"
          >
            <Trash2 class="w-3 h-3" />
          </button>
        </div>
      </div>

      <div
        v-if="!currentEntries.length"
        class="py-4 px-3 border border-dashed border-[var(--skin-border)] text-center text-[var(--skin-muted)]"
        style="border-radius: var(--skin-radius-sm);"
      >
        当前场景尚未配置显式接力模型（将回退至消息路由或兼容默认顺序）
      </div>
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
              {{ p.name || p.id }} ({{ p.id }})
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

        <div class="flex flex-wrap gap-1.5">
          <input
            v-model="customModelInput"
            data-testid="ai-route-model-input"
            type="text"
            placeholder="或直接输入模型 ID，如 gpt-5-mini / deepseek-chat / gemini-2.5-flash"
            class="flex-1 min-w-[160px] px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @keyup.enter="addRouteEntry"
          />
          <select
            v-model="newThinking"
            aria-label="新增模型思考档位"
            class="px-2 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[11px]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option v-for="opt in THINKING_OPTIONS" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </select>
          <button
            type="button"
            data-testid="ai-route-new-test-btn"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] shrink-0 disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            title="先测一次该模型在当前渠道下是否有可用配额"
            :disabled="testingNewModel || !selectedProviderId || !(customModelInput.trim() || selectedDiscoveredModel.trim())"
            @click="testCandidateBeforeAdd"
          >
            <Activity class="w-3.5 h-3.5" :class="{ 'animate-pulse': testingNewModel }" />
            <span>{{ testingNewModel ? "测活中..." : "先测活" }}</span>
          </button>
          <button
            type="button"
            data-testid="ai-route-add-btn"
            class="inline-flex items-center gap-1 px-3 py-1.5 text-white font-medium shrink-0 disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="!selectedProviderId || !(customModelInput.trim() || selectedDiscoveredModel.trim())"
            @click="addRouteEntry"
          >
            <Plus class="w-3.5 h-3.5" />
            <span>添加</span>
          </button>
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
