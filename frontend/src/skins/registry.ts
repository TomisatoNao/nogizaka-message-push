import type { Component } from "vue";

export type SkinId = "editorial";
export type SurfaceKind = "archive" | "admin";
export type SkinSlotName = "ArchiveShell" | "AdminShell" | "ArchiveBody" | "AdminBody";

export type AsyncComponentLoader = () => Promise<{ default: Component }>;

export interface SkinPlugin {
  id: SkinId;
  code: "A";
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
    name: "坂道时光归档",
    subtitle: "三团渐变 · 固定毛玻璃顶栏 · 16px 柔和圆角",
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
};

export const SKIN_LIST: SkinPlugin[] = [REGISTRY.editorial];

export function getSkinPlugin(id?: string): SkinPlugin {
  if (id === "editorial") return REGISTRY.editorial;
  return REGISTRY.editorial;
}
