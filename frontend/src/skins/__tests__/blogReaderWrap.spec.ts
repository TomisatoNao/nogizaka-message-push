// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const SAKAMICHI_CSS: string = readFileSync(
  resolve(here, "../sakamichi/styles/sakamichi.css"),
  "utf-8",
);
const ARCHIVE_SHELL_VUE: string = readFileSync(
  resolve(here, "../sakamichi/SakamichiArchiveShell.vue"),
  "utf-8",
);
const ARCHIVE_ENGINE_JS: string = readFileSync(
  resolve(here, "../sakamichi/sakamichiEngine.js"),
  "utf-8",
);

describe("blog reader mobile wrapping contracts", () => {
  it("enforces horizontal overflow containment and arbitrary URL wrapping in sakamichi.css", () => {
    const modalBodyBlock = SAKAMICHI_CSS.split('html[data-skin="sakamichi"] .modal-body {')[1]?.split("}")[0] || "";
    expect(modalBodyBlock).toContain("overflow-x: hidden;");
    expect(modalBodyBlock).toContain("overflow-wrap: anywhere;");
    expect(modalBodyBlock).toContain("word-break: break-word;");
    expect(SAKAMICHI_CSS).toContain(
      'html[data-skin="sakamichi"] .modal-body :is(div, p, span, em, strong, a, li, blockquote, pre, code, center)',
    );
    expect(SAKAMICHI_CSS).toContain('html[data-skin="sakamichi"] .modal-body a {');
    expect(SAKAMICHI_CSS).toContain("word-break: break-all;");
  });

  it("renders the current sakamichi blog reader body with overflow containment", () => {
    expect(ARCHIVE_SHELL_VUE).toContain('<div id="bmBody" class="modal-body" />');
    expect(ARCHIVE_ENGINE_JS).toContain('const body = document.getElementById("bmBody");');
    expect(ARCHIVE_ENGINE_JS).toContain("body.innerHTML = renderedHtml;");
  });
});
