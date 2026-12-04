import { defineStore } from "pinia";
import { ref } from "vue";

export type ToastType = "info" | "success" | "error";

export interface ToastItem {
  id: number;
  text: string;
  type: ToastType;
}

let _seq = 1;

export const useToastStore = defineStore("toast", () => {
  const items = ref<ToastItem[]>([]);

  function show(text: string, type: ToastType = "info", durationMs = 3200): void {
    const id = _seq++;
    items.value.push({ id, text, type });
    if (items.value.length > 4) {
      items.value.shift();
    }
    window.setTimeout(() => {
      dismiss(id);
    }, durationMs);
  }

  function dismiss(id: number): void {
    items.value = items.value.filter((t) => t.id !== id);
  }

  return {
    items,
    show,
    info: (text: string, ms = 3200) => show(text, "info", ms),
    success: (text: string, ms = 3200) => show(text, "success", ms),
    error: (text: string, ms = 4200) => show(text, "error", ms),
    dismiss,
  };
});
