<script setup lang="ts">
import { computed } from "vue";
import { Clock, Cpu } from "lucide-vue-next";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

const monitorFlags = computed(() => {
  const cfg = store.config ?? {};
  return [
    { key: "message_monitor_enabled", label: "消息巡查监控", val: cfg.message_monitor_enabled !== false },
    { key: "blog_monitor_enabled", label: "官方博客监控", val: cfg.blog_monitor_enabled !== false },
    { key: "social_x_enabled", label: "X / Twitter 监控", val: Boolean(cfg.social_x_enabled) },
    { key: "social_instagram_enabled", label: "Instagram 监控", val: Boolean(cfg.social_instagram_enabled) },
    { key: "social_tiktok_enabled", label: "TikTok 监控", val: Boolean(cfg.social_tiktok_enabled) },
    { key: "social_live_enabled", label: "直播监控", val: Boolean(cfg.social_live_enabled) },
  ];
});

const aiModels = computed(() => {
  const cfg = store.config ?? {};
  const list = Array.isArray(cfg.translate_models)
    ? (cfg.translate_models as Array<Record<string, unknown>>)
    : [];
  if (list.length) return list;
  return [
    { name: "gemini-2.5-flash-lite", role: "消息极速首选", enabled: true },
    { name: "gemini-2.5-flash", role: "博客长文精翻", enabled: true },
    { name: "deepseek-chat", role: "灾备兜底模型", enabled: true },
  ];
});

function toggleFlag(key: string) {
  if (!store.config) return;
  store.config[key] = store.config[key] === false ? true : !store.config[key];
}
</script>

<template>
  <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 text-xs">
    <!-- Monitor Switches -->
    <div
      class="lg:col-span-7 p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex items-center justify-between">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Clock class="w-4 h-4" />
          监控模块总开关（修改后由底部保存栏提交）
        </h3>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        <button
          v-for="f in monitorFlags"
          :key="f.key"
          type="button"
          class="px-3.5 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between transition"
          style="border-radius: var(--skin-radius-sm);"
          @click="toggleFlag(f.key)"
        >
          <span class="font-medium">{{ f.label }}</span>
          <span
            class="px-2 py-0.5 font-mono text-[10px] rounded"
            :class="f.val ? 'bg-emerald-500/15 text-emerald-500' : 'text-[var(--skin-muted)]'"
          >
            {{ f.val ? "ON" : "OFF" }}
          </span>
        </button>
      </div>
    </div>

    <!-- AI Model Priority Matrix -->
    <div
      class="lg:col-span-5 p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex items-center justify-between">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Cpu class="w-4 h-4" />
          AI 翻译模型梯队
        </h3>
        <span class="font-mono text-[11px] text-[var(--skin-muted)]">自动冷却熔断</span>
      </div>
      <div class="space-y-2">
        <div
          v-for="(m, idx) in aiModels"
          :key="String(m.name || idx)"
          class="px-3 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="min-w-0">
            <div class="font-mono font-semibold truncate">{{ idx + 1 }}. {{ m.name || "model" }}</div>
            <div class="text-[11px] text-[var(--skin-muted)]">{{ m.role || "翻译节点" }}</div>
          </div>
          <span class="font-mono text-[11px] text-emerald-500 shrink-0">● READY</span>
        </div>
      </div>
    </div>
  </div>
</template>
