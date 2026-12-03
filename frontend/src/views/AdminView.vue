<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import SkinSlot from "@/skins/SkinSlot.vue";
import SubFilterModal from "@/components/shared/SubFilterModal.vue";
import AdminSaveBar from "@/components/shared/AdminSaveBar.vue";
import ThemeManagerPanel from "@/components/shared/ThemeManagerPanel.vue";
import AdminAccountsPanel from "@/components/shared/AdminAccountsPanel.vue";
import AdminScheduleAiPanel from "@/components/shared/AdminScheduleAiPanel.vue";
import AdminToolsPanel from "@/components/shared/AdminToolsPanel.vue";
import { useAdminStore } from "@/core/stores/admin";
import { useSkinStore } from "@/core/stores/skin";

type AdminTab = "overview" | "accounts" | "schedule" | "tools" | "themes";

const TABS: Array<{ id: AdminTab; label: string }> = [
  { id: "overview", label: "运行总览与通道" },
  { id: "accounts", label: "账号与凭证" },
  { id: "schedule", label: "排班与 AI" },
  { id: "tools", label: "运维工具" },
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
    <div class="space-y-5">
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
      <AdminAccountsPanel v-else-if="activeTab === 'accounts'" />
      <AdminScheduleAiPanel v-else-if="activeTab === 'schedule'" />
      <AdminToolsPanel v-else-if="activeTab === 'tools'" />
      <SkinSlot v-else name="AdminBody" />
    </div>
  </SkinSlot>
  <SubFilterModal />
  <AdminSaveBar />
</template>
