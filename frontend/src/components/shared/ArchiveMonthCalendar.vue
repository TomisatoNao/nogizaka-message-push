<script setup lang="ts">
import { computed } from "vue";
import { Calendar, Star, Tag, X } from "lucide-vue-next";
import { useArchiveStore } from "@/core/stores/archive";

const store = useArchiveStore();

const monthOptions = computed(() =>
  store.months.map((m) => ({
    ym: `${m.year}-${String(m.month).padStart(2, "0")}`,
    label: `${m.year}/${String(m.month).padStart(2, "0")} (${m.count})`,
  })),
);

const activeDays = computed(() =>
  Object.entries(store.calendarDays)
    .filter(([, cnt]) => cnt > 0)
    .sort((a, b) => a[0].localeCompare(b[0])),
);

async function toggleStarredOnly() {
  store.starredOnly = !store.starredOnly;
  await store.loadSection("messages");
}
</script>

<template>
  <div class="flex flex-wrap items-center justify-between gap-2.5 text-xs">
    <div class="flex flex-wrap items-center gap-2">
      <!-- Month Picker -->
      <select
        v-if="monthOptions.length"
        :value="store.selectedMonth"
        class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[11px]"
        style="border-radius: var(--skin-radius-sm);"
        @change="store.selectMonth(($event.target as HTMLSelectElement).value)"
      >
        <option v-for="m in monthOptions" :key="m.ym" :value="m.ym">{{ m.label }}</option>
      </select>

      <!-- Calendar Heatmap Days -->
      <div v-if="activeDays.length" class="flex flex-wrap items-center gap-1">
        <Calendar class="w-3.5 h-3.5 text-[var(--skin-muted)]" />
        <button
          v-for="[day, cnt] in activeDays"
          :key="day"
          type="button"
          class="px-1.5 py-0.5 font-mono text-[10px] border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.selectedDate === day ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          :title="`${day} · ${cnt} 条`"
          @click="store.selectedDate = store.selectedDate === day ? '' : day"
        >
          {{ day.slice(8) }}
        </button>
        <button
          v-if="store.selectedDate"
          type="button"
          class="p-0.5 text-[var(--skin-muted)]"
          aria-label="清除日期"
          @click="store.selectedDate = ''"
        >
          <X class="w-3 h-3" />
        </button>
      </div>
    </div>

    <div class="flex items-center gap-2">
      <button
        type="button"
        class="inline-flex items-center gap-1 px-2.5 py-1 border transition"
        style="border-radius: var(--skin-radius-sm);"
        :class="store.starredOnly ? 'bg-amber-500/15 border-amber-500/50 text-amber-500' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
        @click="toggleStarredOnly"
      >
        <Star class="w-3.5 h-3.5" :fill="store.starredOnly ? 'currentColor' : 'none'" />
        <span>仅看收藏</span>
      </button>
      <button
        type="button"
        class="inline-flex items-center gap-1 px-2.5 py-1 border transition"
        style="border-radius: var(--skin-radius-sm);"
        :class="store.showAutoTags ? 'border-[var(--skin-border)] text-[var(--skin-text)]' : 'border-[var(--skin-border)] text-[var(--skin-muted)] opacity-60'"
        @click="store.showAutoTags = !store.showAutoTags"
      >
        <Tag class="w-3.5 h-3.5" />
        <span>标签</span>
      </button>
    </div>
  </div>
</template>
