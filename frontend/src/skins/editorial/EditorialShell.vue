<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import { ArrowUp, Home, MessageSquare, BookOpen, Images, Mail, Moon, Sun, ShieldCheck, ArrowLeft } from "lucide-vue-next";
import AuthUserMenu from "@/components/shared/AuthUserMenu.vue";
import { useArchiveStore, type ArchiveSection } from "@/core/stores/archive";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";
import { apiRequest } from "@/core/api/client";

const route = useRoute();
const router = useRouter();
const archiveStore = useArchiveStore();
const authStore = useAuthStore();
const skinStore = useSkinStore();
const appVersion = ref<string>("");
const showBackTop = ref(false);

const isAdminRoute = computed(() => route.path.startsWith("/admin"));
const isArchiveRoute = computed(() => route.path.startsWith("/archive"));

const ARCHIVE_TABS = computed<Array<{ id: ArchiveSection; label: string; icon: typeof Home }>>(() => {
  const base: Array<{ id: ArchiveSection; label: string; icon: typeof Home }> = [
    { id: "home", label: "首页", icon: Home },
    { id: "messages", label: "消息", icon: MessageSquare },
    { id: "blogs", label: "博客", icon: BookOpen },
    { id: "gallery", label: "相册", icon: Images },
  ];
  if (authStore.isAdmin) {
    base.push({ id: "letters", label: "信件", icon: Mail });
  }
  return base;
});

const ADMIN_TABS: Array<{ id: string; label: string }> = [
  { id: "overview", label: "运行状态" },
  { id: "accounts", label: "账号与成员" },
  { id: "channels", label: "推送通道" },
  { id: "settings", label: "监控与设置" },
  { id: "tasks", label: "归档与诊断" },
  { id: "ops", label: "日志与运维" },
  { id: "users", label: "用户权限" },
  { id: "themes", label: "主题与路由" },
];

const activeAdminTab = computed(() => {
  const raw = String(route.query.tab || "");
  if (raw === "schedule") return "settings";
  if (raw === "logs" || raw === "tools") return "ops";
  return ADMIN_TABS.some((t) => t.id === raw) ? raw : "overview";
});

function switchArchiveSection(id: ArchiveSection) {
  if (!isArchiveRoute.value) {
    void router.push("/archive").then(() => {
      void archiveStore.loadSection(id);
    });
    return;
  }
  void archiveStore.loadSection(id);
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function switchAdminTab(tabId: string) {
  void router.replace({ path: "/admin", query: tabId === "overview" ? {} : { tab: tabId } });
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function goHome() {
  if (!isArchiveRoute.value) {
    void router.push("/archive").then(() => {
      void archiveStore.loadSection("home");
    });
  } else {
    void archiveStore.loadSection("home");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
}

function onWindowScroll() {
  showBackTop.value = (window.scrollY || 0) > 360;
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
    <!-- Unified 64px Desktop / 56px Mobile Fixed Frosted-Glass Navbar -->
    <header
      class="sk-header sticky top-0 z-40 w-full h-14 md:h-16 border-b border-[var(--skin-border)] bg-[var(--skin-surface)]/85 backdrop-blur-xl transition-colors"
    >
      <div class="max-w-[1240px] h-full mx-auto px-3.5 sm:px-6 flex items-center justify-between gap-3">
        <!-- Brand Logo -->
        <button
          type="button"
          class="flex items-center gap-2 shrink-0 text-left group"
          @click="goHome"
        >
          <svg class="w-6 h-5 shrink-0" viewBox="0 0 36 28" fill="none" aria-hidden="true">
            <polygon points="8,3 14,3 8,25 2,25" fill="#7c4fb5" />
            <polygon points="17,3 23,3 17,25 11,25" fill="#e57ba5" />
            <polygon points="26,3 32,3 26,25 20,25" fill="#4aaee0" />
          </svg>
          <span class="sk-title text-[15px] md:text-base font-bold tracking-tight">坂道归档</span>
          <span
            v-if="isAdminRoute"
            class="px-2 py-0.5 text-[10px] font-medium bg-[var(--skin-surface-2)] text-[var(--skin-muted)] border border-[var(--skin-border)]"
            style="border-radius: 6px;"
          >
            管理后台
          </span>
        </button>

        <!-- Center Single-Row Navigation (Desktop >= 768px) -->
        <nav
          v-if="isAdminRoute"
          class="sk-nav hidden md:flex items-center gap-1 overflow-x-auto no-scrollbar min-w-0 py-1"
          aria-label="管理后台导航"
        >
          <button
            v-for="t in ADMIN_TABS"
            :key="t.id"
            type="button"
            class="shrink-0 whitespace-nowrap px-2.5 lg:px-3 py-1.5 text-xs font-medium transition"
            style="border-radius: var(--skin-radius-sm);"
            :class="activeAdminTab === t.id
              ? 'bg-[var(--skin-accent)] text-white shadow-sm'
              : 'text-[var(--skin-muted)] hover:text-[var(--skin-text)] hover:bg-[var(--skin-surface-2)]'"
            @click="switchAdminTab(t.id)"
          >
            {{ t.label }}
          </button>
        </nav>

        <nav
          v-else
          class="sk-nav hidden md:flex items-center gap-1.5 lg:gap-2"
          aria-label="归档站导航"
        >
          <button
            v-for="tab in ARCHIVE_TABS"
            :key="tab.id"
            type="button"
            class="relative px-3.5 py-2 text-sm font-medium transition"
            :class="isArchiveRoute && archiveStore.section === tab.id
              ? 'text-[var(--skin-accent)] font-semibold'
              : 'text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            @click="switchArchiveSection(tab.id)"
          >
            {{ tab.label }}
            <span
              v-if="isArchiveRoute && archiveStore.section === tab.id"
              class="absolute left-3 right-3 -bottom-[11px] h-[2.5px] rounded-full"
              style="background: var(--skin-accent);"
            />
          </button>
        </nav>

        <!-- Right Controls -->
        <div class="flex items-center gap-1.5 sm:gap-2 shrink-0 text-xs">
          <button
            v-if="skinStore.activePlugin.supportsLightMode"
            type="button"
            class="w-9 h-9 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface-2)]/80 text-[var(--skin-text)] hover:border-[var(--skin-accent)] inline-flex items-center justify-center transition"
            :aria-label="skinStore.colorScheme === 'dark' ? '切换浅色模式' : '切换深色模式'"
            :title="skinStore.colorScheme === 'dark' ? '切换浅色模式' : '切换深色模式'"
            @click="skinStore.toggleColorScheme()"
          >
            <Sun v-if="skinStore.colorScheme === 'dark'" class="w-4 h-4" />
            <Moon v-else class="w-4 h-4" />
          </button>

          <AuthUserMenu />

          <RouterLink
            v-if="isAdminRoute"
            to="/archive"
            class="inline-flex items-center gap-1.5 px-3 sm:px-3.5 h-9 font-medium text-white transition hover:opacity-90 shrink-0"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
          >
            <ArrowLeft class="w-3.5 h-3.5" />
            <span class="hidden sm:inline">返回归档站</span>
            <span class="sm:hidden">归档</span>
          </RouterLink>
          <RouterLink
            v-else-if="authStore.isAdmin"
            to="/admin"
            class="inline-flex items-center gap-1.5 px-3 sm:px-3.5 h-9 font-medium text-white transition hover:opacity-90 shrink-0"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
          >
            <ShieldCheck class="w-3.5 h-3.5" />
            <span class="hidden sm:inline">管理后台</span>
            <span class="sm:hidden">后台</span>
          </RouterLink>
          <RouterLink
            v-else-if="!authStore.isLoggedIn"
            to="/login"
            class="inline-flex items-center gap-1.5 px-3.5 h-9 font-medium border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition shrink-0"
            style="border-radius: var(--skin-radius-sm);"
          >
            登录
          </RouterLink>
        </div>
      </div>
    </header>

    <!-- Main Content -->
    <main class="sk-main max-w-[1240px] w-full mx-auto px-3.5 sm:px-6 pt-5 md:pt-7 pb-8 flex-1 min-w-0">
      <slot />
    </main>

    <!-- Unified Clean Footer -->
    <footer
      class="sk-footer max-w-[1240px] w-full mx-auto px-3.5 sm:px-6 pt-5 border-t border-[var(--skin-border)] text-[11px] text-[var(--skin-muted)] flex flex-wrap items-center justify-between gap-3"
      :style="isArchiveRoute ? 'padding-bottom: calc(5.2rem + env(safe-area-inset-bottom, 0px));' : 'padding-bottom: calc(2.5rem + env(safe-area-inset-bottom, 0px));'"
    >
      <div class="flex flex-wrap items-center gap-2.5 font-mono">
        <span class="font-sans font-medium text-[var(--skin-text)]/80">坂道时光归档</span>
        <span v-if="appVersion">· {{ appVersion }}</span>
        <span>· {{ skinStore.activeThemeItem?.name ?? "坂道时光归档" }}</span>
      </div>
      <div class="flex items-center gap-4">
        <RouterLink to="/archive" class="hover:text-[var(--skin-text)] transition">归档首页</RouterLink>
        <RouterLink v-if="authStore.isAdmin" to="/admin" class="hover:text-[var(--skin-text)] transition">管理后台</RouterLink>
      </div>
    </footer>

    <!-- Mobile Fixed 5-Tab Frosted Bottom Bar (Archive routes only, <768px) -->
    <nav
      v-if="isArchiveRoute"
      class="md:hidden fixed bottom-0 inset-x-0 z-40 border-t border-[var(--skin-border)] bg-[var(--skin-surface)]/92 backdrop-blur-xl grid"
      :class="ARCHIVE_TABS.length === 5 ? 'grid-cols-5' : 'grid-cols-4'"
      style="padding-bottom: env(safe-area-inset-bottom, 0px);"
      aria-label="移动端归档导航"
    >
      <button
        v-for="tab in ARCHIVE_TABS"
        :key="tab.id"
        type="button"
        class="flex flex-col items-center justify-center gap-0.5 py-2 text-[10px] font-medium transition"
        :class="archiveStore.section === tab.id ? 'text-[var(--skin-accent)] font-semibold' : 'text-[var(--skin-muted)]'"
        @click="switchArchiveSection(tab.id)"
      >
        <component :is="tab.icon" class="w-4 h-4" />
        <span>{{ tab.label }}</span>
      </button>
    </nav>

    <!-- Back-to-top button (stacked cleanly above search FAB on archive routes) -->
    <button
      v-if="showBackTop"
      type="button"
      class="sk-back-top fixed right-4 md:right-6 z-40 w-10 h-10 rounded-full flex items-center justify-center border border-[var(--skin-border)] bg-[var(--skin-surface)]/95 text-[var(--skin-text)] shadow-lg backdrop-blur-md hover:border-[var(--skin-accent)] hover:text-[var(--skin-accent)] transition"
      :style="isArchiveRoute
        ? 'bottom: calc(8.2rem + env(safe-area-inset-bottom, 0px));'
        : 'bottom: calc(2rem + env(safe-area-inset-bottom, 0px));'"
      aria-label="返回顶部"
      title="返回顶部"
      @click="scrollToTop"
    >
      <ArrowUp class="w-4 h-4" />
    </button>
  </div>
</template>
