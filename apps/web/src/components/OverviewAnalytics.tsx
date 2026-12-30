"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import type { Dashboard } from "@/lib/api/client";
import {
  buildCashflowSeries,
  buildInventoryHealthSummary,
  buildShopForecastSeries,
  buildStockCoverageRows,
  type InventoryHealthKey,
} from "@/lib/dashboard/analytics";
import { formatNaira, formatQuantity } from "@/lib/format";

const SEGMENT_COLORS: Record<InventoryHealthKey, string> = {
  healthy: "var(--success-stripe)",
  restock: "var(--warning-stripe)",
  ordered: "var(--primary)",
  out_of_stock: "var(--danger-stripe)",
  slow_moving: "#9333EA",
  needs_more_sales: "var(--accent)",
};

const SEGMENT_SYMBOLS: Record<InventoryHealthKey, string> = {
  healthy: "✓",
  restock: "!",
  ordered: "◷",
  out_of_stock: "✕",
  slow_moving: "−",
  needs_more_sales: "i",
};

function formatCompactNaira(amount: number): string {
  const abs = Math.abs(amount);
  const sign = amount < 0 ? "-" : "";
  if (abs >= 1_000_000) {
    return `${sign}₦${(abs / 1_000_000).toFixed(1)}M`;
  }
  if (abs >= 10_000) {
    return `${sign}₦${Math.round(abs / 1_000)}k`;
  }
  if (abs >= 1_000) {
    return `${sign}₦${(abs / 1_000).toFixed(1)}k`;
  }
  return formatNaira(amount, { maximumFractionDigits: 0 });
}

export function OverviewAnalytics({ dashboard }: { dashboard: Dashboard }) {
  const [forecastMetric, setForecastMetric] = useState<"revenue" | "units">(
    "revenue",
  );
  const [selectedForecastDay, setSelectedForecastDay] = useState<number | null>(
    null,
  );
  const [selectedHealthKey, setSelectedHealthKey] =
    useState<InventoryHealthKey | null>(null);
  const [selectedCashDay, setSelectedCashDay] = useState<string | null>(null);

  const forecastSeries = useMemo(
    () => buildShopForecastSeries(dashboard),
    [dashboard],
  );
  const healthSummary = useMemo(
    () => buildInventoryHealthSummary(dashboard),
    [dashboard],
  );
  const coverageRows = useMemo(
    () => buildStockCoverageRows(dashboard, 6),
    [dashboard],
  );
  const cashflowSeries = useMemo(
    () => buildCashflowSeries(dashboard.recent_transactions, 7),
    [dashboard.recent_transactions],
  );

  // Active selected day for the 7-day forecast readout
  const activeForecastPoint = useMemo(() => {
    if (!forecastSeries.hasData) {
      return null;
    }
    if (selectedForecastDay !== null) {
      const found = forecastSeries.days.find(
        (d) => d.dayIndex === selectedForecastDay,
      );
      if (found) {
        return found;
      }
    }
    return (
      forecastSeries.days.find((d) =>
        forecastMetric === "revenue" ? d.isPeakRevenue : d.isPeakUnits,
      ) ??
      forecastSeries.days[0] ??
      null
    );
  }, [forecastMetric, forecastSeries, selectedForecastDay]);

  const activeHealthSegment = useMemo(() => {
    if (selectedHealthKey) {
      return (
        healthSummary.segments.find((s) => s.key === selectedHealthKey) ?? null
      );
    }
    return null;
  }, [healthSummary.segments, selectedHealthKey]);

  const activeCashDay = useMemo(() => {
    if (!cashflowSeries.hasData) {
      return null;
    }
    if (selectedCashDay) {
      const match = cashflowSeries.days.find(
        (d) => d.dateIso === selectedCashDay,
      );
      if (match) {
        return match;
      }
    }
    return cashflowSeries.days[cashflowSeries.days.length - 1] ?? null;
  }, [cashflowSeries, selectedCashDay]);

  // Forecast SVG geometry
  const forecastMax = useMemo(() => {
    let maxVal = 0;
    for (const pt of forecastSeries.days) {
      const v =
        forecastMetric === "revenue" ? pt.projectedRevenueNgn : pt.totalUnits;
      if (v > maxVal) {
        maxVal = v;
      }
    }
    return maxVal > 0 ? maxVal : 1;
  }, [forecastMetric, forecastSeries.days]);

  const forecastLinePoints = useMemo(() => {
    const plotTop = 18;
    const plotHeight = 112;
    return forecastSeries.days
      .map((pt, idx) => {
        const val =
          forecastMetric === "revenue" ? pt.projectedRevenueNgn : pt.totalUnits;
        const x = 58 + idx * 46 + 15;
        const y = plotTop + plotHeight - (val / forecastMax) * plotHeight;
        return `${String(x)},${String(Math.round(y * 10) / 10)}`;
      })
      .join(" ");
  }, [forecastMax, forecastMetric, forecastSeries.days]);

  // Inventory health donut geometry (circumference = 2 * PI * 50 ~= 314.16)
  const donutSegments = useMemo(() => {
    const radius = 50;
    const circumference = 2 * Math.PI * radius;
    const total = healthSummary.totalProducts;
    if (total <= 0) {
      return [];
    }
    let offset = 0;
    return healthSummary.segments.map((seg) => {
      const fraction = seg.count / total;
      const length = fraction * circumference;
      const dashOffset = -offset;
      offset += length;
      return {
        ...seg,
        length,
        dashOffset,
        circumference,
      };
    });
  }, [healthSummary.segments, healthSummary.totalProducts]);

  // Cashflow SVG geometry
  const cashMax = useMemo(() => {
    let m = 0;
    for (const d of cashflowSeries.days) {
      if (d.salesNgn > m) {
        m = d.salesNgn;
      }
      if (d.outflowNgn > m) {
        m = d.outflowNgn;
      }
    }
    return m > 0 ? m : 1;
  }, [cashflowSeries.days]);

  return (
    <section
      className="analytics-section page-stack"
      aria-labelledby="analytics-deck-heading"
    >
      <div className="analytics-section-head">
        <div>
          <h2 id="analytics-deck-heading">Shop Intelligence &amp; Trends</h2>
          <p className="field-hint">
            Visual breakdown of 7-day projected demand, inventory capital,
            shelf runway, and cash flow.
          </p>
        </div>
      </div>

      <div className="analytics-grid">
        {/* 1. 7-Day Shop Demand Forecast Curve */}
        <article className="card analytics-card">
          <div className="analytics-card-head">
            <div>
              <span className="analytics-eyebrow">DEMAND PROJECTION</span>
              <h3 className="analytics-title">7-Day Shop Forecast</h3>
            </div>
            <div
              className="segmented-toggle"
              role="group"
              aria-label="Forecast chart unit"
            >
              <button
                type="button"
                className={
                  forecastMetric === "revenue"
                    ? "segmented-toggle-btn segmented-toggle-btn--active"
                    : "segmented-toggle-btn"
                }
                aria-pressed={forecastMetric === "revenue"}
                onClick={() => setForecastMetric("revenue")}
              >
                ₦ Revenue
              </button>
              <button
                type="button"
                className={
                  forecastMetric === "units"
                    ? "segmented-toggle-btn segmented-toggle-btn--active"
                    : "segmented-toggle-btn"
                }
                aria-pressed={forecastMetric === "units"}
                onClick={() => setForecastMetric("units")}
              >
                Units
              </button>
            </div>
          </div>

          {!forecastSeries.hasData ? (
            <div className="analytics-empty">
              <p className="text-muted">
                No 7-day demand projection yet. Add products with expected
                weekly sales or confirm sales notes to unlock daily forecast
                charts.
              </p>
              <Link href="/notes" className="btn btn--secondary btn--compact">
                Record a sale
              </Link>
            </div>
          ) : (
            <>
              <div className="analytics-headline-row">
                <div>
                  <div className="analytics-big-num tabular-nums">
                    {forecastMetric === "revenue"
                      ? formatNaira(forecastSeries.totalRevenue7d, {
                          maximumFractionDigits: 0,
                        })
                      : `${String(forecastSeries.totalUnits7d)} units`}
                  </div>
                  <div className="field-hint">
                    Next 7 days across {forecastSeries.productsWithForecast}{" "}
                    forecasted item
                    {forecastSeries.productsWithForecast === 1 ? "" : "s"}
                  </div>
                </div>
                {activeForecastPoint ? (
                  <div className="analytics-callout tabular-nums">
                    <span className="analytics-callout-label">
                      {activeForecastPoint.dayLabel}{" "}
                      {activeForecastPoint.shortDate}
                      {(forecastMetric === "revenue"
                        ? activeForecastPoint.isPeakRevenue
                        : activeForecastPoint.isPeakUnits)
                        ? " · PEAK"
                        : ""}
                    </span>
                    <strong>
                      {forecastMetric === "revenue"
                        ? formatNaira(activeForecastPoint.projectedRevenueNgn, {
                            maximumFractionDigits: 0,
                          })
                        : `${String(activeForecastPoint.totalUnits)} units`}
                    </strong>
                  </div>
                ) : null}
              </div>

              <div className="analytics-chart-frame">
                <svg
                  className="analytics-svg"
                  viewBox="0 0 388 168"
                  role="img"
                  aria-label={`7-day shop forecast chart showing ${
                    forecastMetric === "revenue"
                      ? formatNaira(forecastSeries.totalRevenue7d, {
                          maximumFractionDigits: 0,
                        })
                      : `${String(forecastSeries.totalUnits7d)} total units`
                  } projected over the next 7 days`}
                >
                  {/* Subtle horizontal reference grid with dedicated left Y-axis gutter */}
                  {[0, 0.5, 1].map((ratio) => {
                    const y = 18 + (1 - ratio) * 112;
                    return (
                      <g key={ratio}>
                        <line
                          x1="50"
                          y1={y}
                          x2="378"
                          y2={y}
                          className="analytics-grid-line"
                        />
                        {ratio > 0 ? (
                          <text
                            x="44"
                            y={y + 3}
                            textAnchor="end"
                            className="analytics-axis-label"
                          >
                            {forecastMetric === "revenue"
                              ? formatCompactNaira(forecastMax * ratio)
                              : `${String(Math.round(forecastMax * ratio))}`}
                          </text>
                        ) : null}
                      </g>
                    );
                  })}

                  {/* Daily vertical bars */}
                  {forecastSeries.days.map((pt, idx) => {
                    const val =
                      forecastMetric === "revenue"
                        ? pt.projectedRevenueNgn
                        : pt.totalUnits;
                    const barHeight = Math.max(
                      val > 0 ? 6 : 2,
                      Math.round((val / forecastMax) * 112),
                    );
                    const x = 58 + idx * 46;
                    const y = 130 - barHeight;
                    const isPeak =
                      forecastMetric === "revenue"
                        ? pt.isPeakRevenue
                        : pt.isPeakUnits;
                    const isSelected =
                      activeForecastPoint?.dayIndex === pt.dayIndex;

                    return (
                      <g
                        key={pt.dayIndex}
                        className="analytics-bar-group"
                        role="button"
                        tabIndex={0}
                        aria-label={`${pt.dayLabel} ${pt.shortDate}: ${
                          forecastMetric === "revenue"
                            ? formatNaira(pt.projectedRevenueNgn, {
                                maximumFractionDigits: 0,
                              })
                            : `${String(pt.totalUnits)} units`
                        }`}
                        onClick={() => setSelectedForecastDay(pt.dayIndex)}
                        onMouseEnter={() => setSelectedForecastDay(pt.dayIndex)}
                        onFocus={() => setSelectedForecastDay(pt.dayIndex)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setSelectedForecastDay(pt.dayIndex);
                          }
                        }}
                      >
                        <rect
                          x={x}
                          y={y}
                          width="30"
                          height={barHeight}
                          rx="2"
                          className={
                            isPeak
                              ? "analytics-bar analytics-bar--peak"
                              : isSelected
                                ? "analytics-bar analytics-bar--selected"
                                : "analytics-bar"
                          }
                        />
                        <text
                          x={x + 15}
                          y="148"
                          textAnchor="middle"
                          className={
                            isSelected
                              ? "analytics-axis-label analytics-axis-label--active"
                              : "analytics-axis-label"
                          }
                        >
                          {pt.dayLabel}
                        </text>
                        <text
                          x={x + 15}
                          y="161"
                          textAnchor="middle"
                          className="analytics-axis-sub"
                        >
                          D+{pt.dayIndex}
                        </text>
                      </g>
                    );
                  })}

                  {/* Trend polyline overlay */}
                  <polyline
                    points={forecastLinePoints}
                    fill="none"
                    className="analytics-trend-line"
                  />
                </svg>
              </div>
            </>
          )}
        </article>

        {/* 2. Inventory Health & Stock Capital Donut */}
        <article className="card analytics-card">
          <div className="analytics-card-head">
            <div>
              <span className="analytics-eyebrow">INVENTORY CAPITAL</span>
              <h3 className="analytics-title">Stock Health Breakdown</h3>
            </div>
            <span className="chip tabular-nums">
              {healthSummary.totalProducts} SKU
              {healthSummary.totalProducts === 1 ? "" : "s"}
            </span>
          </div>

          {healthSummary.totalProducts === 0 ? (
            <div className="analytics-empty">
              <p className="text-muted">
                Add your shop&apos;s products to visualize stock value and
                inventory health across categories.
              </p>
              <Link
                href="/products"
                className="btn btn--secondary btn--compact"
              >
                + Add products
              </Link>
            </div>
          ) : (
            <div className="health-donut-layout">
              <div className="health-donut-wrap">
                <svg
                  className="health-donut-svg"
                  viewBox="0 0 140 140"
                  role="img"
                  aria-label={`Inventory health donut: ${healthSummary.segments
                    .map((s) => `${String(s.count)} ${s.label}`)
                    .join(", ")}. Total stock cost value ${formatNaira(
                    healthSummary.totalCostValueNgn,
                    { maximumFractionDigits: 0 },
                  )}`}
                >
                  <circle
                    cx="70"
                    cy="70"
                    r="50"
                    fill="none"
                    className="health-donut-track"
                    strokeWidth="22"
                  />
                  <g transform="rotate(-90 70 70)">
                    {donutSegments.map((seg) => {
                      const isActive =
                        selectedHealthKey === null ||
                        selectedHealthKey === seg.key;
                      return (
                        <circle
                          key={seg.key}
                          cx="70"
                          cy="70"
                          r="50"
                          fill="none"
                          stroke={SEGMENT_COLORS[seg.key]}
                          strokeWidth={
                            selectedHealthKey === seg.key ? "25" : "21"
                          }
                          strokeDasharray={`${String(seg.length)} ${String(
                            seg.circumference,
                          )}`}
                          strokeDashoffset={seg.dashOffset}
                          opacity={isActive ? 1 : 0.35}
                          className="health-donut-slice"
                          onClick={() =>
                            setSelectedHealthKey((prev) =>
                              prev === seg.key ? null : seg.key,
                            )
                          }
                        />
                      );
                    })}
                  </g>
                  {/* Crisp inner & outer brutalist ink rings */}
                  <circle
                    cx="70"
                    cy="70"
                    r="61"
                    fill="none"
                    className="health-donut-outline"
                  />
                  <circle
                    cx="70"
                    cy="70"
                    r="39"
                    fill="none"
                    className="health-donut-outline"
                  />
                </svg>

                <div className="health-donut-center">
                  <span className="health-donut-center-label">
                    {activeHealthSegment
                      ? activeHealthSegment.label
                      : "Cost Value"}
                  </span>
                  <strong className="health-donut-center-val tabular-nums">
                    {activeHealthSegment
                      ? `${String(activeHealthSegment.count)} (${String(
                          activeHealthSegment.sharePct,
                        )}%)`
                      : formatCompactNaira(healthSummary.totalCostValueNgn)}
                  </strong>
                </div>
              </div>

              <div className="health-legend-col">
                <div className="health-capital-strip">
                  <div>
                    <span className="health-cap-label">Stock at Cost</span>
                    <strong className="tabular-nums">
                      {formatNaira(healthSummary.totalCostValueNgn, {
                        maximumFractionDigits: 0,
                      })}
                    </strong>
                  </div>
                  <div>
                    <span className="health-cap-label">Retail Value</span>
                    <strong className="tabular-nums">
                      {formatNaira(healthSummary.totalRetailValueNgn, {
                        maximumFractionDigits: 0,
                      })}
                    </strong>
                  </div>
                </div>

                <ul className="health-legend-list">
                  {healthSummary.segments.map((seg) => {
                    const selected = selectedHealthKey === seg.key;
                    return (
                      <li key={seg.key}>
                        <button
                          type="button"
                          className={
                            selected
                              ? "health-legend-btn health-legend-btn--active"
                              : "health-legend-btn"
                          }
                          aria-pressed={selected}
                          onClick={() =>
                            setSelectedHealthKey((prev) =>
                              prev === seg.key ? null : seg.key,
                            )
                          }
                        >
                          <span className="health-legend-left">
                            <span
                              className="health-swatch"
                              style={{
                                backgroundColor: SEGMENT_COLORS[seg.key],
                              }}
                              aria-hidden="true"
                            >
                              {SEGMENT_SYMBOLS[seg.key]}
                            </span>
                            <span>{seg.label}</span>
                          </span>
                          <span className="health-legend-right tabular-nums">
                            <strong>{seg.count}</strong> ({seg.sharePct}%)
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            </div>
          )}
        </article>

        {/* 3. Shelf Runway: Stock On Hand vs. 7-Day Forecast & ROP */}
        <article className="card analytics-card">
          <div className="analytics-card-head">
            <div>
              <span className="analytics-eyebrow">SHELF RUNWAY RADAR</span>
              <h3 className="analytics-title">Stock vs. 7-Day Demand</h3>
            </div>
            <div className="runway-legend-inline" aria-hidden="true">
              <span className="runway-key">
                <span className="runway-dot runway-dot--stock" /> Stock
              </span>
              <span className="runway-key">
                <span className="runway-dot runway-dot--demand" /> 7d Est.
              </span>
              <span className="runway-key">
                <span className="runway-rop-tick" /> ROP
              </span>
            </div>
          </div>

          {coverageRows.length === 0 ? (
            <div className="analytics-empty">
              <p className="text-muted">
                No products to compare yet. Once products and forecasts exist,
                items closest to running out will surface here automatically.
              </p>
            </div>
          ) : (
            <ul className="runway-list">
              {coverageRows.map((row) => (
                <li key={row.productId} className="runway-row">
                  <div className="runway-row-head">
                    <span className="runway-name">{row.name}</span>
                    <span
                      className={`runway-cover-tag runway-cover-tag--${row.urgency} tabular-nums`}
                    >
                      {row.stockOnHand <= 0
                        ? "OUT · 0d"
                        : row.daysOfCover !== null
                          ? `~${String(row.daysOfCover)}d cover`
                          : "No forecast"}
                    </span>
                  </div>

                  <div
                    className="runway-bars"
                    role="img"
                    aria-label={`${row.name}: stock on hand ${formatQuantity(
                      row.stockOnHand,
                      row.unit,
                    )}, 7-day forecast ${formatQuantity(
                      row.sevenDayDemand,
                      row.unit,
                    )}${
                      row.rop !== null
                        ? `, reorder point ${formatQuantity(row.rop, row.unit)}`
                        : ""
                    }`}
                  >
                    <div className="runway-track">
                      <div
                        className={`runway-fill runway-fill--${row.urgency}`}
                        style={{ width: `${String(row.stockPctOfScale)}%` }}
                      />
                      {row.ropPctOfScale !== null ? (
                        <span
                          className="runway-rop-marker"
                          style={{ left: `${String(row.ropPctOfScale)}%` }}
                          title={`Reorder point: ${formatQuantity(row.rop ?? 0, row.unit)}`}
                        />
                      ) : null}
                    </div>
                    <div className="runway-track runway-track--demand">
                      <div
                        className="runway-fill runway-fill--demand"
                        style={{ width: `${String(row.demandPctOfScale)}%` }}
                      />
                    </div>
                  </div>

                  <div className="runway-meta tabular-nums">
                    <span>
                      On hand:{" "}
                      <strong>
                        {formatQuantity(row.stockOnHand, row.unit)}
                      </strong>
                    </span>
                    <span>
                      7d est.:{" "}
                      <strong>
                        {formatQuantity(row.sevenDayDemand, row.unit)}
                      </strong>
                      {row.rop !== null
                        ? ` · ROP ${formatQuantity(row.rop, row.unit)}`
                        : ""}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </article>

        {/* 4. Recent Cash Flow (Sales Inflow vs Purchases & Expenses) */}
        <article className="card analytics-card">
          <div className="analytics-card-head">
            <div>
              <span className="analytics-eyebrow">LEDGER CASH FLOW</span>
              <h3 className="analytics-title">Sales vs. Outflow</h3>
            </div>
            <span className="chip tabular-nums">
              {cashflowSeries.transactionCount} recent tx
            </span>
          </div>

          {!cashflowSeries.hasData ? (
            <div className="analytics-empty">
              <p className="text-muted">
                Record sales, restock purchases, or shop expenses to see your
                daily cash inflow vs. outflow chart.
              </p>
              <Link href="/notes" className="btn btn--secondary btn--compact">
                + Record a Note
              </Link>
            </div>
          ) : (
            <>
              <div className="cashflow-kpi-strip">
                <div className="cashflow-pill cashflow-pill--in">
                  <span className="cashflow-pill-label">↑ Sales Inflow</span>
                  <strong className="tabular-nums">
                    {formatNaira(cashflowSeries.totalSalesNgn, {
                      maximumFractionDigits: 0,
                    })}
                  </strong>
                </div>
                <div className="cashflow-pill cashflow-pill--out">
                  <span className="cashflow-pill-label">↓ Outflow</span>
                  <strong className="tabular-nums">
                    {formatNaira(cashflowSeries.totalOutflowNgn, {
                      maximumFractionDigits: 0,
                    })}
                  </strong>
                </div>
                <div className="cashflow-pill cashflow-pill--net">
                  <span className="cashflow-pill-label">Net</span>
                  <strong className="tabular-nums">
                    {cashflowSeries.netNgn >= 0 ? "+" : ""}
                    {formatNaira(cashflowSeries.netNgn, {
                      maximumFractionDigits: 0,
                    })}
                  </strong>
                </div>
              </div>

              <div className="analytics-chart-frame">
                <svg
                  className="analytics-svg"
                  viewBox="0 0 388 162"
                  role="img"
                  aria-label={`Recent cash flow chart: sales inflow ${formatNaira(
                    cashflowSeries.totalSalesNgn,
                    { maximumFractionDigits: 0 },
                  )}, outflow ${formatNaira(cashflowSeries.totalOutflowNgn, {
                    maximumFractionDigits: 0,
                  })}, net ${formatNaira(cashflowSeries.netNgn, {
                    maximumFractionDigits: 0,
                  })}`}
                >
                  {[0, 0.5, 1].map((ratio) => {
                    const y = 16 + (1 - ratio) * 108;
                    return (
                      <g key={ratio}>
                        <line
                          x1="50"
                          y1={y}
                          x2="378"
                          y2={y}
                          className="analytics-grid-line"
                        />
                        {ratio > 0 ? (
                          <text
                            x="44"
                            y={y + 3}
                            textAnchor="end"
                            className="analytics-axis-label"
                          >
                            {formatCompactNaira(cashMax * ratio)}
                          </text>
                        ) : null}
                      </g>
                    );
                  })}

                  {cashflowSeries.days.map((bucket, idx) => {
                    const count = Math.max(1, cashflowSeries.days.length);
                    const slotWidth = Math.min(48, Math.floor(320 / count));
                    const startX =
                      54 +
                      Math.floor((320 - slotWidth * count) / 2) +
                      idx * slotWidth;
                    const barW = Math.max(10, Math.min(16, slotWidth / 2 - 4));
                    const inH =
                      bucket.salesNgn > 0
                        ? Math.max(
                            5,
                            Math.round((bucket.salesNgn / cashMax) * 108),
                          )
                        : 2;
                    const outH =
                      bucket.outflowNgn > 0
                        ? Math.max(
                            5,
                            Math.round((bucket.outflowNgn / cashMax) * 108),
                          )
                        : 2;
                    const isSelected = activeCashDay?.dateIso === bucket.dateIso;

                    return (
                      <g
                        key={bucket.dateIso}
                        className="analytics-bar-group"
                        role="button"
                        tabIndex={0}
                        aria-label={`${bucket.shortLabel}: sales ${formatNaira(
                          bucket.salesNgn,
                          { maximumFractionDigits: 0 },
                        )}, outflow ${formatNaira(bucket.outflowNgn, {
                          maximumFractionDigits: 0,
                        })}`}
                        onClick={() => setSelectedCashDay(bucket.dateIso)}
                        onMouseEnter={() => setSelectedCashDay(bucket.dateIso)}
                        onFocus={() => setSelectedCashDay(bucket.dateIso)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setSelectedCashDay(bucket.dateIso);
                          }
                        }}
                      >
                        <rect
                          x={startX + slotWidth / 2 - barW - 1}
                          y={124 - inH}
                          width={barW}
                          height={inH}
                          rx="2"
                          className="analytics-bar-inflow"
                        />
                        <rect
                          x={startX + slotWidth / 2 + 1}
                          y={124 - outH}
                          width={barW}
                          height={outH}
                          rx="2"
                          className="analytics-bar-outflow"
                        />
                        <text
                          x={startX + slotWidth / 2}
                          y="144"
                          textAnchor="middle"
                          className={
                            isSelected
                              ? "analytics-axis-label analytics-axis-label--active"
                              : "analytics-axis-label"
                          }
                        >
                          {bucket.shortLabel}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              </div>

              {activeCashDay ? (
                <div className="cashflow-detail-bar tabular-nums">
                  <span className="cashflow-detail-date">
                    {activeCashDay.shortLabel}
                  </span>
                  <span>
                    In:{" "}
                    <strong>
                      {formatNaira(activeCashDay.salesNgn, {
                        maximumFractionDigits: 0,
                      })}
                    </strong>
                  </span>
                  <span>
                    Out:{" "}
                    <strong>
                      {formatNaira(activeCashDay.outflowNgn, {
                        maximumFractionDigits: 0,
                      })}
                    </strong>
                  </span>
                </div>
              ) : null}
            </>
          )}
        </article>
      </div>
    </section>
  );
}
