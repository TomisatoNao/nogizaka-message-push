<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    revision?: string;
    variant?: "sakamichi" | "editorial";
    showEmpty?: boolean;
  }>(),
  {
    revision: "",
    variant: "sakamichi",
    showEmpty: false,
  },
);

const fullRevision = computed(() => String(props.revision || "").trim());
const shortRevision = computed(() => {
  if (!fullRevision.value) return "readonly";
  return fullRevision.value.length > 8 ? fullRevision.value.slice(0, 8) : fullRevision.value;
});
const visible = computed(() => Boolean(fullRevision.value || props.showEmpty));
const tooltip = computed(() => (fullRevision.value ? `配置快照修订号：${fullRevision.value}` : ""));
</script>

<template>
  <span
    v-if="visible"
    data-testid="admin-rev-pill"
    :title="tooltip || undefined"
    :class="
      variant === 'sakamichi'
        ? 'sk-ov-pill'
        : 'inline-flex items-center px-1.5 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] normal-case tracking-normal select-text'
    "
    :style="variant === 'editorial' ? 'border-radius: var(--skin-radius-sm);' : undefined"
  >rev: {{ shortRevision }}</span>
</template>
