<script setup lang="ts">
import { reactive, ref, watch } from "vue";
import { Upload, Trash2, BookOpen, Check, X, Eye, EyeOff, SlidersHorizontal, Download, RotateCcw } from "lucide-vue-next";
import { useSkinStore, type ThemeItem } from "@/core/stores/skin";

const skinStore = useSkinStore();
const fileInput = ref<HTMLInputElement | null>(null);
const showSpec = ref(false);
const editingTheme = ref<ThemeItem | null>(null);
const formValues = reactive<Record<string, string>>({});
const cardFooterInput = ref(skinStore.blogCardFooter || "");
watch(
  () => skinStore.blogCardFooter,
  (val) => {
    cardFooterInput.value = val || "";
  },
  { immediate: true },
);

const TOKEN_DOCS: Array<{ name: string; desc: string }> = [
  { name: "--skin-bg", desc: "页面主背景色" },
  { name: "--skin-surface", desc: "卡片与弹窗底色" },
  { name: "--skin-surface-2", desc: "次级控件 / 输入框底色" },
  { name: "--skin-border", desc: "细分割线与边框色" },
  { name: "--skin-text", desc: "正文主文字色" },
  { name: "--skin-muted", desc: "辅助说明 / 时间戳文字色" },
  { name: "--skin-accent", desc: "强调色（主按钮、高亮标签）" },
  { name: "--skin-radius", desc: "主卡片 / 弹窗圆角" },
  { name: "--skin-radius-sm", desc: "按钮 / 输入框圆角" },
  { name: "--skin-serif", desc: "刊头与标题衬线字体栈" },
];

const SEMANTIC_HOOKS: Array<{ cls: string; desc: string }> = [
  { cls: ".sk-shell", desc: "整页外层容器" },
  { cls: ".sk-header", desc: "顶部刊头区域" },
  { cls: ".sk-title", desc: "刊头主标题 (h1)" },
  { cls: ".sk-nav", desc: "顶部主导航（归档站 / 管理编目）" },
  { cls: ".sk-subnav", desc: "归档站吸顶二级页签栏" },
  { cls: ".sk-tab / .sk-tab--active", desc: "二级页签项与当前激活态" },
  { cls: ".sk-filter-bar", desc: "消息/筛选条件区块" },
  { cls: ".sk-card", desc: "概览统计条与核心卡片容器" },
  { cls: ".sk-carousel / .sk-carousel-item", desc: "首页写真轮播容器与单张卡片" },
  { cls: ".sk-modal / .sk-blog-modal", desc: "弹窗与博客阅读器主容器" },
  { cls: ".sk-footer / .sk-back-top", desc: "页脚与回到顶部按钮" },
];

function triggerUpload() {
  fileInput.value?.click();
}

async function onFileSelected(e: Event) {
  const input = e.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  await skinStore.uploadThemeZip(file);
}

function openSettingsModal(theme: ThemeItem) {
  editingTheme.value = theme;
  for (const k of Object.keys(formValues)) {
    delete formValues[k];
  }
  for (const field of theme.settings_schema ?? []) {
    formValues[field.key] = theme.settings_values?.[field.key] ?? field.default ?? "";
  }
}

function closeSettingsModal() {
  editingTheme.value = null;
}

function openThemePreview(theme: ThemeItem) {
  if (theme.type === "spa") {
    window.open(`/v2/archive?preview_theme=${encodeURIComponent(theme.id)}`, "_blank", "noopener");
    return;
  }
  if (skinStore.previewThemeId === theme.id) {
    void skinStore.exitPreview();
  } else {
    void skinStore.startPreview(theme.id);
  }
}

async function submitSettings() {
  if (!editingTheme.value) return;
  const ok = await skinStore.saveThemeSettings(editingTheme.value.id, { ...formValues }, false);
  if (ok) closeSettingsModal();
}

async function resetSettings() {
  if (!editingTheme.value) return;
  const ok = await skinStore.saveThemeSettings(editingTheme.value.id, {}, true);
  if (ok) closeSettingsModal();
}
</script>

<template>
  <section class="space-y-5">
    <!-- Komari-style Header Bar -->
    <div class="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--skin-border)]">
      <div>
        <h2 class="text-lg font-semibold">外观主题与站点展示</h2>
        <p class="text-xs text-[var(--skin-muted)] mt-0.5">
          管理自定义主题包（.zip）、本地预览与微调参数，以及全站默认入口路由和博客推送卡片样式。
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2 text-xs">
        <a
          href="/api/themes/starter.zip"
          download="sakamichi-theme-starter.zip"
          class="inline-flex items-center gap-1.5 px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:opacity-85 transition"
          style="border-radius: var(--skin-radius-sm);"
        >
          <Download class="w-3.5 h-3.5" />
          <span>下载模板包</span>
        </a>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:opacity-85 transition"
          style="border-radius: var(--skin-radius-sm);"
          @click="showSpec = true"
        >
          <BookOpen class="w-3.5 h-3.5" />
          <span>主题开发规范</span>
        </button>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-white font-medium hover:opacity-90 transition disabled:opacity-60"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
          :disabled="skinStore.busy"
          @click="triggerUpload"
        >
          <Upload class="w-3.5 h-3.5" />
          <span>上传主题 (.zip)</span>
        </button>
        <input ref="fileInput" type="file" accept=".zip" class="hidden" @change="onFileSelected" />
      </div>
    </div>

    <div
      v-if="skinStore.message"
      class="px-3.5 py-2.5 text-xs border"
      style="border-radius: var(--skin-radius-sm);"
      :class="skinStore.message.type === 'ok' ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-500' : 'border-red-500/40 bg-red-500/10 text-red-500'"
    >
      {{ skinStore.message.text }}
    </div>

    <!-- Default System Route Switcher (V1 Legacy <-> V2 Vue 3) -->
    <div
      class="sk-card p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] flex flex-wrap items-center justify-between gap-4 text-xs"
      style="border-radius: var(--skin-radius);"
    >
      <div class="space-y-1">
        <div class="text-sm font-semibold">全站默认入口路由（V1 旧版 / V2 新版）</div>
        <p class="text-[11px] text-[var(--skin-muted)]">
          控制访问根路径 <code>/</code> 与 <code>/archive</code> 时默认进入的前端版本，切换后即刻生效无需重启容器（另一版本仍可通过显式路径访问）。
        </p>
      </div>
      <div class="inline-flex border border-[var(--skin-border)] overflow-hidden shrink-0" style="border-radius: var(--skin-radius-sm);">
        <button
          type="button"
          class="px-3.5 py-1.5 transition disabled:opacity-60"
          :class="skinStore.defaultFrontend === 'legacy' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          :disabled="skinStore.busy || skinStore.defaultFrontend === 'legacy'"
          @click="skinStore.setDefaultFrontend('legacy')"
        >
          V1 旧版
        </button>
        <button
          type="button"
          class="px-3.5 py-1.5 transition disabled:opacity-60"
          :class="skinStore.defaultFrontend === 'v2' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          :disabled="skinStore.busy || skinStore.defaultFrontend === 'v2'"
          @click="skinStore.setDefaultFrontend('v2')"
        >
          V2 新版（默认）
        </button>
      </div>
    </div>

    <!-- Auto-Push Blog Card Style & Public URL Footer Switcher -->
    <div
      class="sk-card p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3.5 text-xs"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-4">
        <div class="space-y-1">
          <div class="text-sm font-semibold">自动推送博客长图卡片风格</div>
          <p class="text-[11px] text-[var(--skin-muted)]">
            控制新博客自动推送到各聊天通道时生成的长图卡片视觉风格，切换后即刻生效无需重启容器。
          </p>
        </div>
        <div class="inline-flex flex-wrap border border-[var(--skin-border)] overflow-hidden shrink-0" style="border-radius: var(--skin-radius-sm);">
          <button
            type="button"
            class="px-3 py-1.5 transition disabled:opacity-60"
            :class="skinStore.blogCardStyle === 'editorial' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            :disabled="skinStore.busy || skinStore.blogCardStyle === 'editorial'"
            @click="skinStore.setBlogCardStyle('editorial')"
          >
            日系纸媒（浅色）
          </button>
          <button
            type="button"
            class="px-3 py-1.5 transition border-l border-[var(--skin-border)] disabled:opacity-60"
            :class="skinStore.blogCardStyle === 'editorial-dark' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            :disabled="skinStore.busy || skinStore.blogCardStyle === 'editorial-dark'"
            @click="skinStore.setBlogCardStyle('editorial-dark')"
          >
            日系纸媒（深色）
          </button>
          <button
            type="button"
            class="px-3 py-1.5 transition border-l border-[var(--skin-border)] disabled:opacity-60"
            :class="skinStore.blogCardStyle === 'classic' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
            :disabled="skinStore.busy || skinStore.blogCardStyle === 'classic'"
            @click="skinStore.setBlogCardStyle('classic')"
          >
            经典暗色
          </button>
        </div>
      </div>

      <form
        class="pt-3 border-t border-[var(--skin-border)] flex flex-wrap items-center justify-between gap-3"
        @submit.prevent="skinStore.setBlogCardFooter(cardFooterInput)"
      >
        <div class="space-y-0.5 min-w-[200px] flex-1">
          <div class="font-semibold">站点外网地址 / 博客卡片底部水印</div>
          <p class="text-[11px] text-[var(--skin-muted)]">
            展示在博客长图底部与博客推送文案中（如 <code>https://zakapush.220206.xyz</code>），留空则不显示。
          </p>
        </div>
        <div class="flex items-center gap-2 w-full sm:w-auto sm:min-w-[320px]">
          <input
            v-model="cardFooterInput"
            type="text"
            maxlength="120"
            placeholder="https://zakapush.220206.xyz"
            class="flex-1 min-h-[34px] px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] font-mono focus:outline-none focus:border-[var(--skin-accent)]"
            style="border-radius: var(--skin-radius-sm);"
          />
          <button
            type="submit"
            class="px-3.5 py-1.5 text-white font-medium hover:opacity-90 transition shrink-0 disabled:opacity-60"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="skinStore.busy"
          >
            保存
          </button>
        </div>
      </form>
    </div>

    <!-- Komari-style Theme Card Gallery -->
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
      <article
        v-for="t in skinStore.themes"
        :key="t.id"
        class="sk-card overflow-hidden border transition flex flex-col bg-[var(--skin-surface)]"
        style="border-radius: var(--skin-radius);"
        :class="t.id === skinStore.effectiveThemeId ? 'border-[var(--skin-accent)] ring-1 ring-[var(--skin-accent)]' : 'border-[var(--skin-border)] hover:border-[var(--skin-muted)]'"
      >
        <!-- Cover Preview -->
        <div
          class="relative aspect-[16/9] w-full overflow-hidden flex items-end p-3"
          :style="t.preview_url ? {} : { background: t.preview_gradient || 'linear-gradient(135deg, #6366f1, #ec4899)' }"
        >
          <img
            v-if="t.preview_url"
            :src="t.preview_url"
            :alt="t.name"
            class="absolute inset-0 w-full h-full object-cover"
          />
          <span
            v-if="skinStore.previewThemeId === t.id"
            class="absolute top-2.5 right-2.5 px-2.5 py-0.5 rounded text-[11px] font-semibold bg-amber-500 text-white shadow"
          >
            本地预览中
          </span>
          <span
            v-else-if="t.id === skinStore.activeThemeId"
            class="absolute top-2.5 right-2.5 px-2.5 py-0.5 rounded text-[11px] font-semibold bg-emerald-500 text-white shadow"
          >
            当前使用
          </span>
          <span
            v-if="!t.builtin"
            class="absolute top-2.5 left-2.5 px-2 py-0.5 rounded text-[10px] font-mono text-white"
            :class="t.type === 'spa' ? 'bg-indigo-600/85' : 'bg-black/55'"
          >
            {{ t.type === "spa" ? "SPA 独立主题" : "CSS 换肤主题" }}
          </span>
        </div>

        <!-- Metadata & Actions -->
        <div class="p-4 flex-1 flex flex-col justify-between gap-3">
          <div>
            <div class="flex items-baseline justify-between gap-2">
              <h3 class="text-sm font-semibold truncate">{{ t.name }}</h3>
              <span class="text-[11px] font-mono text-[var(--skin-muted)] shrink-0">{{ t.version }}</span>
            </div>
            <div class="text-xs text-[var(--skin-muted)] mt-0.5">by {{ t.author }}</div>
            <p v-if="t.description" class="text-xs text-[var(--skin-muted)] mt-2 line-clamp-2">{{ t.description }}</p>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--skin-border)] text-xs">
            <div class="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                class="inline-flex items-center gap-1 px-3 py-1.5 font-medium transition disabled:opacity-60"
                style="border-radius: var(--skin-radius-sm);"
                :class="t.id === skinStore.activeThemeId ? 'bg-emerald-500/15 text-emerald-500 cursor-default' : 'text-white hover:opacity-90'"
                :style="t.id === skinStore.activeThemeId ? {} : { background: 'var(--skin-accent)' }"
                :disabled="skinStore.busy || t.id === skinStore.activeThemeId"
                @click="skinStore.activateTheme(t.id)"
              >
                <Check v-if="t.id === skinStore.activeThemeId" class="w-3.5 h-3.5" />
                <span>{{ t.id === skinStore.activeThemeId ? "当前生效" : "启用此主题" }}</span>
              </button>

              <button
                v-if="t.type === 'spa' || t.id !== skinStore.activeThemeId || skinStore.previewThemeId === t.id"
                type="button"
                class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition"
                style="border-radius: var(--skin-radius-sm);"
                @click="openThemePreview(t)"
              >
                <EyeOff v-if="t.type !== 'spa' && skinStore.previewThemeId === t.id" class="w-3.5 h-3.5" />
                <Eye v-else class="w-3.5 h-3.5" />
                <span>{{ t.type === "spa" ? "新窗预览" : skinStore.previewThemeId === t.id ? "退出预览" : "预览" }}</span>
              </button>
            </div>

            <div class="flex items-center gap-1">
              <button
                v-if="t.settings_schema && t.settings_schema.length > 0"
                type="button"
                class="inline-flex items-center gap-1 px-2 py-1.5 text-[var(--skin-muted)] hover:text-[var(--skin-accent)] transition"
                title="外观参数微调"
                @click="openSettingsModal(t)"
              >
                <SlidersHorizontal class="w-3.5 h-3.5" />
                <span>微调</span>
              </button>

              <button
                v-if="!t.builtin"
                type="button"
                class="p-1.5 text-[var(--skin-muted)] hover:text-red-500 transition"
                title="卸载自定义主题"
                :disabled="skinStore.busy"
                @click="skinStore.deleteTheme(t.id)"
              >
                <Trash2 class="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      </article>
    </div>

    <!-- Theme Visual Settings Modal -->
    <Teleport to="body">
      <div
        v-if="editingTheme"
        class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
        role="dialog"
        aria-modal="true"
        @click.self="closeSettingsModal"
      >
        <div
          class="sk-modal w-full max-w-md max-h-[85vh] overflow-y-auto border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] p-5 space-y-4 shadow-2xl text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between border-b border-[var(--skin-border)] pb-3">
            <div>
              <h3 class="text-sm font-semibold">外观参数微调 · {{ editingTheme.name }}</h3>
              <p class="text-[11px] text-[var(--skin-muted)] mt-0.5">保存后自动以 CSS 变量形式注入生效</p>
            </div>
            <button type="button" class="p-1 text-[var(--skin-muted)]" @click="closeSettingsModal">
              <X class="w-4 h-4" />
            </button>
          </div>

          <div class="space-y-3.5">
            <div v-for="field in editingTheme.settings_schema" :key="field.key" class="space-y-1">
              <label class="block font-medium text-[var(--skin-text)]">
                {{ field.label }}
                <code v-if="field.css_var" class="ml-1 text-[10px] font-mono text-[var(--skin-muted)]">{{ field.css_var }}</code>
              </label>

              <div v-if="field.type === 'color'" class="flex items-center gap-2">
                <input
                  v-model="formValues[field.key]"
                  type="color"
                  class="w-9 h-9 p-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] cursor-pointer shrink-0"
                  style="border-radius: var(--skin-radius-sm);"
                />
                <input
                  v-model="formValues[field.key]"
                  type="text"
                  :placeholder="field.default || '#6d4c7d'"
                  class="flex-1 min-h-[36px] px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono focus:outline-none focus:border-[var(--skin-accent)]"
                  style="border-radius: var(--skin-radius-sm);"
                />
              </div>

              <select
                v-else-if="field.type === 'select'"
                v-model="formValues[field.key]"
                class="w-full min-h-[36px] px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] focus:outline-none focus:border-[var(--skin-accent)]"
                style="border-radius: var(--skin-radius-sm);"
              >
                <option v-for="opt in field.options" :key="opt.value" :value="opt.value">
                  {{ opt.label }}
                </option>
              </select>

              <div v-else class="flex items-center gap-1.5">
                <input
                  v-model="formValues[field.key]"
                  :type="field.type === 'number' ? 'number' : 'text'"
                  :placeholder="field.placeholder || field.default || ''"
                  class="flex-1 min-h-[36px] px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] focus:outline-none focus:border-[var(--skin-accent)]"
                  style="border-radius: var(--skin-radius-sm);"
                />
                <span v-if="field.unit" class="text-[11px] font-mono text-[var(--skin-muted)]">{{ field.unit }}</span>
              </div>

              <p v-if="field.description" class="text-[11px] text-[var(--skin-muted)]">{{ field.description }}</p>
            </div>
          </div>

          <div class="flex items-center justify-between gap-2 pt-3 border-t border-[var(--skin-border)]">
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)] transition disabled:opacity-50"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="skinStore.busy"
              @click="resetSettings"
            >
              <RotateCcw class="w-3.5 h-3.5" />
              <span>恢复默认</span>
            </button>
            <div class="flex items-center gap-2">
              <button
                type="button"
                class="px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] transition"
                style="border-radius: var(--skin-radius-sm);"
                @click="closeSettingsModal"
              >
                取消
              </button>
              <button
                type="button"
                class="px-3.5 py-1.5 text-white font-medium hover:opacity-90 transition disabled:opacity-50"
                style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
                :disabled="skinStore.busy"
                @click="submitSettings"
              >
                保存生效
              </button>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Custom Theme Developer Spec Modal -->
    <Teleport to="body">
      <div
        v-if="showSpec"
        class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
        role="dialog"
        aria-modal="true"
        @click.self="showSpec = false"
      >
        <div
          class="sk-modal w-full max-w-2xl max-h-[86vh] overflow-y-auto border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] p-5 space-y-4 shadow-2xl text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between gap-3 border-b border-[var(--skin-border)] pb-3">
            <div>
              <h3 class="text-base font-semibold">自定义主题包开发与上传规范（.zip）</h3>
              <p class="text-[11px] text-[var(--skin-muted)] mt-0.5">
                零构建热换肤引擎 · 自动继承全部官方功能与移动端适配
              </p>
            </div>
            <div class="flex flex-wrap items-center gap-2 shrink-0">
              <a
                href="/api/themes/spa-guide.md"
                download="sakamichi-spa-theme-guidelines.md"
                class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition"
                style="border-radius: var(--skin-radius-sm);"
              >
                <BookOpen class="w-3.5 h-3.5" />
                <span>SPA 主题规范 (.md)</span>
              </a>
              <a
                href="/api/themes/starter.zip"
                download="sakamichi-theme-starter.zip"
                class="inline-flex items-center gap-1 px-2.5 py-1.5 text-white font-medium hover:opacity-90 transition"
                style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              >
                <Download class="w-3.5 h-3.5" />
                <span>下载 Starter 模板</span>
              </a>
              <button type="button" class="p-1 text-[var(--skin-muted)]" @click="showSpec = false">
                <X class="w-4 h-4" />
              </button>
            </div>
          </div>

          <p class="text-[var(--skin-muted)] leading-relaxed">
            支持两种模式打包为 <code>.zip</code>（≤ 10MB）热上传：<strong>CSS 换肤（<code>"type": "tokens"</code>）</strong> 零构建改配色/材质/字体；<strong>SPA 独立前端（<code>"type": "spa"</code>）</strong> 自带 <code>index.html</code> 完整接管访客归档站 <code>/v2/archive</code>（管理后台 <code>/v2/admin</code> 始终保留官方版防锁死），服务端自动注入 <code>&lt;base&gt;</code> 与 <code>window.__SAKAMICHI_THEME__</code>。
          </p>

          <div class="space-y-1.5">
            <div class="font-semibold">1. 清单文件 sakamichi-theme.json（支持声明后台可视化配置项）</div>
            <pre class="p-3 bg-[var(--skin-surface-2)] border border-[var(--skin-border)] overflow-x-auto font-mono text-[11px] leading-relaxed">{
  "id": "hinata-sky",
  "name": "日向天蓝限定",
  "author": "YourName",
  "version": "v1.0.0",
  "description": "柔和晴空蓝色调主题",
  "base_skin": "editorial",
  "preview": "preview.svg",
  "tokens_css": "tokens.css",
  "settings": [
    { "key": "accent", "label": "主强调色", "type": "color", "css_var": "--skin-accent", "default": "#0ea5e9" },
    {
      "key": "radius", "label": "卡片圆角", "type": "select", "css_var": "--skin-radius", "default": "10px",
      "options": [{ "label": "直角", "value": "0px" }, { "label": "圆角", "value": "10px" }]
    }
  ]
}</pre>
          </div>

          <div class="space-y-1.5">
            <div class="font-semibold">2. 样式文件 tokens.css（浅色 / 深色 / 字体 / 语义类名覆写）</div>
            <pre class="p-3 bg-[var(--skin-surface-2)] border border-[var(--skin-border)] overflow-x-auto font-mono text-[11px] leading-relaxed">/* 浅色模式 */
html[data-custom-theme="hinata-sky"] {
  --skin-bg: #eef8ff;
  --skin-surface: #ffffff;
  --skin-surface-2: #e2f2fc;
  --skin-border: rgba(14, 165, 233, 0.18);
  --skin-text: #0f172a;
  --skin-muted: #64748b;
  --skin-accent: #0ea5e9;
  --skin-radius: 10px;
  --skin-radius-sm: 6px;
}

/* 深色模式 */
html[data-custom-theme="hinata-sky"][data-theme="dark"] {
  --skin-bg: #0b141d;
  --skin-surface: #111f2d;
  --skin-surface-2: #182b3d;
  --skin-accent: #38bdf8;
}

/* 语义类名微调 + 主题包内静态资源 */
html[data-custom-theme="hinata-sky"] .sk-card {
  box-shadow: 0 2px 10px rgba(14, 165, 233, 0.08);
}</pre>
          </div>

          <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]/60 space-y-1.5" style="border-radius: var(--skin-radius-sm);">
              <div class="font-semibold">可用 CSS Token 清单</div>
              <ul class="space-y-1 text-[11px]">
                <li v-for="tk in TOKEN_DOCS" :key="tk.name" class="flex items-baseline justify-between gap-2">
                  <code class="font-mono text-[var(--skin-accent)] shrink-0">{{ tk.name }}</code>
                  <span class="text-[var(--skin-muted)] text-right">{{ tk.desc }}</span>
                </li>
              </ul>
            </div>
            <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]/60 space-y-1.5" style="border-radius: var(--skin-radius-sm);">
              <div class="font-semibold">稳定语义类名（.sk-*）</div>
              <ul class="space-y-1 text-[11px]">
                <li v-for="hk in SEMANTIC_HOOKS" :key="hk.cls" class="flex items-baseline justify-between gap-2">
                  <code class="font-mono text-[var(--skin-accent)] shrink-0">{{ hk.cls }}</code>
                  <span class="text-[var(--skin-muted)] text-right">{{ hk.desc }}</span>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </Teleport>
  </section>
</template>
