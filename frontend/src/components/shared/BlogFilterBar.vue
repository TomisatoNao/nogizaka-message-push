<script setup lang="ts">
import { useArchiveStore } from "@/core/stores/archive";

const store = useArchiveStore();
</script>

<template>
  <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
    <div class="flex items-center gap-2">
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
    </div>
    <span class="font-mono text-[11px] text-[var(--skin-muted)]">{{ store.filteredBlogs.length }} 篇博客</span>
  </div>
</template>
