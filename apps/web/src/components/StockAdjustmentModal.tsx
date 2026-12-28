"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState, type FormEvent } from "react";
import { z } from "zod";
import {
  apiClient,
  type Product,
  type StockAdjustmentCreate,
} from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
import { formatQuantity } from "@/lib/format";
import { AlertBanner } from "./AlertBanner";

interface StockAdjustmentModalProps {
  product: Product;
  onClose: () => void;
  onAdjusted: (updated: Product) => void;
}

const adjustmentSchema = z.object({
  counted_quantity: z
    .number({ error: "Enter the quantity you counted." })
    .min(0, "Counted stock cannot be negative."),
  reason: z.string().trim().max(240, "Reason is too long."),
});

export function StockAdjustmentModal({
  product,
  onClose,
  onAdjusted,
}: StockAdjustmentModalProps) {
  const headingId = useId();
  const queryClient = useQueryClient();

  const currentStock = product.stock_on_hand ?? 0;
  const baseUnit = product.unit ?? "unit";

  const [countedText, setCountedText] = useState<string>(() =>
    String(currentStock),
  );
  const [reason, setReason] = useState<string>("");
  const [formError, setFormError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (body: StockAdjustmentCreate) =>
      apiClient.createStockAdjustment(body),
    onSuccess: async (updated) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["products"] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
      ]);
      onAdjusted(updated);
    },
  });

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !mutation.isPending) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mutation.isPending, onClose]);

  const parsedCounted =
    countedText.trim().length > 0 ? Number(countedText.trim()) : Number.NaN;
  const hasValidCount = Number.isFinite(parsedCounted) && parsedCounted >= 0;
  const delta = hasValidCount
    ? Math.round((parsedCounted - currentStock) * 1000) / 1000
    : null;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    mutation.reset();

    const productId = product.product_id;
    if (productId === undefined) {
      setFormError("This product is missing an ID.");
      return;
    }

    const parsed = adjustmentSchema.safeParse({
      counted_quantity: parsedCounted,
      reason,
    });

    if (!parsed.success) {
      setFormError(
        parsed.error.issues[0]?.message ?? "Check the stock count value.",
      );
      return;
    }

    const payload: StockAdjustmentCreate = {
      product_id: productId,
      counted_quantity: parsed.data.counted_quantity,
      ...(parsed.data.reason.length > 0 ? { reason: parsed.data.reason } : {}),
    };

    mutation.mutate(payload);
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget && !mutation.isPending) {
          onClose();
        }
      }}
    >
      <div
        className="modal-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={headingId}
      >
        <div className="modal-header">
          <h2 id={headingId}>Stock count · {product.name ?? "Product"}</h2>
          <button
            type="button"
            className="btn btn--secondary btn--icon"
            onClick={onClose}
            aria-label="Close stock count modal"
            disabled={mutation.isPending}
          >
            ✕
          </button>
        </div>

        <form onSubmit={handleSubmit} noValidate>
          <div className="modal-body">
            {formError ? (
              <AlertBanner variant="danger">{formError}</AlertBanner>
            ) : null}
            {mutation.isError ? (
              <AlertBanner variant="danger">
                {formatApiError(mutation.error)}
              </AlertBanner>
            ) : null}

            <div className="info-row">
              <span className="text-muted">Current recorded stock</span>
              <strong className="tabular-nums">
                {formatQuantity(currentStock, baseUnit)}
              </strong>
            </div>

            <div className="field">
              <label htmlFor="stock-counted" className="field-label">
                Physical counted stock ({baseUnit})
              </label>
              <input
                id="stock-counted"
                type="number"
                inputMode="decimal"
                min="0"
                step="any"
                className="input tabular-nums"
                value={countedText}
                onChange={(e) => setCountedText(e.target.value)}
                disabled={mutation.isPending}
                required
              />
            </div>

            {delta !== null ? (
              <div className="info-row" role="status">
                <span className="text-muted">Difference</span>
                {delta > 0 ? (
                  <span className="badge badge--success tabular-nums">
                    <span aria-hidden="true">▲</span>
                    <span>
                      +{formatQuantity(delta, baseUnit)} (
                      {formatQuantity(currentStock)} →{" "}
                      {formatQuantity(parsedCounted)})
                    </span>
                  </span>
                ) : delta < 0 ? (
                  <span className="badge badge--warning tabular-nums">
                    <span aria-hidden="true">▼</span>
                    <span>
                      {formatQuantity(delta, baseUnit)} (
                      {formatQuantity(currentStock)} →{" "}
                      {formatQuantity(parsedCounted)})
                    </span>
                  </span>
                ) : (
                  <span className="badge badge--info tabular-nums">
                    <span aria-hidden="true">=</span>
                    <span>No change ({formatQuantity(currentStock, baseUnit)})</span>
                  </span>
                )}
              </div>
            ) : null}

            <div className="field">
              <label htmlFor="stock-reason" className="field-label">
                Reason (optional)
              </label>
              <input
                id="stock-reason"
                type="text"
                className="input"
                placeholder="e.g. Shelf stock count, damaged pack"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                disabled={mutation.isPending}
              />
            </div>
          </div>

          <div className="modal-footer">
            <button
              type="button"
              className="btn btn--secondary"
              onClick={onClose}
              disabled={mutation.isPending}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="btn btn--primary"
              disabled={mutation.isPending}
            >
              {mutation.isPending ? "Saving count..." : "Save stock count"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
