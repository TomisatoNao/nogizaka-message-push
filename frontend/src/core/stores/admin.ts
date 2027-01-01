import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { ApiError, apiRequest } from "@/core/api/client";
import type { components as ApiComponents } from "@/core/api/openapi.generated";
import {
  formatLogEntryPlain,
  normalizeMemoryLogEntry,
  parseFileLogLine,
  type LogEntry,
  type LogStats,
  type RawMemoryLogEntry,
} from "@/core/utils/logFormat";

export const SUBSCRIPTION_KEYS = [
  { key: "push_message", label: "成员消息", defaultVal: true },
  { key: "push_blog", label: "官方博客", defaultVal: false },
  { key: "push_x", label: "X / Twitter", defaultVal: true },
  { key: "push_instagram", label: "Instagram", defaultVal: true },
  { key: "push_tiktok", label: "TikTok", defaultVal: true },
  { key: "push_tiktok_live", label: "TikTok Live", defaultVal: true },
  { key: "push_showroom", label: "SHOWROOM 直播", defaultVal: true },
  { key: "push_alert", label: "系统告警", defaultVal: false },
] as const;

export type SubscriptionKey = (typeof SUBSCRIPTION_KEYS)[number]["key"];

export type ChannelSectionKey = "qq_official_bots" | "napcat_routes" | "tg_bots";

type ApiSchemas = ApiComponents["schemas"];

export type HealthSnapshot = ApiSchemas["HealthStatusResponse"];
export type StatusSnapshot = ApiSchemas["StatusResponse"];
export type RouteDiagnosticsPayload = ApiSchemas["RouteDiagnosticsResponse"];
export type StorageSummaryPayload = ApiSchemas["StorageSummaryResponse"];
export type LogsQueryPayload = ApiSchemas["LogsQueryResponse"];

export interface ChannelSummary {
  id: string;
  sectionKey: ChannelSectionKey;
  index: number;
  name: string;
  protocol: "QQ_OFFICIAL" | "ONEBOT_V11" | "TG_BOT";
  enabled: boolean;
  subscriptions: string[];
  subFlags: Record<SubscriptionKey, boolean>;
  members: string[];
  blogGroups: string[];
  socialFilters: string[];
  raw: Record<string, unknown>;
}

export type AdminConfigResponse = ApiSchemas["ConfigGetResponse"];

export interface AiPresetInfo {
  id: string;
  name: string;
  default_protocol: string;
  default_base_url: string;
  default_chat_path?: string;
  default_models_path: string;
  supports_vision?: boolean;
  supports_audio?: boolean;
  description?: string;
}

export interface AiDiscoveredModel {
  id: string;
  display_name: string;
}

export interface AiProviderConfig {
  id: string;
  name?: string;
  preset: string;
  protocol: string;
  base_url: string;
  models_endpoint?: string;
  chat_path?: string;
  auth_mode?: "api_key" | "none";
  api_key_env?: string;
  enabled?: boolean;
  use_proxy?: "auto" | "true" | "false";
  extra_headers?: Record<string, string>;
}

export type AiScenarioKey = "message" | "blog" | "chat" | "tagging" | "voice";
export type AiThinkingMode = "auto" | "none" | "low" | "high";

export interface AiRouteEntry {
  provider_id: string;
  model: string;
  thinking?: AiThinkingMode;
  enabled?: boolean;
}

export interface AiProviderTestResult {
  ok: boolean;
  latency_ms: number;
  model: string;
  message: string;
  error_code?: string;
}

function buildSubFlags(raw: Record<string, unknown>): Record<SubscriptionKey, boolean> {
  const flags = {} as Record<SubscriptionKey, boolean>;
  const legacyLive = raw.push_live === undefined ? true : Boolean(raw.push_live);
  for (const def of SUBSCRIPTION_KEYS) {
    if (def.key === "push_tiktok_live" || def.key === "push_showroom") {
      flags[def.key] = raw[def.key] === undefined ? legacyLive : Boolean(raw[def.key]);
    } else {
      flags[def.key] = raw[def.key] === undefined ? def.defaultVal : Boolean(raw[def.key]);
    }
  }
  return flags;
}

function extractChannels(cfg: Record<string, unknown> | null): ChannelSummary[] {
  if (!cfg) return [];
  const out: ChannelSummary[] = [];

  const mappings: Array<{
    sectionKey: ChannelSectionKey;
    protocol: ChannelSummary["protocol"];
    prefix: string;
    fallbackLabel: string;
  }> = [
    { sectionKey: "qq_official_bots", protocol: "QQ_OFFICIAL", prefix: "qq", fallbackLabel: "QQ Official" },
    { sectionKey: "napcat_routes", protocol: "ONEBOT_V11", prefix: "napcat", fallbackLabel: "NapCat" },
    { sectionKey: "tg_bots", protocol: "TG_BOT", prefix: "tg", fallbackLabel: "Telegram" },
  ];

  for (const m of mappings) {
    const arr = Array.isArray(cfg[m.sectionKey]) ? (cfg[m.sectionKey] as Record<string, unknown>[]) : [];
    arr.forEach((item, idx) => {
      const subFlags = buildSubFlags(item);
      const subs = SUBSCRIPTION_KEYS.filter((d) => subFlags[d.key]).map((d) =>
        d.key.replace("push_", "").toUpperCase(),
      );
      const rawMembers = Array.isArray(item.member_filter)
        ? item.member_filter.map(String)
        : Array.isArray(item.members)
          ? item.members.map(String)
          : [];
      const rawBlogGroups = Array.isArray(item.blog_filter)
        ? item.blog_filter.map(String)
        : Array.isArray(item.blog_groups)
          ? item.blog_groups.map(String)
          : [];
      const rawSocialFilters = Array.isArray(item.social_filter)
        ? item.social_filter.map(String)
        : [];
      out.push({
        id: `${m.prefix}-${idx}`,
        sectionKey: m.sectionKey,
        index: idx,
        name: String(item.remark || item.name || item.group_id || item.target_chat || `${m.fallbackLabel} #${idx + 1}`),
        protocol: m.protocol,
        enabled: item.enabled !== false,
        subscriptions: subs,
        subFlags,
        members: rawMembers,
        blogGroups: rawBlogGroups,
        socialFilters: rawSocialFilters,
        raw: item,
      });
    });
  }

  return out;
}

export const useAdminStore = defineStore("admin", () => {
  const health = ref<HealthSnapshot | null>(null);
  const statusSnapshot = ref<StatusSnapshot | null>(null);
  const config = ref<Record<string, unknown> | null>(null);
  const savedSnapshotJson = ref<string>("");
  const revision = ref<string>("");
  const credStatus = ref<Record<string, unknown>>({});
  const qqBotStatus = ref<Record<string, unknown> | Record<string, unknown>[]>({});
  const envStatus = ref<Record<string, unknown>>({});
  const aiPresets = ref<AiPresetInfo[]>([]);
  const aiDiscoveredModels = ref<Record<string, AiDiscoveredModel[]>>({});
  const canRestart = ref(false);
  const canPoll = ref(false);
  const canTestPush = ref(false);
  const recentLogs = ref<string[]>([]);
  const recentIssues = ref<LogEntry[]>([]);
  const logStats = ref<LogStats | null>(null);
  const storageData = ref<(StorageSummaryPayload & Record<string, unknown>) | null>(null);
  const storageFetchedAt = ref<number>(0);
  const storageHuman = ref<string>("");
  const storageLoading = ref(false);
  let storageInFlight: Promise<(StorageSummaryPayload & Record<string, unknown>) | null> | null = null;
  let storageInFlightForced = false;
  const loading = ref(false);
  const saving = ref(false);
  const error = ref<string | null>(null);
  const saveFeedback = ref<{ type: "ok" | "err" | "conflict"; text: string } | null>(null);
  const toastMessage = ref<string | null>(null);

  // Modals state
  const editingChannelId = ref<string | null>(null);
  const channelDialogMode = ref<"closed" | "create" | "edit">("closed");
  const channelDialogSection = ref<ChannelSectionKey>("qq_official_bots");
  const channelDialogTargetId = ref<string | null>(null);

  let toastTimer: ReturnType<typeof setTimeout> | null = null;
  function showToast(msg: string) {
    toastMessage.value = msg;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastMessage.value = null;
    }, 3000);
  }

  const channels = computed(() => extractChannels(config.value));

  const editingChannel = computed(() =>
    editingChannelId.value ? channels.value.find((c) => c.id === editingChannelId.value) ?? null : null,
  );

  const dialogChannel = computed(() =>
    channelDialogTargetId.value ? channels.value.find((c) => c.id === channelDialogTargetId.value) ?? null : null,
  );

  const isDirty = computed(() => {
    if (!config.value || !savedSnapshotJson.value) return false;
    return JSON.stringify(config.value) !== savedSnapshotJson.value;
  });

  const savedAccountNames = computed<Set<string>>(() => {
    if (!savedSnapshotJson.value) return new Set();
    try {
      const parsed = JSON.parse(savedSnapshotJson.value) as Record<string, unknown>;
      const accs = parsed?.accounts;
      if (accs && typeof accs === "object") {
        return new Set(Object.keys(accs as Record<string, unknown>));
      }
    } catch {
      // Ignore malformed snapshot
    }
    return new Set();
  });

  function isAccountSaved(name: string): boolean {
    if (!savedSnapshotJson.value) return true;
    return savedAccountNames.value.has(name);
  }

  const accountCount = computed(() => {
    const acc = config.value?.accounts;
    return acc && typeof acc === "object" ? Object.keys(acc).length : 0;
  });

  const monitorCount = computed(() =>
    Array.isArray(config.value?.monitor) ? config.value.monitor.length : 0,
  );

  function getRawChannel(id: string): Record<string, unknown> | null {
    const summary = channels.value.find((c) => c.id === id);
    if (!summary || !config.value) return null;
    const list = config.value[summary.sectionKey];
    if (!Array.isArray(list)) return null;
    return (list[summary.index] as Record<string, unknown>) ?? null;
  }

  function toggleChannelPreview(id: string): void {
    const raw = getRawChannel(id);
    if (!raw) return;
    raw.enabled = raw.enabled === false;
    saveFeedback.value = null;
  }

  function openSubFilter(id: string): void {
    editingChannelId.value = id;
  }

  function closeSubFilter(): void {
    editingChannelId.value = null;
  }

  function applySubFlags(
    id: string,
    flags: Record<SubscriptionKey, boolean>,
    members?: string[],
    blogGroups?: string[],
    blogCardMode?: string,
    socialFilters?: string[],
    socialCardMode?: string,
    translationMode?: string,
  ): void {
    const raw = getRawChannel(id);
    if (!raw) return;
    for (const def of SUBSCRIPTION_KEYS) {
      raw[def.key] = Boolean(flags[def.key]);
    }
    raw.push_live = Boolean(flags.push_tiktok_live || flags.push_showroom);
    if (members !== undefined) {
      raw.member_filter = members;
      delete raw.members;
    }
    if (blogGroups !== undefined) {
      raw.blog_filter = blogGroups;
      delete raw.blog_groups;
    }
    if (socialFilters !== undefined) {
      raw.social_filter = socialFilters;
    }
    if (blogCardMode !== undefined) {
      if (blogCardMode === "") {
        delete raw.blog_card_mode;
      } else {
        raw.blog_card_mode = blogCardMode;
      }
    }
    if (socialCardMode !== undefined) {
      if (socialCardMode === "") {
        delete raw.social_card_mode;
      } else {
        raw.social_card_mode = socialCardMode;
      }
    }
    if (translationMode !== undefined) {
      if (!translationMode || translationMode === "bilingual") {
        delete raw.translation_mode;
      } else {
        raw.translation_mode = translationMode;
      }
    }
    editingChannelId.value = null;
    saveFeedback.value = null;
  }

  function openCreateChannel(sectionKey: ChannelSectionKey): void {
    channelDialogSection.value = sectionKey;
    channelDialogTargetId.value = null;
    channelDialogMode.value = "create";
  }

  function openEditChannel(id: string): void {
    const ch = channels.value.find((c) => c.id === id);
    if (!ch) return;
    channelDialogSection.value = ch.sectionKey;
    channelDialogTargetId.value = id;
    channelDialogMode.value = "edit";
  }

  function closeChannelDialog(): void {
    channelDialogMode.value = "closed";
    channelDialogTargetId.value = null;
  }

  function upsertChannelDraft(
    sectionKey: ChannelSectionKey,
    targetId: string | null,
    payload: Record<string, unknown>,
  ): void {
    if (!config.value) return;
    if (!Array.isArray(config.value[sectionKey])) {
      config.value[sectionKey] = [];
    }
    const list = config.value[sectionKey] as Record<string, unknown>[];
    if (targetId) {
      const ch = channels.value.find((c) => c.id === targetId);
      if (ch && ch.sectionKey === sectionKey && list[ch.index]) {
        list[ch.index] = { ...list[ch.index], ...payload };
      }
    } else {
      list.push(payload);
    }
    saveFeedback.value = null;
  }

  function deleteChannelDraft(id: string): void {
    const ch = channels.value.find((c) => c.id === id);
    if (!ch || !config.value) return;
    const list = config.value[ch.sectionKey];
    if (!Array.isArray(list)) return;
    list.splice(ch.index, 1);
    saveFeedback.value = null;
    showToast(`已从草稿移除通道 ${ch.name}（点击底部保存生效）`);
  }

  async function commitConfigWithSecrets(secrets: Record<string, string>): Promise<boolean> {
    if (!config.value) return false;
    saving.value = true;
    saveFeedback.value = null;
    try {
      const res = await apiRequest<{
        ok: boolean;
        revision?: string;
        cred_status?: Record<string, unknown>;
        qq_bot_status?: Record<string, unknown>;
        env_status?: Record<string, unknown>;
      }>("/api/config/commit", {
        method: "PUT",
        body: {
          config: config.value,
          secret_updates: secrets,
          expected_revision: revision.value || undefined,
        },
      });
      if (res.revision) revision.value = res.revision;
      if (res.cred_status) credStatus.value = res.cred_status;
      if (res.qq_bot_status) qqBotStatus.value = res.qq_bot_status;
      if (res.env_status) envStatus.value = res.env_status;
      savedSnapshotJson.value = JSON.stringify(config.value);
      saveFeedback.value = { type: "ok", text: "配置与凭证已原子提交并触发热重载" };
      showToast("配置与凭证已原子提交");
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        saveFeedback.value = {
          type: "conflict",
          text: "检测到并发修改冲突（HTTP 409），请先刷新获取最新修订号后再保存。",
        };
      } else {
        saveFeedback.value = {
          type: "err",
          text: err instanceof Error ? err.message : String(err),
        };
      }
      return false;
    } finally {
      saving.value = false;
    }
  }

  async function commitChannelChange(
    sectionKey: ChannelSectionKey,
    targetId: string | null,
    payload: Record<string, unknown>,
    opts: {
      secretUpdates?: Record<string, string>;
      secretRenames?: Array<{ from: string; to: string }>;
      secretCopies?: Array<{ from: string; to: string }>;
    } = {},
  ): Promise<{ ok: boolean; error?: string }> {
    if (!config.value) return { ok: false, error: "配置尚未加载" };
    saving.value = true;
    saveFeedback.value = null;
    try {
      const base = (
        savedSnapshotJson.value
          ? JSON.parse(savedSnapshotJson.value)
          : JSON.parse(JSON.stringify(config.value))
      ) as Record<string, unknown>;
      if (!Array.isArray(base[sectionKey])) {
        base[sectionKey] = [];
      }
      const baseList = base[sectionKey] as Record<string, unknown>[];
      const existingChannel = targetId
        ? channels.value.find((c) => c.id === targetId && c.sectionKey === sectionKey) ?? null
        : null;

      let committedItem: Record<string, unknown>;
      if (targetId) {
        if (!existingChannel) {
          return { ok: false, error: "未找到待编辑的通道记录" };
        }
        let baseIdx = -1;
        if (sectionKey === "qq_official_bots" || sectionKey === "tg_bots") {
          const origName = String(existingChannel.raw.name ?? "");
          baseIdx = baseList.findIndex((item) => String(item?.name ?? "") === origName);
        } else {
          const origGid = String(existingChannel.raw.group_id ?? "");
          baseIdx = baseList.findIndex((item) => String(item?.group_id ?? "") === origGid);
        }
        if (baseIdx < 0 && existingChannel.index >= 0 && existingChannel.index < baseList.length) {
          baseIdx = existingChannel.index;
        }
        if (baseIdx < 0) {
          committedItem = { ...existingChannel.raw, ...payload };
          baseList.push(committedItem);
        } else {
          committedItem = { ...baseList[baseIdx], ...payload };
          baseList[baseIdx] = committedItem;
        }
      } else {
        committedItem = { ...payload };
        baseList.push(committedItem);
      }

      const body: Record<string, unknown> = {
        config: base,
        expected_revision: revision.value || undefined,
      };
      if (opts.secretUpdates && Object.keys(opts.secretUpdates).length > 0) {
        body.secret_updates = opts.secretUpdates;
      }
      if (opts.secretRenames && opts.secretRenames.length > 0) {
        body.secret_renames = opts.secretRenames;
      }
      if (opts.secretCopies && opts.secretCopies.length > 0) {
        body.secret_copies = opts.secretCopies;
      }

      const res = await apiRequest<{
        ok: boolean;
        revision?: string;
        cred_status?: Record<string, unknown>;
        qq_bot_status?: Record<string, unknown> | Record<string, unknown>[];
        env_status?: Record<string, unknown>;
      }>("/api/config/commit", {
        method: "PUT",
        body,
      });
      if (res.revision) revision.value = res.revision;
      if (res.cred_status) credStatus.value = res.cred_status;
      if (res.qq_bot_status) qqBotStatus.value = res.qq_bot_status;
      if (res.env_status) envStatus.value = res.env_status;
      savedSnapshotJson.value = JSON.stringify(base);

      if (!Array.isArray(config.value[sectionKey])) {
        config.value[sectionKey] = [];
      }
      const liveList = config.value[sectionKey] as Record<string, unknown>[];
      if (existingChannel && existingChannel.index >= 0 && existingChannel.index < liveList.length) {
        liveList[existingChannel.index] = { ...liveList[existingChannel.index], ...committedItem };
      } else {
        liveList.push({ ...committedItem });
      }

      saveFeedback.value = { type: "ok", text: "通道配置已保存并触发热重载" };
      showToast("通道配置已保存并热重载");
      return { ok: true };
    } catch (err) {
      const text =
        err instanceof ApiError && err.status === 409
          ? "检测到并发修改冲突（HTTP 409），请先刷新获取最新修订号后再保存。"
          : err instanceof Error
            ? err.message
            : String(err);
      saveFeedback.value = {
        type: err instanceof ApiError && err.status === 409 ? "conflict" : "err",
        text,
      };
      return { ok: false, error: text };
    } finally {
      saving.value = false;
    }
  }

  async function commitAccountWithSecrets(
    accountId: string,
    accountConfig: Record<string, unknown>,
    secrets: Record<string, string>,
  ): Promise<{ ok: boolean; error?: string; updated?: string[] }> {
    if (!config.value) return { ok: false, error: "配置尚未加载" };
    saving.value = true;
    saveFeedback.value = null;
    try {
      const base = (
        savedSnapshotJson.value
          ? JSON.parse(savedSnapshotJson.value)
          : JSON.parse(JSON.stringify(config.value))
      ) as Record<string, unknown>;
      const baseAccounts =
        base.accounts && typeof base.accounts === "object"
          ? (base.accounts as Record<string, unknown>)
          : {};
      base.accounts = {
        ...baseAccounts,
        [accountId]: { ...accountConfig },
      };

      const res = await apiRequest<{
        ok: boolean;
        revision?: string;
        updated?: string[];
        cred_status?: Record<string, unknown>;
        qq_bot_status?: Record<string, unknown>;
        env_status?: Record<string, unknown>;
      }>("/api/config/commit", {
        method: "PUT",
        body: {
          config: base,
          secret_updates: secrets,
          expected_revision: revision.value || undefined,
        },
      });
      if (res.revision) revision.value = res.revision;
      if (res.cred_status) credStatus.value = res.cred_status;
      if (res.qq_bot_status) qqBotStatus.value = res.qq_bot_status;
      if (res.env_status) envStatus.value = res.env_status;
      savedSnapshotJson.value = JSON.stringify(base);

      if (!config.value.accounts || typeof config.value.accounts !== "object") {
        config.value.accounts = {};
      }
      (config.value.accounts as Record<string, unknown>)[accountId] = { ...accountConfig };

      saveFeedback.value = { type: "ok", text: "账号配置与凭证已原子提交并触发热重载" };
      return { ok: true, updated: res.updated ?? Object.keys(secrets) };
    } catch (err) {
      const text =
        err instanceof ApiError && err.status === 409
          ? "检测到并发修改冲突（HTTP 409），请先刷新获取最新修订号后再保存。"
          : err instanceof Error
            ? err.message
            : String(err);
      saveFeedback.value = {
        type: err instanceof ApiError && err.status === 409 ? "conflict" : "err",
        text,
      };
      return { ok: false, error: text };
    } finally {
      saving.value = false;
    }
  }

  async function refreshRuntimeStatus(): Promise<void> {
    const [st, cfg] = await Promise.all([
      apiRequest<StatusSnapshot>("/api/status").catch(() => null),
      apiRequest<AdminConfigResponse>("/api/config").catch(() => null),
    ]);
    if (st) statusSnapshot.value = st;
    if (cfg) {
      if (cfg.cred_status) credStatus.value = cfg.cred_status;
      if (cfg.qq_bot_status) qqBotStatus.value = cfg.qq_bot_status;
      if (cfg.env_status) envStatus.value = cfg.env_status;
      if (!isDirty.value && cfg.revision) {
        revision.value = cfg.revision;
      }
    }
  }

  async function fetchAiPresets(force = false): Promise<AiPresetInfo[]> {
    if (!force && aiPresets.value.length > 0) {
      return aiPresets.value;
    }
    try {
      const res = await apiRequest<{ ok: boolean; presets?: AiPresetInfo[] }>("/api/ai/presets");
      if (Array.isArray(res.presets)) {
        aiPresets.value = res.presets;
      }
      return aiPresets.value;
    } catch {
      return aiPresets.value;
    }
  }

  async function fetchAiProviderModels(
    payload: Record<string, unknown>,
    cacheKey?: string,
  ): Promise<{ ok: boolean; models: AiDiscoveredModel[]; total_raw: number; error?: string }> {
    try {
      const res = await apiRequest<{
        ok: boolean;
        models?: AiDiscoveredModel[];
        total_raw?: number;
      }>("/api/ai/providers/models", {
        method: "POST",
        body: payload,
      });
      const list = Array.isArray(res.models) ? res.models : [];
      const key = (cacheKey ?? String(payload.provider_id ?? "")).trim();
      if (key) {
        aiDiscoveredModels.value = {
          ...aiDiscoveredModels.value,
          [key]: list,
        };
      }
      return {
        ok: true,
        models: list,
        total_raw: Number(res.total_raw ?? list.length),
      };
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      return {
        ok: false,
        models: [],
        total_raw: 0,
        error: message,
      };
    }
  }

  async function testAiProvider(payload: Record<string, unknown>): Promise<AiProviderTestResult> {
    try {
      const res = await apiRequest<AiProviderTestResult>("/api/ai/providers/test", {
        method: "POST",
        body: payload,
      });
      return {
        ok: Boolean(res.ok),
        latency_ms: Number(res.latency_ms ?? 0),
        model: String(res.model ?? ""),
        message: String(res.message ?? "连通成功"),
        error_code: String(res.error_code ?? ""),
      };
    } catch (err) {
      if (err instanceof ApiError && err.payload) {
        const p = err.payload;
        return {
          ok: false,
          latency_ms: Number(p.latency_ms ?? 0),
          model: String(p.model ?? ""),
          message: String(p.message || err.message || "连通性测试失败"),
          error_code: String(p.error_code ?? err.code ?? ""),
        };
      }
      return {
        ok: false,
        latency_ms: 0,
        model: String(payload.model ?? ""),
        message: err instanceof Error ? err.message : String(err),
        error_code: "request_error",
      };
    }
  }

  async function removeSecretKeys(keys: string[]): Promise<boolean> {
    const clean = keys.map((k) => k.trim()).filter(Boolean);
    if (!clean.length) return true;
    try {
      const res = await apiRequest<{
        ok: boolean;
        revision?: string;
        cred_status?: Record<string, unknown>;
        qq_bot_status?: Record<string, unknown>;
        env_status?: Record<string, unknown>;
      }>("/api/secrets", {
        method: "POST",
        body: {
          remove: clean,
          expected_revision: revision.value || undefined,
        },
      });
      if (res.revision) revision.value = res.revision;
      if (res.cred_status) credStatus.value = res.cred_status;
      if (res.qq_bot_status) qqBotStatus.value = res.qq_bot_status;
      if (res.env_status) envStatus.value = res.env_status;
      return true;
    } catch (err) {
      saveFeedback.value = {
        type: "err",
        text: err instanceof Error ? err.message : String(err),
      };
      return false;
    }
  }

  function discardChanges(): void {
    if (!savedSnapshotJson.value) return;
    config.value = JSON.parse(savedSnapshotJson.value) as Record<string, unknown>;
    saveFeedback.value = null;
  }

  async function saveConfig(): Promise<boolean> {
    if (!config.value) return false;
    saving.value = true;
    saveFeedback.value = null;
    try {
      const payload = {
        ...config.value,
        expected_revision: revision.value || undefined,
      };
      const res = await apiRequest<{ ok: boolean; revision?: string }>("/api/config", {
        method: "PUT",
        body: payload,
      });
      if (res.revision) revision.value = res.revision;
      savedSnapshotJson.value = JSON.stringify(config.value);
      saveFeedback.value = { type: "ok", text: "配置已保存并触发热重载" };
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        saveFeedback.value = {
          type: "conflict",
          text: "检测到并发修改冲突（HTTP 409），请先刷新获取最新修订号后再保存。",
        };
      } else {
        saveFeedback.value = {
          type: "err",
          text: err instanceof Error ? err.message : String(err),
        };
      }
      return false;
    } finally {
      saving.value = false;
    }
  }

  async function fetchStorageSummary(
    opts: { force?: boolean; maxAgeMs?: number } = {},
  ): Promise<(StorageSummaryPayload & Record<string, unknown>) | null> {
    const force = Boolean(opts.force);
    const maxAgeMs = opts.maxAgeMs ?? 60_000;
    if (!force && storageData.value && Date.now() - storageFetchedAt.value < maxAgeMs) {
      return storageData.value;
    }
    if (storageInFlight && (!force || storageInFlightForced)) {
      return storageInFlight;
    }
    storageLoading.value = true;
    storageInFlightForced = force;
    const req = apiRequest<StorageSummaryPayload & Record<string, unknown>>(
      `/api/system/storage${force ? "?refresh=1" : ""}`,
    )
      .then((res) => {
        storageData.value = res;
        storageFetchedAt.value = Date.now();
        const nested = res.storage as { app_total?: { human?: string } } | undefined;
        const topTotal = res.app_total as { human?: string } | undefined;
        storageHuman.value = nested?.app_total?.human || topTotal?.human || storageHuman.value;
        return res;
      })
      .finally(() => {
        if (storageInFlight === req) {
          storageInFlight = null;
          storageInFlightForced = false;
        }
        storageLoading.value = false;
      });
    storageInFlight = req;
    return req;
  }

  async function loadStorageSummary(force = false): Promise<void> {
    try {
      await fetchStorageSummary({ force });
    } catch {
      // Keep previous storage value if unavailable.
    }
  }

  async function fetchOverviewIssues(): Promise<{
    entries?: RawMemoryLogEntry[];
    lines?: string[];
    stats?: LogStats;
  } | null> {
    type LogsApiRes = {
      ok: boolean;
      entries?: RawMemoryLogEntry[];
      lines?: string[];
      stats?: LogStats;
    };
    try {
      return await apiRequest<LogsApiRes>("/api/logs?source=issues&tail=30");
    } catch {
      // Fallback for older backends without source=issues support.
      return await apiRequest<LogsApiRes>("/api/logs?source=live&after=0").catch(() => null);
    }
  }

  async function fetchHealthSnapshot(path = "/api/health"): Promise<HealthSnapshot | null> {
    try {
      return await apiRequest<HealthSnapshot>(path);
    } catch (err) {
      if (err instanceof ApiError && err.payload && typeof err.payload === "object") {
        const payload = err.payload;
        if (typeof payload.status === "string" || typeof payload.startup_state === "string") {
          return payload as HealthSnapshot;
        }
      }
      return null;
    }
  }

  async function loadOverview(): Promise<void> {
    loading.value = true;
    error.value = null;
    void loadStorageSummary();
    try {
      const [h, st, cfg, logsRes] = await Promise.all([
        fetchHealthSnapshot("/api/health"),
        apiRequest<StatusSnapshot>("/api/status").catch(() => null),
        apiRequest<AdminConfigResponse>("/api/config").catch(() => null),
        fetchOverviewIssues(),
      ]);
      health.value = h;
      if (st) statusSnapshot.value = st;
      if (cfg?.config) {
        config.value = cfg.config;
        savedSnapshotJson.value = JSON.stringify(cfg.config);
        revision.value = cfg.revision ?? "";
        credStatus.value = cfg.cred_status ?? {};
        qqBotStatus.value = cfg.qq_bot_status ?? {};
        envStatus.value = cfg.env_status ?? {};
        canRestart.value = Boolean(cfg.can_restart);
        canPoll.value = Boolean(cfg.can_poll);
        canTestPush.value = Boolean(cfg.can_test_push);
      }
      logStats.value = logsRes?.stats ?? null;
      if (Array.isArray(logsRes?.entries)) {
        const normalized = logsRes.entries.map((e, idx) => normalizeMemoryLogEntry(e, idx));
        const issueEntries = normalized.filter((e) => e.level === "ERROR" || e.level === "WARN");
        recentIssues.value = issueEntries.slice(-30);
        recentLogs.value = normalized.slice(-30).map((e) => formatLogEntryPlain(e));
      } else if (Array.isArray(logsRes?.lines)) {
        const parsed = logsRes.lines.slice(-30).map((ln, idx) => parseFileLogLine(ln, "error", idx));
        recentIssues.value = parsed.filter((e) => e.level === "ERROR" || e.level === "WARN");
        recentLogs.value = logsRes.lines.slice(-30);
      } else {
        recentIssues.value = [];
        recentLogs.value = [];
      }
      saveFeedback.value = null;
    } catch (err) {
      error.value = err instanceof Error ? err.message : String(err);
    } finally {
      loading.value = false;
    }
  }

  return {
    health,
    statusSnapshot,
    config,
    revision,
    credStatus,
    qqBotStatus,
    envStatus,
    aiPresets,
    aiDiscoveredModels,
    canRestart,
    canPoll,
    canTestPush,
    channels,
    recentLogs,
    recentIssues,
    logStats,
    storageData,
    storageFetchedAt,
    storageHuman,
    storageLoading,
    fetchStorageSummary,
    loadStorageSummary,
    accountCount,
    monitorCount,
    isDirty,
    isAccountSaved,
    loading,
    saving,
    error,
    saveFeedback,
    toastMessage,
    editingChannelId,
    editingChannel,
    channelDialogMode,
    channelDialogSection,
    channelDialogTargetId,
    dialogChannel,
    showToast,
    loadOverview,
    toggleChannelPreview,
    openSubFilter,
    closeSubFilter,
    applySubFlags,
    openCreateChannel,
    openEditChannel,
    closeChannelDialog,
    upsertChannelDraft,
    deleteChannelDraft,
    commitConfigWithSecrets,
    commitChannelChange,
    commitAccountWithSecrets,
    refreshRuntimeStatus,
    fetchAiPresets,
    fetchAiProviderModels,
    testAiProvider,
    removeSecretKeys,
    discardChanges,
    saveConfig,
  };
});
