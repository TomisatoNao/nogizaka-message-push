// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it } from "vitest";
// @ts-expect-error -- Plain ESM JS module without bundled .d.ts
import { getJstMmdd, isMemberBirthdayToday, normalizeBirthdayKey } from "../sakamichi/sakamichiBirthdays.js";

const here = dirname(fileURLToPath(import.meta.url));
const shellSource: string = readFileSync(resolve(here, "../sakamichi/SakamichiArchiveShell.vue"), "utf-8");
const adminShellSource: string = readFileSync(resolve(here, "../sakamichi/SakamichiAdminShell.vue"), "utf-8");
const engineSource: string = readFileSync(resolve(here, "../sakamichi/sakamichiEngine.js"), "utf-8");
const archiveCssSource: string = readFileSync(resolve(here, "../sakamichi/styles/sakamichi.css"), "utf-8").replace(/\r\n/g, "\n");
const adminCssSource: string = readFileSync(resolve(here, "../sakamichi/styles/sakamichi-admin.css"), "utf-8");
const loginVueSource: string = readFileSync(resolve(here, "../../views/LoginView.vue"), "utf-8");

describe("sakamichiBirthdays", () => {
  afterEach(() => {
    delete (globalThis as { window?: { __SAKAMICHI_TEST_MMDD__?: string } }).window?.__SAKAMICHI_TEST_MMDD__;
  });

  it("normalizes member names across spaces, full-width spaces, and underscores", () => {
    expect(normalizeBirthdayKey("冨里_奈央")).toBe("冨里奈央");
    expect(normalizeBirthdayKey("小坂　菜緒")).toBe("小坂菜緒");
    expect(normalizeBirthdayKey("賀喜 遥香")).toBe("賀喜遥香");
  });

  it("matches JST MM-DD and honors __SAKAMICHI_TEST_MMDD__ override", () => {
    const g = globalThis as { window?: { __SAKAMICHI_TEST_MMDD__?: string } };
    if (g.window) {
      g.window.__SAKAMICHI_TEST_MMDD__ = "09-18";
      expect(getJstMmdd()).toBe("09-18");
      expect(isMemberBirthdayToday("冨里_奈央")).toBe(true);
      expect(isMemberBirthdayToday("小坂_菜緒")).toBe(false);
    } else {
      // UTC 2026-09-17 16:00 = JST 2026-09-18 01:00
      const dt = new Date("2026-09-17T16:00:00Z");
      expect(getJstMmdd(dt)).toBe("09-18");
      expect(isMemberBirthdayToday("冨里_奈央", dt)).toBe(true);
      expect(isMemberBirthdayToday("小坂_菜緒", dt)).toBe(false);
    }
  });
});

describe("Selective De-AI visual polish with preserved group colors", () => {
  it("removes decorative orbs, rainbow bar, and frosted blur from LoginView", () => {
    expect(loginVueSource).not.toContain("sk-auth-accent-bar");
    expect(loginVueSource).not.toContain("radial-gradient(");
    expect(loginVueSource).not.toContain("backdrop-filter: blur(");
    expect(loginVueSource).not.toContain("-webkit-background-clip: text");
    expect(loginVueSource).not.toContain("0 8px 20px rgba(124, 73, 166, 0.26)");
    expect(loginVueSource).toContain("id=\"loginUsername\"");
    expect(loginVueSource).toContain("id=\"loginPassword\"");
  });

  it("removes radial orb washes from Admin hero and dark shell", () => {
    expect(adminCssSource).not.toContain("radial-gradient(");
    expect(adminCssSource).toContain("background: var(--skin-surface);");
  });

  it("removes top-page aura orbs while preserving group --accent switches and blog/message colors", () => {
    expect(archiveCssSource).toContain("--hero-bg: var(--surface);");
    expect(archiveCssSource).not.toContain("/* Ambient Group Aura Canvas Washes */");
    expect(archiveCssSource).toContain('html[data-skin="sakamichi"][data-aura="nogizaka"] {\n  --accent: #6c46a8;');
    expect(archiveCssSource).toContain('html[data-skin="sakamichi"][data-aura="sakurazaka"] {\n  --accent: #c94e82;');
    expect(archiveCssSource).toContain('html[data-skin="sakamichi"][data-aura="hinatazaka"] {\n  --accent: #1d87c4;');
    expect(archiveCssSource).toContain('.blog-read-progress[data-group="nogizaka"] .blog-read-progress-fill');
    expect(archiveCssSource).toContain('.blog-read-progress[data-group="sakurazaka"] .blog-read-progress-fill');
    expect(archiveCssSource).toContain('.blog-read-progress[data-group="hinatazaka"] .blog-read-progress-fill');
    expect(archiveCssSource).not.toContain("linear-gradient(90deg, var(--accent), color-mix(in srgb, var(--accent) 55%, #7dd3fc))");
  });
});

describe("Living UI delights hooks & shell contracts", () => {
  it("preserves shell IDs and adds new living UI containers", () => {
    for (const id of [
      "topNavDesktop",
      "topNavMobile",
      "footerColophon",
      "miniTurntableBar",
      "birthdayPetalCanvas",
      "lbFlipScene",
      "lbFlipBtn",
      "lbFlipBackBtn",
      "lbBackMember",
      "lbBackJp",
      "lbBackZh",
      "lbSourceBtn",
      "lbPager",
      "lbBarPrev",
      "lbBarNext",
    ]) {
      expect(shellSource).toContain(`id="${id}"`);
    }
    expect(shellSource).toContain("tri-slash-svg");
    expect(shellSource).toContain("nav-spring-line");
  });

  it("wires living delights in sakamichiEngine", () => {
    expect(engineSource).toContain("syncNavSpringLine");
    expect(engineSource).toContain("syncSpringCapsule");
    expect(engineSource).toContain("/api/archive/on_this_day");
    expect(engineSource).toContain("/api/archive/random");
    expect(engineSource).toContain("is-burst-follow");
    expect(engineSource).toContain("msg-fav-ribbon");
    expect(engineSource).toContain("voice-tonearm");
    expect(engineSource).toContain("voice-pin-btn");
    expect(engineSource).toContain("tl-tier-high");
    expect(engineSource).toContain("msgBdayBtn");
    expect(engineSource).toContain("setLightboxFlipped");
    expect(engineSource).toContain("onThisDayExpanded: false");
    expect(engineSource).toContain("syncLightboxCardSize");
    expect(engineSource).toContain("resolveItemGroupKey");
    expect(engineSource).toContain("hero-sleeve-desk");
    expect(engineSource).toContain("heroFolioLabel");
    expect(engineSource).toContain("hero-sleeve-tab");
    expect(engineSource).toContain("activateHeroSleeve");
    expect(engineSource).toContain("is-drawing");
    expect(archiveCssSource).toContain("border-radius: 16px;");
    expect(archiveCssSource).toContain(".filter-chip-strip-5 .spring-pill-bg");
    expect(archiveCssSource).toContain(".hero-sleeve-desk");
    expect(archiveCssSource).toContain("heroSleeveDrawIn");
    expect(archiveCssSource).toContain("object-fit: cover;");
  });

  it("keeps topbar active tab indicator consistent across archive, admin, and recap shells", () => {
    expect(archiveCssSource).not.toContain(
      'html[data-skin="sakamichi"] .nav-item.active::after {\n  display: none !important;\n}',
    );
    expect(archiveCssSource).toContain(
      'html[data-skin="sakamichi"] .topnav.has-spring-line .nav-item.active::after {\n  display: none;\n}',
    );
    expect(adminShellSource).toContain("nav-spring-line");
    expect(adminShellSource).toContain("has-spring-line");
    expect(engineSource).toContain('nav.classList.add("has-spring-line")');
  });

  it("keeps lightbox navigation clickable above stage and enforces monotonic z-index ladder", () => {
    expect(shellSource).toContain('style="z-index:90;"');
    expect(engineSource).toContain("useMetaOnly");
    expect(engineSource).toContain("lbBarPrev");
    expect(engineSource).toContain("lbBarNext");
    expect(archiveCssSource).toMatch(/\.lb-close,\s*html\[data-skin="sakamichi"\]\s*\.lb-nav\s*\{[^}]*z-index:\s*20;/);
    expect(archiveCssSource).toMatch(/\.topbar\s*\{[^}]*z-index:\s*48;/);
    expect(archiveCssSource).toMatch(/\.carousel-arrow\s*\{[^}]*z-index:\s*12;/);
    expect(archiveCssSource).toMatch(/\.gm-pop\s*\{[^}]*z-index:\s*38;/);
    expect(archiveCssSource).toMatch(/\.mini-turntable\s*\{[^}]*z-index:\s*42;/);
    expect(archiveCssSource).toMatch(/\.modal-mask\s*\{\s*z-index:\s*70;/);
    expect(archiveCssSource).toMatch(/\.lightbox-mask\s*\{\s*z-index:\s*80;/);
    expect(archiveCssSource).toMatch(/\.app-toast\s*\{[^}]*z-index:\s*100;/);
    expect(archiveCssSource).toContain("background: transparent;\n  box-shadow: none;");
    expect(archiveCssSource).toContain(".lb-nav { display: none !important; }");
  });

  it("keeps unified filter pill boundaries and segmented tracks across gallery, blogs, and messages", () => {
    expect(engineSource).toContain("gal-layout-seg");
    expect(archiveCssSource).toMatch(
      /\.filter-bar \.chip-btn\s*\{[^}]*border:\s*1px solid var\(--border\);[^}]*background:\s*var\(--surface-2\);/,
    );
    expect(archiveCssSource).toContain('.filter-chip-strip-3,\n  html[data-skin="sakamichi"] .filter-chip-strip-4,\n  html[data-skin="sakamichi"] .filter-chip-strip-5');
    expect(archiveCssSource).toContain('html[data-skin="sakamichi"] .gal-layout-seg');
    expect(engineSource.replace(/\r\n/g, "\n")).toContain('navLettersMobile")?.classList.remove("hidden");\n        requestAnimationFrame(() => syncNavSpringLine(true));');
    expect(engineSource).toContain("搜索消息…");
  });

  it("defines unified pure 5px Toploader sleeve tokens across hero, messages, gallery 2A, and lightbox", () => {
    expect(archiveCssSource).toContain("--toploader-pad: 5px;");
    expect(archiveCssSource).toContain(".toploader-sleeve");
    expect(archiveCssSource).toContain("@keyframes toploaderSweepOnce");
    expect(engineSource).toContain('class="toploader-sleeve"');
    expect(engineSource).toContain("const sleevePad = 12;");
    expect(archiveCssSource).toMatch(/\.masonry-wrap \.photo-thumb-wrap\s*\{[^}]*aspect-ratio:\s*auto;/);
    expect(shellSource).toContain('class="lb-back-card"');
    expect(archiveCssSource).toContain(".lb-face-back::before");
    expect(archiveCssSource).toContain(".lb-back-card");
    expect(engineSource).not.toContain("showcase-badge");
    expect(engineSource).not.toContain("showcase-frame-tag");
    expect(engineSource).not.toContain('class="showcase-meta"');
    expect(engineSource).toContain("function buildWashiStickerHtml");
    expect(engineSource).toContain("buildWashiStickerHtml(p)");
    expect(archiveCssSource).toContain(".toploader-washi-sticker");
    expect(archiveCssSource).toContain("transform: rotate(-1.2deg);");
    expect(archiveCssSource).toMatch(/\.toploader-washi-sticker\s+\.washi-date\s*\{\s*display:\s*none;\s*\}/);
  });
});
