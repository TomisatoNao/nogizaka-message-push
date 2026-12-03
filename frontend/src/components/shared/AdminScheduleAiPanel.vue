<script setup lang="ts">
import { computed, ref } from "vue";
import { Clock, Cpu, Globe, Plus, ArrowUp, ArrowDown, Trash2 } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

const monitorFlags = computed(() => {
  const cfg = store.config ?? {};
  return [
    { key: "message_monitor_enabled", label: "消息巡查监控", val: cfg.message_monitor_enabled !== false },
    { key: "blog_monitor_enabled", label: "官方博客监控", val: cfg.blog_monitor_enabled !== false },
    { key: "social_x_enabled", label: "X / Twitter 监控", val: Boolean(cfg.social_x_enabled) },
    { key: "social_instagram_enabled", label: "Instagram 监控", val: Boolean(cfg.social_instagram_enabled) },
    { key: "social_tiktok_enabled", label: "TikTok 监控", val: Boolean(cfg.social_tiktok_enabled) },
    { key: "social_live_enabled", label: "直播监控", val: Boolean(cfg.social_live_enabled) },
  ];
});

function getNumField(key: string, fallback: number): number {
  const v = store.config?.[key];
  return typeof v === "number" ? v : Number(v ?? fallback) || fallback;
}

function setNumField(key: string, val: string) {
  if (!store.config) return;
  const n = Number(val);
  if (!Number.isNaN(n)) store.config[key] = n;
}

function getStrField(key: string, fallback = ""): string {
  const v = store.config?.[key];
  return v === undefined || v === null ? fallback : String(v);
}

function setStrField(key: string, val: string) {
  if (!store.config) return;
  store.config[key] = val;
}

function toggleFlag(key: string) {
  if (!store.config) return;
  store.config[key] = store.config[key] === false ? true : !store.config[key];
}

// AI Models CRUD
const aiModels = computed(() => {
  const cfg = store.config ?? {};
  return Array.isArray(cfg.translate_models)
    ? (cfg.translate_models as Array<Record<string, unknown>>)
    : [];
});

const newModelName = ref("");
const newModelProvider = ref("gemini");
const newModelRole = ref("消息极速首选");

function ensureModelsList(): Array<Record<string, unknown>> {
  if (!store.config) return [];
  if (!Array.isArray(store.config.translate_models)) {
    store.config.translate_models = [];
  }
  return store.config.translate_models as Array<Record<string, unknown>>;
}

function addModel() {
  const name = newModelName.value.trim();
  if (!name) return;
  const list = ensureModelsList();
  list.push({
    name,
    provider: newModelProvider.value,
    role: newModelRole.value.trim() || "翻译节点",
    enabled: true,
  });
  newModelName.value = "";
}

function moveModel(idx: number, dir: -1 | 1) {
  const list = ensureModelsList();
  const target = idx + dir;
  if (target < 0 || target >= list.length) return;
  const [item] = list.splice(idx, 1);
  list.splice(target, 0, item);
}

function toggleModel(idx: number) {
  const list = ensureModelsList();
  if (!list[idx]) return;
  list[idx].enabled = list[idx].enabled === false;
}

function deleteModel(idx: number) {
  const list = ensureModelsList();
  list.splice(idx, 1);
}

// Proxy connectivity test
const proxyTesting = ref(false);
const proxyResult = ref<string>("");

async function testProxy() {
  proxyTesting.value = true;
  proxyResult.value = "测试连通性中...";
  try {
    const proxy = getStrField("proxy", "").trim();
    const res = await apiRequest<{
      ok: boolean;
      results?: Array<{ name?: string; ok?: boolean; latency_ms?: number; error?: string }>;
      message?: string;
    }>("/api/proxy/test", {
      method: "POST",
      body: { proxy },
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
          <span class="font-mono text-[11px] text-[var(--skin-muted)]">修改后由底部保存栏提交</span>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <button
            v-for="f in monitorFlags"
            :key="f.key"
            type="button"
            class="px-3.5 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between transition"
            style="border-radius: var(--skin-radius-sm);"
            @click="toggleFlag(f.key)"
          >
            <span class="font-medium">{{ f.label }}</span>
            <span
              class="px-2 py-0.5 font-mono text-[10px] rounded"
              :class="f.val ? 'bg-emerald-500/15 text-emerald-500' : 'text-[var(--skin-muted)]'"
            >
              {{ f.val ? "ON" : "OFF" }}
            </span>
          </button>
        </div>

        <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-2 border-t border-[var(--skin-border)]">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">日间巡查间隔 (秒)</label>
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
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">夜间巡查间隔 (秒)</label>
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
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">夜间休眠开始</label>
            <input
              type="text"
              placeholder="01:00"
              :value="getStrField('sleep_start', '01:00')"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setStrField('sleep_start', ($event.target as HTMLInputElement).value)"
            />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">夜间休眠结束</label>
            <input
              type="text"
              placeholder="07:00"
              :value="getStrField('sleep_end', '07:00')"
              class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setStrField('sleep_end', ($event.target as HTMLInputElement).value)"
            />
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
              :value="getStrField('proxy', '')"
              class="flex-1 min-w-[180px] px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
              @input="setStrField('proxy', ($event.target as HTMLInputElement).value)"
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

      <!-- AI Model Priority Matrix CRUD -->
      <div
        class="lg:col-span-5 p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Cpu class="w-4 h-4" />
            AI 翻译模型梯队（{{ aiModels.length }}）
          </h3>
          <span class="font-mono text-[11px] text-[var(--skin-muted)]">支持增删排序</span>
        </div>

        <div class="space-y-2">
          <div
            v-for="(m, idx) in aiModels"
            :key="`${String(m.name || idx)}-${idx}`"
            class="px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div class="min-w-0">
              <div class="font-mono font-semibold truncate">{{ idx + 1 }}. {{ m.name || "model" }}</div>
              <div class="text-[11px] text-[var(--skin-muted)] truncate">
                {{ m.provider || "api" }} · {{ m.role || "翻译节点" }}
              </div>
            </div>
            <div class="flex items-center gap-1 shrink-0">
              <button
                type="button"
                class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)]"
                :class="m.enabled !== false ? 'text-emerald-500' : 'text-[var(--skin-muted)]'"
                @click="toggleModel(idx)"
              >
                {{ m.enabled !== false ? "ON" : "OFF" }}
              </button>
              <button type="button" class="p-1 border border-[var(--skin-border)]" :disabled="idx === 0" @click="moveModel(idx, -1)">
                <ArrowUp class="w-3 h-3" />
              </button>
              <button type="button" class="p-1 border border-[var(--skin-border)]" :disabled="idx === aiModels.length - 1" @click="moveModel(idx, 1)">
                <ArrowDown class="w-3 h-3" />
              </button>
              <button type="button" class="p-1 border border-rose-500/30 text-rose-500" @click="deleteModel(idx)">
                <Trash2 class="w-3 h-3" />
              </button>
            </div>
          </div>
          <div v-if="!aiModels.length" class="text-[var(--skin-muted)] py-3 text-center">
            未自定义模型梯队（使用系统默认 Gemini/DeepSeek 优先级）
          </div>
        </div>

        <!-- Add Model Row -->
        <div class="pt-2 border-t border-[var(--skin-border)] space-y-2">
          <div class="flex gap-1.5">
            <input
              v-model="newModelName"
              type="text"
              placeholder="模型名，如 gemini-2.5-flash"
              class="flex-1 min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
            />
            <select
              v-model="newModelProvider"
              class="px-2 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            >
              <option value="gemini">Gemini</option>
              <option value="deepseek">DeepSeek</option>
              <option value="openai">OpenAI 兼容</option>
            </select>
          </div>
          <div class="flex gap-1.5">
            <input
              v-model="newModelRole"
              type="text"
              placeholder="角色说明"
              class="flex-1 min-w-0 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            />
            <button
              type="button"
              class="inline-flex items-center gap-1 px-3 py-1.5 text-white shrink-0"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              @click="addModel"
            >
              <Plus class="w-3.5 h-3.5" />
              <span>添加模型</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
