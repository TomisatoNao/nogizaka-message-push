import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import AdminLogsSystemPanel from "@/components/shared/AdminLogsSystemPanel.vue";

vi.mock("vue-router", () => ({
  useRoute: () => ({ query: {} }),
}));

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  url: string;
  onopen: ((ev: Event) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  closed = false;
  private listeners = new Map<string, Array<(ev: MessageEvent) => void>>();

  constructor(url: string) {
    this.url = url;
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, cb: (ev: MessageEvent) => void) {
    const arr = this.listeners.get(type) ?? [];
    arr.push(cb);
    this.listeners.set(type, arr);
  }

  emitOpen() {
    this.onopen?.(new Event("open"));
  }

  emitLog(payload: Record<string, unknown>) {
    const ev = new MessageEvent("log", { data: JSON.stringify(payload) });
    for (const cb of this.listeners.get("log") ?? []) {
      cb(ev);
    }
  }

  emitError() {
    this.onerror?.(new Event("error"));
  }

  close() {
    this.closed = true;
  }
}

describe("AdminLogsSystemPanel", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    FakeEventSource.instances = [];
    vi.restoreAllMocks();
    window.localStorage.clear();
    vi.stubGlobal("EventSource", FakeEventSource);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("connects to /api/logs/stream via SSE, deduplicates seq, and renders structured level badges", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/logs?")) {
        return new Response(
          JSON.stringify({
            ok: true,
            source: "live",
            seq: 10,
            stats: { total: 10, error: 1, warn: 1, info: 6, debug: 2, buffered: 2, issues_buffered: 2 },
            entries: [
              { seq: 9, ts: "01:40:00", level: "INFO", text: "boot ready" },
              { seq: 10, ts: "01:40:05", level: "ERROR", text: "initial boom" },
            ],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ ok: true, categories: [] }), { status: 200 });
    });

    const wrapper = mount(AdminLogsSystemPanel);
    await flushPromises();

    expect(FakeEventSource.instances).toHaveLength(1);
    const es = FakeEventSource.instances[0];
    expect(es.url).toContain("/api/logs/stream?source=live&after=10");

    es.emitOpen();
    await flushPromises();
    expect(wrapper.text()).toContain("SSE 实时");

    // Duplicate seq <= 10 must be ignored; seq 11 must be appended live.
    es.emitLog({ seq: 10, ts: "01:40:05", level: "ERROR", text: "duplicate-ignored" });
    es.emitLog({ seq: 11, ts: "01:40:12", level: "WARN", text: "live-sse-warning" });
    await flushPromises();

    expect(wrapper.text()).toContain("initial boom");
    expect(wrapper.text()).toContain("live-sse-warning");
    expect(wrapper.text()).not.toContain("duplicate-ignored");

    // Filter to ERROR only
    const errBtn = wrapper.findAll("button").find((b) => b.text().startsWith("ERROR"));
    expect(errBtn).toBeTruthy();
    await errBtn!.trigger("click");
    expect(wrapper.text()).toContain("initial boom");
    expect(wrapper.text()).not.toContain("live-sse-warning");

    wrapper.unmount();
    expect(es.closed).toBe(true);
  });

  it("gracefully downgrades to polling when SSE endpoint fails on initial connect (legacy backend)", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/logs?")) {
        return new Response(
          JSON.stringify({
            ok: true,
            source: "live",
            seq: 5,
            entries: [{ seq: 5, ts: "01:41:00", level: "INFO", text: "legacy ok" }],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ ok: true, categories: [] }), { status: 200 });
    });

    const wrapper = mount(AdminLogsSystemPanel);
    await flushPromises();

    expect(FakeEventSource.instances).toHaveLength(1);
    const es = FakeEventSource.instances[0];
    es.emitError();
    await flushPromises();

    expect(es.closed).toBe(true);
    expect(wrapper.text()).toContain("轮询降级");
    wrapper.unmount();
  });

  it("renders folded ×N badge and auto-reconnects SSE with incremental backfill after disconnect", async () => {
    vi.useFakeTimers();
    let logsFetchCount = 0;
    try {
      vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
        const url = String(input);
        if (url.includes("/api/logs?")) {
          logsFetchCount += 1;
          if (logsFetchCount === 1) {
            return new Response(
              JSON.stringify({
                ok: true,
                source: "live",
                seq: 20,
                entries: [
                  { seq: 20, ts: "02:00:00", level: "WARN", text: "folded timeout", count: 6 },
                ],
              }),
              { status: 200 },
            );
          }
          return new Response(
            JSON.stringify({
              ok: true,
              source: "live",
              seq: 21,
              entries: [
                { seq: 21, ts: "02:00:05", level: "INFO", text: "backfilled after reconnect" },
              ],
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ ok: true, categories: [] }), { status: 200 });
      });

      const wrapper = mount(AdminLogsSystemPanel);
      await flushPromises();

      expect(wrapper.text()).toContain("folded timeout");
      expect(wrapper.text()).toContain("×6");

      const firstEs = FakeEventSource.instances[0];
      firstEs.emitOpen();
      await flushPromises();
      expect(wrapper.text()).toContain("SSE 实时");

      // Simulate server graceful restart dropping the live SSE connection
      firstEs.emitError();
      await flushPromises();
      expect(firstEs.closed).toBe(true);
      expect(wrapper.text()).toContain("重连中");

      // Advance backoff delay (2000ms) -> new EventSource created
      await vi.advanceTimersByTimeAsync(2000);
      expect(FakeEventSource.instances).toHaveLength(2);
      const secondEs = FakeEventSource.instances[1];
      secondEs.emitOpen();
      await flushPromises();

      expect(wrapper.text()).toContain("SSE 实时");
      expect(wrapper.text()).toContain("backfilled after reconnect");
      wrapper.unmount();
    } finally {
      vi.useRealTimers();
    }
  });
});
