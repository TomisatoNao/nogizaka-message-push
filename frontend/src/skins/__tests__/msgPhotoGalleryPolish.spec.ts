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

describe("Message photo Option 1 (full-res) & unified chinless 5px Toploader sleeve", () => {
  it("renders message photos with direct full-resolution mediaUrl inside chinless msg-photo-frame", () => {
    expect(sakamichiEngineSource).toContain('<figure class="msg-photo-frame" data-group="${esc(mGroup)}">');
    expect(sakamichiEngineSource).toContain('<img src="${esc(mediaUrl)}" alt="" loading="lazy" data-msg-img="${idx}" />');
    expect(sakamichiEngineSource).not.toContain("toThumbUrl(mediaUrl)");
    expect(sakamichiEngineSource).not.toContain('class="msg-photo-foot"');
    expect(sakamichiEngineSource).toContain('class="msg-photo-dl-fab"');
    expect(sakamichiEngineSource).toContain('class="toploader-glint"');
    expect(sakamichiEngineSource).toContain('class="toploader-sweep"');
    expect(sakamichiEngineSource.match(/function triggerFileDownload\(url, filename\)/g)).toHaveLength(1);
    expect(sakamichiEngineSource).toContain("data-msg-dl=");
  });

  it("styles unified Toploader sleeve, 568px landscape allowance, floating hover download fab, and mobile hide", () => {
    expect(sakamichiCssSource).toContain('html[data-skin="sakamichi"] .msg-photo-frame');
    expect(sakamichiCssSource).toContain("max-width: min(100%, 568px);");
    expect(sakamichiCssSource).toContain("padding: var(--toploader-pad);");
    expect(sakamichiCssSource).toContain('html[data-skin="sakamichi"] .msg-photo-stage::after');
    expect(sakamichiCssSource).toContain('html[data-skin="sakamichi"] .msg-photo-dl-fab');
    expect(sakamichiCssSource).toContain("@media (hover: hover) and (pointer: fine)");
    expect(sakamichiCssSource).toContain('html[data-skin="sakamichi"] .msg-photo-dl-fab { display: none; }');
  });
});
