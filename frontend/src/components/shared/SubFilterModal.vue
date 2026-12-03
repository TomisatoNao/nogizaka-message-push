<script setup lang="ts">
import { reactive, ref, watch } from "vue";
import { X } from "lucide-vue-next";
import {
  SUBSCRIPTION_KEYS,
  useAdminStore,
  type SubscriptionKey,
} from "@/core/stores/admin";

const BLOG_GROUP_OPTIONS = [
  { id: "nogizaka", label: "乃木坂46" },
  { id: "sakurazaka", label: "櫻坂46" },
  { id: "hinatazaka", label: "日向坂46" },
];

const store = useAdminStore();
const draft = reactive<Record<SubscriptionKey, boolean>>({
  push_message: true,
  push_blog: false,
  push_x: true,
  push_instagram: true,
  push_tiktok: true,
  push_live: true,
  push_alert: false,
});
const membersInput = ref("");
const selectedBlogGroups = ref<string[]>([]);
const blogCardMode = ref<string>("");

watch(
  () => store.editingChannel,
  (ch) => {
    if (!ch) return;
    for (const def of SUBSCRIPTION_KEYS) {
      draft[def.key] = ch.subFlags[def.key];
    }
    membersInput.value = ch.members.join(", ");
    selectedBlogGroups.value = [...ch.blogGroups];
    blogCardMode.value = String(ch.raw.blog_card_mode || "");
  },
  { immediate: true },
);

function toggleBlogGroup(id: string) {
  if (selectedBlogGroups.value.includes(id)) {
    selectedBlogGroups.value = selectedBlogGroups.value.filter((g) => g !== id);
  } else {
    selectedBlogGroups.value = [...selectedBlogGroups.value, id];
  }
}

function save() {
  if (!store.editingChannel) return;
  const parsedMembers = membersInput.value
    .split(/[,，\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
  store.applySubFlags(
    store.editingChannel.id,
    { ...draft },
    parsedMembers,
    [...selectedBlogGroups.value],
    blogCardMode.value || undefined,
  );
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="store.editingChannel"
      class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="订阅路由配置"
      @click.self="store.closeSubFilter()"
    >
      <div
        class="w-full max-w-lg max-h-[90vh] overflow-y-auto border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] p-5 space-y-4 shadow-2xl"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-start justify-between gap-3 border-b border-[var(--skin-border)] pb-3">
          <div>
            <div class="text-xs font-mono text-[var(--skin-muted)]">{{ store.editingChannel.protocol }}</div>
            <h3 class="text-base font-semibold mt-0.5">{{ store.editingChannel.name }} · 订阅过滤</h3>
          </div>
          <button
            type="button"
            class="p-1 text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
            aria-label="关闭订阅弹窗"
            @click="store.closeSubFilter()"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <div class="space-y-2 text-xs">
          <div class="font-medium text-[var(--skin-muted)]">事件订阅开关（Pub/Sub）</div>
          <label
            v-for="item in SUBSCRIPTION_KEYS"
            :key="item.key"
            class="flex items-center justify-between px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] cursor-pointer"
            style="border-radius: var(--skin-radius-sm);"
          >
            <span>{{ item.label }}</span>
            <input v-model="draft[item.key]" type="checkbox" class="accent-[var(--skin-accent)] w-4 h-4" />
          </label>
        </div>

        <!-- Member Whitelist -->
        <div class="space-y-1.5 text-xs pt-2 border-t border-[var(--skin-border)]">
          <label class="block font-medium text-[var(--skin-muted)]">
            成员白名单（留空表示接收全部监控成员，多个成员用逗号分隔）
          </label>
          <textarea
            v-model="membersInput"
            rows="2"
            placeholder="例如：遠藤さくら, 賀喜遥香"
            class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          ></textarea>
        </div>

        <!-- Official Blog Group Filter -->
        <div class="space-y-1.5 text-xs pt-2 border-t border-[var(--skin-border)]">
          <div class="font-medium text-[var(--skin-muted)]">官方博客团体过滤（留空表示接收全部三坂博客）</div>
          <div class="flex flex-wrap gap-2">
            <button
              v-for="g in BLOG_GROUP_OPTIONS"
              :key="g.id"
              type="button"
              class="px-3 py-1.5 border transition"
              style="border-radius: var(--skin-radius-sm);"
              :class="
                selectedBlogGroups.includes(g.id)
                  ? 'bg-[var(--skin-accent)] text-white border-transparent'
                  : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]'
              "
              @click="toggleBlogGroup(g.id)"
            >
              {{ g.label }}
            </button>
          </div>
        </div>

        <!-- Blog Card Mode -->
        <div class="space-y-1.5 text-xs pt-2 border-t border-[var(--skin-border)]">
          <label class="block font-medium text-[var(--skin-muted)]">博客推送展示模式</label>
          <select
            v-model="blogCardMode"
            class="w-full px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option value="">跟随系统默认</option>
            <option value="card">长图卡片模式</option>
            <option value="text">纯文本图文模式</option>
          </select>
        </div>

        <div class="flex items-center justify-end gap-2 pt-2 border-t border-[var(--skin-border)] text-xs">
          <button
            type="button"
            class="px-3 py-1.5 border border-[var(--skin-border)] text-[var(--skin-muted)]"
            style="border-radius: var(--skin-radius-sm);"
            @click="store.closeSubFilter()"
          >
            取消
          </button>
          <button
            type="button"
            class="px-4 py-1.5 text-white font-medium"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            @click="save"
          >
            应用到草稿
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
