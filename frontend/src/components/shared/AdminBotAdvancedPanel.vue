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

interface AllowOpenidEntry {
  openid: string;
  name: string;
  type: "group" | "user";
}

const newOpenidValue = ref("");
const newOpenidName = ref("");
const newOpenidType = ref<"group" | "user">("group");

const allowOpenidEntries = computed<AllowOpenidEntry[]>(() => {
  const raw = qqCmd.value.allow_openids;
  if (!Array.isArray(raw)) return [];
  const out: AllowOpenidEntry[] = [];
  for (const x of raw) {
    if (typeof x === "string") {
      const openid = x.trim().toUpperCase();
      if (openid) out.push({ openid, name: "", type: "group" });
    } else if (x && typeof x === "object") {
      const obj = x as Record<string, unknown>;
      const openid = String(obj.openid || obj.id || "").trim().toUpperCase();
      if (openid) {
        out.push({
          openid,
          name: String(obj.name || obj.remark || "").trim(),
          type: obj.type === "user" ? "user" : "group",
        });
      }
    }
  }
  return out;
});

function addAllowOpenid() {
  const openid = newOpenidValue.value.trim().toUpperCase();
  if (!openid) return;
  const next: AllowOpenidEntry[] = [
    ...allowOpenidEntries.value.filter((item) => item.openid !== openid),
    {
      openid,
      name: newOpenidName.value.trim(),
      type: newOpenidType.value,
    },
  ];
  setNested("qq_commands", "allow_openids", next);
  newOpenidValue.value = "";
  newOpenidName.value = "";
}

function removeAllowOpenid(idx: number) {
  const next = allowOpenidEntries.value.filter((_, i) => i !== idx);
  setNested("qq_commands", "allow_openids", next);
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
      <div class="space-y-2.5">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">指令模式</label>
          <select
            :value="String(qqCmd.mode || 'configured')"
            class="w-full sm:w-64 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @change="setNested('qq_commands', 'mode', ($event.target as HTMLSelectElement).value)"
          >
            <option value="configured">仅已配置通道 / 授权白名单 (configured)</option>
            <option value="all">允许全部群聊与私聊 (all)</option>
            <option value="group">仅群聊 (group)</option>
            <option value="user">仅私聊 (user)</option>
          </select>
        </div>

        <div class="space-y-2">
          <label class="block text-[11px] text-[var(--skin-muted)]">授权 OpenID 白名单（{{ allowOpenidEntries.length }} 项）</label>
          <div v-if="allowOpenidEntries.length" class="space-y-1.5">
            <div
              v-for="(entry, idx) in allowOpenidEntries"
              :key="`${entry.openid}-${idx}`"
              class="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="min-w-0 flex flex-wrap items-center gap-2">
                <span class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)]">
                  {{ entry.type === "user" ? "私聊" : "群聊" }}
                </span>
                <span class="font-mono text-[11px] break-all">{{ entry.openid }}</span>
                <span v-if="entry.name" class="text-[11px] text-[var(--skin-muted)]">({{ entry.name }})</span>
              </div>
              <button
                type="button"
                class="px-2 py-0.5 text-[11px] text-rose-500 border border-rose-500/30 hover:bg-rose-500/10 shrink-0"
                style="border-radius: var(--skin-radius-sm);"
                @click="removeAllowOpenid(idx)"
              >
                移除
              </button>
            </div>
          </div>
          <div v-else class="text-[11px] text-[var(--skin-muted)]">暂未配置额外授权 OpenID</div>

          <div class="flex flex-wrap gap-2">
            <input
              v-model="newOpenidValue"
              type="text"
              placeholder="输入 OpenID..."
              class="flex-1 min-w-[180px] px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
            />
            <input
              v-model="newOpenidName"
              type="text"
              placeholder="备注名称（可选）"
              class="w-36 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            />
            <select
              v-model="newOpenidType"
              class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            >
              <option value="group">群聊</option>
              <option value="user">私聊</option>
            </select>
            <button
              type="button"
              class="px-3 py-1.5 text-white font-medium shrink-0"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              @click="addAllowOpenid"
            >
              添加
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- Telegram Global Settings -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <Bot class="w-4 h-4" />
        Telegram Bot 全局设置
      </h3>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">Telegram API 地址（可选反代）</label>
          <input
            type="text"
            :value="getTopStr('tg_api_base')"
            placeholder="默认 https://api.telegram.org"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setTopStr('tg_api_base', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">默认发送超时（秒）</label>
          <input
            type="number"
            min="5"
            :value="Number(store.config?.tg_send_timeout ?? 30)"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="store.config && (store.config.tg_send_timeout = Number(($event.target as HTMLInputElement).value))"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">独立代理覆盖（留空沿用全局代理）</label>
          <input
            type="text"
            :value="getTopStr('tg_proxy')"
            placeholder="http://127.0.0.1:7890"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setTopStr('tg_proxy', ($event.target as HTMLInputElement).value)"
          />
        </div>
      </div>
    </div>
  </div>
</template>
