<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from "vue";
import { X } from "lucide-vue-next";

const props = withDefaults(
  defineProps<{
    open: boolean;
    title?: string;
    subtitle?: string;
    size?: "sm" | "md" | "lg" | "xl";
    closeOnBackdrop?: boolean;
    labelledBy?: string;
    zClass?: string;
    panelClass?: string;
  }>(),
  {
    title: "",
    subtitle: "",
    size: "md",
    closeOnBackdrop: true,
    labelledBy: undefined,
    zClass: "z-50",
    panelClass: "",
  },
);

const emit = defineEmits<{
  (e: "close"): void;
}>();

const titleId = computed(
  () => props.labelledBy || `sk-modal-title-${Math.random().toString(36).slice(2, 8)}`,
);

const maxWidthClass = computed(() => {
  switch (props.size) {
    case "sm":
      return "sm:max-w-md";
    case "lg":
      return "sm:max-w-2xl";
    case "xl":
      return "sm:max-w-4xl";
    default:
      return "sm:max-w-xl";
  }
});

let prevFocused: HTMLElement | null = null;
let prevOverflow = "";

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && props.open) {
    e.stopPropagation();
    emit("close");
  }
}

function onBackdropClick() {
  if (props.closeOnBackdrop) {
    emit("close");
  }
}

function lockScrollAndListen() {
  if (typeof document === "undefined") return;
  prevFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  prevOverflow = document.body.style.overflow;
  document.body.style.overflow = "hidden";
  document.addEventListener("keydown", onKeydown);
}

function unlockScrollAndRestore() {
  if (typeof document === "undefined") return;
  document.removeEventListener("keydown", onKeydown);
  document.body.style.overflow = prevOverflow;
  if (prevFocused && typeof prevFocused.focus === "function") {
    try {
      prevFocused.focus();
    } catch {
      // ignore focus restoration failures on unmounted nodes
    }
  }
  prevFocused = null;
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      lockScrollAndListen();
    } else {
      unlockScrollAndRestore();
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  if (props.open) {
    unlockScrollAndRestore();
  }
});
</script>

<template>
  <Teleport to="body">
    <Transition name="sk-modal">
      <div
        v-if="open"
        class="fixed inset-0 flex items-end sm:items-center justify-center sm:p-4 bg-black/55 backdrop-blur-[2px]"
        :class="zClass"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="title || labelledBy ? titleId : undefined"
        @click.self="onBackdropClick"
      >
        <div
          class="sk-modal-panel w-full max-h-[92dvh] sm:max-h-[88dvh] flex flex-col overflow-hidden bg-[var(--skin-surface)] text-[var(--skin-text)] border border-[var(--skin-border)] rounded-t-2xl sm:rounded-skin shadow-2xl pb-[env(safe-area-inset-bottom,0px)] sm:pb-0"
          :class="[maxWidthClass, panelClass]"
        >
          <slot name="header">
            <header
              v-if="title || subtitle"
              class="shrink-0 flex items-start justify-between gap-3 px-5 py-4 border-b border-[var(--skin-border)]"
            >
              <div class="min-w-0">
                <h3 :id="titleId" class="text-sm sm:text-[15px] font-semibold leading-snug text-[var(--skin-text)]">
                  {{ title }}
                </h3>
                <p v-if="subtitle" class="mt-0.5 text-xs text-[var(--skin-muted)]">
                  {{ subtitle }}
                </p>
              </div>
              <button
                type="button"
                class="shrink-0 inline-flex items-center justify-center min-h-[36px] min-w-[36px] rounded-skin-sm border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition"
                aria-label="关闭弹窗"
                @click="emit('close')"
              >
                <X :size="16" />
              </button>
            </header>
          </slot>

          <div class="flex-1 min-h-0 overflow-y-auto overscroll-contain">
            <slot />
          </div>

          <footer
            v-if="$slots.footer"
            class="shrink-0 px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface)] flex flex-wrap items-center justify-end gap-2"
          >
            <slot name="footer" />
          </footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.sk-modal-enter-active,
.sk-modal-leave-active {
  transition: opacity 0.18s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1));
}
.sk-modal-enter-active .sk-modal-panel,
.sk-modal-leave-active .sk-modal-panel {
  transition: transform 0.24s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1)), opacity 0.18s ease;
}
.sk-modal-enter-from,
.sk-modal-leave-to {
  opacity: 0;
}
.sk-modal-enter-from .sk-modal-panel,
.sk-modal-leave-to .sk-modal-panel {
  opacity: 0;
  transform: translateY(14px) scale(0.98);
}

@media (prefers-reduced-motion: reduce) {
  .sk-modal-enter-active,
  .sk-modal-leave-active,
  .sk-modal-enter-active .sk-modal-panel,
  .sk-modal-leave-active .sk-modal-panel {
    transition-duration: 0.01ms !important;
  }
}
</style>
