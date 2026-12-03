<script setup lang="ts">
import { computed, onMounted, onUnmounted } from "vue";
import MemberPickerBar from "@/components/shared/MemberPickerBar.vue";
import ArchiveMonthCalendar from "@/components/shared/ArchiveMonthCalendar.vue";
import ArchiveHomePortal from "@/components/shared/ArchiveHomePortal.vue";
import MessageMediaBlock from "@/components/shared/MessageMediaBlock.vue";
import MessageActionsBar from "@/components/shared/MessageActionsBar.vue";
import BlogFilterBar from "@/components/shared/BlogFilterBar.vue";
import GalleryFilterBar from "@/components/shared/GalleryFilterBar.vue";
import {
  groupDotColor,
  groupLabel,
  useArchiveStore,
  type ArchiveSection,
  type SakaGroupFilter,
} from "@/core/stores/archive";

const store = useArchiveStore();

const tabs: Array<{ id: ArchiveSection; label: string }> = [
  { id: "home", label: "Home" },
  { id: "messages", label: "Inbox" },
  { id: "blogs", label: "Blogs" },
  { id: "gallery", label: "Gallery" },
  { id: "letters", label: "Letters" },
];

const groups: Array<{ id: SakaGroupFilter; label: string }> = [
  { id: "all", label: "ALL" },
  { id: "nogizaka", label: "NOGI" },
  { id: "sakurazaka", label: "SAKURA" },
  { id: "hinatazaka", label: "HINATA" },
];

const selectedMessage = computed(
  () => store.filteredMessages[store.selectedMessageIndex] ?? store.filteredMessages[0] ?? null,
);

function onKeydown(e: KeyboardEvent) {
  if (store.section !== "messages") return;
  if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
  const max = store.filteredMessages.length - 1;
  if (max < 0) return;
  if (e.key === "j" || e.key === "ArrowDown") {
    store.selectedMessageIndex = Math.min(max, store.selectedMessageIndex + 1);
  } else if (e.key === "k" || e.key === "ArrowUp") {
    store.selectedMessageIndex = Math.max(0, store.selectedMessageIndex - 1);
  }
}

onMounted(() => window.addEventListener("keydown", onKeydown));
onUnmounted(() => window.removeEventListener("keydown", onKeydown));
</script>

<template>
  <div class="space-y-3 text-xs">
    <!-- Linear Compact Command Filter Bar -->
    <div class="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[var(--skin-border)]">
      <div class="flex flex-wrap items-center gap-1">
        <button
          v-for="t in tabs"
          :key="t.id"
          type="button"
          class="px-2.5 py-1 rounded font-mono transition"
          :class="store.section === t.id ? 'bg-[var(--skin-surface-2)] border border-[var(--skin-border)] font-semibold' : 'text-[var(--skin-muted)] hover:text-[var(--skin-text)]'"
          @click="store.loadSection(t.id)"
        >
          {{ t.label }}
        </button>
        <span class="mx-1 text-[var(--skin-border)]">|</span>
        <button
          v-for="g in groups"
          :key="g.id"
          type="button"
          class="px-2 py-0.5 rounded font-mono text-[11px] transition"
          :class="store.groupFilter === g.id ? 'bg-[var(--skin-accent)] text-white' : 'text-[var(--skin-muted)] hover:bg-[var(--skin-surface-2)]'"
          @click="store.groupFilter = g.id"
        >
          {{ g.label }}
        </button>
      </div>
      <div class="flex flex-wrap items-center gap-2 w-full sm:w-auto">
        <MemberPickerBar v-if="store.section === 'messages' || store.section === 'letters'" />
        <input
          v-model="store.searchQuery"
          type="search"
          placeholder="Filter messages / blogs..."
          class="px-2.5 py-1 rounded border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-xs w-full sm:w-44 focus:outline-none"
          @keyup.enter="store.loadSection(store.section)"
        />
        <span class="hidden sm:inline font-mono text-[10px] px-1.5 py-0.5 rounded border border-[var(--skin-border)] text-[var(--skin-muted)]">
          J / K
        </span>
      </div>
    </div>

    <ArchiveMonthCalendar v-if="store.section === 'messages'" />
    <BlogFilterBar v-else-if="store.section === 'blogs'" />
    <GalleryFilterBar v-else-if="store.section === 'gallery'" />

    <div v-if="store.loading" class="py-10 text-center font-mono text-[var(--skin-muted)]">LOADING...</div>
    <div v-else-if="store.error" class="p-3 rounded border border-red-500/40 text-red-400 font-mono">
      ERR: {{ store.error }}
    </div>

    <ArchiveHomePortal v-else-if="store.section === 'home'" />

    <!-- MESSAGES: Master-Detail Dense List + Inspector -->
    <div v-else-if="store.section === 'messages'" class="grid grid-cols-1 lg:grid-cols-12 border border-[var(--skin-border)] rounded overflow-hidden">
      <div class="lg:col-span-6 lg:border-r border-[var(--skin-border)] divide-y divide-[var(--skin-border)] max-h-[68vh] overflow-y-auto">
        <div class="px-3 py-1.5 bg-[var(--skin-surface-2)] font-mono text-[10px] text-[var(--skin-muted)] flex justify-between">
          <span>{{ store.filteredMessages.length }} ITEMS</span>
          <span>CLICK OR J/K TO INSPECT</span>
        </div>
        <button
          v-for="(m, idx) in store.filteredMessages"
          :key="m.id"
          type="button"
          class="w-full text-left px-3 py-2.5 flex items-start gap-2.5 transition"
          :class="idx === store.selectedMessageIndex ? 'bg-[var(--skin-surface-2)] border-l-2 border-[var(--skin-accent)]' : 'hover:bg-[var(--skin-surface-2)]/60'"
          @click="store.selectedMessageIndex = idx"
        >
          <span class="w-2 h-2 rounded-full mt-1.5 shrink-0" :style="{ background: groupDotColor(m.group) }"></span>
          <div class="min-w-0 flex-1">
            <div class="flex items-center justify-between gap-2">
              <span class="font-semibold truncate">
                {{ m.member }}
                <span class="font-normal text-[var(--skin-muted)]">{{ groupLabel(m.group) }}</span>
              </span>
              <span class="font-mono text-[10px] text-[var(--skin-muted)] shrink-0">{{ m.published_at || m.time || "" }}</span>
            </div>
            <div class="text-[var(--skin-muted)] truncate mt-0.5">
              {{ m.translated_text || m.translation || m.text || "(媒体消息)" }}
            </div>
          </div>
        </button>
        <div v-if="!store.filteredMessages.length" class="p-6 text-center text-[var(--skin-muted)] font-mono">NO MATCHING MESSAGES</div>
      </div>

      <!-- Right Inspector Pane -->
      <div class="lg:col-span-6 p-4 bg-[var(--skin-surface)] space-y-3">
        <template v-if="selectedMessage">
          <div class="flex items-center justify-between border-b border-[var(--skin-border)] pb-2">
            <span class="font-semibold">{{ selectedMessage.member }} · Inspector</span>
            <span class="font-mono text-[11px] text-[var(--skin-muted)]">ID-{{ selectedMessage.id }}</span>
          </div>
          <MessageMediaBlock :msg="selectedMessage" />
          <div v-if="selectedMessage.text" class="space-y-1">
            <div class="font-mono text-[10px] uppercase text-[var(--skin-muted)]">ORIGINAL (JA)</div>
            <p class="p-2.5 rounded border border-[var(--skin-border)] bg-[var(--skin-surface-2)] leading-relaxed whitespace-pre-line">
              {{ selectedMessage.text }}
            </p>
          </div>
          <div v-if="selectedMessage.translated_text || selectedMessage.translation" class="space-y-1">
            <div class="font-mono text-[10px] uppercase text-[var(--skin-muted)]">TRANSLATION (ZH)</div>
            <p class="p-2.5 rounded border border-[var(--skin-accent)]/30 bg-[var(--skin-surface-2)] leading-relaxed whitespace-pre-line">
              {{ selectedMessage.translated_text || selectedMessage.translation }}
            </p>
          </div>
          <MessageActionsBar :msg="selectedMessage" />
        </template>
        <div v-else class="py-12 text-center font-mono text-[var(--skin-muted)]">SELECT AN ITEM TO INSPECT</div>
      </div>
    </div>

    <!-- BLOGS -->
    <div v-else-if="store.section === 'blogs'" class="border border-[var(--skin-border)] rounded overflow-x-auto">
      <table class="w-full text-left border-collapse">
        <thead>
          <tr class="border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono text-[10px] text-[var(--skin-muted)]">
            <th class="py-2 px-3">DATE</th>
            <th class="py-2 px-3">GROUP</th>
            <th class="py-2 px-3">AUTHOR</th>
            <th class="py-2 px-3">TITLE</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-[var(--skin-border)]">
          <tr
            v-for="b in store.filteredBlogs"
            :key="b.id"
            class="hover:bg-[var(--skin-surface-2)] cursor-pointer"
            @click="store.openBlogDetail(b)"
          >
            <td class="py-2 px-3 font-mono text-[var(--skin-muted)] whitespace-nowrap">{{ b.published_at || b.date || "" }}</td>
            <td class="py-2 px-3 font-mono">{{ groupLabel(b.group) }}</td>
            <td class="py-2 px-3 font-medium whitespace-nowrap">{{ b.author || b.member || "" }}</td>
            <td class="py-2 px-3">{{ b.title }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- GALLERY -->
    <div
      v-else-if="store.section === 'gallery'"
      :class="store.galleryLayout === 'masonry' ? 'columns-3 sm:columns-5 lg:columns-6 gap-2 space-y-2' : 'grid grid-cols-3 sm:grid-cols-5 lg:grid-cols-6 gap-2'"
    >
      <button
        v-for="(p, idx) in store.filteredGallery"
        :key="p.url + idx"
        type="button"
        class="group relative overflow-hidden rounded border border-[var(--skin-border)] w-full break-inside-avoid"
        :class="store.galleryLayout === 'grid' ? 'aspect-square' : ''"
        @click="store.openLightbox(store.filteredGallery, idx)"
      >
        <img :src="p.thumb || p.url" :alt="p.member || 'photo'" loading="lazy" class="w-full h-full object-cover" />
        <span v-if="p.member" class="absolute bottom-1 left-1 px-1.5 py-0.5 rounded bg-black/70 text-[9px] text-white font-mono">
          {{ p.member }}
        </span>
      </button>
    </div>

    <!-- LETTERS -->
    <div v-else class="space-y-2">
      <div class="flex justify-end">
        <button type="button" class="px-2.5 py-1 rounded border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" :disabled="store.lettersSyncing" @click="store.syncLetters()">
          {{ store.lettersSyncing ? "SYNCING..." : "SYNC LETTERS" }}
        </button>
      </div>
      <div class="border border-[var(--skin-border)] rounded divide-y divide-[var(--skin-border)]">
        <div v-for="l in store.letters" :key="l.id" class="px-3 py-2.5 space-y-1.5">
          <div class="flex items-center justify-between gap-2">
            <span class="font-medium">{{ l.member || store.selectedMember || "Letter" }}</span>
            <div class="flex items-center gap-3 font-mono text-[var(--skin-muted)]">
              <button type="button" @click="store.toggleLetterFavorite(l)">{{ l.is_favorite ? "★" : "☆" }}</button>
              <span>{{ l.published_at || "" }}</span>
            </div>
          </div>
          <p v-if="l.text" class="text-[11px] text-[var(--skin-muted)] whitespace-pre-line">{{ l.text }}</p>
        </div>
      </div>
    </div>
  </div>
</template>
