<script lang="ts">
import { markRaw, type Component } from "vue";
import { getSkinPlugin, type SkinId, type SkinSlotName } from "@/skins/registry";

const resolvedSlotCache = new Map<string, Component>();
const asyncSlotCache = new Map<string, Component>();

export function preloadSkinSlots(skinId: SkinId, names: SkinSlotName[]): Promise<void> {
  const plugin = getSkinPlugin(skinId);
  const jobs = names.map(async (name) => {
    const cacheKey = `${skinId}:${name}`;
    if (resolvedSlotCache.has(cacheKey)) return;
    try {
      const mod = await plugin.slots[name]();
      if (mod?.default) {
        resolvedSlotCache.set(cacheKey, markRaw(mod.default));
      }
    } catch {
      // Ignore preload errors; normal async mount will handle retries/errors.
    }
  });
  return Promise.all(jobs).then(() => undefined);
}
</script>

<script setup lang="ts">
import { computed, defineAsyncComponent } from "vue";
import AsyncLoadError from "@/components/shared/AsyncLoadError.vue";
import AsyncLoadingSkeleton from "@/components/shared/AsyncLoadingSkeleton.vue";
import { useSkinStore } from "@/core/stores/skin";

const props = defineProps<{
  name: SkinSlotName;
}>();

const skinStore = useSkinStore();

const resolvedComponent = computed<Component>(() => {
  const skinId: SkinId = skinStore.activeSkinId;
  const cacheKey = `${skinId}:${props.name}`;
  const resolved = resolvedSlotCache.get(cacheKey);
  if (resolved) return resolved;

  const existingAsync = asyncSlotCache.get(cacheKey);
  if (existingAsync) return existingAsync;

  const loader = skinStore.activePlugin.slots[props.name];
  const asyncComp = defineAsyncComponent({
    loader: async () => {
      const mod = await loader();
      if (mod?.default) {
        resolvedSlotCache.set(cacheKey, markRaw(mod.default));
      }
      return mod;
    },
    delay: 120,
    loadingComponent: props.name === "ArchiveBody" ? undefined : AsyncLoadingSkeleton,
    errorComponent: AsyncLoadError,
  });
  asyncSlotCache.set(cacheKey, asyncComp);
  return asyncComp;
});
</script>

<template>
  <component :is="resolvedComponent" v-bind="$attrs">
    <slot />
  </component>
</template>
