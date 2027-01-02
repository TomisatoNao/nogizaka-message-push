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

  it("deduplicates concurrent /api/system/storage calls and caches within TTL", async () => {
    const store = useAdminStore();
    let storageCalls = 0;
    let resolveStorage!: (resp: Response) => void;

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.startsWith("/api/system/storage")) {
        storageCalls += 1;
        if (storageCalls === 1) {
          return new Promise<Response>((resolve) => {
            resolveStorage = resolve;
          });
        }
        return Promise.resolve(
          new Response(
            JSON.stringify({ ok: true, storage: { app_total: { human: "2.0 GB" } } }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    });

    const p1 = store.fetchStorageSummary();
    const p2 = store.fetchStorageSummary();
    expect(storageCalls).toBe(1);

    resolveStorage(
      new Response(
        JSON.stringify({ ok: true, storage: { app_total: { human: "1.5 GB" } } }),
        { status: 200 },
      ),
    );
    const [r1, r2] = await Promise.all([p1, p2]);
    expect(r1).toBeTruthy();
    expect(r2).toBeTruthy();
    expect(store.storageHuman).toBe("1.5 GB");

    // Within TTL -> 0 extra fetches
    await store.fetchStorageSummary();
    expect(storageCalls).toBe(1);

    // Force refresh -> issues ?refresh=1
    await store.fetchStorageSummary({ force: true });
    expect(storageCalls).toBe(2);
    expect(store.storageHuman).toBe("2.0 GB");
  });

  it("loads config, statusSnapshot, and recentIssues when /api/health returns 503 DEGRADED", async () => {
    const store = useAdminStore();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/health")) {
        return new Response(
          JSON.stringify({
            ok: false,
            status: "degraded",
            startup_state: "DEGRADED",
            reasons: ["NapCat 无法连接"],
            version: "sha-5521974",
            git_sha: "55219747e2a56fa0a69d1970a1cd26700350d108",
          }),
          { status: 503 },
        );
      }
      if (url.includes("/api/status")) {
        return new Response(
          JSON.stringify({
            ok: true,
            tokens: { nogizaka_main: { status: "normal", remaining: 1800 } },
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/config")) {
        return new Response(
          JSON.stringify({
            ok: true,
            revision: "rev-1",
            config: {
              qq_official_bots: [{ remark: "主群", enabled: true, push_message: true }],
            },
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/logs?source=issues")) {
        return new Response(
          JSON.stringify({
            ok: true,
            source: "issues",
            entries: [{ seq: 1, ts: "02:58:22", level: "ERROR", text: "NapCat 无法连接" }],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    });

    await store.loadOverview();
    expect(store.health?.startup_state).toBe("DEGRADED");
    expect(store.health?.reasons).toContain("NapCat 无法连接");
    expect(store.channels).toHaveLength(1);
    expect(store.statusSnapshot?.tokens?.nogizaka_main?.status).toBe("normal");
    expect(store.revision).toBe("rev-1");
    expect(store.recentIssues).toHaveLength(1);
    expect(store.error).toBeNull();
  });

  it("keeps loading config and statusSnapshot when /api/health fails with network error", async () => {
    const store = useAdminStore();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/health")) {
        throw new TypeError("Failed to fetch");
      }
      if (url.includes("/api/status")) {
        return new Response(
          JSON.stringify({
            ok: true,
            tokens: { nogizaka_main: { status: "normal", remaining: 1800 } },
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/config")) {
        return new Response(
          JSON.stringify({
            ok: true,
            revision: "rev-2",
            config: {
              qq_official_bots: [{ remark: "主群", enabled: true, push_message: true }],
            },
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ ok: true, entries: [] }), { status: 200 });
    });

    await store.loadOverview();
    expect(store.health).toBeNull();
    expect(store.channels).toHaveLength(1);
    expect(store.statusSnapshot?.tokens?.nogizaka_main?.status).toBe("normal");
    expect(store.error).toBeNull();
  });
});
