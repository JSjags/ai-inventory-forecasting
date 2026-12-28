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

/**
 * Formats a stock or order quantity cleanly without unnecessary trailing zeros.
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

  return `${formattedNumber} ${unit.trim()}`;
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
