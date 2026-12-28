export interface UnitConversionRow {
  unit: string;
  factor: string | number;
}

export type BuildUnitConversionsResult =
  | { ok: true; conversions: Record<string, number> }
  | { ok: false; error: string };

function roundMoney(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

/**
 * Converts a cost entered per purchase unit (e.g. NGN 30,000 per carton) into
 * the per-base-unit `cost_price` expected by the Go API (e.g. NGN 2,500 per pack
 * when 1 carton = 12 packs).
 *
 * Returns `null` when either input is non-finite, cost is negative, or
 * `unitsPerPurchaseUnit` is zero or negative.
 */
export function costPerPurchaseUnitToBaseUnit(
  purchaseUnitCost: number,
  unitsPerPurchaseUnit: number,
): number | null {
  if (
    !Number.isFinite(purchaseUnitCost) ||
    !Number.isFinite(unitsPerPurchaseUnit)
  ) {
    return null;
  }

  if (purchaseUnitCost < 0 || unitsPerPurchaseUnit <= 0) {
    return null;
  }

  if (purchaseUnitCost === 0) {
    return 0;
  }

  return roundMoney(purchaseUnitCost / unitsPerPurchaseUnit);
}

/**
 * Inverse helper used when switching a product form's cost input from base unit
 * to purchase unit.
 */
export function costPerBaseUnitToPurchaseUnit(
  baseUnitCost: number,
  unitsPerPurchaseUnit: number,
): number | null {
  if (
    !Number.isFinite(baseUnitCost) ||
    !Number.isFinite(unitsPerPurchaseUnit)
  ) {
    return null;
  }

  if (baseUnitCost < 0 || unitsPerPurchaseUnit <= 0) {
    return null;
  }

  if (baseUnitCost === 0) {
    return 0;
  }

  return roundMoney(baseUnitCost * unitsPerPurchaseUnit);
}

/**
 * Parses a comma- or newline-separated alias string into clean unique aliases.
 * Deduplicates case-insensitively while preserving the first-seen casing.
 */
export function parseAliases(raw: string): string[] {
  const seen = new Set<string>();
  const aliases: string[] = [];

  for (const part of raw.split(/[,\n]+/)) {
    const trimmed = part.trim();
    if (trimmed.length === 0) {
      continue;
    }
    const key = trimmed.toLowerCase();
    if (seen.has(key)) {
      continue;
    }
    seen.add(key);
    aliases.push(trimmed);
  }

  return aliases;
}

/**
 * Normalizes and validates dynamic unit conversion rows before submitting a
 * product create/update payload to the Go API.
 *
 * Mirrors `services/api/internal/products/service.go`:
 * - Unit names are trimmed and lowercased.
 * - Factors must be finite numbers strictly greater than 0.
 * - When `purchaseUnit` is set and differs from `baseUnit`, it must exist in
 *   the resulting `conversions` map.
 */
export function buildUnitConversions(params: {
  baseUnit: string;
  purchaseUnit?: string | null;
  rows: UnitConversionRow[];
}): BuildUnitConversionsResult {
  const normalizedBase = params.baseUnit.trim().toLowerCase();
  const normalizedPurchase = (params.purchaseUnit ?? "").trim().toLowerCase();
  const conversions: Record<string, number> = {};

  for (const row of params.rows) {
    const rawUnit = row.unit.trim();
    const rawFactor =
      typeof row.factor === "number" ? String(row.factor) : row.factor.trim();

    if (rawUnit.length === 0 && rawFactor.length === 0) {
      continue;
    }

    if (rawUnit.length === 0) {
      return {
        ok: false,
        error: "Enter a unit name for every conversion row.",
      };
    }

    if (rawFactor.length === 0) {
      return {
        ok: false,
        error: `Enter how many ${normalizedBase || "base units"} are in 1 ${rawUnit}.`,
      };
    }

    const unitKey = rawUnit.toLowerCase();
    const parsedFactor = Number(rawFactor);

    if (!Number.isFinite(parsedFactor) || parsedFactor <= 0) {
      return {
        ok: false,
        error: `Conversion for "${unitKey}" must be a number greater than 0.`,
      };
    }

    if (unitKey in conversions) {
      return {
        ok: false,
        error: `Unit "${unitKey}" is listed more than once. Remove the duplicate row.`,
      };
    }

    conversions[unitKey] = parsedFactor;
  }

  if (
    normalizedPurchase.length > 0 &&
    normalizedPurchase !== normalizedBase &&
    !(normalizedPurchase in conversions)
  ) {
    return {
      ok: false,
      error: `Add a conversion for purchase unit "${normalizedPurchase}" (e.g. 1 ${normalizedPurchase} = 12 ${normalizedBase || "base units"}).`,
    };
  }

  return { ok: true, conversions };
}
