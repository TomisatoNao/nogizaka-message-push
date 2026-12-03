import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { getSkinPlugin, SKIN_LIST } from "@/skins/registry";
import { useSkinStore } from "@/core/stores/skin";

describe("SkinPlugin registry & server-managed theme store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
    window.localStorage.clear();
    document.documentElement.removeAttribute("data-skin");
    document.documentElement.removeAttribute("data-theme");
    document.documentElement.removeAttribute("data-custom-theme");
    document.getElementById("sakamichi-custom-theme-css")?.remove();
  });

  it("registers all 4 distinct builtin skins (A/B/C/D)", () => {
    expect(SKIN_LIST.map((s) => `${s.code}:${s.id}`)).toEqual([
      "A:editorial",
      "B:glass",
      "C:cinema",
      "D:workbench",
    ]);
    for (const skin of SKIN_LIST) {
      expect(typeof skin.slots.ArchiveShell).toBe("function");
      expect(typeof skin.slots.AdminShell).toBe("function");
      expect(typeof skin.slots.ArchiveBody).toBe("function");
      expect(typeof skin.slots.AdminBody).toBe("function");
      expect(getSkinPlugin(skin.id).id).toBe(skin.id);
    }
  });

  it("loads server active theme and mounts custom theme tokens stylesheet", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          ok: true,
          active_theme: "hinata-sky",
          themes: [
            { id: "editorial", name: "日系杂志", author: "Official", version: "v2", type: "builtin", builtin: true },
            {
              id: "hinata-sky",
              name: "日向天蓝",
              author: "Ohisama",
              version: "v1.0.0",
              type: "tokens",
              base_skin: "glass",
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
    expect(store.activeSkinId).toBe("glass");
    expect(document.documentElement.getAttribute("data-skin")).toBe("glass");
    expect(document.documentElement.getAttribute("data-custom-theme")).toBe("hinata-sky");
    const link = document.getElementById("sakamichi-custom-theme-css");
    expect(link?.getAttribute("href")).toBe("/v2/themes/hinata-sky/tokens.css");
  });
});
