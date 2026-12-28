package scheduler_test

import (
	"context"
	"database/sql"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"runtime"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/forecast"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/mlclient"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/scheduler"
	_ "github.com/jackc/pgx/v5/stdlib"
	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

func TestE09S4_TC13_InternalNightlyJobAuthAndExecution(t *testing.T) {
	ctx := t.Context()

	ctr, err := postgres.Run(
		ctx,
		"postgres:17",
		postgres.WithDatabase("fyp_sched_test"),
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
		`INSERT INTO users (name, email, password_hash) VALUES ('Trader', 'sched@example.test', 'hash') RETURNING user_id`,
	).Scan(&userID))
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO shops (user_id, name, restock_interval_days, service_level) VALUES ($1, 'Sched Shop', 7, 0.950) RETURNING shop_id`,
		userID,
	).Scan(&shopID))
	require.NoError(t, sqlDB.QueryRowContext(ctx,
		`INSERT INTO products (shop_id, name, unit, purchase_unit, unit_conversions, cost_price, selling_price, opening_stock, stock_on_hand, lead_time_days, expected_weekly_sales)
		 VALUES ($1, 'Peak milk', 'pack', 'carton', '{"carton": 12}'::jsonb, 2500.00, 3000.00, 5, 5, 2, 35)
		 RETURNING product_id`,
		shopID,
	).Scan(&productID))

	pool, err := db.NewPool(ctx, connStr)
	require.NoError(t, err)
	defer pool.Close()

	store := db.NewStore(pool)
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	today := time.Date(2026, 12, 28, 2, 0, 0, 0, time.UTC)
	restockSvc := restock.NewService(restock.NewRepository(store)).WithClock(func() time.Time { return today })
	fcSvc := forecast.NewService(forecast.NewRepository(store), mlclient.NewMockClient(), restockSvc, logger).WithClock(func() time.Time { return today })

	const secretKey = "internal-test-key-xyz"
	runner := scheduler.NewRunner(store, fcSvc, secretKey, "0 2 * * *", false, logger)
	require.NoError(t, runner.Start())
	defer runner.Stop()

	// 1. Missing X-Internal-Key -> 401 (TC13).
	reqMissing := httptest.NewRequestWithContext(ctx, http.MethodPost, "/internal/jobs/nightly?sync=true", nil)
	recMissing := httptest.NewRecorder()
	runner.TriggerNightlyHandler(recMissing, reqMissing)
	require.Equal(t, http.StatusUnauthorized, recMissing.Code)

	// 2. Wrong X-Internal-Key -> 403 (TC13).
	reqWrong := httptest.NewRequestWithContext(ctx, http.MethodPost, "/internal/jobs/nightly?sync=true", nil)
	reqWrong.Header.Set("X-Internal-Key", "wrong-key")
	recWrong := httptest.NewRecorder()
	runner.TriggerNightlyHandler(recWrong, reqWrong)
	require.Equal(t, http.StatusForbidden, recWrong.Code)

	// 3. Valid X-Internal-Key -> 202 and persists forecasts + pending recommendation.
	reqOK := httptest.NewRequestWithContext(ctx, http.MethodPost, "/internal/jobs/nightly?sync=true", nil)
	reqOK.Header.Set("X-Internal-Key", secretKey)
	recOK := httptest.NewRecorder()
	runner.TriggerNightlyHandler(recOK, reqOK)
	require.Equal(t, http.StatusAccepted, recOK.Code)

	var fcCount, recCount int
	require.NoError(t, sqlDB.QueryRowContext(ctx, `SELECT COUNT(*) FROM forecasts WHERE product_id = $1`, productID).Scan(&fcCount))
	require.NoError(t, sqlDB.QueryRowContext(ctx, `SELECT COUNT(*) FROM restock_recommendations WHERE product_id = $1 AND status = 'pending'`, productID).Scan(&recCount))
	require.Equal(t, 9, fcCount)
	require.Equal(t, 1, recCount)
}
