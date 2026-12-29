"use client";

import { useState } from "react";
import type { Recommendation, RecommendationUpdate } from "@/lib/api/client";
import { getTodayIsoDate } from "@/lib/dashboard/helpers";
import { formatNaira, formatQuantity } from "@/lib/format";
import { ConfirmModal } from "./ConfirmModal";

interface RecommendationCardProps {
  recommendation: Recommendation;
  productName?: string;
  baseUnit?: string;
  variant?: "compact" | "detailed";
  isOnline: boolean;
  isMutating: boolean;
  mutatingStatus?: RecommendationUpdate["status"] | null;
  onAction: (id: number, update: RecommendationUpdate) => void;
}

export function RecommendationCard({
  recommendation,
  productName,
  baseUnit,
  variant = "detailed",
  isOnline,
  isMutating,
  mutatingStatus = null,
  onAction,
}: RecommendationCardProps) {
  const [receivedDate, setReceivedDate] = useState<string>(() =>
    getTodayIsoDate(),
  );
  const [confirmDismissOpen, setConfirmDismissOpen] = useState(false);

  const recId = recommendation.recommendation_id;
  const status = recommendation.status ?? "pending";
  const isPending = status === "pending";
  const isOrdered = status === "ordered";
  const unit = baseUnit ?? "unit";
  const purchaseUnit = recommendation.purchase_unit ?? unit;
  const purchaseUnits = recommendation.purchase_units ?? 0;
  const estimatedCost = recommendation.estimated_cost ?? 0;
  const stockPosition = recommendation.stock_position ?? 0;
  const reorderPoint = recommendation.reorder_point ?? 0;
  const leadTimeDemand = recommendation.lead_time_demand ?? 0;
  const safetyStock = recommendation.safety_stock ?? 0;
  const orderQuantity = recommendation.order_quantity ?? 0;

  const displayMessage =
    recommendation.message && recommendation.message.trim().length > 0
      ? recommendation.message
      : `Buy ${formatQuantity(purchaseUnits, purchaseUnit)} of ${productName ?? "product"} (about ${formatNaira(estimatedCost, { maximumFractionDigits: 0 })})`;

  const actionsDisabled = !isOnline || isMutating || recId === undefined;
  const dateInputId = `received-date-${String(recId ?? recommendation.product_id ?? "item")}`;

  function handleAction(nextStatus: RecommendationUpdate["status"]) {
    if (recId === undefined || actionsDisabled) {
      return;
    }
    if (nextStatus === "received") {
      onAction(recId, {
        status: "received",
        ...(receivedDate.trim().length > 0 ? { date: receivedDate.trim() } : {}),
      });
      return;
    }
    onAction(recId, { status: nextStatus });
  }

  return (
    <article
      className={
        isPending
          ? "card rec-card rec-card--pending"
          : "card rec-card rec-card--ordered"
      }
    >
      <div className="rec-card-top">
        <div className="status-pill-group">
          {isPending ? (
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
              <span>Needs order</span>
            </span>
          ) : (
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
          )}

          {recommendation.limited_history ? (
            <span
              className="badge badge--info"
              title="Fewer than 14 days of sales history — buffer uses extra safety margin"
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
              <span>Limited history</span>
            </span>
          ) : null}
        </div>

        <span className="rec-cost tabular-nums">
          {formatNaira(estimatedCost, { maximumFractionDigits: 0 })}
        </span>
      </div>

      <p className="rec-message">{displayMessage}</p>

      {variant === "compact" ? (
        <div className="rec-compact-meta">
          <span>
            Stock position (I):{" "}
            <strong className="tabular-nums">
              {formatQuantity(stockPosition, unit)}
            </strong>
          </span>
          <span>
            Reorder point (ROP):{" "}
            <strong className="tabular-nums">
              {formatQuantity(reorderPoint, unit)}
            </strong>
          </span>
        </div>
      ) : (
        <div className="rec-metrics-grid" aria-label="Restock figures">
          <div className="product-metric">
            <span className="product-metric-label">Stock position (I)</span>
            <span className="product-metric-value tabular-nums">
              {formatQuantity(stockPosition, unit)}
            </span>
          </div>
          <div className="product-metric">
            <span className="product-metric-label">Reorder point (ROP)</span>
            <span className="product-metric-value tabular-nums">
              {formatQuantity(reorderPoint, unit)}
            </span>
          </div>
          <div className="product-metric">
            <span className="product-metric-label">Lead-time demand (DL)</span>
            <span className="product-metric-value tabular-nums">
              {formatQuantity(leadTimeDemand, unit)}
            </span>
          </div>
          <div className="product-metric">
            <span className="product-metric-label">Safety stock (SS)</span>
            <span className="product-metric-value tabular-nums">
              {formatQuantity(safetyStock, unit)}
            </span>
          </div>
          <div className="product-metric">
            <span className="product-metric-label">Order qty</span>
            <span className="product-metric-value tabular-nums">
              {formatQuantity(purchaseUnits, purchaseUnit)}
            </span>
            <span className="field-hint tabular-nums">
              {formatQuantity(orderQuantity, unit)}
            </span>
          </div>
          <div className="product-metric">
            <span className="product-metric-label">Estimated cost</span>
            <span className="product-metric-value tabular-nums">
              {formatNaira(estimatedCost, { maximumFractionDigits: 0 })}
            </span>
          </div>
        </div>
      )}

      <div className="rec-actions-bar">
        {isPending ? (
          <div className="btn-row">
            <button
              type="button"
              className="btn btn--primary"
              disabled={actionsDisabled}
              onClick={() => handleAction("ordered")}
            >
              {isMutating && mutatingStatus === "ordered"
                ? "Marking ordered..."
                : "Mark ordered"}
            </button>
            <button
              type="button"
              className="btn btn--danger"
              disabled={actionsDisabled}
              onClick={() => setConfirmDismissOpen(true)}
            >
              {isMutating && mutatingStatus === "dismissed"
                ? "Dismissing..."
                : "Dismiss"}
            </button>
          </div>
        ) : null}

        {isOrdered ? (
          <div className="rec-received-controls">
            <div className="rec-date-field">
              <label htmlFor={dateInputId} className="field-label">
                Date received
              </label>
              <input
                id={dateInputId}
                type="date"
                className="input tabular-nums"
                value={receivedDate}
                onChange={(e) => setReceivedDate(e.target.value)}
                disabled={actionsDisabled}
              />
            </div>
            <div className="btn-row rec-received-buttons">
              <button
                type="button"
                className="btn btn--primary"
                disabled={actionsDisabled}
                onClick={() => handleAction("received")}
              >
                {isMutating && mutatingStatus === "received"
                  ? "Marking received..."
                  : "Mark received"}
              </button>
              <button
                type="button"
                className="btn btn--danger"
                disabled={actionsDisabled}
                onClick={() => setConfirmDismissOpen(true)}
              >
                {isMutating && mutatingStatus === "dismissed"
                  ? "Dismissing..."
                  : "Dismiss"}
              </button>
            </div>
          </div>
        ) : null}

        {!isOnline ? (
          <p className="field-hint">
            Reconnect to update order status on the server.
          </p>
        ) : null}
      </div>
      <ConfirmModal
        open={confirmDismissOpen}
        title="Dismiss restock advice?"
        description="This recommendation will be removed from your active restock list. You can still record a purchase note whenever you restock this item."
        detail={displayMessage}
        confirmLabel="Dismiss advice"
        confirmPendingLabel="Dismissing..."
        variant="warning"
        isPending={isMutating && mutatingStatus === "dismissed"}
        onCancel={() => setConfirmDismissOpen(false)}
        onConfirm={() => {
          setConfirmDismissOpen(false);
          handleAction("dismissed");
        }}
      />
    </article>
  );
}
