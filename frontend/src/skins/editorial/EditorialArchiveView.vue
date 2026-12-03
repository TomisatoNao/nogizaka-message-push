<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Search, SlidersHorizontal } from "lucide-vue-next";
import MemberPickerBar from "@/components/shared/MemberPickerBar.vue";
import ArchiveMonthCalendar from "@/components/shared/ArchiveMonthCalendar.vue";
import ArchiveHomePortal from "@/components/shared/ArchiveHomePortal.vue";
import MessageMediaBlock from "@/components/shared/MessageMediaBlock.vue";
import MessageActionsBar from "@/components/shared/MessageActionsBar.vue";
import BlogFilterBar from "@/components/shared/BlogFilterBar.vue";
import GalleryFilterBar from "@/components/shared/GalleryFilterBar.vue";
import GallerySkeleton from "@/components/shared/GallerySkeleton.vue";
import MobileFilterBottomSheet from "@/components/shared/MobileFilterBottomSheet.vue";
import UnifiedMemberSelector, { type UnifiedMemberItem } from "@/components/shared/UnifiedMemberSelector.vue";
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

const unifiedMessageMembers = computed<UnifiedMemberItem[]>(() =>
  store.members.map((m) => ({
    value: m.name,
    label: (m.display || m.name).replace(/_/g, " "),
    group: m.group,
    count: m.count ?? 0,
    countUnit: " 条",
  })),
);

const unifiedLetterMembers = computed<UnifiedMemberItem[]>(() => {
  const withLetters = store.members.filter((m) => (m.letters_total ?? 0) > 0);
  const src = withLetters.length ? withLetters : store.members;
  return src.map((m) => ({
    value: m.name,
    label: (m.display || m.name).replace(/_/g, " "),
    group: m.group,
    count: m.letters_total ?? 0,
    countUnit: " 封",
  }));
});

async function onUnifiedMemberPicked(name: string) {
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
const mobileFiltersOpen = ref(false);

// Auto-collapse mobile message filter drawer after user picks a filter option
watch(
  () => [
    store.selectedMember,
    store.selectedMonth,
    store.selectedDate,
    store.messageType,
    store.messageOrder,
    store.starredOnly,
    store.showAutoTags,
  ],
  () => {
    if (mobileFiltersOpen.value) {
      mobileFiltersOpen.value = false;
    }
  },
);

// Dot indicator: ONLY true when non-default data filter is active
// (type !== '', month !== latest month, specific date, starredOnly, or autoTags toggled);
// member and sort order do NOT count.
const hasActiveMessageFilter = computed(() => {
  if (store.messageType !== "") return true;
  if (store.selectedDate) return true;
  if (store.starredOnly) return true;
  if (!store.showAutoTags) return true;
  if (store.selectedMonth && store.months.length) {
    const latestYm = `${store.months[0].year}-${String(store.months[0].month).padStart(2, "0")}`;
    if (store.selectedMonth !== latestYm) return true;
  }
  return false;
});

async function resetMessageFilters() {
  store.selectedDate = "";
  store.messageType = "";
  store.starredOnly = false;
  store.messageOrder = "desc";
  store.showAutoTags = true;
  if (store.months.length) {
    const latestYm = `${store.months[0].year}-${String(store.months[0].month).padStart(2, "0")}`;
    store.selectedMonth = latestYm;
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
  <div class="space-y-5 md:space-y-7 min-w-0">
    <!-- Editorial Section Bar: sticks as compact 1-line (tabs + search icon) on mobile scroll -->
    <div
      class="sticky top-0 z-30 -mx-4 px-4 sm:-mx-8 sm:px-8 border-b border-[var(--skin-border)] bg-[var(--skin-bg)]/95 backdrop-blur-sm transition-all text-xs"
      :class="compactSticky ? 'py-1.5 shadow-sm' : 'py-2.5 md:py-3'"
    >
      <div class="flex items-center justify-between gap-2">
        <div class="flex flex-1 flex-nowrap items-center gap-3.5 md:gap-5 tracking-wider md:tracking-widest overflow-x-auto no-scrollbar min-w-0">
          <button
            v-for="t in tabs"
            :key="t.id"
            type="button"
            class="shrink-0 whitespace-nowrap inline-flex items-center min-h-[40px] md:min-h-0 pb-1 transition"
            :class="store.section === t.id ? 'border-b-2 border-[var(--skin-text)] font-medium text-[var(--skin-text)]' : 'text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            @click="store.loadSection(t.id)"
          >
            {{ t.label }}
          </button>
        </div>
        <!-- Desktop inline member picker & unified search input -->
        <div v-if="store.section !== 'home'" class="hidden md:flex items-center gap-3 shrink-0">
          <MemberPickerBar v-if="store.section === 'messages' || store.section === 'letters'" />
          <div v-if="store.section === 'messages' || store.section === 'blogs'" class="relative">
            <Search class="w-3.5 h-3.5 text-[var(--skin-muted)] pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              v-model="store.searchQuery"
              type="search"
              :placeholder="store.section === 'blogs' ? '检索博客标题或正文...' : '检索当前成员消息...'"
              class="w-60 pl-8 pr-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs focus:outline-none focus:border-[var(--skin-text)]"
              style="border-radius: var(--skin-radius-sm);"
              @keyup.enter="store.loadSection(store.section)"
            />
          </div>
        </div>
      </div>
    </div>

    <!-- Mobile Full-Width Search + Collapsible Filter Bar for Messages / Blogs / Letters -->
    <div v-if="store.section === 'messages'" class="space-y-2.5">
      <div class="flex md:hidden items-center gap-2">
        <div class="relative flex-1 min-w-0">
          <Search class="w-4 h-4 text-[var(--skin-muted)] pointer-events-none absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            v-model="store.searchQuery"
            type="search"
            placeholder="检索当前成员消息..."
            class="w-full min-h-[40px] pl-9 pr-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs focus:outline-none focus:border-[var(--skin-text)]"
            style="border-radius: var(--skin-radius-sm);"
            @keyup.enter="store.loadSection('messages')"
          />
        </div>
        <button
          type="button"
          class="shrink-0 relative inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3 py-2 border text-xs transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="hasActiveMessageFilter ? 'border-[var(--skin-accent)] text-[var(--skin-accent)] bg-[var(--skin-surface-2)] font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]'"
          @click="mobileFiltersOpen = true"
        >
          <SlidersHorizontal class="w-3.5 h-3.5 shrink-0" />
          <span>筛选</span>
          <span
            v-if="hasActiveMessageFilter"
            class="w-1.5 h-1.5 rounded-full shrink-0"
            style="background: var(--skin-accent);"
            aria-hidden="true"
          />
        </button>
      </div>

      <!-- Desktop inline filters -->
      <div class="hidden md:block">
        <ArchiveMonthCalendar />
      </div>

      <!-- Unified Mobile Bottom-Sheet Filter Drawer (inline member selector prevents left overflow) -->
      <MobileFilterBottomSheet
        :open="mobileFiltersOpen"
        title="消息筛选"
        @close="mobileFiltersOpen = false"
        @reset="resetMessageFilters"
      >
        <div class="space-y-2">
          <div class="text-[11px] font-medium text-[var(--skin-muted)] tracking-wider">成员切换</div>
          <UnifiedMemberSelector
            :model-value="store.selectedMember"
            :options="unifiedMessageMembers"
            mode="inline"
            :allow-all="false"
            all-label="选择成员"
            placeholder="搜索成员姓名..."
            count-unit=" 条"
            @change="onUnifiedMemberPicked"
          />
        </div>
        <ArchiveMonthCalendar drawer-mode />
      </MobileFilterBottomSheet>
    </div>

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

          <p v-if="msg.text" class="text-[15px] leading-8 whitespace-pre-line" style="font-family: var(--skin-serif);">
            {{ msg.text }}
          </p>
          <p v-if="msg.translated_text || msg.translation" class="text-sm leading-7 text-[var(--skin-muted)] whitespace-pre-line pl-3 border-l-2 border-[var(--skin-border)]">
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

    <!-- LETTERS (single-row merged toolbar on mobile: clickable member+count on left, sync button on right) -->
    <div v-else class="w-full space-y-4">
      <div class="flex items-center justify-between gap-2">
        <div class="md:hidden flex-1 min-w-0">
          <UnifiedMemberSelector
            :model-value="store.selectedMember"
            :options="unifiedLetterMembers"
            mode="sheet"
            :allow-all="false"
            sheet-title="选择信件成员"
            placeholder="搜索成员姓名..."
            count-unit=" 封"
            :trigger-label-override="`${currentMemberDisplay || '选择成员'}（${store.letters.length} 封信件）`"
            @change="onUnifiedMemberPicked"
          />
        </div>
        <span class="hidden md:inline text-xs text-[var(--skin-muted)] font-mono">
          当前成员：{{ currentMemberDisplay || "未选择" }}（{{ store.letters.length }} 封信件）
        </span>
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
      </div>
      <div class="divide-y divide-[var(--skin-border)] border-t border-[var(--skin-border)]">
        <div v-for="l in store.letters" :key="l.id" class="py-5 flex flex-col sm:flex-row sm:items-start justify-between gap-4">
          <div class="space-y-2 min-w-0 flex-1">
            <div class="flex items-center gap-2 text-xs text-[var(--skin-muted)] font-mono">
              <span class="font-semibold text-[var(--skin-text)]">{{ (l.member || currentMemberDisplay || "粉丝信件").replace(/_/g, " ") }}</span>
              <span v-if="l.published_at">{{ l.published_at }}</span>
            </div>
            <p v-if="l.text" class="text-sm leading-relaxed whitespace-pre-line">{{ l.text }}</p>
            <img
              v-if="l.url || l.thumbnail_url"
              :src="l.url || l.thumbnail_url"
              alt=""
              loading="lazy"
              decoding="async"
              class="mt-2 w-full sm:w-auto sm:max-w-full max-h-[75vh] sm:max-h-72 object-contain border border-[var(--skin-border)] bg-[var(--skin-surface-2)] cursor-zoom-in"
              @click="store.openLightbox((l.images?.length ? l.images : [l.url || l.thumbnail_url!]).map(u => ({ url: u, member: l.member, published_at: l.published_at })), 0)"
            />
          </div>
          <div class="flex items-center gap-2 text-xs shrink-0">
            <button
              type="button"
              class="inline-flex items-center justify-center min-h-[40px] px-2.5 py-2 hover:opacity-80"
              @click="store.toggleLetterFavorite(l)"
            >
              {{ l.is_favorite ? "★ 已收藏" : "☆ 收藏" }}
            </button>
            <button
              v-if="l.url || l.images?.[0]"
              type="button"
              class="inline-flex items-center justify-center min-h-[40px] px-2.5 py-2 underline"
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
