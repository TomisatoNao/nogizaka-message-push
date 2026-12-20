<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import {
  Activity,
  RefreshCw,
  Power,
  Globe,
  Server,
  History,
  Eye,
  RotateCcw,
  KeyRound,
  Code2,
  ShieldAlert,
} from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

// 1. Service controls & manual poll
const sysMsg = ref("");
const sysBusy = ref(false);
const restartConfirmOpen = ref(false);

async function triggerPoll() {
  sysBusy.value = true;
  sysMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/poll", { method: "POST" });
    sysMsg.value = res.message || "已触发立即巡查";
    store.showToast(sysMsg.value);
  } catch (err) {
    sysMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    sysBusy.value = false;
  }
}

async function hotReload() {
  sysBusy.value = true;
  sysMsg.value = "";
  try {
    await apiRequest("/api/reload", { method: "POST" });
    sysMsg.value = "配置热重载已完成";
    store.showToast("配置热重载已完成");
    await store.loadOverview();
  } catch (err) {
    sysMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    sysBusy.value = false;
  }
}

async function confirmGracefulRestart() {
  restartConfirmOpen.value = false;
  sysBusy.value = true;
  sysMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/restart", { method: "POST" });
    sysMsg.value = res.message || "已触发服务优雅重启";
    store.showToast("已触发服务优雅重启");
  } catch (err) {
    sysMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    sysBusy.value = false;
  }
}

// 2. Global Proxy & Test (single source of truth)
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

// 3. Web Service Listener Config
function ensureSection(key: string): Record<string, unknown> {
  if (!store.config) return {};
  if (!store.config[key] || typeof store.config[key] !== "object" || Array.isArray(store.config[key])) {
    store.config[key] = {};
  }
  return store.config[key] as Record<string, unknown>;
}

function setNested(section: string, key: string, val: unknown) {
  ensureSection(section)[key] = val;
}

const webAdmin = computed(() => (store.config?.web_admin as Record<string, unknown>) ?? {});

// 4. Config History Snapshots
const historyList = ref<Array<{ name: string; mtime?: string }>>([]);
const historyLoading = ref(false);
const historyError = ref("");
const previewSnap = ref<{ name: string; content: string; diffText: string } | null>(null);

async function loadHistory() {
  historyLoading.value = true;
  historyError.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; items?: Array<{ name: string; mtime?: string }>; history?: Array<{ name: string; mtime?: string }> }>(
      "/api/config/history",
    );
    historyList.value = res.items ?? res.history ?? [];
  } catch (err) {
    historyError.value = err instanceof Error ? err.message : "加载配置快照失败";
    historyList.value = [];
  } finally {
    historyLoading.value = false;
  }
}

async function viewSnapshot(name: string) {
  sysBusy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; name: string; content?: string; preview?: unknown }>(
      `/api/config/history?name=${encodeURIComponent(name)}`,
    );
    previewSnap.value = {
      name: res.name || name,
      content: res.content || "",
      diffText: res.preview ? JSON.stringify(res.preview, null, 2) : "",
    };
  } catch (err) {
    sysMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    sysBusy.value = false;
  }
}

// 5. Generic .env Writer + Raw JSON Editor & Plaintext Reveal
const secretKey = ref("");
const secretVal = ref("");
const secretMsg = ref("");
const secretBusy = ref(false);

async function writeSecret() {
  if (!secretKey.value.trim() || !secretVal.value.trim()) {
    secretMsg.value = "请填写环境变量名和凭证值";
    return;
  }
  secretBusy.value = true;
  secretMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; revision?: string; updated?: string[] }>("/api/secrets", {
      method: "POST",
      body: {
        values: { [secretKey.value.trim()]: secretVal.value.trim() },
        expected_revision: store.revision || undefined,
      },
    });
    if (res.revision) store.revision = res.revision;
    secretVal.value = "";
    secretMsg.value = `已安全写入 .env（${(res.updated ?? [secretKey.value]).join(", ")}）并热重载`;
    store.showToast("环境变量已安全写入");
  } catch (err) {
    secretMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    secretBusy.value = false;
  }
}

const showRawJson = ref(false);
const rawJsonText = ref("");
const rawJsonRevealed = ref(false);
const rawJsonError = ref("");

function openRawJsonEditor() {
  showRawJson.value = !showRawJson.value;
  rawJsonError.value = "";
  rawJsonRevealed.value = false;
  if (showRawJson.value) {
    rawJsonText.value = JSON.stringify(store.config ?? {}, null, 2);
  }
}

function applyRawJsonDraft() {
  rawJsonError.value = "";
  try {
    const parsed = JSON.parse(rawJsonText.value) as Record<string, unknown>;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      rawJsonError.value = "顶层配置必须是 JSON 对象";
      return;
    }
    store.config = parsed;
    store.showToast("原始 JSON 已应用到草稿（请点击底部保存提交）");
  } catch (err) {
    rawJsonError.value = `JSON 语法错误：${err instanceof Error ? err.message : String(err)}`;
  }
}

const toolsConfirmDialog = ref<{
  title: string;
  message: string;
  confirmLabel: string;
  danger?: boolean;
  onConfirm: () => void | Promise<void>;
} | null>(null);

function revealPlaintextConfig() {
  toolsConfirmDialog.value = {
    title: "高危操作二次确认 · 查看明文配置",
    message: "即将向服务器请求包含明文敏感字段的原始配置，并记录审计日志。请确保当前屏幕无旁人窥视，是否继续？",
    confirmLabel: "确认查看明文",
    danger: true,
    onConfirm: async () => {
      toolsConfirmDialog.value = null;
      sysBusy.value = true;
      rawJsonError.value = "";
      try {
        const res = await apiRequest<{ ok: boolean; config?: Record<string, unknown> }>("/api/config/reveal", {
          method: "POST",
          body: {},
        });
        if (res.config) {
          rawJsonText.value = JSON.stringify(res.config, null, 2);
          rawJsonRevealed.value = true;
          store.showToast("已加载明文配置（已记录审计日志）");
        }
      } catch (err) {
        rawJsonError.value = err instanceof Error ? err.message : String(err);
      } finally {
        sysBusy.value = false;
      }
    },
  };
}

function restoreSnapshot(name: string) {
  toolsConfirmDialog.value = {
    title: "确认回滚历史配置快照",
    message: `确认将系统配置回滚恢复到历史快照「${name}」并立即热重载吗？`,
    confirmLabel: "确认回滚",
    danger: true,
    onConfirm: async () => {
      toolsConfirmDialog.value = null;
      sysBusy.value = true;
      try {
        const res = await apiRequest<{ ok: boolean; revision?: string; restored?: string }>("/api/config/restore", {
          method: "POST",
          body: {
            name,
            expected_revision: store.revision || undefined,
          },
        });
        if (res.revision) store.revision = res.revision;
        previewSnap.value = null;
        sysMsg.value = `已恢复历史快照 ${res.restored || name} 并重载`;
        store.showToast(sysMsg.value);
        await store.loadOverview();
      } catch (err) {
        sysMsg.value = err instanceof Error ? err.message : String(err);
      } finally {
        sysBusy.value = false;
      }
    },
  };
}

onMounted(() => {
  void loadHistory();
});
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- 1. Service Controls & Manual Poll -->
    <section
      class="px-4 py-3 border border-[var(--skin-border)] bg-[var(--skin-surface)] flex flex-wrap items-center justify-between gap-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex items-center gap-2 min-w-0">
        <Activity class="w-4 h-4 text-[var(--skin-accent)] shrink-0" />
        <span class="font-semibold">服务控制与巡查</span>
        <span v-if="sysMsg" class="font-mono text-[11px] text-[var(--skin-accent)] truncate">· {{ sysMsg }}</span>
      </div>
      <div class="grid grid-cols-3 gap-1.5 w-full sm:w-auto sm:flex sm:items-center sm:gap-2">
        <button
          type="button"
          class="min-w-0 inline-flex items-center justify-center gap-0.5 sm:gap-1 px-1 sm:px-3 py-1.5 text-[11px] sm:text-xs whitespace-nowrap overflow-hidden text-white font-medium disabled:opacity-50"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
          :disabled="sysBusy"
          @click="triggerPoll"
        >
          <RefreshCw class="hidden min-[360px]:inline w-3 h-3 sm:w-3.5 sm:h-3.5 shrink-0" />
          <span class="truncate">立即触发巡查</span>
        </button>
        <button
          type="button"
          class="min-w-0 inline-flex items-center justify-center gap-0.5 sm:gap-1 px-1 sm:px-3 py-1.5 text-[11px] sm:text-xs whitespace-nowrap overflow-hidden border border-[var(--skin-border)] bg-[var(--skin-surface-2)] disabled:opacity-50"
          style="border-radius: var(--skin-radius-sm);"
          :disabled="sysBusy"
          @click="hotReload"
        >
          <RefreshCw class="hidden min-[360px]:inline w-3 h-3 sm:w-3.5 sm:h-3.5 shrink-0" />
          <span class="truncate">热重载配置</span>
        </button>
        <button
          type="button"
          class="min-w-0 inline-flex items-center justify-center gap-0.5 sm:gap-1 px-1 sm:px-3 py-1.5 text-[11px] sm:text-xs whitespace-nowrap overflow-hidden border border-rose-500/40 text-rose-500 bg-rose-500/10 disabled:opacity-50"
          style="border-radius: var(--skin-radius-sm);"
          :disabled="sysBusy"
          @click="restartConfirmOpen = true"
        >
          <Power class="hidden min-[360px]:inline w-3 h-3 sm:w-3.5 sm:h-3.5 shrink-0" />
          <span class="truncate">优雅重启服务</span>
        </button>
      </div>
    </section>

    <!-- 2. Global Proxy & Web Listener -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Globe class="w-4 h-4" />
          全局网络代理与连通性测试
        </h3>
        <div class="flex flex-wrap gap-2">
          <input
            v-model="proxyVal"
            type="text"
            placeholder="http://127.0.0.1:7890 或 socks5://127.0.0.1:7891（留空表示直连）"
            class="flex-1 min-w-[200px] px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
          <button
            type="button"
            class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-text)] disabled:opacity-50 shrink-0"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="proxyTesting"
            @click="testProxy"
          >
            {{ proxyTesting ? "测试中..." : "测试代理连通性" }}
          </button>
        </div>
        <div v-if="proxyMsg" class="text-[11px] font-mono text-[var(--skin-accent)] break-all">{{ proxyMsg }}</div>
      </section>

      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <Server class="w-4 h-4" />
            网页服务监听配置
          </h3>
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              :checked="webAdmin.enabled !== false"
              class="accent-[var(--skin-accent)]"
              @change="setNested('web_admin', 'enabled', ($event.target as HTMLInputElement).checked)"
            />
            <span>启用内置 Web 端</span>
          </label>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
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
        </div>
      </section>
    </div>

    <!-- 3. Config History Snapshots & Generic .env Writer -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between">
          <h3 class="text-sm font-semibold flex items-center gap-1.5">
            <History class="w-4 h-4" />
            配置历史快照与一键恢复（{{ historyList.length }}）
          </h3>
          <button type="button" class="px-2 py-0.5 border border-[var(--skin-border)]" @click="loadHistory">刷新</button>
        </div>
        <div class="space-y-1.5 max-h-56 overflow-y-auto">
          <div
            v-for="h in historyList.slice(0, 12)"
            :key="h.name"
            class="px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2 font-mono text-[11px]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <span class="truncate">{{ h.name }}</span>
            <div class="flex items-center gap-1.5 shrink-0">
              <span class="text-[var(--skin-muted)] hidden sm:inline">{{ h.mtime || "" }}</span>
              <button type="button" class="inline-flex items-center gap-0.5 px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]" @click="viewSnapshot(h.name)">
                <Eye class="w-3 h-3" />
                <span>差异</span>
              </button>
              <button type="button" class="inline-flex items-center gap-0.5 px-2 py-0.5 border border-amber-500/40 text-amber-500 bg-[var(--skin-surface)]" @click="restoreSnapshot(h.name)">
                <RotateCcw class="w-3 h-3" />
                <span>恢复</span>
              </button>
            </div>
          </div>
          <div v-if="historyError" class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-500 flex items-center justify-between gap-2">
            <span>{{ historyError }}</span>
            <button type="button" class="underline shrink-0" @click="loadHistory">重试</button>
          </div>
          <div v-else-if="historyLoading && !historyList.length" class="text-[var(--skin-muted)] py-3">正在加载历史快照...</div>
          <div v-else-if="!historyList.length" class="text-[var(--skin-muted)] py-3">暂无历史快照</div>
        </div>

        <div v-if="previewSnap" class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2" style="border-radius: var(--skin-radius-sm);">
          <div class="flex items-center justify-between">
            <span class="font-mono font-semibold">快照预览：{{ previewSnap.name }}</span>
            <div class="flex gap-1.5">
              <button
                type="button"
                class="px-2.5 py-0.5 text-white"
                style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
                @click="restoreSnapshot(previewSnap.name)"
              >
                确认恢复此快照
              </button>
              <button type="button" class="px-2 py-0.5 border border-[var(--skin-border)]" @click="previewSnap = null">关闭</button>
            </div>
          </div>
          <pre class="max-h-40 overflow-y-auto text-[10px] font-mono text-[var(--skin-muted)] whitespace-pre-wrap break-all">{{ previewSnap.diffText || previewSnap.content }}</pre>
        </div>
      </section>

      <section
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <KeyRound class="w-4 h-4" />
          通用环境变量写入（.env）
        </h3>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <input
            v-model="secretKey"
            type="text"
            autocomplete="off"
            placeholder="环境变量名，如 CUSTOM_SECRET"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
          <input
            v-model="secretVal"
            type="password"
            autocomplete="off"
            placeholder="新凭证值（只上行不回显）"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
        </div>
        <div class="flex items-center justify-between gap-2">
          <span class="text-[11px] text-[var(--skin-muted)] truncate">
            {{ secretMsg || "账号凭证请在「监控 → 账号与成员」管理，AI 密钥请在「模型」管理" }}
          </span>
          <button
            type="button"
            class="px-3.5 py-1.5 text-white font-medium shrink-0 disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="secretBusy"
            @click="writeSecret"
          >
            {{ secretBusy ? "写入中..." : "安全写入" }}
          </button>
        </div>
      </section>
    </div>

    <!-- 4. Advanced Raw JSON Config Editor + Plaintext Reveal -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Code2 class="w-4 h-4" />
          高级原始 JSON 配置编辑器
        </h3>
        <button
          type="button"
          class="px-3 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
          @click="openRawJsonEditor"
        >
          {{ showRawJson ? "收起 JSON 编辑器" : "展开 JSON 编辑器" }}
        </button>
      </div>

      <div v-if="showRawJson" class="space-y-2.5">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <span class="text-[11px] text-[var(--skin-muted)]">
            {{ rawJsonRevealed ? "⚠ 当前展示明文敏感配置，请勿截屏外泄" : "当前为脱敏后的 config.json 草稿" }}
          </span>
          <div class="flex flex-wrap gap-1.5">
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2.5 py-1 border border-amber-500/40 text-amber-500 bg-amber-500/10"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="sysBusy"
              @click="revealPlaintextConfig"
            >
              <ShieldAlert class="w-3.5 h-3.5" />
              <span>二次确认查看明文</span>
            </button>
            <button
              type="button"
              class="px-3 py-1 text-white font-medium"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              @click="applyRawJsonDraft"
            >
              校验并应用到草稿
            </button>
          </div>
        </div>
        <div v-if="rawJsonError" class="text-[11px] font-mono text-rose-500">{{ rawJsonError }}</div>
        <textarea
          v-model="rawJsonText"
          rows="12"
          spellcheck="false"
          class="w-full p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[11px] leading-relaxed"
          style="border-radius: var(--skin-radius-sm);"
        ></textarea>
      </div>
    </section>

    <!-- Graceful Restart Confirm Modal -->
    <Teleport to="body">
      <div
        v-if="restartConfirmOpen"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="restartConfirmOpen = false"
      >
        <div
          class="w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-semibold text-sm">
            确认执行服务优雅重启
          </div>
          <div class="p-5 leading-relaxed">
            重启期间消息抓取与推送将短暂中断数秒，确认立即执行优雅重启吗？
          </div>
          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="restartConfirmOpen = false"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium"
              style="background: #dc2626; border-radius: var(--skin-radius-sm);"
              @click="confirmGracefulRestart"
            >
              确认重启
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Styled Confirm Modal (Plaintext Reveal / Snapshot Restore) -->
    <Teleport to="body">
      <div
        v-if="toolsConfirmDialog"
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-[2px]"
        @click.self="toolsConfirmDialog = null"
      >
        <div
          class="w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-semibold text-sm">
            {{ toolsConfirmDialog.title }}
          </div>
          <div class="p-5 leading-relaxed">
            {{ toolsConfirmDialog.message }}
          </div>
          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="toolsConfirmDialog = null"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium"
              :style="{
                background: toolsConfirmDialog.danger ? '#dc2626' : 'var(--skin-accent)',
                borderRadius: 'var(--skin-radius-sm)',
              }"
              @click="toolsConfirmDialog.onConfirm()"
            >
              {{ toolsConfirmDialog.confirmLabel }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
