import { defineStore } from "pinia";
import { ref } from "vue";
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

export interface AdminConfigResponse {
  ok: boolean;
  revision?: string;
  config?: Record<string, unknown>;
}

export const useAdminStore = defineStore("admin", () => {
  const health = ref<HealthSnapshot | null>(null);
  const config = ref<Record<string, unknown> | null>(null);
  const revision = ref<string>("");
  const loading = ref(false);
  const error = ref<string | null>(null);

  async function loadOverview(): Promise<void> {
    loading.value = true;
    error.value = null;
    try {
      const [h, cfg] = await Promise.all([
        apiRequest<HealthSnapshot>("/api/health"),
        apiRequest<AdminConfigResponse>("/api/config").catch(() => null),
      ]);
      health.value = h;
      if (cfg?.config) {
        config.value = cfg.config;
        revision.value = cfg.revision ?? "";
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
    loading,
    error,
    loadOverview,
  };
});
