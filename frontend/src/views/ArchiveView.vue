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
  <div
    v-if="archiveStore.toastMessage"
    class="fixed bottom-5 left-1/2 -translate-x-1/2 z-50 px-4 py-2 text-xs bg-black/85 text-white rounded-full shadow-lg"
  >
    {{ archiveStore.toastMessage }}
  </div>
</template>
