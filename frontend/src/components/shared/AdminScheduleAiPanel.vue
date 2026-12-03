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

// A2: Real schema nested monitor switches
const monitorFlags = computed(() => {
  const cfg = store.config ?? {};
  const msgMon = (cfg.message_monitor as Record<string, unknown>) ?? {};
  const blogMon = (cfg.blog_monitor as Record<string, unknown>) ?? {};
  const social = (cfg.social as Record<string, unknown>) ?? {};
  const x = (social.x as Record<string, unknown>) ?? {};
  const ig = (social.instagram as Record<string, unknown>) ?? {};
  const tt = (social.tiktok as Record<string, unknown>) ?? {};
  const live = (social.live as Record<string, unknown>) ?? {};
  return [
    { id: "message", label: "消息巡查监控 (message_monitor)", val: msgMon.enabled !== false },
    { id: "blog", label: "官方博客监控 (blog_monitor)", val: blogMon.enabled !== false },
    { id: "x", label: "X / Twitter (social.x)", val: Boolean(x.enabled) },
    { id: "instagram", label: "Instagram (social.instagram)", val: Boolean(ig.enabled) },
    { id: "tiktok", label: "TikTok (social.tiktok)", val: Boolean(tt.enabled) },
    { id: "live", label: "直播监控 (social.live)", val: Boolean(live.enabled) },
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
    const social = ensureObj(store.config, "social");
    const sub = ensureObj(social, id);
    sub.enabled = !Boolean(sub.enabled);
  }
}

// A3: Real schedule fields (day_interval, night_interval, sleep_hours[], monitor_schedule)
function getNumField(key: string, fallback: number): number {
  const v = store.config?.[key];
  return typeof v === "number" ? v : Number(v ?? fallback) || fallback;
}

function setNumField(key: string, val: string) {
  if (!store.config) return;
  const n = Number(val);
  if (!Number.isNaN(n)) store.config[key] = n;
}

const sleepHours = computed<number[]>(() => {
  const cfg = store.config ?? {};
  const raw = Array.isArray(cfg.sleep_hours)
    ? cfg.sleep_hours
    : Array.isArray((cfg.monitor_schedule as Record<string, unknown>)?.sleep_hours)
      ? ((cfg.monitor_schedule as Record<string, unknown>).sleep_hours as unknown[])
      : [];
  return raw.map(Number).filter((n) => Number.isInteger(n) && n >= 0 && n <= 23);
});

function toggleSleepHour(h: number) {
  if (!store.config) return;
  const cur = new Set(sleepHours.value);
  if (cur.has(h)) cur.delete(h);
  else cur.add(h);
  store.config.sleep_hours = Array.from(cur).sort((a, b) => a - b);
}

const scheduleObj = computed(() => (store.config?.monitor_schedule as Record<string, unknown>) ?? {});

function setScheduleField(key: string, val: unknown) {
  if (!store.config) return;
  const obj = ensureObj(store.config, "monitor_schedule");
  obj[key] = val;
}

// A4: Real translation switches & Gemini model arrays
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

const currentModels = computed<string[]>(() => {
  const arr = store.config?.[activeModelTier.value];
  return Array.isArray(arr) ? arr.map(String) : [];
});

function ensureModelArray(): string[] {
  if (!store.config) return [];
  if (!Array.isArray(store.config[activeModelTier.value])) {
    store.config[activeModelTier.value] = [];
  }
  return store.config[activeModelTier.value] as string[];
}

function addModel() {
  const name = newModelName.value.trim();
  if (!name) return;
  const list = ensureModelArray();
  if (!list.includes(name)) list.push(name);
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

// Phase R2: Blog Monitor Details & System Misc Settings
const blogMonitorObj = computed(() => (store.config?.blog_monitor as Record<string, unknown>) ?? {});
const dailySummaryObj = computed(() => (store.config?.daily_summary as Record<string, unknown>) ?? {});
const archiveObj = computed(() => (store.config?.archive as Record<string, unknown>) ?? {});

function setSectionField(section: string, key: string, val: unknown) {
  if (!store.config) return;
  const obj = ensureObj(store.config, section);
  obj[key] = val;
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
        .map((r) => `${r.name || "Target"}: ${r.ok ? `OK (${r.latency_ms ?? "?"}ms)` : r.error || "FAIL"}`)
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
      <!-- Monitor Switches + Schedule Intervals -->
      <div
        class="lg:col-span-7 p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-4"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Clock class="w-4 h-4" />
            监控总开关与巡查排班
          </h3>
          <span class="font-mono text-[11px] text-[var(--skin-muted)]">严格对齐 config.schema.json</span>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <button
            v-for="f in monitorFlags"
            :key="f.id"
            type="button"
            class="px-3.5 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between transition"
            style="border-radius: var(--skin-radius-sm);"
            @click="toggleMonitorFlag(f.id)"
          >
            <span class="font-medium truncate">{{ f.label }}</span>
            <span
              class="px-2 py-0.5 font-mono text-[10px] rounded shrink-0"
              :class="f.val ? 'bg-emerald-500/15 text-emerald-500' : 'text-[var(--skin-muted)]'"
            >
              {{ f.val ? "ON" : "OFF" }}
            </span>
          </button>
        </div>

        <!-- Intervals & Schedule -->
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-2 border-t border-[var(--skin-border)]">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">日间间隔 (秒)</label>
            <input
              type="number"
              min="10"
              :value="getNumField('day_interval', 60)"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setNumField('day_interval', ($event.target as HTMLInputElement).value)"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">夜间间隔 (秒)</label>
            <input
              type="number"
              min="30"
              :value="getNumField('night_interval', 300)"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setNumField('night_interval', ($event.target as HTMLInputElement).value)"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">日间开始 (时)</label>
            <input
              type="number"
              min="0"
              max="23"
              :value="Number(scheduleObj.day_start_hour ?? 7)"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setScheduleField('day_start_hour', Number(($event.target as HTMLInputElement).value))"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">夜间开始 (时)</label>
            <input
              type="number"
              min="0"
              max="23"
              :value="Number(scheduleObj.night_start_hour ?? 23)"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setScheduleField('night_start_hour', Number(($event.target as HTMLInputElement).value))"
            />
          </div>
        </div>

        <!-- Sleep Hours (real integer array sleep_hours) -->
        <div class="space-y-1.5 pt-2 border-t border-[var(--skin-border)]">
          <div class="text-[11px] text-[var(--skin-muted)]">
            夜间休眠小时（<code>sleep_hours</code>，已选：{{ sleepHours.length ? sleepHours.join(", ") : "无" }}）
          </div>
          <div class="flex flex-wrap gap-1">
            <button
              v-for="h in 24"
              :key="h - 1"
              type="button"
              class="w-7 py-1 text-[10px] font-mono border transition"
              style="border-radius: var(--skin-radius-sm);"
              :class="sleepHours.includes(h - 1) ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]'"
              @click="toggleSleepHour(h - 1)"
            >
              {{ String(h - 1).padStart(2, "0") }}
            </button>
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
              {{ proxyTesting ? "测试中..." : "测试代理连通性" }}
            </button>
          </div>
          <div v-if="proxyResult" class="text-[11px] font-mono text-[var(--skin-muted)] break-all">
            {{ proxyResult }}
          </div>
        </div>
      </div>

      <!-- AI Model Priority Matrix CRUD (real gemini_*_models arrays) -->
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
              <span>翻译</span>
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
            该梯队为空（使用系统内置默认顺序）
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

    <!-- Platform Details (blog_monitor) & System Misc (daily_summary, archive, timeouts) -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold">官方博客监控细项（<code>blog_monitor</code>）</h3>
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
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">博客日间间隔 (秒)</label>
            <input type="number" :value="Number(blogMonitorObj.day_interval ?? 300)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setSectionField('blog_monitor', 'day_interval', Number(($event.target as HTMLInputElement).value))" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">博客夜间间隔 (秒)</label>
            <input type="number" :value="Number(blogMonitorObj.night_interval ?? 900)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setSectionField('blog_monitor', 'night_interval', Number(($event.target as HTMLInputElement).value))" />
          </div>
        </div>
      </div>

      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold">系统杂项（每日汇总 / 归档 / 超时与冷却）</h3>
        <div class="flex flex-wrap gap-4">
          <label class="inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" :checked="Boolean(dailySummaryObj.enabled)" class="accent-[var(--skin-accent)]" @change="setSectionField('daily_summary', 'enabled', ($event.target as HTMLInputElement).checked)" />
            <span>每日汇总 (daily_summary)</span>
          </label>
          <label class="inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" :checked="archiveObj.enabled !== false" class="accent-[var(--skin-accent)]" @change="setSectionField('archive', 'enabled', ($event.target as HTMLInputElement).checked)" />
            <span>本地归档 (archive.enabled)</span>
          </label>
          <label class="inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" :checked="archiveObj.media !== false" class="accent-[var(--skin-accent)]" @change="setSectionField('archive', 'media', ($event.target as HTMLInputElement).checked)" />
            <span>归档媒体 (archive.media)</span>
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
  </div>
</template>
