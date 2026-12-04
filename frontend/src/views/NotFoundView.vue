<script setup lang="ts">
import { useRoute, RouterLink } from "vue-router";
import SkinSlot from "@/skins/SkinSlot.vue";
import { useAuthStore } from "@/core/stores/auth";

const route = useRoute();
const authStore = useAuthStore();
</script>

<template>
  <SkinSlot name="ArchiveShell">
    <div
      class="sk-404-card sk-card py-14 px-6 my-8 text-center space-y-5 max-w-lg mx-auto border border-[var(--skin-border)] bg-[var(--skin-surface)]"
      style="border-radius: var(--skin-radius);"
    >
      <div class="inline-flex items-center justify-center">
        <svg class="w-10 h-8" viewBox="0 0 36 28" fill="none" aria-hidden="true">
          <polygon points="8,3 14,3 8,25 2,25" fill="#7c4fb5" />
          <polygon points="17,3 23,3 17,25 11,25" fill="#e57ba5" />
          <polygon points="26,3 32,3 26,25 20,25" fill="#4aaee0" />
        </svg>
      </div>
      <div class="text-xs font-mono tracking-[0.22em] uppercase text-[var(--skin-muted)]">
        404 · PAGE NOT FOUND
      </div>
      <h2 class="text-2xl font-bold tracking-tight">
        未找到该归档页面
      </h2>
      <p class="text-xs text-[var(--skin-muted)] leading-relaxed">
        请求的路径
        <code
          class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono break-all"
          style="border-radius: 6px;"
        >{{ route.fullPath }}</code>
        不存在或已迁移。
      </p>
      <div class="flex flex-wrap items-center justify-center gap-3 pt-2 text-xs">
        <RouterLink
          to="/archive"
          class="px-5 py-2.5 text-white font-medium hover:opacity-90 transition"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
        >
          返回归档首页
        </RouterLink>
        <RouterLink
          v-if="authStore.isAdmin"
          to="/admin"
          class="px-5 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] transition"
          style="border-radius: var(--skin-radius-sm);"
        >
          前往管理后台
        </RouterLink>
      </div>
    </div>
  </SkinSlot>
</template>
