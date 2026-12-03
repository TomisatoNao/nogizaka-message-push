<script setup lang="ts">
import { computed } from "vue";
import { ArrowDownUp, LayoutGrid, Columns3 } from "lucide-vue-next";
import { normalizeGroupKey, useArchiveStore, type GallerySource } from "@/core/stores/archive";

const store = useArchiveStore();

const visibleMembers = computed(() => {
  if (store.groupFilter === "all") return store.galleryMembers;
  return store.galleryMembers.filter(
    (m) => !m.group || normalizeGroupKey(m.group) === store.groupFilter,
  );
});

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
    <div class="flex flex-wrap items-center justify-between gap-2">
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

        <select
          v-if="store.galleryMembers.length"
          v-model="store.galleryMember"
          class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs"
          style="border-radius: var(--skin-radius-sm);"
          @change="store.galleryYear = ''; store.loadSection('gallery')"
        >
          <option value="">全部成员 ({{ visibleMembers.length }})</option>
          <option v-for="m in visibleMembers" :key="m.name" :value="m.name">
            {{ m.display || m.name }}
          </option>
        </select>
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

    <div v-if="store.galleryYears.length" class="flex flex-wrap items-center gap-1.5">
      <button
        v-for="y in store.galleryYears"
        :key="y.year"
        type="button"
        class="px-2 py-0.5 font-mono text-[11px] border transition"
        style="border-radius: var(--skin-radius-sm);"
        :class="store.galleryYear === String(y.year) ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
        @click="pickYear(String(y.year))"
      >
        {{ y.year }} ({{ y.count }})
      </button>
    </div>
  </div>
</template>
