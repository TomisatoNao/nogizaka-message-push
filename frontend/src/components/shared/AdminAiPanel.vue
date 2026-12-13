<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Cpu } from "lucide-vue-next";
import { useAdminStore } from "@/core/stores/admin";
import AiProviderManager from "@/components/shared/AiProviderManager.vue";
import AiScenarioRouter from "@/components/shared/AiScenarioRouter.vue";

type AiSubTab = "providers" | "routes";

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
    if (val === "providers" || val === "routes") {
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

const blogTranslateEnabled = computed({
  get: () => {
    const bm = (store.config?.blog_monitor as Record<string, unknown> | undefined) ?? {};
    if (bm.translate !== undefined && bm.translate !== null) return Boolean(bm.translate);
    return store.config?.translate !== false;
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
    return store.config?.translate !== false;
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
    <!-- Top AI Capabilities & Runtime Thresholds (single source of truth) -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Cpu class="w-4 h-4 shrink-0" />
          <span>AI 能力开关与运行参数</span>
        </h3>
        <span class="text-[11px] text-[var(--skin-muted)]">修改后由底部保存栏生效</span>
      </div>

      <div class="flex flex-wrap gap-4">
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input v-model="translateEnabled" type="checkbox" class="accent-[var(--skin-accent)]" />
          <span>全局 AI 自动翻译（总开关）</span>
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input v-model="blogTranslateEnabled" type="checkbox" class="accent-[var(--skin-accent)]" />
          <span>博客翻译</span>
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input v-model="socialTranslateEnabled" type="checkbox" class="accent-[var(--skin-accent)]" />
          <span>社媒翻译</span>
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input v-model="voiceTranscriptionEnabled" type="checkbox" class="accent-[var(--skin-accent)]" />
          <span>开启语音自动转写</span>
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input v-model="imageTaggingEnabled" type="checkbox" class="accent-[var(--skin-accent)]" />
          <span>开启图片自动打标</span>
        </label>
      </div>
      <div class="text-[11px] text-[var(--skin-muted)]">
        提示：全局/博客/社媒开关控制上游是否调用 AI 翻译；如需某个群或 Bot 仅接收日语原文，可在「通道 → 订阅规则 → 翻译展示模式」中切换。
      </div>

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

    <!-- Providers / Scenario Routes View (switched by top AdminView subtabs) -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-4"
      style="border-radius: var(--skin-radius);"
    >
      <AiProviderManager v-if="localSubTab === 'providers'" />
      <div v-else class="space-y-3">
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
      </div>
    </section>
  </div>
</template>
