<script setup lang="ts">
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
</script>

<template>
  <div class="space-y-8">
    <div class="flex flex-wrap items-baseline justify-between gap-4 border-b border-[var(--skin-border)] pb-3">
      <div class="text-[11px] font-mono tracking-[0.2em] uppercase text-[var(--skin-muted)]">
        EDITION CONTROL · 管理编目（rev: {{ store.revision || "readonly" }}）
      </div>
      <button
        type="button"
        class="px-4 py-1.5 text-xs bg-[var(--skin-text)] text-[var(--skin-bg)] tracking-wider"
        @click="store.loadOverview()"
      >
        刷新状态
      </button>
    </div>

    <div class="grid grid-cols-2 sm:grid-cols-4 border-y border-[var(--skin-border)] divide-x divide-[var(--skin-border)]">
      <div class="py-5 px-4">
        <div class="text-[11px] tracking-widest text-[var(--skin-muted)] uppercase">容器状态</div>
        <div class="text-2xl mt-2" style="font-family: var(--skin-serif);">
          {{ store.health?.startup_state || store.health?.status || "READY" }}
        </div>
      </div>
      <div class="py-5 px-4">
        <div class="text-[11px] tracking-widest text-[var(--skin-muted)] uppercase">运行版本</div>
        <div class="text-xl mt-2 font-mono truncate">{{ store.health?.version || "local" }}</div>
      </div>
      <div class="py-5 px-4">
        <div class="text-[11px] tracking-widest text-[var(--skin-muted)] uppercase">账号池</div>
        <div class="text-2xl mt-2" style="font-family: var(--skin-serif);">{{ store.accountCount }} 个</div>
      </div>
      <div class="py-5 px-4">
        <div class="text-[11px] tracking-widest text-[var(--skin-muted)] uppercase">监控成员</div>
        <div class="text-2xl mt-2" style="font-family: var(--skin-serif);">{{ store.monitorCount }} 位</div>
      </div>
    </div>

    <div>
      <div class="text-[11px] tracking-[0.2em] text-[var(--skin-muted)] uppercase font-mono mb-3">
        CHANNELS · 通道名录（{{ store.channels.length }}）
      </div>
      <div class="divide-y divide-[var(--skin-border)] border-y border-[var(--skin-border)]">
        <div v-for="c in store.channels" :key="c.id" class="py-4 flex items-center justify-between gap-4">
          <div class="min-w-0">
            <div class="text-base truncate" style="font-family: var(--skin-serif);">{{ c.name }}</div>
            <div class="text-xs text-[var(--skin-muted)] font-mono mt-0.5">
              {{ c.protocol }} · {{ c.subscriptions.join(" / ") || "NONE" }}
            </div>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <button
              type="button"
              class="text-xs px-2.5 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
              @click="store.openSubFilter(c.id)"
            >
              订阅
            </button>
            <button
              type="button"
              class="text-xs px-3 py-1.5 border shrink-0 transition"
              :class="c.enabled ? 'border-[var(--skin-text)] bg-[var(--skin-text)] text-[var(--skin-bg)]' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
              @click="store.toggleChannelPreview(c.id)"
            >
              {{ c.enabled ? "已启用" : "已暂停" }}
            </button>
          </div>
        </div>
        <div v-if="!store.channels.length" class="py-6 text-xs text-[var(--skin-muted)]">当前配置未声明推送通道或需管理员登录查看。</div>
      </div>
    </div>
  </div>
</template>
