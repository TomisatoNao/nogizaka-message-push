<script setup lang="ts">
import { RouterLink, useRoute } from "vue-router";
import SkinSwitcher from "@/components/shared/SkinSwitcher.vue";

const route = useRoute();
</script>

<template>
  <div class="min-h-screen bg-[var(--skin-bg)] text-[var(--skin-text)]">
    <header class="max-w-6xl mx-auto px-6 sm:px-8 pt-7 pb-5 border-b border-[var(--skin-border)]">
      <div class="flex items-center justify-between text-[11px] tracking-[0.2em] uppercase text-[var(--skin-muted)] font-mono">
        <span>SAKAMICHI ARCHIVE JOURNAL · V2</span>
        <a href="/archive" class="hover:underline">返回旧版 ↗</a>
      </div>
      <div class="mt-3 flex flex-wrap items-end justify-between gap-4">
        <h1 class="text-2xl sm:text-3xl font-normal tracking-tight" style="font-family: var(--skin-serif);">
          {{ route.path.startsWith("/admin") ? "运行状态与投递名录" : "坂道通信与博客手账" }}
        </h1>
        <div class="flex flex-wrap items-center gap-5 text-xs">
          <nav class="flex items-center gap-5 tracking-wider">
            <RouterLink
              to="/archive"
              class="pb-1 transition"
              :class="route.path.startsWith('/archive') ? 'border-b border-[var(--skin-text)] font-medium' : 'text-[var(--skin-muted)]'"
            >
              归档站
            </RouterLink>
            <RouterLink
              to="/admin"
              class="pb-1 transition"
              :class="route.path.startsWith('/admin') ? 'border-b border-[var(--skin-text)] font-medium' : 'text-[var(--skin-muted)]'"
            >
              管理编目
            </RouterLink>
          </nav>
          <SkinSwitcher />
        </div>
      </div>
    </header>
    <main class="max-w-6xl mx-auto px-6 sm:px-8 py-8">
      <slot />
    </main>
  </div>
</template>
