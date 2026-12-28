import type { Dashboard, Recommendation } from "@/lib/api/client";

export const DASHBOARD_QUERY_KEY = ["dashboard"] as const;
export const DASHBOARD_STALE_TIME_MS = 60_000;

export type ProductDashboardStatus =
  | "restock"
  | "ordered"
  | "slow_moving"
  | "needs_more_sales"
  | "healthy";

/**
 * Sums estimated_cost across all pending recommendations accurately.
 * Ignores non-pending recommendations and non-finite/negative values.
 */
export function computeTotalEstimatedCost(
  recs: readonly Recommendation[] | undefined | null,
): number {
  if (!recs || recs.length === 0) {
    return 0;
  }

  let totalCents = 0;
  for (const rec of recs) {
    if (rec.status !== "pending") {
      continue;
    }
    const cost = rec.estimated_cost;
    if (typeof cost === "number" && Number.isFinite(cost) && cost > 0) {
      totalCents += Math.round(cost * 100);
    }
  }

  return totalCents / 100;
}

/**
 * Classifies a product's primary status from the dashboard payload.
 * Priority: pending restock > ordered > slow_moving > needs_more_sales > healthy.
 */
export function classifyProductStatus(
  productId: number | undefined | null,
  dashboard: Dashboard | undefined | null,
): ProductDashboardStatus {
  if (
    productId === undefined ||
    productId === null ||
    !Number.isFinite(productId) ||
    !dashboard
  ) {
    return "healthy";
  }

  const recs = dashboard.restock_list ?? [];
  let hasOrdered = false;
  for (const rec of recs) {
    if (rec.product_id !== productId) {
      continue;
    }
    if (rec.status === "pending") {
      return "restock";
    }
    if (rec.status === "ordered") {
      hasOrdered = true;
    }
  }

  if (hasOrdered) {
    return "ordered";
  }

  if ((dashboard.slow_moving_product_ids ?? []).includes(productId)) {
    return "slow_moving";
  }

  if ((dashboard.needs_more_sales_product_ids ?? []).includes(productId)) {
    return "needs_more_sales";
  }

  return "healthy";
}

/**
 * Scales daily forecast values to integer percentage heights (0..100) for a pure-SVG sparkline.
 * Handles empty arrays, all-zeros, negative values, and NaN/Infinity safely.
 */
export function normalizeForecastBars(
  values: readonly number[] | undefined | null,
): number[] {
  if (!values || values.length === 0) {
    return [];
  }

  const sanitized = values.map((value) =>
    typeof value === "number" && Number.isFinite(value) && value > 0
      ? value
      : 0,
  );

  let maxValue = 0;
  for (const value of sanitized) {
    if (value > maxValue) {
      maxValue = value;
    }
  }

  if (maxValue <= 0) {
    return sanitized.map(() => 0);
  }

  return sanitized.map((value) => Math.round((value / maxValue) * 100));
}

/**
 * Formats a query `dataUpdatedAt` epoch timestamp into a concise trader-friendly label
 * (e.g. "Just now", "3 min ago", or a short time/date).
 */
export function formatLastUpdated(
  timestampMs: number | undefined | null,
  nowMs: number = Date.now(),
): string {
  if (
    timestampMs === undefined ||
    timestampMs === null ||
    !Number.isFinite(timestampMs) ||
    timestampMs <= 0
  ) {
    return "Not updated yet";
  }

  const safeNow = Number.isFinite(nowMs) ? nowMs : Date.now();
  const diffMs = Math.max(0, safeNow - timestampMs);

  if (diffMs < 60_000) {
    return "Just now";
  }

  if (diffMs < 3_600_000) {
    const minutes = Math.floor(diffMs / 60_000);
    return `${String(minutes)} min ago`;
  }

  const updatedDate = new Date(timestampMs);
  const nowDate = new Date(safeNow);
  const sameCalendarDay =
    updatedDate.getFullYear() === nowDate.getFullYear() &&
    updatedDate.getMonth() === nowDate.getMonth() &&
    updatedDate.getDate() === nowDate.getDate();

  if (sameCalendarDay) {
    return new Intl.DateTimeFormat("en-NG", {
      hour: "numeric",
      minute: "2-digit",
    }).format(updatedDate);
  }

  return new Intl.DateTimeFormat("en-NG", {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  }).format(updatedDate);
}

/**
 * Maps internal forecast model keys into concise readable labels.
 */
export function formatModelLabel(modelName?: string | null): string {
  const normalized = (modelName ?? "").trim().toLowerCase();
  switch (normalized) {
    case "seasonal_naive":
      return "Seasonal naive";
    case "expected_weekly":
      return "Expected weekly";
    case "lightgbm":
      return "LightGBM";
    case "prophet":
      return "Prophet";
    case "":
      return "Forecast";
    default: {
      const cleaned = normalized.replace(/_/g, " ");
      return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
    }
  }
}

/**
 * Formats a Date as local YYYY-MM-DD for HTML date inputs.
 */
export function getTodayIsoDate(now: Date = new Date()): string {
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${String(year)}-${month}-${day}`;
}

/**
 * Sorts open recommendations so pending items appear before ordered items.
 */
export function sortRecommendations(
  recs: readonly Recommendation[] | undefined | null,
): Recommendation[] {
  if (!recs || recs.length === 0) {
    return [];
  }

  const pending: Recommendation[] = [];
  const ordered: Recommendation[] = [];
  for (const rec of recs) {
    if (rec.status === "pending") {
      pending.push(rec);
    } else if (rec.status === "ordered") {
      ordered.push(rec);
    }
  }
  return [...pending, ...ordered];
}
