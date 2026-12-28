"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { apiClient } from "@/lib/api/client";
import { SwProvider } from "./SwProvider";
import { ThemeProvider } from "./ThemeProvider";

export function Providers({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();

  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            networkMode: "offlineFirst",
            staleTime: 30_000,
            retry: 1,
            refetchOnWindowFocus: false,
          },
          mutations: {
            networkMode: "offlineFirst",
            retry: 0,
          },
        },
      }),
  );

  useEffect(() => {
    apiClient.setOnUnauthorized(() => {
      if (pathname !== "/login" && pathname !== "/register") {
        router.replace("/login");
      }
    });

    return () => {
      apiClient.setOnUnauthorized(undefined);
    };
  }, [pathname, router]);

  return (
    <SwProvider>
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>{children}</ThemeProvider>
      </QueryClientProvider>
    </SwProvider>
  );
}
