import { defineStore } from "pinia";
import { computed, ref, watch } from "vue";
import { apiRequest } from "@/core/api/client";
import { archiveMonthsUrl } from "@/core/api/archiveMonths";

export type ArchiveSection = "home" | "messages" | "blogs" | "gallery" | "letters";
export type SakaGroupFilter = "all" | "nogizaka" | "sakurazaka" | "hinatazaka";
export type GallerySource = "all" | "message" | "blog";

export interface ArchiveMember {
  name: string;
  display?: string;
  group?: string;
  avatar?: string;
  count?: number;
  msg_photos?: number;
  blog_photos?: number;
  total_photos?: number;
  letters_total?: number;
  latest?: string;
  stats?: { total?: number };
}

export interface ArchiveMonthItem {
  year: number;
  month: number;
  count: number;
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
  download_failed?: boolean;
  tags?: string[];
  custom_tags?: string;
  favorited?: boolean;
}

export interface ArchiveBlogItem {
  id: string | number;
  title: string;
  title_zh?: string;
  author?: string;
  member?: string;
  group?: string;
  group_key?: string;
  published_at?: string;
  date?: string;
  summary?: string;
  excerpt?: string;
  content?: string;
  body_text?: string;
  body_html?: string;
  translated_content?: string;
  translation?: string;
  content_json?: string;
  cover?: string;
  image_count?: number;
  has_translation?: boolean;
  images?: string[];
  resolved_images?: string[];
  images_json?: string;
  image_paths_json?: string;
}

export interface ArchiveGalleryItem {
  id?: string | number;
  blog_id?: string;
  member_dir?: string;
  url: string;
  thumb?: string;
  thumb_url?: string;
  member?: string;
  member_display?: string;
  group?: string;
  source?: string;
  published_at?: string;
  caption?: string;
  width?: number;
  height?: number;
}

export interface ArchiveLetterItem {
  id: string | number;
  member?: string;
  published_at?: string;
  title?: string;
  text?: string;
  images?: string[];
  url?: string;
  thumbnail_url?: string;
  is_favorite?: boolean;
}

export interface ArchiveBlogGroupSummary {
  key: string;
  name?: string;
  icon?: string;
  color?: string;
  total?: number;
  author_count?: number;
  first_date?: string;
  last_date?: string;
  latest_post?: {
    id?: string | number;
    author?: string;
    title?: string;
    date?: string;
    cover?: string;
  } | null;
}

export interface ArchiveHomePayload {
  ok: boolean;
  summary?: {
    total_messages?: number;
    total_blogs?: number;
    total_media?: number;
    member_count?: number;
    first_date?: string;
    last_date?: string;
    last_updated?: string;
    today_stats?: { messages?: number; blogs?: number; total?: number };
    week_stats?: { this_week?: number; messages_week?: number; blogs_week?: number };
  };
  stats?: {
    messages?: number;
    blogs?: number;
    photos?: number;
    members?: number;
  };
  members?: ArchiveMember[];
  blog_groups?: ArchiveBlogGroupSummary[];
  recent_feed?: Array<Record<string, unknown>>;
  recent_pics?: Array<Record<string, unknown>>;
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

function normalizeTags(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map(String).filter(Boolean);
  if (typeof raw === "string") {
    return raw.split(/[,，\s]+/).map((s) => s.trim()).filter(Boolean);
  }
  return [];
}

export function cleanSubscriberPlaceholder(raw?: string): string {
  return (raw ?? "").replace(/%%%/g, "");
}

export function formatLocalTime(raw?: string, assumeJstIfBare = false): string {
  const s = (raw ?? "").trim();
  if (!s) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  const fmt = (d: Date) =>
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;

  // 1. ISO timestamps with explicit timezone (Z or +/-HH:MM) -> browser local time
  if (/(?:Z|[+-]\d{2}:\d{2})$/i.test(s) && s.includes("T")) {
    const d = new Date(s);
    if (!Number.isNaN(d.getTime())) return fmt(d);
  }
  // 2. Official JP blog / bare JST datetime ("YYYY-MM-DD HH:mm[:ss]" or "YYYY/MM/DD HH:mm") -> convert JST (+09:00) to browser local time
  if (assumeJstIfBare) {
    const m = s.match(/^(\d{4})[-/](\d{2})[-/](\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?$/);
    if (m) {
      const isoJst = `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6] || "00"}+09:00`;
      const d = new Date(isoJst);
      if (!Number.isNaN(d.getTime())) return fmt(d);
    }
  }
  return s.replace("T", " ").replace(/(\d{2}:\d{2}):\d{2}$/, "$1");
}

function normalizeMessage(raw: Record<string, unknown>, fallbackMember = "", fallbackGroup = ""): ArchiveMessageItem {
  const rawPub = String(raw.published_at || raw.time || "");
  return {
    id: (raw.id as string | number) ?? "",
    member: String(raw.member_display || raw.member || fallbackMember || "坂道成员"),
    group: String(raw.group || raw.group_key || fallbackGroup || ""),
    published_at: formatLocalTime(rawPub),
    text: cleanSubscriberPlaceholder(String(raw.text || "")),
    translation: cleanSubscriberPlaceholder(String(raw.translation || raw.translated_text || "")),
    translated_text: cleanSubscriberPlaceholder(String(raw.translated_text || raw.translation || "")),
    type: String(raw.type || "text"),
    media_url: typeof raw.media_url === "string" ? raw.media_url : typeof raw.pic_url === "string" ? raw.pic_url : typeof raw.url === "string" ? raw.url : undefined,
    download_failed: Boolean(raw.download_failed),
    tags: normalizeTags(raw.tags),
    custom_tags: typeof raw.custom_tags === "string" ? raw.custom_tags : "",
    favorited: Boolean(raw.is_favorite ?? raw.favorited),
  };
}

function normalizeBlog(raw: Record<string, unknown>): ArchiveBlogItem {
  let images: string[] = [];
  if (Array.isArray(raw.resolved_images) && raw.resolved_images.length) {
    images = raw.resolved_images.map(String).filter(Boolean);
  } else if (Array.isArray(raw.images) && raw.images.length) {
    images = raw.images.map(String).filter(Boolean);
  } else {
    const parseArr = (v: unknown): string[] => {
      if (Array.isArray(v)) return v.map(String).filter(Boolean);
      if (typeof v === "string" && v.trim()) {
        try {
          const parsed = JSON.parse(v);
          return Array.isArray(parsed) ? parsed.map(String).filter(Boolean) : [];
        } catch {
          return [];
        }
      }
      return [];
    };
    const localPaths = parseArr(raw.image_paths_json).map((p) => {
      const normalized = p.replace(/\\/g, "/");
      if (normalized.startsWith("/api/") || normalized.startsWith("http")) return normalized;
      const clean = normalized.replace(/^\/+/, "");
      return `/api/archive/blog_media/${clean.split("/").map(encodeURIComponent).join("/")}`;
    });
    images = localPaths.length ? localPaths : parseArr(raw.images_json);
  }
  const rawTitle = String(raw.title || raw.text || "").trim();
  const rawTitleZh = String(raw.title_zh || "").trim();
  const rawBodyText = String(raw.body_text || raw.content || "");
  const rawBodyHtml = typeof raw.body_html === "string" ? raw.body_html : "";
  const rawContentJson = typeof raw.content_json === "string" ? raw.content_json : "";
  const rawImagesJson = typeof raw.images_json === "string" ? raw.images_json : "";
  const rawImagePathsJson = typeof raw.image_paths_json === "string" ? raw.image_paths_json : "";
  const rawResolvedImages = Array.isArray(raw.resolved_images)
    ? raw.resolved_images.map(String).filter(Boolean)
    : undefined;
  return {
    id: (raw.id as string | number) ?? "",
    title: rawTitle || "（无标题博客）",
    title_zh: rawTitleZh && rawTitleZh !== rawTitle ? rawTitleZh : "",
    author: String(raw.author || raw.member || ""),
    member: String(raw.author || raw.member || ""),
    group: String(raw.group_key || raw.group || ""),
    group_key: String(raw.group_key || raw.group || ""),
    published_at: formatLocalTime(String(raw.date || raw.published_at || ""), true),
    date: formatLocalTime(String(raw.date || raw.published_at || ""), true),
    summary: String(raw.excerpt || raw.summary || ""),
    content: rawBodyText,
    body_text: rawBodyText,
    body_html: rawBodyHtml,
    translated_content: String(raw.translation || raw.translated_content || ""),
    content_json: rawContentJson,
    cover: typeof raw.cover === "string" ? raw.cover : undefined,
    image_count: typeof raw.image_count === "number" ? raw.image_count : images.length,
    has_translation: Boolean(raw.has_translation || raw.translation || raw.translated_content || rawContentJson),
    images,
    resolved_images: rawResolvedImages,
    images_json: rawImagesJson,
    image_paths_json: rawImagePathsJson,
  };
}

function normalizePhoto(raw: Record<string, unknown>): ArchiveGalleryItem {
  const url = String(raw.url || "");
  const rawBlogId = raw.blog_id != null && String(raw.blog_id).trim() ? String(raw.blog_id).trim() : undefined;
  return {
    id: raw.id as string | number | undefined,
    blog_id: rawBlogId,
    member_dir: typeof raw.member === "string" && raw.member.trim() ? raw.member.trim() : undefined,
    url,
    thumb: String(raw.thumb_url || raw.thumb || url),
    member: String(raw.member_name || raw.member_display || raw.member || raw.author || "").replace(/_/g, " "),
    group: String(raw.group_key || raw.group || ""),
    source: typeof raw.source === "string" ? raw.source : rawBlogId ? "blog" : undefined,
    published_at: String(raw.published_at || raw.date || ""),
    caption: typeof raw.text === "string" ? raw.text : typeof raw.caption === "string" ? raw.caption : undefined,
    width: Number(raw.w || raw.width || 0) || undefined,
    height: Number(raw.h || raw.height || 0) || undefined,
  };
}

function normalizeLetter(raw: Record<string, unknown>, fallbackMember = ""): ArchiveLetterItem {
  const mediaUrl = typeof raw.media_url === "string" && raw.media_url
    ? raw.media_url
    : typeof raw.file_url === "string" && raw.file_url
      ? raw.file_url
      : typeof raw.url === "string" && raw.url
        ? raw.url
        : undefined;
  const thumb = typeof raw.thumbnail_url === "string" && raw.thumbnail_url ? raw.thumbnail_url : undefined;
  const images = Array.isArray(raw.images)
    ? raw.images.map(String).filter(Boolean)
    : mediaUrl
      ? [mediaUrl]
      : thumb
        ? [thumb]
        : [];
  const text = String(raw.text || raw.body || "").trim();
  return {
    id: (raw.id as string | number) ?? "",
    member: String(raw.member_name || raw.member || fallbackMember || ""),
    published_at: formatLocalTime(String(raw.created_at || raw.published_at || raw.updated_at || raw.date || "")),
    title: String(raw.title || (text ? text.slice(0, 60) : "") || ""),
    text,
    url: mediaUrl || thumb,
    thumbnail_url: mediaUrl || thumb,
    images,
    is_favorite: Boolean(raw.is_favorite),
  };
}

export const useArchiveStore = defineStore("archive", () => {
  const section = ref<ArchiveSection>("home");
  const groupFilter = ref<SakaGroupFilter>("all");
  const selectedMember = ref<string>("");
  const selectedMonth = ref<string>(""); // YYYY-MM
  const selectedDate = ref<string>("");  // YYYY-MM-DD
  const searchQuery = ref<string>("");
  const starredOnly = ref<boolean>(false);
  const showAutoTags = ref<boolean>(true);
  const messageType = ref<"" | "text" | "picture" | "voice" | "video">("");
  const messageOrder = ref<"desc" | "asc">("desc");
  const selectedMessageIndex = ref<number>(0);

  // Month & Calendar metadata
  const months = ref<ArchiveMonthItem[]>([]);
  const calendarDays = ref<Record<string, number>>({});

  // Blog filters
  const blogAuthor = ref<string>("");
  const blogAuthors = ref<string[]>([]);
  const blogAuthorItems = ref<Array<{ name: string; group: string; total?: number; avatar?: string }>>([]);
  const blogDate = ref<string>("");
  const blogCalYear = ref<number>(new Date().getFullYear());
  const blogCalMonth = ref<number>(new Date().getMonth() + 1);
  const blogCalendarDays = ref<Record<string, number>>({});
  const blogGroupCounts = ref<Record<string, number>>({});
  const blogTotalCount = ref<number>(0);
  const blogTotalPages = ref<number>(1);

  // Gallery filters
  const gallerySource = ref<GallerySource>("all");
  const galleryOrder = ref<"desc" | "asc">("desc");
  const savedGalleryLayout =
    typeof window !== "undefined" && window.localStorage.getItem("sakamichi_v2_gallery_layout") === "masonry"
      ? "masonry"
      : "grid";
  const galleryLayout = ref<"grid" | "masonry">(savedGalleryLayout);
  watch(galleryLayout, (val) => {
    try {
      if (typeof window !== "undefined") {
        window.localStorage.setItem("sakamichi_v2_gallery_layout", val);
      }
    } catch {
      // Ignore storage quota errors.
    }
  });
  const galleryYear = ref<string>("");
  const galleryMember = ref<string>("");
  const galleryMembers = ref<ArchiveMember[]>([]);
  const galleryMembersLoading = ref(false);
  const galleryYears = ref<Array<{ year: number; count: number }>>([]);

  // Data collections
  const home = ref<ArchiveHomePayload | null>(null);
  const members = ref<ArchiveMember[]>([]);
  const messages = ref<ArchiveMessageItem[]>([]);
  const blogs = ref<ArchiveBlogItem[]>([]);
  const gallery = ref<ArchiveGalleryItem[]>([]);
  const letters = ref<ArchiveLetterItem[]>([]);

  const loading = ref(false);
  const loadingMore = ref(false);
  const blogDetailLoading = ref(false);
  const lettersSyncing = ref(false);
  const toastMessage = ref<string>("");
  const offlineNotice = ref<string | null>(null);
  const searchModalOpen = ref(false);
  const serverSearchQuery = ref("");
  const serverSearchMember = ref("");
  const serverSearchScope = ref<"all" | "messages" | "blogs">("all");
  const serverSearchResults = ref<ArchiveMessageItem[]>([]);
  const serverSearchBlogResults = ref<ArchiveBlogItem[]>([]);
  const serverSearching = ref(false);
  const error = ref<string | null>(null);

  const pages = ref<Record<ArchiveSection, number>>({
    home: 1,
    messages: 1,
    blogs: 1,
    gallery: 1,
    letters: 1,
  });
  const hasMore = ref<Record<ArchiveSection, boolean>>({
    home: false,
    messages: true,
    blogs: true,
    gallery: true,
    letters: false,
  });

  const activeBlog = ref<ArchiveBlogItem | null>(null);
  const lightboxItems = ref<ArchiveGalleryItem[]>([]);
  const lightboxIndex = ref<number>(-1);

  let reqVersion = 0;

  function showToast(msg: string): void {
    toastMessage.value = msg;
    setTimeout(() => {
      if (toastMessage.value === msg) toastMessage.value = "";
    }, 2400);
  }

  function normalizeMemberKey(raw?: string): string {
    return (raw || "").replace(/[\s　_]+/g, "").toLowerCase();
  }

  const filteredMessages = computed(() => {
    const q = searchQuery.value.trim().toLowerCase();
    const selNorm = normalizeMemberKey(selectedMember.value);
    return messages.value.filter((m) => {
      // When a specific member is selected (Messages timeline), never let the Blog tab's
      // groupFilter hide that member's messages; when viewing unfiltered/all-member feeds,
      // preserve groupFilter support.
      if (!selNorm && groupFilter.value !== "all" && normalizeGroupKey(m.group) !== groupFilter.value) {
        return false;
      }
      // Normalize spaces/underscores so "冨里 奈央" matches directory key "冨里_奈央".
      if (selNorm && section.value === "messages") {
        const msgNorm = normalizeMemberKey(m.member);
        if (msgNorm && msgNorm !== selNorm && !msgNorm.includes(selNorm) && !selNorm.includes(msgNorm)) {
          return false;
        }
      }
      if (starredOnly.value && !m.favorited) {
        return false;
      }
      if (selectedDate.value && !(m.published_at ?? "").startsWith(selectedDate.value)) {
        return false;
      }
      if (messageType.value) {
        const mt = (m.type || "").toLowerCase();
        const url = (m.media_url || m.file || "").toLowerCase();
        const isAudio = mt === "voice" || mt === "audio" || /\.(m4a|mp3|ogg|wav)(\?|$)/.test(url);
        const isVideo = mt === "video" || /\.(mp4|mov|webm)(\?|$)/.test(url);
        const isPic = mt === "picture" || mt === "image" || (Boolean(url) && !isAudio && !isVideo);
        if (messageType.value === "picture" && !isPic) return false;
        if (messageType.value === "voice" && !isAudio) return false;
        if (messageType.value === "video" && !isVideo) return false;
        if (messageType.value === "text" && (isPic || isAudio || isVideo)) return false;
      }
      if (q) {
        const hay = `${m.member} ${m.text ?? ""} ${m.translated_text ?? m.translation ?? ""} ${m.custom_tags ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  });

  const filteredBlogs = computed(() => {
    const q = searchQuery.value.trim().toLowerCase();
    return blogs.value.filter((b) => {
      if (groupFilter.value !== "all" && normalizeGroupKey(b.group || b.group_key) !== groupFilter.value) {
        return false;
      }
      if (blogAuthor.value && (b.author || b.member || "") !== blogAuthor.value) {
        return false;
      }
      if (blogDate.value && !(b.published_at || b.date || "").startsWith(blogDate.value)) {
        return false;
      }
      if (q) {
        const hay = `${b.title} ${b.author ?? b.member ?? ""} ${b.summary ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  });

  const filteredGallery = computed(() => {
    const q = searchQuery.value.trim().toLowerCase();
    return gallery.value.filter((p) => {
      if (q) {
        const hay = `${p.member ?? ""} ${p.caption ?? ""} ${p.published_at ?? ""}`.toLowerCase();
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

  async function openBlogDetail(blog: ArchiveBlogItem): Promise<void> {
    activeBlog.value = blog;
    if (blog.body_html || blog.content || blog.translated_content) return;
    blogDetailLoading.value = true;
    try {
      const res = await apiRequest<{ ok: boolean; post?: Record<string, unknown> }>(
        `/api/archive/blogs?id=${encodeURIComponent(String(blog.id))}`,
      );
      if (res.post && activeBlog.value?.id === blog.id) {
        activeBlog.value = normalizeBlog(res.post);
      }
    } catch {
      // Keep summary if detail fetch fails.
    } finally {
      blogDetailLoading.value = false;
    }
  }

  async function loadMemberMonthsAndCalendar(): Promise<void> {
    const ver = reqVersion;
    if (!selectedMember.value) {
      months.value = [];
      calendarDays.value = {};
      return;
    }
    try {
      const mRes = await apiRequest<{ ok: boolean; months?: ArchiveMonthItem[] }>(
        archiveMonthsUrl(selectedMember.value, messageType.value),
      );
      if (ver !== reqVersion) return;
      months.value = Array.isArray(mRes.months) ? mRes.months : [];
      const activeYm = selectedMonth.value || (months.value[0] ? `${months.value[0].year}-${String(months.value[0].month).padStart(2, "0")}` : "");
      if (activeYm) {
        selectedMonth.value = activeYm;
        const [y, mo] = activeYm.split("-");
        const cRes = await apiRequest<{ ok: boolean; days?: Record<string, number> }>(
          `/api/archive/calendar?member=${encodeURIComponent(selectedMember.value)}&year=${y}&month=${Number(mo)}`,
        ).catch(() => ({ ok: true, days: {} }));
        if (ver !== reqVersion) return;
        calendarDays.value = cRes.days ?? {};
      }
    } catch {
      if (ver !== reqVersion) return;
      months.value = [];
      calendarDays.value = {};
    }
  }

  async function selectMonth(ym: string): Promise<void> {
    selectedMonth.value = ym;
    selectedDate.value = "";
    await loadSection("messages");
  }

  async function loadBlogCalendar(year = blogCalYear.value, month = blogCalMonth.value, autoJumpLatest = false): Promise<void> {
    blogCalYear.value = year;
    blogCalMonth.value = month;
    const groupsToFetch = groupFilter.value === "all" ? ["nogizaka", "sakurazaka", "hinatazaka"] : [groupFilter.value];
    const authorParam = blogAuthor.value ? `&author=${encodeURIComponent(blogAuthor.value)}` : "";
    const qParam = searchQuery.value.trim() ? `&q=${encodeURIComponent(searchQuery.value.trim())}` : "";
    const results = await Promise.all(
      groupsToFetch.map((g) =>
        apiRequest<{ ok: boolean; days?: Record<string, number> }>(
          `/api/archive/blog_calendar?group=${encodeURIComponent(g)}&year=${year}&month=${month}${authorParam}${qParam}`,
        ).catch(() => ({ ok: false, days: {} as Record<string, number> })),
      ),
    );
    const merged: Record<string, number> = {};
    for (const r of results) {
      for (const [dateStr, cnt] of Object.entries(r.days ?? {})) {
        merged[dateStr] = (merged[dateStr] || 0) + Number(cnt || 0);
      }
    }
    blogCalendarDays.value = merged;

    if (autoJumpLatest) {
      const ymPrefix = `${year}-${String(month).padStart(2, "0")}-`;
      const hasInCurrentMonth = Object.keys(merged).some((d) => d.startsWith(ymPrefix));
      if (!hasInCurrentMonth) {
        const latestDate = Object.keys(merged).sort().pop();
        if (latestDate && /^\d{4}-\d{2}-\d{2}$/.test(latestDate)) {
          blogCalYear.value = Number(latestDate.slice(0, 4));
          blogCalMonth.value = Number(latestDate.slice(5, 7));
        }
      }
    }
  }

  async function loadBlogAuthors(): Promise<void> {
    const groupsToFetch = groupFilter.value === "all" ? ["nogizaka", "sakurazaka", "hinatazaka"] : [groupFilter.value];
    const [authorResults, groupRes] = await Promise.all([
      Promise.all(
        groupsToFetch.map((g) =>
          apiRequest<{ ok: boolean; authors?: Array<string | { author?: string; name?: string }> }>(
            `/api/archive/blog_authors?group=${encodeURIComponent(g)}`,
          ).catch(() => ({ ok: false, authors: [] })),
        ),
      ),
      apiRequest<{ ok: boolean; groups?: Array<{ group?: string; group_key?: string; count?: number }> }>(
        "/api/archive/blog_groups",
      ).catch(() => ({ ok: false, groups: [] })),
    ]);
    const seen = new Set<string>();
    const items: Array<{ name: string; group: string; total?: number; avatar?: string }> = [];
    for (let idx = 0; idx < authorResults.length; idx += 1) {
      const grp = groupsToFetch[idx] || "";
      const r = authorResults[idx];
      for (const a of r.authors ?? []) {
        const name = typeof a === "string" ? a : a.author || a.name || "";
        if (!name || seen.has(`${grp}:${name}`)) continue;
        seen.add(`${grp}:${name}`);
        items.push({
          name,
          group: grp,
          total: typeof a === "object" && a && "total" in a ? Number((a as Record<string, unknown>).total || 0) : undefined,
          avatar: typeof a === "object" && a && "avatar" in a ? String((a as Record<string, unknown>).avatar || "") : undefined,
        });
      }
    }
    blogAuthorItems.value = items;
    blogAuthors.value = Array.from(new Set(items.map((i) => i.name)));

    const gCounts: Record<string, number> = {};
    for (const g of groupRes.groups ?? []) {
      const rec = g as Record<string, unknown>;
      const k = String(rec.key || rec.group_key || rec.group || "");
      if (k) gCounts[k] = Number(rec.total ?? rec.count ?? 0);
    }
    blogGroupCounts.value = gCounts;
    void loadBlogCalendar(blogCalYear.value, blogCalMonth.value, Boolean(blogAuthor.value));
  }

  let galleryMetaVer = 0;

  async function loadGalleryMeta(): Promise<void> {
    const ver = ++galleryMetaVer;
    const needMembers = galleryMembers.value.length === 0;
    if (needMembers) galleryMembersLoading.value = true;
    try {
      const [mRes, yRes] = await Promise.all([
        needMembers
          ? apiRequest<{ ok: boolean; members?: ArchiveMember[] }>("/api/archive/gallery_members").catch(() => null)
          : Promise.resolve(null),
        apiRequest<{ ok: boolean; years?: Array<{ year: number; count: number }> }>(
          `/api/archive/gallery_years?source=${encodeURIComponent(gallerySource.value)}${galleryMember.value ? `&member=${encodeURIComponent(galleryMember.value)}` : ""}`,
        ).catch(() => null),
      ]);
      if (mRes && mRes.ok !== false && Array.isArray(mRes.members) && mRes.members.length) {
        galleryMembers.value = mRes.members;
      }
      if (ver === galleryMetaVer && yRes && yRes.ok !== false && Array.isArray(yRes.years)) {
        galleryYears.value = yRes.years;
      }
    } finally {
      if (needMembers) galleryMembersLoading.value = false;
    }
  }

  async function fetchBlogsForFilter(page: number): Promise<{ items: ArchiveBlogItem[]; hasMore: boolean; total: number; totalPages: number }> {
    const groupsToFetch: string[] =
      groupFilter.value === "all" ? ["nogizaka", "sakurazaka", "hinatazaka"] : [groupFilter.value];
    const authorParam = blogAuthor.value ? `&author=${encodeURIComponent(blogAuthor.value)}` : "";
    const qParam = searchQuery.value.trim() ? `&q=${encodeURIComponent(searchQuery.value.trim())}` : "";
    const perPage = groupsToFetch.length > 1 ? 5 : 15;
    const results = await Promise.all(
      groupsToFetch.map((g) =>
        apiRequest<{ ok: boolean; posts?: Record<string, unknown>[]; total?: number; total_pages?: number }>(
          `/api/archive/blogs?group=${encodeURIComponent(g)}&page=${page}&per_page=${perPage}${authorParam}${qParam}`,
        ).catch(() => ({ ok: false, posts: [], total: 0, total_pages: 1 })),
      ),
    );
    const merged: ArchiveBlogItem[] = [];
    let anyMore = false;
    let totalSum = 0;
    let maxPages = 1;
    for (const r of results) {
      if (Array.isArray(r.posts)) {
        for (const p of r.posts) merged.push(normalizeBlog(p));
      }
      totalSum += Number(r.total ?? 0);
      const tp = Math.max(1, Number(r.total_pages ?? 1));
      if (tp > maxPages) maxPages = tp;
      if (tp > page) anyMore = true;
    }
    merged.sort((a, b) => (b.published_at ?? "").localeCompare(a.published_at ?? ""));
    return { items: merged, hasMore: anyMore, total: totalSum, totalPages: maxPages };
  }

  async function goToBlogPage(targetPage: number): Promise<void> {
    const clamped = Math.max(1, Math.min(blogTotalPages.value || 1, Math.floor(targetPage) || 1));
    const ver = ++reqVersion;
    loading.value = true;
    error.value = null;
    try {
      const { items, hasMore: more, total, totalPages } = await fetchBlogsForFilter(clamped);
      if (ver !== reqVersion) return;
      pages.value.blogs = clamped;
      blogs.value = items;
      blogTotalCount.value = total || items.length;
      blogTotalPages.value = Math.max(clamped, totalPages);
      hasMore.value.blogs = more;
      if (typeof window !== "undefined") {
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    } catch (e) {
      if (ver !== reqVersion) return;
      error.value = e instanceof Error ? e.message : "加载博客分页失败";
    } finally {
      if (ver === reqVersion) loading.value = false;
    }
  }

  async function loadHome(userScope = "anon"): Promise<void> {
    const ver = ++reqVersion;
    loading.value = true;
    error.value = null;
    offlineNotice.value = null;
    const cacheKey = `sakamichi_v2_home_cache_${userScope || "anon"}`;

    try {
      const cachedRaw = typeof window !== "undefined" ? window.localStorage.getItem(cacheKey) : null;
      if (cachedRaw && !home.value) {
        const cached = JSON.parse(cachedRaw) as ArchiveHomePayload;
        if (cached && typeof cached === "object") {
          home.value = cached;
        }
      }
    } catch {
      // Ignore storage quota / parse errors.
    }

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
      try {
        if (typeof window !== "undefined") {
          window.localStorage.setItem(cacheKey, JSON.stringify(homeRes));
        }
      } catch {
        // Ignore quota errors.
      }

      const lettersCountByMember = new Map<string, number>();
      for (const m of membersRes.members ?? []) {
        if (m.name && typeof m.letters_total === "number") {
          lettersCountByMember.set(m.name, m.letters_total);
        }
      }
      const rawMembers = (Array.isArray(homeRes.members) && homeRes.members.length ? homeRes.members : membersRes.members) ?? [];
      members.value = rawMembers.map((m) => ({
        name: m.name,
        display: (m.display || m.name).replace(/_/g, " "),
        group: m.group,
        count: m.stats?.total ?? m.count ?? 0,
        letters_total: m.letters_total ?? lettersCountByMember.get(m.name) ?? 0,
      }));

      const feed = Array.isArray(homeRes.recent_feed) ? homeRes.recent_feed : [];
      const pics = Array.isArray(homeRes.recent_pics) ? homeRes.recent_pics : [];
      const msgPicById = new Map<string, string>();
      for (const p of pics) {
        if (p.type === "msg" && p.id != null && typeof p.url === "string") {
          msgPicById.set(String(p.id), p.url);
        }
      }
      const memberGroupMap = new Map<string, string>();
      for (const m of members.value) {
        if (m.group) memberGroupMap.set(m.name, m.group);
      }

      if (feed.length) {
        const msgFeed = feed
          .filter((item) => item.type === "msg")
          .map((item) => {
            const norm = normalizeMessage(
              item,
              String(item.member_display || item.member || ""),
              memberGroupMap.get(String(item.member || "")) || "",
            );
            if (!norm.media_url && msgPicById.has(String(norm.id))) {
              norm.media_url = msgPicById.get(String(norm.id));
            }
            return norm;
          });
        if (msgFeed.length) messages.value = msgFeed;

        const blogFeed = feed
          .filter((item) => item.type === "blog")
          .map((item) => normalizeBlog(item));
        if (Array.isArray(homeRes.recent_blogs) && homeRes.recent_blogs.length) {
          blogs.value = (homeRes.recent_blogs as unknown as Record<string, unknown>[]).map((item) => normalizeBlog(item));
        } else if (blogFeed.length) {
          blogs.value = blogFeed;
        }
      } else {
        if (Array.isArray(homeRes.recent_messages) && homeRes.recent_messages.length) {
          messages.value = homeRes.recent_messages;
        }
        if (Array.isArray(homeRes.recent_blogs) && homeRes.recent_blogs.length) {
          blogs.value = (homeRes.recent_blogs as unknown as Record<string, unknown>[]).map((item) => normalizeBlog(item));
        }
      }

      if (pics.length) {
        gallery.value = pics.map((p) => normalizePhoto(p));
      } else if (Array.isArray(homeRes.recent_photos) && homeRes.recent_photos.length) {
        gallery.value = homeRes.recent_photos;
      }

      if (!messages.value.length && members.value.length) {
        const firstWithMsgs = members.value.find((m) => (m.count ?? 0) > 0);
        if (firstWithMsgs) {
          const mRes = await apiRequest<{ ok: boolean; member?: string; group?: string; messages?: Record<string, unknown>[] }>(
            `/api/archive/messages?member=${encodeURIComponent(firstWithMsgs.name)}&page=1&per_page=25`,
          ).catch(() => null);
          if (ver === reqVersion && mRes?.messages?.length) {
            messages.value = mRes.messages.map((r) => normalizeMessage(r, mRes.member || firstWithMsgs.name, mRes.group || ""));
          }
        }
      }
      if (ver === reqVersion && !messages.value.length) {
        hasMore.value.messages = false;
      }
    } catch (err) {
      if (ver !== reqVersion) return;
      if (home.value) {
        offlineNotice.value = "网络暂不可用，当前展示本地缓存快照";
      } else {
        error.value = err instanceof Error ? err.message : String(err);
      }
    } finally {
      if (ver === reqVersion) loading.value = false;
    }
  }

  async function runServerSearch(
    q?: string,
    member?: string,
    scope?: "all" | "messages" | "blogs",
  ): Promise<void> {
    const query = (q ?? serverSearchQuery.value).trim();
    const targetMember = member !== undefined ? member : serverSearchMember.value;
    const targetScope = scope ?? serverSearchScope.value;
    serverSearchQuery.value = query;
    serverSearchMember.value = targetMember;
    serverSearchScope.value = targetScope;
    if (!query) {
      serverSearchResults.value = [];
      serverSearchBlogResults.value = [];
      return;
    }
    serverSearching.value = true;
    try {
      const wantMsgs = targetScope === "all" || targetScope === "messages";
      const wantBlogs = targetScope === "all" || targetScope === "blogs";

      const msgTask = wantMsgs
        ? (async () => {
            let targetList: string[];
            if (targetMember) {
              const norm = targetMember.replace(/\s+/g, "");
              const hit = members.value.find(
                (m) =>
                  m.name === targetMember ||
                  m.display === targetMember ||
                  m.name.replace(/\s+/g, "") === norm ||
                  (m.display || "").replace(/\s+/g, "") === norm,
              );
              targetList = hit ? [hit.name] : [];
            } else {
              targetList = members.value.map((m) => m.name);
            }
            const merged: ArchiveMessageItem[] = [];
            const batchSize = 6;
            for (let i = 0; i < targetList.length; i += batchSize) {
              const batch = targetList.slice(i, i + batchSize);
              const responses = await Promise.all(
                batch.map((mName) =>
                  apiRequest<{ ok: boolean; messages?: Record<string, unknown>[]; results?: Record<string, unknown>[] }>(
                    `/api/archive/search?member=${encodeURIComponent(mName)}&q=${encodeURIComponent(query)}&per_page=25`,
                  )
                    .then((res) => {
                      const raw = res.messages ?? res.results ?? [];
                      return raw.map((r) => normalizeMessage(r, mName, ""));
                    })
                    .catch(() => [] as ArchiveMessageItem[]),
                ),
              );
              merged.push(...responses.flat());
            }
            merged.sort((a, b) => (b.published_at || "").localeCompare(a.published_at || ""));
            return merged;
          })()
        : Promise.resolve([] as ArchiveMessageItem[]);

      const blogTask = wantBlogs
        ? (async () => {
            const memberDisplay = targetMember
              ? galleryMembers.value.find((m) => m.name === targetMember || m.display === targetMember)?.display ||
                members.value.find((m) => m.name === targetMember || m.display === targetMember)?.display ||
                targetMember
              : "";
            const authorParam = memberDisplay ? `&author=${encodeURIComponent(memberDisplay)}` : "";
            const groups = ["nogizaka", "sakurazaka", "hinatazaka"];
            const results = await Promise.all(
              groups.map((g) =>
                apiRequest<{ ok: boolean; posts?: Record<string, unknown>[] }>(
                  `/api/archive/blogs?group=${encodeURIComponent(g)}&page=1&per_page=15&q=${encodeURIComponent(query)}${authorParam}`,
                )
                  .then((r) => (Array.isArray(r.posts) ? r.posts.map((p) => normalizeBlog(p)) : []))
                  .catch(() => [] as ArchiveBlogItem[]),
              ),
            );
            const merged = results.flat();
            merged.sort((a, b) => (b.published_at || b.date || "").localeCompare(a.published_at || a.date || ""));
            return merged;
          })()
        : Promise.resolve([] as ArchiveBlogItem[]);

      const [msgHits, blogHits] = await Promise.all([msgTask, blogTask]);
      serverSearchResults.value = msgHits;
      serverSearchBlogResults.value = blogHits;
    } finally {
      serverSearching.value = false;
    }
  }

  function buildGalleryUrl(page: number): string {
    const params = new URLSearchParams({
      page: String(page),
      per_page: "24",
      source: gallerySource.value,
      order: galleryOrder.value,
    });
    if (galleryMember.value) params.set("member", galleryMember.value);
    if (galleryYear.value) params.set("year", galleryYear.value);
    return `/api/archive/gallery?${params.toString()}`;
  }

  async function loadSection(target: ArchiveSection): Promise<void> {
    section.value = target;
    pages.value[target] = 1;
    let ver = ++reqVersion;
    loading.value = true;
    error.value = null;
    try {
      if (target === "home") {
        await loadHome();
      } else if (target === "messages") {
        if (starredOnly.value) {
          await loadMemberMonthsAndCalendar();
          if (ver !== reqVersion) return;
          const sRes = await apiRequest<{ ok: boolean; messages?: Record<string, unknown>[]; items?: Record<string, unknown>[] }>(
            `/api/archive/messages/starred${selectedMember.value ? `?member=${encodeURIComponent(selectedMember.value)}` : ""}`,
          );
          if (ver !== reqVersion) return;
          messages.value = (sRes.messages ?? sRes.items ?? []).map((r) => normalizeMessage(r));
          hasMore.value.messages = false;
        } else {
          if (!members.value.length) {
            await loadHome();
            ver = ++reqVersion;
          }
          // 消息抄为按成员归档的时间线：未指定成员时自动选中消息最多的活跃成员，避免空态
          if (!selectedMember.value && members.value.length) {
            const best = [...members.value].sort((a, b) => (b.count ?? 0) - (a.count ?? 0))[0];
            if (best?.name) {
              selectedMember.value = best.name;
              selectedMonth.value = "";
              selectedDate.value = "";
            }
          }
          if (selectedMember.value) {
            await loadMemberMonthsAndCalendar();
            if (ver !== reqVersion) return;
            let url: string;
            const typeParam = messageType.value ? `&type=${encodeURIComponent(messageType.value)}` : "";
            const orderParam = `&order=${encodeURIComponent(messageOrder.value)}`;
            if (searchQuery.value.trim()) {
              url = `/api/archive/search?member=${encodeURIComponent(selectedMember.value)}&q=${encodeURIComponent(searchQuery.value.trim())}&page=1${typeParam}${orderParam}`;
            } else {
              const ymParams = selectedMonth.value
                ? `&year=${selectedMonth.value.split("-")[0]}&month=${Number(selectedMonth.value.split("-")[1])}`
                : "";
              const perPage = selectedDate.value ? 100 : 30;
              url = `/api/archive/messages?member=${encodeURIComponent(selectedMember.value)}&page=1&per_page=${perPage}${ymParams}${typeParam}${orderParam}`;
            }
            const data = await apiRequest<{ ok: boolean; member?: string; group?: string; total_pages?: number; messages?: Record<string, unknown>[]; items?: Record<string, unknown>[] }>(url);
            if (ver !== reqVersion) return;
            const rawList = data.messages ?? data.items ?? [];
            messages.value = rawList.map((r) => normalizeMessage(r, data.member || selectedMember.value, data.group || ""));
            hasMore.value.messages = (data.total_pages ?? 1) > 1;
          } else {
            messages.value = [];
            hasMore.value.messages = false;
          }
        }
      } else if (target === "blogs") {
        void loadBlogAuthors();
        const { items, hasMore: more, total, totalPages } = await fetchBlogsForFilter(1);
        if (ver !== reqVersion) return;
        blogs.value = items;
        blogTotalCount.value = total || items.length;
        blogTotalPages.value = totalPages;
        hasMore.value.blogs = more;
      } else if (target === "gallery") {
        // Non-blocking metadata load so page 1 photos render immediately!
        void loadGalleryMeta();
        const data = await apiRequest<{ ok: boolean; photos?: Record<string, unknown>[]; items?: Record<string, unknown>[]; has_more?: boolean }>(
          buildGalleryUrl(1),
        );
        if (ver !== reqVersion) return;
        gallery.value = (data.photos ?? data.items ?? []).map((p) => normalizePhoto(p));
        hasMore.value.gallery = Boolean(data.has_more);
      } else if (target === "letters") {
        if (!members.value.length) {
          await loadHome();
          ver = ++reqVersion;
        }
        const curObj = members.value.find((m) => m.name === selectedMember.value);
        if (!selectedMember.value || (curObj && (curObj.letters_total ?? 0) === 0)) {
          const withLetters = members.value.find((m) => (m.letters_total ?? 0) > 0);
          if (withLetters) selectedMember.value = withLetters.name;
        }
        const member = selectedMember.value || members.value[0]?.name || "";
        const url = member
          ? `/api/archive/letters?member=${encodeURIComponent(member)}`
          : "/api/archive/letters";
        const data = await apiRequest<{ ok: boolean; member?: string; letters?: Record<string, unknown>[]; items?: Record<string, unknown>[] }>(url);
        if (ver !== reqVersion) return;
        const rawLetters = data.letters ?? data.items ?? [];
        letters.value = rawLetters.map((r) => normalizeLetter(r, data.member || member));
        hasMore.value.letters = false;
      }
      selectedMessageIndex.value = 0;
    } catch (err) {
      if (ver !== reqVersion) return;
      error.value = err instanceof Error ? err.message : String(err);
    } finally {
      if (ver === reqVersion) loading.value = false;
    }
  }

  async function loadMore(): Promise<void> {
    if (loadingMore.value || !hasMore.value[section.value]) return;
    loadingMore.value = true;
    const target = section.value;
    const nextPage = pages.value[target] + 1;
    try {
      if (target === "messages" && selectedMember.value) {
        const ymParams = selectedMonth.value
          ? `&year=${selectedMonth.value.split("-")[0]}&month=${Number(selectedMonth.value.split("-")[1])}`
          : "";
        const data = await apiRequest<{ ok: boolean; member?: string; group?: string; total_pages?: number; messages?: Record<string, unknown>[] }>(
          `/api/archive/messages?member=${encodeURIComponent(selectedMember.value)}&page=${nextPage}&per_page=30${ymParams}`,
        );
        const rows = (data.messages ?? []).map((r) => normalizeMessage(r, data.member || selectedMember.value, data.group || ""));
        const seen = new Set(messages.value.map((m) => String(m.id)));
        for (const r of rows) {
          if (!seen.has(String(r.id))) messages.value.push(r);
        }
        pages.value.messages = nextPage;
        hasMore.value.messages = (data.total_pages ?? 1) > nextPage;
      } else if (target === "blogs") {
        const { items, hasMore: more } = await fetchBlogsForFilter(nextPage);
        const seen = new Set(blogs.value.map((b) => String(b.id)));
        for (const r of items) {
          if (!seen.has(String(r.id))) blogs.value.push(r);
        }
        pages.value.blogs = nextPage;
        hasMore.value.blogs = more;
      } else if (target === "gallery") {
        const data = await apiRequest<{ ok: boolean; photos?: Record<string, unknown>[]; has_more?: boolean }>(
          buildGalleryUrl(nextPage),
        );
        const rows = (data.photos ?? []).map((p) => normalizePhoto(p));
        const seen = new Set(gallery.value.map((p) => p.url));
        for (const r of rows) {
          if (!seen.has(r.url)) gallery.value.push(r);
        }
        pages.value.gallery = nextPage;
        hasMore.value.gallery = Boolean(data.has_more);
      } else {
        hasMore.value[target] = false;
      }
    } catch {
      hasMore.value[target] = false;
    } finally {
      loadingMore.value = false;
    }
  }

  async function toggleFavorite(msg: ArchiveMessageItem): Promise<void> {
    const prev = Boolean(msg.favorited);
    msg.favorited = !prev;
    try {
      await apiRequest("/api/archive/message/interaction", {
        method: "POST",
        body: { member: msg.member, message_id: msg.id, action: "favorite", value: msg.favorited },
      });
      showToast(msg.favorited ? "已收藏消息" : "已取消收藏");
    } catch {
      msg.favorited = prev;
      showToast("收藏操作失败（需登录账号）");
    }
  }

  function extractYearMonth(msg: ArchiveMessageItem): { year: number; month: number } {
    const ts = String(msg.published_at || msg.time || "");
    const m = ts.match(/(\d{4})[-/](\d{1,2})/);
    if (m) return { year: Number(m[1]), month: Number(m[2]) };
    if (selectedMonth.value && selectedMonth.value.includes("-")) {
      const [y, mo] = selectedMonth.value.split("-");
      const yn = Number(y);
      const mn = Number(mo);
      if (yn > 2000 && mn >= 1 && mn <= 12) return { year: yn, month: mn };
    }
    const now = new Date();
    return { year: now.getFullYear(), month: now.getMonth() + 1 };
  }

  async function saveCustomTags(msg: ArchiveMessageItem, customTags: string): Promise<boolean> {
    const { year, month } = extractYearMonth(msg);
    try {
      await apiRequest(`/api/archive/tags?member=${encodeURIComponent(msg.member)}`, {
        method: "POST",
        body: { id: msg.id, custom_tags: customTags, year, month },
      });
      msg.custom_tags = customTags;
      showToast("标签已保存");
      return true;
    } catch {
      showToast("保存标签失败");
      return false;
    }
  }

  async function retryMediaDownload(msg: ArchiveMessageItem): Promise<boolean> {
    const { year, month } = extractYearMonth(msg);
    try {
      await apiRequest(`/api/archive/retry_download?member=${encodeURIComponent(msg.member)}`, {
        method: "POST",
        body: { id: msg.id, year, month },
      });
      msg.download_failed = false;
      showToast("已触发媒体重试下载");
      return true;
    } catch {
      showToast("重试下载失败");
      return false;
    }
  }

  async function syncLetters(): Promise<void> {
    if (lettersSyncing.value) return;
    const targetMember = selectedMember.value || members.value[0]?.name || "";
    if (!targetMember) {
      showToast("请先选择要同步信件的成员");
      return;
    }
    lettersSyncing.value = true;
    try {
      await apiRequest(`/api/archive/letters_sync?member=${encodeURIComponent(targetMember)}`, {
        method: "POST",
        body: { member: targetMember },
      });
      showToast(`已触发 ${targetMember} 信件同步`);
      await loadSection("letters");
    } catch {
      showToast("信件同步失败（仅管理员可操作）");
    } finally {
      lettersSyncing.value = false;
    }
  }

  async function toggleLetterFavorite(letter: ArchiveLetterItem): Promise<void> {
    const prev = Boolean(letter.is_favorite);
    letter.is_favorite = !prev;
    try {
      await apiRequest("/api/archive/letters/favorite", {
        method: "POST",
        body: {
          id: letter.id,
          member: letter.member || selectedMember.value || "",
          is_favorite: Boolean(letter.is_favorite),
        },
      });
    } catch {
      letter.is_favorite = prev;
    }
  }

  return {
    section,
    groupFilter,
    selectedMember,
    selectedMonth,
    selectedDate,
    searchQuery,
    starredOnly,
    showAutoTags,
    messageType,
    messageOrder,
    selectedMessageIndex,
    months,
    calendarDays,
    blogAuthor,
    blogAuthors,
    blogAuthorItems,
    blogDate,
    blogCalYear,
    blogCalMonth,
    blogCalendarDays,
    blogGroupCounts,
    blogTotalCount,
    blogTotalPages,
    goToBlogPage,
    loadBlogCalendar,
    gallerySource,
    galleryOrder,
    galleryLayout,
    galleryYear,
    galleryMember,
    galleryMembers,
    galleryMembersLoading,
    galleryYears,
    home,
    members,
    messages,
    blogs,
    gallery,
    letters,
    loading,
    loadingMore,
    blogDetailLoading,
    lettersSyncing,
    toastMessage,
    offlineNotice,
    searchModalOpen,
    serverSearchQuery,
    serverSearchMember,
    serverSearchScope,
    serverSearchResults,
    serverSearchBlogResults,
    serverSearching,
    pages,
    hasMore,
    error,
    activeBlog,
    lightboxItems,
    lightboxIndex,
    currentLightboxItem,
    filteredMessages,
    filteredBlogs,
    filteredGallery,
    showToast,
    loadHome,
    loadGalleryMeta,
    runServerSearch,
    loadSection,
    loadMore,
    selectMonth,
    openBlogDetail,
    toggleFavorite,
    saveCustomTags,
    retryMediaDownload,
    syncLetters,
    toggleLetterFavorite,
    openLightbox,
    closeLightbox,
    stepLightbox,
  };
});
