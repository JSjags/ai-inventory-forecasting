"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  apiClient,
  type Dashboard,
  type Product,
  type RecommendationUpdate,
  type Transaction,
} from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
import {
  classifyProductStatus,
  computeTotalEstimatedCost,
  DASHBOARD_QUERY_KEY,
  DASHBOARD_STALE_TIME_MS,
  formatLastUpdated,
  formatModelLabel,
  sortRecommendations,
  type ProductDashboardStatus,
} from "@/lib/dashboard/helpers";
import { formatNaira, formatQuantity, formatShortDate } from "@/lib/format";
import { AlertBanner } from "./AlertBanner";
import { useAuth } from "./AuthProvider";
import { ForecastSparkline } from "./ForecastSparkline";
import { useOnlineStatus } from "./NetworkStatusBadge";
import { useOptionalOutboxSync } from "./OutboxProvider";
import { RecommendationCard } from "./RecommendationCard";

const RESTOCK_PREVIEW_LIMIT = 4;
const TRANSACTIONS_DEFAULT_LIMIT = 8;

function ProductStatusBadge({
  status,
  stockOnHand,
}: {
  status: ProductDashboardStatus;
  stockOnHand: number;
}) {
  switch (status) {
    case "restock":
      return (
        <span className="badge badge--warning">
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.3"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z" />
            <line x1="12" y1="9" x2="12" y2="13" />
            <line x1="12" y1="17" x2="12.01" y2="17" />
          </svg>
          <span>Restock due</span>
        </span>
      );
    case "ordered":
      return (
        <span className="badge badge--info">
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="9" />
            <polyline points="12 7 12 12 15 14" />
          </svg>
          <span>On order</span>
        </span>
      );
    case "slow_moving":
      return (
        <span
          className="badge badge--danger"
          title="No recorded sales in the last 28 days"
        >
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.3"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="10" />
            <line x1="8" y1="12" x2="16" y2="12" />
          </svg>
          <span>Slow-moving</span>
        </span>
      );
    case "needs_more_sales":
      return (
        <span
          className="badge badge--info"
          title="Add expected weekly sales or record sales to start forecasting"
        >
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="10" />
            <line x1="12" y1="16" x2="12" y2="12" />
            <line x1="12" y1="8" x2="12.01" y2="8" />
          </svg>
          <span>More sales needed</span>
        </span>
      );
    case "healthy":
      if (stockOnHand <= 0) {
        return (
          <span className="badge badge--danger">
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.3"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
            <span>Out of stock</span>
          </span>
        );
      }
      return (
        <span className="badge badge--success">
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.3"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <polyline points="20 6 9 17 4 12" />
          </svg>
          <span>In stock</span>
        </span>
      );
  }
}

function TransactionTypeBadge({ type }: { type: Transaction["type"] }) {
  switch (type) {
    case "sale":
      return (
        <span className="badge badge--success badge--compact">
          <svg
            width="12"
            height="12"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <line x1="12" y1="19" x2="12" y2="5" />
            <polyline points="5 12 12 5 19 12" />
          </svg>
          <span>Sale</span>
        </span>
      );
    case "purchase":
      return (
        <span className="badge badge--info badge--compact">
          <svg
            width="12"
            height="12"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <line x1="12" y1="5" x2="12" y2="19" />
            <polyline points="19 12 12 19 5 12" />
          </svg>
          <span>Purchase</span>
        </span>
      );
    default:
      return (
        <span className="badge badge--warning badge--compact">
          <svg
            width="12"
            height="12"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="9" />
            <line x1="8" y1="12" x2="16" y2="12" />
          </svg>
          <span>Expense</span>
        </span>
      );
  }
}

export function DashboardView() {
  const { status, isAuthenticated, shop } = useAuth();
  const isOnline = useOnlineStatus();
  const outbox = useOptionalOutboxSync();
  const queryClient = useQueryClient();

  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [showAllTransactions, setShowAllTransactions] = useState(false);
  const [actionFeedback, setActionFeedback] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    const interval = window.setInterval(() => {
      setNowMs(Date.now());
    }, 30_000);
    return () => window.clearInterval(interval);
  }, []);

  const dashboardQuery = useQuery({
    queryKey: DASHBOARD_QUERY_KEY,
    queryFn: ({ signal }) => apiClient.getDashboard(signal),
    staleTime: DASHBOARD_STALE_TIME_MS,
    enabled: isAuthenticated,
  });

  const actionMutation = useMutation({
    mutationFn: ({
      id,
      update,
    }: {
      id: number;
      update: RecommendationUpdate;
    }) => apiClient.updateRecommendation(id, update),
    onSuccess: async (updated, variables) => {
      setActionError(null);
      if (variables.update.status === "ordered") {
        setActionFeedback("Marked as ordered.");
      } else if (variables.update.status === "received") {
        setActionFeedback(
          "Marked as received. Record a purchase note if stock on hand still needs updating.",
        );
      } else {
        setActionFeedback("Recommendation dismissed.");
      }

      queryClient.setQueryData<Dashboard>(DASHBOARD_QUERY_KEY, (prev) => {
        if (!prev) {
          return prev;
        }
        const current = prev.restock_list ?? [];
        const next =
          variables.update.status === "ordered"
            ? current.map((item) =>
                item.recommendation_id === variables.id
                  ? { ...item, ...updated, status: "ordered" as const }
                  : item,
              )
            : current.filter((item) => item.recommendation_id !== variables.id);
        return {
          ...prev,
          restock_list: next,
        };
      });

      await queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
    },
    onError: (err) => {
      setActionFeedback(null);
      setActionError(formatApiError(err));
    },
  });

  const dashboard = dashboardQuery.data;
  const products = useMemo(() => dashboard?.products ?? [], [dashboard]);
  const recentTransactions = useMemo(
    () => dashboard?.recent_transactions ?? [],
    [dashboard],
  );
  const restockList = useMemo(
    () => sortRecommendations(dashboard?.restock_list),
    [dashboard],
  );

  const pendingRecs = useMemo(
    () => restockList.filter((rec) => rec.status === "pending"),
    [restockList],
  );
  const orderedRecs = useMemo(
    () => restockList.filter((rec) => rec.status === "ordered"),
    [restockList],
  );
  const previewRecs = useMemo(
    () => restockList.slice(0, RESTOCK_PREVIEW_LIMIT),
    [restockList],
  );
  const totalPendingCost = useMemo(
    () => computeTotalEstimatedCost(restockList),
    [restockList],
  );

  const productsById = useMemo(() => {
    const map = new Map<number, Product>();
    for (const product of products) {
      if (product.product_id !== undefined) {
        map.set(product.product_id, product);
      }
    }
    return map;
  }, [products]);

  const forecastsByProductId = useMemo(() => {
    const map = new Map<
      number,
      { model_name?: string; values?: number[] }
    >();
    for (const forecast of dashboard?.forecasts ?? []) {
      if (forecast.product_id !== undefined) {
        map.set(forecast.product_id, forecast);
      }
    }
    return map;
  }, [dashboard]);

  const visibleTransactions = showAllTransactions
    ? recentTransactions
    : recentTransactions.slice(0, TRANSACTIONS_DEFAULT_LIMIT);

  const effectiveNowMs = Math.max(nowMs, dashboardQuery.dataUpdatedAt);
  const lastUpdatedLabel = formatLastUpdated(
    dashboardQuery.dataUpdatedAt,
    effectiveNowMs,
  );
  const isShowingOfflineSnapshot = !isOnline && dashboard !== undefined;
  const outboxPendingCount = outbox?.pendingCount ?? 0;

  if (status === "loading") {
    return (
      <div className="page-stack">
        <div className="page-header">
          <div>
            <h1>Shop Overview</h1>
            <p className="page-subtitle">
              Record sales in English or Pidgin and check what to restock next.
            </p>
          </div>
        </div>
        <section className="card">
          <p className="text-muted">Checking your shop session...</p>
        </section>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="page-stack">
        <div className="page-header">
          <div>
            <h1>Shop Overview</h1>
            <p className="page-subtitle">
              Record sales in English or Pidgin and check what to restock next.
            </p>
          </div>
          <Link href="/login" className="btn btn--primary">
            Sign in
          </Link>
        </div>

        <section
          className="card page-stack"
          aria-labelledby="dashboard-auth-heading"
        >
          <div className="card-header" style={{ marginBottom: 0 }}>
            <h2 id="dashboard-auth-heading">Sign in to view your dashboard</h2>
            <span className="badge badge--warning">
              <span aria-hidden="true">!</span>
              <span>Signed out</span>
            </span>
          </div>
          <p className="text-muted">
            Sign in or create a shop account to view live stock levels, 7-day
            demand forecasts, recent transactions, and plain-English restock
            recommendations.
          </p>
          <div className="btn-row">
            <Link href="/login" className="btn btn--primary">
              Sign in
            </Link>
            <Link href="/register" className="btn btn--secondary">
              Create account
            </Link>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <h1>{shop?.name ? shop.name : "Shop Overview"}</h1>
          <p className="page-subtitle">
            Stock levels, 7-day forecasts, recent sales, and what to buy next.
          </p>
        </div>
        <Link href="/notes" className="btn btn--primary">
          + Record a Note
        </Link>
      </div>

      <div className="dashboard-meta-bar" aria-live="polite">
        <div className="status-pill-group">
          <span className="dashboard-updated-text">
            Last updated:{" "}
            <strong className="tabular-nums">{lastUpdatedLabel}</strong>
          </span>
          {isShowingOfflineSnapshot ? (
            <span className="badge badge--warning badge--compact">
              <svg
                width="12"
                height="12"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M2 2l20 20" />
                <path d="M8.5 16.5a5 5 0 0 1 7 0" />
                <circle cx="12" cy="19.5" r="1.2" fill="currentColor" />
              </svg>
              <span>Offline snapshot</span>
            </span>
          ) : null}
          {dashboardQuery.isFetching && dashboard !== undefined ? (
            <span className="field-hint">Refreshing...</span>
          ) : null}
        </div>

        <button
          type="button"
          className="btn btn--secondary btn--compact"
          disabled={!isOnline || dashboardQuery.isFetching}
          onClick={() => void dashboardQuery.refetch()}
        >
          Refresh
        </button>
      </div>

      {actionFeedback ? (
        <AlertBanner variant="success">{actionFeedback}</AlertBanner>
      ) : null}

      {actionError ? (
        <AlertBanner variant="danger">{actionError}</AlertBanner>
      ) : null}

      {dashboardQuery.isError && dashboard === undefined ? (
        <div className="page-stack">
          <AlertBanner variant={isOnline ? "danger" : "warning"}>
            {!isOnline
              ? "You are offline and no saved dashboard snapshot is available yet. Reconnect to load your shop overview."
              : formatApiError(dashboardQuery.error)}
          </AlertBanner>
          {isOnline ? (
            <div className="btn-row">
              <button
                type="button"
                className="btn btn--secondary"
                onClick={() => void dashboardQuery.refetch()}
              >
                Try again
              </button>
            </div>
          ) : null}
        </div>
      ) : null}

      {dashboardQuery.isLoading && dashboard === undefined ? (
        <section className="card">
          <p className="text-muted">Loading your shop dashboard...</p>
        </section>
      ) : dashboard !== undefined ? (
        <>
          <section
            className="kpi-grid kpi-grid--four"
            aria-label="Shop summary"
          >
            <article className="card">
              <div className="kpi-label">Active products</div>
              <div className="kpi-value tabular-nums">{products.length}</div>
              <p className="kpi-note">Tracked in your shop</p>
            </article>

            <article className="card">
              <div className="kpi-label">Items to restock</div>
              <div className="kpi-value tabular-nums">{pendingRecs.length}</div>
              <p className="kpi-note tabular-nums">
                {pendingRecs.length > 0
                  ? `Est. ${formatNaira(totalPendingCost, { maximumFractionDigits: 0 })}`
                  : "No pending orders"}
              </p>
            </article>

            <article className="card">
              <div className="kpi-label">On order</div>
              <div className="kpi-value tabular-nums">{orderedRecs.length}</div>
              <p className="kpi-note">Waiting for supplier delivery</p>
            </article>

            <article className="card">
              <div className="kpi-label">Recent transactions</div>
              <div className="kpi-value tabular-nums">
                {recentTransactions.length}
              </div>
              <p className="kpi-note">
                {outboxPendingCount > 0
                  ? `${String(outboxPendingCount)} note${outboxPendingCount === 1 ? "" : "s"} waiting to sync`
                  : "Latest recorded entries"}
              </p>
            </article>
          </section>

          <section
            className="card page-stack"
            aria-labelledby="restock-preview-heading"
          >
            <div className="card-header" style={{ marginBottom: 0 }}>
              <div className="confirm-header-title">
                <h2 id="restock-preview-heading">Urgent Restock Advice</h2>
                <span
                  className={
                    pendingRecs.length > 0
                      ? "badge badge--warning tabular-nums"
                      : "badge badge--success tabular-nums"
                  }
                >
                  <span aria-hidden="true">
                    {pendingRecs.length > 0 ? "!" : "✓"}
                  </span>
                  <span>
                    {pendingRecs.length > 0
                      ? `${String(pendingRecs.length)} to order`
                      : "All stocked"}
                  </span>
                </span>
              </div>
              <Link href="/restock" className="btn btn--secondary btn--compact">
                Open restock list
              </Link>
            </div>

            {previewRecs.length === 0 ? (
              <div className="page-stack" style={{ gap: 10 }}>
                <p className="text-muted">
                  No restock orders are needed right now. Advice updates
                  automatically after sales and nightly forecast runs.
                </p>
                <div className="btn-row">
                  <Link href="/notes" className="btn btn--primary">
                    + Record a Note
                  </Link>
                  <Link href="/restock" className="btn btn--secondary">
                    View restock screen
                  </Link>
                </div>
              </div>
            ) : (
              <>
                <div className="rec-list">
                  {previewRecs.map((rec) => {
                    const product =
                      rec.product_id !== undefined
                        ? productsById.get(rec.product_id)
                        : undefined;
                    const isThisMutating =
                      actionMutation.isPending &&
                      actionMutation.variables?.id === rec.recommendation_id;

                    return (
                      <RecommendationCard
                        key={String(
                          rec.recommendation_id ??
                            `${String(rec.product_id)}-${String(rec.status)}`,
                        )}
                        recommendation={rec}
                        productName={product?.name}
                        baseUnit={product?.unit}
                        variant="compact"
                        isOnline={isOnline}
                        isMutating={isThisMutating}
                        mutatingStatus={
                          isThisMutating
                            ? actionMutation.variables.update.status
                            : null
                        }
                        onAction={(id, update) => {
                          setActionFeedback(null);
                          setActionError(null);
                          actionMutation.mutate({ id, update });
                        }}
                      />
                    );
                  })}
                </div>

                {restockList.length > previewRecs.length ? (
                  <div className="btn-row">
                    <Link href="/restock" className="btn btn--secondary">
                      View all {restockList.length} restock items
                    </Link>
                  </div>
                ) : null}
              </>
            )}
          </section>

          <section
            className="card page-stack"
            aria-labelledby="stock-forecast-heading"
          >
            <div className="card-header" style={{ marginBottom: 0 }}>
              <div>
                <h2 id="stock-forecast-heading">
                  Stock &amp; 7-Day Forecast Overview
                </h2>
                <p className="field-hint">
                  Current stock on hand and expected daily sales for each item.
                </p>
              </div>
              <Link href="/products" className="btn btn--secondary btn--compact">
                Manage products
              </Link>
            </div>

            {products.length === 0 ? (
              <div className="page-stack" style={{ gap: 10 }}>
                <p className="text-muted">
                  You have not added any products yet. Add your products so we
                  can track stock and forecast sales.
                </p>
                <div className="btn-row">
                  <Link href="/products" className="btn btn--primary">
                    + Add products
                  </Link>
                </div>
              </div>
            ) : (
              <div className="forecast-grid">
                {products.map((product) => {
                  const pid = product.product_id;
                  const baseUnit = product.unit ?? "unit";
                  const stockOnHand = product.stock_on_hand ?? 0;
                  const productStatus = classifyProductStatus(pid, dashboard);
                  const forecast =
                    pid !== undefined
                      ? forecastsByProductId.get(pid)
                      : undefined;
                  const forecastValues = forecast?.values ?? [];
                  const hasForecast = forecastValues.length > 0;
                  const sevenDaySum = forecastValues
                    .slice(0, 7)
                    .reduce(
                      (sum, val) =>
                        sum + (Number.isFinite(val) && val > 0 ? val : 0),
                      0,
                    );

                  return (
                    <article
                      key={String(pid ?? product.name)}
                      className="forecast-card"
                    >
                      <div className="forecast-card-top">
                        <div>
                          <h3 className="product-title">
                            {product.name ?? "Unnamed product"}
                          </h3>
                          <p className="forecast-stock-line">
                            Stock on hand:{" "}
                            <strong className="tabular-nums">
                              {formatQuantity(stockOnHand, baseUnit)}
                            </strong>
                          </p>
                        </div>
                        <ProductStatusBadge
                          status={productStatus}
                          stockOnHand={stockOnHand}
                        />
                      </div>

                      {hasForecast ? (
                        <div className="forecast-body">
                          <div className="forecast-meta-row">
                            <span className="chip">
                              {formatModelLabel(forecast?.model_name)}
                            </span>
                            <span className="field-hint tabular-nums">
                              7-day est.:{" "}
                              <strong>
                                {formatQuantity(
                                  Math.round(sevenDaySum * 10) / 10,
                                  baseUnit,
                                )}
                              </strong>
                            </span>
                          </div>
                          <ForecastSparkline
                            values={forecastValues}
                            unit={baseUnit}
                            productName={product.name}
                          />
                        </div>
                      ) : (
                        <p className="field-hint forecast-empty-note">
                          {productStatus === "slow_moving"
                            ? "No sales in the last 28 days — restock advice is paused."
                            : productStatus === "needs_more_sales"
                              ? "No sales yet and no expected weekly estimate. Record sales or add an expected weekly figure."
                              : "7-day forecast will appear after the next forecast run."}
                        </p>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          <section
            className="card page-stack"
            aria-labelledby="recent-transactions-heading"
          >
            <div className="card-header" style={{ marginBottom: 0 }}>
              <div>
                <h2 id="recent-transactions-heading">Recent Transactions</h2>
                <p className="field-hint">
                  Latest sales, purchases, and shop expenses.
                </p>
              </div>
              <Link href="/notes" className="btn btn--secondary btn--compact">
                + Record a Note
              </Link>
            </div>

            {recentTransactions.length === 0 ? (
              <p className="text-muted">
                No transactions recorded yet. Tap &ldquo;+ Record a Note&rdquo;
                to log your first sale, purchase, or expense.
              </p>
            ) : (
              <>
                <ul className="tx-list">
                  {visibleTransactions.map((tx, idx) => {
                    const product =
                      tx.product_id !== null && tx.product_id !== undefined
                        ? productsById.get(tx.product_id)
                        : undefined;
                    const title =
                      tx.type === "expense"
                        ? (product?.name ?? "Shop expense")
                        : (product?.name ??
                          (tx.product_id !== null && tx.product_id !== undefined
                            ? `Product #${String(tx.product_id)}`
                            : "Recorded item"));
                    const hasQty =
                      tx.quantity !== null &&
                      tx.quantity !== undefined &&
                      Number.isFinite(tx.quantity);

                    return (
                      <li
                        key={String(tx.transaction_id ?? idx)}
                        className="tx-row"
                      >
                        <div className="tx-main">
                          <div className="status-pill-group">
                            <TransactionTypeBadge type={tx.type} />
                            <span className="tx-title">{title}</span>
                          </div>
                          <div className="tx-meta">
                            {tx.transaction_date ? (
                              <span className="tabular-nums">
                                {formatShortDate(tx.transaction_date)}
                              </span>
                            ) : null}
                            {hasQty ? (
                              <span className="tabular-nums">
                                {formatQuantity(
                                  tx.quantity as number,
                                  tx.unit ?? product?.unit,
                                )}
                              </span>
                            ) : null}
                          </div>
                        </div>
                        <span className="tx-amount tabular-nums">
                          {formatNaira(tx.amount ?? 0, {
                            maximumFractionDigits: 0,
                          })}
                        </span>
                      </li>
                    );
                  })}
                </ul>

                {recentTransactions.length > TRANSACTIONS_DEFAULT_LIMIT ? (
                  <div className="btn-row">
                    <button
                      type="button"
                      className="btn btn--secondary btn--compact"
                      onClick={() => setShowAllTransactions((prev) => !prev)}
                    >
                      {showAllTransactions
                        ? "Show fewer"
                        : `Show all ${String(recentTransactions.length)} transactions`}
                    </button>
                  </div>
                ) : null}
              </>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
