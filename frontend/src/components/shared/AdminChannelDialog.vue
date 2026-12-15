<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { X, Radio } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
const open = computed(() => store.channelDialogMode !== "closed");
const section = computed(() => store.channelDialogSection);

const form = reactive({
  name: "",
  remark: "",
  // QQ Official (config.schema.json: name, remark, app_id, target_openid, group_openid)
  app_id: "",
  app_secret_input: "",
  target_openid: "",
  group_openid: "",
  openid_mode: "user" as "user" | "group",
  // NapCat OneBot (config.schema.json: group_id, remark, forward_user_id, forward_nickname)
  group_id: "",
  forward_user_id: "",
  forward_nickname: "",
  // Telegram (config.schema.json: name, remark, target_chat)
  target_chat: "",
  bot_token_input: "",
});

const openidStatus = ref<string>("未启动");
const openidList = ref<string[]>([]);
const openidBusy = ref(false);

watch(
  [() => store.channelDialogMode, () => store.dialogChannel],
  ([mode, ch]) => {
    if (mode === "edit" && ch) {
      const r = ch.raw;
      form.name = String(r.name || "");
      form.remark = String(r.remark || "");
      form.app_id = String(r.app_id || "");
      form.app_secret_input = "";
      form.target_openid = String(r.target_openid || "");
      form.group_openid = String(r.group_openid || "");
      form.group_id = String(r.group_id || "");
      form.forward_user_id = String(r.forward_user_id || "");
      form.forward_nickname = String(r.forward_nickname || "");
      form.target_chat = String(r.target_chat || r.chat_id || "");
      form.bot_token_input = "";
    } else if (mode === "create") {
      Object.assign(form, {
        name: "",
        remark: "",
        app_id: "",
        app_secret_input: "",
        target_openid: "",
        group_openid: "",
        openid_mode: "user",
        group_id: "",
        forward_user_id: "",
        forward_nickname: "",
        target_chat: "",
        bot_token_input: "",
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
    const body =
      action === "start"
        ? {
            app_id: form.app_id.trim(),
            client_secret: form.app_secret_input.trim() || undefined,
            bot_name: form.name.trim() || undefined,
            mode: form.openid_mode,
          }
        : {};
    await apiRequest(`/api/qq_openid/${action}`, {
      method: "POST",
      body,
    });
    await fetchOpenidStatus();
  } catch (err) {
    openidStatus.value = err instanceof Error ? err.message : String(err);
  } finally {
    openidBusy.value = false;
  }
}

async function handleSave() {
  const payload: Record<string, unknown> =
    store.channelDialogMode === "create"
      ? {
          push_message: true,
          push_blog: false,
          push_x: false,
          push_instagram: false,
          push_tiktok: false,
          push_tiktok_live: false,
          push_showroom: false,
          push_live: false,
          push_alert: false,
          member_filter: [],
          blog_filter: [],
          social_filter: [],
        }
      : {};
  const secretsToCommit: Record<string, string> = {};

  if (section.value === "qq_official_bots") {
    const botName = form.name.trim() || form.remark.trim() || `qq_${Date.now().toString().slice(-4)}`;
    payload.name = botName;
    if (form.remark.trim()) payload.remark = form.remark.trim();
    if (form.app_id.trim()) payload.app_id = form.app_id.trim();
    if (form.target_openid.trim()) payload.target_openid = form.target_openid.trim();
    if (form.group_openid.trim()) payload.group_openid = form.group_openid.trim();
    if (form.app_secret_input.trim()) {
      secretsToCommit[`QQ_BOT_${botName.toUpperCase()}_SECRET`] = form.app_secret_input.trim();
    }
  } else if (section.value === "napcat_routes") {
    const gid = form.group_id.trim();
    if (!gid) {
      store.showToast("NapCat 路由必须填写群号 group_id");
      return;
    }
    payload.group_id = gid;
    if (form.remark.trim()) payload.remark = form.remark.trim();
    if (form.forward_user_id.trim()) payload.forward_user_id = form.forward_user_id.trim();
    if (form.forward_nickname.trim()) payload.forward_nickname = form.forward_nickname.trim();
  } else if (section.value === "tg_bots") {
    const tgName = form.name.trim() || form.remark.trim() || `tg_${Date.now().toString().slice(-4)}`;
    payload.name = tgName;
    if (form.remark.trim()) payload.remark = form.remark.trim();
    if (form.target_chat.trim()) payload.target_chat = form.target_chat.trim();
    if (form.bot_token_input.trim()) {
      secretsToCommit[`TG_BOT_${tgName.toUpperCase()}_TOKEN`] = form.bot_token_input.trim();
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
          <!-- QQ Official Fields -->
          <template v-if="section === 'qq_official_bots'">
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">Bot 标识（name，必填）</label>
                <input
                  v-model="form.name"
                  type="text"
                  placeholder="例如：main"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">显示备注（remark）</label>
                <input
                  v-model="form.remark"
                  type="text"
                  placeholder="例如：主推送群"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
            </div>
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
                <label class="block text-[var(--skin-muted)] mb-1">Client Secret（留空不改）</label>
                <input
                  v-model="form.app_secret_input"
                  type="password"
                  placeholder="仅上行写入 .env，不回显"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">单聊用户 OpenID（target_openid）</label>
                <input
                  v-model="form.target_openid"
                  type="text"
                  placeholder="用户 OpenID"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">群聊 OpenID（group_openid）</label>
                <input
                  v-model="form.group_openid"
                  type="text"
                  placeholder="目标群 OpenID"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
            </div>

            <!-- QQ OpenID Auto Capture (real payload: app_id, client_secret/bot_name, mode) -->
            <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2" style="border-radius: var(--skin-radius-sm);">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="font-medium flex items-center gap-1.5">
                  <Radio class="w-3.5 h-3.5" />
                  OpenID 自动捕获（{{ openidStatus }}）
                </span>
                <div class="flex flex-wrap items-center gap-1.5">
                  <select v-model="form.openid_mode" class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]">
                    <option value="user">私聊 user</option>
                    <option value="group">群聊 group</option>
                  </select>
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
                  @click="form.openid_mode === 'group' ? (form.group_openid = oid) : (form.target_openid = oid)"
                >
                  填入 {{ oid.slice(0, 12) }}...
                </button>
              </div>
            </div>
          </template>

          <!-- NapCat OneBot Fields (config.schema.json exact keys) -->
          <template v-else-if="section === 'napcat_routes'">
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">QQ 群号（group_id，必填）</label>
                <input
                  v-model="form.group_id"
                  type="text"
                  placeholder="例如：123456789"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">备注名称（remark）</label>
                <input
                  v-model="form.remark"
                  type="text"
                  placeholder="例如：乃木坂讨论群"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">合并转发伪造 QQ（forward_user_id）</label>
                <input
                  v-model="form.forward_user_id"
                  type="text"
                  placeholder="留空使用全局默认"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">合并转发昵称（forward_nickname）</label>
                <input
                  v-model="form.forward_nickname"
                  type="text"
                  placeholder="留空使用全局默认"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
            </div>
          </template>

          <!-- Telegram Bot Fields (config.schema.json exact keys) -->
          <template v-else>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">Bot 标识（name，必填）</label>
                <input
                  v-model="form.name"
                  type="text"
                  placeholder="例如：tg_main"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">备注名称（remark）</label>
                <input
                  v-model="form.remark"
                  type="text"
                  placeholder="例如：TG 频道"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
            </div>
            <div>
              <label class="block text-[var(--skin-muted)] mb-1">目标 Chat ID（target_chat）</label>
              <input
                v-model="form.target_chat"
                type="text"
                placeholder="-100xxxxxxxxxx"
                class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
            <div>
              <label class="block text-[var(--skin-muted)] mb-1">Bot Token（留空不改，填写后原子写入 .env）</label>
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
