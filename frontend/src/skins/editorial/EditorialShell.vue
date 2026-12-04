<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { ArrowUp } from "lucide-vue-next";
import SkinSwitcher from "@/components/shared/SkinSwitcher.vue";
import { useArchiveStore } from "@/core/stores/archive";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";
import { apiRequest } from "@/core/api/client";

const route = useRoute();
const archiveStore = useArchiveStore();
const authStore = useAuthStore();
const skinStore = useSkinStore();
const appVersion = ref<string>("");
const showBackTop = ref(false);
const headerHiddenMobile = ref(false);
let lastScrollY = 0;

const isAdminRoute = computed(() => route.path.startsWith("/admin"));

function onArchiveNavClick(e?: Event) {
  if (skinStore.activeThemeItem?.type === "spa") {
    e?.preventDefault();
    window.location.assign("/v2/archive");
    return;
  }
  archiveStore.section = "home";
  void archiveStore.loadHome();
}

function onWindowScroll() {
  const y = window.scrollY || 0;
  showBackTop.value = y > 400;
  if (y <= 64) {
    headerHiddenMobile.value = false;
  } else if (y > lastScrollY + 6) {
    headerHiddenMobile.value = true;
  } else if (y < lastScrollY - 6) {
    headerHiddenMobile.value = false;
  }
  lastScrollY = y;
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
  <div class="sk-shell min-h-screen w-full max-w-full overflow-x-clip flex flex-col bg-[var(--skin-bg)] text-[var(--skin-text)]">
    <div class="max-w-6xl w-full mx-auto px-4 sm:px-8">
      <header
        class="sk-header w-full border-b border-[var(--skin-border)] transition-all duration-200 overflow-hidden md:overflow-visible md:max-h-none md:opacity-100 md:pt-7 md:pb-5"
        :class="headerHiddenMobile ? 'max-h-0 opacity-0 py-0 border-b-0 md:border-b' : 'max-h-40 opacity-100 pt-2.5 pb-2'"
      >
        <div class="sk-masthead-kicker flex items-center justify-between gap-2 text-[9px] md:text-[11px] tracking-[0.14em] md:tracking-[0.2em] uppercase text-[var(--skin-muted)] font-mono">
          <span class="truncate">SAKAMICHI ARCHIVE JOURNAL · V2</span>
        </div>
        <div class="mt-1.5 md:mt-3 flex flex-col md:flex-row md:items-end md:justify-between gap-2.5 md:gap-4">
          <h1 class="sk-title text-[24px] leading-tight md:text-3xl font-normal tracking-tight" style="font-family: var(--skin-serif);">
            {{ route.path.startsWith("/admin") ? "运行状态与投递名录" : "坂道通信与博客手账" }}
          </h1>
          <div class="w-full md:w-auto flex items-center justify-between gap-3 md:gap-5 text-xs">
            <nav class="sk-nav flex items-center gap-4 md:gap-5 tracking-wider">
              <a
                v-if="skinStore.activeThemeItem?.type === 'spa' && !skinStore.previewThemeId"
                href="/v2/archive"
                class="inline-flex items-center min-h-[36px] md:min-h-0 pb-1 transition text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
              >
                归档站
              </a>
              <RouterLink
                v-else
                to="/archive"
                class="inline-flex items-center min-h-[36px] md:min-h-0 pb-1 transition"
                :class="route.path.startsWith('/archive') ? 'border-b border-[var(--skin-text)] font-medium' : 'text-[var(--skin-muted)]'"
                @click="onArchiveNavClick"
              >
                归档站
              </RouterLink>
              <RouterLink
                v-if="authStore.isAdmin"
                to="/admin"
                class="inline-flex items-center min-h-[36px] md:min-h-0 pb-1 transition"
                :class="route.path.startsWith('/admin') ? 'border-b border-[var(--skin-text)] font-medium' : 'text-[var(--skin-muted)]'"
              >
                管理编目
              </RouterLink>
            </nav>
            <SkinSwitcher />
          </div>
        </div>
      </header>
    </div>
    <main class="sk-main max-w-6xl w-full mx-auto px-4 sm:px-8 pt-4 md:pt-8 pb-6 md:pb-8 flex-1 min-w-0">
      <slot />
    </main>
    <div class="max-w-6xl w-full mx-auto px-4 sm:px-8">
      <footer
        class="sk-footer w-full pt-5 border-t border-[var(--skin-border)] text-[11px] text-[var(--skin-muted)] flex flex-wrap items-center justify-between gap-3"
        style="padding-bottom: calc(4.5rem + env(safe-area-inset-bottom, 0px));"
      >
        <div class="flex flex-wrap items-center gap-3 font-mono">
          <span>Sakamichi Archive V2</span>
          <span v-if="appVersion">· {{ appVersion }}</span>
          <span>· {{ skinStore.activeThemeItem?.name || "日系纸媒杂志" }}</span>
        </div>
        <div class="flex flex-wrap items-center gap-4">
          <a
            v-if="skinStore.activeThemeItem?.type === 'spa' && !skinStore.previewThemeId"
            href="/v2/archive"
            class="hover:text-[var(--skin-text)]"
          >
            归档首页
          </a>
          <RouterLink v-else to="/archive" class="hover:text-[var(--skin-text)]" @click="onArchiveNavClick">归档首页</RouterLink>
          <RouterLink v-if="authStore.isAdmin" to="/admin" class="hover:text-[var(--skin-text)]">管理编目</RouterLink>
        </div>
      </footer>
    </div>

    <!-- V1-Parity Editorial Back-to-Top Button (fades in only when scrolled > 400px; stacked 12px above desktop search FAB; z-30 so sheets/modals cover it) -->
    <Transition name="fab-fade">
      <button
        v-if="showBackTop"
        type="button"
        class="sk-back-top fixed right-4 md:right-5 z-30 inline-flex items-center justify-center gap-1.5 min-h-[40px] min-w-[40px] px-3 py-2 text-xs border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] shadow-md transition"
        :style="{
          borderRadius: 'var(--skin-radius-sm)',
          bottom: isAdminRoute
            ? 'calc(4.75rem + env(safe-area-inset-bottom, 0px))'
            : 'calc(68px + env(safe-area-inset-bottom, 0px))',
        }"
        title="回到顶部"
        aria-label="回到顶部"
        @click="scrollToTop"
      >
        <ArrowUp class="w-3.5 h-3.5" />
        <span class="hidden sm:inline font-mono tracking-wider">TOP</span>
      </button>
    </Transition>
  </div>
</template>

<style scoped>
.fab-fade-enter-active,
.fab-fade-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}
.fab-fade-enter-from,
.fab-fade-leave-to {
  opacity: 0;
  transform: translateY(8px);
}
</style>
