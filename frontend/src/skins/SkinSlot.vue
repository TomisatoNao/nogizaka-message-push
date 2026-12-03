<script setup lang="ts">
import { computed, defineAsyncComponent, type Component } from "vue";
import { useSkinStore } from "@/core/stores/skin";
import type { SkinId, SkinSlotName } from "@/skins/registry";

const props = defineProps<{
  name: SkinSlotName;
}>();

const skinStore = useSkinStore();
const cache = new Map<string, Component>();

const resolvedComponent = computed<Component>(() => {
  const skinId: SkinId = skinStore.activeSkinId;
  const cacheKey = `${skinId}:${props.name}`;
  const existing = cache.get(cacheKey);
  if (existing) return existing;

  const loader = skinStore.activePlugin.slots[props.name];
  const asyncComp = defineAsyncComponent(loader);
  cache.set(cacheKey, asyncComp);
  return asyncComp;
});
</script>

<template>
  <component :is="resolvedComponent" v-bind="$attrs">
    <slot />
  </component>
</template>
