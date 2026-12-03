import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { apiRequest } from "@/core/api/client";
import { getSkinPlugin, SKIN_LIST, type SkinId, type SurfaceKind } from "@/skins/registry";

const STORAGE_KEY_THEME = "sakamichi_v2_color_scheme";

export interface ThemeItem {
  id: string;
  name: string;
  author: string;
  version: string;
  description?: string;
  type: "builtin" | "tokens" | "spa" | string;
  base_skin?: SkinId;
  builtin: boolean;
  preview_gradient?: string;
  preview_url?: string;
  tokens_url?: string;
}

interface ThemesApiResponse {
  ok: boolean;
  active_theme: string;
  default_frontend?: "legacy" | "v2" | string;
  active?: ThemeItem;
  themes: ThemeItem[];
  installed?: { id: string; name: string };
}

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
    // Ignore private browsing storage denials.
  }
}

function isBuiltinSkin(val: string | undefined): val is SkinId {
  return Boolean(val && SKIN_LIST.some((s) => s.id === val));
}

function syncCustomThemeStylesheet(tokensUrl?: string): void {
  const existing = document.getElementById("sakamichi-custom-theme-css") as HTMLLinkElement | null;
  if (!tokensUrl) {
    existing?.remove();
    return;
  }
  if (existing) {
    if (existing.getAttribute("href") !== tokensUrl) existing.setAttribute("href", tokensUrl);
    return;
  }
  const link = document.createElement("link");
  link.id = "sakamichi-custom-theme-css";
  link.rel = "stylesheet";
  link.href = tokensUrl;
  document.head.appendChild(link);
}

export const useSkinStore = defineStore("skin", () => {
  const currentSurface = ref<SurfaceKind>("archive");
  const themes = ref<ThemeItem[]>(
    SKIN_LIST.map((s) => ({
      id: s.id,
      name: s.name,
      author: "Sakamichi Official",
      version: "v2.0.0",
      description: s.subtitle,
      type: "builtin",
      builtin: true,
    })),
  );
  const activeThemeId = ref<string>("editorial");
  const defaultFrontend = ref<"legacy" | "v2">("legacy");
  const colorScheme = ref<"light" | "dark">(
    safeGet(STORAGE_KEY_THEME) === "dark" ? "dark" : "light",
  );
  const busy = ref(false);
  const message = ref<{ type: "ok" | "err"; text: string } | null>(null);

  const activeThemeItem = computed<ThemeItem | null>(
    () => themes.value.find((t) => t.id === activeThemeId.value) ?? themes.value[0] ?? null,
  );

  const activeSkinId = computed<SkinId>(() => {
    const item = activeThemeItem.value;
    if (item && isBuiltinSkin(item.id)) return item.id;
    if (item && isBuiltinSkin(item.base_skin)) return item.base_skin;
    return "editorial";
  });

  const activePlugin = computed(() => getSkinPlugin(activeSkinId.value));

  async function applyDomSkin(): Promise<void> {
    const plugin = activePlugin.value;
    await plugin.loadTokens();
    const effectiveTheme = plugin.supportsLightMode ? colorScheme.value : "dark";
    document.documentElement.setAttribute("data-skin", plugin.id);
    document.documentElement.setAttribute("data-theme", effectiveTheme);
    const custom = activeThemeItem.value;
    if (custom && !custom.builtin) {
      document.documentElement.setAttribute("data-custom-theme", custom.id);
      syncCustomThemeStylesheet(custom.tokens_url);
    } else {
      document.documentElement.removeAttribute("data-custom-theme");
      syncCustomThemeStylesheet(undefined);
    }
  }

  async function loadServerThemes(): Promise<void> {
    try {
      const data = await apiRequest<ThemesApiResponse>("/api/themes");
      if (Array.isArray(data.themes) && data.themes.length) {
        themes.value = data.themes;
      }
      if (data.active_theme) {
        activeThemeId.value = data.active_theme;
      }
      if (data.default_frontend === "v2" || data.default_frontend === "legacy") {
        defaultFrontend.value = data.default_frontend;
      }
    } catch {
      // Fallback to builtin editorial theme if API is unreachable.
    }
    await applyDomSkin();
  }

  async function setSurface(surface: SurfaceKind): Promise<void> {
    currentSurface.value = surface;
    await applyDomSkin();
  }

  async function activateTheme(themeId: string): Promise<boolean> {
    busy.value = true;
    message.value = null;
    try {
      const data = await apiRequest<ThemesApiResponse>("/api/themes/activate", {
        method: "POST",
        body: { theme_id: themeId },
      });
      if (Array.isArray(data.themes)) themes.value = data.themes;
      activeThemeId.value = data.active_theme || themeId;
      await applyDomSkin();
      message.value = { type: "ok", text: `已切换全站主题为「${activeThemeItem.value?.name ?? themeId}」` };
      return true;
    } catch (err) {
      message.value = { type: "err", text: err instanceof Error ? err.message : String(err) };
      return false;
    } finally {
      busy.value = false;
    }
  }

  async function uploadThemeZip(file: File): Promise<boolean> {
    busy.value = true;
    message.value = null;
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let binary = "";
      for (let i = 0; i < bytes.length; i += 8192) {
        binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
      }
      const b64 = btoa(binary);
      const data = await apiRequest<ThemesApiResponse>("/api/themes/upload", {
        method: "POST",
        body: { zip_base64: b64 },
      });
      if (Array.isArray(data.themes)) themes.value = data.themes;
      message.value = {
        type: "ok",
        text: `主题「${data.installed?.name ?? file.name}」上传成功，点击卡片即可启用`,
      };
      return true;
    } catch (err) {
      message.value = { type: "err", text: err instanceof Error ? err.message : String(err) };
      return false;
    } finally {
      busy.value = false;
    }
  }

  async function deleteTheme(themeId: string): Promise<boolean> {
    busy.value = true;
    message.value = null;
    try {
      const data = await apiRequest<ThemesApiResponse>(`/api/themes/${encodeURIComponent(themeId)}`, {
        method: "DELETE",
      });
      if (Array.isArray(data.themes)) themes.value = data.themes;
      activeThemeId.value = data.active_theme || "editorial";
      await applyDomSkin();
      message.value = { type: "ok", text: `已卸载主题 ${themeId}` };
      return true;
    } catch (err) {
      message.value = { type: "err", text: err instanceof Error ? err.message : String(err) };
      return false;
    } finally {
      busy.value = false;
    }
  }

  async function setDefaultFrontend(mode: "legacy" | "v2"): Promise<boolean> {
    busy.value = true;
    message.value = null;
    try {
      const data = await apiRequest<ThemesApiResponse>("/api/themes/frontend", {
        method: "POST",
        body: { mode },
      });
      if (data.default_frontend === "v2" || data.default_frontend === "legacy") {
        defaultFrontend.value = data.default_frontend;
      } else {
        defaultFrontend.value = mode;
      }
      message.value = {
        type: "ok",
        text: `已将全站默认入口路由切换为 ${defaultFrontend.value === "v2" ? "V2 新版（日系纸媒杂志）" : "V1 旧版"}，访问 / 与 /archive 即刻生效`,
      };
      return true;
    } catch (err) {
      message.value = { type: "err", text: err instanceof Error ? err.message : String(err) };
      return false;
    } finally {
      busy.value = false;
    }
  }

  async function toggleColorScheme(): Promise<void> {
    if (!activePlugin.value.supportsLightMode) return;
    colorScheme.value = colorScheme.value === "dark" ? "light" : "dark";
    safeSet(STORAGE_KEY_THEME, colorScheme.value);
    await applyDomSkin();
  }

  return {
    currentSurface,
    themes,
    activeThemeId,
    defaultFrontend,
    activeThemeItem,
    colorScheme,
    activeSkinId,
    activePlugin,
    busy,
    message,
    applyDomSkin,
    loadServerThemes,
    setSurface,
    activateTheme,
    setDefaultFrontend,
    uploadThemeZip,
    deleteTheme,
    toggleColorScheme,
  };
});
