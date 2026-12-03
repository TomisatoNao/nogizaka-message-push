<script setup lang="ts">
import { RouterLink, useRoute } from "vue-router";
import SkinSwitcher from "@/components/shared/SkinSwitcher.vue";

const route = useRoute();
</script>

<template>
  <div class="min-h-screen bg-[var(--skin-bg)] text-[var(--skin-text)] flex flex-col text-xs">
    <header class="min-h-11 px-3 py-1.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface)] flex flex-wrap items-center justify-between gap-2">
      <div class="flex items-center gap-1.5 font-mono min-w-0 truncate">
        <span class="font-semibold" style="color: var(--skin-accent);">sakamichi</span>
        <span class="text-[var(--skin-muted)]">/</span>
        <span>{{ route.path.startsWith("/admin") ? "console" : "archive" }}</span>
        <span class="text-[var(--skin-muted)]">/</span>
        <span>v2</span>
      </div>
      <div class="flex items-center gap-2">
        <a href="/archive" class="px-2 py-1 border border-[var(--skin-border)] rounded text-[var(--skin-muted)] hover:text-[var(--skin-text)]">
          legacy ↗
        </a>
        <SkinSwitcher />
      </div>
    </header>

    <div class="flex-1 grid grid-cols-1 md:grid-cols-12">
      <aside class="md:col-span-3 lg:col-span-2 border-b md:border-b-0 md:border-r border-[var(--skin-border)] bg-[var(--skin-surface-2)] p-3 space-y-4">
        <div class="space-y-1">
          <div class="text-[10px] uppercase tracking-wider text-[var(--skin-muted)] px-2 pb-1">Workspace</div>
          <RouterLink
            to="/archive"
            class="block px-2 py-1.5 rounded transition"
            :class="route.path.startsWith('/archive') ? 'font-semibold bg-[var(--skin-surface)] border border-[var(--skin-border)]' : 'text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          >
            Inbox · 归档站
          </RouterLink>
          <RouterLink
            to="/admin"
            class="block px-2 py-1.5 rounded transition"
            :class="route.path.startsWith('/admin') ? 'font-semibold bg-[var(--skin-surface)] border border-[var(--skin-border)]' : 'text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          >
            Console · 管理台
          </RouterLink>
        </div>
        <div class="space-y-1">
          <div class="text-[10px] uppercase tracking-wider text-[var(--skin-muted)] px-2 pb-1">Groups</div>
          <div class="px-2 py-1 flex items-center gap-2"><span class="w-2 h-2 rounded-full bg-saka-nogizaka"></span>乃木坂46</div>
          <div class="px-2 py-1 flex items-center gap-2"><span class="w-2 h-2 rounded-full bg-saka-sakurazaka"></span>櫻坂46</div>
          <div class="px-2 py-1 flex items-center gap-2"><span class="w-2 h-2 rounded-full bg-saka-hinatazaka"></span>日向坂46</div>
        </div>
      </aside>
      <main class="md:col-span-9 lg:col-span-10 p-4">
        <slot />
      </main>
    </div>
  </div>
</template>
