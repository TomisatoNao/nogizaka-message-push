<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Users } from "lucide-vue-next";
import {
  groupDotColor,
  normalizeGroupKey,
  useArchiveStore,
  type ArchiveMember,
} from "@/core/stores/archive";

const store = useArchiveStore();
const rootEl = ref<HTMLElement | null>(null);
const open = ref(false);
const keyword = ref("");

const isLettersTab = computed(() => store.section === "letters");

function displayNameOf(m?: ArchiveMember | null, fallback = ""): string {
  if (m) return (m.display || m.name).replace(/_/g, " ");
  return fallback.replace(/_/g, " ");
}

const currentMemberLabel = computed(() => {
  if (!store.selectedMember) return "选择成员";
  const hit = store.members.find((m) => m.name === store.selectedMember);
  return displayNameOf(hit, store.selectedMember);
});

const groupedMembers = computed(() => {
  const kw = keyword.value.trim().toLowerCase();
  const buckets: Record<string, ArchiveMember[]> = {
    nogizaka: [],
    sakurazaka: [],
    hinatazaka: [],
    other: [],
  };
  const source = isLettersTab.value
    ? store.members.filter((m) => (m.letters_total ?? 0) > 0)
    : store.members;
  const list = source.length ? source : store.members;
  for (const m of list) {
    const label = displayNameOf(m).toLowerCase();
    if (kw && !label.includes(kw) && !m.name.toLowerCase().includes(kw)) continue;
    buckets[normalizeGroupKey(m.group)].push(m);
  }
  return [
    { key: "nogizaka", label: "乃木坂46", items: buckets.nogizaka },
    { key: "sakurazaka", label: "櫻坂46", items: buckets.sakurazaka },
    { key: "hinatazaka", label: "日向坂46", items: buckets.hinatazaka },
    { key: "other", label: "其他", items: buckets.other },
  ].filter((g) => g.items.length > 0);
});

async function pickMember(name: string) {
  store.selectedMember = name;
  store.selectedMonth = "";
  store.selectedDate = "";
  open.value = false;
  await store.loadSection(store.section);
}

function onDocClick(e: MouseEvent) {
  if (open.value && rootEl.value && !rootEl.value.contains(e.target as Node)) {
    open.value = false;
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape") open.value = false;
}

onMounted(() => {
  document.addEventListener("click", onDocClick);
  window.addEventListener("keydown", onKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener("click", onDocClick);
  window.removeEventListener("keydown", onKeydown);
});
</script>

<template>
  <div ref="rootEl" class="relative inline-flex items-center gap-1.5 text-xs">
    <button
      type="button"
      class="inline-flex items-center gap-1.5 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:opacity-85 transition"
      style="border-radius: var(--skin-radius-sm);"
      @click="open = !open"
    >
      <Users class="w-3.5 h-3.5" />
      <span>{{ currentMemberLabel }}</span>
    </button>

    <div
      v-if="open"
      class="absolute right-0 sm:left-0 top-full mt-2 w-64 max-h-80 overflow-y-auto p-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-xl z-40 space-y-2"
      style="border-radius: var(--skin-radius-sm);"
    >
      <input
        v-model="keyword"
        type="search"
        placeholder="搜索成员名..."
        class="w-full px-2 py-1 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface-2)] focus:outline-none"
        style="border-radius: var(--skin-radius-sm);"
      />
      <div v-for="grp in groupedMembers" :key="grp.key" class="space-y-1">
        <div class="px-2 pt-1 text-[10px] font-mono uppercase tracking-wider text-[var(--skin-muted)] flex items-center gap-1.5">
          <span class="w-2 h-2 rounded-full" :style="{ background: groupDotColor(grp.key) }"></span>
          {{ grp.label }} ({{ grp.items.length }})
        </div>
        <button
          v-for="m in grp.items"
          :key="m.name"
          type="button"
          class="w-full text-left px-2 py-1 hover:bg-[var(--skin-surface-2)] flex items-center justify-between gap-2"
          :class="store.selectedMember === m.name ? 'font-semibold text-[var(--skin-accent)]' : ''"
          @click="pickMember(m.name)"
        >
          <span class="truncate">{{ displayNameOf(m) }}</span>
          <span class="font-mono text-[10px] text-[var(--skin-muted)] shrink-0">
            {{ isLettersTab ? `${m.letters_total ?? 0} 封` : (m.count ?? 0) }}
          </span>
        </button>
      </div>
    </div>
  </div>
</template>
