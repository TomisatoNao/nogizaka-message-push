<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import MemberPickerBar from "@/components/shared/MemberPickerBar.vue";
import ArchiveMonthCalendar from "@/components/shared/ArchiveMonthCalendar.vue";
import ArchiveHomePortal from "@/components/shared/ArchiveHomePortal.vue";
import MessageMediaBlock from "@/components/shared/MessageMediaBlock.vue";
import MessageActionsBar from "@/components/shared/MessageActionsBar.vue";
import BlogFilterBar from "@/components/shared/BlogFilterBar.vue";
import GalleryFilterBar from "@/components/shared/GalleryFilterBar.vue";
import GallerySkeleton from "@/components/shared/GallerySkeleton.vue";
import {
  groupLabel,
  useArchiveStore,
  type ArchiveGalleryItem,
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
const indexMessages = computed(() => store.filteredMessages.slice(1, 20));

// Stable JS multi-column masonry: item i stays in column (i % colCount) so "Load More" NEVER reshuffles existing photos
function calcMasonryCols(): number {
  if (typeof window === "undefined") return 4;
  if (window.innerWidth >= 1024) return 4;
  if (window.innerWidth >= 640) return 3;
  return 2;
}

const masonryColCount = ref<number>(calcMasonryCols());

function onResize() {
  masonryColCount.value = calcMasonryCols();
}

onMounted(() => window.addEventListener("resize", onResize, { passive: true }));
onBeforeUnmount(() => window.removeEventListener("resize", onResize));

const masonryColumns = computed<Array<Array<{ item: ArchiveGalleryItem; index: number }>>>(() => {
  const n = Math.max(1, masonryColCount.value);
  const cols: Array<Array<{ item: ArchiveGalleryItem; index: number }>> = Array.from({ length: n }, () => []);
  store.filteredGallery.forEach((item, index) => {
    cols[index % n].push({ item, index });
  });
  return cols;
});
</script>

<template>
  <div class="space-y-7">
    <!-- Editorial Section & Group Hairline Bar -->
    <div class="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--skin-border)] pb-3 text-xs">
      <div class="flex flex-wrap items-center gap-5 tracking-widest">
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
      <div v-if="store.section !== 'home'" class="flex flex-wrap items-center gap-3">
        <template v-if="store.section !== 'blogs'">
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
        </template>
        <MemberPickerBar v-if="store.section === 'messages' || store.section === 'letters'" />
        <input
          v-model="store.searchQuery"
          type="search"
          placeholder="检索词句或成员..."
          class="bg-transparent border-b border-[var(--skin-border)] px-1 py-0.5 text-xs focus:outline-none focus:border-[var(--skin-text)] w-36"
          @keyup.enter="store.section === 'messages' ? store.loadSection('messages') : undefined"
        />
      </div>
    </div>

    <ArchiveMonthCalendar v-if="store.section === 'messages'" />
    <BlogFilterBar v-else-if="store.section === 'blogs'" />
    <GalleryFilterBar v-else-if="store.section === 'gallery'" />

    <GallerySkeleton v-if="store.loading && store.section === 'gallery'" :count="8" />
    <div v-else-if="store.loading && store.section === 'home' && !store.home" class="space-y-6 animate-pulse">
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        <div v-for="n in 4" :key="n" class="h-24 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"></div>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div v-for="n in 3" :key="n" class="h-16 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"></div>
      </div>
      <div class="grid grid-cols-3 sm:grid-cols-6 gap-2.5">
        <div v-for="n in 6" :key="n" class="aspect-[3/4] border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"></div>
      </div>
    </div>
    <div v-else-if="store.loading" class="py-12 text-center text-xs text-[var(--skin-muted)] font-mono tracking-widest">
      正在载入归档内容...
    </div>
    <div v-else-if="store.error" class="py-8 text-xs text-red-600 border-y border-red-400/40">
      加载失败：{{ store.error }}
    </div>

    <!-- HOME -->
    <ArchiveHomePortal v-else-if="store.section === 'home'" />

    <!-- MESSAGES: Magazine 7/5 Cover Story + Right Vertical Index -->
    <div v-else-if="store.section === 'messages'" class="grid grid-cols-1 lg:grid-cols-12 gap-10">
      <div class="lg:col-span-7 space-y-5">
        <div class="flex items-center justify-between text-[11px] tracking-[0.18em] uppercase text-[var(--skin-muted)] border-b border-[var(--skin-border)] pb-2 font-mono">
          <span>COVER STORY · {{ leadMessage ? groupLabel(leadMessage.group) : "SAKAMICHI" }}</span>
          <span>{{ leadMessage?.published_at || leadMessage?.time || "TODAY" }}</span>
        </div>

        <template v-if="leadMessage">
          <MessageMediaBlock :msg="leadMessage" />
          <div class="grid grid-cols-1 sm:grid-cols-12 gap-5 pt-2">
            <div class="sm:col-span-4 space-y-1">
              <div class="text-2xl" style="font-family: var(--skin-serif);">{{ leadMessage.member }}</div>
              <div class="text-xs text-[var(--skin-muted)]">{{ groupLabel(leadMessage.group) }}</div>
            </div>
            <div class="sm:col-span-8 space-y-3 sm:border-l sm:border-[var(--skin-border)] sm:pl-6">
              <p v-if="leadMessage.text" class="text-base leading-8 whitespace-pre-line" style="font-family: var(--skin-serif);">
                {{ leadMessage.text }}
              </p>
              <p v-if="leadMessage.translated_text || leadMessage.translation" class="text-sm leading-7 text-[var(--skin-muted)] whitespace-pre-line">
                {{ leadMessage.translated_text || leadMessage.translation }}
              </p>
              <MessageActionsBar :msg="leadMessage" />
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
          <MessageMediaBlock :msg="m" />
          <p v-if="m.text" class="text-sm leading-7 whitespace-pre-line">{{ m.text }}</p>
          <p v-if="m.translated_text || m.translation" class="text-xs leading-6 text-[var(--skin-muted)] whitespace-pre-line">
            {{ m.translated_text || m.translation }}
          </p>
          <MessageActionsBar :msg="m" />
        </article>
      </aside>
    </div>

    <!-- BLOGS -->
    <div v-else-if="store.section === 'blogs'" class="divide-y divide-[var(--skin-border)] border-t border-[var(--skin-border)]">
      <article
        v-for="b in store.filteredBlogs"
        :key="b.id"
        class="py-5 grid grid-cols-1 sm:grid-cols-12 gap-4 items-center cursor-pointer hover:opacity-85 transition"
        @click="store.openBlogDetail(b)"
      >
        <div class="sm:col-span-3 space-y-1 text-xs font-mono text-[var(--skin-muted)]">
          <div>{{ b.published_at || b.date || "" }} · {{ groupLabel(b.group) }}</div>
          <div class="flex flex-wrap items-center gap-1.5 text-[10px]">
            <span v-if="b.has_translation" class="px-1.5 py-0.5 bg-emerald-500/15 text-emerald-600 dark:text-emerald-400">已翻译</span>
            <span v-if="b.image_count" class="px-1.5 py-0.5 border border-[var(--skin-border)]">{{ b.image_count }} 图</span>
          </div>
        </div>
        <div class="sm:col-span-6 min-w-0">
          <h3 class="text-lg" style="font-family: var(--skin-serif);">{{ b.title }}</h3>
          <p v-if="b.summary" class="text-xs text-[var(--skin-muted)] mt-1 line-clamp-2">{{ b.summary }}</p>
        </div>
        <div class="sm:col-span-3 flex items-center justify-end gap-3">
          <span class="text-xs text-[var(--skin-muted)] truncate text-right">{{ b.author || b.member || "" }} →</span>
          <div class="w-14 h-14 shrink-0 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] overflow-hidden flex items-center justify-center">
            <img
              v-if="b.cover"
              :src="b.cover"
              :alt="b.title"
              loading="lazy"
              decoding="async"
              class="w-full h-full object-cover"
            />
            <span v-else class="text-[10px] font-mono text-[var(--skin-muted)]">文</span>
          </div>
        </div>
      </article>
      <div v-if="!store.filteredBlogs.length" class="py-10 text-xs text-[var(--skin-muted)]">暂无匹配博客。</div>
    </div>

    <!-- GALLERY -->
    <template v-else-if="store.section === 'gallery'">
      <!-- Stable Multi-Column Masonry (appending more photos never shifts existing cards) -->
      <div
        v-if="store.galleryLayout === 'masonry' && store.filteredGallery.length"
        class="grid gap-5 items-start"
        :style="{ gridTemplateColumns: `repeat(${masonryColCount}, minmax(0, 1fr))` }"
      >
        <div v-for="(col, colIdx) in masonryColumns" :key="colIdx" class="space-y-5 min-w-0">
          <figure
            v-for="entry in col"
            :key="entry.item.url + entry.index"
            class="space-y-2 cursor-zoom-in"
            @click="store.openLightbox(store.filteredGallery, entry.index)"
          >
            <img
              :src="entry.item.thumb || entry.item.url"
              alt=""
              loading="lazy"
              decoding="async"
              class="w-full object-cover border border-[var(--skin-border)]"
            />
            <figcaption class="flex items-center justify-between text-[11px] text-[var(--skin-muted)] font-mono">
              <span class="truncate">{{ entry.item.member || "坂道" }}</span>
              <span>{{ String(entry.index + 1).padStart(2, "0") }}</span>
            </figcaption>
          </figure>
        </div>
      </div>

      <!-- Uniform 3:4 Grid -->
      <div
        v-else-if="store.filteredGallery.length"
        class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-6"
      >
        <figure
          v-for="(p, idx) in store.filteredGallery"
          :key="p.url + idx"
          class="space-y-2 cursor-zoom-in"
          @click="store.openLightbox(store.filteredGallery, idx)"
        >
          <img
            :src="p.thumb || p.url"
            alt=""
            loading="lazy"
            decoding="async"
            class="w-full aspect-[3/4] object-cover border border-[var(--skin-border)]"
          />
          <figcaption class="flex items-center justify-between text-[11px] text-[var(--skin-muted)] font-mono">
            <span class="truncate">{{ p.member || "坂道" }}</span>
            <span>{{ String(idx + 1).padStart(2, "0") }}</span>
          </figcaption>
        </figure>
      </div>

      <div v-else class="py-10 text-xs text-[var(--skin-muted)]">暂无匹配的画廊图片。</div>
    </template>

    <!-- LETTERS -->
    <div v-else class="space-y-4">
      <div class="flex items-center justify-between gap-2">
        <span class="text-xs text-[var(--skin-muted)] font-mono">
          当前成员：{{ store.selectedMember || store.members[0]?.name || "未选择" }}（{{ store.letters.length }} 封来信）
        </span>
        <button
          type="button"
          class="px-3 py-1.5 text-xs border border-[var(--skin-border)] hover:opacity-80 disabled:opacity-50"
          :disabled="store.lettersSyncing"
          @click="store.syncLetters()"
        >
          {{ store.lettersSyncing ? "同步中..." : "同步最新信件" }}
        </button>
      </div>
      <div class="divide-y divide-[var(--skin-border)] border-t border-[var(--skin-border)]">
        <div v-for="l in store.letters" :key="l.id" class="py-4 flex flex-col sm:flex-row sm:items-start justify-between gap-4">
          <div class="space-y-1.5 min-w-0 flex-1">
            <div class="flex items-center gap-2 text-xs text-[var(--skin-muted)] font-mono">
              <span class="font-semibold text-[var(--skin-text)]">{{ l.member || store.selectedMember || "粉丝信件" }}</span>
              <span v-if="l.published_at">{{ l.published_at }}</span>
            </div>
            <p v-if="l.text" class="text-sm leading-relaxed whitespace-pre-line">{{ l.text }}</p>
            <img
              v-if="l.thumbnail_url || l.url"
              :src="l.thumbnail_url || l.url"
              :alt="l.member || '信笺图片'"
              loading="lazy"
              class="mt-2 max-h-56 object-contain border border-[var(--skin-border)] cursor-zoom-in"
              @click="store.openLightbox((l.images?.length ? l.images : [l.url!]).map(u => ({ url: u, member: l.member, published_at: l.published_at })), 0)"
            />
          </div>
          <div class="flex items-center gap-3 text-xs shrink-0">
            <button type="button" @click="store.toggleLetterFavorite(l)">{{ l.is_favorite ? "★ 已收藏" : "☆ 收藏" }}</button>
            <button
              v-if="l.url || l.images?.[0]"
              type="button"
              class="underline"
              @click="store.openLightbox((l.images?.length ? l.images : [l.url!]).map(u => ({ url: u, member: l.member, published_at: l.published_at })), 0)"
            >
              查看大图 →
            </button>
          </div>
        </div>
        <div v-if="!store.letters.length" class="py-10 text-xs text-[var(--skin-muted)]">暂无归档信件。</div>
      </div>
    </div>
  </div>
</template>
