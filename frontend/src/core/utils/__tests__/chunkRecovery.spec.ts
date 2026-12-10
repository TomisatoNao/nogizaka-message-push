import { describe, expect, it, vi } from "vitest";
import {
  CHUNK_RECOVERY_COOLDOWN_MS,
  CHUNK_RECOVERY_STORAGE_KEY,
  createChunkRecoveryController,
  isChunkLoadError,
  type ChunkRecoveryLocation,
  type ChunkRecoveryStorage,
} from "@/core/utils/chunkRecovery";

function createMockLocation(initialHref = "http://example.test/v2/admin"): ChunkRecoveryLocation & {
  assign: ReturnType<typeof vi.fn>;
  reload: ReturnType<typeof vi.fn>;
} {
  const url = new URL(initialHref);
  return {
    origin: url.origin,
    pathname: url.pathname,
    search: url.search,
    hash: url.hash,
    href: url.href,
    assign: vi.fn(),
    reload: vi.fn(),
  };
}

function createMemoryStorage(): ChunkRecoveryStorage {
  const map = new Map<string, string>();
  return {
    getItem: (key) => map.get(key) ?? null,
    setItem: (key, value) => {
      map.set(key, value);
    },
    removeItem: (key) => {
      map.delete(key);
    },
  };
}

describe("chunkRecovery", () => {
  describe("isChunkLoadError", () => {
    it("matches browser dynamic-import, Vite preload, and ChunkLoadError signatures", () => {
      expect(
        isChunkLoadError(
          new TypeError(
            "Failed to fetch dynamically imported module: http://example.test/v2/assets/ArchiveView-CAIFT7d5.js",
          ),
        ),
      ).toBe(true);
      expect(
        isChunkLoadError(new Error("error loading dynamically imported module")),
      ).toBe(true);
      expect(
        isChunkLoadError(new Error("Importing a module script failed.")),
      ).toBe(true);
      expect(
        isChunkLoadError(new Error("Failed to load module script")),
      ).toBe(true);
      expect(
        isChunkLoadError(new Error("Unable to preload CSS for /v2/assets/ArchiveView.css")),
      ).toBe(true);
      expect(
        isChunkLoadError(new Error("Loading CSS chunk 42 failed")),
      ).toBe(true);
      const namedErr = new Error("something went wrong");
      namedErr.name = "ChunkLoadError";
      expect(isChunkLoadError(namedErr)).toBe(true);
    });

    it("rejects unrelated errors and empty values", () => {
      expect(isChunkLoadError(new TypeError("Cannot read properties of undefined"))).toBe(false);
      expect(isChunkLoadError(new Error("Request failed with status 500"))).toBe(false);
      expect(isChunkLoadError("")).toBe(false);
      expect(isChunkLoadError(null)).toBe(false);
      expect(isChunkLoadError(undefined)).toBe(false);
    });
  });

  describe("recoverFromChunkError", () => {
    it("navigates via location.assign to the intended /v2 route including query params", () => {
      const location = createMockLocation("http://example.test/v2/admin");
      const storage = createMemoryStorage();
      const controller = createChunkRecoveryController({
        location,
        storage,
        now: () => 1_000,
      });

      expect(controller.recoverFromChunkError("/archive")).toBe(true);
      expect(location.assign).toHaveBeenCalledTimes(1);
      expect(location.assign).toHaveBeenCalledWith("http://example.test/v2/archive");
      expect(location.reload).not.toHaveBeenCalled();

      const location2 = createMockLocation("http://example.test/v2/admin");
      const controller2 = createChunkRecoveryController({
        location: location2,
        storage: createMemoryStorage(),
        now: () => 1_000,
      });
      expect(controller2.recoverFromChunkError("/archive?tab=blogs")).toBe(true);
      expect(location2.assign).toHaveBeenCalledWith("http://example.test/v2/archive?tab=blogs");
    });

    it("calls location.reload when target matches current pathname and search even if hash differs", () => {
      const location = createMockLocation("http://example.test/v2/admin?tab=security#top");
      const storage = createMemoryStorage();
      const controller = createChunkRecoveryController({
        location,
        storage,
        now: () => 1_000,
      });

      expect(controller.recoverFromChunkError("/admin?tab=security#section")).toBe(true);
      expect(location.reload).toHaveBeenCalledTimes(1);
      expect(location.assign).not.toHaveBeenCalled();
    });

    it("blocks duplicate recovery within cooldown window, allows after cooldown or for different target", () => {
      const storage = createMemoryStorage();
      let currentTime = 10_000;

      const controller1 = createChunkRecoveryController({
        location: createMockLocation("http://example.test/v2/admin"),
        storage,
        now: () => currentTime,
      });
      expect(controller1.recoverFromChunkError("/archive")).toBe(true);

      // Simulate freshly reloaded page hitting the same chunk error within cooldown
      currentTime += CHUNK_RECOVERY_COOLDOWN_MS - 1;
      const loc2 = createMockLocation("http://example.test/v2/admin");
      const controller2 = createChunkRecoveryController({
        location: loc2,
        storage,
        now: () => currentTime,
      });
      expect(controller2.recoverFromChunkError("/archive")).toBe(false);
      expect(loc2.assign).not.toHaveBeenCalled();
      expect(loc2.reload).not.toHaveBeenCalled();

      // Different target is allowed immediately
      const loc3 = createMockLocation("http://example.test/v2/admin");
      const controller3 = createChunkRecoveryController({
        location: loc3,
        storage,
        now: () => currentTime,
      });
      expect(controller3.recoverFromChunkError("/login")).toBe(true);
      expect(loc3.assign).toHaveBeenCalledWith("http://example.test/v2/login");

      // After cooldown expires, original target is allowed again
      currentTime += 1;
      const loc4 = createMockLocation("http://example.test/v2/admin");
      const controller4 = createChunkRecoveryController({
        location: loc4,
        storage,
        now: () => currentTime,
      });
      expect(controller4.recoverFromChunkError("/login")).toBe(false);
      currentTime += CHUNK_RECOVERY_COOLDOWN_MS;
      expect(controller4.recoverFromChunkError("/login")).toBe(true);
      expect(loc4.assign).toHaveBeenCalledTimes(1);
    });

    it("clears guard only when fullPath matches the stored target", () => {
      const storage = createMemoryStorage();
      const nowMs = 50_000;

      const c1 = createChunkRecoveryController({
        location: createMockLocation("http://example.test/v2/admin"),
        storage,
        now: () => nowMs,
      });
      expect(c1.recoverFromChunkError("/archive")).toBe(true);
      expect(storage.getItem(CHUNK_RECOVERY_STORAGE_KEY)).not.toBeNull();

      // Unrelated route completion does not clear the /v2/archive guard
      const c2 = createChunkRecoveryController({
        location: createMockLocation("http://example.test/v2/admin"),
        storage,
        now: () => nowMs + 1_000,
      });
      c2.clearChunkRecoveryGuard("/admin?tab=overview");
      expect(storage.getItem(CHUNK_RECOVERY_STORAGE_KEY)).not.toBeNull();
      expect(c2.recoverFromChunkError("/archive")).toBe(false);

      // Matching route completion clears the guard, allowing immediate future recovery
      c2.clearChunkRecoveryGuard("/archive");
      expect(storage.getItem(CHUNK_RECOVERY_STORAGE_KEY)).toBeNull();
      expect(c2.recoverFromChunkError("/archive")).toBe(true);
    });

    it("returns false safely when sessionStorage throws on getItem or setItem", () => {
      const location1 = createMockLocation("http://example.test/v2/admin");
      const brokenGetStorage: ChunkRecoveryStorage = {
        getItem: () => {
          throw new Error("SecurityError");
        },
        setItem: vi.fn(),
        removeItem: vi.fn(),
      };
      const c1 = createChunkRecoveryController({
        location: location1,
        storage: brokenGetStorage,
        now: () => 1_000,
      });
      expect(c1.recoverFromChunkError("/archive")).toBe(false);
      expect(location1.assign).not.toHaveBeenCalled();
      expect(location1.reload).not.toHaveBeenCalled();

      const location2 = createMockLocation("http://example.test/v2/admin");
      const brokenSetStorage: ChunkRecoveryStorage = {
        getItem: () => null,
        setItem: () => {
          throw new Error("QuotaExceededError");
        },
        removeItem: vi.fn(),
      };
      const c2 = createChunkRecoveryController({
        location: location2,
        storage: brokenSetStorage,
        now: () => 1_000,
      });
      expect(c2.recoverFromChunkError("/archive")).toBe(false);
      expect(location2.assign).not.toHaveBeenCalled();
      expect(location2.reload).not.toHaveBeenCalled();
    });

    it("falls back to current origin URL when given an external cross-origin URL", () => {
      const location = createMockLocation("http://example.test/v2/admin");
      const storage = createMemoryStorage();
      const controller = createChunkRecoveryController({
        location,
        storage,
        now: () => 1_000,
      });

      expect(controller.recoverFromChunkError("https://evil.example/phish")).toBe(true);
      expect(location.reload).toHaveBeenCalledTimes(1);
      expect(location.assign).not.toHaveBeenCalled();
    });
  });

  describe("installVitePreloadErrorListener", () => {
    it("navigates to pendingNavigationTarget and calls preventDefault on vite:preloadError", () => {
      const location = createMockLocation("http://example.test/v2/admin");
      const storage = createMemoryStorage();
      const target = new EventTarget();
      const controller = createChunkRecoveryController({
        location,
        storage,
        now: () => 1_000,
      });

      const dispose = controller.installVitePreloadErrorListener(target);
      controller.setPendingNavigationTarget("/archive");

      const event = new Event("vite:preloadError", { cancelable: true });
      target.dispatchEvent(event);

      expect(event.defaultPrevented).toBe(true);
      expect(location.assign).toHaveBeenCalledTimes(1);
      expect(location.assign).toHaveBeenCalledWith("http://example.test/v2/archive");
      expect(location.reload).not.toHaveBeenCalled();

      dispose();
    });

    it("reloads current URL when pendingNavigationTarget is null (e.g. async component inside current view)", () => {
      const location = createMockLocation("http://example.test/v2/admin?tab=security");
      const storage = createMemoryStorage();
      const target = new EventTarget();
      const controller = createChunkRecoveryController({
        location,
        storage,
        now: () => 1_000,
      });

      const dispose = controller.installVitePreloadErrorListener(target);
      controller.setPendingNavigationTarget(null);

      const event = new Event("vite:preloadError", { cancelable: true });
      target.dispatchEvent(event);

      expect(event.defaultPrevented).toBe(true);
      expect(location.reload).toHaveBeenCalledTimes(1);
      expect(location.assign).not.toHaveBeenCalled();

      dispose();
    });

    it("does not preventDefault when blocked by the anti-loop guard", () => {
      const storage = createMemoryStorage();
      const target = new EventTarget();
      const firstLoc = createMockLocation("http://example.test/v2/admin");
      const firstController = createChunkRecoveryController({
        location: firstLoc,
        storage,
        now: () => 1_000,
      });
      expect(firstController.recoverFromChunkError("/archive")).toBe(true);

      const secondLoc = createMockLocation("http://example.test/v2/admin");
      const secondController = createChunkRecoveryController({
        location: secondLoc,
        storage,
        now: () => 2_000,
      });
      const dispose = secondController.installVitePreloadErrorListener(target);
      secondController.setPendingNavigationTarget("/archive");

      const event = new Event("vite:preloadError", { cancelable: true });
      target.dispatchEvent(event);

      expect(event.defaultPrevented).toBe(false);
      expect(secondLoc.assign).not.toHaveBeenCalled();
      expect(secondLoc.reload).not.toHaveBeenCalled();

      dispose();
    });

    it("deduplicates chained vite:preloadError and router.onError calls in the same page session", () => {
      const location = createMockLocation("http://example.test/v2/admin");
      const storage = createMemoryStorage();
      const target = new EventTarget();
      const controller = createChunkRecoveryController({
        location,
        storage,
        now: () => 1_000,
      });

      const dispose = controller.installVitePreloadErrorListener(target);
      controller.setPendingNavigationTarget("/archive");

      const event = new Event("vite:preloadError", { cancelable: true });
      target.dispatchEvent(event);

      expect(controller.recoverFromChunkError("/archive")).toBe(true);
      expect(location.assign).toHaveBeenCalledTimes(1);
      expect(location.reload).not.toHaveBeenCalled();

      dispose();
    });
  });
});
