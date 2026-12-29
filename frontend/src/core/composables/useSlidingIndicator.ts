import { nextTick, onBeforeUnmount, onMounted, ref, watch, type Ref } from "vue";

export interface SlidingIndicatorStyle {
  transform: string;
  width: string;
  height?: string;
  opacity: string;
}

/**
 * Tracks the currently active child button inside a single- or multi-row tab/pill bar
 * and outputs GPU-composited transform + width (+ height in pill mode) values.
 */
export function useSlidingIndicator(
  containerRef: Ref<HTMLElement | null>,
  activeSource: () => unknown,
  options?: {
    activeSelector?: string;
    insetX?: number;
    mode?: "pill" | "underline";
  },
) {
  const activeSelector = options?.activeSelector ?? ".active, [aria-selected='true'], [aria-pressed='true']";
  const insetX = options?.insetX ?? 0;
  const mode = options?.mode ?? "pill";

  const style = ref<SlidingIndicatorStyle>({
    transform: mode === "pill" ? "translate3d(0px, 0px, 0)" : "translateX(0px)",
    width: "0px",
    ...(mode === "pill" ? { height: "0px" } : {}),
    opacity: "0",
  });
  const ready = ref(false);

  let resizeObserver: ResizeObserver | null = null;

  function measure() {
    const container = containerRef.value;
    if (!container) {
      style.value = { ...style.value, width: "0px", opacity: "0" };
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
    const x = Math.round((aRect.left - cRect.left + container.scrollLeft + insetX) * 10) / 10;
    const y = Math.round((aRect.top - cRect.top + container.scrollTop) * 10) / 10;
    const w = Math.round(Math.max(0, aRect.width - insetX * 2) * 10) / 10;
    const h = Math.round(Math.max(0, aRect.height) * 10) / 10;
    style.value =
      mode === "pill"
        ? {
            transform: `translate3d(${x}px, ${y}px, 0)`,
            width: `${w}px`,
            height: `${h}px`,
            opacity: "1",
          }
        : {
            transform: `translateX(${x}px)`,
            width: `${w}px`,
            opacity: "1",
          };
    if (!ready.value) {
      requestAnimationFrame(() => {
        ready.value = true;
      });
    }
  }

  function connectObserver(el: HTMLElement | null) {
    resizeObserver?.disconnect();
    resizeObserver = null;
    if (el && typeof ResizeObserver !== "undefined") {
      resizeObserver = new ResizeObserver(measure);
      resizeObserver.observe(el);
    }
  }

  function scheduleMeasure() {
    void nextTick(() => {
      requestAnimationFrame(measure);
    });
  }

  watch(activeSource, scheduleMeasure, { flush: "post" });
  watch(
    containerRef,
    (el) => {
      connectObserver(el);
      scheduleMeasure();
    },
    { flush: "post" },
  );

  onMounted(() => {
    connectObserver(containerRef.value);
    scheduleMeasure();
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
