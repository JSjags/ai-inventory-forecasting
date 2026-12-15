package httpx_test

import (
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/auth"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/stretchr/testify/require"
)

func TestTR3_UniformErrorJSONAllThesisStatusCodes(t *testing.T) {
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))

	cases := []struct {
		name       string
		err        error
		wantStatus int
		wantCode   string
	}{
		{"400", httpx.BadRequest("bad_request", "Malformed input", map[string]any{"field": "text"}), http.StatusBadRequest, "bad_request"},
		{"401", httpx.Unauthorized("unauthorized", "Invalid credentials"), http.StatusUnauthorized, "unauthorized"},
		{"403", httpx.Forbidden("forbidden", "Not permitted"), http.StatusForbidden, "forbidden"},
		{"404", httpx.NotFound("not_found", "Resource not found"), http.StatusNotFound, "not_found"},
		{"409", httpx.Conflict("conflict", "Duplicate product"), http.StatusConflict, "conflict"},
		{"422", httpx.Unprocessable("insufficient_stock", "Not enough stock", map[string]any{"available": 6}), http.StatusUnprocessableEntity, "insufficient_stock"},
		{"503", httpx.ServiceUnavailable("ml_unavailable", "ML service unavailable"), http.StatusServiceUnavailable, "ml_unavailable"},
		{"500", errors.New("pq: relation secret_table does not exist"), http.StatusInternalServerError, "internal_error"},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			rec := httptest.NewRecorder()
			httpx.WriteError(rec, logger, tc.err)
			require.Equal(t, tc.wantStatus, rec.Code)

			var env httpx.ErrorEnvelope
			require.NoError(t, json.Unmarshal(rec.Body.Bytes(), &env))
			require.Equal(t, tc.wantCode, env.Error.Code)
			require.NotEmpty(t, env.Error.Message)
			if tc.wantStatus == http.StatusInternalServerError {
				require.NotContains(t, env.Error.Message, "secret_table", "500 response must never leak SQL")
			}
		})
	}
}

func TestTC12_AuthMiddlewareLeewayAndRejections(t *testing.T) {
	secret := []byte("test-jwt-secret-must-be-at-least-32-bytes-long-012345")
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	issuedAt := time.Date(2026, 12, 15, 12, 0, 0, 0, time.UTC)
	now := issuedAt

	parse := func(tok string, at time.Time) (int64, int64, error) {
		return auth.ParseAccessToken(secret, tok, at)
	}
	mw := httpx.RequireAuth(parse, func() time.Time { return now }, logger)

	protected := mw(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		shopID, ok := httpx.ShopIDFromContext(r.Context())
		require.True(t, ok)
		userID, ok := httpx.UserIDFromContext(r.Context())
		require.True(t, ok)
		httpx.WriteJSON(w, http.StatusOK, map[string]int64{"user_id": userID, "shop_id": shopID})
	}))

	validTok, err := auth.SignAccessToken(secret, 7, 42, issuedAt, 15*time.Minute)
	require.NoError(t, err)

	// Missing token -> 401.
	rec := httptest.NewRecorder()
	protected.ServeHTTP(rec, httptest.NewRequestWithContext(t.Context(), http.MethodGet, "/protected", nil))
	require.Equal(t, http.StatusUnauthorized, rec.Code)

	// Altered token -> 401.
	req := httptest.NewRequestWithContext(t.Context(), http.MethodGet, "/protected", nil)
	req.Header.Set("Authorization", "Bearer "+validTok+"tampered")
	rec = httptest.NewRecorder()
	protected.ServeHTTP(rec, req)
	require.Equal(t, http.StatusUnauthorized, rec.Code)

	// Valid token -> 200 with shop_id in context.
	req = httptest.NewRequestWithContext(t.Context(), http.MethodGet, "/protected", nil)
	req.Header.Set("Authorization", "Bearer "+validTok)
	rec = httptest.NewRecorder()
	protected.ServeHTTP(rec, req)
	require.Equal(t, http.StatusOK, rec.Code)

	// Expired by 20s (within 30s clock-skew leeway, SECURITY.md section 4) -> still accepted.
	now = issuedAt.Add(15*time.Minute + 20*time.Second)
	req = httptest.NewRequestWithContext(t.Context(), http.MethodGet, "/protected", nil)
	req.Header.Set("Authorization", "Bearer "+validTok)
	rec = httptest.NewRecorder()
	protected.ServeHTTP(rec, req)
	require.Equal(t, http.StatusOK, rec.Code)

	// Expired by 45s (past 30s leeway) -> 401.
	now = issuedAt.Add(15*time.Minute + 45*time.Second)
	req = httptest.NewRequestWithContext(t.Context(), http.MethodGet, "/protected", nil)
	req.Header.Set("Authorization", "Bearer "+validTok)
	rec = httptest.NewRecorder()
	protected.ServeHTTP(rec, req)
	require.Equal(t, http.StatusUnauthorized, rec.Code)
}
