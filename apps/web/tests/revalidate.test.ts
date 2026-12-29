import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { API_READONLY_CACHE } from "../src/lib/pwa/cache";
import { revalidateAllAppData } from "../src/lib/query/revalidate";

describe("revalidateAllAppData", () => {
  it("clears the read-only API cache and invalidates every cached query", async () => {
    const queryClient = new QueryClient();
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
    const deleteSpy = vi.fn().mockResolvedValue(true);
    const fakeCaches = {
      delete: deleteSpy,
    } as unknown as CacheStorage;

    await revalidateAllAppData(queryClient, fakeCaches);

    expect(deleteSpy).toHaveBeenCalledWith(API_READONLY_CACHE);
    expect(invalidateSpy).toHaveBeenCalledWith({ refetchType: "all" });
  });
});
