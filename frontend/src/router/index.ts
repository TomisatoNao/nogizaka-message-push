import { createRouter, createWebHistory } from "vue-router";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";
import LoginView from "@/views/LoginView.vue";
import {
  clearChunkRecoveryGuard,
  isChunkLoadError,
  recoverFromChunkError,
  setPendingNavigationTarget,
} from "@/core/utils/chunkRecovery";

const enablePrototype =
  import.meta.env.DEV || import.meta.env.VITE_PROTOTYPE_MODE === "1";

const router = createRouter({
  history: createWebHistory("/"),
  routes: [
    { path: "/", redirect: "/archive" },
    ...(enablePrototype
      ? [
          {
            path: "/__prototype",
            name: "prototype",
            component: () => import("@/prototype/PrototypeWorkbench.vue"),
          },
        ]
      : []),
    {
      path: "/archive",
      name: "archive",
      component: () => import("@/views/ArchiveView.vue"),
    },
    {
      path: "/recap",
      name: "recap",
      meta: { requiresAdmin: true },
      component: () => import("@/views/RecapView.vue"),
    },
    {
      path: "/report",
      redirect: (to) => ({ path: "/recap", query: to.query }),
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
      component: LoginView,
    },
    {
      path: "/:pathMatch(.*)*",
      name: "not-found",
      component: () => import("@/views/NotFoundView.vue"),
    },
  ],
});

function toLoginRedirect(fullPath: string) {
  return { path: "/login", query: { next: fullPath }, replace: true };
}

router.beforeEach(async (to) => {
  setPendingNavigationTarget(null);
  if (to.name === "prototype") {
    return true;
  }
  if (to.name === "archive") {
    const authStore = useAuthStore();
    if (!authStore.loaded) {
      await authStore.fetchMe();
    }
    if (!authStore.canAccessArchive) {
      return toLoginRedirect(to.fullPath);
    }
    if (to.name === "archive") {
      const skinStore = useSkinStore();
      if (!skinStore.themes.length) {
        await skinStore.loadServerThemes();
      }
      if (skinStore.activeThemeItem?.type === "spa" && !skinStore.previewThemeId) {
        window.location.replace("/archive");
        return false;
      }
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
        window.location.replace("/archive");
        return false;
      }
      return { path: "/archive", replace: true };
    }
  }
  setPendingNavigationTarget(to.fullPath);
  return true;
});

router.afterEach((to, _from, failure) => {
  setPendingNavigationTarget(null);
  if (!failure) {
    clearChunkRecoveryGuard(to.fullPath);
  }
});

router.onError((error, to) => {
  setPendingNavigationTarget(null);
  if (isChunkLoadError(error)) {
    recoverFromChunkError(to?.fullPath ?? null);
  }
});

export default router;
