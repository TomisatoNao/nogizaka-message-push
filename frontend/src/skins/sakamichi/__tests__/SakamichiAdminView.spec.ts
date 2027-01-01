import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import SakamichiAdminView from "@/skins/sakamichi/SakamichiAdminView.vue";
import { useAdminStore } from "@/core/stores/admin";

describe("SakamichiAdminView startup alert", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  function makeRouter() {
    return createRouter({
      history: createMemoryHistory(),
      routes: [{ path: "/admin", component: { template: "<div />" } }],
    });
  }

  it("renders degraded alert card and version when startup_state is DEGRADED", async () => {
    const store = useAdminStore();
    store.health = {
      ok: false,
      status: "degraded",
      startup_state: "DEGRADED",
      reasons: ["NapCat 无法连接"],
      version: "sha-5521974",
      git_sha: "55219747e2a56fa0a69d1970a1cd26700350d108",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/health/status")) {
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
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    });

    const router = makeRouter();
    await router.push("/admin");
    await router.isReady();

    const wrapper = mount(SakamichiAdminView, {
      global: {
        plugins: [router],
        stubs: { NumberFlow: { props: ["value"], template: "<span>{{ value }}</span>" } },
      },
    });
    await flushPromises();

    const alertCard = wrapper.find('[aria-label="系统启动降级状态"]');
    expect(alertCard.exists()).toBe(true);
    expect(alertCard.text()).toContain("NapCat 无法连接");
    expect(wrapper.text()).toContain("sha-5521974");
  });

  it("hides degraded alert card when startup_state is READY", async () => {
    const store = useAdminStore();
    store.health = {
      ok: true,
      status: "healthy",
      startup_state: "READY",
      reasons: [],
      version: "sha-5521974",
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ ok: true, status: "healthy", startup_state: "READY" }), {
        status: 200,
      }),
    );

    const router = makeRouter();
    await router.push("/admin");
    await router.isReady();

    const wrapper = mount(SakamichiAdminView, {
      global: {
        plugins: [router],
        stubs: { NumberFlow: { props: ["value"], template: "<span>{{ value }}</span>" } },
      },
    });
    await flushPromises();

    expect(wrapper.find('[aria-label="系统启动降级状态"]').exists()).toBe(false);
    expect(wrapper.text()).toContain("sha-5521974");
  });
});
