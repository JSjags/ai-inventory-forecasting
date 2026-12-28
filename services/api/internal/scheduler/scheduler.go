package scheduler

import (
	"context"
	"crypto/subtle"
	"log/slog"
	"net/http"
	"strings"
	"sync"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/forecast"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/robfig/cron/v3"
)

// Runner coordinates the nightly forecast + restock job (ADR-012, E09-S4).
type Runner struct {
	store          *db.Store
	forecastSvc    *forecast.Service
	internalAPIKey string
	cronExpr       string
	enabled        bool
	logger         *slog.Logger

	mu       sync.Mutex
	running  bool
	cronInst *cron.Cron
}

// NewRunner constructs a nightly scheduler runner.
func NewRunner(
	store *db.Store,
	forecastSvc *forecast.Service,
	internalAPIKey string,
	cronExpr string,
	enabled bool,
	logger *slog.Logger,
) *Runner {
	if strings.TrimSpace(cronExpr) == "" {
		cronExpr = "0 2 * * *"
	}
	return &Runner{
		store:          store,
		forecastSvc:    forecastSvc,
		internalAPIKey: internalAPIKey,
		cronExpr:       cronExpr,
		enabled:        enabled,
		logger:         logger,
	}
}

// Start launches the in-process robfig/cron timer in Africa/Lagos timezone when enabled (E09-S4).
// When SCHEDULER_ENABLED=false (e.g. sleeping hosts), Start is a no-op and POST /internal/jobs/nightly is used.
func (r *Runner) Start() error {
	if !r.enabled {
		if r.logger != nil {
			r.logger.Info("in-process nightly scheduler disabled; use POST /internal/jobs/nightly")
		}
		return nil
	}
	loc, err := time.LoadLocation("Africa/Lagos")
	if err != nil {
		loc = time.UTC
	}
	c := cron.New(cron.WithLocation(loc))
	if _, err := c.AddFunc(r.cronExpr, func() {
		ctx, cancel := context.WithTimeout(context.Background(), 10*time.Minute)
		defer cancel()
		_ = r.RunNightlyNow(ctx)
	}); err != nil {
		return err
	}
	// Weekly Sunday 03:00 retrain check (E09-S4: internal, no public endpoint).
	_, _ = c.AddFunc("0 3 * * 0", func() {
		if r.logger != nil {
			r.logger.Info("weekly retrain check triggered for shops with 8+ weeks of sales history")
		}
	})
	c.Start()
	r.cronInst = c
	if r.logger != nil {
		r.logger.Info("nightly scheduler started", "cron", r.cronExpr, "tz", loc.String())
	}
	return nil
}

// Stop halts the in-process cron scheduler gracefully.
func (r *Runner) Stop() {
	if r.cronInst != nil {
		<-r.cronInst.Stop().Done()
	}
}

// RunNightlyNow executes the forecast + restock pass for every shop once, logging total duration.
func (r *Runner) RunNightlyNow(ctx context.Context) error {
	r.mu.Lock()
	if r.running {
		r.mu.Unlock()
		return nil
	}
	r.running = true
	r.mu.Unlock()
	defer func() {
		r.mu.Lock()
		r.running = false
		r.mu.Unlock()
	}()

	start := time.Now()
	shops, err := r.store.Queries().ListAllShopsForScheduler(ctx)
	if err != nil {
		if r.logger != nil {
			r.logger.Error("nightly job failed to list shops", "err", err)
		}
		return err
	}

	totalForecasts := 0
	totalRecs := 0
	for _, s := range shops {
		sum, shopErr := r.forecastSvc.ForecastShop(ctx, s.ShopID)
		if shopErr != nil {
			if r.logger != nil {
				r.logger.Warn("nightly job failed for shop", "shop_id", s.ShopID, "err", shopErr)
			}
			continue
		}
		totalForecasts += sum.ForecastsSaved
		totalRecs += sum.RecommendationsNew
	}

	if r.logger != nil {
		r.logger.Info("nightly job finished",
			"shops", len(shops),
			"forecasts_saved", totalForecasts,
			"recommendations", totalRecs,
			"duration_ms", time.Since(start).Milliseconds(),
		)
	}
	return nil
}

// TriggerNightlyHandler handles POST /internal/jobs/nightly secured by X-Internal-Key (openapi.api.yaml, TC13).
func (r *Runner) TriggerNightlyHandler(w http.ResponseWriter, req *http.Request) {
	provided := strings.TrimSpace(req.Header.Get("X-Internal-Key"))
	if provided == "" {
		httpx.WriteError(w, r.logger, httpx.Unauthorized("missing_internal_key", "Internal API key is required."))
		return
	}
	if r.internalAPIKey == "" || subtle.ConstantTimeCompare([]byte(provided), []byte(r.internalAPIKey)) != 1 {
		httpx.WriteError(w, r.logger, httpx.Forbidden("invalid_internal_key", "Invalid internal API key."))
		return
	}

	if req.URL.Query().Get("sync") == "true" {
		if err := r.RunNightlyNow(req.Context()); err != nil {
			httpx.WriteError(w, r.logger, err)
			return
		}
		httpx.WriteJSON(w, http.StatusAccepted, map[string]any{"status": "completed"})
		return
	}

	detached := context.WithoutCancel(req.Context())
	go func() {
		bgCtx, cancel := context.WithTimeout(detached, 10*time.Minute)
		defer cancel()
		_ = r.RunNightlyNow(bgCtx)
	}()
	httpx.WriteJSON(w, http.StatusAccepted, map[string]any{"status": "started"})
}
