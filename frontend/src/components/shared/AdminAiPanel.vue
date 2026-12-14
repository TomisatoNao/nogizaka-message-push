<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Cpu } from "lucide-vue-next";
import { useAdminStore } from "@/core/stores/admin";
import type { AiSubTab } from "@/core/utils/adminNav";
import AiProviderManager from "@/components/shared/AiProviderManager.vue";
import AiScenarioRouter from "@/components/shared/AiScenarioRouter.vue";

const props = withDefaults(
  defineProps<{
    subTab?: AiSubTab;
  }>(),
  {
    subTab: "providers",
  },
);

const emit = defineEmits<{
  (e: "open-bot-chat"): void;
}>();

const store = useAdminStore();
const localSubTab = ref<AiSubTab>(props.subTab);

watch(
  () => props.subTab,
  (val) => {
    if (val === "providers" || val === "routes" || val === "capabilities") {
      localSubTab.value = val;
    }
  },
);

const translateEnabled = computed({
  get: () => store.config?.translate !== false,
  set: (v: boolean) => {
    if (store.config) store.config.translate = v;
  },
});

const messageTranslateEnabled = computed({
  get: () => {
    const mm = (store.config?.message_monitor as Record<string, unknown> | undefined) ?? {};
    if (mm.translate !== undefined && mm.translate !== null) return Boolean(mm.translate);
    return store.config?.enable_message_translation !== false;
  },
  set: (v: boolean) => {
    if (!store.config) return;
    if (!store.config.message_monitor || typeof store.config.message_monitor !== "object") {
      store.config.message_monitor = {};
    }
    (store.config.message_monitor as Record<string, unknown>).translate = v;
  },
});

const blogTranslateEnabled = computed({
  get: () => {
    const bm = (store.config?.blog_monitor as Record<string, unknown> | undefined) ?? {};
    if (bm.translate !== undefined && bm.translate !== null) return Boolean(bm.translate);
    return true;
  },
  set: (v: boolean) => {
    if (!store.config) return;
    if (!store.config.blog_monitor || typeof store.config.blog_monitor !== "object") {
      store.config.blog_monitor = {};
    }
    (store.config.blog_monitor as Record<string, unknown>).translate = v;
  },
});

const socialTranslateEnabled = computed({
  get: () => {
    const sc = (store.config?.social as Record<string, unknown> | undefined) ?? {};
    if (sc.translate !== undefined && sc.translate !== null) return Boolean(sc.translate);
    return true;
  },
  set: (v: boolean) => {
    if (!store.config) return;
    if (!store.config.social || typeof store.config.social !== "object") {
      store.config.social = {};
    }
    (store.config.social as Record<string, unknown>).translate = v;
  },
});

const voiceTranscriptionEnabled = computed({
  get: () => store.config?.enable_voice_transcription !== false,
  set: (v: boolean) => {
    if (store.config) store.config.enable_voice_transcription = v;
  },
});

const imageTaggingEnabled = computed({
  get: () => Boolean(store.config?.image_tagging),
  set: (v: boolean) => {
    if (store.config) store.config.image_tagging = v;
  },
});

function getNum(key: string, fallback: number): number {
  const v = store.config?.[key];
  return typeof v === "number" ? v : Number(v ?? fallback) || fallback;
}

function setNum(key: string, raw: string) {
  if (!store.config) return;
  const n = Number(raw);
  if (!Number.isNaN(n)) store.config[key] = n;
}
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Tab 1: 渠道仓库 -->
    <section
      v-if="localSubTab === 'providers'"
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-4"
      style="border-radius: var(--skin-radius);"
    >
      <AiProviderManager />
    </section>

    <!-- Tab 2: 场景路由 -->
    <section
      v-else-if="localSubTab === 'routes'"
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex justify-end">
        <button
          type="button"
          class="text-[11px] text-[var(--skin-muted)] hover:text-[var(--skin-accent)] underline"
          @click="emit('open-bot-chat')"
        >
          QQ 群聊人设提示词请前往「推送 → Bot 互动 → AI 拟人群聊」编辑 →
        </button>
      </div>
      <AiScenarioRouter />
    </section>

    <!-- Tab 3: 能力与参数 -->
    <div v-else data-testid="ai-capabilities-panel" class="space-y-4">
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3.5"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Cpu class="w-4 h-4 shrink-0" />
            <span>AI 自动翻译总开关与分域控制</span>
          </h3>
          <span class="text-[11px] text-[var(--skin-muted)]">修改后由底部保存栏生效</span>
        </div>

        <label
          class="flex items-center justify-between gap-3 p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] cursor-pointer"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div>
            <div class="font-medium text-[var(--skin-text)]">全局 AI 自动翻译（总开关）</div>
            <div class="text-[11px] text-[var(--skin-muted)]">
              作为总闸控制所有后台自动翻译与语音转写；关闭后下方 4 项均会暂停调用模型
            </div>
          </div>
          <input
            v-model="translateEnabled"
            data-testid="ai-switch-master"
            type="checkbox"
            class="accent-[var(--skin-accent)] shrink-0"
          />
        </label>

        <div
          v-if="!translateEnabled"
          data-testid="ai-master-off-banner"
          class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[11px] text-[var(--skin-muted)]"
          style="border-radius: var(--skin-radius-sm);"
        >
          全局 AI 自动翻译已关闭：成员消息、语音转写、博客自动监控与社媒主动监控均不会调用翻译 API（归档手动点选翻译与主动勾选的单链解析不受影响）。
        </div>

        <div
          class="grid grid-cols-1 sm:grid-cols-2 gap-2.5 transition-opacity"
          :class="{ 'opacity-50': !translateEnabled }"
        >
          <label
            class="flex items-center justify-between gap-2 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            :class="translateEnabled ? 'cursor-pointer' : 'cursor-not-allowed'"
            style="border-radius: var(--skin-radius-sm);"
          >
            <span>成员消息文本翻译</span>
            <input
              v-model="messageTranslateEnabled"
              data-testid="ai-switch-message"
              type="checkbox"
              :disabled="!translateEnabled"
              class="accent-[var(--skin-accent)]"
            />
          </label>
          <label
            class="flex items-center justify-between gap-2 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            :class="translateEnabled ? 'cursor-pointer' : 'cursor-not-allowed'"
            style="border-radius: var(--skin-radius-sm);"
          >
            <span>成员语音转写与翻译</span>
            <input
              v-model="voiceTranscriptionEnabled"
              data-testid="ai-switch-voice"
              type="checkbox"
              :disabled="!translateEnabled"
              class="accent-[var(--skin-accent)]"
            />
          </label>
          <label
            class="flex items-center justify-between gap-2 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            :class="translateEnabled ? 'cursor-pointer' : 'cursor-not-allowed'"
            style="border-radius: var(--skin-radius-sm);"
          >
            <span>官方博客自动翻译</span>
            <input
              v-model="blogTranslateEnabled"
              data-testid="ai-switch-blog"
              type="checkbox"
              :disabled="!translateEnabled"
              class="accent-[var(--skin-accent)]"
            />
          </label>
          <label
            class="flex items-center justify-between gap-2 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            :class="translateEnabled ? 'cursor-pointer' : 'cursor-not-allowed'"
            style="border-radius: var(--skin-radius-sm);"
          >
            <span>社媒主动监控翻译</span>
            <input
              v-model="socialTranslateEnabled"
              data-testid="ai-switch-social"
              type="checkbox"
              :disabled="!translateEnabled"
              class="accent-[var(--skin-accent)]"
            />
          </label>
        </div>

        <div class="text-[11px] text-[var(--skin-muted)] space-y-1 pt-0.5">
          <div>
            • 如需某个群或 Bot 仅接收日语原文，可在「推送 → 通道与测试 → 订阅规则 → 翻译展示模式」中按通道切换，不会重复消耗 AI 配额。
          </div>
          <div>
            • OneBot 入站解析、QQ 官方指令与 WebUI 手动推链均拥有各自独立翻译勾选，不受「社媒主动监控翻译」关闭影响；Bot 互动开关可前往
            <button
              type="button"
              class="text-[var(--skin-accent)] underline hover:opacity-80"
              @click="emit('open-bot-chat')"
            >
              推送 → Bot 互动
            </button>
            调整。
          </div>
        </div>
      </section>

      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold">视觉能力与运行参数</h3>

        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input
            v-model="imageTaggingEnabled"
            data-testid="ai-switch-tagging"
            type="checkbox"
            class="accent-[var(--skin-accent)]"
          />
          <span>开启图片自动打标（支持归档视觉检索）</span>
        </label>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">Gemini 请求最小间隔（秒）</label>
            <input
              type="number"
              step="0.5"
              min="0"
              :value="getNum('gemini_min_interval', 7)"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setNum('gemini_min_interval', ($event.target as HTMLInputElement).value)"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">AI 翻译超时时间（秒）</label>
            <input
              type="number"
              min="5"
              :value="getNum('translate_timeout', 90)"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setNum('translate_timeout', ($event.target as HTMLInputElement).value)"
            />
          </div>
        </div>
      </section>
    </div>
  </div>
</template>
