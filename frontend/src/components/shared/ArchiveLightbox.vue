<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import { X, ChevronLeft, ChevronRight } from "lucide-vue-next";
import { useArchiveStore } from "@/core/stores/archive";

const archiveStore = useArchiveStore();

function onKeydown(e: KeyboardEvent) {
  if (archiveStore.lightboxIndex < 0) return;
  if (e.key === "Escape") archiveStore.closeLightbox();
  else if (e.key === "ArrowLeft") archiveStore.stepLightbox(-1);
  else if (e.key === "ArrowRight") archiveStore.stepLightbox(1);
}

onMounted(() => window.addEventListener("keydown", onKeydown));
onUnmounted(() => window.removeEventListener("keydown", onKeydown));
</script>

<template>
  <Teleport to="body">
    <div
      v-if="archiveStore.currentLightboxItem"
      class="fixed inset-0 z-50 bg-black/90 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="图片预览"
      @click.self="archiveStore.closeLightbox()"
    >
      <button
        type="button"
        class="fixed top-4 right-4 w-10 h-10 rounded-full bg-white/10 text-white hover:bg-white/20 flex items-center justify-center"
        aria-label="关闭图片预览"
        @click="archiveStore.closeLightbox()"
      >
        <X class="w-5 h-5" />
      </button>

      <button
        v-if="archiveStore.lightboxItems.length > 1"
        type="button"
        class="fixed left-4 top-1/2 -translate-y-1/2 w-10 h-10 rounded-full bg-white/10 text-white hover:bg-white/20 flex items-center justify-center"
        aria-label="上一张图片"
        @click="archiveStore.stepLightbox(-1)"
      >
        <ChevronLeft class="w-5 h-5" />
      </button>

      <div class="max-w-5xl max-h-[86vh] flex flex-col items-center gap-3">
        <img
          :src="archiveStore.currentLightboxItem.url"
          :alt="archiveStore.currentLightboxItem.caption || archiveStore.currentLightboxItem.member || '图片'"
          class="max-w-full max-h-[78vh] object-contain select-none"
        />
        <div class="text-xs text-zinc-300 font-mono flex items-center gap-3">
          <span>{{ archiveStore.currentLightboxItem.member || "坂道归档" }}</span>
          <span v-if="archiveStore.currentLightboxItem.published_at">{{ archiveStore.currentLightboxItem.published_at }}</span>
          <span>{{ archiveStore.lightboxIndex + 1 }} / {{ archiveStore.lightboxItems.length }}</span>
        </div>
      </div>

      <button
        v-if="archiveStore.lightboxItems.length > 1"
        type="button"
        class="fixed right-4 top-1/2 -translate-y-1/2 w-10 h-10 rounded-full bg-white/10 text-white hover:bg-white/20 flex items-center justify-center"
        aria-label="下一张图片"
        @click="archiveStore.stepLightbox(1)"
      >
        <ChevronRight class="w-5 h-5" />
      </button>
    </div>
  </Teleport>
</template>
