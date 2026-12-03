<script setup lang="ts">
defineProps<{ count?: number }>();
</script>

<template>
  <div class="space-y-4">
    <div class="text-center text-xs text-[var(--skin-muted)] font-mono py-2">
      正在加载高分辨率写真画廊...
    </div>
    <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-5">
      <div
        v-for="i in count ?? 8"
        :key="i"
        class="aspect-[3/4] border border-[var(--skin-border)] bg-[var(--skin-surface-2)] animate-pulse"
        style="border-radius: var(--skin-radius-sm);"
      ></div>
    </div>
  </div>
</template>
