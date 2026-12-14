import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { mount, type VueWrapper } from "@vue/test-utils";
import { nextTick } from "vue";
import AdminAiPanel from "@/components/shared/AdminAiPanel.vue";
import { useAdminStore } from "@/core/stores/admin";

describe("AdminAiPanel Plan-A 3-tab structure & translation toggles", () => {
  let wrapper: VueWrapper | null = null;

  beforeEach(() => {
    setActivePinia(createPinia());
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ ok: true, providers: [], routes: {}, presets: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );
  });

  afterEach(() => {
    wrapper?.unmount();
    wrapper = null;
    vi.unstubAllGlobals();
  });

  it("hides capabilities card in providers and routes tabs (Plan A)", async () => {
    const store = useAdminStore();
    store.config = { translate: true };

    wrapper = mount(AdminAiPanel, { props: { subTab: "providers" } });
    await nextTick();
    expect(wrapper.find('[data-testid="ai-capabilities-panel"]').exists()).toBe(false);

    await wrapper.setProps({ subTab: "routes" });
    await nextTick();
    expect(wrapper.find('[data-testid="ai-capabilities-panel"]').exists()).toBe(false);
  });

  it("renders master switch and 4 domain translation toggles in capabilities tab", async () => {
    const store = useAdminStore();
    store.config = {
      translate: true,
      enable_voice_transcription: true,
      message_monitor: { enabled: true, translate: true },
      blog_monitor: { enabled: true, translate: true },
      social: { translate: true },
    };

    wrapper = mount(AdminAiPanel, { props: { subTab: "capabilities" } });
    await nextTick();

    expect(wrapper.find('[data-testid="ai-capabilities-panel"]').exists()).toBe(true);
    const master = wrapper.find('[data-testid="ai-switch-master"]');
    const msg = wrapper.find('[data-testid="ai-switch-message"]');
    const voice = wrapper.find('[data-testid="ai-switch-voice"]');
    const blog = wrapper.find('[data-testid="ai-switch-blog"]');
    const social = wrapper.find('[data-testid="ai-switch-social"]');

    expect((msg.element as HTMLInputElement).disabled).toBe(false);

    // Disable only message translation
    await msg.setValue(false);
    expect((store.config.message_monitor as Record<string, unknown>).translate).toBe(false);
    expect((blog.element as HTMLInputElement).checked).toBe(true);

    // Disable master switch -> disables all 4 sub-switches and displays banner
    await master.setValue(false);
    expect(store.config.translate).toBe(false);
    expect(wrapper.find('[data-testid="ai-master-off-banner"]').exists()).toBe(true);
    expect((msg.element as HTMLInputElement).disabled).toBe(true);
    expect((voice.element as HTMLInputElement).disabled).toBe(true);
    expect((blog.element as HTMLInputElement).disabled).toBe(true);
    expect((social.element as HTMLInputElement).disabled).toBe(true);
  });
});
