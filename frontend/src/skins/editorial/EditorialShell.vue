<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { ArrowUp } from "lucide-vue-next";
import SkinSwitcher from "@/components/shared/SkinSwitcher.vue";
import { useArchiveStore } from "@/core/stores/archive";
import { useAuthStore } from "@/core/stores/auth";
import { apiRequest } from "@/core/api/client";

const route = useRoute();
const archiveStore = useArchiveStore();
const authStore = useAuthStore();
const appVersion = ref<string>("");
const showBackTop = ref(false);

const isAdminRoute = computed(() => route.path.startsWith("/admin"));

function onArchiveNavClick() {
  archiveStore.section = "home";
  void archiveStore.loadHome();
}

function onWindowScroll() {
  showBackTop.value = window.scrollY > 400;
}

function scrollToTop() {
  window.scrollTo({ top: 0, behavior: "smooth" });
}

onMounted(async () => {
  window.addEventListener("scroll", onWindowScroll, { passive: true });
  onWindowScroll();
  try {
    const h = await apiRequest<{ version?: string; git_sha?: string }>("/api/health");
    appVersion.value = h.version || h.git_sha || "";
  } catch {
    // Non-critical footer metadata.
  }
});

onBeforeUnmount(() => {
  window.removeEventListener("scroll", onWindowScroll);
});
</script>

<template>
  <div class="min-h-screen flex flex-col bg-[var(--skin-bg)] text-[var(--skin-text)]">
    <header class="max-w-6xl w-full mx-auto px-6 sm:px-8 pt-7 pb-5 border-b border-[var(--skin-border)]">
      <div class="flex items-center justify-between text-[11px] tracking-[0.2em] uppercase text-[var(--skin-muted)] font-mono">
        <span>SAKAMICHI ARCHIVE JOURNAL · V2</span>
        <a href="/archive" class="hover:underline">返回旧版 ↗</a>
      </div>
      <div class="mt-3 flex flex-wrap items-end justify-between gap-4">
        <h1 class="text-2xl sm:text-3xl font-normal tracking-tight" style="font-family: var(--skin-serif);">
          {{ route.path.startsWith("/admin") ? "运行状态与投递名录" : "坂道通信与博客手账" }}
        </h1>
        <div class="flex flex-wrap items-center gap-5 text-xs">
          <nav class="flex items-center gap-5 tracking-wider">
            <RouterLink
              to="/archive"
              class="pb-1 transition"
              :class="route.path.startsWith('/archive') ? 'border-b border-[var(--skin-text)] font-medium' : 'text-[var(--skin-muted)]'"
              @click="onArchiveNavClick"
            >
              归档站
            </RouterLink>
            <RouterLink
              v-if="authStore.isAdmin"
              to="/admin"
              class="pb-1 transition"
              :class="route.path.startsWith('/admin') ? 'border-b border-[var(--skin-text)] font-medium' : 'text-[var(--skin-muted)]'"
            >
              管理编目
            </RouterLink>
          </nav>
          <SkinSwitcher />
        </div>
      </div>
    </header>
    <main class="max-w-6xl w-full mx-auto px-6 sm:px-8 py-8 flex-1">
      <slot />
    </main>
    <footer class="max-w-6xl w-full mx-auto px-6 sm:px-8 py-5 border-t border-[var(--skin-border)] text-[11px] text-[var(--skin-muted)] flex flex-wrap items-center justify-between gap-3">
      <div class="flex flex-wrap items-center gap-3 font-mono">
        <span>Sakamichi Archive V2</span>
        <span v-if="appVersion">· {{ appVersion }}</span>
        <span>· 日系纸媒杂志主题</span>
      </div>
      <div class="flex flex-wrap items-center gap-4">
        <RouterLink to="/archive" class="hover:text-[var(--skin-text)]" @click="onArchiveNavClick">归档首页</RouterLink>
        <RouterLink v-if="authStore.isAdmin" to="/admin" class="hover:text-[var(--skin-text)]">管理编目</RouterLink>
        <a href="/archive" class="hover:text-[var(--skin-text)]">旧版归档 ↗</a>
        <a v-if="authStore.isAdmin" href="/" class="hover:text-[var(--skin-text)]">旧版后台 ↗</a>
      </div>
    </footer>

    <!-- V1-Parity Editorial Back-to-Top Button (appears when scrolled > 400px) -->
    <button
      v-if="showBackTop"
      type="button"
      class="fixed right-5 z-40 inline-flex items-center gap-1.5 px-3 py-2 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] shadow-md transition"
      :class="isAdminRoute ? 'bottom-20' : 'bottom-16'"
      style="border-radius: var(--skin-radius-sm);"
      title="回到顶部"
      aria-label="回到顶部"
      @click="scrollToTop"
    >
      <ArrowUp class="w-3.5 h-3.5" />
      <span class="hidden sm:inline font-mono tracking-wider">TOP</span>
    </button>
  </div>
</template>
