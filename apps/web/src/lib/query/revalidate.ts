import type { QueryClient } from "@tanstack/react-query";
import { clearReadonlyApiCache } from "../pwa/cache";

/**
 * Purges any cached read-only API snapshot in Cache Storage and forces
 * React Query to revalidate EVERY cached query across the entire app
 * (`shop`, `products`, `dashboard`, `notes`, `transactions`) so no view
 * can hold stale state after any mutation, no matter how subtle.
 */
export async function revalidateAllAppData(
  queryClient: QueryClient,
  cacheStorage?: CacheStorage,
): Promise<void> {
  await clearReadonlyApiCache(cacheStorage);
  await queryClient.invalidateQueries({
    refetchType: "all",
  });
}
