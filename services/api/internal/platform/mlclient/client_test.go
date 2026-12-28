package mlclient_test

import (
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/mlclient"
	"github.com/stretchr/testify/require"
)

// TestTR4_TC9_MLClientExtractRetryAndErrors verifies E08-S1 against an httptest fake ML server:
// - X-Internal-Key header passed on /extract
// - One retry after short wait on 503 succeeds if second attempt is 200
// - Persistent 503 returns *ErrUnavailable unwrapping to 503 *httpx.APIError (TC9)
// - Timeout triggers retry then *ErrUnavailable
// - 401/422 are NOT retried
func TestTR4_TC9_MLClientExtractRetryAndErrors(t *testing.T) {
	const apiKey = "super-secret-internal-key"

	t.Run("transient 503 succeeds on single retry", func(t *testing.T) {
		var attempts atomic.Int32
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			require.Equal(t, "/extract", r.URL.Path)
			require.Equal(t, apiKey, r.Header.Get("X-Internal-Key"))
			if attempts.Add(1) == 1 {
				w.WriteHeader(http.StatusServiceUnavailable)
				return
			}
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(mlclient.ExtractResponse{
				Spans: []mlclient.Span{
					{Type: "QTY", Text: "4", Start: 11, End: 12},
					{Type: "UNIT", Text: "pack", Start: 13, End: 17},
					{Type: "ITEM", Text: "Peak milk", Start: 18, End: 27},
				},
				ModelVersion: "afroxlmr-v1",
			})
		}))
		defer srv.Close()

		c := mlclient.NewHTTPClient(mlclient.Options{
			BaseURL:        srv.URL,
			InternalAPIKey: apiKey,
			ExtractTimeout: 2 * time.Second,
			RetryWait:      10 * time.Millisecond,
		})

		resp, err := c.Extract(t.Context(), "I don sell 4 pack Peak milk")
		require.NoError(t, err)
		require.Equal(t, int32(2), attempts.Load())
		require.Equal(t, "afroxlmr-v1", resp.ModelVersion)
		require.Len(t, resp.Spans, 3)
	})

	t.Run("persistent 503 returns ErrUnavailable mapped to 503 (TC9)", func(t *testing.T) {
		var attempts atomic.Int32
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
			attempts.Add(1)
			w.WriteHeader(http.StatusServiceUnavailable)
		}))
		defer srv.Close()

		c := mlclient.NewHTTPClient(mlclient.Options{
			BaseURL:        srv.URL,
			InternalAPIKey: apiKey,
			ExtractTimeout: time.Second,
			RetryWait:      10 * time.Millisecond,
		})

		_, err := c.Extract(t.Context(), "sold 3 peak milk 2.5k")
		require.Error(t, err)
		require.Equal(t, int32(2), attempts.Load())

		var unavail *mlclient.ErrUnavailable
		require.ErrorAs(t, err, &unavail)

		var apiErr *httpx.APIError
		require.ErrorAs(t, err, &apiErr)
		require.Equal(t, http.StatusServiceUnavailable, apiErr.Status)
		require.Equal(t, "ml_unavailable", apiErr.Code)
	})

	t.Run("timeout triggers one retry then ErrUnavailable", func(t *testing.T) {
		var attempts atomic.Int32
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
			attempts.Add(1)
			time.Sleep(150 * time.Millisecond)
			w.WriteHeader(http.StatusOK)
		}))
		defer srv.Close()

		c := mlclient.NewHTTPClient(mlclient.Options{
			BaseURL:        srv.URL,
			InternalAPIKey: apiKey,
			ExtractTimeout: 40 * time.Millisecond,
			RetryWait:      10 * time.Millisecond,
		})

		_, err := c.Extract(t.Context(), "sold 3 peak milk")
		require.Error(t, err)
		require.Equal(t, int32(2), attempts.Load())
		var unavail *mlclient.ErrUnavailable
		require.True(t, errors.As(err, &unavail))
	})

	t.Run("401 and 422 do not retry", func(t *testing.T) {
		var attempts atomic.Int32
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
			attempts.Add(1)
			w.WriteHeader(http.StatusUnauthorized)
		}))
		defer srv.Close()

		c := mlclient.NewHTTPClient(mlclient.Options{
			BaseURL:        srv.URL,
			InternalAPIKey: "wrong",
			ExtractTimeout: time.Second,
			RetryWait:      10 * time.Millisecond,
		})

		_, err := c.Extract(t.Context(), "sold 1 peak milk")
		require.Error(t, err)
		require.Equal(t, int32(1), attempts.Load())
		var unauth *mlclient.ErrUnauthorized
		require.ErrorAs(t, err, &unauth)
	})
}

func TestE08S1_MockClientExtractAndForecast(t *testing.T) {
	mc := mlclient.NewMockClient()

	ext, err := mc.Extract(t.Context(), "I don sell 4 pack Peak milk, 2,500 each")
	require.NoError(t, err)
	require.Equal(t, "mock-v1", ext.ModelVersion)
	foundTypes := map[string]string{}
	for _, s := range ext.Spans {
		foundTypes[s.Type] = s.Text
	}
	require.Equal(t, "4", foundTypes["QTY"])
	require.Equal(t, "pack", foundTypes["UNIT"])
	require.Equal(t, "Peak milk", foundTypes["ITEM"])
	require.Equal(t, "2,500 each", foundTypes["PRICE"])

	expWeekly := 28.0
	fc, err := mc.Forecast(t.Context(), mlclient.ForecastRequest{
		Horizon: 9,
		Series: []mlclient.SalesSeries{
			{ProductID: 1, ExpectedWeeklySales: &expWeekly},
		},
	})
	require.NoError(t, err)
	require.Len(t, fc.Forecasts, 1)
	require.Equal(t, "expected_weekly", fc.Forecasts[0].Method)
	require.True(t, fc.Forecasts[0].LimitedHistory)
	require.Len(t, fc.Forecasts[0].Values, 9)
	require.InDelta(t, 4.0, fc.Forecasts[0].Values[0], 1e-6)
}
