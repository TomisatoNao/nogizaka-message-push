import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import AdminAccountsPanel from "@/components/shared/AdminAccountsPanel.vue";
import { useAdminStore } from "@/core/stores/admin";

describe("AdminAccountsPanel cross-group member picker", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("allows adding a yodel member whose numeric id matches an already monitored nogizaka46 member", async () => {
    const store = useAdminStore();
    store.config = {
      accounts: {
        nogi_acc: { group: "nogizaka46", auth: "web" },
        yodel_acc: { group: "yodel", auth: "web" },
      },
      monitor: [{ id: "1", name: "乃木坂成员A", account: "nogi_acc" }],
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/social/ig_session")) {
          return new Response(JSON.stringify({ ok: true, configured: false }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/api/subscriptions")) {
          return new Response(JSON.stringify({ ok: true, subscriptions: {} }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/api/members?account=nogi_acc")) {
          return new Response(
            JSON.stringify({
              ok: true,
              members: [{ id: "1", name: "乃木坂成员A", is_subscribed: true }],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/api/members?account=yodel_acc")) {
          return new Response(
            JSON.stringify({
              ok: true,
              members: [{ id: 1, name: "Yodel成员B", is_subscribed: true }],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );

    const wrapper = mount(AdminAccountsPanel, {
      global: {
        stubs: {
          Teleport: true,
        },
      },
    });
    await flushPromises();

    const openBtn = wrapper.findAll("button").find((b) => b.text().includes("添加监控成员"));
    expect(openBtn).toBeTruthy();
    await openBtn!.trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("乃木坂成员A");
    expect(wrapper.text()).toContain("✓ 已监控");

    const accountSelect = wrapper.find("select option[value='yodel_acc']").element.parentElement as HTMLSelectElement;
    accountSelect.value = "yodel_acc";
    await wrapper.find("select option[value='yodel_acc']").trigger("change");
    // Trigger change event directly on the <select> wrapping yodel_acc
    const selects = wrapper.findAll("select");
    const pickerSelect = selects.find((s) => s.find("option[value='yodel_acc']").exists());
    expect(pickerSelect).toBeTruthy();
    await pickerSelect!.setValue("yodel_acc");
    await flushPromises();

    expect(wrapper.text()).toContain("Yodel成员B");
    const addBtn = wrapper.findAll("button").find((b) => b.text().trim() === "+ 添加");
    expect(addBtn).toBeTruthy();

    await addBtn!.trigger("click");
    await flushPromises();

    expect(store.config.monitor).toEqual([
      { id: "1", name: "乃木坂成员A", account: "nogi_acc" },
      { id: "1", name: "Yodel成员B", account: "yodel_acc" },
    ]);
    expect(wrapper.findAll("button").find((b) => b.text().trim() === "+ 添加")).toBeUndefined();
    expect(wrapper.text()).toContain("✓ 已监控");
  });

  it("creates a new account with smart-parsed credentials atomically via PUT /api/config/commit and preserves unrelated monitor drafts", async () => {
    const store = useAdminStore();
    const initialConfig = {
      accounts: {
        nogi_main: { group: "nogizaka46", auth: "web" },
      },
      monitor: [{ id: "1", name: "成员甲", account: "nogi_main" }],
    };

    const requests: Array<{ url: string; method: string; body: Record<string, unknown> | null }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method || "GET";
        const body = typeof init?.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : null;
        requests.push({ url, method, body });

        if (url.endsWith("/api/health")) {
          return new Response(JSON.stringify({ ok: true }), { status: 200 });
        }
        if (url.endsWith("/api/status")) {
          return new Response(JSON.stringify({ ok: true, tokens: {} }), { status: 200 });
        }
        if (url.endsWith("/api/config")) {
          return new Response(
            JSON.stringify({
              ok: true,
              config: initialConfig,
              revision: "rev-1",
              cred_status: { nogi_main: { ok: true, expected: ["NOGI_MAIN_TOKEN", "NOGI_MAIN_COOKIE"] } },
            }),
            { status: 200 },
          );
        }
        if (url.includes("/api/logs")) {
          return new Response(JSON.stringify({ ok: true, entries: [] }), { status: 200 });
        }
        if (url.includes("/api/system/storage")) {
          return new Response(JSON.stringify({ ok: true }), { status: 200 });
        }
        if (url.includes("/api/subscriptions")) {
          return new Response(JSON.stringify({ ok: true, subscriptions: {} }), { status: 200 });
        }
        if (url.endsWith("/api/accounts/smart_parse")) {
          return new Response(
            JSON.stringify({
              ok: true,
              token: "jwt_parsed_123",
              cookie: "session=sess_parsed_456",
              extracted: ["access_token", "session Cookie"],
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/api/config/commit") && method === "PUT") {
          return new Response(
            JSON.stringify({
              ok: true,
              revision: "rev-2",
              updated: ["SAKU_NEW_COOKIE", "SAKU_NEW_TOKEN"],
              cred_status: {
                nogi_main: { ok: true },
                saku_new: { ok: true, expected: ["SAKU_NEW_TOKEN", "SAKU_NEW_COOKIE"] },
              },
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/api/accounts/verify")) {
          return new Response(JSON.stringify({ ok: true, msg: "握手成功" }), { status: 200 });
        }
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      }),
    );

    await store.loadOverview();
    // Simulate unsaved monitor draft on the same page
    (store.config!.monitor as Array<Record<string, unknown>>).push({
      id: "99",
      name: "未保存成员乙",
      account: "nogi_main",
    });

    const wrapper = mount(AdminAccountsPanel, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    const openCreateBtn = wrapper.findAll("button").find((b) => b.text().includes("新增账号"));
    expect(openCreateBtn).toBeTruthy();
    await openCreateBtn!.trigger("click");
    await flushPromises();

    const nameInput = wrapper.find("input[placeholder*='乃木坂主号']");
    await nameInput.setValue("樱坂新号");
    const advancedBtn = wrapper.findAll("button").find((b) => b.text().includes("自定义唯一 ID"));
    expect(advancedBtn).toBeTruthy();
    await advancedBtn!.trigger("click");

    const idInput = wrapper.find("input[placeholder*='留空自动生成']");
    await idInput.setValue("123-bad");
    await flushPromises();
    expect(wrapper.text()).toContain("仅支持小写字母开头");

    await idInput.setValue("saku_new");
    const groupSelect = wrapper.findAll("select").find((s) => s.find("option[value='sakurazaka46']").exists());
    expect(groupSelect).toBeTruthy();
    await groupSelect!.setValue("sakurazaka46");

    const curlBox = wrapper.find("textarea");
    await curlBox.setValue('curl "https://api.message.sakurazaka46.com/v2/signin" --data-raw "{}"');
    const parseBtn = wrapper.findAll("button").find((b) => b.text().includes("一键解析填入"));
    await parseBtn!.trigger("click");
    await flushPromises();

    const smartReq = requests.find((r) => r.url.endsWith("/api/accounts/smart_parse"));
    expect(smartReq?.body).toMatchObject({ account: "saku_new", group: "sakurazaka46" });

    const submitBtn = wrapper.findAll("button").find((b) => b.text().includes("创建并自动握手"));
    expect(submitBtn).toBeTruthy();
    await submitBtn!.trigger("click");
    await flushPromises();

    const commitReq = requests.find((r) => r.url.endsWith("/api/config/commit"));
    expect(commitReq).toBeTruthy();
    expect(commitReq!.body?.secret_updates).toEqual({
      SAKU_NEW_TOKEN: "jwt_parsed_123",
      SAKU_NEW_COOKIE: "session=sess_parsed_456",
    });
    const committedCfg = commitReq!.body?.config as { accounts: Record<string, unknown>; monitor: unknown[] };
    expect(committedCfg.accounts.saku_new).toEqual({ name: "樱坂新号", group: "sakurazaka46", auth: "web" });
    // Unsaved monitor draft is NOT accidentally committed by account creation
    expect(committedCfg.monitor).toEqual([{ id: "1", name: "成员甲", account: "nogi_main" }]);
    // And local unsaved monitor draft stays intact afterwards
    expect(store.config!.monitor).toHaveLength(2);
    expect(requests.some((r) => r.url.endsWith("/api/accounts/verify") && r.body?.account === "saku_new")).toBe(true);
    expect(store.revision).toBe("rev-2");
  });

  it("falls back to PUT /api/config/commit when saving credentials for an unsaved draft account, and preserves drafts on persisted credential update", async () => {
    const store = useAdminStore();
    const initialConfig = {
      accounts: {
        nogi_main: { group: "nogizaka46", auth: "web" },
      },
      monitor: [{ id: "1", name: "成员甲", account: "nogi_main" }],
    };

    const requests: Array<{ url: string; method: string; body: Record<string, unknown> | null }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method || "GET";
        const body = typeof init?.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : null;
        requests.push({ url, method, body });

        if (url.endsWith("/api/health")) return new Response(JSON.stringify({ ok: true }), { status: 200 });
        if (url.endsWith("/api/status")) return new Response(JSON.stringify({ ok: true, tokens: {} }), { status: 200 });
        if (url.endsWith("/api/config")) {
          return new Response(
            JSON.stringify({ ok: true, config: initialConfig, revision: "rev-10", cred_status: {} }),
            { status: 200 },
          );
        }
        if (url.includes("/api/logs")) return new Response(JSON.stringify({ ok: true, entries: [] }), { status: 200 });
        if (url.includes("/api/system/storage")) return new Response(JSON.stringify({ ok: true }), { status: 200 });
        if (url.includes("/api/subscriptions")) return new Response(JSON.stringify({ ok: true, subscriptions: {} }), { status: 200 });
        if (url.endsWith("/api/config/commit")) {
          return new Response(
            JSON.stringify({ ok: true, revision: "rev-11", updated: ["DRAFT_ACC_TOKEN"] }),
            { status: 200 },
          );
        }
        if (url.endsWith("/api/secrets")) {
          return new Response(
            JSON.stringify({ ok: true, revision: "rev-12", updated: ["NOGI_MAIN_TOKEN"] }),
            { status: 200 },
          );
        }
        if (url.endsWith("/api/accounts/verify")) {
          return new Response(JSON.stringify({ ok: true, msg: "凭证有效" }), { status: 200 });
        }
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      }),
    );

    await store.loadOverview();
    (store.config!.accounts as Record<string, Record<string, unknown>>).draft_acc = {
      group: "hinatazaka46",
      auth: "web",
    };
    (store.config!.monitor as Array<Record<string, unknown>>).push({
      id: "88",
      name: "保留草稿成员",
      account: "nogi_main",
    });

    const wrapper = mount(AdminAccountsPanel, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    expect(wrapper.text()).toContain("未保存草稿");

    // 1. Open credential modal on unsaved draft_acc -> must commit via /api/config/commit, not /api/secrets
    const credButtons = wrapper.findAll("button").filter((b) => b.text().includes("凭证 / 续期"));
    expect(credButtons).toHaveLength(2);
    await credButtons[1].trigger("click");
    await flushPromises();

    const tokenInput = wrapper.find("input[placeholder*='留空则保持原值不变']");
    await tokenInput.setValue("Bearer draft_jwt_tok");
    const saveCredBtn = wrapper.findAll("button").find((b) => b.text().includes("保存并自动握手"));
    await saveCredBtn!.trigger("click");
    await flushPromises();

    expect(requests.some((r) => r.url.endsWith("/api/secrets"))).toBe(false);
    const draftCommit = requests.find((r) => r.url.endsWith("/api/config/commit"));
    expect(draftCommit?.body?.secret_updates).toEqual({ DRAFT_ACC_TOKEN: "draft_jwt_tok" });
    expect(store.config!.monitor).toHaveLength(2);

    // 2. Open credential modal on persisted nogi_main -> uses /api/secrets and keeps monitor draft
    await credButtons[0].trigger("click");
    await flushPromises();
    const tokenInput2 = wrapper.find("input[placeholder*='留空则保持原值不变']");
    await tokenInput2.setValue("persisted_jwt_tok");
    const saveCredBtn2 = wrapper.findAll("button").find((b) => b.text().includes("保存并自动握手"));
    await saveCredBtn2!.trigger("click");
    await flushPromises();

    const secretsReq = requests.find((r) => r.url.endsWith("/api/secrets"));
    expect(secretsReq?.body).toMatchObject({
      account: "nogi_main",
      values: { NOGI_MAIN_TOKEN: "persisted_jwt_tok" },
    });
    expect(store.config!.monitor).toHaveLength(2);
    expect(store.revision).toBe("rev-12");
  });

  it("adds an account with Chinese display name and auto-generated immutable ID, plus optional custom ID", async () => {
    const store = useAdminStore();
    store.config = {
      accounts: {
        nogi_acc: { group: "nogizaka46", auth: "web" },
      },
      monitor: [],
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/subscriptions")) {
          return new Response(JSON.stringify({ ok: true, subscriptions: {} }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );

    const wrapper = mount(AdminAccountsPanel, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    // 1. Add via auto-generated ID
    const addAccBtn = wrapper.findAll("button").find((b) => b.text().includes("新增账号"));
    expect(addAccBtn).toBeTruthy();
    await addAccBtn!.trigger("click");

    const nameInput = wrapper.find("input[placeholder*='乃木坂主号']");
    await nameInput.setValue("乃木坂主号 · 五期生");
    const confirmAddBtn = wrapper.findAll("button").find((b) => b.text().includes("创建账号（稍后填凭证）"));
    expect(confirmAddBtn).toBeTruthy();
    await confirmAddBtn!.trigger("click");
    await flushPromises();

    const accounts = store.config.accounts as Record<string, Record<string, unknown>>;
    const generatedIds = Object.keys(accounts).filter((k) => k !== "nogi_acc");
    expect(generatedIds).toHaveLength(1);
    const genId = generatedIds[0];
    expect(genId).toMatch(/^nogi_[a-z0-9]{6}$/);
    expect(accounts[genId]).toEqual({
      name: "乃木坂主号 · 五期生",
      group: "nogizaka46",
      auth: "web",
    });
    expect(wrapper.text()).toContain("乃木坂主号 · 五期生");
    expect(wrapper.text()).toContain(`ID: ${genId}`);

    // 2. Add via custom ID in advanced options
    await addAccBtn!.trigger("click");
    await wrapper.find("input[placeholder*='乃木坂主号']").setValue("樱坂备用号");
    const advBtn = wrapper.findAll("button").find((b) => b.text().includes("自定义唯一 ID"));
    await advBtn!.trigger("click");
    await wrapper.find("input[placeholder*='留空自动生成']").setValue("sakura_custom_1");
    await wrapper.findAll("button").find((b) => b.text().includes("创建账号（稍后填凭证）"))!.trigger("click");
    await flushPromises();

    expect(accounts.sakura_custom_1).toEqual({
      name: "樱坂备用号",
      group: "nogizaka46",
      auth: "web",
    });
  });

  it("renames an account display name in place without breaking bound monitor members or calling /api/accounts/rename", async () => {
    const store = useAdminStore();
    store.config = {
      accounts: {
        nogi_k8x2m9: { name: "旧显示名称", group: "nogizaka46", auth: "web" },
      },
      monitor: [{ id: "42", name: "冨里 奈央", account: "nogi_k8x2m9" }],
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/subscriptions")) {
        return new Response(
          JSON.stringify({
            ok: true,
            subscriptions: {
              "nogi_k8x2m9:42": {
                account_id: "nogi_k8x2m9",
                member_id: "42",
                member_name: "冨里 奈央",
                state: "active",
                is_active: true,
              },
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(AdminAccountsPanel, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    expect(wrapper.text()).toContain("旧显示名称");
    expect(wrapper.text()).toContain("✓ 已订阅");

    const renameBtn = wrapper.findAll("button").find((b) => b.text().trim() === "改名");
    expect(renameBtn).toBeTruthy();
    await renameBtn!.trigger("click");

    expect(wrapper.text()).toContain("唯一 ID：nogi_k8x2m9");
    const renameInput = wrapper.findAll("input").find((i) => (i.element as HTMLInputElement).value === "旧显示名称");
    expect(renameInput).toBeTruthy();
    await renameInput!.setValue("新中文名称 · 主号");

    const confirmRenameBtn = wrapper.findAll("button").find((b) => b.text().trim() === "确认修改");
    await confirmRenameBtn!.trigger("click");
    await flushPromises();

    // Must not call legacy /api/accounts/rename
    const calledUrls = fetchMock.mock.calls.map((c) => String(c[0]));
    expect(calledUrls.some((u) => u.includes("/api/accounts/rename"))).toBe(false);

    // Immutable key and monitor[].account remain intact
    const accounts = store.config.accounts as Record<string, Record<string, unknown>>;
    expect(Object.keys(accounts)).toEqual(["nogi_k8x2m9"]);
    expect(accounts.nogi_k8x2m9.name).toBe("新中文名称 · 主号");
    expect(store.config.monitor).toEqual([{ id: "42", name: "冨里 奈央", account: "nogi_k8x2m9" }]);

    // New display name renders in both card and monitor table, subscription remains active
    expect(wrapper.text()).toContain("新中文名称 · 主号");
    expect(wrapper.text()).toContain("✓ 已订阅");
  });

  it("opens member social binding modal, strips leading @, and saves showroom key cleanly", async () => {
    const store = useAdminStore();
    store.config = {
      accounts: {
        nogi_k8x2m9: { name: "乃木坂主号", group: "nogizaka46", auth: "web" },
      },
      monitor: [{ id: "42", name: "冨里 奈央", account: "nogi_k8x2m9", social: { live: "legacy_room" } }],
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ ok: true, subscriptions: {} }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    const wrapper = mount(AdminAccountsPanel, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    const socialBtn = wrapper.findAll("button").find((b) => b.text().trim() === "社媒绑定");
    expect(socialBtn).toBeTruthy();
    await socialBtn!.trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("社媒绑定 · 冨里 奈央");
    const xInput = wrapper.find("input[placeholder*='nogizaka46']");
    const igInput = wrapper.find("input[placeholder*='nao.tomisato_official']");
    const ttInput = wrapper.find("input[placeholder*='TikTok']");
    const srInput = wrapper.find("input[placeholder*='SHOWROOM']");
    expect((srInput.element as HTMLInputElement).value).toBe("legacy_room");

    await xInput.setValue("@nao_x");
    await igInput.setValue("@nao.ig");
    await ttInput.setValue("@nao.tt");
    await srInput.setValue("nao_showroom");

    const applyBtn = wrapper.findAll("button").find((b) => b.text().trim() === "应用社媒绑定到草稿");
    expect(applyBtn).toBeTruthy();
    await applyBtn!.trigger("click");
    await flushPromises();

    const monitorItem = (store.config.monitor as Array<Record<string, unknown>>)[0];
    expect(monitorItem.social).toEqual({
      x: "nao_x",
      instagram: "nao.ig",
      tiktok: "nao.tt",
      showroom: "nao_showroom",
    });
    expect(wrapper.text()).not.toContain("应用社媒绑定到草稿");
  });
});
