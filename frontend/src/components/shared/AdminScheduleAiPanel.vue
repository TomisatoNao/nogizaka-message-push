<script setup lang="ts">
import { computed, ref } from "vue";
import { Clock, Cpu, Globe, Plus, ArrowUp, ArrowDown, Trash2 } from "lucide-vue-next";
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
  return [
    { id: "message", label: "Message 消息抓取", desc: `日间 ${formatInterval(cfg.day_interval, "60")}s`, val: msgMon.enabled !== false },
    { id: "blog", label: "官方博客抓取", desc: `日间 ${formatInterval(blogMon.day_interval, "60-120")}s`, val: blogMon.enabled !== false },
    { id: "x", label: "X / Twitter 监控", desc: `日间 ${formatInterval(x.interval_seconds, "60")}s · ${(Array.isArray(x.accounts) ? x.accounts.length : 0)} 账号`, val: Boolean(x.enabled) },
    { id: "instagram", label: "Instagram 监控", desc: `日间 ${formatInterval(ig.interval_range_seconds ?? ig.interval_seconds, "1800-3600")}s · ${(Array.isArray(ig.accounts) ? ig.accounts.length : 0)} 账号`, val: Boolean(ig.enabled) },
    { id: "tiktok", label: "TikTok 短视频", desc: `间隔 ${formatInterval(tt.interval_seconds, "120")}s · ${(Array.isArray(tt.accounts) ? tt.accounts.length : 0)} 账号`, val: Boolean(tt.enabled) },
    { id: "tiktok_live", label: "TikTok Live 直播", desc: `间隔 ${formatInterval(live.interval_seconds, "8")}s · ${(Array.isArray(live.accounts) ? live.accounts.length : 0)} 账号`, val: Boolean(live.enabled) },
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

// Per-platform social monitor fine-grained editor (V1 parity: platforms.x / instagram / tiktok / tiktok_live)
type SocialPlatformKey = "x" | "instagram" | "tiktok" | "tiktok_live";
const activeSocialTab = ref<SocialPlatformKey>("x");
const SOCIAL_TABS: Array<{ id: SocialPlatformKey; label: string }> = [
  { id: "x", label: "X / Twitter" },
  { id: "instagram", label: "Instagram" },
  { id: "tiktok", label: "TikTok" },
  { id: "tiktok_live", label: "TikTok Live" },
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

// Correct sleep_hours contract: [startHour, endHour] 2-element integer array!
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

// Translation switches & Gemini model arrays
const translateEnabled = computed({
  get: () => store.config?.translate !== false,
  set: (v: boolean) => {
    if (store.config) store.config.translate = v;
  },
});

const imageTaggingEnabled = computed({
  get: () => Boolean(store.config?.image_tagging),
  set: (v: boolean) => {
    if (store.config) store.config.image_tagging = v;
  },
});

type ModelListKey =
  | "gemini_primary_models"
  | "gemini_models"
  | "gemini_primary_blog_models"
  | "gemini_blog_models"
  | "gemini_tag_models";

const MODEL_TIERS: Array<{ key: ModelListKey; label: string }> = [
  { key: "gemini_primary_models", label: "消息首选" },
  { key: "gemini_models", label: "消息备用" },
  { key: "gemini_primary_blog_models", label: "博客首选" },
  { key: "gemini_blog_models", label: "博客备用" },
  { key: "gemini_tag_models", label: "图片打标" },
];

const activeModelTier = ref<ModelListKey>("gemini_primary_models");
const newModelName = ref("");

function extractModelName(entry: unknown): string {
  if (typeof entry === "string") return entry.trim();
  if (entry && typeof entry === "object") {
    const obj = entry as Record<string, unknown>;
    return String(obj.name || obj.model || obj.id || "").trim();
  }
  return "";
}

const currentModels = computed<string[]>(() => {
  const arr = store.config?.[activeModelTier.value];
  return Array.isArray(arr) ? arr.map(extractModelName).filter(Boolean) : [];
});

function ensureModelArray(): unknown[] {
  if (!store.config) return [];
  if (!Array.isArray(store.config[activeModelTier.value])) {
    store.config[activeModelTier.value] = [];
  }
  return store.config[activeModelTier.value] as unknown[];
}

function addModel() {
  const name = newModelName.value.trim();
  if (!name) return;
  const list = ensureModelArray();
  const exists = list.some((item) => extractModelName(item) === name);
  if (!exists) {
    const usesObjects = list.some((item) => item && typeof item === "object");
    list.push(
      usesObjects || activeModelTier.value !== "gemini_tag_models"
        ? {
            name,
            url: `https://generativelanguage.googleapis.com/v1beta/models/${name}:generateContent`,
          }
        : name,
    );
  }
  newModelName.value = "";
}

function moveModel(idx: number, dir: -1 | 1) {
  const list = ensureModelArray();
  const target = idx + dir;
  if (target < 0 || target >= list.length) return;
  const [item] = list.splice(idx, 1);
  list.splice(target, 0, item);
}

function deleteModel(idx: number) {
  const list = ensureModelArray();
  list.splice(idx, 1);
}

// Blog Monitor Details & System Misc Settings
const blogMonitorObj = computed(() => (store.config?.blog_monitor as Record<string, unknown>) ?? {});
const dailySummaryObj = computed(() => (store.config?.daily_summary as Record<string, unknown>) ?? {});
const archiveObj = computed(() => (store.config?.archive as Record<string, unknown>) ?? {});

function setSectionField(section: string, key: string, val: unknown) {
  if (!store.config) return;
  const obj = ensureObj(store.config, section);
  obj[key] = val;
}

function getNumField(key: string, fallback: number): number {
  const v = store.config?.[key];
  return typeof v === "number" ? v : Number(v ?? fallback) || fallback;
}

function setNumField(key: string, val: string) {
  if (!store.config) return;
  const n = Number(val);
  if (!Number.isNaN(n)) store.config[key] = n;
}

// Proxy connectivity test
const proxyTesting = ref(false);
const proxyResult = ref<string>("");

function getProxy(): string {
  const v = store.config?.proxy;
  return v === undefined || v === null ? "" : String(v);
}

function setProxy(val: string) {
  if (!store.config) return;
  store.config.proxy = val;
}

async function testProxy() {
  proxyTesting.value = true;
  proxyResult.value = "测试连通性中...";
  try {
    const res = await apiRequest<{
      ok: boolean;
      results?: Array<{ name?: string; ok?: boolean; latency_ms?: number; error?: string }>;
      message?: string;
    }>("/api/proxy/test", {
      method: "POST",
      body: { proxy: getProxy().trim() },
    });
    if (Array.isArray(res.results) && res.results.length) {
      proxyResult.value = res.results
        .map((r) => `${r.name || "Target"}: ${r.ok ? `正常 (${r.latency_ms ?? "?"}ms)` : r.error || "失败"}`)
        .join(" | ");
    } else {
      proxyResult.value = res.message || (res.ok ? "代理连通正常" : "代理连通失败");
    }
  } catch (err) {
    proxyResult.value = err instanceof Error ? err.message : String(err);
  } finally {
    proxyTesting.value = false;
  }
}
</script>

<template>
  <div class="space-y-5 text-xs">
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
      <!-- Monitor Switches + Global Schedule (JST) -->
      <div
        class="lg:col-span-7 p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-4"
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

        <!-- Schedule & Sleep Window (real [start, end] range) -->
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

          <div class="grid grid-cols-2 gap-2.5">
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

        <!-- Proxy Settings + Connectivity Test -->
        <div class="pt-3 border-t border-[var(--skin-border)] space-y-2">
          <div class="font-medium flex items-center gap-1.5">
            <Globe class="w-3.5 h-3.5" />
            <span>全局网络代理与连通性测试</span>
          </div>
          <div class="flex flex-wrap gap-2">
            <input
              type="text"
              placeholder="http://127.0.0.1:7890 或 socks5://..."
              :value="getProxy()"
              class="flex-1 min-w-[180px] px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setProxy(($event.target as HTMLInputElement).value)"
            />
            <button
              type="button"
              class="px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] shrink-0 disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="proxyTesting"
              @click="testProxy"
            >
              {{ proxyTesting ? "测试中..." : "测试连通性" }}
            </button>
          </div>
          <div v-if="proxyResult" class="text-[11px] font-mono text-[var(--skin-muted)] break-all">
            {{ proxyResult }}
          </div>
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
            AI 翻译与模型梯队
          </h3>
          <div class="flex items-center gap-3 text-[11px]">
            <label class="inline-flex items-center gap-1 cursor-pointer">
              <input v-model="translateEnabled" type="checkbox" class="accent-[var(--skin-accent)]" />
              <span>自动翻译</span>
            </label>
            <label class="inline-flex items-center gap-1 cursor-pointer">
              <input v-model="imageTaggingEnabled" type="checkbox" class="accent-[var(--skin-accent)]" />
              <span>图片打标</span>
            </label>
          </div>
        </div>

        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="tier in MODEL_TIERS"
            :key="tier.key"
            type="button"
            class="px-2 py-1 border text-[11px]"
            style="border-radius: var(--skin-radius-sm);"
            :class="activeModelTier === tier.key ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]'"
            @click="activeModelTier = tier.key"
          >
            {{ tier.label }}
          </button>
        </div>

        <div class="space-y-2">
          <div
            v-for="(m, idx) in currentModels"
            :key="`${m}-${idx}`"
            class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="font-mono font-semibold truncate">{{ idx + 1 }}. {{ m }}</div>
            <div class="flex items-center gap-1 shrink-0">
              <button type="button" class="p-1 border border-[var(--skin-border)]" :disabled="idx === 0" @click="moveModel(idx, -1)">
                <ArrowUp class="w-3 h-3" />
              </button>
              <button type="button" class="p-1 border border-[var(--skin-border)]" :disabled="idx === currentModels.length - 1" @click="moveModel(idx, 1)">
                <ArrowDown class="w-3 h-3" />
              </button>
              <button type="button" class="p-1 border border-rose-500/30 text-rose-500" @click="deleteModel(idx)">
                <Trash2 class="w-3 h-3" />
              </button>
            </div>
          </div>
          <div v-if="!currentModels.length" class="text-[var(--skin-muted)] py-3 text-center">
            使用系统内置默认模型顺序
          </div>
        </div>

        <div class="pt-2 border-t border-[var(--skin-border)] flex gap-1.5">
          <input
            v-model="newModelName"
            type="text"
            placeholder="模型名，如 gemini-2.5-flash"
            class="flex-1 min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
          <button
            type="button"
            class="inline-flex items-center gap-1 px-3 py-1.5 text-white shrink-0"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            @click="addModel"
          >
            <Plus class="w-3.5 h-3.5" />
            <span>添加</span>
          </button>
        </div>
      </div>
    </div>

    <!-- Blog Monitor Details & System Misc -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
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
        <div class="grid grid-cols-2 gap-2.5">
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

      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold">归档、每日摘要与发送参数</h3>
        <div class="flex flex-wrap gap-4">
          <label class="inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" :checked="Boolean(dailySummaryObj.enabled)" class="accent-[var(--skin-accent)]" @change="setSectionField('daily_summary', 'enabled', ($event.target as HTMLInputElement).checked)" />
            <span>启用每日汇总</span>
          </label>
          <label class="inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" :checked="archiveObj.enabled !== false" class="accent-[var(--skin-accent)]" @change="setSectionField('archive', 'enabled', ($event.target as HTMLInputElement).checked)" />
            <span>本地消息归档</span>
          </label>
          <label class="inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" :checked="archiveObj.media !== false" class="accent-[var(--skin-accent)]" @change="setSectionField('archive', 'media', ($event.target as HTMLInputElement).checked)" />
            <span>同步下载归档媒体</span>
          </label>
        </div>
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-2">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">汇总小时</label>
            <input type="number" min="0" max="23" :value="Number(dailySummaryObj.hour ?? 23)" class="w-full px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setSectionField('daily_summary', 'hour', Number(($event.target as HTMLInputElement).value))" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">告警冷却 (秒)</label>
            <input type="number" :value="getNumField('alert_cooldown', 1800)" class="w-full px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNumField('alert_cooldown', ($event.target as HTMLInputElement).value)" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">QQ 发信间隔</label>
            <input type="number" step="0.1" :value="getNumField('qq_send_interval', 1.5)" class="w-full px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNumField('qq_send_interval', ($event.target as HTMLInputElement).value)" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">翻译超时 (秒)</label>
            <input type="number" :value="getNumField('translate_timeout', 60)" class="w-full px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNumField('translate_timeout', ($event.target as HTMLInputElement).value)" />
          </div>
        </div>
      </div>
    </div>

    <!-- Per-Platform Social Monitor Fine-Grained Config (V1 Parity: platforms.*) -->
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

          <!-- Instagram Settings -->
          <div v-else-if="activeSocialTab === 'instagram'" class="space-y-2.5">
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
            <div class="grid grid-cols-2 gap-2.5">
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">日间随机区间 (秒，如 1800-3600)</label>
                <input
                  type="text"
                  :value="formatInterval(activePlatformObj.interval_range_seconds ?? activePlatformObj.interval_seconds, '1800-3600')"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @change="setPlatformIntervalRange('instagram', 'interval_range_seconds', ($event.target as HTMLInputElement).value)"
                />
              </div>
              <div>
                <label class="block text-[11px] text-[var(--skin-muted)] mb-1">夜间随机区间 (秒，如 5400-10800)</label>
                <input
                  type="text"
                  :value="formatInterval(activePlatformObj.night_interval_range_seconds ?? activePlatformObj.night_interval_seconds, '5400-10800')"
                  class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
                  style="border-radius: var(--skin-radius-sm);"
                  @change="setPlatformIntervalRange('instagram', 'night_interval_range_seconds', ($event.target as HTMLInputElement).value)"
                />
              </div>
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
          <label class="block text-[11px] text-[var(--skin-muted)]">监控账号列表（每行一个用户名，不含 @）</label>
          <textarea
            rows="4"
            :value="formatPlatformAccounts(activePlatformObj)"
            placeholder="例如：nogizaka46_official"
            class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[11px]"
            style="border-radius: var(--skin-radius-sm);"
            @change="setPlatformAccounts(activeSocialTab, ($event.target as HTMLTextAreaElement).value)"
          ></textarea>
        </div>
      </div>
    </div>
  </div>
</template>
