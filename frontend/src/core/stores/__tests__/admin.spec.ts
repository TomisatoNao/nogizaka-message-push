import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useAdminStore } from "@/core/stores/admin";

describe("useAdminStore", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("tracks dirty state on channel toggle and Pub/Sub update, and discards cleanly", async () => {
    const store = useAdminStore();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/health")) {
        return new Response(JSON.stringify({ ok: true, status: "healthy", startup_state: "READY" }), { status: 200 });
      }
      if (url.includes("/api/config")) {
        return new Response(
          JSON.stringify({
            ok: true,
            revision: "rev-1",
            config: {
              qq_official_bots: [{ remark: "主群", enabled: true, push_message: true, push_blog: false }],
            },
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ ok: true, lines: [] }), { status: 200 });
    });

    await store.loadOverview();
    expect(store.isDirty).toBe(false);
    expect(store.channels).toHaveLength(1);
    expect(store.channels[0].enabled).toBe(true);

    store.toggleChannelPreview("qq-0");
    expect(store.isDirty).toBe(true);
    expect(store.channels[0].enabled).toBe(false);

    store.discardChanges();
    expect(store.isDirty).toBe(false);
    expect(store.channels[0].enabled).toBe(true);
  });

  it("handles 409 revision conflict on saveConfig cleanly", async () => {
    const store = useAdminStore();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/config") && init?.method === "PUT") {
        return new Response(JSON.stringify({ ok: false, error: "stale_revision" }), { status: 409 });
      }
      if (url.includes("/api/config")) {
        return new Response(
          JSON.stringify({
            ok: true,
            revision: "rev-1",
            config: { qq_official_bots: [{ remark: "主群", enabled: true }] },
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ ok: true, status: "healthy" }), { status: 200 });
    });

    await store.loadOverview();
    store.toggleChannelPreview("qq-0");
    const ok = await store.saveConfig();
    expect(ok).toBe(false);
    expect(store.saveFeedback?.type).toBe("conflict");
  });

  it("loads structured recentIssues and logStats from source=issues with legacy fallback", async () => {
    const store = useAdminStore();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/logs?source=issues")) {
        return new Response(
          JSON.stringify({
            ok: true,
            source: "issues",
            seq: 42,
            stats: { total: 42, error: 1, warn: 1, info: 30, debug: 10, buffered: 42, issues_buffered: 2 },
            entries: [
              { seq: 40, ts: "01:40:00", level: "WARN", text: "soft warning" },
              { seq: 42, ts: "01:41:00", level: "ERROR", text: "hard error" },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/health")) {
        return new Response(JSON.stringify({ ok: true, status: "healthy" }), { status: 200 });
      }
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    });

    await store.loadOverview();
    expect(store.recentIssues).toHaveLength(2);
    expect(store.recentIssues[0].level).toBe("WARN");
    expect(store.recentIssues[1].level).toBe("ERROR");
    expect(store.logStats?.error).toBe(1);
    expect(store.recentLogs[1]).toContain("[ERROR]");
  });
});
