<script setup lang="ts">
import { computed } from "vue";
import { useArchiveStore } from "@/core/stores/archive";

const store = useArchiveStore();

const blogDateOptions = computed(() =>
  Object.entries(store.blogCalendarDays)
    .filter(([, cnt]) => cnt > 0)
    .sort((a, b) => b[0].localeCompare(a[0]))
    .slice(0, 60),
);
</script>

<template>
  <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
    <div class="flex flex-wrap items-center gap-2">
      <select
        v-if="store.blogAuthors.length"
        v-model="store.blogAuthor"
        class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs"
        style="border-radius: var(--skin-radius-sm);"
        @change="store.loadSection('blogs')"
      >
        <option value="">全部作者 ({{ store.blogAuthors.length }})</option>
        <option v-for="a in store.blogAuthors" :key="a" :value="a">{{ a }}</option>
      </select>

      <select
        v-if="blogDateOptions.length"
        v-model="store.blogDate"
        class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-xs"
        style="border-radius: var(--skin-radius-sm);"
      >
        <option value="">全部日期</option>
        <option v-for="[day, cnt] in blogDateOptions" :key="day" :value="day">
          {{ day }} ({{ cnt }} 篇)
        </option>
      </select>

      <button
        v-if="store.blogAuthor || store.blogDate"
        type="button"
        class="text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline"
        @click="store.blogAuthor = ''; store.blogDate = ''; store.loadSection('blogs')"
      >
        重置筛选
      </button>
    </div>

    <div class="flex items-center gap-2 font-mono text-[11px] text-[var(--skin-muted)]">
      <span v-if="Object.keys(store.blogGroupCounts).length" class="hidden sm:inline">
        乃{{ store.blogGroupCounts.nogizaka ?? 0 }} · 櫻{{ store.blogGroupCounts.sakurazaka ?? 0 }} · 日{{ store.blogGroupCounts.hinatazaka ?? 0 }}
      </span>
      <span>{{ store.filteredBlogs.length }} 篇博客</span>
    </div>
  </div>
</template>
