import { describe, expect, it } from "vitest";
import {
  buildChannelSubscriptionPreview,
  extractMonitoredSocialAccounts,
  extractMonitorMembers,
  formatProtocolShortLabel,
  generateChannelBotName,
  isProtocolEnabled,
  matchChannelsForBlog,
  matchChannelsForMessage,
  matchChannelsForSocial,
  normalizeBlogCardMode,
  qqOfficialSecretEnvKey,
  tgTokenEnvKey,
} from "@/core/utils/channelRouting";
import type { ChannelSummary } from "@/core/stores/admin";

function makeChannel(overrides: Partial<ChannelSummary> = {}): ChannelSummary {
  return {
    id: "napcat-0",
    sectionKey: "napcat_routes",
    index: 0,
    name: "测试群",
    protocol: "ONEBOT_V11",
    enabled: true,
    subscriptions: ["MESSAGE"],
    subFlags: {
      push_message: true,
      push_blog: false,
      push_x: false,
      push_instagram: false,
      push_tiktok: false,
      push_tiktok_live: false,
      push_showroom: false,
      push_alert: false,
    },
    members: [],
    blogGroups: [],
    socialFilters: [],
    raw: {},
    ...overrides,
  };
}

describe("channelRouting helpers", () => {
  const sampleConfig: Record<string, unknown> = {
    accounts: {
      nogi_main: { group: "nogizaka46", auth: "web" },
      sakura_main: { group: "sakurazaka46", auth: "web" },
    },
    monitor: [
      {
        id: "55",
        name: "遠藤さくら",
        account: "nogi_main",
        social: { x: "@sakura_demo", instagram: "sakura.ig", tiktok: "sakura_tt", showroom: "46_endosakura" },
      },
      {
        id: "71",
        name: "田村保乃",
        account: "sakura_main",
        social: {},
      },
    ],
    platforms: {
      x: { enabled: true, accounts: ["nogizaka46", "sakura_demo"] },
      instagram: { enabled: false, accounts: [] },
      tiktok: { enabled: true, accounts: [] },
      tiktok_live: { enabled: true, accounts: [] },
      showroom: { enabled: true, accounts: [] },
    },
    channels: { napcat: true, qq_official: true, telegram: false },
  };

  it("extracts members and aggregates member + standalone social accounts without duplicates", () => {
    const members = extractMonitorMembers(sampleConfig);
    expect(members.map((m) => `${m.name}:${m.groupLabel}`)).toEqual([
      "遠藤さくら:乃木坂46",
      "田村保乃:櫻坂46",
    ]);

    const socials = extractMonitoredSocialAccounts(sampleConfig);
    expect(socials.map((s) => `${s.platform}:${s.handle}:${s.memberName ?? "public"}`)).toEqual([
      "x:sakura_demo:遠藤さくら",
      "instagram:sakura.ig:遠藤さくら",
      "tiktok:sakura_tt:遠藤さくら",
      "tiktok_live:sakura_tt:遠藤さくら",
      "showroom:46_endosakura:遠藤さくら",
      "x:nogizaka46:public",
    ]);
  });

  it("matches message, blog, and social channels consistently with backend RoutePlanner", () => {
    const members = extractMonitorMembers(sampleConfig);
    const socials = extractMonitoredSocialAccounts(sampleConfig);
    const channels: ChannelSummary[] = [
      makeChannel({
        id: "napcat-0",
        name: "全员群",
        subFlags: {
          push_message: true,
          push_blog: true,
          push_x: true,
          push_instagram: true,
          push_tiktok: false,
          push_tiktok_live: true,
          push_showroom: false,
          push_alert: false,
        },
        blogGroups: ["nogizaka"],
        members: ["遠藤さくら"],
        socialFilters: ["@nogizaka46", "sakura.ig"],
      }),
      makeChannel({
        id: "tg-0",
        sectionKey: "tg_bots",
        name: "已关协议TG",
        protocol: "TG_BOT",
        subFlags: {
          push_message: true,
          push_blog: true,
          push_x: true,
          push_instagram: true,
          push_tiktok: true,
          push_tiktok_live: true,
          push_showroom: true,
          push_alert: false,
        },
      }),
    ];

    expect(matchChannelsForMessage(sampleConfig, channels, members[0]).map((c) => c.id)).toEqual(["napcat-0"]);
    expect(matchChannelsForMessage(sampleConfig, channels, members[1])).toEqual([]);

    expect(matchChannelsForBlog(sampleConfig, channels, "nogizaka").map((c) => c.id)).toEqual(["napcat-0"]);
    expect(matchChannelsForBlog(sampleConfig, channels, "sakurazaka")).toEqual([]);

    const sakuraX = socials.find((s) => s.platform === "x" && s.handle === "sakura_demo")!;
    const nogiX = socials.find((s) => s.platform === "x" && s.handle === "nogizaka46")!;
    const sakuraIg = socials.find((s) => s.platform === "instagram")!;
    const sakuraLive = socials.find((s) => s.platform === "tiktok_live")!;
    const sakuraShowroom = socials.find((s) => s.platform === "showroom")!;

    // napcat-0 has explicit socialFilters: ["@nogizaka46", "sakura.ig"]
    expect(matchChannelsForSocial(sampleConfig, channels, sakuraX)).toEqual([]);
    expect(matchChannelsForSocial(sampleConfig, channels, nogiX).map((c) => c.id)).toEqual(["napcat-0"]);
    expect(matchChannelsForSocial(sampleConfig, channels, sakuraIg).map((c) => c.id)).toEqual(["napcat-0"]);
    expect(matchChannelsForSocial(sampleConfig, channels, sakuraLive)).toEqual([]);
    expect(matchChannelsForSocial(sampleConfig, channels, sakuraShowroom)).toEqual([]);

    // When socialFilters is empty and members is non-empty, unbound public accounts (memberName=null) are blocked
    const memberScopedChannel = makeChannel({
      id: "qq-0",
      sectionKey: "qq_official_bots",
      protocol: "QQ_OFFICIAL",
      name: "个人bot",
      subFlags: {
        push_message: true,
        push_blog: false,
        push_x: true,
        push_instagram: true,
        push_tiktok: true,
        push_tiktok_live: true,
        push_showroom: true,
        push_alert: false,
      },
      members: ["遠藤さくら"],
      socialFilters: [],
    });
    expect(matchChannelsForSocial(sampleConfig, [memberScopedChannel], sakuraX).map((c) => c.id)).toEqual(["qq-0"]);
    expect(matchChannelsForSocial(sampleConfig, [memberScopedChannel], nogiX)).toEqual([]);
  });

  it("formats protocol short labels and pending preview placeholders cleanly", () => {
    expect(formatProtocolShortLabel("QQ_OFFICIAL")).toBe("QQ官方");
    expect(formatProtocolShortLabel("ONEBOT_V11")).toBe("OneBot");
    expect(formatProtocolShortLabel("TG_BOT")).toBe("TG");

    const pendingPreview = buildChannelSubscriptionPreview(
      {
        push_message: true,
        push_blog: false,
        push_x: false,
        push_instagram: true,
        push_tiktok: false,
        push_tiktok_live: false,
        push_showroom: false,
        push_alert: false,
      },
      ["冨里 奈央"],
      [],
      [],
      "",
      { memberMode: "selected", socialMode: "selected" },
    );
    expect(pendingPreview.activeParts).toEqual([
      "成员消息（仅 冨里 奈央）",
      "Instagram（待勾选（至少选 1 个账号））",
    ]);
  });

  it("normalizes legacy blog card modes and builds preview summary", () => {
    expect(normalizeBlogCardMode("card")).toBe("card_and_images");
    expect(normalizeBlogCardMode("text")).toBe("text_and_images");
    expect(normalizeBlogCardMode("card_only")).toBe("card_only");
    expect(normalizeBlogCardMode("")).toBe("");

    const preview = buildChannelSubscriptionPreview(
      {
        push_message: true,
        push_blog: true,
        push_x: true,
        push_instagram: false,
        push_tiktok: false,
        push_tiktok_live: false,
        push_showroom: true,
        push_alert: false,
      },
      ["遠藤さくら"],
      ["nogizaka"],
      ["sakura_demo"],
      "card_only",
    );
    expect(preview.activeParts).toEqual([
      "成员消息（仅 遠藤さくら）",
      "官方博客（乃木坂46·仅卡片）",
      "X / SHOWROOM（仅 @sakura_demo）",
    ]);
    expect(preview.inactiveLabels).toEqual(["Instagram", "TikTok", "TikTok Live", "系统告警"]);
  });

  it("derives env keys consistently with backend and prioritizes channels.tg over legacy channels.telegram", () => {
    expect(qqOfficialSecretEnvKey("personal_bot")).toBe("PERSONAL_BOT_CLIENT_SECRET");
    expect(qqOfficialSecretEnvKey("123_bot")).toBe("");
    expect(qqOfficialSecretEnvKey("中文")).toBe("");

    expect(tgTokenEnvKey("tg_main")).toBe("TG_MAIN_TOKEN");
    expect(tgTokenEnvKey("tg-bot 1")).toBe("TG_BOT_1_TOKEN");
    expect(tgTokenEnvKey("123")).toBe("TG_BOT_123_TOKEN");
    expect(tgTokenEnvKey("tg_bot")).toBe("TG_BOT_INSTANCE_TOKEN");

    expect(generateChannelBotName("qq", ["qq_bot_1", "QQ_BOT_2"])).toBe("qq_bot_3");
    expect(generateChannelBotName("tg", [])).toBe("tg_bot_1");

    expect(
      isProtocolEnabled({ channels: { tg: false, telegram: true } }, "tg_bots"),
    ).toBe(false);
    expect(
      isProtocolEnabled({ channels: { tg: true, telegram: false } }, "tg_bots"),
    ).toBe(true);
    expect(
      isProtocolEnabled({ channels: { telegram: true } }, "tg_bots"),
    ).toBe(true);
  });
});
