// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import VoiceWavePlayer from "@/components/shared/VoiceWavePlayer.vue";
import AdminArchiveTasksPanel from "@/components/shared/AdminArchiveTasksPanel.vue";
import AiScenarioRouter from "@/components/shared/AiScenarioRouter.vue";
import LoginView from "@/views/LoginView.vue";
import router from "@/router";
import { useAdminStore } from "@/core/stores/admin";

const here = dirname(fileURLToPath(import.meta.url));
const sakamichiEngineSrc: string = readFileSync(
  resolve(here, "../../../skins/sakamichi/sakamichiEngine.js"),
  "utf-8",
);
const sakamichiAdminCss: string = readFileSync(
  resolve(here, "../../../skins/sakamichi/styles/sakamichi-admin.css"),
  "utf-8",
);
const sakamichiArchiveCss: string = readFileSync(
  resolve(here, "../../../skins/sakamichi/styles/sakamichi.css"),
  "utf-8",
);
const useSlidingIndicatorSrc: string = readFileSync(
  resolve(here, "../../../core/composables/useSlidingIndicator.ts"),
  "utf-8",
);
const aiScenarioRouterSrc: string = readFileSync(
  resolve(here, "../AiScenarioRouter.vue"),
  "utf-8",
);
const adminChannelsManagerSrc: string = readFileSync(
  resolve(here, "../AdminChannelsManager.vue"),
  "utf-8",
);
const recapDetailsSrc: string = readFileSync(
  resolve(here, "../RecapDetailsDialog.vue"),
  "utf-8",
);
const recapMentionsSrc: string = readFileSync(
  resolve(here, "../RecapMentionsDialog.vue"),
  "utf-8",
);

describe("UI micro-interaction upgrades", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("VoiceWavePlayer renders 28 waveform bars, emits play/error, and supports keyboard seek", async () => {
    const wrapper = mount(VoiceWavePlayer, {
      props: { src: "/api/archive/media/test/voice.m4a", ariaLabel: "测试语音" },
    });

    expect(wrapper.findAll(".vwp-bar")).toHaveLength(28);
    const audio = wrapper.find("audio");
    await audio.trigger("play");
    expect(wrapper.emitted("play")).toHaveLength(1);
    expect(wrapper.classes()).toContain("is-playing");

    Object.defineProperty(audio.element, "duration", { value: 40, configurable: true });
    Object.defineProperty(audio.element, "currentTime", { value: 10, writable: true, configurable: true });
    await audio.trigger("timeupdate");
    expect(wrapper.text()).toContain("0:10 / 0:40");

    await wrapper.find(".vwp-track").trigger("keydown", { key: "ArrowRight" });
    expect((audio.element as HTMLAudioElement).currentTime).toBe(15);

    await audio.trigger("error");
    expect(wrapper.emitted("error")).toHaveLength(1);
    expect(wrapper.classes()).toContain("has-error");
  });

  it("AdminArchiveTasksPanel renders animated progress bars for tasks", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            ok: true,
            tasks: [
              {
                id: "task-1",
                kind: "message_backfill",
                status: "running",
                done: 15,
                total: 30,
                failure_count: 0,
              },
              {
                id: "task-2",
                kind: "blog_backfill",
                status: "completed",
                done: 10,
                total: 10,
                failure_count: 0,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      ),
    );

    const wrapper = mount(AdminArchiveTasksPanel);
    await flushPromises();
    const bars = wrapper.findAll("[data-testid='archive-task-progress']");
    expect(bars).toHaveLength(2);
    expect(bars[0].html()).toContain("scaleX(0.500)");
    expect(bars[1].html()).toContain("scaleX(1.000)");
  });

  it("AiScenarioRouter mounts @dnd-kit/vue sortable items with touch drag grip", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [
        {
          id: "gemini",
          name: "Gemini",
          preset: "gemini",
          protocol: "gemini",
          base_url: "https://generativelanguage.googleapis.com",
          auth_mode: "api_key",
          enabled: true,
        },
      ],
      ai_routes: {
        message: [
          { provider_id: "gemini", model: "gemini-a", enabled: true },
          { provider_id: "gemini", model: "gemini-b", enabled: true },
        ],
      },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ ok: true, presets: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    const wrapper = mount(AiScenarioRouter);
    await flushPromises();
    const grip = wrapper.find("button[aria-label='拖拽排序']");
    expect(grip.exists()).toBe(true);
    expect(grip.classes()).toContain("touch-none");
    expect(wrapper.find("[data-testid='ai-route-item-0']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='ai-route-item-1']").exists()).toBe(true);
  });

  it("LoginView renders stacked zero-CLS submit button and re-triggers shake on error", async () => {
    const wrapper = mount(LoginView, {
      global: { plugins: [router] },
    });
    await flushPromises();
    expect(wrapper.findAll(".sk-auth-submit-layer")).toHaveLength(2);
    await wrapper.find("form").trigger("submit.prevent");
    expect(wrapper.find(".sk-auth-error").text()).toContain("请输入用户名和密码");
  });

  it("uses GPU scaleX progress bar, lightbox slide classes, dialog starting-style, and global spring switches", () => {
    expect(sakamichiEngineSrc).toContain("fillEl.style.transform = `scaleX(");
    expect(sakamichiEngineSrc).toContain("is-slide-next");
    expect(sakamichiEngineSrc).toContain("is-slide-prev");
    expect(sakamichiAdminCss).toContain("sk-admin-subtab-slider");
    expect(sakamichiAdminCss).toContain('input[type="checkbox"]:not(.sr-only):not(.sk-checkbox-plain)');
    expect(sakamichiAdminCss).toContain(".sk-theme-card:hover");
    expect(recapDetailsSrc).toContain("<VoiceWavePlayer");
    expect(recapDetailsSrc).toContain("@starting-style");
    expect(recapMentionsSrc).toContain("@starting-style");
  });

  it("prioritizes explicit voice message type before .mp4 extension and keeps mobile vinyl+waveform on one row", () => {
    expect(sakamichiEngineSrc).toContain('const isExplicitVoice = mtype === "voice" || mtype === "audio";');
    expect(sakamichiEngineSrc).toContain('const isExplicitVideo = mtype === "video" || mtype === "movie";');
    expect(sakamichiEngineSrc.indexOf("isExplicitVoice")).toBeLessThan(
      sakamichiEngineSrc.indexOf("isExplicitVideo"),
    );
    const mobileIdx = sakamichiArchiveCss.indexOf("@media (max-width: 560px)");
    expect(mobileIdx).toBeGreaterThan(-1);
    const mobileBlock = sakamichiArchiveCss.slice(mobileIdx, mobileIdx + 2600);
    expect(mobileBlock).toContain("grid-template-columns: auto minmax(0, 1fr);");
    expect(mobileBlock).toMatch(/\.voice-deck-head\s*\{[^}]*grid-column:\s*1\s*\/\s*-1;[^}]*grid-row:\s*1;/s);
    expect(mobileBlock).toMatch(/\.voice-vinyl-stage\s*\{[^}]*grid-column:\s*1;[^}]*grid-row:\s*2;/s);
    expect(mobileBlock).toMatch(/\.voice-wave-player\s*\{[^}]*grid-column:\s*2;[^}]*grid-row:\s*2;/s);
  });

  it("tracks 2D wrapped pill indicators and prevents flex-wrap shrink-0 clipping in AiScenarioRouter", () => {
    expect(useSlidingIndicatorSrc).toContain("translate3d(");
    expect(useSlidingIndicatorSrc).toContain("height: `${h}px`");
    expect(useSlidingIndicatorSrc).toContain("watch(\n    containerRef,");
    expect(aiScenarioRouterSrc).not.toMatch(/flex-wrap\s+items-center\s+gap-1\.5\s+shrink-0/);
    expect(adminChannelsManagerSrc).not.toMatch(/flex-wrap\s+items-center\s+gap-1\.5\s+shrink-0/);
    expect(aiScenarioRouterSrc).toMatch(
      /:data-testid="`ai-route-thinking-\$\{idx\}`"[\s\S]{0,220}class="w-auto max-w-full/,
    );
  });

  it("uses persistent archive filter shells, partial content slots, and mobile spring pills", () => {
    for (const fnName of [
      "ensureGalleryShell",
      "ensureMessagesShell",
      "ensureBlogsShell",
      "ensureLettersShell",
      "updateHomeGalleryCarousel",
      "syncVisibleSpringCapsules",
      "renderSlotSkeleton",
    ]) {
      expect(sakamichiEngineSrc).toContain(fnName);
    }
    expect(sakamichiEngineSrc).not.toContain("if (window.innerWidth > 768) {\n      requestAnimationFrame(() => {\n        syncSpringCapsule");
    expect(sakamichiEngineSrc).not.toContain("if (window.innerWidth > 768) syncSpringCapsule(strip, false);");
    expect(sakamichiEngineSrc).toContain('document.getElementById("galSourceStrip")');
    expect(sakamichiEngineSrc).toContain('document.getElementById("galLayoutSeg")');
    expect(sakamichiEngineSrc).toContain('document.getElementById("blogGroupStrip")');
    expect(sakamichiEngineSrc).toContain('document.getElementById("msgTypeStrip")');
    expect(sakamichiArchiveCss).not.toContain(
      ".filter-chip-strip-5 .spring-pill-bg {\n    display: none !important;\n  }",
    );
    expect(sakamichiArchiveCss).toContain(".filter-chip-strip-3.has-spring-pill > .chip-btn.active");
    expect(sakamichiArchiveCss).toContain(".gal-layout-seg.has-spring-pill > .chip-btn.active");
    expect(sakamichiArchiveCss).toContain(".is-slot-loading");
  });
});
