import { beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import AdminBotAdvancedPanel from "@/components/shared/AdminBotAdvancedPanel.vue";
import { useAdminStore } from "@/core/stores/admin";

describe("AdminBotAdvancedPanel OneBot group picker & AI chat cleanup", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("lets users select configured OneBot groups via checkboxes for inbound, photo, and AI chat without dead CPA fields", async () => {
    const store = useAdminStore();
    store.config = {
      napcat_routes: [
        { group_id: 533072575, remark: "闹闹群" },
        { group_id: 707891867, remark: "弱智群" },
      ],
      napcat_inbound: {
        enabled: true,
        listen_port: 46047,
        cooldown_seconds: 10,
        group_scope: "routes",
        allowed_groups: [],
      },
      napcat_photo: {
        enabled: true,
        group_scope: "routes",
        allowed_groups: ["533072575"],
      },
      napcat_ai_chat: {
        enabled: true,
        require_at: true,
        allowed_groups: ["533072575"],
        trigger_keywords: ["奈央"],
        system_prompt: "prompt",
      },
      ai_routes: {
        chat: [
          { provider_id: "gemini_primary", model: "gemini-4-neon", enabled: true },
          { provider_id: "gemini_primary", model: "gemini-4-carbon", enabled: true },
        ],
      },
    };

    const wrapper = mount(AdminBotAdvancedPanel);
    await flushPromises();

    // 1. Inbound: switch to selected -> sets group_scope="selected" and allows toggling groups by name
    await wrapper.find("button[data-testid='onebot-scope-inbound-selected']").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("闹闹群");
    expect(wrapper.text()).toContain("弱智群");
    expect((store.config.napcat_inbound as Record<string, unknown>).group_scope).toBe("selected");
    await wrapper.find("input[data-testid='onebot-group-inbound-707891867']").setValue(true);
    expect((store.config.napcat_inbound as Record<string, unknown>).allowed_groups).toEqual([
      "533072575",
      "707891867",
    ]);

    // 2. Photo tab: warns when legacy allowed_groups is inactive under group_scope=routes, then activates on click
    const photoTab = wrapper.findAll("button").find((b) => b.text().includes("随机美图指令"));
    await photoTab!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("检测到历史白名单 533072575");
    await wrapper.find("button[data-testid='onebot-scope-photo-selected']").trigger("click");
    await flushPromises();
    expect((store.config.napcat_photo as Record<string, unknown>).group_scope).toBe("selected");
    expect((store.config.napcat_photo as Record<string, unknown>).allowed_groups).toEqual(["533072575"]);

    // 3. AI chat tab: no dead cpa_base_url / cpa_model inputs, shows unified AI route badge + group checkboxes
    const chatTab = wrapper.findAll("button").find((b) => b.text().includes("AI 拟人群聊"));
    await chatTab!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).not.toContain("cpa_base_url");
    expect(wrapper.text()).not.toContain("cpa_model");
    expect(wrapper.text()).toContain("已配 2 个模型");
    expect(wrapper.text()).toContain("闹闹群");
    expect(wrapper.text()).toContain("弱智群");

    await wrapper.find("input[data-testid='onebot-group-aichat-707891867']").setValue(true);
    expect((store.config.napcat_ai_chat as Record<string, unknown>).allowed_groups).toEqual([
      "533072575",
      "707891867",
    ]);
  });
});
