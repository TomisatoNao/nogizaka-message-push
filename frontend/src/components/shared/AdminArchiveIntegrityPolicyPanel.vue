<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Archive, ShieldCheck } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

const integrityOverview = ref<Record<string, unknown> | null>(null);
const integrityLoading = ref(true);
const integrityBusy = ref(false);
const integrityError = ref("");

const INTEGRITY_CHECK_LABELS: Record<string, string> = {
  dirty_marker: "消息索引状态标记",
  message_json_scan: "消息 JSON 结构与本地媒体引用",
  archive_db_quick_check: "消息数据库 quick_check",
  message_index_comparison: "消息 JSON 与数据库索引对照",
  blog_db_quick_check: "博客数据库 quick_check",
  blog_media_references: "博客图片本地文件引用",
  integrity_worker: "完整性检查进程",
};

async function loadIntegrity() {
  integrityLoading.value = true;
  integrityError.value = "";
  try {
    const res = await apiRequest<Record<string, unknown>>("/api/archive/integrity");
    integrityOverview.value = res;
  } catch (err) {
    integrityError.value = err instanceof Error ? err.message : "加载完整性检查结果失败";
    integrityOverview.value = null;
  } finally {
    integrityLoading.value = false;
  }
}

async function startIntegrityCheck() {
  integrityBusy.value = true;
  integrityError.value = "";
  try {
    await apiRequest("/api/archive/integrity/check", { method: "POST", body: {} });
    store.showToast("已启动归档完整性只读检查");
    await loadIntegrity();
  } catch (err) {
    integrityError.value = err instanceof Error ? err.message : String(err);
  } finally {
    integrityBusy.value = false;
  }
}

const integrityChecks = computed(() => {
  const report = (integrityOverview.value?.latest_report ?? integrityOverview.value?.report) as Record<string, unknown> | undefined;
  const checks = report?.checks;
  if (Array.isArray(checks)) {
    return checks
      .filter((v): v is Record<string, unknown> => Boolean(v && typeof v === "object"))
      .map((v, idx) => {
        const code = String(v.code || v.name || idx);
        const checked = Number(v.checked ?? v.checked_count ?? v.total ?? 0);
        const invalid = Number(v.invalid ?? v.invalid_count ?? v.missing ?? v.issue_count ?? 0);
        return {
          code,
          name: INTEGRITY_CHECK_LABELS[code] || String(v.label || v.title || code),
          status: String(v.status || "healthy"),
          checked,
          invalid,
        };
      });
  }
  if (checks && typeof checks === "object") {
    return Object.entries(checks as Record<string, Record<string, unknown>>).map(([k, v]) => ({
      code: k,
      name: INTEGRITY_CHECK_LABELS[k] || String(v?.label || k),
      status: String(v?.status || "healthy"),
      checked: Number(v?.checked ?? 0),
      invalid: Number(v?.invalid ?? 0),
    }));
  }
  return [];
});

// Archive & Daily Summary Strategy (single source of truth; aligns with backend archive_enabled=False)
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

const archiveCfg = computed(() => (store.config?.archive as Record<string, unknown>) ?? {});
const dailySummary = computed(() => (store.config?.daily_summary as Record<string, unknown>) ?? {});

onMounted(() => {
  void loadIntegrity();
});
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Structured Archive Integrity Self-Check -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <ShieldCheck class="w-4 h-4" />
          归档完整性只读检查
        </h3>
        <div class="flex gap-1.5">
          <button
            type="button"
            class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="loadIntegrity"
          >
            刷新结果
          </button>
          <button
            type="button"
            class="px-3 py-1 text-white font-medium disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="integrityBusy"
            @click="startIntegrityCheck"
          >
            {{ integrityBusy ? "检查中..." : "开始只读检查" }}
          </button>
        </div>
      </div>

      <div v-if="integrityError" class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-400">
        {{ integrityError }}
      </div>

      <div v-if="integrityChecks.length" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
        <div
          v-for="chk in integrityChecks"
          :key="chk.name"
          class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-1"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="font-medium truncate">{{ chk.name }}</div>
          <div class="font-mono text-[11px]" :class="chk.invalid > 0 ? 'text-amber-700 dark:text-amber-400' : 'text-emerald-700 dark:text-emerald-400'">
            已检 {{ chk.checked }} · 异常 {{ chk.invalid }}
          </div>
        </div>
      </div>
      <div v-else-if="integrityLoading" class="text-[var(--skin-muted)] py-4 text-center">
        正在加载归档完整性检查结果...
      </div>
      <div v-else class="text-[var(--skin-muted)] py-4 text-center">
        尚未执行过归档完整性检查，点击右上角「开始只读检查」即可扫描数据库与媒体索引。
      </div>
    </section>

    <!-- Local Archive & Daily Summary Strategy -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Archive class="w-4 h-4" />
          本地归档与每日汇总策略
        </h3>
        <span class="text-[11px] text-[var(--skin-muted)]">修改后由底部保存栏生效</span>
      </div>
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
  </div>
</template>
