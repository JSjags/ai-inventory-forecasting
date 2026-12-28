import {
  ApiClientError,
  type DraftEntry,
  type Product,
} from "../api/client";

export const NOTE_MAX_LENGTH = 1000;

export type NoteType = "sale" | "purchase" | "expense";
export type NeedsCheckField = NonNullable<DraftEntry["needs_check"]>[number];

export interface EditableDraftRow {
  rowId: string;
  product_id: number | null;
  item_text: string;
  quantity: string;
  unit: string;
  unit_price: string;
  amount: string;
  amountManuallyEdited: boolean;
  needs_check: NeedsCheckField[];
}

export interface InsufficientStockDetails {
  product_id: number | null;
  product_name: string;
  requested: number;
  available: number;
  unit: string;
  message: string;
}

export interface MlUnavailableDetails {
  note_id: number | null;
  code: string;
  message: string;
}

export type ConfirmValidationResult =
  | { ok: true; entries: DraftEntry[] }
  | { ok: false; error: string; rowIndex?: number };

function roundMoney(value: number): number {
  return Math.round(value * 100) / 100;
}

function parseOptionalNumber(raw: string): number | null {
  const trimmed = raw.trim();
  if (trimmed.length === 0) {
    return null;
  }
  const num = Number(trimmed);
  return Number.isFinite(num) ? num : Number.NaN;
}

/**
 * Computes total amount = quantity * unit_price rounded to 2 decimal places (kobo).
 * Returns null if either input is missing, invalid, or out of range.
 */
export function computeAmount(
  quantity: number | null,
  unitPrice: number | null,
): number | null {
  if (
    quantity === null ||
    unitPrice === null ||
    !Number.isFinite(quantity) ||
    !Number.isFinite(unitPrice) ||
    quantity <= 0 ||
    unitPrice < 0
  ) {
    return null;
  }
  return roundMoney(quantity * unitPrice);
}

/**
 * Normalizes a unit name for case-insensitive comparison.
 */
export function normalizeUnit(unit: string | null | undefined): string {
  return (unit ?? "").trim().toLowerCase();
}

/**
 * Checks whether a unit is either the product's base unit or defined in `unit_conversions`.
 */
export function isUnitKnownForProduct(
  unit: string,
  product: Product | undefined,
): boolean {
  const normalizedUnit = normalizeUnit(unit);
  if (!product || normalizedUnit.length === 0) {
    return true;
  }
  const baseUnit = normalizeUnit(product.unit);
  if (normalizedUnit === baseUnit) {
    return true;
  }
  const conversions = product.unit_conversions ?? {};
  for (const [key, factor] of Object.entries(conversions)) {
    if (normalizeUnit(key) === normalizedUnit && Number.isFinite(factor) && factor > 0) {
      return true;
    }
  }
  return false;
}

/**
 * Returns the list of known unit names for a product (base unit first, then conversions).
 */
export function getKnownUnitsForProduct(product: Product | undefined): string[] {
  if (!product) {
    return [];
  }
  const seen = new Set<string>();
  const units: string[] = [];

  const base = normalizeUnit(product.unit);
  if (base) {
    seen.add(base);
    units.push(base);
  }
  if (product.purchase_unit) {
    const purchase = normalizeUnit(product.purchase_unit);
    if (purchase && !seen.has(purchase) && isUnitKnownForProduct(purchase, product)) {
      seen.add(purchase);
      units.push(purchase);
    }
  }
  for (const [key, factor] of Object.entries(product.unit_conversions ?? {})) {
    const norm = normalizeUnit(key);
    if (norm && !seen.has(norm) && Number.isFinite(factor) && factor > 0) {
      seen.add(norm);
      units.push(norm);
    }
  }
  return units;
}

/**
 * Converts a server `DraftEntry` into an editable row with controlled string values.
 */
export function draftEntryToEditableRow(
  entry: DraftEntry,
  rowId: string,
): EditableDraftRow {
  const qty =
    entry.quantity !== undefined && Number.isFinite(entry.quantity)
      ? entry.quantity
      : null;
  const unitPrice =
    entry.unit_price !== null &&
    entry.unit_price !== undefined &&
    Number.isFinite(entry.unit_price)
      ? entry.unit_price
      : null;

  const derivedAmount =
    entry.amount !== null &&
    entry.amount !== undefined &&
    Number.isFinite(entry.amount)
      ? entry.amount
      : computeAmount(qty, unitPrice);

  return {
    rowId,
    product_id:
      entry.product_id !== undefined && entry.product_id !== null
        ? entry.product_id
        : null,
    item_text: entry.item_text ?? "",
    quantity: qty !== null ? String(qty) : "",
    unit: entry.unit ?? "",
    unit_price: unitPrice !== null ? String(unitPrice) : "",
    amount: derivedAmount !== null ? String(derivedAmount) : "",
    amountManuallyEdited: false,
    needs_check: [...(entry.needs_check ?? [])],
  };
}

/**
 * Creates an empty editable row for adding another item or manual entry fallback.
 */
export function createBlankEditableRow(
  rowId: string,
  noteType: NoteType,
): EditableDraftRow {
  return {
    rowId,
    product_id: null,
    item_text: "",
    quantity: noteType === "expense" ? "" : "1",
    unit: "",
    unit_price: "",
    amount: "",
    amountManuallyEdited: false,
    needs_check: [],
  };
}

function removeCheckFlags(
  flags: NeedsCheckField[],
  toRemove: NeedsCheckField[],
): NeedsCheckField[] {
  if (flags.length === 0) {
    return flags;
  }
  const removeSet = new Set(toRemove);
  return flags.filter((flag) => !removeSet.has(flag));
}

/**
 * Updates quantity, unit_price, or amount on a row, automatically keeping
 * `amount = quantity * unit_price` in sync for sale/purchase entries.
 */
export function recalculateRowOnFieldChange(
  row: EditableDraftRow,
  field: "quantity" | "unit_price" | "amount",
  value: string,
  noteType: NoteType,
): EditableDraftRow {
  if (field === "amount") {
    return {
      ...row,
      amount: value,
      amountManuallyEdited: true,
      needs_check: removeCheckFlags(row.needs_check, ["amount"]),
    };
  }

  const next: EditableDraftRow = {
    ...row,
    [field]: value,
    needs_check: removeCheckFlags(row.needs_check, [field]),
  };

  if (noteType !== "expense") {
    const qty = parseOptionalNumber(next.quantity);
    const price = parseOptionalNumber(next.unit_price);
    const calculated = computeAmount(qty, price);
    if (calculated !== null) {
      next.amount = String(calculated);
      next.amountManuallyEdited = false;
      next.needs_check = removeCheckFlags(next.needs_check, ["amount"]);
    }
  }

  return next;
}

/**
 * Computes the total Naira amount across all editable rows (safe against NaN).
 */
export function sumEditableRowsAmount(rows: EditableDraftRow[]): number {
  let total = 0;
  for (const row of rows) {
    const parsed = parseOptionalNumber(row.amount);
    if (parsed !== null && Number.isFinite(parsed) && parsed > 0) {
      total += parsed;
    }
  }
  return roundMoney(total);
}

/**
 * Validates all editable rows and builds the `DraftEntry[]` payload for
 * `POST /api/v1/notes/{id}/confirm`.
 *
 * Rules aligned with `services/api/internal/stock/ledger.go` & `openapi.api.yaml`:
 * - Expense entries require `amount > 0` and must NOT include `product_id`.
 * - Sale/purchase entries require `product_id`, `quantity > 0`, `unit`, non-negative
 *   `unit_price`/`amount`, and a known unit conversion for the chosen product.
 */
export function validateAndBuildConfirmEntries(
  rows: EditableDraftRow[],
  noteType: NoteType,
  products: Product[],
): ConfirmValidationResult {
  if (rows.length === 0) {
    return {
      ok: false,
      error: "Add at least one entry before confirming.",
    };
  }

  const productById = new Map<number, Product>();
  for (const product of products) {
    if (product.product_id !== undefined) {
      productById.set(product.product_id, product);
    }
  }

  const entries: DraftEntry[] = [];

  for (let i = 0; i < rows.length; i += 1) {
    const row = rows[i]!;
    const label = rows.length > 1 ? `Item ${String(i + 1)}: ` : "";

    if (noteType === "expense") {
      const amount = parseOptionalNumber(row.amount);
      if (amount === null || !Number.isFinite(amount) || amount <= 0) {
        return {
          ok: false,
          error: `${label}Enter an expense amount greater than ₦0.`,
          rowIndex: i,
        };
      }

      const description = row.item_text.trim();
      entries.push({
        product_id: null,
        ...(description.length > 0 ? { item_text: description } : {}),
        amount: roundMoney(amount),
      });
      continue;
    }

    if (row.product_id === null || !Number.isInteger(row.product_id) || row.product_id <= 0) {
      return {
        ok: false,
        error: `${label}Choose a product (or add a new product) before confirming.`,
        rowIndex: i,
      };
    }

    const quantity = parseOptionalNumber(row.quantity);
    if (quantity === null || !Number.isFinite(quantity) || quantity <= 0) {
      return {
        ok: false,
        error: `${label}Enter a quantity greater than 0.`,
        rowIndex: i,
      };
    }

    const unit = normalizeUnit(row.unit);
    if (unit.length === 0) {
      return {
        ok: false,
        error: `${label}Enter a unit (e.g. pack, piece, carton).`,
        rowIndex: i,
      };
    }

    const matchedProduct = productById.get(row.product_id);
    if (matchedProduct && !isUnitKnownForProduct(unit, matchedProduct)) {
      return {
        ok: false,
        error: `${label}Define how many ${matchedProduct.unit ?? "base units"} are in 1 ${unit} before confirming.`,
        rowIndex: i,
      };
    }

    const parsedUnitPrice = parseOptionalNumber(row.unit_price);
    if (
      parsedUnitPrice !== null &&
      (!Number.isFinite(parsedUnitPrice) || parsedUnitPrice < 0)
    ) {
      return {
        ok: false,
        error: `${label}Unit price cannot be negative.`,
        rowIndex: i,
      };
    }

    const parsedAmount = parseOptionalNumber(row.amount);
    if (
      parsedAmount !== null &&
      (!Number.isFinite(parsedAmount) || parsedAmount < 0)
    ) {
      return {
        ok: false,
        error: `${label}Total amount cannot be negative.`,
        rowIndex: i,
      };
    }

    const finalAmount =
      parsedAmount !== null
        ? roundMoney(parsedAmount)
        : (computeAmount(quantity, parsedUnitPrice) ?? 0);

    entries.push({
      product_id: row.product_id,
      ...(row.item_text.trim().length > 0
        ? { item_text: row.item_text.trim() }
        : {}),
      quantity,
      unit,
      unit_price: parsedUnitPrice !== null ? roundMoney(parsedUnitPrice) : null,
      amount: finalAmount,
    });
  }

  return { ok: true, entries };
}

function readNumberDetail(
  details: Record<string, unknown> | null,
  key: string,
): number | null {
  if (!details) {
    return null;
  }
  const value = details[key];
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string" && value.trim().length > 0) {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) {
      return parsed;
    }
  }
  return null;
}

function readStringDetail(
  details: Record<string, unknown> | null,
  key: string,
): string | null {
  if (!details) {
    return null;
  }
  const value = details[key];
  if (typeof value === "string" && value.trim().length > 0) {
    return value.trim();
  }
  return null;
}

/**
 * Parses a `422 insufficient_stock` ApiClientError into structured fields for
 * the TC7 recovery prompt ("Record the missing purchase" / "Adjust stock count").
 */
export function parseInsufficientStockError(
  error: unknown,
): InsufficientStockDetails | null {
  if (
    !(error instanceof ApiClientError) ||
    error.status !== 422 ||
    error.code !== "insufficient_stock"
  ) {
    return null;
  }

  const productIdRaw = readNumberDetail(error.details, "product_id");
  const product_id =
    productIdRaw !== null && Number.isInteger(productIdRaw) && productIdRaw > 0
      ? productIdRaw
      : null;

  const product_name =
    readStringDetail(error.details, "product_name") ?? "this product";
  const unit = readStringDetail(error.details, "unit") ?? "units";
  const requested = readNumberDetail(error.details, "requested") ?? 0;
  const available = readNumberDetail(error.details, "available") ?? 0;

  return {
    product_id,
    product_name,
    requested,
    available,
    unit,
    message: error.message,
  };
}

/**
 * Parses a `503` (e.g. `ml_unavailable`, TC9) ApiClientError so the UI can open
 * the manual entry form immediately and bind to `note_id` if provided.
 */
export function parseMlUnavailableError(
  error: unknown,
): MlUnavailableDetails | null {
  if (!(error instanceof ApiClientError) || error.status !== 503) {
    return null;
  }

  const noteIdRaw = readNumberDetail(error.details, "note_id");
  const note_id =
    noteIdRaw !== null && Number.isInteger(noteIdRaw) && noteIdRaw > 0
      ? noteIdRaw
      : null;

  return {
    note_id,
    code: error.code || "ml_unavailable",
    message: error.message,
  };
}

/**
 * Builds a helpful pre-filled Purchase note when the trader clicks
 * "Record the missing purchase" after an insufficient-stock 422 (TC7).
 */
export function buildPurchasePrefillText(details: InsufficientStockDetails): string {
  const shortfall = Math.max(
    1,
    Math.ceil(details.requested - details.available),
  );
  return `Bought ${String(shortfall)} ${details.unit} ${details.product_name}`;
}

/**
 * Plain-language label for a `needs_check` field flag.
 */
export function formatNeedsCheckLabel(field: NeedsCheckField): string {
  switch (field) {
    case "product":
      return "Check product";
    case "quantity":
      return "Check quantity";
    case "unit":
      return "Check unit";
    case "unit_price":
      return "Check unit price";
    case "amount":
      return "Check amount";
    case "unit_conversion":
      return "Define unit conversion";
  }
}

export function formatNoteTypeLabel(noteType: NoteType): string {
  switch (noteType) {
    case "sale":
      return "Sale";
    case "purchase":
      return "Purchase";
    case "expense":
      return "Expense";
  }
}
