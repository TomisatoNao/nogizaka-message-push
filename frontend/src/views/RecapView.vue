<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import NumberFlow from "@number-flow/vue";
import { Calendar, ChevronLeft, ChevronRight, Moon, RefreshCw, Search, Sun, X } from "lucide-vue-next";
import { ApiError } from "@/core/api/client";
import { useSlidingIndicator } from "@/core/composables/useSlidingIndicator";
import AuthUserMenu from "@/components/shared/AuthUserMenu.vue";
import RecapMentionsDialog from "@/components/shared/RecapMentionsDialog.vue";
import RecapDetailsDialog from "@/components/shared/RecapDetailsDialog.vue";
import {
  fetchRecap,
  filterRecapMembers,
  todayIso,
  type RecapBucket,
  type RecapCategory,
  type RecapCounts,
  type RecapMember,
  type RecapPeriod,
  type RecapResponse,
  type RecapWordSource,
} from "@/core/api/recap";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";
import { preloadSkinSlots } from "@/skins/SkinSlot.vue";
import { archiveHref, archiveTabs } from "@/core/utils/archiveNavigation";
import triSlashUrl from "@/skins/sakamichi/assets/tri-slash.svg";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const skinStore = useSkinStore();
const adminVisible = computed(() => authStore.loaded && authStore.isAdmin);
const navigation = computed(() => archiveTabs.filter((tab) => tab.id !== "letters" || adminVisible.value));

const PERIODS: Array<{ id: RecapPeriod; label: string }> = [
  { id: "year", label: "年" },
  { id: "month", label: "月" },
  { id: "week", label: "周" },
];
const WORD_SOURCES: Array<{ id: RecapWordSource; label: string }> = [
  { id: "msg", label: "消息" },
  { id: "blog", label: "博客" },
  { id: "all", label: "全部" },
];
const CONTENT_SERIES = [
  { key: "text", label: "文字", cls: "c-text" },
  { key: "picture", label: "图片", cls: "c-picture" },
  { key: "video", label: "视频", cls: "c-video" },
  { key: "voice", label: "语音", cls: "c-voice" },
  { key: "blogs", label: "博客", cls: "c-blog" },
] as const;
type SeriesKey = (typeof CONTENT_SERIES)[number]["key"];

function qStr(v: unknown): string {
  return typeof v === "string" ? v : Array.isArray(v) && typeof v[0] === "string" ? v[0] : "";
}

const period = ref<RecapPeriod>(
  (["year", "month", "week"] as const).find((p) => p === qStr(route.query.period)) ?? "month",
);
const anchor = ref<string>(/^\d{4}-\d{2}-\d{2}$/.test(qStr(route.query.anchor)) ? qStr(route.query.anchor) : todayIso());
const group = ref<string>(qStr(route.query.group) || "all");
const member = ref<string>(qStr(route.query.member));
const searchText = ref<string>(qStr(route.query.q));
const appliedQ = computed(() => searchText.value.trim());
const wordSource = ref<RecapWordSource>(
  (["msg", "blog", "all"] as const).find((s) => s === qStr(route.query.src)) ?? "msg",
);

const data = ref<RecapResponse | null>(null);
const groupOptions = computed(() => [
  { key: "all", name: "全部团体" },
  ...(data.value?.available_groups ?? []),
]);
const loading = ref(false);
const errorMsg = ref("");
const suggestOpen = ref(false);
const sourceWord = ref("");
const detail = ref<{ category: RecapCategory | "members"; label: string } | null>(null);
let controller: AbortController | null = null;

const chartFrame = ref<HTMLElement | null>(null);
const preview = ref<{ bucket: RecapBucket; offset: number; left: boolean } | null>(null);
const periodSegRef = ref<HTMLElement | null>(null);
const groupSegRef = ref<HTMLElement | null>(null);
const wordSourceSegRef = ref<HTMLElement | null>(null);
const { indicatorStyle: periodPillStyle, indicatorReady: periodPillReady } = useSlidingIndicator(
  periodSegRef,
  () => period.value,
);
const { indicatorStyle: groupPillStyle, indicatorReady: groupPillReady } = useSlidingIndicator(
  groupSegRef,
  () => [group.value, groupOptions.value.length],
);
const { indicatorStyle: wordSourcePillStyle, indicatorReady: wordSourcePillReady } = useSlidingIndicator(
  wordSourceSegRef,
  () => wordSource.value,
);

async function load() {
  detail.value = null;
  sourceWord.value = "";
  preview.value = null;
  controller?.abort();
  const ctrl = new AbortController();
  controller = ctrl;
  loading.value = true;
  errorMsg.value = "";
  try {
    const res = await fetchRecap(
      {
        period: period.value,
        anchor: anchor.value,
        group: group.value,
        member: member.value,
        q: "",
        wordSource: wordSource.value,
        words: 40,
      },
      ctrl.signal,
    );
    if (controller !== ctrl) return;
    data.value = res;
  } catch (err) {
    if (ctrl.signal.aborted) return;
    data.value = null;
    errorMsg.value =
      err instanceof ApiError ? err.message : err instanceof Error ? err.message : String(err);
  } finally {
    if (controller === ctrl) loading.value = false;
  }
}

function syncUrl() {
  const query: Record<string, string> = { period: period.value, anchor: anchor.value };
  if (group.value !== "all") query.group = group.value;
  if (member.value) query.member = member.value;
  if (appliedQ.value) query.q = appliedQ.value;
  if (wordSource.value !== "msg") query.src = wordSource.value;
  void router.replace({ query });
}

watch([period, anchor, group, member, appliedQ, wordSource], syncUrl);
watch([period, anchor, group, member, wordSource], () => {
  void load();
});

function shift(dir: -1 | 1) {
  if (!data.value) return;
  anchor.value = dir < 0 ? data.value.range.prev_anchor : data.value.range.next_anchor;
}

function goToday() {
  anchor.value = todayIso();
}

function selectMember(m: RecapMember) {
  member.value = m.key;
  searchText.value = "";
  suggestOpen.value = false;
}

function clearMember() {
  member.value = "";
}

function selectGroup(key: string) {
  group.value = key;
  if (member.value && key !== "all" && data.value?.member?.group !== key) {
    member.value = "";
  }
}

const rankingRows = computed(() => filterRecapMembers(data.value?.members ?? [], appliedQ.value));

const suggestions = computed(() => {
  if (!appliedQ.value || loading.value) return [];
  return rankingRows.value.slice(0, 8);
});

const scopeLabel = computed(() => {
  if (data.value?.member) return data.value.member.display;
  return groupOptions.value.find((g) => g.key === group.value)?.name ?? "全部团体";
});

const summaryCards = computed(() => {
  const s = data.value?.summary;
  if (!s) return [];
  return [
    { category: "total", label: "发布总数", value: s.total, hint: "消息 + 博客", strong: true },
    { category: "messages", label: "消息总数", value: s.messages, hint: "Message" },
    { category: "text", label: "文字", value: s.text, hint: "", cls: "c-text" },
    { category: "picture", label: "图片", value: s.picture, hint: "", cls: "c-picture" },
    { category: "video", label: "视频", value: s.video, hint: "", cls: "c-video" },
    { category: "voice", label: "语音", value: s.voice, hint: "", cls: "c-voice" },
    { category: "blogs", label: "博客", value: s.blogs, hint: `含图 ${s.blog_images}`, cls: "c-blog" },
    {
      category: "members",
      label: data.value?.member ? "成员" : "活跃成员",
      value: data.value?.member ? 1 : s.active_members,
      hint: data.value?.member ? "" : `共 ${s.member_count} 人`,
    },
  ] as const;
});

const timelineMax = computed(() => {
  const rows = data.value?.timeline ?? [];
  return Math.max(1, ...rows.map((b) => b.messages + b.blogs));
});

function seriesValue(row: RecapCounts, key: SeriesKey): number {
  return row[key];
}

function showBucket(event: Event, bucket: RecapBucket) {
  if (!chartFrame.value || !(event.currentTarget instanceof HTMLElement)) return;
  const frame = chartFrame.value.getBoundingClientRect();
  const bar = event.currentTarget.getBoundingClientRect();
  const left = bar.left + bar.width / 2 > frame.left + frame.width / 2;
  const space = left ? frame.right - bar.left : bar.right - frame.left;
  preview.value = { bucket, left, offset: space + 6 };
}

function bucketTitle(b: RecapBucket): string {
  const parts = CONTENT_SERIES.map((s) => `${s.label} ${seriesValue(b, s.key)}`).join(" · ");
  return `${b.key}：共 ${b.messages + b.blogs}（${parts}）`;
}

const distribution = computed(() => {
  const s = data.value?.summary;
  if (!s) return [];
  const total = Math.max(1, s.text + s.picture + s.video + s.voice + s.blogs);
  return CONTENT_SERIES.map((c) => ({
    ...c,
    value: seriesValue(s, c.key),
    pct: (seriesValue(s, c.key) / total) * 100,
  }));
});

const groupMax = computed(() => Math.max(1, ...(data.value?.groups ?? []).map((g) => g.total)));

const wordMax = computed(() => Math.max(1, ...(data.value?.top_words ?? []).map((w) => w.count)));

function wordScale(count: number): string {
  const ratio = Math.sqrt(count / wordMax.value);
  return `${(0.8 + ratio * 0.95).toFixed(2)}rem`;
}

function groupName(key: string): string {
  return data.value?.available_groups.find((g) => g.key === key)?.name ?? "其他";
}

function pct(n: number): string {
  return `${n.toFixed(n >= 10 ? 0 : 1)}%`;
}

function onDocClick(e: MouseEvent) {
  const target = e.target as HTMLElement | null;
  if (!target?.closest(".rp-bar-col")) preview.value = null;
  if (!target?.closest(".rp-search")) suggestOpen.value = false;
}

function openCommandPalette() {
  window.dispatchEvent(new CustomEvent("sk:open-command-palette"));
}

const archiveDrilldownHref = computed(() => {
  if (data.value?.member?.key) {
    return `/archive?section=messages&member=${encodeURIComponent(data.value.member.key)}`;
  }
  if (group.value && group.value !== "all") {
    return `/archive?section=blogs&group=${encodeURIComponent(group.value)}`;
  }
  return "/archive?section=messages";
});

onMounted(async () => {
  document.addEventListener("click", onDocClick);
  void preloadSkinSlots(skinStore.activeSkinId, [
    "ArchiveShell",
    "ArchiveBody",
    "AdminShell",
    "AdminBody",
  ]);
  void import("@/views/ArchiveView.vue");
  await skinStore.setSurface("archive");
  if (!authStore.loaded) await authStore.fetchMe();
  if (!authStore.isAdmin) return;
  void load();
});

onBeforeUnmount(() => {
  document.removeEventListener("click", onDocClick);
  controller?.abort();
});
</script>

<template>
  <div class="sakamichi-skin-root rp-root min-h-screen w-full flex flex-col overflow-x-clip bg-[var(--skin-bg)] text-[var(--skin-text)]">
    <div class="paper-grain-layer" aria-hidden="true" />
    <header class="topbar">
      <div class="topbar-inner">
        <div class="topbar-row1">
          <RouterLink class="brand" :to="archiveHref('home')">
            <svg class="brand-logo tri-slash-svg" viewBox="0 0 28 16" aria-hidden="true">
              <polygon class="ts-bar ts-bar-1" points="4,15 9,1 13,1 8,15" fill="#7c4da8" />
              <polygon class="ts-bar ts-bar-2" points="11,15 16,1 20,1 15,15" fill="#e27ba6" />
              <polygon class="ts-bar ts-bar-3" points="18,15 23,1 27,1 22,15" fill="#5bb4e5" />
            </svg>
            <span class="brand-name">坂道归档</span>
          </RouterLink>

          <nav class="topnav topnav-desktop" aria-label="归档导航">
            <RouterLink v-for="tab in navigation" :key="tab.id" :to="archiveHref(tab.id)" class="nav-item">
              {{ tab.label }}
            </RouterLink>
            <span class="nav-item active" aria-current="page">回顾</span>
          </nav>

          <div class="topbar-right">
            <button
              type="button"
              class="icon-btn"
              title="快速跳转与命令 (Ctrl+K)"
              aria-label="打开命令面板"
              @click="openCommandPalette"
            >
              <Search :size="15" />
            </button>
            <button
              type="button"
              class="icon-btn"
              :aria-label="skinStore.colorScheme === 'dark' ? '切换为浅色' : '切换为深色'"
              :title="skinStore.colorScheme === 'dark' ? '切换浅色 / 深色模式' : '切换浅色 / 深色模式'"
              @click="skinStore.toggleColorScheme()"
            >
              <Sun v-if="skinStore.colorScheme === 'dark'" :size="15" />
              <Moon v-else :size="15" />
            </button>
            <AuthUserMenu />
            <RouterLink v-if="adminVisible" to="/admin" class="btn-admin">管理后台</RouterLink>
            <RouterLink
              v-else-if="authStore.loaded && !authStore.user && authStore.authEnabled"
              to="/login"
              class="btn-admin"
            >
              登录
            </RouterLink>
          </div>
        </div>

        <nav class="topnav topnav-mobile" aria-label="移动端归档导航">
          <RouterLink v-for="tab in navigation" :key="tab.id" :to="archiveHref(tab.id)" class="nav-item">
            {{ tab.label }}
          </RouterLink>
          <span class="nav-item active" aria-current="page">回顾</span>
        </nav>
      </div>
    </header>

    <main class="rp-container py-4 md:py-6 flex flex-col gap-4 md:gap-5">
      <h1 class="sr-only">周期回顾</h1>
      <!-- 筛选条 -->
      <section class="rp-card rp-filters" aria-label="回顾筛选">
        <div class="rp-filter-row">
          <div ref="periodSegRef" class="rp-seg has-slider" role="group" aria-label="时间粒度">
            <span
              class="sk-pill-indicator"
              :class="{ 'is-ready': periodPillReady }"
              :style="periodPillStyle"
              aria-hidden="true"
            />
            <button
              v-for="p in PERIODS"
              :key="p.id"
              type="button"
              class="rp-seg-btn"
              :class="{ active: period === p.id }"
              :aria-pressed="period === p.id"
              @click="period = p.id"
            >
              {{ p.label }}
            </button>
          </div>
          <div class="rp-date-nav">
            <div class="rp-date-stepper">
              <button type="button" class="rp-btn rp-icon-btn rp-step-btn" aria-label="上一期" :disabled="!data" @click="shift(-1)">
                <ChevronLeft class="w-4 h-4" />
              </button>
              <label class="rp-date-trigger" for="rpAnchor" title="点击选择任意日期">
                <Calendar class="w-3.5 h-3.5 opacity-60 shrink-0" aria-hidden="true" />
                <span class="rp-range-label">{{ data?.range.label ?? "…" }}</span>
                <input id="rpAnchor" v-model="anchor" type="date" class="rp-date-overlay" aria-label="选择日期" required />
              </label>
              <button type="button" class="rp-btn rp-icon-btn rp-step-btn" aria-label="下一期" :disabled="!data" @click="shift(1)">
                <ChevronRight class="w-4 h-4" />
              </button>
            </div>
            <button type="button" class="rp-btn rp-today-btn" @click="goToday">本期</button>
          </div>
        </div>

        <div class="rp-filter-row">
          <div ref="groupSegRef" class="rp-seg rp-seg-wrap has-slider" role="group" aria-label="团体">
            <span
              class="sk-pill-indicator"
              :class="{ 'is-ready': groupPillReady }"
              :style="groupPillStyle"
              aria-hidden="true"
            />
            <button
              v-for="g in groupOptions"
              :key="g.key"
              type="button"
              class="rp-seg-btn"
              :class="{ active: group === g.key }"
              :aria-pressed="group === g.key"
              @click="selectGroup(g.key)"
            >
              {{ g.name }}
            </button>
          </div>

          <div class="rp-search">
            <Search class="rp-search-icon w-4 h-4" aria-hidden="true" />
            <label class="sr-only" for="rpSearch">搜索成员</label>
            <input
              id="rpSearch"
              v-model="searchText"
              type="search"
              class="rp-input rp-search-input"
              placeholder="搜索成员姓名…"
              autocomplete="off"
              @focus="suggestOpen = true"
              @input="suggestOpen = true"
              @keydown.esc="suggestOpen = false"
              @keydown.enter.prevent="suggestions[0] && selectMember(suggestions[0])"
            />
            <ul v-if="suggestOpen && suggestions.length" class="rp-suggest" role="listbox" aria-label="成员候选">
              <li v-for="m in suggestions" :key="m.key">
                <button type="button" class="rp-suggest-item" role="option" @click="selectMember(m)">
                  <img v-if="m.avatar" :src="m.avatar" alt="" class="rp-avatar" loading="lazy" />
                  <span v-else class="rp-avatar rp-avatar-fallback">{{ m.display.slice(0, 1) }}</span>
                  <span class="truncate">{{ m.display }}</span>
                  <span class="ml-auto text-[11px] text-[var(--skin-muted)]">{{ groupName(m.group) }} · {{ m.total }}</span>
                </button>
              </li>
            </ul>
          </div>
        </div>

        <div class="rp-filter-row rp-scope-row">
          <div class="flex items-center gap-2 min-w-0 flex-wrap">
            <span v-if="data?.member" class="rp-chip">
              <img v-if="data.member.avatar" :src="data.member.avatar" alt="" class="rp-avatar rp-avatar-sm" />
              个人 · {{ data.member.display }}
              <button type="button" class="rp-chip-x" aria-label="取消个人筛选" @click="clearMember">
                <X class="w-3 h-3" />
              </button>
            </span>
            <span v-if="data" class="text-[11px] text-[var(--skin-muted)] font-mono">{{ data.range.start }} ~ {{ data.range.end }} JST</span>
            <RouterLink
              v-if="data"
              :to="archiveDrilldownHref"
              class="inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--skin-accent)] hover:underline whitespace-nowrap"
            >
              在归档中查看 →
            </RouterLink>
          </div>
          <span v-if="loading" class="text-xs text-[var(--skin-muted)] inline-flex items-center gap-1" role="status">
            <RefreshCw class="w-3.5 h-3.5 animate-spin" /> 统计中…
          </span>
        </div>
      </section>

      <div v-if="errorMsg" class="rp-card rp-error" role="alert">
        <span>回顾加载失败：{{ errorMsg }}</span>
        <button type="button" class="rp-btn" @click="load">重试</button>
      </div>

      <div v-if="data" class="contents" :inert="loading" :aria-busy="loading">
        <!-- 汇总卡片 -->
        <section class="rp-summary" aria-label="汇总">
          <button
            v-for="c in summaryCards"
            :key="c.category"
            type="button"
            class="rp-card rp-stat"
            :class="{ strong: c.category === 'total' }"
            aria-haspopup="dialog"
            :aria-label="`查看${c.label}明细，${c.value}`"
            @click="detail = c"
          >
            <span class="rp-stat-label">
              <span v-if="'cls' in c" class="rp-dot" :class="c.cls" aria-hidden="true" />
              {{ c.label }}
              <ChevronRight class="ml-auto w-3.5 h-3.5" aria-hidden="true" />
            </span>
            <span class="rp-stat-value block"><NumberFlow :value="c.value" /></span>
            <span class="rp-stat-hint block">{{ c.hint || "\u00a0" }}</span>
          </button>
        </section>
        <RecapDetailsDialog
          v-if="detail"
          :recap="data"
          :scope="scopeLabel"
          :category="detail.category"
          :label="detail.label"
          @close="detail = null"
          @select="detail = null; selectMember($event)"
        />

        <!-- 时间趋势 -->
        <section class="rp-card" aria-labelledby="rpTrendTitle">
          <div class="rp-card-head">
            <h2 id="rpTrendTitle" class="rp-card-title">发布趋势</h2>
            <div class="rp-legend">
              <span v-for="s in CONTENT_SERIES" :key="s.key" class="rp-legend-item">
                <span class="rp-dot" :class="s.cls" aria-hidden="true" />{{ s.label }}
              </span>
            </div>
          </div>
          <p class="rp-chart-mobile-hint">左右滑动查看完整趋势，点击柱体查看明细</p>
          <div ref="chartFrame" class="rp-chart-frame" @keydown.esc="preview = null">
            <div class="rp-chart-scroll" @scroll="preview = null" @pointerleave="$event.pointerType === 'mouse' && (preview = null)">
              <div class="rp-chart" :class="`rp-chart-${data.period}`">
                <div
                  v-for="b in data.timeline"
                  :key="b.key"
                  class="rp-bar-col"
                  :class="{ 'is-preview': preview?.bucket.key === b.key }"
                  tabindex="0"
                  :aria-label="bucketTitle(b)"
                  role="img"
                  @pointerenter="$event.pointerType !== 'touch' && showBucket($event, b)"
                  @click="showBucket($event, b)"
                  @focus="showBucket($event, b)"
                  @blur="preview = null"
                >
                  <div class="rp-bar-value">{{ b.messages + b.blogs || "" }}</div>
                  <div class="rp-bar-track">
                    <div class="rp-bar-stack" :style="{ height: `${((b.messages + b.blogs) / timelineMax) * 100}%` }">
                      <div
                        v-for="s in CONTENT_SERIES"
                        :key="s.key"
                        class="rp-bar-seg"
                        :class="s.cls"
                        :style="{ flexGrow: seriesValue(b, s.key) }"
                      />
                    </div>
                  </div>
                  <div class="rp-bar-label">{{ b.label }}</div>
                </div>
              </div>
            </div>
            <div
              v-if="preview"
              class="rp-chart-tip"
              role="tooltip"
              :style="{ [preview.left ? 'right' : 'left']: `min(${preview.offset}px, 100% - var(--tip-width))` }"
            >
              <div class="rp-tip-head">
                <strong>{{ preview.bucket.key }}</strong>
                <button type="button" class="rp-tip-close" aria-label="关闭明细" @click.stop="preview = null">
                  <X class="w-3.5 h-3.5" />
                </button>
              </div>
              <div class="rp-tip-total">
                发布总数 <b>{{ (preview.bucket.messages + preview.bucket.blogs).toLocaleString() }}</b>
              </div>
              <div class="rp-tip-rows">
                <div v-for="s in CONTENT_SERIES" :key="s.key" class="rp-tip-row">
                  <span class="rp-dot" :class="s.cls" />{{ s.label }}
                  <span>{{ preview.bucket[s.key].toLocaleString() }}</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        <div class="rp-grid-2">
          <!-- 内容构成 -->
          <section class="rp-card" aria-labelledby="rpMixTitle">
            <div class="rp-card-head">
              <h2 id="rpMixTitle" class="rp-card-title">内容构成</h2>
            </div>
            <div class="rp-mix-bar" role="img" :aria-label="distribution.map((d) => `${d.label}${d.value}`).join('，')">
              <div
                v-for="d in distribution"
                :key="d.key"
                class="rp-mix-seg"
                :class="d.cls"
                :style="{ flexGrow: d.value }"
                :title="`${d.label} ${d.value}（${pct(d.pct)}）`"
              />
            </div>
            <ul class="rp-mix-list">
              <li v-for="d in distribution" :key="d.key">
                <span class="rp-dot" :class="d.cls" aria-hidden="true" />
                <span>{{ d.label }}</span>
                <span class="ml-auto font-mono">{{ d.value.toLocaleString() }}</span>
                <span class="rp-mix-pct font-mono">{{ pct(d.pct) }}</span>
              </li>
            </ul>
          </section>

          <!-- 团体对比 -->
          <section class="rp-card" aria-labelledby="rpGroupTitle">
            <div class="rp-card-head">
              <h2 id="rpGroupTitle" class="rp-card-title">团体对比</h2>
              <span class="text-[11px] text-[var(--skin-muted)]">本期全部团体</span>
            </div>
            <div v-if="!data.groups.length" class="rp-empty">本期暂无数据</div>
            <ul v-else class="rp-group-list">
              <li v-for="g in data.groups" :key="g.key">
                <button
                  type="button"
                  class="rp-group-row"
                  :class="{ active: group === g.key }"
                  :title="`消息 ${g.messages} · 博客 ${g.blogs} · 活跃成员 ${g.active_members}`"
                  @click="selectGroup(g.key)"
                >
                  <span class="rp-group-name">{{ g.name }}</span>
                  <span class="rp-group-track">
                    <span class="rp-group-fill" :style="{ width: `${(g.total / groupMax) * 100}%`, background: g.color }" />
                  </span>
                  <span class="rp-group-num font-mono">{{ g.total.toLocaleString() }}</span>
                </button>
                <div class="rp-group-meta">
                  消息 {{ g.messages }}（文 {{ g.text }} / 图 {{ g.picture }} / 视 {{ g.video }} / 音 {{ g.voice }}）· 博客 {{ g.blogs }} · 活跃 {{ g.active_members }} 人
                </div>
              </li>
            </ul>
          </section>
        </div>

        <!-- 高频词 -->
        <section class="rp-card" aria-labelledby="rpWordsTitle">
          <div class="rp-card-head">
            <h2 id="rpWordsTitle" class="rp-card-title">
              高频词
              <span class="text-[11px] font-normal text-[var(--skin-muted)]">· {{ scopeLabel }} · 分析 {{ data.word_doc_count }} 条</span>
            </h2>
            <div ref="wordSourceSegRef" class="rp-seg has-slider" role="group" aria-label="高频词来源">
              <span
                class="sk-pill-indicator"
                :class="{ 'is-ready': wordSourcePillReady }"
                :style="wordSourcePillStyle"
                aria-hidden="true"
              />
              <button
                v-for="s in WORD_SOURCES"
                :key="s.id"
                type="button"
                class="rp-seg-btn rp-seg-sm"
                :class="{ active: wordSource === s.id }"
                :aria-pressed="wordSource === s.id"
                @click="wordSource = s.id"
              >
                {{ s.label }}
              </button>
            </div>
          </div>
          <div v-if="!data.top_words.length" class="rp-empty">本期没有可统计的文本</div>
          <p v-else class="mb-3 text-xs text-[var(--skin-muted)]">点击词云或排行中的词，查看提到它的原文。</p>
          <div v-if="data.top_words.length" class="rp-words">
            <div class="rp-cloud">
              <button
                v-for="(w, i) in data.top_words"
                :key="w.word"
                type="button"
                aria-haspopup="dialog"
                class="rp-word"
                :class="{ hot: i < 5 }"
                :style="{ fontSize: wordScale(w.count) }"
                :title="`${w.word}：${w.count} 次`"
                @click="sourceWord = w.word"
              >
                {{ w.word }}
              </button>
            </div>
            <ol class="rp-word-rank">
              <li v-for="(w, i) in data.top_words.slice(0, 15)" :key="w.word">
                <button type="button" aria-haspopup="dialog" @click="sourceWord = w.word">
                  <span class="rp-rank-no font-mono">{{ i + 1 }}</span>
                  <span class="truncate">{{ w.word }}</span>
                  <span class="rp-word-track"><span class="rp-word-fill" :style="{ width: `${(w.count / wordMax) * 100}%` }" /></span>
                  <span class="font-mono text-xs">{{ w.count }}</span>
                </button>
              </li>
            </ol>
          </div>
          <RecapMentionsDialog
            v-if="sourceWord"
            :recap="data"
            :scope="scopeLabel"
            :word="sourceWord"
            @close="sourceWord = ''"
          />
        </section>

        <!-- 成员排行 -->
        <section class="rp-card" aria-labelledby="rpRankTitle">
          <div class="rp-card-head">
            <h2 id="rpRankTitle" class="rp-card-title">
              成员排行
              <span class="text-[11px] font-normal text-[var(--skin-muted)]">· {{ rankingRows.length }} 人{{ appliedQ ? `（搜索「${appliedQ}」）` : "" }}</span>
            </h2>
            <span class="text-[11px] text-[var(--skin-muted)]">点击成员查看个人回顾</span>
          </div>
          <div v-if="!rankingRows.length" class="rp-empty">没有匹配的成员</div>
          <template v-else>
            <div class="rp-table-wrap">
              <table class="rp-table">
                <thead>
                  <tr>
                    <th class="w-10">#</th>
                    <th class="text-left">成员</th>
                    <th class="text-left">团体</th>
                    <th>总数</th>
                    <th>消息</th>
                    <th>文字</th>
                    <th>图片</th>
                    <th>视频</th>
                    <th>语音</th>
                    <th>博客</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="(m, i) in rankingRows"
                    :key="m.key"
                    :class="{ active: data.member?.key === m.key, dim: !m.total }"
                    tabindex="0"
                    @click="selectMember(m)"
                    @keydown.enter="selectMember(m)"
                  >
                    <td class="font-mono text-[var(--skin-muted)]">{{ i + 1 }}</td>
                    <td class="text-left">
                      <span class="inline-flex items-center gap-2 min-w-0">
                        <img v-if="m.avatar" :src="m.avatar" alt="" class="rp-avatar" loading="lazy" />
                        <span v-else class="rp-avatar rp-avatar-fallback">{{ m.display.slice(0, 1) }}</span>
                        <span class="truncate">{{ m.display }}</span>
                      </span>
                    </td>
                    <td class="text-left text-[var(--skin-muted)]">{{ groupName(m.group) }}</td>
                    <td class="font-semibold">{{ m.total }}</td>
                    <td>{{ m.messages }}</td>
                    <td>{{ m.text }}</td>
                    <td>{{ m.picture }}</td>
                    <td>{{ m.video }}</td>
                    <td>{{ m.voice }}</td>
                    <td>{{ m.blogs }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div class="rp-member-cards" role="list" aria-label="成员排行列表">
              <button
                v-for="(m, i) in rankingRows"
                :key="m.key"
                type="button"
                role="listitem"
                class="rp-member-card"
                :class="{ active: data.member?.key === m.key, dim: !m.total }"
                @click="selectMember(m)"
              >
                <div class="rp-member-card-top">
                  <span class="rp-rank-no font-mono">#{{ i + 1 }}</span>
                  <img v-if="m.avatar" :src="m.avatar" alt="" class="rp-avatar" loading="lazy" />
                  <span v-else class="rp-avatar rp-avatar-fallback">{{ m.display.slice(0, 1) }}</span>
                  <span class="rp-member-card-name truncate">{{ m.display }}</span>
                  <span class="rp-member-card-group">{{ groupName(m.group) }}</span>
                  <strong class="rp-member-card-total font-mono">{{ m.total }}</strong>
                </div>
                <div class="rp-member-card-meta font-mono">
                  消息 {{ m.messages }}（文 {{ m.text }} / 图 {{ m.picture }} / 视 {{ m.video }} / 音 {{ m.voice }}）· 博客 {{ m.blogs }}
                </div>
              </button>
            </div>
          </template>
        </section>
      </div>

      <div v-else-if="loading" class="contents" role="status" aria-busy="true" aria-label="正在生成回顾">
        <section class="rp-summary" aria-hidden="true">
          <div v-for="i in 8" :key="i" class="rp-card rp-stat">
            <div class="rp-sk" style="width:52%;height:12px;margin-bottom:10px;" />
            <div class="rp-sk" style="width:68%;height:26px;margin-bottom:8px;" />
            <div class="rp-sk" style="width:45%;height:10px;" />
          </div>
        </section>
        <section class="rp-card" aria-hidden="true">
          <div class="rp-sk" style="width:120px;height:18px;margin-bottom:16px;" />
          <div class="rp-sk" style="width:100%;height:180px;border-radius:10px;" />
        </section>
        <section class="rp-card" aria-hidden="true">
          <div class="rp-sk" style="width:120px;height:18px;margin-bottom:14px;" />
          <div class="rp-sk" style="width:100%;height:28px;border-radius:8px;margin-bottom:12px;" />
          <div class="rp-sk" style="width:78%;height:14px;" />
        </section>
      </div>
    </main>

    <footer class="site-footer mt-auto">
      <div class="footer-inner">
        <div class="footer-left">
          <img :src="triSlashUrl" alt="" class="footer-logo" />
          <span>坂道归档</span>
        </div>
        <div class="footer-right">SAKAMICHI RECAP</div>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.rp-root {
  /* 图表系列色：外部 .zip 主题可通过 --skin-chart-* 覆盖 */
  --rp-c-text: var(--skin-chart-1, #7c6aa6);
  --rp-c-picture: var(--skin-chart-2, #e08aa8);
  --rp-c-video: var(--skin-chart-3, #3fa7c4);
  --rp-c-voice: var(--skin-chart-4, #e3a33b);
  --rp-c-blog: var(--skin-chart-5, #5aa77a);
  font-family: inherit;
}
.rp-container {
  width: 100%;
  max-width: 1320px;
  min-width: 0;
  margin: 0 auto;
  padding-left: 1rem;
  padding-right: 1rem;
}
@media (min-width: 640px) {
  .rp-container {
    padding-left: 1.5rem;
    padding-right: 1.5rem;
  }
}
.rp-card {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  background: var(--skin-surface);
  border: 1px solid var(--skin-border);
  border-radius: var(--skin-radius);
  padding: 16px;
}
[aria-busy="true"] > * {
  opacity: 0.55;
}
.rp-card-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  margin-bottom: 12px;
}
.rp-card-title {
  font-size: 15px;
  font-weight: 600;
  font-family: var(--skin-serif);
}
.rp-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 36px;
  padding: 0 12px;
  border: 1px solid var(--skin-border);
  border-radius: var(--skin-radius-sm);
  background: var(--skin-surface);
  color: var(--skin-text);
  font-size: 12px;
  transition: border-color 0.15s ease, color 0.15s ease;
}
.rp-btn:hover:not(:disabled) {
  border-color: var(--skin-accent);
  color: var(--skin-accent);
}
.rp-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.rp-btn:focus-visible,
.rp-seg-btn:focus-visible,
.rp-input:focus-visible,
.rp-group-row:focus-visible,
.rp-table tbody tr:focus-visible {
  outline: 2px solid var(--skin-accent);
  outline-offset: 2px;
}
.rp-icon-btn {
  width: 36px;
  padding: 0;
}
.rp-filters {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.rp-filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  width: 100%;
  min-width: 0;
}
.rp-scope-row {
  border-top: 1px dashed var(--skin-border);
  padding-top: 10px;
}
.rp-seg {
  position: relative;
  display: inline-flex;
  border: 1px solid var(--skin-border);
  border-radius: var(--skin-radius-sm);
  overflow: hidden;
  background: var(--skin-surface-2, var(--skin-surface));
}
.rp-seg.has-slider .rp-seg-btn {
  position: relative;
  z-index: 1;
  background: transparent;
}
.rp-seg.has-slider .rp-seg-btn.active {
  background: transparent;
}
.rp-seg.has-slider .rp-seg-btn + .rp-seg-btn {
  border-left-color: transparent;
}
.rp-seg-wrap {
  flex-wrap: wrap;
}
.rp-seg-btn {
  min-height: 36px;
  padding: 0 14px;
  font-size: 13px;
  color: var(--skin-muted);
  transition: background 0.15s ease, color 0.15s ease;
}
.rp-seg-btn + .rp-seg-btn {
  border-left: 1px solid var(--skin-border);
}
.rp-seg-btn:hover {
  color: var(--skin-text);
}
.rp-seg-btn.active {
  background: var(--skin-accent);
  color: var(--skin-accent-fg, #fff);
  font-weight: 600;
}
.rp-seg-sm {
  min-height: 30px;
  padding: 0 10px;
  font-size: 12px;
}
.rp-date-nav {
  display: flex;
  align-items: center;
  gap: 6px;
}
.rp-date-stepper {
  display: inline-grid;
  grid-template-columns: 34px minmax(8.2rem, auto) 34px;
  align-items: center;
  height: 36px;
  border: 1px solid var(--skin-border);
  border-radius: var(--skin-radius-sm);
  background: var(--skin-surface-2, var(--skin-surface));
  overflow: hidden;
}
.rp-step-btn {
  width: 34px;
  height: 100%;
  min-height: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
}
.rp-step-btn:hover:not(:disabled) {
  background: var(--skin-surface);
}
.rp-date-trigger {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 100%;
  padding: 0 10px;
  cursor: pointer;
  min-width: 0;
  border-left: 1px solid var(--skin-border);
  border-right: 1px solid var(--skin-border);
}
.rp-date-trigger:hover {
  color: var(--skin-accent);
}
.rp-date-trigger:focus-within {
  outline: 2px solid var(--skin-accent);
  outline-offset: -2px;
}
.rp-date-overlay {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
  font-size: 16px;
  border: 0;
}
.rp-range-label {
  text-align: center;
  font-weight: 600;
  font-size: 13px;
  white-space: nowrap;
}
.rp-today-btn {
  flex-shrink: 0;
  white-space: nowrap;
}
.rp-input {
  min-height: 36px;
  border: 1px solid var(--skin-border);
  border-radius: var(--skin-radius-sm);
  background: var(--skin-surface);
  color: var(--skin-text);
  padding: 0 10px;
  font-size: 13px;
  color-scheme: light dark;
}
.rp-date-input {
  width: 9.5rem;
}
.rp-search {
  position: relative;
  flex: 1 1 220px;
  max-width: 320px;
}
.rp-search-icon {
  position: absolute;
  left: 10px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--skin-muted);
  pointer-events: none;
}
.rp-search-input {
  width: 100%;
  padding-left: 32px;
}
.rp-suggest {
  position: absolute;
  z-index: 38;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  max-height: 320px;
  overflow-y: auto;
  background: color-mix(in srgb, var(--skin-surface) 92%, transparent);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
  border: 1px solid var(--skin-border);
  border-radius: var(--skin-radius-sm);
  box-shadow: var(--shadow-elevated, 0 12px 28px -12px rgba(0, 0, 0, 0.35));
  animation: skPopIn 0.2s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1)) both;
  padding: 4px;
}
.rp-suggest-item {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 8px;
  min-height: 40px;
  padding: 4px 8px;
  border-radius: var(--skin-radius-sm);
  font-size: 13px;
  text-align: left;
}
.rp-suggest-item:hover,
.rp-suggest-item:focus-visible {
  background: var(--skin-surface-2, var(--skin-bg));
}
.rp-avatar {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  object-fit: cover;
  flex-shrink: 0;
}
.rp-avatar-sm {
  width: 18px;
  height: 18px;
}
.rp-avatar-fallback {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--skin-surface-2, var(--skin-bg));
  color: var(--skin-muted);
  font-size: 11px;
}
.rp-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 28px;
  padding: 0 10px;
  border: 1px solid var(--skin-accent);
  border-radius: 999px;
  color: var(--skin-accent);
  font-size: 12px;
  font-weight: 600;
}
.rp-chip-x {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 999px;
}
.rp-chip-x:hover {
  background: var(--skin-surface-2, var(--skin-bg));
}
.rp-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  color: #b91c1c;
  font-size: 13px;
}
:global(html[data-theme="dark"]) .rp-error {
  color: #fca5a5;
}
.rp-summary {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
@media (min-width: 641px) {
  .rp-summary {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}
.rp-stat {
  padding: 12px 14px;
  text-align: left;
  cursor: pointer;
}
.rp-stat:hover, .rp-stat:focus-visible {
  border-color: var(--skin-accent);
  background: color-mix(in srgb, var(--skin-accent) 5%, var(--skin-surface));
}
.rp-stat.strong {
  border-color: var(--skin-accent);
}
.rp-stat-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--skin-muted);
}
.rp-stat-value {
  margin-top: 4px;
  font-size: 24px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.rp-stat.strong .rp-stat-value {
  color: var(--skin-accent);
}
.rp-stat-hint {
  font-size: 11px;
  color: var(--skin-muted);
}
.rp-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 999px;
  flex-shrink: 0;
}
.c-text { background: var(--rp-c-text); }
.c-picture { background: var(--rp-c-picture); }
.c-video { background: var(--rp-c-video); }
.c-voice { background: var(--rp-c-voice); }
.c-blog { background: var(--rp-c-blog); }
.rp-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  font-size: 12px;
  color: var(--skin-muted);
}
.rp-legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.rp-chart-frame {
  position: relative;
  width: 100%;
  max-width: 100%;
  min-width: 0;
}
.rp-chart-tip {
  --tip-width: min(148px, 100%);
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  z-index: 2;
  width: var(--tip-width);
  pointer-events: none;
  padding: 10px 12px;
  border: 1px solid var(--skin-border);
  border-radius: var(--skin-radius-sm);
  background: color-mix(in srgb, var(--skin-surface) 92%, transparent);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  color: var(--skin-text);
  box-shadow: var(--shadow-elevated, 0 4px 18px color-mix(in srgb, var(--skin-text) 12%, transparent));
  animation: skPopIn 0.2s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1)) both;
  font-size: 12px;
  line-height: 1.65;
  font-variant-numeric: tabular-nums;
}
.rp-tip-total, .rp-tip-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.rp-tip-total {
  justify-content: space-between;
  border-bottom: 1px solid var(--skin-border);
  padding-bottom: 4px;
  margin-bottom: 4px;
}
.rp-tip-row > :last-child {
  margin-left: auto;
}
.rp-bar-col.is-preview {
  background: color-mix(in srgb, var(--skin-accent) 10%, transparent);
  border-radius: var(--skin-radius-sm);
}
.rp-bar-col:focus-visible {
  outline: 2px solid var(--skin-accent);
  outline-offset: -2px;
}
.rp-chart-scroll {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.rp-chart {
  display: flex;
  align-items: stretch;
  gap: 4px;
  height: 220px;
  min-width: 100%;
}
.rp-chart-month {
  min-width: 930px;
}
.rp-chart-week {
  min-width: 490px;
}
.rp-chart-year {
  min-width: 456px;
}
.rp-bar-col {
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.rp-bar-value {
  height: 16px;
  font-size: 10px;
  color: var(--skin-muted);
  font-variant-numeric: tabular-nums;
}
.rp-bar-track {
  flex: 1;
  width: 100%;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  border-bottom: 1px solid var(--skin-border);
}
.rp-bar-stack {
  width: min(70%, 36px);
  min-height: 0;
  display: flex;
  flex-direction: column-reverse;
  border-radius: 3px 3px 0 0;
  overflow: hidden;
  transition: height 0.2s ease;
}
.rp-bar-seg {
  flex-basis: 0;
  min-height: 0;
}
.rp-bar-label {
  margin-top: 4px;
  font-size: 10px;
  color: var(--skin-muted);
  white-space: nowrap;
}
.rp-grid-2 {
  display: grid;
  gap: 16px;
  width: 100%;
  max-width: 100%;
  min-width: 0;
}
.rp-grid-2 > * {
  min-width: 0;
  max-width: 100%;
}
@media (min-width: 901px) {
  .rp-grid-2 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
.rp-mix-bar {
  display: flex;
  height: 14px;
  border-radius: 999px;
  overflow: hidden;
  background: var(--skin-surface-2, var(--skin-bg));
}
.rp-mix-seg {
  flex-basis: 0;
}
.rp-mix-list {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 13px;
}
.rp-mix-list li {
  display: flex;
  align-items: center;
  gap: 8px;
}
.rp-mix-pct {
  width: 3.5rem;
  text-align: right;
  color: var(--skin-muted);
  font-size: 12px;
}
.rp-group-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.rp-group-row {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 10px;
  min-height: 36px;
  padding: 2px 6px;
  border-radius: var(--skin-radius-sm);
  border: 1px solid transparent;
  text-align: left;
}
.rp-group-row:hover,
.rp-group-row.active {
  border-color: var(--skin-border);
  background: var(--skin-surface-2, var(--skin-bg));
}
.rp-group-name {
  width: 5.5rem;
  flex-shrink: 0;
  font-size: 13px;
  font-weight: 600;
}
.rp-group-track {
  flex: 1;
  height: 10px;
  border-radius: 999px;
  background: var(--skin-surface-2, var(--skin-bg));
  overflow: hidden;
}
.rp-group-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
}
.rp-group-num {
  width: 4rem;
  text-align: right;
  font-size: 13px;
}
.rp-group-meta {
  padding: 0 6px;
  font-size: 11px;
  color: var(--skin-muted);
}
.rp-words {
  display: grid;
  gap: 16px;
  width: 100%;
  max-width: 100%;
  min-width: 0;
}
.rp-words > * {
  min-width: 0;
  max-width: 100%;
}
@media (min-width: 901px) {
  .rp-words {
    grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
  }
}
.rp-cloud {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 14px;
  line-height: 1.5;
}
.rp-word {
  overflow-wrap: anywhere;
  color: var(--skin-text);
  opacity: 0.85;
}
.rp-word.hot {
  color: var(--skin-accent);
  opacity: 1;
  font-weight: 700;
}
.rp-word-rank {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 13px;
}
.rp-word:hover, .rp-word-rank button:hover .truncate {
  text-decoration: underline;
  text-underline-offset: 3px;
}
.rp-words button:focus-visible {
  outline: 2px solid var(--skin-accent);
  outline-offset: 2px;
}
.rp-word-rank button {
  width: 100%;
  min-height: 30px;
  text-align: left;
  display: grid;
  grid-template-columns: 1.5rem minmax(0, 7rem) 1fr 3rem;
  align-items: center;
  gap: 8px;
}
.rp-word-rank button > :last-child {
  text-align: right;
}
.rp-rank-no {
  color: var(--skin-muted);
  font-size: 11px;
}
.rp-word-track {
  height: 6px;
  border-radius: 999px;
  background: var(--skin-surface-2, var(--skin-bg));
  overflow: hidden;
}
.rp-word-fill {
  display: block;
  height: 100%;
  background: var(--skin-accent);
  border-radius: 999px;
}
.rp-table-wrap {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.rp-table {
  width: 100%;
  min-width: 640px;
  border-collapse: collapse;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.rp-table th {
  font-size: 11px;
  font-weight: 600;
  color: var(--skin-muted);
  padding: 8px;
  border-bottom: 1px solid var(--skin-border);
  text-align: right;
  white-space: nowrap;
}
.rp-table td {
  padding: 8px;
  border-bottom: 1px solid var(--skin-border);
  text-align: right;
  white-space: nowrap;
}
.rp-table .text-left {
  text-align: left;
}
.rp-table tbody tr {
  cursor: pointer;
  transition: background 0.15s ease;
}
.rp-table tbody tr:hover,
.rp-table tbody tr.active {
  background: var(--skin-surface-2, var(--skin-bg));
}
.rp-table tbody tr.active td:first-child {
  box-shadow: inset 3px 0 0 var(--skin-accent);
}
.rp-table tbody tr.dim {
  color: var(--skin-muted);
}
.rp-empty {
  padding: 24px 12px;
  text-align: center;
  font-size: 13px;
  color: var(--skin-muted);
}
.rp-chart-mobile-hint {
  display: none;
  margin: -4px 0 8px;
  font-size: 11px;
  color: var(--skin-muted);
}
.rp-tip-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.rp-tip-close {
  display: none;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 999px;
  color: var(--skin-muted);
}
.rp-tip-close:hover {
  background: var(--skin-surface-2, var(--skin-bg));
  color: var(--skin-text);
}
.rp-tip-rows {
  display: flex;
  flex-direction: column;
}
.rp-member-cards {
  display: none;
  flex-direction: column;
  gap: 8px;
}
.rp-member-card {
  width: 100%;
  text-align: left;
  padding: 10px 12px;
  border: 1px solid var(--skin-border);
  border-radius: var(--skin-radius-sm);
  background: var(--skin-surface);
  color: var(--skin-text);
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-height: 44px;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.rp-member-card:hover,
.rp-member-card:focus-visible {
  border-color: var(--skin-accent);
  outline: none;
}
.rp-member-card.active {
  border-color: var(--skin-accent);
  background: color-mix(in srgb, var(--skin-accent) 8%, var(--skin-surface));
}
.rp-member-card.dim {
  color: var(--skin-muted);
}
.rp-member-card-top {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-size: 13px;
}
.rp-member-card-name {
  font-weight: 600;
  min-width: 0;
  flex: 1 1 auto;
}
.rp-member-card-group {
  font-size: 11px;
  color: var(--skin-muted);
  flex-shrink: 0;
}
.rp-member-card-total {
  font-size: 14px;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
.rp-member-card-meta {
  font-size: 11px;
  color: var(--skin-muted);
  line-height: 1.45;
}
@media (max-width: 640px) {
  .rp-container {
    padding-bottom: calc(28px + env(safe-area-inset-bottom, 0px));
  }
  .rp-card {
    padding: 12px;
  }
  .rp-filters {
    gap: 8px;
  }
  .rp-btn,
  .rp-seg-btn,
  .rp-input {
    min-height: 40px;
  }
  .rp-icon-btn {
    width: 40px;
  }
  .rp-filter-row > .rp-seg:not(.rp-seg-wrap) {
    width: 100%;
    display: flex;
    border-radius: 10px;
  }
  .rp-filter-row > .rp-seg:not(.rp-seg-wrap) .rp-seg-btn {
    flex: 1 1 0;
    min-height: 38px;
    height: 38px;
    padding: 0 10px;
  }
  .rp-seg-wrap {
    width: 100%;
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: none;
    -webkit-overflow-scrolling: touch;
    padding: 3px;
    gap: 3px;
    border: 1px solid var(--skin-border);
    border-radius: 10px;
    background: var(--skin-surface-2, var(--skin-surface));
  }
  .rp-seg-wrap::-webkit-scrollbar {
    display: none;
  }
  .rp-seg-wrap .rp-seg-btn {
    flex-shrink: 0;
    white-space: nowrap;
    min-height: 36px;
    height: 36px;
    padding: 0 12px;
    border: 0;
    border-radius: 7px;
    background: transparent;
  }
  .rp-seg-wrap .rp-seg-btn + .rp-seg-btn {
    border-left: 0;
  }
  .rp-seg-wrap .rp-seg-btn.active {
    background: var(--skin-accent);
    color: var(--skin-accent-fg, #fff);
    border-color: var(--skin-accent);
  }
  .rp-seg-wrap.has-slider .rp-seg-btn.active {
    background: transparent;
    border-color: transparent;
    color: var(--skin-accent-fg, #fff);
  }
  .rp-seg-wrap.has-slider .sk-pill-indicator {
    border-radius: 7px;
  }
  .rp-search {
    flex: 1 1 100%;
    width: 100%;
    max-width: none;
  }
  .rp-search-input {
    min-height: 40px;
    height: 40px;
    font-size: 16px;
    border-radius: 10px;
  }
  .rp-date-nav {
    width: 100%;
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .rp-date-stepper {
    flex: 1 1 auto;
    min-width: 0;
    grid-template-columns: 40px minmax(0, 1fr) 40px;
    height: 40px;
    border-radius: 10px;
  }
  .rp-step-btn {
    width: 40px;
    height: 100%;
    min-height: 0;
  }
  .rp-range-label {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .rp-today-btn {
    height: 40px;
    min-height: 40px;
    padding: 0 12px;
    border-radius: 10px;
  }
  .rp-scope-row {
    gap: 6px;
    padding-top: 8px;
  }
  .rp-scope-row .font-mono {
    font-size: 11px;
  }
  .rp-stat {
    padding: 12px;
    min-height: 44px;
  }
  .rp-chart-mobile-hint {
    display: block;
  }
  .rp-chart {
    height: 180px;
  }
  .rp-chart-month {
    min-width: 680px;
  }
  .rp-chart-week {
    min-width: 100%;
  }
  .rp-chart-year {
    min-width: 420px;
  }
  .rp-chart-tip {
    position: static;
    transform: none;
    width: 100%;
    margin-top: 10px;
    pointer-events: auto;
  }
  .rp-tip-close {
    display: inline-flex;
  }
  .rp-tip-rows {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 4px 12px;
  }
  .rp-group-row {
    min-height: 44px;
  }
  .rp-group-name {
    width: 4.75rem;
  }
  .rp-group-num {
    width: 3.25rem;
  }
  .rp-group-meta {
    line-height: 1.5;
  }
  .rp-word {
    padding: 4px 6px;
    border-radius: 6px;
  }
  .rp-word-rank button {
    min-height: 40px;
    grid-template-columns: 1.5rem minmax(0, 6rem) 1fr 2.5rem;
  }
  .rp-table-wrap {
    display: none;
  }
  .rp-member-cards {
    display: flex;
  }
}
@media (max-width: 420px) {
  .rp-stat-value {
    font-size: 20px;
  }
}
.rp-sk {
  background: linear-gradient(
    90deg,
    var(--skin-surface-2, var(--skin-bg)) 25%,
    color-mix(in srgb, var(--skin-surface) 60%, var(--skin-surface-2, var(--skin-bg))) 50%,
    var(--skin-surface-2, var(--skin-bg)) 75%
  );
  background-size: 200% 100%;
  animation: rpSkShimmer 1.35s ease-in-out infinite;
  border-radius: 6px;
}
@keyframes rpSkShimmer {
  0% { background-position: -200% 0; }
  100% { background-position: 200% 0; }
}
@media (prefers-reduced-motion: reduce) {
  .rp-bar-stack,
  .rp-btn,
  .rp-seg-btn {
    transition: none;
  }
  .rp-suggest,
  .rp-chart-tip {
    animation: none !important;
  }
  .rp-sk {
    animation: none;
  }
}
</style>
