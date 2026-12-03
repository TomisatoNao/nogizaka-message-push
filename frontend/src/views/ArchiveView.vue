<script setup lang="ts">
import { onMounted } from "vue";
import SkinSlot from "@/skins/SkinSlot.vue";
import ArchiveLightbox from "@/components/shared/ArchiveLightbox.vue";
import BlogReaderModal from "@/components/shared/BlogReaderModal.vue";
import ArchiveLoadMoreBar from "@/components/shared/ArchiveLoadMoreBar.vue";
import { useArchiveStore } from "@/core/stores/archive";
import { useSkinStore } from "@/core/stores/skin";

const archiveStore = useArchiveStore();
const skinStore = useSkinStore();

onMounted(async () => {
  await skinStore.setSurface("archive");
  await archiveStore.loadHome();
});
</script>

<template>
  <SkinSlot name="ArchiveShell">
    <SkinSlot name="ArchiveBody" />
    <ArchiveLoadMoreBar />
  </SkinSlot>
  <ArchiveLightbox />
  <BlogReaderModal />
</template>
