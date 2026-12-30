<script setup lang="ts">
import { onMounted, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import { Loader2, Moon, Sun } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";
import triSlashUrl from "@/skins/sakamichi/assets/tri-slash.svg";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const skinStore = useSkinStore();

const username = ref("");
const password = ref("");
const showPassword = ref(false);
const busy = ref(false);
const errorMsg = ref("");
const errorSeq = ref(0);

function onCardPointerMove(e: PointerEvent) {
  if (e.pointerType !== "mouse") return;
  const el = e.currentTarget as HTMLElement | null;
  if (!el) return;
  const r = el.getBoundingClientRect();
  el.style.setProperty("--rim-x", `${Math.round(e.clientX - r.left)}px`);
  el.style.setProperty("--rim-y", `${Math.round(e.clientY - r.top)}px`);
}

function onCardPointerLeave(e: PointerEvent) {
  const el = e.currentTarget as HTMLElement | null;
  el?.style.removeProperty("--rim-x");
  el?.style.removeProperty("--rim-y");
}

onMounted(() => {
  skinStore.applyDomSkin();
  if (!authStore.loaded) {
    void authStore.fetchMe();
  }
});

async function handleLogin() {
  if (!username.value.trim() || !password.value) {
    errorMsg.value = "请输入用户名和密码";
    errorSeq.value += 1;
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
    if (rawNext.startsWith("/") && !rawNext.startsWith("//") && !rawNext.startsWith("/\\")) {
      if (rawNext === "/" || rawNext === "/index.html" || rawNext === "/login") {
        nextPath = "/archive";
      } else {
        nextPath = rawNext;
      }
    }
    if (nextPath === "/archive" || nextPath.startsWith("/archive/") || nextPath.startsWith("/archive?")) {
      window.location.replace(nextPath);
      return;
    }
    router.replace(nextPath);
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
    errorSeq.value += 1;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="sk-auth-page" :class="{ 'is-dark': skinStore.colorScheme === 'dark' }">
    <button
      type="button"
      class="sk-auth-theme-btn"
      title="切换浅色 / 深色模式"
      :aria-label="skinStore.colorScheme === 'dark' ? '切换为浅色' : '切换为深色'"
      @click="skinStore.toggleColorScheme()"
    >
      <Sun v-if="skinStore.colorScheme === 'dark'" :size="16" />
      <Moon v-else :size="16" />
    </button>

    <form
      class="sk-auth-card"
      @submit.prevent="handleLogin"
      @pointermove="onCardPointerMove"
      @pointerleave="onCardPointerLeave"
    >
      <div class="sk-auth-brand">
        <img :src="triSlashUrl" alt="" class="sk-auth-logo" />
        <span class="sk-auth-kicker">SAKAMICHI ARCHIVE</span>
      </div>

      <h1 class="sk-auth-title">
        坂道<span class="sk-auth-title-accent">时光</span>归档
      </h1>
      <p class="sk-auth-sub">登录账号以访问成员消息、官方博客与管理后台</p>

      <div class="sk-auth-fields">
        <div class="sk-auth-field">
          <label for="loginUsername">用户名</label>
          <input
            id="loginUsername"
            v-model="username"
            type="text"
            autocomplete="username"
            placeholder="请输入用户名"
            class="sk-auth-input"
          />
        </div>

        <div class="sk-auth-field">
          <label for="loginPassword">密码</label>
          <div class="sk-auth-pw-wrap">
            <input
              id="loginPassword"
              v-model="password"
              :type="showPassword ? 'text' : 'password'"
              autocomplete="current-password"
              placeholder="请输入密码"
              class="sk-auth-input sk-auth-input-pw"
            />
            <button
              type="button"
              class="sk-auth-pw-toggle"
              :aria-label="showPassword ? '隐藏密码' : '显示密码'"
              @click="showPassword = !showPassword"
            >
              {{ showPassword ? "隐藏" : "显示" }}
            </button>
          </div>
        </div>
      </div>

      <div v-if="errorMsg" :key="errorSeq" class="sk-auth-error" role="alert">
        {{ errorMsg }}
      </div>

      <button type="submit" class="sk-auth-submit" :disabled="busy">
        <span
          class="sk-auth-submit-layer"
          :class="busy ? 'is-visible' : 'is-hidden'"
          :aria-hidden="!busy"
        >
          <Loader2 class="w-4 h-4 animate-spin" />
          <span>正在登录…</span>
        </span>
        <span
          class="sk-auth-submit-layer"
          :class="busy ? 'is-hidden' : 'is-visible'"
          :aria-hidden="busy"
        >
          登录
        </span>
      </button>

      <div class="sk-auth-footer">
        <RouterLink
          v-if="authStore.loaded && authStore.canAccessArchive"
          to="/archive"
          class="sk-auth-link"
        >
          ← 返回归档首页
        </RouterLink>
        <span class="sk-auth-foot-note">乃木坂46 · 櫻坂46 · 日向坂46</span>
      </div>
    </form>
  </div>
</template>

<style scoped>
.sk-auth-page {
  --sk-bg: var(--skin-bg, #f6f6f8);
  --sk-card: var(--skin-surface, #ffffff);
  --sk-input-bg: var(--skin-surface-2, #f2f2f6);
  --sk-border: var(--skin-border, rgba(36, 31, 46, 0.09));
  --sk-text: var(--skin-text, #1c1926);
  --sk-muted: var(--skin-muted, #767085);
  --sk-accent: var(--skin-accent, #63438f);
  --sk-accent-hover: color-mix(in srgb, var(--sk-accent) 88%, #1c1926);
  --sk-shadow: 0 2px 12px rgba(24, 20, 32, 0.05), 0 12px 32px -18px rgba(24, 20, 32, 0.09);

  position: relative;
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px 16px;
  color: var(--sk-text);
  font-family: "PingFang SC", "Noto Sans SC", "Hiragino Sans GB", "Microsoft YaHei", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background-color: var(--sk-bg);
}

.sk-auth-page.is-dark {
  --sk-bg: var(--skin-bg, #131116);
  --sk-card: var(--skin-surface, #1b1820);
  --sk-input-bg: var(--skin-surface-2, #24202b);
  --sk-border: var(--skin-border, rgba(244, 238, 228, 0.09));
  --sk-text: var(--skin-text, #f2efe9);
  --sk-muted: var(--skin-muted, #8e8794);
  --sk-accent: var(--skin-accent, #a685dc);
  --sk-accent-hover: color-mix(in srgb, var(--sk-accent) 88%, #ffffff);
  --sk-shadow: inset 0 1px 0 rgba(255, 250, 240, 0.06), 0 18px 40px -18px rgba(0, 0, 0, 0.65);
}

.sk-auth-theme-btn {
  position: fixed;
  top: 18px;
  right: 20px;
  width: 38px;
  height: 38px;
  border-radius: 999px;
  border: 1px solid var(--sk-border);
  background: var(--sk-card);
  color: var(--sk-text);
  font-size: 16px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.06);
  transition: transform 0.15s, border-color 0.15s, color 0.15s;
}
.sk-auth-theme-btn:hover {
  border-color: var(--sk-accent);
  color: var(--sk-accent);
  transform: translateY(-1px);
}

.sk-auth-card {
  position: relative;
  overflow: hidden;
  width: 100%;
  max-width: 404px;
  padding: 34px 30px 28px;
  border-radius: 22px;
  border: 1px solid var(--sk-border);
  background: var(--sk-card);
  box-shadow: var(--sk-shadow);
}

.sk-auth-brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.sk-auth-logo {
  height: 15px;
  width: auto;
  display: block;
}

.sk-auth-kicker {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.14em;
  color: var(--sk-muted);
}

.sk-auth-title {
  margin: 0;
  font-size: 26px;
  font-weight: 800;
  letter-spacing: -0.02em;
  line-height: 1.2;
}

.sk-auth-title-accent {
  color: var(--sk-accent);
}

.sk-auth-sub {
  margin: 8px 0 24px;
  font-size: 13px;
  line-height: 1.55;
  color: var(--sk-muted);
}

.sk-auth-fields {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.sk-auth-field label {
  display: block;
  margin-bottom: 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--sk-muted);
}

.sk-auth-input {
  width: 100%;
  height: 44px;
  padding: 0 14px;
  border-radius: 12px;
  border: 1px solid var(--sk-border);
  background: var(--sk-input-bg);
  color: var(--sk-text);
  font-size: 14px;
  outline: none;
  box-sizing: border-box;
  transition: border-color 0.16s, box-shadow 0.16s, background-color 0.16s;
}

.sk-auth-input::placeholder {
  color: var(--sk-muted);
  opacity: 0.68;
}

.sk-auth-input:focus {
  border-color: var(--sk-accent);
  box-shadow: 0 0 0 3px rgba(124, 73, 166, 0.16);
}

.sk-auth-pw-wrap {
  position: relative;
}

.sk-auth-input-pw {
  padding-right: 54px;
}

.sk-auth-pw-toggle {
  position: absolute;
  right: 8px;
  top: 50%;
  transform: translateY(-50%);
  height: 28px;
  padding: 0 8px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--sk-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: color 0.15s, background-color 0.15s;
}
.sk-auth-pw-toggle:hover {
  color: var(--sk-text);
  background: rgba(148, 163, 184, 0.14);
}

@keyframes skAuthShake {
  0%, 100% { transform: translateX(0); }
  20%, 60% { transform: translateX(-5px); }
  40%, 80% { transform: translateX(5px); }
}

.sk-auth-error {
  margin-top: 16px;
  padding: 10px 12px;
  border-radius: 11px;
  border: 1px solid rgba(244, 63, 94, 0.28);
  background: rgba(244, 63, 94, 0.09);
  color: #e11d48;
  font-size: 12.5px;
  line-height: 1.45;
  animation: skAuthShake 0.34s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1));
}

.sk-auth-page.is-dark .sk-auth-error {
  color: #fda4af;
}

.sk-auth-submit {
  margin-top: 22px;
  width: 100%;
  height: 44px;
  border: none;
  border-radius: 12px;
  background: var(--sk-accent);
  color: #fff;
  font-size: 14.5px;
  font-weight: 700;
  letter-spacing: 0.02em;
  cursor: pointer;
  display: inline-grid;
  place-items: center;
  transition: background-color 0.15s, transform 0.2s var(--ease-spring, cubic-bezier(0.34, 1.56, 0.64, 1)), opacity 0.15s;
}

.sk-auth-submit-layer {
  grid-area: 1 / 1;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  transition: opacity 0.2s ease, transform 0.22s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1));
}

.sk-auth-submit-layer.is-visible {
  opacity: 1;
  transform: scale(1);
}

.sk-auth-submit-layer.is-hidden {
  opacity: 0;
  transform: scale(0.92);
  pointer-events: none;
}

.sk-auth-submit:hover:not(:disabled) {
  background: var(--sk-accent-hover);
  transform: translateY(-1px);
}

.sk-auth-submit:active:not(:disabled) {
  transform: scale(0.98);
}

@media (hover: hover) and (pointer: fine) {
  .sk-auth-card {
    transition: border-color 0.2s ease, box-shadow 0.24s ease;
  }
  .sk-auth-card:hover {
    border-color: color-mix(in srgb, var(--sk-accent) 34%, var(--sk-border));
  }
}

@media (prefers-reduced-motion: reduce) {
  .sk-auth-error,
  .sk-auth-submit,
  .sk-auth-submit-layer,
  .sk-auth-card {
    animation: none !important;
    transition: none !important;
  }
}

.sk-auth-submit:disabled {
  opacity: 0.58;
  cursor: not-allowed;
}

.sk-auth-footer {
  margin-top: 22px;
  padding-top: 16px;
  border-top: 1px solid var(--sk-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
}

.sk-auth-link {
  color: var(--sk-muted);
  text-decoration: none;
  font-weight: 600;
  transition: color 0.15s;
}
.sk-auth-link:hover {
  color: var(--sk-accent);
}

.sk-auth-foot-note {
  color: var(--sk-muted);
  opacity: 0.78;
}
.sk-auth-foot-note:only-child {
  margin-inline: auto;
}

@media (max-width: 480px) {
  .sk-auth-card {
    padding: 28px 22px 24px;
    border-radius: 18px;
  }
  .sk-auth-title {
    font-size: 23px;
  }
}
</style>
