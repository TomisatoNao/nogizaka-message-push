<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Pause, Play } from "lucide-vue-next";

const props = withDefaults(
  defineProps<{
    src: string;
    ariaLabel?: string;
    accent?: string;
    barCount?: number;
  }>(),
  {
    ariaLabel: "语音消息",
    accent: "var(--skin-accent)",
    barCount: 28,
  },
);

const emit = defineEmits<{
  play: [event: Event];
  error: [event: Event];
}>();

const audioRef = ref<HTMLAudioElement | null>(null);
const trackRef = ref<HTMLElement | null>(null);
const isPlaying = ref(false);
const hasError = ref(false);
const currentTime = ref(0);
const duration = ref(0);
let scrubbing = false;

const bars = computed(() => {
  let hash = 2166136261;
  const seed = String(props.src || "voice");
  for (let i = 0; i < seed.length; i += 1) {
    hash ^= seed.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return Array.from({ length: props.barCount }, (_, i) => {
    const x = Math.sin((hash >>> 0) * 0.0001 + i * 0.72) * 0.5 + 0.5;
    const y = Math.cos(i * 0.37 + (hash & 15)) * 0.35 + 0.65;
    const h = Math.round(24 + x * y * 70);
    return {
      height: `${h}%`,
      delay: `${(i % 6) * 75}ms`,
    };
  });
});

const progressRatio = computed(() => {
  if (!Number.isFinite(duration.value) || duration.value <= 0) return 0;
  return Math.min(1, Math.max(0, currentTime.value / duration.value));
});

const passedCount = computed(() => Math.round(progressRatio.value * bars.value.length));
const progressPct = computed(() => Math.round(progressRatio.value * 100));

function fmtTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const s = Math.floor(sec);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

const timeText = computed(() =>
  duration.value > 0
    ? `${fmtTime(currentTime.value)} / ${fmtTime(duration.value)}`
    : fmtTime(currentTime.value),
);

watch(
  () => props.src,
  () => {
    isPlaying.value = false;
    hasError.value = false;
    currentTime.value = 0;
    duration.value = 0;
  },
);

function togglePlay() {
  const el = audioRef.value;
  if (!el) return;
  if (el.paused) {
    el.play()?.catch(() => {});
  } else {
    el.pause();
  }
}

function handlePlay(event: Event) {
  isPlaying.value = true;
  emit("play", event);
}

function handlePause() {
  isPlaying.value = false;
}

function handleEnded() {
  isPlaying.value = false;
  syncFromAudio();
}

function syncFromAudio() {
  const el = audioRef.value;
  if (!el) return;
  currentTime.value = Number.isFinite(el.currentTime) ? el.currentTime : 0;
  duration.value = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : 0;
}

function handleError(event: Event) {
  hasError.value = true;
  isPlaying.value = false;
  emit("error", event);
}

function seekFromClientX(clientX: number) {
  const track = trackRef.value;
  const el = audioRef.value;
  if (!track || !el) return;
  const rect = track.getBoundingClientRect();
  if (!rect.width) return;
  const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
  if (Number.isFinite(el.duration) && el.duration > 0) {
    el.currentTime = ratio * el.duration;
    currentTime.value = el.currentTime;
  }
}

function onPointerDown(event: PointerEvent) {
  scrubbing = true;
  trackRef.value?.setPointerCapture?.(event.pointerId);
  seekFromClientX(event.clientX);
}

function onPointerMove(event: PointerEvent) {
  if (scrubbing) seekFromClientX(event.clientX);
}

function onPointerUp() {
  scrubbing = false;
}

function onKeydown(event: KeyboardEvent) {
  const el = audioRef.value;
  if (!el || !Number.isFinite(el.duration) || el.duration <= 0) return;
  if (event.key === "ArrowRight") {
    event.preventDefault();
    el.currentTime = Math.min(el.duration, el.currentTime + 5);
    syncFromAudio();
  } else if (event.key === "ArrowLeft") {
    event.preventDefault();
    el.currentTime = Math.max(0, el.currentTime - 5);
    syncFromAudio();
  }
}
</script>

<template>
  <div
    class="vwp-root"
    :class="{ 'is-playing': isPlaying, 'has-error': hasError }"
    :style="{ '--vwp-accent': accent }"
  >
    <div v-if="!hasError" class="vwp-capsule">
      <button
        type="button"
        class="vwp-play"
        :aria-label="isPlaying ? `暂停${ariaLabel}` : `播放${ariaLabel}`"
        @click.stop="togglePlay"
      >
        <Pause v-if="isPlaying" :size="13" fill="currentColor" />
        <Play v-else :size="13" fill="currentColor" class="translate-x-[0.5px]" />
      </button>
      <div
        ref="trackRef"
        class="vwp-track"
        role="slider"
        :aria-label="`${ariaLabel}播放进度`"
        aria-valuemin="0"
        aria-valuemax="100"
        :aria-valuenow="progressPct"
        tabindex="0"
        @pointerdown="onPointerDown"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
        @pointercancel="onPointerUp"
        @keydown="onKeydown"
      >
        <span
          v-for="(bar, idx) in bars"
          :key="idx"
          class="vwp-bar"
          :class="{ 'is-passed': idx < passedCount }"
          :style="{ height: bar.height, animationDelay: bar.delay }"
        />
      </div>
      <span class="vwp-time font-mono tabular-nums">{{ timeText }}</span>
    </div>
    <audio
      ref="audioRef"
      class="vwp-native"
      :src="src"
      :controls="hasError"
      preload="none"
      :aria-label="ariaLabel"
      @play="handlePlay"
      @pause="handlePause"
      @ended="handleEnded"
      @loadedmetadata="syncFromAudio"
      @timeupdate="syncFromAudio"
      @error="handleError"
    />
  </div>
</template>

<style scoped>
.vwp-root {
  position: relative;
  width: 100%;
  margin-top: 8px;
}
.vwp-capsule {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 12px 6px 6px;
  border-radius: 999px;
  border: 1px solid var(--skin-border);
  background: color-mix(in srgb, var(--skin-surface-2, var(--skin-surface)) 86%, transparent);
  box-shadow: inset 0 1px 0 var(--highlight-top, rgba(255, 255, 255, 0.55));
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
.vwp-root.is-playing .vwp-capsule {
  border-color: color-mix(in srgb, var(--vwp-accent) 48%, var(--skin-border));
}
.vwp-play {
  width: 34px;
  height: 34px;
  border: 0;
  border-radius: 999px;
  background: var(--vwp-accent);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: transform 0.22s var(--ease-spring, cubic-bezier(0.34, 1.56, 0.64, 1)), opacity 0.15s ease;
}
.vwp-play:hover {
  opacity: 0.92;
}
.vwp-play:active {
  transform: scale(0.9);
}
.vwp-play:focus-visible,
.vwp-track:focus-visible {
  outline: 2px solid var(--vwp-accent);
  outline-offset: 2px;
}
.vwp-track {
  flex: 1;
  min-width: 0;
  height: 28px;
  display: flex;
  align-items: center;
  gap: 2.5px;
  cursor: pointer;
  touch-action: none;
  padding: 2px 0;
}
.vwp-bar {
  flex: 1 1 0;
  min-width: 2px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--skin-muted) 34%, transparent);
  transform-origin: center;
  transition: background-color 0.14s ease, transform 0.2s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1));
}
.vwp-bar.is-passed {
  background: var(--vwp-accent);
}
@keyframes vwpPulse {
  0%, 100% { transform: scaleY(1); }
  50% { transform: scaleY(0.56); }
}
.vwp-root.is-playing .vwp-bar.is-passed {
  animation: vwpPulse 0.78s ease-in-out infinite;
}
.vwp-time {
  font-size: 11px;
  color: var(--skin-muted);
  white-space: nowrap;
  flex-shrink: 0;
}
.vwp-native {
  position: absolute;
  width: 1px;
  height: 1px;
  opacity: 0;
  pointer-events: none;
}
.vwp-root.has-error .vwp-native {
  position: static;
  width: 100%;
  height: 40px;
  opacity: 1;
  pointer-events: auto;
}
@media (max-width: 640px) {
  .vwp-play {
    width: 38px;
    height: 38px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .vwp-play,
  .vwp-bar,
  .vwp-capsule,
  .vwp-root.is-playing .vwp-bar.is-passed {
    transition: none !important;
    animation: none !important;
  }
}
</style>
