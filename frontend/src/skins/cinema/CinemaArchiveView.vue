<script setup lang="ts">
import { computed } from "vue";
import ArchiveHomePortal from "@/components/shared/ArchiveHomePortal.vue";
import MemberPickerBar from "@/components/shared/MemberPickerBar.vue";
import ArchiveMonthCalendar from "@/components/shared/ArchiveMonthCalendar.vue";
import MessageMediaBlock from "@/components/shared/MessageMediaBlock.vue";
import MessageActionsBar from "@/components/shared/MessageActionsBar.vue";
import BlogFilterBar from "@/components/shared/BlogFilterBar.vue";
import GalleryFilterBar from "@/components/shared/GalleryFilterBar.vue";
import {
  groupLabel,
  useArchiveStore,
  type ArchiveSection,
} from "@/core/stores/archive";

const store = useArchiveStore();
const tabs: Array<{ id: ArchiveSection; label: string }> = [
  { id: "home", label: "展厅首页" },
  { id: "messages", label: "今夜展映" },
  { id: "blogs", label: "博客长图" },
  { id: "gallery", label: "胶片画廊" },
  { id: "letters", label: "信笺" },
];

const heroBlog = computed(() => store.filteredBlogs[0] ?? null);
</script>

<template>
  <div class="space-y-6">
    <!-- Cinema Full-Bleed Hero Banner -->
    <section
      class="relative rounded-2xl p-6 sm:p-8 overflow-hidden border border-white/10"
      style="background: linear-gradient(120deg, rgba(139,92,246,0.34), rgba(236,72,153,0.26) 55%, #09090d 100%);"
    >
      <div class="max-w-2xl space-y-3">
        <div class="inline-flex items-center gap-2 text-xs px-2.5 py-1 rounded-full bg-white/10 border border-white/15">
          <span class="w-2 h-2 rounded-full bg-fuchsia-400"></span>
          <span>{{ heroBlog ? `${groupLabel(heroBlog.group)} · 最新公式博客` : "SAKAMICHI CINEMA · 沉浸展厅" }}</span>
        </div>
        <h2 class="text-2xl sm:text-3xl font-bold tracking-tight text-white">
          {{ heroBlog ? `${heroBlog.author || heroBlog.member || ""} — 《${heroBlog.title}》` : "坂道归档 · 全幅沉浸展厅" }}
        </h2>
        <p class="text-sm text-zinc-300 leading-relaxed">
          {{ heroBlog?.summary || "以暗房展厅视角欣赏每一张原图生写、公式博客与成员消息。" }}
        </p>
        <div class="flex flex-wrap items-center gap-2.5 pt-2">
          <button
            v-if="heroBlog"
            type="button"
            class="px-5 py-2 rounded-full bg-white text-black text-xs font-semibold hover:bg-zinc-200 transition"
            @click="store.openBlogDetail(heroBlog)"
          >
            ▶ 进入全屏阅读
          </button>
          <button
            v-for="t in tabs"
            :key="t.id"
            type="button"
            class="px-3.5 py-2 rounded-full text-xs border transition"
            :class="store.section === t.id ? 'bg-fuchsia-500/20 border-fuchsia-400/60 text-fuchsia-200' : 'bg-white/5 border-white/15 text-zinc-300 hover:bg-white/10'"
            @click="store.loadSection(t.id)"
          >
            {{ t.label }}
          </button>
        </div>
      </div>
    </section>

    <ArchiveMonthCalendar v-if="store.section === 'messages'" />
    <BlogFilterBar v-else-if="store.section === 'blogs'" />
    <GalleryFilterBar v-else-if="store.section === 'gallery'" />

    <div v-if="store.loading" class="text-xs font-mono text-zinc-500 py-8 text-center">LOADING REEL...</div>

    <ArchiveHomePortal v-else-if="store.section === 'home'" />

    <!-- MESSAGES: Filmstrip Cards -->
    <div v-else-if="store.section === 'messages'" class="space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <span class="text-xs font-mono tracking-widest uppercase text-zinc-400">TONIGHT'S FILMSTRIP · {{ store.filteredMessages.length }} FRAMES</span>
        <div class="flex items-center gap-2">
          <MemberPickerBar />
          <input
            v-model="store.searchQuery"
            type="search"
            placeholder="搜索展厅..."
            class="px-3 py-1.5 rounded-full bg-white/5 border border-white/15 text-xs text-white focus:outline-none w-40"
            @keyup.enter="store.loadSection('messages')"
          />
        </div>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <article
          v-for="m in store.filteredMessages"
          :key="m.id"
          class="rounded-xl overflow-hidden bg-[#12131a] border border-white/10 hover:border-fuchsia-400/50 transition flex flex-col p-3.5 space-y-2.5"
        >
          <MessageMediaBlock :msg="m" />
          <div class="space-y-1.5 flex-1">
            <div class="flex items-center justify-between text-xs">
              <span class="font-semibold text-white">{{ m.member }} <span class="text-zinc-500 font-normal">· {{ groupLabel(m.group) }}</span></span>
              <span class="font-mono text-[11px] text-zinc-500">{{ m.published_at || m.time || "" }}</span>
            </div>
            <p v-if="m.translated_text || m.translation" class="text-xs text-zinc-300 leading-relaxed whitespace-pre-line">
              {{ m.translated_text || m.translation }}
            </p>
            <p v-if="m.text" class="text-[11px] text-zinc-500 whitespace-pre-line">{{ m.text }}</p>
          </div>
          <MessageActionsBar :msg="m" />
        </article>
      </div>
    </div>

    <!-- BLOGS -->
    <div v-else-if="store.section === 'blogs'" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
      <article
        v-for="b in store.filteredBlogs"
        :key="b.id"
        class="rounded-xl p-5 bg-[#12131a] border border-white/10 hover:border-fuchsia-400/50 cursor-pointer space-y-2 transition"
        @click="store.openBlogDetail(b)"
      >
        <div class="text-[11px] font-mono text-fuchsia-300">{{ groupLabel(b.group) }} · {{ b.published_at || b.date }}</div>
        <h3 class="text-base font-semibold text-white">{{ b.title }}</h3>
        <div class="text-xs text-zinc-400">{{ b.author || b.member }}</div>
      </article>
    </div>

    <!-- GALLERY -->
    <div
      v-else-if="store.section === 'gallery'"
      :class="store.galleryLayout === 'masonry' ? 'columns-2 sm:columns-3 lg:columns-4 gap-3 space-y-3' : 'grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3'"
    >
      <button
        v-for="(p, idx) in store.filteredGallery"
        :key="p.url + idx"
        type="button"
        class="relative rounded-xl overflow-hidden border border-white/10 hover:border-fuchsia-400/60 transition w-full break-inside-avoid"
        @click="store.openLightbox(store.filteredGallery, idx)"
      >
        <img :src="p.thumb || p.url" :alt="p.member || 'photo'" loading="lazy" class="w-full object-cover" :class="store.galleryLayout === 'grid' ? 'aspect-[3/4]' : ''" />
        <span v-if="p.member" class="absolute bottom-2 left-2 px-2 py-0.5 rounded bg-black/70 text-[10px] text-white">
          {{ p.member }}
        </span>
      </button>
    </div>

    <!-- LETTERS -->
    <div v-else class="space-y-4">
      <div class="flex justify-end">
        <button type="button" class="px-3.5 py-1.5 rounded-full bg-white/10 text-xs text-white hover:bg-white/20" :disabled="store.lettersSyncing" @click="store.syncLetters()">
          {{ store.lettersSyncing ? "同步中..." : "同步信件" }}
        </button>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div
          v-for="l in store.letters"
          :key="l.id"
          class="rounded-xl p-4 bg-[#12131a] border border-white/10 space-y-2"
        >
          <div class="flex items-center justify-between">
            <div>
              <div class="text-sm font-semibold text-white">{{ l.member || store.selectedMember || "粉丝信件" }}</div>
              <div class="text-xs font-mono text-zinc-500">{{ l.published_at || "" }}</div>
            </div>
            <div class="flex items-center gap-2">
              <button type="button" class="text-xs text-amber-400" @click="store.toggleLetterFavorite(l)">{{ l.is_favorite ? "★" : "☆" }}</button>
              <button
                v-if="l.url || l.images?.[0]"
                type="button"
                class="px-3 py-1 rounded-full bg-white/10 text-xs text-white hover:bg-white/20"
                @click="store.openLightbox((l.images?.length ? l.images : [l.url!]).map(u => ({ url: u, member: l.member, published_at: l.published_at })), 0)"
              >
                展映
              </button>
            </div>
          </div>
          <p v-if="l.text" class="text-xs text-zinc-300 leading-relaxed whitespace-pre-line">{{ l.text }}</p>
          <img
            v-if="l.thumbnail_url || l.url"
            :src="l.thumbnail_url || l.url"
            :alt="l.member || '信笺'"
            loading="lazy"
            class="max-h-48 rounded-lg object-contain cursor-zoom-in"
            @click="store.openLightbox((l.images?.length ? l.images : [l.url!]).map(u => ({ url: u, member: l.member, published_at: l.published_at })), 0)"
          />
        </div>
      </div>
    </div>
  </div>
</template>
