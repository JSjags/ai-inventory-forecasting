package db_test

import (
	"database/sql"
	"fmt"
	"math/rand/v2"
	"os"
	"path/filepath"
	"runtime"
	"testing"

	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
)

func stockConsistencySQL(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	require.True(t, ok)
	path := filepath.Clean(filepath.Join(filepath.Dir(file), "..", "..", "..", "..", "..", "db", "checks", "stock_consistency.sql"))
	raw, err := os.ReadFile(path) // #nosec G304 -- constant repo-relative check file in test
	require.NoError(t, err)
	return string(raw)
}

func openMigratedDB(t *testing.T) (*sql.DB, func()) {
	t.Helper()
	connStr, cleanup := startTestPostgres(t)
	sqlDB, err := sql.Open("pgx", connStr)
	require.NoError(t, err)
	require.NoError(t, goose.SetDialect("postgres"))
	require.NoError(t, goose.Up(sqlDB, migrationsDir(t)))
	return sqlDB, func() {
		_ = sqlDB.Close()
		cleanup()
	}
}

func seedUserAndShop(t *testing.T, sqlDB *sql.DB, email, shopName string) (int64, int64) {
	t.Helper()
	ctx := t.Context()
	var userID int64
	err := sqlDB.QueryRowContext(
		ctx,
		`INSERT INTO users (name, email, password_hash) VALUES ($1, $2, $3) RETURNING user_id`,
		"Trader "+shopName, email, "$2a$12$placeholderhashvalueforunittestonly000000000000000000",
	).Scan(&userID)
	require.NoError(t, err)

	var shopID int64
	err = sqlDB.QueryRowContext(
		ctx,
		`INSERT INTO shops (user_id, name) VALUES ($1, $2) RETURNING shop_id`,
		userID, shopName,
	).Scan(&shopID)
	require.NoError(t, err)
	return userID, shopID
}

func TestTR1_StockConsistencyRandomOperations(t *testing.T) {
	sqlDB, cleanup := openMigratedDB(t)
	defer cleanup()

	ctx := t.Context()
	checkSQL := stockConsistencySQL(t)

	_, shop1 := seedUserAndShop(t, sqlDB, "shop1@example.test", "Shop One")
	_, shop2 := seedUserAndShop(t, sqlDB, "shop2@example.test", "Shop Two")

	type prodState struct {
		id     int64
		shopID int64
		stock  int
	}
	seeds := []struct {
		shopID  int64
		name    string
		opening int
	}{
		{shop1, "Peak Milk", 20},
		{shop1, "Indomie", 35},
		{shop2, "Milo", 15},
	}

	products := make([]prodState, 0, len(seeds))
	for _, s := range seeds {
		var pid int64
		err := sqlDB.QueryRowContext(
			ctx,
			`INSERT INTO products (shop_id, name, unit, cost_price, selling_price, opening_stock, stock_on_hand)
			 VALUES ($1, $2, 'pack', 2000.00, 2500.00, $3, $3) RETURNING product_id`,
			s.shopID, s.name, s.opening,
		).Scan(&pid)
		require.NoError(t, err)
		products = append(products, prodState{id: pid, shopID: s.shopID, stock: s.opening})
	}

	// Deterministic pseudo-random sequence of 60 purchases, sales, and physical adjustments.
	rng := rand.New(rand.NewPCG(42, 42)) // #nosec G404 -- deterministic seed required by testing rules
	for step := range 60 {
		idx := rng.IntN(len(products))
		p := &products[idx]
		op := rng.IntN(3)
		day := fmt.Sprintf("2026-12-%02d", (step%28)+1)

		switch op {
		case 0: // purchase
			qty := rng.IntN(10) + 1
			_, err := sqlDB.ExecContext(
				ctx,
				`INSERT INTO transactions (shop_id, product_id, type, quantity, unit, quantity_base, unit_price, amount, transaction_date)
				 VALUES ($1, $2, 'purchase', $3, 'pack', $3, 2000.00, $4, $5)`,
				p.shopID, p.id, qty, qty*2000, day,
			)
			require.NoError(t, err)
			p.stock += qty
			_, err = sqlDB.ExecContext(ctx, `UPDATE products SET stock_on_hand = $1 WHERE product_id = $2`, p.stock, p.id)
			require.NoError(t, err)

		case 1: // sale (bounded by current stock per TR1)
			if p.stock == 0 {
				continue
			}
			qty := rng.IntN(min(p.stock, 8)) + 1
			_, err := sqlDB.ExecContext(
				ctx,
				`INSERT INTO transactions (shop_id, product_id, type, quantity, unit, quantity_base, unit_price, amount, transaction_date)
				 VALUES ($1, $2, 'sale', $3, 'pack', $3, 2500.00, $4, $5)`,
				p.shopID, p.id, qty, qty*2500, day,
			)
			require.NoError(t, err)
			p.stock -= qty
			_, err = sqlDB.ExecContext(ctx, `UPDATE products SET stock_on_hand = $1 WHERE product_id = $2`, p.stock, p.id)
			require.NoError(t, err)

		case 2: // physical stock adjustment
			counted := rng.IntN(40)
			_, err := sqlDB.ExecContext(
				ctx,
				`INSERT INTO stock_adjustments (shop_id, product_id, previous_quantity, counted_quantity, reason)
				 VALUES ($1, $2, $3, $4, 'cycle count')`,
				p.shopID, p.id, p.stock, counted,
			)
			require.NoError(t, err)
			p.stock = counted
			_, err = sqlDB.ExecContext(ctx, `UPDATE products SET stock_on_hand = $1 WHERE product_id = $2`, p.stock, p.id)
			require.NoError(t, err)
		}
	}

	// Healthy DB must return zero drift rows from db/checks/stock_consistency.sql.
	rows, err := sqlDB.QueryContext(ctx, checkSQL)
	require.NoError(t, err)
	defer func() { _ = rows.Close() }()
	require.False(t, rows.Next(), "expected zero rows from stock_consistency.sql on a healthy DB")
	require.NoError(t, rows.Err())

	// Prove the check query catches an unrecorded drift inside a rolled-back transaction.
	tx, err := sqlDB.BeginTx(ctx, nil)
	require.NoError(t, err)
	defer func() { _ = tx.Rollback() }()

	_, err = tx.ExecContext(ctx, `UPDATE products SET stock_on_hand = stock_on_hand + 1 WHERE product_id = $1`, products[0].id)
	require.NoError(t, err)

	driftRows, err := tx.QueryContext(ctx, checkSQL)
	require.NoError(t, err)
	defer func() { _ = driftRows.Close() }()
	require.True(t, driftRows.Next(), "expected stock_consistency.sql to flag an unrecorded drift")
	require.NoError(t, driftRows.Err())
}

func TestTR1_TC6_TC7_SchemaConstraints(t *testing.T) {
	sqlDB, cleanup := openMigratedDB(t)
	defer cleanup()

	ctx := t.Context()
	_, shop1 := seedUserAndShop(t, sqlDB, "c1@example.test", "Constraint Shop 1")
	_, shop2 := seedUserAndShop(t, sqlDB, "c2@example.test", "Constraint Shop 2")

	// Insert a valid product in shop1.
	var productID int64
	err := sqlDB.QueryRowContext(
		ctx,
		`INSERT INTO products (shop_id, name, unit, cost_price, selling_price, opening_stock, stock_on_hand)
		 VALUES ($1, 'Peak Milk', 'pack', 2000.00, 2500.00, 6, 6) RETURNING product_id`,
		shop1,
	).Scan(&productID)
	require.NoError(t, err)

	// TC7 / TR1: negative stock_on_hand rejected by DB CHECK constraint.
	_, err = sqlDB.ExecContext(ctx, `UPDATE products SET stock_on_hand = -1 WHERE product_id = $1`, productID)
	require.Error(t, err, "negative stock_on_hand must be rejected")

	// Duplicate product name (case-insensitive) rejected within same shop.
	_, err = sqlDB.ExecContext(
		ctx,
		`INSERT INTO products (shop_id, name, unit, cost_price, selling_price)
		 VALUES ($1, 'peak milk', 'pack', 2000.00, 2500.00)`,
		shop1,
	)
	require.Error(t, err, "case-insensitive duplicate product name in same shop must be rejected")

	// Same product name in a different shop is allowed (tenant isolation, NFR4).
	_, err = sqlDB.ExecContext(
		ctx,
		`INSERT INTO products (shop_id, name, unit, cost_price, selling_price)
		 VALUES ($1, 'peak milk', 'pack', 2000.00, 2500.00)`,
		shop2,
	)
	require.NoError(t, err)

	// TC6 / TR2: duplicate (shop_id, client_ref) on notes rejected.
	_, err = sqlDB.ExecContext(
		ctx,
		`INSERT INTO notes (shop_id, raw_text, note_type, client_ref)
		 VALUES ($1, 'sold 2 peak milk', 'sale', 'ref-001')`,
		shop1,
	)
	require.NoError(t, err)

	_, err = sqlDB.ExecContext(
		ctx,
		`INSERT INTO notes (shop_id, raw_text, note_type, client_ref)
		 VALUES ($1, 'sold 2 peak milk', 'sale', 'ref-001')`,
		shop1,
	)
	require.Error(t, err, "duplicate (shop_id, client_ref) must be rejected")

	// Same client_ref in a different shop is allowed.
	_, err = sqlDB.ExecContext(
		ctx,
		`INSERT INTO notes (shop_id, raw_text, note_type, client_ref)
		 VALUES ($1, 'sold 2 peak milk', 'sale', 'ref-001')`,
		shop2,
	)
	require.NoError(t, err)

	// transactions_shape CHECK: expense with product_id rejected; expense without product_id accepted.
	_, err = sqlDB.ExecContext(
		ctx,
		`INSERT INTO transactions (shop_id, product_id, type, amount, transaction_date)
		 VALUES ($1, $2, 'expense', 5000.00, '2026-12-15')`,
		shop1, productID,
	)
	require.Error(t, err, "expense transaction with product_id must be rejected")

	_, err = sqlDB.ExecContext(
		ctx,
		`INSERT INTO transactions (shop_id, type, amount, transaction_date)
		 VALUES ($1, 'expense', 5000.00, '2026-12-15')`,
		shop1,
	)
	require.NoError(t, err)

	// transactions_shape CHECK: sale without product_id rejected.
	_, err = sqlDB.ExecContext(
		ctx,
		`INSERT INTO transactions (shop_id, type, quantity, unit, quantity_base, amount, transaction_date)
		 VALUES ($1, 'sale', 1, 'pack', 1, 2500.00, '2026-12-15')`,
		shop1,
	)
	require.Error(t, err, "sale transaction without product_id must be rejected")
}
