import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import AiProviderManager from "@/components/shared/AiProviderManager.vue";
import AiScenarioRouter from "@/components/shared/AiScenarioRouter.vue";
import AdminAiPanel from "@/components/shared/AdminAiPanel.vue";
import { useAdminStore } from "@/core/stores/admin";

const MOCK_PRESETS = [
  {
    id: "openai",
    name: "OpenAI",
    default_protocol: "openai_responses",
    default_base_url: "https://api.openai.com",
    default_chat_path: "/v1/responses",
    default_models_path: "/v1/models",
    supports_vision: true,
    supports_audio: false,
    description: "OpenAI 官方 API",
  },
  {
    id: "deepseek",
    name: "DeepSeek",
    default_protocol: "anthropic_messages",
    default_base_url: "https://api.deepseek.com",
    default_chat_path: "/anthropic/v1/messages",
    default_models_path: "/models",
    supports_vision: false,
    supports_audio: false,
    description: "DeepSeek 官方 Anthropic 兼容端点",
  },
  {
    id: "gemini",
    name: "Google Gemini",
    default_protocol: "gemini",
    default_base_url: "https://generativelanguage.googleapis.com",
    default_chat_path: "/v1beta/models/{model}:generateContent",
    default_models_path: "/v1beta/models?pageSize=1000",
    supports_vision: true,
    supports_audio: true,
    description: "Google Gemini 原生 API",
  },
  {
    id: "custom",
    name: "自定义兼容渠道 (CPA / OneAPI / OpenRouter / Ollama)",
    default_protocol: "openai_chat",
    default_base_url: "",
    default_chat_path: "",
    default_models_path: "/v1/models",
    supports_vision: true,
    supports_audio: false,
    description: "自定义中转网关或本地模型服务",
  },
];

function mockFetchHandler(
  overrides?: (url: string, init?: RequestInit) => Response | Promise<Response> | null,
) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (overrides) {
      const custom = await overrides(url, init);
      if (custom) return custom;
    }
    if (url.includes("/api/ai/presets")) {
      return new Response(JSON.stringify({ ok: true, presets: MOCK_PRESETS }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.includes("/api/ai/providers/models")) {
      return new Response(
        JSON.stringify({
          ok: true,
          models: [
            { id: "gpt-4o", display_name: "GPT-4o" },
            { id: "gpt-5-mini", display_name: "GPT-5 Mini" },
          ],
          total_raw: 2,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.includes("/api/ai/providers/test")) {
      return new Response(
        JSON.stringify({
          ok: true,
          latency_ms: 128,
          model: "gpt-4o",
          message: "连接成功",
          error_code: "",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
}

describe("AiProviderManager", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("renders configured, keyless ('免密钥'), unconfigured, and cooling badges on provider cards", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [
        {
          id: "openai_main",
          name: "OpenAI 主渠道",
          preset: "openai",
          protocol: "openai_responses",
          base_url: "https://api.openai.com",
          auth_mode: "api_key",
          api_key_env: "AI_PROVIDER_OPENAI_MAIN_API_KEY",
          enabled: true,
        },
        {
          id: "local_ollama",
          name: "本地 Ollama",
          preset: "custom",
          protocol: "openai_chat",
          base_url: "http://127.0.0.1:11434",
          auth_mode: "none",
          api_key_env: "",
          enabled: true,
        },
        {
          id: "deepseek_unconf",
          name: "DeepSeek 备用",
          preset: "deepseek",
          protocol: "anthropic_messages",
          base_url: "https://api.deepseek.com",
          auth_mode: "api_key",
          api_key_env: "AI_PROVIDER_DEEPSEEK_UNCONF_API_KEY",
          enabled: true,
        },
      ],
      ai_routes: {},
    };
    store.envStatus = {
      ai_providers: {
        openai_main: {
          env_key: "AI_PROVIDER_OPENAI_MAIN_API_KEY",
          auth_mode: "api_key",
          configured: true,
          cooling_remaining: 45,
        },
        local_ollama: {
          env_key: "",
          auth_mode: "none",
          configured: true,
          cooling_remaining: 0,
        },
        deepseek_unconf: {
          env_key: "AI_PROVIDER_DEEPSEEK_UNCONF_API_KEY",
          auth_mode: "api_key",
          configured: false,
          cooling_remaining: 0,
        },
      },
    };

    vi.stubGlobal("fetch", mockFetchHandler());

    const wrapper = mount(AiProviderManager, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    const text = wrapper.text();
    expect(text).toContain("OpenAI 主渠道");
    expect(text).toContain("✓ 已配置");
    expect(text).toContain("45s");

    expect(text).toContain("本地 Ollama");
    expect(text).toContain("免密钥");

    expect(text).toContain("DeepSeek 备用");
    expect(text).toContain("✗ 未配置");
  });

  it("opens create modal with presets (OpenAI, DeepSeek, Custom), toggles auth_mode='none' on Custom, and commits secrets atomically", async () => {
    const store = useAdminStore();
    store.revision = "rev-10";
    store.config = {
      ai_providers: [],
      ai_routes: {},
    };
    store.envStatus = { ai_providers: {} };

    const commitPayloads: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      mockFetchHandler((url, init) => {
        if (url.includes("/api/config/commit") && init?.method === "PUT") {
          commitPayloads.push(JSON.parse(String(init.body || "{}")));
          return new Response(
            JSON.stringify({
              ok: true,
              revision: "rev-11",
              env_status: {
                ai_providers: {
                  local_cpa: {
                    env_key: "",
                    auth_mode: "none",
                    configured: true,
                    cooling_remaining: 0,
                  },
                },
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return null;
      }),
    );

    const wrapper = mount(AiProviderManager, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    const addBtn = wrapper.findAll("button").find((b) => b.text().includes("新增渠道"));
    expect(addBtn).toBeTruthy();
    await addBtn!.trigger("click");
    await flushPromises();

    const modalText = wrapper.text();
    expect(modalText).toContain("OpenAI");
    expect(modalText).toContain("DeepSeek");
    expect(modalText).toContain("自定义兼容渠道");

    // Select Custom preset
    const customPresetBtn = wrapper.findAll("button").find((b) => b.text().includes("自定义兼容渠道"));
    expect(customPresetBtn).toBeTruthy();
    await customPresetBtn!.trigger("click");
    await flushPromises();

    // Custom preset shows keyless toggle ("免密钥（如本地 Ollama）")
    const keylessCheckbox = wrapper.find("input[data-testid='ai-keyless-toggle']");
    expect(keylessCheckbox.exists()).toBe(true);
    await keylessCheckbox.setValue(true);

    // Fill id, name, base_url
    await wrapper.find("input[data-testid='ai-provider-id']").setValue("local_cpa");
    await wrapper.find("input[data-testid='ai-provider-name']").setValue("本地 Ollama");
    await wrapper.find("input[data-testid='ai-provider-base-url']").setValue("http://127.0.0.1:11434");

    const saveBtn = wrapper.find("button[data-testid='ai-provider-save']");
    expect(saveBtn.exists()).toBe(true);
    await saveBtn.trigger("click");
    await flushPromises();

    const providers = store.config.ai_providers as Array<Record<string, unknown>>;
    expect(providers).toHaveLength(1);
    expect(providers[0].id).toBe("local_cpa");
    expect(providers[0].preset).toBe("custom");
    expect(providers[0].auth_mode).toBe("none");
    expect(providers[0].api_key).toBeUndefined();
    expect(commitPayloads).toHaveLength(1);
    expect((store.envStatus.ai_providers as Record<string, Record<string, unknown>>).local_cpa?.auth_mode).toBe("none");
  });

  it("shows legacy compatibility notice when ai_providers is empty and migrates legacy keys in one click", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [],
      ai_routes: {},
      gemini_primary_models: [{ name: "gemini-2.5-flash", url: "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent" }],
      gemini_models: [{ name: "gemini-2.5-flash-lite", url: "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent" }],
    };
    store.envStatus = {
      GEMINI_PRIMARY_API_KEY: true,
      GEMINI_API_KEY: true,
      ZHIPU_API_KEY: false,
      ai_providers: {},
    };

    vi.stubGlobal("fetch", mockFetchHandler());

    const wrapper = mount(AiProviderManager, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    expect(wrapper.text()).toContain("GEMINI_PRIMARY_API_KEY");
    expect(wrapper.text()).toContain("GEMINI_API_KEY");

    const migrateBtn = wrapper.findAll("button").find((b) => b.text().includes("转为新版多渠道管理"));
    expect(migrateBtn).toBeTruthy();
    await migrateBtn!.trigger("click");
    await flushPromises();

    const providers = store.config.ai_providers as Array<Record<string, unknown>>;
    expect(providers.length).toBeGreaterThanOrEqual(2);
    expect(providers.some((p) => p.api_key_env === "GEMINI_PRIMARY_API_KEY")).toBe(true);
    expect(providers.some((p) => p.api_key_env === "GEMINI_API_KEY")).toBe(true);

    const routes = store.config.ai_routes as Record<string, Array<Record<string, unknown>>>;
    expect(Array.isArray(routes.message)).toBe(true);
    expect(routes.message.length).toBeGreaterThan(0);
  });

  it("offers optional .env key removal when deleting a provider with AI_PROVIDER_* api_key_env", async () => {
    const store = useAdminStore();
    store.revision = "rev-20";
    store.config = {
      ai_providers: [
        {
          id: "openai_main",
          name: "OpenAI 主渠道",
          preset: "openai",
          protocol: "openai_responses",
          base_url: "https://api.openai.com",
          auth_mode: "api_key",
          api_key_env: "AI_PROVIDER_OPENAI_MAIN_API_KEY",
          enabled: true,
        },
      ],
      ai_routes: {
        message: [{ provider_id: "openai_main", model: "gpt-4o", thinking: "auto", enabled: true }],
      },
    };
    store.envStatus = {
      ai_providers: {
        openai_main: {
          env_key: "AI_PROVIDER_OPENAI_MAIN_API_KEY",
          auth_mode: "api_key",
          configured: true,
          cooling_remaining: 0,
        },
      },
    };

    const secretDeletePayloads: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      mockFetchHandler((url, init) => {
        if (url.includes("/api/secrets") && init?.method === "POST") {
          secretDeletePayloads.push(JSON.parse(String(init.body || "{}")));
          return new Response(
            JSON.stringify({ ok: true, revision: "rev-21", removed: ["AI_PROVIDER_OPENAI_MAIN_API_KEY"], env_status: { ai_providers: {} } }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return null;
      }),
    );

    const wrapper = mount(AiProviderManager, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    const delBtn = wrapper.find("button[data-testid='ai-provider-delete-openai_main']");
    expect(delBtn.exists()).toBe(true);
    await delBtn.trigger("click");
    await flushPromises();

    const removeEnvCheckbox = wrapper.find("input[data-testid='ai-delete-remove-env']");
    expect(removeEnvCheckbox.exists()).toBe(true);
    await removeEnvCheckbox.setValue(true);

    const confirmBtn = wrapper.find("button[data-testid='ai-delete-confirm']");
    await confirmBtn.trigger("click");
    await flushPromises();

    expect((store.config.ai_providers as unknown[]).length).toBe(0);
    expect((store.config.ai_routes as Record<string, unknown[]>).message).toHaveLength(0);
    expect(secretDeletePayloads).toHaveLength(1);
    expect(secretDeletePayloads[0]).toEqual({
      remove: ["AI_PROVIDER_OPENAI_MAIN_API_KEY"],
      expected_revision: "rev-20",
    });
  });

  it("keeps provider and routes intact and shows inline error when secret removal fails on delete", async () => {
    const store = useAdminStore();
    store.revision = "rev-22";
    store.config = {
      ai_providers: [
        {
          id: "openai_main",
          name: "OpenAI 主渠道",
          preset: "openai",
          protocol: "openai_responses",
          base_url: "https://api.openai.com",
          auth_mode: "api_key",
          api_key_env: "AI_PROVIDER_OPENAI_MAIN_API_KEY",
          enabled: true,
        },
      ],
      ai_routes: {
        message: [{ provider_id: "openai_main", model: "gpt-4o", thinking: "auto", enabled: true }],
      },
    };
    store.envStatus = {
      ai_providers: {
        openai_main: {
          env_key: "AI_PROVIDER_OPENAI_MAIN_API_KEY",
          auth_mode: "api_key",
          configured: true,
          cooling_remaining: 0,
        },
      },
    };

    vi.stubGlobal(
      "fetch",
      mockFetchHandler((url, init) => {
        if (url.includes("/api/secrets") && init?.method === "POST") {
          return new Response(
            JSON.stringify({ ok: false, errors: ["配置版本冲突，请刷新后重试"] }),
            { status: 409, headers: { "Content-Type": "application/json" } },
          );
        }
        return null;
      }),
    );

    const wrapper = mount(AiProviderManager, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    await wrapper.find("button[data-testid='ai-provider-delete-openai_main']").trigger("click");
    await flushPromises();
    await wrapper.find("input[data-testid='ai-delete-remove-env']").setValue(true);
    await wrapper.find("button[data-testid='ai-delete-confirm']").trigger("click");
    await flushPromises();

    // Config and routes must NOT be mutated when secret removal failed
    expect((store.config.ai_providers as unknown[]).length).toBe(1);
    expect((store.config.ai_routes as Record<string, unknown[]>).message).toHaveLength(1);
    // Delete modal stays open and renders inline error
    const errBox = wrapper.find("[data-testid='ai-delete-error']");
    expect(errBox.exists()).toBe(true);
    expect(errBox.text()).toContain("配置版本冲突");
  });

  it("skips GLM models during legacy migration when ZHIPU_API_KEY is absent", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [],
      ai_routes: {},
      gemini_primary_models: [{ name: "gemini-2.5-flash", url: "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent" }],
      gemini_models: [
        { name: "gemini-2.5-flash-lite", url: "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent" },
        { name: "glm-4-flash", url: "https://open.bigmodel.cn/api/paas/v4/chat/completions" },
      ],
    };
    store.envStatus = {
      GEMINI_PRIMARY_API_KEY: true,
      GEMINI_API_KEY: true,
      ZHIPU_API_KEY: false,
      ai_providers: {},
    };

    vi.stubGlobal("fetch", mockFetchHandler());

    const wrapper = mount(AiProviderManager, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    await wrapper.find("button[data-testid='ai-migrate-legacy-btn']").trigger("click");
    await flushPromises();

    const routes = store.config.ai_routes as Record<string, Array<{ provider_id: string; model: string }>>;
    const allRouteEntries = [
      ...(routes.message ?? []),
      ...(routes.blog ?? []),
      ...(routes.chat ?? []),
    ];
    expect(allRouteEntries.some((r) => r.model.toLowerCase().startsWith("glm"))).toBe(false);
    expect(routes.message.some((r) => r.provider_id === "gemini_default" && r.model === "gemini-2.5-flash-lite")).toBe(true);
  });

  it("preserves existing chat_path when editing a provider", async () => {
    const store = useAdminStore();
    store.revision = "rev-25";
    store.config = {
      ai_providers: [
        {
          id: "custom_gw",
          name: "Custom GW",
          preset: "custom",
          protocol: "openai_chat",
          base_url: "http://127.0.0.1:8317",
          chat_path: "/custom/chat",
          auth_mode: "none",
          api_key_env: "",
          enabled: true,
        },
      ],
      ai_routes: {},
    };
    store.envStatus = { ai_providers: {} };

    vi.stubGlobal(
      "fetch",
      mockFetchHandler((url, init) => {
        if (url.includes("/api/config/commit") && init?.method === "PUT") {
          return new Response(JSON.stringify({ ok: true, revision: "rev-26" }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return null;
      }),
    );

    const wrapper = mount(AiProviderManager, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    await wrapper.find("button[data-testid='ai-provider-edit-custom_gw']").trigger("click");
    await flushPromises();
    await wrapper.find("input[data-testid='ai-provider-name']").setValue("Custom GW Renamed");
    await wrapper.find("button[data-testid='ai-provider-save']").trigger("click");
    await flushPromises();

    const providers = store.config.ai_providers as Array<Record<string, unknown>>;
    expect(providers[0].name).toBe("Custom GW Renamed");
    expect(providers[0].chat_path).toBe("/custom/chat");
  });
});

describe("AiScenarioRouter", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("renders all 5 scenario tabs and lets users add, reorder, edit thinking, and remove entries in store.config.ai_routes", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [
        {
          id: "openai_main",
          name: "OpenAI 主渠道",
          preset: "openai",
          protocol: "openai_responses",
          base_url: "https://api.openai.com",
          auth_mode: "api_key",
          api_key_env: "AI_PROVIDER_OPENAI_MAIN_API_KEY",
          enabled: true,
        },
        {
          id: "deepseek_main",
          name: "DeepSeek",
          preset: "deepseek",
          protocol: "anthropic_messages",
          base_url: "https://api.deepseek.com",
          auth_mode: "api_key",
          api_key_env: "AI_PROVIDER_DEEPSEEK_MAIN_API_KEY",
          enabled: true,
        },
      ],
      ai_routes: {
        message: [
          { provider_id: "openai_main", model: "gpt-4o", thinking: "auto", enabled: true },
        ],
      },
    };
    store.aiDiscoveredModels = {
      deepseek_main: [{ id: "deepseek-chat", display_name: "DeepSeek Chat" }],
    };

    const wrapper = mount(AiScenarioRouter);
    await flushPromises();

    // All 5 tabs present
    const text = wrapper.text();
    expect(text).toContain("消息翻译");
    expect(text).toContain("博客翻译");
    expect(text).toContain("QQ 群聊");
    expect(text).toContain("图片打标");
    expect(text).toContain("语音转写");

    // Existing route entry displayed
    expect(text).toContain("OpenAI 主渠道");
    expect(text).toContain("gpt-4o");

    // Add a second model from deepseek_main using custom model input
    const providerSelect = wrapper.find("select[data-testid='ai-route-provider-select']");
    await providerSelect.setValue("deepseek_main");
    await flushPromises();

    const customModelInput = wrapper.find("input[data-testid='ai-route-model-input']");
    await customModelInput.setValue("deepseek-reasoner");

    const addBtn = wrapper.find("button[data-testid='ai-route-add-btn']");
    await addBtn.trigger("click");
    await flushPromises();

    const routes = store.config.ai_routes as Record<string, Array<Record<string, unknown>>>;
    expect(routes.message).toHaveLength(2);
    expect(routes.message[1]).toEqual({
      provider_id: "deepseek_main",
      model: "deepseek-reasoner",
      thinking: "auto",
      enabled: true,
    });

    // Move second item up -> becomes first
    const moveUpBtn = wrapper.find("button[data-testid='ai-route-move-up-1']");
    await moveUpBtn.trigger("click");
    expect(routes.message[0].model).toBe("deepseek-reasoner");
    expect(routes.message[1].model).toBe("gpt-4o");

    // Change thinking mode of first item
    const thinkingSelect = wrapper.find("select[data-testid='ai-route-thinking-0']");
    await thinkingSelect.setValue("high");
    expect(routes.message[0].thinking).toBe("high");

    // Remove second item
    const deleteBtn = wrapper.find("button[data-testid='ai-route-delete-1']");
    await deleteBtn.trigger("click");
    expect(routes.message).toHaveLength(1);
    expect(routes.message[0].model).toBe("deepseek-reasoner");
  });

  it("commits API key exclusively via secret_updates (never in config.json) and supports pre-save model fetch & test", async () => {
    const store = useAdminStore();
    store.revision = "rev-30";
    store.config = { ai_providers: [], ai_routes: {} };
    store.envStatus = { ai_providers: {} };

    const commitPayloads: Array<Record<string, unknown>> = [];
    const probePayloads: Array<{ url: string; body: Record<string, unknown> }> = [];

    vi.stubGlobal(
      "fetch",
      mockFetchHandler((url, init) => {
        if (url.includes("/api/ai/providers/models") || url.includes("/api/ai/providers/test")) {
          probePayloads.push({ url, body: JSON.parse(String(init?.body || "{}")) });
          return null;
        }
        if (url.includes("/api/config/commit") && init?.method === "PUT") {
          commitPayloads.push(JSON.parse(String(init.body || "{}")));
          return new Response(
            JSON.stringify({
              ok: true,
              revision: "rev-31",
              env_status: {
                ai_providers: {
                  openai: {
                    env_key: "AI_PROVIDER_OPENAI_API_KEY",
                    auth_mode: "api_key",
                    configured: true,
                    cooling_remaining: 0,
                  },
                },
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return null;
      }),
    );

    const wrapper = mount(AiProviderManager, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    await wrapper.find("button[data-testid='ai-add-provider-btn']").trigger("click");
    await flushPromises();

    await wrapper.find("input[data-testid='ai-provider-api-key']").setValue("sk-secret-key-999");

    // Pre-save probe: fetch models + test connection
    await wrapper.find("button[data-testid='ai-modal-fetch-models']").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("gpt-4o");

    await wrapper.find("button[data-testid='ai-modal-test-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("128ms");
    expect(probePayloads).toHaveLength(2);
    expect(probePayloads[0].body.api_key).toBe("sk-secret-key-999");

    // Save atomically
    await wrapper.find("button[data-testid='ai-provider-save']").trigger("click");
    await flushPromises();

    expect(commitPayloads).toHaveLength(1);
    expect(commitPayloads[0].secret_updates).toEqual({
      AI_PROVIDER_OPENAI_API_KEY: "sk-secret-key-999",
    });
    const savedProviders = (commitPayloads[0].config as Record<string, unknown>).ai_providers as Array<
      Record<string, unknown>
    >;
    expect(savedProviders).toHaveLength(1);
    expect(savedProviders[0].api_key).toBeUndefined();
    expect(savedProviders[0].api_key_env).toBe("AI_PROVIDER_OPENAI_API_KEY");
    expect(wrapper.text()).toContain("✓ 已配置");
  });

  it("integrates AiProviderManager and AiScenarioRouter into AdminAiPanel while preserving global AI controls", async () => {
    const store = useAdminStore();
    store.config = {
      translate: true,
      enable_voice_transcription: true,
      image_tagging: false,
      translate_timeout: 90,
      ai_providers: [],
      ai_routes: {},
    };
    store.envStatus = { ai_providers: {} };
    vi.stubGlobal("fetch", mockFetchHandler());

    const wrapper = mount(AdminAiPanel, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    expect(wrapper.text()).toContain("AI 渠道仓库");
    expect(wrapper.findAll("button").filter((b) => b.text().trim() === "渠道仓库")).toHaveLength(0);
    expect(wrapper.findAll("button").filter((b) => b.text().trim() === "场景路由")).toHaveLength(0);

    await wrapper.setProps({ subTab: "routes" });
    await flushPromises();
    expect(wrapper.text()).toContain("各场景模型接力顺序");

    await wrapper.setProps({ subTab: "capabilities" });
    await flushPromises();
    const capText = wrapper.text();
    expect(capText).toContain("自动翻译");
    expect(capText).toContain("语音转写");
    expect(capText).toContain("图片自动打标");
    expect(capText).toContain("翻译超时");
  });

  it("migrates full message model pool to chat scenario without truncating to 2 entries", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [],
      ai_routes: {},
      gemini_primary_models: [
        { name: "gemini-4-neon" },
        { name: "gemini-4-carbon" },
        { name: "gemini-4-argon" },
      ],
      gemini_models: [
        { name: "gemini-2.5-flash" },
        { name: "gemini-2.5-flash-lite" },
      ],
    };
    store.envStatus = {
      GEMINI_PRIMARY_API_KEY: true,
      GEMINI_API_KEY: true,
      ZHIPU_API_KEY: false,
      ai_providers: {},
    };
    vi.stubGlobal("fetch", mockFetchHandler());

    const wrapper = mount(AiProviderManager, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    await wrapper.find("button[data-testid='ai-migrate-legacy-btn']").trigger("click");
    await flushPromises();

    const routes = store.config.ai_routes as Record<string, Array<{ provider_id: string; model: string }>>;
    expect(routes.message).toHaveLength(5);
    expect(routes.chat).toHaveLength(5);
    expect(routes.chat.map((r) => r.model)).toEqual(routes.message.map((r) => r.model));
  });

  it("supports one-click syncing all message routes into QQ chat scenario in AiScenarioRouter", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [
        {
          id: "gemini_primary",
          name: "Google Gemini (主用)",
          preset: "gemini",
          protocol: "gemini",
          base_url: "https://generativelanguage.googleapis.com",
          auth_mode: "api_key",
          api_key_env: "GEMINI_PRIMARY_API_KEY",
          enabled: true,
        },
      ],
      ai_routes: {
        message: [
          { provider_id: "gemini_primary", model: "gemini-4-neon", thinking: "auto", enabled: true },
          { provider_id: "gemini_primary", model: "gemini-4-carbon", thinking: "low", enabled: true },
          { provider_id: "gemini_primary", model: "gemini-2.5-flash", thinking: "none", enabled: true },
        ],
        chat: [
          { provider_id: "gemini_primary", model: "gemini-4-neon", thinking: "auto", enabled: true },
        ],
      },
    };
    vi.stubGlobal("fetch", mockFetchHandler());

    const wrapper = mount(AiScenarioRouter);
    await flushPromises();

    await wrapper.find("button[data-testid='ai-scenario-tab-chat']").trigger("click");
    await flushPromises();

    const syncBtn = wrapper.find("button[data-testid='ai-route-sync-from-message']");
    expect(syncBtn.exists()).toBe(true);
    await syncBtn.trigger("click");
    await flushPromises();

    const routes = store.config.ai_routes as Record<string, Array<{ model: string; thinking: string }>>;
    expect(routes.chat).toHaveLength(3);
    expect(routes.chat.map((r) => `${r.model}:${r.thinking}`)).toEqual([
      "gemini-4-neon:auto",
      "gemini-4-carbon:low",
      "gemini-2.5-flash:none",
    ]);
  });

  it("supports per-model on-demand ping in AiScenarioRouter and surfaces zero-quota badge", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [
        {
          id: "gemini_default",
          name: "Google Gemini",
          preset: "gemini",
          protocol: "gemini",
          base_url: "https://generativelanguage.googleapis.com",
          auth_mode: "api_key",
          api_key_env: "GEMINI_API_KEY",
          enabled: true,
        },
      ],
      ai_routes: {
        message: [
          { provider_id: "gemini_default", model: "gemini-4-neon", thinking: "auto", enabled: true },
        ],
      },
    };
    const pingPayloads: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      mockFetchHandler((url, init) => {
        if (url.includes("/api/ai/providers/test")) {
          pingPayloads.push(JSON.parse(String(init?.body || "{}")));
          return new Response(
            JSON.stringify({
              ok: false,
              latency_ms: 210,
              model: "gemini-4-neon",
              message: "HTTP 429: Quota exceeded, limit: 0, model: gemini-4-neon",
              error_code: "http_429",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return null;
      }),
    );

    const wrapper = mount(AiScenarioRouter);
    await flushPromises();

    await wrapper.find("button[data-testid='ai-route-test-0']").trigger("click");
    await flushPromises();

    expect(pingPayloads).toHaveLength(1);
    expect(pingPayloads[0]).toMatchObject({ provider_id: "gemini_default", model: "gemini-4-neon" });
    expect(wrapper.text()).toContain("✗ 零配额");
  });

  it("supports drag-and-drop reorder, per-scenario smart ranking, batch probe, and dead-model cleanup", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [
        {
          id: "gemini_primary",
          name: "Google Gemini (主用)",
          preset: "gemini",
          protocol: "gemini",
          base_url: "https://generativelanguage.googleapis.com",
          auth_mode: "api_key",
          api_key_env: "GEMINI_PRIMARY_API_KEY",
          enabled: true,
        },
        {
          id: "gemini_default",
          name: "Google Gemini",
          preset: "gemini",
          protocol: "gemini",
          base_url: "https://generativelanguage.googleapis.com",
          auth_mode: "api_key",
          api_key_env: "GEMINI_API_KEY",
          enabled: true,
        },
      ],
      ai_routes: {
        message: [
          { provider_id: "gemini_primary", model: "gemini-4-neon", thinking: "auto", enabled: true },
          { provider_id: "gemini_default", model: "gemini-3-flash", thinking: "auto", enabled: true },
          { provider_id: "gemini_default", model: "gemini-3.5-flash-lite", thinking: "auto", enabled: true },
          { provider_id: "gemini_default", model: "gemini-3.6-flash", thinking: "auto", enabled: true },
        ],
        blog: [
          { provider_id: "gemini_default", model: "gemini-3.5-flash-lite", thinking: "auto", enabled: true },
          { provider_id: "gemini_primary", model: "gemini-4-neon", thinking: "auto", enabled: true },
        ],
      },
    };
    vi.stubGlobal(
      "fetch",
      mockFetchHandler((url, init) => {
        if (url.includes("/api/ai/providers/test")) {
          const body = JSON.parse(String(init?.body || "{}"));
          if (body.model === "gemini-3-flash") {
            return new Response(
              JSON.stringify({ ok: false, latency_ms: 300, model: body.model, message: "HTTP 404 not found", error_code: "http_404" }),
              { status: 200, headers: { "Content-Type": "application/json" } },
            );
          }
          if (body.model === "gemini-3.6-flash") {
            return new Response(
              JSON.stringify({ ok: false, latency_ms: 250, model: body.model, message: "HTTP 429 rate limited", error_code: "http_429" }),
              { status: 200, headers: { "Content-Type": "application/json" } },
            );
          }
          return new Response(
            JSON.stringify({ ok: true, latency_ms: 420, model: body.model, message: "连接成功: OK", error_code: "" }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return null;
      }),
    );

    const wrapper = mount(AiScenarioRouter);
    await flushPromises();

    // 1. Drag-and-drop item 0 -> item 2
    await wrapper.find("[data-testid='ai-route-item-0']").trigger("dragstart");
    await wrapper.find("[data-testid='ai-route-item-2']").trigger("dragover");
    await wrapper.find("[data-testid='ai-route-item-2']").trigger("drop");
    await flushPromises();
    const routes = store.config.ai_routes as Record<string, Array<{ model: string; enabled?: boolean }>>;
    expect(routes.message.map((r) => r.model)).toEqual([
      "gemini-3-flash",
      "gemini-3.5-flash-lite",
      "gemini-4-neon",
      "gemini-3.6-flash",
    ]);

    // 2. Batch test probes all 4 enabled models
    await wrapper.find("button[data-testid='ai-route-batch-test']").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("✗ 404 不存在");
    expect(wrapper.text()).toContain("✗ 429 限流");

    // 3. Smart sort on message puts high-RPD flash-lite first and sinks failed probes to the bottom
    await wrapper.find("button[data-testid='ai-route-smart-sort']").trigger("click");
    await flushPromises();
    expect(routes.message[0].model).toBe("gemini-3.5-flash-lite");
    expect(routes.message[1].model).toBe("gemini-4-neon");

    // 4. One-click clean dead removes 404 but keeps transient 429
    await wrapper.find("button[data-testid='ai-route-remove-dead']").trigger("click");
    await flushPromises();
    expect(routes.message.map((r) => r.model)).not.toContain("gemini-3-flash");
    expect(routes.message.map((r) => r.model)).toContain("gemini-3.6-flash");

    // 5. Smart sort on blog puts quality flagship (gemini-4-neon) first
    await wrapper.find("button[data-testid='ai-scenario-tab-blog']").trigger("click");
    await flushPromises();
    await wrapper.find("button[data-testid='ai-route-smart-sort']").trigger("click");
    await flushPromises();
    expect(routes.blog[0].model).toBe("gemini-4-neon");
  });

  it("toggles provider enabled switch directly on card and cascades disabled state to all routes", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [
        {
          id: "gemini_primary",
          name: "Google Gemini (主用)",
          preset: "gemini",
          protocol: "gemini",
          base_url: "https://generativelanguage.googleapis.com",
          auth_mode: "api_key",
          api_key_env: "GEMINI_PRIMARY_API_KEY",
          enabled: true,
        },
        {
          id: "deepseek",
          name: "DeepSeek",
          preset: "deepseek",
          protocol: "anthropic_messages",
          base_url: "https://api.deepseek.com",
          auth_mode: "api_key",
          api_key_env: "AI_PROVIDER_DEEPSEEK_API_KEY",
          enabled: true,
        },
      ],
      ai_routes: {
        blog: [
          { provider_id: "gemini_primary", model: "gemini-4-neon", thinking: "auto", enabled: true },
          { provider_id: "deepseek", model: "deepseek-chat", thinking: "auto", enabled: true },
        ],
        message: [
          { provider_id: "gemini_primary", model: "gemini-4-neon", thinking: "auto", enabled: true },
          { provider_id: "deepseek", model: "deepseek-chat", thinking: "auto", enabled: true },
        ],
      },
    };
    store.envStatus = {
      ai_providers: {
        gemini_primary: { configured: true, cooling_remaining: 0 },
        deepseek: { configured: true, cooling_remaining: 0 },
      },
    };

    const probedModels: string[] = [];
    vi.stubGlobal(
      "fetch",
      mockFetchHandler((url, init) => {
        if (url.includes("/api/ai/providers/test")) {
          const body = JSON.parse(String(init?.body || "{}"));
          probedModels.push(String(body.model || ""));
          return new Response(
            JSON.stringify({ ok: true, latency_ms: 200, model: body.model, message: "OK", error_code: "" }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return null;
      }),
    );

    // 1. Toggle gemini_primary OFF directly on card
    const mgr = mount(AiProviderManager, { global: { stubs: { Teleport: true } } });
    await flushPromises();
    const toggleBtn = mgr.find("button[data-testid='ai-provider-toggle-gemini_primary']");
    expect(toggleBtn.attributes("aria-checked")).toBe("true");
    await toggleBtn.trigger("click");
    await flushPromises();
    expect(toggleBtn.attributes("aria-checked")).toBe("false");
    expect((store.config.ai_providers as Array<{ id: string; enabled?: boolean }>)[0].enabled).toBe(false);
    expect(mgr.text()).toContain("已停用 · 旗下模型暂停");

    // 2. AiScenarioRouter reflects disabled provider on routes, skips it in batch test, and sinks it in smart sort
    const router = mount(AiScenarioRouter);
    await flushPromises();
    expect(router.find("[data-testid='ai-route-provider-disabled-0']").exists()).toBe(true);
    expect((router.find("input[data-testid='ai-route-enabled-0']").element as HTMLInputElement).disabled).toBe(true);
    expect((router.find("input[data-testid='ai-route-enabled-0']").element as HTMLInputElement).checked).toBe(false);
    expect((router.find("button[data-testid='ai-route-test-0']").element as HTMLButtonElement).disabled).toBe(true);
    expect(router.find("button[data-testid='ai-scenario-tab-message']").text()).toContain("(1/2)");

    await router.find("button[data-testid='ai-route-batch-test']").trigger("click");
    await flushPromises();
    expect(probedModels).toEqual(["deepseek-chat"]);

    // Blog smart sort normally puts gemini-4-neon #1, but because gemini_primary is disabled, deepseek-chat must lead
    await router.find("button[data-testid='ai-scenario-tab-blog']").trigger("click");
    await flushPromises();
    await router.find("button[data-testid='ai-route-smart-sort']").trigger("click");
    await flushPromises();
    const routes = store.config.ai_routes as Record<string, Array<{ model: string }>>;
    expect(routes.blog[0].model).toBe("deepseek-chat");
  });

  it("badges non-voice custom gateways, recognizes DeepSeek ASR, and filters unsupported models when syncing message -> voice", async () => {
    const store = useAdminStore();
    store.config = {
      ai_providers: [
        {
          id: "coarena",
          name: "coarena",
          preset: "custom",
          protocol: "openai_chat",
          base_url: "https://coarena.ai/api/v1/chat/completions",
          auth_mode: "api_key",
          api_key_env: "AI_PROVIDER_COARENA_API_KEY",
          enabled: true,
        },
        {
          id: "deepseek",
          name: "DeepSeek",
          preset: "deepseek",
          protocol: "anthropic_messages",
          base_url: "https://api.deepseek.com",
          auth_mode: "api_key",
          api_key_env: "AI_PROVIDER_DEEPSEEK_API_KEY",
          enabled: true,
        },
        {
          id: "gemini_default",
          name: "Google Gemini",
          preset: "gemini",
          protocol: "gemini",
          base_url: "https://generativelanguage.googleapis.com",
          auth_mode: "api_key",
          api_key_env: "GEMINI_API_KEY",
          enabled: true,
        },
      ],
      ai_routes: {
        message: [
          { provider_id: "coarena", model: "deepseek-v4-1-flash-1017", thinking: "auto", enabled: true },
          { provider_id: "deepseek", model: "deepseek-flash", thinking: "auto", enabled: true },
          { provider_id: "gemini_default", model: "gemini-2.5-flash", thinking: "auto", enabled: true },
        ],
        voice: [
          { provider_id: "coarena", model: "deepseek-v4-1-flash-1017", thinking: "auto", enabled: true },
          { provider_id: "deepseek", model: "deepseek-flash", thinking: "auto", enabled: true },
          { provider_id: "gemini_default", model: "gemini-2.5-flash", thinking: "auto", enabled: true },
        ],
      },
    };
    vi.stubGlobal("fetch", mockFetchHandler());

    const router = mount(AiScenarioRouter);
    await flushPromises();

    await router.find("button[data-testid='ai-scenario-tab-voice']").trigger("click");
    await flushPromises();

    // Custom relay coarena gets unsupported badge, while DeepSeek & Gemini do not
    expect(router.find("[data-testid='ai-route-voice-unsupported-0']").exists()).toBe(true);
    expect(router.find("[data-testid='ai-route-voice-unsupported-1']").exists()).toBe(false);
    expect(router.find("[data-testid='ai-route-voice-unsupported-2']").exists()).toBe(false);

    // Selecting custom relay in add picker shows warning hint
    await router.find("select[data-testid='ai-route-provider-select']").setValue("coarena");
    await flushPromises();
    expect(router.find("[data-testid='ai-route-voice-provider-hint']").exists()).toBe(true);

    // Syncing from message skips coarena and keeps DeepSeek + Gemini
    await router.find("button[data-testid='ai-route-sync-from-message']").trigger("click");
    await flushPromises();
    const routes = store.config.ai_routes as Record<string, Array<{ provider_id: string; model: string }>>;
    expect(routes.voice).toEqual([
      { provider_id: "deepseek", model: "deepseek-flash", thinking: "auto", enabled: true },
      { provider_id: "gemini_default", model: "gemini-2.5-flash", thinking: "auto", enabled: true },
    ]);
  });
});
