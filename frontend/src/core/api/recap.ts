import { apiRequest } from "@/core/api/client";

export type RecapPeriod = "year" | "month" | "week";
export type RecapWordSource = "msg" | "blog" | "all";

export interface RecapCounts {
  messages: number;
  text: number;
  picture: number;
  video: number;
  voice: number;
  blogs: number;
  blog_images: number;
}

export interface RecapMember extends RecapCounts {
  key: string;
  name: string;
  display: string;
  group: string;
  avatar: string;
  has_messages: boolean;
  has_blogs: boolean;
  total: number;
}

export interface RecapGroupRow extends RecapCounts {
  key: string;
  name: string;
  color: string;
  active_members: number;
  total: number;
}

export interface RecapBucket extends RecapCounts {
  key: string;
  label: string;
}

export interface RecapResponse {
  ok: boolean;
  period: RecapPeriod;
  anchor: string;
  range: {
    start: string;
    end: string;
    label: string;
    prev_anchor: string;
    next_anchor: string;
  };
  group: string;
  member: RecapMember | null;
  q: string;
  summary: RecapCounts & { total: number; active_members: number; member_count: number };
  timeline: RecapBucket[];
  groups: RecapGroupRow[];
  available_groups: Array<{ key: string; name: string }>;
  members: RecapMember[];
  top_words: Array<{ word: string; count: number }>;
  word_source: RecapWordSource;
  word_doc_count: number;
}

export interface RecapQuery {
  period: RecapPeriod;
  anchor: string;
  group: string;
  member: string;
  q: string;
  wordSource: RecapWordSource;
  words?: number;
}

export function buildRecapUrl(query: RecapQuery): string {
  const params = new URLSearchParams();
  params.set("period", query.period);
  if (query.anchor) params.set("anchor", query.anchor);
  if (query.group && query.group !== "all") params.set("group", query.group);
  if (query.member) params.set("member", query.member);
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.wordSource !== "msg") params.set("word_source", query.wordSource);
  params.set("words", String(query.words ?? 40));
  return `/api/archive/recap?${params.toString()}`;
}

export function fetchRecap(query: RecapQuery, signal?: AbortSignal): Promise<RecapResponse> {
  return apiRequest<RecapResponse>(buildRecapUrl(query), { signal });
}

export type RecapCategory = "total" | "messages" | "text" | "picture" | "video" | "voice" | "blogs";

export interface RecapDetails {
  category: RecapCategory;
  total: number;
  page: number;
  total_pages: number;
  items: Array<{
    id: string;
    type: "blog" | "text" | "picture" | "voice" | "video";
    member: string;
    display: string;
    date: string;
    title: string;
    text: string;
    media_url: string | null;
  }>;
}

export async function fetchRecapDetails(
  recap: RecapResponse,
  category: RecapCategory,
  page: number,
  signal: AbortSignal,
) {
  const url = buildRecapUrl({
    period: recap.period,
    anchor: recap.anchor,
    group: recap.group,
    member: recap.member?.key ?? "",
    q: "",
    wordSource: "msg",
    words: 0,
  });
  const result = await apiRequest<RecapDetails>(`${url}&category=${category}&page=${page}`, { signal });
  if (!Array.isArray(result.items)) throw new Error("当前服务尚未加载分类明细功能，请重启服务后重试。");
  return result;
}

export interface WordMentions {
  word: string;
  total: number;
  occurrences: number;
  page: number;
  has_more: boolean;
  items: Array<{
    id: string;
    type: "blog" | "text" | "picture" | "voice" | "video";
    member: string;
    display: string;
    date: string;
    title: string;
    count: number;
    parts: string[];
  }>;
}

export async function fetchRecapMentions(
  recap: RecapResponse,
  word: string,
  page: number,
  signal: AbortSignal,
) {
  const url = buildRecapUrl({
    period: recap.period,
    anchor: recap.anchor,
    group: recap.group,
    member: recap.member?.key ?? "",
    q: "",
    wordSource: recap.word_source,
    words: 0,
  });
  const result = await apiRequest<WordMentions>(
    `${url}&word=${encodeURIComponent(word)}&page=${page}`,
    { signal },
  );
  if (!Array.isArray(result.items)) throw new Error("当前服务尚未加载词语来源功能，请重启服务后重试。");
  return result;
}

/** Today's date in JST as YYYY-MM-DD (recap windows are JST natural days). */
export function todayIso(now: Date = new Date()): string {
  return new Date(now.getTime() + 540 * 60_000).toISOString().slice(0, 10);
}

export function filterRecapMembers<T extends Pick<RecapMember, "key" | "name" | "display">>(
  members: T[],
  query: string,
): T[] {
  const normalize = (s: string) => s.replace(/[\s\u3000_]+/g, "").toLowerCase();
  const keyword = normalize(query);
  if (!keyword) return members;
  return members.filter((m) =>
    [m.key, m.name, m.display].some((value) => normalize(value).includes(keyword)),
  );
}
