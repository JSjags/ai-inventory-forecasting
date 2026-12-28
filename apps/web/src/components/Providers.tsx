"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { AuthProvider } from "./AuthProvider";
import { OutboxProvider } from "./OutboxProvider";
import { SwProvider } from "./SwProvider";
import { ThemeProvider } from "./ThemeProvider";

export function Providers({ children }: { children: ReactNode }) {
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

  return (
    <SwProvider>
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <AuthProvider>
            <OutboxProvider>{children}</OutboxProvider>
          </AuthProvider>
        </ThemeProvider>
      </QueryClientProvider>
    </SwProvider>
  );
}
