<script setup lang="ts">
import { onBeforeUnmount, onMounted, watch } from "vue";

const props = withDefaults(
  defineProps<{
    open: boolean;
    title: string;
    showReset?: boolean;
  }>(),
  {
    showReset: true,
  },
);

const emit = defineEmits<{
  (e: "close"): void;
  (e: "reset"): void;
}>();

let prevBodyOverflow = "";
let locked = false;

function lockBody(shouldLock: boolean) {
  if (typeof document === "undefined") return;
  if (shouldLock && !locked) {
    prevBodyOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    locked = true;
  } else if (!shouldLock && locked) {
    document.body.style.overflow = prevBodyOverflow;
    locked = false;
  }
}

watch(
  () => props.open,
  (val) => {
    lockBody(val);
  },
  { immediate: true },
);

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && props.open) {
    emit("close");
  }
}

onMounted(() => window.addEventListener("keydown", onKeydown));
onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
  lockBody(false);
});
</script>

<template>
  <Teleport to="body">
    <Transition name="sheet-fade">
      <div
        v-if="open"
        class="md:hidden fixed inset-0 z-[60] bg-black/50 flex items-end justify-center"
        role="dialog"
        aria-modal="true"
        :aria-label="title"
        @click.self="emit('close')"
      >
        <div
          class="sheet-panel w-full max-h-[80vh] flex flex-col bg-[var(--skin-surface)] text-[var(--skin-text)] border-t border-[var(--skin-border)] rounded-t-xl shadow-2xl overflow-hidden"
        >
          <!-- Drag Handle -->
          <div class="pt-2.5 pb-1 flex justify-center shrink-0">
            <span class="w-9 h-1 rounded-full bg-[var(--skin-border)]" aria-hidden="true" />
          </div>

          <!-- Unified Header: Title + Reset / Done -->
          <div class="flex items-center justify-between gap-2 px-4 pb-2.5 border-b border-[var(--skin-border)] shrink-0">
            <span class="text-sm font-semibold">{{ title }}</span>
            <div class="flex items-center gap-1">
              <button
                v-if="showReset"
                type="button"
                class="min-h-[36px] px-2.5 py-1 text-xs text-[var(--skin-muted)] hover:text-[var(--skin-text)] transition"
                @click="emit('reset')"
              >
                重置
              </button>
              <button
                type="button"
                class="min-h-[36px] px-3 py-1 text-xs font-medium text-[var(--skin-accent)] hover:opacity-80 transition"
                @click="emit('close')"
              >
                完成
              </button>
            </div>
          </div>

          <!-- Scrollable Content Area with safe-area bottom padding -->
          <div
            class="flex-1 overflow-y-auto px-4 pt-3.5 space-y-4 text-xs"
            style="padding-bottom: calc(20px + env(safe-area-inset-bottom, 0px)); -webkit-overflow-scrolling: touch;"
          >
            <slot />
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.sheet-fade-enter-active,
.sheet-fade-leave-active {
  transition: opacity 0.2s ease;
}
.sheet-fade-enter-active .sheet-panel,
.sheet-fade-leave-active .sheet-panel {
  transition: transform 0.22s ease;
}
.sheet-fade-enter-from,
.sheet-fade-leave-to {
  opacity: 0;
}
.sheet-fade-enter-from .sheet-panel,
.sheet-fade-leave-to .sheet-panel {
  transform: translateY(100%);
}
</style>
