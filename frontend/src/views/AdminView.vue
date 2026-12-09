<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import SkinSlot from "@/skins/SkinSlot.vue";
import AdminSaveBar from "@/components/shared/AdminSaveBar.vue";
import { useAdminStore } from "@/core/stores/admin";
import { useSkinStore } from "@/core/stores/skin";
import {
  ADMIN_SUB_TABS,
  ADMIN_TABS,
  buildAdminNavQuery,
  getDefaultSubTab,
  resolveAdminNav,
  type AdminTabId,
  type AiSubTab,
  type SecuritySubTab,
} from "@/core/utils/adminNav";

const SubFilterModal = defineAsyncComponent(() => import("@/components/shared/SubFilterModal.vue"));
const AdminChannelDialog = defineAsyncComponent(() => import("@/components/shared/AdminChannelDialog.vue"));
const AdminChannelsManager = defineAsyncComponent(() => import("@/components/shared/AdminChannelsManager.vue"));
const AdminBotAdvancedPanel = defineAsyncComponent(() => import("@/components/shared/AdminBotAdvancedPanel.vue"));
const AdminDeliveryDiagnosticsPanel = defineAsyncComponent(
  () => import("@/components/shared/AdminDeliveryDiagnosticsPanel.vue"),
);
const AdminAccountsPanel = defineAsyncComponent(() => import("@/components/shared/AdminAccountsPanel.vue"));
const AdminMonitorSchedulePanel = defineAsyncComponent(
  () => import("@/components/shared/AdminMonitorSchedulePanel.vue"),
);
const AdminAiPanel = defineAsyncComponent(() => import("@/components/shared/AdminAiPanel.vue"));
const AdminArchiveTasksPanel = defineAsyncComponent(() => import("@/components/shared/AdminArchiveTasksPanel.vue"));
const AdminStoragePanel = defineAsyncComponent(() => import("@/components/shared/AdminStoragePanel.vue"));
const AdminArchiveIntegrityPolicyPanel = defineAsyncComponent(
  () => import("@/components/shared/AdminArchiveIntegrityPolicyPanel.vue"),
);
const AdminSecurityPanel = defineAsyncComponent(() => import("@/components/shared/AdminSecurityPanel.vue"));
const AdminLogsSystemPanel = defineAsyncComponent(() => import("@/components/shared/AdminLogsSystemPanel.vue"));
const ThemeManagerPanel = defineAsyncComponent(() => import("@/components/shared/ThemeManagerPanel.vue"));
const AdminSystemMaintenancePanel = defineAsyncComponent(
  () => import("@/components/shared/AdminSystemMaintenancePanel.vue"),
);

const route = useRoute();
const router = useRouter();
const adminStore = useAdminStore();
const skinStore = useSkinStore();
const isSakamichiSkin = computed(() => skinStore.activeSkinId === "sakamichi");

const resolvedInitial = resolveAdminNav(route.query.tab, route.query.sub);
const activeTab = ref<AdminTabId>(resolvedInitial.tab);
const activeSub = ref<string>(resolvedInitial.sub);
const adminTabBarEl = ref<HTMLElement | null>(null);

// Security panel has its own internal sub-tab switcher bar (so AdminView skips rendering a duplicate bar for security).
const currentSubTabs = computed(() => {
  if (activeTab.value === "overview" || activeTab.value === "security") return [];
  return ADMIN_SUB_TABS[activeTab.value];
});

function scrollActiveAdminTabIntoView() {
  nextTick(() => {
    const active = adminTabBarEl.value?.querySelector<HTMLElement>("[data-active='true']");
    active?.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
  });
}

watch(
  () => [route.query.tab, route.query.sub] as const,
  ([rawTab, rawSub]) => {
    const resolved = resolveAdminNav(rawTab, rawSub);
    activeTab.value = resolved.tab;
    activeSub.value = resolved.sub;
    scrollActiveAdminTabIntoView();
  },
);

function navigateTo(tab: AdminTabId, sub?: string, extra?: Record<string, string | undefined>) {
  activeTab.value = tab;
  const resolvedSub = sub ?? getDefaultSubTab(tab);
  activeSub.value = resolvedSub;
  router.replace({ query: buildAdminNavQuery(tab, resolvedSub, extra) });
  scrollActiveAdminTabIntoView();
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

function handleAiSubTabUpdate(next: AiSubTab) {
  navigateTo("ai", next);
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
      <!-- Editorial Skin Primary 7-Module Tab Bar -->
      <div v-if="!isSakamichiSkin" class="relative -mx-4 sm:-mx-8 md:mx-0 border-b border-[var(--skin-border)]">
        <div
          ref="adminTabBarEl"
          class="flex flex-nowrap md:flex-wrap items-center gap-2 overflow-x-auto no-scrollbar px-4 sm:px-8 md:px-0 pb-2.5 pr-10 md:pr-0 text-xs"
          style="-webkit-overflow-scrolling: touch;"
        >
          <button
            v-for="t in ADMIN_TABS"
            :key="t.id"
            type="button"
            :data-active="activeTab === t.id"
            class="shrink-0 whitespace-nowrap min-h-[40px] md:min-h-0 px-3.5 py-1.5 border transition"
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

      <!-- Unified Sub-Tab Bar (for modules with secondary views except security which owns its bar) -->
      <div v-if="currentSubTabs.length" class="flex flex-wrap items-center justify-between gap-2 min-w-0">
        <div v-if="isSakamichiSkin" class="sk-admin-subtabs max-w-full overflow-x-auto no-scrollbar">
          <button
            v-for="st in currentSubTabs"
            :key="st.id"
            type="button"
            class="sk-admin-subtab"
            :class="{ active: activeSub === st.id }"
            @click="switchSubTab(st.id)"
          >
            {{ st.label }}
          </button>
        </div>
        <div
          v-else
          class="inline-flex max-w-full overflow-x-auto no-scrollbar border border-[var(--skin-border)] text-xs"
          style="border-radius: var(--skin-radius-sm);"
        >
          <button
            v-for="st in currentSubTabs"
            :key="st.id"
            type="button"
            class="shrink-0 whitespace-nowrap min-h-[38px] md:min-h-0 px-3.5 py-2 md:py-1.5 transition"
            :class="activeSub === st.id ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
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
        @update:sub-tab="handleAiSubTabUpdate"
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
      class="fixed left-1/2 -translate-x-1/2 z-50 px-4 py-2 text-xs text-white shadow-lg"
      style="background: var(--skin-accent); border-radius: var(--skin-radius-sm); bottom: calc(4rem + env(safe-area-inset-bottom, 0px));"
    >
      {{ adminStore.toastMessage }}
    </div>
  </Teleport>
</template>
