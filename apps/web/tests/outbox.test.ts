import { describe, expect, it, vi } from "vitest";
import { ApiClientError, type NoteDraft, type NoteSubmit } from "../src/lib/api/client";
import { clearAppCaches } from "../src/lib/pwa/cache";
import {
  createMemoryOutboxAdapter,
  createOutboxStore,
  type OutboxStatus,
} from "../src/lib/pwa/outbox";
import { createOutboxFlusher } from "../src/lib/pwa/sync";

describe("OutboxStore & FIFO OutboxFlusher (E11-S4, TC6, TC8, S14)", () => {
  it("lists and flushes queued notes strictly in ascending created_at FIFO order", async () => {
    const store = createOutboxStore(createMemoryOutboxAdapter());

    // Enqueue out of chronological order to prove sorting is by created_at (then client_ref).
    await store.enqueueNote({
      client_ref: "ref-3",
      note_type: "expense",
      text: "Paid 3,000 fuel",
      created_at: "2026-12-28T10:03:00.000Z",
    });
    await store.enqueueNote({
      client_ref: "ref-1",
      note_type: "sale",
      text: "Sold 2 pack Peak milk",
      created_at: "2026-12-28T10:01:00.000Z",
    });
    await store.enqueueNote({
      client_ref: "ref-2",
      note_type: "purchase",
      text: "Bought 1 carton Indomie",
      created_at: "2026-12-28T10:02:00.000Z",
    });

    const initialList = await store.listOutboxNotes();
    expect(initialList.map((n) => n.client_ref)).toEqual([
      "ref-1",
      "ref-2",
      "ref-3",
    ]);
    expect(await store.countPendingOutbox()).toBe(3);

    const submittedOrder: string[] = [];
    const seenTransitions: Array<{ ref: string; status: OutboxStatus }> = [];

    const submitNote = vi.fn(async (body: NoteSubmit): Promise<NoteDraft> => {
      submittedOrder.push(body.client_ref);
      const current = await store.getOutboxNote(body.client_ref);
      if (current) {
        seenTransitions.push({ ref: body.client_ref, status: current.status });
      }
      const idNum = submittedOrder.length + 100;
      return {
        note_id: idNum,
        status: "drafted",
        entries: [{ item_text: body.text, quantity: 1, unit: "pack" }],
      };
    });

    const syncedRefs: string[] = [];
    const flusher = createOutboxFlusher({
      store,
      submitNote,
      isOnline: () => true,
      isAuthenticated: () => true,
      onSynced: (record) => syncedRefs.push(record.client_ref),
    });

    const result = await flusher.flush();

    expect(result).toEqual({
      attempted: 3,
      synced: 3,
      failed: 0,
      deferred: 0,
      skippedOffline: false,
      skippedUnauthenticated: false,
    });
    expect(submittedOrder).toEqual(["ref-1", "ref-2", "ref-3"]);
    expect(seenTransitions).toEqual([
      { ref: "ref-1", status: "syncing" },
      { ref: "ref-2", status: "syncing" },
      { ref: "ref-3", status: "syncing" },
    ]);
    expect(syncedRefs).toEqual(["ref-1", "ref-2", "ref-3"]);
    expect(await store.countPendingOutbox()).toBe(0);

    const finalNotes = await store.listOutboxNotes();
    expect(finalNotes.every((n) => n.status === "synced")).toBe(true);
    expect(finalNotes[0]?.note_id).toBe(101);
    expect(finalNotes[0]?.draft_entries).toHaveLength(1);
  });

  it("prevents overlapping flushes with an in-memory mutex", async () => {
    const store = createOutboxStore(createMemoryOutboxAdapter());
    await store.enqueueNote({
      client_ref: "ref-mutex",
      note_type: "sale",
      text: "Sold 1 pack sugar",
      created_at: "2026-12-28T11:00:00.000Z",
    });

    let markStarted: (() => void) | undefined;
    const firstCallStarted = new Promise<void>((resolve) => {
      markStarted = resolve;
    });
    let releaseFirstCall: (() => void) | undefined;
    const submitNote = vi.fn(
      () =>
        new Promise<NoteDraft>((resolve) => {
          markStarted?.();
          releaseFirstCall = () =>
            resolve({ note_id: 77, status: "drafted", entries: [] });
        }),
    );

    const flusher = createOutboxFlusher({
      store,
      submitNote,
      isOnline: () => true,
      isAuthenticated: () => true,
    });

    const p1 = flusher.flush();
    const p2 = flusher.flush();

    expect(flusher.isFlushing()).toBe(true);
    await firstCallStarted;
    expect(submitNote).toHaveBeenCalledTimes(1);

    releaseFirstCall?.();
    const [r1, r2] = await Promise.all([p1, p2]);

    expect(r1.synced).toBe(1);
    expect(r2).toEqual(r1);
    expect(submitNote).toHaveBeenCalledTimes(1);
    expect(flusher.isFlushing()).toBe(false);
  });

  it("marks 503 ml_unavailable and 4xx validation errors as failed without dropping the note", async () => {
    const store = createOutboxStore(createMemoryOutboxAdapter());
    await store.enqueueNote({
      client_ref: "ref-503",
      note_type: "sale",
      text: "Sold 4 pack Peak milk",
      created_at: "2026-12-28T12:00:00.000Z",
    });
    await store.enqueueNote({
      client_ref: "ref-422",
      note_type: "sale",
      text: "Bad note",
      created_at: "2026-12-28T12:01:00.000Z",
    });

    const submitNote = vi.fn(async (body: NoteSubmit): Promise<NoteDraft> => {
      if (body.client_ref === "ref-503") {
        throw new ApiClientError({
          status: 503,
          code: "ml_unavailable",
          message: "Extraction service is temporarily unavailable.",
          details: { note_id: 505 },
        });
      }
      throw new ApiClientError({
        status: 422,
        code: "invalid_note",
        message: "Note text is too short.",
      });
    });

    const flusher = createOutboxFlusher({
      store,
      submitNote,
      isOnline: () => true,
      isAuthenticated: () => true,
    });

    const result = await flusher.flush();

    expect(result.failed).toBe(2);
    expect(result.synced).toBe(0);

    const rec503 = await store.getOutboxNote("ref-503");
    expect(rec503).toMatchObject({
      client_ref: "ref-503",
      status: "failed",
      note_id: 505,
      error_code: "ml_unavailable",
      error_message: "Extraction service is temporarily unavailable.",
    });

    const rec422 = await store.getOutboxNote("ref-422");
    expect(rec422).toMatchObject({
      client_ref: "ref-422",
      status: "failed",
      error_code: "invalid_note",
      error_message: "Note text is too short.",
    });
  });

  it("re-queues with the exact same client_ref on network failure and preserves FIFO order (TC6/TC8)", async () => {
    const store = createOutboxStore(createMemoryOutboxAdapter());
    await store.enqueueNote({
      client_ref: "same-uuid-1",
      note_type: "sale",
      text: "Sold 3 tins Milo",
      created_at: "2026-12-28T13:00:00.000Z",
    });
    await store.enqueueNote({
      client_ref: "same-uuid-2",
      note_type: "sale",
      text: "Sold 2 bags Rice",
      created_at: "2026-12-28T13:01:00.000Z",
    });

    let failFirstAttempt = true;
    const seenClientRefs: string[] = [];

    const submitNote = vi.fn(async (body: NoteSubmit): Promise<NoteDraft> => {
      seenClientRefs.push(body.client_ref);
      if (failFirstAttempt) {
        failFirstAttempt = false;
        throw new TypeError("Failed to fetch");
      }
      return {
        note_id: body.client_ref === "same-uuid-1" ? 901 : 902,
        status: "drafted",
        entries: [],
      };
    });

    const flusher = createOutboxFlusher({
      store,
      submitNote,
      isOnline: () => true,
      isAuthenticated: () => true,
    });

    // First flush hits network drop on item 1 -> re-queues item 1 and halts item 2 (FIFO preserved).
    const firstResult = await flusher.flush();
    expect(firstResult.deferred).toBe(1);
    expect(firstResult.synced).toBe(0);
    expect(seenClientRefs).toEqual(["same-uuid-1"]);

    const afterDrop = await store.listOutboxNotes();
    expect(afterDrop.map((n) => ({ ref: n.client_ref, status: n.status }))).toEqual([
      { ref: "same-uuid-1", status: "queued" },
      { ref: "same-uuid-2", status: "queued" },
    ]);

    // Second flush succeeds with identical client_ref values in FIFO order.
    const secondResult = await flusher.flush();
    expect(secondResult.synced).toBe(2);
    expect(seenClientRefs).toEqual(["same-uuid-1", "same-uuid-1", "same-uuid-2"]);
  });

  it("wipes all outbox records on clearOutbox and via clearAppCaches on logout (SECURITY S14)", async () => {
    const store = createOutboxStore(createMemoryOutboxAdapter());
    await store.enqueueNote({
      client_ref: "logout-ref-1",
      note_type: "sale",
      text: "Sold 5 pack Peak milk",
      created_at: "2026-12-28T14:00:00.000Z",
    });
    await store.enqueueNote({
      client_ref: "logout-ref-2",
      note_type: "expense",
      text: "Paid 2,000 transport",
      created_at: "2026-12-28T14:01:00.000Z",
    });

    expect(await store.listOutboxNotes()).toHaveLength(2);

    const mockCacheDelete = vi.fn(async () => true);
    const mockCacheStorage = {
      keys: vi.fn(async () => ["stock-advisor-api-readonly-v1"]),
      delete: mockCacheDelete,
    } as unknown as CacheStorage;

    const deletedBuckets = await clearAppCaches({
      cacheStorage: mockCacheStorage,
      clearOutboxImpl: () => store.clearOutbox(),
    });

    expect(deletedBuckets).toEqual(["stock-advisor-api-readonly-v1"]);
    expect(await store.listOutboxNotes()).toEqual([]);
    expect(await store.countPendingOutbox()).toBe(0);
  });
});
