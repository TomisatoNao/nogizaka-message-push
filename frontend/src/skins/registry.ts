import type { Component } from "vue";

export type SkinId = "sakamichi";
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

export const SKIN_LIST: SkinPlugin[] = [REGISTRY.sakamichi];

export function getSkinPlugin(id?: string): SkinPlugin {
  if (id === "sakamichi") return REGISTRY.sakamichi;
  return REGISTRY.sakamichi;
}
