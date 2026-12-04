import { createRouter, createWebHistory } from "vue-router";
import { useAuthStore } from "@/core/stores/auth";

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

router.beforeEach(async (to) => {
  if (to.meta?.requiresAdmin) {
    const authStore = useAuthStore();
    if (!authStore.loaded) {
      await authStore.fetchMe();
    }
    if (!authStore.isAdmin) {
      return { path: "/archive", replace: true };
    }
  }
  return true;
});

export default router;
