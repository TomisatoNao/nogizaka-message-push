<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { X } from "lucide-vue-next";
import { fetchRecapMentions, type RecapResponse, type WordMentions } from "@/core/api/recap";

const props = defineProps<{ recap: RecapResponse; word: string; scope: string }>();
defineEmits<{ close: [] }>();
const labels = { blog: "博客", text: "文字", picture: "图片", video: "视频", voice: "语音" };
const archiveSearchHref = computed(() => {
  const params = new URLSearchParams();
  if (props.recap.word_source === "blog") {
    params.set("section", "blogs");
    if (props.recap.group && props.recap.group !== "all") params.set("group", props.recap.group);
  } else {
    params.set("section", "messages");
    if (props.recap.member?.key) params.set("member", props.recap.member.key);
  }
  params.set("q", props.word);
  return `/archive?${params.toString()}`;
});
const dialog = ref<HTMLDialogElement>();
const results = ref<WordMentions>();
const error = ref("");
const page = ref(1);
let request: AbortController | undefined;

async function load(next: number) {
  request?.abort();
  const ctrl = new AbortController();
  request = ctrl;
  page.value = next;
  results.value = undefined;
  error.value = "";
  try {
    const response = await fetchRecapMentions(props.recap, props.word, next, ctrl.signal);
    if (!ctrl.signal.aborted) results.value = response;
  } catch (e) {
    if (!ctrl.signal.aborted) error.value = e instanceof Error ? e.message : String(e);
  }
}

onMounted(() => {
  dialog.value?.showModal();
  void load(1);
});
onBeforeUnmount(() => {
  request?.abort();
  dialog.value?.close();
});
</script>

<template>
  <dialog ref="dialog" aria-labelledby="mentionsTitle" @close="$emit('close')" @click.self="dialog?.close()">
    <div class="panel">
      <header>
        <div class="min-w-0">
          <h2 id="mentionsTitle">「{{ word }}」的来源</h2>
          <p>{{ scope }} · {{ recap.range.label }} · JST</p>
          <p v-if="results" aria-live="polite">
            {{ results.total }} 条内容 · 共出现 {{ results.occurrences }} 次
            <a :href="archiveSearchHref" target="_blank" rel="noopener" class="rp-archive-search-link">去归档检索 →</a>
          </p>
        </div>
        <button type="button" aria-label="关闭来源" @click="dialog?.close()">
          <X :size="18" />
        </button>
      </header>
      <div v-if="error" class="status" role="alert">
        {{ error }} <button type="button" @click="load(page)">重试</button>
      </div>
      <div v-else-if="!results" class="status" role="status">正在查找来源…</div>
      <template v-else>
        <div class="entries">
          <p v-if="!results.items.length" class="status">未找到匹配内容，请刷新回顾。</p>
          <article v-for="item in results.items" :key="`${item.type}-${item.member}-${item.id}`">
            <div class="meta">
              <strong>{{ item.display }}</strong>
              <span>{{ labels[item.type] }}</span>
              <time>{{ item.date.replace("T", " ").slice(0, 16) }}</time>
              <span class="ml-auto">{{ item.count }} 次</span>
            </div>
            <template v-if="item.parts.join('').length > 240">
              <h3 v-if="item.title">{{ item.title }}</h3>
              <div class="excerpt">
                {{ item.parts[0].length > 65 ? "…" : "" }}{{ item.parts[0].slice(-65) }}<mark>{{ item.parts[1] }}</mark>{{ item.parts.slice(2).join("").slice(0, 95) }}{{ item.parts.slice(2).join("").length > 95 ? "…" : "" }}
              </div>
              <details>
                <summary>查看原文</summary>
                <div class="original">
                  <template v-for="(part, i) in item.parts" :key="i">
                    <mark v-if="i % 2">{{ part }}</mark>
                    <template v-else>{{ part }}</template>
                  </template>
                </div>
              </details>
            </template>
            <div v-else class="original">
              <template v-for="(part, i) in item.parts" :key="i">
                <mark v-if="i % 2">{{ part }}</mark>
                <template v-else>{{ part }}</template>
              </template>
            </div>
          </article>
        </div>
        <footer v-if="page > 1 || results.has_more">
          <button type="button" :disabled="page === 1" @click="load(page - 1)">上一页</button>
          第 {{ page }} 页
          <button type="button" :disabled="!results.has_more" @click="load(page + 1)">下一页</button>
        </footer>
      </template>
    </div>
  </dialog>
</template>

<style scoped>
dialog {
  width: min(38rem, 94vw);
  margin: auto;
  padding: 0;
  border-radius: var(--skin-radius);
  border: 1px solid var(--skin-border);
  background: var(--skin-surface);
  color: var(--skin-text);
  font-size: 14px;
  overflow-wrap: anywhere;
  box-shadow: var(--shadow-elevated, 0 18px 42px -12px rgba(0, 0, 0, 0.35));
  opacity: 0;
  transform: translateY(10px) scale(0.97);
  transition:
    opacity 0.24s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1)),
    transform 0.28s var(--ease-out-expo, cubic-bezier(0.16, 1, 0.3, 1)),
    overlay 0.24s allow-discrete,
    display 0.24s allow-discrete;
}
dialog[open] {
  opacity: 1;
  transform: translateY(0) scale(1);
}
@starting-style {
  dialog[open] {
    opacity: 0;
    transform: translateY(10px) scale(0.97);
  }
}
dialog::backdrop {
  background: rgb(0 0 0 / 0%);
  backdrop-filter: blur(0px);
  transition:
    background-color 0.24s ease,
    backdrop-filter 0.24s ease,
    overlay 0.24s allow-discrete,
    display 0.24s allow-discrete;
}
dialog[open]::backdrop {
  background: rgb(0 0 0 / 55%);
  backdrop-filter: blur(2px);
}
@starting-style {
  dialog[open]::backdrop {
    background: rgb(0 0 0 / 0%);
    backdrop-filter: blur(0px);
  }
}
.panel { display: flex; flex-direction: column; max-height: 84vh; max-height: 84dvh; }
header, footer, .meta { display: flex; justify-content: space-between; gap: 10px; align-items: center; }
header, footer, article, .status { padding: 14px 18px; }
header { border-bottom: 1px solid var(--skin-border); }
h2 { font: 600 18px var(--skin-serif, serif); }
h3 { font-weight: 600; margin-bottom: 5px; }
p, .meta, footer { font-size: 12px; color: var(--skin-muted); }
p { margin-top: 4px; }
button, summary { color: var(--skin-accent); cursor: pointer; }
button { min-height: 40px; min-width: 40px; display: grid; place-items: center; flex-shrink: 0; }
button:disabled { color: var(--skin-muted); opacity: .6; cursor: default; }
.entries { overflow-y: auto; overscroll-behavior: contain; }
article + article, footer { border-top: 1px solid var(--skin-border); }
footer { padding-block: 4px; }
.meta { justify-content: flex-start; flex-wrap: wrap; margin-bottom: 6px; }
.meta strong { color: var(--skin-text); font-size: 14px; }
.original, .excerpt { white-space: pre-wrap; line-height: 1.8; }
summary { font-size: 13px; padding-block: 6px; }
mark { background: color-mix(in srgb, var(--skin-accent) 20%, transparent); color: inherit; font-weight: 600; }
.rp-archive-search-link { margin-left: 8px; }
@media (max-width: 640px) {
  dialog {
    width: 100vw;
    max-width: 100vw;
    margin: auto 0 0;
    border-radius: 16px 16px 0 0;
    border-bottom: 0;
    transform: translateY(28px);
  }
  dialog[open] {
    transform: translateY(0);
  }
  @starting-style {
    dialog[open] {
      opacity: 0;
      transform: translateY(28px);
    }
  }
  .panel {
    max-height: 88dvh;
    padding-bottom: env(safe-area-inset-bottom, 0px);
  }
  header, footer, article, .status {
    padding: 12px 14px;
  }
  footer {
    flex-wrap: wrap;
    padding-block: 8px;
  }
  button {
    min-height: 44px;
    min-width: 44px;
  }
}
@media (prefers-reduced-motion: reduce) {
  dialog,
  dialog::backdrop {
    transition: none !important;
    transform: none !important;
  }
}
</style>
