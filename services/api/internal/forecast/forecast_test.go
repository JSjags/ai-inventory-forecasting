package forecast_test

import (
	"context"
	"database/sql"
	"io"
	"log/slog"
	"path/filepath"
	"runtime"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/forecast"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/mlclient"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	_ "github.com/jackc/pgx/v5/stdlib"
	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

type toggleMLClient struct {
	fail bool
	mock *mlclient.MockClient
}

func (c *toggleMLClient) Extract(ctx context.Context, text string) (mlclient.ExtractResponse, error) {
	return c.mock.Extract(ctx, text)
}

func (c *toggleMLClient) Forecast(ctx context.Context, req mlclient.ForecastRequest) (mlclient.ForecastResponse, error) {
	if c.fail {
		return mlclient.ForecastResponse{}, &mlclient.ErrUnavailable{Operation: "forecast", Status: 503}
	}
	return c.mock.Forecast(ctx, req)
}

func (c *toggleMLClient) Health(ctx context.Context) (mlclient.HealthResponse, error) {
	return c.mock.Health(ctx)
}

// TestFR7_TC10_ForecastShopMLSuccessAndFallback verifies E09-S1 & E09-S3:
// - Daily sales zero-filled cleanly
// - ML /forecast persists forecasts idempotently (re-running same day doesn't duplicate)
// - When ML /forecast fails (TC10), Go falls back to seasonal naive without crashing and preserves prior forecasts.
func TestFR7_TC10_ForecastShopMLSuccessAndFallback(t *testing.T) {
	ctx := t.Context()

	ctr, err := postgres.Run(
		ctx,
		"postgres:17",
		postgres.WithDatabase("fyp_forecast_test"),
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

	var userID, shopID, peakID int64
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO users (name, email, password_hash) VALUES ('Trader', 'fc@example.test', 'hash') RETURNING user_id`,
	).Scan(&userID))
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO shops (user_id, name, restock_interval_days, service_level, timezone)
		 VALUES ($1, 'Forecast Shop', 7, 0.950, 'Africa/Lagos') RETURNING shop_id`,
		userID,
	).Scan(&shopID))
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO products (shop_id, name, unit, purchase_unit, unit_conversions, cost_price, selling_price, opening_stock, stock_on_hand, lead_time_days)
		 VALUES ($1, 'Peak milk', 'pack', 'carton', '{"carton": 12}'::jsonb, 2500.00, 3000.00, 10, 10, 2)
		 RETURNING product_id`,
		shopID,
	).Scan(&peakID))

	// Seed 14 days of sales ending 2026-12-28 (leaving 1 zero-sales day in the middle to test zero-filling).
	today := time.Date(2026, 12, 28, 2, 0, 0, 0, time.UTC)
	for i := range 14 {
		if i == 5 {
			continue // zero-sales day
		}
		day := today.AddDate(0, 0, -(13 - i))
		_, err = sqlDB.ExecContext(ctx,
			`INSERT INTO transactions (shop_id, product_id, type, quantity, unit, quantity_base, amount, transaction_date)
			 VALUES ($1, $2, 'sale', 5, 'pack', 5, 15000, $3)`,
			shopID, peakID, day.Format("2006-01-02"),
		)
		require.NoError(t, err)
	}

	pool, err := db.NewPool(ctx, connStr)
	require.NoError(t, err)
	defer pool.Close()

	store := db.NewStore(pool)
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	ml := &toggleMLClient{mock: mlclient.NewMockClient()}
	restockSvc := restock.NewService(restock.NewRepository(store)).WithClock(func() time.Time { return today })
	fcSvc := forecast.NewService(forecast.NewRepository(store), ml, restockSvc, logger).WithClock(func() time.Time { return today })

	// 1. Happy path ML /forecast (horizon = L(2) + R(7) = 9 days).
	sum1, err := fcSvc.ForecastShop(ctx, shopID)
	require.NoError(t, err)
	require.False(t, sum1.UsedFallback)
	require.Equal(t, 1, sum1.ProductsEvaluated)
	require.Equal(t, 9, sum1.ForecastsSaved)
	require.Equal(t, 1, sum1.RecommendationsNew)

	// Re-running on same day is idempotent (row count stays 9).
	_, err = fcSvc.ForecastShop(ctx, shopID)
	require.NoError(t, err)
	var rowCount int
	require.NoError(t, sqlDB.QueryRowContext(ctx, `SELECT COUNT(*) FROM forecasts WHERE product_id = $1`, peakID).Scan(&rowCount))
	require.Equal(t, 9, rowCount)

	// 2. TC10: Advance to next day and fail ML /forecast -> Go seasonal-naive fallback runs cleanly
	// and preserves previous day's forecasts.
	tomorrow := today.AddDate(0, 0, 1)
	fcSvc.WithClock(func() time.Time { return tomorrow })
	restockSvc.WithClock(func() time.Time { return tomorrow })
	ml.fail = true

	sum2, err := fcSvc.ForecastShop(ctx, shopID)
	require.NoError(t, err)
	require.True(t, sum2.UsedFallback)
	require.Equal(t, 9, sum2.ForecastsSaved)

	var totalRows int
	require.NoError(t, sqlDB.QueryRowContext(ctx, `SELECT COUNT(*) FROM forecasts WHERE product_id = $1`, peakID).Scan(&totalRows))
	require.Equal(t, 18, totalRows, "previous forecasts kept alongside new Go fallback forecasts")
}
