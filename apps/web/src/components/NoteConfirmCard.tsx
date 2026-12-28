"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useMemo, useRef, useState, type FormEvent } from "react";
import {
  apiClient,
  type ConfirmResult,
  type DraftEntry,
  type Product,
} from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
import { formatNaira, formatQuantity } from "@/lib/format";
import {
  computeAmount,
  createBlankEditableRow,
  draftEntryToEditableRow,
  formatNeedsCheckLabel,
  formatNoteTypeLabel,
  getKnownUnitsForProduct,
  isUnitKnownForProduct,
  normalizeUnit,
  parseInsufficientStockError,
  recalculateRowOnFieldChange,
  sumEditableRowsAmount,
  validateAndBuildConfirmEntries,
  type EditableDraftRow,
  type InsufficientStockDetails,
  type NeedsCheckField,
  type NoteType,
} from "@/lib/notes/helpers";
import { AlertBanner } from "./AlertBanner";
import { ProductFormModal } from "./ProductFormModal";

export interface NoteConfirmCardProps {
  noteId: number | null;
  clientRef?: string;
  noteType: NoteType;
  noteText: string;
  initialEntries: DraftEntry[];
  mode: "confirm" | "manual";
  mlUnavailableMessage?: string | null;
  products: Product[];
  onConfirmed: (
    result: ConfirmResult,
    meta: { noteId: number; clientRef?: string },
  ) => void;
  onCancel: () => void;
  onRecordMissingPurchase: (details: InsufficientStockDetails) => void;
  onAdjustStock: (product: Product) => void;
}

function WarningIcon() {
  return (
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
  );
}

function CheckBadge({ field }: { field: NeedsCheckField }) {
  return (
    <span className="badge badge--warning badge--compact">
      <WarningIcon />
      <span>{formatNeedsCheckLabel(field)}</span>
    </span>
  );
}

export function NoteConfirmCard({
  noteId,
  clientRef,
  noteType,
  noteText,
  initialEntries,
  mode,
  mlUnavailableMessage,
  products,
  onConfirmed,
  onCancel,
  onRecordMissingPurchase,
  onAdjustStock,
}: NoteConfirmCardProps) {
  const headingId = useId();
  const queryClient = useQueryClient();
  const nextRowCounterRef = useRef<number>(
    Math.max(initialEntries.length, 1) + 1,
  );

  const [rows, setRows] = useState<EditableDraftRow[]>(() => {
    if (initialEntries.length > 0) {
      return initialEntries.map((entry, idx) =>
        draftEntryToEditableRow(entry, `row-${String(idx + 1)}`),
      );
    }
    return [createBlankEditableRow("row-1", noteType)];
  });

  const [resolvedNoteId, setResolvedNoteId] = useState<number | null>(noteId);
  const [formError, setFormError] = useState<string | null>(null);
  const [insufficientStock, setInsufficientStock] =
    useState<InsufficientStockDetails | null>(null);
  const [addingProductForRowId, setAddingProductForRowId] = useState<
    string | null
  >(null);
  const [conversionFactors, setConversionFactors] = useState<
    Record<string, string>
  >({});
  const [conversionErrorByRow, setConversionErrorByRow] = useState<
    Record<string, string>
  >({});
  const [conversionSavedByRow, setConversionSavedByRow] = useState<
    Record<string, string>
  >({});
  const [savingConversionRowId, setSavingConversionRowId] = useState<
    string | null
  >(null);

  const productById = useMemo(() => {
    const map = new Map<number, Product>();
    for (const product of products) {
      if (product.product_id !== undefined) {
        map.set(product.product_id, product);
      }
    }
    return map;
  }, [products]);

  const confirmMutation = useMutation({
    mutationFn: async (payload: {
      targetNoteId: number;
      entries: DraftEntry[];
    }) => apiClient.confirmNote(payload.targetNoteId, { entries: payload.entries }),
    onSuccess: async (result, variables) => {
      setInsufficientStock(null);
      setFormError(null);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["products"] }),
        queryClient.invalidateQueries({ queryKey: ["notes"] }),
        queryClient.invalidateQueries({ queryKey: ["transactions"] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
      ]);
      onConfirmed(result, {
        noteId: variables.targetNoteId,
        clientRef,
      });
    },
    onError: (error) => {
      const stockErr = parseInsufficientStockError(error);
      if (stockErr) {
        setInsufficientStock(stockErr);
        setFormError(null);
        return;
      }
      setInsufficientStock(null);
      setFormError(formatApiError(error));
    },
  });

  const totalAmount = useMemo(() => sumEditableRowsAmount(rows), [rows]);

  const anyNeedsCheck = useMemo(
    () =>
      rows.some(
        (row) =>
          row.needs_check.length > 0 ||
          (noteType !== "expense" && row.product_id === null),
      ),
    [noteType, rows],
  );

  function updateRow(
    rowId: string,
    updater: (row: EditableDraftRow) => EditableDraftRow,
  ) {
    setFormError(null);
    setInsufficientStock(null);
    setRows((prev) =>
      prev.map((row) => (row.rowId === rowId ? updater(row) : row)),
    );
  }

  function handleAddRow() {
    const nextId = `row-${String(nextRowCounterRef.current)}`;
    nextRowCounterRef.current += 1;
    setRows((prev) => [...prev, createBlankEditableRow(nextId, noteType)]);
  }

  function handleRemoveRow(rowId: string) {
    setRows((prev) => {
      if (prev.length <= 1) {
        return prev;
      }
      return prev.filter((row) => row.rowId !== rowId);
    });
  }

  function handleSelectProduct(rowId: string, productIdStr: string) {
    const selectedId =
      productIdStr.trim().length > 0 ? Number(productIdStr) : null;
    const selectedProduct =
      selectedId !== null && Number.isInteger(selectedId)
        ? productById.get(selectedId)
        : undefined;

    updateRow(rowId, (row) => {
      const nextUnit =
        row.unit.trim().length > 0
          ? row.unit
          : (selectedProduct?.unit ?? "");
      const unitKnown = isUnitKnownForProduct(nextUnit, selectedProduct);

      let nextUnitPrice = row.unit_price;
      let nextAmount = row.amount;
      if (
        selectedProduct &&
        row.unit_price.trim().length === 0 &&
        row.amount.trim().length === 0 &&
        normalizeUnit(nextUnit) === normalizeUnit(selectedProduct.unit)
      ) {
        const defaultPrice =
          noteType === "sale"
            ? selectedProduct.selling_price
            : selectedProduct.cost_price;
        if (defaultPrice !== undefined && Number.isFinite(defaultPrice)) {
          nextUnitPrice = String(defaultPrice);
          const qty = Number(row.quantity.trim());
          const calc = computeAmount(
            Number.isFinite(qty) ? qty : null,
            defaultPrice,
          );
          if (calc !== null) {
            nextAmount = String(calc);
          }
        }
      }

      const filteredFlags: NeedsCheckField[] = row.needs_check.filter(
        (flag) => flag !== "product" && flag !== "unit_conversion",
      );
      if (selectedProduct && nextUnit.trim().length > 0 && !unitKnown) {
        filteredFlags.push("unit_conversion");
      }

      return {
        ...row,
        product_id: selectedId,
        unit: nextUnit,
        unit_price: nextUnitPrice,
        amount: nextAmount,
        needs_check: filteredFlags,
      };
    });
  }

  function handleUnitChange(rowId: string, value: string) {
    updateRow(rowId, (row) => {
      const selectedProduct =
        row.product_id !== null ? productById.get(row.product_id) : undefined;
      const unitKnown = isUnitKnownForProduct(value, selectedProduct);
      const filteredFlags: NeedsCheckField[] = row.needs_check.filter(
        (flag) => flag !== "unit" && flag !== "unit_conversion",
      );
      if (selectedProduct && value.trim().length > 0 && !unitKnown) {
        filteredFlags.push("unit_conversion");
      }
      return {
        ...row,
        unit: value,
        needs_check: filteredFlags,
      };
    });
    setConversionErrorByRow((prev) => {
      if (!(rowId in prev)) return prev;
      const copy = { ...prev };
      delete copy[rowId];
      return copy;
    });
    setConversionSavedByRow((prev) => {
      if (!(rowId in prev)) return prev;
      const copy = { ...prev };
      delete copy[rowId];
      return copy;
    });
  }

  async function handleSaveUnitConversion(
    row: EditableDraftRow,
    product: Product,
  ) {
    const productId = product.product_id;
    const normalizedUnit = normalizeUnit(row.unit);
    if (productId === undefined || normalizedUnit.length === 0) {
      return;
    }

    const factorText = (conversionFactors[row.rowId] ?? "").trim();
    const factor = Number(factorText);
    if (!Number.isFinite(factor) || factor <= 0) {
      setConversionErrorByRow((prev) => ({
        ...prev,
        [row.rowId]: `Enter how many ${product.unit ?? "base units"} make 1 ${normalizedUnit} (greater than 0).`,
      }));
      return;
    }

    setSavingConversionRowId(row.rowId);
    setConversionErrorByRow((prev) => {
      const copy = { ...prev };
      delete copy[row.rowId];
      return copy;
    });

    try {
      const mergedConversions: Record<string, number> = {
        ...(product.unit_conversions ?? {}),
        [normalizedUnit]: factor,
      };
      const updated = await apiClient.updateProduct(productId, {
        unit_conversions: mergedConversions,
      });

      queryClient.setQueryData<Product[]>(["products"], (prev) => {
        if (!prev) {
          return prev;
        }
        return prev.map((item) =>
          item.product_id === updated.product_id ? updated : item,
        );
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["products"] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
      ]);

      updateRow(row.rowId, (current) => ({
        ...current,
        needs_check: current.needs_check.filter(
          (flag) => flag !== "unit_conversion",
        ),
      }));

      setConversionSavedByRow((prev) => ({
        ...prev,
        [row.rowId]: `Saved: 1 ${normalizedUnit} = ${formatQuantity(factor, product.unit ?? "unit")}.`,
      }));
    } catch (error) {
      setConversionErrorByRow((prev) => ({
        ...prev,
        [row.rowId]: formatApiError(error),
      }));
    } finally {
      setSavingConversionRowId(null);
    }
  }

  async function resolveTargetNoteId(): Promise<number | null> {
    if (resolvedNoteId !== null) {
      return resolvedNoteId;
    }

    if (clientRef) {
      try {
        const pendingNotes = await apiClient.listNotes({
          status: "pending",
          limit: 50,
        });
        const match = pendingNotes.find((n) => n.client_ref === clientRef);
        if (match && match.note_id > 0) {
          setResolvedNoteId(match.note_id);
          return match.note_id;
        }
      } catch {
        // Fall through to helpful error below.
      }
    }

    return null;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setInsufficientStock(null);

    const validation = validateAndBuildConfirmEntries(rows, noteType, products);
    if (!validation.ok) {
      setFormError(validation.error);
      return;
    }

    const targetNoteId = await resolveTargetNoteId();
    if (targetNoteId === null) {
      setFormError(
        "We could not find the saved note ID on the server yet. Check your connection or submit the note again.",
      );
      return;
    }

    confirmMutation.mutate({
      targetNoteId,
      entries: validation.entries,
    });
  }

  const addingRow = addingProductForRowId
    ? rows.find((r) => r.rowId === addingProductForRowId) ?? null
    : null;

  const insufficientStockProduct =
    insufficientStock?.product_id !== null &&
    insufficientStock?.product_id !== undefined
      ? productById.get(insufficientStock.product_id) ?? null
      : null;

  return (
    <section
      className="card form-stack confirm-panel"
      aria-labelledby={headingId}
    >
      <div className="card-header" style={{ marginBottom: 0 }}>
        <div className="confirm-header-title">
          <h2 id={headingId}>
            {mode === "manual" ? "Manual Entry" : "Check & Confirm Draft"}
          </h2>
          <span className="badge badge--info">
            <span aria-hidden="true">●</span>
            <span>{formatNoteTypeLabel(noteType)}</span>
          </span>
        </div>

        {anyNeedsCheck ? (
          <span className="badge badge--warning">
            <WarningIcon />
            <span>Items need checking</span>
          </span>
        ) : (
          <span className="badge badge--success">
            <span aria-hidden="true">✓</span>
            <span>Ready to confirm</span>
          </span>
        )}
      </div>

      {mode === "manual" ? (
        <AlertBanner
          variant="warning"
          title="Automatic note reading is unavailable right now"
        >
          {mlUnavailableMessage ||
            "Your note is safe below. Pick the details manually and tap confirm to update stock."}
        </AlertBanner>
      ) : null}

      <div className="note-quote" aria-label="Original note text">
        <span className="note-quote-label">Your note</span>
        <p className="note-quote-text">&ldquo;{noteText}&rdquo;</p>
      </div>

      {formError ? (
        <AlertBanner variant="danger">{formError}</AlertBanner>
      ) : null}

      {insufficientStock ? (
        <div
          className="card card--warning form-stack"
          role="alert"
          aria-labelledby="insufficient-stock-heading"
        >
          <div className="card-header" style={{ marginBottom: 0 }}>
            <h3 id="insufficient-stock-heading" className="insufficient-title">
              <WarningIcon />
              <span>Not enough stock to confirm this sale</span>
            </h3>
            <span className="badge badge--danger tabular-nums">
              <span aria-hidden="true">!</span>
              <span>
                Need {formatQuantity(insufficientStock.requested, insufficientStock.unit)} · Have{" "}
                {formatQuantity(insufficientStock.available, insufficientStock.unit)}
              </span>
            </span>
          </div>

          <p>
            {insufficientStock.message ||
              `You tried to sell ${formatQuantity(insufficientStock.requested, insufficientStock.unit)} of ${insufficientStock.product_name}, but only ${formatQuantity(insufficientStock.available, insufficientStock.unit)} are recorded in stock.`}
          </p>

          <p className="field-hint">
            Stock cannot go below zero. Record the stock you bought first, or
            update your physical shelf count, then confirm this sale.
          </p>

          <div className="btn-row">
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => onRecordMissingPurchase(insufficientStock)}
            >
              Record the missing purchase
            </button>
            {insufficientStockProduct ? (
              <button
                type="button"
                className="btn btn--secondary"
                onClick={() => onAdjustStock(insufficientStockProduct)}
              >
                Adjust stock count
              </button>
            ) : null}
          </div>
        </div>
      ) : null}

      <form className="form-stack" onSubmit={handleSubmit} noValidate>
        <div className="draft-rows-list">
          {rows.map((row, index) => {
            const selectedProduct =
              row.product_id !== null
                ? productById.get(row.product_id)
                : undefined;
            const knownUnits = getKnownUnitsForProduct(selectedProduct);
            const normalizedUnit = normalizeUnit(row.unit);
            const unitMissingConversion =
              noteType !== "expense" &&
              selectedProduct !== undefined &&
              normalizedUnit.length > 0 &&
              (row.needs_check.includes("unit_conversion") ||
                !isUnitKnownForProduct(row.unit, selectedProduct));

            const productNeedsCheck =
              noteType !== "expense" &&
              (row.product_id === null || row.needs_check.includes("product"));
            const quantityNeedsCheck = row.needs_check.includes("quantity");
            const unitNeedsCheck = row.needs_check.includes("unit");
            const unitPriceNeedsCheck = row.needs_check.includes("unit_price");
            const amountNeedsCheck = row.needs_check.includes("amount");
            const rowHasFlag =
              productNeedsCheck ||
              quantityNeedsCheck ||
              unitNeedsCheck ||
              unitPriceNeedsCheck ||
              amountNeedsCheck ||
              unitMissingConversion;

            const parsedAmount = Number(row.amount.trim());
            const unitListId = `known-units-${row.rowId}`;

            return (
              <div
                key={row.rowId}
                className={
                  rowHasFlag
                    ? "draft-row-card draft-row-card--check"
                    : "draft-row-card"
                }
              >
                <div className="draft-row-header">
                  <div className="draft-row-title-group">
                    <h3>
                      {noteType === "expense"
                        ? `Expense ${rows.length > 1 ? String(index + 1) : ""}`.trim()
                        : `Item ${String(index + 1)}`}
                    </h3>
                    {rowHasFlag ? (
                      <span className="badge badge--warning badge--compact">
                        <WarningIcon />
                        <span>Needs check</span>
                      </span>
                    ) : null}
                  </div>
                  {rows.length > 1 ? (
                    <button
                      type="button"
                      className="btn btn--secondary btn--compact"
                      onClick={() => handleRemoveRow(row.rowId)}
                      disabled={confirmMutation.isPending}
                      aria-label={`Remove item ${String(index + 1)}`}
                    >
                      Remove
                    </button>
                  ) : null}
                </div>

                {noteType === "expense" ? (
                  <div className="field-grid">
                    <div className="field">
                      <label
                        htmlFor={`expense-desc-${row.rowId}`}
                        className="field-label"
                      >
                        Description (optional)
                      </label>
                      <input
                        id={`expense-desc-${row.rowId}`}
                        type="text"
                        className="input"
                        placeholder="e.g. Generator fuel, shop rent, delivery"
                        value={row.item_text}
                        onChange={(e) =>
                          updateRow(row.rowId, (current) => ({
                            ...current,
                            item_text: e.target.value,
                          }))
                        }
                        disabled={confirmMutation.isPending}
                      />
                    </div>

                    <div className="field">
                      <div className="field-label-row">
                        <label
                          htmlFor={`expense-amount-${row.rowId}`}
                          className="field-label"
                        >
                          Amount (₦)
                        </label>
                        {amountNeedsCheck ? <CheckBadge field="amount" /> : null}
                      </div>
                      <input
                        id={`expense-amount-${row.rowId}`}
                        type="number"
                        inputMode="decimal"
                        min="0"
                        step="any"
                        className={
                          amountNeedsCheck
                            ? "input input--check tabular-nums"
                            : "input tabular-nums"
                        }
                        placeholder="5000"
                        value={row.amount}
                        onChange={(e) =>
                          updateRow(row.rowId, (current) =>
                            recalculateRowOnFieldChange(
                              current,
                              "amount",
                              e.target.value,
                              noteType,
                            ),
                          )
                        }
                        disabled={confirmMutation.isPending}
                        required
                      />
                      {row.amount.trim().length > 0 &&
                      Number.isFinite(parsedAmount) &&
                      parsedAmount >= 0 ? (
                        <span className="field-hint tabular-nums">
                          {formatNaira(parsedAmount)}
                        </span>
                      ) : null}
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="field">
                      <div className="field-label-row">
                        <label
                          htmlFor={`draft-product-${row.rowId}`}
                          className="field-label"
                        >
                          Product
                        </label>
                        {productNeedsCheck ? (
                          <CheckBadge field="product" />
                        ) : null}
                      </div>

                      {row.product_id === null && row.item_text.trim().length > 0 ? (
                        <p className="field-warning-note">
                          <WarningIcon />
                          <span>
                            Unmatched item:{" "}
                            <strong>&ldquo;{row.item_text.trim()}&rdquo;</strong>{" "}
                            — choose a product below or add it to your catalogue.
                          </span>
                        </p>
                      ) : null}

                      <div className="product-picker-row">
                        <select
                          id={`draft-product-${row.rowId}`}
                          className={
                            productNeedsCheck
                              ? "select input--check"
                              : "select"
                          }
                          value={
                            row.product_id !== null
                              ? String(row.product_id)
                              : ""
                          }
                          onChange={(e) =>
                            handleSelectProduct(row.rowId, e.target.value)
                          }
                          disabled={confirmMutation.isPending}
                        >
                          <option value="">Select a product...</option>
                          {products.map((product) => (
                            <option
                              key={String(product.product_id)}
                              value={String(product.product_id)}
                            >
                              {product.name ?? "Unnamed"} (
                              {formatQuantity(
                                product.stock_on_hand ?? 0,
                                product.unit,
                              )}{" "}
                              in stock)
                            </option>
                          ))}
                        </select>

                        <button
                          type="button"
                          className="btn btn--secondary"
                          onClick={() => setAddingProductForRowId(row.rowId)}
                          disabled={confirmMutation.isPending}
                        >
                          + Add new product
                        </button>
                      </div>
                    </div>

                    <div className="field-grid">
                      <div className="field">
                        <div className="field-label-row">
                          <label
                            htmlFor={`draft-qty-${row.rowId}`}
                            className="field-label"
                          >
                            Quantity
                          </label>
                          {quantityNeedsCheck ? (
                            <CheckBadge field="quantity" />
                          ) : null}
                        </div>
                        <input
                          id={`draft-qty-${row.rowId}`}
                          type="number"
                          inputMode="decimal"
                          min="0"
                          step="any"
                          className={
                            quantityNeedsCheck
                              ? "input input--check tabular-nums"
                              : "input tabular-nums"
                          }
                          placeholder="e.g. 4"
                          value={row.quantity}
                          onChange={(e) =>
                            updateRow(row.rowId, (current) =>
                              recalculateRowOnFieldChange(
                                current,
                                "quantity",
                                e.target.value,
                                noteType,
                              ),
                            )
                          }
                          disabled={confirmMutation.isPending}
                          required
                        />
                      </div>

                      <div className="field">
                        <div className="field-label-row">
                          <label
                            htmlFor={`draft-unit-${row.rowId}`}
                            className="field-label"
                          >
                            Unit
                          </label>
                          {unitNeedsCheck ? <CheckBadge field="unit" /> : null}
                        </div>
                        <input
                          id={`draft-unit-${row.rowId}`}
                          type="text"
                          list={knownUnits.length > 0 ? unitListId : undefined}
                          className={
                            unitNeedsCheck || unitMissingConversion
                              ? "input input--check"
                              : "input"
                          }
                          placeholder={
                            selectedProduct?.unit
                              ? `e.g. ${selectedProduct.unit}`
                              : "e.g. pack, carton"
                          }
                          value={row.unit}
                          onChange={(e) =>
                            handleUnitChange(row.rowId, e.target.value)
                          }
                          disabled={confirmMutation.isPending}
                          required
                        />
                        {knownUnits.length > 0 ? (
                          <>
                            <datalist id={unitListId}>
                              {knownUnits.map((unitName) => (
                                <option key={unitName} value={unitName} />
                              ))}
                            </datalist>
                            <div
                              className="chip-list"
                              aria-label="Known product units"
                            >
                              {knownUnits.map((unitName) => (
                                <button
                                  key={unitName}
                                  type="button"
                                  className={
                                    normalizeUnit(row.unit) === unitName
                                      ? "chip-btn chip-btn--active"
                                      : "chip-btn"
                                  }
                                  onClick={() =>
                                    handleUnitChange(row.rowId, unitName)
                                  }
                                  disabled={confirmMutation.isPending}
                                >
                                  {unitName}
                                </button>
                              ))}
                            </div>
                          </>
                        ) : null}
                      </div>
                    </div>

                    {unitMissingConversion && selectedProduct ? (
                      <div className="conversion-prompt" role="region" aria-label="Define unit conversion">
                        <div className="field-label-row">
                          <span className="badge badge--warning badge--compact">
                            <WarningIcon />
                            <span>Unknown unit conversion</span>
                          </span>
                        </div>
                        <p className="conversion-prompt-text">
                          How many{" "}
                          <strong>{selectedProduct.unit ?? "base units"}</strong>{" "}
                          are in <strong>1 {normalizedUnit}</strong> of{" "}
                          <strong>{selectedProduct.name}</strong>?
                        </p>
                        <div className="conversion-inline-form">
                          <span className="conversion-eq-label">
                            1 {normalizedUnit} =
                          </span>
                          <input
                            type="number"
                            inputMode="decimal"
                            min="0.001"
                            step="any"
                            className="input tabular-nums"
                            aria-label={`Number of ${selectedProduct.unit ?? "base units"} in 1 ${normalizedUnit}`}
                            placeholder="e.g. 12"
                            value={conversionFactors[row.rowId] ?? ""}
                            onChange={(e) =>
                              setConversionFactors((prev) => ({
                                ...prev,
                                [row.rowId]: e.target.value,
                              }))
                            }
                            disabled={savingConversionRowId === row.rowId}
                          />
                          <span className="conversion-eq-label">
                            {selectedProduct.unit ?? "base units"}
                          </span>
                          <button
                            type="button"
                            className="btn btn--primary"
                            onClick={() =>
                              void handleSaveUnitConversion(row, selectedProduct)
                            }
                            disabled={savingConversionRowId === row.rowId}
                          >
                            {savingConversionRowId === row.rowId
                              ? "Saving..."
                              : "Save conversion"}
                          </button>
                        </div>
                        {conversionErrorByRow[row.rowId] ? (
                          <p className="field-error" role="alert">
                            {conversionErrorByRow[row.rowId]}
                          </p>
                        ) : null}
                      </div>
                    ) : null}

                    {conversionSavedByRow[row.rowId] ? (
                      <AlertBanner variant="success">
                        {conversionSavedByRow[row.rowId]}
                      </AlertBanner>
                    ) : null}

                    <div className="field-grid">
                      <div className="field">
                        <div className="field-label-row">
                          <label
                            htmlFor={`draft-price-${row.rowId}`}
                            className="field-label"
                          >
                            Unit price (₦)
                          </label>
                          {unitPriceNeedsCheck ? (
                            <CheckBadge field="unit_price" />
                          ) : null}
                        </div>
                        <input
                          id={`draft-price-${row.rowId}`}
                          type="number"
                          inputMode="decimal"
                          min="0"
                          step="any"
                          className={
                            unitPriceNeedsCheck
                              ? "input input--check tabular-nums"
                              : "input tabular-nums"
                          }
                          placeholder="e.g. 2500"
                          value={row.unit_price}
                          onChange={(e) =>
                            updateRow(row.rowId, (current) =>
                              recalculateRowOnFieldChange(
                                current,
                                "unit_price",
                                e.target.value,
                                noteType,
                              ),
                            )
                          }
                          disabled={confirmMutation.isPending}
                        />
                      </div>

                      <div className="field">
                        <div className="field-label-row">
                          <label
                            htmlFor={`draft-amount-${row.rowId}`}
                            className="field-label"
                          >
                            Total amount (₦)
                          </label>
                          {amountNeedsCheck ? (
                            <CheckBadge field="amount" />
                          ) : null}
                        </div>
                        <input
                          id={`draft-amount-${row.rowId}`}
                          type="number"
                          inputMode="decimal"
                          min="0"
                          step="any"
                          className={
                            amountNeedsCheck
                              ? "input input--check tabular-nums"
                              : "input tabular-nums"
                          }
                          placeholder="e.g. 10000"
                          value={row.amount}
                          onChange={(e) =>
                            updateRow(row.rowId, (current) =>
                              recalculateRowOnFieldChange(
                                current,
                                "amount",
                                e.target.value,
                                noteType,
                              ),
                            )
                          }
                          disabled={confirmMutation.isPending}
                        />
                        {row.amount.trim().length > 0 &&
                        Number.isFinite(parsedAmount) &&
                        parsedAmount >= 0 ? (
                          <span className="field-hint tabular-nums">
                            {formatNaira(parsedAmount)}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </>
                )}
              </div>
            );
          })}
        </div>

        <div className="confirm-footer-bar">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={handleAddRow}
            disabled={confirmMutation.isPending}
          >
            {noteType === "expense"
              ? "+ Add another expense"
              : "+ Add another item"}
          </button>

          <div className="confirm-total">
            <span className="text-muted">Total</span>
            <strong className="tabular-nums confirm-total-value">
              {formatNaira(totalAmount)}
            </strong>
          </div>
        </div>

        <div className="btn-row">
          <button
            type="submit"
            className="btn btn--primary"
            disabled={confirmMutation.isPending}
          >
            {confirmMutation.isPending
              ? "Saving..."
              : noteType === "expense"
                ? "Confirm & save expense"
                : "Confirm & update stock"}
          </button>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={onCancel}
            disabled={confirmMutation.isPending}
          >
            Cancel
          </button>
        </div>
      </form>

      {addingRow !== null ? (
        <ProductFormModal
          key={`inline-create-${addingRow.rowId}`}
          product={null}
          initialName={addingRow.item_text.trim()}
          initialUnit={addingRow.unit.trim() || undefined}
          onClose={() => setAddingProductForRowId(null)}
          onSaved={(created) => {
            const targetRowId = addingRow.rowId;
            setAddingProductForRowId(null);
            if (created.product_id !== undefined) {
              updateRow(targetRowId, (current) => {
                const nextUnit =
                  current.unit.trim().length > 0
                    ? current.unit
                    : (created.unit ?? "");
                const unitKnown = isUnitKnownForProduct(nextUnit, created);
                const nextFlags: NeedsCheckField[] = current.needs_check.filter(
                  (flag) => flag !== "product" && flag !== "unit_conversion",
                );
                if (nextUnit.trim().length > 0 && !unitKnown) {
                  nextFlags.push("unit_conversion");
                }
                return {
                  ...current,
                  product_id: created.product_id ?? null,
                  unit: nextUnit,
                  needs_check: nextFlags,
                };
              });
            }
          }}
        />
      ) : null}
    </section>
  );
}
