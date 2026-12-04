<script setup lang="ts">
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Lock } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAuthStore } from "@/core/stores/auth";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const username = ref("");
const password = ref("");
const busy = ref(false);
const errorMsg = ref("");

async function handleLogin() {
  if (!username.value.trim() || !password.value) {
    errorMsg.value = "请输入用户名和密码";
    return;
  }
  busy.value = true;
  errorMsg.value = "";
  try {
    await apiRequest("/api/auth/login", {
      method: "POST",
      body: { username: username.value.trim(), password: password.value },
      skipAuthRefresh: true,
    });
    await authStore.fetchMe();
    const rawNext = typeof route.query.next === "string" ? route.query.next.trim() : "";
    let nextPath = "/archive";
    if (rawNext.startsWith("/")) {
      const stripped = rawNext.replace(/^\/v2(?=\/|$)/, "") || "/";
      if (stripped === "/" || stripped === "/index.html") {
        nextPath = authStore.isAdmin ? "/admin" : "/archive";
      } else if (stripped === "/login" || stripped === "/login.html") {
        nextPath = "/archive";
      } else {
        nextPath = stripped;
      }
    }
    if (nextPath === "/archive" || nextPath.startsWith("/archive/")) {
      window.location.replace(`/v2${nextPath}`);
      return;
    }
    router.replace(nextPath);
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="sk-login-page min-h-screen flex items-center justify-center p-4 bg-[var(--skin-bg)] text-[var(--skin-text)]">
    <form
      class="sk-login-card sk-card w-full max-w-sm p-6 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-4 shadow-xl text-xs"
      style="border-radius: var(--skin-radius);"
      @submit.prevent="handleLogin"
    >
      <div class="flex items-center gap-2">
        <Lock class="w-5 h-5 text-[var(--skin-accent)]" />
        <div>
          <h1 class="text-base font-semibold">Sakamichi V2 登录</h1>
          <p class="text-[11px] text-[var(--skin-muted)]">输入账号密码以访问归档站与管理后台</p>
        </div>
      </div>

      <div class="space-y-2.5">
        <div>
          <label class="block text-[var(--skin-muted)] mb-1">用户名</label>
          <input
            v-model="username"
            type="text"
            autocomplete="username"
            class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
        </div>
        <div>
          <label class="block text-[var(--skin-muted)] mb-1">密码</label>
          <input
            v-model="password"
            type="password"
            autocomplete="current-password"
            class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
        </div>
      </div>

      <div v-if="errorMsg" class="text-rose-500 font-mono text-[11px]">{{ errorMsg }}</div>

      <button
        type="submit"
        class="w-full py-2 text-white font-medium disabled:opacity-50"
        style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
        :disabled="busy"
      >
        {{ busy ? "登录中..." : "登录" }}
      </button>
    </form>
  </div>
</template>
