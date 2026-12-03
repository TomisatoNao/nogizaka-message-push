import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { getSkinPlugin, SKIN_LIST, type SkinId, type SurfaceKind } from "@/skins/registry";

const STORAGE_KEY_ARCHIVE = "sakamichi_v2_skin_archive";
const STORAGE_KEY_ADMIN = "sakamichi_v2_skin_admin";
const STORAGE_KEY_THEME = "sakamichi_v2_color_scheme";

function safeGet(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function safeSet(key: string, val: string): void {
  try {
    window.localStorage.setItem(key, val);
  } catch {
    // Ignore storage-denied private browsing contexts.
  }
}

function isValidSkin(val: string | null): val is SkinId {
  return Boolean(val && SKIN_LIST.some((s) => s.id === val));
}

export const useSkinStore = defineStore("skin", () => {
  const currentSurface = ref<SurfaceKind>("archive");
  const archiveSkin = ref<SkinId>(
    (() => {
      const saved = safeGet(STORAGE_KEY_ARCHIVE);
      return isValidSkin(saved) ? saved : "editorial";
    })(),
  );
  const adminSkin = ref<SkinId>(
    (() => {
      const saved = safeGet(STORAGE_KEY_ADMIN);
      return isValidSkin(saved) ? saved : "workbench";
    })(),
  );
  const colorScheme = ref<"light" | "dark">(
    safeGet(STORAGE_KEY_THEME) === "dark" ? "dark" : "light",
  );

  const activeSkinId = computed<SkinId>(() =>
    currentSurface.value === "admin" ? adminSkin.value : archiveSkin.value,
  );

  const activePlugin = computed(() => getSkinPlugin(activeSkinId.value));

  async function applyDomSkin(): Promise<void> {
    const plugin = activePlugin.value;
    await plugin.loadTokens();
    const effectiveTheme = plugin.supportsLightMode ? colorScheme.value : "dark";
    document.documentElement.setAttribute("data-skin", plugin.id);
    document.documentElement.setAttribute("data-theme", effectiveTheme);
  }

  async function setSurface(surface: SurfaceKind): Promise<void> {
    currentSurface.value = surface;
    await applyDomSkin();
  }

  async function setSkin(
    id: SkinId,
    targetSurface: SurfaceKind = currentSurface.value,
  ): Promise<void> {
    if (targetSurface === "admin") {
      adminSkin.value = id;
      safeSet(STORAGE_KEY_ADMIN, id);
    } else {
      archiveSkin.value = id;
      safeSet(STORAGE_KEY_ARCHIVE, id);
    }
    const plugin = getSkinPlugin(id);
    if (!plugin.supportsLightMode) {
      colorScheme.value = "dark";
    }
    await applyDomSkin();
  }

  async function toggleColorScheme(): Promise<void> {
    if (!activePlugin.value.supportsLightMode) return;
    colorScheme.value = colorScheme.value === "dark" ? "light" : "dark";
    safeSet(STORAGE_KEY_THEME, colorScheme.value);
    await applyDomSkin();
  }

  return {
    currentSurface,
    archiveSkin,
    adminSkin,
    colorScheme,
    activeSkinId,
    activePlugin,
    applyDomSkin,
    setSurface,
    setSkin,
    toggleColorScheme,
  };
});
