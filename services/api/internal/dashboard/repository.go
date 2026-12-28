package dashboard

import (
	"context"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5/pgtype"
)

// Repository provides tenant-scoped queries for the shop dashboard (FR9, SECURITY.md S5).
// Every exported method accepts (ctx context.Context, shopID int64, ...) as its first two arguments.
type Repository struct {
	store *db.Store
}

// NewRepository constructs a dashboard repository.
func NewRepository(store *db.Store) *Repository {
	return &Repository{store: store}
}

// ListLatestForecasts returns the latest forecast series strictly after asOfDate for shopID.
func (r *Repository) ListLatestForecasts(ctx context.Context, shopID int64, asOfDate time.Time) ([]sqlc.ListLatestForecastsForShopRow, error) {
	return r.store.Queries().ListLatestForecastsForShop(ctx, sqlc.ListLatestForecastsForShopParams{
		ShopID:     shopID,
		TargetDate: pgtype.Date{Time: asOfDate, Valid: true},
	})
}

// ListLastSaleDates returns per-product last sale date and total sale count for shopID.
func (r *Repository) ListLastSaleDates(ctx context.Context, shopID int64) ([]sqlc.ListLastSaleDatesForShopRow, error) {
	return r.store.Queries().ListLastSaleDatesForShop(ctx, shopID)
}
