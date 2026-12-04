<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Search, X } from "lucide-vue-next";
import GroupedMemberSelect, { type GroupedMemberOption } from "@/components/shared/GroupedMemberSelect.vue";
import { groupLabel, useArchiveStore, type ArchiveBlogItem, type ArchiveMessageItem } from "@/core/stores/archive";

const store = useArchiveStore();
const localQuery = ref("");
const localMember = ref("");
const localScope = ref<"all" | "messages" | "blogs">("all");

const SCOPE_TABS: Array<{ id: "all" | "messages" | "blogs"; label: string }> = [
  { id: "all", label: "全部（消息 + 博客）" },
  { id: "messages", label: "仅消息" },
  { id: "blogs", label: "仅公式博客" },
];

watch(
  () => store.searchModalOpen,
  (open) => {
    if (open) {
      localQuery.value = store.serverSearchQuery;
      localMember.value = store.serverSearchMember || "";
      localScope.value = store.serverSearchScope || "all";
      if (!store.galleryMembers.length) {
        void store.loadGalleryMeta();
      }
    }
  },
);

const selectableMembers = computed(() => {
  if (localScope.value === "messages") {
    return store.members;
  }
  return store.galleryMembers.length ? store.galleryMembers : store.members;
});

const selectableMemberOptions = computed<GroupedMemberOption[]>(() =>
  selectableMembers.value.map((m) => ({
    value: m.name,
    label: m.display || m.name,
    group: m.group,
    avatar: m.avatar,
  })),
);

const totalHitCount = computed(
  () => store.serverSearchResults.length + store.serverSearchBlogResults.length,
);

function submitSearch() {
  store.runServerSearch(localQuery.value, localMember.value, localScope.value);
}

function selectScope(id: "all" | "messages" | "blogs") {
  localScope.value = id;
  if (localQuery.value.trim()) {
    submitSearch();
  }
}

function splitHighlight(text: string, keyword: string): Array<{ text: string; hit: boolean }> {
  const q = keyword.trim();
  if (!q || !text) return [{ text: text || "", hit: false }];
  const escaped = q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp(`(${escaped})`, "gi");
  return text.split(re).filter(Boolean).map((part) => ({
    text: part,
    hit: part.toLowerCase() === q.toLowerCase(),
  }));
}

async function jumpToMessage(msg: ArchiveMessageItem) {
  store.searchModalOpen = false;
  store.selectedMember = msg.member;
  store.searchQuery = "";
  await store.loadSection("messages");
}

function openBlogHit(blog: ArchiveBlogItem) {
  store.searchModalOpen = false;
  void store.openBlogDetail(blog);
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="store.searchModalOpen"
      class="fixed inset-0 z-50 bg-black/70 flex items-start justify-center p-4 pt-14"
      role="dialog"
      aria-modal="true"
      aria-label="全站全文搜索"
      @click.self="store.searchModalOpen = false"
    >
      <div
        class="w-full max-w-2xl max-h-[82vh] flex flex-col border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl text-xs"
        style="border-radius: var(--skin-radius);"
      >
        <div class="p-4 border-b border-[var(--skin-border)] flex items-center justify-between gap-2">
          <div class="font-semibold text-sm flex items-center gap-1.5">
            <Search class="w-4 h-4" />
            <span>全站全文搜索（消息 + 公式博客）</span>
          </div>
          <button type="button" class="p-1 text-[var(--skin-muted)] hover:text-[var(--skin-text)]" @click="store.searchModalOpen = false">
            <X class="w-4 h-4" />
          </button>
        </div>

        <form class="p-4 border-b border-[var(--skin-border)] space-y-2.5" @submit.prevent="submitSearch">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="inline-flex border border-[var(--skin-border)] overflow-hidden" style="border-radius: var(--skin-radius-sm);">
              <button
                v-for="tab in SCOPE_TABS"
                :key="tab.id"
                type="button"
                class="px-2.5 py-1 transition"
                :class="localScope === tab.id ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
                @click="selectScope(tab.id)"
              >
                {{ tab.label }}
              </button>
            </div>
            <span v-if="store.serverSearchQuery && !store.serverSearching" class="font-mono text-[11px] text-[var(--skin-muted)]">
              共命中 {{ totalHitCount }} 条（消息 {{ store.serverSearchResults.length }} · 博客 {{ store.serverSearchBlogResults.length }}）
            </span>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <GroupedMemberSelect
              v-model="localMember"
              :options="selectableMemberOptions"
              all-label="全部成员"
            />
            <input
              v-model="localQuery"
              type="search"
              placeholder="输入日文原文、标题或中文译文关键词..."
              class="flex-1 min-w-[160px] px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            />
            <button
              type="submit"
              class="px-4 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] font-medium shrink-0 transition disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="store.serverSearching"
            >
              {{ store.serverSearching ? "检索中..." : "搜索" }}
            </button>
          </div>
        </form>

        <div class="p-4 overflow-y-auto space-y-3 flex-1">
          <div v-if="store.serverSearching" class="text-center py-8 text-[var(--skin-muted)]">正在检索全站消息与博客索引...</div>
          <div v-else-if="!totalHitCount" class="text-center py-8 text-[var(--skin-muted)]">
            {{ store.serverSearchQuery ? "未找到匹配的消息或博客" : "输入关键词并按回车开始全站检索" }}
          </div>

          <!-- Blog Results -->
          <div v-if="store.serverSearchBlogResults.length" class="space-y-2">
            <div class="text-[11px] font-mono uppercase tracking-wider text-[var(--skin-muted)]">
              公式博客命中（{{ store.serverSearchBlogResults.length }}）
            </div>
            <button
              v-for="b in store.serverSearchBlogResults"
              :key="`blog-${b.id}`"
              type="button"
              class="w-full text-left p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] transition space-y-1"
              style="border-radius: var(--skin-radius-sm);"
              @click="openBlogHit(b)"
            >
              <div class="flex items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)]">
                <span class="inline-flex items-center gap-1.5 min-w-0">
                  <span class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)] shrink-0">博客</span>
                  <span class="font-semibold text-[var(--skin-text)] truncate">{{ b.author || b.member }}</span>
                  <span class="shrink-0">{{ groupLabel(b.group || b.group_key) }}</span>
                </span>
                <span class="font-mono shrink-0">{{ b.published_at || b.date || "" }}</span>
              </div>
              <div v-if="b.title_zh && b.title_zh !== b.title" class="text-[11px] text-[var(--skin-muted)] leading-snug">
                <template v-for="(seg, idx) in splitHighlight(b.title || '', store.serverSearchQuery)" :key="`jp-${idx}`">
                  <mark v-if="seg.hit" class="bg-amber-400/35 text-inherit px-0.5 rounded">{{ seg.text }}</mark>
                  <span v-else>{{ seg.text }}</span>
                </template>
              </div>
              <div class="font-medium leading-relaxed">
                <template v-for="(seg, idx) in splitHighlight((b.title_zh && b.title_zh !== b.title) ? b.title_zh : (b.title || ''), store.serverSearchQuery)" :key="idx">
                  <mark v-if="seg.hit" class="bg-amber-400/35 text-inherit px-0.5 rounded">{{ seg.text }}</mark>
                  <span v-else>{{ seg.text }}</span>
                </template>
              </div>
              <div v-if="b.summary" class="text-[var(--skin-muted)] line-clamp-2 leading-relaxed">
                <template v-for="(seg, idx) in splitHighlight(b.summary, store.serverSearchQuery)" :key="idx">
                  <mark v-if="seg.hit" class="bg-amber-400/35 text-inherit px-0.5 rounded">{{ seg.text }}</mark>
                  <span v-else>{{ seg.text }}</span>
                </template>
              </div>
            </button>
          </div>

          <!-- Message Results -->
          <div v-if="store.serverSearchResults.length" class="space-y-2">
            <div class="text-[11px] font-mono uppercase tracking-wider text-[var(--skin-muted)]">
              消息抄命中（{{ store.serverSearchResults.length }}）
            </div>
            <button
              v-for="msg in store.serverSearchResults"
              :key="`msg-${msg.member}-${msg.id}`"
              type="button"
              class="w-full text-left p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] transition space-y-1"
              style="border-radius: var(--skin-radius-sm);"
              @click="jumpToMessage(msg)"
            >
              <div class="flex items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)]">
                <span class="inline-flex items-center gap-1.5">
                  <span class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)]">消息</span>
                  <span class="font-semibold text-[var(--skin-text)]">{{ msg.member }}</span>
                </span>
                <span class="font-mono">{{ msg.published_at || "" }}</span>
              </div>
              <div v-if="msg.text" class="leading-relaxed">
                <template v-for="(seg, idx) in splitHighlight(msg.text, store.serverSearchQuery)" :key="idx">
                  <mark v-if="seg.hit" class="bg-amber-400/35 text-inherit px-0.5 rounded">{{ seg.text }}</mark>
                  <span v-else>{{ seg.text }}</span>
                </template>
              </div>
              <div v-if="msg.translation" class="text-[var(--skin-muted)] leading-relaxed">
                <template v-for="(seg, idx) in splitHighlight(msg.translation, store.serverSearchQuery)" :key="idx">
                  <mark v-if="seg.hit" class="bg-amber-400/35 text-inherit px-0.5 rounded">{{ seg.text }}</mark>
                  <span v-else>{{ seg.text }}</span>
                </template>
              </div>
            </button>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>
