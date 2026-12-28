package restock

import (
	"errors"
	"fmt"
	"math"
	"strings"

	"github.com/shopspring/decimal"
)

const ceilEpsilon = 1e-9

// ServiceLevelZ maps thesis service levels to z-scores matching contracts/restock_golden_cases.json.
var ServiceLevelZ = map[string]float64{
	"0.900": 1.28,
	"0.950": 1.65,
	"0.975": 1.96,
	"0.990": 2.33,
}

// ZForServiceLevel returns the thesis safety factor z for one of the four allowed service levels.
func ZForServiceLevel(serviceLevel float64) (float64, error) {
	key := fmt.Sprintf("%.3f", serviceLevel)
	z, ok := ServiceLevelZ[key]
	if !ok {
		return 0, fmt.Errorf("unsupported service level %.3f (allowed: 0.900, 0.950, 0.975, 0.990)", serviceLevel)
	}
	return z, nil
}

// EffectiveLeadTime implements thesis 3.6.3 / TR8:
// after 3 or more actual lead times are recorded, L = ceil(max(entered, mean of last 3)).
// With fewer than 3 actuals, the trader's entered lead time is used unchanged.
func EffectiveLeadTime(enteredLeadTimeDays int, actualLeadDays []int) int {
	if enteredLeadTimeDays < 1 {
		enteredLeadTimeDays = 1
	}
	valid := make([]int, 0, len(actualLeadDays))
	for _, d := range actualLeadDays {
		if d > 0 {
			valid = append(valid, d)
		}
	}
	if len(valid) < 3 {
		return enteredLeadTimeDays
	}
	last3 := valid[len(valid)-3:]
	mean := float64(last3[0]+last3[1]+last3[2]) / 3.0
	chosen := math.Max(float64(enteredLeadTimeDays), mean)
	return int(ceilEps(chosen))
}

// ComputeSigmaE returns the standard deviation of forecast errors once 28 daily errors exist,
// falling back to the standard deviation of daily sales over the latest 28 days (thesis 3.6.3).
func ComputeSigmaE(forecastErrors []float64, dailySales []float64) (sigmaE float64, fromErrors bool) {
	if len(forecastErrors) >= 28 {
		window := forecastErrors[len(forecastErrors)-28:]
		return stdDev(window), true
	}
	if len(dailySales) > 28 {
		dailySales = dailySales[len(dailySales)-28:]
	}
	return stdDev(dailySales), false
}

// Input contains all parameters needed for one product's 6-step restock calculation (thesis 3.6.3).
type Input struct {
	Z                      float64
	SigmaE                 float64
	LeadTimeDays           int
	RestockIntervalDays    int
	DailyForecasts         []float64
	StockOnHand            float64
	OnOrder                float64
	UnitsPerPurchaseUnit   float64
	CostPerPurchaseUnitNGN decimal.Decimal

	// Optional history signals for the thesis 3.6.3 Section 4 edge cases.
	// HasHistoryContext=false preserves pure formula evaluation (e.g. golden vectors).
	HasHistoryContext   bool
	SalesHistoryDays    int
	AvgDailySales       float64
	DaysSinceLastSale   int
	NoHistoryNoEstimate bool
}

// Result holds every intermediate and final output of the 6-step restock calculation.
type Result struct {
	LeadTimeDemand    float64
	SafetyStockRaw    float64
	SafetyStock       float64
	ReorderPoint      float64
	StockPosition     float64
	OrderNeeded       bool
	OrderUpToRaw      float64
	PurchaseUnits     int
	OrderQuantityBase float64
	EstimatedCostNGN  decimal.Decimal

	LimitedHistory bool
	SlowMoving     bool
	NeedsMoreSales bool
	SkipReason     string
}

// Calculate executes the six steps of thesis Section 3.6.3 with the exact asymmetric rounding
// rules in docs/RESTOCK_LOGIC.md Section 2:
//   - SS used in ROP is rounded UP to whole base units: ceil(z * sigma_e * sqrt(L))
//   - The buffer inside Q (z * sigma_e * sqrt(L+R)) is NOT rounded before subtracting I
//   - Q is rounded UP to whole purchase units after dividing by UnitsPerPurchaseUnit
//   - Cost uses exact shopspring/decimal multiplication (never float64 money)
func Calculate(in Input) (Result, error) {
	if in.LeadTimeDays < 1 {
		return Result{}, errors.New("lead_time_days must be >= 1")
	}
	if in.RestockIntervalDays < 1 {
		return Result{}, errors.New("restock_interval_days must be >= 1")
	}
	if in.UnitsPerPurchaseUnit <= 0 {
		return Result{}, errors.New("units_per_purchase_unit must be > 0")
	}
	if in.Z < 0 || in.SigmaE < 0 {
		return Result{}, errors.New("z and sigma_e must be >= 0")
	}
	if in.CostPerPurchaseUnitNGN.IsNegative() {
		return Result{}, errors.New("cost_per_purchase_unit_ngn must be >= 0")
	}

	stockPos := in.StockOnHand + in.OnOrder

	// Edge case: no expected_weekly_sales and no sales yet (RESTOCK_LOGIC.md §4).
	if in.HasHistoryContext && in.NoHistoryNoEstimate {
		return Result{
			StockPosition:  stockPos,
			NeedsMoreSales: true,
			SkipReason:     "needs_more_sales",
		}, nil
	}

	// Edge case: no sales for 28+ days -> slow-moving, no restock (RESTOCK_LOGIC.md §4).
	if in.HasHistoryContext && in.DaysSinceLastSale >= 28 {
		return Result{
			StockPosition: stockPos,
			SlowMoving:    true,
			SkipReason:    "slow_moving",
		}, nil
	}

	horizon := in.LeadTimeDays + in.RestockIntervalDays
	if len(in.DailyForecasts) < horizon {
		return Result{}, fmt.Errorf("need at least %d daily forecasts (L+R), got %d", horizon, len(in.DailyForecasts))
	}

	// Step 2: DL = sum of next L daily forecasts (Eq 2.7).
	dl := 0.0
	for i := range in.LeadTimeDays {
		if in.DailyForecasts[i] < 0 {
			return Result{}, fmt.Errorf("daily_forecasts[%d] cannot be negative", i)
		}
		dl += in.DailyForecasts[i]
	}

	// Sum of next L+R daily forecasts for Step 6 and zero-sales check.
	horizonDemand := dl
	for i := in.LeadTimeDays; i < horizon; i++ {
		if in.DailyForecasts[i] < 0 {
			return Result{}, fmt.Errorf("daily_forecasts[%d] cannot be negative", i)
		}
		horizonDemand += in.DailyForecasts[i]
	}

	// Step 3: SS = z * sigma_e * sqrt(L), rounded UP to whole base units for ROP.
	ssRaw := in.Z * in.SigmaE * math.Sqrt(float64(in.LeadTimeDays))
	limitedHistory := in.HasHistoryContext && in.SalesHistoryDays < 14
	if limitedHistory && in.AvgDailySales > ssRaw {
		// RESTOCK_LOGIC.md §4: with fewer than 14 days of sales, SS is at least 1 day's average sales.
		ssRaw = in.AvgDailySales
	}
	ss := ceilEps(ssRaw)

	// Step 4: ROP = DL + SS.
	rop := dl + ss

	// Step 6 pre-calculation: raw order-up-to quantity (buffer inside Q is NOT rounded).
	bufferLR := in.Z * in.SigmaE * math.Sqrt(float64(horizon))
	orderUpToRaw := horizonDemand + bufferLR - stockPos

	res := Result{
		LeadTimeDemand: dl,
		SafetyStockRaw: round4(ssRaw),
		SafetyStock:    ss,
		ReorderPoint:   rop,
		StockPosition:  stockPos,
		OrderUpToRaw:   round4(orderUpToRaw),
		LimitedHistory: limitedHistory,
	}

	// Edge case: if forecasts over L+R sum to less than one purchase unit, no order (RESTOCK_LOGIC.md §4).
	if horizonDemand+ceilEpsilon < in.UnitsPerPurchaseUnit {
		res.OrderNeeded = false
		res.SkipReason = "below_one_purchase_unit"
		return res, nil
	}

	// Step 5 & 6 trigger: order iff I <= ROP.
	if stockPos > rop+ceilEpsilon {
		res.OrderNeeded = false
		res.SkipReason = "above_rop"
		return res, nil
	}

	if orderUpToRaw <= ceilEpsilon {
		res.OrderNeeded = false
		res.SkipReason = "above_rop"
		return res, nil
	}

	purchaseUnits := int(ceilEps(orderUpToRaw / in.UnitsPerPurchaseUnit))
	if purchaseUnits <= 0 {
		res.OrderNeeded = false
		res.SkipReason = "above_rop"
		return res, nil
	}

	res.OrderNeeded = true
	res.PurchaseUnits = purchaseUnits
	res.OrderQuantityBase = float64(purchaseUnits) * in.UnitsPerPurchaseUnit
	res.EstimatedCostNGN = decimal.NewFromInt(int64(purchaseUnits)).Mul(in.CostPerPurchaseUnitNGN)
	return res, nil
}

// BuildMessage builds the canonical server-side trader recommendation message (RESTOCK_LOGIC.md §3 & §7),
// e.g. "Buy 4 cartons of Peak milk (about ₦120,000)".
func BuildMessage(purchaseUnits int, purchaseUnit, productName string, estimatedCostNGN decimal.Decimal) string {
	unitLabel := strings.TrimSpace(purchaseUnit)
	if purchaseUnits != 1 && unitLabel != "" && !strings.HasSuffix(strings.ToLower(unitLabel), "s") {
		unitLabel += "s"
	}
	return fmt.Sprintf("Buy %d %s of %s (about ₦%s)", purchaseUnits, unitLabel, strings.TrimSpace(productName), formatNairaDigits(estimatedCostNGN))
}

func formatNairaDigits(amount decimal.Decimal) string {
	rounded := amount.Round(2)
	isWhole := rounded.Equal(rounded.Truncate(0))
	raw := rounded.StringFixed(0)
	frac := ""
	if !isWhole {
		parts := strings.SplitN(rounded.StringFixed(2), ".", 2)
		raw = parts[0]
		frac = "." + parts[1]
	}

	neg := ""
	if strings.HasPrefix(raw, "-") {
		neg = "-"
		raw = raw[1:]
	}
	n := len(raw)
	if n <= 3 {
		return neg + raw + frac
	}
	var b strings.Builder
	b.WriteString(neg)
	rem := n % 3
	if rem > 0 {
		b.WriteString(raw[:rem])
		if n > rem {
			b.WriteByte(',')
		}
	}
	for i := rem; i < n; i += 3 {
		if i > rem {
			b.WriteByte(',')
		}
		b.WriteString(raw[i : i+3])
	}
	b.WriteString(frac)
	return b.String()
}

func ceilEps(x float64) float64 {
	if x <= ceilEpsilon {
		return 0
	}
	return math.Ceil(x - ceilEpsilon)
}

func round4(x float64) float64 {
	return math.Round(x*10000) / 10000
}

func stdDev(xs []float64) float64 {
	if len(xs) < 2 {
		return 0
	}
	sum := 0.0
	for _, x := range xs {
		sum += x
	}
	mean := sum / float64(len(xs))
	sq := 0.0
	for _, x := range xs {
		d := x - mean
		sq += d * d
	}
	return math.Sqrt(sq / float64(len(xs)-1))
}
