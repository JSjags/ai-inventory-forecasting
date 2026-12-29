"use client";

import {
  MutationCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { revalidateAllAppData } from "@/lib/query/revalidate";
import { AuthProvider } from "./AuthProvider";
import { OutboxProvider } from "./OutboxProvider";
import { SwProvider } from "./SwProvider";
import { ThemeProvider } from "./ThemeProvider";

export function Providers({ children }: { children: ReactNode }) {
  const [queryClient] = useState(() => {
    const client: QueryClient = new QueryClient({
      mutationCache: new MutationCache({
        onSuccess: () => revalidateAllAppData(client),
      }),
      defaultOptions: {
        queries: {
          networkMode: "offlineFirst",
          staleTime: 0,
          refetchOnMount: "always",
          refetchOnWindowFocus: true,
          refetchOnReconnect: true,
          retry: 1,
        },
        mutations: {
          networkMode: "offlineFirst",
          retry: 0,
        },
      },
    });
    return client;
  });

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
