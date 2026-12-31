import {
  buildAdminStatus,
  buildAuthMe,
  buildHomePayload,
  buildRecapPayload,
  buildSecurityOverview,
  buildStoragePayload,
  createInitialMockState,
  MOCK_BLOGS,
  MOCK_GALLERY_PHOTOS,
  MOCK_INITIAL_LOGS,
  MOCK_LETTERS,
  MOCK_MEMBERS,
  MOCK_MESSAGES,
  MOCK_PHOTO_SVG_MAP,
  type MockState,
} from "./mockData";
import { makeBlogCardSvg, makeQrSvg } from "./mockMedia";
import type { PrototypeRole, PrototypeScenario } from "./types";

const KEY_ENABLED = "__sakamichi_proto";
const KEY_SCENARIO = "__sakamichi_proto_scenario";
const KEY_ROLE = "__sakamichi_proto_role";

let installed = false;
let originalFetch: typeof window.fetch | null = null;
let originalEventSource: typeof window.EventSource | null = null;
let runtimeState: MockState = createInitialMockState("admin");
let runtimeScenario: PrototypeScenario = "normal";

export interface MockHandlerResult {
  status: number;
  body?: unknown;
  blob?: Blob;
  contentType?: string;
}

export interface MockHandlerContext {
  state: MockState;
  scenario: PrototypeScenario;
}

function isValidScenario(v: string | null): v is PrototypeScenario {
  return (
    v === "normal" ||
    v === "empty" ||
    v === "loading" ||
    v === "error" ||
    v === "dirty" ||
    v === "preview"
  );
}

function isValidRole(v: string | null): v is PrototypeRole {
  return v === "admin" || v === "viewer" || v === "guest";
}

export function isPrototypeRuntimeActive(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const params = new URLSearchParams(window.location.search);
    if (params.get("__proto") === "1") {
      window.sessionStorage.setItem(KEY_ENABLED, "1");
      const sc = params.get("__scenario");
      if (isValidScenario(sc)) window.sessionStorage.setItem(KEY_SCENARIO, sc);
      const rl = params.get("__role");
      if (isValidRole(rl)) window.sessionStorage.setItem(KEY_ROLE, rl);
      return true;
    }
    return window.sessionStorage.getItem(KEY_ENABLED) === "1";
  } catch {
    return false;
  }
}

export function getPrototypeRuntimeState(): { scenario: PrototypeScenario; role: PrototypeRole } {
  return { scenario: runtimeScenario, role: runtimeState.role };
}

export function setPrototypeRuntimeState(next: {
  scenario?: PrototypeScenario;
  role?: PrototypeRole;
}): void {
  if (next.scenario && isValidScenario(next.scenario)) {
    runtimeScenario = next.scenario;
    try {
      window.sessionStorage.setItem(KEY_SCENARIO, next.scenario);
    } catch {
      // ignore
    }
  }
  if (next.role && isValidRole(next.role)) {
    runtimeState.role = next.role;
    try {
      window.sessionStorage.setItem(KEY_ROLE, next.role);
    } catch {
      // ignore
    }
  }
}

function ok(body: Record<string, unknown>): MockHandlerResult {
  return { status: 200, body: { ok: true, ...body } };
}

function err(status: number, message: string): MockHandlerResult {
  return { status, body: { ok: false, error: message, msg: message, errors: [message] } };
}

function parseJsonBody(raw?: unknown): Record<string, unknown> {
  if (!raw) return {};
  if (typeof raw === "string") {
    try {
      return JSON.parse(raw) as Record<string, unknown>;
    } catch {
      return {};
    }
  }
  if (typeof raw === "object") return raw as Record<string, unknown>;
  return {};
}

export function createMockApiHandler(ctx: MockHandlerContext) {
  return (rawUrl: string, method = "GET", rawBody?: unknown): MockHandlerResult => {
    const parsed = new URL(rawUrl, "http://prototype.local");
    const path = parsed.pathname;
    const qp = parsed.searchParams;
    const m = method.toUpperCase();
    const body = parseJsonBody(rawBody);
    const { state, scenario } = ctx;
    const empty = scenario === "empty";

    // Auth & Themes always stay alive so error states render INSIDE pages instead of redirecting
    if (path.startsWith("/api/archive/media/") || path.startsWith("/api/archive/blog_media/")) {
      const m = path.match(/(p-\d+)/);
      const svg = MOCK_PHOTO_SVG_MAP[m?.[1] ?? "p-1"] ?? MOCK_PHOTO_SVG_MAP["p-1"];
      return { status: 200, blob: new Blob([svg], { type: "image/svg+xml" }), contentType: "image/svg+xml" };
    }
    if (path === "/api/auth/me") {
      return { status: 200, body: buildAuthMe(state) };
    }
    if (path === "/api/auth/login") {
      const username = String(body.username || "").trim();
      const password = String(body.password || "");
      if (!username || !password) return err(400, "请输入用户名和密码");
      state.role = username.toLowerCase().includes("view") ? "viewer" : "admin";
      return ok({ user: buildAuthMe(state).user });
    }
    if (path === "/api/auth/logout") {
      state.role = "guest";
      return ok({});
    }
    if (path === "/api/auth/refresh") {
      return ok({});
    }
    if (path === "/api/auth/change_password") {
      if (String(body.new_password || "").length < 4) {
        return err(400, "新密码长度至少 4 位（原型模拟校验）");
      }
      return ok({ message: "密码已更新（原型模拟）" });
    }

    if (path === "/api/themes") {
      return ok({
        active_theme: state.activeTheme,
        blog_card_style: state.blogCardStyle,
        blog_card_footer: state.blogCardFooter,
        themes: state.themes,
      });
    }
    if (path === "/api/themes/activate") {
      state.activeTheme = String(body.theme_id || "sakamichi");
      return ok({ active_theme: state.activeTheme, themes: state.themes });
    }
    if (path === "/api/themes/settings") {
      const tid = String(body.theme_id || "sakamichi");
      const target = state.themes.find((t) => t.id === tid);
      if (target) {
        if (body.reset) {
          const schema = (target.settings_schema as Array<{ key: string; default?: string }>) || [];
          target.settings_values = Object.fromEntries(schema.map((s) => [s.key, s.default ?? ""]));
        } else if (body.values && typeof body.values === "object") {
          target.settings_values = {
            ...((target.settings_values as Record<string, string>) || {}),
            ...(body.values as Record<string, string>),
          };
        }
      }
      return ok({ active_theme: state.activeTheme, themes: state.themes });
    }
    if (path === "/api/themes/card-style") {
      if (typeof body.style === "string") state.blogCardStyle = body.style;
      if (typeof body.footer === "string") state.blogCardFooter = body.footer;
      return ok({
        active_theme: state.activeTheme,
        blog_card_style: state.blogCardStyle,
        blog_card_footer: state.blogCardFooter,
        themes: state.themes,
      });
    }
    if (path === "/api/themes/upload") {
      const id = `custom-${state.themes.length + 1}`;
      state.themes.push({
        id,
        name: "新上传示例主题",
        author: "Prototype",
        version: "v1.0.0",
        type: "tokens",
        base_skin: "sakamichi",
        builtin: false,
        preview_gradient: "linear-gradient(135deg, #6366f1, #ec4899)",
      });
      return ok({ installed: { id, name: "新上传示例主题" }, themes: state.themes });
    }
    if (path.startsWith("/api/themes/") && m === "DELETE") {
      const id = decodeURIComponent(path.replace("/api/themes/", ""));
      state.themes = state.themes.filter((t) => t.id !== id);
      if (state.activeTheme === id) state.activeTheme = "sakamichi";
      return ok({ active_theme: state.activeTheme, themes: state.themes });
    }

    // Error scenario injects HTTP 500 for data & admin endpoints
    if (scenario === "error") {
      return err(500, "原型模拟接口异常（HTTP 500）：用于检查错误态与重试入口");
    }

    // ---------- Archive Endpoints ----------
    if (path === "/api/archive/home") {
      return { status: 200, body: buildHomePayload(empty) };
    }
    if (path === "/api/archive/on_this_day") {
      return ok({
        mmdd: "12-30",
        total: empty ? 0 : 2,
        items: empty
          ? []
          : [
              {
                type: "blog",
                id: "b-1",
                group_key: "nogizaka",
                author: "冨里奈央",
                member: "冨里奈央",
                member_display: "冨里 奈央",
                title: MOCK_BLOGS[0].title,
                title_zh: MOCK_BLOGS[0].title_zh,
                text: MOCK_BLOGS[0].title_zh,
                cover: MOCK_BLOGS[0].cover,
                url: MOCK_BLOGS[0].cover,
                thumb_url: `${MOCK_BLOGS[0].cover}?thumb=1`,
                published_at: "2025-12-30 21:00",
                year: 2025,
                month: 12,
                years_ago: 1,
              },
              {
                type: "msg",
                id: "m-1",
                group_key: "sakurazaka",
                member: "山下瞳月",
                member_display: "山下 瞳月",
                text: MOCK_MESSAGES[0].text,
                translation: MOCK_MESSAGES[0].translation,
                published_at: "2024-12-30T08:15:00+09:00",
                year: 2024,
                month: 12,
                years_ago: 2,
              },
            ],
      });
    }
    if (path === "/api/archive/random") {
      return ok({
        item: empty
          ? null
          : {
              type: "blog",
              id: "b-2",
              group_key: "sakurazaka",
              author: "山下瞳月",
              member: "山下瞳月",
              member_display: "山下 瞳月",
              title: MOCK_BLOGS[1].title,
              title_zh: MOCK_BLOGS[1].title_zh,
              text: MOCK_BLOGS[1].title_zh,
              cover: MOCK_BLOGS[1].cover,
              url: MOCK_BLOGS[1].cover,
              thumb_url: `${MOCK_BLOGS[1].cover}?thumb=1`,
              published_at: MOCK_BLOGS[1].date,
              year: 2026,
              month: 12,
              years_ago: 0,
            },
      });
    }
    if (path === "/api/archive/members") {
      return ok({ members: empty ? [] : MOCK_MEMBERS });
    }
    if (path === "/api/archive/months") {
      return ok({
        member: qp.get("member") || "",
        months: empty ? [] : [{ year: 2026, month: 12, count: 14 }, { year: 2026, month: 11, count: 22 }],
      });
    }
    if (path === "/api/archive/calendar" || path === "/api/archive/blog_calendar") {
      return ok({
        days: empty ? {} : { "2026-12-28": 3, "2026-12-27": 2, "2026-12-25": 1, "2026-12-22": 2, "2026-12-16": 1 },
      });
    }
    if (path === "/api/archive/messages" || path === "/api/archive/search") {
      const member = qp.get("member") || "冨里奈央";
      const msgs = empty
        ? []
        : MOCK_MESSAGES.map((msg) => ({
            ...msg,
            custom_tags: state.msgTags.get(msg.id) ?? msg.custom_tags,
            is_favorite: state.favoriteMsgIds.has(msg.id),
          }));
      return ok({
        member,
        group: "nogizaka",
        q: qp.get("q") || "",
        year: qp.get("year") || "",
        month: qp.get("month") || "",
        total: msgs.length,
        page: Number(qp.get("page") || 1),
        order: qp.get("order") || "desc",
        total_pages: 1,
        messages: msgs,
      });
    }
    if (path === "/api/archive/message/interaction" || path === "/api/archive/message/star") {
      const id = String(body.message_id || body.id || "");
      const action = String(body.action || "favorite");
      const val = Boolean(body.value);
      if (action === "favorite" && id) {
        if (val) state.favoriteMsgIds.add(id);
        else state.favoriteMsgIds.delete(id);
      }
      return ok({ message_id: id, action, value: val });
    }
    if (path === "/api/archive/tags") {
      const id = String(body.id || body.message_id || "m-1");
      const tags = String(body.custom_tags ?? body.tags ?? "");
      state.msgTags.set(id, tags);
      return ok({ id, custom_tags: tags });
    }
    if (path === "/api/archive/blog_authors") {
      const grp = qp.get("group") || "nogizaka";
      const rows = grp === "all" ? MOCK_MEMBERS : MOCK_MEMBERS.filter((x) => x.group === grp);
      return ok({
        group: grp,
        authors: empty ? [] : rows.map((x) => ({ name: x.name, display: x.display, group: x.group, count: 12 })),
      });
    }
    if (path === "/api/archive/blogs") {
      const id = qp.get("id");
      if (id) {
        const post = MOCK_BLOGS.find((b) => b.id === id) ?? MOCK_BLOGS[0];
        const deleted = state.deletedTranslations.has(post.id);
        const forcedTrans = state.translatedBlogs.has(post.id);
        return ok({
          post: {
            ...post,
            translation: deleted ? "" : post.translation || (forcedTrans ? "（原型模拟翻译结果）你好！最近去海边拍了一整卷胶片，非常期待冲洗出来的效果。" : ""),
            has_translation: !deleted && (post.has_translation || forcedTrans),
          },
        });
      }
      const grp = qp.get("group") || "all";
      const list = empty
        ? []
        : MOCK_BLOGS.filter((b) => grp === "all" || b.group_key === grp).map((b) => ({
            ...b,
            has_translation: !state.deletedTranslations.has(b.id) && (b.has_translation || state.translatedBlogs.has(b.id)),
          }));
      return ok({ group: grp, posts: list, total: list.length, page: 1, total_pages: 1 });
    }
    if (path === "/api/archive/blogs/translate") {
      const id = String(body.id || "b-3");
      state.deletedTranslations.delete(id);
      state.translatedBlogs.add(id);
      return ok({
        id,
        title_zh: "海风与胶片相机（模拟译文）",
        translation: "你好！我是正源司阳子。\n\n好久没去海边，拍完了一整卷胶片，超级期待冲洗出来的效果。",
        content_json: JSON.stringify([
          { type: "text", ja: "こんにちは！正源司陽子です。", zh: "你好！我是正源司阳子。" },
          { type: "text", ja: "久しぶりに海辺へ行ってフィルムを1本撮りきりました。", zh: "好久没去海边，拍完了一整卷胶片。" },
        ]),
      });
    }
    if (path === "/api/archive/blogs/delete_translation") {
      const id = String(body.id || "b-1");
      state.deletedTranslations.add(id);
      state.translatedBlogs.delete(id);
      return ok({ id, msg: "已清除译文（原型模拟）" });
    }
    if (path === "/api/archive/blogs/furigana") {
      const id = String(body.id || "b-1");
      const post = MOCK_BLOGS.find((b) => b.id === id) ?? MOCK_BLOGS[0];
      return ok({
        id,
        title: post.title,
        furigana_html: post.furigana_html || `<p>${post.body_text}</p>`,
        furigana_content_json: "",
      });
    }
    if (path === "/api/archive/blogs/card") {
      return ok({ job_id: "proto-card-1", status: "done" });
    }
    if (path === "/api/archive/blogs/card_status") {
      return ok({ job_id: "proto-card-1", status: "done", progress: 100 });
    }
    if (path === "/api/archive/blogs/card_file") {
      return {
        status: 200,
        blob: new Blob([makeBlogCardSvg("今年最後のブログ、ありがとう。", "冨里 奈央", "nogizaka")], { type: "image/svg+xml" }),
        contentType: "image/svg+xml",
      };
    }
    if (path === "/api/archive/gallery") {
      const mem = qp.get("member") || "";
      const list = empty ? [] : MOCK_GALLERY_PHOTOS.filter((p) => !mem || p.member === mem);
      return ok({
        source: qp.get("source") || "all",
        member: mem,
        page: 1,
        per_page: 40,
        total: list.length,
        total_pages: 1,
        has_more: false,
        photos: list,
      });
    }
    if (path === "/api/archive/gallery_members") {
      return ok({ members: empty ? [] : MOCK_MEMBERS });
    }
    if (path === "/api/archive/gallery_years") {
      return ok({ years: empty ? [] : [2026, 2025, 2024] });
    }
    if (path === "/api/archive/letters") {
      const list = empty
        ? []
        : MOCK_LETTERS.map((l) => ({ ...l, is_favorite: state.favoriteLetterIds.has(l.id) }));
      return ok({ member: qp.get("member") || "", group: "nogizaka", total: list.length, letters: list });
    }
    if (path === "/api/archive/letters_sync") {
      return ok({ member: qp.get("member") || "", total: MOCK_LETTERS.length, new: 1, count: MOCK_LETTERS.length, media_failed: 0 });
    }
    if (path === "/api/archive/letters/favorite") {
      const id = String(body.id || "");
      const fav = Boolean(body.is_favorite ?? body.value ?? true);
      if (fav) state.favoriteLetterIds.add(id);
      else state.favoriteLetterIds.delete(id);
      return ok({ id, is_favorite: fav });
    }
    if (path === "/api/archive/recap") {
      if (qp.has("category")) {
        return ok({
          category: qp.get("category"),
          total: empty ? 0 : 2,
          page: Number(qp.get("page") || 1),
          total_pages: 1,
          items: empty
            ? []
            : [
                { id: "m-1", type: "text", member: "冨里奈央", display: "冨里 奈央", date: "2026-12-29T08:15:00+09:00", title: "", text: MOCK_MESSAGES[0].text, media_url: null },
                { id: "m-2", type: "picture", member: "冨里奈央", display: "冨里 奈央", date: "2026-12-28T19:30:00+09:00", title: "", text: MOCK_MESSAGES[1].text, media_url: MOCK_GALLERY_PHOTOS[0].url },
              ],
        });
      }
      if (qp.has("word")) {
        const word = qp.get("word") || "ありがとう";
        return ok({
          word,
          total: empty ? 0 : 2,
          occurrences: empty ? 0 : 3,
          page: Number(qp.get("page") || 1),
          has_more: false,
          items: empty
            ? []
            : [
                { id: "b-1", type: "blog", member: "冨里奈央", display: "冨里 奈央", date: "2026-12-28T21:00:00+09:00", title: MOCK_BLOGS[0].title, count: 2, parts: ["今年も本当にたくさん応援してくださって", word, "ございました。"] },
                { id: "m-1", type: "text", member: "山下瞳月", display: "山下 瞳月", date: "2026-12-27T20:30:00+09:00", title: "", count: 1, parts: ["一緒に盛り上がってくださった皆さん、本当に", word, "ございました。"] },
              ],
        });
      }
      return { status: 200, body: buildRecapPayload(qp, empty) };
    }

    // ---------- Admin Endpoints ----------
    if (path === "/api/health" || path === "/api/health/status") {
      return ok({
        status: "healthy",
        startup_state: "READY",
        ready: true,
        uptime_sec: 86420,
        version: "sha-7d21d4d",
        git_sha: "7d21d4d3087afcb8be4d20edd05d6915274d86fd",
      });
    }
    if (path === "/api/status") {
      return { status: 200, body: buildAdminStatus(empty) };
    }
    if (path === "/api/config") {
      if (m === "PUT") {
        state.config = { ...(body as Record<string, unknown>) };
        delete (state.config as Record<string, unknown>).expected_revision;
        state.revision = `proto-rev-${Date.now().toString(16).slice(-8)}`;
        return ok({ revision: state.revision });
      }
      return ok({
        config: state.config,
        revision: state.revision,
        cred_status: { nogi_main: { has_token: true }, saku_main: { has_token: true, has_cookie: true }, hina_main: { has_token: true } },
        qq_bot_status: [{ name: "主群官方机器人", connected: true }],
        env_status: { GEMINI_API_KEY: true, OPENAI_API_KEY: true },
        can_restart: true,
        can_poll: true,
        can_test_push: true,
      });
    }
    if (path === "/api/config/commit") {
      if (body.config && typeof body.config === "object") {
        state.config = body.config as Record<string, unknown>;
      }
      state.revision = `proto-rev-${Date.now().toString(16).slice(-8)}`;
      return ok({
        revision: state.revision,
        updated: Object.keys((body.secret_updates as Record<string, string>) || {}),
        cred_status: { nogi_main: { has_token: true } },
        env_status: { GEMINI_API_KEY: true, OPENAI_API_KEY: true },
      });
    }
    if (path === "/api/config/history") {
      const name = qp.get("name");
      if (name) {
        return ok({ name, content: JSON.stringify(state.config, null, 2), config: state.config });
      }
      return ok({
        history: empty ? [] : [
          { name: "config-20261229-0930.json", mtime: "2026-12-29 09:30:12", size: 8420 },
          { name: "config-20261228-2115.json", mtime: "2026-12-28 21:15:04", size: 8290 },
        ],
      });
    }
    if (path === "/api/config/reveal") {
      return ok({ config: state.config });
    }
    if (path === "/api/config/restore") {
      state.revision = `proto-rev-${Date.now().toString(16).slice(-8)}`;
      return ok({ revision: state.revision, restored: String(body.name || "latest") });
    }
    if (path === "/api/secrets") {
      return ok({ revision: state.revision, updated: Object.keys((body.updates as Record<string, unknown>) || body || {}) });
    }
    if (path === "/api/accounts/smart_parse") {
      return ok({ parsed: { access_token: "proto_token_demo_xxxx", device_id: "PROTO-DEV-01" }, message: "已从片段识别 Token（原型模拟）" });
    }
    if (path === "/api/accounts/verify") {
      return ok({ msg: "账号凭证有效，已连接官方接口（原型模拟）" });
    }
    if (path === "/api/members") {
      return ok({ members: empty ? [] : MOCK_MEMBERS.map((mm) => ({ id: mm.name, name: mm.name, display: mm.display, group: mm.group })) });
    }
    if (path === "/api/subscriptions") {
      return ok({ subscriptions: empty ? [] : [{ account: "nogi_main", member: "冨里奈央", status: "active" }, { account: "nogi_main", member: "井上和", status: "active" }] });
    }
    if (path === "/api/subscriptions/sync") {
      return ok({ synced: 4, message: "订阅列表同步成功（原型模拟）" });
    }
    if (path === "/api/social/ig_session" || path === "/api/social/ig_session/check") {
      return ok({ configured: true, valid: true, username: "proto_watcher", message: "IG Session 有效（原型模拟）" });
    }
    if (path === "/api/social/ig_session/clear") {
      return ok({ revision: state.revision, message: "已清除 IG Session（原型模拟）" });
    }
    if (path === "/api/social/parse_post") {
      return ok({
        platform: "instagram",
        author: "冨里奈央",
        url: String(body.url || "https://www.instagram.com/p/demo"),
        published_at: "2026-12-29T07:30:00+09:00",
        text: "冬のお散歩写真です。",
        translation: "冬日散步拍摄的照片。",
        media: [{ type: "image", url: MOCK_GALLERY_PHOTOS[0].url }],
      });
    }
    if (path === "/api/social/manual_push") {
      return ok({ delivered: 2, failed: 0, message: "已模拟推送至 2 个目标通道" });
    }
    if (path === "/api/onebot/login_qr/status") {
      return ok({ enabled: true, available: true, has_qr: true, last_updated: "2026-12-29T09:50:00Z", status: "ready" });
    }
    if (path === "/api/onebot/login_qr/snapshot") {
      return { status: 200, blob: new Blob([makeQrSvg()], { type: "image/svg+xml" }), contentType: "image/svg+xml" };
    }
    if (path === "/api/qq_openid/status") {
      return ok({ capturing: false, captured: [], count: 0 });
    }
    if (path.startsWith("/api/qq_openid/")) {
      return ok({ capturing: path.endsWith("start") });
    }
    if (path === "/api/test_push") {
      return ok({ message: "测试推送已送达（原型模拟）" });
    }
    if (path === "/api/poll") {
      return ok({ message: "已触发立即巡查（原型模拟）" });
    }
    if (path === "/api/reload") {
      return ok({ message: "配置热重载完成（原型模拟）" });
    }
    if (path === "/api/restart") {
      return ok({ message: "服务正在优雅重启（原型模拟）" });
    }
    if (path === "/api/proxy/test") {
      return ok({ latency_ms: 142, ip: "203.0.113.10", message: "代理连通正常（原型模拟）" });
    }
    if (path === "/api/route-diagnostics") {
      const diagnostics = empty
        ? []
        : [
            { member: "冨里奈央", account: "nogi_main", has_issue: false, route_summary: { status: "ok", count: 2 }, routes: [{ name: "三团综合交流群", protocol: "ONEBOT_V11", health_state: "healthy" }] },
            { member: "山下瞳月", account: "saku_main", has_issue: true, route_summary: { status: "no_applicable_route", count: 0 }, routes: [] },
          ];
      return ok({ diagnostics, summary: { total: diagnostics.length, issues: empty ? 0 : 1 } });
    }
    if (path === "/api/member-delivery/intents") {
      return ok({ intents: empty ? [] : [{ member: "山下瞳月", mode: "default", note: "尚未命中任何活跃通道" }] });
    }
    if (path === "/api/member-delivery/resolve") {
      return ok({ message: "投递意图已更新（原型模拟）" });
    }
    if (path === "/api/ai/presets") {
      return ok({
        presets: [
          { id: "gemini", name: "Google Gemini", default_protocol: "gemini_native", default_base_url: "https://generativelanguage.googleapis.com", default_models_path: "/v1beta/models", supports_vision: true, supports_audio: true },
          { id: "openai", name: "OpenAI 兼容", default_protocol: "openai_chat", default_base_url: "https://api.openai.com/v1", default_models_path: "/models", supports_vision: true },
        ],
      });
    }
    if (path === "/api/ai/providers/models") {
      return ok({
        models: [
          { id: "gemini-2.5-flash", display_name: "Gemini 2.5 Flash" },
          { id: "gemini-2.5-pro", display_name: "Gemini 2.5 Pro" },
          { id: "gpt-4.1-mini", display_name: "GPT-4.1 Mini" },
        ],
        total_raw: 3,
      });
    }
    if (path === "/api/ai/providers/test") {
      return ok({ latency_ms: 286, model: String(body.model || "gemini-2.5-flash"), message: "连通成功（原型模拟 286ms）" });
    }
    if (path === "/api/archive/tasks") {
      return ok({ tasks: empty ? [] : state.archiveTasks });
    }
    if (path.startsWith("/api/archive/tasks/") && path.endsWith("/retry")) {
      const id = Number(path.split("/")[4]);
      const t = state.archiveTasks.find((x) => x.id === id);
      if (t) {
        t.status = "running";
        t.message = "已重新入队（原型模拟）";
      }
      return ok({ task: t });
    }
    if (path.startsWith("/api/archive/tasks/")) {
      const id = Number(path.split("/")[4]);
      const t = state.archiveTasks.find((x) => x.id === id) ?? state.archiveTasks[0];
      return ok({ task: t, detail: t });
    }
    if (path === "/api/archive/messages/backfill" || path.startsWith("/api/archive/blogs/archive_")) {
      const next = { id: 100 + state.archiveTasks.length + 1, kind: path.includes("messages") ? "messages_backfill" : "blogs_group", status: "running", target: String(body.member || body.group || "all"), progress: 12, total: 50, done: 6, failed: 0, created_at: new Date().toISOString(), updated_at: new Date().toISOString(), message: "任务已创建（原型模拟）" };
      state.archiveTasks.unshift(next);
      return ok({ task: next });
    }
    if (path === "/api/archive/integrity") {
      return ok({ checked_at: "2026-12-29T08:00:00Z", status: empty ? "unknown" : "warning", missing_media: empty ? 0 : 3, broken_rows: empty ? 0 : 1, total_checked: empty ? 0 : 1383 });
    }
    if (path === "/api/archive/integrity/check") {
      return ok({ message: "完整性自检任务已启动（原型模拟）" });
    }
    if (path === "/api/system/storage") {
      return { status: 200, body: buildStoragePayload(empty) };
    }
    if (path === "/api/system/storage/clean") {
      return ok({ freed_human: "420 MB", message: "清理完成（原型模拟）" });
    }
    if (path === "/api/archive/blogs/local_images_summary") {
      return ok({ total_files: empty ? 0 : 3190, total_human: empty ? "0 B" : "3.17 GB" });
    }
    if (path === "/api/archive/blogs/purge_local_images") {
      return ok({ deleted_files: 120, freed_human: "180 MB" });
    }
    if (path === "/api/security/overview") {
      return { status: 200, body: buildSecurityOverview(empty) };
    }
    if (path === "/api/security/visitors") {
      const items = empty
        ? []
        : [
            { id: 1, ts: 1767001200, ip: "192.168.22.18", geo: "LAN", actor: "admin", module: "home", path: "/archive", status: 200, method: "GET", bytes: 42100, ua: "Chrome/132" },
            { id: 2, ts: 1767000900, ip: "198.51.100.12", geo: "JP", actor: "viewer_demo", module: "gallery", path: "/api/archive/gallery", status: 200, method: "GET", bytes: 18400, ua: "Safari/18" },
            { id: 3, ts: 1767000600, ip: "198.51.100.77", geo: "US", actor: "", module: "other", path: "/.env", status: 403, method: "GET", bytes: 128, ua: "curl/8.5", blocked_reason: "waf_probe" },
          ];
      return ok({ total: items.length, page: 1, limit: 25, items });
    }
    if (path === "/api/security/rules") {
      if (m === "POST") {
        const rule = {
          id: state.securityRules.length + 1,
          action: body.action || "block",
          target: body.target || "203.0.113.99",
          remark: body.remark || "原型新增规则",
          created_at: Math.floor(Date.now() / 1000),
          expires_at: null,
          created_by: "admin",
        };
        state.securityRules.unshift(rule);
        return ok({ rule });
      }
      return ok({ rules: empty ? [] : state.securityRules });
    }
    if (path.startsWith("/api/security/rules/") && m === "DELETE") {
      const id = Number(path.split("/").pop());
      state.securityRules = state.securityRules.filter((r) => r.id !== id);
      return ok({});
    }
    if (path === "/api/security/bans") {
      return ok({ bans: empty ? [] : state.securityBans });
    }
    if (path.startsWith("/api/security/bans/") && m === "DELETE") {
      const ip = decodeURIComponent(path.replace("/api/security/bans/", ""));
      state.securityBans = state.securityBans.filter((b) => b.ip !== ip);
      return ok({});
    }
    if (path === "/api/security/ip-diagnostic") {
      return ok({
        client_ip: "192.168.22.18",
        peer_ip: "127.0.0.1",
        trusted: true,
        headers: { "X-Forwarded-For": "192.168.22.18", "X-Real-IP": "192.168.22.18" },
        recommendation: "当前反向代理可信配置正常",
      });
    }
    if (path === "/api/users") {
      if (m === "POST") {
        const uname = String(body.username || "").trim();
        if (uname && !state.users.some((u) => u.username === uname)) {
          state.users.push({ username: uname, role: body.role || "viewer", created_at: new Date().toISOString(), capabilities: [] });
        }
        return ok({ message: "用户操作已保存（原型模拟）" });
      }
      return ok({ users: empty ? [] : state.users });
    }
    if (path === "/api/logs") {
      const source = qp.get("source") || "live";
      const entries = empty
        ? []
        : source === "issues"
          ? MOCK_INITIAL_LOGS.filter((e) => e.level === "ERROR" || e.level === "WARN")
          : MOCK_INITIAL_LOGS;
      return ok({
        source,
        entries,
        lines: entries.map((e) => `[${e.ts}] [${e.level}] ${e.text}`),
        stats: {
          total: entries.length,
          error: entries.filter((e) => e.level === "ERROR").length,
          warn: entries.filter((e) => e.level === "WARN").length,
          info: entries.filter((e) => e.level === "INFO").length,
          debug: 0,
          buffered: entries.length,
          issues_buffered: entries.filter((e) => e.level === "ERROR" || e.level === "WARN").length,
        },
        next_seq: state.logSeq,
      });
    }

    return ok({ _mock_unmatched: path });
  };
}

class MockEventSource {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 2;
  readonly CONNECTING = 0;
  readonly OPEN = 1;
  readonly CLOSED = 2;
  readonly withCredentials = false;
  url: string;
  readyState = 1;
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  private listeners = new Map<string, Set<EventListenerOrEventListenerObject>>();
  private timer: number | null = null;

  constructor(url: string) {
    this.url = url;
    window.setTimeout(() => {
      if (this.readyState === 2) return;
      this.dispatch("open", new Event("open"));
      for (const entry of MOCK_INITIAL_LOGS) {
        this.emitEntry(entry);
      }
    }, 80);

    this.timer = window.setInterval(() => {
      if (this.readyState === 2) return;
      runtimeState.logSeq += 1;
      const now = new Date();
      const ts = now.toTimeString().slice(0, 8);
      this.emitEntry({
        seq: runtimeState.logSeq,
        ts,
        level: runtimeState.logSeq % 5 === 0 ? "WARN" : "INFO",
        text:
          runtimeState.logSeq % 5 === 0
            ? "原型 SSE 心跳：模拟上游接口响应稍慢（1.8s）"
            : "原型 SSE 心跳：实时巡查正常，未发现新异常",
      });
    }, 4000);
  }

  private emitEntry(entry: Record<string, unknown>) {
    const ev = new MessageEvent("message", { data: JSON.stringify(entry) });
    this.dispatch("message", ev);
  }

  private dispatch(type: string, ev: Event) {
    if (type === "open" && this.onopen) this.onopen(ev);
    if (type === "message" && this.onmessage) this.onmessage(ev as MessageEvent);
    if (type === "error" && this.onerror) this.onerror(ev);
    const set = this.listeners.get(type);
    if (!set) return;
    set.forEach((cb) => {
      if (typeof cb === "function") cb(ev);
      else cb.handleEvent(ev);
    });
  }

  addEventListener(type: string, listener: EventListenerOrEventListenerObject) {
    let set = this.listeners.get(type);
    if (!set) {
      set = new Set();
      this.listeners.set(type, set);
    }
    set.add(listener);
  }

  removeEventListener(type: string, listener: EventListenerOrEventListenerObject) {
    this.listeners.get(type)?.delete(listener);
  }

  dispatchEvent(event: Event): boolean {
    this.dispatch(event.type, event);
    return true;
  }

  close() {
    this.readyState = 2;
    if (this.timer !== null) {
      window.clearInterval(this.timer);
      this.timer = null;
    }
  }
}

export function installPrototypeMocks(): void {
  if (installed || typeof window === "undefined") return;
  installed = true;

  try {
    const sc = window.sessionStorage.getItem(KEY_SCENARIO);
    if (isValidScenario(sc)) runtimeScenario = sc;
    const rl = window.sessionStorage.getItem(KEY_ROLE);
    if (isValidRole(rl)) runtimeState.role = rl;
  } catch {
    // ignore
  }

  originalFetch = window.fetch.bind(window);
  originalEventSource = window.EventSource;

  window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const urlStr = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    let isApi = false;
    try {
      const u = new URL(urlStr, window.location.origin);
      isApi = u.origin === window.location.origin && u.pathname.startsWith("/api/");
    } catch {
      isApi = urlStr.startsWith("/api/");
    }

    if (!isApi) {
      return originalFetch!(input, init);
    }

    if (runtimeScenario === "loading") {
      await new Promise((r) => window.setTimeout(r, 1400));
    } else {
      await new Promise((r) => window.setTimeout(r, 60));
    }

    const handler = createMockApiHandler({ state: runtimeState, scenario: runtimeScenario });
    const method = init?.method || (input instanceof Request ? input.method : "GET");
    const result = handler(urlStr, method, init?.body);

    if (result.blob) {
      return new Response(result.blob, {
        status: result.status,
        headers: { "Content-Type": result.contentType || "application/octet-stream" },
      });
    }
    return new Response(JSON.stringify(result.body ?? {}), {
      status: result.status,
      headers: { "Content-Type": "application/json" },
    });
  };

  const PatchedEventSource = function (
    url: string | URL,
    eventSourceInitDict?: EventSourceInit,
  ): EventSource {
    const str = url.toString();
    if (str.startsWith("/api/logs/stream") || str.includes("/api/logs/stream")) {
      return new MockEventSource(str) as unknown as EventSource;
    }
    if (originalEventSource) {
      return new originalEventSource(url, eventSourceInitDict);
    }
    return new MockEventSource(str) as unknown as EventSource;
  } as unknown as typeof EventSource;

  Object.assign(PatchedEventSource, {
    CONNECTING: 0,
    OPEN: 1,
    CLOSED: 2,
  });

  window.EventSource = PatchedEventSource;
}
