<script setup lang="ts">
import { RouterLink, useRoute } from "vue-router";
import SkinSwitcher from "@/components/shared/SkinSwitcher.vue";

const route = useRoute();
</script>

<template>
  <div
    class="min-h-screen text-[var(--skin-text)] p-4 sm:p-6 space-y-6"
    style="
      background:
        radial-gradient(640px circle at 12% 8%, rgba(167, 139, 250, 0.28), transparent 55%),
        radial-gradient(560px circle at 88% 10%, rgba(56, 189, 248, 0.24), transparent 55%),
        radial-gradient(560px circle at 52% 92%, rgba(244, 114, 182, 0.18), transparent 55%),
        var(--skin-bg);
    "
  >
    <header
      class="max-w-5xl mx-auto rounded-full px-4 py-2 border border-[var(--skin-border)] flex flex-wrap items-center justify-between gap-3 shadow-lg"
      style="background: var(--skin-surface); backdrop-filter: blur(22px) saturate(1.4);"
    >
      <div class="flex items-center gap-2.5 pl-1">
        <span class="w-8 h-8 rounded-full bg-gradient-to-br from-violet-500 to-sky-400 text-white text-xs font-bold flex items-center justify-center shadow">
          坂
        </span>
        <span class="font-semibold text-sm">坂道空间 · V2</span>
      </div>
      <nav class="flex items-center gap-1 text-xs">
        <RouterLink
          to="/archive"
          class="px-3.5 py-1.5 rounded-full transition"
          :class="route.path.startsWith('/archive') ? 'bg-[var(--skin-accent)] text-white font-medium shadow-sm' : 'text-[var(--skin-muted)] hover:opacity-80'"
        >
          归档站
        </RouterLink>
        <RouterLink
          to="/admin"
          class="px-3.5 py-1.5 rounded-full transition"
          :class="route.path.startsWith('/admin') ? 'bg-[var(--skin-accent)] text-white font-medium shadow-sm' : 'text-[var(--skin-muted)] hover:opacity-80'"
        >
          系统偏好
        </RouterLink>
        <a href="/archive" class="px-3 py-1.5 rounded-full text-[var(--skin-muted)] hover:opacity-80">旧版 ↗</a>
      </nav>
      <SkinSwitcher />
    </header>

    <main class="max-w-6xl mx-auto">
      <slot />
    </main>
  </div>
</template>
