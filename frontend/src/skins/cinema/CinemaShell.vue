<script setup lang="ts">
import { RouterLink, useRoute } from "vue-router";
import { Film, SlidersHorizontal, ArrowUpRight } from "lucide-vue-next";
import SkinSwitcher from "@/components/shared/SkinSwitcher.vue";

const route = useRoute();
</script>

<template>
  <div
    class="min-h-screen text-[var(--skin-text)] flex"
    style="
      background:
        radial-gradient(720px circle at 50% -10%, rgba(192, 132, 252, 0.20), transparent 60%),
        var(--skin-bg);
    "
  >
    <aside class="w-16 border-r border-[var(--skin-border)] bg-black/50 py-5 flex flex-col items-center justify-between shrink-0">
      <div class="flex flex-col items-center gap-4">
        <div class="w-9 h-9 rounded-xl bg-gradient-to-tr from-fuchsia-500 to-violet-500 text-white text-xs font-bold flex items-center justify-center shadow-lg">
          坂
        </div>
        <RouterLink
          to="/archive"
          class="w-10 h-10 rounded-xl flex items-center justify-center transition"
          :class="route.path.startsWith('/archive') ? 'bg-white/15 text-white' : 'text-[var(--skin-muted)] hover:bg-white/5'"
          title="归档展厅"
        >
          <Film class="w-4 h-4" />
        </RouterLink>
        <RouterLink
          to="/admin"
          class="w-10 h-10 rounded-xl flex items-center justify-center transition"
          :class="route.path.startsWith('/admin') ? 'bg-white/15 text-white' : 'text-[var(--skin-muted)] hover:bg-white/5'"
          title="暗房监控"
        >
          <SlidersHorizontal class="w-4 h-4" />
        </RouterLink>
      </div>
      <a href="/archive" class="w-10 h-10 rounded-xl flex items-center justify-center text-[var(--skin-muted)] hover:bg-white/5" title="返回旧版">
        <ArrowUpRight class="w-4 h-4" />
      </a>
    </aside>

    <div class="flex-1 min-w-0 flex flex-col">
      <header class="h-14 px-6 border-b border-[var(--skin-border)] flex items-center justify-between">
        <span class="text-xs font-mono tracking-widest uppercase text-[var(--skin-muted)]">
          {{ route.path.startsWith("/admin") ? "MISSION CONTROL · 暗房监控中心" : "CINEMA GALLERY · 沉浸展厅" }}
        </span>
        <SkinSwitcher />
      </header>
      <main class="flex-1 p-6">
        <slot />
      </main>
    </div>
  </div>
</template>
