<script setup lang="ts">
import { onMounted } from "vue";
import SkinSlot from "@/skins/SkinSlot.vue";
import { useAdminStore } from "@/core/stores/admin";
import { useSkinStore } from "@/core/stores/skin";

const adminStore = useAdminStore();
const skinStore = useSkinStore();

onMounted(async () => {
  await skinStore.setSurface("admin");
  await adminStore.loadOverview();
});
</script>

<template>
  <SkinSlot name="AdminShell">
    <section class="space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="text-lg font-semibold">管理后台总览（V2 灰度内核）</h2>
          <p class="text-xs text-[var(--skin-muted)] mt-1">
            管理端与归档站独立记忆皮肤偏好（默认工作台 D），右上角可随时切换。
          </p>
        </div>
        <button
          type="button"
          class="px-3 py-1.5 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
          @click="adminStore.loadOverview()"
        >
          重新检测
        </button>
      </div>

      <div v-if="adminStore.loading" class="text-xs text-[var(--skin-muted)]">正在获取运行状态...</div>
      <div v-else-if="adminStore.error" class="text-xs text-red-500">获取失败：{{ adminStore.error }}</div>
      <div v-else class="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
          style="border-radius: var(--skin-radius);"
        >
          <div class="text-xs text-[var(--skin-muted)]">健康探针</div>
          <div class="text-xl font-bold font-mono mt-1">
            {{ adminStore.health?.startup_state ?? adminStore.health?.status ?? "UNKNOWN" }}
          </div>
        </div>
        <div
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
          style="border-radius: var(--skin-radius);"
        >
          <div class="text-xs text-[var(--skin-muted)]">运行版本</div>
          <div class="text-xl font-bold font-mono mt-1">{{ adminStore.health?.version ?? "local" }}</div>
        </div>
        <div
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
          style="border-radius: var(--skin-radius);"
        >
          <div class="text-xs text-[var(--skin-muted)]">配置修订号</div>
          <div class="text-sm font-mono mt-2 truncate">{{ adminStore.revision || "需管理员登录读取" }}</div>
        </div>
      </div>
    </section>
  </SkinSlot>
</template>
