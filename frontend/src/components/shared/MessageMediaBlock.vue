<script setup lang="ts">
import { computed } from "vue";
import { RefreshCw } from "lucide-vue-next";
import AudioPlayerBar from "@/components/shared/AudioPlayerBar.vue";
import { useArchiveStore, type ArchiveMessageItem } from "@/core/stores/archive";

const props = defineProps<{
  msg: ArchiveMessageItem;
}>();

const store = useArchiveStore();

const mediaUrl = computed(() => props.msg.media_url || props.msg.file || "");
const kind = computed<"audio" | "video" | "image" | "none">(() => {
  const url = mediaUrl.value.toLowerCase();
  const t = (props.msg.type || "").toLowerCase();
  if (!url) return "none";
  if (t === "voice" || t === "audio" || /\.(m4a|mp3|ogg|wav)(\?|$)/.test(url)) return "audio";
  if (t === "video" || /\.(mp4|mov|webm)(\?|$)/.test(url)) return "video";
  return "image";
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

  <video
    v-else-if="kind === 'video'"
    :src="mediaUrl"
    controls
    playsinline
    preload="metadata"
    class="block max-w-full w-auto h-auto max-h-[560px] border border-[var(--skin-border)]"
    style="border-radius: var(--skin-radius-sm);"
  />

  <img
    v-else-if="kind === 'image'"
    :src="mediaUrl"
    :alt="msg.member"
    loading="lazy"
    decoding="async"
    class="block max-w-full w-auto h-auto max-h-[600px] object-contain cursor-zoom-in border border-[var(--skin-border)]"
    style="border-radius: var(--skin-radius-sm);"
    @click="store.openLightbox([{ url: mediaUrl, member: msg.member, published_at: msg.published_at }], 0)"
  />
</template>
