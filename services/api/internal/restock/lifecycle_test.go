package restock_test

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"runtime"
	"strconv"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/auth"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/go-chi/chi/v5"
	_ "github.com/jackc/pgx/v5/stdlib"
	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

func TestFR10_TR8_TR12_RecommendationLifecycleAndLeadTimeLearning(t *testing.T) {
	ctx := t.Context()

	ctr, err := postgres.Run(
		ctx,
		"postgres:17",
		postgres.WithDatabase("fyp_restock_test"),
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
	migDir := filepath.Clean(filepath.Join(filepath.Dir(file), "..", "..", "..", "..", "db", "migrations"))

	sqlDB, err := sql.Open("pgx", connStr)
	require.NoError(t, err)
	defer func() { _ = sqlDB.Close() }()
	require.NoError(t, goose.SetDialect("postgres"))
	require.NoError(t, goose.Up(sqlDB, migDir))

	var userID, shopID, productID int64
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO users (name, email, password_hash) VALUES ('Trader', 'restock@example.test', 'hash') RETURNING user_id`,
	).Scan(&userID))
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO shops (user_id, name, restock_interval_days, service_level) VALUES ($1, 'Restock Shop', 7, 0.950) RETURNING shop_id`,
		userID,
	).Scan(&shopID))
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO products (shop_id, name, unit, purchase_unit, unit_conversions, cost_price, selling_price, opening_stock, stock_on_hand, lead_time_days)
		 VALUES ($1, 'Peak milk', 'pack', 'carton', '{"carton": 12}'::jsonb, 2500.00, 3000.00, 10, 10, 2)
		 RETURNING product_id`,
		shopID,
	).Scan(&productID))

	// Seed 28 days of forecasts matching Peak milk example & 28 days of sales with sigma_e ~ 2.
	today := time.Date(2026, 12, 28, 0, 0, 0, 0, time.UTC)
	salesPattern := []float64{5, 3, 7, 3, 5, 7, 3, 5, 3, 7, 5, 3, 7, 5, 3, 7, 5, 3, 7, 5, 3, 7, 5, 3, 7, 5, 3, 7}
	for i, u := range salesPattern {
		day := today.AddDate(0, 0, -(len(salesPattern) - 1 - i))
		_, err = sqlDB.ExecContext(ctx,
			`INSERT INTO transactions (shop_id, product_id, type, quantity, unit, quantity_base, amount, transaction_date)
			 VALUES ($1, $2, 'sale', $3, 'pack', $3, $4, $5)`,
			shopID, productID, u, u*3000, day.Format("2006-01-02"),
		)
		require.NoError(t, err)
	}
	// Seed future 9-day forecasts (Peak milk worked example: 5,4,4,5,6,7,5,4,4).
	futureForecasts := []float64{5, 4, 4, 5, 6, 7, 5, 4, 4, 5, 5, 5}
	for i, pred := range futureForecasts {
		target := today.AddDate(0, 0, i+1)
		_, err = sqlDB.ExecContext(ctx,
			`INSERT INTO forecasts (product_id, model_name, model_version, made_on, target_date, predicted_units)
			 VALUES ($1, 'seasonal_naive', 'v1', $2, $3, $4)`,
			productID, today.Format("2006-01-02"), target.Format("2006-01-02"), pred,
		)
		require.NoError(t, err)
	}

	pool, err := db.NewPool(ctx, connStr)
	require.NoError(t, err)
	defer pool.Close()

	store := db.NewStore(pool)
	svc := restock.NewService(restock.NewRepository(store)).WithClock(func() time.Time { return today })
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	h := restock.NewHandler(svc, logger)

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
		pr.Patch("/api/v1/recommendations/{id}", h.Update)
	})

	// 1. EvaluateProduct after a sale creates a pending recommendation with server-built message (TR12).
	rec1, err := svc.EvaluateProduct(ctx, shopID, productID, restock.TriggerSale)
	require.NoError(t, err)
	require.NotNil(t, rec1)
	require.Equal(t, "pending", rec1.Status)
	require.Equal(t, "carton", rec1.PurchaseUnit)
	require.Equal(t, int32(4), rec1.PurchaseUnits)
	require.Equal(t, "Buy 4 cartons of Peak milk (about ₦120,000)", rec1.Message)

	// Re-evaluating while pending upserts the SAME pending row (never violates restock_open_pending_uq).
	rec1Again, err := svc.EvaluateProduct(ctx, shopID, productID, restock.TriggerNightly)
	require.NoError(t, err)
	require.NotNil(t, rec1Again)
	require.Equal(t, rec1.RecommendationID, rec1Again.RecommendationID)

	// 2. PATCH -> ordered sets ordered_on; now on-order 48 packs raises stock position I = 58 > ROP 14 -> no new pending order!
	patchReq := func(id int64, payload map[string]any) *httptest.ResponseRecorder {
		var buf bytes.Buffer
		require.NoError(t, json.NewEncoder(&buf).Encode(payload))
		req := httptest.NewRequestWithContext(ctx, http.MethodPatch, "/api/v1/recommendations/"+strconv.FormatInt(id, 10), &buf)
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Authorization", "Bearer "+tok)
		rec := httptest.NewRecorder()
		r.ServeHTTP(rec, req)
		return rec
	}

	ordRes := patchReq(rec1.RecommendationID, map[string]any{"status": "ordered", "date": "2026-12-20"})
	require.Equal(t, http.StatusOK, ordRes.Code, ordRes.Body.String())
	var orderedDTO restock.RecommendationResponse
	require.NoError(t, json.Unmarshal(ordRes.Body.Bytes(), &orderedDTO))
	require.Equal(t, "ordered", orderedDTO.Status)

	// On-order quantity (48 packs) counts toward stock position -> I = 10 + 48 = 58 > ROP -> EvaluateProduct returns nil!
	noneRec, err := svc.EvaluateProduct(ctx, shopID, productID, restock.TriggerSale)
	require.NoError(t, err)
	require.Nil(t, noneRec)

	// 3. PATCH -> received computes actual_lead_days = 4 days (2026-12-24 - 2026-12-20).
	rcvRes := patchReq(rec1.RecommendationID, map[string]any{"status": "received", "date": "2026-12-24"})
	require.Equal(t, http.StatusOK, rcvRes.Code, rcvRes.Body.String())

	var actualDays int
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`SELECT actual_lead_days FROM restock_recommendations WHERE recommendation_id = $1`,
		rec1.RecommendationID,
	).Scan(&actualDays))
	require.Equal(t, 4, actualDays)

	// 4. Add two more received recommendations (actual_lead_days = 4 and 4) -> mean(4,4,4)=4 > entered 2 -> learned L=4 (TR8)!
	for _, dates := range [][2]string{{"2026-12-10", "2026-12-14"}, {"2026-12-15", "2026-12-19"}} {
		_, err = sqlDB.ExecContext(ctx,
			`INSERT INTO restock_recommendations (product_id, lead_time_demand, safety_stock, reorder_point, stock_position, order_quantity, purchase_units, estimated_cost, status, ordered_on, received_on)
			 VALUES ($1, 9, 5, 14, 10, 48, 4, 120000, 'received', $2, $3)`,
			productID, dates[0], dates[1],
		)
		require.NoError(t, err)
	}

	// Now EvaluateProduct uses learned L=4 -> DL = 5+4+4+5 = 18 (not 9 for L=2)!
	learnedRec, err := svc.EvaluateProduct(ctx, shopID, productID, restock.TriggerNightly)
	require.NoError(t, err)
	require.NotNil(t, learnedRec)
	require.InDelta(t, 18.0, learnedRec.LeadTimeDemand, 1e-6)

	// 5. Dismiss works; second transition on dismissed row returns 422.
	dismissRes := patchReq(learnedRec.RecommendationID, map[string]any{"status": "dismissed"})
	require.Equal(t, http.StatusOK, dismissRes.Code)
	againRes := patchReq(learnedRec.RecommendationID, map[string]any{"status": "ordered"})
	require.Equal(t, http.StatusUnprocessableEntity, againRes.Code)
}
