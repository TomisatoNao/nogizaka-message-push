<script setup lang="ts">
import { onBeforeUnmount, onMounted, watch } from "vue";
import { useRoute, useRouter, type LocationQuery } from "vue-router";
import type { ArchiveSection } from "@/core/stores/archive";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";
import { archiveSection } from "@/core/utils/archiveNavigation";
import { mountSakamichiEngine } from "./sakamichiEngine.js";
import triSlashUrl from "./assets/tri-slash.svg";
import heroCardsUrl from "./assets/hero-cards.svg";

const PERSIST_QUERY_KEYS = ["__proto", "__scenario", "__role", "skin", "preview_theme"] as const;

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const skinStore = useSkinStore();
let unmountEngine: (() => void) | null = null;
let engineNavigate: ((sec: ArchiveSection) => void) | null = null;
let currentSection: ArchiveSection = archiveSection(route.query.section);

function syncSectionToRoute(sec: ArchiveSection) {
  currentSection = sec;
  const rawSection = route.query.section;
  const currentUrlSec = archiveSection(rawSection);
  const needsHomeCleanup = sec === "home" && rawSection !== undefined;
  if (currentUrlSec === sec && !needsHomeCleanup) {
    return;
  }
  const nextQuery: LocationQuery = {};
  for (const key of PERSIST_QUERY_KEYS) {
    if (route.query[key] !== undefined) {
      nextQuery[key] = route.query[key];
    }
  }
  if (sec !== "home") {
    nextQuery.section = sec;
  }
  void router.push({ path: "/archive", query: nextQuery });
}

watch(
  () => route.query.section,
  (raw) => {
    const next = archiveSection(raw);
    if (next !== currentSection) {
      currentSection = next;
      engineNavigate?.(next);
    }
  },
);

onMounted(() => {
  currentSection = archiveSection(route.query.section);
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
      onSectionChange(sec) {
        syncSectionToRoute(sec);
      },
      registerNavigate(fn) {
        engineNavigate = fn;
      },
      initialAuth: authStore.loaded
        ? {
            user: authStore.user,
            auth_enabled: authStore.authEnabled,
            capabilities: authStore.capabilities,
            isAdmin: authStore.isAdmin,
          }
        : null,
    },
  );
});

onBeforeUnmount(() => {
  engineNavigate = null;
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
