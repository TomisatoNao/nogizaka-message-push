<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  ImageOff,
  Search,
} from "lucide-vue-next";
import {
  formatLocalTime,
  groupDotColor,
  groupLabel,
  normalizeGroupKey,
  useArchiveStore,
  type ArchiveMember,
} from "@/core/stores/archive";

const store = useArchiveStore();
const failedPhotos = reactive<Record<string, boolean>>({});
const failedThumbs = reactive<Record<string, boolean>>({});
const membersExpandedMobile = ref(false);
const memberGroupTab = ref<"all" | "nogizaka" | "sakurazaka" | "hinatazaka">("all");
const memberSearch = ref("");
const carouselEl = ref<HTMLElement | null>(null);
const activeCarouselIdx = ref(0);
const canScrollPrev = ref(false);
const canScrollNext = ref(true);
const isDesktop = ref(typeof window !== "undefined" ? window.innerWidth >= 768 : true);
const carouselPaused = ref(false);
let autoplayTimer: ReturnType<typeof setInterval> | null = null;

function onWindowResize() {
  isDesktop.value = window.innerWidth >= 768;
  updateCarouselNav();
}

function advanceCarouselAuto() {
  if (
    carouselPaused.value ||
    store.lightboxIndex >= 0 ||
    (typeof document !== "undefined" && document.hidden) ||
    latestPhotos.value.length <= 1
  ) {
    return;
  }
  const el = carouselEl.value;
  if (!el || el.scrollWidth <= el.clientWidth + 4) return;
  const atEnd = el.scrollLeft + el.clientWidth >= el.scrollWidth - 8;
  if (atEnd) {
    activeCarouselIdx.value = 0;
    el.scrollTo({ left: 0, behavior: "smooth" });
  } else {
    const nextIdx = Math.min(latestPhotos.value.length - 1, activeCarouselIdx.value + 1);
    scrollCarouselTo(nextIdx);
  }
}

function restartAutoplay() {
  if (autoplayTimer) {
    clearInterval(autoplayTimer);
    autoplayTimer = null;
  }
  if (
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  ) {
    return;
  }
  autoplayTimer = setInterval(advanceCarouselAuto, 4500);
}

onMounted(() => {
  window.addEventListener("resize", onWindowResize, { passive: true });
  setTimeout(updateCarouselNav, 80);
  restartAutoplay();
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", onWindowResize);
  if (autoplayTimer) {
    clearInterval(autoplayTimer);
    autoplayTimer = null;
  }
});

const carouselGroup = ref<"all" | "nogizaka" | "sakurazaka" | "hinatazaka">("all");
// Equal-height variable-width carousel (250px desktop, 300px mobile; zero layout shift via backend w/h)
const latestPhotos = computed(() => {
  const src = carouselGroup.value === "all"
    ? store.gallery
    : store.gallery.filter((p) => normalizeGroupKey(p.group) === carouselGroup.value);
  return src.slice(0, 14);
});

function setCarouselGroup(g: "all" | "nogizaka" | "sakurazaka" | "hinatazaka") {
  carouselGroup.value = g;
  activeCarouselIdx.value = 0;
  carouselEl.value?.scrollTo({ left: 0, behavior: "smooth" });
  setTimeout(updateCarouselNav, 80);
}

function carouselCardWidthStyle(p: { width?: number; height?: number }): string {
  const w = Number(p.width || 0);
  const h = Number(p.height || 0);
  const ratio = w > 0 && h > 0 ? w / h : 0.75;
  const targetHeight = isDesktop.value ? 250 : 300;
  const computedPx = Math.max(140, Math.round(targetHeight * ratio));
  return isDesktop.value ? `min(420px, ${computedPx}px)` : `min(86vw, ${computedPx}px)`;
}

function updateCarouselNav() {
  const el = carouselEl.value;
  if (!el) return;
  canScrollPrev.value = el.scrollLeft > 4;
  canScrollNext.value = el.scrollLeft + el.clientWidth < el.scrollWidth - 4;
}

function onCarouselScroll() {
  const el = carouselEl.value;
  if (!el || !latestPhotos.value.length) return;
  updateCarouselNav();
  const scrollLeft = el.scrollLeft;
  const children = Array.from(el.children) as HTMLElement[];
  let bestIdx = 0;
  let bestDist = Infinity;
  for (let i = 0; i < children.length; i += 1) {
    const dist = Math.abs(children[i].offsetLeft - el.offsetLeft - scrollLeft);
    if (dist < bestDist) {
      bestDist = dist;
      bestIdx = i;
    }
  }
  activeCarouselIdx.value = bestIdx;
}

function scrollCarouselTo(idx: number) {
  const el = carouselEl.value;
  if (!el) return;
  const target = el.children[idx] as HTMLElement | undefined;
  if (target) {
    activeCarouselIdx.value = idx;
    el.scrollTo({ left: target.offsetLeft - el.offsetLeft, behavior: "smooth" });
  }
}

function stepCarousel(direction: -1 | 1) {
  const el = carouselEl.value;
  if (!el) return;
  const delta = Math.max(260, Math.round(el.clientWidth * 0.75)) * direction;
  el.scrollBy({ left: delta, behavior: "smooth" });
  restartAutoplay();
}

const MEMBER_GROUP_TABS: Array<{ id: "all" | "nogizaka" | "sakurazaka" | "hinatazaka"; label: string }> = [
  { id: "all", label: "全部" },
  { id: "nogizaka", label: "乃木坂" },
  { id: "sakurazaka", label: "櫻坂" },
  { id: "hinatazaka", label: "日向坂" },
];

const filteredHomeMembers = computed(() => {
  const kw = memberSearch.value.trim().toLowerCase();
  return store.members.filter((m) => {
    if (memberGroupTab.value !== "all" && normalizeGroupKey(m.group) !== memberGroupTab.value) {
      return false;
    }
    if (kw) {
      const label = (m.display || m.name || "").toLowerCase();
      if (!label.includes(kw) && !m.name.toLowerCase().includes(kw)) return false;
    }
    return true;
  });
});

// Desktop grouped member directory: each group starts on its own section row
const groupedMemberSections = computed(() => {
  const kw = memberSearch.value.trim().toLowerCase();
  const buckets: Record<"nogizaka" | "sakurazaka" | "hinatazaka" | "other", ArchiveMember[]> = {
    nogizaka: [],
    sakurazaka: [],
    hinatazaka: [],
    other: [],
  };
  for (const m of store.members) {
    if (kw) {
      const label = (m.display || m.name || "").toLowerCase();
      if (!label.includes(kw) && !m.name.toLowerCase().includes(kw)) continue;
    }
    const gk = normalizeGroupKey(m.group);
    if (gk === "nogizaka" || gk === "sakurazaka" || gk === "hinatazaka") {
      buckets[gk].push(m);
    } else {
      buckets.other.push(m);
    }
  }
  return [
    { key: "nogizaka", label: "乃木坂46", items: buckets.nogizaka },
    { key: "sakurazaka", label: "櫻坂46", items: buckets.sakurazaka },
    { key: "hinatazaka", label: "日向坂46", items: buckets.hinatazaka },
    { key: "other", label: "其他", items: buckets.other },
  ].filter((sec) => sec.items.length > 0);
});

const CURRENT_YEAR = String(new Date().getFullYear());

function formatHomeTimestamp(raw?: string): string {
  const s = formatLocalTime(raw || "", false).trim();
  if (!s) return "";
  if (s.startsWith(`${CURRENT_YEAR}-`)) {
    return s.slice(5);
  }
  return s;
}

function formatStatNumber(n: number): string {
  return Number(n || 0).toLocaleString("en-US");
}

function messagePreviewText(m: { translated_text?: string; translation?: string; text?: string; type?: string; media_url?: string }): string {
  const raw = (m.translated_text || m.translation || m.text || "").replace(/\s+/g, " ").trim();
  if (raw) return raw;
  const t = (m.type || "").toLowerCase();
  if (t === "video") return "[视频消息]";
  if (t === "voice" || t === "audio") return "[语音消息]";
  if (t === "picture" || t === "image" || m.media_url) return "[图片消息]";
  return "(媒体消息)";
}

function isImageMediaUrl(url?: string, type?: string): boolean {
  if (!url) return false;
  const t = (type || "").toLowerCase();
  if (t === "video" || t === "voice" || t === "audio") return false;
  if (/\.(mp4|mov|webm|m4a|mp3|ogg|wav)(\?|$)/i.test(url)) return false;
  return true;
}

const summary = computed(() => {
  const s = store.home?.summary;
  const fallback = store.home?.stats;
  return {
    messages: s?.total_messages ?? fallback?.messages ?? store.messages.length,
    blogs: s?.total_blogs ?? fallback?.blogs ?? store.blogs.length,
    media: s?.total_media ?? fallback?.photos ?? store.gallery.length,
    members: s?.member_count ?? fallback?.members ?? store.members.length,
    todayMsgs: s?.today_stats?.messages ?? 0,
    todayBlogs: s?.today_stats?.blogs ?? 0,
    weekTotal: s?.week_stats?.this_week ?? 0,
    dateSpan: s?.first_date && s?.last_date ? `${s.first_date}–${s.last_date}` : "",
    lastUpdated: formatLocalTime(s?.last_updated || "", true),
  };
});

function photoCaption(caption?: string, member?: string): string {
  const c = (caption || "").trim();
  if (!c) return "";
  const m = (member || "").trim();
  if (m && c === m) return "";
  return c;
}

const GROUP_CHANNELS = computed(() => {
  const defs: Array<{ id: "nogizaka" | "sakurazaka" | "hinatazaka"; name: string }> = [
    { id: "nogizaka", name: "乃木坂46" },
    { id: "sakurazaka", name: "櫻坂46" },
    { id: "hinatazaka", name: "日向坂46" },
  ];
  const bgMap = new Map(
    (store.home?.blog_groups ?? []).map((g) => [normalizeGroupKey(g.key || g.name), g]),
  );
  return defs.map((d) => {
    const info = bgMap.get(d.id);
    const lp = info?.latest_post;
    const latestAuthor = lp?.author || "";
    const latestTitle = (lp?.title || "").trim();
    const latestDate = lp?.date ? formatHomeTimestamp(formatLocalTime(lp.date, true)) : "";
    return {
      id: d.id,
      name: d.name,
      total: Number(info?.total || 0),
      latestAuthor,
      latestTitle,
      latestDate,
    };
  });
});

async function openGroupChannel(groupId: "nogizaka" | "sakurazaka" | "hinatazaka") {
  store.groupFilter = groupId;
  store.blogAuthor = "";
  store.blogDate = "";
  await store.loadSection("blogs");
}

async function jumpToMember(name: string) {
  store.selectedMember = name;
  await store.loadSection("messages");
}

async function jumpToHomeMessage(msg: { member?: string }) {
  const raw = (msg.member || "").trim();
  if (raw) {
    const norm = raw.replace(/\s+/g, "");
    const hit = store.members.find(
      (m) => m.name === raw || m.display === raw || m.name.replace(/\s+/g, "") === norm || (m.display || "").replace(/\s+/g, "") === norm,
    );
    if (hit) store.selectedMember = hit.name;
  }
  await store.loadSection("messages");
}
</script>

<template>
  <div class="flex flex-col gap-6 md:gap-7">
    <!-- 0. Sakamichi Time Archive Signature Hero Card -->
    <section
      class="sk-card relative overflow-hidden border border-[var(--skin-border)] px-5 py-6 sm:px-8 sm:py-8 md:px-10 md:py-9 flex flex-col md:flex-row items-start md:items-center justify-between gap-6"
      style="border-radius: var(--skin-radius); background: var(--skin-hero-bg);"
    >
      <div class="space-y-3.5 max-w-xl z-10">
        <div class="inline-flex items-center gap-2 text-[11px] font-semibold tracking-[0.18em] uppercase text-[var(--skin-muted)]">
          <svg class="w-4 h-3.5 shrink-0" viewBox="0 0 36 28" fill="none" aria-hidden="true">
            <polygon points="8,3 14,3 8,25 2,25" fill="#7c4fb5" />
            <polygon points="17,3 23,3 17,25 11,25" fill="#e57ba5" />
            <polygon points="26,3 32,3 26,25 20,25" fill="#4aaee0" />
          </svg>
          <span>SAKAMICHI ARCHIVE</span>
        </div>
        <h2 class="text-2xl sm:text-3xl md:text-[34px] font-extrabold tracking-tight leading-tight">
          坂道<span style="color: var(--skin-accent);">时光</span>归档
        </h2>
        <p class="text-xs sm:text-sm text-[var(--skin-muted)] leading-relaxed">
          收藏乃木坂46、櫻坂46与日向坂46的成员消息、官方博客与写真。
        </p>
        <div class="flex flex-wrap items-center gap-3 pt-1">
          <button
            type="button"
            class="px-5 py-2.5 text-xs sm:text-sm font-semibold text-white transition hover:opacity-90 active:scale-[0.99]"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm); box-shadow: 0 8px 18px -8px color-mix(in srgb, var(--skin-accent) 75%, transparent);"
            @click="store.loadSection('gallery')"
          >
            浏览写真 →
          </button>
          <button
            type="button"
            class="px-3 py-2 text-xs sm:text-sm font-medium text-[var(--skin-text)]/80 hover:text-[var(--skin-accent)] transition"
            @click="store.loadSection('messages')"
          >
            进入归档频道 ›
          </button>
        </div>
      </div>

      <!-- Tri-Group Tilted Cards SVG Illustration (Desktop) -->
      <svg
        class="hidden md:block w-[320px] lg:w-[370px] h-auto shrink-0 select-none pointer-events-none drop-shadow-md"
        viewBox="0 0 460 200"
        fill="none"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id="v3NogiG" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#8b62b8" />
            <stop offset="100%" stop-color="#5d388a" />
          </linearGradient>
          <linearGradient id="v3SakuG" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#f3a8c4" />
            <stop offset="100%" stop-color="#d8709b" />
          </linearGradient>
          <linearGradient id="v3HinaG" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#76c5ee" />
            <stop offset="100%" stop-color="#3c9cd0" />
          </linearGradient>
        </defs>
        <g transform="translate(26 26) rotate(-7)">
          <rect x="0" y="0" width="126" height="156" rx="16" fill="#ffffff" />
          <rect x="9" y="9" width="108" height="104" rx="10" fill="url(#v3NogiG)" />
          <text x="58" y="88" fill="#ffffff" font-size="38" font-weight="800" font-family="system-ui, sans-serif">46</text>
          <text x="16" y="102" fill="#e9daf8" font-size="11" font-weight="600">乃木坂</text>
          <rect x="14" y="128" width="44" height="8" rx="3" fill="#cfc7dd" />
        </g>
        <g transform="translate(166 16) rotate(2)">
          <rect x="0" y="0" width="126" height="156" rx="16" fill="#ffffff" />
          <rect x="9" y="9" width="108" height="104" rx="10" fill="url(#v3SakuG)" />
          <text x="58" y="88" fill="#ffffff" font-size="38" font-weight="800" font-family="system-ui, sans-serif">46</text>
          <text x="16" y="102" fill="#fff0f6" font-size="11" font-weight="600">櫻坂</text>
          <rect x="14" y="128" width="44" height="8" rx="3" fill="#e6cdd7" />
        </g>
        <g transform="translate(306 24) rotate(7)">
          <rect x="0" y="0" width="126" height="156" rx="16" fill="#ffffff" />
          <rect x="9" y="9" width="108" height="104" rx="10" fill="url(#v3HinaG)" />
          <text x="58" y="88" fill="#ffffff" font-size="38" font-weight="800" font-family="system-ui, sans-serif">46</text>
          <text x="16" y="102" fill="#e6f6ff" font-size="11" font-weight="600">日向坂</text>
          <rect x="14" y="128" width="44" height="8" rx="3" fill="#c6dceb" />
        </g>
      </svg>
    </section>

    <!-- 1. Unified 4-Column Stats Card with Live Monitor Status Bar -->
    <div
      class="sk-card sk-stats-strip order-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] overflow-hidden"
      style="border-radius: var(--skin-radius);"
    >
      <div class="grid grid-cols-2 md:grid-cols-4 divide-y md:divide-y-0 md:divide-x divide-[var(--skin-border)]">
        <button
          type="button"
          class="text-left px-4 py-4 hover:bg-[var(--skin-surface-2)]/65 transition border-r md:border-r-0 border-[var(--skin-border)]"
          @click="store.loadSection('messages')"
        >
          <div class="flex items-center gap-1.5 text-[11px] font-medium text-[var(--skin-muted)]">
            <span class="w-2 h-2 rounded-full bg-[#7c4fb5]" />
            <span>Message 消息</span>
          </div>
          <div class="flex items-baseline gap-1.5 mt-1.5">
            <span class="text-xl md:text-2xl font-bold tabular-nums tracking-tight">{{ formatStatNumber(summary.messages) }}</span>
            <span class="text-[11px] text-[var(--skin-muted)]">条</span>
          </div>
          <div class="text-[11px] text-[var(--skin-muted)] mt-1 tabular-nums">
            {{ summary.members }} 位归档成员 · 今日 +{{ summary.todayMsgs }}
          </div>
        </button>

        <button
          type="button"
          class="text-left px-4 py-4 hover:bg-[var(--skin-surface-2)]/65 transition"
          @click="store.loadSection('blogs')"
        >
          <div class="flex items-center gap-1.5 text-[11px] font-medium text-[var(--skin-muted)]">
            <span class="w-2 h-2 rounded-full bg-[#e57ba5]" />
            <span>官方博客</span>
          </div>
          <div class="flex items-baseline gap-1.5 mt-1.5">
            <span class="text-xl md:text-2xl font-bold tabular-nums tracking-tight">{{ formatStatNumber(summary.blogs) }}</span>
            <span class="text-[11px] text-[var(--skin-muted)]">篇</span>
          </div>
          <div class="text-[11px] text-[var(--skin-muted)] mt-1 tabular-nums">
            3 个团体 · 今日 +{{ summary.todayBlogs }}
          </div>
        </button>

        <button
          type="button"
          class="text-left px-4 py-4 hover:bg-[var(--skin-surface-2)]/65 transition border-r md:border-r-0 border-[var(--skin-border)]"
          @click="store.loadSection('gallery')"
        >
          <div class="flex items-center gap-1.5 text-[11px] font-medium text-[var(--skin-muted)]">
            <span class="w-2 h-2 rounded-full bg-[#4aaee0]" />
            <span>全站媒体写真</span>
          </div>
          <div class="flex items-baseline gap-1.5 mt-1.5">
            <span class="text-xl md:text-2xl font-bold tabular-nums tracking-tight">{{ formatStatNumber(summary.media) }}</span>
            <span class="text-[11px] text-[var(--skin-muted)]">项</span>
          </div>
          <div class="text-[11px] text-[var(--skin-muted)] mt-1">
            消息媒体与官方博客高清写真
          </div>
        </button>

        <div class="px-4 py-4 min-w-0">
          <div class="flex items-center gap-1.5 text-[11px] font-medium text-[var(--skin-muted)]">
            <span class="w-2 h-2 rounded-full bg-amber-400" />
            <span>{{ summary.dateSpan ? "归档年谱" : "归档成员" }}</span>
          </div>
          <div class="text-sm md:text-base font-bold font-mono tabular-nums mt-2 tracking-tight truncate" :title="summary.dateSpan || ''">
            {{ summary.dateSpan || `${summary.members} 位` }}
          </div>
          <div v-if="summary.lastUpdated" class="text-[11px] text-[var(--skin-muted)] mt-1 tabular-nums truncate">
            最近更新 {{ formatHomeTimestamp(summary.lastUpdated) }}
          </div>
        </div>
      </div>

      <div class="px-4 py-2 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)]/40 text-[11px] text-[var(--skin-muted)] flex items-center gap-2">
        <span class="w-2 h-2 rounded-full bg-emerald-500 animate-pulse shrink-0" />
        <span class="truncate">实时监控中 · 历史消息与官方博客已同步</span>
      </div>
    </div>

    <!-- 2. Latest Photos Strip: Equal-Height Variable-Width Horizontal Gallery with 3-Group Pills -->
    <section v-if="store.gallery.length" class="order-2 space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div class="flex items-center gap-2">
          <svg class="w-4 h-3.5 shrink-0" viewBox="0 0 36 28" fill="none" aria-hidden="true">
            <polygon points="8,3 14,3 8,25 2,25" fill="#7c4fb5" />
            <polygon points="17,3 23,3 17,25 11,25" fill="#e57ba5" />
            <polygon points="26,3 32,3 26,25 20,25" fill="#4aaee0" />
          </svg>
          <h3 class="text-sm sm:text-base font-bold tracking-tight">综合写真画廊</h3>
          <span class="hidden sm:inline text-[10px] font-mono tracking-widest uppercase text-[var(--skin-muted)]">PHOTO GALLERY</span>
        </div>
        <div class="flex items-center gap-1.5 flex-wrap">
          <button
            v-for="tab in MEMBER_GROUP_TABS"
            :key="'cg-' + tab.id"
            type="button"
            class="px-2.5 py-1 text-[11px] font-medium rounded-full transition"
            :class="carouselGroup === tab.id ? 'bg-[var(--skin-accent)] text-white shadow-sm' : 'bg-[var(--skin-surface)] border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            @click="setCarouselGroup(tab.id)"
          >
            {{ tab.label }}
          </button>
          <button type="button" class="ml-1 text-[var(--skin-muted)] hover:text-[var(--skin-accent)] font-medium transition" @click="store.loadSection('gallery')">
            查看相册 ↗
          </button>
        </div>
      </div>

      <div
        class="sk-carousel relative group/carousel"
        @mouseenter="carouselPaused = true"
        @mouseleave="carouselPaused = false"
        @touchstart.passive="carouselPaused = true"
        @touchend.passive="carouselPaused = false"
      >
        <div
          ref="carouselEl"
          class="flex items-stretch gap-3.5 overflow-x-auto snap-x snap-mandatory no-scrollbar pb-2"
          style="-webkit-overflow-scrolling: touch;"
          @scroll.passive="onCarouselScroll"
        >
          <button
            v-for="(p, idx) in latestPhotos"
            :key="p.url + idx"
            type="button"
            class="sk-card sk-carousel-item shrink-0 snap-start group flex flex-col overflow-hidden border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)]/50 transition-all duration-200 hover:-translate-y-0.5 cursor-zoom-in text-left"
            :style="{ borderRadius: 'var(--skin-radius)', width: carouselCardWidthStyle(p) }"
            @click="store.openLightbox(latestPhotos, idx)"
          >
            <div class="relative w-full h-[240px] md:h-[235px] overflow-hidden bg-[var(--skin-surface-2)]">
              <div
                v-if="failedPhotos[p.url + idx]"
                class="w-full h-full flex flex-col items-center justify-center gap-1 text-[10px] text-[var(--skin-muted)]"
              >
                <ImageOff class="w-4 h-4 opacity-65" />
                <span>暂无图片</span>
              </div>
              <img
                v-else
                :src="p.thumb || p.url"
                alt=""
                loading="lazy"
                decoding="async"
                class="w-full h-full object-cover object-top transition duration-300 group-hover:scale-105"
                @error="failedPhotos[p.url + idx] = true"
              />
              <span
                v-if="p.group"
                class="absolute top-2.5 left-2.5 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-white/92 text-[#1c1926] shadow-sm backdrop-blur-sm"
              >
                <span class="w-1.5 h-1.5 rounded-full shrink-0" :style="{ background: groupDotColor(p.group) }" />
                <span>{{ groupLabel(p.group) }}</span>
              </span>
              <span
                class="absolute bottom-2.5 right-2.5 w-7 h-7 rounded-full bg-black/45 text-white/90 backdrop-blur-sm inline-flex items-center justify-center text-[11px] opacity-80 group-hover:opacity-100 transition"
                aria-hidden="true"
              >
                ⤢
              </span>
            </div>
            <div class="px-3.5 py-2.5 bg-[var(--skin-surface)] space-y-0.5 min-w-0">
              <div class="flex items-center justify-between gap-2">
                <span class="text-xs font-bold truncate text-[var(--skin-text)]">{{ p.member || "坂道成员" }}</span>
                <span class="text-[10px] text-[var(--skin-muted)] shrink-0">
                  {{ p.source === "blog" ? "博客写真" : "消息写真" }}
                </span>
              </div>
              <div class="text-[11px] text-[var(--skin-muted)] truncate">
                {{ photoCaption(p.caption, p.member) || formatHomeTimestamp(p.published_at) || "高清原图" }}
              </div>
            </div>
          </button>
        </div>

        <!-- Desktop Hover Scroll Arrows -->
        <button
          v-if="canScrollPrev"
          type="button"
          class="hidden md:flex items-center justify-center absolute left-2 top-1/2 -translate-y-1/2 z-10 w-8 h-8 border border-[var(--skin-border)] bg-[var(--skin-surface)]/90 text-[var(--skin-text)] shadow-md opacity-0 group-hover/carousel:opacity-100 transition hover:border-[var(--skin-accent)]"
          style="border-radius: var(--skin-radius-sm);"
          aria-label="向左浏览写真"
          @click="stepCarousel(-1)"
        >
          <ChevronLeft class="w-4 h-4" />
        </button>
        <button
          v-if="canScrollNext"
          type="button"
          class="hidden md:flex items-center justify-center absolute right-2 top-1/2 -translate-y-1/2 z-10 w-8 h-8 border border-[var(--skin-border)] bg-[var(--skin-surface)]/90 text-[var(--skin-text)] shadow-md opacity-0 group-hover/carousel:opacity-100 transition hover:border-[var(--skin-accent)]"
          style="border-radius: var(--skin-radius-sm);"
          aria-label="向右浏览写真"
          @click="stepCarousel(1)"
        >
          <ChevronRight class="w-4 h-4" />
        </button>
      </div>

      <!-- Minimal scroll-synced indicator dots (both desktop & mobile) -->
      <div v-if="latestPhotos.length > 1" class="flex items-center justify-center gap-1.5 pt-1">
        <button
          v-for="(_, dotIdx) in latestPhotos"
          :key="dotIdx"
          type="button"
          class="h-1.5 rounded-full transition-all duration-200 hover:opacity-80"
          :class="activeCarouselIdx === dotIdx ? 'w-5 bg-[var(--skin-accent)]' : 'w-1.5 bg-[var(--skin-border)]'"
          :aria-label="`第 ${dotIdx + 1} 张写真`"
          @click="scrollCarouselTo(dotIdx); restartAutoplay()"
        />
      </div>
    </section>

    <!-- 3. Latest Activity Feed (Desktop: order-3 above fold; Mobile: order-5) -->
    <div class="order-5 md:order-3 grid grid-cols-1 lg:grid-cols-2 gap-4 md:gap-5">
      <section class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-2.5" style="border-radius: var(--skin-radius);">
        <div class="flex items-center justify-between text-xs pb-1 border-b border-[var(--skin-border)]/70">
          <h3 class="font-semibold">最新消息动态</h3>
          <button type="button" class="text-[var(--skin-text)]/70 hover:text-[var(--skin-text)]" @click="store.loadSection('messages')">
            更多 →
          </button>
        </div>
        <div class="divide-y divide-[var(--skin-border)]/70">
          <button
            v-for="m in store.messages.slice(0, 5)"
            :key="m.id"
            type="button"
            class="w-full text-left py-2.5 flex items-start justify-between gap-3 text-xs hover:opacity-80 transition cursor-pointer"
            @click="jumpToHomeMessage(m)"
          >
            <div class="min-w-0 flex-1 space-y-1">
              <div class="flex items-center justify-between gap-2">
                <span class="font-semibold truncate">
                  {{ m.member }}
                  <span class="font-normal text-[var(--skin-text)]/60 ml-1">{{ groupLabel(m.group) }}</span>
                </span>
                <span class="font-mono tabular-nums text-[11px] text-[var(--skin-text)]/65 shrink-0">
                  {{ formatHomeTimestamp(m.published_at) }}
                </span>
              </div>
              <p class="text-[var(--skin-text)]/70 line-clamp-2 break-anywhere">{{ messagePreviewText(m) }}</p>
            </div>
            <div
              v-if="isImageMediaUrl(m.media_url, m.type)"
              class="w-11 h-11 shrink-0 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] overflow-hidden flex items-center justify-center"
              style="border-radius: var(--skin-radius-sm);"
            >
              <ImageOff v-if="failedThumbs[String(m.id)]" class="w-4 h-4 text-[var(--skin-muted)] opacity-65" />
              <img
                v-else
                :src="m.media_url"
                alt=""
                loading="lazy"
                decoding="async"
                class="w-full h-full object-cover"
                @error="failedThumbs[String(m.id)] = true"
              />
            </div>
          </button>
          <div v-if="!store.messages.length" class="py-6 text-center text-xs text-[var(--skin-muted)]">暂无最近消息</div>
        </div>
      </section>

      <section class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-2.5" style="border-radius: var(--skin-radius);">
        <div class="flex items-center justify-between text-xs pb-1 border-b border-[var(--skin-border)]/70">
          <h3 class="font-semibold">最新公式博客</h3>
          <button type="button" class="text-[var(--skin-text)]/70 hover:text-[var(--skin-text)]" @click="store.loadSection('blogs')">
            更多 →
          </button>
        </div>
        <div class="divide-y divide-[var(--skin-border)]/70">
          <button
            v-for="b in store.blogs.slice(0, 5)"
            :key="b.id"
            type="button"
            class="w-full text-left py-2.5 flex items-baseline justify-between gap-3 text-xs hover:opacity-80 transition"
            @click="store.openBlogDetail(b)"
          >
            <div class="min-w-0">
              <div class="font-semibold truncate">{{ b.title }}</div>
              <div class="text-[11px] text-[var(--skin-text)]/65 mt-0.5 truncate">{{ groupLabel(b.group || b.group_key) }} · {{ b.author || b.member }}</div>
            </div>
            <span class="font-mono tabular-nums text-[11px] text-[var(--skin-text)]/65 shrink-0">
              {{ formatHomeTimestamp(b.published_at || b.date) }}
            </span>
          </button>
          <div v-if="!store.blogs.length" class="py-6 text-center text-xs text-[var(--skin-muted)]">暂无最近博客</div>
        </div>
      </section>
    </div>

    <!-- 4. Three-Group Official Channels (Signature Tri-Group Gradient Cards) -->
    <section class="order-3 md:order-4 space-y-3">
      <div class="flex items-center gap-2 text-xs">
        <svg class="w-4 h-3.5 shrink-0" viewBox="0 0 36 28" fill="none" aria-hidden="true">
          <polygon points="8,3 14,3 8,25 2,25" fill="#7c4fb5" />
          <polygon points="17,3 23,3 17,25 11,25" fill="#e57ba5" />
          <polygon points="26,3 32,3 26,25 20,25" fill="#4aaee0" />
        </svg>
        <h3 class="text-sm sm:text-base font-bold tracking-tight">三坂官方频道</h3>
        <span class="hidden sm:inline text-[10px] font-mono tracking-widest uppercase text-[var(--skin-muted)]">CHANNELS</span>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
        <button
          v-for="ch in GROUP_CHANNELS"
          :key="ch.id"
          type="button"
          class="sk-card relative overflow-hidden text-left p-4 sm:p-5 text-white transition-all duration-200 hover:-translate-y-0.5 flex flex-col justify-between gap-3 min-h-[112px]"
          :style="{
            borderRadius: 'var(--skin-radius)',
            background: ch.id === 'nogizaka'
              ? 'linear-gradient(135deg, #7e53b8 0%, #533180 100%)'
              : ch.id === 'sakurazaka'
                ? 'linear-gradient(135deg, #ea84ad 0%, #c64f82 100%)'
                : 'linear-gradient(135deg, #56b6e8 0%, #2780b5 100%)',
          }"
          @click="openGroupChannel(ch.id)"
        >
          <span
            class="pointer-events-none select-none absolute -right-2 -bottom-4 text-6xl font-black italic text-white/15 tracking-tighter"
            aria-hidden="true"
          >
            46
          </span>
          <div class="flex items-center justify-between gap-2 z-10">
            <span class="text-base font-bold tracking-tight">{{ ch.name }}</span>
            <span
              v-if="ch.total"
              class="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-white/20 backdrop-blur-sm tabular-nums shrink-0"
            >
              {{ formatStatNumber(ch.total) }} 篇博客
            </span>
          </div>
          <div v-if="ch.latestAuthor || ch.latestTitle" class="space-y-0.5 text-xs text-white/90 z-10 min-w-0">
            <div class="flex items-center justify-between gap-2 text-[11px] text-white/80">
              <span class="truncate font-medium">最新 · {{ ch.latestAuthor }}</span>
              <span v-if="ch.latestDate" class="font-mono tabular-nums text-[10px] shrink-0">{{ ch.latestDate }}</span>
            </div>
            <div v-if="ch.latestTitle" class="text-xs font-medium truncate">{{ ch.latestTitle }}</div>
          </div>
          <div v-else class="text-xs text-white/80 z-10">进入 {{ ch.name }} 官方博客归档 →</div>
        </button>
      </div>
    </section>

    <!-- 5. Member Directory (Editorial grouped index without uniform boxes + search + clear metric label) -->
    <section v-if="store.members.length" class="order-4 md:order-5 space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div class="flex items-baseline gap-2">
          <h3 class="font-semibold">成员归档直达（{{ store.members.length }}）</h3>
          <span class="text-[11px] text-[var(--skin-text)]/60">右侧数字为归档消息条数</span>
        </div>
        <div class="flex items-center gap-3 w-full sm:w-auto">
          <div class="relative flex-1 sm:flex-none sm:w-48">
            <Search class="w-3.5 h-3.5 text-[var(--skin-muted)] pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              v-model="memberSearch"
              type="search"
              placeholder="搜索成员..."
              class="w-full min-h-[38px] md:min-h-0 pl-8 pr-2.5 py-1 border-b border-[var(--skin-border)] bg-transparent text-xs focus:outline-none focus:border-[var(--skin-accent)]"
            />
          </div>
          <button
            type="button"
            class="shrink-0 text-[var(--skin-text)]/70 hover:text-[var(--skin-text)]"
            @click="store.selectedMember = ''; store.loadSection('messages')"
          >
            全部消息 →
          </button>
        </div>
      </div>

      <!-- Mobile: Group Tabs + Collapsible 2-col Index (clean bottom rules, no heavy boxes) -->
      <div class="md:hidden space-y-2.5">
        <div class="flex items-center gap-1.5 overflow-x-auto no-scrollbar text-[11px]">
          <button
            v-for="gt in MEMBER_GROUP_TABS"
            :key="gt.id"
            type="button"
            class="shrink-0 min-h-[34px] px-2.5 py-1 border transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="memberGroupTab === gt.id ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
            @click="memberGroupTab = gt.id; membersExpandedMobile = false"
          >
            {{ gt.label }}
          </button>
        </div>
        <div class="grid grid-cols-2 gap-x-4 border-t border-[var(--skin-border)]">
          <button
            v-for="(m, idx) in filteredHomeMembers"
            :key="m.name"
            type="button"
            class="text-left py-2.5 px-1 min-h-[40px] border-b border-[var(--skin-border)]/65 hover:bg-[var(--skin-surface-2)]/70 transition items-center justify-between gap-2 text-xs"
            :class="!membersExpandedMobile && !memberSearch.trim() && idx >= 8 ? 'hidden' : 'flex'"
            @click="jumpToMember(m.name)"
          >
            <span class="flex items-center gap-1.5 min-w-0">
              <span class="w-1.5 h-1.5 rounded-full shrink-0" :style="{ background: groupDotColor(m.group) }"></span>
              <span class="font-medium truncate">{{ m.display || m.name }}</span>
            </span>
            <span v-if="m.count" class="font-mono tabular-nums text-[11px] text-[var(--skin-text)]/65 shrink-0">{{ m.count }}</span>
          </button>
        </div>
        <button
          v-if="!memberSearch.trim() && filteredHomeMembers.length > 8"
          type="button"
          class="w-full min-h-[42px] py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-xs text-[var(--skin-text)]/75 hover:text-[var(--skin-text)] flex items-center justify-center gap-1.5 transition"
          style="border-radius: var(--skin-radius-sm);"
          @click="membersExpandedMobile = !membersExpandedMobile"
        >
          <span>{{ membersExpandedMobile ? "收起成员列表" : `展开全部 ${filteredHomeMembers.length} 位成员` }}</span>
          <ChevronUp v-if="membersExpandedMobile" class="w-3.5 h-3.5" />
          <ChevronDown v-else class="w-3.5 h-3.5" />
        </button>
      </div>

      <!-- Desktop: Grouped Directory Index (each group starts on its own row, clean hairline dividers) -->
      <div class="hidden md:block space-y-5">
        <div v-for="sec in groupedMemberSections" :key="sec.key" class="space-y-1.5">
          <div class="flex items-center gap-2 pb-1.5 border-b border-[var(--skin-border)] text-xs">
            <span class="w-2 h-2 rounded-full shrink-0" :style="{ background: groupDotColor(sec.key) }"></span>
            <span class="font-semibold">{{ sec.label }}</span>
            <span class="font-mono tabular-nums text-[11px] text-[var(--skin-text)]/60">{{ sec.items.length }} 人</span>
          </div>
          <div class="grid grid-cols-3 lg:grid-cols-5 xl:grid-cols-6 gap-x-5">
            <button
              v-for="m in sec.items"
              :key="m.name"
              type="button"
              class="text-left py-2 px-1.5 border-b border-[var(--skin-border)]/50 hover:bg-[var(--skin-surface-2)]/80 hover:text-[var(--skin-accent)] transition flex items-center justify-between gap-2 text-xs"
              @click="jumpToMember(m.name)"
            >
              <span class="font-medium truncate">{{ m.display || m.name }}</span>
              <span v-if="m.count" class="font-mono tabular-nums text-[11px] text-[var(--skin-text)]/70 shrink-0 text-right">
                {{ formatStatNumber(m.count) }}
              </span>
            </button>
          </div>
        </div>
        <div v-if="!groupedMemberSections.length" class="py-4 text-center text-xs text-[var(--skin-muted)]">
          未找到匹配的归档成员
        </div>
      </div>
    </section>
  </div>
</template>
