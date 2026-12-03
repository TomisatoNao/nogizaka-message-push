<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import { X } from "lucide-vue-next";
import { groupLabel, useArchiveStore } from "@/core/stores/archive";

const archiveStore = useArchiveStore();

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && archiveStore.activeBlog) {
    archiveStore.activeBlog = null;
  }
}

onMounted(() => window.addEventListener("keydown", onKeydown));
onUnmounted(() => window.removeEventListener("keydown", onKeydown));
</script>

<template>
  <Teleport to="body">
    <div
      v-if="archiveStore.activeBlog"
      class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="博客阅读器"
      @click.self="archiveStore.activeBlog = null"
    >
      <div
        class="w-full max-w-3xl max-h-[86vh] overflow-y-auto border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] p-6 space-y-4 shadow-2xl"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-start justify-between gap-4 border-b border-[var(--skin-border)] pb-3">
          <div>
            <div class="text-xs text-[var(--skin-muted)] font-mono">
              {{ groupLabel(archiveStore.activeBlog.group) }} · {{ archiveStore.activeBlog.author || archiveStore.activeBlog.member || "" }} · {{ archiveStore.activeBlog.published_at || archiveStore.activeBlog.date || "" }}
            </div>
            <h3 class="text-xl font-semibold mt-1">{{ archiveStore.activeBlog.title }}</h3>
          </div>
          <button
            type="button"
            class="p-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
            style="border-radius: var(--skin-radius-sm);"
            aria-label="关闭博客阅读器"
            @click="archiveStore.activeBlog = null"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <div v-if="archiveStore.activeBlog.translated_content" class="space-y-2">
          <div class="text-[11px] font-mono uppercase tracking-wider text-[var(--skin-muted)]">中文译文</div>
          <p class="text-sm leading-7 whitespace-pre-line">{{ archiveStore.activeBlog.translated_content }}</p>
        </div>

        <div v-if="archiveStore.activeBlog.content || archiveStore.activeBlog.summary" class="space-y-2 pt-2 border-t border-[var(--skin-border)]">
          <div class="text-[11px] font-mono uppercase tracking-wider text-[var(--skin-muted)]">原文</div>
          <p class="text-sm leading-7 whitespace-pre-line text-[var(--skin-muted)]">
            {{ archiveStore.activeBlog.content || archiveStore.activeBlog.summary }}
          </p>
        </div>

        <div v-if="archiveStore.activeBlog.images?.length" class="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2">
          <img
            v-for="(img, idx) in archiveStore.activeBlog.images"
            :key="img"
            :src="img"
            :alt="`${archiveStore.activeBlog.title} #${idx + 1}`"
            loading="lazy"
            class="w-full object-cover cursor-zoom-in border border-[var(--skin-border)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="archiveStore.openLightbox(archiveStore.activeBlog!.images!.map(u => ({ url: u, member: archiveStore.activeBlog!.author })), idx)"
          />
        </div>
      </div>
    </div>
  </Teleport>
</template>
