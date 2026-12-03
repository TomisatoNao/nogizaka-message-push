<script setup lang="ts">
import { computed } from "vue";
import { ChevronLeft, ChevronRight } from "lucide-vue-next";

const props = defineProps<{
  year: number;
  month: number; // 1..12
  days: Record<string, number>; // YYYY-MM-DD -> count
  selectedDate: string;
  unitLabel?: string;
}>();

const emit = defineEmits<{
  (e: "select", date: string): void;
  (e: "change-month", payload: { year: number; month: number }): void;
}>();

const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

const cells = computed(() => {
  const firstDay = new Date(props.year, props.month - 1, 1).getDay();
  const daysInMonth = new Date(props.year, props.month, 0).getDate();
  const ym = `${props.year}-${String(props.month).padStart(2, "0")}`;
  const out: Array<{ key: string; dayNum: number | null; dateStr: string; count: number }> = [];
  for (let i = 0; i < firstDay; i += 1) {
    out.push({ key: `pad-${i}`, dayNum: null, dateStr: "", count: 0 });
  }
  for (let d = 1; d <= daysInMonth; d += 1) {
    const dateStr = `${ym}-${String(d).padStart(2, "0")}`;
    out.push({
      key: dateStr,
      dayNum: d,
      dateStr,
      count: Number(props.days[dateStr] || 0),
    });
  }
  return out;
});

const monthTotal = computed(() =>
  cells.value.reduce((acc, c) => acc + c.count, 0),
);

function stepMonth(delta: number) {
  let y = props.year;
  let m = props.month + delta;
  if (m < 1) {
    m = 12;
    y -= 1;
  } else if (m > 12) {
    m = 1;
    y += 1;
  }
  emit("change-month", { year: y, month: m });
}
</script>

<template>
  <div
    class="w-full max-w-[calc(100vw-32px)] sm:w-72 p-3 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-xl space-y-2 text-xs"
    style="border-radius: var(--skin-radius-sm);"
  >
    <div class="flex items-center justify-between gap-2">
      <button
        type="button"
        class="inline-flex items-center justify-center min-w-[40px] min-h-[40px] md:min-w-0 md:min-h-0 p-1.5 md:p-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:opacity-80"
        style="border-radius: var(--skin-radius-sm);"
        aria-label="上个月"
        @click="stepMonth(-1)"
      >
        <ChevronLeft class="w-4 h-4 md:w-3.5 md:h-3.5" />
      </button>
      <span class="font-semibold font-mono tabular-nums">{{ year }} 年 {{ month }} 月</span>
      <button
        type="button"
        class="inline-flex items-center justify-center min-w-[40px] min-h-[40px] md:min-w-0 md:min-h-0 p-1.5 md:p-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:opacity-80"
        style="border-radius: var(--skin-radius-sm);"
        aria-label="下个月"
        @click="stepMonth(1)"
      >
        <ChevronRight class="w-4 h-4 md:w-3.5 md:h-3.5" />
      </button>
    </div>

    <div class="grid grid-cols-7 gap-1 text-center text-[10px] text-[var(--skin-muted)]">
      <div v-for="w in WEEKDAYS" :key="w">{{ w }}</div>
    </div>

    <div class="grid grid-cols-7 gap-1 text-center">
      <template v-for="c in cells" :key="c.key">
        <div v-if="c.dayNum === null" class="min-h-[40px] md:h-8"></div>
        <button
          v-else
          type="button"
          class="min-h-[40px] md:min-h-0 md:h-8 flex flex-col items-center justify-center leading-none border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="
            selectedDate === c.dateStr
              ? 'bg-[var(--skin-accent)] text-white border-transparent font-semibold'
              : c.count > 0
                ? 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)]'
                : 'border-transparent text-[var(--skin-muted)] opacity-45'
          "
          :disabled="c.count === 0 && selectedDate !== c.dateStr"
          :title="c.count > 0 ? `${c.dateStr} · ${c.count} ${unitLabel || '条'}` : c.dateStr"
          @click="emit('select', selectedDate === c.dateStr ? '' : c.dateStr)"
        >
          <span class="text-[11px]">{{ c.dayNum }}</span>
          <span v-if="c.count > 0" class="text-[9px] font-mono opacity-80">{{ c.count }}</span>
        </button>
      </template>
    </div>

    <div class="pt-1 border-t border-[var(--skin-border)] flex items-center justify-between text-[10px] text-[var(--skin-muted)]">
      <span>本月 {{ monthTotal }} {{ unitLabel || "条" }}</span>
      <button
        v-if="selectedDate"
        type="button"
        class="underline text-[var(--skin-accent)]"
        @click="emit('select', '')"
      >
        清除日期
      </button>
    </div>
  </div>
</template>
