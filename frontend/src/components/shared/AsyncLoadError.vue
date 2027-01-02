<script setup lang="ts">
function reloadPage() {
  window.location.reload();
}
</script>

<template>
  <div
    class="rounded-[var(--skin-radius)] border border-[var(--skin-border)] bg-[var(--skin-surface)] p-6 text-center space-y-3"
    role="alert"
  >
    <p class="text-sm text-[var(--skin-muted)]">模块加载失败，可能是网络波动或版本刚更新。</p>
    <button
      type="button"
      class="inline-flex items-center justify-center px-4 py-1.5 text-xs font-medium text-white transition hover:opacity-90"
      style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
      @click="reloadPage"
    >
      重新加载
    </button>
  </div>
</template>
