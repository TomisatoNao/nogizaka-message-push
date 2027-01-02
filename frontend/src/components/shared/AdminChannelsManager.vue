<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { Plus, Pencil, Trash2, SlidersHorizontal, Radio, Bot, Send, Link2, Bell, GitBranch, Monitor, RefreshCw, Film } from "lucide-vue-next";
import { apiBlobRequest, apiRequest } from "@/core/api/client";
import { useAdminStore, type ChannelSummary } from "@/core/stores/admin";
import {
  BLOG_GROUP_OPTIONS,
  extractMonitoredSocialAccounts,
  extractMonitorMembers,
  formatProtocolShortLabel,
  matchChannelsForBlog,
  matchChannelsForMessage,
  matchChannelsForSocial,
  normalizeSocialHandle,
} from "@/core/utils/channelRouting";

const store = useAdminStore();

// Global push channel master switches (config.channels: napcat / tg / qq_official)
const globalChannels = computed(() => {
  const ch = (store.config?.channels as Record<string, unknown>) ?? {};
  const tgEnabled = "tg" in ch ? Boolean(ch.tg) : Boolean(ch.telegram);
  return [
    { key: "napcat", label: "OneBot QQ 总开关", enabled: Boolean(ch.napcat) },
    { key: "tg", label: "Telegram Bot 总开关", enabled: tgEnabled },
    { key: "qq_official", label: "QQ 官方 Bot 总开关", enabled: Boolean(ch.qq_official) },
  ];
});

function toggleGlobalChannel(key: string) {
  if (!store.config) return;
  if (!store.config.channels || typeof store.config.channels !== "object" || Array.isArray(store.config.channels)) {
    store.config.channels = {};
  }
  const ch = store.config.channels as Record<string, unknown>;
  if (key === "tg") {
    const current = "tg" in ch ? Boolean(ch.tg) : Boolean(ch.telegram);
    ch.tg = !current;
    delete ch.telegram;
  } else {
    ch[key] = !Boolean(ch[key]);
  }
}

interface ChannelStatusBadge {
  text: string;
  tone: "ok" | "warn" | "neutral";
}

function getChannelStatusBadge(ch: ChannelSummary): ChannelStatusBadge | null {
  if (ch.protocol === "QQ_OFFICIAL") {
    const list = Array.isArray(store.qqBotStatus)
      ? (store.qqBotStatus as Array<Record<string, unknown>>)
      : [];
    const botName = String(ch.raw.name || "").trim().toLowerCase();
    const st = list.find((item) => String(item.name || "").trim().toLowerCase() === botName);
    const hasAppId = Boolean(ch.raw.app_id || st?.app_id);
    const hasSecret = Boolean(st?.client_secret);
    const hasOpenid = Boolean(ch.raw.target_openid || ch.raw.group_openid || st?.target_openid || st?.group_openid);
    if (!hasAppId) return { text: "缺少 AppID", tone: "warn" };
    if (!hasSecret) return { text: "缺少密钥", tone: "warn" };
    if (!hasOpenid) return { text: "未配 OpenID", tone: "warn" };
    return { text: "凭证就绪", tone: "ok" };
  }
  if (ch.protocol === "TG_BOT") {
    const tgMap = (store.envStatus as Record<string, unknown> | undefined)?.tg_bots;
    if (tgMap && typeof tgMap === "object" && !Array.isArray(tgMap)) {
      const botName = String(ch.raw.name || "").trim();
      const entry = (tgMap as Record<string, { configured?: boolean }>)[botName];
      if (entry) {
        return entry.configured
          ? { text: "Token 已配置", tone: "ok" }
          : { text: "缺少 Token", tone: "warn" };
      }
    }
    return { text: "缺少 Token", tone: "warn" };
  }
  const gid = ch.raw.group_id;
  if (gid !== undefined && gid !== null && String(gid).trim() !== "") {
    return { text: `群 ${String(gid).trim()}`, tone: "neutral" };
  }
  return null;
}

function channelBadgeClass(tone: ChannelStatusBadge["tone"]): string {
  if (tone === "ok") return "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300";
  if (tone === "warn") return "border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300";
  return "border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]";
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

// OneBot Login QR / Screen Capture (only rendered when channels.napcat is enabled; collapsed by default)
interface OneBotQrStatusPayload {
  ok?: boolean;
  enabled?: boolean;
  provider?: string;
  configured?: boolean;
  secret_set?: boolean;
  vnc_host?: string;
  vnc_port?: number;
  http_url?: string;
  allow_vnc_click?: boolean;
  vnc_refresh_click?: string;
  click_wait_seconds?: number;
  last_captured_at?: number | null;
  last_error?: string | null;
}

const isOneBotEnabled = computed(() => {
  const ch = (store.config?.channels as Record<string, unknown>) ?? {};
  return Boolean(ch.napcat);
});

function getQrObj(): Record<string, unknown> {
  const raw = store.config?.onebot_qr;
  return raw && typeof raw === "object" && !Array.isArray(raw)
    ? (raw as Record<string, unknown>)
    : {};
}

function getQrBool(key: string, fallback: boolean): boolean {
  const val = getQrObj()[key];
  return typeof val === "boolean" ? val : fallback;
}

function getQrStr(key: string, fallback = ""): string {
  const val = getQrObj()[key];
  return val === undefined || val === null ? fallback : String(val);
}

function getQrNum(key: string, fallback: number): number {
  const val = getQrObj()[key];
  const parsed = typeof val === "number" ? val : Number(val ?? fallback);
  return Number.isNaN(parsed) ? fallback : parsed;
}

function setQrField(key: string, val: unknown) {
  if (!store.config) return;
  if (!store.config.onebot_qr || typeof store.config.onebot_qr !== "object" || Array.isArray(store.config.onebot_qr)) {
    store.config.onebot_qr = {
      enabled: false,
      provider: "vnc",
      vnc_host: "",
      vnc_port: 5900,
      http_url: "",
      timeout_seconds: 10,
      alert_send_snapshot: true,
      command_cooldown_seconds: 10,
      unreachable_alert_threshold: 3,
      allow_vnc_click: false,
      vnc_refresh_click: "",
      click_wait_seconds: 1.5,
    };
  }
  (store.config.onebot_qr as Record<string, unknown>)[key] = val;
}

const qrProvider = computed(() => {
  const p = getQrStr("provider", "vnc").trim().toLowerCase();
  return p === "http_image" ? "http_image" : "vnc";
});

const qrExpanded = ref(false);
const qrStatusLoading = ref(false);
const qrStatus = ref<OneBotQrStatusPayload | null>(null);
const qrSnapshotLoading = ref(false);
const qrClickLoading = ref(false);
const qrSnapshotUrl = ref("");
const qrSnapshotAt = ref("");
const qrSnapshotError = ref("");
const qrClickHint = ref("");

const canQrClick = computed(
  () => qrProvider.value === "vnc" && getQrBool("allow_vnc_click", false),
);

function revokeQrSnapshotUrl() {
  if (qrSnapshotUrl.value && typeof URL.revokeObjectURL === "function") {
    URL.revokeObjectURL(qrSnapshotUrl.value);
  }
  qrSnapshotUrl.value = "";
}

async function loadQrStatus() {
  qrStatusLoading.value = true;
  try {
    qrStatus.value = await apiRequest<OneBotQrStatusPayload>("/api/onebot/login_qr/status");
  } catch {
    qrStatus.value = null;
  } finally {
    qrStatusLoading.value = false;
  }
}

function onQrToggle(event: Event) {
  const details = event.target as HTMLDetailsElement | null;
  const opened = Boolean(details?.open);
  qrExpanded.value = opened;
  if (opened && !qrStatus.value && !qrStatusLoading.value) {
    void loadQrStatus();
  }
}

async function fetchQrSnapshot() {
  qrSnapshotLoading.value = true;
  qrSnapshotError.value = "";
  qrClickHint.value = "";
  try {
    const blob = await apiBlobRequest("/api/onebot/login_qr/snapshot", { method: "POST" });
    revokeQrSnapshotUrl();
    if (typeof URL.createObjectURL === "function") {
      qrSnapshotUrl.value = URL.createObjectURL(blob);
    }
    qrSnapshotAt.value = new Date().toLocaleTimeString();
    void loadQrStatus();
  } catch (err) {
    qrSnapshotError.value = err instanceof Error ? err.message : String(err);
  } finally {
    qrSnapshotLoading.value = false;
  }
}

async function sendQrClick(payload: Record<string, unknown>, label: string) {
  if (qrClickLoading.value || qrSnapshotLoading.value) return;
  qrClickLoading.value = true;
  qrSnapshotError.value = "";
  qrClickHint.value = label;
  try {
    const blob = await apiBlobRequest("/api/onebot/login_qr/click", {
      method: "POST",
      body: payload,
    });
    revokeQrSnapshotUrl();
    if (typeof URL.createObjectURL === "function") {
      qrSnapshotUrl.value = URL.createObjectURL(blob);
    }
    qrSnapshotAt.value = new Date().toLocaleTimeString();
    qrClickHint.value = "";
    void loadQrStatus();
  } catch (err) {
    qrClickHint.value = "";
    qrSnapshotError.value = err instanceof Error ? err.message : String(err);
  } finally {
    qrClickLoading.value = false;
  }
}

async function triggerQrRefreshClick() {
  await sendQrClick({ use_refresh_point: true }, "正在点击刷新按钮并重新抓图…");
}

async function onQrPreviewClick(event: MouseEvent) {
  if (!canQrClick.value) return;
  const img = event.currentTarget as HTMLImageElement | null;
  if (!img) return;
  const rect = img.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return;
  const clamp = (v: number) => Math.max(0, Math.min(1, Number(v.toFixed(4))));
  const xRatio = clamp((event.clientX - rect.left) / rect.width);
  const yRatio = clamp((event.clientY - rect.top) / rect.height);
  await sendQrClick(
    { x_ratio: xRatio, y_ratio: yRatio },
    `正在点击画面 (${Math.round(xRatio * 100)}%, ${Math.round(yRatio * 100)}%) 并重新抓图…`,
  );
}

onBeforeUnmount(() => {
  revokeQrSnapshotUrl();
});

const matrixTab = ref<"message" | "blog" | "social">("message");

const messageMatrixRows = computed(() =>
  extractMonitorMembers(store.config).map((m) => ({
    member: m,
    channels: matchChannelsForMessage(store.config, store.channels, m),
  })),
);

const blogMatrixRows = computed(() =>
  BLOG_GROUP_OPTIONS.map((g) => ({
    group: g,
    channels: matchChannelsForBlog(store.config, store.channels, g.id),
  })),
);

const socialMatrixRows = computed(() =>
  extractMonitoredSocialAccounts(store.config).map((acc) => ({
    account: acc,
    channels: matchChannelsForSocial(store.config, store.channels, acc),
  })),
);

function formatChannelBlogLabels(groups: string[]): string {
  return groups
    .map((id) => BLOG_GROUP_OPTIONS.find((g) => g.id === id)?.label ?? id)
    .join("/");
}

function formatChannelSocialLabels(handles: string[]): string {
  const clean = handles.map((h) => `@${normalizeSocialHandle(h)}`).filter((h) => h !== "@");
  if (clean.length <= 3) return clean.join("、");
  return `${clean.slice(0, 2).join("、")} 等 ${clean.length} 项`;
}
// Inline Test Push (/api/test_push) & Manual Social Link Parse/Push
const testChannel = ref<"napcat" | "qq_official" | "tg">("napcat");
const testTarget = ref("");
const testText = ref("这是来自 Sakamichi WebUI V2 的测试推送。");
const pushBusy = ref(false);
const pushMsg = ref("");

interface TestTargetOption {
  value: string;
  label: string;
}

const testTargetOptions = computed<TestTargetOption[]>(() => {
  const cfg = store.config;
  if (!cfg) return [];
  if (testChannel.value === "napcat") {
    const routes = Array.isArray(cfg.napcat_routes)
      ? (cfg.napcat_routes as Record<string, unknown>[])
      : [];
    return routes
      .map((r) => {
        const gid = String(r.group_id ?? "").trim();
        if (!gid) return null;
        const remark = String(r.remark || "").trim();
        return {
          value: gid,
          label: remark ? `${remark} (${gid})` : `群 ${gid}`,
        };
      })
      .filter((x): x is TestTargetOption => x !== null);
  }
  if (testChannel.value === "qq_official") {
    const bots = Array.isArray(cfg.qq_official_bots)
      ? (cfg.qq_official_bots as Record<string, unknown>[])
      : [];
    const out: TestTargetOption[] = [];
    for (const b of bots) {
      const bname = String(b.name || "").trim();
      if (!bname) continue;
      const remark = String(b.remark || "").trim();
      const display = remark ? `${remark} (${bname})` : bname;
      if (String(b.target_openid || "").trim()) {
        out.push({ value: `${bname}|private`, label: `${display} · 私聊` });
      }
      if (String(b.group_openid || "").trim()) {
        out.push({ value: `${bname}|group`, label: `${display} · 群聊` });
      }
    }
    return out;
  }
  const tgBots = Array.isArray(cfg.tg_bots)
    ? (cfg.tg_bots as Record<string, unknown>[])
    : [];
  return tgBots
    .map((b) => {
      const bname = String(b.name || "").trim();
      if (!bname) return null;
      const remark = String(b.remark || "").trim();
      return {
        value: bname,
        label: remark ? `${remark} (${bname})` : bname,
      };
    })
    .filter((x): x is TestTargetOption => x !== null);
});

watch(
  [testChannel, testTargetOptions],
  ([, options]) => {
    if (!options.some((opt) => opt.value === testTarget.value)) {
      testTarget.value = options[0]?.value ?? "";
    }
  },
  { immediate: true },
);

async function sendTestPush() {
  if (!testTarget.value.trim()) {
    pushMsg.value = "当前通道下没有可用的测试推送目标，请先配置通道";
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
            class="px-2 py-0.5 font-mono text-[10px] rounded-full border"
            :class="gc.enabled ? 'border-emerald-500/30 bg-emerald-500/15 text-emerald-600 dark:text-emerald-400' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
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
        <div class="grid grid-cols-3 gap-1.5 w-full sm:w-auto sm:flex sm:items-center">
          <button
            type="button"
            class="min-w-0 inline-flex items-center justify-center gap-0.5 sm:gap-1 px-1 sm:px-2.5 py-1.5 text-[11px] sm:text-xs whitespace-nowrap overflow-hidden border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-medium hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] transition"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.openCreateChannel('qq_official_bots')"
          >
            <Plus class="hidden min-[360px]:inline w-3 h-3 sm:w-3.5 sm:h-3.5 shrink-0" />
            <span class="truncate">QQ 官方 Bot</span>
          </button>
          <button
            type="button"
            class="min-w-0 inline-flex items-center justify-center gap-0.5 sm:gap-1 px-1 sm:px-2.5 py-1.5 text-[11px] sm:text-xs whitespace-nowrap overflow-hidden border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-medium hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] transition"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.openCreateChannel('napcat_routes')"
          >
            <Plus class="hidden min-[360px]:inline w-3 h-3 sm:w-3.5 sm:h-3.5 shrink-0" />
            <span class="truncate">OneBot 路由</span>
          </button>
          <button
            type="button"
            class="min-w-0 inline-flex items-center justify-center gap-0.5 sm:gap-1 px-1 sm:px-2.5 py-1.5 text-[11px] sm:text-xs whitespace-nowrap overflow-hidden border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-medium hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] transition"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.openCreateChannel('tg_bots')"
          >
            <Plus class="hidden min-[360px]:inline w-3 h-3 sm:w-3.5 sm:h-3.5 shrink-0" />
            <span class="truncate">Telegram Bot</span>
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
            <div class="flex flex-wrap items-center gap-2">
              <span class="font-semibold truncate">{{ ch.name }}</span>
              <span class="font-mono text-[10px] px-2 py-0.5 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]">
                {{ ch.protocol }}
              </span>
              <span
                v-if="getChannelStatusBadge(ch)"
                class="font-mono text-[10px] px-2 py-0.5 rounded-full border"
                :class="channelBadgeClass(getChannelStatusBadge(ch)!.tone)"
              >
                {{ getChannelStatusBadge(ch)!.text }}
              </span>
            </div>
            <div class="text-[11px] text-[var(--skin-muted)] mt-0.5 break-words sm:truncate">
              订阅：{{ ch.subscriptions.join(" · ") || "无" }}
              <span v-if="ch.members.length">
                | 成员：{{ ch.members.length <= 3 ? ch.members.join("、") : `${ch.members.length} 人` }}
              </span>
              <span v-if="ch.socialFilters.length">
                | 社媒：{{ formatChannelSocialLabels(ch.socialFilters) }}
              </span>
              <span v-if="ch.blogGroups.length">
                | 博客团：{{ formatChannelBlogLabels(ch.blogGroups) }}
              </span>
            </div>
          </div>
          <div class="w-full sm:w-auto max-w-full min-w-0 flex flex-wrap items-center gap-1.5">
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
              class="inline-flex items-center justify-center gap-1 min-w-[36px] min-h-[36px] sm:min-w-0 sm:min-h-0 px-2 py-1 border border-rose-500/30 text-rose-700 dark:text-rose-400 bg-[var(--skin-surface)]"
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

    <!-- Route Matrix Overview (Source -> Matched Channels) -->
    <section
      data-testid="route-matrix-card"
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <GitBranch class="w-4 h-4" />
            <span>推送途径总览（来源 → 命中通道）</span>
          </h3>
          <div class="text-[11px] text-[var(--skin-muted)]">
            按当前草稿实时计算；点击任一通道标签可直接调整其订阅与过滤规则
          </div>
        </div>
        <div
          class="inline-flex flex-wrap border border-[var(--skin-border)] bg-[var(--skin-surface-2)] p-0.5 gap-0.5"
          style="border-radius: var(--skin-radius-sm);"
        >
          <button
            type="button"
            data-testid="matrix-tab-message"
            class="px-2.5 py-1 text-[11px] transition"
            style="border-radius: calc(var(--skin-radius-sm) - 2px);"
            :class="matrixTab === 'message' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'text-[var(--skin-muted)]'"
            @click="matrixTab = 'message'"
          >
            成员消息 ({{ messageMatrixRows.length }})
          </button>
          <button
            type="button"
            data-testid="matrix-tab-blog"
            class="px-2.5 py-1 text-[11px] transition"
            style="border-radius: calc(var(--skin-radius-sm) - 2px);"
            :class="matrixTab === 'blog' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'text-[var(--skin-muted)]'"
            @click="matrixTab = 'blog'"
          >
            官方博客 ({{ blogMatrixRows.length }})
          </button>
          <button
            type="button"
            data-testid="matrix-tab-social"
            class="px-2.5 py-1 text-[11px] transition"
            style="border-radius: calc(var(--skin-radius-sm) - 2px);"
            :class="matrixTab === 'social' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'text-[var(--skin-muted)]'"
            @click="matrixTab = 'social'"
          >
            社媒与直播 ({{ socialMatrixRows.length }})
          </button>
        </div>
      </div>

      <div v-if="matrixTab === 'message'" class="space-y-1.5">
        <div
          v-for="row in messageMatrixRows"
          :key="`${row.member.account}-${row.member.id}-${row.member.name}`"
          class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="flex items-center gap-2 min-w-0">
            <span class="font-medium">{{ row.member.name }}</span>
            <span class="text-[10px] px-1.5 py-0.5 border border-[var(--skin-border)] text-[var(--skin-muted)]">
              {{ row.member.groupLabel }}
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-1.5">
            <button
              v-for="ch in row.channels"
              :key="ch.id"
              type="button"
              class="px-2 py-0.5 text-[11px] border border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 hover:border-[var(--skin-accent)] transition"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.openSubFilter(ch.id)"
            >
              {{ formatProtocolShortLabel(ch.protocol) }} · {{ ch.name }}
            </button>
            <span v-if="!row.channels.length" class="text-[11px] text-amber-600 dark:text-amber-400">
              无命中通道（不会推送）
            </span>
          </div>
        </div>
        <div v-if="!messageMatrixRows.length" class="text-[var(--skin-muted)] py-3 text-center">
          暂无监控成员，请先在「监控 → 账号与成员」添加
        </div>
      </div>

      <div v-else-if="matrixTab === 'blog'" class="space-y-1.5">
        <div
          v-for="row in blogMatrixRows"
          :key="row.group.id"
          class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <span class="font-medium">{{ row.group.label }} 官方博客</span>
          <div class="flex flex-wrap items-center gap-1.5">
            <button
              v-for="ch in row.channels"
              :key="ch.id"
              type="button"
              class="px-2 py-0.5 text-[11px] border border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 hover:border-[var(--skin-accent)] transition"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.openSubFilter(ch.id)"
            >
              {{ formatProtocolShortLabel(ch.protocol) }} · {{ ch.name }}
            </button>
            <span v-if="!row.channels.length" class="text-[11px] text-amber-600 dark:text-amber-400">
              无命中通道（仅归档不推送）
            </span>
          </div>
        </div>
      </div>

      <div v-else class="space-y-1.5">
        <div
          v-for="row in socialMatrixRows"
          :key="row.account.key"
          class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="flex flex-wrap items-center gap-2 min-w-0">
            <span class="text-[10px] font-mono px-1.5 py-0.5 border border-[var(--skin-border)] text-[var(--skin-muted)]">
              {{ row.account.platformLabel }}
            </span>
            <span class="font-mono font-medium">@{{ row.account.handle }}</span>
            <span class="text-[10px] text-[var(--skin-muted)]">
              {{ row.account.memberName ? `绑定：${row.account.memberName}` : "公共监控账号" }}
            </span>
            <span v-if="!row.account.monitorEnabled" class="text-[10px] text-amber-600 dark:text-amber-400">
              平台抓取未开启
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-1.5">
            <button
              v-for="ch in row.channels"
              :key="ch.id"
              type="button"
              class="px-2 py-0.5 text-[11px] border border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 hover:border-[var(--skin-accent)] transition"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.openSubFilter(ch.id)"
            >
              {{ formatProtocolShortLabel(ch.protocol) }} · {{ ch.name }}
            </button>
            <span v-if="!row.channels.length" class="text-[11px] text-amber-600 dark:text-amber-400">
              无命中通道（不会推送）
            </span>
          </div>
        </div>
        <div v-if="!socialMatrixRows.length" class="text-[var(--skin-muted)] py-3 text-center">
          暂无社媒监控账号，可在「监控 → 账号与成员」绑定成员社媒或在「调度与社媒」添加公共账号
        </div>
      </div>
    </section>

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
          @toggle="onQrToggle"
        >
          <summary class="cursor-pointer select-none flex flex-wrap items-center justify-between gap-2 font-medium">
            <span class="inline-flex items-center gap-1.5">
              <Monitor class="w-3.5 h-3.5" />
              OneBot 登录画面 / 二维码抓取
            </span>
            <span
              class="px-2 py-0.5 font-mono text-[10px] rounded border border-[var(--skin-border)]"
              :class="getQrBool('enabled', false) ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400' : 'text-[var(--skin-muted)]'"
            >
              {{ getQrBool('enabled', false) ? "已启用" : "未启用" }}
            </span>
          </summary>

          <div class="mt-3 pt-3 border-t border-[var(--skin-border)] space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)]">
              <span>
                抓图仅私聊推送，默认只读（开启点击刷新后支持点图与 /qr 刷新）。密钥请在 .env 中配置
                <code>{{ qrProvider === "http_image" ? "ONEBOT_QR_HTTP_TOKEN" : "ONEBOT_QR_VNC_PASSWORD" }}</code>。
              </span>
              <span
                v-if="qrStatus"
                class="px-2 py-0.5 font-mono text-[10px] border border-[var(--skin-border)]"
                style="border-radius: var(--skin-radius-sm);"
                :class="qrStatus.secret_set ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'"
              >
                {{
                  qrStatus.secret_set
                    ? ".env 密钥已配置"
                    : (qrProvider === "http_image" ? ".env 令牌未配置（可选）" : ".env 密码未配置")
                }}
              </span>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <label class="flex items-center justify-between gap-2 px-2.5 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer" style="border-radius: var(--skin-radius-sm);">
                <span>启用登录画面抓取</span>
                <input
                  type="checkbox"
                  :checked="getQrBool('enabled', false)"
                  @change="setQrField('enabled', ($event.target as HTMLInputElement).checked)"
                />
              </label>
              <label class="flex items-center justify-between gap-2 px-2.5 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer" style="border-radius: var(--skin-radius-sm);">
                <span>掉线时私聊附带截图</span>
                <input
                  type="checkbox"
                  :checked="getQrBool('alert_send_snapshot', true)"
                  @change="setQrField('alert_send_snapshot', ($event.target as HTMLInputElement).checked)"
                />
              </label>
              <div class="sm:col-span-2">
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">取码提供方 (<code>provider</code>)</label>
                <select
                  :value="qrProvider"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @change="setQrField('provider', ($event.target as HTMLSelectElement).value)"
                >
                  <option value="vnc">VNC 虚拟桌面只读截帧 (vnc)</option>
                  <option value="http_image">自定义 HTTP 图片接口 (http_image)</option>
                </select>
              </div>
              <template v-if="qrProvider === 'vnc'">
                <div>
                  <label class="block text-[11px] text-[var(--skin-muted)] mb-1">VNC 主机 (<code>vnc_host</code>)</label>
                  <input
                    type="text"
                    :value="getQrStr('vnc_host', '')"
                    placeholder="例如 127.0.0.1 或内网容器名"
                    class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                    @input="setQrField('vnc_host', ($event.target as HTMLInputElement).value)"
                  />
                </div>
                <div>
                  <label class="block text-[11px] text-[var(--skin-muted)] mb-1">VNC 端口 (<code>vnc_port</code>)</label>
                  <input
                    type="number"
                    min="1"
                    max="65535"
                    :value="getQrNum('vnc_port', 5900)"
                    class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                    @input="setQrField('vnc_port', Number(($event.target as HTMLInputElement).value) || 5900)"
                  />
                </div>
                <label class="sm:col-span-2 flex items-center justify-between gap-2 px-2.5 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer" style="border-radius: var(--skin-radius-sm);">
                  <span>允许点击画面刷新二维码 (<code>allow_vnc_click</code>)</span>
                  <input
                    type="checkbox"
                    :checked="getQrBool('allow_vnc_click', false)"
                    @change="setQrField('allow_vnc_click', ($event.target as HTMLInputElement).checked)"
                  />
                </label>
                <div v-if="getQrBool('allow_vnc_click', false)" class="sm:col-span-2">
                  <label class="block text-[11px] text-[var(--skin-muted)] mb-1">
                    刷新按钮坐标 (<code>vnc_refresh_click</code>，供 <code>/qr 刷新</code> 与快捷按钮使用)
                  </label>
                  <input
                    type="text"
                    :value="getQrStr('vnc_refresh_click', '')"
                    placeholder="例如 1159,503 或 0.604,0.466"
                    class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                    @input="setQrField('vnc_refresh_click', ($event.target as HTMLInputElement).value)"
                  />
                </div>
              </template>
              <div v-else class="sm:col-span-2">
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">HTTP 取码接口 URL (<code>http_url</code>)</label>
                <input
                  type="text"
                  :value="getQrStr('http_url', '')"
                  placeholder="http://127.0.0.1:8080/qrcode.png"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @input="setQrField('http_url', ($event.target as HTMLInputElement).value)"
                />
              </div>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">/qr 私聊冷却（秒）</label>
                <input
                  type="number"
                  min="0"
                  max="300"
                  :value="getQrNum('command_cooldown_seconds', 10)"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @input="setQrField('command_cooldown_seconds', Math.max(0, Number(($event.target as HTMLInputElement).value) || 0))"
                />
              </div>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">连续不可达告警阈值（次）</label>
                <input
                  type="number"
                  min="1"
                  max="20"
                  :value="getQrNum('unreachable_alert_threshold', 3)"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @input="setQrField('unreachable_alert_threshold', Math.max(1, Number(($event.target as HTMLInputElement).value) || 3))"
                />
              </div>
            </div>

            <div class="flex flex-wrap items-center gap-2">
              <button
                type="button"
                class="inline-flex items-center gap-1.5 min-h-[44px] sm:min-h-0 px-3 py-1.5 text-white font-medium disabled:opacity-50"
                style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
                :disabled="qrSnapshotLoading || qrClickLoading"
                @click="fetchQrSnapshot"
              >
                <RefreshCw class="w-3.5 h-3.5" :class="qrSnapshotLoading ? 'animate-spin' : ''" />
                <span>{{ qrSnapshotLoading ? "抓取中…" : "抓取当前 OneBot 登录画面" }}</span>
              </button>
              <button
                v-if="canQrClick"
                type="button"
                class="inline-flex items-center gap-1.5 min-h-[44px] sm:min-h-0 px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-medium disabled:opacity-50"
                style="border-radius: var(--skin-radius-sm);"
                :disabled="qrSnapshotLoading || qrClickLoading"
                @click="triggerQrRefreshClick"
              >
                <RefreshCw class="w-3.5 h-3.5" :class="qrClickLoading ? 'animate-spin' : ''" />
                <span>{{ qrClickLoading ? "刷新点击中…" : "点击刷新并重抓" }}</span>
              </button>
              <span v-if="qrSnapshotAt" class="text-[11px] text-[var(--skin-muted)] font-mono">
                最近抓取: {{ qrSnapshotAt }}
              </span>
            </div>

            <div v-if="qrClickHint" class="text-[11px] text-[var(--skin-muted)] font-mono">
              {{ qrClickHint }}
            </div>

            <div v-if="qrSnapshotError" class="text-[11px] text-rose-700 dark:text-rose-400 font-mono">
              {{ qrSnapshotError }}
            </div>

            <div
              v-if="qrSnapshotUrl"
              class="border border-[var(--skin-border)] bg-[var(--skin-surface)] p-2 space-y-1.5"
              style="border-radius: var(--skin-radius-sm);"
            >
              <p v-if="canQrClick" class="text-[11px] text-[var(--skin-muted)] text-center">
                提示：可直接点击画面中的「刷新」「登录」等按钮，将自动点击并重新抓图。
              </p>
              <img
                :src="qrSnapshotUrl"
                alt="OneBot 当前登录画面"
                class="max-w-full max-h-80 object-contain mx-auto"
                :class="canQrClick ? 'cursor-crosshair' : ''"
                @click="onQrPreviewClick"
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
            data-testid="test-push-channel"
            class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option value="napcat">NapCat 群聊</option>
            <option value="qq_official">QQ 官方 Bot</option>
            <option value="tg">Telegram Bot</option>
          </select>
          <select
            v-model="testTarget"
            data-testid="test-push-target"
            class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="!testTargetOptions.length"
          >
            <option v-if="!testTargetOptions.length" value="">暂无可用测试目标</option>
            <option v-for="opt in testTargetOptions" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </select>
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
        <div v-if="parseError" class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-400 text-[11px]" style="border-radius: var(--skin-radius-sm);">
          {{ parseError }}
        </div>
        <div v-if="parsedPost" class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2.5" style="border-radius: var(--skin-radius-sm);">
          <!-- Author, Platform, Time & Source Link -->
          <div class="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div class="flex flex-wrap items-center gap-1.5 min-w-0">
              <span class="px-2 py-0.5 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono">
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
                  <span class="inline-flex items-center gap-1.5"><Film class="w-3.5 h-3.5 text-[var(--skin-muted)]" />视频媒体</span>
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
                :class="socialPushIsError ? 'text-rose-700 dark:text-rose-400' : 'text-[var(--skin-accent)]'"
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
