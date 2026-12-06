export interface SakamichiEngineAssets {
  triSlash: string;
  heroCards: string;
}

export interface SakamichiEngineOptions {
  onThemeChange?: (theme: "light" | "dark") => void;
}

export function mountSakamichiEngine(
  assets?: SakamichiEngineAssets,
  options?: SakamichiEngineOptions,
): () => void;
