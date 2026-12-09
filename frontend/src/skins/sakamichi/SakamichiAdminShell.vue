<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import AuthUserMenu from "@/components/shared/AuthUserMenu.vue";
import { useSkinStore } from "@/core/stores/skin";
import triSlashUrl from "./assets/tri-slash.svg";

const route = useRoute();
const router = useRouter();
const skinStore = useSkinStore();

const ADMIN_TABS = [
  { id: "overview", label: "总览" },
  { id: "accounts", label: "账号" },
  { id: "channels", label: "通道" },
  { id: "settings", label: "设置" },
  { id: "tasks", label: "诊断" },
  { id: "ops", label: "运维" },
  { id: "users", label: "用户" },
  { id: "security", label: "安全与访客" },
  { id: "themes", label: "主题" },
] as const;

type AdminTabId = (typeof ADMIN_TABS)[number]["id"];

const activeTab = computed<AdminTabId>(() => {
  const raw = String(route.query.tab || "");
  if (raw === "schedule") return "settings";
  if (raw === "logs" || raw === "tools") return "ops";
  return ADMIN_TABS.some((t) => t.id === raw) ? (raw as AdminTabId) : "overview";
});

function goTab(id: AdminTabId) {
  router.replace({ query: id === "overview" ? {} : { tab: id } });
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
