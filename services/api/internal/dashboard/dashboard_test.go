package dashboard_test

import (
	"context"
	"database/sql"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"runtime"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/auth"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/dashboard"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/products"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/stock"
	"github.com/go-chi/chi/v5"
	_ "github.com/jackc/pgx/v5/stdlib"
	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

func TestFR9_DashboardSummaryAndEdgeLists(t *testing.T) {
	ctx := t.Context()

	ctr, err := postgres.Run(
		ctx,
		"postgres:17",
		postgres.WithDatabase("fyp_dash_test"),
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

	var userID, shopID, activeID, slowID, newID, coldStartID int64
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO users (name, email, password_hash) VALUES ('Trader', 'dash@example.test', 'hash') RETURNING user_id`,
	).Scan(&userID))
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO shops (user_id, name, restock_interval_days, service_level) VALUES ($1, 'Dash Shop', 7, 0.950) RETURNING shop_id`,
		userID,
	).Scan(&shopID))

	// Product 1: active product with recent sale & forecast & pending recommendation.
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO products (shop_id, name, unit, purchase_unit, unit_conversions, cost_price, selling_price, opening_stock, stock_on_hand, lead_time_days, expected_weekly_sales)
		 VALUES ($1, 'Peak milk', 'pack', 'carton', '{"carton": 12}'::jsonb, 2500, 3000, 10, 10, 2, 35) RETURNING product_id`,
		shopID,
	).Scan(&activeID))
	// Product 2: slow-moving (last sale 35 days ago).
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO products (shop_id, name, unit, cost_price, selling_price, opening_stock, stock_on_hand)
		 VALUES ($1, 'Old Torch', 'piece', 1000, 1500, 5, 4) RETURNING product_id`,
		shopID,
	).Scan(&slowID))
	// Product 3: no sales and no expected_weekly_sales -> needs_more_sales.
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO products (shop_id, name, unit, cost_price, selling_price, opening_stock, stock_on_hand)
		 VALUES ($1, 'Brand New Item', 'pack', 500, 700, 10, 10) RETURNING product_id`,
		shopID,
	).Scan(&newID))
	// Product 4: no sales yet, no nightly forecast row, but expected_weekly_sales=28 -> immediate 7-day cold-start forecast (4/day).
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO products (shop_id, name, unit, cost_price, selling_price, opening_stock, stock_on_hand, expected_weekly_sales)
		 VALUES ($1, 'Gino Tomato', 'sachet', 120, 150, 40, 40, 28) RETURNING product_id`,
		shopID,
	).Scan(&coldStartID))

	today := time.Date(2026, 12, 28, 12, 0, 0, 0, time.UTC)

	_, err = sqlDB.ExecContext(ctx,
		`INSERT INTO transactions (shop_id, product_id, type, quantity, unit, quantity_base, amount, transaction_date)
		 VALUES ($1, $2, 'sale', 2, 'pack', 2, 6000, '2026-12-27'),
		        ($1, $3, 'sale', 1, 'piece', 1, 1500, '2026-11-20')`,
		shopID, activeID, slowID,
	)
	require.NoError(t, err)
	_, err = sqlDB.ExecContext(ctx,
		`INSERT INTO forecasts (product_id, model_name, model_version, made_on, target_date, predicted_units)
		 VALUES ($1, 'seasonal_naive', 'v1', '2026-12-28', '2026-12-29', 5),
		        ($1, 'seasonal_naive', 'v1', '2026-12-28', '2026-12-30', 4),
		        ($1, 'seasonal_naive', 'v1', '2026-12-28', '2026-12-31', 4),
		        ($1, 'seasonal_naive', 'v1', '2026-12-28', '2027-01-01', 5),
		        ($1, 'seasonal_naive', 'v1', '2026-12-28', '2027-01-02', 6),
		        ($1, 'seasonal_naive', 'v1', '2026-12-28', '2027-01-03', 7),
		        ($1, 'seasonal_naive', 'v1', '2026-12-28', '2027-01-04', 5),
		        ($1, 'seasonal_naive', 'v1', '2026-12-28', '2027-01-05', 4),
		        ($1, 'seasonal_naive', 'v1', '2026-12-28', '2027-01-06', 4)`,
		activeID,
	)
	require.NoError(t, err)

	pool, err := db.NewPool(ctx, connStr)
	require.NoError(t, err)
	defer pool.Close()

	store := db.NewStore(pool)
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	prodSvc := products.NewService(products.NewRepository(store))
	stockSvc := stock.NewService(stock.NewRepository(store))
	restockSvc := restock.NewService(restock.NewRepository(store)).WithClock(func() time.Time { return today })
	_, err = restockSvc.EvaluateProduct(ctx, shopID, activeID, restock.TriggerNightly)
	require.NoError(t, err)

	dashSvc := dashboard.NewService(dashboard.NewRepository(store), prodSvc, stockSvc, restockSvc).WithClock(func() time.Time { return today })
	h := dashboard.NewHandler(dashSvc, logger)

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
		pr.Get("/api/v1/dashboard", h.Get)
	})

	req := httptest.NewRequestWithContext(ctx, http.MethodGet, "/api/v1/dashboard", nil)
	req.Header.Set("Authorization", "Bearer "+tok)
	rec := httptest.NewRecorder()
	r.ServeHTTP(rec, req)
	require.Equal(t, http.StatusOK, rec.Code, rec.Body.String())

	var body dashboard.Response
	require.NoError(t, json.Unmarshal(rec.Body.Bytes(), &body))
	require.Len(t, body.Products, 4)
	require.Len(t, body.RecentTransactions, 2)
	require.Len(t, body.Forecasts, 2)
	require.Equal(t, activeID, body.Forecasts[0].ProductID)
	require.Equal(t, []float64{5, 4, 4, 5, 6, 7, 5, 4, 4}, body.Forecasts[0].Values)
	require.Equal(t, coldStartID, body.Forecasts[1].ProductID)
	require.Equal(t, "expected_weekly", body.Forecasts[1].ModelName)
	require.Equal(t, []float64{4, 4, 4, 4, 4, 4, 4}, body.Forecasts[1].Values)
	require.Len(t, body.RestockList, 1)
	require.Equal(t, []int64{slowID}, body.SlowMovingProductIDs)
	require.Equal(t, []int64{newID}, body.NeedsMoreSalesIDs)
}
