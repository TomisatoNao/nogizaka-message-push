<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Calendar, Search, SlidersHorizontal, X } from "lucide-vue-next";
import ArchiveCalendarGrid from "@/components/shared/ArchiveCalendarGrid.vue";
import GroupedMemberSelect, { type GroupedMemberOption } from "@/components/shared/GroupedMemberSelect.vue";
import MobileFilterBottomSheet from "@/components/shared/MobileFilterBottomSheet.vue";
import UnifiedMemberSelector, { type UnifiedMemberItem } from "@/components/shared/UnifiedMemberSelector.vue";
import { groupDotColor, useArchiveStore, type SakaGroupFilter } from "@/core/stores/archive";

const store = useArchiveStore();
const calOpen = ref(false);
const mobileSheetOpen = ref(false);
const calWrapEl = ref<HTMLElement | null>(null);

// Dot indicator: ONLY true when non-default data filter is active (specific author or calendar date);
// group pills and sort order do NOT count.
const hasActiveBlogFilter = computed(() => Boolean(store.blogAuthor || store.blogDate));

const unifiedBlogAuthors = computed<UnifiedMemberItem[]>(() =>
  store.blogAuthorItems.map((it) => ({
    value: it.name,
    label: it.name,
    group: it.group,
    count: it.total,
    countUnit: " 篇",
  })),
);

async function resetBlogSheet() {
  const needReload = Boolean(store.blogAuthor || store.blogDate);
  store.blogAuthor = "";
  store.blogDate = "";
  if (needReload) {
    await store.loadSection("blogs");
  }
}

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
  <div class="space-y-2.5 text-xs">
    <!-- Mobile unified 1-row toolbar: Full-width Search (flex-1) + Unified Filter Button -->
    <div class="flex md:hidden items-center gap-2">
      <div class="relative flex-1 min-w-0">
        <Search class="w-4 h-4 text-[var(--skin-muted)] pointer-events-none absolute left-3 top-1/2 -translate-y-1/2" />
        <input
          v-model="store.searchQuery"
          type="search"
          placeholder="检索博客标题或正文..."
          class="w-full min-h-[40px] pl-9 pr-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs focus:outline-none focus:border-[var(--skin-text)]"
          style="border-radius: var(--skin-radius-sm);"
          @keyup.enter="store.loadSection('blogs')"
        />
      </div>
      <button
        type="button"
        class="shrink-0 relative inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3 py-2 border text-xs transition"
        style="border-radius: var(--skin-radius-sm);"
        :class="hasActiveBlogFilter ? 'border-[var(--skin-accent)] text-[var(--skin-accent)] bg-[var(--skin-surface-2)] font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
        @click="mobileSheetOpen = true"
      >
        <SlidersHorizontal class="w-3.5 h-3.5 shrink-0" />
        <span>筛选</span>
        <span
          v-if="hasActiveBlogFilter"
          class="w-1.5 h-1.5 rounded-full shrink-0"
          style="background: var(--skin-accent);"
          aria-hidden="true"
        />
      </button>
    </div>

    <!-- Group Chips Row (always visible below toolbar on mobile; inline with desktop author & calendar on md+) -->
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex flex-wrap items-center gap-2">
        <!-- Group Pills with Real Counts -->
        <div class="flex flex-nowrap md:flex-wrap items-center gap-1.5 overflow-x-auto no-scrollbar max-w-full">
          <button
            v-for="g in GROUP_PILLS"
            :key="g.id"
            type="button"
            class="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 min-h-[34px] md:min-h-0 px-2.5 py-1 border transition"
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

        <!-- Desktop Author Select (> 768px only; mobile lives in Bottom Sheet) -->
        <div class="hidden md:block">
          <GroupedMemberSelect
            v-if="blogAuthorOptions.length"
            v-model="store.blogAuthor"
            :options="blogAuthorOptions"
            all-label="全部作者"
            count-unit=" 篇"
            @change="store.blogDate = ''; store.loadSection('blogs')"
          />
        </div>

        <!-- Desktop Blog Calendar Popover (> 768px only; mobile lives in Bottom Sheet) -->
        <div ref="calWrapEl" class="hidden md:inline-flex relative items-center gap-1">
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
            class="absolute left-0 top-full mt-2 z-50"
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
          class="hidden md:inline text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline"
          @click="store.blogAuthor = ''; store.blogDate = ''; store.loadSection('blogs')"
        >
          重置筛选
        </button>
      </div>

      <div class="font-mono tabular-nums text-[11px] text-[var(--skin-muted)]">
        共 {{ displayTotal.toLocaleString() }} 篇博客
      </div>
    </div>

    <!-- Unified Mobile Bottom Sheet for Blogs (Author + Blog Calendar) -->
    <MobileFilterBottomSheet
      :open="mobileSheetOpen"
      title="博客筛选"
      @close="mobileSheetOpen = false"
      @reset="resetBlogSheet"
    >
      <div class="space-y-2">
        <div class="text-[11px] font-medium text-[var(--skin-muted)] tracking-wider">作者</div>
        <UnifiedMemberSelector
          v-if="unifiedBlogAuthors.length"
          v-model="store.blogAuthor"
          :options="unifiedBlogAuthors"
          mode="inline"
          all-label="全部作者"
          placeholder="搜索作者姓名..."
          count-unit=" 篇"
          @change="store.blogDate = ''; store.loadSection('blogs')"
        />
      </div>

      <div class="space-y-2">
        <div class="flex items-center justify-between">
          <span class="text-[11px] font-medium text-[var(--skin-muted)] tracking-wider">月历定位</span>
          <button
            v-if="store.blogDate"
            type="button"
            class="text-[11px] underline text-[var(--skin-accent)]"
            @click="store.blogDate = ''"
          >
            清除日期 ({{ store.blogDate }})
          </button>
        </div>
        <div class="flex justify-center">
          <ArchiveCalendarGrid
            :year="store.blogCalYear"
            :month="store.blogCalMonth"
            :days="store.blogCalendarDays"
            :selected-date="store.blogDate"
            unit-label="篇"
            @select="(day) => { selectBlogDay(day); mobileSheetOpen = false; }"
            @change-month="({ year, month }) => store.loadBlogCalendar(year, month)"
          />
        </div>
      </div>
    </MobileFilterBottomSheet>
  </div>
</template>
