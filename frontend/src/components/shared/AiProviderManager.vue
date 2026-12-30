<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import {
  Activity,
  ChevronDown,
  ChevronRight,
  Cpu,
  Edit3,
  Plus,
  RefreshCw,
  Server,
  Trash2,
  X,
} from "lucide-vue-next";
import {
  useAdminStore,
  type AiDiscoveredModel,
  type AiPresetInfo,
  type AiProviderConfig,
  type AiProviderTestResult,
  type AiRouteEntry,
} from "@/core/stores/admin";

const store = useAdminStore();

const FALLBACK_PRESETS: AiPresetInfo[] = [
  { id: "openai", name: "OpenAI", default_protocol: "openai_responses", default_base_url: "https://api.openai.com", default_models_path: "/v1/models" },
  { id: "claude", name: "Claude (Anthropic)", default_protocol: "anthropic_messages", default_base_url: "https://api.anthropic.com", default_models_path: "/v1/models" },
  { id: "gemini", name: "Google Gemini", default_protocol: "gemini", default_base_url: "https://generativelanguage.googleapis.com", default_models_path: "/v1beta/models?pageSize=1000" },
  { id: "deepseek", name: "DeepSeek", default_protocol: "anthropic_messages", default_base_url: "https://api.deepseek.com", default_models_path: "/models" },
  { id: "glm", name: "智谱 GLM", default_protocol: "anthropic_messages", default_base_url: "https://open.bigmodel.cn", default_models_path: "/api/paas/v4/models" },
  { id: "qwen", name: "通义千问 Qwen", default_protocol: "anthropic_messages", default_base_url: "https://dashscope.aliyuncs.com", default_models_path: "/compatible-mode/v1/models" },
  { id: "kimi", name: "Kimi (Moonshot)", default_protocol: "anthropic_messages", default_base_url: "https://api.moonshot.cn", default_models_path: "/v1/models" },
  { id: "grok", name: "xAI Grok", default_protocol: "openai_responses", default_base_url: "https://api.x.ai", default_models_path: "/v1/models" },
  { id: "minimax", name: "MiniMax", default_protocol: "anthropic_messages", default_base_url: "https://api.minimaxi.com", default_models_path: "/v1/models" },
  { id: "mimo", name: "小米 MiMo", default_protocol: "anthropic_messages", default_base_url: "https://api.xiaomimimo.com", default_models_path: "/v1/models" },
  { id: "hunyuan", name: "腾讯混元", default_protocol: "anthropic_messages", default_base_url: "https://tokenhub.tencentmaas.com", default_models_path: "/v1/models" },
  { id: "custom", name: "自定义兼容渠道 (CPA / OneAPI / Ollama)", default_protocol: "openai_chat", default_base_url: "", default_models_path: "/v1/models" },
];

const PROTOCOL_OPTIONS = [
  { value: "openai_responses", label: "OpenAI Responses" },
  { value: "openai_chat", label: "OpenAI Chat" },
  { value: "anthropic_messages", label: "Anthropic Messages" },
  { value: "gemini", label: "Google Gemini" },
];

const PROXY_OPTIONS = [
  { value: "auto", label: "自动（内网直连 / 外网走代理）" },
  { value: "true", label: "强制走全局代理" },
  { value: "false", label: "强制直连（不走代理）" },
];

const PROVIDER_ID_RE = /^[a-z0-9][a-z0-9_-]{0,47}$/;

onMounted(() => {
  void store.fetchAiPresets();
});

const allPresets = computed<AiPresetInfo[]>(() =>
  store.aiPresets.length > 0 ? store.aiPresets : FALLBACK_PRESETS,
);

const officialPresets = computed<AiPresetInfo[]>(() =>
  allPresets.value.filter((p) => p.id !== "custom"),
);

const customPreset = computed<AiPresetInfo>(
  () =>
    allPresets.value.find((p) => p.id === "custom") ?? {
      id: "custom",
      name: "自定义兼容渠道 (CPA / OneAPI / Ollama)",
      default_protocol: "openai_chat",
      default_base_url: "",
      default_models_path: "/v1/models",
    },
);

const providers = computed<AiProviderConfig[]>(() => {
  const raw = store.config?.ai_providers;
  return Array.isArray(raw) ? (raw as AiProviderConfig[]) : [];
});

interface ProviderEnvEntry {
  env_key?: string;
  auth_mode?: string;
  configured?: boolean;
  cooling_remaining?: number;
}

const aiProvidersEnvMap = computed<Record<string, ProviderEnvEntry>>(() => {
  const map = store.envStatus?.ai_providers;
  return map && typeof map === "object" && !Array.isArray(map)
    ? (map as Record<string, ProviderEnvEntry>)
    : {};
});

function getProviderEnv(p: AiProviderConfig): ProviderEnvEntry {
  return aiProvidersEnvMap.value[p.id] ?? {};
}

function isKeyless(p: AiProviderConfig): boolean {
  const env = getProviderEnv(p);
  return (p.auth_mode || env.auth_mode) === "none";
}

function isConfigured(p: AiProviderConfig): boolean {
  if (isKeyless(p)) return true;
  const env = getProviderEnv(p);
  if (typeof env.configured === "boolean") return env.configured;
  if (p.api_key_env && typeof store.envStatus?.[p.api_key_env] === "boolean") {
    return Boolean(store.envStatus[p.api_key_env]);
  }
  return false;
}

function coolingRemaining(p: AiProviderConfig): number {
  return Number(getProviderEnv(p).cooling_remaining ?? 0);
}

function toggleProviderEnabled(p: AiProviderConfig) {
  if (!store.config || !Array.isArray(store.config.ai_providers)) return;
  const list = store.config.ai_providers as AiProviderConfig[];
  const target = list.find((item) => item.id === p.id);
  if (!target) return;
  const nextEnabled = target.enabled === false;
  target.enabled = nextEnabled;
  store.showToast(
    nextEnabled
      ? `已开启渠道「${target.name || target.id}」（其下已启用模型将同步恢复，点击底部保存生效）`
      : `已关闭渠道「${target.name || target.id}」（其下所有场景模型将同步停用，点击底部保存生效）`,
  );
}

function protocolLabel(protocol: string): string {
  return PROTOCOL_OPTIONS.find((o) => o.value === protocol)?.label ?? protocol;
}

function defaultEnvKeyForId(id: string): string {
  const slug = id
    .trim()
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return slug ? `AI_PROVIDER_${slug}_API_KEY` : "";
}

function makeUniqueProviderId(base: string): string {
  const clean = base.toLowerCase().replace(/[^a-z0-9_-]/g, "") || "provider";
  const existing = new Set(providers.value.map((p) => p.id));
  if (!existing.has(clean)) return clean;
  let n = 2;
  while (existing.has(`${clean}_${n}`)) n += 1;
  return `${clean}_${n}`;
}

// Legacy mode detection
const isLegacyMode = computed(() => providers.value.length === 0);

const detectedLegacyKeys = computed(() => {
  const keys = ["GEMINI_PRIMARY_API_KEY", "GEMINI_API_KEY", "ZHIPU_API_KEY"] as const;
  return keys.filter((k) => Boolean(store.envStatus?.[k]));
});

function extractLegacyModelNames(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  const out: string[] = [];
  for (const item of raw) {
    if (typeof item === "string" && item.trim()) {
      out.push(item.trim());
    } else if (item && typeof item === "object") {
      const obj = item as Record<string, unknown>;
      const name = String(obj.name || obj.model || obj.id || "").trim();
      if (name) out.push(name);
    }
  }
  return out;
}

function migrateLegacyToMultiProvider() {
  if (!store.config) return;
  const newProviders: AiProviderConfig[] = [];
  const hasPrimary = Boolean(store.envStatus?.GEMINI_PRIMARY_API_KEY);
  const hasGemini = Boolean(store.envStatus?.GEMINI_API_KEY);
  const hasZhipu = Boolean(store.envStatus?.ZHIPU_API_KEY);

  if (hasPrimary) {
    newProviders.push({
      id: "gemini_primary",
      name: "Google Gemini (主用)",
      preset: "gemini",
      protocol: "gemini",
      base_url: "https://generativelanguage.googleapis.com",
      auth_mode: "api_key",
      api_key_env: "GEMINI_PRIMARY_API_KEY",
      enabled: true,
      use_proxy: "auto",
    });
  }
  if (hasGemini || (!hasPrimary && !hasZhipu)) {
    newProviders.push({
      id: "gemini_default",
      name: "Google Gemini",
      preset: "gemini",
      protocol: "gemini",
      base_url: "https://generativelanguage.googleapis.com",
      auth_mode: "api_key",
      api_key_env: "GEMINI_API_KEY",
      enabled: true,
      use_proxy: "auto",
    });
  }
  if (hasZhipu) {
    newProviders.push({
      id: "zhipu_glm",
      name: "智谱 GLM",
      preset: "glm",
      protocol: "openai_chat",
      base_url: "https://open.bigmodel.cn/api/paas/v4",
      auth_mode: "api_key",
      api_key_env: "ZHIPU_API_KEY",
      enabled: true,
      use_proxy: "auto",
    });
  }

  const primaryMsgModels = extractLegacyModelNames(store.config.gemini_primary_models);
  const defaultMsgModels = extractLegacyModelNames(store.config.gemini_models);
  const primaryBlogModels = extractLegacyModelNames(store.config.gemini_primary_blog_models);
  const defaultBlogModels = extractLegacyModelNames(store.config.gemini_blog_models);
  const tagModels = extractLegacyModelNames(store.config.gemini_tag_models);

  const pushUnique = (list: AiRouteEntry[], pid: string, model: string) => {
    if (!model) return;
    if (!list.some((x) => x.provider_id === pid && x.model === model)) {
      list.push({ provider_id: pid, model, thinking: "auto", enabled: true });
    }
  };

  const mapLegacyModelToRoute = (list: AiRouteEntry[], model: string, preferDefaultGemini: boolean) => {
    const isGlm = model.toLowerCase().startsWith("glm");
    if (isGlm) {
      if (hasZhipu) {
        pushUnique(list, "zhipu_glm", model);
      }
      return;
    }
    if (preferDefaultGemini && newProviders.some((p) => p.id === "gemini_default")) {
      pushUnique(list, "gemini_default", model);
    } else if (hasPrimary) {
      pushUnique(list, "gemini_primary", model);
    }
  };

  const messageRoutes: AiRouteEntry[] = [];
  if (hasPrimary) {
    for (const m of primaryMsgModels.length ? primaryMsgModels : ["gemini-2.5-flash"]) {
      pushUnique(messageRoutes, "gemini_primary", m);
    }
  }
  for (const m of defaultMsgModels.length ? defaultMsgModels : ["gemini-2.5-flash", "gemini-2.5-flash-lite"]) {
    mapLegacyModelToRoute(messageRoutes, m, true);
  }
  if (hasZhipu && !messageRoutes.some((r) => r.provider_id === "zhipu_glm")) {
    pushUnique(messageRoutes, "zhipu_glm", "glm-4-flash");
  }

  const blogRoutes: AiRouteEntry[] = [];
  if (hasPrimary) {
    const src = primaryBlogModels.length ? primaryBlogModels : primaryMsgModels;
    for (const m of src.length ? src : ["gemini-2.5-flash"]) {
      pushUnique(blogRoutes, "gemini_primary", m);
    }
  }
  const blogSrc = defaultBlogModels.length ? defaultBlogModels : defaultMsgModels;
  for (const m of blogSrc.length ? blogSrc : ["gemini-2.5-flash"]) {
    mapLegacyModelToRoute(blogRoutes, m, true);
  }

  const tagRoutes: AiRouteEntry[] = [];
  const firstGeminiId = hasPrimary ? "gemini_primary" : newProviders.find((p) => p.preset === "gemini")?.id;
  if (firstGeminiId) {
    for (const m of tagModels.length ? tagModels : ["gemini-2.5-flash"]) {
      pushUnique(tagRoutes, firstGeminiId, m);
    }
  }

  const voiceRoutes: AiRouteEntry[] = [];
  if (firstGeminiId) {
    pushUnique(voiceRoutes, firstGeminiId, "gemini-2.5-flash");
  }

  const chatRoutes: AiRouteEntry[] = messageRoutes.map((r) => ({ ...r }));

  store.config.ai_providers = newProviders;
  store.config.ai_routes = {
    message: messageRoutes,
    blog: blogRoutes,
    chat: chatRoutes,
    tagging: tagRoutes,
    voice: voiceRoutes,
  };
  store.showToast("已转为新版多渠道配置（点击底部保存按钮生效）");
}

// Per-card async operation states
const cardBusyModels = ref<Record<string, boolean>>({});
const cardBusyTest = ref<Record<string, boolean>>({});
const cardFeedback = ref<Record<string, { ok: boolean; text: string }>>({});

async function handleCardFetchModels(p: AiProviderConfig) {
  cardBusyModels.value[p.id] = true;
  cardFeedback.value[p.id] = { ok: true, text: "正在拉取可用模型..." };
  try {
    const res = await store.fetchAiProviderModels({ provider_id: p.id }, p.id);
    if (res.ok) {
      cardFeedback.value[p.id] = {
        ok: true,
        text: `拉取成功：发现 ${res.models.length} 个对话模型（原始 ${res.total_raw} 个）`,
      };
    } else {
      cardFeedback.value[p.id] = {
        ok: false,
        text: res.error || "拉取模型失败",
      };
    }
  } finally {
    cardBusyModels.value[p.id] = false;
  }
}

async function handleCardTest(p: AiProviderConfig) {
  cardBusyTest.value[p.id] = true;
  cardFeedback.value[p.id] = { ok: true, text: "连通性探测中..." };
  try {
    const res = await store.testAiProvider({ provider_id: p.id });
    cardFeedback.value[p.id] = {
      ok: res.ok,
      text: res.ok
        ? `✓ 连通正常 (${res.latency_ms}ms${res.model ? ` · ${res.model}` : ""})`
        : `✗ ${res.message || "连通性测试失败"}${res.latency_ms ? ` (${res.latency_ms}ms)` : ""}`,
    };
  } finally {
    cardBusyTest.value[p.id] = false;
  }
}

// Create / Edit Modal
const modalOpen = ref(false);
const modalMode = ref<"create" | "edit">("create");
const editingOriginalId = ref<string | null>(null);
const advancedOpen = ref(false);
const idManuallyEdited = ref(false);
const envKeyManuallyEdited = ref(false);
const modalError = ref<string>("");
const modalSaving = ref(false);
const modalModelsBusy = ref(false);
const modalTestBusy = ref(false);
const modalModelsPreview = ref<AiDiscoveredModel[]>([]);
const modalTestResult = ref<AiProviderTestResult | null>(null);
const modalModelsFeedback = ref<string>("");

interface HeaderRow {
  key: string;
  value: string;
}

const form = reactive({
  id: "",
  name: "",
  preset: "openai",
  protocol: "openai_responses",
  base_url: "https://api.openai.com",
  models_endpoint: "/v1/models",
  chat_path: "",
  auth_mode: "api_key" as "api_key" | "none",
  api_key_env: "AI_PROVIDER_OPENAI_API_KEY",
  api_key_input: "",
  enabled: true,
  use_proxy: "auto" as "auto" | "true" | "false",
  extra_headers: [] as HeaderRow[],
  test_model: "",
});

function selectPreset(preset: AiPresetInfo) {
  form.preset = preset.id;
  form.protocol = preset.default_protocol || "openai_chat";
  form.base_url = preset.default_base_url || "";
  form.models_endpoint = preset.default_models_path || "";
  if (preset.id !== "custom") {
    form.auth_mode = "api_key";
  }
  if (modalMode.value === "create") {
    form.chat_path = "";
    if (!idManuallyEdited.value) {
      form.id = makeUniqueProviderId(preset.id === "custom" ? "custom_gateway" : preset.id);
    }
    form.name = preset.id === "custom" ? "自定义渠道" : preset.name;
    if (!envKeyManuallyEdited.value) {
      form.api_key_env = defaultEnvKeyForId(form.id);
    }
  }
  if (preset.id === "custom") {
    advancedOpen.value = true;
  }
  modalError.value = "";
  modalTestResult.value = null;
  modalModelsFeedback.value = "";
}

function handleIdInput(val: string) {
  idManuallyEdited.value = true;
  form.id = val;
  if (!envKeyManuallyEdited.value && modalMode.value === "create") {
    form.api_key_env = defaultEnvKeyForId(val);
  }
}

function setKeyless(checked: boolean) {
  form.auth_mode = checked ? "none" : "api_key";
  if (checked) {
    form.api_key_input = "";
  } else if (!form.api_key_env) {
    form.api_key_env = defaultEnvKeyForId(form.id);
  }
}

function openCreateModal() {
  void store.fetchAiPresets();
  modalMode.value = "create";
  editingOriginalId.value = null;
  idManuallyEdited.value = false;
  envKeyManuallyEdited.value = false;
  advancedOpen.value = false;
  modalError.value = "";
  modalModelsPreview.value = [];
  modalTestResult.value = null;
  modalModelsFeedback.value = "";
  form.api_key_input = "";
  form.chat_path = "";
  form.enabled = true;
  form.use_proxy = "auto";
  form.extra_headers = [];
  form.test_model = "";
  const firstPreset = officialPresets.value[0] ?? FALLBACK_PRESETS[0];
  selectPreset(firstPreset);
  modalOpen.value = true;
}

function openEditModal(p: AiProviderConfig) {
  void store.fetchAiPresets();
  modalMode.value = "edit";
  editingOriginalId.value = p.id;
  idManuallyEdited.value = true;
  envKeyManuallyEdited.value = true;
  advancedOpen.value = p.preset === "custom" || Boolean(p.models_endpoint || (p.extra_headers && Object.keys(p.extra_headers).length));
  modalError.value = "";
  modalModelsPreview.value = store.aiDiscoveredModels[p.id] ?? [];
  modalTestResult.value = null;
  modalModelsFeedback.value = "";

  form.id = p.id;
  form.name = p.name || p.id;
  form.preset = p.preset || "custom";
  form.protocol = p.protocol || "openai_chat";
  form.base_url = p.base_url || "";
  form.models_endpoint = p.models_endpoint || "";
  form.chat_path = p.chat_path || "";
  form.auth_mode = p.auth_mode === "none" ? "none" : "api_key";
  form.api_key_env = p.api_key_env || defaultEnvKeyForId(p.id);
  form.api_key_input = "";
  form.enabled = p.enabled !== false;
  form.use_proxy = (p.use_proxy as "auto" | "true" | "false") || "auto";
  form.extra_headers = p.extra_headers
    ? Object.entries(p.extra_headers).map(([key, value]) => ({ key, value }))
    : [];
  form.test_model = "";
  modalOpen.value = true;
}

function closeModal() {
  modalOpen.value = false;
  form.api_key_input = "";
}

function addHeaderRow() {
  form.extra_headers.push({ key: "", value: "" });
}

function removeHeaderRow(idx: number) {
  form.extra_headers.splice(idx, 1);
}

function collectExtraHeaders(): Record<string, string> {
  const out: Record<string, string> = {};
  for (const row of form.extra_headers) {
    const k = row.key.trim();
    if (k) out[k] = row.value.trim();
  }
  return out;
}

function buildProbePayload(): Record<string, unknown> {
  const payload: Record<string, unknown> = {
    preset: form.preset,
    protocol: form.protocol,
    base_url: form.base_url.trim(),
    models_endpoint: form.models_endpoint.trim(),
    auth_mode: form.preset === "custom" ? form.auth_mode : "api_key",
    use_proxy: form.use_proxy,
    extra_headers: collectExtraHeaders(),
  };
  if (form.chat_path.trim()) {
    payload.chat_path = form.chat_path.trim();
  }
  if (modalMode.value === "edit" && editingOriginalId.value) {
    payload.provider_id = editingOriginalId.value;
  } else if (form.id.trim()) {
    payload.provider_id = form.id.trim();
  }
  if (payload.auth_mode === "api_key" && form.api_key_input.trim()) {
    payload.api_key = form.api_key_input.trim();
  }
  if (form.test_model.trim()) {
    payload.model = form.test_model.trim();
  }
  return payload;
}

async function handleModalFetchModels() {
  modalModelsBusy.value = true;
  modalModelsFeedback.value = "正在拉取模型列表...";
  try {
    const cacheKey = form.id.trim() || undefined;
    const res = await store.fetchAiProviderModels(buildProbePayload(), cacheKey);
    if (res.ok) {
      modalModelsPreview.value = res.models;
      modalModelsFeedback.value = `发现 ${res.models.length} 个可用模型（原始 ${res.total_raw} 个）`;
    } else {
      modalModelsFeedback.value = `拉取失败：${res.error || "未知错误"}`;
    }
  } finally {
    modalModelsBusy.value = false;
  }
}

async function handleModalTestConnection() {
  modalTestBusy.value = true;
  modalTestResult.value = null;
  try {
    modalTestResult.value = await store.testAiProvider(buildProbePayload());
  } finally {
    modalTestBusy.value = false;
  }
}

async function handleSaveProvider() {
  if (!store.config) return;
  modalError.value = "";

  const pid = form.id.trim();
  if (!PROVIDER_ID_RE.test(pid)) {
    modalError.value = "渠道 ID 无效（仅允许小写字母/数字开头，含 a-z/0-9/_/-，最长 48 位）";
    return;
  }
  if (modalMode.value === "create" && providers.value.some((p) => p.id === pid)) {
    modalError.value = `渠道 ID "${pid}" 已存在，请更换其他标识`;
    return;
  }
  const baseUrl = form.base_url.trim();
  if (!baseUrl || !/^https?:\/\//i.test(baseUrl)) {
    modalError.value = "请填写有效的 http:// 或 https:// 接口基地址 (base_url)";
    return;
  }

  const effectiveAuthMode: "api_key" | "none" =
    form.preset === "custom" && form.auth_mode === "none" ? "none" : "api_key";
  const effectiveEnvKey =
    effectiveAuthMode === "none" ? "" : (form.api_key_env.trim() || defaultEnvKeyForId(pid));

  if (effectiveAuthMode === "api_key" && !effectiveEnvKey) {
    modalError.value = "API Key 环境变量名不能为空";
    return;
  }

  const extraHeaders = collectExtraHeaders();
  const nextProvider: AiProviderConfig = {
    id: pid,
    name: form.name.trim() || pid,
    preset: form.preset,
    protocol: form.protocol,
    base_url: baseUrl,
    auth_mode: effectiveAuthMode,
    api_key_env: effectiveEnvKey,
    enabled: form.enabled,
    use_proxy: form.use_proxy,
  };
  if (form.models_endpoint.trim()) {
    nextProvider.models_endpoint = form.models_endpoint.trim();
  }
  if (form.chat_path.trim()) {
    nextProvider.chat_path = form.chat_path.trim();
  }
  if (Object.keys(extraHeaders).length > 0) {
    nextProvider.extra_headers = extraHeaders;
  }

  // Backup previous providers array in case atomic commit fails
  const prevProvidersSnapshot = JSON.stringify(store.config.ai_providers ?? []);
  if (!Array.isArray(store.config.ai_providers)) {
    store.config.ai_providers = [];
  }
  const list = store.config.ai_providers as AiProviderConfig[];

  if (modalMode.value === "edit" && editingOriginalId.value) {
    const idx = list.findIndex((p) => p.id === editingOriginalId.value);
    if (idx >= 0) {
      list[idx] = nextProvider;
    } else {
      list.push(nextProvider);
    }
  } else {
    list.push(nextProvider);
  }

  const secretsToCommit: Record<string, string> = {};
  if (effectiveAuthMode === "api_key" && form.api_key_input.trim()) {
    secretsToCommit[effectiveEnvKey] = form.api_key_input.trim();
  }

  modalSaving.value = true;
  try {
    const ok = await store.commitConfigWithSecrets(secretsToCommit);
    if (!ok) {
      store.config.ai_providers = JSON.parse(prevProvidersSnapshot);
      modalError.value = store.saveFeedback?.text || "提交失败，请检查配置与网络";
      return;
    }
    if (modalModelsPreview.value.length > 0) {
      store.aiDiscoveredModels = {
        ...store.aiDiscoveredModels,
        [pid]: modalModelsPreview.value,
      };
    }
    closeModal();
  } finally {
    modalSaving.value = false;
  }
}

// Delete Confirmation Modal
const deletingProvider = ref<AiProviderConfig | null>(null);
const deleteRemoveEnv = ref(false);
const deleteBusy = ref(false);
const deleteError = ref("");

function openDeleteModal(p: AiProviderConfig) {
  deletingProvider.value = p;
  deleteRemoveEnv.value = false;
  deleteError.value = "";
}

function closeDeleteModal() {
  deletingProvider.value = null;
  deleteRemoveEnv.value = false;
  deleteError.value = "";
}

const canRemoveEnvOnDelete = computed(() => {
  const envKey = deletingProvider.value?.api_key_env || "";
  return envKey.startsWith("AI_PROVIDER_");
});

async function confirmDeleteProvider() {
  const target = deletingProvider.value;
  if (!target || !store.config) return;
  deleteError.value = "";
  deleteBusy.value = true;
  try {
    if (deleteRemoveEnv.value && canRemoveEnvOnDelete.value && target.api_key_env) {
      const ok = await store.removeSecretKeys([target.api_key_env]);
      if (!ok) {
        deleteError.value = store.saveFeedback?.text || "删除密钥失败，请重试";
        return;
      }
    }

    if (Array.isArray(store.config.ai_providers)) {
      store.config.ai_providers = (store.config.ai_providers as AiProviderConfig[]).filter(
        (p) => p.id !== target.id,
      );
    }
    // Also clean orphaned route references to prevent validation error on save
    if (store.config.ai_routes && typeof store.config.ai_routes === "object") {
      const routes = store.config.ai_routes as Record<string, unknown>;
      for (const key of Object.keys(routes)) {
        if (Array.isArray(routes[key])) {
          routes[key] = (routes[key] as AiRouteEntry[]).filter((r) => r.provider_id !== target.id);
        }
      }
    }

    store.showToast(`已移除渠道 ${target.name || target.id}（请点击底部保存以持久化 config.json）`);
    closeDeleteModal();
  } finally {
    deleteBusy.value = false;
  }
}
</script>

<template>
  <div class="space-y-3 text-xs">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex items-center gap-1.5 font-semibold text-sm">
        <Server class="w-4 h-4 shrink-0" />
        <span>AI 渠道仓库</span>
        <span class="text-[11px] font-normal text-[var(--skin-muted)]">({{ providers.length }})</span>
      </div>
      <button
        type="button"
        data-testid="ai-add-provider-btn"
        class="inline-flex items-center gap-1 px-2.5 py-1 text-white font-medium shrink-0"
        style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
        @click="openCreateModal"
      >
        <Plus class="w-3.5 h-3.5" />
        <span>新增渠道</span>
      </button>
    </div>

    <!-- Legacy compatibility banner when ai_providers is empty -->
    <div
      v-if="isLegacyMode"
      class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2"
      style="border-radius: var(--skin-radius-sm);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="font-medium">当前处于旧版单模型兼容模式</div>
        <button
          type="button"
          data-testid="ai-migrate-legacy-btn"
          class="px-2.5 py-1 border border-[var(--skin-accent)] text-[var(--skin-accent)] font-medium hover:opacity-85 transition"
          style="border-radius: var(--skin-radius-sm);"
          @click="migrateLegacyToMultiProvider"
        >
          转为新版多渠道管理
        </button>
      </div>
      <p class="text-[11px] text-[var(--skin-muted)] leading-relaxed">
        未配置多 AI 渠道时，系统自动兼容运行旧版 Gemini / 智谱配置。
        <template v-if="detectedLegacyKeys.length">
          已检测到旧版密钥：
          <span
            v-for="k in detectedLegacyKeys"
            :key="k"
            class="inline-block mr-1.5 px-1.5 py-0.5 font-mono text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            {{ k }}
          </span>
        </template>
        <template v-else>
          暂未检测到旧版环境变量密钥，可直接点击右上角「+ 新增渠道」添加任意 AI 供应商。
        </template>
      </p>
    </div>

    <!-- Provider Cards -->
    <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-2.5">
      <div
        v-for="p in providers"
        :key="p.id"
        class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2 transition"
        :class="{ 'opacity-65': p.enabled === false }"
        style="border-radius: var(--skin-radius-sm);"
      >
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div class="min-w-0 flex-1 space-y-1">
            <div class="flex flex-wrap items-center gap-1.5">
              <span
                class="inline-block w-2 h-2 rounded-full shrink-0"
                :class="
                  p.enabled === false
                    ? 'bg-[var(--skin-muted)] opacity-50'
                    : coolingRemaining(p) > 0
                      ? 'bg-amber-500'
                      : isConfigured(p)
                        ? 'bg-emerald-500'
                        : 'bg-rose-500'
                "
              />
              <span class="font-semibold truncate" :class="{ 'line-through text-[var(--skin-muted)]': p.enabled === false }">{{ p.name || p.id }}</span>
              <span class="font-mono text-[10px] text-[var(--skin-muted)]">{{ p.id }}</span>
              <span
                class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
              >
                {{ protocolLabel(p.protocol) }}
              </span>
              <span
                v-if="isKeyless(p)"
                class="px-1.5 py-0.5 text-[10px] bg-sky-500/15 text-sky-600 dark:text-sky-400 font-medium"
                style="border-radius: var(--skin-radius-sm);"
              >
                免密钥
              </span>
              <span
                v-else-if="isConfigured(p)"
                class="px-1.5 py-0.5 text-[10px] bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 font-medium"
                style="border-radius: var(--skin-radius-sm);"
              >
                ✓ 已配置
              </span>
              <span
                v-else
                class="px-1.5 py-0.5 text-[10px] bg-rose-500/15 text-rose-600 dark:text-rose-400 font-medium"
                style="border-radius: var(--skin-radius-sm);"
              >
                ✗ 未配置
              </span>
              <span
                v-if="coolingRemaining(p) > 0"
                class="px-1.5 py-0.5 text-[10px] bg-amber-500/15 text-amber-600 dark:text-amber-400 font-mono"
                style="border-radius: var(--skin-radius-sm);"
              >
                冷却中 {{ coolingRemaining(p) }}s
              </span>
              <span
                v-if="p.enabled === false"
                class="px-1.5 py-0.5 text-[10px] bg-amber-500/15 text-amber-600 dark:text-amber-400 font-medium"
                style="border-radius: var(--skin-radius-sm);"
              >
                已停用 · 旗下模型暂停
              </span>
            </div>
            <div class="text-[11px] font-mono text-[var(--skin-muted)] break-all sm:truncate">
              {{ p.base_url }}
              <template v-if="store.aiDiscoveredModels[p.id]?.length">
                · 已缓存 {{ store.aiDiscoveredModels[p.id].length }} 个模型
              </template>
            </div>
          </div>

          <!-- Direct Enable/Disable Toggle Switch -->
          <button
            type="button"
            role="switch"
            :aria-checked="p.enabled !== false"
            :data-testid="`ai-provider-toggle-${p.id}`"
            class="inline-flex items-center gap-1.5 px-2 py-1 border text-[11px] transition shrink-0"
            style="border-radius: 9999px;"
            :class="
              p.enabled !== false
                ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
                : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'
            "
            :title="p.enabled !== false ? '点击关闭该渠道（其下所有模型将同步停用）' : '点击开启该渠道'"
            @click="toggleProviderEnabled(p)"
          >
            <span
              class="inline-flex items-center w-7 h-4 p-0.5 rounded-full transition-colors"
              :class="p.enabled !== false ? 'bg-emerald-500 justify-end' : 'bg-[var(--skin-border)] justify-start'"
            >
              <span class="w-3 h-3 rounded-full bg-white shadow-sm" />
            </span>
            <span>{{ p.enabled !== false ? "已开启" : "已关闭" }}</span>
          </button>
        </div>

        <div class="flex flex-wrap items-center gap-1.5 sm:gap-1">
            <button
              type="button"
              class="inline-flex items-center gap-1 min-h-[36px] sm:min-h-0 px-2.5 sm:px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[11px] disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="cardBusyModels[p.id]"
              @click="handleCardFetchModels(p)"
            >
              <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': cardBusyModels[p.id] }" />
              <span>拉取模型</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 min-h-[36px] sm:min-h-0 px-2.5 sm:px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[11px] disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="cardBusyTest[p.id]"
              @click="handleCardTest(p)"
            >
              <Activity class="w-3 h-3" />
              <span>测活</span>
            </button>
            <button
              type="button"
              :data-testid="`ai-provider-edit-${p.id}`"
              class="inline-flex items-center gap-1 min-h-[36px] sm:min-h-0 px-2.5 sm:px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[11px]"
              style="border-radius: var(--skin-radius-sm);"
              @click="openEditModal(p)"
            >
              <Edit3 class="w-3 h-3" />
              <span>编辑</span>
            </button>
            <button
              type="button"
              :data-testid="`ai-provider-delete-${p.id}`"
              class="inline-flex items-center gap-1 min-h-[36px] sm:min-h-0 px-2.5 sm:px-2 py-1 border border-rose-500/30 text-rose-500 text-[11px]"
              style="border-radius: var(--skin-radius-sm);"
              @click="openDeleteModal(p)"
            >
              <Trash2 class="w-3 h-3" />
              <span>删除</span>
            </button>
        </div>

        <div
          v-if="cardFeedback[p.id]"
          class="text-[11px] font-mono break-all"
          :class="cardFeedback[p.id].ok ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-500'"
        >
          {{ cardFeedback[p.id].text }}
        </div>
      </div>
    </div>

    <!-- Create / Edit Provider Modal -->
    <Teleport to="body">
      <div
        v-if="modalOpen"
        class="fixed inset-0 z-[60] bg-black/55 backdrop-blur-[2px] flex items-center justify-center p-4"
        role="dialog"
        aria-modal="true"
        :aria-label="modalMode === 'create' ? '新增 AI 渠道' : '编辑 AI 渠道'"
        @click.self="closeModal"
      >
        <div
          class="sk-admin-modal w-full max-w-2xl max-h-[90dvh] flex flex-col border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl text-xs overflow-hidden"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between border-b border-[var(--skin-border)] px-4 sm:px-5 py-3 shrink-0">
            <h3 class="text-base font-semibold flex items-center gap-1.5 min-w-0 truncate">
              <Cpu class="w-4 h-4 shrink-0" />
              <span class="truncate">{{ modalMode === "create" ? "新增 AI 渠道" : `编辑渠道：${form.name || form.id}` }}</span>
            </h3>
            <button type="button" class="p-2 sm:p-1 text-[var(--skin-muted)] shrink-0" aria-label="关闭弹窗" @click="closeModal">
              <X class="w-4 h-4" />
            </button>
          </div>

          <div class="overflow-y-auto flex-1 min-h-0 px-4 sm:px-5 py-4 space-y-4">

          <!-- Preset Quick-Pick Grid -->
          <div class="space-y-2">
            <div class="text-[11px] font-medium text-[var(--skin-muted)]">选择官方供应商预设或自定义兼容渠道</div>
            <div class="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
              <button
                v-for="preset in officialPresets"
                :key="preset.id"
                type="button"
                class="px-2.5 py-1.5 border text-left transition truncate"
                style="border-radius: var(--skin-radius-sm);"
                :class="
                  form.preset === preset.id
                    ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium'
                    : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'
                "
                @click="selectPreset(preset)"
              >
                {{ preset.name }}
              </button>
            </div>
            <button
              type="button"
              data-testid="ai-preset-custom"
              class="w-full px-3 py-2 border text-left transition"
              style="border-radius: var(--skin-radius-sm);"
              :class="
                form.preset === 'custom'
                  ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium'
                  : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'
              "
              @click="selectPreset(customPreset)"
            >
              自定义兼容渠道 (CPA / OneAPI / Ollama)
            </button>
          </div>

          <!-- Basic Fields -->
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">渠道标识 ID（仅小写字母/数字/_/-）</label>
              <input
                data-testid="ai-provider-id"
                type="text"
                :value="form.id"
                :disabled="modalMode === 'edit'"
                placeholder="例如：openai_main"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono disabled:opacity-60"
                style="border-radius: var(--skin-radius-sm);"
                @input="handleIdInput(($event.target as HTMLInputElement).value)"
              />
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">显示名称</label>
              <input
                v-model="form.name"
                data-testid="ai-provider-name"
                type="text"
                placeholder="例如：OpenAI 官方"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
          </div>

          <!-- Custom keyless toggle -->
          <div
            v-if="form.preset === 'custom'"
            class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <label class="inline-flex items-center gap-2 cursor-pointer font-medium">
              <input
                data-testid="ai-keyless-toggle"
                type="checkbox"
                :checked="form.auth_mode === 'none'"
                class="accent-[var(--skin-accent)]"
                @change="setKeyless(($event.target as HTMLInputElement).checked)"
              />
              <span>免密钥（如本地 Ollama）</span>
            </label>
            <span class="text-[11px] text-[var(--skin-muted)] font-mono">
              auth_mode: {{ form.auth_mode }}
            </span>
          </div>

          <!-- Base URL directly visible for custom preset -->
          <div v-if="form.preset === 'custom'">
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">接口基地址 (base_url，必填)</label>
            <input
              v-model="form.base_url"
              data-testid="ai-provider-base-url"
              type="text"
              placeholder="例如：http://127.0.0.1:11434 或 https://gateway.example.com"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
            />
          </div>

          <!-- API Key & .env Key Name (only when auth_mode === 'api_key') -->
          <div v-if="form.auth_mode !== 'none'" class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">
                API Key（仅原子写入 .env，不存入 config.json）
              </label>
              <input
                v-model="form.api_key_input"
                data-testid="ai-provider-api-key"
                type="password"
                autocomplete="off"
                :placeholder="modalMode === 'edit' ? '留空保持现有 .env 密钥不变' : 'sk-... / AIza...'"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">.env 密钥变量名 (api_key_env)</label>
              <input
                v-model="form.api_key_env"
                data-testid="ai-provider-env-key"
                type="text"
                placeholder="AI_PROVIDER_OPENAI_API_KEY"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="envKeyManuallyEdited = true"
              />
            </div>
          </div>

          <!-- Collapsible Advanced Options -->
          <div class="border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
            <button
              type="button"
              class="w-full px-3 py-2 flex items-center justify-between text-left font-medium"
              @click="advancedOpen = !advancedOpen"
            >
              <span class="flex items-center gap-1">
                <ChevronDown v-if="advancedOpen" class="w-3.5 h-3.5" />
                <ChevronRight v-else class="w-3.5 h-3.5" />
                <span>高级选项（协议、接口地址、代理策略、自定义请求头）</span>
              </span>
              <span class="text-[10px] font-mono text-[var(--skin-muted)]">{{ form.protocol }} · {{ form.use_proxy }}</span>
            </button>

            <div v-if="advancedOpen" class="p-3 pt-0 space-y-3 border-t border-[var(--skin-border)]">
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-2.5">
                <div v-if="form.preset !== 'custom'">
                  <label class="block text-[11px] text-[var(--skin-muted)] mb-1">接口基地址 (base_url)</label>
                  <input
                    v-model="form.base_url"
                    data-testid="ai-provider-base-url"
                    type="text"
                    class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                </div>
                <div>
                  <label class="block text-[11px] text-[var(--skin-muted)] mb-1">通信协议 (protocol)</label>
                  <select
                    v-model="form.protocol"
                    data-testid="ai-provider-protocol"
                    class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  >
                    <option v-for="opt in PROTOCOL_OPTIONS" :key="opt.value" :value="opt.value">
                      {{ opt.label }} ({{ opt.value }})
                    </option>
                  </select>
                </div>
                <div>
                  <label class="block text-[11px] text-[var(--skin-muted)] mb-1">模型列表端点 (models_endpoint)</label>
                  <input
                    v-model="form.models_endpoint"
                    type="text"
                    placeholder="/v1/models"
                    class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                </div>
                <div>
                  <label class="block text-[11px] text-[var(--skin-muted)] mb-1">代理策略 (use_proxy)</label>
                  <select
                    v-model="form.use_proxy"
                    class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
                    style="border-radius: var(--skin-radius-sm);"
                  >
                    <option v-for="opt in PROXY_OPTIONS" :key="opt.value" :value="opt.value">
                      {{ opt.label }}
                    </option>
                  </select>
                </div>
              </div>

              <!-- Extra headers -->
              <div class="space-y-1.5">
                <div class="flex items-center justify-between">
                  <label class="text-[11px] text-[var(--skin-muted)]">自定义请求头 (extra_headers，禁止配置鉴权头)</label>
                  <button
                    type="button"
                    class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[11px]"
                    style="border-radius: var(--skin-radius-sm);"
                    @click="addHeaderRow"
                  >
                    + 添加请求头
                  </button>
                </div>
                <div v-for="(row, idx) in form.extra_headers" :key="idx" class="flex gap-1.5">
                  <input
                    v-model="row.key"
                    type="text"
                    placeholder="Header Name"
                    class="flex-1 min-w-0 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                  <input
                    v-model="row.value"
                    type="text"
                    placeholder="Header Value"
                    class="flex-1 min-w-0 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                  <button
                    type="button"
                    class="px-2 py-1 border border-rose-500/30 text-rose-500"
                    style="border-radius: var(--skin-radius-sm);"
                    @click="removeHeaderRow(idx)"
                  >
                    <Trash2 class="w-3 h-3" />
                  </button>
                </div>
              </div>

              <label class="inline-flex items-center gap-1.5 cursor-pointer">
                <input v-model="form.enabled" type="checkbox" class="accent-[var(--skin-accent)]" />
                <span>启用该渠道</span>
              </label>
            </div>
          </div>

          <!-- Inline Pre-Save Probe Tools (Fetch Models + Test Connection) -->
          <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2" style="border-radius: var(--skin-radius-sm);">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="font-medium">保存前即时验证</span>
              <div class="flex flex-wrap items-center gap-1.5">
                <input
                  v-model="form.test_model"
                  type="text"
                  placeholder="可选测活模型名"
                  class="w-full sm:w-40 px-2 py-1.5 sm:py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono text-[11px]"
                  style="border-radius: var(--skin-radius-sm);"
                />
                <button
                  type="button"
                  data-testid="ai-modal-fetch-models"
                  class="inline-flex items-center gap-1 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] disabled:opacity-50"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="modalModelsBusy"
                  @click="handleModalFetchModels"
                >
                  <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': modalModelsBusy }" />
                  <span>拉取模型</span>
                </button>
                <button
                  type="button"
                  data-testid="ai-modal-test-btn"
                  class="inline-flex items-center gap-1 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] disabled:opacity-50"
                  style="border-radius: var(--skin-radius-sm);"
                  :disabled="modalTestBusy"
                  @click="handleModalTestConnection"
                >
                  <Activity class="w-3 h-3" />
                  <span>连通性测试</span>
                </button>
              </div>
            </div>

            <div v-if="modalModelsFeedback" class="text-[11px] font-mono text-[var(--skin-muted)]">
              {{ modalModelsFeedback }}
            </div>
            <div v-if="modalModelsPreview.length" class="flex flex-wrap gap-1 max-h-20 overflow-y-auto">
              <button
                v-for="m in modalModelsPreview.slice(0, 24)"
                :key="m.id"
                type="button"
                class="px-1.5 py-0.5 text-[10px] font-mono border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)]"
                style="border-radius: var(--skin-radius-sm);"
                @click="form.test_model = m.id"
              >
                {{ m.id }}
              </button>
              <span v-if="modalModelsPreview.length > 24" class="text-[10px] text-[var(--skin-muted)] self-center">
                +{{ modalModelsPreview.length - 24 }} 更多
              </span>
            </div>

            <div
              v-if="modalTestResult"
              class="text-[11px] font-mono break-all"
              :class="modalTestResult.ok ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-500'"
            >
              {{
                modalTestResult.ok
                  ? `✓ 连通正常 (${modalTestResult.latency_ms}ms${modalTestResult.model ? ` · ${modalTestResult.model}` : ""})`
                  : `✗ ${modalTestResult.message}${modalTestResult.latency_ms ? ` (${modalTestResult.latency_ms}ms)` : ""}`
              }}
            </div>
          </div>

          <div v-if="modalError" class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-500 text-[11px]" style="border-radius: var(--skin-radius-sm);">
            {{ modalError }}
          </div>
          </div>

          <div class="flex items-center justify-end gap-2 px-4 sm:px-5 py-3 border-t border-[var(--skin-border)] shrink-0">
            <button
              type="button"
              class="min-h-[40px] sm:min-h-0 px-3 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="closeModal"
            >
              取消
            </button>
            <button
              type="button"
              data-testid="ai-provider-save"
              class="min-h-[40px] sm:min-h-0 px-4 py-1.5 text-white font-medium disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="modalSaving"
              @click="handleSaveProvider"
            >
              {{ modalSaving ? "提交中..." : "保存渠道" }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Delete Confirmation Modal -->
    <Teleport to="body">
      <div
        v-if="deletingProvider"
        class="fixed inset-0 z-[60] bg-black/55 backdrop-blur-[2px] flex items-center justify-center p-4"
        role="dialog"
        aria-modal="true"
        aria-label="删除 AI 渠道"
        @click.self="closeDeleteModal"
      >
        <div
          class="sk-admin-modal w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] p-5 space-y-4 shadow-2xl text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between border-b border-[var(--skin-border)] pb-2.5">
            <h3 class="text-sm font-semibold">确认删除渠道</h3>
            <button type="button" class="p-1 text-[var(--skin-muted)]" @click="closeDeleteModal">
              <X class="w-4 h-4" />
            </button>
          </div>
          <p class="text-[var(--skin-muted)] leading-relaxed">
            确定要移除渠道 <strong class="text-[var(--skin-text)]">{{ deletingProvider.name || deletingProvider.id }}</strong>
            （<span class="font-mono">{{ deletingProvider.id }}</span>）吗？各场景路由中引用该渠道的条目也会同步清理。
          </p>
          <label
            v-if="canRemoveEnvOnDelete"
            class="flex items-start gap-2 p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] cursor-pointer"
            style="border-radius: var(--skin-radius-sm);"
          >
            <input
              v-model="deleteRemoveEnv"
              data-testid="ai-delete-remove-env"
              type="checkbox"
              class="mt-0.5 accent-[var(--skin-accent)]"
            />
            <span>
              同时从 <code class="font-mono">.env</code> 删除对应密钥
              <code class="font-mono text-[var(--skin-text)]">{{ deletingProvider.api_key_env }}</code>
            </span>
          </label>
          <div
            v-if="deleteError"
            data-testid="ai-delete-error"
            class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-500 text-[11px]"
            style="border-radius: var(--skin-radius-sm);"
          >
            {{ deleteError }}
          </div>
          <div class="flex items-center justify-end gap-2 pt-2 border-t border-[var(--skin-border)]">
            <button
              type="button"
              class="px-3 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="closeDeleteModal"
            >
              取消
            </button>
            <button
              type="button"
              data-testid="ai-delete-confirm"
              class="px-3.5 py-1.5 bg-rose-600 text-white font-medium disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="deleteBusy"
              @click="confirmDeleteProvider"
            >
              {{ deleteBusy ? "删除中..." : "确认删除" }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
