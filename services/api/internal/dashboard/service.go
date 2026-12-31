package dashboard

import (
	"context"
	"fmt"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/forecast"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/products"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/stock"
)

// ForecastSeriesResponse matches Dashboard.forecasts items in docs/api/openapi.api.yaml.
type ForecastSeriesResponse struct {
	ProductID int64     `json:"product_id"`
	ModelName string    `json:"model_name"`
	Values    []float64 `json:"values"`
}

// Response matches components.schemas.Dashboard in docs/api/openapi.api.yaml (FR9).
type Response struct {
	Products               []products.ProductResponse       `json:"products"`
	RecentTransactions     []stock.TransactionResponse      `json:"recent_transactions"`
	Forecasts              []ForecastSeriesResponse         `json:"forecasts"`
	RestockList            []restock.RecommendationResponse `json:"restock_list"`
	SlowMovingProductIDs   []int64                          `json:"slow_moving_product_ids"`
	NeedsMoreSalesIDs      []int64                          `json:"needs_more_sales_product_ids"`
}

// Service aggregates shop products, recent transactions, forecasts, restock list,
// slow-moving items (28d no sales), and cold-start items needing more sales (FR9).
type Service struct {
	repo        *Repository
	productsSvc *products.Service
	stockSvc    *stock.Service
	restockSvc  *restock.Service
	now         func() time.Time
}

// NewService creates a dashboard Service.
func NewService(
	repo *Repository,
	productsSvc *products.Service,
	stockSvc *stock.Service,
	restockSvc *restock.Service,
) *Service {
	return &Service{
		repo:        repo,
		productsSvc: productsSvc,
		stockSvc:    stockSvc,
		restockSvc:  restockSvc,
		now:         time.Now,
	}
}

// WithClock overrides the clock for deterministic testing.
func (s *Service) WithClock(fn func() time.Time) *Service {
	s.now = fn
	return s
}

// Get builds the complete Dashboard payload for shopID.
func (s *Service) Get(ctx context.Context, shopID int64) (Response, error) {
	prods, err := s.productsSvc.List(ctx, shopID)
	if err != nil {
		return Response{}, fmt.Errorf("dashboard products: %w", err)
	}
	txs, err := s.stockSvc.ListTransactions(ctx, shopID, 20, nil)
	if err != nil {
		return Response{}, fmt.Errorf("dashboard transactions: %w", err)
	}
	recs, err := s.restockSvc.ListOpen(ctx, shopID)
	if err != nil {
		return Response{}, fmt.Errorf("dashboard restock list: %w", err)
	}

	nowUTC := s.now().UTC()
	today := time.Date(nowUTC.Year(), nowUTC.Month(), nowUTC.Day(), 0, 0, 0, 0, time.UTC)

	fcRows, err := s.repo.ListLatestForecasts(ctx, shopID, today)
	if err != nil {
		return Response{}, fmt.Errorf("dashboard forecasts: %w", err)
	}
	forecasts := make([]ForecastSeriesResponse, 0)
	byPID := make(map[int64]int)
	for _, fr := range fcRows {
		val := 0.0
		if f, fErr := fr.PredictedUnits.Float64Value(); fErr == nil && f.Valid {
			val = f.Float64
		}
		idx, ok := byPID[fr.ProductID]
		if !ok {
			byPID[fr.ProductID] = len(forecasts)
			forecasts = append(forecasts, ForecastSeriesResponse{
				ProductID: fr.ProductID,
				ModelName: fr.ModelName,
				Values:    []float64{val},
			})
			continue
		}
		// Keep one model series per product if multiple models share max(made_on).
		if forecasts[idx].ModelName == fr.ModelName {
			forecasts[idx].Values = append(forecasts[idx].Values, val)
		}
	}

	saleRows, err := s.repo.ListLastSaleDates(ctx, shopID)
	if err != nil {
		return Response{}, fmt.Errorf("dashboard last sales: %w", err)
	}
	type saleMeta struct {
		lastDate time.Time
		count    int64
	}
	salesByPID := make(map[int64]saleMeta, len(saleRows))
	for _, sr := range saleRows {
		if !sr.ProductID.Valid {
			continue
		}
		salesByPID[sr.ProductID.Int64] = saleMeta{
			lastDate: sr.LastSaleDate.Time,
			count:    sr.SaleCount,
		}
	}

	slowMoving := make([]int64, 0)
	needsMoreSales := make([]int64, 0)
	for _, p := range prods {
		meta, hasSales := salesByPID[p.ProductID]
		isSlowMoving := false
		isNeedsMoreSales := false
		if !hasSales || meta.count == 0 {
			if p.ExpectedWeeklySales == nil || *p.ExpectedWeeklySales <= 0 {
				needsMoreSales = append(needsMoreSales, p.ProductID)
				isNeedsMoreSales = true
			}
		} else {
			lastDay := time.Date(meta.lastDate.Year(), meta.lastDate.Month(), meta.lastDate.Day(), 0, 0, 0, 0, time.UTC)
			daysSince := int(today.Sub(lastDay).Hours() / 24)
			if daysSince >= 28 {
				slowMoving = append(slowMoving, p.ProductID)
				isSlowMoving = true
			}
		}

		// If the nightly forecast job has not written rows for this product yet,
		// synthesize an immediate 7-day cold-start forecast per thesis 3.6.1 so new
		// products with expected_weekly_sales or fresh sales appear on Overview immediately.
		if _, hasStored := byPID[p.ProductID]; !hasStored && !isSlowMoving && !isNeedsMoreSales {
			var units []float64
			if hasSales && meta.count > 0 {
				dailyRows, salesErr := s.repo.ListDailySales(ctx, shopID, p.ProductID)
				if salesErr != nil {
					return Response{}, fmt.Errorf("dashboard daily sales for product %d: %w", p.ProductID, salesErr)
				}
				_, units = forecast.BuildZeroFilledSeries(dailyRows, today)
			}
			vals, method, _, ok := forecast.FallbackProductForecast(units, p.ExpectedWeeklySales, 7)
			if ok && len(vals) > 0 {
				byPID[p.ProductID] = len(forecasts)
				forecasts = append(forecasts, ForecastSeriesResponse{
					ProductID: p.ProductID,
					ModelName: method,
					Values:    vals,
				})
			}
		}
	}

	return Response{
		Products:             prods,
		RecentTransactions:   txs,
		Forecasts:            forecasts,
		RestockList:          recs,
		SlowMovingProductIDs: slowMoving,
		NeedsMoreSalesIDs:    needsMoreSales,
	}, nil
}
