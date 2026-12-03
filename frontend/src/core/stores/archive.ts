import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { apiRequest } from "@/core/api/client";

export type ArchiveSection = "messages" | "blogs" | "gallery" | "letters";
export type SakaGroupFilter = "all" | "nogizaka" | "sakurazaka" | "hinatazaka";

export interface ArchiveMember {
  name: string;
  group?: string;
  count?: number;
  latest?: string;
}

export interface ArchiveMessageItem {
  id: string | number;
  member: string;
  group?: string;
  published_at?: string;
  time?: string;
  text?: string;
  translated_text?: string;
  translation?: string;
  type?: string;
  file?: string;
  media_url?: string;
  tags?: string[];
}

export interface ArchiveBlogItem {
  id: string | number;
  title: string;
  author?: string;
  member?: string;
  group?: string;
  published_at?: string;
  date?: string;
  summary?: string;
  content?: string;
  translated_content?: string;
  cover?: string;
  images?: string[];
}

export interface ArchiveGalleryItem {
  id?: string | number;
  url: string;
  thumb?: string;
  member?: string;
  source?: string;
  published_at?: string;
  caption?: string;
}

export interface ArchiveLetterItem {
  id: string | number;
  member?: string;
  published_at?: string;
  title?: string;
  images?: string[];
  url?: string;
}

export interface ArchiveHomePayload {
  ok: boolean;
  stats?: {
    messages?: number;
    blogs?: number;
    photos?: number;
    members?: number;
  };
  recent_messages?: ArchiveMessageItem[];
  recent_blogs?: ArchiveBlogItem[];
  recent_photos?: ArchiveGalleryItem[];
}

export function normalizeGroupKey(raw?: string): SakaGroupFilter | "other" {
  const s = (raw ?? "").toLowerCase();
  if (s.includes("nogi") || s.includes("乃木")) return "nogizaka";
  if (s.includes("sakura") || s.includes("櫻") || s.includes("樱")) return "sakurazaka";
  if (s.includes("hinata") || s.includes("日向")) return "hinatazaka";
  return "other";
}

export function groupLabel(raw?: string): string {
  const k = normalizeGroupKey(raw);
  if (k === "nogizaka") return "乃木坂46";
  if (k === "sakurazaka") return "櫻坂46";
  if (k === "hinatazaka") return "日向坂46";
  return raw || "坂道";
}

export function groupDotColor(raw?: string): string {
  const k = normalizeGroupKey(raw);
  if (k === "nogizaka") return "#8b5cf6";
  if (k === "sakurazaka") return "#e879a9";
  if (k === "hinatazaka") return "#38bdf8";
  return "#9ca3af";
}

export const useArchiveStore = defineStore("archive", () => {
  const section = ref<ArchiveSection>("messages");
  const groupFilter = ref<SakaGroupFilter>("all");
  const selectedMember = ref<string>("");
  const selectedDate = ref<string>("");
  const searchQuery = ref<string>("");
  const selectedMessageIndex = ref<number>(0);

  const home = ref<ArchiveHomePayload | null>(null);
  const members = ref<ArchiveMember[]>([]);
  const messages = ref<ArchiveMessageItem[]>([]);
  const blogs = ref<ArchiveBlogItem[]>([]);
  const gallery = ref<ArchiveGalleryItem[]>([]);
  const letters = ref<ArchiveLetterItem[]>([]);

  const loading = ref(false);
  const error = ref<string | null>(null);

  // Shared modal states
  const activeBlog = ref<ArchiveBlogItem | null>(null);
  const lightboxItems = ref<ArchiveGalleryItem[]>([]);
  const lightboxIndex = ref<number>(-1);

  let reqVersion = 0;

  const filteredMessages = computed(() => {
    const q = searchQuery.value.trim().toLowerCase();
    return messages.value.filter((m) => {
      if (groupFilter.value !== "all" && normalizeGroupKey(m.group) !== groupFilter.value) {
        return false;
      }
      if (selectedMember.value && m.member !== selectedMember.value) {
        return false;
      }
      if (selectedDate.value && !(m.published_at ?? "").startsWith(selectedDate.value)) {
        return false;
      }
      if (q) {
        const hay = `${m.member} ${m.text ?? ""} ${m.translated_text ?? m.translation ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  });

  const filteredBlogs = computed(() => {
    const q = searchQuery.value.trim().toLowerCase();
    return blogs.value.filter((b) => {
      if (groupFilter.value !== "all" && normalizeGroupKey(b.group) !== groupFilter.value) {
        return false;
      }
      if (q) {
        const hay = `${b.title} ${b.author ?? b.member ?? ""} ${b.summary ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  });

  const currentLightboxItem = computed(() =>
    lightboxIndex.value >= 0 ? lightboxItems.value[lightboxIndex.value] ?? null : null,
  );

  function openLightbox(items: ArchiveGalleryItem[], index: number): void {
    lightboxItems.value = items;
    lightboxIndex.value = Math.max(0, Math.min(index, items.length - 1));
  }

  function closeLightbox(): void {
    lightboxIndex.value = -1;
  }

  function stepLightbox(delta: number): void {
    if (!lightboxItems.value.length) return;
    const len = lightboxItems.value.length;
    lightboxIndex.value = (lightboxIndex.value + delta + len) % len;
  }

  async function loadHome(): Promise<void> {
    const ver = ++reqVersion;
    loading.value = true;
    error.value = null;
    try {
      const [homeRes, membersRes] = await Promise.all([
        apiRequest<ArchiveHomePayload>("/api/archive/home"),
        apiRequest<{ ok: boolean; members?: ArchiveMember[] }>("/api/archive/members").catch(() => ({
          ok: true,
          members: [],
        })),
      ]);
      if (ver !== reqVersion) return;
      home.value = homeRes;
      members.value = Array.isArray(membersRes.members) ? membersRes.members : [];
      if (Array.isArray(homeRes.recent_messages) && homeRes.recent_messages.length) {
        messages.value = homeRes.recent_messages;
      }
      if (Array.isArray(homeRes.recent_blogs) && homeRes.recent_blogs.length) {
        blogs.value = homeRes.recent_blogs;
      }
      if (Array.isArray(homeRes.recent_photos) && homeRes.recent_photos.length) {
        gallery.value = homeRes.recent_photos;
      }
    } catch (err) {
      if (ver !== reqVersion) return;
      error.value = err instanceof Error ? err.message : String(err);
    } finally {
      if (ver === reqVersion) loading.value = false;
    }
  }

  async function loadSection(target: ArchiveSection): Promise<void> {
    section.value = target;
    const ver = ++reqVersion;
    loading.value = true;
    error.value = null;
    try {
      if (target === "messages") {
        if (selectedMember.value) {
          const url = searchQuery.value.trim()
            ? `/api/archive/search?member=${encodeURIComponent(selectedMember.value)}&q=${encodeURIComponent(searchQuery.value.trim())}&page=1`
            : `/api/archive/messages?member=${encodeURIComponent(selectedMember.value)}&page=1&per_page=30`;
          const data = await apiRequest<{ ok: boolean; messages?: ArchiveMessageItem[]; items?: ArchiveMessageItem[] }>(url);
          if (ver !== reqVersion) return;
          messages.value = data.messages ?? data.items ?? [];
        } else {
          await loadHome();
        }
      } else if (target === "blogs") {
        const grp = groupFilter.value === "all" ? "all" : groupFilter.value;
        const data = await apiRequest<{ ok: boolean; posts?: ArchiveBlogItem[]; blogs?: ArchiveBlogItem[] }>(
          `/api/archive/blogs?group=${encodeURIComponent(grp)}&page=1&per_page=24`,
        );
        if (ver !== reqVersion) return;
        blogs.value = data.posts ?? data.blogs ?? [];
      } else if (target === "gallery") {
        const data = await apiRequest<{ ok: boolean; photos?: ArchiveGalleryItem[]; items?: ArchiveGalleryItem[] }>(
          "/api/archive/gallery?page=1&per_page=36&source=all&order=desc",
        );
        if (ver !== reqVersion) return;
        gallery.value = data.photos ?? data.items ?? [];
      } else if (target === "letters") {
        const member = selectedMember.value || members.value[0]?.name || "";
        const url = member
          ? `/api/archive/letters?member=${encodeURIComponent(member)}`
          : "/api/archive/letters";
        const data = await apiRequest<{ ok: boolean; letters?: ArchiveLetterItem[]; items?: ArchiveLetterItem[] }>(url);
        if (ver !== reqVersion) return;
        letters.value = data.letters ?? data.items ?? [];
      }
      selectedMessageIndex.value = 0;
    } catch (err) {
      if (ver !== reqVersion) return;
      error.value = err instanceof Error ? err.message : String(err);
    } finally {
      if (ver === reqVersion) loading.value = false;
    }
  }

  return {
    section,
    groupFilter,
    selectedMember,
    selectedDate,
    searchQuery,
    selectedMessageIndex,
    home,
    members,
    messages,
    blogs,
    gallery,
    letters,
    loading,
    error,
    activeBlog,
    lightboxItems,
    lightboxIndex,
    currentLightboxItem,
    filteredMessages,
    filteredBlogs,
    loadHome,
    loadSection,
    openLightbox,
    closeLightbox,
    stepLightbox,
  };
});
