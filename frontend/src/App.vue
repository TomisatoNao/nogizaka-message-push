<script setup lang="ts">
import { onMounted } from "vue";
import { RouterView } from "vue-router";
import GlobalCommandPalette from "@/components/shared/GlobalCommandPalette.vue";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";

const authStore = useAuthStore();
const skinStore = useSkinStore();

onMounted(async () => {
  if (
    (import.meta.env.DEV || import.meta.env.VITE_PROTOTYPE_MODE === "1") &&
    typeof window !== "undefined" &&
    window.location.pathname === "/__prototype"
  ) {
    return;
  }
  await Promise.all([skinStore.loadServerThemes(), authStore.fetchMe()]);
});
</script>

<template>
  <div
    v-if="skinStore.isPreviewing"
    class="sticky top-0 z-50 w-full border-b border-[var(--skin-border)] bg-[var(--skin-accent)] text-white text-xs px-4 py-2 flex flex-wrap items-center justify-between gap-2"
  >
    <div class="min-w-0 truncate">
      正在本地预览主题：<strong>{{ skinStore.activeThemeItem?.name ?? skinStore.previewThemeId }}</strong>（仅当前浏览器可见，不影响其他访客）
    </div>
    <div class="flex items-center gap-2 shrink-0">
      <button
        v-if="authStore.isAdmin && skinStore.previewThemeId"
        type="button"
        class="px-2.5 py-1 bg-white text-black font-medium hover:opacity-90 transition disabled:opacity-50"
        style="border-radius: var(--skin-radius-sm);"
        :disabled="skinStore.busy"
        @click="skinStore.activateTheme(skinStore.previewThemeId)"
      >
        全站启用
      </button>
      <button
        type="button"
        class="px-2.5 py-1 border border-white/50 text-white hover:bg-white/15 transition"
        style="border-radius: var(--skin-radius-sm);"
        @click="skinStore.exitPreview()"
      >
        退出预览
      </button>
    </div>
  </div>
  <RouterView />
  <GlobalCommandPalette />
</template>
