package products

import (
	"context"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
)

// Repository provides tenant-scoped PostgreSQL access for products (E03-S1, SECURITY.md S5).
// Every exported method takes (ctx context.Context, shopID int64, ...) as its first two args.
type Repository struct {
	store *db.Store
}

// NewRepository creates a product repository backed by store.
func NewRepository(store *db.Store) *Repository {
	return &Repository{store: store}
}

// List returns all active (non-archived) products for shopID.
func (r *Repository) List(ctx context.Context, shopID int64) ([]sqlc.Product, error) {
	return r.store.Queries().ListProductsByShop(ctx, shopID)
}

// Get returns a single active product owned by shopID, or pgx.ErrNoRows if missing / other shop.
func (r *Repository) Get(ctx context.Context, shopID, productID int64) (sqlc.Product, error) {
	return r.store.Queries().GetProductByIDForShop(ctx, sqlc.GetProductByIDForShopParams{
		ShopID:    shopID,
		ProductID: productID,
	})
}

// Create inserts a new product for shopID inside WithTx, setting both opening_stock and stock_on_hand.
func (r *Repository) Create(ctx context.Context, shopID int64, params sqlc.CreateProductParams) (sqlc.Product, error) {
	params.ShopID = shopID
	var created sqlc.Product
	err := r.store.WithTx(ctx, shopID, func(txCtx context.Context, _ pgx.Tx, q *sqlc.Queries, sid int64) error {
		params.ShopID = sid
		var createErr error
		created, createErr = q.CreateProduct(txCtx, params)
		return createErr
	})
	return created, err
}

// Update applies a partial update to an active product belonging to shopID inside WithTx.
func (r *Repository) Update(ctx context.Context, shopID int64, params sqlc.UpdateProductForShopParams) (sqlc.Product, error) {
	params.ShopID = shopID
	var updated sqlc.Product
	err := r.store.WithTx(ctx, shopID, func(txCtx context.Context, _ pgx.Tx, q *sqlc.Queries, sid int64) error {
		params.ShopID = sid
		var updErr error
		updated, updErr = q.UpdateProductForShop(txCtx, params)
		return updErr
	})
	return updated, err
}
