<script setup lang="ts">
import { computed, ref } from "vue";
import { Plus, Pencil, Trash2, SlidersHorizontal, Radio, Bot, Send, Link2, Bell } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

// Global push channel master switches (config.channels: napcat / telegram / qq_official)
const globalChannels = computed(() => {
  const ch = (store.config?.channels as Record<string, unknown>) ?? {};
  return [
    { key: "napcat", label: "OneBot QQ 总开关", enabled: ch.napcat !== false },
    { key: "telegram", label: "Telegram Bot 总开关", enabled: ch.telegram !== false },
    { key: "qq_official", label: "QQ 官方 Bot 总开关", enabled: ch.qq_official !== false },
  ];
});

function toggleGlobalChannel(key: string) {
  if (!store.config) return;
  if (!store.config.channels || typeof store.config.channels !== "object" || Array.isArray(store.config.channels)) {
    store.config.channels = {};
  }
  const ch = store.config.channels as Record<string, unknown>;
  ch[key] = ch[key] === false;
}

function getTopStr(key: string): string {
  const v = store.config?.[key];
  return v === undefined || v === null ? "" : String(v);
}

function setTopStr(key: string, val: string) {
  if (!store.config) return;
  store.config[key] = val;
}

function getTopNum(key: string, fallback: number): number {
  const v = store.config?.[key];
  return typeof v === "number" ? v : Number(v ?? fallback) || fallback;
}

function setTopNum(key: string, raw: string) {
  if (!store.config) return;
  const n = Number(raw);
  if (!Number.isNaN(n)) store.config[key] = n;
}

// Inline Test Push (/api/test_push) & Manual Social Link Parse/Push
const testChannel = ref<"napcat" | "qq_official" | "telegram">("napcat");
const testTarget = ref("");
const testText = ref("这是来自 Sakamichi WebUI V2 的测试推送。");
const pushBusy = ref(false);
const pushMsg = ref("");

function prefillTestTarget() {
  const first = store.channels.find((c) => {
    if (testChannel.value === "napcat") return c.sectionKey === "napcat_routes";
    if (testChannel.value === "qq_official") return c.sectionKey === "qq_official_bots";
    return c.sectionKey === "tg_bots";
  });
  if (!first) return;
  const r = first.raw;
  testTarget.value = String(r.group_id || r.group_openid || r.target_openid || r.target_chat || "");
}

async function sendTestPush() {
  if (!testTarget.value.trim()) {
    prefillTestTarget();
  }
  if (!testTarget.value.trim()) {
    pushMsg.value = "请先填写测试推送目标（如群号 / OpenID / Chat ID）";
    return;
  }
  pushBusy.value = true;
  pushMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/test_push", {
      method: "POST",
      body: {
        channel: testChannel.value,
        target: testTarget.value.trim(),
        text: testText.value.trim() || "这是来自 Sakamichi WebUI V2 的测试推送。",
      },
    });
    pushMsg.value = res.message || "测试推送已发送";
    store.showToast(pushMsg.value);
  } catch (err) {
    pushMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    pushBusy.value = false;
  }
}

const socialUrl = ref("");
const parsedPost = ref<Record<string, unknown> | null>(null);
const parsedPreview = ref("");
const selectedChannelIds = ref<string[]>([]);

async function parseSocialLink() {
  if (!socialUrl.value.trim()) return;
  pushBusy.value = true;
  parsedPreview.value = "";
  parsedPost.value = null;
  try {
    const res = await apiRequest<Record<string, unknown>>("/api/social/parse_post", {
      method: "POST",
      body: { url: socialUrl.value.trim() },
    });
    parsedPost.value = res;
    parsedPreview.value = `${res.author || ""} ${res.title || res.text || "解析成功"}`.trim();
  } catch (err) {
    parsedPreview.value = err instanceof Error ? err.message : String(err);
  } finally {
    pushBusy.value = false;
  }
}

function toggleTargetChannel(id: string) {
  if (selectedChannelIds.value.includes(id)) {
    selectedChannelIds.value = selectedChannelIds.value.filter((x) => x !== id);
  } else {
    selectedChannelIds.value = [...selectedChannelIds.value, id];
  }
}

async function manualPushSocial() {
  if (!parsedPost.value) return;
  pushBusy.value = true;
  pushMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/social/manual_push", {
      method: "POST",
      body: {
        url: socialUrl.value.trim(),
        post: parsedPost.value,
        targets: selectedChannelIds.value.length ? selectedChannelIds.value : undefined,
      },
    });
    pushMsg.value = res.message || "社媒内容已手动推送";
    store.showToast(pushMsg.value);
  } catch (err) {
    pushMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    pushBusy.value = false;
  }
}
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Global Channel Master Switches -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex items-center justify-between">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Radio class="w-4 h-4" />
          全局推送通道总开关
        </h3>
        <span class="text-[11px] text-[var(--skin-muted)]">关闭总开关将暂停该协议下全部路由</span>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
        <button
          v-for="gc in globalChannels"
          :key="gc.key"
          type="button"
          class="px-3.5 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between transition"
          style="border-radius: var(--skin-radius-sm);"
          @click="toggleGlobalChannel(gc.key)"
        >
          <span class="font-medium">{{ gc.label }}</span>
          <span
            class="px-2 py-0.5 font-mono text-[10px] rounded"
            :class="gc.enabled ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400' : 'text-[var(--skin-muted)]'"
          >
            {{ gc.enabled ? "已开启" : "已关闭" }}
          </span>
        </button>
      </div>
    </div>

    <!-- Channel Routes CRUD -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 class="text-sm font-semibold">推送通道与路由列表（{{ store.channels.length }}）</h3>
          <div class="text-[11px] text-[var(--skin-muted)]">支持新增、编辑、删除及各通道独立的订阅过滤规则</div>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 text-white font-medium"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            @click="store.openCreateChannel('qq_official_bots')"
          >
            <Plus class="w-3.5 h-3.5" />
            <span>QQ 官方 Bot</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.openCreateChannel('napcat_routes')"
          >
            <Plus class="w-3.5 h-3.5" />
            <span>OneBot 路由</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.openCreateChannel('tg_bots')"
          >
            <Plus class="w-3.5 h-3.5" />
            <span>Telegram Bot</span>
          </button>
        </div>
      </div>

      <div class="space-y-2">
        <div
          v-for="ch in store.channels"
          :key="ch.id"
          class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-2">
              <span class="font-semibold truncate">{{ ch.name }}</span>
              <span class="font-mono text-[10px] px-1.5 py-0.5 border border-[var(--skin-border)] text-[var(--skin-muted)]">
                {{ ch.protocol }}
              </span>
            </div>
            <div class="text-[11px] text-[var(--skin-muted)] mt-0.5 truncate">
              订阅：{{ ch.subscriptions.join(" · ") || "无" }}
              <span v-if="ch.members.length"> | 白名单：{{ ch.members.length }} 人</span>
              <span v-if="ch.blogGroups.length"> | 博客团：{{ ch.blogGroups.join("/") }}</span>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-1.5 shrink-0">
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.openSubFilter(ch.id)"
            >
              <SlidersHorizontal class="w-3 h-3" />
              <span>订阅规则</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.openEditChannel(ch.id)"
            >
              <Pencil class="w-3 h-3" />
              <span>编辑</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2 py-1 border border-rose-500/30 text-rose-500 bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.deleteChannelDraft(ch.id)"
            >
              <Trash2 class="w-3 h-3" />
            </button>
          </div>
        </div>
        <div v-if="!store.channels.length" class="text-[var(--skin-muted)] py-4 text-center">
          暂无推送通道，请点击上方按钮新增
        </div>
      </div>
    </div>

    <!-- Protocol Connection, Throttling & Alert Parameters -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Bot class="w-4 h-4" />
          OneBot / NapCat 连接与发信参数
        </h3>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div class="sm:col-span-2">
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
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">QQ 发送节流间隔（秒）</label>
            <input
              type="number"
              step="0.1"
              min="0"
              :value="getTopNum('qq_send_interval', 1.5)"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setTopNum('qq_send_interval', ($event.target as HTMLInputElement).value)"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">OneBot 发送超时（秒）</label>
            <input
              type="number"
              min="5"
              :value="getTopNum('napcat_send_timeout_seconds', 45)"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setTopNum('napcat_send_timeout_seconds', ($event.target as HTMLInputElement).value)"
            />
          </div>
        </div>
      </div>

      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Bell class="w-4 h-4" />
          Telegram 全局与系统告警冷却
        </h3>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div class="sm:col-span-2">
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
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">TG 默认发送超时（秒）</label>
            <input
              type="number"
              min="5"
              :value="getTopNum('tg_send_timeout', 30)"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setTopNum('tg_send_timeout', ($event.target as HTMLInputElement).value)"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">异常告警冷却时间（秒）</label>
            <input
              type="number"
              min="60"
              :value="getTopNum('alert_cooldown', 3600)"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setTopNum('alert_cooldown', ($event.target as HTMLInputElement).value)"
            />
          </div>
          <div class="sm:col-span-2">
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">TG 独立代理覆盖（留空沿用全局代理）</label>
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

    <!-- In-Place Test Push & Manual Social Push -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Send class="w-4 h-4" />
            就地测试推送
          </h3>
          <span v-if="pushMsg" class="font-mono text-[11px] text-[var(--skin-accent)]">{{ pushMsg }}</span>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <select
            v-model="testChannel"
            class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @change="prefillTestTarget"
          >
            <option value="napcat">NapCat 群聊</option>
            <option value="qq_official">QQ 官方 Bot</option>
            <option value="telegram">Telegram Bot</option>
          </select>
          <input
            v-model="testTarget"
            type="text"
            placeholder="目标群号 / OpenID / Chat ID"
            class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
        </div>
        <div class="flex flex-wrap gap-2">
          <input
            v-model="testText"
            type="text"
            placeholder="测试推送文案..."
            class="flex-1 min-w-[160px] px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
          <button
            type="button"
            class="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-white font-medium shrink-0 disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="pushBusy"
            @click="sendTestPush"
          >
            <Send class="w-3.5 h-3.5" />
            <span>发送测试推送</span>
          </button>
        </div>
      </div>

      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Link2 class="w-4 h-4" />
          社媒单链接解析与手动推送
        </h3>
        <div class="flex gap-2">
          <input
            v-model="socialUrl"
            type="url"
            placeholder="输入 X / Instagram / TikTok 链接..."
            class="flex-1 min-w-0 px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
          <button
            type="button"
            class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] shrink-0 disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="pushBusy"
            @click="parseSocialLink"
          >
            解析
          </button>
        </div>
        <div v-if="parsedPreview" class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2.5" style="border-radius: var(--skin-radius-sm);">
          <div class="text-[var(--skin-text)]">{{ parsedPreview }}</div>
          <div v-if="parsedPost && store.channels.length" class="space-y-1.5 pt-2 border-t border-[var(--skin-border)]">
            <div class="text-[11px] text-[var(--skin-muted)]">选择推送通道（不选则默认全部已启用通道）：</div>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="ch in store.channels"
                :key="ch.id"
                type="button"
                class="px-2 py-0.5 border text-[11px]"
                style="border-radius: var(--skin-radius-sm);"
                :class="selectedChannelIds.includes(ch.id) ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)]'"
                @click="toggleTargetChannel(ch.id)"
              >
                {{ ch.name }}
              </button>
            </div>
            <button
              type="button"
              class="inline-flex items-center gap-1 px-3 py-1.5 text-white font-medium disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="pushBusy"
              @click="manualPushSocial"
            >
              <Send class="w-3 h-3" />
              <span>手动推送选中通道</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
