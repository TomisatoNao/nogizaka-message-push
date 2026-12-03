<script setup lang="ts">
import { computed, ref } from "vue";
import { Palette, Moon, Sun } from "lucide-vue-next";
import { useSkinStore } from "@/core/stores/skin";
import { SKIN_LIST, type SkinId } from "@/skins/registry";

const skinStore = useSkinStore();
const open = ref(false);

const activeLabel = computed(
  () => `${skinStore.activePlugin.code} · ${skinStore.activePlugin.name}`,
);

async function choose(id: SkinId) {
  await skinStore.setSkin(id);
  open.value = false;
}
</script>

<template>
  <div class="relative inline-flex items-center gap-1.5 text-xs">
    <button
      type="button"
      class="inline-flex items-center gap-1.5 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:opacity-85 transition"
      style="border-radius: var(--skin-radius-sm);"
      :aria-expanded="open"
      aria-label="切换皮肤"
      @click="open = !open"
    >
      <Palette class="w-3.5 h-3.5" />
      <span>{{ activeLabel }}</span>
    </button>

    <button
      v-if="skinStore.activePlugin.supportsLightMode"
      type="button"
      class="inline-flex items-center justify-center p-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:opacity-85 transition"
      style="border-radius: var(--skin-radius-sm);"
      aria-label="切换浅色或深色主题"
      @click="skinStore.toggleColorScheme()"
    >
      <Sun v-if="skinStore.colorScheme === 'dark'" class="w-3.5 h-3.5" />
      <Moon v-else class="w-3.5 h-3.5" />
    </button>

    <div
      v-if="open"
      class="absolute right-0 top-full mt-2 w-64 p-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-xl z-50"
      style="border-radius: var(--skin-radius-sm);"
      role="menu"
    >
      <div class="px-2 py-1 text-[11px] text-[var(--skin-muted)]">
        当前视图：{{ skinStore.currentSurface === "admin" ? "管理后台" : "归档站" }}（独立记忆）
      </div>
      <button
        v-for="skin in SKIN_LIST"
        :key="skin.id"
        type="button"
        class="w-full text-left px-2.5 py-2 flex items-start justify-between gap-2 hover:bg-[var(--skin-surface-2)] transition"
        style="border-radius: var(--skin-radius-sm);"
        @click="choose(skin.id)"
      >
        <div>
          <div class="font-medium">{{ skin.code }}. {{ skin.name }}</div>
          <div class="text-[11px] text-[var(--skin-muted)]">{{ skin.subtitle }}</div>
        </div>
        <span
          v-if="skin.id === skinStore.activeSkinId"
          class="text-[11px] font-semibold"
          style="color: var(--skin-accent);"
        >
          ✓
        </span>
      </button>
    </div>
  </div>
</template>
