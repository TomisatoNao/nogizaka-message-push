<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { X, Radio, Sliders } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
const open = computed(() => store.channelDialogMode !== "closed");
const section = computed(() => store.channelDialogSection);

const form = reactive({
  name: "",
  remark: "",
  enabled: true,
  // QQ Official
  app_id: "",
  secret_env: "",
  app_secret_input: "",
  group_openid: "",
  command_openids: "",
  // NapCat OneBot
  ws_url: "",
  http_url: "",
  group_id: "",
  user_id: "",
  access_token: "",
  // OneBot Advanced
  inbound_parse_enabled: false,
  pic_cmd_enabled: false,
  ai_chat_enabled: false,
  ai_chat_persona: "",
  // Telegram
  bot_token_env: "",
  bot_token_input: "",
  chat_id: "",
  thread_id: "",
});

const showAdvanced = ref(false);
const openidStatus = ref<string>("未启动");
const openidList = ref<string[]>([]);
const openidBusy = ref(false);

watch(
  [() => store.channelDialogMode, () => store.dialogChannel],
  ([mode, ch]) => {
    showAdvanced.value = false;
    if (mode === "edit" && ch) {
      const r = ch.raw;
      form.name = String(r.name || "");
      form.remark = String(r.remark || "");
      form.enabled = r.enabled !== false;
      form.app_id = String(r.app_id || r.appid || "");
      form.secret_env = String(r.secret_env || r.app_secret_env || "");
      form.app_secret_input = "";
      form.group_openid = String(r.group_openid || r.openid || "");
      form.command_openids = Array.isArray(r.command_openids)
        ? r.command_openids.join(", ")
        : Array.isArray(r.allowed_openids)
          ? r.allowed_openids.join(", ")
          : "";
      form.ws_url = String(r.ws_url || "");
      form.http_url = String(r.http_url || r.api_url || "");
      form.group_id = String(r.group_id || "");
      form.user_id = String(r.user_id || "");
      form.access_token = String(r.access_token || "");
      form.inbound_parse_enabled = Boolean(r.inbound_parse_enabled ?? r.enable_inbound_parse);
      form.pic_cmd_enabled = Boolean(r.pic_cmd_enabled ?? r.enable_pic_cmd);
      form.ai_chat_enabled = Boolean(r.ai_chat_enabled ?? r.enable_ai_chat);
      form.ai_chat_persona = String(r.ai_chat_persona || "");
      form.bot_token_env = String(r.bot_token_env || r.token_env || "");
      form.bot_token_input = "";
      form.chat_id = String(r.chat_id || "");
      form.thread_id = String(r.thread_id || "");
    } else if (mode === "create") {
      Object.assign(form, {
        name: "",
        remark: "",
        enabled: true,
        app_id: "",
        secret_env: "",
        app_secret_input: "",
        group_openid: "",
        command_openids: "",
        ws_url: "",
        http_url: "",
        group_id: "",
        user_id: "",
        access_token: "",
        inbound_parse_enabled: false,
        pic_cmd_enabled: false,
        ai_chat_enabled: false,
        ai_chat_persona: "",
        bot_token_env: "",
        bot_token_input: "",
        chat_id: "",
        thread_id: "",
      });
    }
  },
  { immediate: true },
);

async function fetchOpenidStatus() {
  openidBusy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; running?: boolean; captured?: string[]; openids?: string[]; message?: string }>(
      "/api/qq_openid/status",
    );
    openidStatus.value = res.running ? "监听中..." : res.message || "已停止";
    openidList.value = res.captured ?? res.openids ?? [];
  } catch {
    openidStatus.value = "无法获取状态";
  } finally {
    openidBusy.value = false;
  }
}

async function toggleOpenidCapture(action: "start" | "stop") {
  openidBusy.value = true;
  try {
    await apiRequest(`/api/qq_openid/${action}`, {
      method: "POST",
      body: { app_id: form.app_id || undefined },
    });
    await fetchOpenidStatus();
  } catch (err) {
    openidStatus.value = err instanceof Error ? err.message : String(err);
  } finally {
    openidBusy.value = false;
  }
}

async function handleSave() {
  const payload: Record<string, unknown> = {
    remark: form.remark.trim() || form.name.trim() || undefined,
    name: form.name.trim() || form.remark.trim() || undefined,
    enabled: form.enabled,
  };
  const secretsToCommit: Record<string, string> = {};

  if (section.value === "qq_official_bots") {
    payload.app_id = form.app_id.trim();
    payload.group_openid = form.group_openid.trim();
    if (form.secret_env.trim()) payload.secret_env = form.secret_env.trim();
    const cmdIds = form.command_openids
      .split(/[,，\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
    payload.command_openids = cmdIds;
    if (form.app_secret_input.trim()) {
      const envKey = form.secret_env.trim() || `QQ_BOT_SECRET_${form.app_id.trim() || "NEW"}`;
      payload.secret_env = envKey;
      secretsToCommit[envKey] = form.app_secret_input.trim();
    }
  } else if (section.value === "napcat_routes") {
    if (form.ws_url.trim()) payload.ws_url = form.ws_url.trim();
    if (form.http_url.trim()) payload.http_url = form.http_url.trim();
    if (form.group_id.trim()) payload.group_id = form.group_id.trim();
    if (form.user_id.trim()) payload.user_id = form.user_id.trim();
    if (form.access_token.trim()) payload.access_token = form.access_token.trim();
    payload.inbound_parse_enabled = form.inbound_parse_enabled;
    payload.pic_cmd_enabled = form.pic_cmd_enabled;
    payload.ai_chat_enabled = form.ai_chat_enabled;
    if (form.ai_chat_persona.trim()) payload.ai_chat_persona = form.ai_chat_persona.trim();
  } else if (section.value === "tg_bots") {
    payload.chat_id = form.chat_id.trim();
    if (form.thread_id.trim()) payload.thread_id = form.thread_id.trim();
    if (form.bot_token_env.trim()) payload.bot_token_env = form.bot_token_env.trim();
    if (form.bot_token_input.trim()) {
      const envKey = form.bot_token_env.trim() || `TG_BOT_TOKEN_${Date.now().toString().slice(-4)}`;
      payload.bot_token_env = envKey;
      secretsToCommit[envKey] = form.bot_token_input.trim();
    }
  }

  store.upsertChannelDraft(section.value, store.channelDialogTargetId, payload);

  if (Object.keys(secretsToCommit).length > 0) {
    await store.commitConfigWithSecrets(secretsToCommit);
  } else {
    store.showToast("通道草稿已更新（点击底部保存生效）");
  }
  store.closeChannelDialog();
}

const titleText = computed(() => {
  const modeLabel = store.channelDialogMode === "create" ? "新增" : "编辑";
  if (section.value === "qq_official_bots") return `${modeLabel} QQ 官方 Bot`;
  if (section.value === "napcat_routes") return `${modeLabel} NapCat OneBot 路由`;
  return `${modeLabel} Telegram Bot`;
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      :aria-label="titleText"
      @click.self="store.closeChannelDialog()"
    >
      <div
        class="w-full max-w-lg max-h-[90vh] overflow-y-auto border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] p-5 space-y-4 shadow-2xl text-xs"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between border-b border-[var(--skin-border)] pb-3">
          <h3 class="text-base font-semibold">{{ titleText }}</h3>
          <button type="button" class="p-1 text-[var(--skin-muted)]" @click="store.closeChannelDialog()">
            <X class="w-4 h-4" />
          </button>
        </div>

        <div class="space-y-3">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <div>
              <label class="block text-[var(--skin-muted)] mb-1">通道名称 / 备注</label>
              <input
                v-model="form.remark"
                type="text"
                placeholder="例如：主推送群"
                class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
            <label class="flex items-center justify-between px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] self-end cursor-pointer" style="border-radius: var(--skin-radius-sm);">
              <span>启用此通道</span>
              <input v-model="form.enabled" type="checkbox" class="accent-[var(--skin-accent)] w-4 h-4" />
            </label>
          </div>

          <!-- QQ Official Fields -->
          <template v-if="section === 'qq_official_bots'">
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">AppID</label>
                <input
                  v-model="form.app_id"
                  type="text"
                  placeholder="QQ Bot AppID"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">凭证环境变量名</label>
                <input
                  v-model="form.secret_env"
                  type="text"
                  placeholder="如 QQ_BOT_SECRET_1"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
            </div>
            <div>
              <label class="block text-[var(--skin-muted)] mb-1">AppSecret（留空则不修改，填写后原子写入 .env）</label>
              <input
                v-model="form.app_secret_input"
                type="password"
                placeholder="仅上行写入 .env，不回显"
                class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
            <div>
              <label class="block text-[var(--skin-muted)] mb-1">目标群 OpenID（group_openid）</label>
              <input
                v-model="form.group_openid"
                type="text"
                placeholder="目标群 OpenID"
                class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
            <div>
              <label class="block text-[var(--skin-muted)] mb-1">Bot 智能指令授权 OpenID（逗号分隔）</label>
              <input
                v-model="form.command_openids"
                type="text"
                placeholder="允许触发 Bot 指令的用户 OpenID 列表"
                class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
            <!-- QQ OpenID Auto Capture -->
            <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2" style="border-radius: var(--skin-radius-sm);">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="font-medium flex items-center gap-1.5">
                  <Radio class="w-3.5 h-3.5" />
                  OpenID 自动捕获（{{ openidStatus }}）
                </span>
                <div class="flex gap-1.5">
                  <button type="button" class="px-2 py-1 border border-[var(--skin-border)]" :disabled="openidBusy" @click="toggleOpenidCapture('start')">开始捕获</button>
                  <button type="button" class="px-2 py-1 border border-[var(--skin-border)]" :disabled="openidBusy" @click="toggleOpenidCapture('stop')">停止</button>
                  <button type="button" class="px-2 py-1 border border-[var(--skin-border)]" :disabled="openidBusy" @click="fetchOpenidStatus">刷新</button>
                </div>
              </div>
              <div v-if="openidList.length" class="flex flex-wrap gap-1.5">
                <button
                  v-for="oid in openidList"
                  :key="oid"
                  type="button"
                  class="px-2 py-0.5 font-mono text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)]"
                  @click="form.group_openid = oid"
                >
                  填入 {{ oid.slice(0, 12) }}...
                </button>
              </div>
            </div>
          </template>

          <!-- NapCat OneBot Fields -->
          <template v-else-if="section === 'napcat_routes'">
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">WebSocket 地址（ws_url）</label>
                <input
                  v-model="form.ws_url"
                  type="text"
                  placeholder="ws://127.0.0.1:3001"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">HTTP API 地址（http_url）</label>
                <input
                  v-model="form.http_url"
                  type="text"
                  placeholder="http://127.0.0.1:3000"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">群号（group_id）</label>
                <input
                  v-model="form.group_id"
                  type="text"
                  placeholder="QQ 群号"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">Access Token（可选）</label>
                <input
                  v-model="form.access_token"
                  type="password"
                  placeholder="OneBot Token"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
            </div>

            <!-- OneBot Advanced Settings Toggle -->
            <div class="pt-2 border-t border-[var(--skin-border)] space-y-2">
              <button
                type="button"
                class="inline-flex items-center gap-1.5 text-[var(--skin-accent)] font-medium"
                @click="showAdvanced = !showAdvanced"
              >
                <Sliders class="w-3.5 h-3.5" />
                <span>{{ showAdvanced ? "收起 OneBot 高级设置" : "展开 OneBot 高级设置（入站解析 / 美图 / AI 拟人）" }}</span>
              </button>
              <div v-if="showAdvanced" class="space-y-2 p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
                <label class="flex items-center justify-between cursor-pointer">
                  <span>入站群消息社媒链接自动解析</span>
                  <input v-model="form.inbound_parse_enabled" type="checkbox" class="accent-[var(--skin-accent)] w-4 h-4" />
                </label>
                <label class="flex items-center justify-between cursor-pointer">
                  <span>群内随机美图指令（美图 / 成员名）</span>
                  <input v-model="form.pic_cmd_enabled" type="checkbox" class="accent-[var(--skin-accent)] w-4 h-4" />
                </label>
                <label class="flex items-center justify-between cursor-pointer">
                  <span>AI 拟人群聊互动</span>
                  <input v-model="form.ai_chat_enabled" type="checkbox" class="accent-[var(--skin-accent)] w-4 h-4" />
                </label>
                <div v-if="form.ai_chat_enabled">
                  <label class="block text-[var(--skin-muted)] mb-1">AI 拟人人设提示词</label>
                  <textarea
                    v-model="form.ai_chat_persona"
                    rows="2"
                    placeholder="例如：温柔可爱的乃木坂粉丝助手..."
                    class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
                    style="border-radius: var(--skin-radius-sm);"
                  ></textarea>
                </div>
              </div>
            </div>
          </template>

          <!-- Telegram Bot Fields -->
          <template v-else>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">Chat ID</label>
                <input
                  v-model="form.chat_id"
                  type="text"
                  placeholder="-100xxxxxxxxxx"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">Topic Thread ID（可选）</label>
                <input
                  v-model="form.thread_id"
                  type="text"
                  placeholder="论坛群主题 ID"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
            </div>
            <div>
              <label class="block text-[var(--skin-muted)] mb-1">Bot Token 环境变量名</label>
              <input
                v-model="form.bot_token_env"
                type="text"
                placeholder="如 TG_BOT_TOKEN"
                class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
            <div>
              <label class="block text-[var(--skin-muted)] mb-1">Bot Token（留空不修改，填写后原子写入 .env）</label>
              <input
                v-model="form.bot_token_input"
                type="password"
                placeholder="123456:ABC-DEF..."
                class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
          </template>
        </div>

        <div class="flex items-center justify-end gap-2 pt-3 border-t border-[var(--skin-border)]">
          <button
            type="button"
            class="px-3 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.closeChannelDialog()"
          >
            取消
          </button>
          <button
            type="button"
            class="px-4 py-1.5 text-white font-medium"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            @click="handleSave"
          >
            保存通道
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
