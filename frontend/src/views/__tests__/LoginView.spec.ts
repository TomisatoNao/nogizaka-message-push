import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { useAuthStore } from "@/core/stores/auth";
import appRouter from "@/router";
import LoginView from "@/views/LoginView.vue";

function mockAuthMe(payload: Record<string, unknown>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url.includes("/api/auth/me")) {
      return new Response(JSON.stringify({ ok: true, ...payload }), { status: 200 });
    }
    if (url.includes("/api/themes")) {
      return new Response(
        JSON.stringify({ ok: true, active_theme: "editorial", themes: [] }),
        { status: 200 },
      );
    }
    return new Response(JSON.stringify({ ok: true }), { status: 200 });
  });
}

describe("auth store canAccessArchive", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("disables archive access when auth_enabled=true, archive_public=false, and anonymous", async () => {
    mockAuthMe({ auth_enabled: true, archive_public: false, user: null });
    const authStore = useAuthStore();
    await authStore.fetchMe();
    expect(authStore.archivePublic).toBe(false);
    expect(authStore.canAccessArchive).toBe(false);
  });

  it("allows archive access when archive_public=true even while anonymous", async () => {
    mockAuthMe({ auth_enabled: true, archive_public: true, user: null });
    const authStore = useAuthStore();
    await authStore.fetchMe();
    expect(authStore.archivePublic).toBe(true);
    expect(authStore.canAccessArchive).toBe(true);
  });

  it("allows archive access when logged in even if archive_public=false", async () => {
    mockAuthMe({
      auth_enabled: true,
      archive_public: false,
      user: { username: "nagi", role: "viewer" },
    });
    const authStore = useAuthStore();
    await authStore.fetchMe();
    expect(authStore.canAccessArchive).toBe(true);
  });

  it("allows archive access when auth_enabled=false", async () => {
    mockAuthMe({ auth_enabled: false, archive_public: false, user: null });
    const authStore = useAuthStore();
    await authStore.fetchMe();
    expect(authStore.canAccessArchive).toBe(true);
  });
});

describe("LoginView guest archive link", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  async function mountLoginView() {
    const testRouter = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/login", name: "login", component: LoginView },
        { path: "/archive", name: "archive", component: { template: "<div />" } },
      ],
    });
    await testRouter.push("/login");
    await testRouter.isReady();
    const wrapper = mount(LoginView, {
      global: {
        plugins: [testRouter],
      },
    });
    await flushPromises();
    return wrapper;
  }

  it("hides back-to-archive link when auth_enabled=true and archive_public=false", async () => {
    mockAuthMe({ auth_enabled: true, archive_public: false, user: null });
    const wrapper = await mountLoginView();
    expect(wrapper.find(".sk-auth-link").exists()).toBe(false);
  });

  it("shows back-to-archive link when archive_public=true", async () => {
    mockAuthMe({ auth_enabled: true, archive_public: true, user: null });
    const wrapper = await mountLoginView();
    const link = wrapper.find(".sk-auth-link");
    expect(link.exists()).toBe(true);
    expect(link.text()).toContain("返回归档首页");
  });
});

describe("router auth guard for /archive and /admin", () => {
  beforeEach(async () => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("redirects anonymous user from /archive to /login when archive_public=false", async () => {
    mockAuthMe({ auth_enabled: true, archive_public: false, user: null });
    await appRouter.push("/archive");
    expect(appRouter.currentRoute.value.path).toBe("/login");
    expect(appRouter.currentRoute.value.query.next).toBe("/v2/archive");
  });

  it("redirects anonymous user from /admin to /login when archive_public=false", async () => {
    mockAuthMe({ auth_enabled: true, archive_public: false, user: null });
    await appRouter.push("/admin");
    expect(appRouter.currentRoute.value.path).toBe("/login");
    expect(appRouter.currentRoute.value.query.next).toBe("/v2/admin");
  });

  it("allows anonymous user on /archive when archive_public=true", async () => {
    mockAuthMe({ auth_enabled: true, archive_public: true, user: null });
    await appRouter.push("/archive");
    expect(appRouter.currentRoute.value.path).toBe("/archive");
  });

  it("allows logged-in viewer on /archive when archive_public=false", async () => {
    mockAuthMe({
      auth_enabled: true,
      archive_public: false,
      user: { username: "nagi", role: "viewer" },
    });
    await appRouter.push("/archive");
    expect(appRouter.currentRoute.value.path).toBe("/archive");
  });
});
