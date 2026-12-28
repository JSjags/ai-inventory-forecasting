"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { z } from "zod";
import {
  apiClient,
  type Product,
  type ProductCreate,
  type ProductUpdate,
} from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
import { formatNaira, formatQuantity } from "@/lib/format";
import {
  buildUnitConversions,
  costPerBaseUnitToPurchaseUnit,
  costPerPurchaseUnitToBaseUnit,
  parseAliases,
} from "@/lib/products/unitCost";
import { AlertBanner } from "./AlertBanner";

interface ProductFormModalProps {
  product: Product | null;
  initialName?: string;
  initialUnit?: string;
  onClose: () => void;
  onSaved: (product: Product, mode: "create" | "edit") => void;
}

interface EditableConversionRow {
  id: number;
  unit: string;
  factor: string;
}

type CostInputMode = "base" | "purchase";

const productBaseSchema = z.object({
  name: z.string().trim().min(1, "Enter a product name."),
  unit: z.string().trim().min(1, "Enter a base unit (e.g. pack, piece, tin)."),
  cost_price: z
    .number({ error: "Enter a valid cost price." })
    .min(0, "Cost price cannot be negative."),
  selling_price: z
    .number({ error: "Enter a valid selling price." })
    .min(0, "Selling price cannot be negative."),
  lead_time_days: z
    .number({ error: "Enter a valid lead time." })
    .int("Lead time must be a whole number of days.")
    .min(1, "Lead time must be at least 1 day.")
    .max(60, "Lead time cannot exceed 60 days."),
  opening_stock: z
    .number({ error: "Enter a valid opening stock." })
    .min(0, "Opening stock cannot be negative."),
  expected_weekly_sales: z
    .number({ error: "Enter a valid expected weekly sales estimate." })
    .min(0, "Expected weekly sales cannot be negative.")
    .nullable(),
});

function initialConversionRows(product: Product | null): EditableConversionRow[] {
  const entries = Object.entries(product?.unit_conversions ?? {});
  return entries.map(([unit, factor], index) => ({
    id: index + 1,
    unit,
    factor: String(factor),
  }));
}

function parseNonEmptyNumber(raw: string): number {
  const trimmed = raw.trim();
  if (trimmed.length === 0) {
    return Number.NaN;
  }
  return Number(trimmed);
}

export function ProductFormModal({
  product,
  initialName,
  initialUnit,
  onClose,
  onSaved,
}: ProductFormModalProps) {
  const isEdit = product !== null;
  const headingId = useId();
  const queryClient = useQueryClient();
  const nextRowIdRef = useRef<number>(
    Object.keys(product?.unit_conversions ?? {}).length + 1,
  );

  const [name, setName] = useState<string>(
    () => product?.name ?? initialName ?? "",
  );
  const [aliasesText, setAliasesText] = useState<string>(() =>
    (product?.aliases ?? []).join(", "),
  );
  const [baseUnit, setBaseUnit] = useState<string>(
    () => product?.unit ?? (initialUnit?.trim() || "pack"),
  );
  const [purchaseUnit, setPurchaseUnit] = useState<string>(
    () => product?.purchase_unit ?? "",
  );
  const [conversionRows, setConversionRows] = useState<EditableConversionRow[]>(
    () => initialConversionRows(product),
  );
  const [costInputMode, setCostInputMode] = useState<CostInputMode>("base");
  const [costPriceText, setCostPriceText] = useState<string>(() =>
    product?.cost_price !== undefined ? String(product.cost_price) : "",
  );
  const [sellingPriceText, setSellingPriceText] = useState<string>(() =>
    product?.selling_price !== undefined ? String(product.selling_price) : "",
  );
  const [openingStockText, setOpeningStockText] = useState<string>("0");
  const [leadTimeText, setLeadTimeText] = useState<string>(() =>
    String(product?.lead_time_days ?? 2),
  );
  const [expectedWeeklySalesText, setExpectedWeeklySalesText] = useState<string>(
    () =>
      product?.expected_weekly_sales !== null &&
      product?.expected_weekly_sales !== undefined
        ? String(product.expected_weekly_sales)
        : "",
  );
  const [formError, setFormError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: async (
      payload:
        | { mode: "create"; body: ProductCreate }
        | { mode: "edit"; id: number; body: ProductUpdate },
    ) => {
      if (payload.mode === "create") {
        return apiClient.createProduct(payload.body);
      }
      return apiClient.updateProduct(payload.id, payload.body);
    },
    onSuccess: async (saved) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["products"] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
      ]);
      onSaved(saved, isEdit ? "edit" : "create");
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

  const normalizedBase = baseUnit.trim().toLowerCase();
  const normalizedPurchase = purchaseUnit.trim().toLowerCase();
  const needsPurchaseConversion =
    normalizedPurchase.length > 0 && normalizedPurchase !== normalizedBase;

  const purchaseUnitRow = needsPurchaseConversion
    ? conversionRows.find(
        (row) => row.unit.trim().toLowerCase() === normalizedPurchase,
      )
    : undefined;

  const purchaseUnitFactorNum = purchaseUnitRow
    ? parseNonEmptyNumber(purchaseUnitRow.factor)
    : Number.NaN;
  const purchaseUnitFactor =
    Number.isFinite(purchaseUnitFactorNum) && purchaseUnitFactorNum > 0
      ? purchaseUnitFactorNum
      : null;

  const canEnterPurchaseUnitCost =
    needsPurchaseConversion && purchaseUnitFactor !== null;
  const effectiveCostMode: CostInputMode =
    costInputMode === "purchase" && canEnterPurchaseUnitCost
      ? "purchase"
      : "base";

  const parsedEnteredCost = parseNonEmptyNumber(costPriceText);
  const computedBaseCostFromPurchase =
    effectiveCostMode === "purchase" && purchaseUnitFactor !== null
      ? costPerPurchaseUnitToBaseUnit(parsedEnteredCost, purchaseUnitFactor)
      : null;

  const parsedAliasesPreview = parseAliases(aliasesText);

  function addConversionRow(prefillUnit = "") {
    const id = nextRowIdRef.current;
    nextRowIdRef.current += 1;
    setConversionRows((prev) => [...prev, { id, unit: prefillUnit, factor: "" }]);
  }

  function updateConversionRow(
    id: number,
    field: "unit" | "factor",
    value: string,
  ) {
    setConversionRows((prev) =>
      prev.map((row) => (row.id === id ? { ...row, [field]: value } : row)),
    );
  }

  function removeConversionRow(id: number) {
    setConversionRows((prev) => prev.filter((row) => row.id !== id));
  }

  function switchCostMode(nextMode: CostInputMode) {
    if (nextMode === effectiveCostMode) {
      return;
    }
    if (nextMode === "purchase" && purchaseUnitFactor !== null) {
      const currentBase = parseNonEmptyNumber(costPriceText);
      if (Number.isFinite(currentBase) && currentBase >= 0) {
        const converted = costPerBaseUnitToPurchaseUnit(
          currentBase,
          purchaseUnitFactor,
        );
        if (converted !== null) {
          setCostPriceText(String(converted));
        }
      }
      setCostInputMode("purchase");
      return;
    }

    if (nextMode === "base") {
      if (effectiveCostMode === "purchase" && purchaseUnitFactor !== null) {
        const currentPurchase = parseNonEmptyNumber(costPriceText);
        const converted = costPerPurchaseUnitToBaseUnit(
          currentPurchase,
          purchaseUnitFactor,
        );
        if (converted !== null) {
          setCostPriceText(String(converted));
        }
      }
      setCostInputMode("base");
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    mutation.reset();

    const conversionResult = buildUnitConversions({
      baseUnit,
      purchaseUnit,
      rows: conversionRows,
    });

    if (!conversionResult.ok) {
      setFormError(conversionResult.error);
      return;
    }

    let finalCostPrice: number;
    if (effectiveCostMode === "purchase") {
      if (
        purchaseUnitFactor === null ||
        computedBaseCostFromPurchase === null
      ) {
        setFormError(
          `Enter a valid cost price per ${normalizedPurchase} (0 or greater).`,
        );
        return;
      }
      finalCostPrice = computedBaseCostFromPurchase;
    } else {
      finalCostPrice = parseNonEmptyNumber(costPriceText);
    }

    const sellingPrice = parseNonEmptyNumber(sellingPriceText);
    const openingStock = isEdit
      ? 0
      : openingStockText.trim().length === 0
        ? 0
        : Number(openingStockText.trim());
    const leadTimeDays = parseNonEmptyNumber(leadTimeText);
    const expectedWeeklySales =
      expectedWeeklySalesText.trim().length === 0
        ? null
        : Number(expectedWeeklySalesText.trim());

    const parsed = productBaseSchema.safeParse({
      name,
      unit: baseUnit,
      cost_price: finalCostPrice,
      selling_price: sellingPrice,
      lead_time_days: leadTimeDays,
      opening_stock: openingStock,
      expected_weekly_sales: expectedWeeklySales,
    });

    if (!parsed.success) {
      setFormError(
        parsed.error.issues[0]?.message ?? "Please check the product details.",
      );
      return;
    }

    const aliases = parseAliases(aliasesText);
    const normalizedUnit = parsed.data.unit.toLowerCase();
    const cleanedPurchaseUnit =
      normalizedPurchase.length > 0 ? normalizedPurchase : null;

    if (isEdit) {
      const productId = product.product_id;
      if (productId === undefined) {
        setFormError("This product is missing an ID and cannot be updated.");
        return;
      }
      const body: ProductUpdate = {
        name: parsed.data.name,
        aliases,
        unit: normalizedUnit,
        purchase_unit: cleanedPurchaseUnit,
        unit_conversions: conversionResult.conversions,
        cost_price: parsed.data.cost_price,
        selling_price: parsed.data.selling_price,
        lead_time_days: parsed.data.lead_time_days,
        expected_weekly_sales: parsed.data.expected_weekly_sales,
      };
      mutation.mutate({ mode: "edit", id: productId, body });
    } else {
      const body: ProductCreate = {
        name: parsed.data.name,
        aliases,
        unit: normalizedUnit,
        purchase_unit: cleanedPurchaseUnit,
        unit_conversions: conversionResult.conversions,
        cost_price: parsed.data.cost_price,
        selling_price: parsed.data.selling_price,
        opening_stock: parsed.data.opening_stock,
        lead_time_days: parsed.data.lead_time_days,
        expected_weekly_sales: parsed.data.expected_weekly_sales,
      };
      mutation.mutate({ mode: "create", body });
    }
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
          <h2 id={headingId}>{isEdit ? "Edit product" : "Add product"}</h2>
          <button
            type="button"
            className="btn btn--secondary btn--icon"
            onClick={onClose}
            aria-label="Close product form"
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

            <div className="field">
              <label htmlFor="prod-name" className="field-label">
                Product name
              </label>
              <input
                id="prod-name"
                type="text"
                className="input"
                placeholder="e.g. Peak milk"
                value={name}
                onChange={(e) => setName(e.target.value)}
                disabled={mutation.isPending}
                required
              />
            </div>

            <div className="field">
              <label htmlFor="prod-aliases" className="field-label">
                Other names / aliases (optional)
              </label>
              <input
                id="prod-aliases"
                type="text"
                className="input"
                placeholder="e.g. peak, tin milk, evaporated milk"
                value={aliasesText}
                onChange={(e) => setAliasesText(e.target.value)}
                disabled={mutation.isPending}
              />
              <p className="field-hint">
                Separate with commas. Helps match Pidgin or short names in your
                notes.
              </p>
              {parsedAliasesPreview.length > 0 ? (
                <div className="chip-list" aria-label="Alias preview">
                  {parsedAliasesPreview.map((alias) => (
                    <span key={alias} className="chip">
                      {alias}
                    </span>
                  ))}
                </div>
              ) : null}
            </div>

            <div className="field-grid">
              <div className="field">
                <label htmlFor="prod-base-unit" className="field-label">
                  Base unit (selling unit)
                </label>
                <input
                  id="prod-base-unit"
                  type="text"
                  className="input"
                  placeholder="pack, piece, tin, bottle"
                  value={baseUnit}
                  onChange={(e) => setBaseUnit(e.target.value)}
                  disabled={mutation.isPending}
                  required
                />
                <p className="field-hint">
                  Stock on hand is always tracked in this unit.
                </p>
              </div>

              <div className="field">
                <label htmlFor="prod-purchase-unit" className="field-label">
                  Purchase unit (optional)
                </label>
                <input
                  id="prod-purchase-unit"
                  type="text"
                  className="input"
                  placeholder="e.g. carton, bag, crate"
                  value={purchaseUnit}
                  onChange={(e) => setPurchaseUnit(e.target.value)}
                  disabled={mutation.isPending}
                />
                <p className="field-hint">
                  Unit you buy from suppliers for restock orders.
                </p>
              </div>
            </div>

            <div className="field">
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 8,
                }}
              >
                <span className="field-label">Unit conversions</span>
                <div className="btn-row">
                  {needsPurchaseConversion && !purchaseUnitRow ? (
                    <button
                      type="button"
                      className="btn btn--secondary"
                      onClick={() => addConversionRow(normalizedPurchase)}
                      disabled={mutation.isPending}
                    >
                      + Add &ldquo;{normalizedPurchase}&rdquo; conversion
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="btn btn--secondary"
                    onClick={() => addConversionRow("")}
                    disabled={mutation.isPending}
                  >
                    + Add unit
                  </button>
                </div>
              </div>

              {conversionRows.length === 0 ? (
                <p className="field-hint">
                  Add a conversion if you buy or sell in larger packs (e.g. 1
                  carton = 12 {normalizedBase || "packs"}).
                </p>
              ) : (
                <div className="conversion-list">
                  {conversionRows.map((row, idx) => (
                    <div key={row.id} className="conversion-row">
                      <div className="field">
                        <label
                          htmlFor={`conv-unit-${String(row.id)}`}
                          className="field-hint"
                        >
                          1 unit name ({idx + 1})
                        </label>
                        <input
                          id={`conv-unit-${String(row.id)}`}
                          type="text"
                          className="input"
                          placeholder="e.g. carton"
                          value={row.unit}
                          onChange={(e) =>
                            updateConversionRow(row.id, "unit", e.target.value)
                          }
                          disabled={mutation.isPending}
                        />
                      </div>

                      <div className="field">
                        <label
                          htmlFor={`conv-factor-${String(row.id)}`}
                          className="field-hint"
                        >
                          = {normalizedBase || "base"}s
                        </label>
                        <input
                          id={`conv-factor-${String(row.id)}`}
                          type="number"
                          inputMode="decimal"
                          min="0.001"
                          step="any"
                          className="input tabular-nums"
                          placeholder="12"
                          value={row.factor}
                          onChange={(e) =>
                            updateConversionRow(
                              row.id,
                              "factor",
                              e.target.value,
                            )
                          }
                          disabled={mutation.isPending}
                        />
                      </div>

                      <button
                        type="button"
                        className="btn btn--secondary btn--icon"
                        onClick={() => removeConversionRow(row.id)}
                        aria-label={`Remove conversion row ${String(idx + 1)}`}
                        disabled={mutation.isPending}
                      >
                        ✕
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <hr className="divider" />

            <div className="field">
              <span className="field-label">Enter cost price by</span>
              <div
                className="segment-group segment-group--two"
                role="group"
                aria-label="Cost price input unit"
              >
                <button
                  type="button"
                  className="segment-btn"
                  aria-pressed={effectiveCostMode === "base"}
                  onClick={() => switchCostMode("base")}
                  disabled={mutation.isPending}
                >
                  Per {normalizedBase || "base unit"}
                </button>
                <button
                  type="button"
                  className="segment-btn"
                  aria-pressed={effectiveCostMode === "purchase"}
                  onClick={() => switchCostMode("purchase")}
                  disabled={mutation.isPending || !canEnterPurchaseUnitCost}
                >
                  Per {normalizedPurchase || "purchase unit"}
                </button>
              </div>
              {!canEnterPurchaseUnitCost ? (
                <p className="field-hint">
                  Set a purchase unit and its conversion above to enter cost per
                  carton/bag and auto-calculate base cost.
                </p>
              ) : null}
            </div>

            <div className="field-grid">
              <div className="field">
                <label htmlFor="prod-cost" className="field-label">
                  {effectiveCostMode === "purchase"
                    ? `Cost price per ${normalizedPurchase} (₦)`
                    : `Cost price per ${normalizedBase || "base unit"} (₦)`}
                </label>
                <input
                  id="prod-cost"
                  type="number"
                  inputMode="decimal"
                  min="0"
                  step="any"
                  className="input tabular-nums"
                  placeholder={
                    effectiveCostMode === "purchase" ? "30000" : "2500"
                  }
                  value={costPriceText}
                  onChange={(e) => setCostPriceText(e.target.value)}
                  disabled={mutation.isPending}
                  required
                />
              </div>

              <div className="field">
                <label htmlFor="prod-selling" className="field-label">
                  Selling price per {normalizedBase || "base unit"} (₦)
                </label>
                <input
                  id="prod-selling"
                  type="number"
                  inputMode="decimal"
                  min="0"
                  step="any"
                  className="input tabular-nums"
                  placeholder="2800"
                  value={sellingPriceText}
                  onChange={(e) => setSellingPriceText(e.target.value)}
                  disabled={mutation.isPending}
                  required
                />
              </div>
            </div>

            {effectiveCostMode === "purchase" &&
            purchaseUnitFactor !== null &&
            computedBaseCostFromPurchase !== null ? (
              <div className="cost-preview" role="status">
                <span className="field-hint">
                  Auto-converted base cost saved to server
                </span>
                <span className="cost-preview-value">
                  {formatNaira(computedBaseCostFromPurchase)} per{" "}
                  {normalizedBase || "unit"}
                </span>
                <span className="field-hint">
                  {formatNaira(parsedEnteredCost)} per {normalizedPurchase} ÷{" "}
                  {formatQuantity(purchaseUnitFactor, normalizedBase || "unit")}
                </span>
              </div>
            ) : null}

            <div className="field-grid">
              {!isEdit ? (
                <div className="field">
                  <label htmlFor="prod-opening" className="field-label">
                    Opening stock ({normalizedBase || "base units"})
                  </label>
                  <input
                    id="prod-opening"
                    type="number"
                    inputMode="decimal"
                    min="0"
                    step="any"
                    className="input tabular-nums"
                    placeholder="0"
                    value={openingStockText}
                    onChange={(e) => setOpeningStockText(e.target.value)}
                    disabled={mutation.isPending}
                  />
                </div>
              ) : null}

              <div className="field">
                <label htmlFor="prod-lead-time" className="field-label">
                  Supplier lead time (days)
                </label>
                <input
                  id="prod-lead-time"
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={60}
                  step={1}
                  className="input tabular-nums"
                  value={leadTimeText}
                  onChange={(e) => setLeadTimeText(e.target.value)}
                  disabled={mutation.isPending}
                  required
                />
                <p className="field-hint">
                  Days for delivery after ordering (1–60, default 2).
                </p>
              </div>

              <div className="field">
                <label htmlFor="prod-expected-weekly" className="field-label">
                  Expected weekly sales (optional)
                </label>
                <input
                  id="prod-expected-weekly"
                  type="number"
                  inputMode="decimal"
                  min="0"
                  step="any"
                  className="input tabular-nums"
                  placeholder="e.g. 24"
                  value={expectedWeeklySalesText}
                  onChange={(e) => setExpectedWeeklySalesText(e.target.value)}
                  disabled={mutation.isPending}
                />
                <p className="field-hint">
                  Rough {normalizedBase || "unit"}s sold per week (helps new
                  products get restock advice sooner).
                </p>
              </div>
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
              {mutation.isPending
                ? isEdit
                  ? "Saving changes..."
                  : "Adding product..."
                : isEdit
                  ? "Save changes"
                  : "Add product"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
