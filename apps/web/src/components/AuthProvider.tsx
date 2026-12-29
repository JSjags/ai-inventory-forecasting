"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  apiClient,
  type LoginRequest,
  type RegisterRequest,
  type Shop,
} from "@/lib/api/client";
import { clearReadonlyApiCache } from "@/lib/pwa/cache";
import { revalidateAllAppData } from "@/lib/query/revalidate";

export const SHOP_QUERY_KEY = ["shop"] as const;

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

interface AuthContextValue {
  status: AuthStatus;
  isAuthenticated: boolean;
  shop: Shop | null;
  isShopLoading: boolean;
  login: (body: LoginRequest) => Promise<void>;
  register: (body: RegisterRequest) => Promise<void>;
  logout: () => Promise<void>;
  refreshShop: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function isAuthRoute(pathname: string): boolean {
  return pathname === "/login" || pathname === "/register";
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();

  const [hasSession, setHasSession] = useState<boolean>(
    () => apiClient.getAccessToken() !== null,
  );
  const [isRestoring, setIsRestoring] = useState<boolean>(
    () => !isAuthRoute(pathname) && apiClient.getAccessToken() === null,
  );
  const attemptedRestoreRef = useRef<boolean>(false);

  useEffect(() => {
    apiClient.setOnUnauthorized(() => {
      attemptedRestoreRef.current = true;
      setHasSession(false);
      setIsRestoring(false);
      queryClient.clear();
      void clearReadonlyApiCache();
      if (!isAuthRoute(pathname)) {
        router.replace("/login");
      }
    });

    return () => {
      apiClient.setOnUnauthorized(undefined);
    };
  }, [pathname, queryClient, router]);

  useEffect(() => {
    if (isAuthRoute(pathname) || hasSession || attemptedRestoreRef.current) {
      return;
    }

    attemptedRestoreRef.current = true;
    let cancelled = false;

    void (async () => {
      try {
        await apiClient.refresh();
        if (!cancelled) {
          setHasSession(true);
        }
      } catch {
        if (!cancelled) {
          setHasSession(false);
        }
      } finally {
        if (!cancelled) {
          setIsRestoring(false);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [hasSession, pathname]);

  const shopQuery = useQuery({
    queryKey: SHOP_QUERY_KEY,
    queryFn: ({ signal }) => apiClient.getShop(signal),
    enabled: hasSession,
  });

  const login = useCallback(
    async (body: LoginRequest) => {
      await apiClient.login(body);
      attemptedRestoreRef.current = true;
      queryClient.clear();
      await clearReadonlyApiCache();
      setHasSession(true);
      setIsRestoring(false);
      await queryClient.prefetchQuery({
        queryKey: SHOP_QUERY_KEY,
        queryFn: ({ signal }) => apiClient.getShop(signal),
      });
    },
    [queryClient],
  );

  const register = useCallback(
    async (body: RegisterRequest) => {
      await apiClient.register(body);
      attemptedRestoreRef.current = true;
      queryClient.clear();
      await clearReadonlyApiCache();
      setHasSession(true);
      setIsRestoring(false);
      await queryClient.prefetchQuery({
        queryKey: SHOP_QUERY_KEY,
        queryFn: ({ signal }) => apiClient.getShop(signal),
      });
    },
    [queryClient],
  );

  const logout = useCallback(async () => {
    try {
      await apiClient.logout();
    } catch {
      // Even if the server call fails (e.g. offline), apiClient.logout()
      // already cleared the in-memory token and Cache Storage in its finally block.
    } finally {
      attemptedRestoreRef.current = true;
      setHasSession(false);
      setIsRestoring(false);
      queryClient.clear();
      router.replace("/login");
    }
  }, [queryClient, router]);

  const refreshShop = useCallback(async () => {
    await revalidateAllAppData(queryClient);
  }, [queryClient]);

  const status: AuthStatus = hasSession
    ? "authenticated"
    : !isAuthRoute(pathname) && isRestoring
      ? "loading"
      : "unauthenticated";

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      isAuthenticated: status === "authenticated",
      shop: hasSession ? (shopQuery.data ?? null) : null,
      isShopLoading: hasSession && shopQuery.isLoading,
      login,
      register,
      logout,
      refreshShop,
    }),
    [
      hasSession,
      login,
      logout,
      refreshShop,
      register,
      shopQuery.data,
      shopQuery.isLoading,
      status,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
