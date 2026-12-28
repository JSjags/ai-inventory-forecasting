package notes

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/notes/parse"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/mlclient"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/stock"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgtype"
	"github.com/shopspring/decimal"
)

const maxNoteTextChars = 1000

// RestockEvaluator is the E10 post-sale hook called after committing a sale note (E08-S4, TR12).
type RestockEvaluator interface {
	EvaluateProduct(ctx context.Context, shopID, productID int64, trigger string) (*restock.RecommendationResponse, error)
}

// SubmitInput matches components.schemas.NoteSubmit in docs/api/openapi.api.yaml.
type SubmitInput struct {
	ClientRef string `json:"client_ref"`
	NoteType  string `json:"note_type"`
	Text      string `json:"text"`
}

// NoteDraftResponse matches components.schemas.NoteDraft in docs/api/openapi.api.yaml.
type NoteDraftResponse struct {
	NoteID  int64              `json:"note_id"`
	Status  string             `json:"status"`
	Entries []parse.DraftEntry `json:"entries"`
}

// NoteSummaryResponse matches components.schemas.NoteSummary in docs/api/openapi.api.yaml.
type NoteSummaryResponse struct {
	NoteID    int64              `json:"note_id"`
	ClientRef string             `json:"client_ref"`
	NoteType  string             `json:"note_type"`
	Text      string             `json:"text"`
	Status    string             `json:"status"`
	CreatedAt string             `json:"created_at"`
	Entries   []parse.DraftEntry `json:"entries"`
}

// ConfirmEntryInput represents one confirmed draft entry sent to POST /api/v1/notes/{id}/confirm.
type ConfirmEntryInput struct {
	ProductID  *int64           `json:"product_id,omitempty"`
	ItemText   string           `json:"item_text,omitempty"`
	Quantity   *decimal.Decimal `json:"quantity,omitempty"`
	Unit       string           `json:"unit,omitempty"`
	UnitPrice  *decimal.Decimal `json:"unit_price,omitempty"`
	Amount     *decimal.Decimal `json:"amount,omitempty"`
	NeedsCheck []string         `json:"needs_check,omitempty"`
}

// ConfirmInput matches components.schemas.NoteConfirm in docs/api/openapi.api.yaml.
type ConfirmInput struct {
	Entries []ConfirmEntryInput `json:"entries"`
}

// StockBalanceResponse matches ConfirmResult.stock items in docs/api/openapi.api.yaml.
type StockBalanceResponse struct {
	ProductID   int64   `json:"product_id"`
	StockOnHand float64 `json:"stock_on_hand"`
}

// ConfirmResultResponse matches components.schemas.ConfirmResult in docs/api/openapi.api.yaml.
type ConfirmResultResponse struct {
	Stock           []StockBalanceResponse           `json:"stock"`
	Recommendation  *restock.RecommendationResponse  `json:"recommendation,omitempty"`
	Recommendations []restock.RecommendationResponse `json:"recommendations,omitempty"`
}

// Service implements FR3/FR4/FR5/FR6 note submission, extraction, and confirmation (E08-S2, E08-S4).
type Service struct {
	repo           *Repository
	ml             mlclient.Client
	restock        RestockEvaluator
	fuzzyThreshold float64
	logger         *slog.Logger
	now            func() time.Time
}

// NewService constructs a notes Service.
func NewService(
	repo *Repository,
	ml mlclient.Client,
	restockEval RestockEvaluator,
	fuzzyThreshold float64,
	logger *slog.Logger,
) *Service {
	if fuzzyThreshold <= 0 || fuzzyThreshold > 1 {
		fuzzyThreshold = 0.72
	}
	return &Service{
		repo:           repo,
		ml:             ml,
		restock:        restockEval,
		fuzzyThreshold: fuzzyThreshold,
		logger:         logger,
		now:            time.Now,
	}
}

// WithClock overrides the clock for deterministic testing.
func (s *Service) WithClock(fn func() time.Time) *Service {
	s.now = fn
	return s
}

// Submit validates and persists a note idempotently on client_ref, calls ML /extract, parses
// spans into draft entries, and returns the draft (TC1, TC5, TC6, TC9).
func (s *Service) Submit(ctx context.Context, shopID int64, in SubmitInput) (NoteDraftResponse, error) {
	clientRef := strings.TrimSpace(in.ClientRef)
	if clientRef == "" || len(clientRef) > 128 {
		return NoteDraftResponse{}, httpx.Unprocessable(
			"invalid_client_ref",
			"client_ref is required and must be at most 128 characters.",
			map[string]any{"field": "client_ref"},
		)
	}
	noteType := strings.ToLower(strings.TrimSpace(in.NoteType))
	if noteType != stock.TypeSale && noteType != stock.TypePurchase && noteType != stock.TypeExpense {
		return NoteDraftResponse{}, httpx.Unprocessable(
			"invalid_note_type",
			"note_type must be sale, purchase, or expense.",
			map[string]any{"field": "note_type"},
		)
	}
	text := strings.TrimSpace(in.Text)
	if text == "" {
		return NoteDraftResponse{}, httpx.Unprocessable(
			"empty_note",
			"Note text cannot be empty.",
			map[string]any{"field": "text"},
		)
	}
	if utf8.RuneCountInString(text) > maxNoteTextChars {
		return NoteDraftResponse{}, httpx.Unprocessable(
			"note_too_long",
			"Note text must be at most 1,000 characters.",
			map[string]any{"field": "text", "max_length": maxNoteTextChars},
		)
	}
	if hasDisallowedControlChars(text) {
		return NoteDraftResponse{}, httpx.Unprocessable(
			"invalid_characters",
			"Note text contains invalid control characters.",
			map[string]any{"field": "text"},
		)
	}

	note, _, err := s.repo.GetOrInsertPending(ctx, shopID, clientRef, noteType, text)
	if err != nil {
		return NoteDraftResponse{}, fmt.Errorf("upsert pending note: %w", err)
	}

	// Idempotent replay (TC6): if already drafted or confirmed, return the original stored result.
	if note.Status == "drafted" || note.Status == "confirmed" {
		entries := decodeStoredEntries(note.ExtractedJson)
		return NoteDraftResponse{
			NoteID:  note.NoteID,
			Status:  note.Status,
			Entries: entries,
		}, nil
	}

	// Call ML service /extract (5 s timeout + 1 retry inside mlclient).
	extResp, extErr := s.ml.Extract(ctx, note.RawText)
	if extErr != nil {
		var unavail *mlclient.ErrUnavailable
		if errors.As(extErr, &unavail) {
			// TC9: leave note pending and return 503 with note_id so the PWA can open the manual form.
			return NoteDraftResponse{}, &httpx.APIError{
				Status:  503,
				Code:    "ml_unavailable",
				Message: "Note extraction is temporarily unavailable. You can enter the details manually.",
				Details: map[string]any{"note_id": note.NoteID},
				Cause:   extErr,
			}
		}
		return NoteDraftResponse{}, fmt.Errorf("ml extract: %w", extErr)
	}

	// Load shop products and run span parsing + fuzzy matching (E08-S3).
	prodRows, err := s.repo.ListProducts(ctx, shopID)
	if err != nil {
		return NoteDraftResponse{}, fmt.Errorf("list products for note matching: %w", err)
	}
	candidates := toCandidates(prodRows)
	entries := parse.BuildDraftEntries(note.NoteType, note.RawText, extResp.Spans, candidates, s.fuzzyThreshold)

	entriesJSON, err := json.Marshal(entries)
	if err != nil {
		return NoteDraftResponse{}, fmt.Errorf("marshal draft entries: %w", err)
	}
	saved, err := s.repo.SaveDraft(ctx, shopID, note.NoteID, entriesJSON)
	if err != nil {
		return NoteDraftResponse{}, fmt.Errorf("save note draft: %w", err)
	}

	return NoteDraftResponse{
		NoteID:  saved.NoteID,
		Status:  saved.Status,
		Entries: entries,
	}, nil
}

// List returns recent notes for shopID (used by the PWA Needs confirmation queue on reload, B19).
func (s *Service) List(ctx context.Context, shopID int64, status string, limit int32) ([]NoteSummaryResponse, error) {
	if limit < 1 || limit > 100 {
		return nil, httpx.BadRequest("invalid_limit", "limit must be between 1 and 100.", map[string]any{"field": "limit"})
	}
	var statusPG pgtype.Text
	if st := strings.ToLower(strings.TrimSpace(status)); st != "" {
		if st != "pending" && st != "drafted" && st != "confirmed" {
			return nil, httpx.BadRequest("invalid_status", "status must be pending, drafted, or confirmed.", map[string]any{"field": "status"})
		}
		statusPG = pgtype.Text{String: st, Valid: true}
	}

	rows, err := s.repo.ListNotes(ctx, shopID, statusPG, limit)
	if err != nil {
		return nil, fmt.Errorf("list notes: %w", err)
	}
	out := make([]NoteSummaryResponse, 0, len(rows))
	for _, r := range rows {
		created := ""
		if r.CreatedAt.Valid {
			created = r.CreatedAt.Time.UTC().Format(time.RFC3339)
		}
		out = append(out, NoteSummaryResponse{
			NoteID:    r.NoteID,
			ClientRef: r.ClientRef,
			NoteType:  r.NoteType,
			Text:      r.RawText,
			Status:    r.Status,
			CreatedAt: created,
			Entries:   decodeStoredEntries(r.ExtractedJson),
		})
	}
	return out, nil
}

// Discard marks an unconfirmed note as discarded so it leaves the Needs confirmation queue (B24).
func (s *Service) Discard(ctx context.Context, shopID, noteID int64) error {
	return s.repo.DiscardTx(ctx, shopID, noteID)
}

// Confirm validates confirmed entries, commits transactions + stock updates atomically via
// stock.Apply inside one DB transaction, marks the note confirmed, and evaluates restock
// recommendations immediately after a sale commit (E08-S4, TC2, TC4, TC7, TR12).
func (s *Service) Confirm(ctx context.Context, shopID, noteID int64, in ConfirmInput) (ConfirmResultResponse, error) {
	if len(in.Entries) == 0 {
		return ConfirmResultResponse{}, httpx.Unprocessable(
			"empty_entries",
			"At least one entry is required to confirm a note.",
			map[string]any{"field": "entries"},
		)
	}

	today := s.now().UTC()
	var applyRes stock.ApplyResult
	var confirmedNoteType string
	soldProductIDs := make([]int64, 0, len(in.Entries))
	seenSold := make(map[int64]struct{})

	err := s.repo.ConfirmTx(ctx, shopID, noteID, func(txCtx context.Context, tx pgx.Tx, q *sqlc.Queries, note sqlc.Note) error {
		confirmedNoteType = note.NoteType
		ledgerEntries := make([]stock.Entry, 0, len(in.Entries))
		savedDrafts := make([]parse.DraftEntry, 0, len(in.Entries))

		for i, e := range in.Entries {
			if note.NoteType == stock.TypeExpense {
				if e.Amount == nil || e.Amount.IsNegative() {
					return httpx.Unprocessable(
						"invalid_expense_amount",
						"Expense entries require an amount of zero or greater.",
						map[string]any{"entry_index": i, "field": "amount"},
					)
				}
				amt := e.Amount.Round(2)
				ledgerEntries = append(ledgerEntries, stock.Entry{
					NoteID:          &noteID,
					Type:            stock.TypeExpense,
					Amount:          amt,
					TransactionDate: today,
				})
				amtF := amt.InexactFloat64()
				savedDrafts = append(savedDrafts, parse.DraftEntry{
					ItemText:   strings.TrimSpace(e.ItemText),
					Quantity:   1,
					Unit:       "expense",
					Amount:     &amtF,
					NeedsCheck: []string{},
				})
				continue
			}

			// Sale or purchase requires product_id, quantity > 0, and non-empty unit (TC4).
			if e.ProductID == nil || *e.ProductID <= 0 {
				return httpx.Unprocessable(
					"missing_product",
					"Every sale or purchase entry must select a product before confirming.",
					map[string]any{"entry_index": i, "field": "product_id"},
				)
			}
			if e.Quantity == nil || !e.Quantity.IsPositive() {
				return httpx.Unprocessable(
					"invalid_quantity",
					"Quantity must be greater than zero.",
					map[string]any{"entry_index": i, "field": "quantity"},
				)
			}
			unit := parse.NormalizeUnit(e.Unit)
			if unit == "" {
				return httpx.Unprocessable(
					"missing_unit",
					"Unit is required before confirming.",
					map[string]any{"entry_index": i, "field": "unit"},
				)
			}

			qty := e.Quantity.Round(3)
			var unitPricePtr *decimal.Decimal
			if e.UnitPrice != nil {
				if e.UnitPrice.IsNegative() {
					return httpx.Unprocessable(
						"invalid_unit_price",
						"Unit price cannot be negative.",
						map[string]any{"entry_index": i, "field": "unit_price"},
					)
				}
				up := e.UnitPrice.Round(2)
				unitPricePtr = &up
			}

			var amt decimal.Decimal
			switch {
			case e.Amount != nil:
				if e.Amount.IsNegative() {
					return httpx.Unprocessable(
						"invalid_amount",
						"Amount cannot be negative.",
						map[string]any{"entry_index": i, "field": "amount"},
					)
				}
				amt = e.Amount.Round(2)
				if unitPricePtr == nil {
					derived := amt.Div(qty).Round(2)
					unitPricePtr = &derived
				}
			case unitPricePtr != nil:
				amt = unitPricePtr.Mul(qty).Round(2)
			default:
				amt = decimal.Zero
			}

			pid := *e.ProductID
			ledgerEntries = append(ledgerEntries, stock.Entry{
				ProductID:       &pid,
				NoteID:          &noteID,
				Type:            note.NoteType,
				Quantity:        qty,
				Unit:            unit,
				UnitPrice:       unitPricePtr,
				Amount:          amt,
				TransactionDate: today,
			})

			if note.NoteType == stock.TypeSale {
				if _, ok := seenSold[pid]; !ok {
					seenSold[pid] = struct{}{}
					soldProductIDs = append(soldProductIDs, pid)
				}
			}

			amtF := amt.InexactFloat64()
			var upF *float64
			if unitPricePtr != nil {
				v := unitPricePtr.InexactFloat64()
				upF = &v
			}
			savedDrafts = append(savedDrafts, parse.DraftEntry{
				ProductID:  &pid,
				ItemText:   strings.TrimSpace(e.ItemText),
				Quantity:   qty.InexactFloat64(),
				Unit:       unit,
				UnitPrice:  upF,
				Amount:     &amtF,
				NeedsCheck: []string{},
			})
		}

		var applyErr error
		applyRes, applyErr = stock.Apply(txCtx, tx, shopID, ledgerEntries)
		if applyErr != nil {
			return applyErr
		}

		confirmedJSON, mErr := json.Marshal(savedDrafts)
		if mErr != nil {
			return fmt.Errorf("marshal confirmed entries: %w", mErr)
		}
		_, markErr := q.MarkNoteConfirmedForShop(txCtx, sqlc.MarkNoteConfirmedForShopParams{
			ShopID:        shopID,
			NoteID:        noteID,
			ExtractedJson: confirmedJSON,
		})
		return markErr
	})
	if err != nil {
		return ConfirmResultResponse{}, err
	}

	balances := make([]StockBalanceResponse, 0, len(applyRes.UpdatedStock))
	for _, u := range applyRes.UpdatedStock {
		balances = append(balances, StockBalanceResponse{
			ProductID:   u.ProductID,
			StockOnHand: u.StockOnHand.InexactFloat64(),
		})
	}

	res := ConfirmResultResponse{
		Stock: balances,
	}

	// Post-commit E10 hook: evaluate stock position immediately after each confirmed sale (TR12).
	if confirmedNoteType == stock.TypeSale && s.restock != nil && len(soldProductIDs) > 0 {
		recs := make([]restock.RecommendationResponse, 0, len(soldProductIDs))
		for _, pid := range soldProductIDs {
			rec, evalErr := s.restock.EvaluateProduct(ctx, shopID, pid, restock.TriggerSale)
			if evalErr != nil {
				if s.logger != nil {
					s.logger.Warn("post-sale restock evaluation failed", "shop_id", shopID, "product_id", pid, "err", evalErr)
				}
				continue
			}
			if rec != nil {
				recs = append(recs, *rec)
			}
		}
		if len(recs) > 0 {
			first := recs[0]
			res.Recommendation = &first
			res.Recommendations = recs
		}
	}

	return res, nil
}

func decodeStoredEntries(raw []byte) []parse.DraftEntry {
	if len(raw) == 0 {
		return []parse.DraftEntry{}
	}
	var out []parse.DraftEntry
	if err := json.Unmarshal(raw, &out); err != nil || out == nil {
		return []parse.DraftEntry{}
	}
	return out
}

func toCandidates(rows []sqlc.Product) []parse.ProductCandidate {
	out := make([]parse.ProductCandidate, 0, len(rows))
	for _, p := range rows {
		conv := make(map[string]decimal.Decimal)
		if len(p.UnitConversions) > 0 {
			_ = json.Unmarshal(p.UnitConversions, &conv)
		}
		cost := numericOrZero(p.CostPrice)
		sell := numericOrZero(p.SellingPrice)
		pu := ""
		if p.PurchaseUnit.Valid {
			pu = p.PurchaseUnit.String
		}
		out = append(out, parse.ProductCandidate{
			ProductID:       p.ProductID,
			Name:            p.Name,
			Aliases:         p.Aliases,
			Unit:            p.Unit,
			PurchaseUnit:    pu,
			UnitConversions: conv,
			CostPrice:       cost,
			SellingPrice:    sell,
		})
	}
	return out
}

func numericOrZero(n pgtype.Numeric) decimal.Decimal {
	if !n.Valid || n.Int == nil {
		return decimal.Zero
	}
	return decimal.NewFromBigInt(n.Int, n.Exp)
}

func hasDisallowedControlChars(s string) bool {
	for _, r := range s {
		if r == '\n' || r == '\r' || r == '\t' {
			continue
		}
		if r < 0x20 || r == 0x7f {
			return true
		}
	}
	return false
}
