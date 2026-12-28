package restock_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"testing"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/shopspring/decimal"
	"github.com/stretchr/testify/require"
)

type goldenFile struct {
	ZByServiceLevel map[string]float64 `json:"z_by_service_level"`
	Cases           []goldenCase       `json:"cases"`
}

type goldenCase struct {
	ID       string         `json:"id"`
	Source   string         `json:"source"`
	Input    goldenInput    `json:"input"`
	Expected goldenExpected `json:"expected"`
}

type goldenInput struct {
	Z                      float64         `json:"z"`
	SigmaE                 float64         `json:"sigma_e"`
	LeadTimeDays           int             `json:"lead_time_days"`
	RestockIntervalDays    int             `json:"restock_interval_days"`
	DailyForecasts         []float64       `json:"daily_forecasts"`
	StockOnHand            float64         `json:"stock_on_hand"`
	OnOrder                float64         `json:"on_order"`
	UnitsPerPurchaseUnit   float64         `json:"units_per_purchase_unit"`
	CostPerPurchaseUnitNGN decimal.Decimal `json:"cost_per_purchase_unit_ngn"`
}

type goldenExpected struct {
	LeadTimeDemand    float64         `json:"lead_time_demand"`
	SafetyStockRaw    float64         `json:"safety_stock_raw"`
	SafetyStock       float64         `json:"safety_stock"`
	ReorderPoint      float64         `json:"reorder_point"`
	StockPosition     float64         `json:"stock_position"`
	OrderNeeded       bool            `json:"order_needed"`
	OrderUpToRaw      float64         `json:"order_up_to_raw"`
	PurchaseUnits     int             `json:"purchase_units"`
	OrderQuantityBase float64         `json:"order_quantity_base"`
	EstimatedCostNGN  decimal.Decimal `json:"estimated_cost_ngn"`
}

func loadGoldenCases(t *testing.T) goldenFile {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	require.True(t, ok)
	repoRoot := filepath.Clean(filepath.Join(filepath.Dir(file), "..", "..", "..", ".."))

	root, err := os.OpenRoot(repoRoot)
	require.NoError(t, err)
	defer func() { _ = root.Close() }()

	raw, err := root.ReadFile("contracts/restock_golden_cases.json")
	require.NoError(t, err)

	var gf goldenFile
	require.NoError(t, json.Unmarshal(raw, &gf))
	require.Len(t, gf.Cases, 4)
	return gf
}

// TestFR8_RestockGoldenCases verifies E10-S1 against contracts/restock_golden_cases.json:
// Peak milk (ROP 14, Q 43.9 packs -> 4 cartons = ₦120,000), noodles (17 cartons = ₦204,000),
// no-order-needed, and stock-on-order-counts.
func TestFR8_RestockGoldenCases(t *testing.T) {
	gf := loadGoldenCases(t)

	for slStr, expectedZ := range gf.ZByServiceLevel {
		sl, err := strconv.ParseFloat(slStr, 64)
		require.NoError(t, err)
		z, err := restock.ZForServiceLevel(sl)
		require.NoError(t, err)
		require.InDelta(t, expectedZ, z, 1e-9)
	}

	for _, tc := range gf.Cases {
		t.Run(tc.ID, func(t *testing.T) {
			got, err := restock.Calculate(restock.Input{
				Z:                      tc.Input.Z,
				SigmaE:                 tc.Input.SigmaE,
				LeadTimeDays:           tc.Input.LeadTimeDays,
				RestockIntervalDays:    tc.Input.RestockIntervalDays,
				DailyForecasts:         tc.Input.DailyForecasts,
				StockOnHand:            tc.Input.StockOnHand,
				OnOrder:                tc.Input.OnOrder,
				UnitsPerPurchaseUnit:   tc.Input.UnitsPerPurchaseUnit,
				CostPerPurchaseUnitNGN: tc.Input.CostPerPurchaseUnitNGN,
			})
			require.NoError(t, err)

			require.InDelta(t, tc.Expected.LeadTimeDemand, got.LeadTimeDemand, 1e-9)
			require.InDelta(t, tc.Expected.SafetyStockRaw, got.SafetyStockRaw, 1e-4)
			require.InDelta(t, tc.Expected.SafetyStock, got.SafetyStock, 1e-9)
			require.InDelta(t, tc.Expected.ReorderPoint, got.ReorderPoint, 1e-9)
			require.InDelta(t, tc.Expected.StockPosition, got.StockPosition, 1e-9)
			require.Equal(t, tc.Expected.OrderNeeded, got.OrderNeeded)
			require.InDelta(t, tc.Expected.OrderUpToRaw, got.OrderUpToRaw, 1e-4)
			require.Equal(t, tc.Expected.PurchaseUnits, got.PurchaseUnits)
			require.InDelta(t, tc.Expected.OrderQuantityBase, got.OrderQuantityBase, 1e-9)
			require.True(t, tc.Expected.EstimatedCostNGN.Equal(got.EstimatedCostNGN),
				"expected %s, got %s", tc.Expected.EstimatedCostNGN, got.EstimatedCostNGN)
		})
	}

	msg := restock.BuildMessage(4, "carton", "Peak milk", decimal.NewFromInt(120000))
	require.Equal(t, "Buy 4 cartons of Peak milk (about ₦120,000)", msg)

	singularMsg := restock.BuildMessage(1, "carton", "Peak milk", decimal.NewFromInt(30000))
	require.Equal(t, "Buy 1 carton of Peak milk (about ₦30,000)", singularMsg)
}

// TestFR8_TR8_TR11_RestockEdgeCases covers every situation in docs/RESTOCK_LOGIC.md Section 4:
// zero-sales below one purchase unit, slow-moving (28 days), unit conversion cost math,
// limited history (<14 days SS floor), no expected figure & no sales, and learned lead time (TR8).
func TestFR8_TR8_TR11_RestockEdgeCases(t *testing.T) {
	t.Run("zero-sales forecasts summing below one purchase unit -> no order", func(t *testing.T) {
		res, err := restock.Calculate(restock.Input{
			Z:                      1.65,
			SigmaE:                 0.5,
			LeadTimeDays:           2,
			RestockIntervalDays:    7,
			DailyForecasts:         []float64{1, 0, 0, 1, 0, 1, 0, 1, 0}, // sum = 4 < 12 packs/carton
			StockOnHand:            0,
			UnitsPerPurchaseUnit:   12,
			CostPerPurchaseUnitNGN: decimal.NewFromInt(30000),
		})
		require.NoError(t, err)
		require.False(t, res.OrderNeeded)
		require.Equal(t, "below_one_purchase_unit", res.SkipReason)
		require.Equal(t, 0, res.PurchaseUnits)
	})

	t.Run("slow-moving (28 days without sales) -> slow_moving, no order", func(t *testing.T) {
		res, err := restock.Calculate(restock.Input{
			Z:                      1.65,
			SigmaE:                 1,
			LeadTimeDays:           2,
			RestockIntervalDays:    7,
			DailyForecasts:         []float64{2, 2, 2, 2, 2, 2, 2, 2, 2},
			StockOnHand:            0,
			UnitsPerPurchaseUnit:   1,
			CostPerPurchaseUnitNGN: decimal.NewFromInt(12000),
			HasHistoryContext:      true,
			SalesHistoryDays:       30,
			DaysSinceLastSale:      28,
		})
		require.NoError(t, err)
		require.True(t, res.SlowMoving)
		require.False(t, res.OrderNeeded)
		require.Equal(t, "slow_moving", res.SkipReason)
	})

	t.Run("limited history (<14 days) floors SS at one day average sales", func(t *testing.T) {
		res, err := restock.Calculate(restock.Input{
			Z:                      1.65,
			SigmaE:                 0.2, // raw z*sigma*sqrt(2) = 0.4667 < avgDailySales 4.0
			LeadTimeDays:           2,
			RestockIntervalDays:    7,
			DailyForecasts:         []float64{4, 4, 4, 4, 4, 4, 4, 4, 4},
			StockOnHand:            10,
			UnitsPerPurchaseUnit:   12,
			CostPerPurchaseUnitNGN: decimal.NewFromInt(30000),
			HasHistoryContext:      true,
			SalesHistoryDays:       6,
			AvgDailySales:          4.0,
			DaysSinceLastSale:      1,
		})
		require.NoError(t, err)
		require.True(t, res.LimitedHistory)
		require.InDelta(t, 4.0, res.SafetyStock, 1e-9)
		require.InDelta(t, 12.0, res.ReorderPoint, 1e-9) // DL=8 + SS=4
		require.True(t, res.OrderNeeded)
	})

	t.Run("no expected figure and no sales -> needs_more_sales", func(t *testing.T) {
		res, err := restock.Calculate(restock.Input{
			Z:                      1.65,
			SigmaE:                 0,
			LeadTimeDays:           2,
			RestockIntervalDays:    7,
			StockOnHand:            5,
			UnitsPerPurchaseUnit:   1,
			CostPerPurchaseUnitNGN: decimal.NewFromInt(1000),
			HasHistoryContext:      true,
			NoHistoryNoEstimate:    true,
		})
		require.NoError(t, err)
		require.True(t, res.NeedsMoreSales)
		require.False(t, res.OrderNeeded)
		require.Equal(t, "needs_more_sales", res.SkipReason)
	})

	t.Run("unit conversion exact decimal cost (TR11)", func(t *testing.T) {
		costPerBase := decimal.RequireFromString("2500.00")
		unitsPerCarton := decimal.NewFromInt(12)
		costPerCarton := costPerBase.Mul(unitsPerCarton)

		res, err := restock.Calculate(restock.Input{
			Z:                      1.65,
			SigmaE:                 2,
			LeadTimeDays:           2,
			RestockIntervalDays:    7,
			DailyForecasts:         []float64{5, 4, 4, 5, 6, 7, 5, 4, 4},
			StockOnHand:            10,
			UnitsPerPurchaseUnit:   12,
			CostPerPurchaseUnitNGN: costPerCarton,
		})
		require.NoError(t, err)
		require.Equal(t, 4, res.PurchaseUnits)
		require.InDelta(t, 48.0, res.OrderQuantityBase, 1e-9)
		require.Equal(t, "120000", res.EstimatedCostNGN.String())
	})

	t.Run("learned lead time (TR8): ceil(max(entered, mean(last 3))) once 3 actuals exist", func(t *testing.T) {
		// Fewer than 3 actuals -> keep entered L=2.
		require.Equal(t, 2, restock.EffectiveLeadTime(2, []int{4, 5}))
		// 3 actuals with mean 3.333 -> ceil(max(2, 3.333)) = 4.
		require.Equal(t, 4, restock.EffectiveLeadTime(2, []int{3, 3, 4}))
		// More than 3 actuals -> uses last 3 only ([2, 3, 2], mean 2.333 -> 3; entered 5 -> max is 5).
		require.Equal(t, 5, restock.EffectiveLeadTime(5, []int{9, 8, 2, 3, 2}))
		// Exact integer mean -> epsilon guard avoids 3.0000000001 rounding to 4.
		require.Equal(t, 3, restock.EffectiveLeadTime(2, []int{3, 3, 3}))
	})
}
