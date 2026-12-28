package db_test

import (
	"context"
	"database/sql"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strconv"
	"testing"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/auth"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/dashboard"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/forecast"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/notes"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/products"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/stock"
	"github.com/jackc/pgx/v5"
	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
)

// TestNFR4_TenantRepositoryMethodsRequireShopID uses reflection to enforce SECURITY.md S5
// and E02-S3: every exported method on tenant repositories must take (context.Context, int64)
// as its first two parameters (ctx, shopID).
func TestNFR4_TenantRepositoryMethodsRequireShopID(t *testing.T) {
	ctxType := reflect.TypeOf((*context.Context)(nil)).Elem()
	int64Type := reflect.TypeOf(int64(0))

	repos := []any{
		(*db.TenantRepository)(nil),
		(*products.Repository)(nil),
		(*stock.Repository)(nil),
		(*restock.Repository)(nil),
		(*notes.Repository)(nil),
		(*forecast.Repository)(nil),
		(*dashboard.Repository)(nil),
	}

	for _, repo := range repos {
		rt := reflect.TypeOf(repo)
		require.Greater(t, rt.NumMethod(), 0, "tenant repository %s must expose methods", rt)
		for i := range rt.NumMethod() {
			m := rt.Method(i)
			mt := m.Type
			// Receiver is index 0; expected params: [0]=recv, [1]=context.Context, [2]=shopID int64.
			require.GreaterOrEqual(
				t,
				mt.NumIn(),
				3,
				"tenant repo method %s.%s must accept (ctx context.Context, shopID int64, ...)",
				rt, m.Name,
			)
			require.True(
				t,
				mt.In(1).Implements(ctxType),
				"tenant repo method %s.%s param 1 must be context.Context",
				rt, m.Name,
			)
			require.Equal(
				t,
				int64Type,
				mt.In(2),
				"tenant repo method %s.%s param 2 must be shopID int64",
				rt, m.Name,
			)
		}
	}
}

func TestTC12_CrossShopProductReturns404(t *testing.T) {
	connStr, cleanup := startTestPostgres(t)
	defer cleanup()

	sqlDB, err := sql.Open("pgx", connStr)
	require.NoError(t, err)
	require.NoError(t, goose.SetDialect("postgres"))
	require.NoError(t, goose.Up(sqlDB, migrationsDir(t)))
	user1, shop1 := seedUserAndShop(t, sqlDB, "shopA@example.test", "Shop A")
	user2, shop2 := seedUserAndShop(t, sqlDB, "shopB@example.test", "Shop B")

	var shop2ProductID int64
	err = sqlDB.QueryRowContext(
		t.Context(),
		`INSERT INTO products (shop_id, name, unit, cost_price, selling_price)
		 VALUES ($1, 'Private Item', 'pack', 1000.00, 1500.00) RETURNING product_id`,
		shop2,
	).Scan(&shop2ProductID)
	require.NoError(t, err)
	require.NoError(t, sqlDB.Close())

	pool, err := db.NewPool(t.Context(), connStr)
	require.NoError(t, err)
	defer pool.Close()

	repo := db.NewTenantRepository(db.NewStore(pool))
	secret := []byte("test-jwt-secret-must-be-at-least-32-bytes-long-012345")
	now := time.Date(2026, 12, 15, 13, 0, 0, 0, time.UTC)
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))

	mw := httpx.RequireAuth(
		func(tok string, at time.Time) (int64, int64, error) {
			return auth.ParseAccessToken(secret, tok, at)
		},
		func() time.Time { return now },
		logger,
	)

	handler := mw(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		sid, ok := httpx.ShopIDFromContext(r.Context())
		if !ok {
			httpx.WriteError(w, logger, httpx.Unauthorized("missing_shop", "Authentication required."))
			return
		}
		pid, parseErr := strconv.ParseInt(r.URL.Query().Get("id"), 10, 64)
		require.NoError(t, parseErr)
		prod, getErr := repo.GetProduct(r.Context(), sid, pid)
		if errors.Is(getErr, pgx.ErrNoRows) {
			httpx.WriteError(w, logger, httpx.NotFound("product_not_found", "Product not found."))
			return
		}
		if getErr != nil {
			httpx.WriteError(w, logger, getErr)
			return
		}
		httpx.WriteJSON(w, http.StatusOK, prod)
	}))

	// Shop A tries to read Shop B's product -> must return 404 (TC12, S5).
	tokShopA, err := auth.SignAccessToken(secret, user1, shop1, now, 15*time.Minute)
	require.NoError(t, err)
	reqA := httptest.NewRequestWithContext(t.Context(), http.MethodGet, "/products?id="+strconv.FormatInt(shop2ProductID, 10), nil)
	reqA.Header.Set("Authorization", "Bearer "+tokShopA)
	recA := httptest.NewRecorder()
	handler.ServeHTTP(recA, reqA)
	require.Equal(t, http.StatusNotFound, recA.Code)

	// Shop B reads its own product -> 200.
	tokShopB, err := auth.SignAccessToken(secret, user2, shop2, now, 15*time.Minute)
	require.NoError(t, err)
	reqB := httptest.NewRequestWithContext(t.Context(), http.MethodGet, "/products?id="+strconv.FormatInt(shop2ProductID, 10), nil)
	reqB.Header.Set("Authorization", "Bearer "+tokShopB)
	recB := httptest.NewRecorder()
	handler.ServeHTTP(recB, reqB)
	require.Equal(t, http.StatusOK, recB.Code)
}
