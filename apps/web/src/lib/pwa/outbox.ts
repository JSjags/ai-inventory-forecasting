import { openDB, type DBSchema, type IDBPDatabase } from "idb";
import type { DraftEntry } from "../api/client";

/**
 * IndexedDB offline outbox for trader notes (E11-S4, ARCHITECTURE.md §8, SECURITY.md S14).
 *
 * Security invariants:
 * - NEVER store access tokens, refresh tokens, or credentials in IndexedDB.
 * - Outbox is wiped on logout via `clearOutbox()` (invoked by `clearAppCaches()`).
 */

export const OUTBOX_DB_NAME = "fyp_outbox";
export const OUTBOX_DB_VERSION = 1;
export const OUTBOX_NOTES_STORE = "notes";

export type OutboxNoteType = "sale" | "purchase" | "expense";
export type OutboxStatus = "queued" | "syncing" | "synced" | "failed";

export interface OutboxNoteRecord {
  client_ref: string;
  note_type: OutboxNoteType;
  text: string;
  created_at: string;
  status: OutboxStatus;
  note_id?: number;
  draft_entries?: DraftEntry[];
  error_code?: string;
  error_message?: string;
}

export interface EnqueueNoteInput {
  client_ref?: string;
  note_type: OutboxNoteType;
  text: string;
  created_at?: string;
  status?: OutboxStatus;
  note_id?: number;
  draft_entries?: DraftEntry[];
  error_code?: string;
  error_message?: string;
}

export type OutboxNotePatch = Partial<Omit<OutboxNoteRecord, "client_ref">>;

export interface OutboxStorageAdapter {
  getAll(): Promise<OutboxNoteRecord[]>;
  get(clientRef: string): Promise<OutboxNoteRecord | undefined>;
  put(record: OutboxNoteRecord): Promise<void>;
  delete(clientRef: string): Promise<void>;
  clear(): Promise<void>;
}

interface OutboxDBSchema extends DBSchema {
  notes: {
    key: string;
    value: OutboxNoteRecord;
    indexes: {
      by_created_at: string;
    };
  };
}

/**
 * Generates a UUID v4 string for idempotent note submission (`client_ref`).
 * Uses `crypto.randomUUID()` when available, with a safe RFC 4122 v4 fallback.
 */
export function createClientRef(): string {
  if (
    typeof globalThis !== "undefined" &&
    typeof globalThis.crypto !== "undefined"
  ) {
    if (typeof globalThis.crypto.randomUUID === "function") {
      return globalThis.crypto.randomUUID();
    }
    if (typeof globalThis.crypto.getRandomValues === "function") {
      const bytes = new Uint8Array(16);
      globalThis.crypto.getRandomValues(bytes);
      bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
      bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
      const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0"));
      return [
        hex.slice(0, 4).join(""),
        hex.slice(4, 6).join(""),
        hex.slice(6, 8).join(""),
        hex.slice(8, 10).join(""),
        hex.slice(10, 16).join(""),
      ].join("-");
    }
  }

  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (char) => {
    const rand = Math.floor(Math.random() * 16);
    const value = char === "x" ? rand : (rand & 0x3) | 0x8;
    return value.toString(16);
  });
}

function cloneRecord(record: OutboxNoteRecord): OutboxNoteRecord {
  return {
    ...record,
    ...(record.draft_entries !== undefined
      ? {
          draft_entries: record.draft_entries.map((entry) => ({
            ...entry,
            ...(entry.needs_check !== undefined
              ? { needs_check: [...entry.needs_check] }
              : {}),
          })),
        }
      : {}),
  };
}

/**
 * Strictly orders outbox records FIFO: ascending `created_at`, then ascending `client_ref`
 * (ARCHITECTURE.md §8).
 */
export function compareOutboxRecordsFifo(
  a: Pick<OutboxNoteRecord, "created_at" | "client_ref">,
  b: Pick<OutboxNoteRecord, "created_at" | "client_ref">,
): number {
  const timeA = Date.parse(a.created_at);
  const timeB = Date.parse(b.created_at);
  if (Number.isFinite(timeA) && Number.isFinite(timeB) && timeA !== timeB) {
    return timeA - timeB;
  }
  if (a.created_at !== b.created_at) {
    return a.created_at.localeCompare(b.created_at);
  }
  return a.client_ref.localeCompare(b.client_ref);
}

/**
 * Deterministic in-memory adapter for fast unit tests (Vitest) and SSR safety.
 */
export function createMemoryOutboxAdapter(): OutboxStorageAdapter {
  const records = new Map<string, OutboxNoteRecord>();

  return {
    async getAll() {
      return Array.from(records.values(), cloneRecord);
    },
    async get(clientRef) {
      const found = records.get(clientRef);
      return found ? cloneRecord(found) : undefined;
    },
    async put(record) {
      records.set(record.client_ref, cloneRecord(record));
    },
    async delete(clientRef) {
      records.delete(clientRef);
    },
    async clear() {
      records.clear();
    },
  };
}

/**
 * Browser IndexedDB adapter powered by `idb`.
 */
export function createIndexedDbOutboxAdapter(
  dbName: string = OUTBOX_DB_NAME,
): OutboxStorageAdapter {
  let dbPromise: Promise<IDBPDatabase<OutboxDBSchema>> | null = null;

  function getDb(): Promise<IDBPDatabase<OutboxDBSchema>> {
    if (!dbPromise) {
      dbPromise = openDB<OutboxDBSchema>(dbName, OUTBOX_DB_VERSION, {
        upgrade(db) {
          if (!db.objectStoreNames.contains(OUTBOX_NOTES_STORE)) {
            const store = db.createObjectStore(OUTBOX_NOTES_STORE, {
              keyPath: "client_ref",
            });
            store.createIndex("by_created_at", "created_at");
          }
        },
      });
    }
    return dbPromise;
  }

  return {
    async getAll() {
      const db = await getDb();
      return db.getAll(OUTBOX_NOTES_STORE);
    },
    async get(clientRef) {
      const db = await getDb();
      return db.get(OUTBOX_NOTES_STORE, clientRef);
    },
    async put(record) {
      const db = await getDb();
      await db.put(OUTBOX_NOTES_STORE, record);
    },
    async delete(clientRef) {
      const db = await getDb();
      await db.delete(OUTBOX_NOTES_STORE, clientRef);
    },
    async clear() {
      const db = await getDb();
      await db.clear(OUTBOX_NOTES_STORE);
    },
  };
}

export interface OutboxStore {
  enqueueNote(input: EnqueueNoteInput): Promise<OutboxNoteRecord>;
  listOutboxNotes(): Promise<OutboxNoteRecord[]>;
  getOutboxNote(clientRef: string): Promise<OutboxNoteRecord | undefined>;
  countPendingOutbox(): Promise<number>;
  updateOutboxNote(
    clientRef: string,
    patch: OutboxNotePatch,
  ): Promise<OutboxNoteRecord | null>;
  removeOutboxNote(clientRef: string): Promise<void>;
  clearOutbox(): Promise<void>;
  subscribe(listener: () => void): () => void;
}

export function createOutboxStore(
  adapter: OutboxStorageAdapter = typeof indexedDB !== "undefined"
    ? createIndexedDbOutboxAdapter()
    : createMemoryOutboxAdapter(),
): OutboxStore {
  const listeners = new Set<() => void>();

  function notify() {
    for (const listener of listeners) {
      try {
        listener();
      } catch {
        // Ignore subscriber errors so storage operations remain reliable.
      }
    }
  }

  return {
    async enqueueNote(input) {
      const record: OutboxNoteRecord = {
        client_ref: input.client_ref?.trim() || createClientRef(),
        note_type: input.note_type,
        text: input.text,
        created_at: input.created_at ?? new Date().toISOString(),
        status: input.status ?? "queued",
        ...(input.note_id !== undefined ? { note_id: input.note_id } : {}),
        ...(input.draft_entries !== undefined
          ? { draft_entries: input.draft_entries }
          : {}),
        ...(input.error_code !== undefined
          ? { error_code: input.error_code }
          : {}),
        ...(input.error_message !== undefined
          ? { error_message: input.error_message }
          : {}),
      };
      await adapter.put(record);
      notify();
      return cloneRecord(record);
    },

    async listOutboxNotes() {
      const all = await adapter.getAll();
      return all.sort(compareOutboxRecordsFifo);
    },

    async getOutboxNote(clientRef) {
      return adapter.get(clientRef);
    },

    async countPendingOutbox() {
      const all = await adapter.getAll();
      return all.filter(
        (item) => item.status === "queued" || item.status === "syncing",
      ).length;
    },

    async updateOutboxNote(clientRef, patch) {
      const existing = await adapter.get(clientRef);
      if (!existing) {
        return null;
      }

      const updated: OutboxNoteRecord = {
        ...existing,
        ...patch,
        client_ref: existing.client_ref,
      };

      // Clean explicitly undefined optional keys so IndexedDB objects stay tidy.
      if (patch.note_id === undefined && "note_id" in patch) {
        delete updated.note_id;
      }
      if (patch.draft_entries === undefined && "draft_entries" in patch) {
        delete updated.draft_entries;
      }
      if (patch.error_code === undefined && "error_code" in patch) {
        delete updated.error_code;
      }
      if (patch.error_message === undefined && "error_message" in patch) {
        delete updated.error_message;
      }

      await adapter.put(updated);
      notify();
      return cloneRecord(updated);
    },

    async removeOutboxNote(clientRef) {
      await adapter.delete(clientRef);
      notify();
    },

    async clearOutbox() {
      await adapter.clear();
      notify();
    },

    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}

let singletonStore: OutboxStore | null = null;

export function getDefaultOutboxStore(): OutboxStore {
  if (!singletonStore) {
    singletonStore = createOutboxStore();
  }
  return singletonStore;
}

export function enqueueNote(input: EnqueueNoteInput): Promise<OutboxNoteRecord> {
  return getDefaultOutboxStore().enqueueNote(input);
}

export function listOutboxNotes(): Promise<OutboxNoteRecord[]> {
  return getDefaultOutboxStore().listOutboxNotes();
}

export function getOutboxNote(
  clientRef: string,
): Promise<OutboxNoteRecord | undefined> {
  return getDefaultOutboxStore().getOutboxNote(clientRef);
}

export function countPendingOutbox(): Promise<number> {
  return getDefaultOutboxStore().countPendingOutbox();
}

export function updateOutboxNote(
  clientRef: string,
  patch: OutboxNotePatch,
): Promise<OutboxNoteRecord | null> {
  return getDefaultOutboxStore().updateOutboxNote(clientRef, patch);
}

export function removeOutboxNote(clientRef: string): Promise<void> {
  return getDefaultOutboxStore().removeOutboxNote(clientRef);
}

export function clearOutbox(): Promise<void> {
  return getDefaultOutboxStore().clearOutbox();
}

export function subscribeOutbox(listener: () => void): () => void {
  return getDefaultOutboxStore().subscribe(listener);
}
