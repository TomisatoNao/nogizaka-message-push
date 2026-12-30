<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { AlertCircle, CheckCircle2, KeyRound, Loader2, Radio, Square, X } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";
import {
  QQ_BOT_NAME_RE,
  generateChannelBotName,
  qqOfficialSecretEnvKey,
  tgTokenEnvKey,
} from "@/core/utils/channelRouting";

interface QqBotStatusEntry {
  name?: string;
  remark?: string;
  app_id?: boolean;
  client_secret?: boolean;
  target_openid?: boolean;
  group_openid?: boolean;
  secret_env?: string;
  ok?: boolean;
}

interface OpenIdStatusResponse {
  ok: boolean;
  state?: "idle" | "connecting" | "waiting" | "captured" | "error" | "stopped";
  openid?: string;
  sender?: string;
  error?: string;
  seconds_left?: number;
  mode?: "user" | "group";
  available?: boolean;
  via_existing_listener?: boolean;
}

interface ReusableQqBot {
  name: string;
  remark: string;
  appId: string;
  secretEnv: string;
}

const POLL_INTERVAL_MS = 1500;

const store = useAdminStore();
const open = computed(() => store.channelDialogMode !== "closed");
const isEdit = computed(() => store.channelDialogMode === "edit");
const section = computed(() => store.channelDialogSection);

const form = reactive({
  name: "",
  remark: "",
  // QQ Official
  app_id: "",
  app_secret_input: "",
  cred_mode: "manual" as "manual" | "reuse",
  reuse_bot_name: "",
  target_openid: "",
  group_openid: "",
  // NapCat OneBot
  group_id: "",
  forward_user_id: "",
  forward_nickname: "",
  // Telegram
  target_chat: "",
  bot_token_input: "",
});

const originalName = ref("");
const originalGroupId = ref("");
const submitting = ref(false);
const dialogError = ref("");

// OpenID Capture state
const openidState = ref<"idle" | "connecting" | "waiting" | "captured" | "error" | "stopped">("idle");
const openidMode = ref<"user" | "group">("user");
const openidSecondsLeft = ref(0);
const openidCaptured = ref("");
const openidSender = ref("");
const openidError = ref("");
const openidNotice = ref("");
const openidViaExisting = ref(false);
const openidBusy = ref(false);
const openidInitiatedByDialog = ref(false);
let pollTimer: ReturnType<typeof setInterval> | null = null;

const isCapturing = computed(() => openidState.value === "connecting" || openidState.value === "waiting");

function clearPollTimer() {
  if (pollTimer !== null) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function resetOpenidState() {
  clearPollTimer();
  openidState.value = "idle";
  openidSecondsLeft.value = 0;
  openidCaptured.value = "";
  openidSender.value = "";
  openidError.value = "";
  openidNotice.value = "";
  openidViaExisting.value = false;
  openidBusy.value = false;
  openidInitiatedByDialog.value = false;
}

async function stopActiveCaptureIfOwned() {
  const shouldStop = openidInitiatedByDialog.value && isCapturing.value;
  clearPollTimer();
  openidInitiatedByDialog.value = false;
  if (!shouldStop) return;
  try {
    await apiRequest("/api/qq_openid/stop", { method: "POST", body: {} });
  } catch {
    // Ignore stop errors during cleanup.
  }
}

const qqStatusList = computed<QqBotStatusEntry[]>(() =>
  Array.isArray(store.qqBotStatus) ? (store.qqBotStatus as QqBotStatusEntry[]) : [],
);

function findQqBotStatus(name: string): QqBotStatusEntry | undefined {
  const target = name.trim().toLowerCase();
  if (!target) return undefined;
  return qqStatusList.value.find((item) => String(item.name || "").trim().toLowerCase() === target);
}

const existingQqBots = computed<Record<string, unknown>[]>(() =>
  Array.isArray(store.config?.qq_official_bots)
    ? (store.config?.qq_official_bots as Record<string, unknown>[])
    : [],
);

const existingTgBots = computed<Record<string, unknown>[]>(() =>
  Array.isArray(store.config?.tg_bots)
    ? (store.config?.tg_bots as Record<string, unknown>[])
    : [],
);

const existingNapcatRoutes = computed<Record<string, unknown>[]>(() =>
  Array.isArray(store.config?.napcat_routes)
    ? (store.config?.napcat_routes as Record<string, unknown>[])
    : [],
);

const reusableQqBots = computed<ReusableQqBot[]>(() => {
  const selfName = isEdit.value ? originalName.value.trim().toLowerCase() : "";
  const out: ReusableQqBot[] = [];
  for (const raw of existingQqBots.value) {
    const name = String(raw.name || "").trim();
    const appId = String(raw.app_id || "").trim();
    if (!name || !appId) continue;
    if (selfName && name.toLowerCase() === selfName) continue;
    const status = findQqBotStatus(name);
    if (!status?.client_secret) continue;
    const secretEnv = String(status.secret_env || qqOfficialSecretEnvKey(name)).trim();
    if (!secretEnv) continue;
    out.push({
      name,
      remark: String(raw.remark || "").trim(),
      appId,
      secretEnv,
    });
  }
  return out;
});

const selectedReuseBot = computed<ReusableQqBot | null>(() =>
  reusableQqBots.value.find((b) => b.name === form.reuse_bot_name) ?? null,
);

const currentQqEnvKey = computed(() => qqOfficialSecretEnvKey(form.name));
const originalQqEnvKey = computed(() => {
  if (!isEdit.value || !originalName.value) return "";
  const st = findQqBotStatus(originalName.value);
  return String(st?.secret_env || qqOfficialSecretEnvKey(originalName.value)).trim();
});
const originalQqSecretConfigured = computed(() =>
  isEdit.value ? Boolean(findQqBotStatus(originalName.value)?.client_secret) : false,
);

const currentTgEnvKey = computed(() => tgTokenEnvKey(form.name));
const originalTgEnvKey = computed(() => (isEdit.value ? tgTokenEnvKey(originalName.value) : ""));
const tgStatusMap = computed<Record<string, { env_key?: string; configured?: boolean }>>(() => {
  const raw = (store.envStatus as Record<string, unknown> | undefined)?.tg_bots;
  return raw && typeof raw === "object" && !Array.isArray(raw)
    ? (raw as Record<string, { env_key?: string; configured?: boolean }>)
    : {};
});
const originalTgTokenConfigured = computed(() =>
  isEdit.value ? Boolean(tgStatusMap.value[originalName.value]?.configured) : false,
);

const qqNameFormatError = computed(() => {
  if (section.value !== "qq_official_bots") return "";
  const trimmed = form.name.trim();
  if (!trimmed) return "请输入 Bot 内部标识";
  if (isEdit.value && trimmed === originalName.value && !form.app_secret_input.trim() && form.cred_mode !== "reuse") {
    return "";
  }
  if (!QQ_BOT_NAME_RE.test(trimmed)) {
    return "须以小写字母开头，仅含小写字母、数字和下划线";
  }
  return "";
});

const qqRenameMigrationHint = computed(() => {
  if (
    section.value !== "qq_official_bots" ||
    !isEdit.value ||
    form.cred_mode !== "manual" ||
    form.app_secret_input.trim() ||
    !originalQqSecretConfigured.value
  ) {
    return "";
  }
  if (originalQqEnvKey.value && currentQqEnvKey.value && originalQqEnvKey.value !== currentQqEnvKey.value) {
    return `保存时将自动迁移密钥变量：${originalQqEnvKey.value} → ${currentQqEnvKey.value}`;
  }
  return "";
});

const tgRenameMigrationHint = computed(() => {
  if (
    section.value !== "tg_bots" ||
    !isEdit.value ||
    form.bot_token_input.trim() ||
    !originalTgTokenConfigured.value
  ) {
    return "";
  }
  if (originalTgEnvKey.value && currentTgEnvKey.value && originalTgEnvKey.value !== currentTgEnvKey.value) {
    return `保存时将自动迁移 Token 变量：${originalTgEnvKey.value} → ${currentTgEnvKey.value}`;
  }
  return "";
});

watch(
  () => form.reuse_bot_name,
  (botName) => {
    if (form.cred_mode !== "reuse") return;
    const found = reusableQqBots.value.find((b) => b.name === botName);
    if (found) {
      form.app_id = found.appId;
    }
  },
);

watch(
  () => form.cred_mode,
  (mode) => {
    if (mode === "reuse") {
      if (!form.reuse_bot_name && reusableQqBots.value.length > 0) {
        form.reuse_bot_name = reusableQqBots.value[0].name;
      }
      if (selectedReuseBot.value) {
        form.app_id = selectedReuseBot.value.appId;
      }
    }
  },
);

watch(
  [() => store.channelDialogMode, () => store.dialogChannel, () => store.channelDialogSection],
  ([mode, ch, sec]) => {
    dialogError.value = "";
    submitting.value = false;
    resetOpenidState();

    if (mode === "edit" && ch) {
      const r = ch.raw;
      form.name = String(r.name || "");
      form.remark = String(r.remark || "");
      form.app_id = String(r.app_id || "");
      form.app_secret_input = "";
      form.cred_mode = "manual";
      form.reuse_bot_name = "";
      form.target_openid = String(r.target_openid || "");
      form.group_openid = String(r.group_openid || "");
      form.group_id = r.group_id !== undefined && r.group_id !== null ? String(r.group_id) : "";
      form.forward_user_id = r.forward_user_id !== undefined && r.forward_user_id !== null ? String(r.forward_user_id) : "";
      form.forward_nickname = String(r.forward_nickname || "");
      form.target_chat = String(r.target_chat || r.chat_id || "");
      form.bot_token_input = "";
      originalName.value = String(r.name || "");
      originalGroupId.value = form.group_id;
    } else if (mode === "create") {
      const existingNames =
        sec === "qq_official_bots"
          ? existingQqBots.value.map((b) => String(b.name || ""))
          : sec === "tg_bots"
            ? existingTgBots.value.map((b) => String(b.name || ""))
            : [];
      const autoName =
        sec === "qq_official_bots"
          ? generateChannelBotName("qq", existingNames)
          : sec === "tg_bots"
            ? generateChannelBotName("tg", existingNames)
            : "";
      Object.assign(form, {
        name: autoName,
        remark: "",
        app_id: "",
        app_secret_input: "",
        cred_mode: "manual",
        reuse_bot_name: "",
        target_openid: "",
        group_openid: "",
        group_id: "",
        forward_user_id: "",
        forward_nickname: "",
        target_chat: "",
        bot_token_input: "",
      });
      originalName.value = "";
      originalGroupId.value = "";
    }
  },
  { immediate: true },
);

watch(open, (isOpen) => {
  if (!isOpen) {
    void stopActiveCaptureIfOwned();
  }
});

onBeforeUnmount(() => {
  void stopActiveCaptureIfOwned();
});

async function pollOpenidStatus() {
  try {
    const res = await apiRequest<OpenIdStatusResponse>("/api/qq_openid/status");
    const st = res.state ?? "idle";
    openidState.value = st;
    openidSecondsLeft.value = Number(res.seconds_left ?? 0);
    openidViaExisting.value = Boolean(res.via_existing_listener);
    if (res.mode === "user" || res.mode === "group") {
      openidMode.value = res.mode;
    }

    if (st === "captured" && res.openid) {
      clearPollTimer();
      openidInitiatedByDialog.value = false;
      openidCaptured.value = res.openid;
      openidSender.value = res.sender || "";
      openidError.value = "";
      if (openidMode.value === "group") {
        form.group_openid = res.openid;
      } else {
        form.target_openid = res.openid;
      }
      openidNotice.value = `已自动填入${openidMode.value === "group" ? "群聊" : "单聊"} OpenID`;
    } else if (st === "error") {
      clearPollTimer();
      openidInitiatedByDialog.value = false;
      openidError.value = res.error || "捕获失败，请检查凭证与开放平台配置";
    } else if (st === "stopped" || st === "idle") {
      clearPollTimer();
      openidInitiatedByDialog.value = false;
    }
  } catch (err) {
    openidError.value = err instanceof Error ? err.message : "无法获取捕获状态";
  }
}

function startPolling() {
  clearPollTimer();
  pollTimer = setInterval(() => {
    void pollOpenidStatus();
  }, POLL_INTERVAL_MS);
}

async function startOpenidCapture(mode: "user" | "group") {
  dialogError.value = "";
  openidError.value = "";
  openidNotice.value = "";
  openidCaptured.value = "";
  openidSender.value = "";

  const appId = form.app_id.trim();
  if (!appId) {
    openidState.value = "error";
    openidMode.value = mode;
    openidError.value = "请先填写 AppID 或选择要复用的已有 Bot";
    return;
  }

  const typedSecret = form.cred_mode === "manual" ? form.app_secret_input.trim() : "";
  const sourceBotName =
    form.cred_mode === "reuse"
      ? selectedReuseBot.value?.name || ""
      : isEdit.value && originalQqSecretConfigured.value
        ? originalName.value.trim()
        : "";

  if (!typedSecret && !sourceBotName) {
    openidState.value = "error";
    openidMode.value = mode;
    openidError.value = "请先填写 Client Secret，或选择复用已配置密钥的 Bot";
    return;
  }

  openidBusy.value = true;
  openidMode.value = mode;
  try {
    const startRes = await apiRequest<{ ok: boolean; message?: string }>("/api/qq_openid/start", {
      method: "POST",
      body: {
        app_id: appId,
        client_secret: typedSecret || undefined,
        bot_name: form.name.trim() || undefined,
        source_bot_name: sourceBotName || undefined,
        mode,
      },
    });
    openidInitiatedByDialog.value = true;
    openidState.value = "connecting";
    openidNotice.value = startRes.message || "";
    await pollOpenidStatus();
    if (isCapturing.value) {
      startPolling();
    }
  } catch (err) {
    openidInitiatedByDialog.value = false;
    openidState.value = "error";
    openidError.value = err instanceof Error ? err.message : String(err);
  } finally {
    openidBusy.value = false;
  }
}

async function stopOpenidCapture() {
  openidBusy.value = true;
  clearPollTimer();
  try {
    await apiRequest("/api/qq_openid/stop", { method: "POST", body: {} });
    openidState.value = "stopped";
    openidNotice.value = "已停止捕获";
  } catch (err) {
    openidError.value = err instanceof Error ? err.message : String(err);
  } finally {
    openidInitiatedByDialog.value = false;
    openidBusy.value = false;
  }
}

async function handleClose() {
  if (submitting.value) return;
  await stopActiveCaptureIfOwned();
  store.closeChannelDialog();
}

const defaultSubscriptions = {
  push_message: true,
  push_blog: false,
  push_x: false,
  push_instagram: false,
  push_tiktok: false,
  push_tiktok_live: false,
  push_showroom: false,
  push_live: false,
  push_alert: false,
  member_filter: [] as string[],
  blog_filter: [] as string[],
  social_filter: [] as string[],
};

async function handleSave() {
  dialogError.value = "";
  const payload: Record<string, unknown> = isEdit.value ? {} : { ...defaultSubscriptions };
  const secretUpdates: Record<string, string> = {};
  const secretRenames: Array<{ from: string; to: string }> = [];
  const secretCopies: Array<{ from: string; to: string }> = [];

  if (section.value === "qq_official_bots") {
    const botName = form.name.trim();
    if (!botName) {
      dialogError.value = "请填写 Bot 内部标识（name）";
      return;
    }
    if (qqNameFormatError.value) {
      dialogError.value = qqNameFormatError.value;
      return;
    }
    const duplicated = existingQqBots.value.some((b) => {
      const bName = String(b.name || "").trim();
      if (isEdit.value && bName === originalName.value) return false;
      return bName === botName;
    });
    if (duplicated) {
      dialogError.value = `已存在同名 QQ 官方 Bot：${botName}`;
      return;
    }

    const appId = form.app_id.trim();
    const newEnvKey = currentQqEnvKey.value;
    const oldEnvKey = originalQqEnvKey.value;

    if (form.cred_mode === "reuse") {
      const src = selectedReuseBot.value;
      if (!src) {
        dialogError.value = "请选择要复用凭证的已有 Bot";
        return;
      }
      if (!newEnvKey) {
        dialogError.value = "复用凭证时，内部标识须以小写字母开头，仅含小写字母、数字和下划线";
        return;
      }
      if (src.secretEnv !== newEnvKey) {
        secretCopies.push({ from: src.secretEnv, to: newEnvKey });
      }
    } else {
      const secretVal = form.app_secret_input.trim();
      if (secretVal) {
        if (!newEnvKey) {
          dialogError.value = "写入密钥时，内部标识须以小写字母开头，仅含小写字母、数字和下划线";
          return;
        }
        secretUpdates[newEnvKey] = secretVal;
      } else if (
        isEdit.value &&
        botName !== originalName.value &&
        originalQqSecretConfigured.value &&
        oldEnvKey &&
        newEnvKey &&
        oldEnvKey !== newEnvKey
      ) {
        secretRenames.push({ from: oldEnvKey, to: newEnvKey });
      }
    }

    payload.name = botName;
    payload.remark = form.remark.trim();
    payload.app_id = appId;
    payload.target_openid = form.target_openid.trim();
    payload.group_openid = form.group_openid.trim();
  } else if (section.value === "napcat_routes") {
    const gidStr = form.group_id.trim();
    if (!gidStr) {
      dialogError.value = "NapCat 路由必须填写群号（group_id）";
      return;
    }
    if (!/^\d+$/.test(gidStr)) {
      dialogError.value = "QQ 群号必须为纯数字";
      return;
    }
    const gidNum = Number(gidStr);
    if (!Number.isSafeInteger(gidNum) || gidNum <= 0) {
      dialogError.value = "QQ 群号无效，请输入正整数";
      return;
    }
    const duplicated = existingNapcatRoutes.value.some((r) => {
      const rGid = String(r.group_id ?? "").trim();
      if (isEdit.value && rGid === originalGroupId.value) return false;
      return rGid === String(gidNum);
    });
    if (duplicated) {
      dialogError.value = `群号 ${gidNum} 的 OneBot 路由已存在`;
      return;
    }

    payload.group_id = gidNum;
    payload.remark = form.remark.trim();
    payload.forward_user_id = form.forward_user_id.trim();
    payload.forward_nickname = form.forward_nickname.trim();
  } else if (section.value === "tg_bots") {
    const tgName = form.name.trim();
    if (!tgName) {
      dialogError.value = "请填写 Telegram Bot 内部标识（name）";
      return;
    }
    const newEnvKey = tgTokenEnvKey(tgName);
    if (!newEnvKey) {
      dialogError.value = "内部标识无法生成有效的 .env Token 变量名，请使用字母或数字";
      return;
    }
    const duplicatedName = existingTgBots.value.some((b) => {
      const bName = String(b.name || "").trim();
      if (isEdit.value && bName === originalName.value) return false;
      return bName === tgName;
    });
    if (duplicatedName) {
      dialogError.value = `已存在同名 Telegram Bot：${tgName}`;
      return;
    }
    const collidedEnv = existingTgBots.value.find((b) => {
      const bName = String(b.name || "").trim();
      if (isEdit.value && bName === originalName.value) return false;
      return tgTokenEnvKey(bName) === newEnvKey;
    });
    if (collidedEnv) {
      dialogError.value = `标识 ${tgName} 与 ${String(collidedEnv.name)} 映射到同一 Token 变量 ${newEnvKey}`;
      return;
    }

    const tokenVal = form.bot_token_input.trim();
    if (tokenVal) {
      secretUpdates[newEnvKey] = tokenVal;
    } else if (
      isEdit.value &&
      tgName !== originalName.value &&
      originalTgTokenConfigured.value &&
      originalTgEnvKey.value &&
      originalTgEnvKey.value !== newEnvKey
    ) {
      secretRenames.push({ from: originalTgEnvKey.value, to: newEnvKey });
    }

    payload.name = tgName;
    payload.remark = form.remark.trim();
    payload.target_chat = form.target_chat.trim();
  }

  submitting.value = true;
  try {
    const res = await store.commitChannelChange(section.value, store.channelDialogTargetId, payload, {
      secretUpdates,
      secretRenames,
      secretCopies,
    });
    if (!res.ok) {
      dialogError.value = res.error || "保存失败，请检查配置后重试";
      return;
    }
    await stopActiveCaptureIfOwned();
    store.closeChannelDialog();
  } finally {
    submitting.value = false;
  }
}

const titleText = computed(() => {
  const modeLabel = isEdit.value ? "编辑" : "新增";
  if (section.value === "qq_official_bots") return `${modeLabel} QQ 官方 Bot`;
  if (section.value === "napcat_routes") return `${modeLabel} NapCat OneBot 路由`;
  return `${modeLabel} Telegram Bot`;
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-[60] bg-black/55 backdrop-blur-[2px] flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      :aria-label="titleText"
      @click.self="handleClose"
    >
      <div
        class="sk-admin-modal w-full max-w-xl max-h-[90vh] overflow-y-auto border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] p-5 space-y-4 shadow-2xl text-xs"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between border-b border-[var(--skin-border)] pb-3">
          <h3 class="text-base font-semibold">{{ titleText }}</h3>
          <button
            type="button"
            class="p-1 text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
            aria-label="关闭弹窗"
            @click="handleClose"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <div class="space-y-4">
          <!-- QQ Official 3-Step Guided Form -->
          <template v-if="section === 'qq_official_bots'">
            <!-- Step 1: Basic Info -->
            <section
              class="p-3.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2.5"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="font-semibold text-[var(--skin-text)]">1. 基础信息</div>
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label class="block text-[var(--skin-muted)] mb-1">显示名称（remark）</label>
                  <input
                    v-model="form.remark"
                    type="text"
                    placeholder="例如：个人推送 / 火儿哥群"
                    class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                </div>
                <div>
                  <label class="block text-[var(--skin-muted)] mb-1">内部标识（name，必填）</label>
                  <input
                    v-model="form.name"
                    type="text"
                    placeholder="例如：personal_bot"
                    class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    :class="qqNameFormatError ? 'border-rose-500/60' : ''"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                </div>
              </div>
              <div v-if="qqNameFormatError" class="text-[11px] text-rose-700 dark:text-rose-400 flex items-center gap-1">
                <AlertCircle class="w-3.5 h-3.5 shrink-0" />
                <span>{{ qqNameFormatError }}</span>
              </div>
              <div class="text-[11px] text-[var(--skin-muted)] flex flex-wrap items-center gap-1.5">
                <span>对应 .env 密钥变量：</span>
                <code v-if="currentQqEnvKey" class="px-1.5 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono text-[10px]">
                  {{ currentQqEnvKey }}
                </code>
                <span v-else>（须以小写字母开头，仅含小写字母、数字和下划线）</span>
              </div>
              <div v-if="qqRenameMigrationHint" class="text-[11px] text-amber-600 dark:text-amber-400">
                {{ qqRenameMigrationHint }}
              </div>
            </section>

            <!-- Step 2: App Credentials -->
            <section
              class="p-3.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2.5"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="font-semibold text-[var(--skin-text)] flex items-center gap-1.5">
                  <KeyRound class="w-3.5 h-3.5" />
                  <span>2. 应用凭证</span>
                </span>
                <span
                  v-if="isEdit && form.cred_mode === 'manual'"
                  class="inline-flex items-center gap-1 px-2 py-0.5 text-[10px] rounded-full border"
                  :class="originalQqSecretConfigured
                    ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                    : 'border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300'"
                >
                  <CheckCircle2 v-if="originalQqSecretConfigured" class="w-3 h-3" />
                  <AlertCircle v-else class="w-3 h-3" />
                  <span>{{ originalQqSecretConfigured ? ".env 密钥已配置" : ".env 密钥未配置" }}</span>
                </span>
              </div>

              <div v-if="reusableQqBots.length" class="flex gap-1.5">
                <button
                  type="button"
                  class="px-2.5 py-1 border text-[11px] transition"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="form.cred_mode === 'manual' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
                  @click="form.cred_mode = 'manual'"
                >
                  手动填写凭证
                </button>
                <button
                  type="button"
                  class="px-2.5 py-1 border text-[11px] transition"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="form.cred_mode === 'reuse' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
                  @click="form.cred_mode = 'reuse'"
                >
                  复用已有 Bot 凭证
                </button>
              </div>

              <div v-if="form.cred_mode === 'reuse'" class="space-y-2">
                <div>
                  <label class="block text-[var(--skin-muted)] mb-1">选择已配置密钥的 Bot</label>
                  <select
                    v-model="form.reuse_bot_name"
                    class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  >
                    <option v-for="b in reusableQqBots" :key="b.name" :value="b.name">
                      {{ b.remark ? `${b.remark} (${b.name})` : b.name }} · AppID {{ b.appId }}
                    </option>
                  </select>
                </div>
                <div class="text-[11px] text-[var(--skin-muted)]">
                  已自动带入 AppID：<code class="font-mono">{{ form.app_id || "-" }}</code>。保存时将在服务端安全复制该 Bot 的密钥到当前变量，无需重填。
                </div>
              </div>

              <div v-else class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label class="block text-[var(--skin-muted)] mb-1">AppID</label>
                  <input
                    v-model="form.app_id"
                    type="text"
                    placeholder="QQ Bot AppID"
                    class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                </div>
                <div>
                  <label class="block text-[var(--skin-muted)] mb-1">Client Secret（留空不改）</label>
                  <input
                    v-model="form.app_secret_input"
                    type="password"
                    autocomplete="new-password"
                    placeholder="仅上行写入 .env，不回显"
                    class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                </div>
              </div>
            </section>

            <!-- Step 3: Target OpenID & Live Capture -->
            <section
              class="p-3.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-3"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="font-semibold text-[var(--skin-text)] flex items-center gap-1.5">
                  <Radio class="w-3.5 h-3.5" />
                  <span>3. 推送目标 OpenID（支持自动捕获）</span>
                </span>
                <span class="text-[10px] text-[var(--skin-muted)]">私聊与群聊至少填写一项</span>
              </div>

              <div class="space-y-2.5">
                <div>
                  <label class="block text-[var(--skin-muted)] mb-1">单聊用户 OpenID（target_openid）</label>
                  <div class="flex flex-wrap sm:flex-nowrap gap-1.5">
                    <input
                      v-model="form.target_openid"
                      type="text"
                      placeholder="用户 OpenID（可留空）"
                      class="flex-1 min-w-[160px] px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                      style="border-radius: var(--skin-radius-sm);"
                    />
                    <button
                      v-if="form.target_openid"
                      type="button"
                      class="px-2 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)] hover:text-rose-700 dark:text-rose-400 shrink-0"
                      style="border-radius: var(--skin-radius-sm);"
                      @click="form.target_openid = ''"
                    >
                      清空
                    </button>
                    <button
                      type="button"
                      class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] shrink-0 disabled:opacity-50"
                      style="border-radius: var(--skin-radius-sm);"
                      :disabled="openidBusy || isCapturing"
                      @click="startOpenidCapture('user')"
                    >
                      捕获私聊 OpenID
                    </button>
                  </div>
                </div>

                <div>
                  <label class="block text-[var(--skin-muted)] mb-1">群聊 OpenID（group_openid）</label>
                  <div class="flex flex-wrap sm:flex-nowrap gap-1.5">
                    <input
                      v-model="form.group_openid"
                      type="text"
                      placeholder="目标群 OpenID（可留空）"
                      class="flex-1 min-w-[160px] px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                      style="border-radius: var(--skin-radius-sm);"
                    />
                    <button
                      v-if="form.group_openid"
                      type="button"
                      class="px-2 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)] hover:text-rose-700 dark:text-rose-400 shrink-0"
                      style="border-radius: var(--skin-radius-sm);"
                      @click="form.group_openid = ''"
                    >
                      清空
                    </button>
                    <button
                      type="button"
                      class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] shrink-0 disabled:opacity-50"
                      style="border-radius: var(--skin-radius-sm);"
                      :disabled="openidBusy || isCapturing"
                      @click="startOpenidCapture('group')"
                    >
                      捕获群聊 OpenID
                    </button>
                  </div>
                </div>
              </div>

              <!-- Live Capture Status Panel -->
              <div
                v-if="openidState !== 'idle' || openidError || openidNotice"
                class="p-3 border bg-[var(--skin-surface)] space-y-1.5"
                :class="openidState === 'captured'
                  ? 'border-emerald-500/40'
                  : openidState === 'error'
                    ? 'border-rose-500/40'
                    : 'border-[var(--skin-border)]'"
                style="border-radius: var(--skin-radius-sm);"
              >
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <div class="flex items-center gap-1.5 font-medium">
                    <Loader2 v-if="isCapturing" class="w-3.5 h-3.5 animate-spin text-[var(--skin-accent)]" />
                    <CheckCircle2 v-else-if="openidState === 'captured'" class="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                    <AlertCircle v-else-if="openidState === 'error'" class="w-3.5 h-3.5 text-rose-700 dark:text-rose-400" />
                    <Radio v-else class="w-3.5 h-3.5 text-[var(--skin-muted)]" />
                    <span>
                      {{
                        openidState === "connecting"
                          ? "正在连接 QQ 网关…"
                          : openidState === "waiting"
                            ? `等待${openidMode === "group" ? "群聊 @ " : "私聊"}消息（剩余 ${openidSecondsLeft}s）`
                            : openidState === "captured"
                              ? "捕获成功"
                              : openidState === "error"
                                ? "捕获失败"
                                : "已停止捕获"
                      }}
                    </span>
                  </div>
                  <button
                    v-if="isCapturing"
                    type="button"
                    class="inline-flex items-center gap-1 px-2 py-0.5 border border-rose-500/35 text-rose-700 dark:text-rose-400 text-[11px] hover:bg-rose-500/10"
                    style="border-radius: var(--skin-radius-sm);"
                    :disabled="openidBusy"
                    @click="stopOpenidCapture"
                  >
                    <Square class="w-3 h-3" />
                    <span>停止捕获</span>
                  </button>
                </div>

                <div v-if="isCapturing" class="text-[11px] text-[var(--skin-muted)] space-y-1">
                  <div>
                    {{
                      openidMode === "group"
                        ? "请将机器人拉入目标群，并在群里 @机器人 发送任意一条消息。"
                        : "请在 QQ 中直接向该机器人发送任意一条私聊消息。"
                    }}
                  </div>
                  <div v-if="openidViaExisting" class="text-emerald-600 dark:text-emerald-400">
                    已复用在线指令监听连接（不会中断现有指令收发）。
                  </div>
                </div>

                <div v-else-if="openidState === 'captured' && openidCaptured" class="text-[11px] text-emerald-700 dark:text-emerald-300 space-y-0.5">
                  <div>{{ openidNotice }}<span v-if="openidSender">（来自 {{ openidSender }}）</span></div>
                  <div class="font-mono break-all">{{ openidCaptured }}</div>
                </div>

                <div v-else-if="openidState === 'error' && openidError" class="text-[11px] text-rose-700 dark:text-rose-400 space-y-0.5">
                  <div>{{ openidError }}</div>
                  <div class="text-[var(--skin-muted)]">请检查 AppID、Client Secret 以及 QQ 开放平台 IP 白名单设置。</div>
                </div>

                <div v-else-if="openidNotice" class="text-[11px] text-[var(--skin-muted)]">
                  {{ openidNotice }}
                </div>
              </div>
            </section>
          </template>

          <!-- NapCat OneBot Fields -->
          <template v-else-if="section === 'napcat_routes'">
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">QQ 群号（group_id，必填）</label>
                <input
                  v-model="form.group_id"
                  type="text"
                  inputmode="numeric"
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

          <!-- Telegram Bot Fields -->
          <template v-else>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[var(--skin-muted)] mb-1">显示备注（remark）</label>
                <input
                  v-model="form.remark"
                  type="text"
                  placeholder="例如：TG 主频道"
                  class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>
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
            </div>
            <div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)]">
              <div class="flex flex-wrap items-center gap-1.5">
                <span>对应 .env Token 变量：</span>
                <code v-if="currentTgEnvKey" class="px-1.5 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[10px]">
                  {{ currentTgEnvKey }}
                </code>
                <span v-else>（请输入字母或数字）</span>
              </div>
              <span
                v-if="isEdit"
                class="inline-flex items-center gap-1 px-2 py-0.5 text-[10px] rounded-full border"
                :class="originalTgTokenConfigured
                  ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                  : 'border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300'"
              >
                <CheckCircle2 v-if="originalTgTokenConfigured" class="w-3 h-3" />
                <AlertCircle v-else class="w-3 h-3" />
                <span>{{ originalTgTokenConfigured ? "Token 已配置" : "Token 未配置" }}</span>
              </span>
            </div>
            <div v-if="tgRenameMigrationHint" class="text-[11px] text-amber-600 dark:text-amber-400">
              {{ tgRenameMigrationHint }}
            </div>
            <div>
              <label class="block text-[var(--skin-muted)] mb-1">目标 Chat ID（target_chat）</label>
              <input
                v-model="form.target_chat"
                type="text"
                placeholder="-100xxxxxxxxxx 或 @channel"
                class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
            <div>
              <label class="block text-[var(--skin-muted)] mb-1">Bot Token（留空不改，填写后原子写入 .env）</label>
              <input
                v-model="form.bot_token_input"
                type="password"
                autocomplete="new-password"
                placeholder="123456:ABC-DEF..."
                class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
              />
            </div>
          </template>
        </div>

        <div
          v-if="dialogError"
          class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-400 text-[11px] flex items-start gap-1.5"
          style="border-radius: var(--skin-radius-sm);"
        >
          <AlertCircle class="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <span class="break-words">{{ dialogError }}</span>
        </div>

        <div class="flex items-center justify-end gap-2 pt-3 border-t border-[var(--skin-border)]">
          <button
            type="button"
            class="px-3 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)] disabled:opacity-50"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="submitting"
            @click="handleClose"
          >
            取消
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1.5 px-4 py-1.5 text-white font-medium disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="submitting"
            @click="handleSave"
          >
            <Loader2 v-if="submitting" class="w-3.5 h-3.5 animate-spin" />
            <span>{{ submitting ? "保存中…" : "保存并生效" }}</span>
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
