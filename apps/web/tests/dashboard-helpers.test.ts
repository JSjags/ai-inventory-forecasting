import { describe, expect, it } from "vitest";
import type { Dashboard, Recommendation } from "../src/lib/api/client";
import {
  classifyProductStatus,
  computeTotalEstimatedCost,
  formatLastUpdated,
  formatModelLabel,
  getTodayIsoDate,
  normalizeForecastBars,
  sortRecommendations,
} from "../src/lib/dashboard/helpers";

describe("Dashboard helpers (E11-S5)", () => {
  describe("computeTotalEstimatedCost", () => {
    it("sums estimated_cost for pending recommendations only", () => {
      const recs: Recommendation[] = [
        {
          recommendation_id: 1,
          product_id: 10,
          status: "pending",
          estimated_cost: 120000,
        },
        {
          recommendation_id: 2,
          product_id: 11,
          status: "pending",
          estimated_cost: 45500.5,
        },
        {
          recommendation_id: 3,
          product_id: 12,
          status: "ordered",
          estimated_cost: 80000,
        },
        {
          recommendation_id: 4,
          product_id: 13,
          status: "received",
          estimated_cost: 25000,
        },
        {
          recommendation_id: 5,
          product_id: 14,
          status: "dismissed",
          estimated_cost: 10000,
        },
      ];

      expect(computeTotalEstimatedCost(recs)).toBe(165500.5);
    });

    it("handles empty, undefined, negative, and floating-point values safely", () => {
      expect(computeTotalEstimatedCost(undefined)).toBe(0);
      expect(computeTotalEstimatedCost(null)).toBe(0);
      expect(computeTotalEstimatedCost([])).toBe(0);

      const edgeRecs: Recommendation[] = [
        { status: "pending", estimated_cost: 0.1 },
        { status: "pending", estimated_cost: 0.2 },
        { status: "pending", estimated_cost: -500 },
        { status: "pending", estimated_cost: Number.NaN },
        { status: "pending", estimated_cost: undefined },
      ];
      expect(computeTotalEstimatedCost(edgeRecs)).toBe(0.3);
    });
  });

  describe("classifyProductStatus", () => {
    const dashboard: Dashboard = {
      products: [
        { product_id: 1, name: "Peak milk" },
        { product_id: 2, name: "Indomie" },
        { product_id: 3, name: "Old spice" },
        { product_id: 4, name: "New tea" },
        { product_id: 5, name: "Sugar" },
      ],
      restock_list: [
        { recommendation_id: 101, product_id: 1, status: "pending" },
        { recommendation_id: 102, product_id: 2, status: "ordered" },
        // Product 1 also has an ordered recommendation; pending takes precedence.
        { recommendation_id: 103, product_id: 1, status: "ordered" },
      ],
      slow_moving_product_ids: [3],
      needs_more_sales_product_ids: [4],
    };

    it("classifies restock, ordered, slow_moving, needs_more_sales, and healthy accurately", () => {
      expect(classifyProductStatus(1, dashboard)).toBe("restock");
      expect(classifyProductStatus(2, dashboard)).toBe("ordered");
      expect(classifyProductStatus(3, dashboard)).toBe("slow_moving");
      expect(classifyProductStatus(4, dashboard)).toBe("needs_more_sales");
      expect(classifyProductStatus(5, dashboard)).toBe("healthy");
    });

    it("falls back to healthy for missing productId or dashboard", () => {
      expect(classifyProductStatus(undefined, dashboard)).toBe("healthy");
      expect(classifyProductStatus(null, dashboard)).toBe("healthy");
      expect(classifyProductStatus(1, null)).toBe("healthy");
      expect(classifyProductStatus(1, undefined)).toBe("healthy");
    });
  });

  describe("normalizeForecastBars", () => {
    it("scales positive daily forecast values to percentage heights", () => {
      expect(normalizeForecastBars([5, 10, 2.5, 0, 10])).toEqual([
        50, 100, 25, 0, 100,
      ]);
      expect(normalizeForecastBars([4, 4, 4])).toEqual([100, 100, 100]);
    });

    it("handles all-zeros, empty arrays, negatives, and non-finite inputs safely", () => {
      expect(normalizeForecastBars([])).toEqual([]);
      expect(normalizeForecastBars(undefined)).toEqual([]);
      expect(normalizeForecastBars(null)).toEqual([]);
      expect(normalizeForecastBars([0, 0, 0, 0, 0, 0, 0])).toEqual([
        0, 0, 0, 0, 0, 0, 0,
      ]);
      expect(normalizeForecastBars([-3, Number.NaN, 0, Number.POSITIVE_INFINITY])).toEqual([
        0, 0, 0, 0,
      ]);
      expect(normalizeForecastBars([-2, 5, 10])).toEqual([0, 50, 100]);
    });
  });

  describe("formatLastUpdated", () => {
    it("returns 'Not updated yet' when timestamp is missing or zero", () => {
      expect(formatLastUpdated(0, 1_700_000_000_000)).toBe("Not updated yet");
      expect(formatLastUpdated(undefined, 1_700_000_000_000)).toBe(
        "Not updated yet",
      );
      expect(formatLastUpdated(null, 1_700_000_000_000)).toBe(
        "Not updated yet",
      );
    });

    it("returns 'Just now' under 60 seconds and 'N min ago' under 1 hour", () => {
      const now = Date.UTC(2026, 11, 28, 12, 0, 0);
      expect(formatLastUpdated(now, now)).toBe("Just now");
      expect(formatLastUpdated(now - 59_000, now)).toBe("Just now");
      // Future clock skew clamps safely to "Just now".
      expect(formatLastUpdated(now + 10_000, now)).toBe("Just now");

      expect(formatLastUpdated(now - 60_000, now)).toBe("1 min ago");
      expect(formatLastUpdated(now - 3 * 60_000 - 20_000, now)).toBe(
        "3 min ago",
      );
      expect(formatLastUpdated(now - 59 * 60_000, now)).toBe("59 min ago");
    });

    it("returns a formatted short time when 1+ hours ago on the same day, and includes date on earlier days", () => {
      const now = new Date(2026, 11, 28, 15, 30, 0).getTime();
      const twoHoursAgo = new Date(2026, 11, 28, 13, 30, 0).getTime();
      const yesterday = new Date(2026, 11, 27, 11, 15, 0).getTime();

      const sameDayLabel = formatLastUpdated(twoHoursAgo, now);
      expect(sameDayLabel).not.toBe("Just now");
      expect(sameDayLabel).not.toContain("min ago");
      expect(sameDayLabel).toMatch(/\d{1,2}:\d{2}/);

      const prevDayLabel = formatLastUpdated(yesterday, now);
      expect(prevDayLabel).toMatch(/27/);
      expect(prevDayLabel).toMatch(/\d{1,2}:\d{2}/);
    });
  });

  describe("supporting dashboard formatters", () => {
    it("formats model labels, local ISO date, and sorts recommendations pending-first", () => {
      expect(formatModelLabel("seasonal_naive")).toBe("Seasonal naive");
      expect(formatModelLabel("expected_weekly")).toBe("Expected weekly");
      expect(formatModelLabel("lightgbm")).toBe("LightGBM");
      expect(formatModelLabel("prophet")).toBe("Prophet");
      expect(formatModelLabel("custom_model")).toBe("Custom model");
      expect(formatModelLabel("")).toBe("Forecast");

      expect(getTodayIsoDate(new Date(2026, 0, 5))).toBe("2026-01-05");

      const sorted = sortRecommendations([
        { recommendation_id: 1, status: "ordered" },
        { recommendation_id: 2, status: "pending" },
        { recommendation_id: 3, status: "dismissed" },
        { recommendation_id: 4, status: "pending" },
      ]);
      expect(sorted.map((r) => r.recommendation_id)).toEqual([2, 4, 1]);
    });
  });
});
