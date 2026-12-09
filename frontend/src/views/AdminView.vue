<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import SkinSlot from "@/skins/SkinSlot.vue";
import AdminSaveBar from "@/components/shared/AdminSaveBar.vue";
import { useAdminStore } from "@/core/stores/admin";
import { useSkinStore } from "@/core/stores/skin";

const SubFilterModal = defineAsyncComponent(() => import("@/components/shared/SubFilterModal.vue"));
const AdminChannelDialog = defineAsyncComponent(() => import("@/components/shared/AdminChannelDialog.vue"));
const AdminChannelsManager = defineAsyncComponent(() => import("@/components/shared/AdminChannelsManager.vue"));
const ThemeManagerPanel = defineAsyncComponent(() => import("@/components/shared/ThemeManagerPanel.vue"));
const AdminAccountsPanel = defineAsyncComponent(() => import("@/components/shared/AdminAccountsPanel.vue"));
const AdminScheduleAiPanel = defineAsyncComponent(() => import("@/components/shared/AdminScheduleAiPanel.vue"));
const AdminSystemSettingsPanel = defineAsyncComponent(() => import("@/components/shared/AdminSystemSettingsPanel.vue"));
const AdminToolsPanel = defineAsyncComponent(() => import("@/components/shared/AdminToolsPanel.vue"));
const AdminLogsSystemPanel = defineAsyncComponent(() => import("@/components/shared/AdminLogsSystemPanel.vue"));
const AdminTasksDiagnosticsPanel = defineAsyncComponent(() => import("@/components/shared/AdminTasksDiagnosticsPanel.vue"));
const AdminUsersPanel = defineAsyncComponent(() => import("@/components/shared/AdminUsersPanel.vue"));
const AdminSecurityPanel = defineAsyncComponent(() => import("@/components/shared/AdminSecurityPanel.vue"));
const AdminBotAdvancedPanel = defineAsyncComponent(() => import("@/components/shared/AdminBotAdvancedPanel.vue"));

type AdminTab =
  | "overview"
  | "accounts"
  | "channels"
  | "settings"
  | "tasks"
  | "ops"
  | "users"
  | "security"
  | "themes";

const TABS: Array<{ id: AdminTab; label: string }> = [
  { id: "overview", label: "运行状态" },
  { id: "accounts", label: "账号与成员" },
  { id: "channels", label: "推送通道" },
  { id: "settings", label: "监控与设置" },
  { id: "tasks", label: "归档与诊断" },
  { id: "ops", label: "日志与运维" },
  { id: "users", label: "用户权限" },
  { id: "security", label: "安全与访客" },
  { id: "themes", label: "主题与路由" },
];

const route = useRoute();
const router = useRouter();
const adminStore = useAdminStore();
const skinStore = useSkinStore();
const isSakamichiSkin = computed(() => skinStore.activeSkinId === "sakamichi");

const settingsSubTab = ref<"schedule" | "system">("schedule");
const opsSubTab = ref<"logs" | "tools">("logs");

function parseTab(q: unknown): AdminTab {
  const s = String(q || "");
  if (s === "schedule") {
    settingsSubTab.value = "schedule";
    return "settings";
  }
  if (s === "logs") {
    opsSubTab.value = "logs";
    return "ops";
  }
  if (s === "tools") {
    opsSubTab.value = "tools";
    return "ops";
  }
  return TABS.some((t) => t.id === s) ? (s as AdminTab) : "overview";
}

const activeTab = ref<AdminTab>(parseTab(route.query.tab));
const adminTabBarEl = ref<HTMLElement | null>(null);

function scrollActiveAdminTabIntoView() {
  nextTick(() => {
    const active = adminTabBarEl.value?.querySelector<HTMLElement>("[data-active='true']");
    active?.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
  });
}

watch(
  () => route.query.tab,
  (t) => {
    activeTab.value = parseTab(t);
    scrollActiveAdminTabIntoView();
  },
);

function switchTab(tab: AdminTab) {
  activeTab.value = tab;
  router.replace({ query: tab === "overview" ? {} : { tab } });
  scrollActiveAdminTabIntoView();
}

onMounted(async () => {
  scrollActiveAdminTabIntoView();
  const urlSkin = new URLSearchParams(window.location.search).get("skin");
  if (urlSkin === "sakamichi" || urlSkin === "editorial") {
    await skinStore.applySkin(urlSkin);
  }
  await skinStore.setSurface("admin");
  await Promise.all([adminStore.loadOverview(), skinStore.loadServerThemes()]);
});
</script>

<template>
  <SkinSlot name="AdminShell">
    <div
      class="w-full min-w-0 space-y-5"
      :class="(adminStore.isDirty || adminStore.saveFeedback) ? 'pb-20' : ''"
    >
      <div v-if="!isSakamichiSkin" class="relative -mx-4 sm:-mx-8 md:mx-0 border-b border-[var(--skin-border)]">
        <div
          ref="adminTabBarEl"
          class="flex flex-nowrap md:flex-wrap items-center gap-2 overflow-x-auto no-scrollbar px-4 sm:px-8 md:px-0 pb-2.5 pr-10 md:pr-0 text-xs"
          style="-webkit-overflow-scrolling: touch;"
        >
          <button
            v-for="t in TABS"
            :key="t.id"
            type="button"
            :data-active="activeTab === t.id"
            class="shrink-0 whitespace-nowrap min-h-[40px] md:min-h-0 px-3 py-1.5 border transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="activeTab === t.id ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            @click="switchTab(t.id)"
          >
            {{ t.label }}
          </button>
        </div>
        <div
          class="md:hidden pointer-events-none absolute left-0 top-0 bottom-0.5 w-4"
          style="background: linear-gradient(to left, transparent, var(--skin-bg) 88%);"
          aria-hidden="true"
        />
        <div
          class="md:hidden pointer-events-none absolute right-0 top-0 bottom-0.5 w-10"
          style="background: linear-gradient(to right, transparent, var(--skin-bg) 82%);"
          aria-hidden="true"
        />
      </div>

      <ThemeManagerPanel v-if="activeTab === 'themes'" />
      <div v-else-if="activeTab === 'channels'" class="space-y-5">
        <AdminChannelsManager />
        <AdminBotAdvancedPanel />
      </div>
      <AdminAccountsPanel v-else-if="activeTab === 'accounts'" />
      <div v-else-if="activeTab === 'settings'" class="space-y-4 min-w-0">
        <div
          v-if="isSakamichiSkin"
          class="sk-admin-subtabs"
        >
          <button
            type="button"
            class="sk-admin-subtab"
            :class="{ active: settingsSubTab === 'schedule' }"
            @click="settingsSubTab = 'schedule'"
          >
            动态监控与 AI 梯队
          </button>
          <button
            type="button"
            class="sk-admin-subtab"
            :class="{ active: settingsSubTab === 'system' }"
            @click="settingsSubTab = 'system'"
          >
            系统设置与提示词
          </button>
        </div>
        <div v-else class="inline-flex max-w-full overflow-x-auto no-scrollbar border border-[var(--skin-border)] text-xs" style="border-radius: var(--skin-radius-sm);">
          <button
            type="button"
            class="shrink-0 whitespace-nowrap px-3.5 py-2 md:py-1.5 transition"
            :class="settingsSubTab === 'schedule' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            @click="settingsSubTab = 'schedule'"
          >
            动态监控与 AI 梯队
          </button>
          <button
            type="button"
            class="shrink-0 whitespace-nowrap px-3.5 py-2 md:py-1.5 transition"
            :class="settingsSubTab === 'system' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            @click="settingsSubTab = 'system'"
          >
            系统设置与提示词
          </button>
        </div>
        <AdminScheduleAiPanel v-if="settingsSubTab === 'schedule'" />
        <AdminSystemSettingsPanel v-else />
      </div>
      <AdminTasksDiagnosticsPanel v-else-if="activeTab === 'tasks'" />
      <div v-else-if="activeTab === 'ops'" class="space-y-4 min-w-0">
        <div
          v-if="isSakamichiSkin"
          class="sk-admin-subtabs"
        >
          <button
            type="button"
            class="sk-admin-subtab"
            :class="{ active: opsSubTab === 'logs' }"
            @click="opsSubTab = 'logs'"
          >
            实时日志与存储空间
          </button>
          <button
            type="button"
            class="sk-admin-subtab"
            :class="{ active: opsSubTab === 'tools' }"
            @click="opsSubTab = 'tools'"
          >
            手动巡查、快照与原始 JSON
          </button>
        </div>
        <div v-else class="inline-flex max-w-full overflow-x-auto no-scrollbar border border-[var(--skin-border)] text-xs" style="border-radius: var(--skin-radius-sm);">
          <button
            type="button"
            class="shrink-0 whitespace-nowrap px-3.5 py-2 md:py-1.5 transition"
            :class="opsSubTab === 'logs' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            @click="opsSubTab = 'logs'"
          >
            实时日志与存储空间
          </button>
          <button
            type="button"
            class="shrink-0 whitespace-nowrap px-3.5 py-2 md:py-1.5 transition"
            :class="opsSubTab === 'tools' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            @click="opsSubTab = 'tools'"
          >
            手动巡查、快照与原始 JSON
          </button>
        </div>
        <AdminLogsSystemPanel v-if="opsSubTab === 'logs'" />
        <AdminToolsPanel v-else />
      </div>
      <AdminUsersPanel v-else-if="activeTab === 'users'" />
      <AdminSecurityPanel v-else-if="activeTab === 'security'" />
      <SkinSlot v-else name="AdminBody" />
    </div>
  </SkinSlot>
  <SubFilterModal />
  <AdminChannelDialog />
  <AdminSaveBar />
  <Teleport to="body">
    <div
      v-if="adminStore.toastMessage"
      class="fixed left-1/2 -translate-x-1/2 z-50 px-4 py-2 text-xs text-white shadow-lg"
      style="background: var(--skin-accent); border-radius: var(--skin-radius-sm); bottom: calc(4rem + env(safe-area-inset-bottom, 0px));"
    >
      {{ adminStore.toastMessage }}
    </div>
  </Teleport>
</template>
