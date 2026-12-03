<script setup lang="ts">
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
</script>

<template>
  <div class="max-w-4xl mx-auto space-y-5">
    <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
      <div
        class="rounded-[24px] p-5 text-center border border-[var(--skin-border)] shadow-lg"
        style="background: var(--skin-surface); backdrop-filter: blur(22px);"
      >
        <div class="text-xs text-[var(--skin-muted)]">运行健康</div>
        <div class="text-2xl font-bold text-emerald-600 mt-1">
          {{ store.health?.startup_state || "READY" }}
        </div>
        <div class="text-xs text-[var(--skin-muted)] font-mono mt-1">{{ store.health?.version || "v2" }}</div>
      </div>
      <div
        class="rounded-[24px] p-5 text-center border border-[var(--skin-border)] shadow-lg"
        style="background: var(--skin-surface); backdrop-filter: blur(22px);"
      >
        <div class="text-xs text-[var(--skin-muted)]">推送通道</div>
        <div class="text-2xl font-bold mt-1" style="color: var(--skin-accent);">{{ store.channels.length }} 条</div>
        <div class="text-xs text-[var(--skin-muted)] mt-1">Pub/Sub 路由就绪</div>
      </div>
      <div
        class="rounded-[24px] p-5 text-center border border-[var(--skin-border)] shadow-lg"
        style="background: var(--skin-surface); backdrop-filter: blur(22px);"
      >
        <div class="text-xs text-[var(--skin-muted)]">监控成员 / 账号</div>
        <div class="text-2xl font-bold text-sky-600 mt-1">{{ store.monitorCount }} / {{ store.accountCount }}</div>
        <div class="text-xs text-[var(--skin-muted)] font-mono mt-1 truncate">{{ store.revision || "rev" }}</div>
      </div>
    </div>

    <div
      class="rounded-[26px] p-5 border border-[var(--skin-border)] shadow-lg space-y-3"
      style="background: var(--skin-surface); backdrop-filter: blur(22px);"
    >
      <div class="flex items-center justify-between px-1">
        <span class="text-xs font-semibold text-[var(--skin-muted)]">推送通道偏好设置</span>
        <button
          type="button"
          class="px-3 py-1 rounded-full text-xs text-white"
          style="background: var(--skin-accent);"
          @click="store.loadOverview()"
        >
          刷新
        </button>
      </div>
      <div class="space-y-2.5">
        <div
          v-for="c in store.channels"
          :key="c.id"
          class="rounded-2xl px-4 py-3.5 bg-[var(--skin-surface-2)] flex items-center justify-between gap-3 shadow-sm"
        >
          <div class="min-w-0">
            <div class="text-sm font-semibold truncate">{{ c.name }}</div>
            <div class="text-xs text-[var(--skin-muted)] mt-0.5 truncate">
              {{ c.protocol }} · {{ c.subscriptions.join(" · ") || "未订阅" }}
            </div>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <button
              type="button"
              class="px-2.5 py-1 rounded-full text-xs border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]"
              @click="store.openSubFilter(c.id)"
            >
              订阅
            </button>
            <button
              type="button"
              class="w-12 h-7 rounded-full p-0.5 transition flex items-center shrink-0"
              :class="c.enabled ? 'bg-emerald-500 justify-end' : 'bg-slate-400/50 justify-start'"
              :aria-pressed="c.enabled"
              @click="store.toggleChannelPreview(c.id)"
            >
              <span class="w-6 h-6 rounded-full bg-white shadow"></span>
            </button>
          </div>
        </div>
        <div v-if="!store.channels.length" class="py-6 text-center text-xs text-[var(--skin-muted)]">暂无通道配置</div>
      </div>
    </div>
  </div>
</template>
