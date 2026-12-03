<script setup lang="ts">
import { computed, ref } from "vue";
import { Users, X } from "lucide-vue-next";
import {
  groupDotColor,
  normalizeGroupKey,
  useArchiveStore,
  type ArchiveMember,
} from "@/core/stores/archive";

const store = useArchiveStore();
const open = ref(false);
const keyword = ref("");

const groupedMembers = computed(() => {
  const kw = keyword.value.trim().toLowerCase();
  const buckets: Record<string, ArchiveMember[]> = {
    nogizaka: [],
    sakurazaka: [],
    hinatazaka: [],
    other: [],
  };
  for (const m of store.members) {
    if (kw && !m.name.toLowerCase().includes(kw)) continue;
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
  open.value = false;
  await store.loadSection(store.section);
}
</script>

<template>
  <div class="relative inline-flex items-center gap-1.5 text-xs">
    <button
      type="button"
      class="inline-flex items-center gap-1.5 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:opacity-85 transition"
      style="border-radius: var(--skin-radius-sm);"
      @click="open = !open"
    >
      <Users class="w-3.5 h-3.5" />
      <span>{{ store.selectedMember || "全部成员" }}</span>
    </button>

    <button
      v-if="store.selectedMember"
      type="button"
      class="p-1 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
      style="border-radius: var(--skin-radius-sm);"
      aria-label="清除成员筛选"
      @click="pickMember('')"
    >
      <X class="w-3 h-3" />
    </button>

    <div
      v-if="open"
      class="absolute left-0 top-full mt-2 w-64 max-h-80 overflow-y-auto p-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-xl z-40 space-y-2"
      style="border-radius: var(--skin-radius-sm);"
    >
      <input
        v-model="keyword"
        type="search"
        placeholder="搜索成员名..."
        class="w-full px-2 py-1 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface-2)] focus:outline-none"
        style="border-radius: var(--skin-radius-sm);"
      />
      <button
        type="button"
        class="w-full text-left px-2 py-1 hover:bg-[var(--skin-surface-2)]"
        :class="!store.selectedMember ? 'font-semibold' : 'text-[var(--skin-muted)]'"
        @click="pickMember('')"
      >
        全部成员
      </button>
      <div v-for="grp in groupedMembers" :key="grp.key" class="space-y-1">
        <div class="px-2 pt-1 text-[10px] font-mono uppercase tracking-wider text-[var(--skin-muted)] flex items-center gap-1.5">
          <span class="w-2 h-2 rounded-full" :style="{ background: groupDotColor(grp.key) }"></span>
          {{ grp.label }} ({{ grp.items.length }})
        </div>
        <button
          v-for="m in grp.items"
          :key="m.name"
          type="button"
          class="w-full text-left px-2 py-1 hover:bg-[var(--skin-surface-2)] flex items-center justify-between"
          :class="store.selectedMember === m.name ? 'font-semibold' : ''"
          @click="pickMember(m.name)"
        >
          <span>{{ m.name }}</span>
          <span v-if="m.count" class="font-mono text-[10px] text-[var(--skin-muted)]">{{ m.count }}</span>
        </button>
      </div>
    </div>
  </div>
</template>
