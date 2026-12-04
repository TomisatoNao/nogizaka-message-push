<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Calendar, ChevronDown, ChevronUp, Search, X } from "lucide-vue-next";
import ArchiveCalendarGrid from "@/components/shared/ArchiveCalendarGrid.vue";
import GroupedMemberSelect, { type GroupedMemberOption } from "@/components/shared/GroupedMemberSelect.vue";
import { groupDotColor, groupLabel, useArchiveStore, type SakaGroupFilter } from "@/core/stores/archive";

const store = useArchiveStore();
const calOpen = ref(false);
const calWrapEl = ref<HTMLElement | null>(null);

const STORAGE_KEY = "sakamichi_v2_filter_collapsed_blogs";
function readCollapsed(): boolean {
  try {
    return sessionStorage.getItem(STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}
const collapsed = ref<boolean>(readCollapsed());
function toggleCollapsed() {
  collapsed.value = !collapsed.value;
  try {
    sessionStorage.setItem(STORAGE_KEY, collapsed.value ? "1" : "0");
  } catch {
    // ignore storage errors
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

const summaryText = computed(() => {
  const grpText = store.groupFilter === "all" ? "全部组合" : groupLabel(store.groupFilter);
  const authorText = store.blogAuthor || "全部作者";
  const dateText = store.blogDate || "全部日期";
  const qText = store.searchQuery.trim() ? ` · 「${store.searchQuery.trim()}」` : "";
  return `${grpText} · ${authorText} · ${dateText}${qText}`;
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

async function resetFilters() {
  store.groupFilter = "all";
  store.blogAuthor = "";
  store.blogDate = "";
  store.searchQuery = "";
  await store.loadSection("blogs");
}
</script>

<template>
  <section
    class="sk-filter-bar text-xs border md:border-0 border-[var(--skin-border)] bg-[var(--skin-surface)] md:bg-transparent p-3 md:p-0 space-y-2.5"
    style="border-radius: var(--skin-radius-sm);"
  >
    <!-- Mobile Collapsible Header / Summary Row -->
    <div class="flex md:hidden items-center justify-between gap-2">
      <div class="min-w-0 flex-1 truncate text-[11px] text-[var(--skin-muted)]">
        {{ collapsed ? summaryText : "博客筛选条件" }}
      </div>
      <button
        type="button"
        class="shrink-0 inline-flex items-center gap-1 min-h-[34px] px-2 text-[11px] text-[var(--skin-muted)] hover:text-[var(--skin-text)] transition"
        @click="toggleCollapsed"
      >
        <span>{{ collapsed ? "展开" : "收起" }}</span>
        <ChevronDown v-if="collapsed" class="w-3.5 h-3.5" />
        <ChevronUp v-else class="w-3.5 h-3.5" />
      </button>
    </div>

    <!-- Single Unified Filter Area (shared desktop & mobile DOM; collapsible on mobile) -->
    <div :class="collapsed ? 'hidden md:flex' : 'flex'" class="flex-col md:flex-row md:flex-wrap md:items-center md:justify-between gap-2.5 md:gap-2">
      <!-- Unified Search Input (top full-width on mobile; right-aligned inline on desktop) -->
      <div class="order-1 md:order-2 flex flex-col md:flex-row md:items-center gap-2 w-full md:w-auto">
        <div class="relative w-full md:w-60">
          <Search class="w-4 h-4 md:w-3.5 md:h-3.5 text-[var(--skin-muted)] pointer-events-none absolute left-3 md:left-2.5 top-1/2 -translate-y-1/2" />
          <input
            v-model="store.searchQuery"
            type="search"
            placeholder="检索博客标题或正文..."
            class="w-full min-h-[40px] md:min-h-0 pl-9 md:pl-8 pr-3 md:pr-2.5 py-2 md:py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs focus:outline-none focus:border-[var(--skin-text)]"
            style="border-radius: var(--skin-radius-sm);"
            @keyup.enter="store.loadSection('blogs')"
          />
        </div>
        <div class="font-mono tabular-nums text-[11px] text-[var(--skin-muted)] whitespace-nowrap">
          共 {{ displayTotal.toLocaleString() }} 篇博客
        </div>
      </div>

      <div class="order-2 md:order-1 flex flex-col md:flex-row md:flex-wrap md:items-center gap-2">
        <!-- Group Pills with Real Counts -->
        <div class="flex flex-nowrap md:flex-wrap items-center gap-1.5 overflow-x-auto no-scrollbar max-w-full">
          <button
            v-for="g in GROUP_PILLS"
            :key="g.id"
            type="button"
            class="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 min-h-[40px] md:min-h-0 px-3 md:px-2.5 py-1.5 md:py-1 border transition"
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

        <!-- Grouped Collapsible Author Select (full-width on mobile, inline on desktop) -->
        <div v-if="blogAuthorOptions.length" class="w-full md:w-auto">
          <GroupedMemberSelect
            v-model="store.blogAuthor"
            :options="blogAuthorOptions"
            all-label="全部作者"
            count-unit=" 篇"
            @change="store.blogDate = ''; store.loadSection('blogs')"
          />
        </div>

        <!-- Blog Calendar & Reset Row -->
        <div class="flex flex-wrap items-center gap-2">
          <div ref="calWrapEl" class="relative inline-flex items-center gap-1">
            <button
              type="button"
              class="inline-flex items-center gap-1.5 min-h-[40px] md:min-h-0 px-3 md:px-2.5 py-1.5 md:py-1 border transition"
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
              class="inline-flex items-center justify-center min-w-[36px] min-h-[36px] md:min-w-0 md:min-h-0 p-1 text-[var(--skin-muted)]"
              aria-label="清除日期"
              @click="store.blogDate = ''"
            >
              <X class="w-3.5 h-3.5" />
            </button>

            <div
              v-if="calOpen"
              class="fixed inset-0 z-[60] bg-black/45 flex items-center justify-center p-4 md:p-0 md:bg-transparent md:block md:inset-auto md:absolute md:left-0 md:top-full md:mt-2"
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
            v-if="store.blogAuthor || store.blogDate || store.groupFilter !== 'all' || store.searchQuery.trim()"
            type="button"
            class="min-h-[40px] md:min-h-0 px-2 text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline"
            @click="resetFilters"
          >
            重置筛选
          </button>
        </div>
      </div>
    </div>
  </section>
</template>
