<script setup lang="ts">
import ArchiveHomePortal from "@/components/shared/ArchiveHomePortal.vue";
import MemberPickerBar from "@/components/shared/MemberPickerBar.vue";
import ArchiveMonthCalendar from "@/components/shared/ArchiveMonthCalendar.vue";
import MessageMediaBlock from "@/components/shared/MessageMediaBlock.vue";
import MessageActionsBar from "@/components/shared/MessageActionsBar.vue";
import BlogFilterBar from "@/components/shared/BlogFilterBar.vue";
import GalleryFilterBar from "@/components/shared/GalleryFilterBar.vue";
import {
  groupDotColor,
  groupLabel,
  useArchiveStore,
  type ArchiveSection,
} from "@/core/stores/archive";

const store = useArchiveStore();
const tabs: Array<{ id: ArchiveSection; label: string }> = [
  { id: "home", label: "首页" },
  { id: "messages", label: "消息气泡" },
  { id: "blogs", label: "博客" },
  { id: "gallery", label: "写真 Bento" },
  { id: "letters", label: "信件" },
];
</script>

<template>
  <div class="space-y-5">
    <!-- Floating Sub-filter Pill -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div
        class="inline-flex flex-wrap items-center gap-1 p-1 rounded-full border border-[var(--skin-border)] shadow-sm"
        style="background: var(--skin-surface); backdrop-filter: blur(18px);"
      >
        <button
          v-for="t in tabs"
          :key="t.id"
          type="button"
          class="px-3.5 py-1.5 rounded-full text-xs transition"
          :class="store.section === t.id ? 'bg-[var(--skin-accent)] text-white font-medium shadow-sm' : 'text-[var(--skin-muted)] hover:opacity-80'"
          @click="store.loadSection(t.id)"
        >
          {{ t.label }}
        </button>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <MemberPickerBar v-if="store.section === 'messages' || store.section === 'letters'" />
        <input
          v-model="store.searchQuery"
          type="search"
          placeholder="搜索气泡、成员或博客..."
          class="px-4 py-1.5 rounded-full text-xs border border-[var(--skin-border)] w-44 sm:w-52 focus:outline-none"
          style="background: var(--skin-surface); backdrop-filter: blur(18px);"
          @keyup.enter="store.loadSection(store.section)"
        />
      </div>
    </div>

    <ArchiveMonthCalendar v-if="store.section === 'messages'" />
    <BlogFilterBar v-else-if="store.section === 'blogs'" />
    <GalleryFilterBar v-else-if="store.section === 'gallery'" />

    <div v-if="store.loading" class="text-xs text-[var(--skin-muted)] text-center py-10">加载中...</div>

    <ArchiveHomePortal v-else-if="store.section === 'home'" />

    <!-- MESSAGES: Bento Grid -->
    <div v-else-if="store.section === 'messages'" class="grid grid-cols-1 lg:grid-cols-12 gap-5">
      <div
        class="lg:col-span-7 rounded-[26px] p-5 border border-[var(--skin-border)] shadow-lg space-y-4"
        style="background: var(--skin-surface); backdrop-filter: blur(22px) saturate(1.4);"
      >
        <div class="flex items-center justify-between">
          <span class="text-sm font-semibold">实时消息气泡</span>
          <span class="text-xs px-2.5 py-1 rounded-full bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
            {{ store.filteredMessages.length }} 条
          </span>
        </div>

        <div class="space-y-4">
          <div v-for="m in store.filteredMessages" :key="m.id" class="flex gap-3 items-start">
            <div
              class="w-9 h-9 rounded-full shrink-0 text-white text-xs font-bold flex items-center justify-center shadow"
              :style="{ background: groupDotColor(m.group) }"
            >
              {{ m.member.slice(0, 1) }}
            </div>
            <div class="flex-1 rounded-2xl rounded-tl-sm p-3.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2 shadow-sm min-w-0">
              <div class="flex items-center justify-between gap-2 text-xs">
                <span class="font-semibold truncate">
                  {{ m.member }}
                  <span class="font-normal text-[var(--skin-muted)]">· {{ groupLabel(m.group) }}</span>
                </span>
                <span class="font-mono text-[11px] text-[var(--skin-muted)] shrink-0">{{ m.published_at || m.time || "" }}</span>
              </div>
              <p v-if="m.text" class="text-sm leading-relaxed whitespace-pre-line">{{ m.text }}</p>
              <p
                v-if="m.translated_text || m.translation"
                class="text-xs leading-relaxed rounded-xl px-3 py-2 bg-[var(--skin-surface)] text-[var(--skin-muted)] whitespace-pre-line"
              >
                {{ m.translated_text || m.translation }}
              </p>
              <MessageMediaBlock :msg="m" />
              <MessageActionsBar :msg="m" />
            </div>
          </div>
          <div v-if="!store.filteredMessages.length" class="py-8 text-center text-xs text-[var(--skin-muted)]">暂无消息</div>
        </div>
      </div>

      <aside class="lg:col-span-5 space-y-5">
        <div
          class="rounded-[26px] p-5 border border-[var(--skin-border)] shadow-lg space-y-3"
          style="background: var(--skin-surface); backdrop-filter: blur(22px) saturate(1.4);"
        >
          <div class="flex items-center justify-between">
            <span class="text-xs font-semibold">精选写真 Bento</span>
            <button type="button" class="text-xs font-medium" style="color: var(--skin-accent);" @click="store.loadSection('gallery')">
              全部 →
            </button>
          </div>
          <div class="grid grid-cols-2 gap-3">
            <img
              v-for="(p, idx) in store.gallery.slice(0, 4)"
              :key="p.url + idx"
              :src="p.thumb || p.url"
              :alt="p.member || 'photo'"
              loading="lazy"
              class="w-full aspect-square object-cover rounded-[18px] cursor-zoom-in shadow-sm"
              @click="store.openLightbox(store.gallery, idx)"
            />
          </div>
        </div>

        <div
          class="rounded-[26px] p-5 border border-[var(--skin-border)] shadow-lg space-y-3"
          style="background: var(--skin-surface); backdrop-filter: blur(22px) saturate(1.4);"
        >
          <div class="text-xs font-semibold">最新公式博客</div>
          <div
            v-for="b in store.filteredBlogs.slice(0, 3)"
            :key="b.id"
            class="p-3 rounded-2xl bg-[var(--skin-surface-2)] cursor-pointer hover:opacity-85 transition"
            @click="store.openBlogDetail(b)"
          >
            <div class="text-xs font-semibold">{{ b.title }}</div>
            <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">{{ b.author || b.member }} · {{ groupLabel(b.group) }}</div>
          </div>
        </div>
      </aside>
    </div>

    <!-- BLOGS -->
    <div v-else-if="store.section === 'blogs'" class="grid grid-cols-1 md:grid-cols-2 gap-5">
      <article
        v-for="b in store.filteredBlogs"
        :key="b.id"
        class="rounded-[24px] p-5 border border-[var(--skin-border)] shadow-lg cursor-pointer flex items-center justify-between gap-4"
        style="background: var(--skin-surface); backdrop-filter: blur(22px);"
        @click="store.openBlogDetail(b)"
      >
        <div class="min-w-0 space-y-1.5">
          <div class="text-xs text-[var(--skin-muted)]">{{ groupLabel(b.group) }} · {{ b.author || b.member }} · {{ b.published_at || b.date }}</div>
          <h3 class="text-base font-semibold truncate">{{ b.title }}</h3>
          <p v-if="b.summary" class="text-xs text-[var(--skin-muted)] line-clamp-2">{{ b.summary }}</p>
        </div>
        <img v-if="b.cover" :src="b.cover" :alt="b.title" loading="lazy" class="w-16 h-16 rounded-2xl object-cover shrink-0 border border-[var(--skin-border)]" />
      </article>
    </div>

    <!-- GALLERY -->
    <div
      v-else-if="store.section === 'gallery'"
      :class="store.galleryLayout === 'masonry' ? 'columns-2 sm:columns-3 lg:columns-4 gap-4 space-y-4' : 'grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4'"
    >
      <div
        v-for="(p, idx) in store.filteredGallery"
        :key="p.url + idx"
        class="group relative rounded-[22px] overflow-hidden border border-[var(--skin-border)] shadow-md cursor-zoom-in break-inside-avoid"
        style="background: var(--skin-surface);"
        @click="store.openLightbox(store.filteredGallery, idx)"
      >
        <img :src="p.thumb || p.url" :alt="p.member || 'photo'" loading="lazy" class="w-full object-cover" :class="store.galleryLayout === 'grid' ? 'aspect-[3/4]' : ''" />
        <span v-if="p.member" class="absolute bottom-2 left-2 px-2 py-0.5 rounded-full text-[10px] bg-black/60 text-white backdrop-blur-sm">
          {{ p.member }}
        </span>
      </div>
    </div>

    <!-- LETTERS -->
    <div v-else class="space-y-4">
      <div class="flex justify-end">
        <button type="button" class="px-4 py-1.5 rounded-full text-xs text-white" style="background: var(--skin-accent);" :disabled="store.lettersSyncing" @click="store.syncLetters()">
          {{ store.lettersSyncing ? "同步中..." : "同步信件" }}
        </button>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div
          v-for="l in store.letters"
          :key="l.id"
          class="rounded-[22px] p-4 border border-[var(--skin-border)] shadow space-y-2"
          style="background: var(--skin-surface);"
        >
          <div class="flex items-center justify-between gap-2">
            <div>
              <div class="text-sm font-semibold">{{ l.member || store.selectedMember || "粉丝信件" }}</div>
              <div class="text-xs text-[var(--skin-muted)]">{{ l.published_at || "" }}</div>
            </div>
            <div class="flex items-center gap-2">
              <button type="button" class="text-xs" @click="store.toggleLetterFavorite(l)">{{ l.is_favorite ? "★" : "☆" }}</button>
              <button
                v-if="l.url || l.images?.[0]"
                type="button"
                class="px-3 py-1 rounded-full text-xs text-white"
                style="background: var(--skin-accent);"
                @click="store.openLightbox((l.images?.length ? l.images : [l.url!]).map(u => ({ url: u, member: l.member, published_at: l.published_at })), 0)"
              >
                打开
              </button>
            </div>
          </div>
          <p v-if="l.text" class="text-xs leading-relaxed whitespace-pre-line">{{ l.text }}</p>
          <img
            v-if="l.thumbnail_url || l.url"
            :src="l.thumbnail_url || l.url"
            :alt="l.member || '信笺'"
            loading="lazy"
            class="max-h-48 rounded-xl object-contain cursor-zoom-in"
            @click="store.openLightbox((l.images?.length ? l.images : [l.url!]).map(u => ({ url: u, member: l.member, published_at: l.published_at })), 0)"
          />
        </div>
      </div>
    </div>
  </div>
</template>
