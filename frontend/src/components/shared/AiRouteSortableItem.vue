<script setup lang="ts">
import { ref } from "vue";
import { useSortable } from "@dnd-kit/vue/sortable";

const props = defineProps<{
  id: string;
  index: number;
  disabled?: boolean;
  isDimmed?: boolean;
  isNativeDragging?: boolean;
  dropPosition?: "above" | "below" | null;
}>();

const rowRef = ref<HTMLElement | null>(null);
const handleRef = ref<HTMLElement | null>(null);

const { isDragging } = useSortable({
  id: () => props.id,
  index: () => props.index,
  element: rowRef,
  handle: handleRef,
  disabled: () => Boolean(props.disabled),
});
</script>

<template>
  <div
    ref="rowRef"
    :data-testid="`ai-route-item-${index}`"
    draggable="true"
    class="p-2.5 sm:px-3 sm:py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 transition select-none"
    :class="[
      isDimmed ? 'opacity-55' : '',
      isDragging || isNativeDragging ? 'sk-sort-item-dragging' : '',
      dropPosition === 'above' ? 'border-t-2 border-t-[var(--skin-accent)]' : '',
      dropPosition === 'below' ? 'border-b-2 border-b-[var(--skin-accent)]' : '',
    ]"
    style="border-radius: var(--skin-radius-sm);"
  >
    <slot :handle-ref="(el: unknown) => { handleRef = (el as HTMLElement | null); }" />
  </div>
</template>
