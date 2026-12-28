// Command api is the entry point of the Go + Chi core API.
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/auth"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/dashboard"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/forecast"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/notes"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/config"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/mlclient"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/products"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/scheduler"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/stock"
	"github.com/go-chi/chi/v5"
	"github.com/go-chi/chi/v5/middleware"
	"github.com/go-chi/cors"
	"github.com/go-chi/httprate"
)

type routerDeps struct {
	cfg              config.Config
	logger           *slog.Logger
	authHandler      *auth.Handler
	productsHandler  *products.Handler
	stockHandler     *stock.Handler
	restockHandler   *restock.Handler
	notesHandler     *notes.Handler
	dashboardHandler *dashboard.Handler
	schedulerRunner  *scheduler.Runner
}

func newRouter(deps routerDeps) http.Handler {
	r := chi.NewRouter()
	r.Use(middleware.RequestID, middleware.Recoverer)

	allowedOrigins := deps.cfg.AllowedOrigins
	if len(allowedOrigins) == 0 {
		allowedOrigins = []string{"http://localhost:3000"}
	}
	r.Use(cors.Handler(cors.Options{
		AllowedOrigins:   allowedOrigins,
		AllowedMethods:   []string{"GET", "POST", "PATCH", "DELETE", "OPTIONS"},
		AllowedHeaders:   []string{"Accept", "Authorization", "Content-Type"},
		AllowCredentials: true,
		MaxAge:           300,
	}))

	r.Get("/healthz", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"status":"ok"}`))
	})

	if deps.authHandler != nil {
		r.Route("/api/v1", func(v1 chi.Router) {
			v1.Route("/auth", func(ar chi.Router) {
				// SECURITY.md S11: per-IP rate limiting on auth routes in addition to account lockout.
				ar.Use(httprate.LimitBy(30, time.Minute, func(r *http.Request) (string, error) {
					host, _, err := net.SplitHostPort(r.RemoteAddr)
					if err != nil {
						return r.RemoteAddr, nil
					}
					return host, nil
				}))
				ar.Post("/register", deps.authHandler.Register)
				ar.Post("/login", deps.authHandler.Login)
				ar.Post("/refresh", deps.authHandler.Refresh)
				ar.Post("/logout", deps.authHandler.Logout)
			})

			v1.Group(func(pr chi.Router) {
				pr.Use(httpx.RequireAuth(
					func(tok string, at time.Time) (int64, int64, error) {
						return auth.ParseAccessToken([]byte(deps.cfg.JWTSecret), tok, at)
					},
					time.Now,
					deps.logger,
				))
				pr.Get("/shop", deps.authHandler.GetShop)
				pr.Patch("/shop", deps.authHandler.UpdateShop)
				if deps.productsHandler != nil {
					pr.Get("/products", deps.productsHandler.List)
					pr.Post("/products", deps.productsHandler.Create)
					pr.Patch("/products/{id}", deps.productsHandler.Update)
				}
				if deps.stockHandler != nil {
					pr.Post("/stock-adjustments", deps.stockHandler.CreateAdjustment)
					pr.Get("/transactions", deps.stockHandler.ListTransactions)
				}
				if deps.restockHandler != nil {
					pr.Patch("/recommendations/{id}", deps.restockHandler.Update)
				}
				if deps.notesHandler != nil {
					pr.Get("/notes", deps.notesHandler.List)
					pr.Post("/notes", deps.notesHandler.Submit)
					pr.Delete("/notes/{id}", deps.notesHandler.Discard)
					pr.Post("/notes/{id}/confirm", deps.notesHandler.Confirm)
				}
				if deps.dashboardHandler != nil {
					pr.Get("/dashboard", deps.dashboardHandler.Get)
				}
			})
		})
	}

	if deps.schedulerRunner != nil {
		r.Post("/internal/jobs/nightly", deps.schedulerRunner.TriggerNightlyHandler)
	}

	return r
}

func runHealthcheck(ctx context.Context, client *http.Client, url string) error {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return err
	}
	resp, err := client.Do(req)
	if err != nil {
		return err
	}
	defer func() { _ = resp.Body.Close() }()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("healthcheck status %d", resp.StatusCode)
	}
	return nil
}

func main() {
	healthcheck := flag.Bool("healthcheck", false, "probe local /healthz and exit non-zero on failure")
	flag.Parse()

	port := envOr("API_PORT", "8080")
	if *healthcheck {
		ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		client := &http.Client{Timeout: 3 * time.Second}
		err := runHealthcheck(ctx, client, "http://127.0.0.1:"+port+"/healthz")
		cancel()
		if err != nil {
			os.Exit(1)
		}
		os.Exit(0)
	}

	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	cfg, err := config.Load()
	if err != nil {
		logger.Error("load config failed", "err", err)
		os.Exit(1)
	}

	var authHandler *auth.Handler
	var productsHandler *products.Handler
	var stockHandler *stock.Handler
	var restockHandler *restock.Handler
	var notesHandler *notes.Handler
	var dashboardHandler *dashboard.Handler
	var schedRunner *scheduler.Runner
	if cfg.DatabaseURL != "" {
		poolCtx, poolCancel := context.WithTimeout(context.Background(), 15*time.Second)
		pool, poolErr := db.NewPool(poolCtx, cfg.DatabaseURL)
		poolCancel()
		if poolErr != nil {
			logger.Error("connect database failed", "err", poolErr)
			os.Exit(1)
		}
		defer pool.Close()

		store := db.NewStore(pool)
		var mlClient mlclient.Client
		if cfg.MLMode == "mock" {
			mlClient = mlclient.NewMockClient()
		} else {
			mlClient = mlclient.NewHTTPClient(mlclient.Options{
				BaseURL:         cfg.MLBaseURL,
				InternalAPIKey:  cfg.InternalAPIKey,
				ExtractTimeout:  cfg.MLExtractTimeout,
				ForecastTimeout: cfg.MLForecastTimeout,
			})
		}

		authSvc := auth.NewService(store, cfg)
		authHandler = auth.NewHandler(authSvc, logger)
		productsSvc := products.NewService(products.NewRepository(store))
		productsHandler = products.NewHandler(productsSvc, logger)
		stockSvc := stock.NewService(stock.NewRepository(store))
		stockHandler = stock.NewHandler(stockSvc, logger)
		restockSvc := restock.NewService(restock.NewRepository(store))
		restockHandler = restock.NewHandler(restockSvc, logger)
		notesSvc := notes.NewService(notes.NewRepository(store), mlClient, restockSvc, cfg.FuzzyMatchThreshold, logger)
		notesHandler = notes.NewHandler(notesSvc, logger)
		forecastSvc := forecast.NewService(forecast.NewRepository(store), mlClient, restockSvc, logger)
		schedRunner = scheduler.NewRunner(store, forecastSvc, cfg.InternalAPIKey, cfg.NightlyCron, cfg.SchedulerEnabled, logger)
		if schedErr := schedRunner.Start(); schedErr != nil {
			logger.Error("start nightly scheduler failed", "err", schedErr)
			os.Exit(1)
		}
		defer schedRunner.Stop()
		dashSvc := dashboard.NewService(dashboard.NewRepository(store), productsSvc, stockSvc, restockSvc)
		dashboardHandler = dashboard.NewHandler(dashSvc, logger)
	}

	addr := ":" + cfg.APIPort
	srv := &http.Server{
		Addr:              addr,
		Handler:           newRouter(routerDeps{cfg: cfg, logger: logger, authHandler: authHandler, productsHandler: productsHandler, stockHandler: stockHandler, restockHandler: restockHandler, notesHandler: notesHandler, dashboardHandler: dashboardHandler, schedulerRunner: schedRunner}),
		ReadHeaderTimeout: 5 * time.Second,
	}

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGINT, syscall.SIGTERM)
	go func() {
		logger.Info("api listening", "addr", addr)
		if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			logger.Error("server failed", "err", err)
			os.Exit(1)
		}
	}()

	<-stop
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	_ = srv.Shutdown(ctx)
}

func envOr(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
