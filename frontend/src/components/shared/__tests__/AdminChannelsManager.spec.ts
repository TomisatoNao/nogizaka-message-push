import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import AdminChannelsManager from "@/components/shared/AdminChannelsManager.vue";
import { useAdminStore } from "@/core/stores/admin";

function mockJsonResponse(data: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(data),
  } as Response;
}

describe("AdminChannelsManager social parse preview and manual push", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("renders parsed images and sends valid channel target IDs without broadcasting", async () => {
    const store = useAdminStore();
    store.config = {
      channels: {
        qq_official: true,
        napcat: true,
        tg: true,
      },
      qq_official_bots: [
        { name: "个人bot", app_id: "a1", target_openid: "openid_u1", group_openid: "" },
        { name: "何巧可Blog bot", app_id: "a2", target_openid: "", group_openid: "openid_g2" },
      ],
      napcat_routes: [
        { group_id: 533072575, remark: "闹闹群" },
        { group_id: 707891867, remark: "弱智群" },
      ],
      tg_bots: [
        { name: "坂道tgbot", target_chat: "-100123456" },
      ],
    };

    const calls: Array<{ url: string; body: Record<string, unknown> }> = [];
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      calls.push({ url, body });
      if (url === "/api/social/parse_post") {
        return mockJsonResponse({
          ok: true,
          platform: "instagram",
          author: "nao.tomisato_official",
          text: "紅葉観に行ってきた",
          timestamp: "2026-12-09 22:00:00 JST",
          media_count: 2,
          media: [
            {
              type: "image",
              url: "https://scontent.cdninstagram.com/p1.jpg",
              preview_url: "/api/social/preview_media/tok_img_1",
            },
            {
              type: "video",
              url: "https://scontent.cdninstagram.com/v1.mp4",
            },
          ],
          extra: { url: "https://www.instagram.com/p/DgubC1sjj97/?img_index=1" },
        });
      }
      if (url === "/api/social/manual_push") {
        return mockJsonResponse({
          ok: true,
          platform: "instagram",
          author: "nao.tomisato_official",
          text: "紅葉観に行ってきた",
          translation: "去赏红叶了",
          media_count: 2,
          media: [
            {
              type: "image",
              url: "https://scontent.cdninstagram.com/p1.jpg",
              preview_url: "/api/social/preview_media/tok_img_1",
            },
          ],
          delivery: {
            outcome: "success",
            matched_routes: 1,
            attempted_routes: 1,
            success_routes: 1,
            failed_routes: 0,
            skipped_routes: 0,
          },
        });
      }
      return mockJsonResponse({ ok: true });
    });

    const wrapper = mount(AdminChannelsManager);
    await flushPromises();

    const urlInput = wrapper.find("input[type='url']");
    await urlInput.setValue("https://www.instagram.com/p/DgubC1sjj97/?img_index=1");
    const parseBtn = wrapper.findAll("button").find((b) => b.text().trim() === "解析");
    await parseBtn!.trigger("click");
    await flushPromises();

    // Verify image preview uses preview_url and video preview renders
    const imgs = wrapper.findAll("img");
    expect(imgs).toHaveLength(1);
    expect(imgs[0].attributes("src")).toBe("/api/social/preview_media/tok_img_1");
    expect(imgs[0].attributes("referrerpolicy")).toBe("no-referrer");
    expect(wrapper.text()).toContain("媒体预览（共 2 项）");
    expect(wrapper.text()).toContain("视频媒体");

    // Select only "闹闹群"
    const naonaoBtn = wrapper.findAll("button").find((b) => b.text().includes("闹闹群 (533072575)"));
    expect(naonaoBtn).toBeDefined();
    await naonaoBtn!.trigger("click");
    await flushPromises();

    const pushBtn = wrapper.findAll("button").find((b) => b.text().includes("手动推送选中通道"));
    expect(pushBtn?.text()).toContain("（1）");
    await pushBtn!.trigger("click");
    await flushPromises();

    expect(fetchSpy).toHaveBeenCalledTimes(2);
    const manualCall = calls.find((c) => c.url === "/api/social/manual_push");
    expect(manualCall).toBeDefined();
    expect(manualCall!.body).toEqual({
      url: "https://www.instagram.com/p/DgubC1sjj97/?img_index=1",
      translate: true,
      archive: true,
      channels: ["napcat:533072575"],
    });
    expect(manualCall!.body.targets).toBeUndefined();
    expect(wrapper.text()).toContain("已推送 1/1 个通道");
    expect(wrapper.text()).toContain("去赏红叶了");

    // Clear selection and push again -> omits `channels` so backend defaults to all enabled routes
    await naonaoBtn!.trigger("click");
    await flushPromises();
    const allPushBtn = wrapper.findAll("button").find((b) => b.text().includes("手动推送（全部已启用通道）"));
    expect(allPushBtn).toBeDefined();
    await allPushBtn!.trigger("click");
    await flushPromises();

    const lastCall = calls[calls.length - 1];
    expect(lastCall.url).toBe("/api/social/manual_push");
    expect(lastCall.body.channels).toBeUndefined();
  });

  it("filters target list by global channels toggles and maps qq_official private/group + tg targets accurately", async () => {
    const store = useAdminStore();
    store.config = {
      channels: {
        qq_official: true,
        napcat: false,
        tg: true,
      },
      qq_official_bots: [
        { name: "个人bot", target_openid: "u1", group_openid: "g1" },
      ],
      napcat_routes: [
        { group_id: 533072575, remark: "闹闹群" },
      ],
      tg_bots: [
        { name: "坂道tgbot", remark: "坂道频道", target_chat: "@sakamichi_ch" },
      ],
    };

    const calls: Array<{ url: string; body: Record<string, unknown> }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      calls.push({ url, body });
      if (url === "/api/social/parse_post") {
        return mockJsonResponse({
          ok: true,
          platform: "x",
          author: "tester",
          text: "hello",
          media: [],
        });
      }
      return mockJsonResponse({
        ok: true,
        delivery: { outcome: "success", matched_routes: 2, success_routes: 2 },
      });
    });

    const wrapper = mount(AdminChannelsManager);
    await flushPromises();
    await wrapper.find("input[type='url']").setValue("https://x.com/tester/status/123");
    await wrapper.findAll("button").find((b) => b.text().trim() === "解析")!.trigger("click");
    await flushPromises();

    // NapCat disabled -> 闹闹群 should not appear in manual push targets
    const targetBtns = wrapper.findAll("button").map((b) => b.text());
    expect(targetBtns.some((t) => t.includes("个人bot · 私聊"))).toBe(true);
    expect(targetBtns.some((t) => t.includes("个人bot · 群聊"))).toBe(true);
    expect(targetBtns.some((t) => t.includes("TG · 坂道频道"))).toBe(true);
    expect(targetBtns.some((t) => t === "闹闹群 (533072575)")).toBe(false);

    await wrapper.findAll("button").find((b) => b.text().includes("个人bot · 私聊"))!.trigger("click");
    await wrapper.findAll("button").find((b) => b.text().includes("TG · 坂道频道"))!.trigger("click");
    await wrapper.findAll("button").find((b) => b.text().includes("手动推送选中通道"))!.trigger("click");
    await flushPromises();

    const pushCall = calls.find((c) => c.url === "/api/social/manual_push");
    expect(pushCall!.body.channels).toEqual(["official:个人bot:private", "tg:@sakamichi_ch"]);
  });

  it("reads/writes canonical channels.tg switch, displays status badges, and builds valid test push targets", async () => {
    const store = useAdminStore();
    store.config = {
      channels: {
        qq_official: true,
        napcat: false,
        tg: false,
        telegram: true,
      },
      qq_official_bots: [
        { name: "main_qq", remark: "主QQBot", app_id: "102001", target_openid: "u1", group_openid: "g1" },
      ],
      napcat_routes: [{ group_id: 533072575, remark: "闹闹群" }],
      tg_bots: [{ name: "tg_main", remark: "坂道频道", target_chat: "@sakamichi_ch" }],
    };
    store.qqBotStatus = [
      { name: "main_qq", app_id: true, client_secret: true, target_openid: true, group_openid: true, ok: true },
    ];
    store.envStatus = {
      tg_bots: {
        tg_main: { env_key: "TG_MAIN_TOKEN", configured: false },
      },
    };

    const calls: Array<{ url: string; body: Record<string, unknown> }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      calls.push({ url, body });
      return mockJsonResponse({ ok: true, message: "测试推送成功发送" });
    });

    const wrapper = mount(AdminChannelsManager);
    await flushPromises();

    // Canonical channels.tg is false -> switch displays 已关闭, toggling writes channels.tg=true & deletes channels.telegram
    const tgSwitch = wrapper.findAll("button").find((b) => b.text().includes("Telegram Bot 总开关"))!;
    expect(tgSwitch.text()).toContain("已关闭");
    await tgSwitch.trigger("click");
    await flushPromises();
    const chCfg = store.config!.channels as Record<string, unknown>;
    expect(chCfg.tg).toBe(true);
    expect(chCfg.telegram).toBeUndefined();

    // Status badges rendered
    expect(wrapper.text()).toContain("凭证就绪");
    expect(wrapper.text()).toContain("缺少 Token");
    expect(wrapper.text()).toContain("群 533072575");

    // Test push targets: QQ Official uses bot_name|private / bot_name|group, TG sends channel="tg" + target=bot_name
    const channelSelect = wrapper.find("[data-testid='test-push-channel']");
    const targetSelect = wrapper.find("[data-testid='test-push-target']");
    await channelSelect.setValue("qq_official");
    await flushPromises();
    const qqOptions = targetSelect.findAll("option").map((o) => o.attributes("value"));
    expect(qqOptions).toEqual(["main_qq|private", "main_qq|group"]);
    await targetSelect.setValue("main_qq|group");
    const sendBtn = wrapper.findAll("button").find((b) => b.text().includes("发送测试推送"))!;
    await sendBtn.trigger("click");
    await flushPromises();
    expect(calls[calls.length - 1]).toMatchObject({
      url: "/api/test_push",
      body: { channel: "qq_official", target: "main_qq|group" },
    });

    await channelSelect.setValue("tg");
    await flushPromises();
    await sendBtn.trigger("click");
    await flushPromises();
    expect(calls[calls.length - 1]).toMatchObject({
      url: "/api/test_push",
      body: { channel: "tg", target: "tg_main" },
    });
  });
});
