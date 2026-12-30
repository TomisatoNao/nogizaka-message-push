<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Clock, Sparkles, X } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

function ensureObj(parent: Record<string, unknown>, key: string): Record<string, unknown> {
  if (!parent[key] || typeof parent[key] !== "object" || Array.isArray(parent[key])) {
    parent[key] = {};
  }
  return parent[key] as Record<string, unknown>;
}

// Helper for interval fields that may be either a single number OR [min, max] range array
function formatInterval(val: unknown, fallback: string): string {
  if (Array.isArray(val) && val.length >= 2) {
    return `${val[0]}-${val[1]}`;
  }
  if (typeof val === "number" && !Number.isNaN(val)) {
    return String(val);
  }
  return fallback;
}

function parseIntervalInput(raw: string): number | [number, number] | null {
  const s = raw.trim();
  const rangeMatch = s.match(/^(\d+)\s*[-~,，]\s*(\d+)$/);
  if (rangeMatch) {
    const a = Number(rangeMatch[1]);
    const b = Number(rangeMatch[2]);
    if (a > 0 && b >= a) return [a, b];
  }
  const n = Number(s);
  if (!Number.isNaN(n) && n > 0) return n;
  return null;
}

const monitorFlags = computed(() => {
  const cfg = store.config ?? {};
  const msgMon = (cfg.message_monitor as Record<string, unknown>) ?? {};
  const blogMon = (cfg.blog_monitor as Record<string, unknown>) ?? {};
  const platforms = (cfg.platforms as Record<string, Record<string, unknown>>) ?? {};
  const x = platforms.x ?? {};
  const ig = platforms.instagram ?? {};
  const tt = platforms.tiktok ?? {};
  const live = platforms.tiktok_live ?? {};
  const sr = platforms.showroom ?? {};
  return [
    { id: "message", label: "Message 消息抓取", desc: `日间 ${formatInterval(cfg.day_interval, "60")}s`, val: msgMon.enabled !== false },
    { id: "blog", label: "官方博客抓取", desc: `日间 ${formatInterval(blogMon.day_interval, "60-120")}s`, val: blogMon.enabled !== false },
    { id: "x", label: "X / Twitter 监控", desc: `日间 ${formatInterval(x.interval_seconds, "60")}s · ${(Array.isArray(x.accounts) ? x.accounts.length : 0)} 账号`, val: Boolean(x.enabled) },
    { id: "instagram", label: "Instagram 监控", desc: `日间 ${formatInterval(ig.anonymous_interval_range_seconds ?? ig.interval_range_seconds ?? ig.interval_seconds, "600-1200")}s · ${(Array.isArray(ig.accounts) ? ig.accounts.length : 0)} 账号`, val: Boolean(ig.enabled) },
    { id: "tiktok", label: "TikTok 短视频", desc: `间隔 ${formatInterval(tt.interval_seconds, "120")}s · ${(Array.isArray(tt.accounts) ? tt.accounts.length : 0)} 账号`, val: Boolean(tt.enabled) },
    { id: "tiktok_live", label: "TikTok Live 直播", desc: `间隔 ${formatInterval(live.interval_seconds, "8")}s · ${(Array.isArray(live.accounts) ? live.accounts.length : 0)} 账号`, val: Boolean(live.enabled) },
    { id: "showroom", label: "SHOWROOM 直播", desc: `间隔 ${formatInterval(sr.interval_seconds, "20")}s · ${(Array.isArray(sr.accounts) ? sr.accounts.length : 0)} 房间`, val: Boolean(sr.enabled) },
  ];
});

function toggleMonitorFlag(id: string) {
  if (!store.config) return;
  if (id === "message") {
    const obj = ensureObj(store.config, "message_monitor");
    obj.enabled = obj.enabled === false;
  } else if (id === "blog") {
    const obj = ensureObj(store.config, "blog_monitor");
    obj.enabled = obj.enabled === false;
  } else {
    const platforms = ensureObj(store.config, "platforms");
    const sub = ensureObj(platforms, id);
    sub.enabled = !Boolean(sub.enabled);
  }
}

// Per-platform social monitor fine-grained editor (platforms.x / instagram / tiktok / tiktok_live / showroom)
type SocialPlatformKey = "x" | "instagram" | "tiktok" | "tiktok_live" | "showroom";
const activeSocialTab = ref<SocialPlatformKey>("x");
const SOCIAL_TABS: Array<{ id: SocialPlatformKey; label: string }> = [
  { id: "x", label: "X / Twitter" },
  { id: "instagram", label: "Instagram" },
  { id: "tiktok", label: "TikTok" },
  { id: "tiktok_live", label: "TikTok Live" },
  { id: "showroom", label: "SHOWROOM" },
];

const activePlatformObj = computed<Record<string, unknown>>(() => {
  const platforms = (store.config?.platforms as Record<string, Record<string, unknown>>) ?? {};
  return platforms[activeSocialTab.value] ?? {};
});

function setPlatformField(platform: SocialPlatformKey, key: string, val: unknown) {
  if (!store.config) return;
  const platforms = ensureObj(store.config, "platforms");
  const sub = ensureObj(platforms, platform);
  sub[key] = val;
}

function setPlatformIntervalRange(platform: SocialPlatformKey, key: string, raw: string) {
  const parsed = parseIntervalInput(raw);
  if (parsed === null) return;
  const arr = Array.isArray(parsed) ? parsed : [parsed, parsed];
  setPlatformField(platform, key, arr);
}

function formatPlatformAccounts(obj: Record<string, unknown>): string {
  return Array.isArray(obj.accounts) ? (obj.accounts as unknown[]).map(String).join("\n") : "";
}

function setPlatformAccounts(platform: SocialPlatformKey, raw: string) {
  const list = raw
    .split(/\r?\n/)
    .map((s) => s.trim().replace(/^@/, ""))
    .filter(Boolean);
  setPlatformField(platform, "accounts", list);
}

function setIntervalField(target: "root" | "blog_monitor", key: string, raw: string) {
  if (!store.config) return;
  const parsed = parseIntervalInput(raw);
  if (parsed === null) return;
  if (target === "root") {
    store.config[key] = parsed;
  } else {
    const obj = ensureObj(store.config, "blog_monitor");
    obj[key] = parsed;
  }
}

// Correct sleep_hours contract: [startHour, endHour] 2-element integer array
const scheduleObj = computed(() => (store.config?.monitor_schedule as Record<string, unknown>) ?? {});

const sleepStart = computed(() => {
  const raw = Array.isArray(store.config?.sleep_hours)
    ? store.config.sleep_hours
    : Array.isArray(scheduleObj.value.sleep_hours)
      ? scheduleObj.value.sleep_hours
      : [2, 7];
  return Number(raw[0] ?? 2);
});

const sleepEnd = computed(() => {
  const raw = Array.isArray(store.config?.sleep_hours)
    ? store.config.sleep_hours
    : Array.isArray(scheduleObj.value.sleep_hours)
      ? scheduleObj.value.sleep_hours
      : [2, 7];
  return Number(raw[1] ?? 7);
});

function setSleepRange(which: "start" | "end", val: string) {
  if (!store.config) return;
  const n = Math.max(0, Math.min(23, Number(val) || 0));
  const next: [number, number] = which === "start" ? [n, sleepEnd.value] : [sleepStart.value, n];
  store.config.sleep_hours = next;
  if (store.config.monitor_schedule && typeof store.config.monitor_schedule === "object") {
    (store.config.monitor_schedule as Record<string, unknown>).sleep_hours = next;
  }
}

function setScheduleField(key: string, val: unknown) {
  if (!store.config) return;
  const obj = ensureObj(store.config, "monitor_schedule");
  obj[key] = val;
}

const dayStartHour = computed(() => Number(scheduleObj.value.day_start_hour ?? 7));
const nightStartHour = computed(() => Number(scheduleObj.value.night_start_hour ?? 23));
const pauseInSleep = computed(() => scheduleObj.value.pause_content_monitors !== false);

function fmtH(h: number): string {
  return `${String(h).padStart(2, "0")}:00`;
}

// Blog Monitor Details
const blogMonitorObj = computed(() => (store.config?.blog_monitor as Record<string, unknown>) ?? {});

function setSectionField(section: string, key: string, val: unknown) {
  if (!store.config) return;
  const obj = ensureObj(store.config, section);
  obj[key] = val;
}

// Instagram Session Cookie (co-located with Instagram platform settings)
const igStatus = ref<string>("未检测");
const igCookieInput = ref("");
const igBusy = ref(false);
const igClearConfirmOpen = ref(false);

async function checkIgSession(deepCheck = false) {
  igBusy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; valid?: boolean; configured?: boolean; message?: string; status?: string }>(
      deepCheck ? "/api/social/ig_session/check" : "/api/social/ig_session",
      deepCheck ? { method: "POST", body: {} } : undefined,
    );
    igStatus.value = res.message || res.status || (res.valid || res.configured ? "已配置/有效" : "未配置");
  } catch {
    igStatus.value = "状态不可用";
  } finally {
    igBusy.value = false;
  }
}

async function saveIgCookie() {
  if (!igCookieInput.value.trim()) return;
  igBusy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; revision?: string; message?: string }>("/api/social/ig_session", {
      method: "POST",
      body: {
        cookies: igCookieInput.value.trim(),
        expected_revision: store.revision || undefined,
      },
    });
    if (res.revision) store.revision = res.revision;
    igCookieInput.value = "";
    igStatus.value = res.message || "Instagram Cookie 已保存";
    store.showToast(igStatus.value);
  } catch (err) {
    igStatus.value = err instanceof Error ? err.message : String(err);
  } finally {
    igBusy.value = false;
  }
}

async function confirmClearIgCookie() {
  igClearConfirmOpen.value = false;
  igBusy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; revision?: string; message?: string }>("/api/social/ig_session/clear", {
      method: "POST",
      body: { expected_revision: store.revision || undefined },
    });
    if (res.revision) store.revision = res.revision;
    igStatus.value = res.message || "已清除";
    store.showToast("Instagram Cookie 已清除");
  } catch (err) {
    igStatus.value = err instanceof Error ? err.message : String(err);
  } finally {
    igBusy.value = false;
  }
}

onMounted(() => {
  void checkIgSession(false);
});

const igRuntimeSnapshot = computed(() => (store.statusSnapshot?.instagram_monitor as Record<string, unknown>) ?? {});
const igSafetySnapshot = computed(() => (igRuntimeSnapshot.value.safety as Record<string, unknown>) ?? {});
const igSsrHealthSnapshot = computed(() => (igRuntimeSnapshot.value.ssr_health as Record<string, unknown>) ?? {});

const igRuntimeModeMeta = computed(() => {
  const mode = String(igRuntimeSnapshot.value.mode || "");
  if (mode === "cookies") {
    return { label: "Cookies 登录态", cls: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400" };
  }
  if (mode === "anonymous_ssr") {
    return { label: "匿名 SSR 模式", cls: "bg-[var(--skin-accent)]/15 text-[var(--skin-accent)]" };
  }
  if (mode === "paused_no_cookies") {
    return { label: "无 Cookies 已暂停", cls: "bg-amber-500/15 text-amber-600 dark:text-amber-300" };
  }
  return { label: "未运行 / 已停用", cls: "bg-slate-500/15 text-[var(--skin-muted)]" };
});

const igCooldownMinutesLeft = computed(() => {
  if (!igSafetySnapshot.value.blocked) return 0;
  const secs = Number(igSafetySnapshot.value.blocked_seconds_left || 0);
  return Math.max(1, Math.ceil(secs / 60));
});
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Monitor Switches + Global Schedule (JST) -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-4"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-col items-start gap-1 sm:flex-row sm:items-center sm:justify-between">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Clock class="w-4 h-4 shrink-0" />
          <span>全局监控调度与平台开关（日本时间 JST）</span>
        </h3>
        <span class="text-[11px] text-[var(--skin-muted)]">修改后由底部保存生效</span>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        <button
          v-for="f in monitorFlags"
          :key="f.id"
          type="button"
          class="px-3.5 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2 transition text-left"
          style="border-radius: var(--skin-radius-sm);"
          @click="toggleMonitorFlag(f.id)"
        >
          <div class="min-w-0">
            <div class="font-medium truncate">{{ f.label }}</div>
            <div class="text-[10px] text-[var(--skin-muted)] mt-0.5">{{ f.desc }}</div>
          </div>
          <span
            class="px-2 py-0.5 font-mono text-[10px] rounded shrink-0"
            :class="f.val ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400' : 'text-[var(--skin-muted)]'"
          >
            {{ f.val ? "已启用" : "已停用" }}
          </span>
        </button>
      </div>

      <!-- Schedule & Sleep Window -->
      <div class="space-y-3 pt-2 border-t border-[var(--skin-border)]">
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">日间开始（小时）</label>
            <input
              type="number"
              min="0"
              max="23"
              :value="dayStartHour"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setScheduleField('day_start_hour', Number(($event.target as HTMLInputElement).value))"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">深夜开始（小时）</label>
            <input
              type="number"
              min="0"
              max="23"
              :value="nightStartHour"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setScheduleField('night_start_hour', Number(($event.target as HTMLInputElement).value))"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">休眠开始（小时）</label>
            <input
              type="number"
              min="0"
              max="23"
              :value="sleepStart"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setSleepRange('start', ($event.target as HTMLInputElement).value)"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">休眠结束（小时）</label>
            <input
              type="number"
              min="0"
              max="23"
              :value="sleepEnd"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setSleepRange('end', ($event.target as HTMLInputElement).value)"
            />
          </div>
        </div>

        <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
          <span class="text-[11px] text-[var(--skin-muted)]">
            当前生效时段：日间 {{ fmtH(dayStartHour) }}–{{ fmtH(nightStartHour) }} · 深夜 {{ fmtH(nightStartHour) }}–{{ fmtH(sleepStart) }} · 休眠 {{ fmtH(sleepStart) }}–{{ fmtH(sleepEnd) }}
          </span>
          <label class="inline-flex items-center gap-1.5 cursor-pointer shrink-0">
            <input
              type="checkbox"
              :checked="pauseInSleep"
              class="accent-[var(--skin-accent)]"
              @change="setScheduleField('pause_content_monitors', ($event.target as HTMLInputElement).checked)"
            />
            <span>休眠时暂停抓取</span>
          </label>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">消息日间轮询间隔（支持区间如 120-180）</label>
            <input
              type="text"
              :value="formatInterval(store.config?.day_interval, '60')"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @change="setIntervalField('root', 'day_interval', ($event.target as HTMLInputElement).value)"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">消息夜间轮询间隔（支持区间如 1500-1800）</label>
            <input
              type="text"
              :value="formatInterval(store.config?.night_interval, '300')"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @change="setIntervalField('root', 'night_interval', ($event.target as HTMLInputElement).value)"
            />
          </div>
        </div>
      </div>
    </div>

    <!-- Official Blog Monitor Details -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold">官方博客监控细项</h3>
      <div class="flex flex-wrap gap-4">
        <label class="inline-flex items-center gap-1.5 cursor-pointer">
          <input type="checkbox" :checked="blogMonitorObj.nogizaka !== false" class="accent-[var(--skin-accent)]" @change="setSectionField('blog_monitor', 'nogizaka', ($event.target as HTMLInputElement).checked)" />
          <span>乃木坂46</span>
        </label>
        <label class="inline-flex items-center gap-1.5 cursor-pointer">
          <input type="checkbox" :checked="blogMonitorObj.sakurazaka !== false" class="accent-[var(--skin-accent)]" @change="setSectionField('blog_monitor', 'sakurazaka', ($event.target as HTMLInputElement).checked)" />
          <span>櫻坂46</span>
        </label>
        <label class="inline-flex items-center gap-1.5 cursor-pointer">
          <input type="checkbox" :checked="blogMonitorObj.hinatazaka !== false" class="accent-[var(--skin-accent)]" @change="setSectionField('blog_monitor', 'hinatazaka', ($event.target as HTMLInputElement).checked)" />
          <span>日向坂46</span>
        </label>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">日间间隔（秒，支持区间如 60-120）</label>
          <input
            type="text"
            :value="formatInterval(blogMonitorObj.day_interval, '60-120')"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @change="setIntervalField('blog_monitor', 'day_interval', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">夜间间隔（秒，支持区间如 1650-1950）</label>
          <input
            type="text"
            :value="formatInterval(blogMonitorObj.night_interval, '1650-1950')"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @change="setIntervalField('blog_monitor', 'night_interval', ($event.target as HTMLInputElement).value)"
          />
        </div>
      </div>
    </div>

    <!-- Per-Platform Social Monitor Fine-Grained Config + IG Session -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold">社媒平台精细配置（X / Instagram / TikTok / Live）</h3>
        <div class="flex flex-wrap gap-1">
          <button
            v-for="tab in SOCIAL_TABS"
            :key="tab.id"
            type="button"
            class="px-2.5 py-1 border text-[11px] transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="activeSocialTab === tab.id ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]'"
            @click="activeSocialTab = tab.id"
          >
            {{ tab.label }}
          </button>
        </div>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 pt-1">
        <div class="lg:col-span-6 space-y-3">
          <label class="inline-flex items-center gap-2 cursor-pointer font-medium">
            <input
              type="checkbox"
              class="accent-[var(--skin-accent)]"
              :checked="Boolean(activePlatformObj.enabled)"
              @change="setPlatformField(activeSocialTab, 'enabled', ($event.target as HTMLInputElement).checked)"
            />
            <span>启用 {{ SOCIAL_TABS.find((t) => t.id === activeSocialTab)?.label }} 监控</span>
          </label>

          <!-- X / Twitter Settings -->
          <div v-if="activeSocialTab === 'x'" class="grid grid-cols-2 gap-2.5">
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">日间轮询间隔 (秒)</label>
              <input
                type="number"
                min="10"
                :value="Number(activePlatformObj.interval_seconds ?? 60)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setPlatformField('x', 'interval_seconds', Number(($event.target as HTMLInputElement).value) || 60)"
              />
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">夜间轮询间隔 (秒)</label>
              <input
                type="number"
                min="30"
                :value="Number(activePlatformObj.night_interval_seconds ?? 300)"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setPlatformField('x', 'night_interval_seconds', Number(($event.target as HTMLInputElement).value) || 300)"
              />
            </div>
          </div>

          <!-- Instagram Settings + Session Cookie -->
          <div v-else-if="activeSocialTab === 'instagram'" class="space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);">
              <div class="flex flex-wrap items-center gap-2">
                <span class="px-2 py-0.5 font-mono text-[10px] rounded" :class="igRuntimeModeMeta.cls">
                  {{ igRuntimeModeMeta.label }}
                </span>
                <span
                  v-if="igCooldownMinutesLeft > 0"
                  class="px-2 py-0.5 font-mono text-[10px] rounded bg-amber-500/15 text-amber-600 dark:text-amber-300"
                >
                  429 冷却中 · 剩余 {{ igCooldownMinutesLeft }} 分
                </span>
              </div>
              <span
                v-if="Number(igSsrHealthSnapshot.total || 0) > 0"
                class="text-[11px] font-mono text-[var(--skin-muted)]"
              >
                近24h SSR 成功率 {{ igSsrHealthSnapshot.success_rate }}% · 429: {{ igSsrHealthSnapshot.rate_limit ?? 0 }} · 空壳页: {{ igSsrHealthSnapshot.shell ?? 0 }}
              </span>
            </div>

            <div class="flex flex-wrap gap-4">
              <label class="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  class="accent-[var(--skin-accent)]"
                  :checked="activePlatformObj.include_feed !== false"
                  @change="setPlatformField('instagram', 'include_feed', ($event.target as HTMLInputElement).checked)"
                />
                <span>抓取动态帖子 (Feed)</span>
              </label>
              <label class="inline-flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  class="accent-[var(--skin-accent)]"
                  :checked="activePlatformObj.include_stories !== false"
                  @change="setPlatformField('instagram', 'include_stories', ($event.target as HTMLInputElement).checked)"
                />
                <span>抓取限时动态 (Stories)</span>
              </label>
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">匿名日间随机区间 (秒，如 600-1200)</label>
                <input
                  type="text"
                  :value="formatInterval(activePlatformObj.anonymous_interval_range_seconds, '600-1200')"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @change="setPlatformIntervalRange('instagram', 'anonymous_interval_range_seconds', ($event.target as HTMLInputElement).value)"
                />
              </div>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">匿名夜间随机区间 (秒，如 1800-3600)</label>
                <input
                  type="text"
                  :value="formatInterval(activePlatformObj.anonymous_night_interval_range_seconds, '1800-3600')"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @change="setPlatformIntervalRange('instagram', 'anonymous_night_interval_range_seconds', ($event.target as HTMLInputElement).value)"
                />
              </div>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">登录态日间随机区间 (秒，如 1800-3600)</label>
                <input
                  type="text"
                  :value="formatInterval(activePlatformObj.interval_range_seconds ?? activePlatformObj.interval_seconds, '1800-3600')"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @change="setPlatformIntervalRange('instagram', 'interval_range_seconds', ($event.target as HTMLInputElement).value)"
                />
              </div>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">登录态夜间随机区间 (秒，如 5400-10800)</label>
                <input
                  type="text"
                  :value="formatInterval(activePlatformObj.night_interval_range_seconds ?? activePlatformObj.night_interval_seconds, '5400-10800')"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @change="setPlatformIntervalRange('instagram', 'night_interval_range_seconds', ($event.target as HTMLInputElement).value)"
                />
              </div>
            </div>

            <!-- Co-located Instagram Session Cookie Box -->
            <div
              class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="font-semibold flex items-center gap-1.5">
                  <Sparkles class="w-3.5 h-3.5 text-[var(--skin-accent)]" />
                  <span>Instagram 会话 Cookie</span>
                </span>
                <div class="flex items-center gap-1.5">
                  <button
                    type="button"
                    class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] disabled:opacity-50"
                    style="border-radius: var(--skin-radius-sm);"
                    :disabled="igBusy"
                    @click="checkIgSession(true)"
                  >
                    深度检测
                  </button>
                  <button
                    type="button"
                    class="px-2 py-0.5 border border-rose-500/30 text-rose-500 bg-[var(--skin-surface)] hover:bg-rose-500/10 disabled:opacity-50"
                    style="border-radius: var(--skin-radius-sm);"
                    :disabled="igBusy"
                    @click="igClearConfirmOpen = true"
                  >
                    清除
                  </button>
                </div>
              </div>
              <div class="text-[11px] text-[var(--skin-muted)]">
                当前状态：<strong class="text-[var(--skin-text)]">{{ igStatus }}</strong>
              </div>
              <div class="flex gap-2">
                <input
                  v-model="igCookieInput"
                  type="password"
                  autocomplete="off"
                  placeholder="粘贴新的 Instagram Cookie / sessionid..."
                  class="flex-1 min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                />
                <button
                  type="button"
                  class="px-3 py-1.5 text-white shrink-0 disabled:opacity-50"
                  style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
                  :disabled="igBusy"
                  @click="saveIgCookie"
                >
                  写入 Cookie
                </button>
              </div>
            </div>
          </div>

          <!-- SHOWROOM Live Settings -->
          <div v-else-if="activeSocialTab === 'showroom'" class="space-y-3">
            <label class="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                class="accent-[var(--skin-accent)]"
                :checked="activePlatformObj.record_enabled !== false"
                @change="setPlatformField('showroom', 'record_enabled', ($event.target as HTMLInputElement).checked)"
              />
              <span>自动无损录制直播（保存 MP4 到 NAS 目录）</span>
            </label>
            <label class="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                class="accent-[var(--skin-accent)]"
                :checked="activePlatformObj.push_stream_url !== false"
                @change="setPlatformField('showroom', 'push_stream_url', ($event.target as HTMLInputElement).checked)"
              />
              <span>开播提醒附带直播网页与 HLS 直链（推荐）</span>
            </label>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">开播探测间隔 (秒)</label>
                <input
                  type="number"
                  min="5"
                  :value="Number(activePlatformObj.interval_seconds ?? 20)"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @input="setPlatformField('showroom', 'interval_seconds', Number(($event.target as HTMLInputElement).value) || 20)"
                />
              </div>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">单段录制时长 (分钟)</label>
                <input
                  type="number"
                  min="5"
                  :value="Number(activePlatformObj.segment_minutes ?? 30)"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @input="setPlatformField('showroom', 'segment_minutes', Number(($event.target as HTMLInputElement).value) || 30)"
                />
              </div>
            </div>
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">录像保存目录</label>
              <input
                type="text"
                :value="String(activePlatformObj.output_dir || 'data/recordings/showroom')"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @change="setPlatformField('showroom', 'output_dir', ($event.target as HTMLInputElement).value.trim() || 'data/recordings/showroom')"
              />
            </div>
          </div>

          <!-- TikTok / TikTok Live Settings -->
          <div v-else class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <div>
              <label class="block text-[11px] text-[var(--skin-muted)] mb-1">
                {{ activeSocialTab === "tiktok_live" ? "直播探测间隔 (秒)" : "短视频轮询间隔 (秒)" }}
              </label>
              <input
                type="number"
                min="3"
                :value="Number(activePlatformObj.interval_seconds ?? (activeSocialTab === 'tiktok_live' ? 8 : 120))"
                class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @input="setPlatformField(activeSocialTab, 'interval_seconds', Number(($event.target as HTMLInputElement).value) || 60)"
              />
            </div>
          </div>
        </div>

        <div class="lg:col-span-6 space-y-1.5">
          <label class="block text-[11px] text-[var(--skin-muted)]">
            {{
              activeSocialTab === "showroom"
                ? "独立追踪房间列表（每行一个 room_url_key 或房间链接；成员专属绑定请在「账号与成员」维护）"
                : "独立追踪账号列表（每行一个用户名，不含 @；成员专属社媒绑定请在「账号与成员」维护）"
            }}
          </label>
          <textarea
            rows="5"
            :value="formatPlatformAccounts(activePlatformObj)"
            :placeholder="activeSocialTab === 'showroom' ? '例如：46_tomisatonao 或 https://www.showroom-live.com/r/46_tomisatonao' : '例如：nogizaka46_official'"
            class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[11px]"
            style="border-radius: var(--skin-radius-sm);"
            @change="setPlatformAccounts(activeSocialTab, ($event.target as HTMLTextAreaElement).value)"
          ></textarea>
        </div>
      </div>
    </div>

    <!-- Confirm Clear IG Cookie Modal -->
    <Teleport to="body">
      <div
        v-if="igClearConfirmOpen"
        class="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        role="dialog"
        aria-modal="true"
        @click.self="igClearConfirmOpen = false"
      >
        <div
          class="sk-admin-modal w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between">
            <span class="text-sm font-semibold">清空 Instagram Cookie</span>
            <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" @click="igClearConfirmOpen = false">
              <X class="w-4 h-4" />
            </button>
          </div>
          <div class="p-5 leading-relaxed">
            确认清除已保存的 Instagram Cookie 吗？清空后将自动回退至匿名 SSR 模式继续监控公开 Feed（限时动态 Stories 将暂停）。
          </div>
          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="igClearConfirmOpen = false"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium"
              style="background: #dc2626; border-radius: var(--skin-radius-sm);"
              @click="confirmClearIgCookie"
            >
              确认清空
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
