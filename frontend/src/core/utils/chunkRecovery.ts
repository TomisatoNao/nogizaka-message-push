export const CHUNK_RECOVERY_STORAGE_KEY = "sakamichi_v2_chunk_recovery";
export const CHUNK_RECOVERY_COOLDOWN_MS = 15_000;

export interface ChunkRecoveryLocation {
  origin: string;
  pathname: string;
  search: string;
  hash: string;
  href: string;
  assign(url: string): void;
  reload(): void;
}

export type ChunkRecoveryStorage = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export interface ChunkRecoveryOptions {
  location?: ChunkRecoveryLocation;
  storage?: ChunkRecoveryStorage | null;
  now?: () => number;
  basePath?: string;
}

interface RecoveryRecord {
  target: string;
  ts: number;
}

const CHUNK_ERROR_PATTERNS: RegExp[] = [
  /Failed to fetch dynamically imported module/i,
  /error loading dynamically imported module/i,
  /Importing a module script failed/i,
  /Failed to load module script/i,
  /Unable to preload CSS for/i,
  /Loading (?:CSS )?chunk [\w-]+ failed/i,
];

function extractErrorMeta(error: unknown): { name: string; message: string } {
  if (typeof error === "string") {
    return { name: "", message: error };
  }
  if (error && typeof error === "object") {
    const maybe = error as { name?: unknown; message?: unknown };
    return {
      name: typeof maybe.name === "string" ? maybe.name : "",
      message: typeof maybe.message === "string" ? maybe.message : "",
    };
  }
  return { name: "", message: "" };
}

/**
 * Determine whether an error represents a stale/failed dynamic chunk or CSS preload.
 */
export function isChunkLoadError(error: unknown): boolean {
  const { name, message } = extractErrorMeta(error);
  if (name === "ChunkLoadError") {
    return true;
  }
  if (!message) {
    return false;
  }
  return CHUNK_ERROR_PATTERNS.some((pattern) => pattern.test(message));
}

/**
 * Normalize an in-app target path into a same-origin `/v2/...` URL.
 */
export function resolveV2TargetUrl(
  targetPath: string | null | undefined,
  loc: ChunkRecoveryLocation,
  basePath = "/v2",
): URL {
  const fallback = new URL(loc.href);
  const raw = typeof targetPath === "string" ? targetPath.trim() : "";
  if (!raw) {
    return fallback;
  }

  if (/^https?:\/\//i.test(raw)) {
    try {
      const parsed = new URL(raw);
      return parsed.origin === loc.origin ? parsed : fallback;
    } catch {
      return fallback;
    }
  }

  const base = basePath.replace(/\/+$/, "");
  const withLeadingSlash = raw.startsWith("/") ? raw : `/${raw}`;
  const hasBase =
    !base ||
    withLeadingSlash === base ||
    withLeadingSlash.startsWith(`${base}/`) ||
    withLeadingSlash.startsWith(`${base}?`) ||
    withLeadingSlash.startsWith(`${base}#`);
  const normalized = hasBase ? withLeadingSlash : `${base}${withLeadingSlash}`;

  try {
    const resolved = new URL(normalized, loc.origin);
    return resolved.origin === loc.origin ? resolved : fallback;
  } catch {
    return fallback;
  }
}

function getDefaultLocation(): ChunkRecoveryLocation | undefined {
  if (typeof window === "undefined") {
    return undefined;
  }
  return window.location;
}

function getDefaultStorage(): ChunkRecoveryStorage | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

function parseRecoveryRecord(raw: string | null): RecoveryRecord | null {
  if (!raw) {
    return null;
  }
  try {
    const parsed = JSON.parse(raw) as Partial<RecoveryRecord>;
    if (
      parsed &&
      typeof parsed.target === "string" &&
      typeof parsed.ts === "number" &&
      Number.isFinite(parsed.ts)
    ) {
      return { target: parsed.target, ts: parsed.ts };
    }
  } catch {
    // Ignore malformed sessionStorage payload.
  }
  return null;
}

/**
 * Create an isolated stale-chunk recovery controller with anti-loop cooldown protection.
 */
export function createChunkRecoveryController(options: ChunkRecoveryOptions = {}) {
  let pendingTargetPath: string | null = null;
  let recovering = false;

  const getLocation = (): ChunkRecoveryLocation | undefined =>
    options.location ?? getDefaultLocation();

  const getStorage = (): ChunkRecoveryStorage | null =>
    "storage" in options ? (options.storage ?? null) : getDefaultStorage();

  const now = options.now ?? (() => Date.now());
  const basePath = options.basePath ?? "/v2";

  function setPendingNavigationTarget(fullPath: string | null): void {
    pendingTargetPath = fullPath;
  }

  function clearChunkRecoveryGuard(fullPath?: string): void {
    const storage = getStorage();
    if (!storage) {
      return;
    }
    try {
      if (fullPath === undefined) {
        storage.removeItem(CHUNK_RECOVERY_STORAGE_KEY);
        return;
      }
      const loc = getLocation();
      if (!loc) {
        return;
      }
      const record = parseRecoveryRecord(storage.getItem(CHUNK_RECOVERY_STORAGE_KEY));
      if (!record) {
        return;
      }
      const targetUrl = resolveV2TargetUrl(fullPath, loc, basePath);
      const targetKey = `${targetUrl.pathname}${targetUrl.search}`;
      if (record.target === targetKey) {
        storage.removeItem(CHUNK_RECOVERY_STORAGE_KEY);
      }
    } catch {
      // Ignore storage access errors.
    }
  }

  function recoverFromChunkError(targetPath?: string | null): boolean {
    if (recovering) {
      return true;
    }

    const loc = getLocation();
    const storage = getStorage();
    if (!loc || !storage) {
      return false;
    }

    const effectiveTarget = targetPath ?? pendingTargetPath;
    const targetUrl = resolveV2TargetUrl(effectiveTarget, loc, basePath);
    const targetKey = `${targetUrl.pathname}${targetUrl.search}`;
    const nowMs = now();

    try {
      const existing = parseRecoveryRecord(storage.getItem(CHUNK_RECOVERY_STORAGE_KEY));
      if (
        existing &&
        existing.target === targetKey &&
        nowMs - existing.ts >= 0 &&
        nowMs - existing.ts < CHUNK_RECOVERY_COOLDOWN_MS
      ) {
        return false;
      }
      storage.setItem(
        CHUNK_RECOVERY_STORAGE_KEY,
        JSON.stringify({ target: targetKey, ts: nowMs } satisfies RecoveryRecord),
      );
    } catch {
      // Never risk an infinite reload loop if sessionStorage is unavailable.
      return false;
    }

    recovering = true;
    if (targetUrl.pathname === loc.pathname && targetUrl.search === loc.search) {
      loc.reload();
    } else {
      loc.assign(targetUrl.href);
    }
    return true;
  }

  function installVitePreloadErrorListener(targetWindow?: EventTarget): () => void {
    const target = targetWindow ?? (typeof window !== "undefined" ? window : undefined);
    if (!target) {
      return () => {};
    }

    const onPreloadError = (event: Event): void => {
      if (recoverFromChunkError(pendingTargetPath)) {
        event.preventDefault();
      }
    };

    target.addEventListener("vite:preloadError", onPreloadError);
    return () => {
      target.removeEventListener("vite:preloadError", onPreloadError);
    };
  }

  return {
    setPendingNavigationTarget,
    clearChunkRecoveryGuard,
    recoverFromChunkError,
    installVitePreloadErrorListener,
  };
}

let defaultController: ReturnType<typeof createChunkRecoveryController> | null = null;

function getDefaultController() {
  if (!defaultController) {
    defaultController = createChunkRecoveryController();
  }
  return defaultController;
}

export function setPendingNavigationTarget(fullPath: string | null): void {
  getDefaultController().setPendingNavigationTarget(fullPath);
}

export function clearChunkRecoveryGuard(fullPath?: string): void {
  getDefaultController().clearChunkRecoveryGuard(fullPath);
}

export function recoverFromChunkError(targetPath?: string | null): boolean {
  return getDefaultController().recoverFromChunkError(targetPath);
}

export function installVitePreloadErrorListener(targetWindow?: EventTarget): () => void {
  return getDefaultController().installVitePreloadErrorListener(targetWindow);
}
