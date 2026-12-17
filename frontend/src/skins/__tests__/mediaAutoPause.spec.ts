// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const sakamichiEngineSource: string = readFileSync(resolve(here, "../sakamichi/sakamichiEngine.js"), "utf-8");

describe("Message media auto-pause & mutual exclusion", () => {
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
