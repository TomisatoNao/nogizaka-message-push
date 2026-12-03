<script setup lang="ts">
import { computed, ref } from "vue";
import { Calendar, Star, Tag, X, ArrowUpDown } from "lucide-vue-next";
import { useArchiveStore } from "@/core/stores/archive";

const store = useArchiveStore();
const calendarOpen = ref(false);

const TYPE_OPTIONS: Array<{ id: "" | "text" | "picture" | "voice" | "video"; label: string }> = [
  { id: "", label: "全部" },
  { id: "text", label: "文字" },
  { id: "picture", label: "图片" },
  { id: "voice", label: "语音" },
  { id: "video", label: "视频" },
];

const monthOptions = computed(() =>
  store.months.map((m) => ({
    ym: `${m.year}-${String(m.month).padStart(2, "0")}`,
    label: `${m.year}/${String(m.month).padStart(2, "0")} (${m.count})`,
  })),
);

// Only show days belonging to the currently selected YYYY-MM month (max 31 days)
const activeDays = computed(() => {
  const ym = store.selectedMonth;
  return Object.entries(store.calendarDays)
    .filter(([day, cnt]) => cnt > 0 && (!ym || day.startsWith(ym)))
    .sort((a, b) => a[0].localeCompare(b[0]))
    .slice(0, 31);
});

async function setType(t: "" | "text" | "picture" | "voice" | "video") {
  store.messageType = t;
  await store.loadSection("messages");
}

async function toggleOrder() {
  store.messageOrder = store.messageOrder === "desc" ? "asc" : "desc";
  await store.loadSection("messages");
}

async function toggleStarredOnly() {
  store.starredOnly = !store.starredOnly;
  await store.loadSection("messages");
}

function selectDay(day: string) {
  store.selectedDate = store.selectedDate === day ? "" : day;
  calendarOpen.value = false;
}
</script>

<template>
  <div class="space-y-2 text-xs">
    <div class="flex flex-wrap items-center justify-between gap-2">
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

        <!-- Collapsible Calendar Button -->
        <button
          v-if="activeDays.length"
          type="button"
          class="inline-flex items-center gap-1 px-2 py-1 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="calendarOpen || store.selectedDate ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          @click="calendarOpen = !calendarOpen"
        >
          <Calendar class="w-3.5 h-3.5" />
          <span>{{ store.selectedDate || `本月日历 (${activeDays.length}天)` }}</span>
        </button>
        <button
          v-if="store.selectedDate"
          type="button"
          class="p-1 text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
          aria-label="清除日期筛选"
          @click="store.selectedDate = ''"
        >
          <X class="w-3.5 h-3.5" />
        </button>

        <!-- Message Type Filter Chips -->
        <div class="flex flex-wrap items-center gap-1">
          <button
            v-for="opt in TYPE_OPTIONS"
            :key="opt.id"
            type="button"
            class="px-2 py-0.5 border text-[11px] transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="store.messageType === opt.id ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            @click="setType(opt.id)"
          >
            {{ opt.label }}
          </button>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
          style="border-radius: var(--skin-radius-sm);"
          @click="toggleOrder"
        >
          <ArrowUpDown class="w-3 h-3" />
          <span>{{ store.messageOrder === "desc" ? "最新优先" : "最早优先" }}</span>
        </button>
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

    <!-- Collapsible Month Day Grid (max 31 days for active month) -->
    <div
      v-if="calendarOpen && activeDays.length"
      class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap gap-1.5"
      style="border-radius: var(--skin-radius-sm);"
    >
      <button
        v-for="[day, cnt] in activeDays"
        :key="day"
        type="button"
        class="px-2 py-1 font-mono text-[11px] border transition"
        style="border-radius: var(--skin-radius-sm);"
        :class="store.selectedDate === day ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
        :title="`${day} · ${cnt} 条消息`"
        @click="selectDay(day)"
      >
        {{ day.slice(8) }}日 ({{ cnt }})
      </button>
    </div>
  </div>
</template>
