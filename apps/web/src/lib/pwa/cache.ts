import { clearOutbox } from "./outbox";

/**
 * Service Worker & Cache Storage helpers aligned with SECURITY.md S14.
 *
 * Security rule (S14):
 * - Precache only the app shell and static assets.
 * - Runtime-cache ONLY read-only GET responses for `/api/v1/dashboard`
 *   and `/api/v1/products`.
 * - NEVER cache `/api/v1/auth/*`, note submissions/confirmations, or any
 *   other authenticated API route.
 * - Clear caches on logout.
 */

export const API_READONLY_CACHE = "stock-advisor-api-readonly-v1";
export const APP_SHELL_PAGES_CACHE = "stock-advisor-pages-v1";
export const APP_STATIC_ASSETS_CACHE = "stock-advisor-static-v1";

export const ALLOWED_API_CACHE_PATHS = [
  "/api/v1/dashboard",
  "/api/v1/products",
] as const;

function normalizePathname(pathname: string): string {
  if (pathname.length > 1 && pathname.endsWith("/")) {
    return pathname.slice(0, -1);
  }
  return pathname;
}

/**
 * Returns true ONLY when the request pathname is one of the explicitly
 * permitted read-only API endpoints (`/api/v1/dashboard` or `/api/v1/products`).
 */
export function isCacheableApiPath(pathname: string): boolean {
  const normalized = normalizePathname(pathname);
  return (ALLOWED_API_CACHE_PATHS as readonly string[]).includes(normalized);
}

export interface ClearCachesOptions {
  /**
   * Optional CacheStorage implementation (defaults to `globalThis.caches`).
   * Useful for deterministic unit testing in Node.
   */
  cacheStorage?: CacheStorage;
  /**
   * Optional outbox clear hook (defaults to `clearOutbox`).
   */
  clearOutboxImpl?: () => Promise<void>;
}

/**
 * Purges all Cache Storage buckets AND clears the IndexedDB offline outbox
 * for the current origin (SECURITY.md S14).
 * Called on logout and available from Settings.
 * Safe to invoke in SSR or browsers without CacheStorage/IndexedDB support.
 */
export async function clearAppCaches(
  options: ClearCachesOptions = {},
): Promise<string[]> {
  const clearOutboxFn = options.clearOutboxImpl ?? (() => clearOutbox());
  try {
    await clearOutboxFn();
  } catch {
    // Do not block Cache Storage cleanup if IndexedDB is unavailable.
  }

  const storage =
    options.cacheStorage ??
    (typeof globalThis !== "undefined" && "caches" in globalThis
      ? globalThis.caches
      : undefined);

  if (!storage) {
    return [];
  }

  const keys = await storage.keys();
  const deleted: string[] = [];

  await Promise.all(
    keys.map(async (cacheName) => {
      const removed = await storage.delete(cacheName);
      if (removed) {
        deleted.push(cacheName);
      }
    }),
  );

  return deleted;
}

/**
 * Deletes ONLY the read-only API runtime cache (`API_READONLY_CACHE`) after any
 * successful write/mutation so subsequent fetches never see a stale cached
 * dashboard or products snapshot while keeping the app shell and offline outbox intact.
 */
export async function clearReadonlyApiCache(
  cacheStorage?: CacheStorage,
): Promise<boolean> {
  const storage =
    cacheStorage ??
    (typeof globalThis !== "undefined" && "caches" in globalThis
      ? globalThis.caches
      : undefined);

  if (!storage) {
    return false;
  }

  try {
    return await storage.delete(API_READONLY_CACHE);
  } catch {
    return false;
  }
}
