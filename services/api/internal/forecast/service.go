package forecast

import (
	"context"
	"fmt"
	"log/slog"
	"math"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/mlclient"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/jackc/pgx/v5/pgtype"
	"github.com/shopspring/decimal"
)

// RestockRunner triggers nightly restock evaluation after forecasts are stored.
type RestockRunner interface {
	EvaluateProduct(ctx context.Context, shopID, productID int64, trigger string) (*restock.RecommendationResponse, error)
}

// ShopRunSummary captures metrics for one shop's nightly forecast + restock pass.
type ShopRunSummary struct {
	ShopID             int64
	ProductsEvaluated  int
	ForecastsSaved     int
	UsedFallback       bool
	RecommendationsNew int
	Duration           time.Duration
}

// Service orchestrates daily series extraction, batched ML /forecast calls, Go seasonal-naive
// fallback on failure/timeout (TC10), idempotent persistence, and nightly restock evaluation.
type Service struct {
	repo    *Repository
	ml      mlclient.Client
	restock RestockRunner
	logger  *slog.Logger
	now     func() time.Time
}

// NewService constructs a forecast Service.
func NewService(repo *Repository, ml mlclient.Client, restockRunner RestockRunner, logger *slog.Logger) *Service {
	return &Service{
		repo:    repo,
		ml:      ml,
		restock: restockRunner,
		logger:  logger,
		now:     time.Now,
	}
}

// WithClock overrides the clock for deterministic testing.
func (s *Service) WithClock(fn func() time.Time) *Service {
	s.now = fn
	return s
}

// BuildZeroFilledSeries converts sparse daily sale rows into contiguous zero-filled dates and
// base-unit quantities ending on shopToday (E09-S1).
func BuildZeroFilledSeries(rows []sqlc.ListDailySalesForProductRow, shopToday time.Time) (dates []string, units []float64) {
	if len(rows) == 0 {
		return nil, nil
	}
	byDay := make(map[string]float64, len(rows))
	var firstDay, lastDay time.Time
	for i, r := range rows {
		if !r.TransactionDate.Valid {
			continue
		}
		d := truncateDay(r.TransactionDate.Time)
		if i == 0 || d.Before(firstDay) {
			firstDay = d
		}
		if d.After(lastDay) {
			lastDay = d
		}
		if f, err := r.TotalUnits.Float64Value(); err == nil && f.Valid {
			byDay[d.Format("2006-01-02")] += f.Float64
		}
	}
	if firstDay.IsZero() {
		return nil, nil
	}
	endDay := truncateDay(shopToday)
	if lastDay.After(endDay) {
		endDay = lastDay
	}
	days := int(endDay.Sub(firstDay).Hours()/24) + 1
	dates = make([]string, 0, days)
	units = make([]float64, 0, days)
	for cur := firstDay; !cur.After(endDay); cur = cur.AddDate(0, 0, 1) {
		key := cur.Format("2006-01-02")
		dates = append(dates, key)
		units = append(units, byDay[key])
	}
	return dates, units
}

// ForecastShop runs the batched forecast + restock pass for one shop (E09-S3, E09-S4, TC10).
func (s *Service) ForecastShop(ctx context.Context, shopID int64) (ShopRunSummary, error) {
	start := time.Now()
	summary := ShopRunSummary{ShopID: shopID}

	shop, err := s.repo.GetShop(ctx, shopID)
	if err != nil {
		return summary, fmt.Errorf("load shop %d: %w", shopID, err)
	}
	prods, err := s.repo.ListProducts(ctx, shopID)
	if err != nil {
		return summary, fmt.Errorf("list products for shop %d: %w", shopID, err)
	}
	if len(prods) == 0 {
		summary.Duration = time.Since(start)
		return summary, nil
	}

	shopToday := shopLocalToday(s.now(), shop.Timezone)

	// Horizon = max(L + R) across shop products, clamped to [1, 60] per openapi.ml.yaml.
	restockInterval := int(shop.RestockIntervalDays)
	if restockInterval < 1 {
		restockInterval = 7
	}
	horizon := 1
	for _, p := range prods {
		h := int(p.LeadTimeDays) + restockInterval
		if h > horizon {
			horizon = h
		}
	}
	if horizon > 60 {
		horizon = 60
	}

	type prodSeries struct {
		product     sqlc.Product
		dates       []string
		units       []float64
		expectedWkl *float64
	}

	seriesByPID := make(map[int64]prodSeries, len(prods))
	mlBatch := make([]mlclient.SalesSeries, 0, len(prods))

	for _, p := range prods {
		rows, salesErr := s.repo.ListDailySales(ctx, shopID, p.ProductID)
		if salesErr != nil {
			return summary, fmt.Errorf("list daily sales for product %d: %w", p.ProductID, salesErr)
		}
		dates, units := BuildZeroFilledSeries(rows, shopToday)
		var expPtr *float64
		if p.ExpectedWeeklySales.Valid {
			if f, fErr := p.ExpectedWeeklySales.Float64Value(); fErr == nil && f.Valid {
				v := f.Float64
				expPtr = &v
			}
		}

		// Skip products with neither positive expected_weekly_sales nor any sales (needs_more_sales).
		if len(units) == 0 && (expPtr == nil || *expPtr <= 0) {
			continue
		}

		seriesByPID[p.ProductID] = prodSeries{
			product:     p,
			dates:       dates,
			units:       units,
			expectedWkl: expPtr,
		}
		mlBatch = append(mlBatch, mlclient.SalesSeries{
			ProductID:           p.ProductID,
			Dates:               dates,
			Units:               units,
			ExpectedWeeklySales: expPtr,
		})
	}

	summary.ProductsEvaluated = len(mlBatch)
	if len(mlBatch) > 0 {
		upsertItems := make([]sqlc.UpsertForecastParams, 0, len(mlBatch)*horizon)
		var mlResp mlclient.ForecastResponse
		var mlErr error
		if s.ml != nil {
			mlResp, mlErr = s.ml.Forecast(ctx, mlclient.ForecastRequest{
				Horizon: horizon,
				Series:  mlBatch,
			})
		} else {
			mlErr = &mlclient.ErrUnavailable{Operation: "forecast"}
		}

		if mlErr != nil {
			// TC10: keep previous forecasts intact, log failure, compute Go fallback for affected products.
			summary.UsedFallback = true
			if s.logger != nil {
				s.logger.Warn("ml /forecast failed, falling back to Go seasonal naive",
					"shop_id", shopID, "products", len(mlBatch), "err", mlErr)
			}
			for _, item := range mlBatch {
				ps := seriesByPID[item.ProductID]
				vals, method, _, ok := FallbackProductForecast(ps.units, ps.expectedWkl, horizon)
				if !ok {
					continue
				}
				rows, buildErr := buildUpsertParams(item.ProductID, method, "go-fallback-v1", shopToday, vals)
				if buildErr != nil {
					return summary, buildErr
				}
				upsertItems = append(upsertItems, rows...)
			}
		} else {
			modelVer := mlResp.ModelVersion
			if modelVer == "" {
				modelVer = "ml-v1"
			}
			returned := make(map[int64]bool, len(mlResp.Forecasts))
			for _, pf := range mlResp.Forecasts {
				returned[pf.ProductID] = true
				if pf.Method == "needs_more_sales" || len(pf.Values) == 0 {
					continue
				}
				rows, buildErr := buildUpsertParams(pf.ProductID, pf.Method, modelVer, shopToday, pf.Values)
				if buildErr != nil {
					return summary, buildErr
				}
				upsertItems = append(upsertItems, rows...)
			}
			// Fallback for any product omitted from ML response.
			for _, item := range mlBatch {
				if returned[item.ProductID] {
					continue
				}
				summary.UsedFallback = true
				ps := seriesByPID[item.ProductID]
				vals, method, _, ok := FallbackProductForecast(ps.units, ps.expectedWkl, horizon)
				if !ok {
					continue
				}
				rows, buildErr := buildUpsertParams(item.ProductID, method, "go-fallback-v1", shopToday, vals)
				if buildErr != nil {
					return summary, buildErr
				}
				upsertItems = append(upsertItems, rows...)
			}
		}

		if saveErr := s.repo.SaveForecasts(ctx, shopID, upsertItems); saveErr != nil {
			return summary, fmt.Errorf("save forecasts for shop %d: %w", shopID, saveErr)
		}
		summary.ForecastsSaved = len(upsertItems)
	}

	if s.restock != nil {
		for _, p := range prods {
			rec, evalErr := s.restock.EvaluateProduct(ctx, shopID, p.ProductID, restock.TriggerNightly)
			if evalErr != nil {
				if s.logger != nil {
					s.logger.Warn("nightly restock evaluation failed", "shop_id", shopID, "product_id", p.ProductID, "err", evalErr)
				}
				continue
			}
			if rec != nil {
				summary.RecommendationsNew++
			}
		}
	}

	summary.Duration = time.Since(start)
	return summary, nil
}

func buildUpsertParams(productID int64, modelName, modelVersion string, madeOn time.Time, values []float64) ([]sqlc.UpsertForecastParams, error) {
	if modelName == "" {
		modelName = "seasonal_naive"
	}
	out := make([]sqlc.UpsertForecastParams, 0, len(values))
	madeOnPG := pgtype.Date{Time: madeOn, Valid: true}
	for i, v := range values {
		if v < 0 || math.IsNaN(v) || math.IsInf(v, 0) {
			v = 0
		}
		var predPG pgtype.Numeric
		if err := predPG.Scan(decimal.NewFromFloat(v).StringFixed(3)); err != nil {
			return nil, fmt.Errorf("encode forecast value: %w", err)
		}
		target := madeOn.AddDate(0, 0, i+1)
		out = append(out, sqlc.UpsertForecastParams{
			ProductID:      productID,
			ModelName:      modelName,
			ModelVersion:   modelVersion,
			MadeOn:         madeOnPG,
			TargetDate:     pgtype.Date{Time: target, Valid: true},
			PredictedUnits: predPG,
		})
	}
	return out, nil
}

func shopLocalToday(now time.Time, tzName string) time.Time {
	loc := time.UTC
	if tzName != "" {
		if loaded, err := time.LoadLocation(tzName); err == nil {
			loc = loaded
		}
	}
	local := now.In(loc)
	return time.Date(local.Year(), local.Month(), local.Day(), 0, 0, 0, 0, time.UTC)
}

func truncateDay(t time.Time) time.Time {
	return time.Date(t.Year(), t.Month(), t.Day(), 0, 0, 0, 0, time.UTC)
}
