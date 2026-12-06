import type { Component } from "vue";

export type SkinId = "editorial" | "sakamichi";
export type SurfaceKind = "archive" | "admin";
export type SkinSlotName = "ArchiveShell" | "AdminShell" | "ArchiveBody" | "AdminBody";

export type AsyncComponentLoader = () => Promise<{ default: Component }>;

export interface SkinPlugin {
  id: SkinId;
  code: "A" | "B";
  name: string;
  subtitle: string;
  defaultColorScheme: "light" | "dark";
  supportsLightMode: boolean;
  loadTokens: () => Promise<unknown>;
  slots: Record<SkinSlotName, AsyncComponentLoader>;
}

const REGISTRY: Record<SkinId, SkinPlugin> = {
  editorial: {
    id: "editorial",
    code: "A",
    name: "日系纸媒杂志",
    subtitle: "无圆角 · 衬线刊头 · 1px 墨线",
    defaultColorScheme: "light",
    supportsLightMode: true,
    loadTokens: () => import("./editorial/tokens.css"),
    slots: {
      ArchiveShell: () => import("./editorial/EditorialShell.vue"),
      AdminShell: () => import("./editorial/EditorialShell.vue"),
      ArchiveBody: () => import("./editorial/EditorialArchiveView.vue"),
      AdminBody: () => import("./editorial/EditorialAdminView.vue"),
    },
  },
  sakamichi: {
    id: "sakamichi",
    code: "B",
    name: "坂道时光归档",
    subtitle: "毛玻璃顶栏 · 柔和圆角 · SPA 1:1 归档体验",
    defaultColorScheme: "light",
    supportsLightMode: true,
    loadTokens: () => import("./sakamichi/tokens.css"),
    slots: {
      ArchiveShell: () => import("./sakamichi/SakamichiArchiveShell.vue"),
      AdminShell: () => import("./sakamichi/SakamichiAdminShell.vue"),
      ArchiveBody: () => import("./sakamichi/SakamichiArchiveView.vue"),
      AdminBody: () => import("./sakamichi/SakamichiAdminView.vue"),
    },
  },
};

export const SKIN_LIST: SkinPlugin[] = [REGISTRY.sakamichi, REGISTRY.editorial];

export function getSkinPlugin(id?: string): SkinPlugin {
  if (id === "editorial") return REGISTRY.editorial;
  if (id === "sakamichi") return REGISTRY.sakamichi;
  return REGISTRY.sakamichi;
}
