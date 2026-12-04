<script setup lang="ts">
import { useRoute, RouterLink } from "vue-router";
import SkinSlot from "@/skins/SkinSlot.vue";
import { useSkinStore } from "@/core/stores/skin";

const route = useRoute();
const skinStore = useSkinStore();
</script>

<template>
  <SkinSlot name="ArchiveShell">
    <div class="sk-404-card sk-card py-16 px-6 my-6 text-center space-y-5 max-w-lg mx-auto border border-[var(--skin-border)] bg-[var(--skin-surface)]" style="border-radius: var(--skin-radius);">
      <div class="text-xs font-mono tracking-[0.25em] uppercase text-[var(--skin-muted)]">
        EDITION 404 · PAGE NOT FOUND
      </div>
      <h2 class="text-3xl font-normal" style="font-family: var(--skin-serif);">
        未找到该归档页面
      </h2>
      <p class="text-xs text-[var(--skin-muted)] leading-relaxed">
        请求的路径 <code class="px-1.5 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono">{{ route.fullPath }}</code> 不存在或已迁移。
      </p>
      <div class="flex flex-wrap items-center justify-center gap-3 pt-2 text-xs">
        <a
          v-if="skinStore.activeThemeItem?.type === 'spa' && !skinStore.previewThemeId"
          href="/v2/archive"
          class="px-4 py-2 text-white font-medium hover:opacity-90 transition"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
        >
          返回归档首页
        </a>
        <RouterLink
          v-else
          to="/archive"
          class="px-4 py-2 text-white font-medium hover:opacity-90 transition"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
        >
          返回归档首页
        </RouterLink>
        <RouterLink
          to="/admin"
          class="px-4 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-text)] transition"
          style="border-radius: var(--skin-radius-sm);"
        >
          前往管理编目
        </RouterLink>
        <a
          href="/archive"
          class="px-4 py-2 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)] transition"
          style="border-radius: var(--skin-radius-sm);"
        >
          打开旧版归档 ↗
        </a>
      </div>
    </div>
  </SkinSlot>
</template>
