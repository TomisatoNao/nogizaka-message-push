import { nextTick, onBeforeUnmount, onMounted, ref, watch, type Ref } from "vue";

export interface SlidingIndicatorStyle {
  transform: string;
  width: string;
  opacity: string;
}

/**
 * Tracks the currently active child button inside a horizontal tab/pill bar
 * and outputs GPU-composited transform + width values for a sliding indicator.
 */
export function useSlidingIndicator(
  containerRef: Ref<HTMLElement | null>,
  activeSource: () => unknown,
  options?: {
    activeSelector?: string;
    insetX?: number;
  },
) {
  const activeSelector = options?.activeSelector ?? ".active, [aria-selected='true'], [aria-pressed='true']";
  const insetX = options?.insetX ?? 0;

  const style = ref<SlidingIndicatorStyle>({
    transform: "translateX(0px)",
    width: "0px",
    opacity: "0",
  });
  const ready = ref(false);

  let resizeObserver: ResizeObserver | null = null;

  function measure() {
    const container = containerRef.value;
    if (!container) {
      style.value = { transform: "translateX(0px)", width: "0px", opacity: "0" };
      return;
    }
    const activeEl = container.querySelector<HTMLElement>(activeSelector);
    if (!activeEl) {
      style.value = { ...style.value, opacity: "0" };
      return;
    }
    const cRect = container.getBoundingClientRect();
    const aRect = activeEl.getBoundingClientRect();
    if (aRect.width === 0 || cRect.width === 0) {
      style.value = { ...style.value, opacity: "0" };
      return;
    }
    const x = aRect.left - cRect.left + container.scrollLeft + insetX;
    const w = Math.max(0, aRect.width - insetX * 2);
    style.value = {
      transform: `translateX(${Math.round(x * 10) / 10}px)`,
      width: `${Math.round(w * 10) / 10}px`,
      opacity: "1",
    };
    if (!ready.value) {
      requestAnimationFrame(() => {
        ready.value = true;
      });
    }
  }

  function scheduleMeasure() {
    void nextTick(() => {
      requestAnimationFrame(measure);
    });
  }

  watch(activeSource, scheduleMeasure, { flush: "post" });

  onMounted(() => {
    scheduleMeasure();
    if (typeof ResizeObserver !== "undefined" && containerRef.value) {
      resizeObserver = new ResizeObserver(measure);
      resizeObserver.observe(containerRef.value);
    }
    if (typeof window !== "undefined") {
      window.addEventListener("resize", measure, { passive: true });
    }
    if (typeof document !== "undefined" && "fonts" in document) {
      void document.fonts.ready.then(measure).catch(() => {});
    }
  });

  onBeforeUnmount(() => {
    resizeObserver?.disconnect();
    resizeObserver = null;
    if (typeof window !== "undefined") {
      window.removeEventListener("resize", measure);
    }
  });

  return { indicatorStyle: style, indicatorReady: ready, refreshIndicator: scheduleMeasure };
}
