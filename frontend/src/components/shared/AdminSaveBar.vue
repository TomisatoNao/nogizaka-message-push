<script setup lang="ts">
import { Check, Loader2 } from "lucide-vue-next";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
</script>

<template>
  <Transition name="sk-bar-slide">
    <div
      v-if="store.isDirty || store.saveFeedback"
      class="fixed left-1/2 -translate-x-1/2 z-40 w-[min(94vw,760px)] px-4 py-2.5 border bg-[var(--skin-surface)] text-[var(--skin-text)] flex flex-wrap items-center justify-between gap-3 text-xs transition"
      style="border-radius: var(--skin-radius); bottom: calc(0.75rem + env(safe-area-inset-bottom, 0px)); box-shadow: var(--shadow-elevated); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);"
      :class="store.isDirty ? 'border-[var(--skin-accent)] ring-1 ring-[var(--skin-accent)]' : 'border-[var(--skin-border)]'"
    >
      <div class="min-w-0 flex-1">
        <span v-if="store.saveFeedback" class="inline-flex items-center gap-1.5" :class="store.saveFeedback.type === 'ok' ? 'text-emerald-500 font-medium' : 'text-rose-500 font-medium'">
          <Check v-if="store.saveFeedback.type === 'ok'" class="w-3.5 h-3.5 shrink-0" />
          <span>{{ store.saveFeedback.text }}</span>
        </span>
        <span v-else class="text-[var(--skin-accent)] font-medium">
          存在未保存的配置改动（修订号 <span class="font-mono tabular-nums">{{ store.revision ? store.revision.slice(0, 8) : "-" }}</span>）
        </span>
      </div>
      <div v-if="store.isDirty" class="w-full sm:w-auto flex items-center gap-2 shrink-0">
        <button
          type="button"
          class="flex-1 sm:flex-none min-h-[40px] sm:min-h-0 px-3 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)] disabled:opacity-50 transition"
          style="border-radius: var(--skin-radius-sm);"
          :disabled="store.saving"
          @click="store.discardChanges()"
        >
          放弃修改<span class="hidden sm:inline">并重新载入</span>
        </button>
        <button
          type="button"
          class="flex-1 sm:flex-none min-h-[40px] sm:min-h-0 min-w-[116px] px-4 py-1.5 text-white font-medium disabled:opacity-65 inline-grid place-items-center transition active:scale-[0.97]"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
          :disabled="store.saving"
          @click="store.saveConfig()"
        >
          <span
            class="col-start-1 row-start-1 inline-flex items-center gap-1.5 transition-all duration-200"
            :class="store.saving ? 'opacity-100 scale-100' : 'opacity-0 scale-90 pointer-events-none'"
            :aria-hidden="!store.saving"
          >
            <Loader2 class="w-3.5 h-3.5 animate-spin" />
            <span>保存中…</span>
          </span>
          <span
            class="col-start-1 row-start-1 inline-flex items-center gap-1.5 transition-all duration-200"
            :class="store.saving ? 'opacity-0 scale-90 pointer-events-none' : 'opacity-100 scale-100'"
          >
            保存并热重载
          </span>
        </button>
      </div>
      <button
        v-else
        type="button"
        class="px-2.5 py-1 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)] shrink-0 transition"
        style="border-radius: var(--skin-radius-sm);"
        @click="store.saveFeedback = null"
      >
        关闭
      </button>
    </div>
  </Transition>
</template>
