<script setup lang="ts">
import { ref, watch } from "vue";
import { Search, X } from "lucide-vue-next";
import { useArchiveStore, type ArchiveMessageItem } from "@/core/stores/archive";

const store = useArchiveStore();
const localQuery = ref("");
const localMember = ref("");

watch(
  () => store.searchModalOpen,
  (open) => {
    if (open) {
      localQuery.value = store.serverSearchQuery;
      localMember.value = store.serverSearchMember || store.selectedMember || "";
    }
  },
);

function submitSearch() {
  store.runServerSearch(localQuery.value, localMember.value);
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
</script>

<template>
  <Teleport to="body">
    <div
      v-if="store.searchModalOpen"
      class="fixed inset-0 z-50 bg-black/70 flex items-start justify-center p-4 pt-14"
      role="dialog"
      aria-modal="true"
      aria-label="服务端全文搜索"
      @click.self="store.searchModalOpen = false"
    >
      <div
        class="w-full max-w-2xl max-h-[82vh] flex flex-col border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl text-xs"
        style="border-radius: var(--skin-radius);"
      >
        <div class="p-4 border-b border-[var(--skin-border)] flex items-center justify-between gap-2">
          <div class="font-semibold text-sm flex items-center gap-1.5">
            <Search class="w-4 h-4" />
            <span>全文搜索（FTS5 服务端检索 + 关键词高亮）</span>
          </div>
          <button type="button" class="p-1 text-[var(--skin-muted)]" @click="store.searchModalOpen = false">
            <X class="w-4 h-4" />
          </button>
        </div>

        <form class="p-4 border-b border-[var(--skin-border)] flex flex-wrap gap-2" @submit.prevent="submitSearch">
          <select
            v-model="localMember"
            class="px-2.5 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option value="">跨成员检索（前 8 位）</option>
            <option v-for="m in store.members" :key="m.name" :value="m.name">
              {{ m.display || m.name }}
            </option>
          </select>
          <input
            v-model="localQuery"
            type="search"
            placeholder="输入日文原文或中文译文关键词..."
            class="flex-1 min-w-[160px] px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
          <button
            type="submit"
            class="px-4 py-2 text-white font-medium shrink-0 disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="store.serverSearching"
          >
            {{ store.serverSearching ? "检索中..." : "搜索" }}
          </button>
        </form>

        <div class="p-4 overflow-y-auto space-y-2.5 flex-1">
          <div v-if="store.serverSearching" class="text-center py-8 text-[var(--skin-muted)]">正在检索 SQLite FTS5 索引...</div>
          <div v-else-if="!store.serverSearchResults.length" class="text-center py-8 text-[var(--skin-muted)]">
            {{ store.serverSearchQuery ? "未找到匹配消息" : "输入关键词并按回车开始服务端全文检索" }}
          </div>
          <button
            v-for="msg in store.serverSearchResults"
            :key="`${msg.member}-${msg.id}`"
            type="button"
            class="w-full text-left p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] transition space-y-1"
            style="border-radius: var(--skin-radius-sm);"
            @click="jumpToMessage(msg)"
          >
            <div class="flex items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)]">
              <span class="font-semibold text-[var(--skin-text)]">{{ msg.member }}</span>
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
  </Teleport>
</template>
