<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { Play, Pause } from "lucide-vue-next";

defineProps<{
  src: string;
  label?: string;
}>();

const rootEl = ref<HTMLElement | null>(null);
const audioRef = ref<HTMLAudioElement | null>(null);
const playing = ref(false);
const progress = ref(0);
const durationText = ref("0:00");
let observer: IntersectionObserver | null = null;

function formatTime(sec: number): string {
  if (!Number.isFinite(sec) || sec <= 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

function pauseIfPlaying() {
  const el = audioRef.value;
  if (el && !el.paused) {
    try {
      el.pause();
    } catch {
      // ignore pause rejection during unmount/navigation
    }
  }
  playing.value = false;
}

function onPlay() {
  playing.value = true;
  const self = audioRef.value;
  if (!self || typeof document === "undefined") return;
  document.querySelectorAll("video, audio").forEach((node) => {
    const media = node as HTMLMediaElement;
    if (media !== self && !media.paused) {
      media.pause();
    }
  });
}

function onPause() {
  playing.value = false;
}

function onVisibilityChange() {
  if (document.hidden) pauseIfPlaying();
}

async function toggle() {
  const el = audioRef.value;
  if (!el) return;
  if (playing.value) {
    el.pause();
    playing.value = false;
  } else {
    try {
      await el.play();
      playing.value = true;
    } catch {
      playing.value = false;
    }
  }
}

function onTimeUpdate() {
  const el = audioRef.value;
  if (!el || !el.duration) return;
  progress.value = (el.currentTime / el.duration) * 100;
  durationText.value = formatTime(el.duration - el.currentTime);
}

function onLoadedMetadata() {
  const el = audioRef.value;
  if (el) durationText.value = formatTime(el.duration);
}

onMounted(() => {
  if (typeof window === "undefined") return;
  document.addEventListener("visibilitychange", onVisibilityChange);
  window.addEventListener("blur", pauseIfPlaying);
  window.addEventListener("pagehide", pauseIfPlaying);
  if (rootEl.value && typeof IntersectionObserver !== "undefined") {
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
    observer.observe(rootEl.value);
  }
});

onBeforeUnmount(() => {
  if (typeof window !== "undefined") {
    document.removeEventListener("visibilitychange", onVisibilityChange);
    window.removeEventListener("blur", pauseIfPlaying);
    window.removeEventListener("pagehide", pauseIfPlaying);
  }
  if (observer) {
    observer.disconnect();
    observer = null;
  }
  pauseIfPlaying();
});
</script>

<template>
  <div
    ref="rootEl"
    class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center gap-3 text-xs"
    style="border-radius: var(--skin-radius-sm);"
  >
    <audio
      ref="audioRef"
      :src="src"
      preload="metadata"
      @play="onPlay"
      @pause="onPause"
      @timeupdate="onTimeUpdate"
      @loadedmetadata="onLoadedMetadata"
      @ended="playing = false; progress = 0"
    />
    <button
      type="button"
      class="w-7 h-7 rounded-full flex items-center justify-center text-white shrink-0"
      style="background: var(--skin-accent);"
      :aria-label="playing ? '暂停语音' : '播放语音'"
      @click="toggle"
    >
      <Pause v-if="playing" class="w-3.5 h-3.5" />
      <Play v-else class="w-3.5 h-3.5" />
    </button>
    <div class="flex-1 min-w-0 space-y-1">
      <div v-if="label" class="truncate text-[11px] text-[var(--skin-muted)]">{{ label }}</div>
      <div class="h-1.5 w-full rounded-full overflow-hidden bg-[var(--skin-border)]">
        <div class="h-full rounded-full transition-all" :style="{ width: `${progress}%`, background: 'var(--skin-accent)' }"></div>
      </div>
    </div>
    <span class="font-mono text-[11px] text-[var(--skin-muted)] shrink-0">{{ durationText }}</span>
  </div>
</template>
