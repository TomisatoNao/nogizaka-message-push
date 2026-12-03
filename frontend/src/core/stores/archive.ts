import { defineStore } from "pinia";
import { ref } from "vue";
import { apiRequest } from "@/core/api/client";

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
  text?: string;
  translated_text?: string;
  type?: string;
  file?: string;
  tags?: string[];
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
  recent_blogs?: Array<{
    id: string | number;
    title: string;
    author: string;
    group?: string;
    published_at?: string;
  }>;
}

export const useArchiveStore = defineStore("archive", () => {
  const home = ref<ArchiveHomePayload | null>(null);
  const members = ref<ArchiveMember[]>([]);
  const loading = ref(false);
  const error = ref<string | null>(null);
  let homeVersion = 0;

  async function loadHome(): Promise<void> {
    const ver = ++homeVersion;
    loading.value = true;
    error.value = null;
    try {
      const data = await apiRequest<ArchiveHomePayload>("/api/archive/home");
      if (ver !== homeVersion) return;
      home.value = data;
    } catch (err) {
      if (ver !== homeVersion) return;
      error.value = err instanceof Error ? err.message : String(err);
    } finally {
      if (ver === homeVersion) loading.value = false;
    }
  }

  async function loadMembers(): Promise<void> {
    try {
      const data = await apiRequest<{ ok: boolean; members?: ArchiveMember[] }>(
        "/api/archive/members",
      );
      members.value = Array.isArray(data.members) ? data.members : [];
    } catch {
      members.value = [];
    }
  }

  return {
    home,
    members,
    loading,
    error,
    loadHome,
    loadMembers,
  };
});
