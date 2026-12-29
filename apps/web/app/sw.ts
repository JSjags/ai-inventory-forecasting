import {
  CacheFirst,
  CacheableResponsePlugin,
  ExpirationPlugin,
  NetworkFirst,
  NetworkOnly,
  Serwist,
  type PrecacheEntry,
  type RuntimeCaching,
  type SerwistGlobalConfig,
} from "serwist";
import {
  API_READONLY_CACHE,
  APP_SHELL_PAGES_CACHE,
  APP_STATIC_ASSETS_CACHE,
  isCacheableApiPath,
} from "../src/lib/pwa/cache";

declare global {
  interface WorkerGlobalScope extends SerwistGlobalConfig {
    __SW_MANIFEST: (PrecacheEntry | string)[] | undefined;
  }
}

declare const self: WorkerGlobalScope & {
  addEventListener: typeof globalThis.addEventListener;
  clients?: {
    matchAll(options?: {
      type?: "window" | "worker" | "sharedworker" | "all";
      includeUncontrolled?: boolean;
    }): Promise<Array<{ postMessage(message: unknown): void }>>;
  };
};

/**
 * Runtime caching rules aligned strictly with SECURITY.md S14:
 * 1. ONLY GET `/api/v1/dashboard` and GET `/api/v1/products` use NetworkFirst
 *    so online mutations always see fresh server data immediately while offline
 *    opening still falls back cleanly to the last saved snapshot.
 * 2. ALL other `/api/*` requests (including `/api/v1/auth/*` and all mutations) use NetworkOnly.
 * 3. Cross-origin requests outside the allow-listed read-only endpoints use NetworkOnly.
 * 4. Same-origin static assets and app-shell pages are cached for offline opening.
 */
const runtimeCaching: RuntimeCaching[] = [
  {
    matcher: ({ request, url }) =>
      request.method === "GET" && isCacheableApiPath(url.pathname),
    handler: new NetworkFirst({
      cacheName: API_READONLY_CACHE,
      networkTimeoutSeconds: 4,
      plugins: [
        new CacheableResponsePlugin({ statuses: [200] }),
        new ExpirationPlugin({
          maxEntries: 16,
          maxAgeSeconds: 24 * 60 * 60,
        }),
      ],
    }),
  },
  {
    matcher: ({ url }) => url.pathname.startsWith("/api/"),
    handler: new NetworkOnly(),
  },
  {
    matcher: ({ sameOrigin }) => !sameOrigin,
    handler: new NetworkOnly(),
  },
  {
    matcher: ({ url, sameOrigin }) =>
      sameOrigin &&
      (url.pathname.startsWith("/_next/static/") ||
        /\.(?:png|svg|ico|webp|woff2?)$/i.test(url.pathname)),
    handler: new CacheFirst({
      cacheName: APP_STATIC_ASSETS_CACHE,
      plugins: [
        new CacheableResponsePlugin({ statuses: [200] }),
        new ExpirationPlugin({
          maxEntries: 64,
          maxAgeSeconds: 30 * 24 * 60 * 60,
        }),
      ],
    }),
  },
  {
    matcher: ({ request, url, sameOrigin }) =>
      sameOrigin &&
      request.method === "GET" &&
      !url.pathname.startsWith("/serwist/"),
    handler: new NetworkFirst({
      cacheName: APP_SHELL_PAGES_CACHE,
      networkTimeoutSeconds: 3,
      plugins: [
        new CacheableResponsePlugin({ statuses: [200] }),
        new ExpirationPlugin({
          maxEntries: 32,
          maxAgeSeconds: 7 * 24 * 60 * 60,
        }),
      ],
    }),
  },
  {
    matcher: /.*/i,
    handler: new NetworkOnly(),
  },
];

const serwist = new Serwist({
  precacheEntries: self.__SW_MANIFEST,
  skipWaiting: true,
  clientsClaim: true,
  navigationPreload: false,
  runtimeCaching,
});

serwist.addEventListeners();

// Background Sync listener (E11-S4, ARCHITECTURE.md §8):
// Because JWT access tokens live strictly in memory (SECURITY.md S14), the service
// worker delegates the actual authenticated POST /api/v1/notes flush back to open
// window clients when Background Sync fires.
self.addEventListener("sync", (event) => {
  const syncEvent = event as Event & {
    tag?: string;
    waitUntil?: (promise: Promise<unknown>) => void;
  };
  if (syncEvent.tag !== "flush-notes-outbox" || !self.clients) {
    return;
  }

  const notifyClients = self.clients
    .matchAll({ type: "window", includeUncontrolled: true })
    .then((windowClients) => {
      for (const client of windowClients) {
        client.postMessage({ type: "FLUSH_OUTBOX" });
      }
    });

  if (typeof syncEvent.waitUntil === "function") {
    syncEvent.waitUntil(notifyClients);
  }
});
