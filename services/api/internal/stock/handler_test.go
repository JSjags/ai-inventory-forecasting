package stock_test

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/auth"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/products"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/stock"
	"github.com/go-chi/chi/v5"
	"github.com/jackc/pgx/v5"
	"github.com/shopspring/decimal"
	"github.com/stretchr/testify/require"
)

func doStockReq(t *testing.T, h http.Handler, method, path, tok string, body any) *httptest.ResponseRecorder {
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

// TestFR6_StockAdjustmentsAndTransactions verifies E03-S3:
// POST /api/v1/stock-adjustments records previous/counted quantity and updates stock_on_hand;
// GET /api/v1/transactions supports limit and before pagination; stock_consistency.sql returns 0 rows.
func TestFR6_StockAdjustmentsAndTransactions(t *testing.T) {
	env := newStockTestEnv(t)
	defer env.cleanup()

	secret := []byte("test-jwt-secret-must-be-at-least-32-bytes-long-012345")
	now := time.Date(2026, 12, 28, 12, 0, 0, 0, time.UTC)
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))

	var userAID int64
	require.NoError(t, env.sqlDB.QueryRowContext(t.Context(), `SELECT user_id FROM shops WHERE shop_id = $1`, env.shopID).Scan(&userAID))
	tokA, err := auth.SignAccessToken(secret, userAID, env.shopID, now, 15*time.Minute)
	require.NoError(t, err)

	// Seed Shop B for cross-shop 404 isolation test (TC12).
	var userBID, shopBID int64
	require.NoError(t, env.sqlDB.QueryRowContext(t.Context(),
		`INSERT INTO users (name, email, password_hash) VALUES ('Other', 'other-stock@example.test', 'hash') RETURNING user_id`,
	).Scan(&userBID))
	require.NoError(t, env.sqlDB.QueryRowContext(t.Context(),
		`INSERT INTO shops (user_id, name) VALUES ($1, 'Other Shop') RETURNING shop_id`, userBID,
	).Scan(&shopBID))
	tokB, err := auth.SignAccessToken(secret, userBID, shopBID, now, 15*time.Minute)
	require.NoError(t, err)

	h := stock.NewHandler(stock.NewService(stock.NewRepository(env.store)), logger)
	r := chi.NewRouter()
	r.Group(func(pr chi.Router) {
		pr.Use(httpx.RequireAuth(
			func(tok string, at time.Time) (int64, int64, error) {
				return auth.ParseAccessToken(secret, tok, at)
			},
			func() time.Time { return now },
			logger,
		))
		pr.Post("/api/v1/stock-adjustments", h.CreateAdjustment)
		pr.Get("/api/v1/transactions", h.ListTransactions)
	})

	peakID := env.seedProduct(t, "Peak milk", "pack", `{"carton": 12}`, 10)

	// Apply purchase (Dec 26), sale (Dec 27), and expense (Dec 28) -> stock goes 10 + 24 - 4 = 30.
	err = env.store.WithTx(t.Context(), env.shopID, func(ctx context.Context, tx pgx.Tx, _ *sqlc.Queries, sid int64) error {
		_, applyErr := stock.Apply(ctx, tx, sid, []stock.Entry{
			{
				ProductID:       &peakID,
				Type:            stock.TypePurchase,
				Quantity:        decimal.NewFromInt(2),
				Unit:            "carton",
				Amount:          decimal.NewFromInt(60000),
				TransactionDate: time.Date(2026, 12, 26, 0, 0, 0, 0, time.UTC),
			},
			{
				ProductID:       &peakID,
				Type:            stock.TypeSale,
				Quantity:        decimal.NewFromInt(4),
				Unit:            "pack",
				Amount:          decimal.NewFromInt(12000),
				TransactionDate: time.Date(2026, 12, 27, 0, 0, 0, 0, time.UTC),
			},
			{
				Type:            stock.TypeExpense,
				Amount:          decimal.NewFromInt(2000),
				TransactionDate: time.Date(2026, 12, 28, 0, 0, 0, 0, time.UTC),
			},
		})
		return applyErr
	})
	require.NoError(t, err)

	// 1. POST /api/v1/stock-adjustments updates stock from 30 to 27 and records adjustment.
	adjRec := doStockReq(t, r, http.MethodPost, "/api/v1/stock-adjustments", tokA, map[string]any{
		"product_id":       peakID,
		"counted_quantity": 27,
		"reason":           "Damaged packs during offloading",
	})
	require.Equal(t, http.StatusCreated, adjRec.Code, adjRec.Body.String())

	var updatedProd products.ProductResponse
	require.NoError(t, json.Unmarshal(adjRec.Body.Bytes(), &updatedProd))
	require.Equal(t, peakID, updatedProd.ProductID)
	require.InDelta(t, 27.0, updatedProd.StockOnHand, 1e-6)

	var prevQty, countedQty float64
	var reason string
	require.NoError(t, env.sqlDB.QueryRowContext(
		t.Context(),
		`SELECT previous_quantity::double precision, counted_quantity::double precision, reason
		 FROM stock_adjustments WHERE shop_id = $1 AND product_id = $2`,
		env.shopID, peakID,
	).Scan(&prevQty, &countedQty, &reason))
	require.InDelta(t, 30.0, prevQty, 1e-6)
	require.InDelta(t, 27.0, countedQty, 1e-6)
	require.Equal(t, "Damaged packs during offloading", reason)

	// Stock consistency check must still return ZERO rows after adjustments!
	env.assertStockConsistencyZeroRows(t)

	// 2. Negative counted_quantity -> 422; cross-shop product -> 404.
	negRec := doStockReq(t, r, http.MethodPost, "/api/v1/stock-adjustments", tokA, map[string]any{
		"product_id":       peakID,
		"counted_quantity": -1,
	})
	require.Equal(t, http.StatusUnprocessableEntity, negRec.Code)

	crossRec := doStockReq(t, r, http.MethodPost, "/api/v1/stock-adjustments", tokB, map[string]any{
		"product_id":       peakID,
		"counted_quantity": 0,
	})
	require.Equal(t, http.StatusNotFound, crossRec.Code)

	// 3. GET /api/v1/transactions returns newest-first and honours limit & before.
	allRec := doStockReq(t, r, http.MethodGet, "/api/v1/transactions", tokA, nil)
	require.Equal(t, http.StatusOK, allRec.Code)
	var allTx []stock.TransactionResponse
	require.NoError(t, json.Unmarshal(allRec.Body.Bytes(), &allTx))
	require.Len(t, allTx, 3)
	require.Equal(t, "expense", allTx[0].Type)
	require.Equal(t, "2026-12-28", allTx[0].TransactionDate)
	require.Nil(t, allTx[0].ProductID)
	require.Equal(t, "sale", allTx[1].Type)
	require.Equal(t, "purchase", allTx[2].Type)

	// Filter with before=2026-12-28&limit=1 -> returns only the 2026-12-27 sale.
	filteredRec := doStockReq(t, r, http.MethodGet, "/api/v1/transactions?before=2026-12-28&limit=1", tokA, nil)
	require.Equal(t, http.StatusOK, filteredRec.Code)
	var filtered []stock.TransactionResponse
	require.NoError(t, json.Unmarshal(filteredRec.Body.Bytes(), &filtered))
	require.Len(t, filtered, 1)
	require.Equal(t, "sale", filtered[0].Type)
	require.Equal(t, "2026-12-27", filtered[0].TransactionDate)

	// Invalid limit -> 400; invalid before -> 400.
	require.Equal(t, http.StatusBadRequest, doStockReq(t, r, http.MethodGet, "/api/v1/transactions?limit=201", tokA, nil).Code)
	require.Equal(t, http.StatusBadRequest, doStockReq(t, r, http.MethodGet, "/api/v1/transactions?before=not-a-date", tokA, nil).Code)
}
