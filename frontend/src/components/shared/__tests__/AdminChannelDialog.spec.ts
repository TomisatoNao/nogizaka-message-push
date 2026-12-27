import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import AdminChannelDialog from "@/components/shared/AdminChannelDialog.vue";
import { useAdminStore } from "@/core/stores/admin";

function mockJsonResponse(data: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(data),
  } as Response;
}

describe("AdminChannelDialog", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    document.body.innerHTML = "";
  });

  function setupBaseStore() {
    const store = useAdminStore();
    store.config = {
      channels: { napcat: true, qq_official: true, tg: true },
      qq_official_bots: [
        { name: "bot_a", remark: "主Bot", app_id: "102001", target_openid: "OPENID_A", group_openid: "" },
      ],
      napcat_routes: [{ group_id: 533072575, remark: "闹闹群" }],
      tg_bots: [{ name: "tg_main", remark: "主频道", target_chat: "-1001" }],
    };
    store.qqBotStatus = [
      {
        name: "bot_a",
        remark: "主Bot",
        app_id: true,
        client_secret: true,
        target_openid: true,
        group_openid: false,
        secret_env: "BOT_A_CLIENT_SECRET",
        ok: true,
      },
    ];
    store.envStatus = {
      tg_bots: {
        tg_main: { env_key: "TG_MAIN_TOKEN", configured: true },
      },
    };
    store.revision = "rev-1";
    // Initialize saved snapshot by loading config snapshot via discard-compatible store field
    return store;
  }

  it("creates QQ Official Bot with {NAME}_CLIENT_SECRET and keeps dialog open on server error", async () => {
    const store = setupBaseStore();
    const requests: Array<{ url: string; method?: string; body: Record<string, unknown> }> = [];

    let shouldFail = true;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      requests.push({ url, method: init?.method, body });
      if (url === "/api/config/commit") {
        if (shouldFail) {
          return mockJsonResponse({ ok: false, errors: ["模拟后端校验失败"] }, 400);
        }
        return mockJsonResponse({ ok: true, revision: "rev-2" });
      }
      return mockJsonResponse({ ok: true });
    });

    store.openCreateChannel("qq_official_bots");
    const wrapper = mount(AdminChannelDialog, { attachTo: document.body });
    await flushPromises();

    // Auto-generated name avoids bot_a
    const nameInput = document.body.querySelector("input[placeholder='例如：personal_bot']") as HTMLInputElement;
    expect(nameInput.value).toBe("qq_bot_1");
    await wrapper.findComponent(AdminChannelDialog).vm.$nextTick();

    const remarkInput = document.body.querySelector("input[placeholder='例如：个人推送 / 火儿哥群']") as HTMLInputElement;
    remarkInput.value = "测试机器人";
    remarkInput.dispatchEvent(new Event("input"));

    nameInput.value = "personal_push";
    nameInput.dispatchEvent(new Event("input"));

    const appIdInput = document.body.querySelector("input[placeholder='QQ Bot AppID']") as HTMLInputElement;
    appIdInput.value = "102999";
    appIdInput.dispatchEvent(new Event("input"));

    const secretInput = document.body.querySelector("input[placeholder='仅上行写入 .env，不回显']") as HTMLInputElement;
    secretInput.value = "sec-xyz";
    secretInput.dispatchEvent(new Event("input"));
    await flushPromises();

    expect(document.body.textContent).toContain("PERSONAL_PUSH_CLIENT_SECRET");

    const saveBtn = Array.from(document.body.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("保存并生效"),
    )!;
    saveBtn.click();
    await flushPromises();

    // Failure keeps dialog open and does not pollute store.config
    expect(store.channelDialogMode).toBe("create");
    expect(document.body.textContent).toContain("模拟后端校验失败");
    expect((store.config!.qq_official_bots as unknown[]).length).toBe(1);
    expect(requests[0].body.secret_updates).toEqual({ PERSONAL_PUSH_CLIENT_SECRET: "sec-xyz" });

    // Retry succeeds and closes dialog
    shouldFail = false;
    saveBtn.click();
    await flushPromises();
    expect(store.channelDialogMode).toBe("closed");
    expect((store.config!.qq_official_bots as Array<Record<string, unknown>>).length).toBe(2);
    expect((store.config!.qq_official_bots as Array<Record<string, unknown>>)[1].name).toBe("personal_push");
    wrapper.unmount();
  });

  it("reuses existing QQ Bot credentials via secret_copies and passes source_bot_name for OpenID capture", async () => {
    const store = setupBaseStore();
    const requests: Array<{ url: string; body: Record<string, unknown> }> = [];

    let statusCall = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      requests.push({ url, body });
      if (url === "/api/qq_openid/start") {
        return mockJsonResponse({ ok: true, message: "已复用在线监听连接等待消息" });
      }
      if (url === "/api/qq_openid/status") {
        statusCall += 1;
        if (statusCall === 1) {
          return mockJsonResponse({
            ok: true,
            state: "waiting",
            mode: "group",
            seconds_left: 295,
            via_existing_listener: true,
          });
        }
        return mockJsonResponse({
          ok: true,
          state: "captured",
          mode: "group",
          openid: "GROUP_CAPTURED_999",
          sender: "nao_fan",
          seconds_left: 0,
          via_existing_listener: true,
        });
      }
      if (url === "/api/config/commit") {
        return mockJsonResponse({ ok: true, revision: "rev-2" });
      }
      return mockJsonResponse({ ok: true });
    });

    store.openCreateChannel("qq_official_bots");
    const wrapper = mount(AdminChannelDialog, { attachTo: document.body });
    await flushPromises();

    // Switch to reuse mode
    const reuseBtn = Array.from(document.body.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("复用已有 Bot 凭证"),
    )!;
    reuseBtn.click();
    await flushPromises();

    // Start group OpenID capture
    const captureBtn = Array.from(document.body.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("捕获群聊 OpenID"),
    )!;
    captureBtn.click();
    await flushPromises();

    const startReq = requests.find((r) => r.url === "/api/qq_openid/start");
    expect(startReq?.body).toMatchObject({
      app_id: "102001",
      source_bot_name: "bot_a",
      mode: "group",
    });
    expect(document.body.textContent).toContain("已复用在线指令监听连接");

    // Advance polling timer -> captures and auto-fills group_openid
    await vi.advanceTimersByTimeAsync(1500);
    await flushPromises();
    expect(document.body.textContent).toContain("GROUP_CAPTURED_999");

    const saveBtn = Array.from(document.body.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("保存并生效"),
    )!;
    saveBtn.click();
    await flushPromises();

    const commitReq = requests.find((r) => r.url === "/api/config/commit");
    expect(commitReq?.body.secret_copies).toEqual([
      { from: "BOT_A_CLIENT_SECRET", to: "QQ_BOT_1_CLIENT_SECRET" },
    ]);
    const bots = (commitReq?.body.config as Record<string, unknown>).qq_official_bots as Array<Record<string, unknown>>;
    expect(bots[1]).toMatchObject({
      name: "qq_bot_1",
      app_id: "102001",
      group_openid: "GROUP_CAPTURED_999",
    });
    wrapper.unmount();
  });

  it("stops active OpenID capture when dialog closes", async () => {
    const store = setupBaseStore();
    const stopSpy = vi.fn();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/qq_openid/start") return mockJsonResponse({ ok: true });
      if (url === "/api/qq_openid/status") {
        return mockJsonResponse({ ok: true, state: "waiting", mode: "user", seconds_left: 280 });
      }
      if (url === "/api/qq_openid/stop") {
        stopSpy();
        return mockJsonResponse({ ok: true });
      }
      return mockJsonResponse({ ok: true });
    });

    store.openEditChannel("qq-0");
    const wrapper = mount(AdminChannelDialog, { attachTo: document.body });
    await flushPromises();

    const captureBtn = Array.from(document.body.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("捕获私聊 OpenID"),
    )!;
    captureBtn.click();
    await flushPromises();

    const closeBtn = document.body.querySelector("button[aria-label='关闭弹窗']") as HTMLButtonElement;
    closeBtn.click();
    await flushPromises();

    expect(stopSpy).toHaveBeenCalledTimes(1);
    expect(store.channelDialogMode).toBe("closed");
    wrapper.unmount();
  });

  it("sends secret_renames on QQ bot rename and clears target_openid cleanly", async () => {
    const store = setupBaseStore();
    const requests: Array<{ url: string; body: Record<string, unknown> }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      requests.push({ url, body });
      return mockJsonResponse({ ok: true, revision: "rev-2" });
    });

    store.openEditChannel("qq-0");
    const wrapper = mount(AdminChannelDialog, { attachTo: document.body });
    await flushPromises();

    const nameInput = document.body.querySelector("input[placeholder='例如：personal_bot']") as HTMLInputElement;
    nameInput.value = "bot_a_new";
    nameInput.dispatchEvent(new Event("input"));

    const clearBtn = Array.from(document.body.querySelectorAll("button")).find((b) => b.textContent?.trim() === "清空")!;
    clearBtn.click();
    await flushPromises();

    expect(document.body.textContent).toContain("BOT_A_CLIENT_SECRET → BOT_A_NEW_CLIENT_SECRET");

    const saveBtn = Array.from(document.body.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("保存并生效"),
    )!;
    saveBtn.click();
    await flushPromises();

    const commitReq = requests.find((r) => r.url === "/api/config/commit");
    expect(commitReq?.body.secret_renames).toEqual([
      { from: "BOT_A_CLIENT_SECRET", to: "BOT_A_NEW_CLIENT_SECRET" },
    ]);
    const bots = (commitReq?.body.config as Record<string, unknown>).qq_official_bots as Array<Record<string, unknown>>;
    expect(bots[0].target_openid).toBe("");
    wrapper.unmount();
  });

  it("validates integer group_id for NapCat route and rejects non-numeric values", async () => {
    const store = setupBaseStore();
    const requests: Array<{ url: string; body: Record<string, unknown> }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      requests.push({ url, body });
      return mockJsonResponse({ ok: true, revision: "rev-2" });
    });

    store.openCreateChannel("napcat_routes");
    const wrapper = mount(AdminChannelDialog, { attachTo: document.body });
    await flushPromises();

    const gidInput = document.body.querySelector("input[placeholder='例如：123456789']") as HTMLInputElement;
    gidInput.value = "abc";
    gidInput.dispatchEvent(new Event("input"));
    await flushPromises();

    const saveBtn = Array.from(document.body.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("保存并生效"),
    )!;
    saveBtn.click();
    await flushPromises();

    expect(document.body.textContent).toContain("QQ 群号必须为纯数字");
    expect(requests).toHaveLength(0);

    gidInput.value = "987654321";
    gidInput.dispatchEvent(new Event("input"));
    await flushPromises();
    saveBtn.click();
    await flushPromises();

    const commitReq = requests.find((r) => r.url === "/api/config/commit");
    const routes = (commitReq?.body.config as Record<string, unknown>).napcat_routes as Array<Record<string, unknown>>;
    expect(routes[1].group_id).toBe(987654321);
    expect(typeof routes[1].group_id).toBe("number");
    wrapper.unmount();
  });

  it("commits Telegram Bot token using exact backend tg_token_env_key convention", async () => {
    const store = setupBaseStore();
    const requests: Array<{ url: string; body: Record<string, unknown> }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      requests.push({ url, body });
      return mockJsonResponse({ ok: true, revision: "rev-2" });
    });

    store.openCreateChannel("tg_bots");
    const wrapper = mount(AdminChannelDialog, { attachTo: document.body });
    await flushPromises();

    const nameInput = document.body.querySelector("input[placeholder='例如：tg_main']") as HTMLInputElement;
    nameInput.value = "my-news";
    nameInput.dispatchEvent(new Event("input"));

    const tokenInput = document.body.querySelector("input[placeholder='123456:ABC-DEF...']") as HTMLInputElement;
    tokenInput.value = "123456:SECRET";
    tokenInput.dispatchEvent(new Event("input"));
    await flushPromises();

    expect(document.body.textContent).toContain("MY_NEWS_TOKEN");

    const saveBtn = Array.from(document.body.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("保存并生效"),
    )!;
    saveBtn.click();
    await flushPromises();

    const commitReq = requests.find((r) => r.url === "/api/config/commit");
    expect(commitReq?.body.secret_updates).toEqual({ MY_NEWS_TOKEN: "123456:SECRET" });
    wrapper.unmount();
  });
});
