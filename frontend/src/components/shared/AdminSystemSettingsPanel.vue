<script setup lang="ts">
import { computed, ref } from "vue";
import { Bell, Sparkles, Globe, Archive, Server } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

function ensureSection(key: string): Record<string, unknown> {
  if (!store.config) return {};
  if (!store.config[key] || typeof store.config[key] !== "object" || Array.isArray(store.config[key])) {
    store.config[key] = {};
  }
  return store.config[key] as Record<string, unknown>;
}

function getNum(key: string, fallback: number): number {
  const v = store.config?.[key];
  return typeof v === "number" ? v : Number(v ?? fallback) || fallback;
}

function setNum(key: string, raw: string) {
  if (!store.config) return;
  const n = Number(raw);
  if (!Number.isNaN(n)) store.config[key] = n;
}

function setNested(section: string, key: string, val: unknown) {
  ensureSection(section)[key] = val;
}

const archiveCfg = computed(() => (store.config?.archive as Record<string, unknown>) ?? {});
const dailySummary = computed(() => (store.config?.daily_summary as Record<string, unknown>) ?? {});
const webAdmin = computed(() => (store.config?.web_admin as Record<string, unknown>) ?? {});
const authCfg = computed(() => (store.config?.auth as Record<string, unknown>) ?? {});
const aiChat = computed(() => (store.config?.napcat_ai_chat as Record<string, unknown>) ?? {});

const proxyVal = computed({
  get: () => (store.config?.proxy == null ? "" : String(store.config.proxy)),
  set: (v: string) => {
    if (!store.config) return;
    if (v.trim()) store.config.proxy = v.trim();
    else delete store.config.proxy;
  },
});

const proxyTesting = ref(false);
const proxyMsg = ref("");

async function testProxy() {
  proxyTesting.value = true;
  proxyMsg.value = "正在测试代理连通性...";
  try {
    const res = await apiRequest<{
      ok: boolean;
      results?: Array<{ name?: string; ok?: boolean; latency_ms?: number; error?: string }>;
      message?: string;
    }>("/api/proxy/test", {
      method: "POST",
      body: { proxy: proxyVal.value },
    });
    if (Array.isArray(res.results) && res.results.length) {
      proxyMsg.value = res.results
        .map((r) => `${r.name || "目标"}: ${r.ok ? `正常 (${r.latency_ms ?? "?"}ms)` : r.error || "失败"}`)
        .join(" | ");
    } else {
      proxyMsg.value = res.message || "代理连通性测试完成";
    }
  } catch (err) {
    proxyMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    proxyTesting.value = false;
  }
}
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- 1. Sending & Alerts -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <Bell class="w-4 h-4" />
        1. 发送与告警参数
      </h3>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">告警冷却时间（秒）</label>
          <input
            type="number"
            min="60"
            :value="getNum('alert_cooldown', 3600)"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNum('alert_cooldown', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">QQ 发送节流间隔（秒）</label>
          <input
            type="number"
            step="0.1"
            min="0"
            :value="getNum('qq_send_interval', 1.5)"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNum('qq_send_interval', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">OneBot 发送超时（秒）</label>
          <input
            type="number"
            min="5"
            :value="getNum('napcat_send_timeout_seconds', 45)"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNum('napcat_send_timeout_seconds', ($event.target as HTMLInputElement).value)"
          />
        </div>
      </div>
    </section>

    <!-- 2. AI Translation & Prompts -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Sparkles class="w-4 h-4" />
          2. AI 翻译、语音转写与提示词
        </h3>
        <div class="flex flex-wrap gap-2 text-[11px]">
          <span class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]">
            主用 Gemini Key：{{ store.envStatus?.GEMINI_PRIMARY_API_KEY ? "✓ 已配置" : "✗ 未配置" }}
          </span>
          <span class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]">
            备用 Gemini Key：{{ store.envStatus?.GEMINI_API_KEY ? "✓ 已配置" : "✗ 未配置" }}
          </span>
          <span class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]">
            智谱 Key：{{ store.envStatus?.ZHIPU_API_KEY ? "✓ 已配置" : "✗ 未配置" }}
          </span>
        </div>
      </div>

      <div class="flex flex-wrap gap-4">
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            :checked="store.config?.translate !== false"
            class="accent-[var(--skin-accent)]"
            @change="store.config && (store.config.translate = ($event.target as HTMLInputElement).checked)"
          />
          <span>开启 AI 自动翻译</span>
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            :checked="store.config?.enable_voice_transcription !== false"
            class="accent-[var(--skin-accent)]"
            @change="store.config && (store.config.enable_voice_transcription = ($event.target as HTMLInputElement).checked)"
          />
          <span>开启语音自动转写</span>
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            :checked="Boolean(store.config?.image_tagging)"
            class="accent-[var(--skin-accent)]"
            @change="store.config && (store.config.image_tagging = ($event.target as HTMLInputElement).checked)"
          />
          <span>开启图片自动打标</span>
        </label>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">Gemini 请求最小间隔（秒）</label>
          <input
            type="number"
            step="0.5"
            min="0"
            :value="getNum('gemini_min_interval', 7)"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNum('gemini_min_interval', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">AI 翻译超时时间（秒）</label>
          <input
            type="number"
            min="5"
            :value="getNum('translate_timeout', 30)"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNum('translate_timeout', ($event.target as HTMLInputElement).value)"
          />
        </div>
      </div>

      <div>
        <label class="block text-[11px] text-[var(--skin-muted)] mb-1">AI 拟人群聊人设系统提示词（定期核对成员年龄/期别/团名）</label>
        <textarea
          rows="4"
          :value="String(aiChat.system_prompt || '')"
          placeholder="填写群聊 AI 人设系统提示词..."
          class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] leading-relaxed"
          style="border-radius: var(--skin-radius-sm);"
          @input="setNested('napcat_ai_chat', 'system_prompt', ($event.target as HTMLTextAreaElement).value)"
        ></textarea>
      </div>
    </section>

    <!-- 3. Global Proxy -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <Globe class="w-4 h-4" />
        3. 全局网络代理
      </h3>
      <div class="flex flex-wrap gap-2">
        <input
          v-model="proxyVal"
          type="text"
          placeholder="http://127.0.0.1:7890 或 socks5://127.0.0.1:7891（留空表示直连）"
          class="flex-1 min-w-[240px] px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
          style="border-radius: var(--skin-radius-sm);"
        />
        <button
          type="button"
          class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-text)] disabled:opacity-50"
          style="border-radius: var(--skin-radius-sm);"
          :disabled="proxyTesting"
          @click="testProxy"
        >
          {{ proxyTesting ? "测试中..." : "测试代理连通性" }}
        </button>
      </div>
      <div v-if="proxyMsg" class="text-[11px] font-mono text-[var(--skin-accent)]">{{ proxyMsg }}</div>
    </section>

    <!-- 4. Archive & Daily Summary -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <Archive class="w-4 h-4" />
        4. 本地归档与每日摘要
      </h3>
      <div class="flex flex-wrap gap-4">
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            :checked="Boolean(archiveCfg.enabled)"
            class="accent-[var(--skin-accent)]"
            @change="setNested('archive', 'enabled', ($event.target as HTMLInputElement).checked)"
          />
          <span>开启消息本地归档</span>
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            :checked="archiveCfg.media !== false"
            class="accent-[var(--skin-accent)]"
            @change="setNested('archive', 'media', ($event.target as HTMLInputElement).checked)"
          />
          <span>同步下载图片/语音/视频媒体文件</span>
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            :checked="Boolean(dailySummary.enabled)"
            class="accent-[var(--skin-accent)]"
            @change="setNested('daily_summary', 'enabled', ($event.target as HTMLInputElement).checked)"
          />
          <span>开启每日汇总播报</span>
        </label>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">归档存储目录</label>
          <input
            type="text"
            :value="String(archiveCfg.dir || 'data/archive')"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNested('archive', 'dir', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">每日摘要推送整点（0-23）</label>
          <input
            type="number"
            min="0"
            max="23"
            :value="Number(dailySummary.hour ?? 23)"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNested('daily_summary', 'hour', Number(($event.target as HTMLInputElement).value))"
          />
        </div>
      </div>
    </section>

    <!-- 5. Web Service Settings -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <Server class="w-4 h-4" />
        5. 网页服务与会话配置
      </h3>
      <label class="inline-flex items-center gap-2 cursor-pointer">
        <input
          type="checkbox"
          :checked="webAdmin.enabled !== false"
          class="accent-[var(--skin-accent)]"
          @change="setNested('web_admin', 'enabled', ($event.target as HTMLInputElement).checked)"
        />
        <span>启用内置 Web 管理端与归档站</span>
      </label>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">监听地址</label>
          <input
            type="text"
            :value="String(webAdmin.host || '127.0.0.1')"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNested('web_admin', 'host', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">监听端口</label>
          <input
            type="number"
            min="1"
            max="65535"
            :value="Number(webAdmin.port ?? 46046)"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNested('web_admin', 'port', Number(($event.target as HTMLInputElement).value))"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">登录会话有效期（小时）</label>
          <input
            type="number"
            min="1"
            :value="Number(authCfg.session_hours ?? 12)"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNested('auth', 'session_hours', Number(($event.target as HTMLInputElement).value))"
          />
        </div>
      </div>
    </section>
  </div>
</template>
