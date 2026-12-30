import { makeAvatarSvg, makePhotoSvgMarkup, SILENT_WAV_DATA_URI, type MockGroupId } from "./mockMedia";
import type { PrototypeRole } from "./types";

export interface MockMember {
  name: string;
  display: string;
  group: MockGroupId;
  group_key: MockGroupId;
  group_name: string;
  group_icon: string;
  initials: string;
  avatar: string;
  count: number;
}

export const MOCK_MEMBERS: MockMember[] = [
  {
    name: "冨里奈央",
    display: "冨里 奈央",
    group: "nogizaka",
    group_key: "nogizaka",
    group_name: "乃木坂46",
    group_icon: "紫",
    initials: "奈央",
    avatar: makeAvatarSvg("nogizaka", "奈央"),
    count: 186,
  },
  {
    name: "井上和",
    display: "井上 和",
    group: "nogizaka",
    group_key: "nogizaka",
    group_name: "乃木坂46",
    group_icon: "紫",
    initials: "和",
    avatar: makeAvatarSvg("nogizaka", "和"),
    count: 242,
  },
  {
    name: "遠藤さくら",
    display: "遠藤 さくら",
    group: "nogizaka",
    group_key: "nogizaka",
    group_name: "乃木坂46",
    group_icon: "紫",
    initials: "咲",
    avatar: makeAvatarSvg("nogizaka", "咲"),
    count: 138,
  },
  {
    name: "山下瞳月",
    display: "山下 瞳月",
    group: "sakurazaka",
    group_key: "sakurazaka",
    group_name: "櫻坂46",
    group_icon: "樱",
    initials: "瞳月",
    avatar: makeAvatarSvg("sakurazaka", "瞳月"),
    count: 164,
  },
  {
    name: "森田ひかる",
    display: "森田 ひかる",
    group: "sakurazaka",
    group_key: "sakurazaka",
    group_name: "櫻坂46",
    group_icon: "樱",
    initials: "光",
    avatar: makeAvatarSvg("sakurazaka", "光"),
    count: 112,
  },
  {
    name: "正源司陽子",
    display: "正源司 陽子",
    group: "hinatazaka",
    group_key: "hinatazaka",
    group_name: "日向坂46",
    group_icon: "日",
    initials: "陽子",
    avatar: makeAvatarSvg("hinatazaka", "陽子"),
    count: 195,
  },
  {
    name: "小坂菜緒",
    display: "小坂 菜緒",
    group: "hinatazaka",
    group_key: "hinatazaka",
    group_name: "日向坂46",
    group_icon: "日",
    initials: "菜緒",
    avatar: makeAvatarSvg("hinatazaka", "菜緒"),
    count: 98,
  },
];

export interface MockState {
  role: PrototypeRole;
  favoriteMsgIds: Set<string>;
  favoriteLetterIds: Set<string>;
  msgTags: Map<string, string>;
  deletedTranslations: Set<string>;
  translatedBlogs: Set<string>;
  revision: string;
  config: Record<string, unknown>;
  themes: Array<Record<string, unknown>>;
  activeTheme: string;
  blogCardStyle: string;
  blogCardFooter: string;
  users: Array<Record<string, unknown>>;
  securityRules: Array<Record<string, unknown>>;
  securityBans: Array<Record<string, unknown>>;
  archiveTasks: Array<Record<string, unknown>>;
  logSeq: number;
}

const RAW_PHOTO_SPECS = [
  { id: "p-1", member: "冨里奈央", member_display: "冨里 奈央", group: "nogizaka" as MockGroupId, source: "message", title: "冬の光とマフラー", svgTitle: "冬の光", width: 600, height: 800, tag: "MESSAGE", variant: 0, published_at: "2026-12-28T19:30:00+09:00" },
  { id: "p-2", member: "山下瞳月", member_display: "山下 瞳月", group: "sakurazaka" as MockGroupId, source: "blog", title: "東京ドームの裏側", svgTitle: "東京ドーム", width: 600, height: 840, tag: "BLOG", variant: 1, published_at: "2026-12-27T21:15:00+09:00" },
  { id: "p-3", member: "正源司陽子", member_display: "正源司 陽子", group: "hinatazaka" as MockGroupId, source: "message", title: "海辺の散歩道", svgTitle: "海辺の散歩", width: 640, height: 480, tag: "MESSAGE", variant: 2, published_at: "2026-12-26T17:40:00+09:00" },
  { id: "p-4", member: "井上和", member_display: "井上 和", group: "nogizaka" as MockGroupId, source: "blog", title: "アトリエにて", svgTitle: "アトリエ", width: 600, height: 600, tag: "BLOG", variant: 1, published_at: "2026-12-25T20:00:00+09:00" },
  { id: "p-5", member: "森田ひかる", member_display: "森田 ひかる", group: "sakurazaka" as MockGroupId, source: "message", title: "楽屋のカメラ", svgTitle: "楽屋", width: 600, height: 760, tag: "MESSAGE", variant: 0, published_at: "2026-12-24T18:20:00+09:00" },
  { id: "p-6", member: "小坂菜緒", member_display: "小坂 菜緒", group: "hinatazaka" as MockGroupId, source: "blog", title: "雪の日の記憶", svgTitle: "雪の記憶", width: 640, height: 800, tag: "BLOG", variant: 0, published_at: "2026-12-22T22:10:00+09:00" },
  { id: "p-7", member: "遠藤さくら", member_display: "遠藤 さくら", group: "nogizaka" as MockGroupId, source: "blog", title: "カフェの午後", svgTitle: "カフェ", width: 800, height: 520, tag: "BLOG", variant: 2, published_at: "2026-12-20T15:05:00+09:00" },
  { id: "p-8", member: "山下瞳月", member_display: "山下 瞳月", group: "sakurazaka" as MockGroupId, source: "message", title: "リハーサルメモ", svgTitle: "リハーサル", width: 640, height: 640, tag: "MESSAGE", variant: 2, published_at: "2026-12-18T14:55:00+09:00" },
  { id: "p-9", member: "正源司陽子", member_display: "正源司 陽子", group: "hinatazaka" as MockGroupId, source: "blog", title: "夕暮れの坂道", svgTitle: "夕暮れ", width: 600, height: 820, tag: "BLOG", variant: 1, published_at: "2026-12-16T18:00:00+09:00" },
  { id: "p-10", member: "冨里奈央", member_display: "冨里 奈央", group: "nogizaka" as MockGroupId, source: "blog", title: "年末のご挨拶", svgTitle: "年末", width: 600, height: 780, tag: "BLOG", variant: 2, published_at: "2026-12-14T20:10:00+09:00" },
  { id: "p-11", member: "森田ひかる", member_display: "森田 ひかる", group: "sakurazaka" as MockGroupId, source: "blog", title: "イルミネーション", svgTitle: "冬灯", width: 720, height: 540, tag: "BLOG", variant: 1, published_at: "2026-12-12T21:45:00+09:00" },
  { id: "p-12", member: "小坂菜緒", member_display: "小坂 菜緒", group: "hinatazaka" as MockGroupId, source: "message", title: "お気に入りの一冊", svgTitle: "読書", width: 600, height: 600, tag: "MESSAGE", variant: 0, published_at: "2026-12-10T22:30:00+09:00" },
];

export const MOCK_PHOTO_SVG_MAP: Record<string, string> = Object.fromEntries(
  RAW_PHOTO_SPECS.map((spec) => [
    spec.id,
    makePhotoSvgMarkup({
      group: spec.group,
      title: spec.svgTitle,
      subtitle: `${spec.member_display} · ${spec.group === "nogizaka" ? "乃木坂46" : spec.group === "sakurazaka" ? "櫻坂46" : "日向坂46"}`,
      width: spec.width,
      height: spec.height,
      tag: spec.tag,
      variant: spec.variant,
    }),
  ]),
);

export const MOCK_GALLERY_PHOTOS = RAW_PHOTO_SPECS.map((spec) => {
  const mediaPath = `/api/archive/media/proto/${spec.id}.svg`;
  return {
    id: spec.id,
    member: spec.member,
    member_display: spec.member_display,
    group: spec.group,
    group_key: spec.group,
    source: spec.source,
    type: "picture",
    title: spec.title,
    caption: spec.title,
    url: mediaPath,
    thumb: mediaPath,
    media_url: mediaPath,
    w: spec.width,
    h: spec.height,
    published_at: spec.published_at,
    year: 2026,
    month: 12,
    blog_id: spec.source === "blog" ? "b-1" : undefined,
    message_id: spec.source === "message" ? "m-2" : undefined,
  };
});

export const MOCK_BLOGS = [
  {
    id: "b-1",
    group_key: "nogizaka",
    group_name: "乃木坂46",
    group_icon: "紫",
    author: "冨里奈央",
    title: "今年最後のブログ、ありがとう。",
    title_zh: "今年最后一篇博客，谢谢大家。",
    date: "2026-12-28 21:00",
    url: "https://example.com/blog/b-1",
    cover: MOCK_GALLERY_PHOTOS[0].url,
    cover_original: MOCK_GALLERY_PHOTOS[0].url,
    image_count: 3,
    has_translation: true,
    excerpt: "今年も本当にたくさん応援してくださってありがとうございました。来年も笑顔で会えますように。",
    body_text:
      "みなさんこんばんは、冨里奈央です。\n\n今年も本当にたくさん応援してくださってありがとうございました。ライブの景色も、握手会で交わした言葉も、全部私の宝物です。\n\n来年もみんなと一緒に新しい思い出を作れますように。少し早いけれど、良いお年をお迎えください。",
    translation:
      "大家晚上好，我是富里奈央。\n\n今年也真的非常感谢大家的支持。演唱会的风景也好，握手会上交换的话语也好，全都是我的宝物。\n\n希望明年也能和大家一起创造新的回忆。虽然有点早，祝大家新年快乐。",
    furigana_html:
      "<p>みなさんこんばんは、<ruby>冨里<rt>とみさと</rt></ruby><ruby>奈央<rt>なお</rt></ruby>です。</p><p><ruby>今年<rt>ことし</rt></ruby>も<ruby>本当<rt>ほんとう</rt></ruby>にたくさん<ruby>応援<rt>おうえん</rt></ruby>してくださってありがとうございました。</p>",
    resolved_images: [
      MOCK_GALLERY_PHOTOS[0].url,
      MOCK_GALLERY_PHOTOS[9].url,
    ],
    content_json: JSON.stringify([
      { type: "text", ja: "みなさんこんばんは、冨里奈央です。", zh: "大家晚上好，我是富里奈央。" },
      { type: "image", url: MOCK_GALLERY_PHOTOS[0].url },
      { type: "text", ja: "今年も本当にたくさん応援してくださってありがとうございました。ライブの景色も、握手会で交わした言葉も、全部私の宝物です。", zh: "今年也真的非常感谢大家的支持。演唱会的风景也好，握手会上交换的话语也好，全都是我的宝物。" },
      { type: "image", url: MOCK_GALLERY_PHOTOS[9].url },
      { type: "text", ja: "来年もみんなと一緒に新しい思い出を作れますように。少し早いけれど、良いお年をお迎えください。", zh: "希望明年也能和大家一起创造新的回忆。虽然有点早，祝大家新年快乐。" },
    ]),
  },
  {
    id: "b-2",
    group_key: "sakurazaka",
    group_name: "櫻坂46",
    group_icon: "樱",
    author: "山下瞳月",
    title: "冬のステージを終えて",
    title_zh: "结束冬日舞台之后",
    date: "2026-12-27 20:30",
    url: "https://example.com/blog/b-2",
    cover: MOCK_GALLERY_PHOTOS[1].url,
    cover_original: MOCK_GALLERY_PHOTOS[1].url,
    image_count: 2,
    has_translation: true,
    excerpt: "ステージの上から見たペンライトの海を今でも覚えています。またすぐにお会いしましょう。",
    body_text: "山下瞳月です。\n\n冬のライブが無事に終わりました。会場で一緒に盛り上がってくださった皆さん、本当にありがとうございました。",
    translation: "我是山下瞳月。\n\n冬季演唱会顺利落幕了。真的非常感谢在现场一起欢呼的每一位朋友。",
    furigana_html: "<p><ruby>山下<rt>やました</rt></ruby><ruby>瞳月<rt>しづき</rt></ruby>です。</p>",
    resolved_images: [MOCK_GALLERY_PHOTOS[1].url],
    content_json: JSON.stringify([
      { type: "text", ja: "山下瞳月です。", zh: "我是山下瞳月。" },
      { type: "image", url: MOCK_GALLERY_PHOTOS[1].url },
      { type: "text", ja: "冬のライブが無事に終わりました。会場で一緒に盛り上がってくださった皆さん、本当にありがとうございました。", zh: "冬季演唱会顺利落幕了。真的非常感谢在现场一起欢呼的每一位朋友。" },
    ]),
  },
  {
    id: "b-3",
    group_key: "hinatazaka",
    group_name: "日向坂46",
    group_icon: "日",
    author: "正源司陽子",
    title: "海風とフィルムカメラ",
    title_zh: "海风与胶片相机",
    date: "2026-12-25 19:20",
    url: "https://example.com/blog/b-3",
    cover: MOCK_GALLERY_PHOTOS[2].url,
    cover_original: MOCK_GALLERY_PHOTOS[2].url,
    image_count: 2,
    has_translation: false,
    excerpt: "久しぶりに海辺へ行ってフィルムを1本撮りきりました。現像が楽しみです。",
    body_text: "こんにちは！正源司陽子です。\n\n久しぶりに海辺へ行ってフィルムを1本撮りきりました。現像がすごく楽しみです。",
    translation: "",
    furigana_html: "",
    resolved_images: [MOCK_GALLERY_PHOTOS[2].url],
    content_json: JSON.stringify([
      { type: "text", ja: "こんにちは！正源司陽子です。", zh: "" },
      { type: "image", url: MOCK_GALLERY_PHOTOS[2].url },
      { type: "text", ja: "久しぶりに海辺へ行ってフィルムを1本撮りきりました。現像がすごく楽しみです。", zh: "" },
    ]),
  },
  {
    id: "b-4",
    group_key: "nogizaka",
    group_name: "乃木坂46",
    group_icon: "紫",
    author: "井上和",
    title: "静かなアトリエで描く冬",
    title_zh: "在安静的画室描绘冬天",
    date: "2026-12-22 22:00",
    url: "https://example.com/blog/b-4",
    cover: MOCK_GALLERY_PHOTOS[3].url,
    cover_original: MOCK_GALLERY_PHOTOS[3].url,
    image_count: 1,
    has_translation: true,
    excerpt: "最近は油絵の代わりに水彩で空の色を重ねています。",
    body_text: "井上和です。最近は水彩で冬の空の色を重ねるのが好きです。",
    translation: "我是井上和。最近很喜欢用水彩层层晕染冬日天空的颜色。",
    furigana_html: "",
    resolved_images: [MOCK_GALLERY_PHOTOS[3].url],
    content_json: JSON.stringify([
      { type: "text", ja: "井上和です。最近は水彩で冬の空の色を重ねるのが好きです。", zh: "我是井上和。最近很喜欢用水彩层层晕染冬日天空的颜色。" },
    ]),
  },
];

export const MOCK_MESSAGES = [
  {
    id: "m-1",
    state: "published",
    type: "text",
    text: "おはよう〜！今日はすごく寒いから、みんな暖かくして出かけてね。",
    translation: "早安～！今天超级冷，大家记得穿暖和再出门呀。",
    tags: "问候,日常",
    custom_tags: "冬日早安",
    published_at: "2026-12-29T08:15:00+09:00",
    upload_at: "2026-12-29T08:10:00+09:00",
    group: "nogizaka",
    media_url: null,
    download_failed: false,
    is_favorite: true,
    is_liked: true,
  },
  {
    id: "m-2",
    state: "published",
    type: "picture",
    text: "マフラー巻いてお散歩してきたよ！",
    translation: "围着围巾去散步回来啦！",
    tags: "自拍,外景",
    custom_tags: "",
    published_at: "2026-12-28T19:30:00+09:00",
    upload_at: "2026-12-28T19:02:00+09:00",
    group: "nogizaka",
    media_url: MOCK_GALLERY_PHOTOS[0].url,
    download_failed: false,
    w: 600,
    h: 800,
    is_favorite: false,
    is_liked: false,
  },
  {
    id: "m-3",
    state: "published",
    type: "voice",
    text: "",
    translation: "（语音转录）今年真的谢谢大家，晚上要早点休息哦。",
    tags: "语音",
    custom_tags: "睡前语音",
    published_at: "2026-12-27T23:12:00+09:00",
    upload_at: "2026-12-27T23:12:00+09:00",
    group: "nogizaka",
    media_url: SILENT_WAV_DATA_URI,
    download_failed: false,
    is_favorite: true,
    is_liked: false,
  },
  {
    id: "m-4",
    state: "published",
    type: "text",
    text: "リハ終わった〜！今日の振り付けちょっと難しいけど楽しい。",
    translation: "彩排结束啦～！今天的编舞有点难但超有趣。",
    tags: "彩排",
    custom_tags: "",
    published_at: "2026-12-26T18:45:00+09:00",
    upload_at: "2026-12-26T18:44:00+09:00",
    group: "nogizaka",
    media_url: null,
    download_failed: false,
    is_favorite: false,
    is_liked: false,
  },
];

export const MOCK_LETTERS = [
  {
    id: "lt-1",
    group_id: 1,
    member_name: "冨里奈央",
    member_dir: "冨里奈央",
    created_at: "2026-12-20T12:00:00+09:00",
    updated_at: "2026-12-20T12:00:00+09:00",
    text: "いつも温かいメッセージを届けてくださってありがとうございます。冬のライブも全力で頑張ります！",
    file_url: MOCK_GALLERY_PHOTOS[0].url,
    media_url: MOCK_GALLERY_PHOTOS[0].url,
    thumbnail_url: MOCK_GALLERY_PHOTOS[0].url,
    is_favorite: true,
  },
  {
    id: "lt-2",
    group_id: 2,
    member_name: "山下瞳月",
    member_dir: "山下瞳月",
    created_at: "2026-12-15T15:30:00+09:00",
    updated_at: "2026-12-15T15:30:00+09:00",
    text: "応援してくれる皆さん一人ひとりのおかげで、今日もステージに立つことができます。",
    file_url: MOCK_GALLERY_PHOTOS[1].url,
    media_url: MOCK_GALLERY_PHOTOS[1].url,
    thumbnail_url: MOCK_GALLERY_PHOTOS[1].url,
    is_favorite: false,
  },
  {
    id: "lt-3",
    group_id: 3,
    member_name: "正源司陽子",
    member_dir: "正源司陽子",
    created_at: "2026-12-10T10:15:00+09:00",
    updated_at: "2026-12-10T10:15:00+09:00",
    text: "寒さに気をつけて、素敵な年末をお過ごしください！",
    file_url: MOCK_GALLERY_PHOTOS[8].url,
    media_url: MOCK_GALLERY_PHOTOS[8].url,
    thumbnail_url: MOCK_GALLERY_PHOTOS[8].url,
    is_favorite: false,
  },
];

export function createInitialMockState(role: PrototypeRole = "admin"): MockState {
  return {
    role,
    favoriteMsgIds: new Set(["m-1", "m-3"]),
    favoriteLetterIds: new Set(["lt-1"]),
    msgTags: new Map([
      ["m-1", "冬日早安"],
      ["m-3", "睡前语音"],
    ]),
    deletedTranslations: new Set(),
    translatedBlogs: new Set(),
    revision: "proto-rev-9f3a1c2d",
    activeTheme: "sakamichi",
    blogCardStyle: "editorial",
    blogCardFooter: "sakamichi-archive.example",
    logSeq: 12,
    config: {
      accounts: {
        nogi_main: {
          display_name: "乃木坂主号",
          group: "nogizaka",
          type: "nogizaka",
          auth_mode: "mobile",
          enabled: true,
        },
        saku_main: {
          display_name: "櫻坂主号",
          group: "sakurazaka",
          type: "sakurazaka",
          auth_mode: "web",
          enabled: true,
        },
        hina_main: {
          display_name: "日向坂主号",
          group: "hinatazaka",
          type: "hinatazaka",
          auth_mode: "mobile",
          enabled: true,
        },
      },
      monitor: [
        { account: "nogi_main", member: "冨里奈央", name: "冨里奈央", enabled: true },
        { account: "nogi_main", member: "井上和", name: "井上和", enabled: true },
        { account: "saku_main", member: "山下瞳月", name: "山下瞳月", enabled: true },
        { account: "hina_main", member: "正源司陽子", name: "正源司陽子", enabled: true },
      ],
      qq_official_bots: [
        {
          name: "主群官方机器人",
          remark: "乃木坂官方推送群",
          appid: "102030405",
          group_openid: "OPENID_DEMO_001",
          enabled: true,
          push_message: true,
          push_blog: true,
          push_x: true,
          push_instagram: true,
          push_tiktok: false,
          push_tiktok_live: true,
          push_showroom: true,
          push_alert: true,
          member_filter: ["冨里奈央", "井上和"],
          blog_filter: ["nogizaka"],
          social_filter: [],
        },
      ],
      napcat_routes: [
        {
          name: "综合交流群",
          remark: "三团综合交流群",
          group_id: "123456789",
          enabled: true,
          push_message: true,
          push_blog: true,
          push_x: true,
          push_instagram: true,
          push_tiktok: true,
          push_tiktok_live: true,
          push_showroom: true,
          push_alert: false,
          member_filter: [],
          blog_filter: ["nogizaka", "sakurazaka", "hinatazaka"],
          social_filter: [],
        },
        {
          name: "告警运维群",
          remark: "系统告警专用",
          group_id: "987654321",
          enabled: false,
          push_message: false,
          push_blog: false,
          push_x: false,
          push_instagram: false,
          push_tiktok: false,
          push_tiktok_live: false,
          push_showroom: false,
          push_alert: true,
          member_filter: [],
          blog_filter: [],
          social_filter: [],
        },
      ],
      tg_bots: [
        {
          name: "个人归档频道",
          remark: "TG 备份频道",
          chat_id: "-100192837465",
          enabled: true,
          push_message: true,
          push_blog: true,
          push_x: false,
          push_instagram: false,
          push_tiktok: false,
          push_tiktok_live: false,
          push_showroom: false,
          push_alert: false,
          member_filter: [],
          blog_filter: ["nogizaka"],
          social_filter: [],
        },
      ],
      channels: {
        qq_official: { enabled: true },
        napcat: { enabled: true, api_url: "http://127.0.0.1:3000", login_qr: { enabled: true, min_interval_sec: 15 } },
        telegram: { enabled: true, proxy: "" },
      },
      platforms: {
        instagram: { enabled: true, interval_min: 180, interval_max: 300, accounts: ["nao_tomisato.official"] },
        x: { enabled: true, interval_min: 120, interval_max: 240, accounts: ["nogizaka46", "sakurazaka46"] },
        tiktok: { enabled: false, interval_min: 300, interval_max: 600, accounts: [] },
        showroom: { enabled: true, interval_min: 60, interval_max: 120, accounts: ["46_nao_tomisato"] },
      },
      bot_features: {
        chat: { enabled: true, scope: "allowlist", allowed_groups: ["123456789"] },
        social_parse: { enabled: true, scope: "all", allowed_groups: [] },
        commands: { enabled: true, scope: "allowlist", allowed_groups: ["123456789"] },
      },
      ai: {
        enabled: true,
        providers: [
          {
            id: "gemini-main",
            name: "Gemini 官转",
            preset: "gemini",
            protocol: "gemini_native",
            base_url: "https://generativelanguage.googleapis.com",
            api_key_env: "GEMINI_API_KEY",
            enabled: true,
            use_proxy: "auto",
          },
          {
            id: "openai-backup",
            name: "OpenAI 兼容备用",
            preset: "openai",
            protocol: "openai_chat",
            base_url: "https://api.openai.com/v1",
            api_key_env: "OPENAI_API_KEY",
            enabled: true,
            use_proxy: "auto",
          },
        ],
        routes: {
          message: [{ provider_id: "gemini-main", model: "gemini-2.5-flash", thinking: "auto", enabled: true }],
          blog: [
            { provider_id: "gemini-main", model: "gemini-2.5-pro", thinking: "low", enabled: true },
            { provider_id: "openai-backup", model: "gpt-4.1-mini", thinking: "none", enabled: true },
          ],
          chat: [{ provider_id: "gemini-main", model: "gemini-2.5-flash", thinking: "auto", enabled: true }],
          tagging: [{ provider_id: "gemini-main", model: "gemini-2.5-flash", thinking: "none", enabled: true }],
          voice: [{ provider_id: "gemini-main", model: "gemini-2.5-flash", thinking: "none", enabled: true }],
        },
        params: {
          max_concurrency: 3,
          temperature: 0.25,
          timeout_sec: 45,
        },
      },
      archive: {
        enabled: true,
        save_media: true,
        daily_summary_enabled: true,
        daily_summary_hour: 23,
      },
      security: {
        auth_enabled: true,
        archive_public: false,
        geo_block: { enabled: false, blocked_countries: [] },
        waf: { enabled: true, auto_ban_enabled: true, scan_threshold: 25 },
        trusted_proxies: ["127.0.0.1", "192.168.0.0/16"],
      },
      polling: {
        interval_sec: 120,
        quiet_hours_enabled: false,
        quiet_start: "02:00",
        quiet_end: "06:30",
      },
      proxy: {
        url: "",
      },
    },
    themes: [
      {
        id: "sakamichi",
        name: "坂道时光归档",
        author: "Sakamichi Official",
        version: "v2.0.0",
        description: "内置官方主题，融合静奢纸面质感与三团氛围光晕。",
        type: "builtin",
        base_skin: "sakamichi",
        builtin: true,
        preview_gradient: "linear-gradient(135deg, #f3edf7 0%, #f8eff2 52%, #ebf4fa 100%)",
        settings_schema: [
          { key: "accent", label: "主强调色", type: "color", css_var: "--skin-accent", default: "#63438f", description: "按钮、选中态与进度条颜色" },
          { key: "radius", label: "卡片圆角", type: "number", css_var: "--skin-radius", default: "16", unit: "px" },
        ],
        settings_values: { accent: "#63438f", radius: "16" },
      },
      {
        id: "tokyo-zine",
        name: "东京独立杂志",
        author: "Community Lab",
        version: "v1.2.0",
        description: "高对比暖纸杂志风 CSS 变量换肤包（用于原型预览演示）。",
        type: "tokens",
        base_skin: "sakamichi",
        builtin: false,
        preview_gradient: "linear-gradient(135deg, #faf3e0 0%, #e8d5b7 60%, #2c2520 100%)",
        tokens_url: "",
        settings_schema: [
          { key: "accent", label: "强调色", type: "color", css_var: "--skin-accent", default: "#b45309" },
        ],
        settings_values: { accent: "#b45309" },
      },
      {
        id: "sakamichi-time-spa",
        name: "坂道时光 SPA（独立前端）",
        author: "Sakamichi Labs",
        version: "v1.7.12",
        description: "示例 SPA 独立主题包，仅接管访客 /archive 页面。",
        type: "spa",
        base_skin: "sakamichi",
        builtin: false,
        preview_gradient: "linear-gradient(135deg, #1b1820 0%, #63438f 55%, #3fa7c4 100%)",
      },
    ],
    users: [
      { username: "admin", role: "admin", created_at: "2026-01-10T09:00:00Z", last_login: "2026-12-29T10:20:00Z", capabilities: ["archive.blog.translate"] },
      { username: "viewer_demo", role: "viewer", created_at: "2026-06-15T14:00:00Z", last_login: "2026-12-28T22:10:00Z", capabilities: [] },
      { username: "translator_01", role: "viewer", created_at: "2026-09-02T11:30:00Z", last_login: "2026-12-27T19:45:00Z", capabilities: ["archive.blog.translate"] },
    ],
    securityRules: [
      { id: 1, action: "allow", target: "192.168.22.0/24", remark: "家庭局域网白名单", created_at: 1766000000, expires_at: null, created_by: "admin" },
      { id: 2, action: "block", target: "203.0.113.42", remark: "高频扫描 .env 探针", created_at: 1766900000, expires_at: 1767504800, created_by: "admin" },
    ],
    securityBans: [
      { ip: "198.51.100.77", reason: "scan_404", hits: 42, banned_at: 1767000000, expires_at: 1767086400, remaining_seconds: 54200, geo: "US" },
    ],
    archiveTasks: [
      { id: 101, kind: "messages_backfill", status: "succeeded", target: "冨里奈央", progress: 100, total: 186, done: 186, failed: 0, created_at: "2026-12-28T03:00:00Z", updated_at: "2026-12-28T03:06:22Z", message: "补档完成，新增 4 条媒体" },
      { id: 102, kind: "blogs_group", status: "running", target: "nogizaka", progress: 64, total: 120, done: 77, failed: 1, created_at: "2026-12-29T09:30:00Z", updated_at: "2026-12-29T09:38:10Z", message: "正在抓取历史图片（77/120）" },
      { id: 103, kind: "blogs_member", status: "failed", target: "山下瞳月", progress: 40, total: 25, done: 10, failed: 3, created_at: "2026-12-27T18:10:00Z", updated_at: "2026-12-27T18:12:04Z", message: "上游返回 HTTP 429，可点击重试" },
    ],
  };
}

export function buildAuthMe(state: MockState) {
  if (state.role === "guest") {
    return {
      ok: true,
      auth_enabled: true,
      archive_public: true,
      refresh_available: false,
      user: null,
      capabilities: [],
    };
  }
  if (state.role === "viewer") {
    return {
      ok: true,
      auth_enabled: true,
      archive_public: true,
      refresh_available: true,
      user: { username: "viewer_demo", role: "viewer", capabilities: [] },
      capabilities: [],
    };
  }
  return {
    ok: true,
    auth_enabled: true,
    archive_public: false,
    refresh_available: true,
    user: { username: "admin", role: "admin", capabilities: ["archive.blog.translate"] },
    capabilities: ["archive.blog.translate"],
  };
}

export function buildHomePayload(empty: boolean) {
  if (empty) {
    return {
      ok: true,
      summary: {
        total_messages: 0,
        total_blogs: 0,
        total_all: 0,
        total_pictures: 0,
        total_videos: 0,
        total_voices: 0,
        message_media_total: 0,
        blog_images_total: 0,
        total_media: 0,
        member_count: 0,
        blog_group_count: 0,
        blog_author_count: 0,
        first_date: "",
        last_date: "",
        last_updated: "",
        today_stats: { messages: 0, blogs: 0, total: 0 },
        week_stats: { this_week: 0, last_week: 0, messages_week: 0, blogs_week: 0 },
      },
      members: [],
      blog_groups: [],
      recent_pics: [],
      hero_pics: [],
      recent_feed: [],
      recent_blogs: [],
    };
  }
  return {
    ok: true,
    summary: {
      total_messages: 1135,
      total_blogs: 248,
      total_all: 1383,
      total_pictures: 612,
      total_videos: 48,
      total_voices: 84,
      message_media_total: 744,
      blog_images_total: 920,
      total_media: 1664,
      member_count: MOCK_MEMBERS.length,
      blog_group_count: 3,
      blog_author_count: 42,
      first_date: "2024-02-01",
      last_date: "2026-12-29",
      last_updated: "2026-12-29T08:15:00+09:00",
      today_stats: { messages: 9, blogs: 2, total: 11 },
      week_stats: { this_week: 64, last_week: 52, messages_week: 53, blogs_week: 11 },
    },
    members: MOCK_MEMBERS.map((m) => ({
      ...m,
      stats: { total: m.count, pictures: 40, videos: 5, voices: 9, first_date: "2024-02-01", last_date: "2026-12-29" },
    })),
    blog_groups: [
      { key: "nogizaka", group_key: "nogizaka", name: "乃木坂46", count: 102, first_date: "2024-02-01", last_date: "2026-12-28" },
      { key: "sakurazaka", group_key: "sakurazaka", name: "櫻坂46", count: 84, first_date: "2024-03-10", last_date: "2026-12-27" },
      { key: "hinatazaka", group_key: "hinatazaka", name: "日向坂46", count: 62, first_date: "2024-04-05", last_date: "2026-12-25" },
    ],
    recent_pics: MOCK_GALLERY_PHOTOS,
    hero_pics: [MOCK_GALLERY_PHOTOS[0], MOCK_GALLERY_PHOTOS[1], MOCK_GALLERY_PHOTOS[2]],
    recent_feed: [
      ...MOCK_MESSAGES.slice(0, 3).map((m) => ({
        type: "msg",
        member: "冨里奈央",
        member_display: "冨里 奈央",
        id: m.id,
        text: m.text || "[语音消息]",
        translation: m.translation,
        published_at: m.published_at,
        year: 2026,
        month: 12,
      })),
      ...MOCK_BLOGS.slice(0, 3).map((b) => ({
        type: "blog",
        group_key: b.group_key,
        group_name: b.group_name,
        group_icon: b.group_icon,
        author: b.author,
        member_display: `${b.group_icon} ${b.group_name} · ${b.author}`,
        id: b.id,
        text: b.title,
        translation: b.title_zh,
        cover: b.cover,
        published_at: b.date,
        year: 2026,
        month: 12,
      })),
    ],
    recent_blogs: MOCK_BLOGS,
  };
}

export function buildRecapPayload(params: URLSearchParams, empty: boolean) {
  const period = (params.get("period") || "month") as "year" | "month" | "week";
  const anchor = params.get("anchor") || "2026-12-29";
  const group = params.get("group") || "all";
  const memberKey = params.get("member") || "";
  const wordSource = (params.get("word_source") || "msg") as "msg" | "blog" | "all";
  const rangeLabel =
    period === "year" ? "2026 年" : period === "week" ? "2026 第 52 周" : "2026 年 12 月";

  const bucketCount = period === "year" ? 12 : period === "week" ? 7 : 12;
  const timeline = Array.from({ length: bucketCount }, (_, i) => {
    const label = period === "year" ? `${i + 1}月` : period === "week" ? `周${["一", "二", "三", "四", "五", "六", "日"][i]}` : `${(i + 1) * 2}日`;
    const base = empty ? 0 : ((i * 7) % 13) + 4;
    return {
      key: `2026-${String(i + 1).padStart(2, "0")}`,
      label,
      messages: base + (empty ? 0 : 8),
      text: base,
      picture: empty ? 0 : (i % 5) + 2,
      video: empty ? 0 : i % 3,
      voice: empty ? 0 : (i % 4) + 1,
      blogs: empty ? 0 : (i % 3) + 1,
      blog_images: empty ? 0 : ((i % 3) + 1) * 2,
    };
  });

  const members = empty
    ? []
    : MOCK_MEMBERS.map((m, idx) => ({
        key: m.name,
        name: m.name,
        display: m.display,
        group: m.group,
        avatar: m.avatar,
        has_messages: true,
        has_blogs: true,
        messages: 60 - idx * 6,
        text: 32 - idx * 3,
        picture: 18 - idx * 2,
        video: Math.max(1, 5 - idx),
        voice: Math.max(1, 6 - idx),
        blogs: Math.max(1, 8 - idx),
        blog_images: Math.max(2, 18 - idx * 2),
        total: 68 - idx * 7,
      }));

  const selectedMember = memberKey ? members.find((m) => m.key === memberKey) ?? null : null;

  return {
    ok: true,
    period,
    anchor,
    range: {
      start: period === "year" ? "2026-01-01" : period === "week" ? "2026-12-23" : "2026-12-01",
      end: period === "year" ? "2027-01-01" : "2027-01-01",
      label: rangeLabel,
      prev_anchor: "2026-11-29",
      next_anchor: "2027-01-05",
    },
    group,
    member: selectedMember,
    q: "",
    summary: empty
      ? { total: 0, messages: 0, text: 0, picture: 0, video: 0, voice: 0, blogs: 0, blog_images: 0, active_members: 0, member_count: 0 }
      : { total: 336, messages: 294, text: 168, picture: 78, video: 22, voice: 26, blogs: 42, blog_images: 98, active_members: 7, member_count: 7 },
    timeline,
    groups: empty
      ? []
      : [
          { key: "nogizaka", name: "乃木坂46", color: "#7c4da8", active_members: 3, total: 164, messages: 142, text: 80, picture: 38, video: 10, voice: 14, blogs: 22, blog_images: 52 },
          { key: "sakurazaka", name: "櫻坂46", color: "#d96b98", active_members: 2, total: 96, messages: 84, text: 48, picture: 24, video: 6, voice: 6, blogs: 12, blog_images: 28 },
          { key: "hinatazaka", name: "日向坂46", color: "#3b99d4", active_members: 2, total: 76, messages: 68, text: 40, picture: 16, video: 6, voice: 6, blogs: 8, blog_images: 18 },
        ],
    available_groups: [
      { key: "nogizaka", name: "乃木坂46" },
      { key: "sakurazaka", name: "櫻坂46" },
      { key: "hinatazaka", name: "日向坂46" },
    ],
    members,
    top_words: empty
      ? []
      : [
          { word: "ライブ", count: 48 },
          { word: "ありがとう", count: 41 },
          { word: "寒い", count: 35 },
          { word: "マフラー", count: 28 },
          { word: "楽しみ", count: 25 },
          { word: "リハ", count: 22 },
          { word: "おやすみ", count: 20 },
          { word: "写真", count: 18 },
          { word: "ブログ", count: 16 },
          { word: "冬", count: 15 },
          { word: "カメラ", count: 13 },
          { word: "年末", count: 12 },
          { word: "笑顔", count: 10 },
          { word: "おはよう", count: 9 },
          { word: "音楽", count: 8 },
          { word: "海辺", count: 7 },
          { word: "水彩", count: 6 },
        ],
    word_source: wordSource,
    word_doc_count: empty ? 0 : 210,
  };
}

export function buildAdminStatus(empty: boolean) {
  return {
    ok: true,
    tokens: empty
      ? {}
      : {
          nogi_main: { status: "normal", remaining: 14200, message: "凭证健康" },
          saku_main: { status: "expiring", remaining: 940, message: "即将自动续期" },
          hina_main: { status: "normal", remaining: 28400, message: "凭证健康" },
        },
    instagram_monitor: { running: !empty, last_run: "2026-12-29T09:50:00Z" },
    x_monitor: { running: !empty, last_run: "2026-12-29T09:52:00Z" },
    delivery_backlog: { messages: empty ? 0 : 2, suspended_routes: empty ? 0 : 1 },
    translator_cooldowns: empty
      ? { primary_key_cooling: false, models: [] }
      : {
          primary_key_cooling: true,
          primary_key_remaining_seconds: 420,
          primary_key_reason: "HTTP 429 RPM 限流冷却",
          models: [
            { name: "gemini-2.5-pro", reason: "配额短暂耗尽", remaining_seconds: 185 },
          ],
        },
  };
}

export function buildSecurityOverview(empty: boolean) {
  const daily = Array.from({ length: 7 }, (_, i) => ({
    date_key: `2026-12-${23 + i}`,
    pv: empty ? 0 : 180 + i * 35 + (i % 2) * 40,
    uv: empty ? 0 : 18 + i * 3,
    blocked_count: empty ? 0 : (i % 3) * 6 + 2,
    error_4xx: empty ? 0 : 4 + (i % 4),
    error_5xx: empty ? 0 : (i === 4 ? 2 : 0),
    bytes_sent: empty ? 0 : 22_000_000 + i * 4_500_000,
    avg_latency_ms: empty ? 0 : 42 + (i % 3) * 8,
  }));
  return {
    ok: true,
    data_source: "aggregated",
    days: 7,
    filters: { scope: "exclude_admin", exclude_private: true },
    summary: empty
      ? {
          pv: 0,
          uv: 0,
          blocked_count: 0,
          active_bans: 0,
          active_rules: 0,
          bytes_sent: 0,
          error_4xx: 0,
          error_5xx: 0,
          rate_limited_count: 0,
          unique_regions: 0,
        }
      : {
          pv: 2140,
          uv: 128,
          blocked_count: 46,
          active_bans: 1,
          active_rules: 2,
          bytes_sent: 184_200_000,
          error_4xx: 58,
          error_5xx: 2,
          rate_limited_count: 9,
          unique_regions: 6,
        },
    trend: { daily, hourly: [] },
    modules: empty
      ? []
      : [
          { module: "home", hits: 620, unique_ips: 84 },
          { module: "gallery", hits: 540, unique_ips: 61 },
          { module: "messages", hits: 490, unique_ips: 54 },
          { module: "blogs", hits: 310, unique_ips: 42 },
        ],
    active_users: empty
      ? []
      : [
          { actor: "admin", hits: 860, last_seen: 1767001200 },
          { actor: "viewer_demo", hits: 290, last_seen: 1766998200 },
        ],
    top_members: empty
      ? []
      : [
          { member_name: "冨里奈央", hits: 420, unique_ips: 38 },
          { member_name: "井上和", hits: 310, unique_ips: 29 },
          { member_name: "山下瞳月", hits: 280, unique_ips: 24 },
        ],
    geo_top: empty
      ? []
      : [
          { geo_country: "JP", geo_city: "Tokyo", label: "日本 · 东京", hits: 940, unique_ips: 48 },
          { geo_country: "CN", geo_city: "Shanghai", label: "中国 · 上海", hits: 780, unique_ips: 36 },
          { geo_country: "US", geo_city: "Ashburn", label: "美国 · 阿什本", hits: 220, unique_ips: 19 },
        ],
    top_ips: empty
      ? []
      : [
          { ip: "192.168.22.18", geo_label: "局域网", hits: 640, blocked_hits: 0, last_seen: 1767001200 },
          { ip: "198.51.100.12", geo_label: "日本 · 东京", hits: 280, blocked_hits: 0, last_seen: 1767000900 },
        ],
    top_blocked_ips: empty
      ? []
      : [
          { ip: "198.51.100.77", geo_label: "美国 · 阿什本", hits: 42, last_reason: "scan_404", last_seen: 1767000600 },
        ],
  };
}

export function buildStoragePayload(empty: boolean) {
  return {
    ok: true,
    app_total: { bytes: empty ? 0 : 12_840_000_000, human: empty ? "0 B" : "11.96 GB" },
    storage: {
      app_total: { bytes: empty ? 0 : 12_840_000_000, human: empty ? "0 B" : "11.96 GB" },
      categories: empty
        ? []
        : [
            { key: "messages_media", label: "消息媒体原文件", bytes: 7_200_000_000, human: "6.71 GB", files: 4820, cleanable: false, protected: true },
            { key: "blogs_images", label: "博客缓存图片", bytes: 3_400_000_000, human: "3.17 GB", files: 3190, cleanable: true, protected: false },
            { key: "thumbnails", label: "WebP 缩略图缓存", bytes: 1_240_000_000, human: "1.15 GB", files: 8010, cleanable: true, protected: false },
            { key: "databases", label: "SQLite 归档数据库", bytes: 640_000_000, human: "610 MB", files: 6, cleanable: false, protected: true },
            { key: "logs", label: "滚动日志文件", bytes: 360_000_000, human: "343 MB", files: 14, cleanable: true, protected: false },
          ],
    },
  };
}

export const MOCK_INITIAL_LOGS = [
  { seq: 1, ts: "09:40:12", level: "INFO", text: "调度器已启动，正在监控 3 个账号 / 4 位成员" },
  { seq: 2, ts: "09:41:05", level: "INFO", text: "乃木坂主号 凭证检查通过，剩余 3h 56m" },
  { seq: 3, ts: "09:42:18", level: "WARN", text: "櫻坂主号 Token 剩余不足 20 分钟，已加入自动续期队列" },
  { seq: 4, ts: "09:44:02", level: "INFO", text: "已捕获 冨里奈央 新消息 #m-1（text），推送至 2 条活跃通道" },
  { seq: 5, ts: "09:46:29", level: "ERROR", text: "Gemini 官转返回 HTTP 429，已自动降级至 OpenAI 兼容备用节点", count: 2 },
  { seq: 6, ts: "09:48:11", level: "INFO", text: "博客图片缩略图预热完成（12/12）" },
  { seq: 7, ts: "09:50:44", level: "WARN", text: "Instagram 轮询延迟 4.2s，正在使用退避策略重试" },
  { seq: 8, ts: "09:52:09", level: "INFO", text: "WAF 自动拦截 198.51.100.77（scan_404，累计 42 次）" },
];
