// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const sakamichiEngineSource: string = readFileSync(resolve(here, "../sakamichi/sakamichiEngine.js"), "utf-8");
const sakamichiCssSource: string = readFileSync(resolve(here, "../sakamichi/styles/sakamichi.css"), "utf-8");

describe("Message photo Direction A gallery polish", () => {
  it("wraps message photos in msg-photo-stage with zoom, download, fade-in, and shared triggerFileDownload", () => {
    expect(sakamichiEngineSource).toContain("const ICO_DOWNLOAD");
    expect(sakamichiEngineSource.match(/function triggerFileDownload\(url, filename\)/g)).toHaveLength(1);
    expect(sakamichiEngineSource).toContain('class="msg-photo-stage"');
    expect(sakamichiEngineSource).toContain('class="msg-photo-pill"');
    expect(sakamichiEngineSource).toContain("data-msg-zoom=");
    expect(sakamichiEngineSource).toContain("data-msg-dl=");
    expect(sakamichiEngineSource).toContain('img.classList.add("is-loaded")');
  });

  it("styles hairline inset border, hover-only reveal, 560px landscape allowance, and mobile tight fit", () => {
    expect(sakamichiCssSource).toContain('html[data-skin="sakamichi"] .msg-photo-stage');
    expect(sakamichiCssSource).toContain("max-width: min(100%, 560px);");
    expect(sakamichiCssSource).toContain('html[data-skin="sakamichi"] .msg-photo-stage::after');
    expect(sakamichiCssSource).toContain('html[data-skin="sakamichi"] .msg-photo-pill');
    expect(sakamichiCssSource).toContain("@media (hover: hover) and (pointer: fine)");
    expect(sakamichiCssSource).toContain('html[data-skin="sakamichi"] .msg-photo-pill { display: none; }');
  });
});
