import { describe, expect, it } from "vitest";
import type { Dashboard } from "../src/lib/api/client";
import {
  buildCashflowSeries,
  buildInventoryHealthSummary,
  buildShopForecastSeries,
  buildStockCoverageRows,
} from "../src/lib/dashboard/analytics";

const SAMPLE_DASHBOARD: Dashboard = {
  products: [
    {
      product_id: 1,
      name: "Peak Milk",
      unit: "pack",
      cost_price: 2500,
      selling_price: 3000,
      stock_on_hand: 10,
    },
    {
      product_id: 2,
      name: "Indomie",
      unit: "carton",
      cost_price: 8000,
      selling_price: 9500,
      stock_on_hand: 30,
    },
    {
      product_id: 3,
      name: "Milo Refill",
      unit: "pack",
      cost_price: 1500,
      selling_price: 2000,
      stock_on_hand: 0,
    },
  ],
  forecasts: [
    {
      product_id: 1,
      model_name: "seasonal_naive",
      values: [5, 4, 4, 5, 6, 7, 5],
    },
    {
      product_id: 2,
      model_name: "seasonal_naive",
      values: [2, 2, 2, 2, 2, 3, 2],
    },
  ],
  restock_list: [
    {
      recommendation_id: 10,
      product_id: 1,
      status: "pending",
      reorder_point: 14,
      order_quantity: 4,
      estimated_cost: 120000,
    },
  ],
  slow_moving_product_ids: [],
  needs_more_sales_product_ids: [],
  recent_transactions: [
    {
      transaction_id: 1,
      type: "sale",
      amount: 15000,
      transaction_date: "2026-12-28",
    },
    {
      transaction_id: 2,
      type: "sale",
      amount: 9500,
      transaction_date: "2026-12-29",
    },
    {
      transaction_id: 3,
      type: "purchase",
      amount: 30000,
      transaction_date: "2026-12-29",
    },
    {
      transaction_id: 4,
      type: "expense",
      amount: 2500,
      transaction_date: "2026-12-29",
    },
  ],
};

describe("Overview analytics builders (FR9, E11-S5)", () => {
  it("aggregates 7-day shop forecast units, projected revenue, and peak day", () => {
    const series = buildShopForecastSeries(
      SAMPLE_DASHBOARD,
      new Date(2026, 11, 29),
    );
    expect(series.hasData).toBe(true);
    expect(series.productsWithForecast).toBe(2);
    expect(series.days).toHaveLength(7);
    // Peak Milk 7d = 36 packs * 3000 = 108,000; Indomie 7d = 15 cartons * 9500 = 142,500
    expect(series.totalUnits7d).toBe(51);
    expect(series.totalRevenue7d).toBe(250500);
    // Day 6 has Peak 7 + Indomie 3 = 10 units and 21,000 + 28,500 = 49,500 NGN
    expect(series.days[5]?.isPeakUnits).toBe(true);
    expect(series.days[5]?.isPeakRevenue).toBe(true);
    expect(series.days[5]?.projectedRevenueNgn).toBe(49500);
  });

  it("computes inventory health buckets and capital values accurately", () => {
    const health = buildInventoryHealthSummary(SAMPLE_DASHBOARD);
    expect(health.totalProducts).toBe(3);
    expect(health.totalUnitsOnHand).toBe(40);
    // Cost: 10*2500 + 30*8000 = 265,000; Retail: 10*3000 + 30*9500 = 315,000
    expect(health.totalCostValueNgn).toBe(265000);
    expect(health.totalRetailValueNgn).toBe(315000);
    const byKey = new Map(health.segments.map((s) => [s.key, s]));
    expect(byKey.get("restock")?.count).toBe(1);
    expect(byKey.get("healthy")?.count).toBe(1);
    expect(byKey.get("out_of_stock")?.count).toBe(1);
  });

  it("ranks stock coverage rows by urgency and passes server ROP verbatim", () => {
    const rows = buildStockCoverageRows(SAMPLE_DASHBOARD, 6);
    expect(rows).toHaveLength(3);
    // Peak Milk (pending restock, 10 / (36/7) = 1.9 days) and Milo (stock 0) come first
    expect(rows[0]?.name).toBe("Peak Milk");
    expect(rows[0]?.rop).toBe(14);
    expect(rows[0]?.urgency).toBe("critical");
    expect(rows[0]?.daysOfCover).toBe(1.9);
    expect(rows[2]?.name).toBe("Indomie");
    expect(rows[2]?.urgency).toBe("healthy");
  });

  it("aggregates recent transactions into chronological cashflow buckets", () => {
    const cashflow = buildCashflowSeries(SAMPLE_DASHBOARD.recent_transactions);
    expect(cashflow.hasData).toBe(true);
    expect(cashflow.totalSalesNgn).toBe(24500);
    expect(cashflow.totalPurchasesNgn).toBe(30000);
    expect(cashflow.totalExpensesNgn).toBe(2500);
    expect(cashflow.totalOutflowNgn).toBe(32500);
    expect(cashflow.netNgn).toBe(-8000);
    expect(cashflow.days).toHaveLength(2);
    expect(cashflow.days[0]?.dateIso).toBe("2026-12-28");
    expect(cashflow.days[1]?.dateIso).toBe("2026-12-29");
    expect(cashflow.days[1]?.outflowNgn).toBe(32500);
  });

  it("handles empty or undefined dashboard gracefully without NaN", () => {
    expect(buildShopForecastSeries(undefined).hasData).toBe(false);
    expect(buildInventoryHealthSummary(undefined).totalProducts).toBe(0);
    expect(buildStockCoverageRows(undefined)).toEqual([]);
    expect(buildCashflowSeries([]).hasData).toBe(false);
  });
});
