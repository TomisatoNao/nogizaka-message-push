<script setup lang="ts">
import { computed } from "vue";
import MemberPickerBar from "@/components/shared/MemberPickerBar.vue";
import ArchiveCalendarCard from "@/components/shared/ArchiveCalendarCard.vue";
import ArchiveHomePortal from "@/components/shared/ArchiveHomePortal.vue";
import {
  groupLabel,
  useArchiveStore,
  type ArchiveSection,
  type SakaGroupFilter,
} from "@/core/stores/archive";

const store = useArchiveStore();

const tabs: Array<{ id: ArchiveSection; label: string }> = [
  { id: "home", label: "首页总览" },
  { id: "messages", label: "消息抄" },
  { id: "blogs", label: "公式博客" },
  { id: "gallery", label: "写真帖" },
  { id: "letters", label: "来信" },
];

const groups: Array<{ id: SakaGroupFilter; label: string }> = [
  { id: "all", label: "全部三坂" },
  { id: "nogizaka", label: "乃木坂46" },
  { id: "sakurazaka", label: "櫻坂46" },
  { id: "hinatazaka", label: "日向坂46" },
];

const leadMessage = computed(() => store.filteredMessages[0] ?? null);
const indexMessages = computed(() => store.filteredMessages.slice(1, 15));
</script>

<template>
  <div class="space-y-8">
    <!-- Editorial Section & Group Hairline Bar -->
    <div class="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--skin-border)] pb-3 text-xs">
      <div class="flex items-center gap-6 tracking-widest">
        <button
          v-for="t in tabs"
          :key="t.id"
          type="button"
          class="pb-1.5 transition"
          :class="store.section === t.id ? 'border-b border-[var(--skin-text)] font-medium text-[var(--skin-text)]' : 'text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          @click="store.loadSection(t.id)"
        >
          {{ t.label }}
        </button>
      </div>
      <div class="flex flex-wrap items-center gap-3">
        <button
          v-for="g in groups"
          :key="g.id"
          type="button"
          class="text-[11px] tracking-wider transition"
          :class="store.groupFilter === g.id ? 'underline font-medium text-[var(--skin-text)]' : 'text-[var(--skin-muted)]'"
          @click="store.groupFilter = g.id"
        >
          {{ g.label }}
        </button>
        <MemberPickerBar />
        <input
          v-model="store.searchQuery"
          type="search"
          placeholder="检索词句或成员..."
          class="bg-transparent border-b border-[var(--skin-border)] px-1 py-0.5 text-xs focus:outline-none focus:border-[var(--skin-text)] w-40"
        />
      </div>
    </div>

    <ArchiveCalendarCard v-if="store.section === 'messages'" />

    <div v-if="store.loading" class="py-12 text-center text-xs text-[var(--skin-muted)] font-mono tracking-widest">
      LOADING ARCHIVE EDITION...
    </div>
    <div v-else-if="store.error" class="py-8 text-xs text-red-600 border-y border-red-400/40">
      加载失败：{{ store.error }}
    </div>

    <!-- HOME: Archive Portal Dashboard -->
    <ArchiveHomePortal v-else-if="store.section === 'home'" />

    <!-- MESSAGES: Magazine 7/5 Cover Story + Right Vertical Index -->
    <div v-else-if="store.section === 'messages'" class="grid grid-cols-1 lg:grid-cols-12 gap-10">
      <div class="lg:col-span-7 space-y-5">
        <div class="flex items-center justify-between text-[11px] tracking-[0.18em] uppercase text-[var(--skin-muted)] border-b border-[var(--skin-border)] pb-2 font-mono">
          <span>COVER STORY · {{ leadMessage ? groupLabel(leadMessage.group) : "SAKAMICHI" }}</span>
          <span>{{ leadMessage?.published_at || leadMessage?.time || "TODAY" }}</span>
        </div>

        <template v-if="leadMessage">
          <img
            v-if="leadMessage.media_url || leadMessage.file"
            :src="leadMessage.media_url || leadMessage.file"
            :alt="leadMessage.member"
            class="w-full max-h-[420px] object-cover cursor-zoom-in border border-[var(--skin-border)]"
            @click="store.openLightbox([{ url: (leadMessage.media_url || leadMessage.file)!, member: leadMessage.member, published_at: leadMessage.published_at }], 0)"
          />
          <div class="grid grid-cols-1 sm:grid-cols-12 gap-5 pt-2">
            <div class="sm:col-span-4 space-y-1">
              <div class="text-2xl" style="font-family: var(--skin-serif);">{{ leadMessage.member }}</div>
              <div class="text-xs text-[var(--skin-muted)]">{{ groupLabel(leadMessage.group) }}</div>
              <div v-if="leadMessage.tags?.length" class="pt-3 text-[11px] font-mono text-[var(--skin-muted)]">
                {{ leadMessage.tags.map(t => `#${t}`).join(" ") }}
              </div>
            </div>
            <div class="sm:col-span-8 space-y-3 sm:border-l sm:border-[var(--skin-border)] sm:pl-6">
              <p v-if="leadMessage.text" class="text-base leading-8 whitespace-pre-line" style="font-family: var(--skin-serif);">
                {{ leadMessage.text }}
              </p>
              <p v-if="leadMessage.translated_text || leadMessage.translation" class="text-sm leading-7 text-[var(--skin-muted)] whitespace-pre-line">
                {{ leadMessage.translated_text || leadMessage.translation }}
              </p>
            </div>
          </div>
        </template>
        <div v-else class="py-12 text-xs text-[var(--skin-muted)]">当前筛选条件下暂无归档消息。</div>
      </div>

      <aside class="lg:col-span-5 lg:border-l lg:border-[var(--skin-border)] lg:pl-8 space-y-6">
        <div class="text-[11px] tracking-[0.2em] uppercase text-[var(--skin-muted)] font-mono">
          TODAY'S INDEX · 目录（{{ store.filteredMessages.length }}）
        </div>
        <article
          v-for="m in indexMessages"
          :key="m.id"
          class="pb-5 border-b border-[var(--skin-border)] space-y-2"
        >
          <div class="flex items-baseline justify-between gap-2">
            <span class="text-lg" style="font-family: var(--skin-serif);">{{ m.member }}</span>
            <span class="text-[11px] font-mono text-[var(--skin-muted)]">{{ m.published_at || m.time || "" }}</span>
          </div>
          <div class="text-[11px] tracking-wider text-[var(--skin-muted)]">{{ groupLabel(m.group) }}</div>
          <p v-if="m.text" class="text-sm leading-7 line-clamp-3">{{ m.text }}</p>
          <p v-if="m.translated_text || m.translation" class="text-xs leading-6 text-[var(--skin-muted)] line-clamp-2">
            {{ m.translated_text || m.translation }}
          </p>
        </article>
      </aside>
    </div>

    <!-- BLOGS: Editorial Essay Directory -->
    <div v-else-if="store.section === 'blogs'" class="divide-y divide-[var(--skin-border)] border-t border-[var(--skin-border)]">
      <article
        v-for="b in store.filteredBlogs"
        :key="b.id"
        class="py-5 grid grid-cols-1 sm:grid-cols-12 gap-4 items-baseline cursor-pointer hover:opacity-80 transition"
        @click="store.openBlogDetail(b)"
      >
        <div class="sm:col-span-3 text-xs font-mono text-[var(--skin-muted)]">
          {{ b.published_at || b.date || "" }} · {{ groupLabel(b.group) }}
        </div>
        <div class="sm:col-span-6">
          <h3 class="text-lg" style="font-family: var(--skin-serif);">{{ b.title }}</h3>
          <p v-if="b.summary" class="text-xs text-[var(--skin-muted)] mt-1 line-clamp-2">{{ b.summary }}</p>
        </div>
        <div class="sm:col-span-3 sm:text-right text-xs text-[var(--skin-muted)]">
          {{ b.author || b.member || "" }} →
        </div>
      </article>
      <div v-if="!store.filteredBlogs.length" class="py-10 text-xs text-[var(--skin-muted)]">暂无匹配博客。</div>
    </div>

    <!-- GALLERY: Art-book Plate Grid -->
    <div v-else-if="store.section === 'gallery'" class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-6">
      <figure
        v-for="(p, idx) in store.gallery"
        :key="p.url + idx"
        class="space-y-2 cursor-zoom-in"
        @click="store.openLightbox(store.gallery, idx)"
      >
        <img
          :src="p.thumb || p.url"
          :alt="p.member || '写真'"
          loading="lazy"
          class="w-full aspect-[3/4] object-cover border border-[var(--skin-border)]"
        />
        <figcaption class="flex items-center justify-between text-[11px] text-[var(--skin-muted)] font-mono">
          <span class="truncate">{{ p.member || "坂道" }}</span>
          <span>{{ String(idx + 1).padStart(2, "0") }}</span>
        </figcaption>
      </figure>
      <div v-if="!store.gallery.length" class="col-span-full py-10 text-xs text-[var(--skin-muted)]">暂无画廊图片。</div>
    </div>

    <!-- LETTERS -->
    <div v-else class="divide-y divide-[var(--skin-border)] border-t border-[var(--skin-border)]">
      <div v-for="l in store.letters" :key="l.id" class="py-4 flex items-center justify-between gap-4">
        <div>
          <div class="text-base" style="font-family: var(--skin-serif);">{{ l.title || l.member || "粉丝信件" }}</div>
          <div class="text-xs text-[var(--skin-muted)] font-mono mt-0.5">{{ l.published_at || "" }}</div>
        </div>
        <button
          v-if="l.url || l.images?.[0]"
          type="button"
          class="text-xs underline"
          @click="store.openLightbox((l.images?.length ? l.images : [l.url!]).map(u => ({ url: u, member: l.member })), 0)"
        >
          阅览信笺 →
        </button>
      </div>
      <div v-if="!store.letters.length" class="py-10 text-xs text-[var(--skin-muted)]">暂无归档信件。</div>
    </div>
  </div>
</template>
