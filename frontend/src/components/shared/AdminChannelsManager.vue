<script setup lang="ts">
import { Plus, Pencil, Trash2, SlidersHorizontal } from "lucide-vue-next";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
</script>

<template>
  <div
    class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3 text-xs"
    style="border-radius: var(--skin-radius);"
  >
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h3 class="text-sm font-semibold">推送通道管理（{{ store.channels.length }}）</h3>
        <div class="text-[11px] text-[var(--skin-muted)]">支持新增、编辑、删除、订阅过滤与 OneBot 高级设置</div>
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
          <span>NapCat 路由</span>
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
            <span
              class="font-mono text-[10px]"
              :class="ch.enabled ? 'text-emerald-500' : 'text-[var(--skin-muted)]'"
            >
              {{ ch.enabled ? "● ENABLED" : "○ PAUSED" }}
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
            class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.toggleChannelPreview(ch.id)"
          >
            {{ ch.enabled ? "暂停" : "启用" }}
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.openSubFilter(ch.id)"
          >
            <SlidersHorizontal class="w-3 h-3" />
            <span>订阅</span>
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
</template>
