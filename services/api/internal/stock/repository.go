package stock

import (
	"context"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgtype"
)

// Repository provides tenant-scoped PostgreSQL access for stock adjustments and transaction listing
// (E03-S3, SECURITY.md S5). Every exported method takes (ctx context.Context, shopID int64, ...).
type Repository struct {
	store *db.Store
}

// NewRepository creates a stock repository backed by store.
func NewRepository(store *db.Store) *Repository {
	return &Repository{store: store}
}

// RecordAdjustment locks the product row FOR UPDATE inside WithTx, records previous_quantity and
// counted_quantity in stock_adjustments, updates products.stock_on_hand, and returns the updated product.
func (r *Repository) RecordAdjustment(
	ctx context.Context,
	shopID, productID int64,
	countedQuantity pgtype.Numeric,
	reason pgtype.Text,
) (sqlc.Product, error) {
	var updated sqlc.Product
	err := r.store.WithTx(ctx, shopID, func(txCtx context.Context, _ pgx.Tx, q *sqlc.Queries, sid int64) error {
		locked, lockErr := q.LockProductsDetailedForUpdate(txCtx, sqlc.LockProductsDetailedForUpdateParams{
			ShopID:     sid,
			ProductIds: []int64{productID},
		})
		if lockErr != nil {
			return lockErr
		}
		if len(locked) == 0 {
			return httpx.NotFound("product_not_found", "Product not found.")
		}
		prev := locked[0].StockOnHand

		if _, adjErr := q.InsertStockAdjustment(txCtx, sqlc.InsertStockAdjustmentParams{
			ShopID:           sid,
			ProductID:        productID,
			PreviousQuantity: prev,
			CountedQuantity:  countedQuantity,
			Reason:           reason,
		}); adjErr != nil {
			return adjErr
		}

		var updErr error
		updated, updErr = q.UpdateProductStockOnHand(txCtx, sqlc.UpdateProductStockOnHandParams{
			ShopID:      sid,
			ProductID:   productID,
			StockOnHand: countedQuantity,
		})
		return updErr
	})
	return updated, err
}

// ListTransactions returns recent transactions for shopID optionally filtered strictly before beforeDate.
func (r *Repository) ListTransactions(
	ctx context.Context,
	shopID int64,
	limit int32,
	beforeDate pgtype.Date,
) ([]sqlc.Transaction, error) {
	return r.store.Queries().ListTransactionsForShop(ctx, sqlc.ListTransactionsForShopParams{
		ShopID:     shopID,
		BeforeDate: beforeDate,
		PageLimit:  limit,
	})
}
