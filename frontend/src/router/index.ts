import { createRouter, createWebHistory } from "vue-router";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";

const router = createRouter({
  history: createWebHistory("/v2/"),
  routes: [
    { path: "/", redirect: "/archive" },
    {
      path: "/archive",
      name: "archive",
      component: () => import("@/views/ArchiveView.vue"),
    },
    {
      path: "/admin",
      name: "admin",
      meta: { requiresAdmin: true },
      component: () => import("@/views/AdminView.vue"),
    },
    {
      path: "/login",
      name: "login",
      component: () => import("@/views/LoginView.vue"),
    },
    {
      path: "/:pathMatch(.*)*",
      name: "not-found",
      component: () => import("@/views/NotFoundView.vue"),
    },
  ],
});

function toLoginRedirect(fullPath: string) {
  const next = fullPath.startsWith("/v2") ? fullPath : `/v2${fullPath}`;
  return { path: "/login", query: { next }, replace: true };
}

router.beforeEach(async (to) => {
  if (to.name === "archive") {
    const authStore = useAuthStore();
    if (!authStore.loaded) {
      await authStore.fetchMe();
    }
    if (!authStore.canAccessArchive) {
      return toLoginRedirect(to.fullPath);
    }
    const skinStore = useSkinStore();
    if (!skinStore.themes.length) {
      await skinStore.loadServerThemes();
    }
    if (skinStore.activeThemeItem?.type === "spa" && !skinStore.previewThemeId) {
      window.location.replace("/v2/archive");
      return false;
    }
  }
  if (to.meta?.requiresAdmin) {
    const authStore = useAuthStore();
    if (!authStore.loaded) {
      await authStore.fetchMe();
    }
    if (!authStore.isAdmin) {
      if (!authStore.canAccessArchive) {
        return toLoginRedirect(to.fullPath);
      }
      const skinStore = useSkinStore();
      if (skinStore.activeThemeItem?.type === "spa" && !skinStore.previewThemeId) {
        window.location.replace("/v2/archive");
        return false;
      }
      return { path: "/archive", replace: true };
    }
  }
  return true;
});

export default router;
