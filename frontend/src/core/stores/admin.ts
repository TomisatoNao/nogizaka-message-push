import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { apiRequest } from "@/core/api/client";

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
  name: string;
  protocol: "QQ_OFFICIAL" | "ONEBOT_V11" | "TG_BOT";
  enabled: boolean;
  subscriptions: string[];
}

export interface AdminConfigResponse {
  ok: boolean;
  revision?: string;
  config?: Record<string, unknown>;
}

function extractChannels(cfg: Record<string, unknown> | null): ChannelSummary[] {
  if (!cfg) return [];
  const out: ChannelSummary[] = [];

  const bots = Array.isArray(cfg.qq_official_bots) ? cfg.qq_official_bots : [];
  bots.forEach((b: Record<string, unknown>, idx: number) => {
    const subs = ["push_message", "push_blog", "push_x", "push_instagram", "push_tiktok", "push_live", "push_alert"]
      .filter((k) => b[k] !== false)
      .map((k) => k.replace("push_", "").toUpperCase());
    out.push({
      id: `qq-${idx}`,
      name: String(b.remark || b.name || `QQ Official #${idx + 1}`),
      protocol: "QQ_OFFICIAL",
      enabled: b.enabled !== false,
      subscriptions: subs,
    });
  });

  const napcat = Array.isArray(cfg.napcat_targets) ? cfg.napcat_targets : [];
  napcat.forEach((t: Record<string, unknown>, idx: number) => {
    const subs = ["push_message", "push_blog", "push_x", "push_instagram", "push_tiktok", "push_live", "push_alert"]
      .filter((k) => t[k] !== false)
      .map((k) => k.replace("push_", "").toUpperCase());
    out.push({
      id: `napcat-${idx}`,
      name: String(t.remark || t.group_id || t.user_id || `NapCat #${idx + 1}`),
      protocol: "ONEBOT_V11",
      enabled: t.enabled !== false,
      subscriptions: subs,
    });
  });

  const tg = Array.isArray(cfg.telegram_targets) ? cfg.telegram_targets : [];
  tg.forEach((t: Record<string, unknown>, idx: number) => {
    const subs = ["push_message", "push_blog", "push_x", "push_instagram", "push_tiktok", "push_live", "push_alert"]
      .filter((k) => t[k] !== false)
      .map((k) => k.replace("push_", "").toUpperCase());
    out.push({
      id: `tg-${idx}`,
      name: String(t.remark || t.chat_id || `Telegram #${idx + 1}`),
      protocol: "TG_BOT",
      enabled: t.enabled !== false,
      subscriptions: subs,
    });
  });

  return out;
}

export const useAdminStore = defineStore("admin", () => {
  const health = ref<HealthSnapshot | null>(null);
  const config = ref<Record<string, unknown> | null>(null);
  const revision = ref<string>("");
  const channels = ref<ChannelSummary[]>([]);
  const recentLogs = ref<string[]>([]);
  const loading = ref(false);
  const error = ref<string | null>(null);

  const accountCount = computed(() => {
    const acc = config.value?.accounts;
    return acc && typeof acc === "object" ? Object.keys(acc).length : 0;
  });

  const monitorCount = computed(() =>
    Array.isArray(config.value?.monitor) ? config.value.monitor.length : 0,
  );

  function toggleChannelPreview(id: string): void {
    const item = channels.value.find((c) => c.id === id);
    if (item) item.enabled = !item.enabled;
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
        revision.value = cfg.revision ?? "";
        channels.value = extractChannels(cfg.config);
      }
      if (Array.isArray(logsRes?.lines)) {
        recentLogs.value = logsRes.lines;
      }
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
    loading,
    error,
    loadOverview,
    toggleChannelPreview,
  };
});
