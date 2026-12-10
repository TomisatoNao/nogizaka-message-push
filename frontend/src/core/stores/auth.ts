import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { apiRequest } from "@/core/api/client";
import type { components as ApiComponents } from "@/core/api/openapi.generated";

type ApiSchemas = ApiComponents["schemas"];

export type AuthUser = ApiSchemas["AuthUserInfo"];
type AuthMeResponse = ApiSchemas["AuthMeResponse"];

export const useAuthStore = defineStore("auth", () => {
  const authEnabled = ref<boolean>(false);
  const archivePublic = ref<boolean>(false);
  const user = ref<AuthUser | null>(null);
  const capabilities = ref<string[]>([]);
  const loaded = ref<boolean>(false);
  const loading = ref<boolean>(false);
  let requestVersion = 0;
  let inflight: Promise<void> | null = null;

  const isLoggedIn = computed(() => Boolean(user.value?.username));
  const isAdmin = computed(
    () => !authEnabled.value || user.value?.role === "admin",
  );
  const canAccessArchive = computed(
    () => !authEnabled.value || archivePublic.value || isLoggedIn.value,
  );
  const canTranslateBlog = computed(
    () =>
      isAdmin.value ||
      capabilities.value.includes("archive.blog.translate") ||
      Boolean(user.value?.capabilities?.includes("archive.blog.translate")),
  );

  async function fetchMe(): Promise<void> {
    if (inflight) return inflight;
    const ver = ++requestVersion;
    loading.value = true;
    inflight = (async () => {
      try {
        let data = await apiRequest<AuthMeResponse>("/api/auth/me");
        if (ver !== requestVersion) return;
        if (data.auth_enabled && !data.user && data.refresh_available) {
          try {
            await apiRequest("/api/auth/refresh", { method: "POST", skipAuthRefresh: true });
            data = await apiRequest<AuthMeResponse>("/api/auth/me");
            if (ver !== requestVersion) return;
          } catch {
            // Refresh failed; keep unauthenticated state.
          }
        }
        authEnabled.value = Boolean(data.auth_enabled);
        archivePublic.value = Boolean(data.archive_public);
        user.value = data.user ?? null;
        capabilities.value = Array.isArray(data.capabilities)
          ? data.capabilities
          : Array.isArray(data.user?.capabilities)
            ? data.user.capabilities
            : [];
        loaded.value = true;
      } catch {
        if (ver !== requestVersion) return;
        user.value = null;
        capabilities.value = [];
        loaded.value = true;
      } finally {
        if (ver === requestVersion) loading.value = false;
        inflight = null;
      }
    })();
    return inflight;
  }

  async function logout(): Promise<boolean> {
    requestVersion += 1;
    user.value = null;
    capabilities.value = [];
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
      return true;
    } catch {
      return false;
    }
  }

  return {
    authEnabled,
    archivePublic,
    user,
    capabilities,
    loaded,
    loading,
    isLoggedIn,
    isAdmin,
    canAccessArchive,
    canTranslateBlog,
    fetchMe,
    logout,
  };
});
