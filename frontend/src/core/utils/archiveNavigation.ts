import type { ArchiveSection } from "@/core/stores/archive";

export const archiveTabs = [
  { id: "home", label: "首页" },
  { id: "messages", label: "消息" },
  { id: "blogs", label: "博客" },
  { id: "gallery", label: "相册" },
  { id: "letters", label: "信件" },
] as const;

export function archiveSection(value: unknown): ArchiveSection {
  return archiveTabs.find((tab) => tab.id === value)?.id ?? "home";
}

export function archiveHref(section: ArchiveSection): string {
  return section === "home" ? "/archive" : `/archive?section=${section}`;
}
