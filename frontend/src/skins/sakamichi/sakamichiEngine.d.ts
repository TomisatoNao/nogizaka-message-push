import type { ArchiveSection } from "@/core/stores/archive";
import type { AuthUser } from "@/core/stores/auth";

export interface SakamichiEngineAssets {
  triSlash: string;
  heroCards: string;
}

export interface SakamichiEngineInitialAuth {
  user: AuthUser | null;
  auth_enabled: boolean;
  capabilities: string[];
  isAdmin: boolean;
}

export interface SakamichiEngineOptions {
  onThemeChange?: (theme: "light" | "dark") => void;
  onSectionChange?: (section: ArchiveSection) => void;
  registerNavigate?: (fn: (section: ArchiveSection) => void) => void;
  initialAuth?: SakamichiEngineInitialAuth | null;
}

export function mountSakamichiEngine(
  assets?: SakamichiEngineAssets,
  options?: SakamichiEngineOptions,
): () => void;
