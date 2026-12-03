import type { Component } from "vue";

export type SkinId = "editorial" | "glass" | "cinema" | "workbench";
export type SurfaceKind = "archive" | "admin";
export type SkinSlotName = "ArchiveShell" | "AdminShell" | "ArchiveBody" | "AdminBody";

export type AsyncComponentLoader = () => Promise<{ default: Component }>;

export interface SkinPlugin {
  id: SkinId;
  code: "A" | "B" | "C" | "D";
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
  glass: {
    id: "glass",
    code: "B",
    name: "空间毛玻璃 Bento",
    subtitle: "悬浮药丸 · 24px 磨砂便当盒",
    defaultColorScheme: "light",
    supportsLightMode: true,
    loadTokens: () => import("./glass/tokens.css"),
    slots: {
      ArchiveShell: () => import("./glass/GlassShell.vue"),
      AdminShell: () => import("./glass/GlassShell.vue"),
      ArchiveBody: () => import("./glass/GlassArchiveView.vue"),
      AdminBody: () => import("./glass/GlassAdminView.vue"),
    },
  },
  cinema: {
    id: "cinema",
    code: "C",
    name: "暗黑影院展厅",
    subtitle: "左窄图标栏 · 全幅 Hero · 胶片画廊",
    defaultColorScheme: "dark",
    supportsLightMode: false,
    loadTokens: () => import("./cinema/tokens.css"),
    slots: {
      ArchiveShell: () => import("./cinema/CinemaShell.vue"),
      AdminShell: () => import("./cinema/CinemaShell.vue"),
      ArchiveBody: () => import("./cinema/CinemaArchiveView.vue"),
      AdminBody: () => import("./cinema/CinemaAdminView.vue"),
    },
  },
  workbench: {
    id: "workbench",
    code: "D",
    name: "Linear 极客工作台",
    subtitle: "左目录树 · 高密度列表 · 快捷键",
    defaultColorScheme: "dark",
    supportsLightMode: true,
    loadTokens: () => import("./workbench/tokens.css"),
    slots: {
      ArchiveShell: () => import("./workbench/WorkbenchShell.vue"),
      AdminShell: () => import("./workbench/WorkbenchShell.vue"),
      ArchiveBody: () => import("./workbench/WorkbenchArchiveView.vue"),
      AdminBody: () => import("./workbench/WorkbenchAdminView.vue"),
    },
  },
};

export const SKIN_LIST: SkinPlugin[] = [
  REGISTRY.editorial,
  REGISTRY.glass,
  REGISTRY.cinema,
  REGISTRY.workbench,
];

export function getSkinPlugin(id: SkinId): SkinPlugin {
  return REGISTRY[id] ?? REGISTRY.editorial;
}
