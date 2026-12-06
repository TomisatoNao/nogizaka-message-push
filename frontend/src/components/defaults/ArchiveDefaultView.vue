<script setup lang="ts">
import {
  groupLabel,
  useArchiveStore,
  type ArchiveSection,
} from "@/core/stores/archive";

const store = useArchiveStore();
const tabs: Array<{ id: ArchiveSection; label: string }> = [
  { id: "messages", label: "消息" },
  { id: "blogs", label: "博客" },
  { id: "gallery", label: "画廊" },
  { id: "letters", label: "信件" },
];
</script>

<template>
  <div class="space-y-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div class="flex items-center gap-1.5 text-xs">
        <button
          v-for="t in tabs"
          :key="t.id"
          type="button"
          class="px-3 py-1.5 border border-[var(--skin-border)] transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="store.section === t.id ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
          @click="store.loadSection(t.id)"
        >
          {{ t.label }}
        </button>
      </div>
      <input
        v-model="store.searchQuery"
        type="search"
        placeholder="搜索归档内容..."
        class="px-3 py-1.5 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface)]"
        style="border-radius: var(--skin-radius-sm);"
      />
    </div>

    <div v-if="store.loading" class="text-xs text-[var(--skin-muted)]">正在加载...</div>
    <div v-else-if="store.section === 'messages'" class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <article
        v-for="m in store.filteredMessages"
        :key="m.id"
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-2"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex justify-between text-xs">
          <span class="font-semibold">{{ m.member }} · {{ groupLabel(m.group) }}</span>
          <span class="font-mono text-[var(--skin-muted)]">{{ m.published_at || m.time || "" }}</span>
        </div>
        <p v-if="m.text" class="text-sm leading-relaxed">{{ m.text }}</p>
        <p v-if="m.translated_text || m.translation" class="text-xs text-[var(--skin-muted)]">
          {{ m.translated_text || m.translation }}
        </p>
      </article>
    </div>
    <div v-else-if="store.section === 'blogs'" class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <article
        v-for="b in store.filteredBlogs"
        :key="b.id"
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer space-y-1.5"
        style="border-radius: var(--skin-radius);"
        @click="store.openBlogDetail(b)"
      >
        <div class="text-xs font-mono text-[var(--skin-muted)]">{{ groupLabel(b.group) }} · {{ b.author || b.member }}</div>
        <h3 class="font-semibold">{{ b.title }}</h3>
      </article>
    </div>
    <div v-else-if="store.section === 'gallery'" class="grid grid-cols-2 sm:grid-cols-4 gap-3">
      <img
        v-for="(p, idx) in store.gallery"
        :key="p.url + idx"
        :src="p.thumb || p.url"
        :alt="p.member || 'photo'"
        loading="lazy"
        class="w-full aspect-[3/4] object-cover cursor-zoom-in border border-[var(--skin-border)]"
        style="border-radius: var(--skin-radius-sm);"
        @click="store.openLightbox(store.gallery, idx)"
      />
    </div>
    <div v-else class="space-y-2">
      <div
        v-for="l in store.letters"
        :key="l.id"
        class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-xs flex justify-between"
        style="border-radius: var(--skin-radius-sm);"
      >
        <span>{{ l.title || l.member }}</span>
        <span class="font-mono text-[var(--skin-muted)]">{{ l.published_at || "" }}</span>
      </div>
    </div>
  </div>
</template>
