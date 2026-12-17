<script setup lang="ts">
import { onMounted } from "vue";
import SkinSlot from "@/skins/SkinSlot.vue";
import { useSkinStore } from "@/core/stores/skin";

const skinStore = useSkinStore();

onMounted(async () => {
  const urlSkin = new URLSearchParams(window.location.search).get("skin");
  if (urlSkin === "sakamichi") {
    await skinStore.applySkin(urlSkin);
  }
  await skinStore.setSurface("archive");
});
</script>

<template>
  <SkinSlot name="ArchiveShell">
    <SkinSlot name="ArchiveBody" />
  </SkinSlot>
</template>
