package db_test

import (
	"context"
	"database/sql"
	"errors"
	"strconv"
	"testing"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
)

func TestNFR4_WithTxCommitRollbackAndTenantGuard(t *testing.T) {
	connStr, cleanup := startTestPostgres(t)
	defer cleanup()

	sqlDB, err := sql.Open("pgx", connStr)
	require.NoError(t, err)
	require.NoError(t, goose.SetDialect("postgres"))
	require.NoError(t, goose.Up(sqlDB, migrationsDir(t)))
	_, shopID := seedUserAndShop(t, sqlDB, "tx@example.test", "Tx Shop")
	_, otherShopID := seedUserAndShop(t, sqlDB, "other@example.test", "Other Shop")
	require.NoError(t, sqlDB.Close())

	ctx := t.Context()
	pool, err := db.NewPool(ctx, connStr)
	require.NoError(t, err)
	defer pool.Close()

	store := db.NewStore(pool)

	// Guard: non-positive shopID must be rejected before starting a transaction.
	err = store.WithTx(ctx, 0, func(_ context.Context, _ pgx.Tx, _ *sqlc.Queries, _ int64) error {
		t.Fatal("callback must not run for invalid shopID")
		return nil
	})
	require.ErrorIs(t, err, db.ErrInvalidShopID)

	// Commit path: insert two products, check tenant setting, lock in ascending id order.
	var p1, p2 int64
	err = store.WithTx(ctx, shopID, func(txCtx context.Context, tx pgx.Tx, q *sqlc.Queries, sid int64) error {
		require.Equal(t, shopID, sid)

		var currentShop string
		if scanErr := tx.QueryRow(txCtx, `SELECT current_setting('app.current_shop_id')`).Scan(&currentShop); scanErr != nil {
			return scanErr
		}
		require.Equal(t, strconv.FormatInt(shopID, 10), currentShop)

		shop, getErr := q.GetShopByID(txCtx, sid)
		if getErr != nil {
			return getErr
		}
		require.Equal(t, "Tx Shop", shop.Name)

		if scanErr := tx.QueryRow(
			txCtx,
			`INSERT INTO products (shop_id, name, unit, cost_price, selling_price, opening_stock, stock_on_hand)
			 VALUES ($1, 'Peak Milk', 'pack', 2000.00, 2500.00, 10, 10) RETURNING product_id`,
			sid,
		).Scan(&p1); scanErr != nil {
			return scanErr
		}
		if scanErr := tx.QueryRow(
			txCtx,
			`INSERT INTO products (shop_id, name, unit, cost_price, selling_price, opening_stock, stock_on_hand)
			 VALUES ($1, 'Indomie', 'carton', 10000.00, 12000.00, 6, 6) RETURNING product_id`,
			sid,
		).Scan(&p2); scanErr != nil {
			return scanErr
		}

		locked, lockErr := q.LockProductsForUpdate(txCtx, sqlc.LockProductsForUpdateParams{
			ShopID:     sid,
			ProductIds: []int64{p2, p1}, // reverse order input must return ascending product_id order
		})
		if lockErr != nil {
			return lockErr
		}
		require.Len(t, locked, 2)
		require.Equal(t, p1, locked[0].ProductID)
		require.Equal(t, p2, locked[1].ProductID)
		return nil
	})
	require.NoError(t, err)

	// Verify committed products are visible only to shopID, not otherShopID (NFR4 / TC12).
	list, err := store.Queries().ListProductsByShop(ctx, shopID)
	require.NoError(t, err)
	require.Len(t, list, 2)

	otherList, err := store.Queries().ListProductsByShop(ctx, otherShopID)
	require.NoError(t, err)
	require.Empty(t, otherList)

	_, err = store.Queries().GetProductByIDForShop(ctx, sqlc.GetProductByIDForShopParams{
		ShopID:    otherShopID,
		ProductID: p1,
	})
	require.ErrorIs(t, err, pgx.ErrNoRows)

	// Rollback path: error inside fn rolls back all writes.
	sentinelErr := errors.New("simulated failure")
	err = store.WithTx(ctx, shopID, func(txCtx context.Context, tx pgx.Tx, _ *sqlc.Queries, sid int64) error {
		_, execErr := tx.Exec(
			txCtx,
			`INSERT INTO products (shop_id, name, unit, cost_price, selling_price)
			 VALUES ($1, 'Rolled Back Item', 'pack', 100.00, 150.00)`,
			sid,
		)
		require.NoError(t, execErr)
		return sentinelErr
	})
	require.ErrorIs(t, err, sentinelErr)

	afterRollback, err := store.Queries().ListProductsByShop(ctx, shopID)
	require.NoError(t, err)
	require.Len(t, afterRollback, 2, "rolled-back insert must not persist")
}
