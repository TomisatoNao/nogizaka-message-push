<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch, type AsyncComponentLoader } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useSlidingIndicator } from "@/core/composables/useSlidingIndicator";
import SkinSlot from "@/skins/SkinSlot.vue";
import AdminSaveBar from "@/components/shared/AdminSaveBar.vue";
import AsyncLoadError from "@/components/shared/AsyncLoadError.vue";
import AsyncLoadingSkeleton from "@/components/shared/AsyncLoadingSkeleton.vue";
import { useAdminStore } from "@/core/stores/admin";
import { useSkinStore } from "@/core/stores/skin";
import {
  ADMIN_SUB_TABS,
  buildAdminNavQuery,
  getDefaultSubTab,
  resolveAdminNav,
  type AdminTabId,
  type AiSubTab,
  type SecuritySubTab,
} from "@/core/utils/adminNav";

function lazyAdminPanel(loader: AsyncComponentLoader) {
  return defineAsyncComponent({
    loader,
    delay: 120,
    timeout: 20000,
    loadingComponent: AsyncLoadingSkeleton,
    errorComponent: AsyncLoadError,
  });
}

const SubFilterModal = defineAsyncComponent({
  loader: () => import("@/components/shared/SubFilterModal.vue"),
  errorComponent: AsyncLoadError,
});
const AdminChannelDialog = defineAsyncComponent({
  loader: () => import("@/components/shared/AdminChannelDialog.vue"),
  errorComponent: AsyncLoadError,
});
const AdminChannelsManager = lazyAdminPanel(() => import("@/components/shared/AdminChannelsManager.vue"));
const AdminBotAdvancedPanel = lazyAdminPanel(() => import("@/components/shared/AdminBotAdvancedPanel.vue"));
const AdminDeliveryDiagnosticsPanel = lazyAdminPanel(
  () => import("@/components/shared/AdminDeliveryDiagnosticsPanel.vue"),
);
const AdminAccountsPanel = lazyAdminPanel(() => import("@/components/shared/AdminAccountsPanel.vue"));
const AdminMonitorSchedulePanel = lazyAdminPanel(
  () => import("@/components/shared/AdminMonitorSchedulePanel.vue"),
);
const AdminAiPanel = lazyAdminPanel(() => import("@/components/shared/AdminAiPanel.vue"));
const AdminArchiveTasksPanel = lazyAdminPanel(() => import("@/components/shared/AdminArchiveTasksPanel.vue"));
const AdminStoragePanel = lazyAdminPanel(() => import("@/components/shared/AdminStoragePanel.vue"));
const AdminArchiveIntegrityPolicyPanel = lazyAdminPanel(
  () => import("@/components/shared/AdminArchiveIntegrityPolicyPanel.vue"),
);
const AdminSecurityPanel = lazyAdminPanel(() => import("@/components/shared/AdminSecurityPanel.vue"));
const AdminLogsSystemPanel = lazyAdminPanel(() => import("@/components/shared/AdminLogsSystemPanel.vue"));
const ThemeManagerPanel = lazyAdminPanel(() => import("@/components/shared/ThemeManagerPanel.vue"));
const AdminSystemMaintenancePanel = lazyAdminPanel(
  () => import("@/components/shared/AdminSystemMaintenancePanel.vue"),
);

const route = useRoute();
const router = useRouter();
const adminStore = useAdminStore();
const skinStore = useSkinStore();

const resolvedInitial = resolveAdminNav(route.query.tab, route.query.sub);
const activeTab = ref<AdminTabId>(resolvedInitial.tab);
const activeSub = ref<string>(resolvedInitial.sub);

// All modules with secondary views (including security) now use the unified sliding sub-tab bar.
const currentSubTabs = computed(() => {
  if (activeTab.value === "overview") return [];
  return ADMIN_SUB_TABS[activeTab.value];
});
const subTabsRef = ref<HTMLElement | null>(null);
const { indicatorStyle: subTabStyle, indicatorReady: subTabReady } = useSlidingIndicator(
  subTabsRef,
  () => `${activeTab.value}:${activeSub.value}:${currentSubTabs.value.length}`,
);

watch(
  () => [route.query.tab, route.query.sub] as const,
  ([rawTab, rawSub]) => {
    const resolved = resolveAdminNav(rawTab, rawSub);
    activeTab.value = resolved.tab;
    activeSub.value = resolved.sub;
  },
);

function navigateTo(tab: AdminTabId, sub?: string, extra?: Record<string, string | undefined>) {
  activeTab.value = tab;
  const resolvedSub = sub ?? getDefaultSubTab(tab);
  activeSub.value = resolvedSub;
  router.replace({ query: buildAdminNavQuery(tab, resolvedSub, extra) });
}

function switchTab(tab: AdminTabId) {
  navigateTo(tab);
}

function switchSubTab(sub: string) {
  const logSource = typeof route.query.logSource === "string" && activeTab.value === "system" && sub === "logs"
    ? route.query.logSource
    : undefined;
  navigateTo(activeTab.value, sub, logSource ? { logSource } : undefined);
}

function handleSecuritySubTabUpdate(next: SecuritySubTab) {
  navigateTo("security", next);
}

onMounted(async () => {
  const urlSkin = new URLSearchParams(window.location.search).get("skin");
  if (urlSkin === "sakamichi") {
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
      <!-- Unified Sub-Tab Bar (for modules with secondary views except security which owns its bar) -->
      <div v-if="currentSubTabs.length" class="flex flex-wrap items-center justify-between gap-2 min-w-0">
        <div ref="subTabsRef" class="sk-admin-subtabs has-slider max-w-full overflow-x-auto no-scrollbar">
          <span
            class="sk-admin-subtab-slider"
            :class="{ 'is-ready': subTabReady }"
            :style="subTabStyle"
            aria-hidden="true"
          />
          <button
            v-for="st in currentSubTabs"
            :key="st.id"
            type="button"
            class="sk-admin-subtab"
            :data-subtab="st.id"
            :class="{ active: activeSub === st.id }"
            @click="switchSubTab(st.id)"
          >
            {{ st.label }}
          </button>
        </div>
      </div>

      <!-- 1. 总览 (overview) -->
      <SkinSlot v-if="activeTab === 'overview'" name="AdminBody" />

      <!-- 2. 监控 (monitor) -->
      <template v-else-if="activeTab === 'monitor'">
        <AdminAccountsPanel v-if="activeSub === 'accounts'" />
        <AdminMonitorSchedulePanel v-else />
      </template>

      <!-- 3. 推送 (channels) -->
      <template v-else-if="activeTab === 'channels'">
        <AdminChannelsManager v-if="activeSub === 'routes'" />
        <AdminBotAdvancedPanel
          v-else-if="activeSub === 'bot'"
          @open-ai-chat-routes="navigateTo('ai', 'routes')"
        />
        <AdminDeliveryDiagnosticsPanel v-else />
      </template>

      <!-- 4. 模型 (ai) -->
      <AdminAiPanel
        v-else-if="activeTab === 'ai'"
        :sub-tab="(activeSub as AiSubTab)"
        @open-bot-chat="navigateTo('channels', 'bot')"
      />

      <!-- 5. 归档 (archive) -->
      <template v-else-if="activeTab === 'archive'">
        <AdminArchiveTasksPanel v-if="activeSub === 'tasks'" />
        <AdminStoragePanel v-else-if="activeSub === 'storage'" />
        <AdminArchiveIntegrityPolicyPanel v-else />
      </template>

      <!-- 6. 安全 (security) -->
      <AdminSecurityPanel
        v-else-if="activeTab === 'security'"
        :active-sub-tab="(activeSub as SecuritySubTab)"
        :hide-internal-sub-tabs="true"
        @update:sub-tab="handleSecuritySubTabUpdate"
      />

      <!-- 7. 系统 (system) -->
      <template v-else-if="activeTab === 'system'">
        <AdminLogsSystemPanel v-if="activeSub === 'logs'" />
        <ThemeManagerPanel v-else-if="activeSub === 'appearance'" />
        <AdminSystemMaintenancePanel v-else />
      </template>
    </div>
  </SkinSlot>
  <SubFilterModal />
  <AdminChannelDialog />
  <AdminSaveBar />
  <Teleport to="body">
    <div
      v-if="adminStore.toastMessage"
      class="fixed left-1/2 -translate-x-1/2 z-[95] px-4 py-2 text-xs font-medium shadow-lg rounded-skin-sm"
      style="background: var(--skin-accent); color: var(--skin-accent-fg, #fff); bottom: calc(4rem + env(safe-area-inset-bottom, 0px));"
    >
      {{ adminStore.toastMessage }}
    </div>
  </Teleport>
</template>
