import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import AdminChannelsManager from "@/components/shared/AdminChannelsManager.vue";
import { useAdminStore } from "@/core/stores/admin";

describe("AdminChannelsManager OneBot VNC conditional panel", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("hides OneBot VNC section completely when channels.napcat is false", async () => {
    const store = useAdminStore();
    store.config = {
      channels: { napcat: false, qq_official: true, tg: false },
    };

    const wrapper = mount(AdminChannelsManager);
    await flushPromises();
    expect(wrapper.text()).not.toContain("OneBot VNC 登录画面抓取");
  });

  it("renders collapsed by default when OneBot is enabled, loads status on expand, and previews snapshot", async () => {
    const store = useAdminStore();
    store.config = {
      channels: { napcat: true, qq_official: true, tg: false },
      onebot_vnc: {
        enabled: true,
        host: "snowluma-production",
        port: 5900,
      },
    };

    const createObjSpy = vi
      .spyOn(URL, "createObjectURL")
      .mockReturnValue("blob:http://localhost/mock-vnc-png");
    const revokeObjSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/onebot/vnc/status") {
        return {
          ok: true,
          status: 200,
          text: async () =>
            JSON.stringify({
              ok: true,
              enabled: true,
              configured: true,
              password_set: true,
              host: "snowluma-production",
              port: 5900,
            }),
        } as Response;
      }
      if (url === "/api/onebot/vnc/snapshot") {
        return {
          ok: true,
          status: 200,
          blob: async () => new Blob(["PNG"], { type: "image/png" }),
        } as Response;
      }
      return { ok: true, status: 200, text: async () => "{}" } as Response;
    });

    const wrapper = mount(AdminChannelsManager);
    await flushPromises();

    const details = wrapper.find("details");
    expect(details.exists()).toBe(true);
    expect((details.element as HTMLDetailsElement).open).toBe(false);
    expect(fetchSpy).not.toHaveBeenCalled();

    // Expand details -> lazily loads /api/onebot/vnc/status
    (details.element as HTMLDetailsElement).open = true;
    await details.trigger("toggle");
    await flushPromises();

    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/onebot/vnc/status",
      expect.objectContaining({ method: "GET" }),
    );
    expect(wrapper.text()).toContain(".env 密码已配置");

    // Click snapshot button -> fetches PNG blob and shows preview image
    const snapBtn = wrapper.findAll("button").find((b) => b.text().includes("抓取当前 OneBot 画面"));
    expect(snapBtn).toBeDefined();
    await snapBtn!.trigger("click");
    await flushPromises();

    expect(createObjSpy).toHaveBeenCalledTimes(1);
    const img = wrapper.find("img[alt='OneBot VNC 当前登录画面']");
    expect(img.exists()).toBe(true);
    expect(img.attributes("src")).toBe("blob:http://localhost/mock-vnc-png");

    wrapper.unmount();
    expect(revokeObjSpy).toHaveBeenCalledWith("blob:http://localhost/mock-vnc-png");
  });
});
