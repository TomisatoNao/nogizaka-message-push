<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ChevronDown, ChevronRight, Search, Users } from "lucide-vue-next";
import { groupDotColor, normalizeGroupKey } from "@/core/stores/archive";

export interface GroupedMemberOption {
  value: string;
  label: string;
  group?: string;
  count?: number;
  countUnit?: string;
  avatar?: string;
  isSpecial?: boolean;
}

const props = withDefaults(
  defineProps<{
    modelValue: string;
    options: GroupedMemberOption[];
    allLabel?: string;
    countUnit?: string;
    placeholder?: string;
    fullWidth?: boolean;
    allowAll?: boolean;
    triggerLabelOverride?: string;
  }>(),
  {
    allLabel: "全部成员",
    countUnit: "",
    placeholder: "输入姓名快速查找...",
    fullWidth: false,
    allowAll: true,
    triggerLabelOverride: "",
  },
);

const emit = defineEmits<{
  (e: "update:modelValue", value: string): void;
  (e: "change", value: string): void;
}>();

const open = ref(false);
const query = ref("");
const rootEl = ref<HTMLElement | null>(null);
const expanded = ref<Record<string, boolean>>({});

const GROUP_ORDER = ["nogizaka", "sakurazaka", "hinatazaka", "special", "other"] as const;
const GROUP_TITLES: Record<string, string> = {
  nogizaka: "乃木坂46",
  sakurazaka: "櫻坂46",
  hinatazaka: "日向坂46",
  special: "期别 / 官方与特别栏目",
  other: "其他成员",
};

function resolveGroupKey(opt: GroupedMemberOption): string {
  if (opt.isSpecial) return "special";
  const g = normalizeGroupKey(opt.group || "");
  if (g === "nogizaka" || g === "sakurazaka" || g === "hinatazaka") return g;
  return "other";
}

const groupedSections = computed(() => {
  const q = query.value.trim().toLowerCase();
  const map = new Map<string, GroupedMemberOption[]>();
  for (const opt of props.options) {
    if (q && !opt.label.toLowerCase().includes(q) && !opt.value.toLowerCase().includes(q)) {
      continue;
    }
    const gk = resolveGroupKey(opt);
    if (!map.has(gk)) map.set(gk, []);
    map.get(gk)!.push(opt);
  }
  return GROUP_ORDER.filter((k) => (map.get(k)?.length ?? 0) > 0).map((k) => ({
    key: k,
    title: GROUP_TITLES[k] || k,
    dot: k === "special" || k === "other" ? "#94a3b8" : groupDotColor(k),
    items: map.get(k)!,
  }));
});

const allExpanded = computed(() => {
  const keys = groupedSections.value.map((s) => s.key);
  return keys.length > 0 && keys.every((k) => expanded.value[k]);
});

const selectedOption = computed(() =>
  props.options.find((o) => o.value === props.modelValue) || null,
);

const personalCount = computed(() => props.options.filter((o) => !o.isSpecial).length);

const buttonText = computed(() => {
  if (props.triggerLabelOverride) return props.triggerLabelOverride;
  if (selectedOption.value) {
    const c = selectedOption.value.count;
    const u = selectedOption.value.countUnit ?? props.countUnit;
    return c !== undefined && c > 0 ? `${selectedOption.value.label} (${c.toLocaleString()}${u})` : selectedOption.value.label;
  }
  return `${props.allLabel} (${personalCount.value || props.options.length})`;
});

watch(open, (isOpen) => {
  if (isOpen) {
    query.value = "";
    // Auto-expand the group containing the currently selected member (or expand if only 1 group)
    const sections = groupedSections.value;
    if (sections.length === 1) {
      expanded.value = { [sections[0].key]: true };
    } else if (selectedOption.value) {
      const gk = resolveGroupKey(selectedOption.value);
      expanded.value = { ...expanded.value, [gk]: true };
    }
  }
});

function toggleGroup(key: string) {
  expanded.value = { ...expanded.value, [key]: !expanded.value[key] };
}

function toggleAllGroups() {
  const nextVal = !allExpanded.value;
  const next: Record<string, boolean> = {};
  for (const sec of groupedSections.value) {
    next[sec.key] = nextVal;
  }
  expanded.value = next;
}

function isGroupExpanded(key: string): boolean {
  if (query.value.trim()) return true;
  return Boolean(expanded.value[key]);
}

function selectValue(val: string) {
  emit("update:modelValue", val);
  emit("change", val);
  open.value = false;
}

function onDocClick(e: MouseEvent) {
  if (open.value && rootEl.value && !rootEl.value.contains(e.target as Node)) {
    open.value = false;
  }
}

onMounted(() => document.addEventListener("click", onDocClick));
onBeforeUnmount(() => document.removeEventListener("click", onDocClick));
</script>

<template>
  <div ref="rootEl" class="relative text-xs" :class="fullWidth ? 'block w-full' : 'block w-full md:inline-block md:w-auto'">
    <button
      type="button"
      class="inline-flex items-center justify-between gap-2 px-3 py-2 md:py-1.5 min-h-[40px] md:min-h-0 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition"
      :class="fullWidth ? 'w-full' : 'w-full md:w-auto md:min-w-[148px] md:max-w-[230px]'"
      style="border-radius: var(--skin-radius-sm);"
      @click="open = !open"
    >
      <span class="truncate">{{ buttonText }}</span>
      <ChevronDown class="w-3.5 h-3.5 text-[var(--skin-muted)] shrink-0" />
    </button>

    <div
      v-if="open"
      class="absolute left-0 top-full mt-1.5 z-50 w-full md:w-80 max-w-[calc(100vw-32px)] border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden"
      style="border-radius: var(--skin-radius);"
    >
      <!-- Search & Expand All Header -->
      <div class="p-2.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2">
        <div class="relative">
          <Search class="w-3.5 h-3.5 text-[var(--skin-muted)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            v-model="query"
            type="search"
            :placeholder="placeholder"
            class="w-full pl-8 pr-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-xs focus:outline-none focus:border-[var(--skin-accent)]"
            style="border-radius: var(--skin-radius-sm);"
          />
        </div>
        <div class="flex items-center justify-between text-[11px] text-[var(--skin-muted)] px-0.5">
          <button
            type="button"
            class="hover:text-[var(--skin-accent)] transition"
            @click="toggleAllGroups"
          >
            {{ allExpanded ? "全部折叠" : "全部展开" }}
          </button>
          <span class="font-mono">共 {{ personalCount || options.length }} 人</span>
        </div>
      </div>

      <!-- Scrollable Collapsible Group List -->
      <div class="max-h-80 overflow-y-auto divide-y divide-[var(--skin-border)]/60">
        <!-- All Members Entry -->
        <button
          v-if="allowAll && !query.trim()"
          type="button"
          class="w-full px-3 py-2 flex items-center justify-between gap-2 text-left hover:bg-[var(--skin-surface-2)] transition"
          :class="!modelValue ? 'bg-[var(--skin-surface-2)] font-semibold text-[var(--skin-accent)]' : ''"
          @click="selectValue('')"
        >
          <span class="inline-flex items-center gap-2">
            <Users class="w-3.5 h-3.5 shrink-0" />
            <span>{{ allLabel }}</span>
          </span>
          <span class="font-mono text-[11px] text-[var(--skin-muted)]">{{ personalCount || options.length }} 人</span>
        </button>

        <!-- Group Accordion Sections -->
        <div v-for="sec in groupedSections" :key="sec.key">
          <button
            type="button"
            class="w-full px-3 py-2 flex items-center justify-between gap-2 text-left bg-[var(--skin-surface-2)]/50 hover:bg-[var(--skin-surface-2)] transition"
            @click="toggleGroup(sec.key)"
          >
            <span class="inline-flex items-center gap-2 font-medium">
              <span class="w-2 h-2 rounded-full shrink-0" :style="{ background: sec.dot }"></span>
              <span>{{ sec.title }}</span>
            </span>
            <span class="inline-flex items-center gap-1 font-mono text-[11px] text-[var(--skin-muted)]">
              <span>{{ sec.items.length }} {{ sec.key === "special" ? "项" : "人" }}</span>
              <ChevronDown v-if="isGroupExpanded(sec.key)" class="w-3.5 h-3.5" />
              <ChevronRight v-else class="w-3.5 h-3.5" />
            </span>
          </button>

          <div v-if="isGroupExpanded(sec.key)" class="py-1 bg-[var(--skin-surface)]">
            <button
              v-for="opt in sec.items"
              :key="`${sec.key}-${opt.value}`"
              type="button"
              class="w-full pl-6 pr-3 py-1.5 flex items-center justify-between gap-2 text-left hover:bg-[var(--skin-surface-2)] transition"
              :class="modelValue === opt.value ? 'bg-[var(--skin-surface-2)] text-[var(--skin-accent)] font-medium' : ''"
              @click="selectValue(opt.value)"
            >
              <span class="inline-flex items-center gap-2 min-w-0">
                <img
                  v-if="opt.avatar"
                  :src="opt.avatar"
                  alt=""
                  loading="lazy"
                  class="w-5 h-5 rounded-full object-cover border border-[var(--skin-border)] shrink-0"
                />
                <span class="truncate">{{ opt.label }}</span>
              </span>
              <span v-if="opt.count !== undefined && opt.count > 0" class="font-mono text-[10px] text-[var(--skin-muted)] shrink-0">
                {{ opt.count.toLocaleString() }}{{ opt.countUnit ?? countUnit }}
              </span>
            </button>
          </div>
        </div>

        <div v-if="!groupedSections.length" class="py-6 text-center text-[var(--skin-muted)]">
          未找到匹配成员
        </div>
      </div>
    </div>
  </div>
</template>
