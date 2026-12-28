import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClientError, createApiClient } from "../src/lib/api/client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("TestTC12_ApiClientSilentRefreshAndLoginFallback", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    if ("localStorage" in globalThis) {
      delete (globalThis as Record<string, unknown>).localStorage;
    }
  });

  it("retries once after a single silent refresh on 401 and returns data", async () => {
    const calls: { url: string; method?: string; auth: string | null; credentials?: RequestCredentials }[] = [];

    const fetchMock: typeof fetch = vi.fn(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const headers = new Headers(init?.headers);
      calls.push({
        url,
        method: init?.method,
        auth: headers.get("Authorization"),
        credentials: init?.credentials,
      });

      if (url.endsWith("/api/v1/dashboard") && headers.get("Authorization") === "Bearer expired-token") {
        return jsonResponse(
          { error: { code: "unauthorized", message: "Your session expired." } },
          401,
        );
      }

      if (url.endsWith("/api/v1/auth/refresh")) {
        return jsonResponse({ access_token: "fresh-token", expires_in: 900 }, 200);
      }

      if (url.endsWith("/api/v1/dashboard") && headers.get("Authorization") === "Bearer fresh-token") {
        return jsonResponse({ products: [], restock_list: [] }, 200);
      }

      return jsonResponse({ error: { code: "unexpected", message: "Unexpected call" } }, 500);
    });

    const onUnauthorized = vi.fn();
    const client = createApiClient({
      baseUrl: "http://localhost:8080",
      fetchImpl: fetchMock,
      onUnauthorized,
    });
    client.setAccessToken("expired-token");

    const dashboard = await client.getDashboard();

    expect(dashboard.products).toEqual([]);
    expect(client.getAccessToken()).toBe("fresh-token");
    expect(onUnauthorized).not.toHaveBeenCalled();

    const refreshCalls = calls.filter((c) => c.url.endsWith("/api/v1/auth/refresh"));
    expect(refreshCalls).toHaveLength(1);
    expect(refreshCalls[0]?.credentials).toBe("include");
    expect(refreshCalls[0]?.auth).toBeNull();
    expect(calls).toHaveLength(3);
  });

  it("deduplicates concurrent 401 responses into a single refresh request", async () => {
    let refreshCount = 0;

    const fetchMock: typeof fetch = vi.fn(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const headers = new Headers(init?.headers);

      if (url.endsWith("/api/v1/auth/refresh")) {
        refreshCount += 1;
        await new Promise((resolve) => setTimeout(resolve, 15));
        return jsonResponse({ access_token: "deduped-token", expires_in: 900 }, 200);
      }

      if (headers.get("Authorization") !== "Bearer deduped-token") {
        return jsonResponse(
          { error: { code: "unauthorized", message: "Token expired." } },
          401,
        );
      }

      if (url.endsWith("/api/v1/products")) {
        return jsonResponse([{ product_id: 1, name: "Peak milk" }], 200);
      }

      if (url.endsWith("/api/v1/shop")) {
        return jsonResponse({ shop_id: 10, name: "Chidi Store" }, 200);
      }

      return jsonResponse({}, 404);
    });

    const client = createApiClient({
      baseUrl: "http://localhost:8080",
      fetchImpl: fetchMock,
    });
    client.setAccessToken("stale-token");

    const [products, shop] = await Promise.all([
      client.listProducts(),
      client.getShop(),
    ]);

    expect(refreshCount).toBe(1);
    expect(products[0]?.name).toBe("Peak milk");
    expect(shop.name).toBe("Chidi Store");
  });

  it("clears session and invokes onUnauthorized when silent refresh fails", async () => {
    const fetchMock: typeof fetch = vi.fn(async (input) => {
      const url = typeof input === "string" ? input : input.toString();

      if (url.endsWith("/api/v1/auth/refresh")) {
        return jsonResponse(
          { error: { code: "unauthorized", message: "Refresh cookie expired." } },
          401,
        );
      }

      return jsonResponse(
        { error: { code: "unauthorized", message: "Sign in to continue." } },
        401,
      );
    });

    const onUnauthorized = vi.fn();
    const client = createApiClient({
      baseUrl: "http://localhost:8080",
      fetchImpl: fetchMock,
      onUnauthorized,
    });
    client.setAccessToken("expired-token");

    await expect(client.getDashboard()).rejects.toMatchObject({
      name: "ApiClientError",
      status: 401,
      code: "unauthorized",
      message: "Sign in to continue.",
    });

    expect(client.getAccessToken()).toBeNull();
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("parses ErrorEnvelope code, message, and details for 422 insufficient_stock", async () => {
    const fetchMock: typeof fetch = vi.fn(async () =>
      jsonResponse(
        {
          error: {
            code: "insufficient_stock",
            message: "You only have 2 packs of Peak milk in stock.",
            details: {
              product_id: 42,
              available: 2,
              requested: 4,
            },
          },
        },
        422,
      ),
    );

    const client = createApiClient({
      baseUrl: "http://localhost:8080",
      fetchImpl: fetchMock,
    });
    client.setAccessToken("valid-token");

    let caught: unknown;
    try {
      await client.confirmNote(812, { entries: [] });
    } catch (err) {
      caught = err;
    }

    expect(caught).toBeInstanceOf(ApiClientError);
    const apiErr = caught as ApiClientError;
    expect(apiErr.status).toBe(422);
    expect(apiErr.code).toBe("insufficient_stock");
    expect(apiErr.message).toBe("You only have 2 packs of Peak milk in stock.");
    expect(apiErr.details).toEqual({
      product_id: 42,
      available: 2,
      requested: 4,
    });
  });

  it("never writes tokens to localStorage and clears caches on logout (SECURITY S14)", async () => {
    const setItem = vi.fn();
    const getItem = vi.fn(() => null);
    const removeItem = vi.fn();
    const clear = vi.fn();

    Object.defineProperty(globalThis, "localStorage", {
      value: { setItem, getItem, removeItem, clear, length: 0, key: () => null },
      configurable: true,
      writable: true,
    });

    const clearCachesMock = vi.fn(async () => ["stock-advisor-api-readonly-v1"]);
    const fetchMock: typeof fetch = vi.fn(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/login")) {
        return jsonResponse({ access_token: "mem-only-jwt", expires_in: 900 }, 200);
      }
      if (url.endsWith("/api/v1/products")) {
        return jsonResponse([], 200);
      }
      if (url.endsWith("/api/v1/auth/logout")) {
        return new Response(null, { status: 204 });
      }
      return jsonResponse({}, 404);
    });

    const client = createApiClient({
      baseUrl: "http://localhost:8080",
      fetchImpl: fetchMock,
      clearCachesImpl: clearCachesMock,
    });

    await client.login({ identifier: "08030000000", password: "secret-password" });
    expect(client.getAccessToken()).toBe("mem-only-jwt");

    await client.listProducts();
    await client.logout();

    expect(client.getAccessToken()).toBeNull();
    expect(clearCachesMock).toHaveBeenCalledTimes(1);
    expect(setItem).not.toHaveBeenCalled();
    expect(getItem).not.toHaveBeenCalled();
    expect(removeItem).not.toHaveBeenCalled();
    expect(clear).not.toHaveBeenCalled();
  });
});
