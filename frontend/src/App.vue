<script setup lang="ts">
import { onMounted } from "vue";
import { RouterView } from "vue-router";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";

const authStore = useAuthStore();
const skinStore = useSkinStore();

onMounted(async () => {
  await Promise.all([skinStore.loadServerThemes(), authStore.fetchMe()]);
});
</script>

<template>
  <RouterView />
</template>
