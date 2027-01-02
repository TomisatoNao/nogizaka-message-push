// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { mountSakamichiEngine } from "@/skins/sakamichi/sakamichiEngine.js";
import { useSkinStore } from "@/core/stores/skin";

const here = dirname(fileURLToPath(import.meta.url));
const readSrc = (rel: string): string => readFileSync(resolve(here, rel), "utf-8");

const sakamichiCss = readSrc("../sakamichi/styles/sakamichi.css");
const sakamichiEngineSrc = readSrc("../sakamichi/sakamichiEngine.js");
const archiveShellVue = readSrc("../sakamichi/SakamichiArchiveShell.vue");
const skinSlotVue = readSrc("../SkinSlot.vue");
const adminViewVue = readSrc("../../views/AdminView.vue");
const recapViewVue = readSrc("../../views/RecapView.vue");

function buildMinimalArchiveDom() {
  document.body.innerHTML = `
    <div class="sakamichi-skin-root">
      <nav class="topnav">
        <button class="nav-item" data-nav="home">首页</button>
        <button class="nav-item" data-nav="messages">消息</button>
        <button class="nav-item" data-nav="blogs">博客</button>
        <button class="nav-item" data-nav="gallery">相册</button>
        <button class="nav-item hidden" id="navLettersDesktop" data-nav="letters">信件</button>
      </nav>
      <a id="adminBtn" class="hidden"></a>
      <a id="loginBtn" class="hidden"></a>
      <main id="appMain" class="container"></main>
      <div id="appToast" class="hidden"></div>
      <div id="blogModal" class="hidden">
        <div id="bmReadProgress"><div id="bmReadProgressFill"></div></div>
        <div id="bmMeta"></div>
        <div id="bmTitleJp" class="hidden"></div>
        <h2 id="bmTitle"></h2>
        <div id="bmBody"></div>
        <button id="bmFuriganaBtn"><span>振假名</span></button>
      </div>
      <div id="lightbox" class="hidden">
        <img id="lbImg" src="" />
        <span id="lbHdBadge" class="hidden"></span>
        <span id="lbCount" class="hidden"></span>
        <span id="lbArchiveId" class="hidden"></span>
        <div id="lbCaption"></div>
        <button id="lbSourceBtn" class="hidden"></button>
        <div id="lbFilmstrip" class="hidden"></div>
      </div>
      <div id="calModal" class="hidden"></div>
      <div id="searchModal" class="hidden"></div>
      <div id="confirmModal" class="hidden"></div>
    </div>
  `;
}

async function flushPromises(ticks = 6) {
  for (let i = 0; i < ticks; i += 1) {
    await new Promise((r) => setTimeout(r, 0));
  }
}

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Frontend skeleton & lazy-load fixes", () => {
  let unmount: (() => void) | null = null;
  let origIO: typeof globalThis.IntersectionObserver | undefined;

  beforeEach(() => {
    setActivePinia(createPinia());
    window.localStorage.clear();
    window.sessionStorage.clear();
    window.history.replaceState({}, "", "/archive?section=messages");
    buildMinimalArchiveDom();
    origIO = globalThis.IntersectionObserver;
    // @ts-expect-error -- stub IntersectionObserver for deterministic happy-dom tests
    globalThis.IntersectionObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
    window.scrollTo = vi.fn();
  });

  afterEach(() => {
    if (unmount) {
      unmount();
      unmount = null;
    }
    vi.restoreAllMocks();
    if (origIO) globalThis.IntersectionObserver = origIO;
    else delete (globalThis as { IntersectionObserver?: unknown }).IntersectionObserver;
  });

  it("appends message pages incrementally without rebuilding existing cards or pausing playing audio, and retries failed page without skipping", async () => {
    let failPage2Once = true;
    const requestedPages: number[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.startsWith("/api/archive/members")) {
        return jsonResponse({
          members: [{ name: "TestMember", display: "Test Member", group: "nogizaka", count: 60 }],
        });
      }
      if (url.startsWith("/api/archive/months")) {
        return jsonResponse({ months: [{ ym: "2026-12", count: 60 }] });
      }
      if (url.startsWith("/api/archive/calendar")) {
        return jsonResponse({ days: { "2026-12-20": 2, "2026-12-19": 1 } });
      }
      if (url.startsWith("/api/archive/messages")) {
        const u = new URL(url, "http://localhost");
        const page = Number(u.searchParams.get("page") || "1");
        requestedPages.push(page);
        if (page === 1) {
          return jsonResponse({
            ok: true,
            page: 1,
            total_pages: 3,
            messages: [
              {
                id: "m1",
                type: "voice",
                text: "voice message",
                published_at: "2026-12-20T10:00:00",
                media_url: "/api/archive/media/TestMember/v1.m4a",
                group: "nogizaka",
              },
              {
                id: "m2",
                type: "picture",
                text: "photo message",
                published_at: "2026-12-20T09:00:00",
                media_url: "/api/archive/media/TestMember/p1.jpg",
                w: 800,
                h: 1200,
                group: "nogizaka",
              },
              {
                id: "m3",
                type: "video",
                text: "video message",
                published_at: "2026-12-20T08:00:00",
                media_url: "/api/archive/media/TestMember/vid1.mp4",
                group: "nogizaka",
              },
            ],
          });
        }
        if (page === 2 && failPage2Once) {
          failPage2Once = false;
          return jsonResponse({ error: "temporary failure" }, 500);
        }
        return jsonResponse({
          ok: true,
          page,
          total_pages: 3,
          messages: [
            {
              id: `m-p${page}`,
              type: "text",
              text: `page ${page} message`,
              published_at: page === 2 ? "2026-12-19T12:00:00" : "2026-12-19T10:00:00",
              group: "nogizaka",
            },
          ],
        });
      }
      return jsonResponse({ ok: true });
    });

    unmount = mountSakamichiEngine(
      { triSlash: "", heroCards: "" },
      { initialAuth: { user: { username: "admin", role: "admin" } as never, auth_enabled: true, capabilities: [], isAdmin: true } },
    );
    await flushPromises();

    // Media preload contracts on rendered cards
    const audio = document.querySelector(".msg-list audio") as HTMLAudioElement | null;
    const video = document.querySelector(".msg-list video") as HTMLVideoElement | null;
    const photoStage = document.querySelector(".msg-photo-stage") as HTMLElement | null;
    const photoImg = document.querySelector("[data-msg-img]") as HTMLImageElement | null;
    expect(audio?.getAttribute("preload")).toBe("none");
    expect(video?.getAttribute("preload")).toBe("none");
    expect(video?.getAttribute("data-lazy-video")).toBe("1");
    expect(photoStage?.classList.contains("is-loading")).toBe(true);
    expect(photoStage?.getAttribute("style")).toContain("aspect-ratio:800/1200");

    // Firing image load clears loading placeholder and inline aspect-ratio
    photoImg?.dispatchEvent(new Event("load"));
    expect(photoImg?.classList.contains("is-loaded")).toBe(true);
    expect(photoStage?.classList.contains("is-loading")).toBe(false);
    expect(photoStage?.style.aspectRatio).toBe("");

    // Keep reference to original card & mock pause spy on audio
    const firstCard = document.querySelector('[data-msgid="m1"]');
    const pauseSpy = vi.fn();
    Object.defineProperty(audio!, "paused", { value: false, configurable: true });
    audio!.pause = pauseSpy;

    // Trigger page 2 load -> fails once, must keep page 1 cards & offer retry
    const moreBtn = document.getElementById("msgMoreBtn") as HTMLButtonElement;
    moreBtn.click();
    await flushPromises();
    expect(document.querySelector('[data-msgid="m1"]')).toBe(firstCard);
    expect(moreBtn.textContent).toContain("重试");
    expect(document.getElementById("appToast")?.textContent).toContain("重试");

    // Retry must request page 2 again (not skip to page 3)
    moreBtn.click();
    await flushPromises();
    expect(requestedPages).toEqual([1, 2, 2]);
    expect(document.querySelector('[data-msgid="m1"]')).toBe(firstCard);
    expect(document.querySelector('[data-msgid="m-p2"]')).not.toBeNull();
    expect(pauseSpy).not.toHaveBeenCalled();
    expect(moreBtn.textContent).toBe("加载更多消息");
  });

  it("keeps gallery items intact and retries the same page after a load-more failure", async () => {
    window.history.replaceState({}, "", "/archive?section=gallery");
    let failPage2Once = true;
    const requestedPages: number[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.startsWith("/api/archive/gallery_members")) return jsonResponse({ members: [] });
      if (url.startsWith("/api/archive/gallery_years")) return jsonResponse({ years: [] });
      if (url.startsWith("/api/archive/gallery")) {
        const u = new URL(url, "http://localhost");
        const page = Number(u.searchParams.get("page") || "1");
        requestedPages.push(page);
        if (page === 2 && failPage2Once) {
          failPage2Once = false;
          return jsonResponse({ error: "boom" }, 500);
        }
        return jsonResponse({
          has_more: page < 3,
          photos: [
            {
              id: `g-${page}`,
              source: "message",
              group: "nogizaka",
              url: `/api/archive/media/M/p${page}.jpg`,
              thumb_url: `/api/archive/media/M/p${page}.jpg?thumb=1`,
              member_name: "M",
              published_at: "2026-12-20",
              w: 600,
              h: 800,
            },
          ],
        });
      }
      return jsonResponse({ ok: true });
    });

    unmount = mountSakamichiEngine(
      { triSlash: "", heroCards: "" },
      { initialAuth: { user: null, auth_enabled: false, capabilities: [], isAdmin: true } },
    );
    await flushPromises();

    const firstGalCard = document.querySelector("[data-gidx='0']");
    expect(firstGalCard).not.toBeNull();
    const galMoreBtn = document.getElementById("galMoreBtn") as HTMLButtonElement;
    galMoreBtn.click();
    await flushPromises();

    expect(document.querySelector("[data-gidx='0']")).toBe(firstGalCard);
    expect(galMoreBtn.textContent).toContain("重试");

    galMoreBtn.click();
    await flushPromises();
    expect(requestedPages).toEqual([1, 2, 2]);
    expect(document.querySelector("[data-gidx='0']")).toBe(firstGalCard);
    expect(document.querySelector("[data-gidx='1']")).not.toBeNull();
    expect(galMoreBtn.textContent).toBe("加载更多写真");
  });

  it("prefers local letter media ?thumb=1 over expired remote thumbnail_url on cards and lightbox", async () => {
    window.history.replaceState({}, "", "/archive?section=letters");
    const localMedia = "/api/archive/media/冨里奈央/letters/test.jpg";
    const expiredCloudFront = "https://djznowbmqickg.cloudfront.net/private/letters/thumbnails/expired.jpg";
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.startsWith("/api/archive/members")) {
        return jsonResponse({
          members: [{ name: "冨里奈央", display: "冨里 奈央", group: "nogizaka", count: 1, letters_total: 1 }],
        });
      }
      if (url.startsWith("/api/archive/letters")) {
        return jsonResponse({
          ok: true,
          letters: [
            {
              id: "lt-1",
              member_name: "冨里 奈央",
              text: "测试信件",
              created_at: "2026-10-20T02:33:46Z",
              media_url: localMedia,
              thumbnail_url: expiredCloudFront,
            },
          ],
        });
      }
      return jsonResponse({ ok: true });
    });

    unmount = mountSakamichiEngine(
      { triSlash: "", heroCards: "" },
      { initialAuth: { user: { username: "admin", role: "admin" } as never, auth_enabled: true, capabilities: [], isAdmin: true } },
    );
    await flushPromises();

    const cardImg = document.querySelector(".letter-img-wrap img") as HTMLImageElement | null;
    expect(cardImg).not.toBeNull();
    expect(cardImg?.getAttribute("src")).toBe(`${localMedia}?thumb=1`);
    expect(cardImg?.getAttribute("src")).not.toContain("cloudfront.net");

    const wrap = document.querySelector(".letter-img-wrap") as HTMLElement | null;
    wrap?.click();
    await flushPromises(2);

    const lbImg = document.getElementById("lbImg") as HTMLImageElement | null;
    expect(lbImg?.getAttribute("src")).toBe(`${localMedia}?thumb=1`);
    expect(lbImg?.getAttribute("src")).not.toContain("cloudfront.net");
  });

  it("deduplicates concurrent loadServerThemes calls in skin store", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({
        ok: true,
        active_theme: "sakamichi",
        themes: [{ id: "sakamichi", name: "坂道时光归档", author: "Official", version: "v2", type: "builtin", builtin: true }],
      }),
    );
    const store = useSkinStore();
    await Promise.all([store.loadServerThemes(), store.loadServerThemes(), store.loadServerThemes()]);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });

  it("enforces reduced-motion, responsive shell skeleton, RecapView skeleton, and async component fallbacks", () => {
    expect(sakamichiCss).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*?\.sk-box/);
    expect(sakamichiCss).toMatch(/@media \(prefers-reduced-motion: reduce\)[\s\S]*?\.msg-photo-stage\.is-loading/);
    expect(sakamichiCss).toContain('html[data-skin="sakamichi"] .msg-photo-stage.is-loading');
    expect(sakamichiCss).toContain('html[data-skin="sakamichi"] .sk-hero');
    expect(sakamichiCss).toContain('html[data-skin="sakamichi"] .load-more-wrap .btn-primary.is-loading');

    expect(archiveShellVue).toContain("sk-card-shell sk-hero");
    expect(archiveShellVue).toContain("v-else-if=\"initialSection === 'gallery'\"");
    expect(archiveShellVue).toContain("sk-list-stack");

    expect(skinSlotVue).toContain("preloadSkinSlots");
    expect(skinSlotVue).toContain("loadingComponent: props.name === \"ArchiveBody\" ? undefined : AsyncLoadingSkeleton");
    expect(skinSlotVue).toContain("errorComponent: AsyncLoadError");

    expect(adminViewVue).toContain("function lazyAdminPanel(loader: AsyncComponentLoader)");
    expect(adminViewVue).toContain("loadingComponent: AsyncLoadingSkeleton");
    expect(adminViewVue).toContain("errorComponent: AsyncLoadError");
    expect(adminViewVue).toMatch(/SubFilterModal = defineAsyncComponent\(\{[\s\S]*?errorComponent: AsyncLoadError,[\s\S]*?\}\);/);
    expect(adminViewVue).not.toMatch(/SubFilterModal = defineAsyncComponent\(\{[\s\S]*?loadingComponent/);

    expect(recapViewVue).toContain('v-else-if="loading" class="contents" role="status" aria-busy="true" aria-label="正在生成回顾"');
    const rpSkIdx = recapViewVue.indexOf(".rp-sk {");
    const rpReduceIdx = recapViewVue.indexOf("@media (prefers-reduced-motion: reduce)");
    expect(rpSkIdx).toBeGreaterThan(-1);
    expect(rpReduceIdx).toBeGreaterThan(rpSkIdx);
    expect(recapViewVue.slice(rpReduceIdx)).toContain(".rp-sk");
  });
});
