import { describe, expect, it, vi } from "vitest";
import { formatNaira, formatQuantity, formatShortDate } from "../src/lib/format";
import {
  API_READONLY_CACHE,
  clearAppCaches,
  isCacheableApiPath,
} from "../src/lib/pwa/cache";
import { resolveTheme } from "../src/lib/theme";

describe("formatNaira and display formatters", () => {
  it("formats Nigerian Naira using Intl.NumberFormat('en-NG', { style: 'currency', currency: 'NGN' })", () => {
    const expected = new Intl.NumberFormat("en-NG", {
      style: "currency",
      currency: "NGN",
    }).format(120000);

    expect(formatNaira(120000)).toBe(expected);
    expect(formatNaira(2500.5)).toContain("2,500.50");
    expect(formatNaira(120000, { maximumFractionDigits: 0 })).toContain("120,000");
    expect(formatNaira(Number.NaN)).toBe(
      new Intl.NumberFormat("en-NG", {
        style: "currency",
        currency: "NGN",
      }).format(0),
    );
  });

  it("formats quantities cleanly with optional units and smart pluralisation", () => {
    expect(formatQuantity(4, "cartons")).toBe("4 cartons");
    expect(formatQuantity(2.5, "packs")).toBe("2.5 packs");
    expect(formatQuantity(1, "bale")).toBe("1 bale");
    expect(formatQuantity(2, "bale")).toBe("2 bales");
    expect(formatQuantity(3, "box")).toBe("3 boxes");
    expect(formatQuantity(0, "bag")).toBe("0 bags");
    expect(formatQuantity(5, "kg")).toBe("5 kg");
    expect(formatQuantity(12)).toBe("12");
  });

  it("formats ISO dates safely and returns invalid strings unchanged", () => {
    expect(formatShortDate("2026-12-28")).toContain("2026");
    expect(formatShortDate("not-a-date")).toBe("not-a-date");
  });
});

describe("PWA cache policy and theme resolution", () => {
  it("only allows read-only caching for /api/v1/dashboard and /api/v1/products (SECURITY S14)", () => {
    expect(isCacheableApiPath("/api/v1/dashboard")).toBe(true);
    expect(isCacheableApiPath("/api/v1/products")).toBe(true);
    expect(isCacheableApiPath("/api/v1/products/")).toBe(true);

    expect(isCacheableApiPath("/api/v1/auth/login")).toBe(false);
    expect(isCacheableApiPath("/api/v1/auth/refresh")).toBe(false);
    expect(isCacheableApiPath("/api/v1/auth/logout")).toBe(false);
    expect(isCacheableApiPath("/api/v1/notes")).toBe(false);
    expect(isCacheableApiPath("/api/v1/notes/812/confirm")).toBe(false);
    expect(isCacheableApiPath("/api/v1/products/42")).toBe(false);
    expect(isCacheableApiPath("/api/v1/transactions")).toBe(false);
    expect(isCacheableApiPath("/api/v1/shop")).toBe(false);
  });

  it("clears all Cache Storage buckets on logout", async () => {
    const deleteFn = vi.fn(async () => true);
    const fakeStorage = {
      keys: vi.fn(async () => [API_READONLY_CACHE, "stock-advisor-pages-v1"]),
      delete: deleteFn,
    } as unknown as CacheStorage;

    const removed = await clearAppCaches({ cacheStorage: fakeStorage });

    expect(removed).toEqual([API_READONLY_CACHE, "stock-advisor-pages-v1"]);
    expect(deleteFn).toHaveBeenCalledTimes(2);
    expect(deleteFn).toHaveBeenCalledWith(API_READONLY_CACHE);
    expect(deleteFn).toHaveBeenCalledWith("stock-advisor-pages-v1");
  });

  it("resolves theme preference accurately across system, light, and dark modes", () => {
    expect(resolveTheme("system", false)).toBe("light");
    expect(resolveTheme("system", true)).toBe("dark");
    expect(resolveTheme("light", true)).toBe("light");
    expect(resolveTheme("dark", false)).toBe("dark");
  });
});
