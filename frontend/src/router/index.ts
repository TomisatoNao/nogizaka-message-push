import { createRouter, createWebHistory } from "vue-router";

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

export default router;
