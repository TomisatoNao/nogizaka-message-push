<script setup lang="ts">
import { computed } from "vue";
import { useArchiveStore } from "@/core/stores/archive";

const store = useArchiveStore();

const currentCount = computed(() => {
  if (store.section === "messages") return store.filteredMessages.length;
  if (store.section === "blogs") return store.filteredBlogs.length;
  if (store.section === "gallery") return store.filteredGallery.length;
  return 0;
});
</script>

<template>
  <div
    v-if="store.hasMore[store.section] && !store.loading && currentCount > 0"
    class="pt-6 flex justify-center"
  >
    <button
      type="button"
      class="px-5 py-2 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:opacity-85 transition disabled:opacity-50"
      style="border-radius: var(--skin-radius-sm);"
      :disabled="store.loadingMore"
      @click="store.loadMore()"
    >
      {{ store.loadingMore ? "加载中..." : "加载更多 ↓" }}
    </button>
  </div>
</template>
