<script setup lang="ts">
import { reactive, watch } from "vue";
import { X } from "lucide-vue-next";
import {
  SUBSCRIPTION_KEYS,
  useAdminStore,
  type SubscriptionKey,
} from "@/core/stores/admin";

const store = useAdminStore();
const draft = reactive<Record<SubscriptionKey, boolean>>({
  push_message: true,
  push_blog: false,
  push_x: true,
  push_instagram: true,
  push_tiktok: true,
  push_live: true,
  push_alert: false,
});

watch(
  () => store.editingChannel,
  (ch) => {
    if (!ch) return;
    for (const def of SUBSCRIPTION_KEYS) {
      draft[def.key] = ch.subFlags[def.key];
    }
  },
  { immediate: true },
);

function save() {
  if (!store.editingChannel) return;
  store.applySubFlags(store.editingChannel.id, { ...draft });
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="store.editingChannel"
      class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="订阅路由配置"
      @click.self="store.closeSubFilter()"
    >
      <div
        class="w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] p-5 space-y-4 shadow-2xl"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-start justify-between gap-3 border-b border-[var(--skin-border)] pb-3">
          <div>
            <div class="text-xs font-mono text-[var(--skin-muted)]">{{ store.editingChannel.protocol }}</div>
            <h3 class="text-base font-semibold mt-0.5">{{ store.editingChannel.name }} · 订阅过滤</h3>
          </div>
          <button
            type="button"
            class="p-1 text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
            aria-label="关闭订阅弹窗"
            @click="store.closeSubFilter()"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <div class="space-y-2 text-xs">
          <label
            v-for="item in SUBSCRIPTION_KEYS"
            :key="item.key"
            class="flex items-center justify-between px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] cursor-pointer"
            style="border-radius: var(--skin-radius-sm);"
          >
            <span>{{ item.label }}</span>
            <input v-model="draft[item.key]" type="checkbox" class="accent-[var(--skin-accent)] w-4 h-4" />
          </label>
        </div>

        <div class="flex items-center justify-end gap-2 pt-2 border-t border-[var(--skin-border)] text-xs">
          <button
            type="button"
            class="px-3 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.closeSubFilter()"
          >
            取消
          </button>
          <button
            type="button"
            class="px-4 py-1.5 text-white font-medium"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            @click="save"
          >
            应用到草稿
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
