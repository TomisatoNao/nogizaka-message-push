<script setup lang="ts">
import { computed, onMounted } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { Moon, Sun } from "lucide-vue-next";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";
import triSlashUrl from "@/skins/sakamichi/assets/tri-slash.svg";

const route = useRoute();
const authStore = useAuthStore();
const skinStore = useSkinStore();
const showAdminLink = computed(() => authStore.loaded && authStore.isAdmin);

onMounted(() => {
  skinStore.applyDomSkin();
  if (!authStore.loaded) {
    void authStore.fetchMe();
  }
});
</script>

<template>
  <div class="sk-nf-page" :class="{ 'is-dark': skinStore.colorScheme === 'dark' }">
    <button
      type="button"
      class="sk-nf-theme-btn"
      title="切换浅色 / 深色模式"
      :aria-label="skinStore.colorScheme === 'dark' ? '切换为浅色' : '切换为深色'"
      @click="skinStore.toggleColorScheme()"
    >
      <Sun v-if="skinStore.colorScheme === 'dark'" :size="16" />
      <Moon v-else :size="16" />
    </button>

    <main class="sk-nf-card">
      <div class="sk-nf-accent-bar" aria-hidden="true" />

      <div class="sk-nf-brand">
        <img :src="triSlashUrl" alt="" class="sk-nf-logo" />
        <span class="sk-nf-kicker">SAKAMICHI ARCHIVE</span>
      </div>

      <div class="sk-nf-code">404</div>
      <h1 class="sk-nf-title">未找到该归档页面</h1>
      <p class="sk-nf-desc">
        你访问的路径不存在或已迁移：
        <code class="sk-nf-path">{{ route.fullPath }}</code>
      </p>

      <div class="sk-nf-actions">
        <RouterLink to="/archive" class="sk-nf-btn-primary">
          返回归档首页
        </RouterLink>
        <RouterLink v-if="showAdminLink" to="/admin" class="sk-nf-btn-ghost">
          前往管理后台
        </RouterLink>
      </div>
    </main>
  </div>
</template>

<style scoped>
.sk-nf-page {
  --sk-bg: var(--skin-bg, #f6f6f8);
  --sk-card: var(--skin-surface, #ffffff);
  --sk-pill: var(--skin-surface-2, #f2f2f6);
  --sk-border: var(--skin-border, rgba(36, 31, 46, 0.09));
  --sk-text: var(--skin-text, #1c1926);
  --sk-muted: var(--skin-muted, #767085);
  --sk-accent: var(--skin-accent, #63438f);
  --sk-accent-hover: color-mix(in srgb, var(--sk-accent) 88%, #1c1926);
  --sk-shadow: 0 2px 12px rgba(24, 20, 32, 0.05), 0 12px 32px -18px rgba(24, 20, 32, 0.09);

  position: relative;
  min-height: 100vh;
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px 16px;
  color: var(--sk-text);
  font-family: "PingFang SC", "Noto Sans SC", "Hiragino Sans GB", "Microsoft YaHei", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background-color: var(--sk-bg);
}

.sk-nf-page.is-dark {
  --sk-bg: var(--skin-bg, #131116);
  --sk-card: var(--skin-surface, #1b1820);
  --sk-pill: var(--skin-surface-2, #24202b);
  --sk-border: var(--skin-border, rgba(244, 238, 228, 0.09));
  --sk-text: var(--skin-text, #f2efe9);
  --sk-muted: var(--skin-muted, #8e8794);
  --sk-accent: var(--skin-accent, #a685dc);
  --sk-accent-hover: color-mix(in srgb, var(--sk-accent) 88%, #ffffff);
  --sk-shadow: inset 0 1px 0 rgba(255, 250, 240, 0.06), 0 18px 40px -18px rgba(0, 0, 0, 0.65);
}

.sk-nf-theme-btn {
  position: fixed;
  top: 18px;
  right: 20px;
  width: 40px;
  height: 40px;
  border-radius: 999px;
  border: 1px solid var(--sk-border);
  background: var(--sk-card);
  color: var(--sk-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.06);
  transition: transform 0.15s, border-color 0.15s, color 0.15s;
}
.sk-nf-theme-btn:hover {
  border-color: var(--sk-accent);
  color: var(--sk-accent);
  transform: translateY(-1px);
}

.sk-nf-card {
  position: relative;
  overflow: hidden;
  width: 100%;
  max-width: 460px;
  padding: 36px 32px 32px;
  border-radius: 22px;
  border: 1px solid var(--sk-border);
  background: var(--sk-card);
  box-shadow: var(--sk-shadow);
  text-align: center;
}

.sk-nf-accent-bar {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 3px;
  background: linear-gradient(90deg, #7c4da8 0%, #e27ba6 50%, #5bb4e5 100%);
}

.sk-nf-brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.sk-nf-logo {
  height: 15px;
  width: auto;
  display: block;
}

.sk-nf-kicker {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.14em;
  color: var(--sk-muted);
}

.sk-nf-code {
  font-size: 64px;
  font-weight: 900;
  line-height: 1.05;
  letter-spacing: -0.04em;
  font-family: "Cormorant Garamond", Georgia, serif;
  background: linear-gradient(135deg, #7c4da8 0%, #e27ba6 52%, #5bb4e5 100%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}

.sk-nf-title {
  margin: 10px 0 10px;
  font-size: 20px;
  font-weight: 700;
}

.sk-nf-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--sk-muted);
}

.sk-nf-path {
  display: inline-block;
  max-width: 100%;
  margin-top: 6px;
  padding: 3px 10px;
  border-radius: 8px;
  border: 1px solid var(--sk-border);
  background: var(--sk-pill);
  color: var(--sk-text);
  font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  word-break: break-all;
}

.sk-nf-actions {
  margin-top: 26px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 10px;
}

.sk-nf-btn-primary,
.sk-nf-btn-ghost {
  height: 40px;
  padding: 0 20px;
  border-radius: 999px;
  font-size: 13.5px;
  font-weight: 600;
  text-decoration: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: transform 0.15s, background-color 0.15s, border-color 0.15s, color 0.15s;
}

.sk-nf-btn-primary {
  background: var(--sk-accent);
  color: var(--skin-accent-fg, #fff);
  box-shadow: 0 8px 18px color-mix(in srgb, var(--sk-accent) 26%, transparent);
}
.sk-nf-btn-primary:hover {
  background: var(--sk-accent-hover);
  transform: translateY(-1px);
}

.sk-nf-btn-ghost {
  border: 1px solid var(--sk-border);
  background: var(--sk-pill);
  color: var(--sk-text);
}
.sk-nf-btn-ghost:hover {
  border-color: var(--sk-accent);
  color: var(--sk-accent);
  transform: translateY(-1px);
}

@media (max-width: 480px) {
  .sk-nf-card {
    padding: 30px 22px 26px;
    border-radius: 18px;
  }
  .sk-nf-code {
    font-size: 54px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .sk-nf-theme-btn,
  .sk-nf-btn-primary,
  .sk-nf-btn-ghost {
    transition: none !important;
  }
}
</style>
