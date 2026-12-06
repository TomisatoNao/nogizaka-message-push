import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { apiRequest } from "@/core/api/client";
import { getSkinPlugin, SKIN_LIST, type SkinId, type SurfaceKind } from "@/skins/registry";

const STORAGE_KEY_THEME = "sakamichi_v2_color_scheme";
const STORAGE_KEY_PREVIEW = "sakamichi_v2_preview_theme";
const STORAGE_KEY_SKIN_OVERRIDE = "sakamichi_v2_skin_override";

export interface ThemeSettingOption {
  label: string;
  value: string;
}

export interface ThemeSettingField {
  key: string;
  label: string;
  type: "color" | "text" | "number" | "select" | string;
  css_var?: string;
  default?: string;
  description?: string;
  placeholder?: string;
  unit?: string;
  options?: ThemeSettingOption[];
}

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
  entry_file?: string;
  entry_url?: string;
  settings_schema?: ThemeSettingField[];
  settings_values?: Record<string, string>;
}

export type BlogCardStyle = "editorial" | "editorial-dark" | "classic";

interface ThemesApiResponse {
  ok: boolean;
  active_theme: string;
  default_frontend?: "legacy" | "v2" | string;
  blog_card_style?: BlogCardStyle | string;
  blog_card_footer?: string;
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

function safeSessionGet(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function safeSessionSet(key: string, val: string | null): void {
  try {
    if (val === null) {
      window.sessionStorage.removeItem(key);
    } else {
      window.sessionStorage.setItem(key, val);
    }
  } catch {
    // Ignore storage denials.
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

const SAFE_CSS_VAR_RE = /^--[a-z0-9][a-z0-9-]{1,50}$/;
const UNSAFE_CSS_VAL_RE = /[;{}<>]|expression\s*\(|javascript:|@import/i;

function syncThemeSettingsStyle(theme: ThemeItem | null): void {
  const styleId = "sakamichi-theme-vars";
  const existing = document.getElementById(styleId) as HTMLStyleElement | null;
  if (!theme || !theme.settings_schema?.length || !theme.settings_values) {
    existing?.remove();
    return;
  }
  const decls: string[] = [];
  for (const field of theme.settings_schema) {
    const cssVar = (field.css_var || "").trim();
    if (!cssVar || !SAFE_CSS_VAR_RE.test(cssVar)) continue;
    const rawVal = theme.settings_values[field.key];
    if (rawVal === undefined || rawVal === null) continue;
    const trimmed = String(rawVal).trim();
    if (!trimmed || UNSAFE_CSS_VAL_RE.test(trimmed)) continue;
    const unit = field.type === "number" && field.unit ? field.unit : "";
    decls.push(`  ${cssVar}: ${trimmed}${unit};`);
  }
  if (!decls.length) {
    existing?.remove();
    return;
  }
  const selector = theme.builtin
    ? `html[data-skin="${theme.id}"], html[data-skin="${theme.id}"][data-theme="dark"]`
    : `html[data-custom-theme="${theme.id}"], html[data-custom-theme="${theme.id}"][data-theme="dark"]`;
  const cssText = `${selector} {\n${decls.join("\n")}\n}`;
  const el = existing ?? document.createElement("style");
  el.id = styleId;
  el.textContent = cssText;
  if (!existing) document.head.appendChild(el);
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
  const activeThemeId = ref<string>("sakamichi");
  const previewThemeId = ref<string | null>(safeSessionGet(STORAGE_KEY_PREVIEW));
  const initialUrlSkin = (() => {
    try {
      const q = new URLSearchParams(window.location.search).get("skin");
      if (isBuiltinSkin(q || undefined)) {
        safeSessionSet(STORAGE_KEY_SKIN_OVERRIDE, q);
        return q as SkinId;
      }
      const saved = safeSessionGet(STORAGE_KEY_SKIN_OVERRIDE);
      if (isBuiltinSkin(saved || undefined)) return saved as SkinId;
    } catch {
      // Ignore SSR/non-browser env
    }
    return null;
  })();
  const urlSkinOverride = ref<SkinId | null>(initialUrlSkin);
  const defaultFrontend = ref<"legacy" | "v2">("v2");
  const blogCardStyle = ref<BlogCardStyle>("editorial");
  const blogCardFooter = ref<string>("");
  const colorScheme = ref<"light" | "dark">(
    safeGet(STORAGE_KEY_THEME) === "dark" ? "dark" : "light",
  );
  const busy = ref(false);
  const message = ref<{ type: "ok" | "err"; text: string } | null>(null);

  const effectiveThemeId = computed<string>(() => {
    if (previewThemeId.value && themes.value.some((t) => t.id === previewThemeId.value)) {
      return previewThemeId.value;
    }
    return activeThemeId.value;
  });

  const isPreviewing = computed<boolean>(
    () => Boolean(previewThemeId.value && themes.value.some((t) => t.id === previewThemeId.value)),
  );

  const activeThemeItem = computed<ThemeItem | null>(
    () => themes.value.find((t) => t.id === effectiveThemeId.value) ?? themes.value[0] ?? null,
  );

  const activeSkinId = computed<SkinId>(() => {
    if (urlSkinOverride.value) return urlSkinOverride.value;
    const item = activeThemeItem.value;
    if (item && isBuiltinSkin(item.id)) return item.id;
    if (item && isBuiltinSkin(item.base_skin)) return item.base_skin;
    return "sakamichi";
  });

  const activePlugin = computed(() => getSkinPlugin(activeSkinId.value));

  async function applyDomSkin(): Promise<void> {
    const plugin = activePlugin.value;
    await plugin.loadTokens();
    const effectiveTheme = plugin.supportsLightMode ? colorScheme.value : "dark";
    document.documentElement.setAttribute("data-skin", plugin.id);
    document.documentElement.setAttribute("data-theme", effectiveTheme);
    const current = activeThemeItem.value;
    if (current && !current.builtin && current.type !== "spa") {
      document.documentElement.setAttribute("data-custom-theme", current.id);
      syncCustomThemeStylesheet(current.tokens_url);
      syncThemeSettingsStyle(current);
    } else if (current && current.builtin) {
      document.documentElement.removeAttribute("data-custom-theme");
      syncCustomThemeStylesheet(undefined);
      syncThemeSettingsStyle(current);
    } else {
      // SPA 独立主题仅接管访客归档站，管理后台保持官方安全样式
      document.documentElement.removeAttribute("data-custom-theme");
      syncCustomThemeStylesheet(undefined);
      syncThemeSettingsStyle(null);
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
      if (
        data.blog_card_style === "editorial" ||
        data.blog_card_style === "editorial-dark" ||
        data.blog_card_style === "classic"
      ) {
        blogCardStyle.value = data.blog_card_style;
      }
      if (typeof data.blog_card_footer === "string") {
        blogCardFooter.value = data.blog_card_footer;
      }
      if (previewThemeId.value && !themes.value.some((t) => t.id === previewThemeId.value)) {
        previewThemeId.value = null;
        safeSessionSet(STORAGE_KEY_PREVIEW, null);
      }
    } catch {
      // Fallback to builtin editorial theme if API is unreachable.
    }
    await applyDomSkin();
  }

  function clearUrlSkinOverride(): void {
    urlSkinOverride.value = null;
    safeSessionSet(STORAGE_KEY_SKIN_OVERRIDE, null);
    try {
      const url = new URL(window.location.href);
      if (url.searchParams.has("skin")) {
        url.searchParams.delete("skin");
        window.history.replaceState(window.history.state, "", url.toString());
      }
    } catch {
      // Ignore non-browser environments.
    }
  }

  async function startPreview(themeId: string): Promise<void> {
    if (!themes.value.some((t) => t.id === themeId)) return;
    clearUrlSkinOverride();
    previewThemeId.value = themeId;
    safeSessionSet(STORAGE_KEY_PREVIEW, themeId);
    await applyDomSkin();
    const target = themes.value.find((t) => t.id === themeId);
    message.value = {
      type: "ok",
      text: `正在本地预览「${target?.name ?? themeId}」（仅当前浏览器生效，可切换至归档站查看效果）`,
    };
  }

  async function exitPreview(): Promise<void> {
    clearUrlSkinOverride();
    previewThemeId.value = null;
    safeSessionSet(STORAGE_KEY_PREVIEW, null);
    await applyDomSkin();
  }

  async function saveThemeSettings(
    themeId: string,
    values: Record<string, string>,
    reset = false,
  ): Promise<boolean> {
    busy.value = true;
    message.value = null;
    try {
      const data = await apiRequest<ThemesApiResponse>("/api/themes/settings", {
        method: "POST",
        body: reset ? { theme_id: themeId, reset: true } : { theme_id: themeId, values },
      });
      if (Array.isArray(data.themes)) themes.value = data.themes;
      await applyDomSkin();
      message.value = {
        type: "ok",
        text: reset ? "已恢复该主题默认参数" : "主题参数已保存并实时生效",
      };
      return true;
    } catch (err) {
      message.value = { type: "err", text: err instanceof Error ? err.message : String(err) };
      return false;
    } finally {
      busy.value = false;
    }
  }

  async function setSurface(surface: SurfaceKind): Promise<void> {
    currentSurface.value = surface;
    await applyDomSkin();
  }

  async function applySkin(skinId: SkinId | null): Promise<void> {
    urlSkinOverride.value = skinId;
    safeSessionSet(STORAGE_KEY_SKIN_OVERRIDE, skinId);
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
      clearUrlSkinOverride();
      if (previewThemeId.value) {
        previewThemeId.value = null;
        safeSessionSet(STORAGE_KEY_PREVIEW, null);
      }
      await applyDomSkin();
      const activated = activeThemeItem.value;
      message.value = {
        type: "ok",
        text:
          activated?.type === "spa"
            ? `已启用 SPA 独立主题「${activated.name}」，点击「归档站」即可访问全新前端（管理后台保留官方界面以确保安全）`
            : `已切换全站主题为「${activated?.name ?? themeId}」`,
      };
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
      activeThemeId.value = data.active_theme || "sakamichi";
      clearUrlSkinOverride();
      if (previewThemeId.value === themeId) {
        previewThemeId.value = null;
        safeSessionSet(STORAGE_KEY_PREVIEW, null);
      }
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
      }
      if (
        data.blog_card_style === "editorial" ||
        data.blog_card_style === "editorial-dark" ||
        data.blog_card_style === "classic"
      ) {
        blogCardStyle.value = data.blog_card_style;
      }
      if (typeof data.blog_card_footer === "string") {
        blogCardFooter.value = data.blog_card_footer;
      } else {
        defaultFrontend.value = mode;
      }
      message.value = {
        type: "ok",
        text: `已将全站默认入口路由切换为 ${defaultFrontend.value === "v2" ? "V2 新版" : "V1 旧版"}，访问 / 与 /archive 即刻生效`,
      };
      return true;
    } catch (err) {
      message.value = { type: "err", text: err instanceof Error ? err.message : String(err) };
      return false;
    } finally {
      busy.value = false;
    }
  }

  async function setBlogCardFooter(footer: string): Promise<boolean> {
    busy.value = true;
    message.value = null;
    try {
      const data = await apiRequest<ThemesApiResponse>("/api/themes/card-style", {
        method: "POST",
        body: { footer: footer.trim() },
      });
      blogCardFooter.value = typeof data.blog_card_footer === "string" ? data.blog_card_footer : footer.trim();
      message.value = {
        type: "ok",
        text: blogCardFooter.value
          ? `已保存站点外网地址 / 卡片底部水印：${blogCardFooter.value}（长图下载与自动推送即刻生效）`
          : "已清空站点外网地址 / 卡片底部水印",
      };
      return true;
    } catch (err) {
      message.value = { type: "err", text: err instanceof Error ? err.message : String(err) };
      return false;
    } finally {
      busy.value = false;
    }
  }

  async function setBlogCardStyle(style: BlogCardStyle): Promise<boolean> {
    busy.value = true;
    message.value = null;
    try {
      const data = await apiRequest<ThemesApiResponse>("/api/themes/card-style", {
        method: "POST",
        body: { style },
      });
      if (
        data.blog_card_style === "editorial" ||
        data.blog_card_style === "editorial-dark" ||
        data.blog_card_style === "classic"
      ) {
        blogCardStyle.value = data.blog_card_style;
      }
      if (typeof data.blog_card_footer === "string") {
        blogCardFooter.value = data.blog_card_footer;
      } else {
        blogCardStyle.value = style;
      }
      const labelMap: Record<BlogCardStyle, string> = {
        editorial: "日系纸媒（浅色）",
        "editorial-dark": "日系纸媒（深色）",
        classic: "经典暗色卡片",
      };
      message.value = {
        type: "ok",
        text: `已将自动推送博客长图风格切换为「${labelMap[blogCardStyle.value]}」，下次推送即刻生效`,
      };
      return true;
    } catch (err) {
      message.value = { type: "err", text: err instanceof Error ? err.message : String(err) };
      return false;
    } finally {
      busy.value = false;
    }
  }

  async function setColorScheme(next: "light" | "dark"): Promise<void> {
    if (!activePlugin.value.supportsLightMode) return;
    colorScheme.value = next;
    safeSet(STORAGE_KEY_THEME, next);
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
    themes,
    activeThemeId,
    previewThemeId,
    effectiveThemeId,
    isPreviewing,
    defaultFrontend,
    blogCardStyle,
    blogCardFooter,
    activeThemeItem,
    colorScheme,
    activeSkinId,
    activePlugin,
    busy,
    message,
    applyDomSkin,
    applySkin,
    loadServerThemes,
    setSurface,
    activateTheme,
    startPreview,
    exitPreview,
    saveThemeSettings,
    setDefaultFrontend,
    setBlogCardStyle,
    setBlogCardFooter,
    uploadThemeZip,
    deleteTheme,
    setColorScheme,
    toggleColorScheme,
  };
});
