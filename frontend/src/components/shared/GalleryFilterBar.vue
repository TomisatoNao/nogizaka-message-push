<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { ArrowDownUp, LayoutGrid, Columns3, ChevronDown, ChevronUp } from "lucide-vue-next";
import GroupedMemberSelect, { type GroupedMemberOption } from "@/components/shared/GroupedMemberSelect.vue";
import { useArchiveStore, type GallerySource } from "@/core/stores/archive";

const store = useArchiveStore();
const yearBarEl = ref<HTMLElement | null>(null);

const STORAGE_KEY = "sakamichi_v2_filter_collapsed_gallery";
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

function scrollActiveYearIntoView() {
  nextTick(() => {
    const active = yearBarEl.value?.querySelector<HTMLElement>("[data-active='true']");
    active?.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
  });
}
watch(() => store.galleryYear, scrollActiveYearIntoView);

const galleryMemberOptions = computed<GroupedMemberOption[]>(() =>
  store.galleryMembers.map((m) => {
    const count =
      store.gallerySource === "blog"
        ? (m.blog_photos ?? m.total_photos ?? m.count)
        : store.gallerySource === "message"
          ? (m.msg_photos ?? m.total_photos ?? m.count)
          : (m.total_photos ?? m.count);
    return {
      value: m.name,
      label: m.display || m.name,
      group: m.group,
      count,
      countUnit: " 张",
      avatar: m.avatar,
    };
  }),
);

const sources: Array<{ id: GallerySource; label: string }> = [
  { id: "all", label: "全部图片" },
  { id: "message", label: "消息配图" },
  { id: "blog", label: "博客配图" },
];

const summaryText = computed(() => {
  const hit = store.galleryMembers.find((m) => m.name === store.galleryMember);
  const memberLabel = hit ? (hit.display || hit.name) : "全部成员";
  const yearLabel = store.galleryYear ? `${store.galleryYear} 年` : "全部年份";
  const srcLabel = sources.find((s) => s.id === store.gallerySource)?.label || "全部图片";
  const orderLabel = store.galleryOrder === "desc" ? "最新优先" : "最早优先";
  return `${memberLabel} · ${yearLabel} · ${srcLabel} · ${orderLabel}`;
});

async function pickSource(src: GallerySource) {
  store.gallerySource = src;
  store.galleryYear = "";
  await store.loadSection("gallery");
}

async function pickYear(year: string) {
  store.galleryYear = store.galleryYear === year ? "" : year;
  await store.loadSection("gallery");
}

async function toggleOrder() {
  store.galleryOrder = store.galleryOrder === "desc" ? "asc" : "desc";
  await store.loadSection("gallery");
}

async function resetFilters() {
  store.galleryMember = "";
  store.galleryYear = "";
  store.gallerySource = "all";
  store.galleryOrder = "desc";
  await store.loadSection("gallery");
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
        {{ collapsed ? summaryText : "写真筛选条件" }}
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

    <!-- Single Desktop-Baseline Filter Area (always visible on md+; collapsible on mobile) -->
    <div :class="collapsed ? 'hidden md:block' : 'block'" class="space-y-2.5">
      <div class="flex flex-col md:flex-row md:flex-wrap md:items-center md:justify-between gap-2">
        <!-- Source + Member (desktop inline; mobile stacked full-width member & single-row source chips) -->
        <div class="flex flex-col md:flex-row md:flex-wrap md:items-center gap-2">
          <!-- Member select: full-width on mobile, inline on desktop (keep slot stable during cold load) -->
          <div class="order-1 md:order-2 w-full md:w-auto">
            <GroupedMemberSelect
              v-if="galleryMemberOptions.length"
              v-model="store.galleryMember"
              :options="galleryMemberOptions"
              all-label="全部成员"
              count-unit=" 张"
              @change="store.galleryYear = ''; store.loadSection('gallery')"
            />
            <button
              v-else
              type="button"
              disabled
              class="inline-flex items-center justify-between gap-2 px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs text-[var(--skin-muted)] opacity-75 cursor-wait w-full md:w-auto md:min-w-[148px]"
              style="border-radius: var(--skin-radius-sm);"
            >
              <span>{{ store.galleryMembersLoading ? "加载成员中..." : "全部成员" }}</span>
            </button>
          </div>

          <!-- Source chips -->
          <div class="order-2 md:order-1 flex flex-wrap items-center gap-1.5">
            <button
              v-for="s in sources"
              :key="s.id"
              type="button"
              class="min-h-[40px] md:min-h-0 px-3 md:px-2.5 py-1.5 md:py-1 border transition"
              style="border-radius: var(--skin-radius-sm);"
              :class="store.gallerySource === s.id ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] md:bg-transparent text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
              @click="pickSource(s.id)"
            >
              {{ s.label }}
            </button>
          </div>
        </div>

        <!-- Order & View Layout -->
        <div class="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            class="inline-flex items-center gap-1.5 min-h-[40px] md:min-h-0 px-3 md:px-2.5 py-1.5 md:py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="toggleOrder"
          >
            <ArrowDownUp class="w-3.5 h-3.5" />
            <span>{{ store.galleryOrder === "desc" ? "最新优先" : "最早优先" }}</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center justify-center min-w-[40px] min-h-[40px] md:min-w-0 md:min-h-0 p-2 md:p-1.5 border transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="store.galleryLayout === 'grid' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
            title="网格布局"
            aria-label="网格布局"
            @click="store.galleryLayout = 'grid'"
          >
            <LayoutGrid class="w-4 h-4 md:w-3.5 md:h-3.5" />
          </button>
          <button
            type="button"
            class="inline-flex items-center justify-center min-w-[40px] min-h-[40px] md:min-w-0 md:min-h-0 p-2 md:p-1.5 border transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="store.galleryLayout === 'masonry' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
            title="瀑布流布局"
            aria-label="瀑布流布局"
            @click="store.galleryLayout = 'masonry'"
          >
            <Columns3 class="w-4 h-4 md:w-3.5 md:h-3.5" />
          </button>
          <button
            v-if="store.galleryMember || store.galleryYear || store.gallerySource !== 'all'"
            type="button"
            class="min-h-[40px] md:min-h-0 px-2 text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline"
            @click="resetFilters"
          >
            重置
          </button>
        </div>
      </div>

      <!-- Year Strip (horizontal scroll on mobile, wrap on desktop) -->
      <div v-if="store.galleryYears.length" class="relative">
        <div
          ref="yearBarEl"
          class="flex flex-nowrap md:flex-wrap items-center gap-1.5 overflow-x-auto no-scrollbar pb-1 pr-8 md:pr-0"
          style="-webkit-overflow-scrolling: touch;"
        >
          <button
            v-for="y in store.galleryYears"
            :key="y.year"
            type="button"
            :data-active="store.galleryYear === String(y.year)"
            class="shrink-0 whitespace-nowrap min-h-[40px] md:min-h-0 px-2.5 md:px-2 py-1.5 md:py-0.5 font-mono tabular-nums text-[11px] border transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="store.galleryYear === String(y.year) ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
            @click="pickYear(String(y.year))"
          >
            {{ y.year }} ({{ y.count }})
          </button>
        </div>
        <div
          class="md:hidden pointer-events-none absolute right-0 top-0 bottom-1 w-8"
          style="background: linear-gradient(to right, transparent, var(--skin-surface) 85%);"
          aria-hidden="true"
        />
      </div>
    </div>
  </section>
</template>
