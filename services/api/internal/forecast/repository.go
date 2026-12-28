package forecast

import (
	"context"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgtype"
)

// Repository provides tenant-scoped PostgreSQL access for forecasting (E09-S1, E09-S3, SECURITY.md S5).
// Every exported method takes (ctx context.Context, shopID int64, ...) as its first two parameters.
type Repository struct {
	store *db.Store
}

// NewRepository creates a forecast repository backed by store.
func NewRepository(store *db.Store) *Repository {
	return &Repository{store: store}
}

// GetShop returns shop settings (timezone, restock_interval_days, service_level).
func (r *Repository) GetShop(ctx context.Context, shopID int64) (sqlc.Shop, error) {
	return r.store.Queries().GetShopByID(ctx, shopID)
}

// ListProducts returns active products owned by shopID.
func (r *Repository) ListProducts(ctx context.Context, shopID int64) ([]sqlc.Product, error) {
	return r.store.Queries().ListProductsByShop(ctx, shopID)
}

// ListDailySales returns chronological daily summed base-unit sales for productID.
func (r *Repository) ListDailySales(ctx context.Context, shopID, productID int64) ([]sqlc.ListDailySalesForProductRow, error) {
	return r.store.Queries().ListDailySalesForProduct(ctx, sqlc.ListDailySalesForProductParams{
		ShopID:    shopID,
		ProductID: pgtype.Int8{Int64: productID, Valid: true},
	})
}

// SaveForecasts upserts forecast rows for shopID inside a single DB transaction (idempotent per product/model/made_on/target_date).
func (r *Repository) SaveForecasts(ctx context.Context, shopID int64, items []sqlc.UpsertForecastParams) error {
	if len(items) == 0 {
		return nil
	}
	return r.store.WithTx(ctx, shopID, func(txCtx context.Context, _ pgx.Tx, q *sqlc.Queries, _ int64) error {
		for _, item := range items {
			if err := q.UpsertForecast(txCtx, item); err != nil {
				return err
			}
		}
		return nil
	})
}

// ListLatestForShop returns the latest forecast series strictly after asOfDate for every active product in shopID.
func (r *Repository) ListLatestForShop(ctx context.Context, shopID int64, asOfDate time.Time) ([]sqlc.ListLatestForecastsForShopRow, error) {
	return r.store.Queries().ListLatestForecastsForShop(ctx, sqlc.ListLatestForecastsForShopParams{
		ShopID:     shopID,
		TargetDate: pgtype.Date{Time: asOfDate, Valid: true},
	})
}
