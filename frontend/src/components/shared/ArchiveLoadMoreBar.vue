<script setup lang="ts">
import { computed, ref } from "vue";
import { useArchiveStore } from "@/core/stores/archive";

const store = useArchiveStore();
const jumpInput = ref("");

const currentCount = computed(() => {
  if (store.section === "messages") return store.filteredMessages.length;
  if (store.section === "blogs") return store.filteredBlogs.length;
  if (store.section === "gallery") return store.filteredGallery.length;
  return 0;
});

const blogPage = computed(() => store.pages.blogs || 1);
const blogTotalPages = computed(() => Math.max(1, store.blogTotalPages || 1));

const pageTokens = computed<Array<number | "...">>(() => {
  const total = blogTotalPages.value;
  const cur = blogPage.value;
  if (total <= 7) {
    return Array.from({ length: total }, (_, i) => i + 1);
  }
  const tokens: Array<number | "..."> = [1];
  const start = Math.max(2, cur - 1);
  const end = Math.min(total - 1, cur + 1);
  if (start > 2) tokens.push("...");
  for (let p = start; p <= end; p += 1) tokens.push(p);
  if (end < total - 1) tokens.push("...");
  tokens.push(total);
  return tokens;
});

function submitJump() {
  const target = Number.parseInt(jumpInput.value.trim(), 10);
  if (!Number.isFinite(target) || target < 1) return;
  jumpInput.value = "";
  void store.goToBlogPage(Math.min(blogTotalPages.value, target));
}
</script>

<template>
  <!-- Blogs: Classic Pagination with Page Numbers & Jump-to-Page -->
  <nav
    v-if="store.section === 'blogs' && !store.loading && !store.blogDate && blogTotalPages > 1"
    class="pt-6 flex flex-wrap items-center justify-center gap-1.5 text-xs"
    aria-label="博客分页导航"
  >
    <button
      type="button"
      class="min-h-[34px] px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition disabled:opacity-40"
      style="border-radius: var(--skin-radius-sm);"
      :disabled="blogPage <= 1"
      @click="store.goToBlogPage(blogPage - 1)"
    >
      ‹ 上一页
    </button>

    <template v-for="(tk, idx) in pageTokens" :key="`${tk}-${idx}`">
      <span v-if="tk === '...'" class="px-1.5 text-[var(--skin-muted)] select-none">…</span>
      <button
        v-else
        type="button"
        class="min-w-[34px] min-h-[34px] px-2.5 py-1.5 border transition font-mono"
        style="border-radius: var(--skin-radius-sm);"
        :class="tk === blogPage
          ? 'border-[var(--skin-accent)] bg-[var(--skin-accent)] text-white font-semibold'
          : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)]'"
        @click="tk !== blogPage && store.goToBlogPage(tk)"
      >
        {{ tk }}
      </button>
    </template>

    <button
      type="button"
      class="min-h-[34px] px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition disabled:opacity-40"
      style="border-radius: var(--skin-radius-sm);"
      :disabled="blogPage >= blogTotalPages"
      @click="store.goToBlogPage(blogPage + 1)"
    >
      下一页 ›
    </button>

    <form class="inline-flex items-center gap-1.5 ml-2 text-[var(--skin-muted)]" @submit.prevent="submitJump">
      <span>跳至</span>
      <input
        v-model="jumpInput"
        type="number"
        min="1"
        :max="blogTotalPages"
        :placeholder="String(blogPage)"
        class="w-14 min-h-[34px] px-2 py-1 text-center font-mono border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] focus:outline-none focus:border-[var(--skin-accent)]"
        style="border-radius: var(--skin-radius-sm);"
        aria-label="跳转页码"
      />
      <span>/ {{ blogTotalPages }} 页</span>
      <button
        type="submit"
        class="min-h-[34px] px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition"
        style="border-radius: var(--skin-radius-sm);"
      >
        跳转
      </button>
    </form>
  </nav>

  <!-- Messages & Gallery: Infinite / Load More -->
  <div
    v-else-if="store.section !== 'blogs' && store.hasMore[store.section] && !store.loading && currentCount > 0"
    class="pt-6 flex justify-center"
  >
    <button
      type="button"
      class="px-5 py-2 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:opacity-85 transition disabled:opacity-50"
      style="border-radius: var(--skin-radius-sm);"
      :disabled="store.loadingMore"
      @click="store.loadMore()"
    >
      {{ store.loadingMore ? "加载中..." : "加载更多 ↓" }}
    </button>
  </div>
</template>
