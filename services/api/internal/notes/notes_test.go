package notes_test

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/auth"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/notes"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/mlclient"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/go-chi/chi/v5"
	_ "github.com/jackc/pgx/v5/stdlib"
	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

type fakeMLClient struct {
	calls     atomic.Int32
	failNext  atomic.Bool
	mockInner *mlclient.MockClient
}

func (f *fakeMLClient) Extract(ctx context.Context, text string) (mlclient.ExtractResponse, error) {
	f.calls.Add(1)
	if f.failNext.Load() {
		return mlclient.ExtractResponse{}, &mlclient.ErrUnavailable{Operation: "extract", Status: 503}
	}
	return f.mockInner.Extract(ctx, text)
}

func (f *fakeMLClient) Forecast(ctx context.Context, req mlclient.ForecastRequest) (mlclient.ForecastResponse, error) {
	return f.mockInner.Forecast(ctx, req)
}

func (f *fakeMLClient) Health(ctx context.Context) (mlclient.HealthResponse, error) {
	return f.mockInner.Health(ctx)
}

func doNoteReq(t *testing.T, h http.Handler, method, path, tok string, body any) *httptest.ResponseRecorder {
	t.Helper()
	var buf bytes.Buffer
	if body != nil {
		require.NoError(t, json.NewEncoder(&buf).Encode(body))
	}
	req := httptest.NewRequestWithContext(t.Context(), method, path, &buf)
	req.Header.Set("Content-Type", "application/json")
	if tok != "" {
		req.Header.Set("Authorization", "Bearer "+tok)
	}
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func TestFR3_FR4_FR5_TC1_TC2_TC4_TC5_TC6_TC7_TC9_NotesSubmitAndConfirm(t *testing.T) {
	ctx := t.Context()

	ctr, err := postgres.Run(
		ctx,
		"postgres:17",
		postgres.WithDatabase("fyp_notes_test"),
		postgres.WithUsername("fyp"),
		postgres.WithPassword("fyp_test"),
		testcontainers.WithWaitStrategy(
			wait.ForLog("database system is ready to accept connections").
				WithOccurrence(2).
				WithStartupTimeout(60*time.Second),
		),
	)
	require.NoError(t, err)
	defer func() {
		termCtx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
		defer cancel()
		_ = ctr.Terminate(termCtx)
	}()

	connStr, err := ctr.ConnectionString(ctx, "sslmode=disable")
	require.NoError(t, err)

	_, file, _, ok := runtime.Caller(0)
	require.True(t, ok)
	repoRoot := filepath.Clean(filepath.Join(filepath.Dir(file), "..", "..", "..", ".."))
	migDir := filepath.Join(repoRoot, "db", "migrations")

	sqlDB, err := sql.Open("pgx", connStr)
	require.NoError(t, err)
	defer func() { _ = sqlDB.Close() }()
	require.NoError(t, goose.SetDialect("postgres"))
	require.NoError(t, goose.Up(sqlDB, migDir))

	var userID, shopID, peakID int64
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO users (name, email, password_hash) VALUES ('Trader', 'notes@example.test', 'hash') RETURNING user_id`,
	).Scan(&userID))
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO shops (user_id, name, restock_interval_days, service_level) VALUES ($1, 'Notes Shop', 7, 0.950) RETURNING shop_id`,
		userID,
	).Scan(&shopID))
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO products (shop_id, name, aliases, unit, purchase_unit, unit_conversions, cost_price, selling_price, opening_stock, stock_on_hand, lead_time_days, expected_weekly_sales)
		 VALUES ($1, 'Peak milk', ARRAY['peak'], 'pack', 'carton', '{"carton": 12}'::jsonb, 2500.00, 3000.00, 14, 14, 2, 35)
		 RETURNING product_id`,
		shopID,
	).Scan(&peakID))

	today := time.Date(2026, 12, 28, 12, 0, 0, 0, time.UTC)

	pool, err := db.NewPool(ctx, connStr)
	require.NoError(t, err)
	defer pool.Close()

	store := db.NewStore(pool)
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	fakeML := &fakeMLClient{mockInner: mlclient.NewMockClient()}
	restockSvc := restock.NewService(restock.NewRepository(store)).WithClock(func() time.Time { return today })
	notesSvc := notes.NewService(notes.NewRepository(store), fakeML, restockSvc, 0.72, logger).WithClock(func() time.Time { return today })
	h := notes.NewHandler(notesSvc, logger)

	secret := []byte("test-jwt-secret-must-be-at-least-32-bytes-long-012345")
	tok, err := auth.SignAccessToken(secret, userID, shopID, today, 15*time.Minute)
	require.NoError(t, err)

	r := chi.NewRouter()
	r.Group(func(pr chi.Router) {
		pr.Use(httpx.RequireAuth(
			func(token string, at time.Time) (int64, int64, error) {
				return auth.ParseAccessToken(secret, token, at)
			},
			func() time.Time { return today },
			logger,
		))
		pr.Get("/api/v1/notes", h.List)
		pr.Post("/api/v1/notes", h.Submit)
		pr.Delete("/api/v1/notes/{id}", h.Discard)
		pr.Post("/api/v1/notes/{id}/confirm", h.Confirm)
	})

	// 1. Validation: empty text or > 1,000 chars rejected with 422.
	require.Equal(t, http.StatusUnprocessableEntity, doNoteReq(t, r, http.MethodPost, "/api/v1/notes", tok, map[string]any{
		"client_ref": "bad-empty", "note_type": "sale", "text": "   ",
	}).Code)
	require.Equal(t, http.StatusUnprocessableEntity, doNoteReq(t, r, http.MethodPost, "/api/v1/notes", tok, map[string]any{
		"client_ref": "bad-long", "note_type": "sale", "text": strings.Repeat("a", 1001),
	}).Code)

	// 2. TC1/TC5: Submit Pidgin note -> 200 draft.
	sub1 := doNoteReq(t, r, http.MethodPost, "/api/v1/notes", tok, map[string]any{
		"client_ref": "ref-001",
		"note_type":  "sale",
		"text":       "I don sell 4 pack Peak milk, 2,500 each",
	})
	require.Equal(t, http.StatusOK, sub1.Code, sub1.Body.String())
	var draft1 notes.NoteDraftResponse
	require.NoError(t, json.Unmarshal(sub1.Body.Bytes(), &draft1))
	require.Equal(t, "drafted", draft1.Status)
	require.Len(t, draft1.Entries, 1)
	require.NotNil(t, draft1.Entries[0].ProductID)
	require.Equal(t, peakID, *draft1.Entries[0].ProductID)
	require.Equal(t, int32(1), fakeML.calls.Load())

	// 3. TC6: Repeat same client_ref returns exact original draft without calling ML again.
	sub1Dup := doNoteReq(t, r, http.MethodPost, "/api/v1/notes", tok, map[string]any{
		"client_ref": "ref-001",
		"note_type":  "sale",
		"text":       "I don sell 4 pack Peak milk, 2,500 each",
	})
	require.Equal(t, http.StatusOK, sub1Dup.Code)
	var draft1Dup notes.NoteDraftResponse
	require.NoError(t, json.Unmarshal(sub1Dup.Body.Bytes(), &draft1Dup))
	require.Equal(t, draft1.NoteID, draft1Dup.NoteID)
	require.Equal(t, int32(1), fakeML.calls.Load())

	// GET /api/v1/notes?status=drafted lists the draft for PWA reload (B19).
	listRec := doNoteReq(t, r, http.MethodGet, "/api/v1/notes?status=drafted", tok, nil)
	require.Equal(t, http.StatusOK, listRec.Code)
	var listed []notes.NoteSummaryResponse
	require.NoError(t, json.Unmarshal(listRec.Body.Bytes(), &listed))
	require.Len(t, listed, 1)
	require.Equal(t, draft1.NoteID, listed[0].NoteID)

	// 4. TC4: Confirm without product_id or unit -> 422.
	badConfirm := doNoteReq(t, r, http.MethodPost, "/api/v1/notes/"+strconv.FormatInt(draft1.NoteID, 10)+"/confirm", tok, map[string]any{
		"entries": []map[string]any{{"quantity": 4, "unit": "pack"}},
	})
	require.Equal(t, http.StatusUnprocessableEntity, badConfirm.Code)

	// 5. TC7: Confirming sale larger than stock (20 > 14) returns 422 with details and keeps note drafted.
	overSell := doNoteReq(t, r, http.MethodPost, "/api/v1/notes/"+strconv.FormatInt(draft1.NoteID, 10)+"/confirm", tok, map[string]any{
		"entries": []map[string]any{{"product_id": peakID, "quantity": 20, "unit": "pack", "unit_price": 3000}},
	})
	require.Equal(t, http.StatusUnprocessableEntity, overSell.Code)
	var overErr httpx.ErrorEnvelope
	require.NoError(t, json.Unmarshal(overSell.Body.Bytes(), &overErr))
	require.Equal(t, "insufficient_stock", overErr.Error.Code)
	require.Equal(t, float64(14), overErr.Error.Details["available"])

	// 6. TC2 + E10 hook: Confirm corrected sale (4 packs -> stock drops 14 -> 10 <= ROP) triggers immediate recommendation!
	okConfirm := doNoteReq(t, r, http.MethodPost, "/api/v1/notes/"+strconv.FormatInt(draft1.NoteID, 10)+"/confirm", tok, map[string]any{
		"entries": []map[string]any{{"product_id": peakID, "item_text": "Peak milk", "quantity": 4, "unit": "pack", "unit_price": 2500}},
	})
	require.Equal(t, http.StatusOK, okConfirm.Code, okConfirm.Body.String())
	var confirmRes notes.ConfirmResultResponse
	require.NoError(t, json.Unmarshal(okConfirm.Body.Bytes(), &confirmRes))
	require.Len(t, confirmRes.Stock, 1)
	require.InDelta(t, 10.0, confirmRes.Stock[0].StockOnHand, 1e-6)
	require.NotNil(t, confirmRes.Recommendation, "sale dropping stock below ROP must immediately return recommendation")
	require.Equal(t, "pending", confirmRes.Recommendation.Status)
	require.Contains(t, confirmRes.Recommendation.Message, "Peak milk")

	// Re-confirming already confirmed note returns 409 Conflict (TC6 / B20).
	reConfirm := doNoteReq(t, r, http.MethodPost, "/api/v1/notes/"+strconv.FormatInt(draft1.NoteID, 10)+"/confirm", tok, map[string]any{
		"entries": []map[string]any{{"product_id": peakID, "quantity": 4, "unit": "pack", "unit_price": 2500}},
	})
	require.Equal(t, http.StatusConflict, reConfirm.Code)

	// 7. TC9: ML unavailable -> 503 with note_id in details, note stays pending, manual confirm succeeds!
	fakeML.failNext.Store(true)
	sub503 := doNoteReq(t, r, http.MethodPost, "/api/v1/notes", tok, map[string]any{
		"client_ref": "ref-503",
		"note_type":  "expense",
		"text":       "Paid 2k for shop NEPA light",
	})
	require.Equal(t, http.StatusServiceUnavailable, sub503.Code, sub503.Body.String())
	var err503 httpx.ErrorEnvelope
	require.NoError(t, json.Unmarshal(sub503.Body.Bytes(), &err503))
	require.Equal(t, "ml_unavailable", err503.Error.Code)
	pendingIDFloat, ok := err503.Error.Details["note_id"].(float64)
	require.True(t, ok)
	pendingID := int64(pendingIDFloat)

	var statusBefore string
	require.NoError(t, sqlDB.QueryRowContext(ctx, `SELECT status FROM notes WHERE note_id = $1`, pendingID).Scan(&statusBefore))
	require.Equal(t, "pending", statusBefore)

	// Confirm the pending expense manually (B17: no product_id/quantity/unit needed for expenses).
	manualExp := doNoteReq(t, r, http.MethodPost, "/api/v1/notes/"+strconv.FormatInt(pendingID, 10)+"/confirm", tok, map[string]any{
		"entries": []map[string]any{{"item_text": "Shop NEPA light", "amount": 2000}},
	})
	require.Equal(t, http.StatusOK, manualExp.Code, manualExp.Body.String())

	var extractorAfter string
	require.NoError(t, sqlDB.QueryRowContext(ctx, `SELECT extractor FROM notes WHERE note_id = $1`, pendingID).Scan(&extractorAfter))
	require.Equal(t, "manual", extractorAfter)

	// Verify DELETE /api/v1/notes/{id} (OPEN_QUESTIONS B24):
	// - unauthenticated returns 401, invalid id returns 400
	// - drafted note can be discarded (204) and re-discarding is idempotent (204)
	// - confirmed note cannot be discarded (409)
	// - cross-shop discard returns 404
	fakeML.failNext.Store(false)
	discardSub := doNoteReq(t, r, http.MethodPost, "/api/v1/notes", tok, map[string]any{
		"client_ref": "discard-me-1",
		"note_type":  "sale",
		"text":       "I don sell 2 pack Peak milk 6000",
	})
	require.Equal(t, http.StatusOK, discardSub.Code, discardSub.Body.String())
	var discardDraft notes.NoteDraftResponse
	require.NoError(t, json.Unmarshal(discardSub.Body.Bytes(), &discardDraft))
	require.Equal(t, "drafted", discardDraft.Status)

	require.Equal(t, http.StatusUnauthorized, doNoteReq(t, r, http.MethodDelete, fmt.Sprintf("/api/v1/notes/%d", discardDraft.NoteID), "", nil).Code)
	require.Equal(t, http.StatusBadRequest, doNoteReq(t, r, http.MethodDelete, "/api/v1/notes/not-an-id", tok, nil).Code)
	require.Equal(t, http.StatusNoContent, doNoteReq(t, r, http.MethodDelete, fmt.Sprintf("/api/v1/notes/%d", discardDraft.NoteID), tok, nil).Code)
	require.Equal(t, http.StatusNoContent, doNoteReq(t, r, http.MethodDelete, fmt.Sprintf("/api/v1/notes/%d", discardDraft.NoteID), tok, nil).Code)

	var discardedStatus string
	require.NoError(t, sqlDB.QueryRowContext(ctx, `SELECT status FROM notes WHERE note_id = $1`, discardDraft.NoteID).Scan(&discardedStatus))
	require.Equal(t, "discarded", discardedStatus)

	require.Equal(t, http.StatusConflict, doNoteReq(t, r, http.MethodDelete, fmt.Sprintf("/api/v1/notes/%d", pendingID), tok, nil).Code)

	otherTok, err := auth.SignAccessToken(secret, userID+1, shopID+999, today, 15*time.Minute)
	require.NoError(t, err)
	require.Equal(t, http.StatusNotFound, doNoteReq(t, r, http.MethodDelete, fmt.Sprintf("/api/v1/notes/%d", discardDraft.NoteID), otherTok, nil).Code)

	// Verify stock_consistency.sql returns ZERO rows!
	root, err := os.OpenRoot(repoRoot)
	require.NoError(t, err)
	defer func() { _ = root.Close() }()
	sqlBytes, err := root.ReadFile("db/checks/stock_consistency.sql")
	require.NoError(t, err)
	rows, err := sqlDB.QueryContext(ctx, string(sqlBytes))
	require.NoError(t, err)
	defer func() { _ = rows.Close() }()
	require.False(t, rows.Next(), "stock_consistency.sql must return zero rows")
	require.NoError(t, rows.Err())
}
