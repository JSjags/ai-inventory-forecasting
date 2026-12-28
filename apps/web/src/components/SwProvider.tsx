"use client";

import { SerwistProvider } from "@serwist/turbopack/react";
import type { ReactNode } from "react";

interface SwProviderProps {
  children: ReactNode;
}

/**
 * Registers the Serwist service worker ONLY in production builds (ADR-001, E11-S1).
 * `reloadOnOnline={false}` prevents discarding an in-progress offline trader note when signal returns.
 */
export function SwProvider({ children }: SwProviderProps) {
  const isProd = process.env.NODE_ENV === "production";

  return (
    <SerwistProvider
      swUrl="/serwist/sw.js"
      disable={!isProd}
      register={isProd}
      cacheOnNavigation={isProd}
      reloadOnOnline={false}
    >
      {children}
    </SerwistProvider>
  );
}
