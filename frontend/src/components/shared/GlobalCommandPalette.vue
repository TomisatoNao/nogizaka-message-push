<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight, Moon, RefreshCw, Search, Sun } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";
import { ADMIN_SUB_TABS, ADMIN_TABS, buildAdminNavQuery } from "@/core/utils/adminNav";
import { archiveHref, archiveTabs } from "@/core/utils/archiveNavigation";
import BaseModal from "@/components/shared/BaseModal.vue";

interface CommandItem {
  id: string;
  group: "后台模块" | "归档视图" | "快捷操作";
  label: string;
  hint: string;
  keywords: string;
  run: () => void | Promise<unknown>;
}

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const adminStore = useAdminStore();
const skinStore = useSkinStore();

const open = ref(false);
const query = ref("");
const activeIdx = ref(0);
const inputRef = ref<HTMLInputElement | null>(null);
const listRef = ref<HTMLElement | null>(null);

const isEnabledOnRoute = computed(() => {
  const name = String(route.name || "");
  return name === "admin" || name === "recap";
});

const allCommands = computed<CommandItem[]>(() => {
  const list: CommandItem[] = [];

  if (authStore.isAdmin) {
    for (const tab of ADMIN_TABS) {
      if (tab.id === "overview") {
        list.push({
          id: "admin-overview",
          group: "后台模块",
          label: "后台 · 总览",
          hint: "/admin",
          keywords: "overview admin 首页 状态 总览",
          run: () => router.push({ path: "/admin" }),
        });
        continue;
      }
      for (const sub of ADMIN_SUB_TABS[tab.id]) {
        const q = buildAdminNavQuery(tab.id, sub.id);
        list.push({
          id: `admin-${tab.id}-${sub.id}`,
          group: "后台模块",
          label: `${tab.label} · ${sub.label}`,
          hint: `/admin?tab=${tab.id}&sub=${sub.id}`,
          keywords: `${tab.label} ${sub.label} ${tab.id} ${sub.id}`,
          run: () => router.push({ path: "/admin", query: q }),
        });
      }
    }
  }

  for (const tab of archiveTabs) {
    if (tab.id === "letters" && !authStore.isAdmin) continue;
    const href = archiveHref(tab.id);
    list.push({
      id: `archive-${tab.id}`,
      group: "归档视图",
      label: `归档 · ${tab.label}`,
      hint: href,
      keywords: `archive 归档 ${tab.label} ${tab.id}`,
      run: () => router.push(href),
    });
  }

  if (authStore.isAdmin) {
    list.push({
      id: "recap",
      group: "归档视图",
      label: "周期回顾",
      hint: "/recap",
      keywords: "recap report 回顾 统计 图表 词云",
      run: () => router.push("/recap"),
    });
  }

  list.push({
    id: "act-theme",
    group: "快捷操作",
    label: skinStore.colorScheme === "dark" ? "切换为浅色主题" : "切换为深色主题",
    hint: "Light / Dark",
    keywords: "theme dark light 主题 深色 浅色 夜间",
    run: async () => {
      await skinStore.toggleColorScheme();
    },
  });

  if (authStore.isAdmin) {
    list.push({
      id: "act-poll",
      group: "快捷操作",
      label: "触发立即巡查",
      hint: "POST /api/poll",
      keywords: "poll sync 巡查 刷新 抓取",
      run: async () => {
        try {
          const res = await apiRequest<{ ok: boolean; message?: string }>("/api/poll", { method: "POST" });
          adminStore.showToast(res.message || "已触发立即巡查");
        } catch (err) {
          adminStore.showToast(err instanceof Error ? err.message : "触发巡查失败");
        }
      },
    });
  }

  return list;
});

const filteredCommands = computed(() => {
  const kw = query.value.trim().toLowerCase();
  if (!kw) return allCommands.value;
  return allCommands.value.filter(
    (c) =>
      c.label.toLowerCase().includes(kw) ||
      c.hint.toLowerCase().includes(kw) ||
      c.keywords.toLowerCase().includes(kw) ||
      c.group.toLowerCase().includes(kw),
  );
});

watch(filteredCommands, () => {
  activeIdx.value = 0;
});

watch(activeIdx, (idx) => {
  void nextTick(() => {
    const items = listRef.value?.querySelectorAll<HTMLElement>('[role="option"]');
    items?.[idx]?.scrollIntoView?.({ block: "nearest" });
  });
});

function openPalette() {
  open.value = true;
  query.value = "";
  activeIdx.value = 0;
  nextTick(() => {
    inputRef.value?.focus();
  });
}

function closePalette() {
  open.value = false;
}

async function runItem(item?: CommandItem) {
  if (!item) return;
  closePalette();
  await item.run();
}

function onKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    if (!isEnabledOnRoute.value) return;
    e.preventDefault();
    if (open.value) closePalette();
    else openPalette();
    return;
  }
  if (!open.value) return;
  if (e.key === "ArrowDown") {
    e.preventDefault();
    if (filteredCommands.value.length) {
      activeIdx.value = (activeIdx.value + 1) % filteredCommands.value.length;
    }
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    if (filteredCommands.value.length) {
      activeIdx.value = (activeIdx.value - 1 + filteredCommands.value.length) % filteredCommands.value.length;
    }
  } else if (e.key === "Enter") {
    e.preventDefault();
    void runItem(filteredCommands.value[activeIdx.value]);
  }
}

function onCustomOpen() {
  if (isEnabledOnRoute.value) {
    openPalette();
  }
}

onMounted(() => {
  window.addEventListener("keydown", onKeydown);
  window.addEventListener("sk:open-command-palette", onCustomOpen);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
  window.removeEventListener("sk:open-command-palette", onCustomOpen);
});
</script>

<template>
  <BaseModal
    :open="open"
    size="md"
    z-class="z-[70]"
    labelled-by="cmdPaletteTitle"
    @close="closePalette"
  >
    <template #header>
      <div class="shrink-0 flex items-center gap-2.5 px-4 py-3 border-b border-[var(--skin-border)]">
        <Search :size="16" class="shrink-0 text-[var(--skin-muted)]" />
        <label id="cmdPaletteTitle" class="sr-only" for="cmdPaletteInput">全局命令与快速跳转</label>
        <input
          id="cmdPaletteInput"
          ref="inputRef"
          v-model="query"
          type="search"
          class="flex-1 min-w-0 bg-transparent text-sm text-[var(--skin-text)] placeholder:text-[var(--skin-muted)] focus:outline-none"
          placeholder="搜索后台模块、归档视图或快捷操作…（↑↓ 选择 · Enter 跳转）"
          autocomplete="off"
        />
        <kbd class="hidden sm:inline-flex items-center px-1.5 py-0.5 text-[10px] font-mono text-[var(--skin-muted)] bg-[var(--skin-surface-2)] border border-[var(--skin-border)] rounded">
          ESC
        </kbd>
      </div>
    </template>

    <div class="p-2 max-h-[58vh] overflow-y-auto">
      <div v-if="!filteredCommands.length" class="py-8 text-center text-xs text-[var(--skin-muted)]">
        未找到匹配「{{ query }}」的命令或页面
      </div>
      <div v-else ref="listRef" class="space-y-0.5" role="listbox" aria-label="命令候选">
        <button
          v-for="(item, idx) in filteredCommands"
          :key="item.id"
          type="button"
          role="option"
          :aria-selected="idx === activeIdx"
          class="w-full flex items-center justify-between gap-3 px-3 py-2.5 rounded-skin-sm text-left text-xs transition"
          :class="
            idx === activeIdx
              ? 'bg-[color-mix(in_srgb,var(--skin-accent)_14%,transparent)] text-[var(--skin-text)]'
              : 'text-[var(--skin-text)] hover:bg-[var(--skin-surface-2)]'
          "
          @mouseenter="activeIdx = idx"
          @click="runItem(item)"
        >
          <div class="min-w-0 flex items-center gap-2.5">
            <Moon v-if="item.id === 'act-theme' && skinStore.colorScheme === 'light'" :size="14" class="shrink-0 text-[var(--skin-accent)]" />
            <Sun v-else-if="item.id === 'act-theme'" :size="14" class="shrink-0 text-[var(--skin-accent)]" />
            <RefreshCw v-else-if="item.id === 'act-poll'" :size="14" class="shrink-0 text-[var(--skin-accent)]" />
            <ArrowRight v-else :size="14" class="shrink-0 text-[var(--skin-muted)]" />
            <div class="min-w-0">
              <div class="font-medium truncate">{{ item.label }}</div>
              <div class="text-[10.5px] font-mono text-[var(--skin-muted)] truncate">{{ item.hint }}</div>
            </div>
          </div>
          <span class="shrink-0 px-1.5 py-0.5 rounded bg-[var(--skin-surface-2)] border border-[var(--skin-border)] text-[10px] text-[var(--skin-muted)]">
            {{ item.group }}
          </span>
        </button>
      </div>
    </div>
  </BaseModal>
</template>
