package db

import (
	"context"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
)

// TenantRepository exposes tenant-scoped read operations. Every exported method MUST accept
// (ctx context.Context, shopID int64, ...) as its first two arguments (SECURITY.md S5, E02-S3).
type TenantRepository struct {
	store *Store
}

// NewTenantRepository creates a tenant-scoped repository backed by store.
func NewTenantRepository(store *Store) *TenantRepository {
	return &TenantRepository{store: store}
}

// GetShop returns the shop matching shopID.
func (r *TenantRepository) GetShop(ctx context.Context, shopID int64) (sqlc.Shop, error) {
	return r.store.Queries().GetShopByID(ctx, shopID)
}

// ListProducts returns all active products owned by shopID.
func (r *TenantRepository) ListProducts(ctx context.Context, shopID int64) ([]sqlc.Product, error) {
	return r.store.Queries().ListProductsByShop(ctx, shopID)
}

// GetProduct returns one product only if it belongs to shopID; cross-shop lookups return pgx.ErrNoRows (404).
func (r *TenantRepository) GetProduct(ctx context.Context, shopID, productID int64) (sqlc.Product, error) {
	return r.store.Queries().GetProductByIDForShop(ctx, sqlc.GetProductByIDForShopParams{
		ShopID:    shopID,
		ProductID: productID,
	})
}
