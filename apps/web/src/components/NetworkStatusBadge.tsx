"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";
import { useOptionalOutboxSync } from "./OutboxProvider";

function subscribeNetwork(callback: () => void): () => void {
  if (typeof window === "undefined") {
    return () => {};
  }
  window.addEventListener("online", callback);
  window.addEventListener("offline", callback);
  return () => {
    window.removeEventListener("online", callback);
    window.removeEventListener("offline", callback);
  };
}

function getOnlineSnapshot(): boolean {
  if (typeof navigator === "undefined") {
    return true;
  }
  return navigator.onLine;
}

function getServerOnlineSnapshot(): boolean {
  return true;
}

export function useOnlineStatus(): boolean {
  return useSyncExternalStore(
    subscribeNetwork,
    getOnlineSnapshot,
    getServerOnlineSnapshot,
  );
}

export function NetworkStatusBadge() {
  const isOnline = useOnlineStatus();
  const outbox = useOptionalOutboxSync();
  const pendingCount = outbox?.pendingCount ?? 0;

  return (
    <div className="status-pill-group">
      <span
        role="status"
        aria-live="polite"
        className={isOnline ? "badge badge--success" : "badge badge--warning"}
      >
        {isOnline ? (
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M5 12.55a11 11 0 0 1 14.08 0" />
            <path d="M8.53 16.11a6 6 0 0 1 6.95 0" />
            <circle cx="12" cy="19.5" r="1.2" fill="currentColor" />
          </svg>
        ) : (
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M2 2l20 20" />
            <path d="M8.5 16.5a5 5 0 0 1 7 0" />
            <path d="M5 12.859a10 10 0 0 1 5.17-2.69" />
            <path d="M19 12.859a10 10 0 0 0-2.007-1.523" />
            <circle cx="12" cy="19.5" r="1.2" fill="currentColor" />
          </svg>
        )}
        <span>{isOnline ? "Online" : "Offline"}</span>
      </span>

      {pendingCount > 0 ? (
        <Link
          href="/notes#outbox-queue"
          className="badge badge--warning tabular-nums"
          role="status"
          aria-live="polite"
          title="Notes saved offline waiting to sync"
        >
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="9" />
            <polyline points="12 7 12 12 15 14" />
          </svg>
          <span>Waiting to sync ({pendingCount})</span>
        </Link>
      ) : null}
    </div>
  );
}
