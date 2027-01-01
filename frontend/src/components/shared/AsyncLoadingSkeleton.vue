<template>
  <div
    class="rounded-[var(--skin-radius)] border border-[var(--skin-border)] bg-[var(--skin-surface)] p-5 space-y-3"
    role="status"
    aria-busy="true"
    aria-label="组件加载中"
  >
    <div class="async-sk-bar h-4 w-1/3 rounded" />
    <div class="async-sk-bar h-3.5 w-full rounded" />
    <div class="async-sk-bar h-3.5 w-5/6 rounded" />
    <div class="async-sk-bar h-24 w-full rounded-lg mt-2" />
  </div>
</template>

<style scoped>
.async-sk-bar {
  background: linear-gradient(
    90deg,
    var(--skin-surface-2) 25%,
    color-mix(in srgb, var(--skin-surface) 60%, var(--skin-surface-2)) 50%,
    var(--skin-surface-2) 75%
  );
  background-size: 200% 100%;
  animation: asyncSkShimmer 1.35s ease-in-out infinite;
}
@keyframes asyncSkShimmer {
  0% { background-position: -200% 0; }
  100% { background-position: 200% 0; }
}
@media (prefers-reduced-motion: reduce) {
  .async-sk-bar {
    animation: none;
  }
}
</style>
