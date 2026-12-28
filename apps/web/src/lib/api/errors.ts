import { ApiClientError } from "./client";

const DEFAULT_ERROR_MESSAGE = "Something went wrong. Please try again.";
const NETWORK_ERROR_MESSAGE =
  "Cannot reach the server. Check your internet connection and try again.";

function fallbackForStatus(status: number): string {
  switch (status) {
    case 401:
      return "Your session has expired or your details are incorrect. Please sign in again.";
    case 403:
      return "You do not have permission to do that.";
    case 404:
      return "We could not find what you were looking for.";
    case 409:
      return "That record already exists.";
    case 422:
      return "Please check the details you entered and try again.";
    case 503:
      return "The service is temporarily unavailable. Please try again shortly.";
    default:
      return DEFAULT_ERROR_MESSAGE;
  }
}

function isNetworkFailure(error: unknown): boolean {
  if (!(error instanceof Error)) {
    return false;
  }
  const msg = error.message.toLowerCase();
  return (
    error.name === "TypeError" &&
    (msg.includes("fetch") ||
      msg.includes("network") ||
      msg.includes("load failed"))
  );
}

/**
 * Extracts a plain-language message safe to show directly to the trader.
 * Preserves the Go API's `error.message` verbatim when present.
 */
export function formatApiError(
  error: unknown,
  fallback: string = DEFAULT_ERROR_MESSAGE,
): string {
  if (error instanceof ApiClientError) {
    const trimmed = error.message.trim();
    if (trimmed.length > 0) {
      return trimmed;
    }
    return fallbackForStatus(error.status);
  }

  if (isNetworkFailure(error)) {
    return NETWORK_ERROR_MESSAGE;
  }

  if (error instanceof Error) {
    const trimmed = error.message.trim();
    if (trimmed.length > 0) {
      return trimmed;
    }
  }

  return fallback;
}

/**
 * Returns the machine-readable error code when the error came from the Go API.
 */
export function getApiErrorCode(error: unknown): string | null {
  if (error instanceof ApiClientError && error.code.trim().length > 0) {
    return error.code;
  }
  return null;
}
