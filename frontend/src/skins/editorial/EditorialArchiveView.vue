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
  type ArchiveSection,
} from "@/core/stores/archive";
import { useAuthStore } from "@/core/stores/auth";

const store = useArchiveStore();
const authStore = useAuthStore();

const tabs = computed<Array<{ id: ArchiveSection; label: string }>>(() => {
  const base: Array<{ id: ArchiveSection; label: string }> = [
    { id: "home", label: "首页总览" },
    { id: "messages", label: "消息抄" },
    { id: "blogs", label: "公式博客" },
    { id: "gallery", label: "写真帖" },
  ];
  if (authStore.isAdmin) {
    base.push({ id: "letters", label: "信件" });
  }
  return base;
});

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

const letterLightboxItems = computed(() =>
  store.letters
    .map((l) => {
      const u = l.url || l.thumbnail_url || l.images?.[0] || "";
      if (!u) return null;
      return {
        url: u,
        thumb: l.thumbnail_url || u,
        member: (l.member || currentMemberDisplay.value || "粉丝信件").replace(/_/g, " "),
        published_at: l.published_at || "",
        _letterId: l.id,
      };
    })
    .filter((x): x is NonNullable<typeof x> => Boolean(x)),
);

function openLetterLightbox(letterId: string | number) {
  const list = letterLightboxItems.value;
  if (!list.length) return;
  const idx = list.findIndex((x) => String(x._letterId) === String(letterId));
  store.openLightbox(list, idx >= 0 ? idx : 0);
}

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
    <!-- Editorial Section Bar: Pure & stable tab navigation aligned to content grid -->
    <div
      class="sk-subnav sticky top-0 z-30 w-full border-b border-[var(--skin-border)] bg-[var(--skin-bg)]/95 backdrop-blur-sm transition-all text-xs"
      :class="compactSticky ? 'py-1.5 shadow-sm' : 'py-2.5 md:py-3'"
    >
      <div class="flex items-center gap-3.5 md:gap-5 tracking-wider md:tracking-widest overflow-x-auto no-scrollbar min-w-0">
        <button
          v-for="t in tabs"
          :key="t.id"
          type="button"
          class="sk-tab shrink-0 whitespace-nowrap inline-flex items-center min-h-[40px] md:min-h-0 pb-1 transition"
          :class="store.section === t.id ? 'sk-tab--active border-b-2 border-[var(--skin-text)] font-medium text-[var(--skin-text)]' : 'text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          @click="store.loadSection(t.id)"
        >
          {{ t.label }}
        </button>
      </div>
    </div>

    <!-- Messages Unified Filter Bar (shared desktop & mobile DOM; collapsible on mobile with live summary) -->
    <section
      v-if="store.section === 'messages'"
      class="sk-filter-bar text-xs border md:border-0 border-[var(--skin-border)] bg-[var(--skin-surface)] md:bg-transparent p-3 md:p-0 space-y-2.5"
      style="border-radius: var(--skin-radius-sm);"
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

    <!-- MESSAGES: Full-width Editorial Journal Timeline (aligned with Blogs & Gallery) -->
    <div v-else-if="store.section === 'messages'" class="w-full space-y-5">
      <div class="flex items-center justify-between text-[11px] tracking-[0.18em] uppercase text-[var(--skin-muted)] border-b border-[var(--skin-border)] pb-2 font-mono">
        <span>MESSAGE JOURNAL · {{ currentMemberDisplay || "SAKAMICHI" }}</span>
        <span>已加载 {{ store.filteredMessages.length }} 条</span>
      </div>

      <div v-if="store.filteredMessages.length" class="divide-y divide-[var(--skin-border)]">
        <article
          v-for="msg in store.filteredMessages"
          :key="msg.id"
          class="py-6 space-y-3.5"
        >
          <div class="flex items-center justify-between gap-3">
            <div class="flex items-center gap-2 min-w-0">
              <span class="w-2 h-2 rounded-full shrink-0" :style="{ background: groupDotColor(msg.group) }"></span>
              <span class="text-base font-medium truncate" style="font-family: var(--skin-serif);">{{ msg.member }}</span>
              <span class="text-[11px] text-[var(--skin-muted)] shrink-0">{{ groupLabel(msg.group) }}</span>
            </div>
            <span class="text-[11px] font-mono text-[var(--skin-muted)] shrink-0">{{ msg.published_at || msg.time || "" }}</span>
          </div>

          <MessageMediaBlock :msg="msg" />

          <p
            v-if="msg.text"
            class="whitespace-pre-line"
            :class="(msg.translated_text || msg.translation) ? 'text-[13.5px] leading-7 text-[var(--skin-muted)]' : 'text-[15px] leading-8'"
            style="font-family: var(--skin-serif);"
          >
            {{ msg.text }}
          </p>
          <p
            v-if="msg.translated_text || msg.translation"
            class="text-[15px] font-medium leading-8 text-[var(--skin-text)] whitespace-pre-line pt-2.5 border-t border-dashed border-[var(--skin-border)]"
          >
            {{ msg.translated_text || msg.translation }}
          </p>

          <MessageActionsBar :msg="msg" />
        </article>
      </div>
      <div v-else class="py-12 text-center text-xs text-[var(--skin-muted)]">当前筛选条件下暂无归档消息。</div>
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
          <div
            v-if="b.title_zh && b.title_zh !== b.title"
            class="text-xs text-[var(--skin-muted)] truncate mb-0.5"
          >
            {{ b.title }}
          </div>
          <h3 class="text-lg" style="font-family: var(--skin-serif);">
            {{ (b.title_zh && b.title_zh !== b.title) ? b.title_zh : b.title }}
          </h3>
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
              class="w-full object-cover border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              :style="entry.item.width && entry.item.height ? { aspectRatio: `${entry.item.width} / ${entry.item.height}` } : undefined"
            />
            <figcaption class="flex items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)] font-mono">
              <span class="inline-flex items-center gap-1.5 min-w-0">
                <span class="truncate text-[var(--skin-text)] font-sans font-medium">{{ entry.item.member || "坂道" }}</span>
                <span
                  class="px-1.5 py-0.5 rounded-full text-[10px] font-sans font-semibold shrink-0 leading-none"
                  :class="(entry.item.source === 'blog' || entry.item.blog_id)
                    ? 'bg-pink-500/12 text-pink-600 dark:text-pink-300'
                    : 'bg-sky-500/12 text-sky-600 dark:text-sky-300'"
                >
                  {{ (entry.item.source === "blog" || entry.item.blog_id) ? "博客" : "Message" }}
                </span>
              </span>
              <span class="shrink-0">{{ (entry.item.published_at || "").slice(0, 10) || String(entry.index + 1).padStart(2, "0") }}</span>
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
          <figcaption class="flex items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)] font-mono">
            <span class="inline-flex items-center gap-1.5 min-w-0">
              <span class="truncate text-[var(--skin-text)] font-sans font-medium">{{ p.member || "坂道" }}</span>
              <span
                class="px-1.5 py-0.5 rounded-full text-[10px] font-sans font-semibold shrink-0 leading-none"
                :class="(p.source === 'blog' || p.blog_id)
                  ? 'bg-pink-500/12 text-pink-600 dark:text-pink-300'
                  : 'bg-sky-500/12 text-sky-600 dark:text-sky-300'"
              >
                {{ (p.source === "blog" || p.blog_id) ? "博客" : "Message" }}
              </span>
            </span>
            <span class="shrink-0">{{ (p.published_at || "").slice(0, 10) || String(idx + 1).padStart(2, "0") }}</span>
          </figcaption>
        </figure>
      </div>

      <div v-else class="py-10 text-xs text-[var(--skin-muted)]">暂无匹配的画廊图片。</div>
    </template>

    <!-- LETTERS (unified .sk-filter-bar across desktop & mobile: member dropdown on left, sync button on right) -->
    <div v-else class="w-full space-y-4">
      <section
        class="sk-filter-bar text-xs border md:border-0 border-[var(--skin-border)] bg-[var(--skin-surface)] md:bg-transparent p-3 md:p-0 flex flex-wrap items-center justify-between gap-2.5"
        style="border-radius: var(--skin-radius-sm);"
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
          class="shrink-0 min-h-[40px] md:min-h-0 px-3 py-2 md:py-1.5 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface-2)] md:bg-transparent hover:opacity-80 disabled:opacity-50"
          style="border-radius: var(--skin-radius-sm);"
          title="从已配置的订阅账号拉取该成员最新粉丝信件"
          :disabled="store.lettersSyncing"
          @click="store.syncLetters()"
        >
          {{ store.lettersSyncing ? "同步中..." : "同步最新信件" }}
        </button>
      </section>
      <div v-if="store.letters.length" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
        <article
          v-for="l in store.letters"
          :key="l.id"
          class="sk-card border border-[var(--skin-border)] bg-[var(--skin-surface)] overflow-hidden flex flex-col transition hover:border-[var(--skin-accent)]"
          style="border-radius: var(--skin-radius);"
        >
          <div
            v-if="l.url || l.thumbnail_url || l.images?.[0]"
            class="relative w-full aspect-[3/4.15] bg-[var(--skin-surface-2)] overflow-hidden cursor-zoom-in group"
            @click="openLetterLightbox(l.id)"
          >
            <img
              :src="l.url || l.thumbnail_url || l.images?.[0]"
              alt=""
              loading="lazy"
              decoding="async"
              class="w-full h-full object-cover object-top transition duration-300 group-hover:scale-[1.02]"
            />
            <span class="pointer-events-none absolute right-2.5 bottom-2.5 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-black/65 text-white text-[11px] font-medium backdrop-blur-sm">
              <span class="w-1.5 h-1.5 rounded-full bg-sky-400" />
              <span>查看大图</span>
            </span>
          </div>
          <div class="p-3.5 flex flex-col gap-2.5 flex-1">
            <div class="flex items-center justify-between gap-2 text-xs text-[var(--skin-muted)]">
              <span class="font-mono text-[11px] truncate">
                {{ l.published_at ? `📅 ${String(l.published_at).replace(/-/g, "/")}` : "" }}
              </span>
              <div class="inline-flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  class="px-1.5 py-0.5 text-sm leading-none transition hover:scale-110"
                  :class="l.is_favorite ? 'text-amber-500' : 'text-[var(--skin-muted)] hover:text-amber-500'"
                  :title="l.is_favorite ? '取消收藏' : '收藏信件'"
                  @click="store.toggleLetterFavorite(l)"
                >
                  {{ l.is_favorite ? "★" : "☆" }}
                </button>
                <span
                  class="px-2 py-0.5 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[10px] text-[var(--skin-muted)]"
                >
                  #{{ l.id }}<template v-if="l.text"> · {{ String(l.text).replace(/\s+/g, "").length }}字</template>
                </span>
              </div>
            </div>
            <div
              v-if="l.text"
              class="h-44 overflow-y-auto p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs leading-relaxed whitespace-pre-line break-anywhere text-[var(--skin-text)]"
              style="border-radius: var(--skin-radius-sm);"
            >
              {{ l.text }}
            </div>
          </div>
        </article>
      </div>
      <div v-else class="py-10 text-center text-xs text-[var(--skin-muted)]">暂无归档信件。</div>
    </div>
  </div>
</template>
