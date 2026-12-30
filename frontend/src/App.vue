<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterView } from "vue-router";
import GlobalCommandPalette from "@/components/shared/GlobalCommandPalette.vue";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";

const authStore = useAuthStore();
const skinStore = useSkinStore();
const previewBannerRef = ref<HTMLElement | null>(null);

function syncPreviewBannerOffset() {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  if (skinStore.isPreviewing) {
    root.classList.add("sk-has-preview-banner");
    const h = previewBannerRef.value?.offsetHeight || 40;
    root.style.setProperty("--preview-banner-h", `${h}px`);
  } else {
    root.classList.remove("sk-has-preview-banner");
    root.style.removeProperty("--preview-banner-h");
  }
}

watch(
  () => skinStore.isPreviewing,
  () => {
    void nextTick(() => syncPreviewBannerOffset());
  },
  { immediate: true },
);

onMounted(async () => {
  window.addEventListener("resize", syncPreviewBannerOffset, { passive: true });
  syncPreviewBannerOffset();
  if (
    (import.meta.env.DEV || import.meta.env.VITE_PROTOTYPE_MODE === "1") &&
    typeof window !== "undefined" &&
    window.location.pathname === "/__prototype"
  ) {
    return;
  }
  await Promise.all([skinStore.loadServerThemes(), authStore.fetchMe()]);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", syncPreviewBannerOffset);
  if (typeof document !== "undefined") {
    document.documentElement.classList.remove("sk-has-preview-banner");
    document.documentElement.style.removeProperty("--preview-banner-h");
  }
});
</script>

<template>
  <div
    v-if="skinStore.isPreviewing"
    ref="previewBannerRef"
    class="sticky top-0 z-[52] w-full border-b border-[var(--skin-border)] bg-[var(--skin-accent)] text-xs px-4 py-2 flex flex-wrap items-center justify-between gap-2"
    style="color: var(--skin-accent-fg, #fff);"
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
        class="px-2.5 py-1 border border-current/45 hover:bg-black/10 transition"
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
