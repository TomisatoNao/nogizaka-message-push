<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import SkinSlot from "@/skins/SkinSlot.vue";
import SubFilterModal from "@/components/shared/SubFilterModal.vue";
import AdminChannelDialog from "@/components/shared/AdminChannelDialog.vue";
import AdminChannelsManager from "@/components/shared/AdminChannelsManager.vue";
import AdminSaveBar from "@/components/shared/AdminSaveBar.vue";
import ThemeManagerPanel from "@/components/shared/ThemeManagerPanel.vue";
import AdminAccountsPanel from "@/components/shared/AdminAccountsPanel.vue";
import AdminScheduleAiPanel from "@/components/shared/AdminScheduleAiPanel.vue";
import AdminSystemSettingsPanel from "@/components/shared/AdminSystemSettingsPanel.vue";
import AdminToolsPanel from "@/components/shared/AdminToolsPanel.vue";
import AdminLogsSystemPanel from "@/components/shared/AdminLogsSystemPanel.vue";
import AdminTasksDiagnosticsPanel from "@/components/shared/AdminTasksDiagnosticsPanel.vue";
import AdminUsersPanel from "@/components/shared/AdminUsersPanel.vue";
import AdminBotAdvancedPanel from "@/components/shared/AdminBotAdvancedPanel.vue";
import { useAdminStore } from "@/core/stores/admin";
import { useSkinStore } from "@/core/stores/skin";

type AdminTab =
  | "overview"
  | "channels"
  | "accounts"
  | "schedule"
  | "settings"
  | "tasks"
  | "logs"
  | "tools"
  | "users"
  | "themes";

const TABS: Array<{ id: AdminTab; label: string }> = [
  { id: "overview", label: "运行状态" },
  { id: "channels", label: "推送通道与 Bot" },
  { id: "accounts", label: "账号与监控成员" },
  { id: "schedule", label: "动态监控与 AI" },
  { id: "settings", label: "系统设置" },
  { id: "tasks", label: "归档任务与诊断" },
  { id: "logs", label: "日志与存储" },
  { id: "tools", label: "运维工具" },
  { id: "users", label: "用户权限" },
  { id: "themes", label: "主题管理" },
];

const route = useRoute();
const router = useRouter();
const adminStore = useAdminStore();
const skinStore = useSkinStore();

function parseTab(q: unknown): AdminTab {
  const s = String(q || "");
  return TABS.some((t) => t.id === s) ? (s as AdminTab) : "overview";
}

const activeTab = ref<AdminTab>(parseTab(route.query.tab));

watch(
  () => route.query.tab,
  (t) => {
    activeTab.value = parseTab(t);
  },
);

function switchTab(tab: AdminTab) {
  activeTab.value = tab;
  router.replace({ query: tab === "overview" ? {} : { tab } });
}

onMounted(async () => {
  await skinStore.setSurface("admin");
  await Promise.all([adminStore.loadOverview(), skinStore.loadServerThemes()]);
});
</script>

<template>
  <SkinSlot name="AdminShell">
    <div class="space-y-5 pb-20">
      <div class="flex flex-wrap items-center gap-2 border-b border-[var(--skin-border)] pb-2.5 text-xs">
        <button
          v-for="t in TABS"
          :key="t.id"
          type="button"
          class="px-3 py-1.5 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="activeTab === t.id ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          @click="switchTab(t.id)"
        >
          {{ t.label }}
        </button>
      </div>

      <ThemeManagerPanel v-if="activeTab === 'themes'" />
      <div v-else-if="activeTab === 'channels'" class="space-y-5">
        <AdminChannelsManager />
        <AdminBotAdvancedPanel />
      </div>
      <AdminAccountsPanel v-else-if="activeTab === 'accounts'" />
      <AdminScheduleAiPanel v-else-if="activeTab === 'schedule'" />
      <AdminSystemSettingsPanel v-else-if="activeTab === 'settings'" />
      <AdminTasksDiagnosticsPanel v-else-if="activeTab === 'tasks'" />
      <AdminLogsSystemPanel v-else-if="activeTab === 'logs'" />
      <AdminToolsPanel v-else-if="activeTab === 'tools'" />
      <AdminUsersPanel v-else-if="activeTab === 'users'" />
      <SkinSlot v-else name="AdminBody" />
    </div>
  </SkinSlot>
  <SubFilterModal />
  <AdminChannelDialog />
  <AdminSaveBar />
  <Teleport to="body">
    <div
      v-if="adminStore.toastMessage"
      class="fixed bottom-16 left-1/2 -translate-x-1/2 z-50 px-4 py-2 text-xs text-white shadow-lg"
      style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
    >
      {{ adminStore.toastMessage }}
    </div>
  </Teleport>
</template>
