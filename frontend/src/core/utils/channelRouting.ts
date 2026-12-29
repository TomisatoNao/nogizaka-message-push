import type { ChannelSectionKey, ChannelSummary, SubscriptionKey } from "@/core/stores/admin";

export const BLOG_GROUP_OPTIONS = [
  { id: "nogizaka", label: "乃木坂46" },
  { id: "sakurazaka", label: "櫻坂46" },
  { id: "hinatazaka", label: "日向坂46" },
] as const;

export const BLOG_CARD_MODE_OPTIONS = [
  { value: "", label: "跟随系统默认" },
  { value: "card_and_images", label: "长图卡片 + 高清原图（推荐）" },
  { value: "card_only", label: "仅长图卡片（极简防刷屏）" },
  { value: "text_and_images", label: "传统纯文本 + 高清原图" },
] as const;

export const SOCIAL_CARD_MODE_OPTIONS = [
  { value: "", label: "跟随全局默认" },
  { value: "overview_card_and_media", label: "总览长卡片 + 原图/视频（推荐）" },
  { value: "header_card_and_media", label: "精简卡头 + 原图/视频" },
  { value: "text_and_media", label: "传统纯文本 + 原图/视频" },
] as const;

export const TRANSLATION_MODE_OPTIONS = [
  { value: "bilingual", label: "双语对照（原文 + AI 译文，默认）" },
  { value: "original_only", label: "仅日语原文（不发送 AI 译文）" },
] as const;

export type SocialPlatformId = "x" | "instagram" | "tiktok" | "tiktok_live" | "showroom";

export const SOCIAL_PLATFORM_LABELS: Record<SocialPlatformId, string> = {
  x: "X / Twitter",
  instagram: "Instagram",
  tiktok: "TikTok",
  tiktok_live: "TikTok Live",
  showroom: "SHOWROOM",
};

const GROUP_LABELS: Record<string, string> = {
  nogizaka46: "乃木坂46",
  nogizaka: "乃木坂46",
  sakurazaka46: "櫻坂46",
  sakurazaka: "櫻坂46",
  hinatazaka46: "日向坂46",
  hinatazaka: "日向坂46",
  yodel: "Yodel",
};

export interface MonitorMemberInfo {
  id: string;
  name: string;
  account: string;
  group: string;
  groupLabel: string;
  social: Record<string, string>;
}

export interface MonitoredSocialAccount {
  key: string;
  platform: SocialPlatformId;
  platformLabel: string;
  handle: string;
  memberName: string | null;
  source: "member" | "platform";
  monitorEnabled: boolean;
}

export function normalizeBlogCardMode(raw: unknown): string {
  const s = String(raw ?? "").trim();
  if (!s) return "";
  if (s === "card") return "card_and_images";
  if (s === "text") return "text_and_images";
  return s;
}

export function normalizeSocialCardMode(raw: unknown): string {
  const s = String(raw ?? "").trim().toLowerCase();
  if (!s) return "";
  if (s === "text") return "text_and_media";
  if (s === "header") return "header_card_and_media";
  if (s === "overview") return "overview_card_and_media";
  if (s === "overview_card_and_media" || s === "header_card_and_media" || s === "text_and_media") {
    return s;
  }
  return "";
}

export function normalizeTranslationMode(raw: unknown): "bilingual" | "original_only" {
  return String(raw ?? "").trim().toLowerCase() === "original_only" ? "original_only" : "bilingual";
}

export function normalizeMemberToken(val: unknown): string {
  return String(val ?? "")
    .replace(/[\s\u3000_]+/g, "")
    .toLowerCase();
}

export function matchMemberFilter(
  memberName: string,
  filters?: string[] | null,
  memberId?: string | number | null,
): boolean {
  const cleanFilters = (filters ?? []).map((f) => String(f ?? "").trim()).filter(Boolean);
  if (cleanFilters.length === 0) return true;
  if (!memberName && (memberId === undefined || memberId === null || String(memberId).trim() === "")) {
    return false;
  }
  if (memberName && cleanFilters.includes(memberName)) return true;
  if (memberId !== undefined && memberId !== null) {
    const idStr = String(memberId).trim();
    if (idStr && cleanFilters.includes(idStr)) return true;
  }
  const normName = normalizeMemberToken(memberName);
  if (!normName) return false;
  const normSet = new Set(cleanFilters.map((f) => normalizeMemberToken(f)));
  return normSet.has(normName);
}

export function normalizeSocialHandle(raw: unknown): string {
  return String(raw ?? "")
    .trim()
    .replace(/^@+/, "");
}

export function matchSocialFilter(
  socialFilter: string[] | null | undefined,
  account: string,
  memberName?: string | null,
): boolean {
  const cleanFilters = (socialFilter ?? []).map((f) => String(f ?? "").trim()).filter(Boolean);
  if (cleanFilters.length === 0) return true;
  const accountNorm = normalizeSocialHandle(account).toLowerCase();
  const handleSet = new Set(
    cleanFilters.map((f) => normalizeSocialHandle(f).toLowerCase()).filter(Boolean),
  );
  if (accountNorm && handleSet.has(accountNorm)) {
    return true;
  }
  if (memberName && matchMemberFilter(memberName, cleanFilters)) {
    return true;
  }
  return false;
}

export function extractMonitorMembers(config: Record<string, unknown> | null): MonitorMemberInfo[] {
  if (!config || !Array.isArray(config.monitor)) return [];
  const accounts = (config.accounts as Record<string, Record<string, unknown>>) ?? {};
  const out: MonitorMemberInfo[] = [];

  for (const item of config.monitor) {
    if (typeof item === "string") {
      const name = item.trim();
      if (!name) continue;
      out.push({
        id: "",
        name,
        account: "",
        group: "other",
        groupLabel: "其他",
        social: {},
      });
      continue;
    }
    if (!item || typeof item !== "object") continue;
    const rec = item as Record<string, unknown>;
    const name = String(rec.m_name ?? rec.name ?? "").trim();
    if (!name) continue;
    const id = rec.m_id !== undefined && rec.m_id !== null ? String(rec.m_id).trim() : rec.id !== undefined && rec.id !== null ? String(rec.id).trim() : "";
    const account = String(rec.account_id ?? rec.account ?? "").trim();
    const accInfo = account ? accounts[account] : undefined;
    const rawGroup = String(accInfo?.group ?? accInfo?.group_type ?? rec.group ?? "").trim().toLowerCase();
    const groupLabel = GROUP_LABELS[rawGroup] || (rawGroup ? rawGroup : "未分组");
    const socialRaw = (rec.social as Record<string, unknown>) ?? {};
    const social: Record<string, string> = {};
    for (const [k, v] of Object.entries(socialRaw)) {
      if (Array.isArray(v) && v.length > 0) {
        const cleaned = normalizeSocialHandle(v[0]);
        if (cleaned) social[k] = cleaned;
      } else {
        const cleaned = normalizeSocialHandle(v);
        if (cleaned) social[k] = cleaned;
      }
    }
    out.push({
      id,
      name,
      account,
      group: rawGroup || "other",
      groupLabel,
      social,
    });
  }

  return out;
}

export function extractMonitoredSocialAccounts(config: Record<string, unknown> | null): MonitoredSocialAccount[] {
  if (!config) return [];
  const platforms = (config.platforms as Record<string, Record<string, unknown>>) ?? {};
  const members = extractMonitorMembers(config);
  const out: MonitoredSocialAccount[] = [];
  const seen = new Set<string>();

  const pushEntry = (
    platform: SocialPlatformId,
    rawHandle: unknown,
    memberName: string | null,
    source: "member" | "platform",
  ) => {
    const handle = normalizeSocialHandle(rawHandle);
    if (!handle) return;
    const dedupKey = `${platform}:${handle.toLowerCase()}`;
    if (seen.has(dedupKey)) return;
    seen.add(dedupKey);
    const platCfg = platforms[platform] ?? {};
    out.push({
      key: dedupKey,
      platform,
      platformLabel: SOCIAL_PLATFORM_LABELS[platform],
      handle,
      memberName,
      source,
      monitorEnabled: Boolean(platCfg.enabled),
    });
  };

  // Member-bound social accounts take precedence so we know their owning member.
  for (const member of members) {
    const soc = member.social;
    if (soc.x) pushEntry("x", soc.x, member.name, "member");
    if (soc.instagram) pushEntry("instagram", soc.instagram, member.name, "member");
    if (soc.tiktok) {
      pushEntry("tiktok", soc.tiktok, member.name, "member");
      pushEntry("tiktok_live", soc.tiktok, member.name, "member");
    }
    if (soc.tiktok_live) {
      pushEntry("tiktok_live", soc.tiktok_live, member.name, "member");
    }
    if (soc.showroom || soc.live) {
      pushEntry("showroom", soc.showroom || soc.live, member.name, "member");
    }
  }

  // Merge standalone accounts under platforms.<plat>.accounts
  const platformIds: SocialPlatformId[] = ["x", "instagram", "tiktok", "tiktok_live", "showroom"];
  for (const plat of platformIds) {
    const rawAccounts = platforms[plat]?.accounts;
    if (Array.isArray(rawAccounts)) {
      for (const acc of rawAccounts) {
        pushEntry(plat, acc, null, "platform");
      }
    }
    if (plat === "showroom" && Array.isArray(platforms[plat]?.room_slugs)) {
      for (const acc of platforms[plat].room_slugs as unknown[]) {
        pushEntry(plat, acc, null, "platform");
      }
    }
  }

  return out;
}

export const QQ_BOT_NAME_RE = /^[a-z][a-z0-9_]*$/;

/** 与后端 config_service/loader 一致：QQ 官方 Bot 密钥环境变量名为 {NAME_UPPER}_CLIENT_SECRET。 */
export function qqOfficialSecretEnvKey(name: string): string {
  const upper = String(name || "").trim().toUpperCase();
  if (!upper || !/^[A-Z][A-Z0-9_]*$/.test(upper)) return "";
  return `${upper}_CLIENT_SECRET`;
}

/** 与后端 src/config/loader.py:tg_token_env_key 完全一致的 TG Bot Token 变量名推导。 */
export function tgTokenEnvKey(name: string): string {
  let normalized = String(name || "")
    .trim()
    .toUpperCase()
    .replace(/[^A-Z0-9_]/g, "_")
    .replace(/_+/g, "_")
    .replace(/^_+|_+$/g, "");
  if (!normalized) return "";
  if (!/^[A-Z]/.test(normalized)) {
    normalized = `TG_BOT_${normalized}`;
  }
  if (normalized === "TG_BOT") {
    normalized = "TG_BOT_INSTANCE";
  }
  return `${normalized}_TOKEN`;
}

export function generateChannelBotName(prefix: "qq" | "tg", existingNames: Iterable<string>): string {
  const taken = new Set<string>();
  for (const raw of existingNames) {
    const clean = String(raw || "").trim().toLowerCase();
    if (clean) taken.add(clean);
  }
  let idx = 1;
  while (taken.has(`${prefix}_bot_${idx}`)) {
    idx += 1;
  }
  return `${prefix}_bot_${idx}`;
}

export function isProtocolEnabled(
  config: Record<string, unknown> | null,
  sectionKey: ChannelSectionKey,
): boolean {
  if (!config) return true;
  const ch = (config.channels as Record<string, unknown>) ?? {};
  if (sectionKey === "qq_official_bots") {
    if ("qq_official" in ch) return Boolean(ch.qq_official);
    if ("official" in ch) return Boolean(ch.official);
    if (config.enable_qq_official_bot !== undefined) return Boolean(config.enable_qq_official_bot);
    return true;
  }
  if (sectionKey === "napcat_routes") {
    if ("napcat" in ch) return Boolean(ch.napcat);
    if ("qq" in ch) return Boolean(ch.qq);
    if (config.enable_napcat_qq !== undefined) return Boolean(config.enable_napcat_qq);
    return true;
  }
  if ("tg" in ch) return Boolean(ch.tg);
  if ("telegram" in ch) return Boolean(ch.telegram);
  if (config.enable_tg_bot !== undefined) return Boolean(config.enable_tg_bot);
  return true;
}

export function matchChannelsForMessage(
  config: Record<string, unknown> | null,
  channels: ChannelSummary[],
  member: MonitorMemberInfo,
): ChannelSummary[] {
  return channels.filter((ch) => {
    if (!ch.enabled || !isProtocolEnabled(config, ch.sectionKey)) return false;
    if (!ch.subFlags.push_message) return false;
    return matchMemberFilter(member.name, ch.members, member.id);
  });
}

export function matchChannelsForBlog(
  config: Record<string, unknown> | null,
  channels: ChannelSummary[],
  groupId: string,
): ChannelSummary[] {
  return channels.filter((ch) => {
    if (!ch.enabled || !isProtocolEnabled(config, ch.sectionKey)) return false;
    if (!ch.subFlags.push_blog) return false;
    if (ch.blogGroups.length === 0) return true;
    return ch.blogGroups.includes(groupId);
  });
}

export function formatProtocolShortLabel(protocol: ChannelSummary["protocol"]): string {
  if (protocol === "QQ_OFFICIAL") return "QQ官方";
  if (protocol === "ONEBOT_V11") return "OneBot";
  return "TG";
}

export function matchChannelsForSocial(
  config: Record<string, unknown> | null,
  channels: ChannelSummary[],
  account: MonitoredSocialAccount,
): ChannelSummary[] {
  const flagKey: SubscriptionKey =
    account.platform === "tiktok_live"
      ? "push_tiktok_live"
      : account.platform === "showroom"
        ? "push_showroom"
        : (`push_${account.platform}` as SubscriptionKey);
  return channels.filter((ch) => {
    if (!ch.enabled || !isProtocolEnabled(config, ch.sectionKey)) return false;
    if (!ch.subFlags[flagKey]) return false;
    if (ch.socialFilters.length > 0) {
      return matchSocialFilter(ch.socialFilters, account.handle, account.memberName);
    }
    if (ch.members.length > 0) {
      return Boolean(account.memberName && matchMemberFilter(account.memberName, ch.members));
    }
    return true;
  });
}

export interface ChannelPreviewSummary {
  activeParts: string[];
  inactiveLabels: string[];
}

export interface ChannelPreviewOptions {
  memberMode?: "all" | "selected";
  blogMode?: "all" | "selected";
  socialMode?: "all" | "selected";
  socialCardMode?: string;
  translationMode?: string;
}

export function buildChannelSubscriptionPreview(
  subFlags: Record<SubscriptionKey, boolean>,
  members: string[],
  blogGroups: string[],
  socialFilters: string[],
  blogCardMode: string,
  options?: ChannelPreviewOptions,
): ChannelPreviewSummary {
  const activeParts: string[] = [];
  const inactiveLabels: string[] = [];

  if (subFlags.push_message) {
    const scope =
      options?.memberMode === "selected" && members.length === 0
        ? "待勾选（至少选 1 位成员）"
        : members.length > 0
          ? `仅 ${members.slice(0, 3).join("、")}${members.length > 3 ? ` 等 ${members.length} 人` : ""}`
          : "全部监控成员";
    activeParts.push(`成员消息（${scope}）`);
  } else {
    inactiveLabels.push("成员消息");
  }

  if (subFlags.push_blog) {
    const groupLabels = BLOG_GROUP_OPTIONS.filter((g) => blogGroups.includes(g.id)).map((g) => g.label);
    const scope =
      options?.blogMode === "selected" && blogGroups.length === 0
        ? "待勾选（至少选 1 个团体）"
        : groupLabels.length > 0
          ? groupLabels.join(" / ")
          : "全部三坂";
    const modeLabel =
      blogCardMode === "card_only"
        ? "·仅卡片"
        : blogCardMode === "text_and_images"
          ? "·纯文本"
          : blogCardMode === "card_and_images"
            ? "·卡片+原图"
            : "";
    activeParts.push(`官方博客（${scope}${modeLabel}）`);
  } else {
    inactiveLabels.push("官方博客");
  }

  const socialPlatforms: Array<{ key: SubscriptionKey; label: string }> = [
    { key: "push_x", label: "X" },
    { key: "push_instagram", label: "Instagram" },
    { key: "push_tiktok", label: "TikTok" },
    { key: "push_tiktok_live", label: "TikTok Live" },
    { key: "push_showroom", label: "SHOWROOM" },
  ];
  const enabledSocials = socialPlatforms.filter((p) => subFlags[p.key]).map((p) => p.label);
  const disabledSocials = socialPlatforms.filter((p) => !subFlags[p.key]).map((p) => p.label);
  inactiveLabels.push(...disabledSocials);

  if (enabledSocials.length > 0) {
    const socialScope =
      options?.socialMode === "selected" && socialFilters.length === 0
        ? "待勾选（至少选 1 个账号）"
        : socialFilters.length > 0
          ? `仅 ${socialFilters
              .slice(0, 3)
              .map((h) => (h.includes("@") ? h : `@${normalizeSocialHandle(h)}`))
              .join("、")}${socialFilters.length > 3 ? ` 等 ${socialFilters.length} 项` : ""}`
          : members.length > 0
            ? "仅跟随成员社媒"
            : "全部监控账号";
    const sCardMode = normalizeSocialCardMode(options?.socialCardMode);
    const sCardLabel =
      sCardMode === "overview_card_and_media"
        ? "·总览卡片"
        : sCardMode === "header_card_and_media"
          ? "·精简卡头"
          : sCardMode === "text_and_media"
            ? "·纯文本"
            : "";
    activeParts.push(`${enabledSocials.join(" / ")}（${socialScope}${sCardLabel}）`);
  }

  if (normalizeTranslationMode(options?.translationMode) === "original_only") {
    activeParts.push("仅日语原文");
  }

  if (subFlags.push_alert) {
    activeParts.push("系统告警");
  } else {
    inactiveLabels.push("系统告警");
  }

  return { activeParts, inactiveLabels };
}
