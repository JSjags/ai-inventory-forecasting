package db

import (
	"context"
	"errors"
	"fmt"
	"strconv"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

// ErrInvalidShopID is returned when WithTx is called without a positive tenant shopID.
var ErrInvalidShopID = errors.New("db: shopID must be positive")

// Store wraps a pgxpool.Pool and sqlc.Queries so every write path uses WithTx.
type Store struct {
	pool    *pgxpool.Pool
	queries *sqlc.Queries
}

// NewPool creates a pgxpool.Pool and verifies connectivity with one retry for Neon cold starts
// (docs/DEPLOYMENT.md section 2).
func NewPool(ctx context.Context, databaseURL string) (*pgxpool.Pool, error) {
	cfg, err := pgxpool.ParseConfig(databaseURL)
	if err != nil {
		return nil, fmt.Errorf("parse database url: %w", err)
	}
	cfg.MaxConns = 10
	cfg.MinConns = 1
	cfg.MaxConnIdleTime = 5 * time.Minute
	cfg.HealthCheckPeriod = 30 * time.Second

	pool, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		return nil, fmt.Errorf("create pgx pool: %w", err)
	}

	if err := pingWithRetry(ctx, pool); err != nil {
		pool.Close()
		return nil, fmt.Errorf("ping database: %w", err)
	}
	return pool, nil
}

func pingWithRetry(ctx context.Context, pool *pgxpool.Pool) error {
	var lastErr error
	for attempt := range 2 {
		pingCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
		lastErr = pool.Ping(pingCtx)
		cancel()
		if lastErr == nil {
			return nil
		}
		if attempt == 0 {
			select {
			case <-ctx.Done():
				return ctx.Err()
			case <-time.After(300 * time.Millisecond):
			}
		}
	}
	return lastErr
}

// NewStore wraps an existing pgxpool.Pool.
func NewStore(pool *pgxpool.Pool) *Store {
	return &Store{
		pool:    pool,
		queries: sqlc.New(pool),
	}
}

// Pool returns the underlying connection pool.
func (s *Store) Pool() *pgxpool.Pool {
	return s.pool
}

// Queries returns non-transactional sqlc queries backed by the pool.
func (s *Store) Queries() *sqlc.Queries {
	return s.queries
}

// WithTx runs fn inside a single PostgreSQL transaction scoped to shopID (ADR-011, SECURITY.md S5).
// It rejects non-positive shopIDs, sets transaction-local app.current_shop_id, rolls back on error
// or panic, and commits only when fn returns nil.
func (s *Store) WithTx(
	ctx context.Context,
	shopID int64,
	fn func(ctx context.Context, tx pgx.Tx, q *sqlc.Queries, shopID int64) error,
) (err error) {
	if shopID <= 0 {
		return ErrInvalidShopID
	}

	tx, err := s.pool.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.ReadCommitted})
	if err != nil {
		return fmt.Errorf("begin tx: %w", err)
	}

	defer func() {
		if r := recover(); r != nil {
			_ = tx.Rollback(ctx)
			panic(r)
		}
		if err != nil {
			_ = tx.Rollback(ctx)
		}
	}()

	if _, err = tx.Exec(ctx, `SELECT set_config('app.current_shop_id', $1, true)`, strconv.FormatInt(shopID, 10)); err != nil {
		return fmt.Errorf("set tenant shop context: %w", err)
	}

	q := sqlc.New(tx)
	if err = fn(ctx, tx, q, shopID); err != nil {
		return err
	}

	if err = tx.Commit(ctx); err != nil {
		return fmt.Errorf("commit tx: %w", err)
	}
	return nil
}
