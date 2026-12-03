<script setup lang="ts">
import { computed, ref } from "vue";
import { Star, Copy, Tag } from "lucide-vue-next";
import { useArchiveStore, type ArchiveMessageItem } from "@/core/stores/archive";

const props = defineProps<{
  msg: ArchiveMessageItem;
}>();

const store = useArchiveStore();
const editingTag = ref(false);
const tagDraft = ref("");

const hasCopyableText = computed(() =>
  Boolean(
    (props.msg.text || "").trim() ||
      (props.msg.translated_text || props.msg.translation || "").trim(),
  ),
);

async function copyMessage() {
  if (!hasCopyableText.value) return;
  const parts: string[] = [];
  const memberName = (props.msg.member || "成员").replace(/_/g, " ");
  const timeStr = (props.msg.published_at || props.msg.time || "").trim();
  parts.push(timeStr ? `${memberName} ${timeStr}` : memberName);

  const orig = (props.msg.text || "").trim();
  if (orig) parts.push(orig);

  const trans = (props.msg.translated_text || props.msg.translation || "").trim();
  if (trans) {
    parts.push("----------------------------------------");
    parts.push(trans);
  }

  const text = parts.join("\n\n");
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    store.showToast("已复制整条消息与译文");
  } catch {
    store.showToast("复制失败，请手动选中复制");
  }
}

function startEditTag() {
  tagDraft.value = props.msg.custom_tags || "";
  editingTag.value = true;
}

async function submitTag() {
  await store.saveCustomTags(props.msg, tagDraft.value.trim());
  editingTag.value = false;
}
</script>

<template>
  <div class="pt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--skin-muted)]">
    <div class="flex flex-wrap items-center gap-1.5">
      <template v-if="store.showAutoTags && msg.tags?.length">
        <span
          v-for="t in msg.tags"
          :key="t"
          class="px-2 py-0.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
        >
          #{{ t }}
        </span>
      </template>
      <span
        v-if="msg.custom_tags"
        class="px-2 py-0.5 border border-[var(--skin-accent)]/40"
        style="color: var(--skin-accent); border-radius: var(--skin-radius-sm);"
      >
        {{ msg.custom_tags }}
      </span>
    </div>

    <div class="flex items-center gap-1">
      <button
        type="button"
        class="inline-flex items-center justify-center gap-1.5 min-h-[40px] px-2.5 py-2 hover:text-[var(--skin-text)] transition"
        :style="msg.favorited ? { color: '#f59e0b' } : {}"
        @click="store.toggleFavorite(msg)"
      >
        <Star class="w-3.5 h-3.5 shrink-0" :fill="msg.favorited ? 'currentColor' : 'none'" />
        <span>{{ msg.favorited ? "已收藏" : "收藏" }}</span>
      </button>
      <button
        v-if="hasCopyableText"
        type="button"
        class="inline-flex items-center justify-center gap-1.5 min-h-[40px] px-2.5 py-2 hover:text-[var(--skin-text)] transition"
        title="复制整条消息与译文"
        @click="copyMessage"
      >
        <Copy class="w-3.5 h-3.5 shrink-0" />
        <span>复制</span>
      </button>
      <button
        type="button"
        class="inline-flex items-center justify-center gap-1.5 min-h-[40px] px-2.5 py-2 hover:text-[var(--skin-text)] transition"
        @click="startEditTag"
      >
        <Tag class="w-3.5 h-3.5 shrink-0" />
        <span>标签</span>
      </button>
    </div>

    <div v-if="editingTag" class="w-full flex items-center gap-2 pt-1">
      <input
        v-model="tagDraft"
        type="text"
        placeholder="输入自定义标签（逗号分隔）..."
        class="flex-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)]"
        style="border-radius: var(--skin-radius-sm);"
        @keyup.enter="submitTag"
      />
      <button type="button" class="px-2.5 py-1 text-white" style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);" @click="submitTag">保存</button>
      <button type="button" class="px-2 py-1 border border-[var(--skin-border)]" @click="editingTag = false">取消</button>
    </div>
  </div>
</template>
