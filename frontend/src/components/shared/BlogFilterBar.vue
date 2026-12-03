<script setup lang="ts">
import { computed } from "vue";
import { Calendar } from "lucide-vue-next";
import { useArchiveStore } from "@/core/stores/archive";

const store = useArchiveStore();

const blogDays = computed(() =>
  Object.entries(store.blogCalendarDays)
    .filter(([, cnt]) => cnt > 0)
    .sort((a, b) => a[0].localeCompare(b[0])),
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
      <button
        v-if="store.blogAuthor"
        type="button"
        class="text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline"
        @click="store.blogAuthor = ''; store.loadSection('blogs')"
      >
        清除作者
      </button>

      <!-- Blog Monthly Calendar Quick Days -->
      <div v-if="blogDays.length" class="flex flex-wrap items-center gap-1">
        <Calendar class="w-3.5 h-3.5 text-[var(--skin-muted)]" />
        <button
          v-for="[day, cnt] in blogDays.slice(-12)"
          :key="day"
          type="button"
          class="px-1.5 py-0.5 font-mono text-[10px] border"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.blogDate === day ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
          :title="`${day} · ${cnt} 篇`"
          @click="store.blogDate = store.blogDate === day ? '' : day"
        >
          {{ day.slice(8) }}
        </button>
      </div>
    </div>

    <div class="flex items-center gap-2 font-mono text-[11px] text-[var(--skin-muted)]">
      <span v-if="Object.keys(store.blogGroupCounts).length" class="hidden sm:inline">
        乃{{ store.blogGroupCounts.nogizaka ?? 0 }} · 櫻{{ store.blogGroupCounts.sakurazaka ?? 0 }} · 日{{ store.blogGroupCounts.hinatazaka ?? 0 }}
      </span>
      <span>{{ store.filteredBlogs.length }} 篇博客</span>
    </div>
  </div>
</template>
