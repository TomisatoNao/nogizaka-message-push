import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { apiRequest } from "@/core/api/client";

export interface AuthUser {
  username: string;
  role: "admin" | "user" | string;
}

interface AuthMeResponse {
  ok: boolean;
  auth_enabled?: boolean;
  user?: AuthUser | null;
}

export const useAuthStore = defineStore("auth", () => {
  const authEnabled = ref<boolean>(false);
  const user = ref<AuthUser | null>(null);
  const loaded = ref<boolean>(false);
  const loading = ref<boolean>(false);
  let requestVersion = 0;

  const isLoggedIn = computed(() => Boolean(user.value?.username));
  const isAdmin = computed(
    () => !authEnabled.value || user.value?.role === "admin",
  );

  async function fetchMe(): Promise<void> {
    const ver = ++requestVersion;
    loading.value = true;
    try {
      const data = await apiRequest<AuthMeResponse>("/api/auth/me");
      if (ver !== requestVersion) return;
      authEnabled.value = Boolean(data.auth_enabled);
      user.value = data.user ?? null;
      loaded.value = true;
    } catch {
      if (ver !== requestVersion) return;
      user.value = null;
      loaded.value = true;
    } finally {
      if (ver === requestVersion) loading.value = false;
    }
  }

  async function logout(): Promise<boolean> {
    requestVersion += 1;
    user.value = null;
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
      return true;
    } catch {
      return false;
    }
  }

  return {
    authEnabled,
    user,
    loaded,
    loading,
    isLoggedIn,
    isAdmin,
    fetchMe,
    logout,
  };
});
