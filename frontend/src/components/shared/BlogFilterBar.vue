<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Calendar, X } from "lucide-vue-next";
import ArchiveCalendarGrid from "@/components/shared/ArchiveCalendarGrid.vue";
import GroupedMemberSelect, { type GroupedMemberOption } from "@/components/shared/GroupedMemberSelect.vue";
import { groupDotColor, useArchiveStore, type SakaGroupFilter } from "@/core/stores/archive";

const store = useArchiveStore();
const calOpen = ref(false);
const calWrapEl = ref<HTMLElement | null>(null);

function onDocClick(e: MouseEvent) {
  if (calOpen.value && calWrapEl.value && !calWrapEl.value.contains(e.target as Node)) {
    calOpen.value = false;
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && calOpen.value) {
    calOpen.value = false;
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

const GROUP_PILLS: Array<{ id: SakaGroupFilter; label: string }> = [
  { id: "nogizaka", label: "乃木坂46" },
  { id: "sakurazaka", label: "櫻坂46" },
  { id: "hinatazaka", label: "日向坂46" },
];

function formatCompact(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}

const NON_PERSONAL_AUTHOR_RE = /(期生|スタッフ|ポカ|運営|公式|リレー|新参者|ブログ|事務局|staff)/i;

const blogAuthorOptions = computed<GroupedMemberOption[]>(() =>
  store.blogAuthorItems.map((it) => ({
    value: it.name,
    label: it.name,
    group: it.group,
    count: it.total,
    countUnit: " 篇",
    avatar: it.avatar,
    isSpecial: NON_PERSONAL_AUTHOR_RE.test(it.name),
  })),
);

const displayTotal = computed(() => {
  if (store.blogDate || store.searchQuery.trim()) return store.filteredBlogs.length;
  return store.blogTotalCount || store.filteredBlogs.length;
});

async function pickGroup(id: SakaGroupFilter) {
  store.groupFilter = store.groupFilter === id ? "all" : id;
  store.blogAuthor = "";
  store.blogDate = "";
  await store.loadSection("blogs");
}

function selectBlogDay(day: string) {
  store.blogDate = day;
  calOpen.value = false;
}
</script>

<template>
  <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
    <div class="flex flex-wrap items-center gap-2">
      <!-- Group Pills with Real Counts -->
      <div class="flex flex-wrap items-center gap-1.5">
        <button
          v-for="g in GROUP_PILLS"
          :key="g.id"
          type="button"
          class="inline-flex items-center gap-1.5 px-2.5 py-1 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.groupFilter === g.id ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          @click="pickGroup(g.id)"
        >
          <span class="w-1.5 h-1.5 rounded-full" :style="{ background: store.groupFilter === g.id ? '#fff' : groupDotColor(g.id) }"></span>
          <span>{{ g.label }}</span>
          <span v-if="store.blogGroupCounts[g.id]" class="font-mono text-[10px] opacity-80">
            {{ formatCompact(store.blogGroupCounts[g.id]) }}
          </span>
        </button>
      </div>

      <!-- Grouped Collapsible Author Select (V1 parity: 组合 → 期别 → 五十音) -->
      <GroupedMemberSelect
        v-if="blogAuthorOptions.length"
        v-model="store.blogAuthor"
        :options="blogAuthorOptions"
        all-label="全部作者"
        count-unit=" 篇"
        @change="store.blogDate = ''; store.loadSection('blogs')"
      />

      <!-- Standard 7-col Blog Calendar Popover -->
      <div ref="calWrapEl" class="relative inline-flex items-center gap-1">
        <button
          type="button"
          class="inline-flex items-center gap-1 px-2.5 py-1 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="calOpen || store.blogDate ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          @click="calOpen = !calOpen"
        >
          <Calendar class="w-3.5 h-3.5" />
          <span>{{ store.blogDate || "博客月历" }}</span>
        </button>
        <button
          v-if="store.blogDate"
          type="button"
          class="p-1 text-[var(--skin-muted)]"
          aria-label="清除日期"
          @click="store.blogDate = ''"
        >
          <X class="w-3.5 h-3.5" />
        </button>

        <div
          v-if="calOpen"
          class="fixed inset-0 z-50 bg-black/45 flex items-center justify-center p-4 md:p-0 md:bg-transparent md:block md:inset-auto md:absolute md:left-0 md:top-full md:mt-2"
          @click.self="calOpen = false"
        >
          <ArchiveCalendarGrid
            :year="store.blogCalYear"
            :month="store.blogCalMonth"
            :days="store.blogCalendarDays"
            :selected-date="store.blogDate"
            unit-label="篇"
            @select="selectBlogDay"
            @change-month="({ year, month }) => store.loadBlogCalendar(year, month)"
          />
        </div>
      </div>

      <button
        v-if="store.blogAuthor || store.blogDate"
        type="button"
        class="text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline"
        @click="store.blogAuthor = ''; store.blogDate = ''; store.loadSection('blogs')"
      >
        重置筛选
      </button>
    </div>

    <div class="font-mono text-[11px] text-[var(--skin-muted)]">
      共 {{ displayTotal.toLocaleString() }} 篇博客
    </div>
  </div>
</template>
