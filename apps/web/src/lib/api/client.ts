import type { components, operations, paths } from "./schema";
import { clearAppCaches } from "../pwa/cache";

/**
 * Generated OpenAPI schema re-exports.
 * Never hand-write API response types — regenerate via `make gen-api-types`.
 */
export type ApiPaths = paths;
export type ApiOperations = operations;
export type ApiSchemas = components["schemas"];

export type RegisterRequest = ApiSchemas["RegisterRequest"];
export type LoginRequest = ApiSchemas["LoginRequest"];
export type AuthResponse = ApiSchemas["AuthResponse"];
export type Shop = ApiSchemas["Shop"];
export type ShopUpdate = ApiSchemas["ShopUpdate"];
export type Product = ApiSchemas["Product"];
export type ProductCreate = ApiSchemas["ProductCreate"];
export type ProductUpdate = ApiSchemas["ProductUpdate"];
export type NoteSubmit = ApiSchemas["NoteSubmit"];
export type DraftEntry = ApiSchemas["DraftEntry"];
export type NoteDraft = ApiSchemas["NoteDraft"];
export type NoteSummary = ApiSchemas["NoteSummary"];
export type NoteConfirm = ApiSchemas["NoteConfirm"];
export type ConfirmResult = ApiSchemas["ConfirmResult"];
export type StockAdjustmentCreate = ApiSchemas["StockAdjustmentCreate"];
export type Transaction = ApiSchemas["Transaction"];
export type Recommendation = ApiSchemas["Recommendation"];
export type RecommendationUpdate = ApiSchemas["RecommendationUpdate"];
export type Dashboard = ApiSchemas["Dashboard"];
export type HealthzResponse =
  ApiOperations["healthz"]["responses"][200]["content"]["application/json"];
export type ListNotesQuery =
  NonNullable<ApiOperations["listNotes"]["parameters"]["query"]>;
export type ListTransactionsQuery =
  NonNullable<ApiOperations["listTransactions"]["parameters"]["query"]>;

export type ApiErrorDetails = Record<string, unknown> | null;
export type GeneratedErrorBody = ApiSchemas["Error"]["error"];

export interface ApiErrorEnvelope {
  error: Omit<GeneratedErrorBody, "details"> & {
    details?: ApiErrorDetails;
  };
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ApiErrorDetails;

  constructor(params: {
    status: number;
    code: string;
    message: string;
    details?: ApiErrorDetails;
  }) {
    super(params.message);
    this.name = "ApiClientError";
    this.status = params.status;
    this.code = params.code;
    this.details = params.details ?? null;
  }
}

export interface ApiClientOptions {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  onUnauthorized?: () => void;
  clearCachesImpl?: () => Promise<unknown>;
}

interface RequestOptions {
  method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  path: string;
  body?: unknown;
  query?: Record<string, string | number | undefined>;
  skipAuth?: boolean;
  skipRefresh?: boolean;
  signal?: AbortSignal;
}

const AUTH_NO_REFRESH_PATHS = new Set<string>([
  "/api/v1/auth/login",
  "/api/v1/auth/register",
  "/api/v1/auth/refresh",
  "/api/v1/auth/logout",
]);

function normalizeBaseUrl(baseUrl: string): string {
  return baseUrl.replace(/\/+$/, "");
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseErrorEnvelope(raw: unknown): ApiErrorEnvelope | null {
  if (!isPlainObject(raw) || !isPlainObject(raw.error)) {
    return null;
  }

  const errObj = raw.error;
  if (typeof errObj.code !== "string" || typeof errObj.message !== "string") {
    return null;
  }

  const details =
    errObj.details === undefined || errObj.details === null
      ? null
      : isPlainObject(errObj.details)
        ? errObj.details
        : null;

  return {
    error: {
      code: errObj.code,
      message: errObj.message,
      details,
    },
  };
}

async function responseToApiError(response: Response): Promise<ApiClientError> {
  let payload: unknown = null;
  try {
    const text = await response.text();
    if (text.length > 0) {
      payload = JSON.parse(text) as unknown;
    }
  } catch {
    payload = null;
  }

  const envelope = parseErrorEnvelope(payload);
  if (envelope) {
    return new ApiClientError({
      status: response.status,
      code: envelope.error.code,
      message: envelope.error.message,
      details: envelope.error.details ?? null,
    });
  }

  return new ApiClientError({
    status: response.status,
    code: "http_error",
    message:
      response.statusText ||
      `Request failed with status ${String(response.status)}.`,
    details: null,
  });
}

export function createApiClient(options: ApiClientOptions = {}) {
  const baseUrl = normalizeBaseUrl(
    options.baseUrl ?? process.env.NEXT_PUBLIC_API_BASE_URL ?? "",
  );
  const fetchFn: typeof fetch =
    options.fetchImpl ?? ((input, init) => globalThis.fetch(input, init));
  const clearCachesFn = options.clearCachesImpl ?? (() => clearAppCaches());

  // SECURITY.md S14: Access token is stored strictly in memory — never in localStorage or IndexedDB.
  let accessToken: string | null = null;
  let onUnauthorizedCallback: (() => void) | undefined = options.onUnauthorized;
  let inFlightRefresh: Promise<string | null> | null = null;

  function buildUrl(
    path: string,
    query?: Record<string, string | number | undefined>,
  ): string {
    const normalizedPath = path.startsWith("/") ? path : `/${path}`;
    const searchParams = new URLSearchParams();
    if (query) {
      for (const [key, value] of Object.entries(query)) {
        if (value !== undefined && value !== "") {
          searchParams.set(key, String(value));
        }
      }
    }
    const qs = searchParams.toString();
    return `${baseUrl}${normalizedPath}${qs ? `?${qs}` : ""}`;
  }

  function setAccessToken(token: string | null): void {
    accessToken = token;
  }

  function getAccessToken(): string | null {
    return accessToken;
  }

  function clearSession(): void {
    accessToken = null;
  }

  function setOnUnauthorized(handler: (() => void) | undefined): void {
    onUnauthorizedCallback = handler;
  }

  async function executeFetch(
    req: RequestOptions,
    tokenOverride?: string | null,
  ): Promise<Response> {
    const headers = new Headers();
    headers.set("Accept", "application/json");

    const hasBody = req.body !== undefined;
    if (hasBody) {
      headers.set("Content-Type", "application/json");
    }

    const tokenToUse =
      req.skipAuth ? null : (tokenOverride !== undefined ? tokenOverride : accessToken);
    if (tokenToUse) {
      headers.set("Authorization", `Bearer ${tokenToUse}`);
    }

    return fetchFn(buildUrl(req.path, req.query), {
      method: req.method,
      headers,
      credentials: "include",
      body: hasBody ? JSON.stringify(req.body) : undefined,
      signal: req.signal,
    });
  }

  async function performSilentRefresh(): Promise<string | null> {
    if (inFlightRefresh) {
      return inFlightRefresh;
    }

    inFlightRefresh = (async () => {
      try {
        const res = await executeFetch(
          {
            method: "POST",
            path: "/api/v1/auth/refresh",
            skipAuth: true,
            skipRefresh: true,
          },
          null,
        );

        if (!res.ok) {
          return null;
        }

        const data = (await res.json()) as AuthResponse;
        if (typeof data.access_token === "string" && data.access_token.length > 0) {
          accessToken = data.access_token;
          return data.access_token;
        }
        return null;
      } catch {
        return null;
      } finally {
        inFlightRefresh = null;
      }
    })();

    return inFlightRefresh;
  }

  async function request<T>(req: RequestOptions): Promise<T> {
    const response = await executeFetch(req);

    if (
      response.status === 401 &&
      !req.skipRefresh &&
      !AUTH_NO_REFRESH_PATHS.has(req.path)
    ) {
      const refreshedToken = await performSilentRefresh();
      if (refreshedToken) {
        const retried = await executeFetch(req, refreshedToken);
        if (retried.ok) {
          if (retried.status === 204) {
            return undefined as T;
          }
          return (await retried.json()) as T;
        }

        const retryError = await responseToApiError(retried);
        if (retried.status === 401) {
          clearSession();
          onUnauthorizedCallback?.();
        }
        throw retryError;
      }

      clearSession();
      onUnauthorizedCallback?.();
      throw await responseToApiError(response);
    }

    if (!response.ok) {
      throw await responseToApiError(response);
    }

    if (response.status === 204) {
      return undefined as T;
    }

    return (await response.json()) as T;
  }

  return {
    setAccessToken,
    getAccessToken,
    clearSession,
    setOnUnauthorized,

    async register(body: RegisterRequest): Promise<AuthResponse> {
      const data = await request<AuthResponse>({
        method: "POST",
        path: "/api/v1/auth/register",
        body,
        skipAuth: true,
        skipRefresh: true,
      });
      setAccessToken(data.access_token);
      return data;
    },

    async login(body: LoginRequest): Promise<AuthResponse> {
      const data = await request<AuthResponse>({
        method: "POST",
        path: "/api/v1/auth/login",
        body,
        skipAuth: true,
        skipRefresh: true,
      });
      setAccessToken(data.access_token);
      return data;
    },

    async refresh(): Promise<AuthResponse> {
      const data = await request<AuthResponse>({
        method: "POST",
        path: "/api/v1/auth/refresh",
        skipAuth: true,
        skipRefresh: true,
      });
      setAccessToken(data.access_token);
      return data;
    },

    async logout(): Promise<void> {
      try {
        await request<void>({
          method: "POST",
          path: "/api/v1/auth/logout",
          skipRefresh: true,
        });
      } finally {
        clearSession();
        await clearCachesFn();
      }
    },

    getShop(signal?: AbortSignal): Promise<Shop> {
      return request<Shop>({ method: "GET", path: "/api/v1/shop", signal });
    },

    updateShop(body: ShopUpdate): Promise<Shop> {
      return request<Shop>({ method: "PATCH", path: "/api/v1/shop", body });
    },

    listProducts(signal?: AbortSignal): Promise<Product[]> {
      return request<Product[]>({
        method: "GET",
        path: "/api/v1/products",
        signal,
      });
    },

    createProduct(body: ProductCreate): Promise<Product> {
      return request<Product>({
        method: "POST",
        path: "/api/v1/products",
        body,
      });
    },

    updateProduct(id: number, body: ProductUpdate): Promise<Product> {
      return request<Product>({
        method: "PATCH",
        path: `/api/v1/products/${String(id)}`,
        body,
      });
    },

    listNotes(
      query?: ListNotesQuery,
      signal?: AbortSignal,
    ): Promise<NoteSummary[]> {
      return request<NoteSummary[]>({
        method: "GET",
        path: "/api/v1/notes",
        query: query
          ? { status: query.status, limit: query.limit }
          : undefined,
        signal,
      });
    },

    submitNote(body: NoteSubmit): Promise<NoteDraft> {
      return request<NoteDraft>({
        method: "POST",
        path: "/api/v1/notes",
        body,
      });
    },

    confirmNote(id: number, body: NoteConfirm): Promise<ConfirmResult> {
      return request<ConfirmResult>({
        method: "POST",
        path: `/api/v1/notes/${String(id)}/confirm`,
        body,
      });
    },

    discardNote(id: number): Promise<void> {
      return request<void>({
        method: "DELETE",
        path: `/api/v1/notes/${String(id)}`,
      });
    },

    createStockAdjustment(body: StockAdjustmentCreate): Promise<Product> {
      return request<Product>({
        method: "POST",
        path: "/api/v1/stock-adjustments",
        body,
      });
    },

    listTransactions(
      query?: ListTransactionsQuery,
      signal?: AbortSignal,
    ): Promise<Transaction[]> {
      return request<Transaction[]>({
        method: "GET",
        path: "/api/v1/transactions",
        query: query
          ? { limit: query.limit, before: query.before }
          : undefined,
        signal,
      });
    },

    getDashboard(signal?: AbortSignal): Promise<Dashboard> {
      return request<Dashboard>({
        method: "GET",
        path: "/api/v1/dashboard",
        signal,
      });
    },

    updateRecommendation(
      id: number,
      body: RecommendationUpdate,
    ): Promise<Recommendation> {
      return request<Recommendation>({
        method: "PATCH",
        path: `/api/v1/recommendations/${String(id)}`,
        body,
      });
    },

    healthz(signal?: AbortSignal): Promise<HealthzResponse> {
      return request<HealthzResponse>({
        method: "GET",
        path: "/healthz",
        skipAuth: true,
        skipRefresh: true,
        signal,
      });
    },
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;

export const apiClient = createApiClient();
