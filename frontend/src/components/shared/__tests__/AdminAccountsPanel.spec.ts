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
});
