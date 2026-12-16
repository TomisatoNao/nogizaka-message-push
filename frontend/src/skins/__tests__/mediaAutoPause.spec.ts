// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nextTick } from "vue";
import { mount } from "@vue/test-utils";
import AudioPlayerBar from "@/components/shared/AudioPlayerBar.vue";

const here = dirname(fileURLToPath(import.meta.url));
const sakamichiEngineSource: string = readFileSync(resolve(here, "../sakamichi/sakamichiEngine.js"), "utf-8");

type IntersectionCallback = (entries: Partial<IntersectionObserverEntry>[]) => void;

describe("Message media auto-pause & mutual exclusion", () => {
  let observerCallbacks: Array<{ cb: IntersectionCallback; targets: Element[]; disconnect: ReturnType<typeof vi.fn> }> = [];
  let origIntersectionObserver: typeof IntersectionObserver | undefined;
  let origHiddenDescriptor: PropertyDescriptor | undefined;

  beforeEach(() => {
    observerCallbacks = [];
    origIntersectionObserver = globalThis.IntersectionObserver;
    class MockIntersectionObserver {
      private cb: IntersectionCallback;
      private targets: Element[] = [];
      disconnect = vi.fn();
      constructor(cb: IntersectionCallback) {
        this.cb = cb;
        observerCallbacks.push({ cb, targets: this.targets, disconnect: this.disconnect });
      }
      observe = vi.fn((el: Element) => {
        this.targets.push(el);
      });
      unobserve = vi.fn();
      takeRecords = vi.fn(() => []);
      root = null;
      rootMargin = "";
      thresholds = [0, 0.25];
    }
    vi.stubGlobal("IntersectionObserver", MockIntersectionObserver);
    origHiddenDescriptor = Object.getOwnPropertyDescriptor(document, "hidden");
  });

  afterEach(() => {
    if (origIntersectionObserver) {
      vi.stubGlobal("IntersectionObserver", origIntersectionObserver);
    } else {
      vi.unstubAllGlobals();
    }
    if (origHiddenDescriptor) {
      Object.defineProperty(document, "hidden", origHiddenDescriptor);
    }
    document.body.innerHTML = "";
    vi.restoreAllMocks();
  });

  function mockPlayableMedia(el: HTMLMediaElement) {
    let isPaused = true;
    Object.defineProperty(el, "paused", {
      configurable: true,
      get: () => isPaused,
    });
    el.play = vi.fn(() => {
      isPaused = false;
      el.dispatchEvent(new Event("play"));
      return Promise.resolve();
    });
    el.pause = vi.fn(() => {
      if (!isPaused) {
        isPaused = true;
        el.dispatchEvent(new Event("pause"));
      }
    });
    return { setPaused: (v: boolean) => { isPaused = v; } };
  }

  it("pauses AudioPlayerBar when scrolled below 25% visibility, hidden, or blurred", async () => {
    const wrapper = mount(AudioPlayerBar, {
      props: { src: "/media/voice.m4a", label: "Member Voice" },
      attachTo: document.body,
    });
    const audioEl = wrapper.get("audio").element as HTMLAudioElement;
    mockPlayableMedia(audioEl);

    await wrapper.get("button").trigger("click");
    expect(audioEl.paused).toBe(false);
    expect(wrapper.get("button").attributes("aria-label")).toBe("暂停语音");

    // 1. Scrolled below threshold -> pause
    expect(observerCallbacks.length).toBeGreaterThan(0);
    const { cb, targets } = observerCallbacks[0];
    cb([{ target: targets[0], isIntersecting: true, intersectionRatio: 0.1 }]);
    await nextTick();
    expect(audioEl.pause).toHaveBeenCalledTimes(1);
    expect(audioEl.paused).toBe(true);
    expect(wrapper.get("button").attributes("aria-label")).toBe("播放语音");

    // 2. Resume then trigger document visibilitychange (hidden)
    await wrapper.get("button").trigger("click");
    expect(audioEl.paused).toBe(false);
    Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
    document.dispatchEvent(new Event("visibilitychange"));
    await nextTick();
    expect(audioEl.pause).toHaveBeenCalledTimes(2);
    expect(audioEl.paused).toBe(true);
    expect(wrapper.get("button").attributes("aria-label")).toBe("播放语音");

    // 3. Resume then trigger window blur
    Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
    await wrapper.get("button").trigger("click");
    expect(audioEl.paused).toBe(false);
    window.dispatchEvent(new Event("blur"));
    await nextTick();
    expect(audioEl.pause).toHaveBeenCalledTimes(3);
    expect(audioEl.paused).toBe(true);
    expect(wrapper.get("button").attributes("aria-label")).toBe("播放语音");

    wrapper.unmount();
  });

  it("pauses other active video/audio elements when AudioPlayerBar starts playing", async () => {
    const otherVideo = document.createElement("video");
    mockPlayableMedia(otherVideo);
    document.body.appendChild(otherVideo);
    await otherVideo.play();
    expect(otherVideo.paused).toBe(false);

    const wrapper = mount(AudioPlayerBar, {
      props: { src: "/media/voice2.m4a", label: "Voice 2" },
      attachTo: document.body,
    });
    const audioEl = wrapper.get("audio").element as HTMLAudioElement;
    mockPlayableMedia(audioEl);

    await wrapper.get("button").trigger("click");
    expect(otherVideo.pause).toHaveBeenCalledTimes(1);
    expect(otherVideo.paused).toBe(true);
    expect(audioEl.paused).toBe(false);

    wrapper.unmount();
  });

  it("enforces message-stream video & audio auto-pause and mutual exclusion in sakamichiEngine", () => {
    expect(sakamichiEngineSource).toContain("MEDIA_VISIBILITY_THRESHOLD = 0.25");
    expect(sakamichiEngineSource).toContain("function observeMessageMedia(media)");
    expect(sakamichiEngineSource).toContain("function pauseAllActiveMedia(except = null");
    expect(sakamichiEngineSource).toContain("function isMediaInFullscreenOrPiP(media)");
    expect(sakamichiEngineSource).toContain('trackDoc("visibilitychange"');
    expect(sakamichiEngineSource).toContain('trackWin("pagehide"');
    expect(sakamichiEngineSource).toContain('trackWin("blur"');
    expect(sakamichiEngineSource).toMatch(/querySelectorAll\("\.msg-list video, \.msg-list audio"\)/);
    expect(sakamichiEngineSource).toMatch(/function openLightbox[\s\S]*?pauseAllActiveMedia/);
    expect(sakamichiEngineSource).toMatch(/function openBlogById[\s\S]*?pauseAllActiveMedia/);
    expect(sakamichiEngineSource).toMatch(/function navigate[\s\S]*?pauseAllActiveMedia[\s\S]*?clearMediaObservers/);
    expect(sakamichiEngineSource).toMatch(/unmountSakamichiEngine[\s\S]*?pauseAllActiveMedia[\s\S]*?clearMediaObservers/);
  });
});
