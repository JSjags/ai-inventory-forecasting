"use client";

import { useQueryClient } from "@tanstack/react-query";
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
  enqueueNote,
  listOutboxNotes,
  removeOutboxNote,
  subscribeOutbox,
  updateOutboxNote,
  type EnqueueNoteInput,
  type OutboxNoteRecord,
} from "@/lib/pwa/outbox";
import {
  createOutboxFlusher,
  OUTBOX_SW_FLUSH_MESSAGE,
  registerOutboxBackgroundSync,
  type FlushOutboxResult,
  type OutboxFlusher,
} from "@/lib/pwa/sync";
import { useAuth } from "./AuthProvider";

export interface OutboxContextValue {
  records: OutboxNoteRecord[];
  pendingCount: number;
  failedCount: number;
  isFlushing: boolean;
  enqueue: (input: EnqueueNoteInput) => Promise<OutboxNoteRecord>;
  flushNow: () => Promise<FlushOutboxResult>;
  retryFailed: (clientRef: string) => Promise<void>;
  discardOutboxNote: (clientRef: string) => Promise<void>;
  markConfirmedOutboxNote: (matcher: {
    clientRef?: string;
    noteId?: number;
  }) => Promise<void>;
  refreshOutbox: () => Promise<void>;
}

const OutboxContext = createContext<OutboxContextValue | null>(null);

export function OutboxProvider({ children }: { children: ReactNode }) {
  const { isAuthenticated } = useAuth();
  const queryClient = useQueryClient();
  const isAuthenticatedRef = useRef(isAuthenticated);
  const flusherRef = useRef<OutboxFlusher | null>(null);
  const [records, setRecords] = useState<OutboxNoteRecord[]>([]);
  const [isFlushing, setIsFlushing] = useState(false);

  useEffect(() => {
    isAuthenticatedRef.current = isAuthenticated;
  }, [isAuthenticated]);

  const getFlusher = useCallback((): OutboxFlusher => {
    if (!flusherRef.current) {
      flusherRef.current = createOutboxFlusher({
        isAuthenticated: () => isAuthenticatedRef.current,
        onSynced: () => {
          void queryClient.invalidateQueries({ queryKey: ["notes"] });
        },
      });
    }
    return flusherRef.current;
  }, [queryClient]);

  const refreshOutbox = useCallback(async () => {
    try {
      const next = await listOutboxNotes();
      setRecords(next);
    } catch {
      setRecords([]);
    }
  }, []);

  const runFlush = useCallback(
    async (recoverOrphanedSyncing = false): Promise<FlushOutboxResult> => {
      const flusher = getFlusher();
      setIsFlushing(true);
      try {
        const result = await flusher.flush({ recoverOrphanedSyncing });
        if (result.synced > 0) {
          await queryClient.invalidateQueries({ queryKey: ["notes"] });
        }
        const next = await listOutboxNotes().catch(() => [] as OutboxNoteRecord[]);
        setRecords(next);
        return result;
      } finally {
        setIsFlushing(false);
      }
    },
    [getFlusher, queryClient],
  );

  const flushNow = useCallback(() => runFlush(false), [runFlush]);

  // Keep React state synchronized with IndexedDB outbox changes.
  useEffect(() => {
    let cancelled = false;

    const load = async () => {
      try {
        const next = await listOutboxNotes();
        if (!cancelled) {
          setRecords(next);
        }
      } catch {
        if (!cancelled) {
          setRecords([]);
        }
      }
    };

    void load();
    const unsubscribe = subscribeOutbox(() => {
      void load();
    });

    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  // Recover any orphaned "syncing" rows and flush whenever authentication becomes ready.
  useEffect(() => {
    let cancelled = false;

    void (async () => {
      if (!isAuthenticated) {
        const next = await listOutboxNotes().catch(() => [] as OutboxNoteRecord[]);
        if (!cancelled) {
          setRecords(next);
        }
        return;
      }

      const flusher = getFlusher();
      const result = await flusher.flush({ recoverOrphanedSyncing: true });
      if (!cancelled && result.synced > 0) {
        await queryClient.invalidateQueries({ queryKey: ["notes"] });
      }
      const next = await listOutboxNotes().catch(() => [] as OutboxNoteRecord[]);
      if (!cancelled) {
        setRecords(next);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [getFlusher, isAuthenticated, queryClient]);

  // Flush automatically on online, window focus, visibilitychange (visible), and SW Background Sync messages.
  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    const handleOnline = () => {
      void flushNow();
    };
    const handleFocus = () => {
      void flushNow();
    };
    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        void flushNow();
      }
    };
    const handleSwMessage = (event: MessageEvent) => {
      const data = event.data as { type?: string } | null;
      if (data?.type === OUTBOX_SW_FLUSH_MESSAGE) {
        void flushNow();
      }
    };

    window.addEventListener("online", handleOnline);
    window.addEventListener("focus", handleFocus);
    document.addEventListener("visibilitychange", handleVisibility);

    const swContainer =
      typeof navigator !== "undefined" ? navigator.serviceWorker : undefined;
    swContainer?.addEventListener("message", handleSwMessage);

    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("focus", handleFocus);
      document.removeEventListener("visibilitychange", handleVisibility);
      swContainer?.removeEventListener("message", handleSwMessage);
    };
  }, [flushNow]);

  const enqueue = useCallback(
    async (input: EnqueueNoteInput): Promise<OutboxNoteRecord> => {
      const saved = await enqueueNote(input);
      void registerOutboxBackgroundSync();
      await refreshOutbox();
      return saved;
    },
    [refreshOutbox],
  );

  const retryFailed = useCallback(
    async (clientRef: string) => {
      await updateOutboxNote(clientRef, {
        status: "queued",
        error_code: undefined,
        error_message: undefined,
      });
      void registerOutboxBackgroundSync();
      await flushNow();
    },
    [flushNow],
  );

  const discardOutboxNote = useCallback(
    async (clientRef: string) => {
      await removeOutboxNote(clientRef);
      await refreshOutbox();
    },
    [refreshOutbox],
  );

  const markConfirmedOutboxNote = useCallback(
    async (matcher: { clientRef?: string; noteId?: number }) => {
      if (matcher.clientRef) {
        await removeOutboxNote(matcher.clientRef);
      }
      if (matcher.noteId !== undefined) {
        const current = await listOutboxNotes();
        const matches = current.filter(
          (item) =>
            item.note_id === matcher.noteId &&
            item.client_ref !== matcher.clientRef,
        );
        await Promise.all(
          matches.map((item) => removeOutboxNote(item.client_ref)),
        );
      }
      await refreshOutbox();
    },
    [refreshOutbox],
  );

  const pendingCount = useMemo(
    () =>
      records.filter(
        (item) => item.status === "queued" || item.status === "syncing",
      ).length,
    [records],
  );

  const failedCount = useMemo(
    () => records.filter((item) => item.status === "failed").length,
    [records],
  );

  const value = useMemo<OutboxContextValue>(
    () => ({
      records,
      pendingCount,
      failedCount,
      isFlushing,
      enqueue,
      flushNow,
      retryFailed,
      discardOutboxNote,
      markConfirmedOutboxNote,
      refreshOutbox,
    }),
    [
      discardOutboxNote,
      enqueue,
      failedCount,
      flushNow,
      isFlushing,
      markConfirmedOutboxNote,
      pendingCount,
      records,
      refreshOutbox,
      retryFailed,
    ],
  );

  return (
    <OutboxContext.Provider value={value}>{children}</OutboxContext.Provider>
  );
}

export function useOutboxSync(): OutboxContextValue {
  const ctx = useContext(OutboxContext);
  if (!ctx) {
    throw new Error("useOutboxSync must be used inside OutboxProvider");
  }
  return ctx;
}

export function useOptionalOutboxSync(): OutboxContextValue | null {
  return useContext(OutboxContext);
}
