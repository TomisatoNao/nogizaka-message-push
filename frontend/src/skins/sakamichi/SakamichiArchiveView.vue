<script setup lang="ts">
import { onBeforeUnmount, onMounted } from "vue";
import { useSkinStore } from "@/core/stores/skin";
import { mountSakamichiEngine } from "./sakamichiEngine.js";
import triSlashUrl from "./assets/tri-slash.svg";
import heroCardsUrl from "./assets/hero-cards.svg";

const skinStore = useSkinStore();
let unmountEngine: (() => void) | null = null;

onMounted(() => {
  unmountEngine = mountSakamichiEngine(
    {
      triSlash: triSlashUrl,
      heroCards: heroCardsUrl,
    },
    {
      onThemeChange(next) {
        if (skinStore.colorScheme !== next) {
          skinStore.setColorScheme(next);
        }
      },
    },
  );
});

onBeforeUnmount(() => {
  if (unmountEngine) {
    unmountEngine();
    unmountEngine = null;
  }
});
</script>

<template>
  <!-- Content is rendered directly into #appMain inside SakamichiArchiveShell for exact 1:1 DOM parity -->
  <span class="hidden" data-sakamichi-engine-mounted="1" />
</template>
