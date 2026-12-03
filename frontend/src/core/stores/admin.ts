import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { ApiError, apiRequest } from "@/core/api/client";

export const SUBSCRIPTION_KEYS = [
  { key: "push_message", label: "成员消息", defaultVal: true },
  { key: "push_blog", label: "官方博客", defaultVal: false },
  { key: "push_x", label: "X / Twitter", defaultVal: true },
  { key: "push_instagram", label: "Instagram", defaultVal: true },
  { key: "push_tiktok", label: "TikTok", defaultVal: true },
  { key: "push_live", label: "直播提醒", defaultVal: true },
  { key: "push_alert", label: "系统告警", defaultVal: false },
] as const;

export type SubscriptionKey = (typeof SUBSCRIPTION_KEYS)[number]["key"];

export interface HealthSnapshot {
  ok: boolean;
  status: string;
  startup_state?: string;
  ready?: boolean;
  monitor_healthy?: boolean;
  version?: string;
  git_sha?: string;
}

export interface ChannelSummary {
  id: string;
  sectionKey: "qq_official_bots" | "napcat_targets" | "telegram_targets";
  index: number;
  name: string;
  protocol: "QQ_OFFICIAL" | "ONEBOT_V11" | "TG_BOT";
  enabled: boolean;
  subscriptions: string[];
  subFlags: Record<SubscriptionKey, boolean>;
}

export interface AdminConfigResponse {
  ok: boolean;
  revision?: string;
  config?: Record<string, unknown>;
}

function buildSubFlags(raw: Record<string, unknown>): Record<SubscriptionKey, boolean> {
  const flags = {} as Record<SubscriptionKey, boolean>;
  for (const def of SUBSCRIPTION_KEYS) {
    flags[def.key] = raw[def.key] === undefined ? def.defaultVal : Boolean(raw[def.key]);
  }
  return flags;
}

function extractChannels(cfg: Record<string, unknown> | null): ChannelSummary[] {
  if (!cfg) return [];
  const out: ChannelSummary[] = [];

  const mappings: Array<{
    sectionKey: ChannelSummary["sectionKey"];
    protocol: ChannelSummary["protocol"];
    prefix: string;
    fallbackLabel: string;
  }> = [
    { sectionKey: "qq_official_bots", protocol: "QQ_OFFICIAL", prefix: "qq", fallbackLabel: "QQ Official" },
    { sectionKey: "napcat_targets", protocol: "ONEBOT_V11", prefix: "napcat", fallbackLabel: "NapCat" },
    { sectionKey: "telegram_targets", protocol: "TG_BOT", prefix: "tg", fallbackLabel: "Telegram" },
  ];

  for (const m of mappings) {
    const arr = Array.isArray(cfg[m.sectionKey]) ? (cfg[m.sectionKey] as Record<string, unknown>[]) : [];
    arr.forEach((item, idx) => {
      const subFlags = buildSubFlags(item);
      const subs = SUBSCRIPTION_KEYS.filter((d) => subFlags[d.key]).map((d) =>
        d.key.replace("push_", "").toUpperCase(),
      );
      out.push({
        id: `${m.prefix}-${idx}`,
        sectionKey: m.sectionKey,
        index: idx,
        name: String(item.remark || item.name || item.group_id || item.chat_id || `${m.fallbackLabel} #${idx + 1}`),
        protocol: m.protocol,
        enabled: item.enabled !== false,
        subscriptions: subs,
        subFlags,
      });
    });
  }

  return out;
}

export const useAdminStore = defineStore("admin", () => {
  const health = ref<HealthSnapshot | null>(null);
  const config = ref<Record<string, unknown> | null>(null);
  const savedSnapshotJson = ref<string>("");
  const revision = ref<string>("");
  const recentLogs = ref<string[]>([]);
  const loading = ref(false);
  const saving = ref(false);
  const error = ref<string | null>(null);
  const saveFeedback = ref<{ type: "ok" | "err" | "conflict"; text: string } | null>(null);
  const editingChannelId = ref<string | null>(null);

  const channels = computed(() => extractChannels(config.value));

  const editingChannel = computed(() =>
    editingChannelId.value ? channels.value.find((c) => c.id === editingChannelId.value) ?? null : null,
  );

  const isDirty = computed(() => {
    if (!config.value || !savedSnapshotJson.value) return false;
    return JSON.stringify(config.value) !== savedSnapshotJson.value;
  });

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

  function applySubFlags(id: string, flags: Record<SubscriptionKey, boolean>): void {
    const raw = getRawChannel(id);
    if (!raw) return;
    for (const def of SUBSCRIPTION_KEYS) {
      raw[def.key] = Boolean(flags[def.key]);
    }
    editingChannelId.value = null;
    saveFeedback.value = null;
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

  async function loadOverview(): Promise<void> {
    loading.value = true;
    error.value = null;
    try {
      const [h, cfg, logsRes] = await Promise.all([
        apiRequest<HealthSnapshot>("/api/health"),
        apiRequest<AdminConfigResponse>("/api/config").catch(() => null),
        apiRequest<{ ok: boolean; lines?: string[] }>("/api/logs?lines=15").catch(() => null),
      ]);
      health.value = h;
      if (cfg?.config) {
        config.value = cfg.config;
        savedSnapshotJson.value = JSON.stringify(cfg.config);
        revision.value = cfg.revision ?? "";
      }
      if (Array.isArray(logsRes?.lines)) {
        recentLogs.value = logsRes.lines;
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
    config,
    revision,
    channels,
    recentLogs,
    accountCount,
    monitorCount,
    isDirty,
    loading,
    saving,
    error,
    saveFeedback,
    editingChannelId,
    editingChannel,
    loadOverview,
    toggleChannelPreview,
    openSubFilter,
    closeSubFilter,
    applySubFlags,
    discardChanges,
    saveConfig,
  };
});
