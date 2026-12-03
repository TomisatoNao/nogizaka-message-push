<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { ArrowDownUp, LayoutGrid, Columns3, SlidersHorizontal } from "lucide-vue-next";
import GroupedMemberSelect, { type GroupedMemberOption } from "@/components/shared/GroupedMemberSelect.vue";
import { useArchiveStore, type GallerySource } from "@/core/stores/archive";

const store = useArchiveStore();
const mobileFilterOpen = ref(false);
const yearBarEl = ref<HTMLElement | null>(null);

const activeSecondaryCount = computed(() => {
  let n = 0;
  if (store.gallerySource !== "all") n += 1;
  if (store.galleryOrder !== "desc") n += 1;
  if (store.galleryLayout !== "grid") n += 1;
  return n;
});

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
</script>

<template>
  <div class="space-y-2.5 text-xs">
    <!-- Mobile compact 1-row bar: Member Select + Collapsible Filter Trigger -->
    <div class="flex md:hidden items-center justify-between gap-2">
      <div class="flex-1 min-w-0">
        <GroupedMemberSelect
          v-if="galleryMemberOptions.length"
          v-model="store.galleryMember"
          :options="galleryMemberOptions"
          all-label="全部成员"
          count-unit=" 张"
          @change="store.galleryYear = ''; store.loadSection('gallery')"
        />
      </div>
      <button
        type="button"
        class="shrink-0 inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3 py-1.5 border transition"
        style="border-radius: var(--skin-radius-sm);"
        :class="mobileFilterOpen || activeSecondaryCount > 0 ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
        @click="mobileFilterOpen = !mobileFilterOpen"
      >
        <SlidersHorizontal class="w-3.5 h-3.5" />
        <span>筛选</span>
        <span v-if="activeSecondaryCount > 0" class="px-1 text-[10px] font-mono bg-white/20 rounded">
          {{ activeSecondaryCount }}
        </span>
      </button>
    </div>

    <!-- Secondary filters: collapsible panel on mobile, always inline on desktop -->
    <div
      :class="mobileFilterOpen ? 'flex' : 'hidden md:flex'"
      class="flex-wrap items-center justify-between gap-2 p-2.5 md:p-0 border md:border-0 border-[var(--skin-border)] bg-[var(--skin-surface)] md:bg-transparent"
      style="border-radius: var(--skin-radius-sm);"
    >
      <div class="flex flex-wrap items-center gap-1.5">
        <button
          v-for="s in sources"
          :key="s.id"
          type="button"
          class="min-h-[38px] md:min-h-0 px-2.5 py-1 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.gallerySource === s.id ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
          @click="pickSource(s.id); mobileFilterOpen = false"
        >
          {{ s.label }}
        </button>

        <div class="hidden md:block">
          <GroupedMemberSelect
            v-if="galleryMemberOptions.length"
            v-model="store.galleryMember"
            :options="galleryMemberOptions"
            all-label="全部成员"
            count-unit=" 张"
            @change="store.galleryYear = ''; store.loadSection('gallery')"
          />
        </div>
      </div>

      <div class="flex items-center gap-1.5">
        <button
          type="button"
          class="inline-flex items-center gap-1 min-h-[38px] md:min-h-0 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
          @click="toggleOrder(); mobileFilterOpen = false"
        >
          <ArrowDownUp class="w-3.5 h-3.5" />
          <span>{{ store.galleryOrder === "desc" ? "最新优先" : "最早优先" }}</span>
        </button>
        <button
          type="button"
          class="inline-flex items-center justify-center min-w-[38px] min-h-[38px] md:min-w-0 md:min-h-0 p-1.5 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.galleryLayout === 'grid' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
          title="网格布局"
          @click="store.galleryLayout = 'grid'; mobileFilterOpen = false"
        >
          <LayoutGrid class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          class="inline-flex items-center justify-center min-w-[38px] min-h-[38px] md:min-w-0 md:min-h-0 p-1.5 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.galleryLayout === 'masonry' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
          title="瀑布流布局"
          @click="store.galleryLayout = 'masonry'; mobileFilterOpen = false"
        >
          <Columns3 class="w-3.5 h-3.5" />
        </button>
      </div>
    </div>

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
