<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { ChevronRight, X } from "lucide-vue-next";
import VoiceWavePlayer from "@/components/shared/VoiceWavePlayer.vue";
import {
  fetchRecapDetails,
  type RecapCategory,
  type RecapDetails,
  type RecapMember,
  type RecapResponse,
} from "@/core/api/recap";

const props = defineProps<{
  recap: RecapResponse;
  category: RecapCategory | "members";
  label: string;
  scope: string;
}>();
defineEmits<{ close: []; select: [member: RecapMember] }>();
const labels = { blog: "博客", text: "文字", picture: "图片", video: "视频", voice: "语音" };
const members = computed(() =>
  props.recap.member ? [props.recap.member] : props.recap.members.filter((m) => m.total > 0),
);
const dialog = ref<HTMLDialogElement>();
const results = ref<RecapDetails>();
const page = ref(1);
const error = ref("");
const failed = ref(new Set<string>());
let controller: AbortController | undefined;
let playing: HTMLMediaElement | undefined;

function itemArchiveHref(item: RecapDetails["items"][number]): string {
  const params = new URLSearchParams();
  if (item.type === "blog") {
    params.set("section", "blogs");
    if (item.title) params.set("q", item.title);
  } else {
    params.set("section", "messages");
    if (item.member) params.set("member", item.member);
    if (item.date) params.set("date", item.date.slice(0, 10));
  }
  return `/archive?${params.toString()}`;
}

function play(event: Event) {
  const media = event.target as HTMLMediaElement;
  if (playing && playing !== media) playing.pause();
  playing = media;
}

async function load(next: number) {
  if (props.category === "members") return;
  controller?.abort();
  playing?.pause();
  playing = undefined;
  const ctrl = new AbortController();
  controller = ctrl;
  page.value = next;
  results.value = undefined;
  failed.value.clear();
  error.value = "";
  try {
    const data = await fetchRecapDetails(props.recap, props.category, next, ctrl.signal);
    if (!ctrl.signal.aborted) results.value = data;
  } catch (e) {
    if (!ctrl.signal.aborted) error.value = e instanceof Error ? e.message : String(e);
  }
}

onMounted(() => {
  dialog.value?.showModal();
  void load(1);
});
onBeforeUnmount(() => {
  controller?.abort();
  playing?.pause();
  dialog.value?.close();
});
</script>

<template>
  <dialog ref="dialog" aria-labelledby="detailTitle" @close="$emit('close')" @click.self="dialog?.close()">
    <div class="panel">
      <header>
        <div>
          <h2 id="detailTitle">
            {{ label }}明细
            <small v-if="category === 'members'">{{ members.length }} 人</small>
            <small v-else-if="results">{{ results.total.toLocaleString() }} 条</small>
          </h2>
          <p>{{ scope }} · {{ recap.range.label }} · JST</p>
        </div>
        <button type="button" aria-label="关闭明细" @click="dialog?.close()">
          <X :size="18" />
        </button>
      </header>
      <div v-if="category === 'members'" class="entries">
        <p v-if="!members.length" class="status">本期暂无活跃成员</p>
        <button v-for="m in members" :key="m.key" type="button" class="member" @click="$emit('select', m)">
          <strong>{{ m.display }}</strong>
          <small>消息 {{ m.messages }} · 博客 {{ m.blogs }}</small>
          <ChevronRight :size="15" />
        </button>
      </div>
      <div v-else-if="error" class="status" role="alert">
        {{ error }} <button type="button" @click="load(page)">重试</button>
      </div>
      <p v-else-if="!results" class="status" role="status">正在加载明细…</p>
      <template v-else>
        <div class="entries">
          <p v-if="!results.items.length" class="status">本期暂无匹配内容</p>
          <article v-for="item in results.items" :key="`${item.type}-${item.member}-${item.id}`">
            <div class="meta">
              <strong>{{ item.display }}</strong>
              <small>{{ labels[item.type] }}</small>
              <time :datetime="item.date">{{ item.date.replace("T", " ").slice(0, 16) }}</time>
              <a :href="itemArchiveHref(item)" target="_blank" rel="noopener" class="rp-archive-link">前往归档 →</a>
            </div>
            <h3 v-if="item.title">{{ item.title }}</h3>
            <details v-if="item.text.length > 240">
              <summary>展开全文</summary>
              <div class="copy">{{ item.text }}</div>
            </details>
            <div v-else-if="item.text" class="copy">{{ item.text }}</div>
            <template v-if="item.type !== 'text' && item.type !== 'blog'">
              <p v-if="!item.media_url">暂无本地媒体文件</p>
              <p v-else-if="failed.has(item.media_url)">
                媒体加载失败，<a :href="item.media_url" target="_blank" rel="noopener">打开原文件</a>
              </p>
              <VoiceWavePlayer
                v-else-if="item.type === 'voice'"
                :src="item.media_url"
                :aria-label="`${item.display}的语音`"
                @play="play"
                @error="failed.add(item.media_url)"
              />
              <video
                v-else-if="item.type === 'video'"
                :src="item.media_url"
                controls
                playsinline
                preload="none"
                :aria-label="`${item.display}的视频`"
                @play="play"
                @error="failed.add(item.media_url)"
              />
              <a v-else :href="item.media_url" target="_blank" rel="noopener">
                <img
                  :src="`${item.media_url}?thumb=1`"
                  loading="lazy"
                  :alt="`查看${item.display}的原图`"
                  @error="failed.add(item.media_url)"
                />
              </a>
            </template>
          </article>
        </div>
        <footer v-if="results.total_pages > 1">
          <button type="button" :disabled="page === 1" @click="load(page - 1)">上一页</button>
          <label>
            第
            <input
              type="number"
              :value="page"
              min="1"
              :max="results.total_pages"
              aria-label="跳转页码"
              @change="load(Math.min(results.total_pages, Math.max(1, Math.trunc(($event.target as HTMLInputElement).valueAsNumber || page))))"
            />
            / {{ results.total_pages }} 页
          </label>
          <button type="button" :disabled="page >= results.total_pages" @click="load(page + 1)">下一页</button>
        </footer>
      </template>
    </div>
  </dialog>
</template>

<style scoped>
dialog {
  width: min(40rem, 94vw);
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
.panel { display: flex; flex-direction: column; max-height: 86vh; max-height: 86dvh; }
header, footer, .member, .meta { display: flex; gap: 10px; align-items: center; justify-content: space-between; }
header, footer, article, .status, .member { padding: 14px 18px; }
header { border-bottom: 1px solid var(--skin-border); }
h2 { font: 600 18px var(--skin-serif, serif); }
h3 { font-weight: 600; margin-bottom: 5px; }
p, small, time, footer { font-size: 12px; color: var(--skin-muted); }
p { margin-top: 4px; }
button, summary, a { color: var(--skin-accent); cursor: pointer; }
button { min-height: 40px; min-width: 40px; display: grid; place-items: center; flex-shrink: 0; }
button:disabled { color: var(--skin-muted); opacity: .6; cursor: default; }
.entries { overflow-y: auto; overscroll-behavior: contain; }
.entries > * + *, footer { border-top: 1px solid var(--skin-border); }
.member { width: 100%; text-align: left; }
.member:hover { background: var(--skin-bg); }
footer { padding-block: 5px; }
input { width: 4em; text-align: center; padding: 6px 0; border-radius: var(--skin-radius-sm, 10px); background: var(--skin-bg); border: 1px solid var(--skin-border); }
.rp-archive-link { font-size: 11px; white-space: nowrap; }
.meta { justify-content: flex-start; flex-wrap: wrap; margin-bottom: 8px; }
time, .member small { margin-left: auto; }
.copy { white-space: pre-wrap; line-height: 1.75; }
summary { padding-block: 5px; }
audio, video { width: 100%; max-height: 42vh; margin-top: 8px; }
img { max-width: 100%; max-height: 38vh; border-radius: var(--skin-radius-sm); }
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
  header, footer, article, .status, .member {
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
  input {
    font-size: 16px;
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
