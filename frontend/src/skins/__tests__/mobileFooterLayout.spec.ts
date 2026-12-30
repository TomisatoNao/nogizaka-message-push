// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const sakamichiCss: string = readFileSync(resolve(here, "../sakamichi/styles/sakamichi.css"), "utf-8");
const sakamichiAdminCss: string = readFileSync(resolve(here, "../sakamichi/styles/sakamichi-admin.css"), "utf-8");
const adminViewVue: string = readFileSync(resolve(here, "../../views/AdminView.vue"), "utf-8");

describe("Sakamichi mobile footer & bottom spacing contract", () => {
  it("uses compact safe-area padding in mobile .site-footer without legacy 72px search-fab gap", () => {
    expect(sakamichiCss).not.toMatch(/\.site-footer\s+\.footer-inner[^}]*72px/);
    expect(sakamichiCss).toMatch(
      /\.site-footer\s+\.footer-inner\s*\{\s*padding:\s*14px 14px calc\(14px \+ env\(safe-area-inset-bottom, 0px\)\);/,
    );
    expect(sakamichiCss).toMatch(/\.container\s*\{\s*padding:\s*14px 12px 28px;\s*\}/);
    expect(sakamichiCss).toMatch(/\.back-top-fab\s*\{[^}]*bottom:\s*calc\(58px \+ env\(safe-area-inset-bottom, 0px\)\)/);
  });

  it("keeps .sakamichi-skin-root full-viewport flex column so footer sticks to bottom", () => {
    expect(sakamichiCss).toMatch(
      /\.sakamichi-skin-root\s*\{[^}]*min-height:\s*100dvh;[^}]*display:\s*flex;[^}]*flex-direction:\s*column;/s,
    );
  });

  it("uses compact bottom padding in .sk-admin-main and 100dvh on .sk-admin-shell", () => {
    expect(sakamichiAdminCss).toMatch(/\.sk-admin-shell\s*\{[^}]*min-height:\s*100dvh;/s);
    expect(sakamichiAdminCss).toMatch(/\.sk-admin-main\s*\{[^}]*padding:\s*24px (?:20|24)px 32px;/s);
    expect(sakamichiAdminCss).toMatch(/@media\s*\(max-width:\s*768px\)\s*\{\s*html\[data-skin="sakamichi"\]\s*\.sk-admin-main\s*\{\s*padding:\s*16px 14px 24px;/s);
    expect(sakamichiAdminCss).not.toMatch(/\.sk-admin-main\s*\{\s*padding:\s*16px 14px 72px/);
  });

  it("applies AdminView bottom savebar clearance conditionally instead of permanent pb-16", () => {
    expect(adminViewVue).not.toMatch(/class="w-full min-w-0 space-y-5 pb-16"/);
    expect(adminViewVue).toMatch(/:class="\(adminStore\.isDirty \|\| adminStore\.saveFeedback\) \? 'pb-20' : ''"/);
  });
});

describe("Sakamichi .hidden scope isolation", () => {
  it("scopes .hidden !important to .sakamichi-skin-root so Tailwind responsive hidden classes work in Admin", () => {
    expect(sakamichiCss).not.toMatch(/^html\[data-skin="sakamichi"\]\s+\.hidden\s*\{/m);
    expect(sakamichiCss).toMatch(
      /html\[data-skin="sakamichi"\]\s+\.sakamichi-skin-root\s+\.hidden\s*\{\s*display:\s*none\s*!important;\s*\}/,
    );
  });
});
