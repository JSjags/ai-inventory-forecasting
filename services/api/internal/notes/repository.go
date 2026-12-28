package notes

import (
	"context"
	"errors"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgtype"
)

// Repository provides tenant-scoped PostgreSQL access for notes (E08-S2, E08-S4, SECURITY.md S5).
// Every exported method takes (ctx context.Context, shopID int64, ...) as its first two parameters.
type Repository struct {
	store *db.Store
}

// NewRepository creates a notes repository backed by store.
func NewRepository(store *db.Store) *Repository {
	return &Repository{store: store}
}

// GetOrInsertPending looks up (shopID, clientRef) and inserts a new pending note if absent.
// Returns (note, created, err) so concurrent identical client_ref requests never create duplicates (TC6).
func (r *Repository) GetOrInsertPending(
	ctx context.Context,
	shopID int64,
	clientRef, noteType, rawText string,
) (sqlc.Note, bool, error) {
	existing, err := r.store.Queries().GetNoteByClientRef(ctx, sqlc.GetNoteByClientRefParams{
		ShopID:    shopID,
		ClientRef: clientRef,
	})
	if err == nil {
		return existing, false, nil
	}
	if !errors.Is(err, pgx.ErrNoRows) {
		return sqlc.Note{}, false, err
	}

	var inserted sqlc.Note
	err = r.store.WithTx(ctx, shopID, func(txCtx context.Context, _ pgx.Tx, q *sqlc.Queries, sid int64) error {
		var insErr error
		inserted, insErr = q.InsertPendingNote(txCtx, sqlc.InsertPendingNoteParams{
			ShopID:    sid,
			ClientRef: clientRef,
			NoteType:  noteType,
			RawText:   rawText,
		})
		return insErr
	})
	if err != nil {
		var pgErr *pgconn.PgError
		if errors.As(err, &pgErr) && pgErr.Code == "23505" {
			// Lost a concurrent race on (shop_id, client_ref); return the winning row.
			winner, getErr := r.store.Queries().GetNoteByClientRef(ctx, sqlc.GetNoteByClientRefParams{
				ShopID:    shopID,
				ClientRef: clientRef,
			})
			return winner, false, getErr
		}
		return sqlc.Note{}, false, err
	}
	return inserted, true, nil
}

// SaveDraft transitions a pending note to drafted with extracted_json inside WithTx.
func (r *Repository) SaveDraft(ctx context.Context, shopID, noteID int64, extractedJSON []byte) (sqlc.Note, error) {
	var saved sqlc.Note
	err := r.store.WithTx(ctx, shopID, func(txCtx context.Context, _ pgx.Tx, q *sqlc.Queries, sid int64) error {
		var updErr error
		saved, updErr = q.UpdateNoteDraftForShop(txCtx, sqlc.UpdateNoteDraftForShopParams{
			ShopID:        sid,
			NoteID:        noteID,
			ExtractedJson: extractedJSON,
		})
		return updErr
	})
	return saved, err
}

// ListProducts returns active products owned by shopID for fuzzy matching during extraction.
func (r *Repository) ListProducts(ctx context.Context, shopID int64) ([]sqlc.Product, error) {
	return r.store.Queries().ListProductsByShop(ctx, shopID)
}

// ListNotes returns recent notes for shopID, optionally filtered by status.
func (r *Repository) ListNotes(ctx context.Context, shopID int64, statusFilter pgtype.Text, limit int32) ([]sqlc.Note, error) {
	return r.store.Queries().ListNotesForShop(ctx, sqlc.ListNotesForShopParams{
		ShopID:       shopID,
		StatusFilter: statusFilter,
		PageLimit:    limit,
	})
}

// ConfirmTx runs fn inside a single DB transaction after locking the target note FOR UPDATE.
// Rejects missing/cross-shop notes with 404 and already-confirmed notes with 409 (E08-S4).
func (r *Repository) ConfirmTx(
	ctx context.Context,
	shopID, noteID int64,
	fn func(txCtx context.Context, tx pgx.Tx, q *sqlc.Queries, note sqlc.Note) error,
) error {
	return r.store.WithTx(ctx, shopID, func(txCtx context.Context, tx pgx.Tx, q *sqlc.Queries, sid int64) error {
		note, err := q.LockNoteForUpdate(txCtx, sqlc.LockNoteForUpdateParams{
			ShopID: sid,
			NoteID: noteID,
		})
		if err != nil {
			if errors.Is(err, pgx.ErrNoRows) {
				return httpx.NotFound("note_not_found", "Note not found.")
			}
			return err
		}
		if note.Status == "confirmed" {
			return httpx.Conflict("note_already_confirmed", "This note has already been confirmed.")
		}
		if note.Status == "discarded" {
			return httpx.Unprocessable("note_discarded", "Discarded notes cannot be confirmed.", nil)
		}
		return fn(txCtx, tx, q, note)
	})
}

// DiscardTx marks an unconfirmed (pending or drafted) note as discarded inside a single DB
// transaction (OPEN_QUESTIONS B24). Rejects missing/cross-shop notes with 404 and confirmed
// notes with 409 so the append-only transaction ledger is never broken.
func (r *Repository) DiscardTx(ctx context.Context, shopID, noteID int64) error {
	return r.store.WithTx(ctx, shopID, func(txCtx context.Context, _ pgx.Tx, q *sqlc.Queries, sid int64) error {
		note, err := q.LockNoteForUpdate(txCtx, sqlc.LockNoteForUpdateParams{
			ShopID: sid,
			NoteID: noteID,
		})
		if err != nil {
			if errors.Is(err, pgx.ErrNoRows) {
				return httpx.NotFound("note_not_found", "Note not found.")
			}
			return err
		}
		if note.Status == "confirmed" {
			return httpx.Conflict("note_already_confirmed", "Confirmed notes cannot be deleted because their transactions are already recorded.")
		}
		if note.Status == "discarded" {
			return nil
		}
		_, err = q.DiscardNoteForShop(txCtx, sqlc.DiscardNoteForShopParams{
			ShopID: sid,
			NoteID: noteID,
		})
		return err
	})
}
