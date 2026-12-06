<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Search, WifiOff } from "lucide-vue-next";
import SkinSlot from "@/skins/SkinSlot.vue";
import ArchiveLightbox from "@/components/shared/ArchiveLightbox.vue";
import BlogReaderModal from "@/components/shared/BlogReaderModal.vue";
import ArchiveLoadMoreBar from "@/components/shared/ArchiveLoadMoreBar.vue";
import ArchiveGlobalSearchModal from "@/components/shared/ArchiveGlobalSearchModal.vue";
import { useArchiveStore } from "@/core/stores/archive";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";

const archiveStore = useArchiveStore();
const authStore = useAuthStore();
const skinStore = useSkinStore();
const isSakamichiSkin = computed(() => skinStore.activeSkinId === "sakamichi");
const isScrolling = ref(false);
let scrollIdleTimer: ReturnType<typeof setTimeout> | null = null;

function scrollStorageKey(sec: string, member: string) {
  return `sakamichi_v2_scroll_${sec}_${member || "all"}`;
}

function saveScroll(sec: string, member: string) {
  try {
    sessionStorage.setItem(scrollStorageKey(sec, member), String(window.scrollY || 0));
  } catch {
    // Ignore storage errors.
  }
}

async function restoreScroll(sec: string, member: string) {
  await nextTick();
  try {
    const saved = Number(sessionStorage.getItem(scrollStorageKey(sec, member)) || "0");
    if (saved > 0) {
      window.scrollTo({ top: saved, behavior: "instant" as ScrollBehavior });
    }
  } catch {
    // Ignore storage errors.
  }
}

watch(
  () => [archiveStore.section, archiveStore.selectedMember] as const,
  ([newSec, newMem], [oldSec, oldMem]) => {
    if (oldSec) saveScroll(oldSec, oldMem);
    restoreScroll(newSec, newMem);
  },
);

function onKeydown(e: KeyboardEvent) {
  if (isSakamichiSkin.value) return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    archiveStore.searchModalOpen = !archiveStore.searchModalOpen;
  }
}

function onScroll() {
  saveScroll(archiveStore.section, archiveStore.selectedMember);
  isScrolling.value = true;
  if (scrollIdleTimer) clearTimeout(scrollIdleTimer);
  scrollIdleTimer = setTimeout(() => {
    isScrolling.value = false;
  }, 260);
}

onMounted(async () => {
  window.addEventListener("keydown", onKeydown);
  window.addEventListener("scroll", onScroll, { passive: true });
  archiveStore.section = "home";
  const urlSkin = new URLSearchParams(window.location.search).get("skin");
  if (urlSkin === "sakamichi" || urlSkin === "editorial") {
    await skinStore.applySkin(urlSkin);
  }
  await skinStore.setSurface("archive");
  if (!isSakamichiSkin.value) {
    await archiveStore.loadHome(authStore.user?.username || "anon");
  }
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
  window.removeEventListener("scroll", onScroll);
  if (scrollIdleTimer) clearTimeout(scrollIdleTimer);
});
</script>

<template>
  <SkinSlot name="ArchiveShell">
    <div
      v-if="!isSakamichiSkin && archiveStore.offlineNotice"
      class="mb-3 px-3 py-2 text-xs border border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-300 flex items-center gap-2"
      style="border-radius: var(--skin-radius-sm);"
    >
      <WifiOff class="w-3.5 h-3.5 shrink-0" />
      <span>{{ archiveStore.offlineNotice }}</span>
    </div>
    <SkinSlot name="ArchiveBody" />
    <ArchiveLoadMoreBar v-if="!isSakamichiSkin" />
  </SkinSlot>

  <template v-if="!isSakamichiSkin">
    <!-- Sole Global FTS5 Search Entry (mobile & desktop unified; z-30 so sheets/modals cover it; 12px below Back-to-Top) -->
    <button
      type="button"
      class="inline-flex fixed right-4 md:right-5 z-30 items-center justify-center gap-1.5 min-h-[40px] min-w-[40px] px-3 py-2 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] shadow-md transition-all duration-200"
      :class="isScrolling ? 'opacity-40 scale-90' : 'opacity-100 scale-100'"
      style="border-radius: var(--skin-radius-sm); bottom: calc(16px + env(safe-area-inset-bottom, 0px));"
      title="全站消息与博客全文搜索 (Ctrl+K)"
      aria-label="全站全文搜索"
      @click="archiveStore.searchModalOpen = true"
    >
      <Search class="w-4 h-4 md:w-3.5 md:h-3.5" />
      <span class="hidden sm:inline">全文搜索</span>
      <kbd class="hidden sm:inline text-[10px] text-[var(--skin-muted)] font-mono">⌘K</kbd>
    </button>

    <ArchiveGlobalSearchModal />
    <ArchiveLightbox />
    <BlogReaderModal />
    <div
      v-if="archiveStore.toastMessage"
      class="fixed left-1/2 -translate-x-1/2 z-50 px-4 py-2 text-xs bg-black/85 text-white rounded-full shadow-lg"
      style="bottom: calc(1.25rem + env(safe-area-inset-bottom, 0px));"
    >
      {{ archiveStore.toastMessage }}
    </div>
  </template>
</template>
