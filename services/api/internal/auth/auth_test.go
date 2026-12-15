package auth_test

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"runtime"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/auth"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/config"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/go-chi/chi/v5"
	_ "github.com/jackc/pgx/v5/stdlib"
	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

type testClock struct {
	now time.Time
}

func (c *testClock) Now() time.Time { return c.now }
func (c *testClock) Advance(d time.Duration) {
	c.now = c.now.Add(d)
}

func newTestAuthEnv(t *testing.T) (*chi.Mux, *auth.Service, *db.Store, *testClock, config.Config, func()) {
	t.Helper()
	ctx := t.Context()

	ctr, err := postgres.Run(
		ctx,
		"postgres:17",
		postgres.WithDatabase("fyp_auth_test"),
		postgres.WithUsername("fyp"),
		postgres.WithPassword("fyp_test"),
		testcontainers.WithWaitStrategy(
			wait.ForLog("database system is ready to accept connections").
				WithOccurrence(2).
				WithStartupTimeout(60*time.Second),
		),
	)
	require.NoError(t, err)

	connStr, err := ctr.ConnectionString(ctx, "sslmode=disable")
	require.NoError(t, err)

	_, file, _, ok := runtime.Caller(0)
	require.True(t, ok)
	migDir := filepath.Clean(filepath.Join(filepath.Dir(file), "..", "..", "..", "..", "db", "migrations"))

	sqlDB, err := sql.Open("pgx", connStr)
	require.NoError(t, err)
	require.NoError(t, goose.SetDialect("postgres"))
	require.NoError(t, goose.Up(sqlDB, migDir))
	require.NoError(t, sqlDB.Close())

	pool, err := db.NewPool(ctx, connStr)
	require.NoError(t, err)

	cfg := config.Config{
		AppEnv:             "test",
		JWTSecret:          "test-jwt-secret-must-be-at-least-32-bytes-long-012345",
		BcryptCost:         4, // fast in tests; config default in production is A4=12
		AccessTokenTTL:     15 * time.Minute,
		RefreshTokenTTL:    30 * 24 * time.Hour,
		LoginMaxFailures:   5,
		LoginWindow:        15 * time.Minute,
		LoginBlockDuration: 15 * time.Minute,
	}

	clk := &testClock{now: time.Date(2026, 12, 15, 10, 0, 0, 0, time.UTC)}
	store := db.NewStore(pool)
	svc := auth.NewService(store, cfg).WithClock(clk.Now)
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	handler := auth.NewHandler(svc, logger)

	r := chi.NewRouter()
	r.Post("/api/v1/auth/register", handler.Register)
	r.Post("/api/v1/auth/login", handler.Login)
	r.Post("/api/v1/auth/refresh", handler.Refresh)
	r.Post("/api/v1/auth/logout", handler.Logout)

	cleanup := func() {
		pool.Close()
		termCtx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
		defer cancel()
		_ = ctr.Terminate(termCtx)
	}
	return r, svc, store, clk, cfg, cleanup
}

func doJSON(t *testing.T, h http.Handler, method, path string, body any, cookies ...*http.Cookie) *httptest.ResponseRecorder {
	t.Helper()
	var buf bytes.Buffer
	if body != nil {
		require.NoError(t, json.NewEncoder(&buf).Encode(body))
	}
	req := httptest.NewRequestWithContext(t.Context(), method, path, &buf)
	req.Header.Set("Content-Type", "application/json")
	for _, c := range cookies {
		req.AddCookie(c)
	}
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func findCookie(t *testing.T, rec *httptest.ResponseRecorder, name string) *http.Cookie {
	t.Helper()
	for _, c := range rec.Result().Cookies() {
		if c.Name == name {
			return c
		}
	}
	return nil
}

func TestFR1_RegisterLoginRefreshAndLogout(t *testing.T) {
	r, _, _, clk, cfg, cleanup := newTestAuthEnv(t)
	defer cleanup()

	// Missing phone and email -> 422.
	rec := doJSON(t, r, http.MethodPost, "/api/v1/auth/register", map[string]any{
		"name":      "Mama Tunde",
		"password":  "secretpass123",
		"shop_name": "Tunde Provisions",
	})
	require.Equal(t, http.StatusUnprocessableEntity, rec.Code)

	// Valid registration with email -> 201 + access token + HttpOnly Secure SameSite=Lax refresh cookie.
	rec = doJSON(t, r, http.MethodPost, "/api/v1/auth/register", map[string]any{
		"name":               "Mama Tunde",
		"email":              "Tunde@Shop.ng",
		"password":           "secretpass123",
		"shop_name":          "Tunde Provisions",
		"preferred_language": "pcm",
	})
	require.Equal(t, http.StatusCreated, rec.Code)

	var regResp auth.AuthResponse
	require.NoError(t, json.Unmarshal(rec.Body.Bytes(), &regResp))
	require.NotEmpty(t, regResp.AccessToken)
	require.Equal(t, 900, regResp.ExpiresIn)

	uid, shopID, err := auth.ParseAccessToken([]byte(cfg.JWTSecret), regResp.AccessToken, clk.Now())
	require.NoError(t, err)
	require.Positive(t, uid)
	require.Positive(t, shopID)

	// Duplicate email (case-insensitive) -> 409 Conflict.
	dupRec := doJSON(t, r, http.MethodPost, "/api/v1/auth/register", map[string]any{
		"name":      "Another",
		"email":     "tunde@shop.ng",
		"password":  "secretpass123",
		"shop_name": "Duplicate Shop",
	})
	require.Equal(t, http.StatusConflict, dupRec.Code)

	// Login -> 200 + refresh cookie with S3 attributes.
	loginRec := doJSON(t, r, http.MethodPost, "/api/v1/auth/login", map[string]any{
		"identifier": "tunde@shop.ng",
		"password":   "secretpass123",
	})
	require.Equal(t, http.StatusOK, loginRec.Code)
	cookie1 := findCookie(t, loginRec, auth.RefreshCookieName)
	require.NotNil(t, cookie1)
	require.True(t, cookie1.HttpOnly)
	require.True(t, cookie1.Secure)
	require.Equal(t, http.SameSiteLaxMode, cookie1.SameSite)
	require.Equal(t, auth.RefreshCookiePath, cookie1.Path)
	require.NotEmpty(t, cookie1.Value)

	// Refresh rotates token (TR5).
	clk.Advance(2 * time.Minute)
	refRec := doJSON(t, r, http.MethodPost, "/api/v1/auth/refresh", nil, cookie1)
	require.Equal(t, http.StatusOK, refRec.Code)
	cookie2 := findCookie(t, refRec, auth.RefreshCookieName)
	require.NotNil(t, cookie2)
	require.NotEqual(t, cookie1.Value, cookie2.Value)

	// Reuse of rotated token (cookie1) must return 401 AND revoke cookie2's family (SECURITY.md section 4).
	reuseRec := doJSON(t, r, http.MethodPost, "/api/v1/auth/refresh", nil, cookie1)
	require.Equal(t, http.StatusUnauthorized, reuseRec.Code)

	afterReuseRec := doJSON(t, r, http.MethodPost, "/api/v1/auth/refresh", nil, cookie2)
	require.Equal(t, http.StatusUnauthorized, afterReuseRec.Code)

	// Fresh login then logout -> 204, cookie cleared, refresh rejected.
	loginRec2 := doJSON(t, r, http.MethodPost, "/api/v1/auth/login", map[string]any{
		"identifier": "tunde@shop.ng",
		"password":   "secretpass123",
	})
	require.Equal(t, http.StatusOK, loginRec2.Code)
	cookie3 := findCookie(t, loginRec2, auth.RefreshCookieName)
	require.NotNil(t, cookie3)

	logoutRec := doJSON(t, r, http.MethodPost, "/api/v1/auth/logout", nil, cookie3)
	require.Equal(t, http.StatusNoContent, logoutRec.Code)
	cleared := findCookie(t, logoutRec, auth.RefreshCookieName)
	require.NotNil(t, cleared)
	require.Less(t, cleared.MaxAge, 0)

	postLogoutRefresh := doJSON(t, r, http.MethodPost, "/api/v1/auth/refresh", nil, cookie3)
	require.Equal(t, http.StatusUnauthorized, postLogoutRefresh.Code)
}
