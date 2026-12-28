package products_test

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
	"strconv"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/auth"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/products"
	"github.com/go-chi/chi/v5"
	_ "github.com/jackc/pgx/v5/stdlib"
	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

type testEnv struct {
	router  *chi.Mux
	pool    *db.Store
	sqlDB   *sql.DB
	secret  []byte
	now     time.Time
	cleanup func()
}

func newTestEnv(t *testing.T) *testEnv {
	t.Helper()
	ctx := t.Context()

	ctr, err := postgres.Run(
		ctx,
		"postgres:17",
		postgres.WithDatabase("fyp_products_test"),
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

	pool, err := db.NewPool(ctx, connStr)
	require.NoError(t, err)

	store := db.NewStore(pool)
	secret := []byte("test-jwt-secret-must-be-at-least-32-bytes-long-012345")
	now := time.Date(2026, 12, 28, 10, 0, 0, 0, time.UTC)
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))

	h := products.NewHandler(products.NewService(products.NewRepository(store)), logger)

	r := chi.NewRouter()
	r.Group(func(pr chi.Router) {
		pr.Use(httpx.RequireAuth(
			func(tok string, at time.Time) (int64, int64, error) {
				return auth.ParseAccessToken(secret, tok, at)
			},
			func() time.Time { return now },
			logger,
		))
		pr.Get("/api/v1/products", h.List)
		pr.Post("/api/v1/products", h.Create)
		pr.Patch("/api/v1/products/{id}", h.Update)
	})

	return &testEnv{
		router: r,
		pool:   store,
		sqlDB:  sqlDB,
		secret: secret,
		now:    now,
		cleanup: func() {
			_ = sqlDB.Close()
			pool.Close()
			termCtx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
			defer cancel()
			_ = ctr.Terminate(termCtx)
		},
	}
}

func (e *testEnv) seedShopAndToken(t *testing.T, email, shopName string) (int64, string) {
	t.Helper()
	var userID, shopID int64
	err := e.sqlDB.QueryRowContext(
		t.Context(),
		`INSERT INTO users (name, email, password_hash) VALUES ($1, $2, 'hash') RETURNING user_id`,
		"Trader "+shopName, email,
	).Scan(&userID)
	require.NoError(t, err)

	err = e.sqlDB.QueryRowContext(
		t.Context(),
		`INSERT INTO shops (user_id, name) VALUES ($1, $2) RETURNING shop_id`,
		userID, shopName,
	).Scan(&shopID)
	require.NoError(t, err)

	tok, err := auth.SignAccessToken(e.secret, userID, shopID, e.now, 15*time.Minute)
	require.NoError(t, err)
	return shopID, tok
}

func doReq(t *testing.T, h http.Handler, method, path, tok string, body any) *httptest.ResponseRecorder {
	t.Helper()
	var buf bytes.Buffer
	if body != nil {
		require.NoError(t, json.NewEncoder(&buf).Encode(body))
	}
	req := httptest.NewRequestWithContext(t.Context(), method, path, &buf)
	req.Header.Set("Content-Type", "application/json")
	if tok != "" {
		req.Header.Set("Authorization", "Bearer "+tok)
	}
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func TestFR2_ProductCRUDAndValidation(t *testing.T) {
	env := newTestEnv(t)
	defer env.cleanup()

	shopA, tokA := env.seedShopAndToken(t, "shop-a@example.test", "Mama Ngozi Stores")
	_, tokB := env.seedShopAndToken(t, "shop-b@example.test", "Baba Tunde Provision")

	// 1. Create product with opening_stock, unit_conversions, purchase_unit, and expected_weekly_sales.
	createRec := doReq(t, env.router, http.MethodPost, "/api/v1/products", tokA, map[string]any{
		"name":                  "Peak milk",
		"aliases":               []string{"peak", "Peak Tin", "peak"},
		"unit":                  "pack",
		"purchase_unit":         "carton",
		"unit_conversions":      map[string]any{"carton": 12},
		"cost_price":            2500,
		"selling_price":         3000,
		"opening_stock":         18,
		"lead_time_days":        2,
		"expected_weekly_sales": 28,
	})
	require.Equal(t, http.StatusCreated, createRec.Code, createRec.Body.String())

	var peak products.ProductResponse
	require.NoError(t, json.Unmarshal(createRec.Body.Bytes(), &peak))
	require.Equal(t, "Peak milk", peak.Name)
	require.Equal(t, []string{"peak", "Peak Tin"}, peak.Aliases)
	require.Equal(t, "pack", peak.Unit)
	require.NotNil(t, peak.PurchaseUnit)
	require.Equal(t, "carton", *peak.PurchaseUnit)
	require.InDelta(t, 12.0, peak.UnitConversions["carton"], 1e-6)
	require.InDelta(t, 18.0, peak.StockOnHand, 1e-6)
	require.NotNil(t, peak.ExpectedWeeklySales)
	require.InDelta(t, 28.0, *peak.ExpectedWeeklySales, 1e-6)

	// Confirm opening_stock and stock_on_hand match in DB.
	var dbOpening, dbStock float64
	err := env.sqlDB.QueryRowContext(
		t.Context(),
		`SELECT opening_stock::double precision, stock_on_hand::double precision FROM products WHERE product_id = $1`,
		peak.ProductID,
	).Scan(&dbOpening, &dbStock)
	require.NoError(t, err)
	require.InDelta(t, 18.0, dbOpening, 1e-6)
	require.InDelta(t, 18.0, dbStock, 1e-6)

	// 2. Duplicate product name (case-insensitive) -> 409 Conflict.
	dupRec := doReq(t, env.router, http.MethodPost, "/api/v1/products", tokA, map[string]any{
		"name":          "PEAK MILK",
		"unit":          "pack",
		"cost_price":    2500,
		"selling_price": 3000,
	})
	require.Equal(t, http.StatusConflict, dupRec.Code)

	// Same product name in Shop B is allowed (per-shop uniqueness).
	shopBCreate := doReq(t, env.router, http.MethodPost, "/api/v1/products", tokB, map[string]any{
		"name":          "Peak milk",
		"unit":          "pack",
		"cost_price":    2500,
		"selling_price": 3000,
	})
	require.Equal(t, http.StatusCreated, shopBCreate.Code)

	// 3. Invalid unit_conversions (non-positive) -> 422.
	badConv := doReq(t, env.router, http.MethodPost, "/api/v1/products", tokA, map[string]any{
		"name":             "Indomie",
		"unit":             "pack",
		"unit_conversions": map[string]any{"carton": 0},
		"cost_price":       300,
		"selling_price":    400,
	})
	require.Equal(t, http.StatusUnprocessableEntity, badConv.Code)

	// 4. purchase_unit missing from unit_conversions -> 422.
	missingConv := doReq(t, env.router, http.MethodPost, "/api/v1/products", tokA, map[string]any{
		"name":             "Indomie",
		"unit":             "pack",
		"purchase_unit":    "carton",
		"unit_conversions": map[string]any{},
		"cost_price":       300,
		"selling_price":    400,
	})
	require.Equal(t, http.StatusUnprocessableEntity, missingConv.Code)

	// 5. Create second product without optional expected_weekly_sales; archive it directly and verify GET hides archived rows.
	indomieRec := doReq(t, env.router, http.MethodPost, "/api/v1/products", tokA, map[string]any{
		"name":          "Indomie",
		"unit":          "pack",
		"cost_price":    300,
		"selling_price": 400,
	})
	require.Equal(t, http.StatusCreated, indomieRec.Code)
	var indomie products.ProductResponse
	require.NoError(t, json.Unmarshal(indomieRec.Body.Bytes(), &indomie))
	require.Nil(t, indomie.ExpectedWeeklySales)

	_, err = env.sqlDB.ExecContext(
		t.Context(),
		`UPDATE products SET archived_at = now() WHERE shop_id = $1 AND product_id = $2`,
		shopA, indomie.ProductID,
	)
	require.NoError(t, err)

	listRec := doReq(t, env.router, http.MethodGet, "/api/v1/products", tokA, nil)
	require.Equal(t, http.StatusOK, listRec.Code)
	var listed []products.ProductResponse
	require.NoError(t, json.Unmarshal(listRec.Body.Bytes(), &listed))
	require.Len(t, listed, 1)
	require.Equal(t, peak.ProductID, listed[0].ProductID)

	// 6. PATCH product updates fields and clears nullable expected_weekly_sales; rejects invalid conversion drop.
	dropConv := doReq(t, env.router, http.MethodPatch, "/api/v1/products/"+strconv.FormatInt(peak.ProductID, 10), tokA, map[string]any{
		"unit_conversions": map[string]any{},
	})
	require.Equal(t, http.StatusUnprocessableEntity, dropConv.Code)

	patchRec := doReq(t, env.router, http.MethodPatch, "/api/v1/products/"+strconv.FormatInt(peak.ProductID, 10), tokA, map[string]any{
		"selling_price":         3100,
		"lead_time_days":        3,
		"expected_weekly_sales": nil,
	})
	require.Equal(t, http.StatusOK, patchRec.Code, patchRec.Body.String())
	var patched products.ProductResponse
	require.NoError(t, json.Unmarshal(patchRec.Body.Bytes(), &patched))
	require.InDelta(t, 3100.0, patched.SellingPrice, 1e-6)
	require.Equal(t, int32(3), patched.LeadTimeDays)
	require.Nil(t, patched.ExpectedWeeklySales)

	// 7. Cross-shop PATCH returns 404 (TC12, NFR4).
	crossPatch := doReq(t, env.router, http.MethodPatch, "/api/v1/products/"+strconv.FormatInt(peak.ProductID, 10), tokB, map[string]any{
		"selling_price": 9999,
	})
	require.Equal(t, http.StatusNotFound, crossPatch.Code)
}
