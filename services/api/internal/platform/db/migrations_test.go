package db_test

import (
	"context"
	"database/sql"
	"path/filepath"
	"runtime"
	"testing"
	"time"

	_ "github.com/jackc/pgx/v5/stdlib"
	"github.com/pressly/goose/v3"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

func migrationsDir(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	require.True(t, ok)
	// services/api/internal/platform/db/migrations_test.go -> repo root/db/migrations
	return filepath.Clean(filepath.Join(filepath.Dir(file), "..", "..", "..", "..", "..", "db", "migrations"))
}

func startTestPostgres(t *testing.T) (string, func()) {
	t.Helper()
	ctx := t.Context()
	ctr, err := postgres.Run(
		ctx,
		"postgres:17",
		postgres.WithDatabase("fyp_test"),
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

	cleanup := func() {
		termCtx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
		defer cancel()
		_ = ctr.Terminate(termCtx)
	}
	return connStr, cleanup
}

func TestO1_MigrationsUpDownUp(t *testing.T) {
	connStr, cleanup := startTestPostgres(t)
	defer cleanup()

	sqlDB, err := sql.Open("pgx", connStr)
	require.NoError(t, err)
	defer func() { _ = sqlDB.Close() }()

	dir := migrationsDir(t)
	require.NoError(t, goose.SetDialect("postgres"))

	expectedTables := []string{
		"users",
		"shops",
		"products",
		"notes",
		"transactions",
		"stock_adjustments",
		"forecasts",
		"restock_recommendations",
		"refresh_tokens",
		"login_attempts",
	}

	assertTableCount := func(want int) {
		t.Helper()
		var count int
		err := sqlDB.QueryRowContext(
			t.Context(),
			`SELECT count(*) FROM information_schema.tables
			 WHERE table_schema = 'public' AND table_name = ANY($1)`,
			expectedTables,
		).Scan(&count)
		require.NoError(t, err)
		require.Equal(t, want, count)
	}

	// Up
	require.NoError(t, goose.Up(sqlDB, dir))
	assertTableCount(len(expectedTables))

	// Idempotent second Up
	require.NoError(t, goose.Up(sqlDB, dir))
	assertTableCount(len(expectedTables))

	// Down to 0
	require.NoError(t, goose.DownTo(sqlDB, dir, 0))
	assertTableCount(0)

	// Re-apply Up
	require.NoError(t, goose.Up(sqlDB, dir))
	assertTableCount(len(expectedTables))
}
