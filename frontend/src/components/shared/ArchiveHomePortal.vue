<script setup lang="ts">
import { computed } from "vue";
import { MessageSquare, BookOpen, Image as ImageIcon, Users } from "lucide-vue-next";
import { formatLocalTime, groupDotColor, groupLabel, useArchiveStore } from "@/core/stores/archive";

const store = useArchiveStore();

const summary = computed(() => {
  const s = store.home?.summary;
  const fallback = store.home?.stats;
  return {
    messages: s?.total_messages ?? fallback?.messages ?? store.messages.length,
    blogs: s?.total_blogs ?? fallback?.blogs ?? store.blogs.length,
    media: s?.total_media ?? fallback?.photos ?? store.gallery.length,
    members: s?.member_count ?? fallback?.members ?? store.members.length,
    todayMsgs: s?.today_stats?.messages ?? 0,
    todayBlogs: s?.today_stats?.blogs ?? 0,
    weekTotal: s?.week_stats?.this_week ?? 0,
    dateSpan: s?.first_date && s?.last_date ? `${s.first_date}–${s.last_date}` : "",
    lastUpdated: formatLocalTime(s?.last_updated || "", true),
  };
});

function photoCaption(caption?: string, member?: string): string {
  const c = (caption || "").trim();
  if (!c) return "";
  const m = (member || "").trim();
  if (m && c === m) return "";
  return c;
}

const GROUP_CHANNELS: Array<{ id: "nogizaka" | "sakurazaka" | "hinatazaka"; name: string; desc: string }> = [
  { id: "nogizaka", name: "乃木坂46 频道", desc: "官方博客与成员消息归档直达" },
  { id: "sakurazaka", name: "櫻坂46 频道", desc: "官方博客与成员消息归档直达" },
  { id: "hinatazaka", name: "日向坂46 频道", desc: "官方博客与成员消息归档直达" },
];

async function openGroupChannel(groupId: "nogizaka" | "sakurazaka" | "hinatazaka") {
  store.groupFilter = groupId;
  store.blogAuthor = "";
  store.blogDate = "";
  await store.loadSection("blogs");
}

async function jumpToMember(name: string) {
  store.selectedMember = name;
  await store.loadSection("messages");
}

async function jumpToHomeMessage(msg: { member?: string }) {
  const raw = (msg.member || "").trim();
  if (raw) {
    const norm = raw.replace(/\s+/g, "");
    const hit = store.members.find(
      (m) => m.name === raw || m.display === raw || m.name.replace(/\s+/g, "") === norm || (m.display || "").replace(/\s+/g, "") === norm,
    );
    if (hit) store.selectedMember = hit.name;
  }
  await store.loadSection("messages");
}
</script>

<template>
  <div class="space-y-6">
    <!-- 4 Portal Metric Cards -->
    <div class="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
      <button
        type="button"
        class="text-left p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] transition"
        style="border-radius: var(--skin-radius);"
        @click="store.loadSection('messages')"
      >
        <div class="flex items-center justify-between text-xs text-[var(--skin-muted)]">
          <span>Message 消息</span>
          <MessageSquare class="w-4 h-4" />
        </div>
        <div class="text-2xl font-bold font-mono mt-2">{{ summary.messages.toLocaleString() }}</div>
        <div class="text-[11px] text-[var(--skin-muted)] mt-1">
          今日 +{{ summary.todayMsgs }} · 本周 {{ summary.weekTotal }} ↗
        </div>
      </button>

      <button
        type="button"
        class="text-left p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] transition"
        style="border-radius: var(--skin-radius);"
        @click="store.loadSection('blogs')"
      >
        <div class="flex items-center justify-between text-xs text-[var(--skin-muted)]">
          <span>官方博客</span>
          <BookOpen class="w-4 h-4" />
        </div>
        <div class="text-2xl font-bold font-mono mt-2">{{ summary.blogs.toLocaleString() }}</div>
        <div class="text-[11px] text-[var(--skin-muted)] mt-1">三坂全量收录 ↗</div>
      </button>

      <button
        type="button"
        class="text-left p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] transition"
        style="border-radius: var(--skin-radius);"
        @click="store.loadSection('gallery')"
      >
        <div class="flex items-center justify-between text-xs text-[var(--skin-muted)]">
          <span>全站媒体写真</span>
          <ImageIcon class="w-4 h-4" />
        </div>
        <div class="text-2xl font-bold font-mono mt-2">{{ summary.media.toLocaleString() }}</div>
        <div class="text-[11px] text-[var(--skin-muted)] mt-1">进入纯享画廊 ↗</div>
      </button>

      <div
        class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] min-w-0 overflow-hidden"
        style="border-radius: var(--skin-radius);"
      >
        <div class="flex items-center justify-between gap-1 text-xs text-[var(--skin-muted)]">
          <span class="truncate">{{ summary.dateSpan ? "全站归档年谱" : "归档成员" }}</span>
          <Users class="w-4 h-4 shrink-0" />
        </div>
        <div class="text-[13px] sm:text-lg font-bold font-mono mt-2.5 tracking-tight truncate" :title="summary.dateSpan || ''">
          {{ summary.dateSpan || summary.members }}
        </div>
        <div class="text-[11px] text-[var(--skin-muted)] mt-1 truncate" :title="summary.lastUpdated ? `含早期官方博客；最近更新 ${summary.lastUpdated}` : ''">
          {{ summary.lastUpdated ? `最近更新 ${summary.lastUpdated}` : `${summary.members} 位归档成员` }}
        </div>
      </div>
    </div>

    <!-- Three-Group Official Channels -->
    <section class="space-y-2.5">
      <div class="flex items-center justify-between text-xs">
        <h3 class="font-semibold">三坂归档板块专区</h3>
        <span class="text-[11px] text-[var(--skin-muted)]">三坂专属官方频道快捷直达</span>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <button
          v-for="ch in GROUP_CHANNELS"
          :key="ch.id"
          type="button"
          class="text-left p-3.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] transition flex items-center justify-between gap-3"
          style="border-radius: var(--skin-radius-sm);"
          @click="openGroupChannel(ch.id)"
        >
          <div class="min-w-0">
            <div class="flex items-center gap-2 text-sm font-semibold">
              <span class="w-2.5 h-2.5 rounded-full shrink-0" :style="{ background: groupDotColor(ch.id) }"></span>
              <span class="truncate">{{ ch.name }}</span>
            </div>
            <div class="text-[11px] text-[var(--skin-muted)] mt-0.5 truncate">{{ ch.desc }}</div>
          </div>
          <span class="text-xs text-[var(--skin-muted)] shrink-0">进入 →</span>
        </button>
      </div>
    </section>

    <!-- Member Quick Entry Grid -->
    <section v-if="store.members.length" class="space-y-2.5">
      <div class="flex items-center justify-between text-xs">
        <h3 class="font-semibold">成员归档直达（{{ store.members.length }}）</h3>
        <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" @click="store.selectedMember = ''; store.loadSection('messages')">
          全部消息 →
        </button>
      </div>
      <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2.5">
        <button
          v-for="m in store.members"
          :key="m.name"
          type="button"
          class="text-left px-3 py-2.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)] transition flex items-center justify-between gap-2 text-xs"
          style="border-radius: var(--skin-radius-sm);"
          @click="jumpToMember(m.name)"
        >
          <span class="flex items-center gap-1.5 min-w-0">
            <span class="w-2 h-2 rounded-full shrink-0" :style="{ background: groupDotColor(m.group) }"></span>
            <span class="font-medium truncate">{{ m.display || m.name }}</span>
          </span>
          <span v-if="m.count" class="font-mono text-[10px] text-[var(--skin-muted)] shrink-0">{{ m.count }}</span>
        </button>
      </div>
    </section>

    <!-- Latest Photos Strip -->
    <section v-if="store.gallery.length" class="space-y-2.5">
      <div class="flex items-center justify-between text-xs">
        <h3 class="font-semibold">最新收录写真</h3>
        <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" @click="store.loadSection('gallery')">
          查看全部画廊 →
        </button>
      </div>
      <div class="grid grid-cols-3 sm:grid-cols-4 lg:grid-cols-6 gap-2.5">
        <button
          v-for="(p, idx) in store.gallery.slice(0, 6)"
          :key="p.url + idx"
          type="button"
          class="group relative overflow-hidden border border-[var(--skin-border)] bg-[var(--skin-surface)] aspect-[3/4] cursor-zoom-in text-left"
          style="border-radius: var(--skin-radius-sm);"
          @click="store.openLightbox(store.gallery, idx)"
        >
          <img :src="p.thumb || p.url" alt="" loading="lazy" decoding="async" class="w-full h-full object-cover transition duration-300 group-hover:scale-105" />
          <span
            v-if="p.member"
            class="absolute top-1.5 left-1.5 max-w-[calc(100%-12px)] truncate px-1.5 py-0.5 text-[10px] bg-black/65 text-white backdrop-blur-sm"
            style="border-radius: var(--skin-radius-sm);"
          >
            {{ p.member }}
          </span>
          <span
            v-if="photoCaption(p.caption, p.member)"
            class="absolute inset-x-0 bottom-0 px-2 py-1.5 text-[10px] text-white bg-gradient-to-t from-black/80 via-black/40 to-transparent truncate"
          >
            {{ photoCaption(p.caption, p.member) }}
          </span>
        </button>
      </div>
    </section>

    <!-- Latest Activity Feed (Messages + Blogs) -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <section class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3" style="border-radius: var(--skin-radius);">
        <div class="flex items-center justify-between text-xs">
          <h3 class="font-semibold">最新消息动态</h3>
          <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" @click="store.loadSection('messages')">
            更多 →
          </button>
        </div>
        <div class="divide-y divide-[var(--skin-border)]">
          <button
            v-for="m in store.messages.slice(0, 5)"
            :key="m.id"
            type="button"
            class="w-full text-left py-2.5 space-y-1 text-xs hover:opacity-80 transition cursor-pointer"
            @click="jumpToHomeMessage(m)"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="font-semibold">{{ m.member }} <span class="font-normal text-[var(--skin-muted)]">{{ groupLabel(m.group) }}</span></span>
              <span class="font-mono text-[10px] text-[var(--skin-muted)]">{{ m.published_at || "" }}</span>
            </div>
            <p class="text-[var(--skin-muted)] line-clamp-2">{{ m.translated_text || m.translation || m.text || "(媒体消息)" }}</p>
          </button>
          <div v-if="!store.messages.length" class="py-6 text-center text-xs text-[var(--skin-muted)]">暂无最近消息</div>
        </div>
      </section>

      <section class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3" style="border-radius: var(--skin-radius);">
        <div class="flex items-center justify-between text-xs">
          <h3 class="font-semibold">最新公式博客</h3>
          <button type="button" class="text-[var(--skin-muted)] hover:text-[var(--skin-text)]" @click="store.loadSection('blogs')">
            更多 →
          </button>
        </div>
        <div class="divide-y divide-[var(--skin-border)]">
          <button
            v-for="b in store.blogs.slice(0, 5)"
            :key="b.id"
            type="button"
            class="w-full text-left py-2.5 flex items-baseline justify-between gap-3 text-xs hover:opacity-80"
            @click="store.openBlogDetail(b)"
          >
            <div class="min-w-0">
              <div class="font-semibold truncate">{{ b.title }}</div>
              <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">{{ groupLabel(b.group || b.group_key) }} · {{ b.author || b.member }}</div>
            </div>
            <span class="font-mono text-[10px] text-[var(--skin-muted)] shrink-0">{{ b.published_at || b.date || "" }}</span>
          </button>
          <div v-if="!store.blogs.length" class="py-6 text-center text-xs text-[var(--skin-muted)]">暂无最近博客</div>
        </div>
      </section>
    </div>
  </div>
</template>
