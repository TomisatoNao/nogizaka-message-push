<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import { Plus, Pencil, Trash2, SlidersHorizontal, Radio, Bot, Send, Link2, Bell, Monitor, RefreshCw } from "lucide-vue-next";
import { apiBlobRequest, apiRequest } from "@/core/api/client";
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

// OneBot VNC Login Snapshot (only rendered when channels.napcat is enabled; collapsed by default)
interface OneBotVncStatusPayload {
  ok?: boolean;
  enabled?: boolean;
  configured?: boolean;
  password_set?: boolean;
  host?: string;
  port?: number;
  last_captured_at?: number | null;
  last_error?: string | null;
}

const isOneBotEnabled = computed(() => {
  const ch = (store.config?.channels as Record<string, unknown>) ?? {};
  return ch.napcat !== false;
});

function getVncObj(): Record<string, unknown> {
  const raw = store.config?.onebot_vnc;
  return raw && typeof raw === "object" && !Array.isArray(raw)
    ? (raw as Record<string, unknown>)
    : {};
}

function getVncBool(key: string, fallback: boolean): boolean {
  const val = getVncObj()[key];
  return typeof val === "boolean" ? val : fallback;
}

function getVncStr(key: string, fallback = ""): string {
  const val = getVncObj()[key];
  return val === undefined || val === null ? fallback : String(val);
}

function getVncNum(key: string, fallback: number): number {
  const val = getVncObj()[key];
  const parsed = typeof val === "number" ? val : Number(val ?? fallback);
  return Number.isNaN(parsed) ? fallback : parsed;
}

function setVncField(key: string, val: unknown) {
  if (!store.config) return;
  if (!store.config.onebot_vnc || typeof store.config.onebot_vnc !== "object" || Array.isArray(store.config.onebot_vnc)) {
    store.config.onebot_vnc = {
      enabled: false,
      host: "snowluma-production",
      port: 5900,
      timeout_seconds: 10,
      alert_send_snapshot: true,
      command_cooldown_seconds: 10,
      unreachable_alert_threshold: 3,
    };
  }
  (store.config.onebot_vnc as Record<string, unknown>)[key] = val;
}

const vncExpanded = ref(false);
const vncStatusLoading = ref(false);
const vncStatus = ref<OneBotVncStatusPayload | null>(null);
const vncSnapshotLoading = ref(false);
const vncSnapshotUrl = ref("");
const vncSnapshotAt = ref("");
const vncSnapshotError = ref("");

function revokeVncSnapshotUrl() {
  if (vncSnapshotUrl.value && typeof URL.revokeObjectURL === "function") {
    URL.revokeObjectURL(vncSnapshotUrl.value);
  }
  vncSnapshotUrl.value = "";
}

async function loadVncStatus() {
  vncStatusLoading.value = true;
  try {
    vncStatus.value = await apiRequest<OneBotVncStatusPayload>("/api/onebot/vnc/status");
  } catch {
    vncStatus.value = null;
  } finally {
    vncStatusLoading.value = false;
  }
}

function onVncToggle(event: Event) {
  const details = event.target as HTMLDetailsElement | null;
  const opened = Boolean(details?.open);
  vncExpanded.value = opened;
  if (opened && !vncStatus.value && !vncStatusLoading.value) {
    void loadVncStatus();
  }
}

async function fetchVncSnapshot() {
  vncSnapshotLoading.value = true;
  vncSnapshotError.value = "";
  try {
    const blob = await apiBlobRequest("/api/onebot/vnc/snapshot", { method: "POST" });
    revokeVncSnapshotUrl();
    if (typeof URL.createObjectURL === "function") {
      vncSnapshotUrl.value = URL.createObjectURL(blob);
    }
    vncSnapshotAt.value = new Date().toLocaleTimeString();
    void loadVncStatus();
  } catch (err) {
    vncSnapshotError.value = err instanceof Error ? err.message : String(err);
  } finally {
    vncSnapshotLoading.value = false;
  }
}

onBeforeUnmount(() => {
  revokeVncSnapshotUrl();
});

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

interface ParsedMediaItem {
  type?: string;
  url?: string;
  preview_url?: string;
  local_path?: string;
}

interface ParsedPostPayload {
  ok?: boolean;
  platform?: string;
  author?: string;
  title?: string;
  text?: string;
  translation?: string | null;
  media_count?: number;
  media?: ParsedMediaItem[];
  timestamp?: string;
  post_id?: string;
  extra?: Record<string, unknown>;
}

interface DeliverySummary {
  outcome?: string;
  matched_routes?: number;
  attempted_routes?: number;
  success_routes?: number;
  failed_routes?: number;
  skipped_routes?: number;
}

interface PushTargetOption {
  id: string;
  name: string;
}

const socialUrl = ref("");
const parsedPost = ref<ParsedPostPayload | null>(null);
const parseError = ref("");
const socialTranslate = ref(true);
const socialArchive = ref(true);
const selectedChannelIds = ref<string[]>([]);
const failedMediaIndices = ref<number[]>([]);
const socialPushMsg = ref("");
const socialPushIsError = ref(false);

const PLATFORM_LABELS: Record<string, string> = {
  x: "X / Twitter",
  instagram: "Instagram",
  tiktok: "TikTok",
};

function safeHttpUrl(raw: unknown): string {
  const s = String(raw ?? "").trim();
  return /^https?:\/\//i.test(s) ? s : "";
}

const parsedMediaItems = computed<ParsedMediaItem[]>(() => {
  const media = parsedPost.value?.media;
  return Array.isArray(media) ? media : [];
});

const parsedPlatformLabel = computed(() => {
  const plat = String(parsedPost.value?.platform || "").toLowerCase();
  return PLATFORM_LABELS[plat] || (plat ? plat.toUpperCase() : "社媒");
});

const parsedSourceLink = computed(() => {
  const extraUrl = parsedPost.value?.extra?.url;
  return safeHttpUrl(extraUrl) || safeHttpUrl(socialUrl.value);
});

const pushTargets = computed<PushTargetOption[]>(() => {
  const cfg = store.config;
  if (!cfg) return [];
  const ch = (cfg.channels as Record<string, unknown>) ?? {};
  const enableQq =
    "qq_official" in ch
      ? Boolean(ch.qq_official)
      : "official" in ch
        ? Boolean(ch.official)
        : cfg.enable_qq_official_bot !== undefined
          ? Boolean(cfg.enable_qq_official_bot)
          : true;
  const enableNap =
    "napcat" in ch
      ? Boolean(ch.napcat)
      : "qq" in ch
        ? Boolean(ch.qq)
        : Boolean(cfg.enable_napcat_qq);
  const enableTg =
    "tg" in ch
      ? Boolean(ch.tg)
      : "telegram" in ch
        ? Boolean(ch.telegram)
        : Boolean(cfg.enable_tg_bot);

  const out: PushTargetOption[] = [];
  const seen = new Set<string>();
  const addTarget = (id: string, name: string) => {
    if (!id || seen.has(id)) return;
    seen.add(id);
    out.push({ id, name });
  };

  if (enableQq) {
    const bots = Array.isArray(cfg.qq_official_bots)
      ? (cfg.qq_official_bots as Record<string, unknown>[])
      : [];
    bots.forEach((b, idx) => {
      const bname = String(b.name || `official_${idx}`).trim();
      const remark = String(b.remark || "").trim();
      const displayBase = remark ? `${remark} (${bname})` : bname;
      const tOpenid = String(b.target_openid || "").trim();
      const gOpenid = String(b.group_openid || "").trim();
      if (tOpenid) {
        addTarget(`official:${bname}:private`, `${displayBase} · 私聊`);
      }
      if (gOpenid) {
        addTarget(`official:${bname}:group`, `${displayBase} · 群聊`);
      }
    });
  }

  if (enableNap) {
    const routes = Array.isArray(cfg.napcat_routes)
      ? (cfg.napcat_routes as Record<string, unknown>[])
      : [];
    routes.forEach((r) => {
      const gid = String(r.group_id ?? "").trim();
      if (!gid) return;
      const remark = String(r.remark || "").trim();
      const display = remark ? `${remark} (${gid})` : `OneBot 群 ${gid}`;
      addTarget(`napcat:${gid}`, display);
    });
  }

  if (enableTg) {
    const tgBots = Array.isArray(cfg.tg_bots)
      ? (cfg.tg_bots as Record<string, unknown>[])
      : [];
    tgBots.forEach((b, idx) => {
      const bname = String(b.name || "").trim();
      const tchat = String(b.target_chat ?? "").trim();
      const remark = String(b.remark || "").trim();
      const fallbackName = bname || tchat || `tg_${idx}`;
      const display = remark
        ? `${remark} (${bname || tchat || fallbackName})`
        : tchat && bname && tchat !== bname
          ? `${bname} (${tchat})`
          : fallbackName;
      const targetVal =
        tchat && (tchat.startsWith("-") || tchat.startsWith("@") || /^\d+$/.test(tchat))
          ? tchat
          : fallbackName;
      addTarget(`tg:${targetVal}`, `TG · ${display}`);
    });
  }

  return out;
});

const validSelectedChannelIds = computed(() => {
  const validSet = new Set(pushTargets.value.map((t) => t.id));
  return selectedChannelIds.value.filter((id) => validSet.has(id));
});

function markMediaFailed(index: number) {
  if (!failedMediaIndices.value.includes(index)) {
    failedMediaIndices.value = [...failedMediaIndices.value, index];
  }
}

async function parseSocialLink() {
  const url = socialUrl.value.trim();
  if (!url) return;
  pushBusy.value = true;
  parseError.value = "";
  parsedPost.value = null;
  failedMediaIndices.value = [];
  socialPushMsg.value = "";
  socialPushIsError.value = false;
  try {
    const res = await apiRequest<ParsedPostPayload>("/api/social/parse_post", {
      method: "POST",
      body: { url },
    });
    parsedPost.value = res;
  } catch (err) {
    parseError.value = err instanceof Error ? err.message : String(err);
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

function toggleAllTargetChannels() {
  if (validSelectedChannelIds.value.length > 0) {
    selectedChannelIds.value = [];
  } else {
    selectedChannelIds.value = pushTargets.value.map((t) => t.id);
  }
}

async function manualPushSocial() {
  const url = socialUrl.value.trim();
  if (!parsedPost.value || !url) return;
  pushBusy.value = true;
  socialPushMsg.value = "";
  socialPushIsError.value = false;
  const targets = validSelectedChannelIds.value;
  try {
    const payload: Record<string, unknown> = {
      url,
      translate: socialTranslate.value,
      archive: socialArchive.value,
    };
    if (targets.length > 0) {
      payload.channels = targets;
    }
    const res = await apiRequest<
      ParsedPostPayload & { ok: boolean; message?: string; delivery?: DeliverySummary }
    >("/api/social/manual_push", {
      method: "POST",
      body: payload,
    });
    if (parsedPost.value) {
      parsedPost.value = {
        ...parsedPost.value,
        translation: res.translation ?? parsedPost.value.translation,
        media: Array.isArray(res.media) && res.media.length ? res.media : parsedPost.value.media,
        media_count: res.media_count ?? parsedPost.value.media_count,
      };
      failedMediaIndices.value = [];
    }
    const d = res.delivery;
    if (d) {
      const success = Number(d.success_routes ?? 0);
      const matched = Number(d.matched_routes ?? success);
      const skipped = Number(d.skipped_routes ?? 0);
      const skipPart = skipped > 0 ? `（跳过 ${skipped} 个重复路由）` : "";
      socialPushMsg.value = `已推送 ${success}/${matched} 个通道${skipPart}`;
    } else {
      socialPushMsg.value = res.message || "社媒内容已手动推送";
    }
    store.showToast(socialPushMsg.value);
  } catch (err) {
    socialPushIsError.value = true;
    socialPushMsg.value = err instanceof Error ? err.message : String(err);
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
            <div class="text-[11px] text-[var(--skin-muted)] mt-0.5 break-words sm:truncate">
              订阅：{{ ch.subscriptions.join(" · ") || "无" }}
              <span v-if="ch.members.length"> | 白名单：{{ ch.members.length }} 人</span>
              <span v-if="ch.blogGroups.length"> | 博客团：{{ ch.blogGroups.join("/") }}</span>
            </div>
          </div>
          <div class="w-full sm:w-auto flex flex-wrap items-center gap-1.5 shrink-0">
            <button
              type="button"
              class="inline-flex items-center justify-center gap-1 min-h-[36px] sm:min-h-0 px-2.5 sm:px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.openSubFilter(ch.id)"
            >
              <SlidersHorizontal class="w-3 h-3" />
              <span>订阅规则</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center justify-center gap-1 min-h-[36px] sm:min-h-0 px-2.5 sm:px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.openEditChannel(ch.id)"
            >
              <Pencil class="w-3 h-3" />
              <span>编辑</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center justify-center gap-1 min-w-[36px] min-h-[36px] sm:min-w-0 sm:min-h-0 px-2 py-1 border border-rose-500/30 text-rose-500 bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              aria-label="删除通道"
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

        <details
          v-if="isOneBotEnabled"
          class="border border-[var(--skin-border)] bg-[var(--skin-surface-2)] p-3"
          style="border-radius: var(--skin-radius-sm);"
          @toggle="onVncToggle"
        >
          <summary class="cursor-pointer select-none flex flex-wrap items-center justify-between gap-2 font-medium">
            <span class="inline-flex items-center gap-1.5">
              <Monitor class="w-3.5 h-3.5" />
              OneBot VNC 登录画面抓取（SnowLuma 适用）
            </span>
            <span
              class="px-2 py-0.5 font-mono text-[10px] rounded border border-[var(--skin-border)]"
              :class="getVncBool('enabled', false) ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400' : 'text-[var(--skin-muted)]'"
            >
              {{ getVncBool('enabled', false) ? "已启用" : "未启用" }}
            </span>
          </summary>

          <div class="mt-3 pt-3 border-t border-[var(--skin-border)] space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)]">
              <span>仅通过内网只读抓帧并私聊发送，密码请在 .env 中配置 <code>ONEBOT_VNC_PASSWORD</code>。</span>
              <span
                v-if="vncStatus"
                class="px-2 py-0.5 font-mono text-[10px] border border-[var(--skin-border)]"
                style="border-radius: var(--skin-radius-sm);"
                :class="vncStatus.password_set ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'"
              >
                {{ vncStatus.password_set ? ".env 密码已配置" : ".env 密码未配置" }}
              </span>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <label class="flex items-center justify-between gap-2 px-2.5 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer" style="border-radius: var(--skin-radius-sm);">
                <span>启用 VNC 画面抓取</span>
                <input
                  type="checkbox"
                  :checked="getVncBool('enabled', false)"
                  @change="setVncField('enabled', ($event.target as HTMLInputElement).checked)"
                />
              </label>
              <label class="flex items-center justify-between gap-2 px-2.5 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer" style="border-radius: var(--skin-radius-sm);">
                <span>掉线时私聊附带截图</span>
                <input
                  type="checkbox"
                  :checked="getVncBool('alert_send_snapshot', true)"
                  @change="setVncField('alert_send_snapshot', ($event.target as HTMLInputElement).checked)"
                />
              </label>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">VNC 主机 (<code>host</code>)</label>
                <input
                  type="text"
                  :value="getVncStr('host', 'snowluma-production')"
                  placeholder="snowluma-production"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @input="setVncField('host', ($event.target as HTMLInputElement).value)"
                />
              </div>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">VNC 端口 (<code>port</code>)</label>
                <input
                  type="number"
                  min="1"
                  max="65535"
                  :value="getVncNum('port', 5900)"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @input="setVncField('port', Number(($event.target as HTMLInputElement).value) || 5900)"
                />
              </div>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">/qr 私聊冷却（秒）</label>
                <input
                  type="number"
                  min="0"
                  max="300"
                  :value="getVncNum('command_cooldown_seconds', 10)"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @input="setVncField('command_cooldown_seconds', Math.max(0, Number(($event.target as HTMLInputElement).value) || 0))"
                />
              </div>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">连续不可达告警阈值（次）</label>
                <input
                  type="number"
                  min="1"
                  max="20"
                  :value="getVncNum('unreachable_alert_threshold', 3)"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @input="setVncField('unreachable_alert_threshold', Math.max(1, Number(($event.target as HTMLInputElement).value) || 3))"
                />
              </div>
            </div>

            <div class="flex flex-wrap items-center gap-2">
              <button
                type="button"
                class="inline-flex items-center gap-1.5 min-h-[44px] sm:min-h-0 px-3 py-1.5 text-white font-medium disabled:opacity-50"
                style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
                :disabled="vncSnapshotLoading"
                @click="fetchVncSnapshot"
              >
                <RefreshCw class="w-3.5 h-3.5" :class="vncSnapshotLoading ? 'animate-spin' : ''" />
                <span>{{ vncSnapshotLoading ? "抓取中…" : "抓取当前 OneBot 画面" }}</span>
              </button>
              <span v-if="vncSnapshotAt" class="text-[11px] text-[var(--skin-muted)] font-mono">
                最近抓取: {{ vncSnapshotAt }}
              </span>
            </div>

            <div v-if="vncSnapshotError" class="text-[11px] text-rose-500 font-mono">
              {{ vncSnapshotError }}
            </div>

            <div
              v-if="vncSnapshotUrl"
              class="border border-[var(--skin-border)] bg-[var(--skin-surface)] p-2 space-y-1.5"
              style="border-radius: var(--skin-radius-sm);"
            >
              <img
                :src="vncSnapshotUrl"
                alt="OneBot VNC 当前登录画面"
                class="max-w-full max-h-80 object-contain mx-auto"
              />
            </div>
          </div>
        </details>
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
        <div v-if="parseError" class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-500 text-[11px]" style="border-radius: var(--skin-radius-sm);">
          {{ parseError }}
        </div>
        <div v-if="parsedPost" class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2.5" style="border-radius: var(--skin-radius-sm);">
          <!-- Author, Platform, Time & Source Link -->
          <div class="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div class="flex flex-wrap items-center gap-1.5 min-w-0">
              <span class="px-1.5 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono">
                {{ parsedPlatformLabel }}
              </span>
              <span class="font-semibold truncate">{{ parsedPost.author || "社媒作者" }}</span>
              <span v-if="parsedPost.timestamp" class="text-[var(--skin-muted)] font-mono">{{ parsedPost.timestamp }}</span>
            </div>
            <a
              v-if="parsedSourceLink"
              :href="parsedSourceLink"
              target="_blank"
              rel="noopener noreferrer"
              class="text-[var(--skin-accent)] underline shrink-0"
            >
              原帖链接
            </a>
          </div>

          <!-- Post Text & Translation -->
          <div class="text-[var(--skin-text)] whitespace-pre-wrap break-words leading-relaxed">
            {{ parsedPost.text || parsedPost.title || "（无正文）" }}
          </div>
          <div
            v-if="parsedPost.translation"
            class="p-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[11px] whitespace-pre-wrap break-words"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="text-[10px] text-[var(--skin-muted)] mb-0.5">AI 翻译</div>
            <div>{{ parsedPost.translation }}</div>
          </div>

          <!-- Parsed Media Preview -->
          <div v-if="parsedMediaItems.length" class="space-y-1.5 pt-2 border-t border-[var(--skin-border)]">
            <div class="text-[11px] text-[var(--skin-muted)]">
              媒体预览（共 {{ parsedMediaItems.length }} 项）
            </div>
            <div class="grid grid-cols-2 sm:grid-cols-3 gap-2">
              <template v-for="(m, idx) in parsedMediaItems" :key="`${idx}-${m.url || m.type}`">
                <div
                  v-if="m.type === 'image'"
                  class="border border-[var(--skin-border)] bg-[var(--skin-surface)] overflow-hidden"
                  style="border-radius: var(--skin-radius-sm);"
                >
                  <template v-if="!failedMediaIndices.includes(idx) && (m.preview_url || safeHttpUrl(m.url))">
                    <a
                      v-if="safeHttpUrl(m.url)"
                      :href="safeHttpUrl(m.url)"
                      target="_blank"
                      rel="noopener noreferrer"
                      class="block"
                    >
                      <img
                        :src="m.preview_url || safeHttpUrl(m.url)"
                        referrerpolicy="no-referrer"
                        loading="lazy"
                        alt="解析图片预览"
                        class="w-full h-32 object-cover block"
                        @error="markMediaFailed(idx)"
                      />
                    </a>
                    <img
                      v-else
                      :src="m.preview_url"
                      referrerpolicy="no-referrer"
                      loading="lazy"
                      alt="解析图片预览"
                      class="w-full h-32 object-cover block"
                      @error="markMediaFailed(idx)"
                    />
                  </template>
                  <div v-else class="p-2 text-[11px] text-[var(--skin-muted)] space-y-1">
                    <div>图片预览加载失败</div>
                    <a
                      v-if="safeHttpUrl(m.url)"
                      :href="safeHttpUrl(m.url)"
                      target="_blank"
                      rel="noopener noreferrer"
                      class="text-[var(--skin-accent)] underline break-all"
                    >
                      打开原图链接
                    </a>
                  </div>
                </div>
                <div
                  v-else
                  class="p-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] flex items-center justify-between gap-2 text-[11px]"
                  style="border-radius: var(--skin-radius-sm);"
                >
                  <span>🎬 视频媒体</span>
                  <a
                    v-if="safeHttpUrl(m.url)"
                    :href="safeHttpUrl(m.url)"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="text-[var(--skin-accent)] underline shrink-0"
                  >
                    直链
                  </a>
                  <span v-else class="text-[var(--skin-muted)]">推送时自动下载</span>
                </div>
              </template>
            </div>
          </div>

          <!-- Push Options & Target Channels -->
          <div class="space-y-2 pt-2 border-t border-[var(--skin-border)]">
            <div class="flex flex-wrap items-center gap-4 text-[11px]">
              <label class="inline-flex items-center gap-1.5 cursor-pointer">
                <input v-model="socialTranslate" type="checkbox" class="accent-[var(--skin-accent)]" />
                <span>AI 翻译</span>
              </label>
              <label class="inline-flex items-center gap-1.5 cursor-pointer">
                <input v-model="socialArchive" type="checkbox" class="accent-[var(--skin-accent)]" />
                <span>归档到历史库</span>
              </label>
            </div>

            <div v-if="pushTargets.length" class="space-y-1.5">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="text-[11px] text-[var(--skin-muted)]">选择推送通道（不选则默认全部已启用通道）：</span>
                <button
                  type="button"
                  class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[10px]"
                  style="border-radius: var(--skin-radius-sm);"
                  @click="toggleAllTargetChannels"
                >
                  {{ validSelectedChannelIds.length ? "清空选择" : "全选" }}
                </button>
              </div>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="t in pushTargets"
                  :key="t.id"
                  type="button"
                  class="px-2 py-0.5 border text-[11px]"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="validSelectedChannelIds.includes(t.id) ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)]'"
                  @click="toggleTargetChannel(t.id)"
                >
                  {{ t.name }}
                </button>
              </div>
            </div>
            <div v-else class="text-[11px] text-[var(--skin-muted)]">
              当前未启用任何可用推送通道，请先开启全局总开关并配置路由。
            </div>

            <div class="flex flex-wrap items-center gap-2">
              <button
                type="button"
                class="inline-flex items-center gap-1 px-3 py-1.5 text-white font-medium disabled:opacity-50"
                style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
                :disabled="pushBusy"
                @click="manualPushSocial"
              >
                <Send class="w-3 h-3" />
                <span>
                  {{
                    validSelectedChannelIds.length
                      ? `手动推送选中通道（${validSelectedChannelIds.length}）`
                      : "手动推送（全部已启用通道）"
                  }}
                </span>
              </button>
              <span
                v-if="socialPushMsg"
                class="font-mono text-[11px]"
                :class="socialPushIsError ? 'text-rose-500' : 'text-[var(--skin-accent)]'"
              >
                {{ socialPushMsg }}
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
