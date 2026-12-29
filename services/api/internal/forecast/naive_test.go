package forecast_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"testing"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/forecast"
	"github.com/stretchr/testify/require"
)

type seasonalNaiveFile struct {
	Cases []struct {
		ID       string    `json:"id"`
		History  []float64 `json:"history"`
		Horizon  int       `json:"horizon"`
		Expected []float64 `json:"expected"`
	} `json:"cases"`
}

func TestFR7_TR9_SeasonalNaiveSharedVectors(t *testing.T) {
	_, file, _, ok := runtime.Caller(0)
	require.True(t, ok)
	repoRoot := filepath.Clean(filepath.Join(filepath.Dir(file), "..", "..", "..", ".."))

	root, err := os.OpenRoot(repoRoot)
	require.NoError(t, err)
	defer func() { _ = root.Close() }()

	raw, err := root.ReadFile("contracts/seasonal_naive_cases.json")
	require.NoError(t, err)

	var gf seasonalNaiveFile
	require.NoError(t, json.Unmarshal(raw, &gf))
	require.GreaterOrEqual(t, len(gf.Cases), 3)

	for _, tc := range gf.Cases {
		t.Run(tc.ID, func(t *testing.T) {
			got, err := forecast.SeasonalNaive(tc.History, tc.Horizon)
			require.NoError(t, err)
			require.Len(t, got, len(tc.Expected))
			for i := range tc.Expected {
				require.InDelta(t, tc.Expected[i], got[i], 1e-9)
			}
		})
	}
}

func TestFR7_E09S2_FallbackNeedsMoreSales(t *testing.T) {
	vals, method, limited, ok := forecast.FallbackProductForecast(nil, nil, 7)
	require.False(t, ok)
	require.True(t, limited)
	require.Equal(t, "needs_more_sales", method)
	require.Empty(t, vals)

	zero := 0.0
	vals, method, limited, ok = forecast.FallbackProductForecast(nil, &zero, 7)
	require.False(t, ok)
	require.True(t, limited)
	require.Equal(t, "needs_more_sales", method)
	require.Empty(t, vals)
}
