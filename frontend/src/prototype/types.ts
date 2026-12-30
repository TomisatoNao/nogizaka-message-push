export type PrototypeViewport = "fluid" | "desktop" | "tablet" | "mobile";

export type PrototypeScenario =
  | "normal"
  | "empty"
  | "loading"
  | "error"
  | "dirty"
  | "preview";

export type PrototypeRole = "admin" | "viewer" | "guest";

export type PrototypeGroup = "auth" | "archive" | "recap" | "admin";

export type PrototypeActionKind =
  | "dom-click"
  | "admin-modal"
  | "archive-modal"
  | "recap-modal"
  | "auth-modal"
  | "skin-preview"
  | "login-error";

export interface PrototypeAction {
  id: string;
  label: string;
  kind: PrototypeActionKind;
  target?: string;
  note?: string;
}

export interface PrototypePageEntry {
  id: string;
  group: PrototypeGroup;
  subGroup?: string;
  title: string;
  route: string;
  summary: string;
  actions: PrototypeAction[];
  issues: string[];
  resolved?: string[];
  sourceFiles: string[];
}

export type ProtoMessage =
  | { type: "proto:navigate"; route: string }
  | { type: "proto:set-theme"; theme: "light" | "dark" }
  | { type: "proto:set-state"; scenario: PrototypeScenario; role: PrototypeRole }
  | { type: "proto:trigger-action"; action: PrototypeAction }
  | { type: "proto:ready"; route: string; theme: "light" | "dark" }
  | { type: "proto:sync"; route: string; theme: "light" | "dark" }
  | { type: "proto:action-result"; actionId: string; ok: boolean; message?: string };

export const VIEWPORT_PRESETS: Record<
  PrototypeViewport,
  { label: string; width: string; height: string; badge: string }
> = {
  fluid: { label: "自适应", width: "100%", height: "100%", badge: "Fluid" },
  desktop: { label: "桌面 1440", width: "1440px", height: "900px", badge: "1440 × 900 · Desktop" },
  tablet: { label: "平板 768", width: "768px", height: "1024px", badge: "768 × 1024 · Tablet" },
  mobile: { label: "手机 390", width: "390px", height: "844px", badge: "390 × 844 · Mobile" },
};

export const SCENARIO_OPTIONS: Array<{ id: PrototypeScenario; label: string; hint: string }> = [
  { id: "normal", label: "正常数据", hint: "完整三团图文、统计与后台配置" },
  { id: "empty", label: "空状态", hint: "空列表与零计数，检查空态文案" },
  { id: "loading", label: "加载慢态", hint: "约 1.4s 模拟延迟，检查骨架屏与禁重复点击" },
  { id: "error", label: "接口报错", hint: "内容与后台接口返回 HTTP 500" },
  { id: "dirty", label: "未保存草稿", hint: "后台触发底部 AdminSaveBar 浮条" },
  { id: "preview", label: "主题预览条", hint: "顶部挂载自定义主题本地预览横幅" },
];

export const ROLE_OPTIONS: Array<{ id: PrototypeRole; label: string }> = [
  { id: "admin", label: "管理员" },
  { id: "viewer", label: "访客" },
  { id: "guest", label: "未登录" },
];
