<script setup lang="ts">
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
</script>

<template>
  <div
    v-if="store.isDirty || store.saveFeedback"
    class="fixed left-1/2 -translate-x-1/2 z-40 w-[min(94vw,760px)] px-4 py-2.5 border bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-xl flex flex-wrap items-center justify-between gap-3 text-xs transition"
    style="border-radius: var(--skin-radius); bottom: calc(0.75rem + env(safe-area-inset-bottom, 0px));"
    :class="store.isDirty ? 'border-[var(--skin-accent)] ring-1 ring-[var(--skin-accent)]' : 'border-[var(--skin-border)]'"
  >
    <div class="min-w-0 flex-1">
      <span v-if="store.saveFeedback" :class="store.saveFeedback.type === 'ok' ? 'text-emerald-500 font-medium' : 'text-rose-500 font-medium'">
        {{ store.saveFeedback.text }}
      </span>
      <span v-else class="text-[var(--skin-accent)] font-medium">
        存在未保存的配置改动（修订号 <span class="font-mono">{{ store.revision ? store.revision.slice(0, 8) : "-" }}</span>）
      </span>
    </div>
    <div v-if="store.isDirty" class="w-full sm:w-auto flex items-center gap-2 shrink-0">
      <button
        type="button"
        class="flex-1 sm:flex-none min-h-[40px] sm:min-h-0 px-3 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)] disabled:opacity-50"
        style="border-radius: var(--skin-radius-sm);"
        :disabled="store.saving"
        @click="store.discardChanges()"
      >
        放弃修改<span class="hidden sm:inline">并重新载入</span>
      </button>
      <button
        type="button"
        class="flex-1 sm:flex-none min-h-[40px] sm:min-h-0 px-4 py-1.5 text-white font-medium disabled:opacity-45 transition"
        style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
        :disabled="store.saving"
        @click="store.saveConfig()"
      >
        {{ store.saving ? "保存中..." : "保存并热重载" }}
      </button>
    </div>
    <button
      v-else
      type="button"
      class="px-2.5 py-1 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)] shrink-0"
      style="border-radius: var(--skin-radius-sm);"
      @click="store.saveFeedback = null"
    >
      关闭
    </button>
  </div>
</template>
