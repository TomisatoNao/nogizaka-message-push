import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import AdminChannelsManager from "@/components/shared/AdminChannelsManager.vue";
import { useAdminStore } from "@/core/stores/admin";

describe("AdminChannelsManager OneBot login QR conditional panel", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("hides OneBot QR section completely when channels.napcat is false", async () => {
    const store = useAdminStore();
    store.config = {
      channels: { napcat: false, qq_official: true, tg: false },
    };

    const wrapper = mount(AdminChannelsManager);
    await flushPromises();
    expect(wrapper.text()).not.toContain("OneBot 登录画面 / 二维码抓取");
  });

  it("renders collapsed by default, supports vnc/http_image switching, and previews snapshot", async () => {
    const store = useAdminStore();
    store.config = {
      channels: { napcat: true, qq_official: true, tg: false },
      onebot_qr: {
        enabled: true,
        provider: "vnc",
        vnc_host: "onebot-host",
        vnc_port: 5900,
        http_url: "",
      },
    };

    const createObjSpy = vi
      .spyOn(URL, "createObjectURL")
      .mockReturnValue("blob:http://localhost/mock-qr-png");
    const revokeObjSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/onebot/login_qr/status") {
        return {
          ok: true,
          status: 200,
          text: async () =>
            JSON.stringify({
              ok: true,
              enabled: true,
              provider: "vnc",
              configured: true,
              secret_set: true,
              vnc_host: "onebot-host",
              vnc_port: 5900,
            }),
        } as Response;
      }
      if (url === "/api/onebot/login_qr/snapshot") {
        return {
          ok: true,
          status: 200,
          blob: async () => new Blob(["PNG"], { type: "image/png" }),
        } as Response;
      }
      if (url === "/api/onebot/login_qr/click") {
        return {
          ok: true,
          status: 200,
          blob: async () => new Blob(["PNG2"], { type: "image/png" }),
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

    // Expand details -> lazily loads /api/onebot/login_qr/status
    (details.element as HTMLDetailsElement).open = true;
    await details.trigger("toggle");
    await flushPromises();

    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/onebot/login_qr/status",
      expect.objectContaining({ method: "GET" }),
    );
    expect(wrapper.text()).toContain(".env 密钥已配置");

    // Switch provider to http_image -> renders http_url input
    const providerSelect = wrapper.find("select");
    await providerSelect.setValue("http_image");
    await flushPromises();
    expect(wrapper.text()).toContain("HTTP 取码接口 URL");
    expect(wrapper.text()).toContain("ONEBOT_QR_HTTP_TOKEN");

    // Switch back to vnc and click snapshot
    await providerSelect.setValue("vnc");
    await flushPromises();
    const snapBtn = wrapper.findAll("button").find((b) => b.text().includes("抓取当前 OneBot 登录画面"));
    expect(snapBtn).toBeDefined();
    await snapBtn!.trigger("click");
    await flushPromises();

    expect(createObjSpy).toHaveBeenCalledTimes(1);
    const img = wrapper.find("img[alt='OneBot 当前登录画面']");
    expect(img.exists()).toBe(true);
    expect(img.attributes("src")).toBe("blob:http://localhost/mock-qr-png");

    wrapper.unmount();
    expect(revokeObjSpy).toHaveBeenCalledWith("blob:http://localhost/mock-qr-png");
  });

  it("supports opt-in VNC click refresh button and preview image click", async () => {
    const store = useAdminStore();
    store.config = {
      channels: { napcat: true, qq_official: true, tg: false },
      onebot_qr: {
        enabled: true,
        provider: "vnc",
        vnc_host: "onebot-host",
        vnc_port: 5900,
        allow_vnc_click: true,
        vnc_refresh_click: "1159,503",
      },
    };

    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:http://localhost/mock-clicked-png");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/onebot/login_qr/status") {
        return { ok: true, status: 200, text: async () => JSON.stringify({ ok: true, secret_set: true }) } as Response;
      }
      return { ok: true, status: 200, blob: async () => new Blob(["PNG"], { type: "image/png" }) } as Response;
    });

    const wrapper = mount(AdminChannelsManager);
    const details = wrapper.find("details");
    (details.element as HTMLDetailsElement).open = true;
    await details.trigger("toggle");
    await flushPromises();

    expect(wrapper.text()).toContain("刷新按钮坐标");
    const refreshBtn = wrapper.findAll("button").find((b) => b.text().includes("点击刷新并重抓"));
    expect(refreshBtn).toBeDefined();
    await refreshBtn!.trigger("click");
    await flushPromises();

    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/onebot/login_qr/click",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ use_refresh_point: true }),
      }),
    );

    const img = wrapper.find("img[alt='OneBot 当前登录画面']");
    expect(img.exists()).toBe(true);
    Object.defineProperty(img.element, "getBoundingClientRect", {
      value: () => ({ left: 100, top: 200, width: 400, height: 200 }),
    });
    await img.trigger("click", { clientX: 300, clientY: 250 });
    await flushPromises();

    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/onebot/login_qr/click",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ x_ratio: 0.5, y_ratio: 0.25 }),
      }),
    );
  });
});
