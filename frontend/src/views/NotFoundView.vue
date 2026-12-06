<script setup lang="ts">
import { onMounted } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { useSkinStore } from "@/core/stores/skin";
import triSlashUrl from "@/skins/sakamichi/assets/tri-slash.svg";

const route = useRoute();
const skinStore = useSkinStore();

onMounted(() => {
  skinStore.applyDomSkin();
});
</script>

<template>
  <div class="sk-nf-page" :class="{ 'is-dark': skinStore.colorScheme === 'dark' }">
    <button
      type="button"
      class="sk-nf-theme-btn"
      title="切换浅色 / 深色模式"
      aria-label="切换深浅色"
      @click="skinStore.toggleColorScheme()"
    >
      ◐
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
        <RouterLink to="/admin" class="sk-nf-btn-ghost">
          前往管理后台
        </RouterLink>
      </div>
    </main>
  </div>
</template>

<style scoped>
.sk-nf-page {
  --sk-bg: #f6f6fb;
  --sk-card: rgba(255, 255, 255, 0.86);
  --sk-pill: rgba(241, 245, 249, 0.9);
  --sk-border: rgba(15, 23, 42, 0.09);
  --sk-text: #141824;
  --sk-muted: #64748b;
  --sk-accent: #7c49a6;
  --sk-accent-hover: #6a3c91;
  --sk-shadow: 0 20px 50px rgba(20, 24, 36, 0.08), 0 2px 10px rgba(20, 24, 36, 0.04);

  position: relative;
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px 16px;
  color: var(--sk-text);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  background-color: var(--sk-bg);
  background-image:
    radial-gradient(640px circle at 14% 16%, rgba(124, 73, 166, 0.13), transparent 60%),
    radial-gradient(560px circle at 52% 84%, rgba(235, 114, 159, 0.10), transparent 62%),
    radial-gradient(620px circle at 88% 22%, rgba(91, 180, 229, 0.14), transparent 58%);
}

.sk-nf-page.is-dark {
  --sk-bg: #0b0e17;
  --sk-card: rgba(19, 24, 38, 0.84);
  --sk-pill: rgba(11, 14, 23, 0.72);
  --sk-border: rgba(255, 255, 255, 0.09);
  --sk-text: #f1f5f9;
  --sk-muted: #94a3b8;
  --sk-accent: #9d6bd0;
  --sk-accent-hover: #ad7ce0;
  --sk-shadow: 0 24px 60px rgba(0, 0, 0, 0.45), 0 2px 12px rgba(0, 0, 0, 0.25);

  background-image:
    radial-gradient(640px circle at 14% 16%, rgba(124, 73, 166, 0.22), transparent 60%),
    radial-gradient(560px circle at 52% 84%, rgba(235, 114, 159, 0.14), transparent 62%),
    radial-gradient(620px circle at 88% 22%, rgba(56, 189, 248, 0.16), transparent 58%);
}

.sk-nf-theme-btn {
  position: fixed;
  top: 18px;
  right: 20px;
  width: 38px;
  height: 38px;
  border-radius: 999px;
  border: 1px solid var(--sk-border);
  background: var(--sk-card);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
  color: var(--sk-text);
  font-size: 16px;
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
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
  box-shadow: var(--sk-shadow);
  text-align: center;
}

.sk-nf-accent-bar {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 3px;
  background: linear-gradient(90deg, #7c49a6 0%, #eb729f 50%, #5bb4e5 100%);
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
  background: linear-gradient(135deg, #7c49a6 0%, #eb729f 52%, #5bb4e5 100%);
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
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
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
  color: #fff;
  box-shadow: 0 8px 18px rgba(124, 73, 166, 0.24);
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
</style>
