<script setup lang="ts">
import { ref } from "vue";
import { Upload, Trash2, BookOpen, Check, X } from "lucide-vue-next";
import { useSkinStore } from "@/core/stores/skin";

const skinStore = useSkinStore();
const fileInput = ref<HTMLInputElement | null>(null);
const showSpec = ref(false);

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
</script>

<template>
  <section class="space-y-5">
    <!-- Komari-style Header Bar -->
    <div class="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--skin-border)]">
      <div>
        <h2 class="text-lg font-semibold">主题管理</h2>
        <p class="text-xs text-[var(--skin-muted)] mt-0.5">
          仅管理员可切换全站主题或上传符合规范的自定义主题包（.zip）；所有访客将自动应用当前生效主题。
        </p>
      </div>
      <div class="flex items-center gap-2 text-xs">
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

    <!-- Komari-style Theme Card Gallery -->
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
      <article
        v-for="t in skinStore.themes"
        :key="t.id"
        class="overflow-hidden border transition flex flex-col bg-[var(--skin-surface)]"
        style="border-radius: var(--skin-radius);"
        :class="t.id === skinStore.activeThemeId ? 'border-[var(--skin-accent)] ring-1 ring-[var(--skin-accent)]' : 'border-[var(--skin-border)] hover:border-[var(--skin-muted)]'"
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
            v-if="t.id === skinStore.activeThemeId"
            class="absolute top-2.5 right-2.5 px-2.5 py-0.5 rounded text-[11px] font-semibold bg-emerald-500 text-white shadow"
          >
            当前使用
          </span>
          <span
            v-if="!t.builtin"
            class="absolute top-2.5 left-2.5 px-2 py-0.5 rounded text-[10px] font-mono bg-black/55 text-white"
          >
            自定义主题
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

          <div class="flex items-center justify-between gap-2 pt-2 border-t border-[var(--skin-border)] text-xs">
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
      </article>
    </div>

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
          class="w-full max-w-xl max-h-[85vh] overflow-y-auto border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] p-5 space-y-4 shadow-2xl text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between border-b border-[var(--skin-border)] pb-3">
            <h3 class="text-base font-semibold">自定义主题包开发与上传规范（.zip）</h3>
            <button type="button" class="p-1 text-[var(--skin-muted)]" @click="showSpec = false">
              <X class="w-4 h-4" />
            </button>
          </div>
          <p class="text-[var(--skin-muted)] leading-relaxed">
            将以下文件打包为 <code>.zip</code>（≤ 10MB）上传即可热安装。主题可基于任意一套内置骨架（<code>editorial</code> / <code>glass</code> / <code>cinema</code> / <code>workbench</code>）定制配色、圆角、排版和封面图：
          </p>
          <pre class="p-3 bg-[var(--skin-surface-2)] border border-[var(--skin-border)] overflow-x-auto font-mono text-[11px] leading-relaxed">{
  "id": "hinata-sky",
  "name": "日向天蓝限定",
  "author": "YourName",
  "version": "v1.0.0",
  "description": "柔和晴空蓝色调主题",
  "base_skin": "glass",
  "preview": "preview.png",
  "tokens_css": "tokens.css"
}</pre>
          <pre class="p-3 bg-[var(--skin-surface-2)] border border-[var(--skin-border)] overflow-x-auto font-mono text-[11px] leading-relaxed">/* tokens.css */
html[data-custom-theme="hinata-sky"] {
  --skin-bg: #eef8ff;
  --skin-accent: #0ea5e9;
  --skin-radius: 22px;
}</pre>
        </div>
      </div>
    </Teleport>
  </section>
</template>
