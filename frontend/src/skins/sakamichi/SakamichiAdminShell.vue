<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch, computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Moon, Search, Sun } from "lucide-vue-next";
import AuthUserMenu from "@/components/shared/AuthUserMenu.vue";
import { useSkinStore } from "@/core/stores/skin";
import { ADMIN_TABS, buildAdminNavQuery, resolveAdminNav, type AdminTabId } from "@/core/utils/adminNav";
import triSlashUrl from "./assets/tri-slash.svg";

const route = useRoute();
const router = useRouter();
const skinStore = useSkinStore();

const activeTab = computed<AdminTabId>(() => resolveAdminNav(route.query.tab, route.query.sub).tab);
const desktopNavRef = ref<HTMLElement | null>(null);
const desktopLineRef = ref<HTMLElement | null>(null);
const mobileNavRef = ref<HTMLElement | null>(null);
const mobileLineRef = ref<HTMLElement | null>(null);

function syncNavSpringLine(immediate = false) {
  const pairs: Array<[HTMLElement | null, HTMLElement | null]> = [
    [desktopNavRef.value, desktopLineRef.value],
    [mobileNavRef.value, mobileLineRef.value],
  ];
  for (const [nav, line] of pairs) {
    if (!nav || !line) continue;
    const active = nav.querySelector(".nav-item.active") as HTMLElement | null;
    if (!active) continue;
    const navRect = nav.getBoundingClientRect();
    const btnRect = active.getBoundingClientRect();
    if (!navRect.width || !btnRect.width) continue;
    const left = btnRect.left - navRect.left + nav.scrollLeft;
    if (immediate) line.style.transition = "none";
    line.style.width = `${Math.round(btnRect.width)}px`;
    line.style.transform = `translateX(${Math.round(left)}px)`;
    line.classList.add("is-ready");
    nav.classList.add("has-spring-line");
    if (immediate) {
      void line.offsetWidth;
      line.style.transition = "";
    }
  }
}

let rafId = 0;
function scheduleSync(immediate = false) {
  if (rafId) cancelAnimationFrame(rafId);
  rafId = requestAnimationFrame(() => {
    rafId = 0;
    syncNavSpringLine(immediate);
  });
}

function handleResize() {
  syncNavSpringLine(true);
}

onMounted(() => {
  scheduleSync(true);
  window.addEventListener("resize", handleResize, { passive: true });
});

onBeforeUnmount(() => {
  if (rafId) cancelAnimationFrame(rafId);
  window.removeEventListener("resize", handleResize);
});

watch(activeTab, () => {
  nextTick(() => scheduleSync(false));
});

function goTab(id: AdminTabId) {
  router.replace({ query: buildAdminNavQuery(id) });
}

function goArchive() {
  router.push({ path: "/archive" });
}

function openCommandPalette() {
  window.dispatchEvent(new CustomEvent("sk:open-command-palette"));
}
</script>

<template>
  <div class="sk-admin-shell">
    <header class="topbar">
      <div class="topbar-inner">
        <div class="topbar-row1">
          <a class="brand" href="/admin" @click.prevent="goTab('overview')">
            <img :src="triSlashUrl" alt="" class="brand-logo" />
            <span class="brand-name">坂道后台</span>
          </a>

          <nav ref="desktopNavRef" class="topnav topnav-desktop" aria-label="管理后台导航">
            <span ref="desktopLineRef" class="nav-spring-line" aria-hidden="true" />
            <button
              v-for="tab in ADMIN_TABS"
              :key="tab.id"
              type="button"
              class="nav-item"
              :class="{ active: activeTab === tab.id }"
              :aria-current="activeTab === tab.id ? 'page' : undefined"
              @click="goTab(tab.id)"
            >
              {{ tab.label }}
            </button>
          </nav>

          <div class="topbar-right">
            <button
              type="button"
              class="icon-btn"
              title="快速跳转与命令 (Ctrl+K)"
              aria-label="打开命令面板"
              @click="openCommandPalette"
            >
              <Search :size="15" />
            </button>
            <button
              type="button"
              class="icon-btn"
              title="切换浅色 / 深色模式"
              :aria-label="skinStore.colorScheme === 'dark' ? '切换为浅色' : '切换为深色'"
              @click="skinStore.toggleColorScheme()"
            >
              <Sun v-if="skinStore.colorScheme === 'dark'" :size="15" />
              <Moon v-else :size="15" />
            </button>
            <AuthUserMenu />
            <button type="button" class="btn-admin" @click="goArchive">
              返回归档
            </button>
          </div>
        </div>

        <nav ref="mobileNavRef" class="topnav topnav-mobile" aria-label="移动端管理后台导航">
          <span ref="mobileLineRef" class="nav-spring-line" aria-hidden="true" />
          <button
            v-for="tab in ADMIN_TABS"
            :key="tab.id"
            type="button"
            class="nav-item"
            :class="{ active: activeTab === tab.id }"
            :aria-current="activeTab === tab.id ? 'page' : undefined"
            @click="goTab(tab.id)"
          >
            {{ tab.label }}
          </button>
        </nav>
      </div>
    </header>

    <main class="sk-admin-main">
      <slot />
    </main>

    <footer class="site-footer">
      <div class="footer-inner">
        <div class="footer-left">
          <img :src="triSlashUrl" alt="" class="footer-logo" />
          <span>坂道后台</span>
        </div>
        <div class="footer-right">SAKAMICHI ADMIN</div>
      </div>
    </footer>
  </div>
</template>
