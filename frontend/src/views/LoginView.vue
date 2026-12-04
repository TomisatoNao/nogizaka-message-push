<script setup lang="ts">
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Moon, Sun } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const skinStore = useSkinStore();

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
    router.replace(nextPath);
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div
    class="sk-login-page relative min-h-screen flex items-center justify-center p-4 text-[var(--skin-text)]"
    style="background: var(--skin-hero-bg, var(--skin-bg));"
  >
    <button
      type="button"
      class="fixed top-4 right-4 w-10 h-10 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface)]/85 backdrop-blur-md flex items-center justify-center text-[var(--skin-text)] hover:opacity-90 transition shadow-sm"
      :title="skinStore.colorScheme === 'dark' ? '切换浅色模式' : '切换深色模式'"
      @click="skinStore.toggleColorScheme()"
    >
      <Sun v-if="skinStore.colorScheme === 'dark'" class="w-4 h-4" />
      <Moon v-else class="w-4 h-4" />
    </button>

    <form
      class="sk-login-card sk-card w-full max-w-[400px] p-7 sm:p-8 border border-[var(--skin-border)] bg-[var(--skin-surface)]/92 backdrop-blur-xl space-y-5 text-xs"
      style="border-radius: var(--skin-radius); box-shadow: var(--skin-shadow-lg);"
      @submit.prevent="handleLogin"
    >
      <div class="text-center space-y-2.5">
        <div class="inline-flex items-center justify-center">
          <svg class="w-11 h-9" viewBox="0 0 36 28" fill="none" aria-hidden="true">
            <polygon points="8,3 14,3 8,25 2,25" fill="#7c4fb5" />
            <polygon points="17,3 23,3 17,25 11,25" fill="#e57ba5" />
            <polygon points="26,3 32,3 26,25 20,25" fill="#4aaee0" />
          </svg>
        </div>
        <div>
          <h1 class="text-xl font-bold tracking-tight">坂道时光归档</h1>
          <p class="mt-1 text-xs text-[var(--skin-muted)]">
            收藏乃木坂46、櫻坂46与日向坂46的消息与博客
          </p>
        </div>
      </div>

      <div class="space-y-3.5">
        <div>
          <label class="block text-[11px] font-medium text-[var(--skin-muted)] mb-1.5">用户名</label>
          <input
            v-model="username"
            type="text"
            autocomplete="username"
            placeholder="请输入用户名"
            class="w-full px-3.5 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] text-sm transition"
            style="border-radius: var(--skin-radius-sm);"
          />
        </div>
        <div>
          <label class="block text-[11px] font-medium text-[var(--skin-muted)] mb-1.5">密码</label>
          <input
            v-model="password"
            type="password"
            autocomplete="current-password"
            placeholder="请输入密码"
            class="w-full px-3.5 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] text-sm transition"
            style="border-radius: var(--skin-radius-sm);"
          />
        </div>
      </div>

      <div
        v-if="errorMsg"
        class="px-3 py-2 text-rose-600 dark:text-rose-400 bg-rose-500/10 border border-rose-500/20 text-xs"
        style="border-radius: var(--skin-radius-sm);"
      >
        {{ errorMsg }}
      </div>

      <button
        type="submit"
        class="w-full py-2.5 text-sm text-white font-semibold disabled:opacity-50 transition hover:opacity-95 active:scale-[0.99]"
        style="background: var(--skin-accent); border-radius: var(--skin-radius-sm); box-shadow: 0 10px 22px -10px color-mix(in srgb, var(--skin-accent) 75%, transparent);"
        :disabled="busy"
      >
        {{ busy ? "登录中..." : "登 录" }}
      </button>
    </form>
  </div>
</template>
