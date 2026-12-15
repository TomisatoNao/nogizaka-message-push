import { describe, expect, it } from "vitest";
import {
  ADMIN_SUB_TABS,
  ADMIN_TABS,
  buildAdminNavQuery,
  getDefaultSubTab,
  normalizeSubTab,
  resolveAdminNav,
} from "@/core/utils/adminNav";

describe("adminNav 7-module two-character architecture", () => {
  it("exposes exactly 7 primary modules with 2-character Chinese labels", () => {
    expect(ADMIN_TABS).toHaveLength(7);
    expect(ADMIN_TABS.map((t) => t.id)).toEqual([
      "overview",
      "monitor",
      "channels",
      "ai",
      "archive",
      "security",
      "system",
    ]);
    for (const tab of ADMIN_TABS) {
      expect(tab.label).toHaveLength(2);
    }
  });

  it("normalizes sub-tabs and returns defaults for unknown sub values", () => {
    expect(getDefaultSubTab("overview")).toBe("");
    expect(getDefaultSubTab("monitor")).toBe("accounts");
    expect(getDefaultSubTab("channels")).toBe("routes");
    expect(getDefaultSubTab("ai")).toBe("providers");
    expect(getDefaultSubTab("archive")).toBe("tasks");
    expect(getDefaultSubTab("security")).toBe("overview");
    expect(getDefaultSubTab("system")).toBe("logs");

    expect(normalizeSubTab("security", "users")).toBe("users");
    expect(normalizeSubTab("security", "nonexistent")).toBe("overview");
    expect(normalizeSubTab("system", "appearance")).toBe("appearance");
    expect(normalizeSubTab("ai", "capabilities")).toBe("capabilities");
    expect(ADMIN_SUB_TABS.ai.map((s) => s.id)).toEqual(["providers", "routes", "capabilities"]);
    expect(ADMIN_SUB_TABS.security.map((s) => s.id)).toEqual([
      "overview",
      "visitors",
      "rules",
      "users",
      "diagnostic",
    ]);
  });

  it("preserves backward compatibility for all legacy V2 admin query tabs", () => {
    expect(resolveAdminNav("accounts")).toEqual({ tab: "monitor", sub: "accounts" });
    expect(resolveAdminNav("schedule")).toEqual({ tab: "monitor", sub: "schedule" });
    expect(resolveAdminNav("settings")).toEqual({ tab: "monitor", sub: "schedule" });
    expect(resolveAdminNav("settings", "system")).toEqual({ tab: "system", sub: "maintenance" });
    expect(resolveAdminNav("tasks")).toEqual({ tab: "archive", sub: "tasks" });
    expect(resolveAdminNav("users")).toEqual({ tab: "security", sub: "users" });
    expect(resolveAdminNav("themes")).toEqual({ tab: "system", sub: "appearance" });
    expect(resolveAdminNav("ops")).toEqual({ tab: "system", sub: "logs" });
    expect(resolveAdminNav("ops", "tools")).toEqual({ tab: "system", sub: "maintenance" });
    expect(resolveAdminNav("logs")).toEqual({ tab: "system", sub: "logs" });
    expect(resolveAdminNav("tools")).toEqual({ tab: "system", sub: "maintenance" });
    expect(resolveAdminNav("unknown_tab")).toEqual({ tab: "overview", sub: "" });
  });

  it("builds clean URL queries omitting overview tab and default sub-tabs", () => {
    expect(buildAdminNavQuery("overview")).toEqual({});
    expect(buildAdminNavQuery("monitor", "accounts")).toEqual({ tab: "monitor" });
    expect(buildAdminNavQuery("monitor", "schedule")).toEqual({ tab: "monitor", sub: "schedule" });
    expect(buildAdminNavQuery("system", "logs", { logSource: "issues" })).toEqual({
      tab: "system",
      logSource: "issues",
    });
    expect(buildAdminNavQuery("security", "users")).toEqual({ tab: "security", sub: "users" });
  });
});
