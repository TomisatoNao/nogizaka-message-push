<script setup lang="ts">
import { computed } from "vue";
import { Calendar, X } from "lucide-vue-next";
import { useArchiveStore } from "@/core/stores/archive";

const store = useArchiveStore();

const availableDates = computed(() => {
  const set = new Set<string>();
  for (const m of store.messages) {
    const raw = (m.published_at ?? "").trim();
    if (/^\d{4}-\d{2}-\d{2}/.test(raw)) {
      set.add(raw.slice(0, 10));
    }
  }
  return Array.from(set).sort().reverse();
});
</script>

<template>
  <div v-if="availableDates.length" class="flex flex-wrap items-center gap-1.5 text-xs">
    <span class="inline-flex items-center gap-1 text-[11px] text-[var(--skin-muted)] font-mono">
      <Calendar class="w-3.5 h-3.5" />
      日期:
    </span>
    <button
      v-for="d in availableDates.slice(0, 6)"
      :key="d"
      type="button"
      class="px-2 py-0.5 font-mono text-[11px] border transition"
      style="border-radius: var(--skin-radius-sm);"
      :class="store.selectedDate === d ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
      @click="store.selectedDate = store.selectedDate === d ? '' : d"
    >
      {{ d.slice(5) }}
    </button>
    <button
      v-if="store.selectedDate"
      type="button"
      class="p-0.5 text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
      aria-label="清除日期筛选"
      @click="store.selectedDate = ''"
    >
      <X class="w-3 h-3" />
    </button>
  </div>
</template>
