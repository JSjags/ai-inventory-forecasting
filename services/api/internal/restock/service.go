package restock

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"slices"
	"strings"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgtype"
	"github.com/shopspring/decimal"
)

const (
	TriggerNightly = "nightly"
	TriggerSale    = "sale"
)

// RecommendationResponse matches components.schemas.Recommendation in docs/api/openapi.api.yaml.
type RecommendationResponse struct {
	RecommendationID int64   `json:"recommendation_id"`
	ProductID        int64   `json:"product_id"`
	LeadTimeDemand   float64 `json:"lead_time_demand"`
	SafetyStock      float64 `json:"safety_stock"`
	ReorderPoint     float64 `json:"reorder_point"`
	StockPosition    float64 `json:"stock_position"`
	OrderQuantity    float64 `json:"order_quantity"`
	PurchaseUnits    int32   `json:"purchase_units"`
	PurchaseUnit     string  `json:"purchase_unit"`
	EstimatedCost    float64 `json:"estimated_cost"`
	Status           string  `json:"status"`
	LimitedHistory   bool    `json:"limited_history"`
	Message          string  `json:"message"`
}

// UpdateInput matches components.schemas.RecommendationUpdate in docs/api/openapi.api.yaml.
type UpdateInput struct {
	Status string  `json:"status"`
	Date   *string `json:"date,omitempty"`
}

// Service implements E10-S2 recommendation evaluation, lead-time learning, and lifecycle transitions.
type Service struct {
	repo *Repository
	now  func() time.Time
}

// NewService constructs a restock Service.
func NewService(repo *Repository) *Service {
	return &Service{
		repo: repo,
		now:  time.Now,
	}
}

// WithClock overrides the clock for deterministic testing.
func (s *Service) WithClock(fn func() time.Time) *Service {
	s.now = fn
	return s
}

// EvaluateProduct runs the thesis 3.6.3 six-step restock calculation for one product using its
// learned lead time (TR8), on-order stock, latest forecasts (or cold-start/seasonal-naive fallback),
// and persists a pending recommendation if I <= ROP (TR12). Returns (nil, nil) if no order is needed.
func (s *Service) EvaluateProduct(ctx context.Context, shopID, productID int64, trigger string) (*RecommendationResponse, error) {
	if trigger != TriggerNightly && trigger != TriggerSale {
		trigger = TriggerNightly
	}

	shop, err := s.repo.GetShop(ctx, shopID)
	if err != nil {
		return nil, fmt.Errorf("load shop for restock: %w", err)
	}
	prod, err := s.repo.GetProduct(ctx, shopID, productID)
	if err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, nil
		}
		return nil, fmt.Errorf("load product for restock: %w", err)
	}

	slFloat, err := numericToFloat(shop.ServiceLevel)
	if err != nil {
		return nil, fmt.Errorf("decode shop service_level: %w", err)
	}
	z, err := ZForServiceLevel(slFloat)
	if err != nil {
		return nil, err
	}

	// Learned lead time (TR8): reverse newest-first slice so oldest-to-newest feeds EffectiveLeadTime.
	actualRows, err := s.repo.ListRecentActualLeadDays(ctx, shopID, productID)
	if err != nil {
		return nil, fmt.Errorf("load actual lead days: %w", err)
	}
	actuals := make([]int, 0, len(actualRows))
	for _, r := range actualRows {
		if r.Valid && r.Int32 > 0 {
			actuals = append(actuals, int(r.Int32))
		}
	}
	slices.Reverse(actuals)
	leadTime := EffectiveLeadTime(int(prod.LeadTimeDays), actuals)
	restockInterval := int(shop.RestockIntervalDays)
	if restockInterval < 1 {
		restockInterval = 7
	}
	horizon := leadTime + restockInterval

	stockOnHand, err := numericToFloat(prod.StockOnHand)
	if err != nil {
		return nil, fmt.Errorf("decode stock_on_hand: %w", err)
	}
	onOrderNum, err := s.repo.GetOnOrderQuantity(ctx, shopID, productID)
	if err != nil {
		return nil, fmt.Errorf("load on-order quantity: %w", err)
	}
	onOrder, err := numericToFloat(onOrderNum)
	if err != nil {
		return nil, fmt.Errorf("decode on-order quantity: %w", err)
	}

	// Resolve purchase unit, base-units-per-purchase-unit, and exact NGN cost per purchase unit.
	purchaseUnit := prod.Unit
	unitsPerPurchase := decimal.NewFromInt(1)
	if prod.PurchaseUnit.Valid && strings.TrimSpace(prod.PurchaseUnit.String) != "" {
		pu := strings.ToLower(strings.TrimSpace(prod.PurchaseUnit.String))
		purchaseUnit = pu
		if pu != strings.ToLower(prod.Unit) && len(prod.UnitConversions) > 0 {
			conv := map[string]decimal.Decimal{}
			if uErr := json.Unmarshal(prod.UnitConversions, &conv); uErr == nil {
				if factor, ok := conv[pu]; ok && factor.IsPositive() {
					unitsPerPurchase = factor
				}
			}
		}
	}
	costPerBase, err := numericToDecimal(prod.CostPrice)
	if err != nil {
		return nil, fmt.Errorf("decode cost_price: %w", err)
	}
	costPerPurchase := costPerBase.Mul(unitsPerPurchase).Round(2)

	// Load sales history and compute zero-filled daily series & history signals.
	today := truncateDay(s.now().UTC())
	salesRows, err := s.repo.ListDailySales(ctx, shopID, productID)
	if err != nil {
		return nil, fmt.Errorf("load daily sales: %w", err)
	}
	dailySeries, daysSinceLastSale := buildZeroFilledDailySeries(salesRows, today)
	salesHistoryDays := len(dailySeries)
	hasExpected := prod.ExpectedWeeklySales.Valid

	noHistoryNoEstimate := salesHistoryDays == 0 && !hasExpected

	avgDailySales := 0.0
	if salesHistoryDays > 0 {
		sum := 0.0
		for _, v := range dailySeries {
			sum += v
		}
		avgDailySales = sum / float64(salesHistoryDays)
	}

	// Load forecast errors (last 28 1-day-ahead) and compute sigma_e.
	errRows, err := s.repo.ListOneDayAheadErrors(ctx, shopID, productID, today)
	if err != nil {
		return nil, fmt.Errorf("load forecast errors: %w", err)
	}
	forecastErrors := make([]float64, 0, len(errRows))
	for _, er := range errRows {
		forecastErrors = append(forecastErrors, er.ErrorUnits)
	}
	sigmaE, _ := ComputeSigmaE(forecastErrors, dailySeries)

	// Load latest stored forecasts; if not enough days exist, synthesize via cold-start / seasonal-naive.
	fcRows, err := s.repo.ListLatestForecasts(ctx, shopID, productID, today)
	if err != nil {
		return nil, fmt.Errorf("load latest forecasts: %w", err)
	}
	forecasts := make([]float64, 0, max(len(fcRows), horizon))
	for _, fr := range fcRows {
		v, nErr := numericToFloat(fr.PredictedUnits)
		if nErr != nil {
			return nil, fmt.Errorf("decode predicted_units: %w", nErr)
		}
		forecasts = append(forecasts, math.Max(0, v))
	}
	if len(forecasts) < horizon && !noHistoryNoEstimate {
		var expWeekly *float64
		if hasExpected {
			v, nErr := numericToFloat(prod.ExpectedWeeklySales)
			if nErr == nil {
				expWeekly = &v
			}
		}
		forecasts = fallbackForecast(dailySeries, expWeekly, horizon)
	}

	calcIn := Input{
		Z:                      z,
		SigmaE:                 sigmaE,
		LeadTimeDays:           leadTime,
		RestockIntervalDays:    restockInterval,
		DailyForecasts:         forecasts,
		StockOnHand:            stockOnHand,
		OnOrder:                onOrder,
		UnitsPerPurchaseUnit:   unitsPerPurchase.InexactFloat64(),
		CostPerPurchaseUnitNGN: costPerPurchase,
		HasHistoryContext:      true,
		SalesHistoryDays:       salesHistoryDays,
		AvgDailySales:          avgDailySales,
		DaysSinceLastSale:      daysSinceLastSale,
		NoHistoryNoEstimate:    noHistoryNoEstimate,
	}

	calcRes, err := Calculate(calcIn)
	if err != nil {
		return nil, fmt.Errorf("calculate restock for product %d: %w", productID, err)
	}
	if !calcRes.OrderNeeded {
		return nil, nil
	}

	dlNum, err := floatToNumeric(calcRes.LeadTimeDemand, 3)
	if err != nil {
		return nil, err
	}
	ssNum, err := floatToNumeric(calcRes.SafetyStock, 3)
	if err != nil {
		return nil, err
	}
	ropNum, err := floatToNumeric(calcRes.ReorderPoint, 3)
	if err != nil {
		return nil, err
	}
	posNum, err := floatToNumeric(calcRes.StockPosition, 3)
	if err != nil {
		return nil, err
	}
	qtyNum, err := floatToNumeric(calcRes.OrderQuantityBase, 3)
	if err != nil {
		return nil, err
	}
	costNum, err := decimalToNumeric(calcRes.EstimatedCostNGN, 2)
	if err != nil {
		return nil, err
	}

	saved, err := s.repo.UpsertPending(ctx, shopID, sqlc.UpsertPendingRecommendationParams{
		ProductID:      productID,
		LeadTimeDemand: dlNum,
		SafetyStock:    ssNum,
		ReorderPoint:   ropNum,
		StockPosition:  posNum,
		OrderQuantity:  qtyNum,
		PurchaseUnits:  int32(calcRes.PurchaseUnits), // #nosec G115 -- bounded by realistic inventory quantities
		EstimatedCost:  costNum,
		LimitedHistory: calcRes.LimitedHistory,
		Trigger:        trigger,
	})
	if err != nil {
		return nil, fmt.Errorf("upsert pending recommendation: %w", err)
	}

	resp := RecommendationResponse{
		RecommendationID: saved.RecommendationID,
		ProductID:        saved.ProductID,
		LeadTimeDemand:   calcRes.LeadTimeDemand,
		SafetyStock:      calcRes.SafetyStock,
		ReorderPoint:     calcRes.ReorderPoint,
		StockPosition:    calcRes.StockPosition,
		OrderQuantity:    calcRes.OrderQuantityBase,
		PurchaseUnits:    saved.PurchaseUnits,
		PurchaseUnit:     purchaseUnit,
		EstimatedCost:    calcRes.EstimatedCostNGN.InexactFloat64(),
		Status:           saved.Status,
		LimitedHistory:   saved.LimitedHistory,
		Message:          BuildMessage(int(saved.PurchaseUnits), purchaseUnit, prod.Name, calcRes.EstimatedCostNGN),
	}
	return &resp, nil
}

// UpdateStatus handles PATCH /api/v1/recommendations/{id} (FR10, E10-S2).
func (s *Service) UpdateStatus(ctx context.Context, shopID, recommendationID int64, in UpdateInput) (RecommendationResponse, error) {
	status := strings.ToLower(strings.TrimSpace(in.Status))
	if status != "ordered" && status != "received" && status != "dismissed" {
		return RecommendationResponse{}, httpx.Unprocessable(
			"invalid_status",
			"Status must be one of ordered, received, or dismissed.",
			map[string]any{"field": "status"},
		)
	}

	actionDate := truncateDay(s.now().UTC())
	if in.Date != nil && strings.TrimSpace(*in.Date) != "" {
		parsed, err := time.Parse("2006-01-02", strings.TrimSpace(*in.Date))
		if err != nil {
			return RecommendationResponse{}, httpx.Unprocessable(
				"invalid_date",
				"Date must use YYYY-MM-DD format.",
				map[string]any{"field": "date"},
			)
		}
		actionDate = parsed
	}

	existing, err := s.repo.GetRecommendation(ctx, shopID, recommendationID)
	if err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return RecommendationResponse{}, httpx.NotFound("recommendation_not_found", "Recommendation not found.")
		}
		return RecommendationResponse{}, fmt.Errorf("load recommendation: %w", err)
	}

	if existing.Status == "received" || existing.Status == "dismissed" {
		return RecommendationResponse{}, httpx.Unprocessable(
			"invalid_status_transition",
			fmt.Sprintf("Recommendation is already %s and cannot be changed.", existing.Status),
			map[string]any{"current_status": existing.Status, "requested_status": status},
		)
	}

	params := sqlc.UpdateRecommendationStatusForShopParams{
		Status:           status,
		ShopID:           shopID,
		RecommendationID: recommendationID,
	}

	switch status {
	case "ordered":
		if existing.Status != "pending" {
			return RecommendationResponse{}, httpx.Unprocessable(
				"invalid_status_transition",
				"Only a pending recommendation can be marked ordered.",
				map[string]any{"current_status": existing.Status},
			)
		}
		params.OrderedOn = pgtype.Date{Time: actionDate, Valid: true}
	case "received":
		if existing.OrderedOn.Valid && actionDate.Before(truncateDay(existing.OrderedOn.Time)) {
			return RecommendationResponse{}, httpx.Unprocessable(
				"invalid_received_date",
				"Received date cannot be earlier than the ordered date.",
				map[string]any{"ordered_on": existing.OrderedOn.Time.Format("2006-01-02")},
			)
		}
		params.ReceivedOn = pgtype.Date{Time: actionDate, Valid: true}
	case "dismissed":
		// Allowed from pending or ordered.
	}

	updated, err := s.repo.UpdateStatus(ctx, shopID, params)
	if err != nil {
		if isUniqueViolation(err) {
			return RecommendationResponse{}, httpx.Conflict(
				"already_ordered",
				"Another order for this product is already marked ordered. Mark it received or dismissed first.",
			)
		}
		return RecommendationResponse{}, fmt.Errorf("update recommendation status: %w", err)
	}
	return ToResponse(updated)
}

// ListOpen returns all pending and ordered recommendations for shopID as DTOs.
func (s *Service) ListOpen(ctx context.Context, shopID int64) ([]RecommendationResponse, error) {
	rows, err := s.repo.ListOpenRecommendations(ctx, shopID)
	if err != nil {
		return nil, fmt.Errorf("list open recommendations: %w", err)
	}
	out := make([]RecommendationResponse, 0, len(rows))
	for _, r := range rows {
		dto, convErr := ToResponse(sqlc.UpdateRecommendationStatusForShopRow(r))
		if convErr != nil {
			return nil, convErr
		}
		out = append(out, dto)
	}
	return out, nil
}

// ToResponse maps a joined recommendation row to the OpenAPI Recommendation DTO.
func ToResponse(r sqlc.UpdateRecommendationStatusForShopRow) (RecommendationResponse, error) {
	dl, err := numericToFloat(r.LeadTimeDemand)
	if err != nil {
		return RecommendationResponse{}, err
	}
	ss, err := numericToFloat(r.SafetyStock)
	if err != nil {
		return RecommendationResponse{}, err
	}
	rop, err := numericToFloat(r.ReorderPoint)
	if err != nil {
		return RecommendationResponse{}, err
	}
	pos, err := numericToFloat(r.StockPosition)
	if err != nil {
		return RecommendationResponse{}, err
	}
	qty, err := numericToFloat(r.OrderQuantity)
	if err != nil {
		return RecommendationResponse{}, err
	}
	costDec, err := numericToDecimal(r.EstimatedCost)
	if err != nil {
		return RecommendationResponse{}, err
	}

	purchaseUnit := r.BaseUnit
	if r.PurchaseUnit.Valid && strings.TrimSpace(r.PurchaseUnit.String) != "" {
		purchaseUnit = r.PurchaseUnit.String
	}

	return RecommendationResponse{
		RecommendationID: r.RecommendationID,
		ProductID:        r.ProductID,
		LeadTimeDemand:   dl,
		SafetyStock:      ss,
		ReorderPoint:     rop,
		StockPosition:    pos,
		OrderQuantity:    qty,
		PurchaseUnits:    r.PurchaseUnits,
		PurchaseUnit:     purchaseUnit,
		EstimatedCost:    costDec.InexactFloat64(),
		Status:           r.Status,
		LimitedHistory:   r.LimitedHistory,
		Message:          BuildMessage(int(r.PurchaseUnits), purchaseUnit, r.ProductName, costDec),
	}, nil
}

func buildZeroFilledDailySeries(rows []sqlc.ListDailySalesForProductRow, today time.Time) (series []float64, daysSinceLastSale int) {
	if len(rows) == 0 {
		return nil, 0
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
		v, err := numericToFloat(r.TotalUnits)
		if err == nil {
			byDay[d.Format("2006-01-02")] += v
		}
	}
	if firstDay.IsZero() {
		return nil, 0
	}
	endDay := today
	if lastDay.After(endDay) {
		endDay = lastDay
	}
	totalDays := int(endDay.Sub(firstDay).Hours()/24) + 1
	series = make([]float64, 0, totalDays)
	for cur := firstDay; !cur.After(endDay); cur = cur.AddDate(0, 0, 1) {
		series = append(series, byDay[cur.Format("2006-01-02")])
	}
	daysSince := int(today.Sub(lastDay).Hours() / 24)
	if daysSince < 0 {
		daysSince = 0
	}
	return series, daysSince
}

func fallbackForecast(dailySeries []float64, expectedWeeklySales *float64, horizon int) []float64 {
	out := make([]float64, horizon)
	switch {
	case len(dailySeries) >= 14:
		n := len(dailySeries)
		for i := range horizon {
			v := dailySeries[n-7+(i%7)]
			if v < 0 {
				v = 0
			}
			out[i] = v
		}
	case len(dailySeries) > 0:
		sum := 0.0
		for _, v := range dailySeries {
			sum += v
		}
		avg := sum / float64(len(dailySeries))
		for i := range horizon {
			out[i] = avg
		}
	case expectedWeeklySales != nil:
		daily := *expectedWeeklySales / 7.0
		for i := range horizon {
			out[i] = daily
		}
	}
	return out
}

func truncateDay(t time.Time) time.Time {
	return time.Date(t.Year(), t.Month(), t.Day(), 0, 0, 0, 0, time.UTC)
}

func numericToFloat(n pgtype.Numeric) (float64, error) {
	f, err := n.Float64Value()
	if err != nil || !f.Valid {
		return 0, fmt.Errorf("decode numeric: %w", err)
	}
	return f.Float64, nil
}

func numericToDecimal(n pgtype.Numeric) (decimal.Decimal, error) {
	if !n.Valid || n.Int == nil {
		return decimal.Zero, errors.New("invalid numeric")
	}
	return decimal.NewFromBigInt(n.Int, n.Exp), nil
}

func decimalToNumeric(d decimal.Decimal, places int32) (pgtype.Numeric, error) {
	var n pgtype.Numeric
	if err := n.Scan(d.StringFixed(places)); err != nil {
		return pgtype.Numeric{}, fmt.Errorf("encode numeric: %w", err)
	}
	return n, nil
}

func floatToNumeric(v float64, places int32) (pgtype.Numeric, error) {
	return decimalToNumeric(decimal.NewFromFloat(v), places)
}

func isUniqueViolation(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "23505"
}
