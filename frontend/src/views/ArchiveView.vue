<script setup lang="ts">
import { onMounted } from "vue";
import SkinSlot from "@/skins/SkinSlot.vue";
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
    <section class="space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="text-lg font-semibold">归档总览（Vue 3 皮肤内核已连通真实后端）</h2>
          <p class="text-xs text-[var(--skin-muted)] mt-1">
            当前皮肤：{{ skinStore.activePlugin.code }}. {{ skinStore.activePlugin.name }} · 点击右上角可实时热切换 4 套完全不同的布局。
          </p>
        </div>
        <button
          type="button"
          class="px-3 py-1.5 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
          @click="archiveStore.loadHome()"
        >
          刷新数据
        </button>
      </div>

      <div v-if="archiveStore.loading" class="text-xs text-[var(--skin-muted)]">正在加载归档数据...</div>
      <div v-else-if="archiveStore.error" class="text-xs text-red-500">加载失败：{{ archiveStore.error }}</div>
      <div v-else class="grid grid-cols-2 sm:grid-cols-4 gap-4">
        <div
          v-for="[label, value] in [
            ['归档消息', archiveStore.home?.stats?.messages ?? 0],
            ['官方博客', archiveStore.home?.stats?.blogs ?? 0],
            ['媒体写真', archiveStore.home?.stats?.photos ?? 0],
            ['活跃成员', archiveStore.home?.stats?.members ?? 0],
          ]"
          :key="String(label)"
          class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
          style="border-radius: var(--skin-radius);"
        >
          <div class="text-xs text-[var(--skin-muted)]">{{ label }}</div>
          <div class="text-2xl font-bold font-mono mt-1">{{ value }}</div>
        </div>
      </div>
    </section>
  </SkinSlot>
</template>
