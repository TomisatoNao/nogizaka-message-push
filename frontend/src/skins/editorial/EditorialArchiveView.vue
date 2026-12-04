<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { ChevronDown, ChevronUp, Search } from "lucide-vue-next";
import ArchiveMonthCalendar from "@/components/shared/ArchiveMonthCalendar.vue";
import ArchiveHomePortal from "@/components/shared/ArchiveHomePortal.vue";
import MessageMediaBlock from "@/components/shared/MessageMediaBlock.vue";
import MessageActionsBar from "@/components/shared/MessageActionsBar.vue";
import BlogFilterBar from "@/components/shared/BlogFilterBar.vue";
import GalleryFilterBar from "@/components/shared/GalleryFilterBar.vue";
import GallerySkeleton from "@/components/shared/GallerySkeleton.vue";
import GroupedMemberSelect, { type GroupedMemberOption } from "@/components/shared/GroupedMemberSelect.vue";
import {
  groupDotColor,
  groupLabel,
  useArchiveStore,
  type ArchiveGalleryItem,
} from "@/core/stores/archive";

const store = useArchiveStore();

const currentMemberDisplay = computed(() => {
  const hit = store.members.find((m) => m.name === store.selectedMember);
  return (hit?.display || store.selectedMember || "").replace(/_/g, " ");
});

const messageMemberOptions = computed<GroupedMemberOption[]>(() =>
  store.members.map((m) => ({
    value: m.name,
    label: (m.display || m.name).replace(/_/g, " "),
    group: m.group,
    count: m.count ?? 0,
    countUnit: " 条",
    avatar: m.avatar,
  })),
);

const letterMemberOptions = computed<GroupedMemberOption[]>(() => {
  const withLetters = store.members.filter((m) => (m.letters_total ?? 0) > 0);
  const src = withLetters.length ? withLetters : store.members;
  return src.map((m) => ({
    value: m.name,
    label: (m.display || m.name).replace(/_/g, " "),
    group: m.group,
    count: m.letters_total ?? 0,
    countUnit: " 封",
    avatar: m.avatar,
  }));
});

async function onMemberPicked(name: string) {
  store.selectedMember = name;
  store.selectedMonth = "";
  store.selectedDate = "";
  await store.loadSection(store.section);
}

// Stable JS multi-column masonry: item i stays in column (i % colCount) so "Load More" NEVER reshuffles existing photos
function calcMasonryCols(): number {
  if (typeof window === "undefined") return 4;
  if (window.innerWidth >= 1024) return 4;
  if (window.innerWidth >= 640) return 3;
  return 2;
}

const masonryColCount = ref<number>(calcMasonryCols());
const compactSticky = ref(false);

const MSG_COLLAPSE_KEY = "sakamichi_v2_filter_collapsed_messages";
function readMsgCollapsed(): boolean {
  try {
    return sessionStorage.getItem(MSG_COLLAPSE_KEY) === "1";
  } catch {
    return false;
  }
}
const msgFilterCollapsed = ref<boolean>(readMsgCollapsed());
function toggleMsgFilterCollapsed() {
  msgFilterCollapsed.value = !msgFilterCollapsed.value;
  try {
    sessionStorage.setItem(MSG_COLLAPSE_KEY, msgFilterCollapsed.value ? "1" : "0");
  } catch {
    // ignore storage errors
  }
}

const MSG_TYPE_LABELS: Record<string, string> = {
  "": "全部类型",
  text: "文字",
  picture: "图片",
  voice: "语音",
  video: "视频",
};

const messageSummaryText = computed(() => {
  const member = currentMemberDisplay.value || "全部成员";
  const month = store.selectedMonth ? store.selectedMonth.replace("-", "/") : "全部月份";
  const date = store.selectedDate ? ` · ${store.selectedDate}` : "";
  const type = MSG_TYPE_LABELS[store.messageType] || "全部类型";
  const fav = store.starredOnly ? " · 仅看收藏" : "";
  const q = store.searchQuery.trim() ? ` · 「${store.searchQuery.trim()}」` : "";
  return `${member} · ${month}${date} · ${type}${fav}${q}`;
});

async function resetMessageFilters() {
  store.selectedDate = "";
  store.messageType = "";
  store.starredOnly = false;
  store.messageOrder = "desc";
  store.showAutoTags = true;
  store.searchQuery = "";
  if (store.months.length) {
    store.selectedMonth = `${store.months[0].year}-${String(store.months[0].month).padStart(2, "0")}`;
  }
  await store.loadSection("messages");
}

function onResize() {
  masonryColCount.value = calcMasonryCols();
}

function onScroll() {
  compactSticky.value = window.scrollY > 96;
}

onMounted(() => {
  window.addEventListener("resize", onResize, { passive: true });
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
});
onBeforeUnmount(() => {
  window.removeEventListener("resize", onResize);
  window.removeEventListener("scroll", onScroll);
});

// Shortest-column-first deterministic masonry: places each photo into the currently shortest column
// using its aspect ratio so column bottoms stay balanced while appending new pages never reshuffles existing photos.
const masonryColumns = computed<Array<Array<{ item: ArchiveGalleryItem; index: number }>>>(() => {
  const n = Math.max(1, masonryColCount.value);
  const cols: Array<Array<{ item: ArchiveGalleryItem; index: number }>> = Array.from({ length: n }, () => []);
  const colHeights = Array.from({ length: n }, () => 0);
  store.filteredGallery.forEach((item, index) => {
    let minCol = 0;
    for (let c = 1; c < n; c += 1) {
      if (colHeights[c] < colHeights[minCol]) minCol = c;
    }
    cols[minCol].push({ item, index });
    const ratio =
      item.width && item.height
        ? Math.min(2.4, Math.max(0.45, item.height / item.width))
        : 1.25;
    colHeights[minCol] += ratio + 0.22;
  });
  return cols;
});
</script>

<template>
  <div class="space-y-5 md:space-y-7 min-w-0">
    <!-- Messages Unified Filter Bar (shared desktop & mobile DOM; collapsible on mobile with live summary) -->
    <section
      v-if="store.section === 'messages'"
      class="sk-filter-bar sk-card text-xs border border-[var(--skin-border)] bg-[var(--skin-surface)] p-3.5 md:p-4 space-y-2.5"
      style="border-radius: var(--skin-radius);"
    >
      <!-- Mobile Collapsible Header / Summary Row -->
      <div class="flex md:hidden items-center justify-between gap-2">
        <div class="min-w-0 flex-1 truncate text-[11px] text-[var(--skin-muted)]">
          {{ msgFilterCollapsed ? messageSummaryText : "消息筛选条件" }}
        </div>
        <button
          type="button"
          class="shrink-0 inline-flex items-center gap-1 min-h-[34px] px-2 text-[11px] text-[var(--skin-muted)] hover:text-[var(--skin-text)] transition"
          @click="toggleMsgFilterCollapsed"
        >
          <span>{{ msgFilterCollapsed ? "展开" : "收起" }}</span>
          <ChevronDown v-if="msgFilterCollapsed" class="w-3.5 h-3.5" />
          <ChevronUp v-else class="w-3.5 h-3.5" />
        </button>
      </div>

      <div :class="msgFilterCollapsed ? 'hidden md:block' : 'block'" class="space-y-2.5">
        <!-- Unified Member Select + Search Input (desktop: 1-row inline; mobile: stacked full-width) -->
        <div class="flex flex-col md:flex-row md:items-center md:justify-between gap-2">
          <div class="w-full md:w-auto">
            <GroupedMemberSelect
              v-if="messageMemberOptions.length"
              :model-value="store.selectedMember"
              :options="messageMemberOptions"
              :allow-all="false"
              all-label="选择成员"
              count-unit=" 条"
              @change="onMemberPicked"
            />
          </div>
          <div class="relative w-full md:w-72">
            <Search class="w-4 h-4 md:w-3.5 md:h-3.5 text-[var(--skin-muted)] pointer-events-none absolute left-3 md:left-2.5 top-1/2 -translate-y-1/2" />
            <input
              v-model="store.searchQuery"
              type="search"
              placeholder="检索当前成员消息..."
              class="w-full min-h-[40px] md:min-h-0 pl-9 md:pl-8 pr-3 md:pr-2.5 py-2 md:py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs focus:outline-none focus:border-[var(--skin-text)]"
              style="border-radius: var(--skin-radius-sm);"
              @keyup.enter="store.loadSection('messages')"
            />
          </div>
        </div>

        <ArchiveMonthCalendar />

        <div
          v-if="store.selectedDate || store.messageType || store.starredOnly || store.searchQuery.trim()"
          class="md:hidden pt-0.5"
        >
          <button
            type="button"
            class="min-h-[34px] text-[11px] text-[var(--skin-muted)] hover:text-[var(--skin-text)] underline"
            @click="resetMessageFilters"
          >
            重置筛选
          </button>
        </div>
      </div>
    </section>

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

    <!-- MESSAGES: Modern Rounded Card Stream matching Sakamichi Time Archive -->
    <div v-else-if="store.section === 'messages'" class="w-full space-y-4">
      <div class="flex items-center justify-between text-xs px-1">
        <div class="flex items-center gap-2">
          <svg class="w-4 h-3.5 shrink-0" viewBox="0 0 36 28" fill="none" aria-hidden="true">
            <polygon points="8,3 14,3 8,25 2,25" fill="#7c4fb5" />
            <polygon points="17,3 23,3 17,25 11,25" fill="#e57ba5" />
            <polygon points="26,3 32,3 26,25 20,25" fill="#4aaee0" />
          </svg>
          <span class="font-bold text-sm">{{ currentMemberDisplay || "全部消息" }}</span>
        </div>
        <span class="text-[11px] text-[var(--skin-muted)] tabular-nums">已加载 {{ store.filteredMessages.length }} 条</span>
      </div>

      <div v-if="store.filteredMessages.length" class="space-y-3.5">
        <article
          v-for="msg in store.filteredMessages"
          :key="msg.id"
          class="sk-card p-4 sm:p-5 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3.5"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between gap-3">
            <div class="flex items-center gap-2 min-w-0">
              <span class="w-2.5 h-2.5 rounded-full shrink-0" :style="{ background: groupDotColor(msg.group) }"></span>
              <span class="text-sm font-bold truncate">{{ msg.member }}</span>
              <span
                class="px-2 py-0.5 rounded-full text-[10px] font-medium bg-[var(--skin-surface-2)] text-[var(--skin-muted)] shrink-0"
              >
                {{ groupLabel(msg.group) }}
              </span>
            </div>
            <span class="text-[11px] font-mono tabular-nums text-[var(--skin-muted)] shrink-0">{{ msg.published_at || msg.time || "" }}</span>
          </div>

          <MessageMediaBlock :msg="msg" />

          <p
            v-if="msg.text"
            class="whitespace-pre-line"
            :class="(msg.translated_text || msg.translation) ? 'text-[13px] leading-relaxed text-[var(--skin-muted)]' : 'text-[14.5px] leading-7'"
          >
            {{ msg.text }}
          </p>
          <p
            v-if="msg.translated_text || msg.translation"
            class="text-[14.5px] font-medium leading-7 text-[var(--skin-text)] whitespace-pre-line pt-2.5 border-t border-dashed border-[var(--skin-border)]"
          >
            {{ msg.translated_text || msg.translation }}
          </p>

          <MessageActionsBar :msg="msg" />
        </article>
      </div>
      <div
        v-else
        class="sk-card py-14 text-center text-xs text-[var(--skin-muted)] border border-[var(--skin-border)] bg-[var(--skin-surface)]"
        style="border-radius: var(--skin-radius);"
      >
        当前筛选条件下暂无归档消息。
      </div>
    </div>

    <!-- BLOGS: Modern Rounded Cards matching Sakamichi Time Archive -->
    <div v-else-if="store.section === 'blogs'" class="space-y-3">
      <article
        v-for="b in store.filteredBlogs"
        :key="b.id"
        class="sk-card p-4 sm:p-5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)]/60 transition-all duration-200 hover:-translate-y-0.5 flex items-center justify-between gap-4 cursor-pointer"
        style="border-radius: var(--skin-radius);"
        @click="store.openBlogDetail(b)"
      >
        <div class="min-w-0 flex-1 space-y-1.5">
          <div class="flex flex-wrap items-center gap-2 text-[11px] text-[var(--skin-muted)]">
            <span
              class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[var(--skin-surface-2)] text-[var(--skin-text)]"
            >
              <span class="w-1.5 h-1.5 rounded-full" :style="{ background: groupDotColor(b.group) }" />
              {{ groupLabel(b.group) }}
            </span>
            <span class="font-semibold text-[var(--skin-text)]/85">{{ b.author || b.member || "" }}</span>
            <span class="font-mono tabular-nums">{{ b.published_at || b.date || "" }}</span>
            <span v-if="b.has_translation" class="px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-500/15 text-emerald-600 dark:text-emerald-400">已翻译</span>
            <span v-if="b.image_count" class="px-2 py-0.5 rounded-full text-[10px] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">{{ b.image_count }} 图</span>
          </div>
          <div
            v-if="b.title_zh && b.title_zh !== b.title"
            class="text-xs text-[var(--skin-muted)] truncate"
          >
            {{ b.title }}
          </div>
          <h3 class="text-base sm:text-[17px] font-bold tracking-tight leading-snug line-clamp-2">
            {{ (b.title_zh && b.title_zh !== b.title) ? b.title_zh : b.title }}
          </h3>
          <p v-if="b.summary" class="text-xs text-[var(--skin-muted)] line-clamp-2 leading-relaxed">{{ b.summary }}</p>
        </div>
        <div
          class="w-20 h-20 sm:w-24 sm:h-24 shrink-0 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] overflow-hidden flex items-center justify-center"
          style="border-radius: var(--skin-radius-sm);"
        >
          <img
            v-if="b.cover"
            :src="b.cover"
            :alt="b.title"
            loading="lazy"
            decoding="async"
            class="w-full h-full object-cover"
          />
          <span v-else class="text-xs font-medium text-[var(--skin-muted)]">博客</span>
        </div>
      </article>
      <div
        v-if="!store.filteredBlogs.length"
        class="sk-card py-14 text-center text-xs text-[var(--skin-muted)] border border-[var(--skin-border)] bg-[var(--skin-surface)]"
        style="border-radius: var(--skin-radius);"
      >
        暂无匹配博客。
      </div>
    </div>

    <!-- GALLERY: Modern Rounded Photo Cards matching Sakamichi Time Archive -->
    <template v-else-if="store.section === 'gallery'">
      <!-- Stable Multi-Column Masonry (appending more photos never shifts existing cards) -->
      <div
        v-if="store.galleryLayout === 'masonry' && store.filteredGallery.length"
        class="grid gap-4 items-start"
        :style="{ gridTemplateColumns: `repeat(${masonryColCount}, minmax(0, 1fr))` }"
      >
        <div v-for="(col, colIdx) in masonryColumns" :key="colIdx" class="space-y-4 min-w-0">
          <figure
            v-for="entry in col"
            :key="entry.item.url + entry.index"
            class="sk-card group overflow-hidden border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)]/50 transition-all duration-200 hover:-translate-y-0.5 cursor-zoom-in"
            style="border-radius: var(--skin-radius);"
            @click="store.openLightbox(store.filteredGallery, entry.index)"
          >
            <div class="relative overflow-hidden bg-[var(--skin-surface-2)]">
              <img
                :src="entry.item.thumb || entry.item.url"
                alt=""
                loading="lazy"
                decoding="async"
                class="w-full object-cover transition duration-300 group-hover:scale-105"
                :style="entry.item.width && entry.item.height ? { aspectRatio: `${entry.item.width} / ${entry.item.height}` } : undefined"
              />
              <span
                v-if="entry.item.group"
                class="absolute top-2 left-2 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-white/90 text-[#1c1926] shadow-sm backdrop-blur-sm"
              >
                <span class="w-1.5 h-1.5 rounded-full" :style="{ background: groupDotColor(entry.item.group) }" />
                {{ groupLabel(entry.item.group) }}
              </span>
            </div>
            <figcaption class="px-3 py-2.5 flex items-center justify-between gap-2 text-[11px]">
              <span class="font-semibold truncate text-[var(--skin-text)]">{{ entry.item.member || "坂道" }}</span>
              <span class="text-[10px] text-[var(--skin-muted)] shrink-0">{{ entry.item.source === "blog" ? "博客" : "消息" }}</span>
            </figcaption>
          </figure>
        </div>
      </div>

      <!-- Uniform 1:1 Square 5-Column Grid (1:1 SPA .photo-grid) -->
      <div
        v-else-if="store.filteredGallery.length"
        class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-4"
      >
        <figure
          v-for="(p, idx) in store.filteredGallery"
          :key="p.url + idx"
          class="sk-card group overflow-hidden border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)]/50 transition-all duration-200 hover:-translate-y-0.5 cursor-zoom-in"
          style="border-radius: 14px;"
          @click="store.openLightbox(store.filteredGallery, idx)"
        >
          <div class="relative aspect-square overflow-hidden bg-[var(--skin-surface-2)]">
            <img
              :src="p.thumb || p.url"
              alt=""
              loading="lazy"
              decoding="async"
              class="w-full h-full object-cover object-top transition duration-300 group-hover:scale-105"
            />
            <span
              v-if="p.group"
              class="absolute top-2 left-2 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-white/92 text-[#1c1926] shadow-sm backdrop-blur-sm"
            >
              <span class="w-1.5 h-1.5 rounded-full" :style="{ background: groupDotColor(p.group) }" />
              {{ groupLabel(p.group) }}
            </span>
            <span
              class="absolute right-2 bottom-2 w-6 h-6 rounded-full bg-black/50 text-white text-[11px] inline-flex items-center justify-center"
              aria-hidden="true"
            >
              ⤢
            </span>
          </div>
          <figcaption class="px-3 py-2.5 flex items-center justify-between gap-2 text-[12px]">
            <span class="font-bold truncate text-[var(--skin-text)]">{{ p.member || "坂道" }}</span>
            <span class="text-[10.5px] text-[var(--skin-muted)] shrink-0">{{ p.source === "blog" ? "博客" : "消息" }}</span>
          </figcaption>
        </figure>
      </div>

      <div
        v-else
        class="sk-card py-14 text-center text-xs text-[var(--skin-muted)] border border-[var(--skin-border)] bg-[var(--skin-surface)]"
        style="border-radius: var(--skin-radius);"
      >
        暂无匹配的画廊图片。
      </div>
    </template>

    <!-- LETTERS: Modern Rounded Cards -->
    <div v-else class="w-full space-y-4">
      <section
        class="sk-filter-bar sk-card text-xs border border-[var(--skin-border)] bg-[var(--skin-surface)] p-3.5 flex flex-wrap items-center justify-between gap-2.5"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex-1 md:flex-none min-w-0">
          <GroupedMemberSelect
            :model-value="store.selectedMember"
            :options="letterMemberOptions"
            :allow-all="false"
            all-label="选择成员"
            count-unit=" 封"
            :trigger-label-override="`${currentMemberDisplay || '选择成员'}（${store.letters.length} 封信件）`"
            @change="onMemberPicked"
          />
        </div>
        <button
          type="button"
          class="shrink-0 min-h-[38px] md:min-h-0 px-3.5 py-2 text-xs text-white font-medium hover:opacity-90 disabled:opacity-50 transition"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
          title="从已配置的订阅账号拉取该成员最新粉丝信件"
          :disabled="store.lettersSyncing"
          @click="store.syncLetters()"
        >
          {{ store.lettersSyncing ? "同步中..." : "同步最新信件" }}
        </button>
      </section>
      <div v-if="store.letters.length" class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div
          v-for="l in store.letters"
          :key="l.id"
          class="sk-card p-4 sm:p-5 border border-[var(--skin-border)] bg-[var(--skin-surface)] flex flex-col justify-between gap-3"
          style="border-radius: var(--skin-radius);"
        >
          <div class="space-y-2.5 min-w-0">
            <div class="flex items-center justify-between gap-2 text-xs text-[var(--skin-muted)]">
              <span class="font-bold text-[var(--skin-text)]">{{ (l.member || currentMemberDisplay || "粉丝信件").replace(/_/g, " ") }}</span>
              <span v-if="l.published_at" class="font-mono text-[11px] tabular-nums">{{ l.published_at }}</span>
            </div>
            <p v-if="l.text" class="text-sm leading-relaxed whitespace-pre-line">{{ l.text }}</p>
            <img
              v-if="l.url || l.thumbnail_url"
              :src="l.url || l.thumbnail_url"
              alt=""
              loading="lazy"
              decoding="async"
              class="w-full max-h-80 object-contain border border-[var(--skin-border)] bg-[var(--skin-surface-2)] cursor-zoom-in"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.openLightbox((l.images?.length ? l.images : [l.url || l.thumbnail_url!]).map(u => ({ url: u, member: l.member, published_at: l.published_at })), 0)"
            />
          </div>
          <div class="flex items-center justify-end gap-2 pt-2 border-t border-[var(--skin-border)]/70 text-xs">
            <button
              type="button"
              class="inline-flex items-center justify-center px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] transition"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.toggleLetterFavorite(l)"
            >
              {{ l.is_favorite ? "★ 已收藏" : "☆ 收藏" }}
            </button>
            <button
              v-if="l.url || l.images?.[0]"
              type="button"
              class="inline-flex items-center justify-center px-3 py-1.5 text-white font-medium hover:opacity-90 transition"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              @click="store.openLightbox((l.images?.length ? l.images : [l.url!]).map(u => ({ url: u, member: l.member, published_at: l.published_at })), 0)"
            >
              查看大图
            </button>
          </div>
        </div>
      </div>
      <div
        v-else
        class="sk-card py-14 text-center text-xs text-[var(--skin-muted)] border border-[var(--skin-border)] bg-[var(--skin-surface)]"
        style="border-radius: var(--skin-radius);"
      >
        暂无归档信件。
      </div>
    </div>
  </div>
</template>
