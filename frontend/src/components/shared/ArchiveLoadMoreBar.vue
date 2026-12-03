<script setup lang="ts">
import { useArchiveStore } from "@/core/stores/archive";

const store = useArchiveStore();
</script>

<template>
  <div v-if="store.hasMore[store.section] && !store.loading" class="pt-6 flex justify-center">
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
