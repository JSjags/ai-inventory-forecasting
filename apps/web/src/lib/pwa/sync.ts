import {
  ApiClientError,
  apiClient,
  type NoteDraft,
  type NoteSubmit,
} from "../api/client";
import {
  getDefaultOutboxStore,
  type OutboxNoteRecord,
  type OutboxStore,
} from "./outbox";

export const OUTBOX_SYNC_TAG = "flush-notes-outbox";
export const OUTBOX_SW_FLUSH_MESSAGE = "FLUSH_OUTBOX";

export interface FlushOutboxResult {
  attempted: number;
  synced: number;
  failed: number;
  deferred: number;
  skippedOffline: boolean;
  skippedUnauthenticated: boolean;
}

export interface OutboxFlusherOptions {
  store?: OutboxStore;
  submitNote?: (body: NoteSubmit) => Promise<NoteDraft>;
  isOnline?: () => boolean;
  isAuthenticated?: () => boolean;
  onSynced?: (record: OutboxNoteRecord) => void;
  onFailed?: (record: OutboxNoteRecord, error: ApiClientError) => void;
}

interface SyncManagerLike {
  register(tag: string): Promise<void>;
}

type ServiceWorkerRegistrationWithSync = Omit<
  ServiceWorkerRegistration,
  "sync"
> & {
  sync?: SyncManagerLike;
};

/**
 * Returns true when an error looks like a network/offline transport failure
 * (distinct from an HTTP response returned by the Go API).
 */
export function isNetworkError(error: unknown): boolean {
  if (error instanceof ApiClientError) {
    return false;
  }
  if (typeof navigator !== "undefined" && navigator.onLine === false) {
    return true;
  }
  if (error instanceof TypeError) {
    return true;
  }
  if (error instanceof Error) {
    const msg = error.message.toLowerCase();
    return (
      msg.includes("fetch") ||
      msg.includes("network") ||
      msg.includes("offline") ||
      msg.includes("load failed") ||
      msg.includes("failed to connect") ||
      msg.includes("internet")
    );
  }
  return false;
}

function extractNoteIdFromDetails(
  details: Record<string, unknown> | null,
): number | undefined {
  if (!details) {
    return undefined;
  }
  const raw = details.note_id;
  if (typeof raw === "number" && Number.isInteger(raw) && raw > 0) {
    return raw;
  }
  if (typeof raw === "string" && /^\d+$/.test(raw)) {
    const parsed = Number(raw);
    if (Number.isInteger(parsed) && parsed > 0) {
      return parsed;
    }
  }
  return undefined;
}

/**
 * Requests a Background Sync registration when supported by the browser.
 * Fails silently in browsers without the Background Sync API (e.g. Safari/Firefox).
 */
export async function registerOutboxBackgroundSync(): Promise<boolean> {
  if (
    typeof navigator === "undefined" ||
    !("serviceWorker" in navigator) ||
    !navigator.serviceWorker
  ) {
    return false;
  }

  try {
    const registration = (await navigator.serviceWorker
      .ready) as ServiceWorkerRegistrationWithSync;
    if (registration.sync && typeof registration.sync.register === "function") {
      await registration.sync.register(OUTBOX_SYNC_TAG);
      return true;
    }
    return false;
  } catch {
    return false;
  }
}

export interface OutboxFlusher {
  flush(options?: { recoverOrphanedSyncing?: boolean }): Promise<FlushOutboxResult>;
  isFlushing(): boolean;
}

/**
 * Creates a FIFO outbox flush manager guarded by an in-memory mutex so overlapping
 * triggers (`online`, `focus`, `visibilitychange`, Background Sync) never race.
 */
export function createOutboxFlusher(
  options: OutboxFlusherOptions = {},
): OutboxFlusher {
  const store = options.store ?? getDefaultOutboxStore();
  const submitNote =
    options.submitNote ?? ((body: NoteSubmit) => apiClient.submitNote(body));
  const checkOnline =
    options.isOnline ??
    (() => (typeof navigator === "undefined" ? true : navigator.onLine));
  const checkAuthenticated = options.isAuthenticated ?? (() => true);

  let activeFlush: Promise<FlushOutboxResult> | null = null;

  async function runFlush(recoverOrphanedSyncing: boolean): Promise<FlushOutboxResult> {
    if (!checkOnline()) {
      return {
        attempted: 0,
        synced: 0,
        failed: 0,
        deferred: 0,
        skippedOffline: true,
        skippedUnauthenticated: false,
      };
    }

    if (!checkAuthenticated()) {
      return {
        attempted: 0,
        synced: 0,
        failed: 0,
        deferred: 0,
        skippedOffline: false,
        skippedUnauthenticated: true,
      };
    }

    const allNotes = await store.listOutboxNotes();

    if (recoverOrphanedSyncing) {
      for (const item of allNotes) {
        if (item.status === "syncing") {
          await store.updateOutboxNote(item.client_ref, { status: "queued" });
          item.status = "queued";
        }
      }
    }

    // `listOutboxNotes()` returns notes strictly sorted FIFO (created_at asc, client_ref asc).
    const queued = allNotes.filter((item) => item.status === "queued");
    const result: FlushOutboxResult = {
      attempted: 0,
      synced: 0,
      failed: 0,
      deferred: 0,
      skippedOffline: false,
      skippedUnauthenticated: false,
    };

    for (const note of queued) {
      if (!checkOnline()) {
        result.deferred += 1;
        break;
      }

      result.attempted += 1;
      await store.updateOutboxNote(note.client_ref, {
        status: "syncing",
        error_code: undefined,
        error_message: undefined,
      });

      try {
        const draft = await submitNote({
          client_ref: note.client_ref,
          note_type: note.note_type,
          text: note.text,
        });

        const syncedRecord = await store.updateOutboxNote(note.client_ref, {
          status: "synced",
          note_id: draft.note_id,
          draft_entries: draft.entries ?? [],
          error_code: undefined,
          error_message: undefined,
        });

        result.synced += 1;
        if (syncedRecord) {
          options.onSynced?.(syncedRecord);
        }
      } catch (error) {
        if (error instanceof ApiClientError) {
          if (error.status === 401) {
            // Session expired — re-queue safely so nothing is lost while user signs in.
            await store.updateOutboxNote(note.client_ref, {
              status: "queued",
              error_code: error.code,
              error_message: error.message,
            });
            result.deferred += 1;
            break;
          }

          if (
            error.status === 503 ||
            (error.status >= 400 && error.status < 500)
          ) {
            const noteIdFromDetails = extractNoteIdFromDetails(error.details);
            const failedRecord = await store.updateOutboxNote(note.client_ref, {
              status: "failed",
              ...(noteIdFromDetails !== undefined
                ? { note_id: noteIdFromDetails }
                : {}),
              error_code: error.code,
              error_message: error.message,
            });
            result.failed += 1;
            if (failedRecord) {
              options.onFailed?.(failedRecord, error);
            }
            continue;
          }

          // Transient 5xx (500/502/504): preserve FIFO order and retry later.
          await store.updateOutboxNote(note.client_ref, {
            status: "queued",
            error_code: error.code,
            error_message: error.message,
          });
          result.deferred += 1;
          break;
        }

        // Network error or unexpected offline transport error: keep same client_ref & retry later.
        await store.updateOutboxNote(note.client_ref, {
          status: "queued",
          error_code: undefined,
          error_message: undefined,
        });
        result.deferred += 1;
        break;
      }
    }

    return result;
  }

  return {
    flush(flushOptions) {
      if (activeFlush) {
        return activeFlush;
      }
      activeFlush = runFlush(flushOptions?.recoverOrphanedSyncing ?? false).finally(
        () => {
          activeFlush = null;
        },
      );
      return activeFlush;
    },
    isFlushing() {
      return activeFlush !== null;
    },
  };
}
