export interface FormatNairaOptions {
  minimumFractionDigits?: number;
  maximumFractionDigits?: number;
}

/**
 * Formats Nigerian Naira amounts using the standard `en-NG` locale formatter.
 */
export function formatNaira(
  amount: number,
  options?: FormatNairaOptions,
): string {
  const formatter = new Intl.NumberFormat("en-NG", {
    style: "currency",
    currency: "NGN",
    ...(options?.minimumFractionDigits !== undefined
      ? { minimumFractionDigits: options.minimumFractionDigits }
      : {}),
    ...(options?.maximumFractionDigits !== undefined
      ? { maximumFractionDigits: options.maximumFractionDigits }
      : {}),
  });

  return formatter.format(Number.isFinite(amount) ? amount : 0);
}

const INVARIANT_UNITS = new Set([
  "kg",
  "g",
  "mg",
  "l",
  "ml",
  "cl",
  "oz",
  "lb",
  "pcs",
  "doz",
  "dz",
]);

function pluralizeUnit(quantity: number, rawUnit: string): string {
  const trimmed = rawUnit.trim();
  if (trimmed.length === 0 || Math.abs(quantity) === 1) {
    return trimmed;
  }

  const lower = trimmed.toLowerCase();
  if (INVARIANT_UNITS.has(lower) || lower.endsWith("s")) {
    return trimmed;
  }

  if (/(?:x|ch|sh|z)$/i.test(trimmed)) {
    return `${trimmed}es`;
  }

  return `${trimmed}s`;
}

/**
 * Formats a stock or order quantity cleanly without unnecessary trailing zeros,
 * pluralising countable unit labels when quantity is not 1.
 */
export function formatQuantity(
  quantity: number,
  unit?: string | null,
): string {
  const safeQuantity = Number.isFinite(quantity) ? quantity : 0;
  const formattedNumber = new Intl.NumberFormat("en-NG", {
    maximumFractionDigits: 3,
  }).format(safeQuantity);

  if (!unit || unit.trim().length === 0) {
    return formattedNumber;
  }

  return `${formattedNumber} ${pluralizeUnit(safeQuantity, unit)}`;
}

/**
 * Formats an ISO date string (YYYY-MM-DD or full timestamp) into a short readable date.
 */
export function formatShortDate(isoDate: string): string {
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) {
    return isoDate;
  }

  return new Intl.DateTimeFormat("en-NG", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(parsed);
}
