// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const sakamichiCss: string = readFileSync(resolve(here, "../sakamichi/styles/sakamichi.css"), "utf-8");
const sakamichiEngine: string = readFileSync(resolve(here, "../sakamichi/sakamichiEngine.js"), "utf-8");

describe("Sakamichi mobile archive layout contracts", () => {
  it("defaults mobile archive filter bars to collapsed unless explicitly expanded", () => {
    expect(sakamichiEngine).toMatch(
      /function isFilterCollapsed\(pageKey\)\s*\{[\s\S]*?if \(saved === "0"\) return false;[\s\S]*?return true;/,
    );
    expect(sakamichiEngine).toMatch(/msgTypeLabels\s*=\s*\{[^}]*picture:\s*"图片"/);
  });

  it("replaces invalid truncate CSS with text-overflow and keeps Option 2A external single-line gallery meta", () => {
    expect(sakamichiCss).not.toContain("truncate: ellipsis");
    expect(sakamichiCss).toMatch(/\.photo-author\s*\{[^}]*text-overflow:\s*ellipsis/);
    expect(sakamichiCss).toMatch(
      /\.masonry-card \.photo-meta-top,\s*html\[data-skin="sakamichi"\] \.photo-card \.photo-meta-top\s*\{[^}]*flex-direction:\s*row/s,
    );
    expect(sakamichiCss).toMatch(/\.photo-src\s*\{[^}]*flex-shrink:\s*0/s);
  });

  it("keeps gallery years horizontally scrollable and blog meta full-width on mobile", () => {
    expect(sakamichiCss).toMatch(/\.filter-years-row\s*\{[^}]*flex-wrap:\s*nowrap;[^}]*overflow-x:\s*auto/s);
    expect(sakamichiCss).toMatch(/\.blog-row-meta\s*\{[^}]*grid-column:\s*1\s*\/\s*-1/s);
    expect(sakamichiCss).toMatch(/\.blog-meta-sep-mid\s*\{\s*display:\s*none;\s*\}/);
  });

  it("places mobile calendar modal override after base .modal-card.cal-modal-card rule", () => {
    const baseIdx = sakamichiCss.indexOf('html[data-skin="sakamichi"] .modal-card.cal-modal-card {');
    const mobileIdx = sakamichiCss.lastIndexOf('html[data-skin="sakamichi"] .modal-card.cal-modal-card {');
    expect(baseIdx).toBeGreaterThan(-1);
    expect(mobileIdx).toBeGreaterThan(baseIdx);
  });
});
