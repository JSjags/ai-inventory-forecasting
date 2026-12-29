package stock_test

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"sync"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/stock"
	"github.com/jackc/pgx/v5"
	_ "github.com/jackc/pgx/v5/stdlib"
	"github.com/pressly/goose/v3"
	"github.com/shopspring/decimal"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

type stockTestEnv struct {
	store   *db.Store
	sqlDB   *sql.DB
	shopID  int64
	cleanup func()
}

func repoRoot(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	require.True(t, ok)
	return filepath.Clean(filepath.Join(filepath.Dir(file), "..", "..", "..", ".."))
}

func newStockTestEnv(t *testing.T) *stockTestEnv {
	t.Helper()
	ctx := t.Context()

	ctr, err := postgres.Run(
		ctx,
		"postgres:17",
		postgres.WithDatabase("fyp_stock_test"),
		postgres.WithUsername("fyp"),
		postgres.WithPassword("fyp_test"),
		testcontainers.WithWaitStrategy(
			wait.ForLog("database system is ready to accept connections").
				WithOccurrence(2).
				WithStartupTimeout(60*time.Second),
		),
	)
	require.NoError(t, err)

	connStr, err := ctr.ConnectionString(ctx, "sslmode=disable")
	require.NoError(t, err)

	migDir := filepath.Join(repoRoot(t), "db", "migrations")
	sqlDB, err := sql.Open("pgx", connStr)
	require.NoError(t, err)
	require.NoError(t, goose.SetDialect("postgres"))
	require.NoError(t, goose.Up(sqlDB, migDir))

	var userID, shopID int64
	err = sqlDB.QueryRowContext(
		ctx,
		`INSERT INTO users (name, email, password_hash) VALUES ('Trader', 'ledger@example.test', 'hash') RETURNING user_id`,
	).Scan(&userID)
	require.NoError(t, err)
	err = sqlDB.QueryRowContext(
		ctx,
		`INSERT INTO shops (user_id, name) VALUES ($1, 'Ledger Shop') RETURNING shop_id`,
		userID,
	).Scan(&shopID)
	require.NoError(t, err)

	pool, err := db.NewPool(ctx, connStr)
	require.NoError(t, err)

	return &stockTestEnv{
		store:  db.NewStore(pool),
		sqlDB:  sqlDB,
		shopID: shopID,
		cleanup: func() {
			_ = sqlDB.Close()
			pool.Close()
			termCtx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
			defer cancel()
			_ = ctr.Terminate(termCtx)
		},
	}
}

func (e *stockTestEnv) seedProduct(t *testing.T, name, unit, conversionsJSON string, opening float64) int64 {
	t.Helper()
	var pid int64
	err := e.sqlDB.QueryRowContext(
		t.Context(),
		`INSERT INTO products (shop_id, name, unit, unit_conversions, cost_price, selling_price, opening_stock, stock_on_hand)
		 VALUES ($1, $2, $3, $4::jsonb, 2500.00, 3000.00, $5, $5)
		 RETURNING product_id`,
		e.shopID, name, unit, conversionsJSON, opening,
	).Scan(&pid)
	require.NoError(t, err)
	return pid
}

func (e *stockTestEnv) assertStockConsistencyZeroRows(t *testing.T) {
	t.Helper()
	root, err := os.OpenRoot(repoRoot(t))
	require.NoError(t, err)
	defer func() { _ = root.Close() }()

	sqlBytes, err := root.ReadFile("db/checks/stock_consistency.sql")
	require.NoError(t, err)

	rows, err := e.sqlDB.QueryContext(t.Context(), string(sqlBytes))
	require.NoError(t, err)
	defer func() { _ = rows.Close() }()

	driftCount := 0
	for rows.Next() {
		driftCount++
	}
	require.NoError(t, rows.Err())
	require.Equal(t, 0, driftCount, "stock_consistency.sql must return zero rows")
}

// TestTR11_UnitConversionTwoCartonsTo24Packs verifies E03-S2 unit conversion:
// purchase of 2 cartons adds 24 packs when 1 carton = 12 packs.
func TestTR11_UnitConversionTwoCartonsTo24Packs(t *testing.T) {
	env := newStockTestEnv(t)
	defer env.cleanup()

	peakID := env.seedProduct(t, "Peak milk", "pack", `{"carton": 12}`, 10)
	unitPrice := decimal.NewFromInt(30000)

	var res stock.ApplyResult
	err := env.store.WithTx(t.Context(), env.shopID, func(ctx context.Context, tx pgx.Tx, _ *sqlc.Queries, sid int64) error {
		var applyErr error
		res, applyErr = stock.Apply(ctx, tx, sid, []stock.Entry{
			{
				ProductID:       &peakID,
				Type:            stock.TypePurchase,
				Quantity:        decimal.NewFromInt(2),
				Unit:            "carton",
				UnitPrice:       &unitPrice,
				Amount:          decimal.NewFromInt(60000),
				TransactionDate: time.Date(2026, 12, 28, 0, 0, 0, 0, time.UTC),
			},
		})
		return applyErr
	})
	require.NoError(t, err)
	require.Len(t, res.Transactions, 1)
	require.Len(t, res.UpdatedStock, 1)
	require.Equal(t, "34", res.UpdatedStock[0].StockOnHand.String())

	var qty, qtyBase, stockOnHand float64
	err = env.sqlDB.QueryRowContext(
		t.Context(),
		`SELECT t.quantity::double precision, t.quantity_base::double precision, p.stock_on_hand::double precision
		 FROM transactions t JOIN products p ON p.product_id = t.product_id
		 WHERE t.transaction_id = $1`,
		res.Transactions[0].TransactionID,
	).Scan(&qty, &qtyBase, &stockOnHand)
	require.NoError(t, err)
	require.InDelta(t, 2.0, qty, 1e-6)
	require.InDelta(t, 24.0, qtyBase, 1e-6)
	require.InDelta(t, 34.0, stockOnHand, 1e-6)

	env.assertStockConsistencyZeroRows(t)
}

// TestTC7_InsufficientStockReturns422 verifies E03-S2 TC7:
// a sale larger than stock returns *stock.ErrInsufficientStock, rolls back the transaction,
// and maps via httpx.WriteError to HTTP 422 with product/requested/available details.
func TestTC7_InsufficientStockReturns422(t *testing.T) {
	env := newStockTestEnv(t)
	defer env.cleanup()

	peakID := env.seedProduct(t, "Peak milk", "pack", `{"carton": 12}`, 5)

	err := env.store.WithTx(t.Context(), env.shopID, func(ctx context.Context, tx pgx.Tx, _ *sqlc.Queries, sid int64) error {
		_, applyErr := stock.Apply(ctx, tx, sid, []stock.Entry{
			{
				ProductID:       &peakID,
				Type:            stock.TypeSale,
				Quantity:        decimal.NewFromInt(8),
				Unit:            "pack",
				Amount:          decimal.NewFromInt(24000),
				TransactionDate: time.Date(2026, 12, 28, 0, 0, 0, 0, time.UTC),
			},
		})
		return applyErr
	})
	require.Error(t, err)

	var insErr *stock.ErrInsufficientStock
	require.ErrorAs(t, err, &insErr)
	require.Equal(t, peakID, insErr.ProductID)
	require.Equal(t, "Peak milk", insErr.ProductName)
	require.Equal(t, "8", insErr.Requested.String())
	require.Equal(t, "5", insErr.Available.String())

	// Verify HTTP 422 mapping via httpx.WriteError.
	rec := httptest.NewRecorder()
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	httpx.WriteError(rec, logger, err)
	require.Equal(t, http.StatusUnprocessableEntity, rec.Code)

	var envBody httpx.ErrorEnvelope
	require.NoError(t, json.Unmarshal(rec.Body.Bytes(), &envBody))
	require.Equal(t, "insufficient_stock", envBody.Error.Code)
	require.Equal(t, float64(peakID), envBody.Error.Details["product_id"])
	require.Equal(t, "Peak milk", envBody.Error.Details["product_name"])
	require.Equal(t, float64(8), envBody.Error.Details["requested"])
	require.Equal(t, float64(5), envBody.Error.Details["available"])

	// Confirm rollback: stock remains 5 and zero transactions were persisted.
	var txCount int
	var stockVal float64
	require.NoError(t, env.sqlDB.QueryRowContext(t.Context(), `SELECT COUNT(*) FROM transactions`).Scan(&txCount))
	require.NoError(t, env.sqlDB.QueryRowContext(t.Context(), `SELECT stock_on_hand::double precision FROM products WHERE product_id = $1`, peakID).Scan(&stockVal))
	require.Equal(t, 0, txCount)
	require.InDelta(t, 5.0, stockVal, 1e-6)
	env.assertStockConsistencyZeroRows(t)
}

// TestTR1_ConcurrentSalesNeverNegativeStock verifies E03-S2 concurrency invariant:
// two simultaneous sales of 7 packs against opening stock 10 result in exactly one success
// (leaving 3 packs) and one ErrInsufficientStock, with zero deadlocks across multi-item locks.
func TestTR1_ConcurrentSalesNeverNegativeStock(t *testing.T) {
	env := newStockTestEnv(t)
	defer env.cleanup()

	peakID := env.seedProduct(t, "Peak milk", "pack", `{"carton": 12}`, 10)
	indomieID := env.seedProduct(t, "Indomie", "pack", `{"carton": 40}`, 20)

	start := make(chan struct{})
	errs := make([]error, 2)
	var wg sync.WaitGroup

	// Launch two concurrent goroutines referencing products in opposite order to also verify
	// ascending FOR UPDATE locking prevents deadlocks (DATA_MODEL invariant 3).
	orders := [2][]stock.Entry{
		{
			{ProductID: &peakID, Type: stock.TypeSale, Quantity: decimal.NewFromInt(7), Unit: "pack", Amount: decimal.NewFromInt(21000), TransactionDate: time.Date(2026, 12, 28, 0, 0, 0, 0, time.UTC)},
			{ProductID: &indomieID, Type: stock.TypeSale, Quantity: decimal.NewFromInt(2), Unit: "pack", Amount: decimal.NewFromInt(800), TransactionDate: time.Date(2026, 12, 28, 0, 0, 0, 0, time.UTC)},
		},
		{
			{ProductID: &indomieID, Type: stock.TypeSale, Quantity: decimal.NewFromInt(2), Unit: "pack", Amount: decimal.NewFromInt(800), TransactionDate: time.Date(2026, 12, 28, 0, 0, 0, 0, time.UTC)},
			{ProductID: &peakID, Type: stock.TypeSale, Quantity: decimal.NewFromInt(7), Unit: "pack", Amount: decimal.NewFromInt(21000), TransactionDate: time.Date(2026, 12, 28, 0, 0, 0, 0, time.UTC)},
		},
	}

	for i := range 2 {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			<-start
			errs[idx] = env.store.WithTx(t.Context(), env.shopID, func(ctx context.Context, tx pgx.Tx, _ *sqlc.Queries, sid int64) error {
				_, applyErr := stock.Apply(ctx, tx, sid, orders[idx])
				return applyErr
			})
		}(i)
	}
	close(start)
	wg.Wait()

	successes := 0
	insufficients := 0
	for _, e := range errs {
		if e == nil {
			successes++
			continue
		}
		var insErr *stock.ErrInsufficientStock
		if errors.As(e, &insErr) {
			insufficients++
		} else {
			t.Fatalf("unexpected error in concurrent sale: %v", e)
		}
	}
	require.Equal(t, 1, successes, "exactly one concurrent sale must succeed")
	require.Equal(t, 1, insufficients, "exactly one concurrent sale must fail with ErrInsufficientStock")

	var peakStock, indomieStock float64
	require.NoError(t, env.sqlDB.QueryRowContext(t.Context(), `SELECT stock_on_hand::double precision FROM products WHERE product_id = $1`, peakID).Scan(&peakStock))
	require.NoError(t, env.sqlDB.QueryRowContext(t.Context(), `SELECT stock_on_hand::double precision FROM products WHERE product_id = $1`, indomieID).Scan(&indomieStock))
	require.InDelta(t, 3.0, peakStock, 1e-6)
	require.InDelta(t, 18.0, indomieStock, 1e-6)

	env.assertStockConsistencyZeroRows(t)
}


func TestTR11_ConvertToBaseUnitSpellingAliases(t *testing.T) {
	conversions := map[string]decimal.Decimal{
		"carton": decimal.NewFromInt(40),
	}

	// "sachet" (normalized) must match saved base unit "satchet" with factor 1.
	got, err := stock.ConvertToBaseUnit(decimal.NewFromInt(4), "sachet", "satchet", conversions)
	require.NoError(t, err)
	require.True(t, got.Equal(decimal.NewFromInt(4)), "got %s", got)

	// Plural/alias conversion unit ("ctns" / "cartons") must resolve "carton": 40.
	gotCarton, err := stock.ConvertToBaseUnit(decimal.NewFromInt(2), "ctns", "satchet", conversions)
	require.NoError(t, err)
	require.True(t, gotCarton.Equal(decimal.NewFromInt(80)), "got %s", gotCarton)
}
