<script setup lang="ts">
import { onMounted, ref } from "vue";
import { Send, RefreshCw, History, Link2 } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";

const opMsg = ref("");
const opBusy = ref(false);
const socialUrl = ref("");
const parsedPreview = ref<string>("");
const historyList = ref<Array<{ name: string; mtime?: string }>>([]);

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

async function sendTestPush() {
  opBusy.value = true;
  opMsg.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/test_push", {
      method: "POST",
      body: { message: "Sakamichi Vue 3 V2 测试推送" },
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
  try {
    const res = await apiRequest<{ ok: boolean; title?: string; author?: string; text?: string }>(
      "/api/social/parse_post",
      { method: "POST", body: { url: socialUrl.value.trim() } },
    );
    parsedPreview.value = `${res.author || ""} ${res.title || res.text || "解析成功"}`.trim();
  } catch (err) {
    parsedPreview.value = err instanceof Error ? err.message : String(err);
  } finally {
    opBusy.value = false;
  }
}

async function loadHistory() {
  try {
    const res = await apiRequest<{ ok: boolean; items?: Array<{ name: string; mtime?: string }>; history?: Array<{ name: string; mtime?: string }> }>(
      "/api/config/history",
    );
    historyList.value = res.items ?? res.history ?? [];
  } catch {
    historyList.value = [];
  }
}

onMounted(() => {
  loadHistory();
});
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Quick Actions -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] flex flex-wrap items-center justify-between gap-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center gap-2">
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
        <button
          type="button"
          class="inline-flex items-center gap-1.5 px-3.5 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] disabled:opacity-50"
          style="border-radius: var(--skin-radius-sm);"
          :disabled="opBusy"
          @click="sendTestPush"
        >
          <Send class="w-3.5 h-3.5" />
          <span>发送测试推送</span>
        </button>
      </div>
      <span v-if="opMsg" class="font-mono text-[var(--skin-muted)]">{{ opMsg }}</span>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <!-- Social Manual Parse -->
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Link2 class="w-4 h-4" />
          社媒单链接解析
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
        <div v-if="parsedPreview" class="p-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]">
          {{ parsedPreview }}
        </div>
      </div>

      <!-- Config History -->
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <History class="w-4 h-4" />
          配置历史快照（{{ historyList.length }}）
        </h3>
        <div class="space-y-1.5 max-h-44 overflow-y-auto">
          <div
            v-for="h in historyList.slice(0, 8)"
            :key="h.name"
            class="px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-between font-mono text-[11px]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <span class="truncate">{{ h.name }}</span>
            <span class="text-[var(--skin-muted)] shrink-0">{{ h.mtime || "" }}</span>
          </div>
          <div v-if="!historyList.length" class="text-[var(--skin-muted)] py-3">暂无历史快照</div>
        </div>
      </div>
    </div>
  </div>
</template>
