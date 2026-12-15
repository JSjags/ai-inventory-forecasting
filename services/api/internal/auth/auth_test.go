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
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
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
	r.Group(func(pr chi.Router) {
		pr.Use(httpx.RequireAuth(
			func(tok string, at time.Time) (int64, int64, error) {
				return auth.ParseAccessToken([]byte(cfg.JWTSecret), tok, at)
			},
			clk.Now,
			logger,
		))
		pr.Get("/api/v1/shop", handler.GetShop)
		pr.Patch("/api/v1/shop", handler.UpdateShop)
	})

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

func TestTC11_LoginLockout(t *testing.T) {
	r, _, store, clk, _, cleanup := newTestAuthEnv(t)
	defer cleanup()

	// Register a trader account.
	reg := doJSON(t, r, http.MethodPost, "/api/v1/auth/register", map[string]any{
		"name":      "Chidi",
		"phone":     "08031234567",
		"password":  "correctpass99",
		"shop_name": "Chidi Mart",
	})
	require.Equal(t, http.StatusCreated, reg.Code)

	// 4 wrong passwords + 1 successful login must NOT reset the 15-minute failure window (E02-S2).
	for range 4 {
		rec := doJSON(t, r, http.MethodPost, "/api/v1/auth/login", map[string]any{
			"identifier": "08031234567",
			"password":   "wrongpass",
		})
		require.Equal(t, http.StatusUnauthorized, rec.Code)
		clk.Advance(time.Minute)
	}

	// Successful login at minute 4 still succeeds.
	okRec := doJSON(t, r, http.MethodPost, "/api/v1/auth/login", map[string]any{
		"identifier": "08031234567",
		"password":   "correctpass99",
	})
	require.Equal(t, http.StatusOK, okRec.Code)
	clk.Advance(time.Minute)

	// 5th failure within 15 min triggers the 15-minute lockout.
	fifthFail := doJSON(t, r, http.MethodPost, "/api/v1/auth/login", map[string]any{
		"identifier": "08031234567",
		"password":   "wrongpass",
	})
	require.Equal(t, http.StatusUnauthorized, fifthFail.Code)

	// 6th attempt even with CORRECT password is blocked with identical generic 401 message (TC11).
	clk.Advance(time.Minute)
	sixthAttempt := doJSON(t, r, http.MethodPost, "/api/v1/auth/login", map[string]any{
		"identifier": "08031234567",
		"password":   "correctpass99",
	})
	require.Equal(t, http.StatusUnauthorized, sixthAttempt.Code)
	require.Equal(t, fifthFail.Body.String(), sixthAttempt.Body.String())

	// Unknown identifier is counted and returns the exact same 401 JSON (no enumeration).
	unknownBody := ""
	for i := range 6 {
		rec := doJSON(t, r, http.MethodPost, "/api/v1/auth/login", map[string]any{
			"identifier": "ghost@unknown.ng",
			"password":   "anything",
		})
		require.Equal(t, http.StatusUnauthorized, rec.Code)
		if i == 0 {
			unknownBody = rec.Body.String()
		}
		require.Equal(t, fifthFail.Body.String(), rec.Body.String())
	}
	require.Equal(t, fifthFail.Body.String(), unknownBody)

	var ghostCount int
	err := store.Pool().QueryRow(
		t.Context(),
		`SELECT count(*) FROM login_attempts WHERE identifier = 'ghost@unknown.ng' AND succeeded = false`,
	).Scan(&ghostCount)
	require.NoError(t, err)
	require.Equal(t, 5, ghostCount, "5 failures recorded before 6th attempt was short-circuited by lockout")

	// After 15 minutes from the 5th failure, the known account can log in again.
	clk.Advance(15 * time.Minute)
	unblocked := doJSON(t, r, http.MethodPost, "/api/v1/auth/login", map[string]any{
		"identifier": "08031234567",
		"password":   "correctpass99",
	})
	require.Equal(t, http.StatusOK, unblocked.Code)
}

func TestE02S4_ShopSettings(t *testing.T) {
	r, _, _, _, _, cleanup := newTestAuthEnv(t)
	defer cleanup()

	// Register trader and obtain JWT.
	reg := doJSON(t, r, http.MethodPost, "/api/v1/auth/register", map[string]any{
		"name":      "Amina",
		"email":     "amina@shop.ng",
		"password":  "strongpass123",
		"shop_name": "Amina Provisions",
	})
	require.Equal(t, http.StatusCreated, reg.Code)
	var authResp auth.AuthResponse
	require.NoError(t, json.Unmarshal(reg.Body.Bytes(), &authResp))

	doAuthed := func(method, path string, body any) *httptest.ResponseRecorder {
		var buf bytes.Buffer
		if body != nil {
			require.NoError(t, json.NewEncoder(&buf).Encode(body))
		}
		req := httptest.NewRequestWithContext(t.Context(), method, path, &buf)
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Authorization", "Bearer "+authResp.AccessToken)
		rec := httptest.NewRecorder()
		r.ServeHTTP(rec, req)
		return rec
	}

	// Unauthenticated GET /api/v1/shop -> 401.
	unauthRec := doJSON(t, r, http.MethodGet, "/api/v1/shop", nil)
	require.Equal(t, http.StatusUnauthorized, unauthRec.Code)

	// Authenticated GET returns defaults (R=7, service_level=0.95).
	getRec := doAuthed(http.MethodGet, "/api/v1/shop", nil)
	require.Equal(t, http.StatusOK, getRec.Code)
	var shop auth.ShopResponse
	require.NoError(t, json.Unmarshal(getRec.Body.Bytes(), &shop))
	require.Equal(t, "Amina Provisions", shop.Name)
	require.Equal(t, int32(7), shop.RestockIntervalDays)
	require.InDelta(t, 0.95, shop.ServiceLevel, 1e-6)

	// Invalid service_level -> 422.
	badSL := doAuthed(http.MethodPatch, "/api/v1/shop", map[string]any{"service_level": 0.85})
	require.Equal(t, http.StatusUnprocessableEntity, badSL.Code)

	// Invalid restock_interval_days (0 and 61) -> 422.
	require.Equal(t, http.StatusUnprocessableEntity, doAuthed(http.MethodPatch, "/api/v1/shop", map[string]any{"restock_interval_days": 0}).Code)
	require.Equal(t, http.StatusUnprocessableEntity, doAuthed(http.MethodPatch, "/api/v1/shop", map[string]any{"restock_interval_days": 61}).Code)

	// Valid update -> 200 with updated values persisted.
	updRec := doAuthed(http.MethodPatch, "/api/v1/shop", map[string]any{
		"restock_interval_days": 14,
		"service_level":         0.975,
	})
	require.Equal(t, http.StatusOK, updRec.Code)
	require.NoError(t, json.Unmarshal(updRec.Body.Bytes(), &shop))
	require.Equal(t, int32(14), shop.RestockIntervalDays)
	require.InDelta(t, 0.975, shop.ServiceLevel, 1e-6)
}
