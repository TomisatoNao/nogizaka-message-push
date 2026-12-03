import { beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { getSkinPlugin, SKIN_LIST } from "@/skins/registry";
import { useSkinStore } from "@/core/stores/skin";

describe("SkinPlugin registry & store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    window.localStorage.clear();
    document.documentElement.removeAttribute("data-skin");
    document.documentElement.removeAttribute("data-theme");
  });

  it("registers all 4 distinct skins (A/B/C/D)", () => {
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

  it("tracks archive and admin skins independently and enforces cinema dark mode", async () => {
    const store = useSkinStore();
    await store.setSurface("archive");
    expect(store.activeSkinId).toBe("editorial");
    expect(document.documentElement.getAttribute("data-skin")).toBe("editorial");

    await store.setSkin("cinema");
    expect(store.archiveSkin).toBe("cinema");
    expect(document.documentElement.getAttribute("data-skin")).toBe("cinema");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");

    // Switching to admin keeps its own independent skin ("workbench")
    await store.setSurface("admin");
    expect(store.activeSkinId).toBe("workbench");
    expect(document.documentElement.getAttribute("data-skin")).toBe("workbench");
  });
});
