<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { ArrowDownUp, LayoutGrid, Columns3, SlidersHorizontal } from "lucide-vue-next";
import GroupedMemberSelect, { type GroupedMemberOption } from "@/components/shared/GroupedMemberSelect.vue";
import MobileFilterBottomSheet from "@/components/shared/MobileFilterBottomSheet.vue";
import UnifiedMemberSelector, { type UnifiedMemberItem } from "@/components/shared/UnifiedMemberSelector.vue";
import { useArchiveStore, type GallerySource } from "@/core/stores/archive";

const store = useArchiveStore();
const mobileFilterOpen = ref(false);
const yearBarEl = ref<HTMLElement | null>(null);

// Dot indicator: ONLY true when non-default data filter is active (source !== 'all' or specific year);
// member, order, and layout view preference do NOT count.
const hasActiveGalleryFilter = computed(
  () => store.gallerySource !== "all" || Boolean(store.galleryYear),
);

async function resetGallerySheet() {
  const needReload = store.gallerySource !== "all" || store.galleryOrder !== "desc";
  store.gallerySource = "all";
  store.galleryOrder = "desc";
  store.galleryLayout = "grid";
  if (needReload) {
    await store.loadSection("gallery");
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
  store.galleryMembers.map((m) => ({
    value: m.name,
    label: m.display || m.name,
    group: m.group,
    count: m.count,
    countUnit: " 张",
    avatar: m.avatar,
  })),
);

const unifiedGalleryMembers = computed<UnifiedMemberItem[]>(() =>
  store.galleryMembers.map((m) => ({
    value: m.name,
    label: m.display || m.name,
    group: m.group,
    count: m.count,
    countUnit: " 张",
  })),
);

const sources: Array<{ id: GallerySource; label: string }> = [
  { id: "all", label: "全部图片" },
  { id: "message", label: "消息配图" },
  { id: "blog", label: "博客配图" },
];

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

async function setOrder(order: "desc" | "asc") {
  if (store.galleryOrder === order) return;
  store.galleryOrder = order;
  await store.loadSection("gallery");
}
</script>

<template>
  <div class="space-y-2.5 text-xs">
    <!-- Mobile compact 1-row bar: Unified Member Selector (flex-1) + Unified Filter Button -->
    <div class="flex md:hidden items-center gap-2">
      <div class="flex-1 min-w-0">
        <UnifiedMemberSelector
          v-if="unifiedGalleryMembers.length"
          v-model="store.galleryMember"
          :options="unifiedGalleryMembers"
          mode="sheet"
          all-label="全部成员"
          sheet-title="选择写真成员"
          count-unit=" 张"
          @change="store.galleryYear = ''; store.loadSection('gallery')"
        />
      </div>
      <button
        type="button"
        class="shrink-0 relative inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3 py-2 border text-xs transition"
        style="border-radius: var(--skin-radius-sm);"
        :class="hasActiveGalleryFilter ? 'border-[var(--skin-accent)] text-[var(--skin-accent)] bg-[var(--skin-surface-2)] font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
        @click="mobileFilterOpen = true"
      >
        <SlidersHorizontal class="w-3.5 h-3.5 shrink-0" />
        <span>筛选</span>
        <span
          v-if="hasActiveGalleryFilter"
          class="w-1.5 h-1.5 rounded-full shrink-0"
          style="background: var(--skin-accent);"
          aria-hidden="true"
        />
      </button>
    </div>

    <!-- Desktop inline filter bar (> 768px preserved unchanged) -->
    <div class="hidden md:flex flex-wrap items-center justify-between gap-2">
      <div class="flex flex-wrap items-center gap-1.5">
        <button
          v-for="s in sources"
          :key="s.id"
          type="button"
          class="px-2.5 py-1 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.gallerySource === s.id ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
          @click="pickSource(s.id)"
        >
          {{ s.label }}
        </button>

        <GroupedMemberSelect
          v-if="galleryMemberOptions.length"
          v-model="store.galleryMember"
          :options="galleryMemberOptions"
          all-label="全部成员"
          count-unit=" 张"
          @change="store.galleryYear = ''; store.loadSection('gallery')"
        />
      </div>

      <div class="flex items-center gap-1.5">
        <button
          type="button"
          class="inline-flex items-center gap-1 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
          @click="toggleOrder"
        >
          <ArrowDownUp class="w-3.5 h-3.5" />
          <span>{{ store.galleryOrder === "desc" ? "最新优先" : "最早优先" }}</span>
        </button>
        <button
          type="button"
          class="p-1.5 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.galleryLayout === 'grid' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
          title="网格布局"
          @click="store.galleryLayout = 'grid'"
        >
          <LayoutGrid class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          class="p-1.5 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.galleryLayout === 'masonry' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
          title="瀑布流布局"
          @click="store.galleryLayout = 'masonry'"
        >
          <Columns3 class="w-3.5 h-3.5" />
        </button>
      </div>
    </div>

    <!-- Unified Mobile Bottom Sheet (Source + Order & Layout; Year stays exclusively in the quick strip) -->
    <MobileFilterBottomSheet
      :open="mobileFilterOpen"
      title="写真筛选"
      @close="mobileFilterOpen = false"
      @reset="resetGallerySheet"
    >
      <div class="space-y-2">
        <div class="text-[11px] font-medium text-[var(--skin-muted)] tracking-wider">图片来源</div>
        <div class="grid grid-cols-3 gap-2">
          <button
            v-for="s in sources"
            :key="s.id"
            type="button"
            class="min-h-[38px] px-2.5 py-1.5 border text-center transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="store.gallerySource === s.id ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
            @click="pickSource(s.id)"
          >
            {{ s.label }}
          </button>
        </div>
      </div>

      <div class="space-y-2">
        <div class="text-[11px] font-medium text-[var(--skin-muted)] tracking-wider">排序与展示</div>
        <div class="grid grid-cols-2 gap-2">
          <button
            type="button"
            class="min-h-[38px] px-3 py-1.5 border transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="store.galleryOrder === 'desc' ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
            @click="setOrder('desc')"
          >
            最新优先
          </button>
          <button
            type="button"
            class="min-h-[38px] px-3 py-1.5 border transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="store.galleryOrder === 'asc' ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
            @click="setOrder('asc')"
          >
            最早优先
          </button>
        </div>
        <div class="grid grid-cols-2 gap-2 pt-1">
          <button
            type="button"
            class="min-h-[38px] inline-flex items-center justify-center gap-1.5 px-3 py-1.5 border transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="store.galleryLayout === 'grid' ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
            @click="store.galleryLayout = 'grid'"
          >
            <LayoutGrid class="w-3.5 h-3.5" />
            <span>网格视图</span>
          </button>
          <button
            type="button"
            class="min-h-[38px] inline-flex items-center justify-center gap-1.5 px-3 py-1.5 border transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="store.galleryLayout === 'masonry' ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
            @click="store.galleryLayout = 'masonry'"
          >
            <Columns3 class="w-3.5 h-3.5" />
            <span>瀑布流视图</span>
          </button>
        </div>
      </div>
    </MobileFilterBottomSheet>

    <!-- Year strip: horizontal smooth scroll with soft edge fade & auto-center active item on mobile -->
    <div v-if="store.galleryYears.length" class="relative">
      <div
        ref="yearBarEl"
        class="flex flex-nowrap md:flex-wrap items-center gap-1.5 overflow-x-auto no-scrollbar pb-1 px-1 pr-8 md:pr-1"
        style="-webkit-overflow-scrolling: touch;"
      >
        <button
          v-for="y in store.galleryYears"
          :key="y.year"
          type="button"
          :data-active="store.galleryYear === String(y.year)"
          class="shrink-0 whitespace-nowrap min-h-[36px] md:min-h-0 px-2.5 py-1.5 md:py-0.5 font-mono tabular-nums text-[11px] border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.galleryYear === String(y.year) ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
          @click="pickYear(String(y.year))"
        >
          {{ y.year }} ({{ y.count }})
        </button>
      </div>
      <div
        class="md:hidden pointer-events-none absolute right-0 top-0 bottom-1 w-8"
        style="background: linear-gradient(to right, transparent, var(--skin-bg) 85%);"
        aria-hidden="true"
      />
    </div>
  </div>
</template>
