import type { Dashboard, Product, Transaction } from "../api/client";
import { classifyProductStatus, type ProductDashboardStatus } from "./helpers";

export interface ShopForecastDayPoint {
  dayIndex: number;
  dayLabel: string;
  shortDate: string;
  totalUnits: number;
  projectedRevenueNgn: number;
  activeProductCount: number;
  isPeakUnits: boolean;
  isPeakRevenue: boolean;
}

export interface ShopForecastSeries {
  days: ShopForecastDayPoint[];
  totalUnits7d: number;
  totalRevenue7d: number;
  productsWithForecast: number;
  hasData: boolean;
}

export type InventoryHealthKey =
  | "healthy"
  | "restock"
  | "ordered"
  | "slow_moving"
  | "needs_more_sales"
  | "out_of_stock";

export interface InventoryHealthSegment {
  key: InventoryHealthKey;
  label: string;
  count: number;
  sharePct: number;
  costValueNgn: number;
}

export interface InventoryHealthSummary {
  totalProducts: number;
  totalUnitsOnHand: number;
  totalCostValueNgn: number;
  totalRetailValueNgn: number;
  segments: InventoryHealthSegment[];
}

export interface StockCoverageRow {
  productId: number;
  name: string;
  unit: string;
  status: ProductDashboardStatus;
  stockOnHand: number;
  sevenDayDemand: number;
  avgDailyDemand: number;
  daysOfCover: number | null;
  rop: number | null;
  stockPctOfScale: number;
  demandPctOfScale: number;
  ropPctOfScale: number | null;
  urgency: "critical" | "warning" | "healthy" | "nodata";
}

export interface CashflowDayBucket {
  dateIso: string;
  shortLabel: string;
  salesNgn: number;
  purchasesNgn: number;
  expensesNgn: number;
  outflowNgn: number;
  netNgn: number;
}

export interface CashflowSeries {
  days: CashflowDayBucket[];
  totalSalesNgn: number;
  totalPurchasesNgn: number;
  totalExpensesNgn: number;
  totalOutflowNgn: number;
  netNgn: number;
  transactionCount: number;
  hasData: boolean;
}

function safeNonNegative(value: number | undefined | null): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0
    ? value
    : 0;
}

function roundMoney(value: number): number {
  return Math.round(value * 100) / 100;
}

function roundOneDecimal(value: number): number {
  return Math.round(value * 10) / 10;
}

const WEEKDAY_FORMATTER = new Intl.DateTimeFormat("en-NG", {
  weekday: "short",
});

const SHORT_DATE_FORMATTER = new Intl.DateTimeFormat("en-NG", {
  day: "numeric",
  month: "short",
});

function formatShortIsoDate(isoDate: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(isoDate);
  if (!match) {
    return isoDate;
  }
  const parsed = new Date(
    Number(match[1]),
    Number(match[2]) - 1,
    Number(match[3]),
  );
  if (Number.isNaN(parsed.getTime())) {
    return isoDate;
  }
  return SHORT_DATE_FORMATTER.format(parsed);
}

/**
 * Aggregates stored 7-day daily demand forecasts across all active shop products
 * into daily expected units and projected Naira revenue (units * selling_price).
 */
export function buildShopForecastSeries(
  dashboard: Dashboard | undefined | null,
  now: Date = new Date(),
): ShopForecastSeries {
  const products = dashboard?.products ?? [];
  const forecasts = dashboard?.forecasts ?? [];

  const priceByProductId = new Map<number, number>();
  for (const product of products) {
    if (product.product_id !== undefined) {
      priceByProductId.set(
        product.product_id,
        safeNonNegative(product.selling_price),
      );
    }
  }

  const dailyUnits = [0, 0, 0, 0, 0, 0, 0];
  const dailyRevenue = [0, 0, 0, 0, 0, 0, 0];
  const dailyCounts = [0, 0, 0, 0, 0, 0, 0];
  let productsWithForecast = 0;

  for (const entry of forecasts) {
    const vals = entry.values ?? [];
    if (vals.length === 0) {
      continue;
    }
    const sellingPrice =
      entry.product_id !== undefined
        ? (priceByProductId.get(entry.product_id) ?? 0)
        : 0;

    let contributed = false;
    for (let day = 0; day < 7; day += 1) {
      const units = safeNonNegative(vals[day]);
      if (units > 0) {
        dailyUnits[day] = (dailyUnits[day] ?? 0) + units;
        dailyRevenue[day] = (dailyRevenue[day] ?? 0) + units * sellingPrice;
        dailyCounts[day] = (dailyCounts[day] ?? 0) + 1;
        contributed = true;
      }
    }
    if (contributed) {
      productsWithForecast += 1;
    }
  }

  let maxUnits = 0;
  let maxRevenue = 0;
  for (let i = 0; i < 7; i += 1) {
    if ((dailyUnits[i] ?? 0) > maxUnits) {
      maxUnits = dailyUnits[i] ?? 0;
    }
    if ((dailyRevenue[i] ?? 0) > maxRevenue) {
      maxRevenue = dailyRevenue[i] ?? 0;
    }
  }

  const baseDate = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const days: ShopForecastDayPoint[] = [];
  let totalUnits7d = 0;
  let totalRevenue7d = 0;

  for (let i = 0; i < 7; i += 1) {
    const targetDate = new Date(baseDate);
    targetDate.setDate(baseDate.getDate() + i + 1);

    const units = roundOneDecimal(dailyUnits[i] ?? 0);
    const revenue = roundMoney(dailyRevenue[i] ?? 0);
    totalUnits7d += units;
    totalRevenue7d += revenue;

    days.push({
      dayIndex: i + 1,
      dayLabel: WEEKDAY_FORMATTER.format(targetDate),
      shortDate: SHORT_DATE_FORMATTER.format(targetDate),
      totalUnits: units,
      projectedRevenueNgn: revenue,
      activeProductCount: dailyCounts[i] ?? 0,
      isPeakUnits: maxUnits > 0 && (dailyUnits[i] ?? 0) === maxUnits,
      isPeakRevenue: maxRevenue > 0 && (dailyRevenue[i] ?? 0) === maxRevenue,
    });
  }

  return {
    days,
    totalUnits7d: roundOneDecimal(totalUnits7d),
    totalRevenue7d: roundMoney(totalRevenue7d),
    productsWithForecast,
    hasData: totalUnits7d > 0,
  };
}

const HEALTH_SEGMENT_META: ReadonlyArray<{
  key: InventoryHealthKey;
  label: string;
}> = [
  { key: "healthy", label: "In stock" },
  { key: "restock", label: "Restock due" },
  { key: "ordered", label: "On order" },
  { key: "out_of_stock", label: "Out of stock" },
  { key: "slow_moving", label: "Slow-moving" },
  { key: "needs_more_sales", label: "More sales needed" },
];

/**
 * Classifies every active product into an inventory health bucket and computes
 * total capital held at cost price vs potential retail value.
 */
export function buildInventoryHealthSummary(
  dashboard: Dashboard | undefined | null,
): InventoryHealthSummary {
  const products = dashboard?.products ?? [];
  const counts = new Map<InventoryHealthKey, number>();
  const costValues = new Map<InventoryHealthKey, number>();

  for (const meta of HEALTH_SEGMENT_META) {
    counts.set(meta.key, 0);
    costValues.set(meta.key, 0);
  }

  let totalUnitsOnHand = 0;
  let totalCostValueNgn = 0;
  let totalRetailValueNgn = 0;

  for (const product of products) {
    const stock = safeNonNegative(product.stock_on_hand);
    const cost = safeNonNegative(product.cost_price);
    const selling = safeNonNegative(product.selling_price);
    const itemCostVal = stock * cost;
    const itemRetailVal = stock * selling;

    totalUnitsOnHand += stock;
    totalCostValueNgn += itemCostVal;
    totalRetailValueNgn += itemRetailVal;

    const baseStatus = classifyProductStatus(product.product_id, dashboard);
    const bucket: InventoryHealthKey =
      baseStatus === "healthy" && stock <= 0 ? "out_of_stock" : baseStatus;

    counts.set(bucket, (counts.get(bucket) ?? 0) + 1);
    costValues.set(bucket, (costValues.get(bucket) ?? 0) + itemCostVal);
  }

  const totalProducts = products.length;
  const segments: InventoryHealthSegment[] = HEALTH_SEGMENT_META.map(
    ({ key, label }) => {
      const count = counts.get(key) ?? 0;
      const sharePct =
        totalProducts > 0 ? Math.round((count / totalProducts) * 100) : 0;
      return {
        key,
        label,
        count,
        sharePct,
        costValueNgn: roundMoney(costValues.get(key) ?? 0),
      };
    },
  ).filter((seg) => seg.count > 0);

  return {
    totalProducts,
    totalUnitsOnHand: roundOneDecimal(totalUnitsOnHand),
    totalCostValueNgn: roundMoney(totalCostValueNgn),
    totalRetailValueNgn: roundMoney(totalRetailValueNgn),
    segments,
  };
}

/**
 * Ranks products by stock runway urgency, comparing current stock on hand against
 * 7-day expected demand and server-computed ROP (from `restock_list`).
 * Never computes ROP/SS/Q on the client.
 */
export function buildStockCoverageRows(
  dashboard: Dashboard | undefined | null,
  limit: number = 6,
): StockCoverageRow[] {
  const products = dashboard?.products ?? [];
  if (products.length === 0) {
    return [];
  }

  const forecastMap = new Map<number, number[]>();
  for (const fc of dashboard?.forecasts ?? []) {
    if (fc.product_id !== undefined && fc.values) {
      forecastMap.set(fc.product_id, fc.values);
    }
  }

  const ropByProductId = new Map<number, number>();
  for (const rec of dashboard?.restock_list ?? []) {
    if (
      rec.product_id !== undefined &&
      typeof rec.reorder_point === "number" &&
      Number.isFinite(rec.reorder_point) &&
      rec.reorder_point > 0 &&
      !ropByProductId.has(rec.product_id)
    ) {
      ropByProductId.set(rec.product_id, rec.reorder_point);
    }
  }

  const rows: StockCoverageRow[] = products
    .filter((p): p is Product & { product_id: number } => p.product_id !== undefined)
    .map((product) => {
      const stockOnHand = safeNonNegative(product.stock_on_hand);
      const values = forecastMap.get(product.product_id) ?? [];
      const sevenDayDemand = roundOneDecimal(
        values
          .slice(0, 7)
          .reduce((sum, val) => sum + safeNonNegative(val), 0),
      );
      const avgDailyDemand = sevenDayDemand > 0 ? sevenDayDemand / 7 : 0;
      const daysOfCover =
        avgDailyDemand > 0
          ? roundOneDecimal(stockOnHand / avgDailyDemand)
          : null;
      const rop = ropByProductId.get(product.product_id) ?? null;
      const status = classifyProductStatus(product.product_id, dashboard);

      const scaleMax = Math.max(stockOnHand, sevenDayDemand, rop ?? 0, 1);
      const stockPctOfScale = Math.min(
        100,
        Math.round((stockOnHand / scaleMax) * 100),
      );
      const demandPctOfScale = Math.min(
        100,
        Math.round((sevenDayDemand / scaleMax) * 100),
      );
      const ropPctOfScale =
        rop !== null ? Math.min(100, Math.round((rop / scaleMax) * 100)) : null;

      let urgency: StockCoverageRow["urgency"] = "nodata";
      if (stockOnHand <= 0 || status === "restock") {
        urgency = "critical";
      } else if (daysOfCover !== null && daysOfCover <= 3) {
        urgency = "critical";
      } else if (
        status === "ordered" ||
        (daysOfCover !== null && daysOfCover <= 7)
      ) {
        urgency = "warning";
      } else if (daysOfCover !== null) {
        urgency = "healthy";
      }

      return {
        productId: product.product_id,
        name: product.name ?? `Product #${String(product.product_id)}`,
        unit: product.unit ?? "unit",
        status,
        stockOnHand,
        sevenDayDemand,
        avgDailyDemand: roundOneDecimal(avgDailyDemand),
        daysOfCover,
        rop,
        stockPctOfScale,
        demandPctOfScale,
        ropPctOfScale,
        urgency,
      };
    });

  const urgencyRank: Record<StockCoverageRow["urgency"], number> = {
    critical: 0,
    warning: 1,
    healthy: 2,
    nodata: 3,
  };

  rows.sort((a, b) => {
    const rankDiff = urgencyRank[a.urgency] - urgencyRank[b.urgency];
    if (rankDiff !== 0) {
      return rankDiff;
    }
    const aCover = a.daysOfCover ?? Number.POSITIVE_INFINITY;
    const bCover = b.daysOfCover ?? Number.POSITIVE_INFINITY;
    if (aCover !== bCover) {
      return aCover - bCover;
    }
    return b.sevenDayDemand - a.sevenDayDemand;
  });

  return rows.slice(0, Math.max(1, limit));
}

/**
 * Aggregates recent transactions by transaction_date into sales inflow,
 * purchase restock spend, and operating expense buckets (chronological).
 */
export function buildCashflowSeries(
  transactions: readonly Transaction[] | undefined | null,
  maxDays: number = 7,
): CashflowSeries {
  if (!transactions || transactions.length === 0) {
    return {
      days: [],
      totalSalesNgn: 0,
      totalPurchasesNgn: 0,
      totalExpensesNgn: 0,
      totalOutflowNgn: 0,
      netNgn: 0,
      transactionCount: 0,
      hasData: false,
    };
  }

  const byDate = new Map<
    string,
    { sales: number; purchases: number; expenses: number }
  >();

  let totalSalesNgn = 0;
  let totalPurchasesNgn = 0;
  let totalExpensesNgn = 0;

  for (const tx of transactions) {
    const amount = safeNonNegative(tx.amount);
    const rawDate = (tx.transaction_date ?? "").slice(0, 10);
    const dateKey = rawDate || "unknown";

    const current = byDate.get(dateKey) ?? {
      sales: 0,
      purchases: 0,
      expenses: 0,
    };

    if (tx.type === "sale") {
      current.sales += amount;
      totalSalesNgn += amount;
    } else if (tx.type === "purchase") {
      current.purchases += amount;
      totalPurchasesNgn += amount;
    } else {
      current.expenses += amount;
      totalExpensesNgn += amount;
    }

    byDate.set(dateKey, current);
  }

  const sortedDates = Array.from(byDate.keys()).sort();
  const recentDates = sortedDates.slice(-Math.max(1, maxDays));

  const days: CashflowDayBucket[] = recentDates.map((dateIso) => {
    const entry = byDate.get(dateIso) ?? {
      sales: 0,
      purchases: 0,
      expenses: 0,
    };
    const sales = roundMoney(entry.sales);
    const purchases = roundMoney(entry.purchases);
    const expenses = roundMoney(entry.expenses);
    const outflow = roundMoney(purchases + expenses);
    return {
      dateIso,
      shortLabel:
        dateIso === "unknown" ? "Recent" : formatShortIsoDate(dateIso),
      salesNgn: sales,
      purchasesNgn: purchases,
      expensesNgn: expenses,
      outflowNgn: outflow,
      netNgn: roundMoney(sales - outflow),
    };
  });

  const totalOutflowNgn = roundMoney(totalPurchasesNgn + totalExpensesNgn);
  return {
    days,
    totalSalesNgn: roundMoney(totalSalesNgn),
    totalPurchasesNgn: roundMoney(totalPurchasesNgn),
    totalExpensesNgn: roundMoney(totalExpensesNgn),
    totalOutflowNgn,
    netNgn: roundMoney(totalSalesNgn - totalOutflowNgn),
    transactionCount: transactions.length,
    hasData: totalSalesNgn > 0 || totalOutflowNgn > 0,
  };
}
