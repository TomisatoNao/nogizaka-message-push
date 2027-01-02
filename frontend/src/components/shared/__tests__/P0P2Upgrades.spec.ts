// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import BaseModal from "@/components/shared/BaseModal.vue";
import GlobalCommandPalette from "@/components/shared/GlobalCommandPalette.vue";
import NotFoundView from "@/views/NotFoundView.vue";
import { useAuthStore } from "@/core/stores/auth";

const here = dirname(fileURLToPath(import.meta.url));
const loginSrc: string = readFileSync(resolve(here, "../../../views/LoginView.vue"), "utf-8");
const notFoundSrc: string = readFileSync(resolve(here, "../../../views/NotFoundView.vue"), "utf-8");
const recapSrc: string = readFileSync(resolve(here, "../../../views/RecapView.vue"), "utf-8");
const adminViewSrc: string = readFileSync(resolve(here, "../../../views/AdminView.vue"), "utf-8");
const adminSecSrc: string = readFileSync(resolve(here, "../AdminSecurityPanel.vue"), "utf-8");
const adminCss: string = readFileSync(
  resolve(here, "../../../skins/sakamichi/styles/sakamichi-admin.css"),
  "utf-8",
);
const engineSrc: string = readFileSync(
  resolve(here, "../../../skins/sakamichi/sakamichiEngine.js"),
  "utf-8",
);
const indexHtml: string = readFileSync(resolve(here, "../../../../index.html"), "utf-8");

describe("P0–P2 UI upgrades", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ ok: true, active_theme: "sakamichi", themes: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );
  });

  it("uses warm Sakamichi boot colors and non-blocking async webfonts in index.html", () => {
    expect(indexHtml).toContain("#131116");
    expect(indexHtml).toContain("#f6f6f8");
    expect(indexHtml).not.toContain("#0b0e17");
    expect(indexHtml).toContain("Cormorant+Garamond");
    expect(indexHtml).toContain("JetBrains+Mono");
    expect(indexHtml).toContain("onload=\"this.media='all'\"");
  });

  it("wires LoginView and NotFoundView to --skin-* tokens and Lucide Sun/Moon icons", () => {
    for (const src of [loginSrc, notFoundSrc]) {
      expect(src).toContain("var(--skin-bg");
      expect(src).toContain("var(--skin-surface");
      expect(src).toContain("var(--skin-accent");
      expect(src).not.toContain("◐");
      expect(src).toContain("<Sun ");
      expect(src).toContain("<Moon ");
    }
  });

  it("hides admin link on NotFoundView for non-admin users and shows it for admins", async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/archive", component: { template: "<div />" } },
        { path: "/admin", component: { template: "<div />" } },
        { path: "/:pathMatch(.*)*", component: NotFoundView },
      ],
    });
    await router.push("/missing-page");
    await router.isReady();

    const authStore = useAuthStore();
    authStore.authEnabled = true;
    authStore.loaded = true;
    authStore.user = { username: "viewer", role: "viewer", capabilities: [] };

    const viewerWrap = mount(NotFoundView, { global: { plugins: [router] } });
    await flushPromises();
    expect(viewerWrap.text()).not.toContain("前往管理后台");

    authStore.user = { username: "admin", role: "admin", capabilities: [] };
    await flushPromises();
    expect(viewerWrap.text()).toContain("前往管理后台");
  });

  it("BaseModal renders dialog role, closes on Esc and backdrop click", async () => {
    const wrapper = mount(BaseModal, {
      props: { open: true, title: "测试弹窗" },
      slots: { default: "<p>弹窗内容</p>" },
      attachTo: document.body,
    });
    await flushPromises();
    const dialog = document.body.querySelector("[role='dialog']");
    expect(dialog).not.toBeNull();
    expect(dialog?.textContent).toContain("测试弹窗");

    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await flushPromises();
    expect(wrapper.emitted("close")).toHaveLength(1);

    (dialog as HTMLElement).click();
    await flushPromises();
    expect(wrapper.emitted("close")?.length).toBeGreaterThanOrEqual(2);
    wrapper.unmount();
  });

  it("GlobalCommandPalette opens via sk:open-command-palette on /admin and filters commands", async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/admin", name: "admin", component: { template: "<div />" } },
        { path: "/archive", name: "archive", component: { template: "<div />" } },
        { path: "/recap", name: "recap", component: { template: "<div />" } },
      ],
    });
    await router.push("/admin");
    await router.isReady();

    const authStore = useAuthStore();
    authStore.authEnabled = false;
    authStore.loaded = true;

    const wrapper = mount(GlobalCommandPalette, {
      global: { plugins: [router] },
      attachTo: document.body,
    });
    window.dispatchEvent(new CustomEvent("sk:open-command-palette"));
    await flushPromises();

    const input = document.body.querySelector("#cmdPaletteInput") as HTMLInputElement | null;
    expect(input).not.toBeNull();
    input!.value = "实时日志";
    input!.dispatchEvent(new Event("input"));
    await flushPromises();

    const option = document.body.querySelector("[role='option']");
    expect(option?.textContent).toContain("实时日志");
    (option as HTMLElement).click();
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/admin");
    expect(router.currentRoute.value.query.tab).toBe("system");
    wrapper.unmount();
  });

  it("aligns RecapView width to 1320px, adds footer + drill-down, and fixes groupOptions TDZ", () => {
    expect(recapSrc).toContain("max-width: 1320px;");
    expect(recapSrc).toContain('class="site-footer mt-auto"');
    expect(recapSrc).toContain("在归档中查看 →");
    expect(recapSrc.indexOf("const groupOptions = computed")).toBeLessThan(
      recapSrc.indexOf("() => [group.value, groupOptions.value.length]"),
    );
    expect(engineSrc).toContain('initParams.get("member")');
    expect(engineSrc).toContain('initParams.get("q")');
  });

  it("unifies AdminView sub-tabs for security and adds focus-visible + 40px mobile touch rules", () => {
    expect(adminViewSrc).toContain(':hide-internal-sub-tabs="true"');
    expect(adminViewSrc).toContain(':data-subtab="st.id"');
    expect(adminSecSrc).toContain("hideInternalSubTabs");
    expect(adminCss).toContain(".sk-admin-subtab:focus-visible");
    expect(adminCss).toContain("min-height: 40px;");
  });

  it("enforces stacking z-index hierarchy, dark accent-fg contrast, and teleported modal styling", () => {
    const styleCss: string = readFileSync(resolve(here, "../../../style.css"), "utf-8");
    const appSrc: string = readFileSync(resolve(here, "../../../App.vue"), "utf-8");
    const authMenuSrc: string = readFileSync(resolve(here, "../AuthUserMenu.vue"), "utf-8");
    const saveBarSrc: string = readFileSync(resolve(here, "../AdminSaveBar.vue"), "utf-8");
    const overviewSrc: string = readFileSync(
      resolve(here, "../../../skins/sakamichi/SakamichiAdminView.vue"),
      "utf-8",
    );
    const baseModalSrc: string = readFileSync(resolve(here, "../BaseModal.vue"), "utf-8");

    expect(styleCss).toContain("--skin-accent-fg: #ffffff;");
    expect(styleCss).toContain("--skin-accent-fg: #120f1c;");
    expect(styleCss).toContain("scrollbar-gutter: stable;");
    expect(engineSrc).toContain("options.onSectionChange?.(sec)");
    expect(engineSrc).toContain("options.registerNavigate?.(");
    const archiveViewSrc: string = readFileSync(
      resolve(here, "../../../skins/sakamichi/SakamichiArchiveView.vue"),
      "utf-8",
    );
    expect(archiveViewSrc).toContain("onSectionChange(sec)");
    expect(archiveViewSrc).toContain("registerNavigate(fn)");
    expect(archiveViewSrc).toContain("route.query.section");
    expect(adminCss).toContain("--skin-accent-fg: #120f1c;");
    expect(adminCss).toContain(":is(.sk-admin-main, .sk-modal-panel, .sk-admin-modal)");
    expect(adminCss).toContain("padding: 24px 24px 32px;");

    expect(appSrc).toContain("z-[52]");
    expect(appSrc).toContain("sk-has-preview-banner");
    expect(adminViewSrc).toContain("z-[95]");
    expect(authMenuSrc).toContain("--z-user-menu, 49");
    expect(authMenuSrc).not.toContain("🔑");
    expect(authMenuSrc).not.toContain("🚪");
    expect(authMenuSrc).toContain("<KeyRound");
    expect(authMenuSrc).toContain("<LogOut");
    expect(saveBarSrc).toContain("text-emerald-700 dark:text-emerald-400");
    expect(saveBarSrc).toContain("--skin-accent-fg");
    expect(overviewSrc).toContain("配置快照");
    expect(overviewSrc).toContain("运行版本");
    expect(baseModalSrc).toContain("activeModalLocks");
    expect(baseModalSrc).not.toContain("Math.random()");
  });

  it("BaseModal uses reference-counted scroll lock across nested modals", async () => {
    document.body.style.overflow = "auto";
    const m1 = mount(BaseModal, {
      props: { open: true, title: "外层弹窗" },
      attachTo: document.body,
    });
    const m2 = mount(BaseModal, {
      props: { open: true, title: "内层弹窗" },
      attachTo: document.body,
    });
    await flushPromises();
    expect(document.body.style.overflow).toBe("hidden");

    await m2.setProps({ open: false });
    await flushPromises();
    expect(document.body.style.overflow).toBe("hidden");

    await m1.setProps({ open: false });
    await flushPromises();
    expect(document.body.style.overflow).toBe("auto");

    m1.unmount();
    m2.unmount();
  });
});
