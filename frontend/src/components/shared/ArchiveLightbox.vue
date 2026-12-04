<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue";
import { X, ChevronLeft, ChevronRight, ZoomIn, ZoomOut, RotateCcw, ExternalLink } from "lucide-vue-next";
import { formatLocalTime, useArchiveStore } from "@/core/stores/archive";

const archiveStore = useArchiveStore();
const scale = ref(1);
const displaySrc = ref("");
const upgradingFull = ref(false);
let loadSeq = 0;
let touchStartX = 0;

function loadProgressiveImage() {
  const item = archiveStore.currentLightboxItem;
  if (!item) {
    displaySrc.value = "";
    upgradingFull.value = false;
    return;
  }
  const seq = ++loadSeq;
  const thumb = item.thumb || "";
  const full = item.url || thumb;
  if (thumb && thumb !== full) {
    displaySrc.value = thumb;
    upgradingFull.value = true;
    const pre = new Image();
    try {
      (pre as unknown as { fetchPriority?: string }).fetchPriority = "high";
    } catch {
      // ignore unsupported browsers
    }
    pre.onload = () => {
      if (seq === loadSeq) {
        displaySrc.value = full;
        upgradingFull.value = false;
      }
    };
    pre.onerror = () => {
      if (seq === loadSeq) {
        displaySrc.value = full;
        upgradingFull.value = false;
      }
    };
    pre.src = full;
  } else {
    displaySrc.value = full;
    upgradingFull.value = false;
  }
}

function onTouchStart(e: TouchEvent) {
  touchStartX = e.changedTouches[0]?.clientX ?? 0;
}

function onTouchEnd(e: TouchEvent) {
  const endX = e.changedTouches[0]?.clientX ?? 0;
  const dx = endX - touchStartX;
  if (Math.abs(dx) > 45 && scale.value <= 1.05 && archiveStore.lightboxItems.length > 1) {
    archiveStore.stepLightbox(dx > 0 ? -1 : 1);
  }
}

async function goToSource() {
  const item = archiveStore.currentLightboxItem;
  if (!item) return;
  archiveStore.closeLightbox();

  const resolvedBlogId =
    item.blog_id ||
    (item.source === "blog" && item.id != null
      ? String(item.id).replace(/^blog_(\d+).*$/i, "$1")
      : "");

  if ((item.source === "blog" || item.blog_id) && resolvedBlogId) {
    await archiveStore.openBlogDetail({
      id: resolvedBlogId,
      title: item.caption || item.member || "官方博客",
      author: item.member,
      group: item.group,
      published_at: formatLocalTime(item.published_at, true),
    });
    return;
  }

  const rawMember = item.member_dir || item.member || "";
  if (rawMember) {
    const norm = rawMember.replace(/[\s_]+/g, "");
    const matched = archiveStore.members.find((m) => {
      const mNameNorm = m.name.replace(/[\s_]+/g, "");
      const mDispNorm = (m.display || "").replace(/[\s_]+/g, "");
      return m.name === rawMember || m.display === rawMember || mNameNorm === norm || mDispNorm === norm;
    });
    const localDt = formatLocalTime(item.published_at);
    archiveStore.selectedMember = matched ? matched.name : rawMember;
    archiveStore.groupFilter = "all";
    archiveStore.searchQuery = "";
    archiveStore.starredOnly = false;
    archiveStore.messageType = "";
    if (localDt && /^\d{4}-\d{2}-\d{2}/.test(localDt)) {
      archiveStore.selectedMonth = localDt.slice(0, 7);
      archiveStore.selectedDate = localDt.slice(0, 10);
    } else {
      archiveStore.selectedMonth = "";
      archiveStore.selectedDate = "";
    }
    await archiveStore.loadSection("messages");
  }
}

watch(
  () => [archiveStore.lightboxIndex, archiveStore.currentLightboxItem?.url],
  () => {
    scale.value = 1;
    loadProgressiveImage();
  },
  { immediate: true },
);

function zoomBy(delta: number) {
  scale.value = Math.max(0.5, Math.min(3, Number((scale.value + delta).toFixed(2))));
}

function toggleDoubleZoom() {
  scale.value = scale.value > 1 ? 1 : 2;
}

function onKeydown(e: KeyboardEvent) {
  if (archiveStore.lightboxIndex < 0) return;
  if (e.key === "Escape") archiveStore.closeLightbox();
  else if (e.key === "ArrowLeft") archiveStore.stepLightbox(-1);
  else if (e.key === "ArrowRight") archiveStore.stepLightbox(1);
  else if (e.key === "+" || e.key === "=") zoomBy(0.35);
  else if (e.key === "-") zoomBy(-0.35);
  else if (e.key === "0") scale.value = 1;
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
      @touchstart.passive="onTouchStart"
      @touchend.passive="onTouchEnd"
    >
      <div class="fixed top-4 right-4 flex items-center gap-2 z-10">
        <button type="button" class="w-9 h-9 rounded-full bg-white/10 text-white hover:bg-white/20 flex items-center justify-center" aria-label="放大" @click="zoomBy(0.35)">
          <ZoomIn class="w-4 h-4" />
        </button>
        <button type="button" class="w-9 h-9 rounded-full bg-white/10 text-white hover:bg-white/20 flex items-center justify-center" aria-label="缩小" @click="zoomBy(-0.35)">
          <ZoomOut class="w-4 h-4" />
        </button>
        <button type="button" class="w-9 h-9 rounded-full bg-white/10 text-white hover:bg-white/20 flex items-center justify-center" aria-label="重置缩放" @click="scale = 1">
          <RotateCcw class="w-4 h-4" />
        </button>
        <button type="button" class="w-9 h-9 rounded-full bg-white/10 text-white hover:bg-white/20 flex items-center justify-center" aria-label="关闭图片预览" @click="archiveStore.closeLightbox()">
          <X class="w-5 h-5" />
        </button>
      </div>

      <button
        v-if="archiveStore.lightboxItems.length > 1"
        type="button"
        class="fixed left-4 top-1/2 -translate-y-1/2 w-10 h-10 rounded-full bg-white/10 text-white hover:bg-white/20 flex items-center justify-center z-10"
        aria-label="上一张图片"
        @click="archiveStore.stepLightbox(-1)"
      >
        <ChevronLeft class="w-5 h-5" />
      </button>

      <div class="max-w-5xl max-h-[86vh] flex flex-col items-center gap-3 overflow-hidden">
        <img
          :src="displaySrc || archiveStore.currentLightboxItem.url"
          :alt="archiveStore.currentLightboxItem.caption || archiveStore.currentLightboxItem.member || '图片'"
          class="max-w-full max-h-[78vh] object-contain select-none transition-transform duration-150 cursor-zoom-in"
          :style="{ transform: `scale(${scale})` }"
          @dblclick="toggleDoubleZoom"
        />
        <div class="text-xs text-zinc-300 font-mono flex flex-wrap items-center justify-center gap-3">
          <span v-if="upgradingFull" class="px-2 py-0.5 rounded bg-white/10 text-[10px] text-zinc-200">加载原图中…</span>
          <span>{{ archiveStore.currentLightboxItem.member || "坂道归档" }}</span>
          <span v-if="archiveStore.currentLightboxItem.published_at">{{ formatLocalTime(archiveStore.currentLightboxItem.published_at, archiveStore.currentLightboxItem.source === 'blog') }}</span>
          <span>{{ Math.round(scale * 100) }}%</span>
          <span>{{ archiveStore.lightboxIndex + 1 }} / {{ archiveStore.lightboxItems.length }}</span>
          <button
            v-if="(archiveStore.section === 'gallery' || archiveStore.section === 'home') && !archiveStore.activeBlog && (archiveStore.currentLightboxItem.member || archiveStore.currentLightboxItem.id)"
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-white/15 hover:bg-white/25 text-white transition"
            @click="goToSource"
          >
            <ExternalLink class="w-3 h-3" />
            <span>前往原文</span>
          </button>
        </div>
      </div>

      <button
        v-if="archiveStore.lightboxItems.length > 1"
        type="button"
        class="fixed right-4 top-1/2 -translate-y-1/2 w-10 h-10 rounded-full bg-white/10 text-white hover:bg-white/20 flex items-center justify-center z-10"
        aria-label="下一张图片"
        @click="archiveStore.stepLightbox(1)"
      >
        <ChevronRight class="w-5 h-5" />
      </button>
    </div>
  </Teleport>
</template>
