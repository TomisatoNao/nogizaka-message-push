<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Calendar, Star, Tag, X, ArrowUpDown } from "lucide-vue-next";
import ArchiveCalendarGrid from "@/components/shared/ArchiveCalendarGrid.vue";
import { useArchiveStore } from "@/core/stores/archive";

withDefaults(
  defineProps<{
    drawerMode?: boolean;
  }>(),
  {
    drawerMode: false,
  },
);

const store = useArchiveStore();
const calendarOpen = ref(false);
const calWrapEl = ref<HTMLElement | null>(null);

function onDocClick(e: MouseEvent) {
  if (calendarOpen.value && calWrapEl.value && !calWrapEl.value.contains(e.target as Node)) {
    calendarOpen.value = false;
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && calendarOpen.value) {
    calendarOpen.value = false;
  }
}

onMounted(() => {
  document.addEventListener("click", onDocClick);
  document.addEventListener("keydown", onKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener("click", onDocClick);
  document.removeEventListener("keydown", onKeydown);
});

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

const activeYearMonth = computed(() => {
  if (store.selectedMonth && store.selectedMonth.includes("-")) {
    const [y, m] = store.selectedMonth.split("-").map(Number);
    if (y > 2000 && m >= 1 && m <= 12) return { year: y, month: m };
  }
  const now = new Date();
  return { year: now.getFullYear(), month: now.getMonth() + 1 };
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

function handleDaySelect(day: string) {
  store.selectedDate = day;
  calendarOpen.value = false;
}

async function handleMonthChange(payload: { year: number; month: number }) {
  const ym = `${payload.year}-${String(payload.month).padStart(2, "0")}`;
  await store.selectMonth(ym);
}
</script>

<template>
  <!-- Mobile Bottom-Sheet Grouped Layout (unified design system with GalleryFilterBar) -->
  <div v-if="drawerMode" ref="calWrapEl" class="space-y-4 text-xs">
    <div class="space-y-2">
      <div class="text-[11px] font-medium text-[var(--skin-muted)] tracking-wider">月份</div>
      <div class="flex items-center gap-2">
        <select
          v-if="monthOptions.length"
          :value="store.selectedMonth"
          class="flex-1 min-w-0 min-h-[38px] px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
          style="border-radius: var(--skin-radius-sm);"
          @change="store.selectMonth(($event.target as HTMLSelectElement).value)"
        >
          <option v-for="m in monthOptions" :key="m.ym" :value="m.ym">{{ m.label }}</option>
        </select>
        <div v-if="store.selectedMember" class="relative inline-flex items-center gap-1 shrink-0">
          <button
            type="button"
            class="inline-flex items-center gap-1.5 min-h-[38px] px-3 py-1.5 border transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="calendarOpen || store.selectedDate ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
            @click="calendarOpen = !calendarOpen"
          >
            <Calendar class="w-3.5 h-3.5" />
            <span>{{ store.selectedDate || "月历定位" }}</span>
          </button>
          <button
            v-if="store.selectedDate"
            type="button"
            class="min-w-[36px] min-h-[36px] inline-flex items-center justify-center text-[var(--skin-muted)]"
            aria-label="清除日期筛选"
            @click="store.selectedDate = ''"
          >
            <X class="w-3.5 h-3.5" />
          </button>
          <div
            v-if="calendarOpen"
            class="fixed inset-0 z-[70] bg-black/50 flex items-center justify-center p-4"
            @click.self="calendarOpen = false"
          >
            <ArchiveCalendarGrid
              :year="activeYearMonth.year"
              :month="activeYearMonth.month"
              :days="store.calendarDays"
              :selected-date="store.selectedDate"
              unit-label="条"
              @select="handleDaySelect"
              @change-month="handleMonthChange"
            />
          </div>
        </div>
      </div>
    </div>

    <div class="space-y-2">
      <div class="text-[11px] font-medium text-[var(--skin-muted)] tracking-wider">类型</div>
      <div class="grid grid-cols-5 gap-1.5">
        <button
          v-for="opt in TYPE_OPTIONS"
          :key="opt.id"
          type="button"
          class="min-h-[38px] px-1.5 py-1.5 border text-center transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.messageType === opt.id ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
          @click="setType(opt.id)"
        >
          {{ opt.label }}
        </button>
      </div>
    </div>

    <div class="space-y-2">
      <div class="text-[11px] font-medium text-[var(--skin-muted)] tracking-wider">排序与收藏</div>
      <div class="grid grid-cols-3 gap-2">
        <button
          type="button"
          class="min-h-[38px] inline-flex items-center justify-center gap-1 px-2 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]"
          style="border-radius: var(--skin-radius-sm);"
          @click="toggleOrder"
        >
          <ArrowUpDown class="w-3.5 h-3.5 shrink-0" />
          <span>{{ store.messageOrder === "desc" ? "最新优先" : "最早优先" }}</span>
        </button>
        <button
          type="button"
          class="min-h-[38px] inline-flex items-center justify-center gap-1 px-2 py-1.5 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.starredOnly ? 'bg-amber-500/15 border-amber-500/50 text-amber-500 font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
          @click="toggleStarredOnly"
        >
          <Star class="w-3.5 h-3.5 shrink-0" :fill="store.starredOnly ? 'currentColor' : 'none'" />
          <span>仅看收藏</span>
        </button>
        <button
          type="button"
          class="min-h-[38px] inline-flex items-center justify-center gap-1 px-2 py-1.5 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.showAutoTags ? 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]' : 'border-[var(--skin-accent)] text-[var(--skin-accent)] bg-[var(--skin-surface-2)]'"
          @click="store.showAutoTags = !store.showAutoTags"
        >
          <Tag class="w-3.5 h-3.5 shrink-0" />
          <span>{{ store.showAutoTags ? "显示标签" : "隐藏标签" }}</span>
        </button>
      </div>
    </div>
  </div>

  <!-- Desktop Inline Layout (> 768px preserved unchanged) -->
  <div v-else ref="calWrapEl" class="relative flex flex-wrap items-center justify-between gap-2 text-xs">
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

      <!-- Standard 7-col Calendar Popover Trigger -->
      <div v-if="store.selectedMember" class="relative inline-flex items-center gap-1">
        <button
          type="button"
          class="inline-flex items-center gap-1 px-2 py-1 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="calendarOpen || store.selectedDate ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          @click="calendarOpen = !calendarOpen"
        >
          <Calendar class="w-3.5 h-3.5" />
          <span>{{ store.selectedDate || "月历定位" }}</span>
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

        <div
          v-if="calendarOpen"
          class="fixed inset-0 z-50 bg-black/45 flex items-center justify-center p-4 md:p-0 md:bg-transparent md:block md:inset-auto md:absolute md:left-0 md:top-full md:mt-2"
          @click.self="calendarOpen = false"
        >
          <ArchiveCalendarGrid
            :year="activeYearMonth.year"
            :month="activeYearMonth.month"
            :days="store.calendarDays"
            :selected-date="store.selectedDate"
            unit-label="条"
            @select="handleDaySelect"
            @change-month="handleMonthChange"
          />
        </div>
      </div>

      <!-- Message Type Filter Chips (single horizontal scroll row on mobile) -->
      <div class="flex flex-nowrap md:flex-wrap items-center gap-1 overflow-x-auto no-scrollbar max-w-full">
        <button
          v-for="opt in TYPE_OPTIONS"
          :key="opt.id"
          type="button"
          class="shrink-0 whitespace-nowrap min-h-[36px] md:min-h-0 px-2.5 py-1 md:py-0.5 border text-[11px] transition"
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
</template>
