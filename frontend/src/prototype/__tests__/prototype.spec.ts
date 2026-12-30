import { describe, expect, it } from "vitest";
import { ADMIN_SUB_TABS, ADMIN_TABS } from "@/core/utils/adminNav";
import { archiveTabs } from "@/core/utils/archiveNavigation";
import { PROTOTYPE_CATALOG } from "../catalog";
import { createInitialMockState } from "../mockData";
import { createMockApiHandler } from "../mockInterceptor";

describe("PROTOTYPE_CATALOG coverage", () => {
  const routes = new Set(PROTOTYPE_CATALOG.map((p) => p.route));

  it("covers auth, 404, and recap pages", () => {
    expect(routes.has("/login")).toBe(true);
    expect(routes.has("/not-found-demo")).toBe(true);
    expect(routes.has("/recap")).toBe(true);
  });

  it("covers every archive tab", () => {
    for (const tab of archiveTabs) {
      expect(routes.has(`/archive?section=${tab.id}`)).toBe(true);
    }
  });

  it("covers overview and every admin sub-tab", () => {
    expect(routes.has("/admin")).toBe(true);
    for (const tab of ADMIN_TABS) {
      if (tab.id === "overview") continue;
      for (const sub of ADMIN_SUB_TABS[tab.id]) {
        expect(routes.has(`/admin?tab=${tab.id}&sub=${sub.id}`)).toBe(true);
      }
    }
  });

  it("has unique ids and non-empty metadata", () => {
    const ids = PROTOTYPE_CATALOG.map((p) => p.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const p of PROTOTYPE_CATALOG) {
      expect(p.title.length).toBeGreaterThan(0);
      expect(p.summary.length).toBeGreaterThan(0);
      expect(p.sourceFiles.length).toBeGreaterThan(0);
    }
  });
});

describe("createMockApiHandler", () => {
  it("returns valid payloads in normal mode", () => {
    const state = createInitialMockState("admin");
    const handle = createMockApiHandler({ state, scenario: "normal" });

    const me = handle("/api/auth/me");
    expect(me.status).toBe(200);
    expect((me.body as { user: { role: string } }).user.role).toBe("admin");

    const home = handle("/api/archive/home");
    expect(home.status).toBe(200);
    expect((home.body as { recent_pics: unknown[] }).recent_pics.length).toBeGreaterThan(0);
    expect((home.body as { recent_blogs: unknown[] }).recent_blogs.length).toBeGreaterThan(0);

    const recap = handle("/api/archive/recap?period=month&anchor=2026-12-29");
    expect(recap.status).toBe(200);
    expect((recap.body as { summary: { total: number } }).summary.total).toBeGreaterThan(0);

    const cfg = handle("/api/config");
    expect(cfg.status).toBe(200);
    expect((cfg.body as { config: { accounts: Record<string, unknown> } }).config.accounts).toBeTruthy();

    const qr = handle("/api/onebot/login_qr/snapshot", "POST");
    expect(qr.status).toBe(200);
    expect(qr.blob).toBeInstanceOf(Blob);

    const card = handle("/api/archive/blogs/card_file?job_id=proto-card-1");
    expect(card.status).toBe(200);
    expect(card.blob).toBeInstanceOf(Blob);
  });

  it("returns empty lists in empty mode", () => {
    const state = createInitialMockState("admin");
    const handle = createMockApiHandler({ state, scenario: "empty" });

    const home = handle("/api/archive/home");
    expect(home.status).toBe(200);
    expect((home.body as { recent_pics: unknown[] }).recent_pics).toHaveLength(0);

    const blogs = handle("/api/archive/blogs?group=all");
    expect((blogs.body as { posts: unknown[] }).posts).toHaveLength(0);

    const sec = handle("/api/security/overview");
    expect((sec.body as { summary: { pv: number } }).summary.pv).toBe(0);
  });

  it("returns HTTP 500 for data endpoints in error mode while keeping auth/themes alive", () => {
    const state = createInitialMockState("admin");
    const handle = createMockApiHandler({ state, scenario: "error" });

    expect(handle("/api/auth/me").status).toBe(200);
    expect(handle("/api/themes").status).toBe(200);
    expect(handle("/api/archive/home").status).toBe(500);
    expect(handle("/api/archive/recap").status).toBe(500);
    expect(handle("/api/config").status).toBe(500);
  });

  it("persists stateful mutations (favorites, rules, config save)", () => {
    const state = createInitialMockState("admin");
    const handle = createMockApiHandler({ state, scenario: "normal" });

    expect(state.favoriteMsgIds.has("m-2")).toBe(false);
    handle("/api/archive/message/interaction", "POST", { message_id: "m-2", action: "favorite", value: true });
    expect(state.favoriteMsgIds.has("m-2")).toBe(true);

    const beforeRules = state.securityRules.length;
    handle("/api/security/rules", "POST", { action: "block", target: "203.0.113.88", remark: "test" });
    expect(state.securityRules.length).toBe(beforeRules + 1);

    const prevRev = state.revision;
    handle("/api/config", "PUT", { ...state.config, expected_revision: prevRev });
    expect(state.revision).not.toBe(prevRev);
  });
});
