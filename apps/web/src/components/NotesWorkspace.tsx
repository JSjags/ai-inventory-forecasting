"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  apiClient,
  type ConfirmResult,
  type DraftEntry,
  type NoteSummary,
  type Product,
  type Recommendation,
} from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
import { formatQuantity, formatShortDate } from "@/lib/format";
import { revalidateAllAppData } from "@/lib/query/revalidate";
import {
  buildPurchasePrefillText,
  formatNoteTypeLabel,
  NOTE_MAX_LENGTH,
  parseMlUnavailableError,
  type InsufficientStockDetails,
  type NoteType,
} from "@/lib/notes/helpers";
import { createClientRef, type OutboxNoteRecord } from "@/lib/pwa/outbox";
import { isNetworkError } from "@/lib/pwa/sync";
import { AlertBanner } from "./AlertBanner";
import { useAuth } from "./AuthProvider";
import { ConfirmModal } from "./ConfirmModal";
import { NotesQueueSkeleton } from "./Skeletons";
import { useOnlineStatus } from "./NetworkStatusBadge";
import { NoteConfirmCard } from "./NoteConfirmCard";
import { useOutboxSync } from "./OutboxProvider";
import { StockAdjustmentModal } from "./StockAdjustmentModal";

const NOTE_TYPE_OPTIONS: {
  value: NoteType;
  label: string;
  placeholder: string;
}[] = [
  {
    value: "sale",
    label: "Sale",
    placeholder: 'Example: "I don sell 4 pack Peak milk, 2,500 each"',
  },
  {
    value: "purchase",
    label: "Purchase",
    placeholder: 'Example: "Bought 2 cartons indomie 24k"',
  },
  {
    value: "expense",
    label: "Expense",
    placeholder: 'Example: "Paid 5,000 for generator fuel"',
  },
];

interface ActiveReview {
  key: string;
  noteId: number | null;
  clientRef?: string;
  noteType: NoteType;
  noteText: string;
  entries: DraftEntry[];
  mode: "confirm" | "manual";
  mlUnavailableMessage?: string | null;
}

interface ConfirmationSuccessBanner {
  stock: Array<{
    productId: number;
    productName: string;
    stockOnHand: number;
    unit: string;
  }>;
  recommendations: Recommendation[];
}

interface NeedsConfirmationItem {
  key: string;
  noteId: number | null;
  clientRef: string;
  noteType: NoteType;
  text: string;
  status: "drafted" | "pending";
  createdAt: string;
  entries: DraftEntry[];
}

export function NotesWorkspace() {
  const { status: authStatus, isAuthenticated } = useAuth();
  const isOnline = useOnlineStatus();
  const queryClient = useQueryClient();
  const outbox = useOutboxSync();
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const reviewAnchorRef = useRef<HTMLDivElement | null>(null);
  const reviewSeqRef = useRef<number>(0);

  const [noteType, setNoteType] = useState<NoteType>("sale");
  const [text, setText] = useState<string>("");
  const [submitting, setSubmitting] = useState(false);
  const [composerError, setComposerError] = useState<string | null>(null);
  const [composerNotice, setComposerNotice] = useState<{
    variant: "info" | "warning" | "success";
    title?: string;
    message: string;
  } | null>(null);

  const [activeReview, setActiveReview] = useState<ActiveReview | null>(null);
  const [scrollReviewTick, setScrollReviewTick] = useState(0);
  const [confirmSuccess, setConfirmSuccess] =
    useState<ConfirmationSuccessBanner | null>(null);
  const [adjustingProduct, setAdjustingProduct] = useState<Product | null>(
    null,
  );
  const [deletingKey, setDeletingKey] = useState<string | null>(null);
  const [pendingDeleteDraft, setPendingDeleteDraft] =
    useState<NeedsConfirmationItem | null>(null);
  const [pendingDiscardOutbox, setPendingDiscardOutbox] =
    useState<OutboxNoteRecord | null>(null);

  const productsQuery = useQuery({
    queryKey: ["products"],
    queryFn: ({ signal }) => apiClient.listProducts(signal),
    enabled: isAuthenticated,
  });

  const draftedNotesQuery = useQuery({
    queryKey: ["notes", "drafted"],
    queryFn: ({ signal }) =>
      apiClient.listNotes({ status: "drafted", limit: 50 }, signal),
    enabled: isAuthenticated,
  });

  const pendingNotesQuery = useQuery({
    queryKey: ["notes", "pending"],
    queryFn: ({ signal }) =>
      apiClient.listNotes({ status: "pending", limit: 50 }, signal),
    enabled: isAuthenticated,
  });

  const products = useMemo(
    () => productsQuery.data ?? [],
    [productsQuery.data],
  );

  const productById = useMemo(() => {
    const map = new Map<number, Product>();
    for (const product of products) {
      if (product.product_id !== undefined) {
        map.set(product.product_id, product);
      }
    }
    return map;
  }, [products]);

  const waitingOutboxItems = useMemo(
    () =>
      outbox.records.filter(
        (record) =>
          record.status === "queued" ||
          record.status === "syncing" ||
          record.status === "failed",
      ),
    [outbox.records],
  );

  const needsConfirmationItems = useMemo<NeedsConfirmationItem[]>(() => {
    const seenClientRefs = new Set<string>();
    const seenNoteIds = new Set<number>();
    const merged: NeedsConfirmationItem[] = [];

    const addServerNote = (note: NoteSummary) => {
      if (note.status !== "drafted" && note.status !== "pending") {
        return;
      }
      if (seenNoteIds.has(note.note_id) || seenClientRefs.has(note.client_ref)) {
        return;
      }
      seenNoteIds.add(note.note_id);
      seenClientRefs.add(note.client_ref);
      merged.push({
        key: `srv-${String(note.note_id)}`,
        noteId: note.note_id,
        clientRef: note.client_ref,
        noteType: note.note_type,
        text: note.text,
        status: note.status,
        createdAt: note.created_at,
        entries: note.entries ?? [],
      });
    };

    for (const note of draftedNotesQuery.data ?? []) {
      addServerNote(note);
    }
    for (const note of pendingNotesQuery.data ?? []) {
      addServerNote(note);
    }

    // Include locally synced outbox drafts if the server list hasn't refetched yet.
    for (const record of outbox.records) {
      if (record.status !== "synced") {
        continue;
      }
      if (
        seenClientRefs.has(record.client_ref) ||
        (record.note_id !== undefined && seenNoteIds.has(record.note_id))
      ) {
        continue;
      }
      seenClientRefs.add(record.client_ref);
      if (record.note_id !== undefined) {
        seenNoteIds.add(record.note_id);
      }
      merged.push({
        key: `local-${record.client_ref}`,
        noteId: record.note_id ?? null,
        clientRef: record.client_ref,
        noteType: record.note_type,
        text: record.text,
        status: "drafted",
        createdAt: record.created_at,
        entries: record.draft_entries ?? [],
      });
    }

    merged.sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt));
    return merged;
  }, [draftedNotesQuery.data, outbox.records, pendingNotesQuery.data]);

  const activePlaceholder =
    NOTE_TYPE_OPTIONS.find((opt) => opt.value === noteType)?.placeholder ??
    'Example: "I don sell 4 pack Peak milk, 2,500 each"';

  async function lookupPendingNoteIdByClientRef(
    clientRef: string,
  ): Promise<number | null> {
    try {
      const pending = await apiClient.listNotes({
        status: "pending",
        limit: 50,
      });
      const found = pending.find((n) => n.client_ref === clientRef);
      return found ? found.note_id : null;
    } catch {
      return null;
    }
  }

  async function handleSubmitNote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setComposerError(null);
    setComposerNotice(null);
    setConfirmSuccess(null);

    const trimmed = text.trim();
    if (trimmed.length === 0) {
      setComposerError("Type a short note about what happened in your shop.");
      return;
    }
    if (trimmed.length > NOTE_MAX_LENGTH) {
      setComposerError(
        `Notes must be ${String(NOTE_MAX_LENGTH)} characters or fewer.`,
      );
      return;
    }

    const clientRef = createClientRef();

    // Offline path: immediately persist to IndexedDB outbox with a UUID client_ref.
    // Clear the composer immediately so rapid back-to-back offline notes are never wiped by async Background Sync registration.
    if (!isOnline) {
      setText("");
      try {
        await outbox.enqueue({
          client_ref: clientRef,
          note_type: noteType,
          text: trimmed,
        });
        setComposerNotice({
          variant: "warning",
          title: "Saved offline — waiting to sync",
          message:
            "Your note is safely stored on this device and will sync in order once signal returns.",
        });
      } catch (err) {
        setText(trimmed);
        setComposerError(formatApiError(err));
      }
      return;
    }

    setSubmitting(true);
    try {
      const draft = await apiClient.submitNote({
        client_ref: clientRef,
        note_type: noteType,
        text: trimmed,
      });

      setText("");
      setActiveReview({
        key: `draft-${clientRef}-${String(draft.note_id ?? "new")}`,
        noteId: draft.note_id ?? null,
        clientRef,
        noteType,
        noteText: trimmed,
        entries: draft.entries ?? [],
        mode: "confirm",
      });
      void revalidateAllAppData(queryClient);
    } catch (error) {
      const mlErr = parseMlUnavailableError(error);
      if (mlErr) {
        // TC9: ML service unavailable (503) — open manual entry form with original note text.
        const resolvedId =
          mlErr.note_id ?? (await lookupPendingNoteIdByClientRef(clientRef));
        setText("");
        setActiveReview({
          key: `manual-${clientRef}-${String(resolvedId ?? "pending")}`,
          noteId: resolvedId,
          clientRef,
          noteType,
          noteText: trimmed,
          entries: [],
          mode: "manual",
          mlUnavailableMessage: mlErr.message,
        });
        void revalidateAllAppData(queryClient);
        return;
      }

      if (isNetworkError(error)) {
        // TC6: Network dropped mid-request — queue with the EXACT same client_ref so retry creates zero duplicates.
        await outbox.enqueue({
          client_ref: clientRef,
          note_type: noteType,
          text: trimmed,
        });
        setText("");
        setComposerNotice({
          variant: "warning",
          title: "Saved offline — waiting to sync",
          message:
            "Signal dropped while sending. We saved your note with the same reference so it will sync once without duplicating.",
        });
        return;
      }

      setComposerError(formatApiError(error));
    } finally {
      setSubmitting(false);
    }
  }

  function handleConfirmed(
    result: ConfirmResult,
    meta: { noteId: number; clientRef?: string },
  ) {
    const stockSummary = (result.stock ?? [])
      .filter((s) => s.product_id !== undefined)
      .map((s) => {
        const pid = s.product_id!;
        const product = productById.get(pid);
        return {
          productId: pid,
          productName: product?.name ?? `Product #${String(pid)}`,
          stockOnHand: s.stock_on_hand ?? 0,
          unit: product?.unit ?? "unit",
        };
      });

    const recs: Recommendation[] = [];
    if (result.recommendations && result.recommendations.length > 0) {
      recs.push(...result.recommendations);
    } else if (result.recommendation) {
      recs.push(result.recommendation);
    }

    setConfirmSuccess({
      stock: stockSummary,
      recommendations: recs,
    });
    setActiveReview(null);
    setComposerNotice(null);
    void outbox.markConfirmedOutboxNote({
      clientRef: meta.clientRef,
      noteId: meta.noteId,
    });
  }

  function handleRecordMissingPurchase(details: InsufficientStockDetails) {
    setNoteType("purchase");
    setText(buildPurchasePrefillText(details));
    setActiveReview(null);
    setComposerNotice({
      variant: "info",
      title: "Record the missing purchase first",
      message:
        "We switched the form to Purchase and pre-filled it for you. Your sale draft stays in Needs confirmation below so you can confirm it right after.",
    });
    composerRef.current?.focus();
    composerRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  useEffect(() => {
    if (!activeReview) {
      return;
    }
    const frameId = window.requestAnimationFrame(() => {
      reviewAnchorRef.current?.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
    });
    return () => window.cancelAnimationFrame(frameId);
  }, [activeReview, scrollReviewTick]);

  function handleOpenNeedsConfirmationItem(item: NeedsConfirmationItem) {
    const isAlreadyOpen =
      activeReview !== null &&
      ((item.noteId !== null && activeReview.noteId === item.noteId) ||
        activeReview.clientRef === item.clientRef);
    if (isAlreadyOpen) {
      setScrollReviewTick((t) => t + 1);
      return;
    }
    reviewSeqRef.current += 1;
    setConfirmSuccess(null);
    setComposerError(null);
    setActiveReview({
      key: `review-${item.key}-${String(reviewSeqRef.current)}`,
      noteId: item.noteId,
      clientRef: item.clientRef,
      noteType: item.noteType,
      noteText: item.text,
      entries: item.entries,
      mode: item.status === "pending" ? "manual" : "confirm",
    });
  }

  async function handleDeleteNeedsConfirmationItem(
    item: NeedsConfirmationItem,
  ) {
    setComposerError(null);
    setDeletingKey(item.key);
    try {
      if (item.noteId !== null) {
        await apiClient.discardNote(item.noteId);
      }
      await outbox.discardOutboxNote(item.clientRef);
      if (
        activeReview !== null &&
        ((item.noteId !== null && activeReview.noteId === item.noteId) ||
          activeReview.clientRef === item.clientRef)
      ) {
        setActiveReview(null);
      }
      await revalidateAllAppData(queryClient);
    } catch (error) {
      setComposerError(formatApiError(error));
    } finally {
      setDeletingKey(null);
    }
  }

  async function handleOpenFailedManualEntry(record: OutboxNoteRecord) {
    reviewSeqRef.current += 1;
    setConfirmSuccess(null);
    setComposerError(null);
    const resolvedId =
      record.note_id ?? (await lookupPendingNoteIdByClientRef(record.client_ref));
    setActiveReview({
      key: `manual-outbox-${record.client_ref}-${String(reviewSeqRef.current)}`,
      noteId: resolvedId,
      clientRef: record.client_ref,
      noteType: record.note_type,
      noteText: record.text,
      entries: [],
      mode: "manual",
      mlUnavailableMessage: record.error_message,
    });
  }

  async function handleEditFailedOutboxItem(record: OutboxNoteRecord) {
    setNoteType(record.note_type);
    setText(record.text);
    setComposerError(null);
    setComposerNotice({
      variant: "info",
      message:
        "Loaded the note back into the editor. Update it and submit again.",
    });
    await outbox.discardOutboxNote(record.client_ref);
    composerRef.current?.focus();
  }

  if (authStatus === "loading") {
    return (
      <div className="page-stack">
        <div className="page-header">
          <div>
            <h1>Record a Note</h1>
            <p className="page-subtitle">
              Type a sale, purchase, or expense in English or Pidgin. Works
              offline and syncs in order when signal returns.
            </p>
          </div>
        </div>
        <section className="card form-stack">
          <NotesQueueSkeleton />
        </section>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="page-stack">
        <div className="page-header">
          <div>
            <h1>Record a Note</h1>
            <p className="page-subtitle">
              Type a sale, purchase, or expense in English or Pidgin. Works
              offline and syncs in order when signal returns.
            </p>
          </div>
        </div>

        <section
          className="card page-stack"
          aria-labelledby="notes-auth-heading"
        >
          <div className="card-header" style={{ marginBottom: 0 }}>
            <h2 id="notes-auth-heading">Sign in to record notes</h2>
            <span className="badge badge--warning">
              <span aria-hidden="true">!</span>
              <span>Signed out</span>
            </span>
          </div>
          <p className="text-muted">
            Sign in or create a shop account to record sales, purchases, and
            expenses and keep your stock up to date.
          </p>
          <div className="btn-row">
            <Link href="/login" className="btn btn--primary">
              Sign in
            </Link>
            <Link href="/register" className="btn btn--secondary">
              Create account
            </Link>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <h1>Record a Note</h1>
          <p className="page-subtitle">
            Type a sale, purchase, or expense in your own words. Check the
            extracted draft and confirm to update stock.
          </p>
        </div>
        {outbox.pendingCount > 0 ? (
          <span className="badge badge--warning tabular-nums">
            <span aria-hidden="true">◷</span>
            <span>Waiting to sync ({outbox.pendingCount})</span>
          </span>
        ) : null}
      </div>

      {confirmSuccess ? (
        <section
          className="card form-stack confirm-success-card"
          role="status"
          aria-live="polite"
        >
          <div className="card-header" style={{ marginBottom: 0 }}>
            <h2 className="confirm-success-heading">
              <span aria-hidden="true">✓</span>
              <span>Saved &amp; stock updated</span>
            </h2>
            <button
              type="button"
              className="btn btn--secondary btn--compact"
              onClick={() => setConfirmSuccess(null)}
            >
              Dismiss
            </button>
          </div>

          {confirmSuccess.stock.length > 0 ? (
            <div className="chip-list" aria-label="Updated stock levels">
              {confirmSuccess.stock.map((item) => (
                <span
                  key={item.productId}
                  className={
                    item.stockOnHand <= 0
                      ? "badge badge--danger tabular-nums"
                      : "badge badge--success tabular-nums"
                  }
                >
                  <span aria-hidden="true">
                    {item.stockOnHand <= 0 ? "!" : "✓"}
                  </span>
                  <span>
                    {item.productName}:{" "}
                    {formatQuantity(item.stockOnHand, item.unit)}
                  </span>
                </span>
              ))}
            </div>
          ) : (
            <p className="text-muted">Expense recorded in your ledger.</p>
          )}

          {confirmSuccess.recommendations.map((rec, idx) => (
            <AlertBanner
              key={String(rec.recommendation_id ?? idx)}
              variant="warning"
              title="Restock advice triggered"
            >
              <span>
                {rec.message || "Time to restock this product."}{" "}
                {rec.limited_history ? (
                  <span className="badge badge--info badge--compact">
                    Limited history
                  </span>
                ) : null}
              </span>
            </AlertBanner>
          ))}
        </section>
      ) : null}

      {activeReview ? (
        <div ref={reviewAnchorRef} className="review-anchor">
          <NoteConfirmCard
            key={activeReview.key}
            noteId={activeReview.noteId}
            clientRef={activeReview.clientRef}
            noteType={activeReview.noteType}
            noteText={activeReview.noteText}
            initialEntries={activeReview.entries}
            mode={activeReview.mode}
            mlUnavailableMessage={activeReview.mlUnavailableMessage}
            products={products}
            onConfirmed={handleConfirmed}
            onCancel={() => setActiveReview(null)}
            onRecordMissingPurchase={handleRecordMissingPurchase}
            onAdjustStock={(product) => setAdjustingProduct(product)}
          />
        </div>
      ) : null}

      <section className="card form-stack" aria-labelledby="note-entry-heading">
        <div className="card-header" style={{ marginBottom: 0 }}>
          <h2 id="note-entry-heading">New Note</h2>
          {!isOnline ? (
            <span className="badge badge--warning">
              <span aria-hidden="true">!</span>
              <span>Offline mode — will queue</span>
            </span>
          ) : null}
        </div>

        {composerError ? (
          <AlertBanner variant="danger">{composerError}</AlertBanner>
        ) : null}

        {composerNotice ? (
          <AlertBanner
            variant={composerNotice.variant}
            title={composerNotice.title}
          >
            {composerNotice.message}
          </AlertBanner>
        ) : null}

        <form className="form-stack" onSubmit={handleSubmitNote} noValidate>
          <div className="field">
            <span className="field-label">Note type</span>
            <div className="segment-group" role="group" aria-label="Note type">
              {NOTE_TYPE_OPTIONS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className="segment-btn"
                  aria-pressed={noteType === option.value}
                  onClick={() => {
                    setNoteType(option.value);
                    setComposerError(null);
                  }}
                  disabled={submitting}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <div className="field-label-row">
              <label htmlFor="note-text" className="field-label">
                Write in your own words
              </label>
              <span
                className="field-hint tabular-nums"
                aria-live="polite"
              >
                {text.length} / {NOTE_MAX_LENGTH.toLocaleString("en-NG")}
              </span>
            </div>
            <textarea
              ref={composerRef}
              id="note-text"
              className="textarea"
              placeholder={activePlaceholder}
              maxLength={NOTE_MAX_LENGTH}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                setComposerError(null);
              }}
              disabled={submitting}
              required
            />
            <span className="field-hint">
              Works in English or Nigerian Pidgin. You can list more than one
              item in a single note.
            </span>
          </div>

          <div className="btn-row">
            <button
              type="submit"
              className="btn btn--primary"
              disabled={submitting || text.trim().length === 0}
            >
              {submitting
                ? "Reading note..."
                : isOnline
                  ? "Extract & Check"
                  : "Save offline"}
            </button>
            {text.length > 0 ? (
              <button
                type="button"
                className="btn btn--secondary"
                onClick={() => {
                  setText("");
                  setComposerError(null);
                }}
                disabled={submitting}
              >
                Clear
              </button>
            ) : null}
          </div>
        </form>
      </section>

      {waitingOutboxItems.length > 0 ? (
        <section
          id="outbox-queue"
          className="card form-stack"
          aria-labelledby="outbox-queue-heading"
        >
          <div className="card-header" style={{ marginBottom: 0 }}>
            <div className="confirm-header-title">
              <h2 id="outbox-queue-heading">Waiting to sync</h2>
              <span className="badge badge--warning tabular-nums">
                <span aria-hidden="true">◷</span>
                <span>{waitingOutboxItems.length}</span>
              </span>
            </div>
            {isOnline && outbox.pendingCount > 0 ? (
              <button
                type="button"
                className="btn btn--secondary btn--compact"
                onClick={() => void outbox.flushNow()}
                disabled={outbox.isFlushing}
              >
                {outbox.isFlushing ? "Syncing..." : "Sync now"}
              </button>
            ) : null}
          </div>

          <p className="field-hint">
            Offline notes are sent one at a time in the order you wrote them.
            Nothing is deleted until the server saves it.
          </p>

          <ul className="queue-list">
            {waitingOutboxItems.map((record) => {
              const isMlUnavailable =
                record.status === "failed" &&
                record.error_code === "ml_unavailable";

              return (
                <li key={record.client_ref} className="queue-item">
                  <div className="queue-item-top">
                    <div className="confirm-header-title">
                      <span className="badge badge--info">
                        <span>{formatNoteTypeLabel(record.note_type)}</span>
                      </span>
                      {record.status === "syncing" ? (
                        <span className="badge badge--info">
                          <span aria-hidden="true">↻</span>
                          <span>Syncing...</span>
                        </span>
                      ) : record.status === "failed" ? (
                        <span className="badge badge--danger">
                          <span aria-hidden="true">!</span>
                          <span>Needs attention</span>
                        </span>
                      ) : (
                        <span className="badge badge--warning">
                          <span aria-hidden="true">◷</span>
                          <span>Waiting to sync</span>
                        </span>
                      )}
                    </div>
                    <span className="field-hint tabular-nums">
                      {formatShortDate(record.created_at)}
                    </span>
                  </div>

                  <p className="queue-item-text">{record.text}</p>

                  {record.status === "failed" && record.error_message ? (
                    <AlertBanner variant="danger">
                      {record.error_message}
                    </AlertBanner>
                  ) : null}

                  <div className="btn-row">
                    {isMlUnavailable ? (
                      <button
                        type="button"
                        className="btn btn--primary btn--compact"
                        onClick={() => void handleOpenFailedManualEntry(record)}
                      >
                        Enter manually
                      </button>
                    ) : null}
                    {record.status === "failed" ? (
                      <>
                        <button
                          type="button"
                          className="btn btn--secondary btn--compact"
                          onClick={() => void outbox.retryFailed(record.client_ref)}
                          disabled={!isOnline || outbox.isFlushing}
                        >
                          Retry
                        </button>
                        <button
                          type="button"
                          className="btn btn--secondary btn--compact"
                          onClick={() => void handleEditFailedOutboxItem(record)}
                        >
                          Edit
                        </button>
                      </>
                    ) : null}
                    {record.status !== "syncing" ? (
                      <button
                        type="button"
                        className="btn btn--danger btn--compact"
                        onClick={() => setPendingDiscardOutbox(record)}
                      >
                        Discard
                      </button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}

      <section
        id="needs-confirmation"
        className="card form-stack"
        aria-labelledby="needs-confirmation-heading"
      >
        <div className="card-header" style={{ marginBottom: 0 }}>
          <div className="confirm-header-title">
            <h2 id="needs-confirmation-heading">Needs confirmation</h2>
            <span className="badge badge--info tabular-nums">
              <span aria-hidden="true">i</span>
              <span>{needsConfirmationItems.length}</span>
            </span>
          </div>
          <button
            type="button"
            className="btn btn--secondary btn--compact"
            onClick={() => {
              void draftedNotesQuery.refetch();
              void pendingNotesQuery.refetch();
            }}
            disabled={
              draftedNotesQuery.isFetching || pendingNotesQuery.isFetching
            }
          >
            Refresh
          </button>
        </div>

        {draftedNotesQuery.isError || pendingNotesQuery.isError ? (
          <AlertBanner variant="danger">
            {formatApiError(draftedNotesQuery.error ?? pendingNotesQuery.error)}
          </AlertBanner>
        ) : null}

        {draftedNotesQuery.isLoading && needsConfirmationItems.length === 0 ? (
          <NotesQueueSkeleton />
        ) : needsConfirmationItems.length === 0 ? (
          <p className="text-muted">
            All caught up. Synced notes and unconfirmed drafts will appear here
            until you confirm them.
          </p>
        ) : (
          <ul className="queue-list">
            {needsConfirmationItems.map((item) => {
              const isOpen =
                activeReview !== null &&
                ((item.noteId !== null && activeReview.noteId === item.noteId) ||
                  activeReview.clientRef === item.clientRef);
              const hasChecks = item.entries.some(
                (entry) => (entry.needs_check?.length ?? 0) > 0,
              );

              return (
                <li key={item.key} className="queue-item">
                  <div className="queue-item-top">
                    <div className="confirm-header-title">
                      <span className="badge badge--info">
                        <span>{formatNoteTypeLabel(item.noteType)}</span>
                      </span>
                      {item.status === "pending" ? (
                        <span className="badge badge--warning">
                          <span aria-hidden="true">!</span>
                          <span>Manual entry needed</span>
                        </span>
                      ) : hasChecks ? (
                        <span className="badge badge--warning">
                          <span aria-hidden="true">!</span>
                          <span>Needs check</span>
                        </span>
                      ) : (
                        <span className="badge badge--success">
                          <span aria-hidden="true">✓</span>
                          <span>Draft ready</span>
                        </span>
                      )}
                    </div>
                    <span className="field-hint tabular-nums">
                      {formatShortDate(item.createdAt)}
                    </span>
                  </div>

                  <p className="queue-item-text">{item.text}</p>

                  <div className="queue-item-footer">
                    <span className="field-hint tabular-nums">
                      {item.status === "pending"
                        ? "Automatic reading did not finish — enter manually"
                        : `${String(item.entries.length)} ${item.entries.length === 1 ? "item" : "items"} extracted`}
                    </span>

                    <div className="btn-row">
                      <button
                        type="button"
                        className="btn btn--danger btn--compact"
                        onClick={() => setPendingDeleteDraft(item)}
                        disabled={
                          deletingKey !== null ||
                          (item.noteId !== null && !isOnline)
                        }
                        aria-label={`Delete note ${item.text}`}
                      >
                        {deletingKey === item.key ? "Deleting..." : "Delete"}
                      </button>

                      <button
                        type="button"
                        className={
                          isOpen
                            ? "btn btn--secondary btn--compact"
                            : "btn btn--primary btn--compact"
                        }
                        onClick={() => handleOpenNeedsConfirmationItem(item)}
                        disabled={deletingKey === item.key}
                      >
                        {isOpen
                          ? "Open above"
                          : item.status === "pending"
                            ? "Enter manually"
                            : "Review & confirm"}
                      </button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {adjustingProduct !== null ? (
        <StockAdjustmentModal
          key={`note-adjust-${String(adjustingProduct.product_id ?? "unknown")}`}
          product={adjustingProduct}
          onClose={() => setAdjustingProduct(null)}
          onAdjusted={(updated) => {
            setAdjustingProduct(null);
            setComposerNotice({
              variant: "success",
              title: "Stock count updated",
              message: `${updated.name ?? "Product"} stock is now ${formatQuantity(updated.stock_on_hand ?? 0, updated.unit)}. You can confirm your sale now.`,
            });
          }}
        />
      ) : null}
      <ConfirmModal
        open={pendingDeleteDraft !== null}
        title="Delete unconfirmed note?"
        description="This note has not updated your stock yet. Deleting it will permanently remove it from your Needs confirmation queue."
        detail={pendingDeleteDraft?.text ?? null}
        confirmLabel="Delete note"
        confirmPendingLabel="Deleting..."
        variant="danger"
        isPending={
          pendingDeleteDraft !== null && deletingKey === pendingDeleteDraft.key
        }
        onCancel={() => setPendingDeleteDraft(null)}
        onConfirm={() => {
          if (!pendingDeleteDraft) {
            return;
          }
          const target = pendingDeleteDraft;
          void handleDeleteNeedsConfirmationItem(target).finally(() => {
            setPendingDeleteDraft(null);
          });
        }}
      />

      <ConfirmModal
        open={pendingDiscardOutbox !== null}
        title="Discard offline note?"
        description="This note is saved only on this device and has not synced to your shop yet. Discarding it cannot be undone."
        detail={pendingDiscardOutbox?.text ?? null}
        confirmLabel="Discard note"
        confirmPendingLabel="Discarding..."
        variant="danger"
        onCancel={() => setPendingDiscardOutbox(null)}
        onConfirm={() => {
          if (!pendingDiscardOutbox) {
            return;
          }
          const ref = pendingDiscardOutbox.client_ref;
          setPendingDiscardOutbox(null);
          void outbox.discardOutboxNote(ref);
        }}
      />
    </div>
  );
}
