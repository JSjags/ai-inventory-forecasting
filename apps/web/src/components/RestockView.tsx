"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  apiClient,
  type Dashboard,
  type Product,
  type RecommendationUpdate,
} from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
import {
  computeTotalEstimatedCost,
  DASHBOARD_QUERY_KEY,
  DASHBOARD_STALE_TIME_MS,
  formatLastUpdated,
  sortRecommendations,
} from "@/lib/dashboard/helpers";
import { formatNaira, formatQuantity } from "@/lib/format";
import { AlertBanner } from "./AlertBanner";
import { useAuth } from "./AuthProvider";
import { useOnlineStatus } from "./NetworkStatusBadge";
import { RecommendationCard } from "./RecommendationCard";

type RestockTab = "pending" | "ordered";

export function RestockView() {
  const { status, isAuthenticated } = useAuth();
  const isOnline = useOnlineStatus();
  const queryClient = useQueryClient();

  const [activeTab, setActiveTab] = useState<RestockTab>("pending");
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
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
        setActionFeedback(
          "Order marked as placed. Switch to On Order when the supplier delivers.",
        );
      } else if (variables.update.status === "received") {
        setActionFeedback(
          "Delivery marked as received. Lead time has been recorded — log the purchase note to update stock if needed.",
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
  const totalEstimatedCost = useMemo(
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

  const slowMovingProducts = useMemo(() => {
    const ids = dashboard?.slow_moving_product_ids ?? [];
    return ids
      .map((id) => productsById.get(id))
      .filter((item): item is Product => item !== undefined);
  }, [dashboard, productsById]);

  const needsMoreSalesProducts = useMemo(() => {
    const ids = dashboard?.needs_more_sales_product_ids ?? [];
    return ids
      .map((id) => productsById.get(id))
      .filter((item): item is Product => item !== undefined);
  }, [dashboard, productsById]);

  const displayedRecs = activeTab === "pending" ? pendingRecs : orderedRecs;
  const effectiveNowMs = Math.max(nowMs, dashboardQuery.dataUpdatedAt);
  const lastUpdatedLabel = formatLastUpdated(
    dashboardQuery.dataUpdatedAt,
    effectiveNowMs,
  );
  const isShowingOfflineSnapshot = !isOnline && dashboard !== undefined;

  if (status === "loading") {
    return (
      <div className="page-stack">
        <div className="page-header">
          <div>
            <h1>Restock List</h1>
            <p className="page-subtitle">
              Recommended order quantities and estimated costs calculated on the
              server.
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
            <h1>Restock List</h1>
            <p className="page-subtitle">
              Recommended order quantities and estimated costs calculated on the
              server.
            </p>
          </div>
        </div>

        <section
          className="card page-stack"
          aria-labelledby="restock-auth-heading"
        >
          <div className="card-header" style={{ marginBottom: 0 }}>
            <h2 id="restock-auth-heading">Sign in to view restock advice</h2>
            <span className="badge badge--warning">
              <span aria-hidden="true">!</span>
              <span>Signed out</span>
            </span>
          </div>
          <p className="text-muted">
            Sign in to see items that have reached their reorder point, mark
            orders as placed or received, and track supplier lead times.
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
          <h1>Restock List</h1>
          <p className="page-subtitle">
            Order quantities and estimated Naira costs calculated on the server.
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
              ? "You are offline and no saved restock snapshot is available yet. Reconnect to load your restock list."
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
          <p className="text-muted">Loading restock recommendations...</p>
        </section>
      ) : dashboard !== undefined ? (
        <>
          <section className="kpi-grid" aria-label="Restock cost summary">
            <article className="card">
              <div className="kpi-label">Needs order</div>
              <div className="kpi-value tabular-nums">{pendingRecs.length}</div>
              <p className="kpi-note">Items at or below reorder point</p>
            </article>

            <article className="card">
              <div className="kpi-label">Est. restock cost</div>
              <div className="kpi-value tabular-nums">
                {formatNaira(totalEstimatedCost, { maximumFractionDigits: 0 })}
              </div>
              <p className="kpi-note">Total for pending orders</p>
            </article>

            <article className="card">
              <div className="kpi-label">On order</div>
              <div className="kpi-value tabular-nums">{orderedRecs.length}</div>
              <p className="kpi-note">Awaiting supplier delivery</p>
            </article>
          </section>

          <div
            className="segment-group segment-group--two"
            role="tablist"
            aria-label="Restock status filter"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "pending"}
              className="segment-btn tabular-nums"
              onClick={() => setActiveTab("pending")}
            >
              Needs Order ({pendingRecs.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "ordered"}
              className="segment-btn tabular-nums"
              onClick={() => setActiveTab("ordered")}
            >
              On Order ({orderedRecs.length})
            </button>
          </div>

          {displayedRecs.length === 0 ? (
            <section
              className="card page-stack"
              aria-labelledby="restock-empty-heading"
            >
              <div className="card-header" style={{ marginBottom: 0 }}>
                <h2 id="restock-empty-heading">
                  {activeTab === "pending"
                    ? "No restock orders needed right now"
                    : "No orders waiting for delivery"}
                </h2>
                <span className="badge badge--success">
                  <span aria-hidden="true">✓</span>
                  <span>
                    {activeTab === "pending" ? "Up to date" : "Clear"}
                  </span>
                </span>
              </div>
              <p className="text-muted">
                {activeTab === "pending"
                  ? orderedRecs.length > 0
                    ? `All due items are already on order (${String(orderedRecs.length)} waiting for delivery).`
                    : "Every tracked product is above its reorder point. New recommendations appear automatically after sales and nightly forecast runs."
                  : "When you mark a pending recommendation as ordered, it moves here so you can record when the supplier delivers."}
              </p>
              <div className="btn-row">
                {activeTab === "pending" && orderedRecs.length > 0 ? (
                  <button
                    type="button"
                    className="btn btn--primary"
                    onClick={() => setActiveTab("ordered")}
                  >
                    View On Order ({orderedRecs.length})
                  </button>
                ) : activeTab === "ordered" && pendingRecs.length > 0 ? (
                  <button
                    type="button"
                    className="btn btn--primary"
                    onClick={() => setActiveTab("pending")}
                  >
                    View Needs Order ({pendingRecs.length})
                  </button>
                ) : (
                  <>
                    <Link href="/notes" className="btn btn--primary">
                      + Record a Note
                    </Link>
                    <Link href="/products" className="btn btn--secondary">
                      Check products
                    </Link>
                  </>
                )}
              </div>
            </section>
          ) : (
            <div
              className="rec-list"
              role="tabpanel"
              aria-label={
                activeTab === "pending"
                  ? "Items needing restock order"
                  : "Items currently on order"
              }
            >
              {displayedRecs.map((rec) => {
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
                    variant="detailed"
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
          )}

          {slowMovingProducts.length > 0 ||
          needsMoreSalesProducts.length > 0 ? (
            <section
              className="guidance-grid"
              aria-label="Items excluded from restock advice"
            >
              {slowMovingProducts.length > 0 ? (
                <article className="card page-stack">
                  <div className="card-header" style={{ marginBottom: 0 }}>
                    <h2>Slow-moving items</h2>
                    <span className="badge badge--danger tabular-nums">
                      <span aria-hidden="true">−</span>
                      <span>{slowMovingProducts.length}</span>
                    </span>
                  </div>
                  <p className="text-muted">
                    No sales recorded for 28 days, so restock orders are paused
                    for these items until demand picks up:
                  </p>
                  <ul className="info-list">
                    {slowMovingProducts.map((product) => (
                      <li
                        key={String(product.product_id ?? product.name)}
                        className="info-row"
                      >
                        <strong>{product.name ?? "Unnamed product"}</strong>
                        <span className="tabular-nums text-muted">
                          {formatQuantity(
                            product.stock_on_hand ?? 0,
                            product.unit,
                          )}{" "}
                          in stock
                        </span>
                      </li>
                    ))}
                  </ul>
                </article>
              ) : null}

              {needsMoreSalesProducts.length > 0 ? (
                <article className="card page-stack">
                  <div className="card-header" style={{ marginBottom: 0 }}>
                    <h2>More sales needed</h2>
                    <span className="badge badge--info tabular-nums">
                      <span aria-hidden="true">i</span>
                      <span>{needsMoreSalesProducts.length}</span>
                    </span>
                  </div>
                  <p className="text-muted">
                    These products have no sales yet and no expected weekly
                    sales estimate. Record sales or add an expected weekly
                    figure in Products to unlock restock advice:
                  </p>
                  <ul className="info-list">
                    {needsMoreSalesProducts.map((product) => (
                      <li
                        key={String(product.product_id ?? product.name)}
                        className="info-row"
                      >
                        <strong>{product.name ?? "Unnamed product"}</strong>
                        <span className="tabular-nums text-muted">
                          {formatQuantity(
                            product.stock_on_hand ?? 0,
                            product.unit,
                          )}{" "}
                          in stock
                        </span>
                      </li>
                    ))}
                  </ul>
                  <div className="btn-row">
                    <Link href="/products" className="btn btn--secondary">
                      Set expected weekly sales
                    </Link>
                  </div>
                </article>
              ) : null}
            </section>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
