package forecast

import (
	"fmt"
	"math"
)

// SeasonalNaive implements thesis Equation 2.6 with weekly seasonality m=7:
// y_hat(t+h) = max(0, y(t+h-7)), cycling the last 7 daily observations for horizons > 7.
// Matches services/ml/app/forecasting.py and contracts/seasonal_naive_cases.json.
func SeasonalNaive(history []float64, horizon int) ([]float64, error) {
	if horizon < 1 {
		return nil, fmt.Errorf("horizon must be >= 1, got %d", horizon)
	}
	if len(history) < 7 {
		return nil, fmt.Errorf("seasonal naive requires at least 7 days of history, got %d", len(history))
	}
	last7 := history[len(history)-7:]
	out := make([]float64, horizon)
	for h := range horizon {
		v := last7[h%7]
		if v < 0 || math.IsNaN(v) || math.IsInf(v, 0) {
			v = 0
		}
		out[h] = v
	}
	return out, nil
}

// FallbackProductForecast produces a cold-start or seasonal-naive forecast entirely inside Go
// when the ML service is unavailable or times out (E09-S3, TC10).
func FallbackProductForecast(dailySeries []float64, expectedWeeklySales *float64, horizon int) (values []float64, method string, limitedHistory bool, ok bool) {
	if horizon < 1 {
		return nil, "", false, false
	}
	n := len(dailySeries)
	switch {
	case n >= 7:
		vals, err := SeasonalNaive(dailySeries, horizon)
		if err != nil {
			return nil, "", false, false
		}
		return vals, "seasonal_naive", n < 14, true
	case n > 0:
		sum := 0.0
		for _, v := range dailySeries {
			if v > 0 {
				sum += v
			}
		}
		avg := sum / float64(n)
		vals := make([]float64, horizon)
		for i := range horizon {
			vals[i] = avg
		}
		return vals, "average_to_date", true, true
	case expectedWeeklySales != nil && *expectedWeeklySales > 0:
		daily := *expectedWeeklySales / 7.0
		vals := make([]float64, horizon)
		for i := range horizon {
			vals[i] = daily
		}
		return vals, "expected_weekly", true, true
	default:
		// No expected figure and no sales -> needs_more_sales (RESTOCK_LOGIC.md §4).
		return nil, "needs_more_sales", true, false
	}
}
