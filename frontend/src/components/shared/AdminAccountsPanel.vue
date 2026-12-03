<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { KeyRound, Sparkles, ShieldCheck } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

const accountEntries = computed(() => {
  const raw = store.config?.accounts;
  if (!raw || typeof raw !== "object") return [];
  return Object.entries(raw as Record<string, Record<string, unknown>>).map(([name, info]) => ({
    name,
    group: String(info?.group || info?.type || "account"),
    tokenEnv: String(info?.token_env || `${name.toUpperCase()}_TOKEN`),
  }));
});

// Write-only secret writer (values never echoed back)
const secretKey = ref("");
const secretVal = ref("");
const secretAccount = ref("");
const secretMsg = ref("");
const secretBusy = ref(false);

// Smart parse helper
const rawPaste = ref("");
const parseMsg = ref("");

// IG session status
const igStatus = ref<string>("未检测");
const igBusy = ref(false);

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
        account: secretAccount.value || undefined,
        expected_revision: store.revision || undefined,
      },
    });
    if (res.revision) store.revision = res.revision;
    secretVal.value = "";
    secretMsg.value = `已安全写入 .env（${(res.updated ?? [secretKey.value]).join(", ")}）并热重载`;
  } catch (err) {
    secretMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    secretBusy.value = false;
  }
}

async function runSmartParse() {
  if (!rawPaste.value.trim()) return;
  parseMsg.value = "解析中...";
  try {
    const res = await apiRequest<{ ok: boolean; token?: string; cookie?: string; parsed?: Record<string, string> }>(
      "/api/accounts/smart_parse",
      { method: "POST", body: { text: rawPaste.value } },
    );
    const token = res.token || res.parsed?.token;
    if (token) {
      secretVal.value = token;
      parseMsg.value = "已提取凭证并填入下方写入框（不会明文回显到配置）";
    } else {
      parseMsg.value = "未识别到标准 Token，请手动填入";
    }
  } catch (err) {
    parseMsg.value = err instanceof Error ? err.message : String(err);
  }
}

async function checkIgSession() {
  igBusy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; valid?: boolean; message?: string; status?: string }>(
      "/api/social/ig_session/status",
    );
    igStatus.value = res.message || res.status || (res.valid ? "有效" : "未配置");
  } catch {
    igStatus.value = "状态不可用";
  } finally {
    igBusy.value = false;
  }
}

onMounted(() => {
  checkIgSession();
});
</script>

<template>
  <div class="space-y-6 text-xs">
    <!-- Account Pool -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex items-center justify-between">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <ShieldCheck class="w-4 h-4" />
          账号池（{{ accountEntries.length }}）
        </h3>
        <span class="font-mono text-[11px] text-[var(--skin-muted)]">凭证仅存 .env，绝不回显</span>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        <div
          v-for="acc in accountEntries"
          :key="acc.name"
          class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="min-w-0">
            <div class="font-semibold truncate">{{ acc.name }}</div>
            <div class="font-mono text-[10px] text-[var(--skin-muted)] truncate">{{ acc.tokenEnv }}</div>
          </div>
          <button
            type="button"
            class="px-2 py-1 border border-[var(--skin-border)] hover:opacity-80 shrink-0"
            style="border-radius: var(--skin-radius-sm);"
            @click="secretKey = acc.tokenEnv; secretAccount = acc.name"
          >
            续期
          </button>
        </div>
        <div v-if="!accountEntries.length" class="text-[var(--skin-muted)] py-4">暂无已配置账号</div>
      </div>
    </div>

    <!-- Write-Only Secrets + Smart Parse -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <KeyRound class="w-4 h-4" />
          凭证写入（只上行至 .env）
        </h3>
        <div class="space-y-2">
          <input
            v-model="secretKey"
            type="text"
            placeholder="环境变量名，如 NOGI_TOKEN / GEMINI_API_KEY"
            class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
          <input
            v-model="secretVal"
            type="password"
            placeholder="新凭证值（提交后立即清空输入框）"
            class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
          />
          <div class="flex items-center justify-between gap-2 pt-1">
            <span class="text-[11px] text-[var(--skin-muted)] truncate">{{ secretMsg }}</span>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium shrink-0 disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="secretBusy"
              @click="writeSecret"
            >
              {{ secretBusy ? "写入中..." : "安全写入" }}
            </button>
          </div>
        </div>
      </div>

      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
        style="border-radius: var(--skin-radius);"
      >
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Sparkles class="w-4 h-4" />
          抓包文本智能解析 & IG 会话
        </h3>
        <textarea
          v-model="rawPaste"
          rows="3"
          placeholder="粘贴抓包 Header / curl 文本，自动提取 Token..."
          class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[11px]"
          style="border-radius: var(--skin-radius-sm);"
        ></textarea>
        <div class="flex items-center justify-between gap-2">
          <span class="text-[11px] text-[var(--skin-muted)] truncate">{{ parseMsg }}</span>
          <button
            type="button"
            class="px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] shrink-0"
            style="border-radius: var(--skin-radius-sm);"
            @click="runSmartParse"
          >
            智能解析
          </button>
        </div>
        <div class="pt-2 border-t border-[var(--skin-border)] flex items-center justify-between">
          <span class="text-[var(--skin-muted)]">Instagram Cookie 状态：<strong class="text-[var(--skin-text)]">{{ igStatus }}</strong></span>
          <button
            type="button"
            class="px-2.5 py-1 border border-[var(--skin-border)]"
            style="border-radius: var(--skin-radius-sm);"
            :disabled="igBusy"
            @click="checkIgSession"
          >
            检测
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
