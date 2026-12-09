<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import AuthUserMenu from "@/components/shared/AuthUserMenu.vue";
import { useSkinStore } from "@/core/stores/skin";
import { ADMIN_TABS, buildAdminNavQuery, resolveAdminNav, type AdminTabId } from "@/core/utils/adminNav";
import triSlashUrl from "./assets/tri-slash.svg";

const route = useRoute();
const router = useRouter();
const skinStore = useSkinStore();

const activeTab = computed<AdminTabId>(() => resolveAdminNav(route.query.tab, route.query.sub).tab);

function goTab(id: AdminTabId) {
  router.replace({ query: buildAdminNavQuery(id) });
}

function goArchive() {
  router.push({ path: "/archive" });
}
</script>

<template>
  <div class="sk-admin-shell">
    <header class="topbar">
      <div class="topbar-inner">
        <div class="topbar-row1">
          <a class="brand" href="/v2/admin" @click.prevent="goTab('overview')">
            <img :src="triSlashUrl" alt="" class="brand-logo" />
            <span class="brand-name">坂道后台</span>
          </a>

          <nav class="topnav topnav-desktop" aria-label="管理后台导航">
            <button
              v-for="tab in ADMIN_TABS"
              :key="tab.id"
              type="button"
              class="nav-item"
              :class="{ active: activeTab === tab.id }"
              @click="goTab(tab.id)"
            >
              {{ tab.label }}
            </button>
          </nav>

          <div class="topbar-right">
            <button
              type="button"
              class="icon-btn"
              title="切换浅色 / 深色模式"
              aria-label="切换深浅色"
              @click="skinStore.toggleColorScheme()"
            >
              ◐
            </button>
            <AuthUserMenu />
            <button type="button" class="btn-admin" @click="goArchive">
              返回归档
            </button>
          </div>
        </div>

        <nav class="topnav topnav-mobile" aria-label="移动端管理后台导航">
          <button
            v-for="tab in ADMIN_TABS"
            :key="tab.id"
            type="button"
            class="nav-item"
            :class="{ active: activeTab === tab.id }"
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
