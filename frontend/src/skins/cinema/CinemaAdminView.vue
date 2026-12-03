<script setup lang="ts">
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4">
      <div>
        <div class="text-[11px] font-mono tracking-widest text-fuchsia-300">MISSION CONTROL · 生产遥测</div>
        <h2 class="text-2xl font-bold text-white mt-1">节点健康与投递通道</h2>
      </div>
      <div class="flex items-center gap-2">
        <span class="px-3 py-1.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-xs font-mono">
          ● {{ store.health?.startup_state || "READY" }}
        </span>
        <button
          type="button"
          class="px-3 py-1.5 rounded-full bg-white/10 text-xs text-white hover:bg-white/20"
          @click="store.loadOverview()"
        >
          刷新
        </button>
      </div>
    </div>

    <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
      <div
        v-for="c in store.channels"
        :key="c.id"
        class="rounded-2xl p-5 bg-[#12131a] border space-y-4 transition"
        :class="c.enabled ? 'border-fuchsia-500/45' : 'border-white/10'"
      >
        <div class="flex items-center justify-between">
          <span class="text-xs font-mono text-zinc-400">{{ c.protocol }}</span>
          <button
            type="button"
            class="text-xs px-2.5 py-1 rounded-full font-semibold transition"
            :class="c.enabled ? 'bg-fuchsia-500 text-black' : 'bg-white/10 text-zinc-400'"
            @click="store.toggleChannelPreview(c.id)"
          >
            {{ c.enabled ? "LIVE" : "PAUSED" }}
          </button>
        </div>
        <div class="text-base font-semibold text-white truncate">{{ c.name }}</div>
        <div class="flex items-center justify-between gap-2 text-xs font-mono text-zinc-500 pt-2 border-t border-white/10">
          <span class="truncate">{{ c.subscriptions.join(" · ") || "NO SUBSCRIPTIONS" }}</span>
          <button
            type="button"
            class="text-fuchsia-300 hover:underline shrink-0"
            @click="store.openSubFilter(c.id)"
          >
            配置 →
          </button>
        </div>
      </div>
      <div v-if="!store.channels.length" class="col-span-full py-10 text-center text-xs font-mono text-zinc-500">
        NO CHANNELS CONFIGURED
      </div>
    </div>
  </div>
</template>
