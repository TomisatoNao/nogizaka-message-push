<script setup lang="ts">
import { Moon, Sun } from "lucide-vue-next";
import AuthUserMenu from "@/components/shared/AuthUserMenu.vue";
import { useSkinStore } from "@/core/stores/skin";

const skinStore = useSkinStore();
</script>

<template>
  <div class="inline-flex items-center gap-1.5 text-xs">
    <button
      v-if="skinStore.activePlugin.supportsLightMode"
      type="button"
      class="inline-flex items-center justify-center p-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:opacity-85 transition"
      style="border-radius: var(--skin-radius-sm);"
      aria-label="切换浅色或深色主题"
      @click="skinStore.toggleColorScheme()"
    >
      <Sun v-if="skinStore.colorScheme === 'dark'" class="w-3.5 h-3.5" />
      <Moon v-else class="w-3.5 h-3.5" />
    </button>

    <AuthUserMenu />
  </div>
</template>
