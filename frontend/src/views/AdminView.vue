<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import SkinSlot from "@/skins/SkinSlot.vue";
import SubFilterModal from "@/components/shared/SubFilterModal.vue";
import AdminSaveBar from "@/components/shared/AdminSaveBar.vue";
import ThemeManagerPanel from "@/components/shared/ThemeManagerPanel.vue";
import { useAdminStore } from "@/core/stores/admin";
import { useSkinStore } from "@/core/stores/skin";

const route = useRoute();
const router = useRouter();
const adminStore = useAdminStore();
const skinStore = useSkinStore();

const activeTab = ref<"overview" | "themes">(
  route.query.tab === "themes" ? "themes" : "overview",
);

watch(
  () => route.query.tab,
  (t) => {
    activeTab.value = t === "themes" ? "themes" : "overview";
  },
);

const isThemesTab = computed(() => activeTab.value === "themes");

function switchTab(tab: "overview" | "themes") {
  activeTab.value = tab;
  router.replace({ query: tab === "themes" ? { tab: "themes" } : {} });
}

onMounted(async () => {
  await skinStore.setSurface("admin");
  await Promise.all([adminStore.loadOverview(), skinStore.loadServerThemes()]);
});
</script>

<template>
  <SkinSlot name="AdminShell">
    <div class="space-y-5">
      <div class="flex items-center gap-2 border-b border-[var(--skin-border)] pb-2.5 text-xs">
        <button
          type="button"
          class="px-3 py-1.5 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="!isThemesTab ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
          @click="switchTab('overview')"
        >
          运行总览与通道
        </button>
        <button
          type="button"
          class="px-3 py-1.5 border transition"
          style="border-radius: var(--skin-radius-sm);"
          :class="isThemesTab ? 'bg-[var(--skin-accent)] text-white border-transparent font-medium' : 'border-[var(--skin-border)] text-[var(--skin-muted)]'"
          @click="switchTab('themes')"
        >
          主题管理
        </button>
      </div>

      <ThemeManagerPanel v-if="isThemesTab" />
      <SkinSlot v-else name="AdminBody" />
    </div>
  </SkinSlot>
  <SubFilterModal />
  <AdminSaveBar />
</template>
