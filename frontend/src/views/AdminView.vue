<script setup lang="ts">
import { onMounted } from "vue";
import SkinSlot from "@/skins/SkinSlot.vue";
import SubFilterModal from "@/components/shared/SubFilterModal.vue";
import AdminSaveBar from "@/components/shared/AdminSaveBar.vue";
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
    <SkinSlot name="AdminBody" />
  </SkinSlot>
  <SubFilterModal />
  <AdminSaveBar />
</template>
