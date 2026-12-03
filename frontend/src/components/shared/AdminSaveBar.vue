<script setup lang="ts">
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
</script>

<template>
  <div
    v-if="store.isDirty || store.saveFeedback"
    class="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 w-[min(92vw,560px)] px-4 py-3 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl flex flex-wrap items-center justify-between gap-3 text-xs"
    style="border-radius: var(--skin-radius);"
  >
    <div class="min-w-0 flex-1">
      <span v-if="store.saveFeedback" :class="store.saveFeedback.type === 'ok' ? 'text-emerald-500' : 'text-red-500'">
        {{ store.saveFeedback.text }}
      </span>
      <span v-else class="text-[var(--skin-muted)]">
        存在未保存的配置改动（修订号 <span class="font-mono">{{ store.revision || "-" }}</span>）
      </span>
    </div>
    <div v-if="store.isDirty" class="flex items-center gap-2 shrink-0">
      <button
        type="button"
        class="px-3 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
        style="border-radius: var(--skin-radius-sm);"
        :disabled="store.saving"
        @click="store.discardChanges()"
      >
        放弃
      </button>
      <button
        type="button"
        class="px-4 py-1.5 text-white font-medium disabled:opacity-60"
        style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
        :disabled="store.saving"
        @click="store.saveConfig()"
      >
        {{ store.saving ? "保存中..." : "保存并热重载" }}
      </button>
    </div>
  </div>
</template>
