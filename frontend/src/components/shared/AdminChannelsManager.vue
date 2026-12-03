<script setup lang="ts">
import { computed } from "vue";
import { Plus, Pencil, Trash2, SlidersHorizontal, Radio } from "lucide-vue-next";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();

// Global push channel master switches (config.channels: napcat / telegram / qq_official)
const globalChannels = computed(() => {
  const ch = (store.config?.channels as Record<string, unknown>) ?? {};
  return [
    { key: "napcat", label: "OneBot QQ 总开关", enabled: ch.napcat !== false },
    { key: "telegram", label: "Telegram Bot 总开关", enabled: ch.telegram !== false },
    { key: "qq_official", label: "QQ 官方 Bot 总开关", enabled: ch.qq_official !== false },
  ];
});

function toggleGlobalChannel(key: string) {
  if (!store.config) return;
  if (!store.config.channels || typeof store.config.channels !== "object" || Array.isArray(store.config.channels)) {
    store.config.channels = {};
  }
  const ch = store.config.channels as Record<string, unknown>;
  ch[key] = ch[key] === false;
}
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Global Channel Master Switches -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex items-center justify-between">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Radio class="w-4 h-4" />
          全局推送通道总开关
        </h3>
        <span class="text-[11px] text-[var(--skin-muted)]">关闭总开关将暂停该协议下全部路由</span>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
        <button
          v-for="gc in globalChannels"
          :key="gc.key"
          type="button"
          class="px-3.5 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex items-center justify-between transition"
          style="border-radius: var(--skin-radius-sm);"
          @click="toggleGlobalChannel(gc.key)"
        >
          <span class="font-medium">{{ gc.label }}</span>
          <span
            class="px-2 py-0.5 font-mono text-[10px] rounded"
            :class="gc.enabled ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400' : 'text-[var(--skin-muted)]'"
          >
            {{ gc.enabled ? "已开启" : "已关闭" }}
          </span>
        </button>
      </div>
    </div>

    <!-- Channel Routes CRUD -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 class="text-sm font-semibold">推送通道与路由列表（{{ store.channels.length }}）</h3>
          <div class="text-[11px] text-[var(--skin-muted)]">支持新增、编辑、删除及各通道独立的订阅过滤规则</div>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 text-white font-medium"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            @click="store.openCreateChannel('qq_official_bots')"
          >
            <Plus class="w-3.5 h-3.5" />
            <span>QQ 官方 Bot</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.openCreateChannel('napcat_routes')"
          >
            <Plus class="w-3.5 h-3.5" />
            <span>OneBot 路由</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.openCreateChannel('tg_bots')"
          >
            <Plus class="w-3.5 h-3.5" />
            <span>Telegram Bot</span>
          </button>
        </div>
      </div>

      <div class="space-y-2">
        <div
          v-for="ch in store.channels"
          :key="ch.id"
          class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-2">
              <span class="font-semibold truncate">{{ ch.name }}</span>
              <span class="font-mono text-[10px] px-1.5 py-0.5 border border-[var(--skin-border)] text-[var(--skin-muted)]">
                {{ ch.protocol }}
              </span>
            </div>
            <div class="text-[11px] text-[var(--skin-muted)] mt-0.5 truncate">
              订阅：{{ ch.subscriptions.join(" · ") || "无" }}
              <span v-if="ch.members.length"> | 白名单：{{ ch.members.length }} 人</span>
              <span v-if="ch.blogGroups.length"> | 博客团：{{ ch.blogGroups.join("/") }}</span>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-1.5 shrink-0">
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.openSubFilter(ch.id)"
            >
              <SlidersHorizontal class="w-3 h-3" />
              <span>订阅规则</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.openEditChannel(ch.id)"
            >
              <Pencil class="w-3 h-3" />
              <span>编辑</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2 py-1 border border-rose-500/30 text-rose-500 bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.deleteChannelDraft(ch.id)"
            >
              <Trash2 class="w-3 h-3" />
            </button>
          </div>
        </div>
        <div v-if="!store.channels.length" class="text-[var(--skin-muted)] py-4 text-center">
          暂无推送通道，请点击上方按钮新增
        </div>
      </div>
    </div>
  </div>
</template>
