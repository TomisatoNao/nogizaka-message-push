export type AdminTabId =
  | "overview"
  | "monitor"
  | "channels"
  | "ai"
  | "archive"
  | "security"
  | "system";

export type MonitorSubTab = "accounts" | "schedule";
export type ChannelsSubTab = "routes" | "bot" | "diagnostics";
export type AiSubTab = "providers" | "routes" | "capabilities";
export type ArchiveSubTab = "tasks" | "storage" | "integrity";
export type SecuritySubTab = "overview" | "visitors" | "rules" | "users" | "diagnostic";
export type SystemSubTab = "logs" | "appearance" | "maintenance";

export interface AdminTabMeta {
  id: AdminTabId;
  label: string;
}

export interface AdminSubTabMeta<T extends string = string> {
  id: T;
  label: string;
}

export const ADMIN_TABS: readonly AdminTabMeta[] = [
  { id: "overview", label: "总览" },
  { id: "monitor", label: "监控" },
  { id: "channels", label: "推送" },
  { id: "ai", label: "模型" },
  { id: "archive", label: "归档" },
  { id: "security", label: "安全" },
  { id: "system", label: "系统" },
] as const;

export const ADMIN_SUB_TABS: Record<Exclude<AdminTabId, "overview">, readonly AdminSubTabMeta[]> = {
  monitor: [
    { id: "accounts", label: "账号与成员" },
    { id: "schedule", label: "调度与社媒" },
  ],
  channels: [
    { id: "routes", label: "通道与测试" },
    { id: "bot", label: "Bot 互动" },
    { id: "diagnostics", label: "链路诊断" },
  ],
  ai: [
    { id: "providers", label: "渠道仓库" },
    { id: "routes", label: "场景路由" },
    { id: "capabilities", label: "能力与参数" },
  ],
  archive: [
    { id: "tasks", label: "补档任务" },
    { id: "storage", label: "存储瘦身" },
    { id: "integrity", label: "完整性与策略" },
  ],
  security: [
    { id: "overview", label: "访客总览" },
    { id: "visitors", label: "访客明细" },
    { id: "rules", label: "封禁名单" },
    { id: "users", label: "用户权限" },
    { id: "diagnostic", label: "代理策略" },
  ],
  system: [
    { id: "logs", label: "实时日志" },
    { id: "appearance", label: "外观站点" },
    { id: "maintenance", label: "运维配置" },
  ],
};

export function getDefaultSubTab(tab: AdminTabId): string {
  if (tab === "overview") return "";
  return ADMIN_SUB_TABS[tab][0].id;
}

export function normalizeSubTab(tab: AdminTabId, rawSub: unknown): string {
  if (tab === "overview") return "";
  const list = ADMIN_SUB_TABS[tab];
  const candidate = String(rawSub ?? "").trim();
  return list.some((item) => item.id === candidate) ? candidate : list[0].id;
}

export function resolveAdminNav(
  rawTab: unknown,
  rawSub?: unknown,
): { tab: AdminTabId; sub: string } {
  const tabStr = String(rawTab ?? "").trim();
  const subStr = String(rawSub ?? "").trim();

  // Legacy V2 route compatibility mappings
  if (tabStr === "accounts") {
    return { tab: "monitor", sub: "accounts" };
  }
  if (tabStr === "schedule") {
    return { tab: "monitor", sub: "schedule" };
  }
  if (tabStr === "settings") {
    return subStr === "system"
      ? { tab: "system", sub: "maintenance" }
      : { tab: "monitor", sub: "schedule" };
  }
  if (tabStr === "tasks") {
    return { tab: "archive", sub: "tasks" };
  }
  if (tabStr === "users") {
    return { tab: "security", sub: "users" };
  }
  if (tabStr === "themes") {
    return { tab: "system", sub: "appearance" };
  }
  if (tabStr === "ops") {
    return subStr === "tools"
      ? { tab: "system", sub: "maintenance" }
      : { tab: "system", sub: "logs" };
  }
  if (tabStr === "logs") {
    return { tab: "system", sub: "logs" };
  }
  if (tabStr === "tools") {
    return { tab: "system", sub: "maintenance" };
  }

  if (ADMIN_TABS.some((t) => t.id === tabStr)) {
    const tab = tabStr as AdminTabId;
    return { tab, sub: normalizeSubTab(tab, subStr) };
  }

  return { tab: "overview", sub: "" };
}

export function buildAdminNavQuery(
  tab: AdminTabId,
  sub?: string,
  extra?: Record<string, string | undefined>,
): Record<string, string> {
  const query: Record<string, string> = {};
  if (tab !== "overview") {
    query.tab = tab;
    const normalizedSub = normalizeSubTab(tab, sub);
    if (normalizedSub && normalizedSub !== getDefaultSubTab(tab)) {
      query.sub = normalizedSub;
    }
  }
  if (extra) {
    for (const [k, v] of Object.entries(extra)) {
      if (v !== undefined && v !== "") {
        query[k] = v;
      }
    }
  }
  return query;
}
