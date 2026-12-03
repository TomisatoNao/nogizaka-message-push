<script setup lang="ts">
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
</script>

<template>
  <div
    class="fixed bottom-3 left-1/2 -translate-x-1/2 z-40 w-[min(94vw,760px)] px-4 py-2.5 border bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-xl flex flex-wrap items-center justify-between gap-3 text-xs transition"
    style="border-radius: var(--skin-radius);"
    :class="store.isDirty ? 'border-[var(--skin-accent)] ring-1 ring-[var(--skin-accent)]' : 'border-[var(--skin-border)]'"
  >
    <div class="min-w-0 flex-1">
      <span v-if="store.saveFeedback" :class="store.saveFeedback.type === 'ok' ? 'text-emerald-500 font-medium' : 'text-rose-500 font-medium'">
        {{ store.saveFeedback.text }}
      </span>
      <span v-else-if="store.isDirty" class="text-[var(--skin-accent)] font-medium">
        存在未保存的配置改动（修订号 <span class="font-mono">{{ store.revision || "-" }}</span>）
      </span>
      <span v-else class="text-[var(--skin-muted)]">
        当前配置已同步（修订号 <span class="font-mono">{{ store.revision || "-" }}</span>）
      </span>
    </div>
    <div class="flex items-center gap-2 shrink-0">
      <button
        type="button"
        class="px-3 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)] disabled:opacity-50"
        style="border-radius: var(--skin-radius-sm);"
        :disabled="store.saving"
        @click="store.isDirty ? store.discardChanges() : store.loadOverview()"
      >
        {{ store.isDirty ? "放弃修改并重新载入" : "重新载入" }}
      </button>
      <button
        type="button"
        class="px-4 py-1.5 text-white font-medium disabled:opacity-45 transition"
        style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
        :disabled="store.saving || !store.isDirty"
        @click="store.saveConfig()"
      >
        {{ store.saving ? "保存中..." : "保存并热重载" }}
      </button>
    </div>
  </div>
</template>
