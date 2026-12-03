<script setup lang="ts">
import { computed, ref } from "vue";
import { Calendar, X } from "lucide-vue-next";
import ArchiveCalendarGrid from "@/components/shared/ArchiveCalendarGrid.vue";
import { groupDotColor, useArchiveStore, type SakaGroupFilter } from "@/core/stores/archive";

const store = useArchiveStore();
const calOpen = ref(false);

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

const personalBlogAuthors = computed(() =>
  store.blogAuthors.filter((a) => !NON_PERSONAL_AUTHOR_RE.test(a)),
);

const groupOrStaffBlogAuthors = computed(() =>
  store.blogAuthors.filter((a) => NON_PERSONAL_AUTHOR_RE.test(a)),
);

const displayTotal = computed(() => {
  if (store.blogDate || store.searchQuery.trim()) return store.filteredBlogs.length;
  return store.blogTotalCount || store.filteredBlogs.length;
});

async function pickGroup(id: SakaGroupFilter) {
  store.groupFilter = store.groupFilter === id ? "all" : id;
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

      <!-- Author Select (personal members separated from group/staff entries) -->
      <select
        v-if="store.blogAuthors.length"
        v-model="store.blogAuthor"
        class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs"
        style="border-radius: var(--skin-radius-sm);"
        @change="store.loadSection('blogs')"
      >
        <option value="">全部作者 ({{ personalBlogAuthors.length }} 位成员)</option>
        <optgroup v-if="personalBlogAuthors.length" label="成员个人">
          <option v-for="a in personalBlogAuthors" :key="a" :value="a">{{ a }}</option>
        </optgroup>
        <optgroup v-if="groupOrStaffBlogAuthors.length" label="期别 / 官方与特别栏目">
          <option v-for="a in groupOrStaffBlogAuthors" :key="a" :value="a">{{ a }}</option>
        </optgroup>
      </select>

      <!-- Standard 7-col Blog Calendar Popover -->
      <div class="relative inline-flex items-center gap-1">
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

        <div v-if="calOpen" class="absolute left-0 top-full mt-2 z-40">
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
