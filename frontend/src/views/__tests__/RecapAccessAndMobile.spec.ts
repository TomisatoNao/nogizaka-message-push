// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import router from "@/router";
import { useAuthStore } from "@/core/stores/auth";

const here = dirname(fileURLToPath(import.meta.url));
const shellVue: string = readFileSync(resolve(here, "../../skins/sakamichi/SakamichiArchiveShell.vue"), "utf-8");
const engineJs: string = readFileSync(resolve(here, "../../skins/sakamichi/sakamichiEngine.js"), "utf-8");
const recapVue: string = readFileSync(resolve(here, "../RecapView.vue"), "utf-8");
const detailsVue: string = readFileSync(resolve(here, "../../components/shared/RecapDetailsDialog.vue"), "utf-8");
const mentionsVue: string = readFileSync(resolve(here, "../../components/shared/RecapMentionsDialog.vue"), "utf-8");

describe("Recap admin-only permission routing", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("marks /recap as requiresAdmin in router", () => {
    const recapRoute = router.getRoutes().find((r) => r.name === "recap");
    expect(recapRoute?.meta.requiresAdmin).toBe(true);
  });

  it("redirects unauthenticated private users from /recap and /report to /login", async () => {
    const authStore = useAuthStore();
    authStore.authEnabled = true;
    authStore.archivePublic = false;
    authStore.user = null;
    authStore.loaded = true;

    await router.push("/recap?period=week");
    expect(router.currentRoute.value.path).toBe("/login");
    expect(router.currentRoute.value.query.next).toBe("/recap?period=week");

    await router.push("/report?period=month");
    expect(router.currentRoute.value.path).toBe("/login");
    expect(router.currentRoute.value.query.next).toBe("/recap?period=month");
  });

  it("redirects viewer accounts from /recap to /archive even when archive is public", async () => {
    const authStore = useAuthStore();
    authStore.authEnabled = true;
    authStore.archivePublic = true;
    authStore.user = { username: "guest_viewer", role: "viewer", capabilities: [] };
    authStore.loaded = true;

    await router.push("/recap");
    expect(router.currentRoute.value.path).toBe("/archive");
  });

  it("allows admin accounts to navigate to /recap", async () => {
    const authStore = useAuthStore();
    authStore.authEnabled = true;
    authStore.archivePublic = false;
    authStore.user = { username: "admin", role: "admin", capabilities: [] };
    authStore.loaded = true;

    await router.push("/recap");
    expect(router.currentRoute.value.path).toBe("/recap");
  });

  it("hides recap nav links by default in shell and reveals them only for admins", () => {
    expect(shellVue).toContain('id="navRecapDesktop" class="nav-item hidden" to="/recap"');
    expect(shellVue).toContain('id="navRecapMobile" class="nav-item hidden" to="/recap"');

    const adminBlock = engineJs.match(/if\s*\(state\.isAdmin\)\s*\{[\s\S]*?\}\s*else if/);
    expect(adminBlock).not.toBeNull();
    expect(adminBlock?.[0]).toContain('getElementById("navRecapDesktop")?.classList.remove("hidden")');
    expect(adminBlock?.[0]).toContain('getElementById("navRecapMobile")?.classList.remove("hidden")');

    const catchBlock = engineJs.match(/\}\)\.catch\(\(\)\s*=>\s*\{[\s\S]*?\}\);/);
    expect(catchBlock).not.toBeNull();
    expect(catchBlock?.[0]).not.toContain("navRecap");
  });
});

describe("Recap mobile adaptation contracts", () => {
  it("guards RecapView load() behind authStore.isAdmin", () => {
    expect(recapVue).toContain("if (!authStore.loaded) await authStore.fetchMe();");
    expect(recapVue).toContain("if (!authStore.isAdmin) return;");
  });

  it("renders mobile member cards, mobile chart hint, and avoids rounded-card border-left", () => {
    expect(recapVue).toContain("rp-member-cards");
    expect(recapVue).toContain("rp-member-card");
    expect(recapVue).toContain("rp-chart-mobile-hint");
    expect(recapVue).toContain("rp-tip-close");
    expect(recapVue).toMatch(/\.rp-member-card\s*\{[^}]*border:\s*1px solid var\(--skin-border\)/s);
    expect(recapVue).not.toMatch(/\.rp-member-card[^{]*\{[^}]*border-left:\s*[34]px/s);
  });

  it("adapts RecapDetailsDialog and RecapMentionsDialog as mobile bottom sheets", () => {
    for (const src of [detailsVue, mentionsVue]) {
      expect(src).toMatch(/@media\s*\(max-width:\s*640px\)/);
      expect(src).toContain("border-radius: 16px 16px 0 0;");
      expect(src).toContain("env(safe-area-inset-bottom, 0px)");
    }
    expect(detailsVue).toContain("font-size: 16px;");
  });

  it("prevents flex/grid horizontal overflow and restores active group pill contrast on mobile", () => {
    expect(recapVue).toMatch(/\.rp-container\s*\{[^}]*min-width:\s*0;/s);
    expect(recapVue).toMatch(/\.rp-card\s*\{[^}]*min-width:\s*0;/s);
    expect(recapVue).toMatch(/\.rp-chart-frame\s*\{[^}]*min-width:\s*0;/s);
    expect(recapVue).toMatch(/\.rp-chart-scroll\s*\{[^}]*min-width:\s*0;/s);
    expect(recapVue).toMatch(
      /\.rp-seg-wrap\s+\.rp-seg-btn\.active\s*\{[^}]*background:\s*var\(--skin-accent\);[^}]*color:\s*var\(--skin-accent-fg,\s*#fff\);/s,
    );
  });

  it("integrates date picker into compact stepper and enables sliding single-row group pills", () => {
    expect(recapVue).toContain("rp-date-stepper");
    expect(recapVue).toContain("rp-date-trigger");
    expect(recapVue).toContain("rp-date-overlay");
    expect(recapVue).toContain("groupSegRef");
    expect(recapVue).toContain("groupPillStyle");
    expect(recapVue).toMatch(/\.rp-seg-wrap\s*\{[^}]*flex-wrap:\s*nowrap;[^}]*overflow-x:\s*auto;/s);
    expect(recapVue).toContain(".rp-seg-wrap.has-slider .rp-seg-btn.active");
  });
});
