<script setup lang="ts">
import { useToastStore } from "@/core/stores/toast";

const toast = useToastStore();
</script>

<template>
  <Teleport to="body">
    <div
      class="fixed top-20 left-1/2 -translate-x-1/2 z-[120] flex flex-col items-center gap-2 pointer-events-none px-4 w-full max-w-md"
      aria-live="polite"
    >
      <TransitionGroup name="sk-toast">
        <div
          v-for="item in toast.items"
          :key="item.id"
          class="pointer-events-auto px-4 py-2.5 text-xs font-medium shadow-lg border backdrop-blur-md flex items-center gap-2 cursor-pointer max-w-full"
          style="border-radius: 999px;"
          :class="{
            'bg-[var(--skin-surface)]/95 text-[var(--skin-text)] border-[var(--skin-border)]': item.type === 'info',
            'bg-emerald-600 text-white border-emerald-500/40': item.type === 'success',
            'bg-rose-600 text-white border-rose-500/40': item.type === 'error',
          }"
          @click="toast.dismiss(item.id)"
        >
          <span class="truncate">{{ item.text }}</span>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<style scoped>
.sk-toast-enter-active,
.sk-toast-leave-active {
  transition: all 0.2s ease;
}
.sk-toast-enter-from,
.sk-toast-leave-to {
  opacity: 0;
  transform: translateY(-8px) scale(0.96);
}
</style>
