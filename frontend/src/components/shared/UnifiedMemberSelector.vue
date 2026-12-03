<script setup lang="ts">
import { computed, ref } from "vue";
import { ChevronDown, ChevronUp, Search, Users, Check } from "lucide-vue-next";
import MobileFilterBottomSheet from "@/components/shared/MobileFilterBottomSheet.vue";
import { groupDotColor, normalizeGroupKey } from "@/core/stores/archive";

export interface UnifiedMemberItem {
  value: string;
  label: string;
  group?: string;
  count?: number;
  countUnit?: string;
}

const props = withDefaults(
  defineProps<{
    modelValue: string;
    options: UnifiedMemberItem[];
    mode?: "inline" | "sheet";
    allowAll?: boolean;
    allLabel?: string;
    sheetTitle?: string;
    placeholder?: string;
    countUnit?: string;
    triggerLabelOverride?: string;
  }>(),
  {
    mode: "inline",
    allowAll: true,
    allLabel: "全部成员",
    sheetTitle: "选择成员",
    placeholder: "搜索成员姓名...",
    countUnit: "",
    triggerLabelOverride: "",
  },
);

const emit = defineEmits<{
  (e: "update:modelValue", value: string): void;
  (e: "change", value: string): void;
}>();

const open = ref(false);
const query = ref("");

const selectedItem = computed(() =>
  props.options.find((o) => o.value === props.modelValue) || null,
);

const displayButtonText = computed(() => {
  if (props.triggerLabelOverride) return props.triggerLabelOverride;
  if (selectedItem.value) {
    const c = selectedItem.value.count;
    const u = selectedItem.value.countUnit ?? props.countUnit;
    return c !== undefined && c > 0
      ? `${selectedItem.value.label} (${c.toLocaleString()}${u})`
      : selectedItem.value.label;
  }
  return `${props.allLabel} (${props.options.length})`;
});

const groupedSections = computed(() => {
  const kw = query.value.trim().toLowerCase();
  const buckets: Record<string, UnifiedMemberItem[]> = {
    nogizaka: [],
    sakurazaka: [],
    hinatazaka: [],
    other: [],
  };
  for (const item of props.options) {
    if (
      kw &&
      !item.label.toLowerCase().includes(kw) &&
      !item.value.toLowerCase().includes(kw)
    ) {
      continue;
    }
    const gk = normalizeGroupKey(item.group);
    buckets[gk].push(item);
  }
  return [
    { key: "nogizaka", label: "乃木坂46", items: buckets.nogizaka },
    { key: "sakurazaka", label: "櫻坂46", items: buckets.sakurazaka },
    { key: "hinatazaka", label: "日向坂46", items: buckets.hinatazaka },
    { key: "other", label: "其他", items: buckets.other },
  ].filter((s) => s.items.length > 0);
});

function toggleOpen() {
  open.value = !open.value;
  if (open.value) query.value = "";
}

function pick(val: string) {
  emit("update:modelValue", val);
  emit("change", val);
  open.value = false;
}
</script>

<template>
  <div class="w-full min-w-0 text-xs">
    <!-- Trigger Button (matches unified 40px toolbar / drawer control height) -->
    <button
      type="button"
      class="w-full min-h-[40px] px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition flex items-center justify-between gap-2"
      style="border-radius: var(--skin-radius-sm);"
      @click="toggleOpen"
    >
      <span class="inline-flex items-center gap-2 min-w-0">
        <Users class="w-3.5 h-3.5 text-[var(--skin-muted)] shrink-0" />
        <span class="truncate font-medium">{{ displayButtonText }}</span>
      </span>
      <ChevronUp v-if="mode === 'inline' && open" class="w-3.5 h-3.5 text-[var(--skin-muted)] shrink-0" />
      <ChevronDown v-else class="w-3.5 h-3.5 text-[var(--skin-muted)] shrink-0" />
    </button>

    <!-- Mode 1: Inline Expandable List inside Bottom Sheet (NEVER absolute/floating, zero left overflow) -->
    <div
      v-if="mode === 'inline' && open"
      class="mt-2 w-full border border-[var(--skin-border)] bg-[var(--skin-bg)] overflow-hidden"
      style="border-radius: var(--skin-radius-sm);"
    >
      <div class="p-2 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)]">
        <div class="relative">
          <Search class="w-3.5 h-3.5 text-[var(--skin-muted)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            v-model="query"
            type="search"
            :placeholder="placeholder"
            class="w-full min-h-[38px] pl-8 pr-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] focus:outline-none focus:border-[var(--skin-accent)]"
            style="border-radius: var(--skin-radius-sm);"
          />
        </div>
      </div>

      <div class="max-h-56 overflow-y-auto divide-y divide-[var(--skin-border)]/50">
        <button
          v-if="allowAll && !query.trim()"
          type="button"
          class="w-full min-h-[40px] px-3 py-2 flex items-center justify-between gap-2 text-left transition"
          :class="!modelValue ? 'text-[var(--skin-accent)] font-semibold bg-[var(--skin-surface-2)]' : 'hover:bg-[var(--skin-surface-2)]'"
          @click="pick('')"
        >
          <span>{{ allLabel }}</span>
          <span class="inline-flex items-center gap-1.5 font-mono tabular-nums text-[11px] text-[var(--skin-muted)]">
            <span>{{ options.length }} 人</span>
            <Check v-if="!modelValue" class="w-3.5 h-3.5 text-[var(--skin-accent)]" />
          </span>
        </button>

        <div v-for="sec in groupedSections" :key="sec.key">
          <div class="px-3 py-1.5 text-[10px] font-mono uppercase tracking-wider text-[var(--skin-muted)] bg-[var(--skin-surface-2)]/70 flex items-center gap-1.5">
            <span class="w-2 h-2 rounded-full shrink-0" :style="{ background: groupDotColor(sec.key) }"></span>
            <span>{{ sec.label }} ({{ sec.items.length }})</span>
          </div>
          <button
            v-for="item in sec.items"
            :key="item.value"
            type="button"
            class="w-full min-h-[40px] px-3 py-2 flex items-center justify-between gap-2 text-left transition"
            :class="modelValue === item.value ? 'text-[var(--skin-accent)] font-semibold bg-[var(--skin-surface-2)]' : 'hover:bg-[var(--skin-surface-2)]'"
            @click="pick(item.value)"
          >
            <span class="truncate">{{ item.label }}</span>
            <span class="inline-flex items-center gap-1.5 font-mono tabular-nums text-[11px] text-[var(--skin-muted)] shrink-0">
              <span v-if="item.count !== undefined">{{ item.count.toLocaleString() }}{{ item.countUnit ?? countUnit }}</span>
              <Check v-if="modelValue === item.value" class="w-3.5 h-3.5 text-[var(--skin-accent)]" />
            </span>
          </button>
        </div>

        <div v-if="!groupedSections.length" class="py-5 text-center text-[var(--skin-muted)]">
          未找到匹配的成员
        </div>
      </div>
    </div>

    <!-- Mode 2: Standalone Bottom Sheet Picker (used in Gallery toolbar & Letters single-row toolbar) -->
    <MobileFilterBottomSheet
      v-if="mode === 'sheet'"
      :open="open"
      :title="sheetTitle"
      :show-reset="allowAll && Boolean(modelValue)"
      @close="open = false"
      @reset="pick('')"
    >
      <div class="relative">
        <Search class="w-3.5 h-3.5 text-[var(--skin-muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          v-model="query"
          type="search"
          :placeholder="placeholder"
          class="w-full min-h-[40px] pl-9 pr-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] focus:outline-none focus:border-[var(--skin-accent)]"
          style="border-radius: var(--skin-radius-sm);"
        />
      </div>

      <div class="border border-[var(--skin-border)] bg-[var(--skin-bg)] divide-y divide-[var(--skin-border)]/50 overflow-hidden" style="border-radius: var(--skin-radius-sm);">
        <button
          v-if="allowAll && !query.trim()"
          type="button"
          class="w-full min-h-[42px] px-3 py-2 flex items-center justify-between gap-2 text-left transition"
          :class="!modelValue ? 'text-[var(--skin-accent)] font-semibold bg-[var(--skin-surface-2)]' : 'hover:bg-[var(--skin-surface-2)]'"
          @click="pick('')"
        >
          <span>{{ allLabel }}</span>
          <span class="inline-flex items-center gap-1.5 font-mono tabular-nums text-[11px] text-[var(--skin-muted)]">
            <span>{{ options.length }} 人</span>
            <Check v-if="!modelValue" class="w-3.5 h-3.5 text-[var(--skin-accent)]" />
          </span>
        </button>

        <div v-for="sec in groupedSections" :key="sec.key">
          <div class="px-3 py-1.5 text-[10px] font-mono uppercase tracking-wider text-[var(--skin-muted)] bg-[var(--skin-surface-2)]/70 flex items-center gap-1.5">
            <span class="w-2 h-2 rounded-full shrink-0" :style="{ background: groupDotColor(sec.key) }"></span>
            <span>{{ sec.label }} ({{ sec.items.length }})</span>
          </div>
          <button
            v-for="item in sec.items"
            :key="item.value"
            type="button"
            class="w-full min-h-[42px] px-3 py-2 flex items-center justify-between gap-2 text-left transition"
            :class="modelValue === item.value ? 'text-[var(--skin-accent)] font-semibold bg-[var(--skin-surface-2)]' : 'hover:bg-[var(--skin-surface-2)]'"
            @click="pick(item.value)"
          >
            <span class="truncate">{{ item.label }}</span>
            <span class="inline-flex items-center gap-1.5 font-mono tabular-nums text-[11px] text-[var(--skin-muted)] shrink-0">
              <span v-if="item.count !== undefined">{{ item.count.toLocaleString() }}{{ item.countUnit ?? countUnit }}</span>
              <Check v-if="modelValue === item.value" class="w-3.5 h-3.5 text-[var(--skin-accent)]" />
            </span>
          </button>
        </div>

        <div v-if="!groupedSections.length" class="py-6 text-center text-[var(--skin-muted)]">
          未找到匹配的成员
        </div>
      </div>
    </MobileFilterBottomSheet>
  </div>
</template>
