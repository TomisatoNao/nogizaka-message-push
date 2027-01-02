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

describe("blog reader and overlay modal scroll lock contracts", () => {
  it("contains overscroll inside modal masks and bodies and locks background scrolling", () => {
    const maskBlock =
      SAKAMICHI_CSS.split('html[data-skin="sakamichi"] .modal-mask, html[data-skin="sakamichi"] .lightbox-mask {')[1]?.split("}")[0] || "";
    expect(maskBlock).toContain("overscroll-behavior: contain;");

    const modalBodyBlock =
      SAKAMICHI_CSS.split('html[data-skin="sakamichi"] .modal-body {')[1]?.split("}")[0] || "";
    expect(modalBodyBlock).toContain("overscroll-behavior: contain;");
    expect(modalBodyBlock).toContain("-webkit-overflow-scrolling: touch;");

    const blogBodyBlock =
      SAKAMICHI_CSS.split('html[data-skin="sakamichi"] .blog-modal-card .blog-body-shell .modal-body {')[1]?.split("}")[0] || "";
    expect(blogBodyBlock).toContain("overscroll-behavior: contain;");

    expect(SAKAMICHI_CSS).toContain('html[data-skin="sakamichi"].sakamichi-modal-open');
    expect(SAKAMICHI_CSS).toContain("overflow: hidden;");
    expect(SAKAMICHI_CSS).toContain("overscroll-behavior: none;");
    expect(SAKAMICHI_CSS).toContain("padding-right: var(--sakamichi-scrollbar-comp, 0px);");
  });

  it("synchronizes modal scroll lock across overlay modals and cleans up on unmount", () => {
    expect(ARCHIVE_ENGINE_JS).toContain(
      'const MODAL_LOCK_IDS = ["blogModal", "calModal", "searchModal", "confirmModal", "lightbox"];',
    );
    expect(ARCHIVE_ENGINE_JS).toContain("function syncModalScrollLock()");
    expect(ARCHIVE_ENGINE_JS).toContain("function setupModalScrollLock()");
    expect(ARCHIVE_ENGINE_JS).toContain("modalLockObserver.observe(el, { attributes: true, attributeFilter: [\"class\"] });");
    expect(ARCHIVE_ENGINE_JS).toContain('document.documentElement.classList.remove("sakamichi-modal-open");');
    expect(ARCHIVE_ENGINE_JS).toContain('document.documentElement.style.removeProperty("--sakamichi-scrollbar-comp");');
    expect(ARCHIVE_ENGINE_JS).toContain("modalLockObserver.disconnect();");
  });
});
