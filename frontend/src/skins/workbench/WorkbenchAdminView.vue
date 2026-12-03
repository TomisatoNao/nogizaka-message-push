<script setup lang="ts">
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
</script>

<template>
  <div class="space-y-3 text-xs">
    <div class="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--skin-border)] font-mono">
      <span>
        STATUS: <strong class="text-emerald-400">{{ store.health?.startup_state || "READY" }}</strong>
        · VER: {{ store.health?.version || "local" }}
        · REV: {{ store.revision || "-" }}
      </span>
      <button
        type="button"
        class="px-2.5 py-1 rounded border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:opacity-85"
        @click="store.loadOverview()"
      >
        RELOAD
      </button>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 border border-[var(--skin-border)] rounded overflow-hidden">
      <!-- Left Channel Delivery Matrix -->
      <div class="lg:col-span-8 lg:border-r border-[var(--skin-border)] overflow-x-auto">
        <div class="px-3 py-2 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-between font-mono text-[11px]">
          <span class="font-semibold">Channel Delivery Matrix</span>
          <span class="text-[var(--skin-muted)]">{{ store.channels.length }} routes</span>
        </div>
        <table class="w-full text-left border-collapse">
          <thead>
            <tr class="border-b border-[var(--skin-border)] text-[10px] text-[var(--skin-muted)] font-mono">
              <th class="py-2 px-3">TARGET</th>
              <th class="py-2 px-3">PROTOCOL</th>
              <th class="py-2 px-3">SUBS</th>
              <th class="py-2 px-3 text-right">STATE</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[var(--skin-border)]">
            <tr v-for="c in store.channels" :key="c.id" class="hover:bg-[var(--skin-surface-2)]">
              <td class="py-2 px-3 font-medium">{{ c.name }}</td>
              <td class="py-2 px-3 font-mono text-[var(--skin-muted)]">{{ c.protocol }}</td>
              <td class="py-2 px-3 font-mono text-[var(--skin-muted)]">{{ c.subscriptions.join(", ") || "-" }}</td>
              <td class="py-2 px-3 text-right whitespace-nowrap space-x-1.5">
                <button
                  type="button"
                  class="px-2 py-0.5 rounded font-mono text-[10px] border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
                  @click="store.openSubFilter(c.id)"
                >
                  SUBS
                </button>
                <button
                  type="button"
                  class="px-2 py-0.5 rounded font-mono text-[10px] border"
                  :class="c.enabled ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30' : 'text-[var(--skin-muted)] border-[var(--skin-border)]'"
                  @click="store.toggleChannelPreview(c.id)"
                >
                  {{ c.enabled ? "ENABLED" : "PAUSED" }}
                </button>
              </td>
            </tr>
            <tr v-if="!store.channels.length">
              <td colspan="4" class="py-6 text-center font-mono text-[var(--skin-muted)]">NO ROUTES</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Right Live Terminal Stream -->
      <div class="lg:col-span-4 bg-[var(--skin-surface-2)] p-3 font-mono text-[11px] space-y-1.5">
        <div class="text-[var(--skin-muted)] pb-1 border-b border-[var(--skin-border)]">LIVE STREAM · sakamichi-push</div>
        <div v-for="(line, i) in store.recentLogs" :key="i" class="text-[var(--skin-muted)] break-all leading-snug">
          {{ line }}
        </div>
        <div v-if="!store.recentLogs.length" class="text-[var(--skin-muted)] opacity-75">
          [INFO] Waiting for /api/logs stream...
        </div>
      </div>
    </div>
  </div>
</template>
