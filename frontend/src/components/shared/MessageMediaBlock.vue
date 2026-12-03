<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Film, ImageOff, RefreshCw } from "lucide-vue-next";
import AudioPlayerBar from "@/components/shared/AudioPlayerBar.vue";
import { useArchiveStore, type ArchiveMessageItem } from "@/core/stores/archive";

const props = defineProps<{
  msg: ArchiveMessageItem;
}>();

const store = useArchiveStore();
const videoEl = ref<HTMLVideoElement | null>(null);
const videoDurationText = ref("");
const videoPlaying = ref(false);
const videoFailed = ref(false);
const imgFailed = ref(false);
let observer: IntersectionObserver | null = null;

const mediaUrl = computed(() => props.msg.media_url || props.msg.file || "");
const videoSrcWithFrame = computed(() => {
  const url = mediaUrl.value;
  if (!url) return "";
  return url.includes("#") ? url : `${url}#t=0.1`;
});
const videoPoster = computed(() => {
  const raw = props.msg as unknown as Record<string, unknown>;
  const p = raw.poster || raw.thumbnail_url || raw.thumb_url || raw.thumb;
  return typeof p === "string" && p.trim() ? p.trim() : undefined;
});
const kind = computed<"audio" | "video" | "image" | "none">(() => {
  const url = mediaUrl.value.toLowerCase();
  const t = (props.msg.type || "").toLowerCase();
  if (!url) return "none";
  if (t === "voice" || t === "audio" || /\.(m4a|mp3|ogg|wav)(\?|$)/.test(url)) return "audio";
  if (t === "video" || /\.(mp4|mov|webm)(\?|$)/.test(url)) return "video";
  return "image";
});

function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "";
  const total = Math.round(seconds);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function onVideoLoadedMetadata() {
  const el = videoEl.value;
  if (el && Number.isFinite(el.duration) && el.duration > 0) {
    videoDurationText.value = formatDuration(el.duration);
  }
}

function pauseIfPlaying() {
  const el = videoEl.value;
  if (el && !el.paused) {
    el.pause();
  }
}

function onVideoPlay() {
  videoPlaying.value = true;
  const self = videoEl.value;
  if (!self || typeof document === "undefined") return;
  document.querySelectorAll("video, audio").forEach((node) => {
    const media = node as HTMLMediaElement;
    if (media !== self && !media.paused) {
      media.pause();
    }
  });
}

function onVideoPause() {
  videoPlaying.value = false;
}

function onVisibilityChange() {
  if (document.hidden) pauseIfPlaying();
}

onMounted(() => {
  if (typeof window === "undefined") return;
  document.addEventListener("visibilitychange", onVisibilityChange);
  window.addEventListener("blur", pauseIfPlaying);
  if (videoEl.value && typeof IntersectionObserver !== "undefined") {
    observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting || entry.intersectionRatio < 0.25) {
            pauseIfPlaying();
          }
        }
      },
      { threshold: [0, 0.25] },
    );
    observer.observe(videoEl.value);
  }
});

onBeforeUnmount(() => {
  if (typeof window !== "undefined") {
    document.removeEventListener("visibilitychange", onVisibilityChange);
    window.removeEventListener("blur", pauseIfPlaying);
  }
  if (observer) {
    observer.disconnect();
    observer = null;
  }
  pauseIfPlaying();
});
</script>

<template>
  <div v-if="msg.download_failed" class="px-3 py-2 border border-amber-500/40 bg-amber-500/10 text-xs flex items-center justify-between gap-2" style="border-radius: var(--skin-radius-sm);">
    <span class="text-amber-500">媒体下载失败</span>
    <button
      type="button"
      class="inline-flex items-center gap-1 px-2 py-1 border border-amber-500/40 text-amber-500 hover:opacity-80"
      style="border-radius: var(--skin-radius-sm);"
      @click="store.retryMediaDownload(msg)"
    >
      <RefreshCw class="w-3 h-3" />
      <span>重试下载</span>
    </button>
  </div>

  <AudioPlayerBar v-else-if="kind === 'audio'" :src="mediaUrl" :label="`${msg.member} · 语音消息`" />

  <div
    v-else-if="kind === 'video'"
    class="relative w-full max-w-[540px] aspect-video bg-[#141312] border border-[var(--skin-border)] overflow-hidden"
    style="border-radius: var(--skin-radius-sm);"
  >
    <div v-if="videoFailed" class="w-full h-full flex flex-col items-center justify-center gap-1.5 text-stone-300 text-xs">
      <Film class="w-6 h-6 opacity-75" />
      <span>视频加载失败</span>
    </div>
    <video
      v-else
      ref="videoEl"
      :src="videoSrcWithFrame"
      :poster="videoPoster"
      controls
      playsinline
      preload="metadata"
      class="w-full h-full object-contain bg-[#141312]"
      @loadedmetadata="onVideoLoadedMetadata"
      @play="onVideoPlay"
      @pause="onVideoPause"
      @ended="onVideoPause"
      @error="videoFailed = true"
    />
    <span
      v-if="videoDurationText && !videoPlaying && !videoFailed"
      class="pointer-events-none absolute top-2 right-2 px-1.5 py-0.5 text-[10px] font-mono tabular-nums bg-black/75 text-white"
      style="border-radius: var(--skin-radius-sm);"
    >
      {{ videoDurationText }}
    </span>
  </div>

  <div
    v-else-if="kind === 'image' && imgFailed"
    class="w-full max-w-[420px] h-40 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-col items-center justify-center gap-1.5 text-xs text-[var(--skin-muted)]"
    style="border-radius: var(--skin-radius-sm);"
  >
    <ImageOff class="w-5 h-5 opacity-70" />
    <span>图片加载失败</span>
  </div>

  <img
    v-else-if="kind === 'image'"
    :src="mediaUrl"
    :alt="msg.member"
    loading="lazy"
    decoding="async"
    class="block max-w-full w-auto h-auto min-h-[120px] max-h-[600px] object-contain cursor-zoom-in border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
    style="border-radius: var(--skin-radius-sm);"
    @error="imgFailed = true"
    @click="store.openLightbox([{ url: mediaUrl, member: msg.member, published_at: msg.published_at }], 0)"
  />
</template>
