<script setup lang="ts">
import { RouterLink } from "vue-router";
import { Moon, Sun, Palette } from "lucide-vue-next";
import AuthUserMenu from "@/components/shared/AuthUserMenu.vue";
import { useSkinStore } from "@/core/stores/skin";
import { useAuthStore } from "@/core/stores/auth";

const skinStore = useSkinStore();
const authStore = useAuthStore();
</script>

<template>
  <div class="inline-flex items-center gap-1.5 text-xs">
    <RouterLink
      v-if="authStore.isAdmin && skinStore.currentSurface !== 'admin'"
      to="/admin?tab=themes"
      class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:opacity-85 transition"
      style="border-radius: var(--skin-radius-sm);"
      title="前往后台管理全站主题"
    >
      <Palette class="w-3.5 h-3.5" />
      <span class="hidden sm:inline">主题管理</span>
    </RouterLink>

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
