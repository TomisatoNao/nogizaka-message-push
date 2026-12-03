<script setup lang="ts">
import { onMounted, ref } from "vue";
import { Send, RefreshCw, History, Link2, Eye, RotateCcw, Code2, ShieldAlert } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

const opMsg = ref("");
const opBusy = ref(false);
const socialUrl = ref("");
const parsedPost = ref<Record<string, unknown> | null>(null);
const parsedPreview = ref<string>("");
const selectedChannelIds = ref<string[]>([]);
const historyList = ref<Array<{ name: string; mtime?: string }>>([]);
const historyLoading = ref(false);
const historyError = ref("");
const previewSnap = ref<{ name: string; content: string; diffText: string } | null>(null);

// Raw JSON Config Editor & Secondary Confirmation Plaintext Reveal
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
      opBusy.value = true;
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
        opBusy.value = false;
      }
    },
  };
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

async function triggerPoll() {
  opBusy.value = true;
  opMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/poll", { method: "POST" });
    opMsg.value = res.message || "已触发立即巡查";
  } catch (err) {
    opMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    opBusy.value = false;
  }
}

// A13: Real /api/test_push payload ({ channel, target, text })
const testChannel = ref<"napcat" | "qq_official" | "telegram">("napcat");
const testTarget = ref("");
const testText = ref("这是来自 Sakamichi WebUI V2 的测试推送。");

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
    opMsg.value = "请先填写测试推送目标（如群号 / OpenID / Chat ID）";
    return;
  }
  opBusy.value = true;
  opMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/test_push", {
      method: "POST",
      body: {
        channel: testChannel.value,
        target: testTarget.value.trim(),
        text: testText.value.trim() || "这是来自 Sakamichi WebUI V2 的测试推送。",
      },
    });
    opMsg.value = res.message || "测试推送已发送";
  } catch (err) {
    opMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    opBusy.value = false;
  }
}

async function parseSocialLink() {
  if (!socialUrl.value.trim()) return;
  opBusy.value = true;
  parsedPreview.value = "";
  parsedPost.value = null;
  try {
    const res = await apiRequest<Record<string, unknown>>(
      "/api/social/parse_post",
      { method: "POST", body: { url: socialUrl.value.trim() } },
    );
    parsedPost.value = res;
    parsedPreview.value = `${res.author || ""} ${res.title || res.text || "解析成功"}`.trim();
  } catch (err) {
    parsedPreview.value = err instanceof Error ? err.message : String(err);
  } finally {
    opBusy.value = false;
  }
}

function toggleTargetChannel(id: string) {
  if (selectedChannelIds.value.includes(id)) {
    selectedChannelIds.value = selectedChannelIds.value.filter((x) => x !== id);
  } else {
    selectedChannelIds.value = [...selectedChannelIds.value, id];
  }
}

async function manualPushSocial() {
  if (!parsedPost.value) return;
  opBusy.value = true;
  opMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/social/manual_push", {
      method: "POST",
      body: {
        url: socialUrl.value.trim(),
        post: parsedPost.value,
        targets: selectedChannelIds.value.length ? selectedChannelIds.value : undefined,
      },
    });
    opMsg.value = res.message || "社媒内容已手动推送";
    store.showToast(opMsg.value);
  } catch (err) {
    opMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    opBusy.value = false;
  }
}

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
  opBusy.value = true;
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
    opMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    opBusy.value = false;
  }
}

function restoreSnapshot(name: string) {
  toolsConfirmDialog.value = {
    title: "确认回滚历史配置快照",
    message: `确认将系统配置回滚恢复到历史快照「${name}」并立即热重载吗？`,
    confirmLabel: "确认回滚",
    danger: true,
    onConfirm: async () => {
      toolsConfirmDialog.value = null;
      opBusy.value = true;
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
        opMsg.value = `已恢复历史快照 ${res.restored || name} 并重载`;
        store.showToast(opMsg.value);
        await store.loadOverview();
      } catch (err) {
        opMsg.value = err instanceof Error ? err.message : String(err);
      } finally {
        opBusy.value = false;
      }
    },
  };
}

onMounted(() => {
  loadHistory();
});
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Quick Actions & Custom Test Push (A13) -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          class="inline-flex items-center gap-1.5 px-3.5 py-2 text-white font-medium disabled:opacity-50"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
          :disabled="opBusy"
          @click="triggerPoll"
        >
          <RefreshCw class="w-3.5 h-3.5" />
          <span>立即触发巡查</span>
        </button>
        <span v-if="opMsg" class="font-mono text-[var(--skin-accent)]">{{ opMsg }}</span>
      </div>

      <div class="flex flex-wrap items-center gap-2 pt-2 border-t border-[var(--skin-border)]">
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
          class="w-44 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
          style="border-radius: var(--skin-radius-sm);"
        />
        <input
          v-model="testText"
          type="text"
          placeholder="测试推送文案..."
          class="flex-1 min-w-[160px] px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
        />
        <button
          type="button"
          class="inline-flex items-center gap-1.5 px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] shrink-0 disabled:opacity-50"
          style="border-radius: var(--skin-radius-sm);"
          :disabled="opBusy"
          @click="sendTestPush"
        >
          <Send class="w-3.5 h-3.5" />
          <span>发送测试推送</span>
        </button>
      </div>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <!-- Social Manual Parse + Push -->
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
            class="flex-1 min-w-0 px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
          <button
            type="button"
            class="px-3.5 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] shrink-0"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="opBusy"
            @click="parseSocialLink"
          >
            解析
          </button>
        </div>
        <div v-if="parsedPreview" class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2.5" style="border-radius: var(--skin-radius-sm);">
          <div class="text-[var(--skin-text)]">{{ parsedPreview }}</div>
          <div v-if="parsedPost && store.channels.length" class="space-y-1.5 pt-2 border-t border-[var(--skin-border)]">
            <div class="text-[11px] text-[var(--skin-muted)]">选择推送通道（不选则默认全部已启用通道）：</div>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="ch in store.channels"
                :key="ch.id"
                type="button"
                class="px-2 py-0.5 border text-[11px]"
                style="border-radius: var(--skin-radius-sm);"
                :class="selectedChannelIds.includes(ch.id) ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)]'"
                @click="toggleTargetChannel(ch.id)"
              >
                {{ ch.name }}
              </button>
            </div>
            <button
              type="button"
              class="inline-flex items-center gap-1 px-3 py-1.5 text-white font-medium disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="opBusy"
              @click="manualPushSocial"
            >
              <Send class="w-3 h-3" />
              <span>手动推送选中通道</span>
            </button>
          </div>
        </div>
      </div>

      <!-- Config History Diff & Restore -->
      <div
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

        <!-- Diff Preview Box -->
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
      </div>
    </div>

    <!-- Advanced Raw JSON Config Editor + Plaintext Reveal -->
    <div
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
              :disabled="opBusy"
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
    </div>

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
