<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { X, Languages, Download, Sparkles, Trash2, MoreHorizontal } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { groupLabel, useArchiveStore } from "@/core/stores/archive";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";

const archiveStore = useArchiveStore();
const authStore = useAuthStore();
const skinStore = useSkinStore();
const furiganaOn = ref(false);
const furiganaLoading = ref(false);
const furiganaHtml = ref<string>("");
const furiganaTitleHtml = ref<string>("");
const furiganaBlocks = ref<Array<{ type?: string; jp?: string; zh?: string; src?: string }>>([]);
const cardStatus = ref<string>("");
const cardBusy = ref(false);
const cardStyle = ref<"auto" | "editorial" | "editorial-dark" | "classic">("auto");
const translateBusy = ref(false);
const mobileMoreOpen = ref(false);
const mobileCardSheetOpen = ref(false);
const desktopCardMenuOpen = ref(false);
const confirmDeleteTransOpen = ref(false);
type BlogReadMode = "ja-zh" | "zh-ja" | "ja-only" | "zh-only";
const readMode = ref<BlogReadMode>("ja-zh");

const READ_MODES: Array<{ id: BlogReadMode; label: string }> = [
  { id: "ja-zh", label: "日中对照" },
  { id: "zh-ja", label: "中日对照" },
  { id: "ja-only", label: "日文原文" },
  { id: "zh-only", label: "纯中文" },
];

const ALLOWED_TAGS = new Set([
  "EM", "SPAN", "BR", "P", "DIV", "B", "STRONG", "I", "U", "RUBY", "RT", "RP", "IMG", "A", "HR",
]);

function sanitizeBlogHtml(raw: string): string {
  if (!raw) return "";
  if (typeof DOMParser === "undefined") {
    return raw.replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/\n/g, "<br>");
  }
  const hasBlockOrBr = /<(?:br|p|div)\b/i.test(raw);
  const input = hasBlockOrBr ? raw : raw.replace(/\r?\n/g, "<br>");
  const doc = new DOMParser().parseFromString(input, "text/html");

  function cleanNode(node: Node): string {
    if (node.nodeType === Node.TEXT_NODE) {
      return (node.textContent || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return "";
    const el = node as Element;
    const tag = el.tagName.toUpperCase();
    const inner = Array.from(el.childNodes).map(cleanNode).join("");
    if (!ALLOWED_TAGS.has(tag)) return inner;
    if (tag === "BR" || tag === "HR") return `<${tag.toLowerCase()}>`;
    if (tag === "IMG") {
      const src = (el.getAttribute("src") || "").trim();
      if (!/^(https?:\/\/|\/api\/)/i.test(src)) return "";
      const safeSrc = src.replace(/"/g, "&quot;");
      return `<img src="${safeSrc}" loading="lazy" class="my-3 max-w-full rounded border border-[var(--skin-border)]" />`;
    }
    if (tag === "A") {
      const href = (el.getAttribute("href") || "").trim();
      if (!/^https?:\/\//i.test(href)) return inner;
      const safeHref = href.replace(/"/g, "&quot;");
      return `<a href="${safeHref}" target="_blank" rel="noopener noreferrer" class="underline text-[var(--skin-accent)]">${inner}</a>`;
    }
    return `<${tag.toLowerCase()}>${inner}</${tag.toLowerCase()}>`;
  }

  return Array.from(doc.body.childNodes).map(cleanNode).join("");
}

function injectInlineBlogImages(raw: string, images: string[]): string {
  if (!raw || !images.length) return raw;
  return raw.replace(/【图片(\d+)】/g, (_match, numStr: string) => {
    const idx = Number(numStr) - 1;
    const url = images[idx];
    if (!url) return "";
    return `<img src="${url}" />`;
  });
}

function transformBilingualHtml(sanitized: string, mode: BlogReadMode): string {
  if (!sanitized || mode === "ja-zh" || typeof DOMParser === "undefined") return sanitized;
  const doc = new DOMParser().parseFromString(sanitized, "text/html");
  if (mode === "zh-only") {
    doc.body.querySelectorAll("em").forEach((el) => el.remove());
    return doc.body.innerHTML.replace(/(?:<br\s*\/?>\s*){3,}/gi, "<br><br>").replace(/^(?:\s*<br\s*\/?>)+/i, "");
  }
  if (mode === "zh-ja") {
    const nodes = Array.from(doc.body.childNodes);
    for (let i = 0; i < nodes.length; i += 1) {
      const cur = nodes[i];
      if (cur.nodeType === Node.ELEMENT_NODE && (cur as Element).tagName.toUpperCase() === "EM") {
        // Look ahead past <br> and whitespace text nodes for the paired <span>
        let j = i + 1;
        while (j < nodes.length) {
          const n = nodes[j];
          if (n.nodeType === Node.TEXT_NODE && !(n.textContent || "").trim()) {
            j += 1;
            continue;
          }
          if (n.nodeType === Node.ELEMENT_NODE && (n as Element).tagName.toUpperCase() === "BR") {
            j += 1;
            continue;
          }
          break;
        }
        const pair = nodes[j];
        if (pair && pair.nodeType === Node.ELEMENT_NODE && (pair as Element).tagName.toUpperCase() === "SPAN") {
          const emClone = cur.cloneNode(true);
          const spanClone = pair.cloneNode(true);
          doc.body.replaceChild(spanClone, cur);
          doc.body.replaceChild(emClone, pair);
          i = j;
        }
      }
    }
    return doc.body.innerHTML;
  }
  return sanitized;
}

function renderFuriganaBlocks(
  blocks: Array<{ type?: string; jp?: string; zh?: string; src?: string }>,
  mode: BlogReadMode,
): string {
  const parts: string[] = [];
  for (const blk of blocks) {
    if (blk.type === "img") {
      const safeSrc = String(blk.src || "").replace(/"/g, "&quot;");
      if (/^(https?:\/\/|\/api\/)/i.test(safeSrc)) {
        parts.push(`<img src="${safeSrc}" loading="lazy" class="my-3 max-w-full rounded border border-[var(--skin-border)]" />`);
      }
      continue;
    }
    const jpRaw = String(blk.jp || "");
    const jpHtml = sanitizeBlogHtml(jpRaw);
    const zhRaw = String(blk.zh || "").trim();
    const zhHtml = zhRaw
      ? zhRaw
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/\r?\n/g, "<br>")
      : "";
    if (mode === "zh-only") {
      parts.push(zhHtml ? `<span>${zhHtml}</span>` : `<em>${jpHtml}</em>`);
    } else if (mode === "zh-ja") {
      parts.push(zhHtml ? `<span>${zhHtml}</span><br><em>${jpHtml}</em>` : `<em>${jpHtml}</em>`);
    } else {
      parts.push(zhHtml ? `<em>${jpHtml}</em><br><span>${zhHtml}</span>` : `<em>${jpHtml}</em>`);
    }
  }
  return parts.join("<br><br>");
}

const renderedTranslationHtml = computed(() => {
  const b = archiveStore.activeBlog;
  if (!b?.translated_content) return "";
  if (furiganaOn.value && furiganaBlocks.value.length && readMode.value !== "ja-only") {
    return renderFuriganaBlocks(furiganaBlocks.value, readMode.value);
  }
  const base = sanitizeBlogHtml(injectInlineBlogImages(b.translated_content, b.images ?? []));
  return transformBilingualHtml(base, readMode.value);
});

const isBilingualTranslation = computed(() =>
  /<em\b/i.test(archiveStore.activeBlog?.translated_content || ""),
);

const renderedOriginalHtml = computed(() => {
  const b = archiveStore.activeBlog;
  const raw = b?.content || b?.summary || "";
  if (!raw) return "";
  return sanitizeBlogHtml(injectInlineBlogImages(raw, b?.images ?? []));
});

const hasInlineImagesInBody = computed(() => {
  const b = archiveStore.activeBlog;
  const combined = `${b?.translated_content || ""} ${b?.content || ""}`;
  return /<img\b|【图片\d+】/i.test(combined);
});

watch(
  () => archiveStore.activeBlog,
  (blog) => {
    furiganaOn.value = false;
    furiganaHtml.value = "";
    furiganaTitleHtml.value = "";
    furiganaBlocks.value = [];
    cardStatus.value = "";
    cardBusy.value = false;
    mobileMoreOpen.value = false;
    mobileCardSheetOpen.value = false;
    desktopCardMenuOpen.value = false;
    confirmDeleteTransOpen.value = false;
    readMode.value = blog?.translated_content ? "ja-zh" : "ja-only";
  },
);

async function toggleFurigana() {
  const b = archiveStore.activeBlog;
  if (!b) return;
  if (furiganaOn.value) {
    furiganaOn.value = false;
    return;
  }
  if (furiganaHtml.value || furiganaBlocks.value.length) {
    furiganaOn.value = true;
    return;
  }
  furiganaLoading.value = true;
  try {
    const res = await apiRequest<{
      ok: boolean;
      furigana_html?: string;
      html?: string;
      title?: string;
      furigana_content_json?: string;
    }>("/api/archive/blogs/furigana", {
      method: "POST",
      body: { id: b.id, title: b.title },
    });
    const raw = res.furigana_html || res.html || "";
    furiganaHtml.value = raw ? sanitizeBlogHtml(injectInlineBlogImages(raw, b.images ?? [])) : "";
    furiganaTitleHtml.value = res.title ? sanitizeBlogHtml(res.title) : "";
    if (res.furigana_content_json) {
      try {
        const parsed = JSON.parse(res.furigana_content_json);
        if (Array.isArray(parsed)) furiganaBlocks.value = parsed;
      } catch {
        furiganaBlocks.value = [];
      }
    }
    furiganaOn.value = Boolean(furiganaHtml.value || furiganaBlocks.value.length);
  } catch {
    furiganaOn.value = false;
  } finally {
    furiganaLoading.value = false;
  }
}

async function generateBlogCard() {
  const b = archiveStore.activeBlog;
  if (!b || cardBusy.value) return;
  cardBusy.value = true;
  cardStatus.value = "正在生成博客长图...";
  const resolvedStyle =
    cardStyle.value === "auto"
      ? skinStore.colorScheme === "dark"
        ? "editorial-dark"
        : "editorial"
      : cardStyle.value;
  const apiMode =
    !b.translated_content || readMode.value === "ja-only"
      ? "ja-only"
      : readMode.value === "zh-only"
        ? "zh-only"
        : "ja-zh";
  const triggerCardDownload = (jobId: string) => {
    const a = document.createElement("a");
    a.href = `/api/archive/blogs/card_file?job_id=${encodeURIComponent(jobId)}`;
    a.download = `blog-${b.id}.jpg`;
    a.rel = "noopener";
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(() => a.remove(), 1200);
  };
  try {
    const created = await apiRequest<{ ok: boolean; status?: string; job_id?: string }>(
      "/api/archive/blogs/card",
      { method: "POST", body: { id: b.id, mode: apiMode, style: resolvedStyle } },
    );
    const jobId = created.job_id;
    if (!jobId) {
      cardStatus.value = "未返回任务 ID";
      return;
    }
    if (created.status === "done" || created.status === "ready") {
      cardStatus.value = "长图已就绪，开始下载";
      triggerCardDownload(jobId);
      return;
    }
    for (let i = 0; i < 40; i += 1) {
      const st = await apiRequest<{ ok: boolean; status?: string; error?: string }>(
        `/api/archive/blogs/card_status?job_id=${encodeURIComponent(jobId)}`,
      );
      if (st.status === "done" || st.status === "ready") {
        cardStatus.value = "长图已就绪，开始下载";
        triggerCardDownload(jobId);
        return;
      }
      if (st.status === "failed" || st.status === "error") {
        cardStatus.value = `生成失败：${st.error || "未知错误"}`;
        return;
      }
      await new Promise((r) => setTimeout(r, 1000));
    }
    cardStatus.value = "生成超时，请稍后重试";
  } catch (err) {
    cardStatus.value = `生成失败：${err instanceof Error ? err.message : String(err)}`;
  } finally {
    cardBusy.value = false;
  }
}

async function triggerBlogTranslate() {
  const b = archiveStore.activeBlog;
  if (!b || translateBusy.value) return;
  translateBusy.value = true;
  cardStatus.value = "正在触发 AI 翻译...";
  try {
    const res = await apiRequest<{ ok: boolean; translation?: string; html?: string; title_zh?: string }>(
      "/api/archive/blogs/translate",
      { method: "POST", body: { id: b.id } },
    );
    const translatedHtml = res.translation || res.html || "";
    if (archiveStore.activeBlog?.id === b.id) {
      if (translatedHtml) {
        archiveStore.activeBlog.translated_content = translatedHtml;
        readMode.value = "ja-zh";
      }
      if (res.title_zh && res.title_zh !== archiveStore.activeBlog.title) {
        archiveStore.activeBlog.title_zh = res.title_zh;
      }
    }
    cardStatus.value = "翻译已完成";
  } catch (err) {
    cardStatus.value = `翻译失败：${err instanceof Error ? err.message : String(err)}`;
  } finally {
    translateBusy.value = false;
  }
}

async function deleteBlogTranslation() {
  const b = archiveStore.activeBlog;
  if (!b || translateBusy.value) return;
  translateBusy.value = true;
  try {
    await apiRequest("/api/archive/blogs/delete_translation", {
      method: "POST",
      body: { id: b.id },
    });
    if (archiveStore.activeBlog?.id === b.id) {
      archiveStore.activeBlog.translated_content = "";
      archiveStore.activeBlog.title_zh = "";
    }
    cardStatus.value = "已删除译文";
  } catch (err) {
    cardStatus.value = `删除失败：${err instanceof Error ? err.message : String(err)}`;
  } finally {
    translateBusy.value = false;
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && archiveStore.activeBlog) {
    archiveStore.activeBlog = null;
  }
}

onMounted(() => window.addEventListener("keydown", onKeydown));
onUnmounted(() => window.removeEventListener("keydown", onKeydown));
</script>

<template>
  <Teleport to="body">
    <div
      v-if="archiveStore.activeBlog"
      class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-0 md:p-4"
      role="dialog"
      aria-modal="true"
      aria-label="博客阅读器"
      @click.self="archiveStore.activeBlog = null"
    >
      <div
        class="sk-modal sk-blog-modal w-[100vw] max-w-[100vw] h-[100dvh] m-0 rounded-none md:w-full md:max-w-3xl md:h-auto md:max-h-[86vh] md:rounded-[var(--skin-radius)] overflow-y-auto overflow-x-hidden border-0 md:border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] md:p-6 md:space-y-4 shadow-2xl"
      >
        <!-- Mobile Sticky Compact Toolbar (<= 768px only) -->
        <div
          class="md:hidden sticky top-0 z-20 flex items-center justify-between gap-1.5 px-3 border-b border-[var(--skin-border)] bg-[var(--skin-surface)]/95 backdrop-blur-sm text-xs"
          style="padding-top: max(6px, env(safe-area-inset-top, 0px)); padding-bottom: 6px;"
        >
          <div class="flex items-center gap-1.5 min-w-0">
            <button
              type="button"
              class="inline-flex items-center justify-center gap-1 min-h-[38px] px-2.5 border border-[var(--skin-border)] transition whitespace-nowrap"
              style="border-radius: var(--skin-radius-sm);"
              :class="furiganaOn ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'bg-[var(--skin-surface-2)]'"
              :disabled="furiganaLoading"
              @click="toggleFurigana"
            >
              <Languages class="w-3.5 h-3.5 shrink-0" />
              <span>{{ furiganaLoading ? "注音" : "振假名" }}</span>
            </button>
            <button
              v-if="authStore.canTranslateBlog"
              type="button"
              class="inline-flex items-center justify-center gap-1 min-h-[38px] px-2.5 border border-[var(--skin-border)] transition whitespace-nowrap"
              style="border-radius: var(--skin-radius-sm);"
              :class="archiveStore.activeBlog.translated_content ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30' : 'bg-[var(--skin-surface-2)]'"
              :disabled="translateBusy || Boolean(archiveStore.activeBlog.translated_content)"
              @click="triggerBlogTranslate"
            >
              <Sparkles class="w-3.5 h-3.5 shrink-0" />
              <span>{{ translateBusy ? "翻译中" : archiveStore.activeBlog.translated_content ? "已翻译" : "翻译" }}</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center justify-center gap-1 min-h-[38px] px-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] transition whitespace-nowrap"
              style="border-radius: var(--skin-radius-sm);"
              :disabled="cardBusy"
              @click="mobileCardSheetOpen = true"
            >
              <Download class="w-3.5 h-3.5 shrink-0" />
              <span>长图</span>
            </button>
          </div>
          <div class="flex items-center gap-1 shrink-0 relative">
            <button
              v-if="authStore.isAdmin && archiveStore.activeBlog.translated_content"
              type="button"
              class="inline-flex items-center justify-center min-w-[38px] min-h-[38px] border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]"
              style="border-radius: var(--skin-radius-sm);"
              aria-label="更多操作"
              @click="mobileMoreOpen = !mobileMoreOpen"
            >
              <MoreHorizontal class="w-4 h-4" />
            </button>
            <div
              v-if="mobileMoreOpen"
              class="absolute right-10 top-full mt-1.5 z-30 min-w-[140px] border border-[var(--skin-border)] bg-[var(--skin-surface)] shadow-xl p-1"
              style="border-radius: var(--skin-radius-sm);"
            >
              <button
                type="button"
                class="w-full text-left flex items-center gap-2 px-3 py-2.5 text-xs text-rose-500 hover:bg-[var(--skin-surface-2)]"
                @click="mobileMoreOpen = false; confirmDeleteTransOpen = true"
              >
                <Trash2 class="w-3.5 h-3.5" />
                <span>清除译文</span>
              </button>
            </div>
            <button
              type="button"
              class="inline-flex items-center justify-center min-w-[38px] min-h-[38px] border border-[var(--skin-border)] text-[var(--skin-text)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
              aria-label="关闭博客阅读器"
              @click="archiveStore.activeBlog = null"
            >
              <X class="w-4 h-4" />
            </button>
          </div>
        </div>

        <!-- Desktop Header (> 768px preserved unchanged) -->
        <div class="hidden md:flex items-start justify-between gap-4 border-b border-[var(--skin-border)] pb-3">
          <div class="min-w-0">
            <div class="text-xs text-[var(--skin-muted)] font-mono">
              {{ groupLabel(archiveStore.activeBlog.group) }} · {{ archiveStore.activeBlog.author || archiveStore.activeBlog.member || "" }} · {{ archiveStore.activeBlog.published_at || archiveStore.activeBlog.date || "" }}
            </div>
            <div
              v-if="archiveStore.activeBlog.title_zh && archiveStore.activeBlog.title_zh !== archiveStore.activeBlog.title && readMode !== 'ja-only' && readMode !== 'zh-only'"
              class="text-xs text-[var(--skin-muted)] mt-1 leading-relaxed"
            >
              <span v-if="furiganaOn && furiganaTitleHtml" v-html="furiganaTitleHtml"></span>
              <span v-else>{{ archiveStore.activeBlog.title }}</span>
            </div>
            <h3
              v-if="archiveStore.activeBlog.title_zh && archiveStore.activeBlog.title_zh !== archiveStore.activeBlog.title && readMode !== 'ja-only'"
              class="text-xl font-semibold mt-0.5"
            >
              {{ archiveStore.activeBlog.title_zh }}
            </h3>
            <h3 v-else-if="furiganaOn && furiganaTitleHtml" class="text-xl font-semibold mt-1 leading-9" v-html="furiganaTitleHtml"></h3>
            <h3 v-else class="text-xl font-semibold mt-1">{{ archiveStore.activeBlog.title }}</h3>
          </div>
          <div class="flex flex-wrap items-center gap-1.5 shrink-0 text-xs">
            <button
              type="button"
              class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] hover:opacity-85 transition"
              style="border-radius: var(--skin-radius-sm);"
              :class="furiganaOn ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'bg-[var(--skin-surface-2)]'"
              :disabled="furiganaLoading"
              @click="toggleFurigana"
            >
              <Languages class="w-3.5 h-3.5" />
              <span>{{ furiganaLoading ? "注音中" : "振假名" }}</span>
            </button>
            <button
              v-if="authStore.canTranslateBlog"
              type="button"
              class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] transition"
              style="border-radius: var(--skin-radius-sm);"
              :class="archiveStore.activeBlog.translated_content ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30 cursor-default' : 'bg-[var(--skin-surface-2)] hover:opacity-85'"
              :disabled="translateBusy || Boolean(archiveStore.activeBlog.translated_content)"
              :title="archiveStore.activeBlog.translated_content ? '该博客已包含完整译文' : '触发智能模型翻译'"
              @click="triggerBlogTranslate"
            >
              <Sparkles class="w-3.5 h-3.5" />
              <span>{{ translateBusy ? "翻译中" : archiveStore.activeBlog.translated_content ? "✓ 已翻译" : "翻译" }}</span>
            </button>
            <button
              v-else-if="!archiveStore.activeBlog.translated_content"
              type="button"
              class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)] opacity-60 cursor-not-allowed"
              style="border-radius: var(--skin-radius-sm);"
              disabled
              title="暂无译文，发起翻译需要管理员授予博客翻译权限"
            >
              <Sparkles class="w-3.5 h-3.5" />
              <span>需翻译权限</span>
            </button>
            <button
              v-if="authStore.isAdmin && archiveStore.activeBlog.translated_content"
              type="button"
              class="p-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-red-500"
              style="border-radius: var(--skin-radius-sm);"
              title="删除译文"
              :disabled="translateBusy"
              @click="deleteBlogTranslation"
            >
              <Trash2 class="w-3.5 h-3.5" />
            </button>
            <div class="relative">
              <button
                type="button"
                class="inline-flex items-center gap-1 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:opacity-85 transition"
                style="border-radius: var(--skin-radius-sm);"
                :disabled="cardBusy"
                @click="desktopCardMenuOpen = !desktopCardMenuOpen"
              >
                <Download class="w-3.5 h-3.5" />
                <span>长图</span>
              </button>
              <div
                v-if="desktopCardMenuOpen"
                class="absolute right-0 top-full mt-1.5 z-30 w-52 p-3 border border-[var(--skin-border)] bg-[var(--skin-surface)] shadow-xl space-y-2.5 text-xs"
                style="border-radius: var(--skin-radius-sm);"
              >
                <div class="text-[11px] text-[var(--skin-muted)]">长图风格</div>
                <select
                  v-model="cardStyle"
                  class="w-full px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] text-xs"
                  style="border-radius: var(--skin-radius-sm);"
                >
                  <option value="auto">跟随主题（纸媒）</option>
                  <option value="editorial">纸媒浅色</option>
                  <option value="editorial-dark">纸媒深色</option>
                  <option value="classic">经典暗色渐变</option>
                </select>
                <button
                  type="button"
                  class="w-full py-1.5 text-white font-medium disabled:opacity-50"
                  style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
                  :disabled="cardBusy"
                  @click="desktopCardMenuOpen = false; generateBlogCard()"
                >
                  {{ cardBusy ? "生成中..." : "立即生成长图" }}
                </button>
              </div>
            </div>
            <button
              type="button"
              class="p-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
              style="border-radius: var(--skin-radius-sm);"
              aria-label="关闭博客阅读器"
              @click="archiveStore.activeBlog = null"
            >
              <X class="w-4 h-4" />
            </button>
          </div>
        </div>

        <!-- Mobile Scrollable Article Container (full-width meta + title + segmented tabs + rich body) -->
        <div
          class="px-4 sm:px-5 md:px-0 pt-3.5 md:pt-0 space-y-3.5 md:space-y-4"
          style="padding-bottom: calc(28px + env(safe-area-inset-bottom, 0px));"
        >
          <!-- Mobile Full-Width Meta & Title Block (scrolls naturally with body) -->
          <div class="md:hidden w-full min-w-0 border-b border-[var(--skin-border)] pb-3 space-y-1.5">
            <div class="text-[11px] text-[var(--skin-muted)] font-mono tabular-nums truncate">
              {{ groupLabel(archiveStore.activeBlog.group) }} · {{ archiveStore.activeBlog.author || archiveStore.activeBlog.member || "" }} · {{ archiveStore.activeBlog.published_at || archiveStore.activeBlog.date || "" }}
            </div>
            <div
              v-if="archiveStore.activeBlog.title_zh && archiveStore.activeBlog.title_zh !== archiveStore.activeBlog.title && readMode !== 'ja-only' && readMode !== 'zh-only'"
              class="text-xs text-[var(--skin-muted)] leading-relaxed break-words"
            >
              <span v-if="furiganaOn && furiganaTitleHtml" v-html="furiganaTitleHtml"></span>
              <span v-else>{{ archiveStore.activeBlog.title }}</span>
            </div>
            <h3
              v-if="archiveStore.activeBlog.title_zh && archiveStore.activeBlog.title_zh !== archiveStore.activeBlog.title && readMode !== 'ja-only'"
              class="text-lg font-semibold leading-snug break-words"
              style="font-family: var(--skin-serif);"
            >
              {{ archiveStore.activeBlog.title_zh }}
            </h3>
            <h3
              v-else-if="furiganaOn && furiganaTitleHtml"
              class="text-lg font-semibold leading-8 break-words"
              style="font-family: var(--skin-serif);"
              v-html="furiganaTitleHtml"
            ></h3>
            <h3
              v-else
              class="text-lg font-semibold leading-snug break-words"
              style="font-family: var(--skin-serif);"
            >
              {{ archiveStore.activeBlog.title }}
            </h3>
          </div>

          <div v-if="cardStatus" class="text-xs font-mono text-[var(--skin-muted)]">{{ cardStatus }}</div>
          <div v-if="archiveStore.blogDetailLoading" class="text-xs font-mono text-[var(--skin-muted)]">正在加载博客完整正文...</div>

          <!-- Reading Mode Bar: 4-col full-width grid on mobile; inline + card style on desktop -->
          <div
            v-if="archiveStore.activeBlog.translated_content"
            class="flex flex-col md:flex-row md:items-center md:justify-between gap-2 pb-2.5 border-b border-[var(--skin-border)] text-xs"
          >
            <div class="grid grid-cols-4 w-full md:w-auto md:inline-flex border border-[var(--skin-border)] overflow-hidden" style="border-radius: var(--skin-radius-sm);">
              <button
                v-for="m in READ_MODES"
                :key="m.id"
                type="button"
                class="min-h-[38px] md:min-h-0 px-1.5 md:px-3 py-1.5 md:py-1 text-center whitespace-nowrap transition text-[11px] md:text-xs"
                :class="readMode === m.id ? 'bg-[var(--skin-accent)] text-white font-medium' : 'bg-[var(--skin-surface-2)] text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
                @click="readMode = m.id"
              >
                {{ m.label }}
              </button>
            </div>
          </div>

          <!-- Mode: Japanese Original -->
          <div
            v-if="readMode === 'ja-only' || !renderedTranslationHtml"
            class="space-y-2"
          >
            <div class="text-[11px] font-mono uppercase tracking-wider text-[var(--skin-muted)]">
              {{ furiganaOn ? "日文原文（振假名注音）" : "日文原文" }}
            </div>
            <div
              v-if="furiganaOn && furiganaHtml"
              class="blog-rich-body text-[15px] md:text-sm leading-[1.85] md:leading-8"
              v-html="furiganaHtml"
            ></div>
            <div
              v-else
              class="blog-rich-body text-[15px] md:text-sm leading-[1.8] md:leading-7"
              v-html="renderedOriginalHtml"
            ></div>
          </div>

          <!-- Mode: Bilingual (ja-zh / zh-ja) or Chinese Only (zh-only) -->
          <div v-else class="space-y-2">
            <div class="blog-rich-body text-[15px] md:text-sm" :class="furiganaOn ? 'leading-[1.85] md:leading-8' : 'leading-[1.8] md:leading-7'" v-html="renderedTranslationHtml"></div>
          </div>

          <div v-if="archiveStore.activeBlog.images?.length && !hasInlineImagesInBody" class="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2">
            <img
              v-for="(img, idx) in archiveStore.activeBlog.images"
              :key="img"
              :src="img"
              :alt="`${archiveStore.activeBlog.title} #${idx + 1}`"
              loading="lazy"
              class="w-full h-auto max-w-full object-cover cursor-zoom-in border border-[var(--skin-border)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="archiveStore.openLightbox(archiveStore.activeBlog!.images!.map(u => ({ url: u, member: archiveStore.activeBlog!.author })), idx)"
            />
          </div>
        </div>

        <!-- Mobile Card Style Export Bottom Sheet -->
        <div
          v-if="mobileCardSheetOpen"
          class="md:hidden fixed inset-0 z-50 bg-black/55 flex items-end justify-center"
          @click.self="mobileCardSheetOpen = false"
        >
          <div
            class="w-full bg-[var(--skin-surface)] border-t border-[var(--skin-border)] p-4 space-y-3 text-xs"
            style="padding-bottom: calc(20px + env(safe-area-inset-bottom, 0px));"
          >
            <div class="flex items-center justify-between">
              <span class="text-sm font-semibold">导出博客长图</span>
              <button type="button" class="p-1.5 text-[var(--skin-muted)]" @click="mobileCardSheetOpen = false"><X class="w-4 h-4" /></button>
            </div>
            <div class="space-y-1.5">
              <label class="block text-[11px] text-[var(--skin-muted)]">选择长图风格</label>
              <select
                v-model="cardStyle"
                class="w-full min-h-[42px] px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]"
                style="border-radius: var(--skin-radius-sm);"
              >
                <option value="auto">跟随主题（纸媒）</option>
                <option value="editorial">纸媒浅色</option>
                <option value="editorial-dark">纸媒深色</option>
                <option value="classic">经典暗色渐变</option>
              </select>
            </div>
            <button
              type="button"
              class="w-full min-h-[42px] py-2 text-white font-medium disabled:opacity-50"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="cardBusy"
              @click="mobileCardSheetOpen = false; generateBlogCard()"
            >
              {{ cardBusy ? "生成中..." : "立即生成并下载长图" }}
            </button>
          </div>
        </div>

        <!-- Mobile Delete Translation Confirmation Modal -->
        <div
          v-if="confirmDeleteTransOpen"
          class="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4"
          @click.self="confirmDeleteTransOpen = false"
        >
          <div class="w-full max-w-xs p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3 text-xs shadow-2xl" style="border-radius: var(--skin-radius);">
            <div class="text-sm font-semibold">确认清除译文？</div>
            <p class="text-[var(--skin-muted)]">将删除本篇博客的 AI 译文，之后可重新触发翻译。</p>
            <div class="flex items-center justify-end gap-2">
              <button type="button" class="min-h-[38px] px-3 py-1.5 border border-[var(--skin-border)]" @click="confirmDeleteTransOpen = false">取消</button>
              <button type="button" class="min-h-[38px] px-3 py-1.5 bg-rose-600 text-white" @click="confirmDeleteTransOpen = false; deleteBlogTranslation()">确认清除</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.blog-rich-body :deep(em) {
  font-style: normal;
  color: var(--skin-muted);
  display: inline;
}
.blog-rich-body :deep(span) {
  color: var(--skin-text);
}
.blog-rich-body :deep(img) {
  max-width: 100%;
  height: auto;
}
</style>
