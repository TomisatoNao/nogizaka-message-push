import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { getSkinPlugin, SKIN_LIST } from "@/skins/registry";
import { useSkinStore } from "@/core/stores/skin";

describe("SkinPlugin registry & server-managed theme store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
    document.documentElement.removeAttribute("data-skin");
    document.documentElement.removeAttribute("data-theme");
    document.documentElement.removeAttribute("data-custom-theme");
    document.getElementById("sakamichi-custom-theme-css")?.remove();
  });

  it("registers builtin sakamichi (default) and editorial skins and falls back safely", () => {
    expect(SKIN_LIST.map((s) => `${s.code}:${s.id}`)).toEqual(["B:sakamichi", "A:editorial"]);
    for (const skin of SKIN_LIST) {
      expect(typeof skin.slots.ArchiveShell).toBe("function");
      expect(typeof skin.slots.AdminShell).toBe("function");
      expect(typeof skin.slots.ArchiveBody).toBe("function");
      expect(typeof skin.slots.AdminBody).toBe("function");
      expect(getSkinPlugin(skin.id).id).toBe(skin.id);
    }
    expect(getSkinPlugin("legacy-removed-skin").id).toBe("sakamichi");
  });

  it("loads server active custom zip theme and mounts its tokens stylesheet on editorial", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          ok: true,
          active_theme: "hinata-sky",
          themes: [
            { id: "editorial", name: "日系纸媒杂志", author: "Official", version: "v2", type: "builtin", builtin: true },
            {
              id: "hinata-sky",
              name: "日向天蓝",
              author: "Ohisama",
              version: "v1.0.0",
              type: "tokens",
              base_skin: "editorial",
              builtin: false,
              tokens_url: "/v2/themes/hinata-sky/tokens.css",
            },
          ],
        }),
        { status: 200 },
      ),
    );

    const store = useSkinStore();
    await store.loadServerThemes();
    expect(store.activeThemeId).toBe("hinata-sky");
    expect(store.activeSkinId).toBe("editorial");
    expect(document.documentElement.getAttribute("data-skin")).toBe("editorial");
    expect(document.documentElement.getAttribute("data-custom-theme")).toBe("hinata-sky");
    const link = document.getElementById("sakamichi-custom-theme-css");
    expect(link?.getAttribute("href")).toBe("/v2/themes/hinata-sky/tokens.css");
  });

  it("clears sticky urlSkinOverride when activating or previewing editorial theme", async () => {
    window.sessionStorage.setItem("sakamichi_v2_skin_override", "sakamichi");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          ok: true,
          active_theme: "editorial",
          themes: [
            { id: "sakamichi", name: "坂道时光归档", author: "Official", version: "v2", type: "builtin", builtin: true },
            { id: "editorial", name: "日系纸媒杂志", author: "Official", version: "v2", type: "builtin", builtin: true },
          ],
        }),
        { status: 200 },
      ),
    );

    const store = useSkinStore();
    expect(store.activeSkinId).toBe("sakamichi");

    const ok = await store.activateTheme("editorial");
    expect(ok).toBe(true);
    expect(store.activeThemeId).toBe("editorial");
    expect(store.activeSkinId).toBe("editorial");
    expect(document.documentElement.getAttribute("data-skin")).toBe("editorial");
    expect(window.sessionStorage.getItem("sakamichi_v2_skin_override")).toBeNull();
  });
});
