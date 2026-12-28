package restock

import (
	"context"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgtype"
)

// Repository provides tenant-scoped PostgreSQL access for restock recommendations (E10-S2, S5).
// Every exported method accepts (ctx context.Context, shopID int64, ...) as its first two arguments.
type Repository struct {
	store *db.Store
}

// NewRepository creates a restock repository backed by store.
func NewRepository(store *db.Store) *Repository {
	return &Repository{store: store}
}

// GetShop returns shop restock settings for shopID.
func (r *Repository) GetShop(ctx context.Context, shopID int64) (sqlc.Shop, error) {
	return r.store.Queries().GetShopByID(ctx, shopID)
}

// GetProduct returns an active product belonging to shopID.
func (r *Repository) GetProduct(ctx context.Context, shopID, productID int64) (sqlc.Product, error) {
	return r.store.Queries().GetProductByIDForShop(ctx, sqlc.GetProductByIDForShopParams{
		ShopID:    shopID,
		ProductID: productID,
	})
}

// GetRecommendation returns a recommendation belonging to shopID.
func (r *Repository) GetRecommendation(ctx context.Context, shopID, recommendationID int64) (sqlc.GetRecommendationForShopRow, error) {
	return r.store.Queries().GetRecommendationForShop(ctx, sqlc.GetRecommendationForShopParams{
		ShopID:           shopID,
		RecommendationID: recommendationID,
	})
}

// ListOpenRecommendations returns all pending and ordered recommendations for active products in shopID.
func (r *Repository) ListOpenRecommendations(ctx context.Context, shopID int64) ([]sqlc.ListOpenRecommendationsForShopRow, error) {
	return r.store.Queries().ListOpenRecommendationsForShop(ctx, shopID)
}

// GetOnOrderQuantity returns total base-unit order_quantity currently in status='ordered' for productID.
func (r *Repository) GetOnOrderQuantity(ctx context.Context, shopID, productID int64) (pgtype.Numeric, error) {
	return r.store.Queries().GetOnOrderQuantityForProduct(ctx, sqlc.GetOnOrderQuantityForProductParams{
		ShopID:    shopID,
		ProductID: productID,
	})
}

// ListRecentActualLeadDays returns up to 10 most recent positive actual_lead_days values (newest first).
func (r *Repository) ListRecentActualLeadDays(ctx context.Context, shopID, productID int64) ([]pgtype.Int4, error) {
	return r.store.Queries().ListRecentActualLeadDaysForProduct(ctx, sqlc.ListRecentActualLeadDaysForProductParams{
		ShopID:    shopID,
		ProductID: productID,
	})
}

// ListLatestForecasts returns the latest made_on forecast series strictly after asOfDate.
func (r *Repository) ListLatestForecasts(ctx context.Context, shopID, productID int64, asOfDate time.Time) ([]sqlc.ListLatestForecastsForProductRow, error) {
	return r.store.Queries().ListLatestForecastsForProduct(ctx, sqlc.ListLatestForecastsForProductParams{
		ShopID:     shopID,
		ProductID:  productID,
		TargetDate: pgtype.Date{Time: asOfDate, Valid: true},
	})
}

// ListDailySales returns daily summed sale base units for productID ordered chronologically.
func (r *Repository) ListDailySales(ctx context.Context, shopID, productID int64) ([]sqlc.ListDailySalesForProductRow, error) {
	return r.store.Queries().ListDailySalesForProduct(ctx, sqlc.ListDailySalesForProductParams{
		ShopID:    shopID,
		ProductID: pgtype.Int8{Int64: productID, Valid: true},
	})
}

// ListOneDayAheadErrors returns up to 28 recent (actual - predicted) 1-day-ahead forecast errors.
func (r *Repository) ListOneDayAheadErrors(ctx context.Context, shopID, productID int64, asOfDate time.Time) ([]sqlc.ListOneDayAheadForecastErrorsForProductRow, error) {
	return r.store.Queries().ListOneDayAheadForecastErrorsForProduct(ctx, sqlc.ListOneDayAheadForecastErrorsForProductParams{
		ShopID:     shopID,
		ProductID:  productID,
		TargetDate: pgtype.Date{Time: asOfDate, Valid: true},
	})
}

// UpsertPending saves or refreshes the single pending recommendation for productID inside WithTx.
func (r *Repository) UpsertPending(ctx context.Context, shopID int64, params sqlc.UpsertPendingRecommendationParams) (sqlc.RestockRecommendation, error) {
	var rec sqlc.RestockRecommendation
	err := r.store.WithTx(ctx, shopID, func(txCtx context.Context, _ pgx.Tx, q *sqlc.Queries, _ int64) error {
		var upsertErr error
		rec, upsertErr = q.UpsertPendingRecommendation(txCtx, params)
		return upsertErr
	})
	return rec, err
}

// UpdateStatus updates a recommendation's status and optional ordered_on/received_on dates inside WithTx.
func (r *Repository) UpdateStatus(ctx context.Context, shopID int64, params sqlc.UpdateRecommendationStatusForShopParams) (sqlc.UpdateRecommendationStatusForShopRow, error) {
	params.ShopID = shopID
	var row sqlc.UpdateRecommendationStatusForShopRow
	err := r.store.WithTx(ctx, shopID, func(txCtx context.Context, _ pgx.Tx, q *sqlc.Queries, sid int64) error {
		params.ShopID = sid
		var updErr error
		row, updErr = q.UpdateRecommendationStatusForShop(txCtx, params)
		return updErr
	})
	return row, err
}
