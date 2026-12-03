<script setup lang="ts">
import { computed, ref } from "vue";
import { Bot, Sliders, MessageSquareCode } from "lucide-vue-next";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
const subtab = ref<"inbound" | "photo" | "aichat">("inbound");

function ensureTopObj(key: string): Record<string, unknown> {
  if (!store.config) return {};
  if (!store.config[key] || typeof store.config[key] !== "object" || Array.isArray(store.config[key])) {
    store.config[key] = {};
  }
  return store.config[key] as Record<string, unknown>;
}

function getTopStr(key: string): string {
  const v = store.config?.[key];
  return v === undefined || v === null ? "" : String(v);
}

function setTopStr(key: string, val: string) {
  if (!store.config) return;
  store.config[key] = val;
}

const inbound = computed(() => (store.config?.napcat_inbound as Record<string, unknown>) ?? {});
const photo = computed(() => (store.config?.napcat_photo as Record<string, unknown>) ?? {});
const aichat = computed(() => (store.config?.napcat_ai_chat as Record<string, unknown>) ?? {});
const qqCmd = computed(() => (store.config?.qq_commands as Record<string, unknown>) ?? {});

function setNested(section: string, key: string, val: unknown) {
  const obj = ensureTopObj(section);
  obj[key] = val;
}

function listToStr(val: unknown): string {
  return Array.isArray(val) ? val.map(String).join(", ") : "";
}

function strToList(s: string): string[] {
  return s.split(/[,，\n]/).map((x) => x.trim()).filter(Boolean);
}
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Global OneBot Connection -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <Bot class="w-4 h-4" />
        OneBot / NapCat 全局连接设置
      </h3>
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">API Base URL (<code>napcat_api_base</code>)</label>
          <input
            type="text"
            :value="getTopStr('napcat_api_base')"
            placeholder="http://127.0.0.1:3000"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setTopStr('napcat_api_base', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">合并转发默认 QQ (<code>napcat_forward_user_id</code>)</label>
          <input
            type="text"
            :value="getTopStr('napcat_forward_user_id')"
            placeholder="10001"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setTopStr('napcat_forward_user_id', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">合并转发昵称 (<code>napcat_forward_nickname</code>)</label>
          <input
            type="text"
            :value="getTopStr('napcat_forward_nickname')"
            placeholder="Sakamichi Bot"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @input="setTopStr('napcat_forward_nickname', ($event.target as HTMLInputElement).value)"
          />
        </div>
      </div>
    </div>

    <!-- OneBot Advanced 3 Subtabs -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-4"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Sliders class="w-4 h-4" />
          OneBot 高级互动中心（顶层配置）
        </h3>
        <div class="flex flex-wrap gap-1.5">
          <button
            type="button"
            class="px-3 py-1 border"
            style="border-radius: var(--skin-radius-sm);"
            :class="subtab === 'inbound' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)]'"
            @click="subtab = 'inbound'"
          >
            入站群解析 (napcat_inbound)
          </button>
          <button
            type="button"
            class="px-3 py-1 border"
            style="border-radius: var(--skin-radius-sm);"
            :class="subtab === 'photo' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)]'"
            @click="subtab = 'photo'"
          >
            随机美图指令 (napcat_photo)
          </button>
          <button
            type="button"
            class="px-3 py-1 border"
            style="border-radius: var(--skin-radius-sm);"
            :class="subtab === 'aichat' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)]'"
            @click="subtab = 'aichat'"
          >
            AI 拟人群聊 (napcat_ai_chat)
          </button>
        </div>
      </div>

      <!-- Subtab 1: napcat_inbound -->
      <div v-if="subtab === 'inbound'" class="space-y-3">
        <div class="flex flex-wrap gap-4">
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input type="checkbox" :checked="Boolean(inbound.enabled)" class="accent-[var(--skin-accent)]" @change="setNested('napcat_inbound', 'enabled', ($event.target as HTMLInputElement).checked)" />
            <span>启用入站群解析</span>
          </label>
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input type="checkbox" :checked="inbound.translate !== false" class="accent-[var(--skin-accent)]" @change="setNested('napcat_inbound', 'translate', ($event.target as HTMLInputElement).checked)" />
            <span>自动翻译解析内容</span>
          </label>
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input type="checkbox" :checked="Boolean(inbound.archive)" class="accent-[var(--skin-accent)]" @change="setNested('napcat_inbound', 'archive', ($event.target as HTMLInputElement).checked)" />
            <span>归档解析记录</span>
          </label>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">监听端口 (listen_port)</label>
            <input type="number" :value="Number(inbound.listen_port ?? 8080)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_inbound', 'listen_port', Number(($event.target as HTMLInputElement).value))" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">冷却秒数 (cooldown_seconds)</label>
            <input type="number" :value="Number(inbound.cooldown_seconds ?? 10)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_inbound', 'cooldown_seconds', Number(($event.target as HTMLInputElement).value))" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">允许群号 (allowed_groups，逗号分隔)</label>
            <input type="text" :value="listToStr(inbound.allowed_groups)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_inbound', 'allowed_groups', strToList(($event.target as HTMLInputElement).value))" />
          </div>
        </div>
      </div>

      <!-- Subtab 2: napcat_photo -->
      <div v-else-if="subtab === 'photo'" class="space-y-3">
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input type="checkbox" :checked="Boolean(photo.enabled)" class="accent-[var(--skin-accent)]" @change="setNested('napcat_photo', 'enabled', ($event.target as HTMLInputElement).checked)" />
          <span>启用群内随机美图指令</span>
        </label>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">单用户冷却 (秒)</label>
            <input type="number" :value="Number(photo.cooldown_user_seconds ?? 15)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_photo', 'cooldown_user_seconds', Number(($event.target as HTMLInputElement).value))" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">单群冷却 (秒)</label>
            <input type="number" :value="Number(photo.cooldown_group_seconds ?? 5)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_photo', 'cooldown_group_seconds', Number(($event.target as HTMLInputElement).value))" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">允许群号 (allowed_groups)</label>
            <input type="text" :value="listToStr(photo.allowed_groups)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_photo', 'allowed_groups', strToList(($event.target as HTMLInputElement).value))" />
          </div>
        </div>
      </div>

      <!-- Subtab 3: napcat_ai_chat -->
      <div v-else class="space-y-3">
        <div class="flex flex-wrap gap-4">
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input type="checkbox" :checked="Boolean(aichat.enabled)" class="accent-[var(--skin-accent)]" @change="setNested('napcat_ai_chat', 'enabled', ($event.target as HTMLInputElement).checked)" />
            <span>启用 AI 拟人群聊</span>
          </label>
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input type="checkbox" :checked="aichat.require_at !== false" class="accent-[var(--skin-accent)]" @change="setNested('napcat_ai_chat', 'require_at', ($event.target as HTMLInputElement).checked)" />
            <span>需要 @Bot 触发 (require_at)</span>
          </label>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">API Base URL (cpa_base_url)</label>
            <input type="text" :value="String(aichat.cpa_base_url || '')" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_ai_chat', 'cpa_base_url', ($event.target as HTMLInputElement).value)" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">模型名 (cpa_model)</label>
            <input type="text" :value="String(aichat.cpa_model || '')" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_ai_chat', 'cpa_model', ($event.target as HTMLInputElement).value)" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">触发关键词 (逗号分隔)</label>
            <input type="text" :value="listToStr(aichat.trigger_keywords)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @input="setNested('napcat_ai_chat', 'trigger_keywords', strToList(($event.target as HTMLInputElement).value))" />
          </div>
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">人设系统提示词 (system_prompt)</label>
          <textarea
            rows="3"
            :value="String(aichat.system_prompt || '')"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNested('napcat_ai_chat', 'system_prompt', ($event.target as HTMLTextAreaElement).value)"
          ></textarea>
        </div>
      </div>
    </div>

    <!-- QQ Commands Global Settings (qq_commands) -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <MessageSquareCode class="w-4 h-4" />
        QQ 官方 Bot 全局指令设置（<code>qq_commands</code>）
      </h3>
      <div class="flex flex-wrap gap-4">
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input type="checkbox" :checked="Boolean(qqCmd.enabled)" class="accent-[var(--skin-accent)]" @change="setNested('qq_commands', 'enabled', ($event.target as HTMLInputElement).checked)" />
          <span>启用 QQ Bot 智能指令</span>
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input type="checkbox" :checked="qqCmd.translate_social !== false" class="accent-[var(--skin-accent)]" @change="setNested('qq_commands', 'translate_social', ($event.target as HTMLInputElement).checked)" />
          <span>指令解析社媒自动翻译</span>
        </label>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">指令模式 (mode)</label>
          <input type="text" :value="String(qqCmd.mode || '')" placeholder="如 user / group / all" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('qq_commands', 'mode', ($event.target as HTMLInputElement).value)" />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">授权 OpenID 列表 (allow_openids，逗号分隔)</label>
          <input type="text" :value="listToStr(qqCmd.allow_openids)" placeholder="允许执行指令的用户 OpenID" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('qq_commands', 'allow_openids', strToList(($event.target as HTMLInputElement).value))" />
        </div>
      </div>
    </div>
  </div>
</template>
