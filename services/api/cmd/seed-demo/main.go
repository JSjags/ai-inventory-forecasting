// Command seed-demo populates a reproducible demo Nigerian retail shop for usability sessions
// and smoke tests (E12-S2, OPEN_QUESTIONS B6/B12). All stock movements go through stock.Apply so
// db/checks/stock_consistency.sql always returns zero rows.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"math/rand/v2"
	"os"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/auth"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/forecast"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/config"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/mlclient"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/products"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/restock"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/stock"
	"github.com/jackc/pgx/v5"
	"github.com/shopspring/decimal"
)

const (
	demoEmail    = "demo@mamangozi.test"
	demoPhone    = "+2348090001122"
	demoPassword = "DemoPassword123!"
	demoShopName = "Mama Ngozi Provisions"
)

type demoProductSpec struct {
	name            string
	aliases         []string
	unit            string
	purchaseUnit    string
	convFactor      int64
	costPrice       int64
	sellingPrice    int64
	leadTimeDays    int32
	avgDailySales   float64
	targetEndStock  int64
	mode            string // "active", "slow_moving", "needs_more_sales"
	expectedWeekly  *int64
}

func main() {
	logger := slog.New(slog.NewTextHandler(os.Stdout, nil))
	cfg, err := config.Load()
	if err != nil {
		logger.Error("load config failed", "err", err)
		os.Exit(1)
	}
	if cfg.DatabaseURL == "" {
		logger.Error("DATABASE_URL is required (load .env or set DATABASE_URL)")
		os.Exit(1)
	}

	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()

	pool, err := db.NewPool(ctx, cfg.DatabaseURL)
	if err != nil {
		logger.Error("connect database failed", "err", err)
		os.Exit(1)
	}
	defer pool.Close()

	store := db.NewStore(pool)

	// 1. Create or reuse demo trader & shop idempotently.
	shopID, alreadySeeded, err := ensureDemoAccount(ctx, store, cfg)
	if err != nil {
		logger.Error("ensure demo account failed", "err", err)
		os.Exit(1)
	}
	if alreadySeeded {
		logger.Info("demo shop already seeded; skipping duplicate data", "email", demoEmail, "shop_id", shopID)
		return
	}

	// 2. Seed 10 realistic Lagos provision-store products with sensible margins and unit conversions.
	specs := []demoProductSpec{
		{name: "Peak milk", aliases: []string{"peak", "peak tin"}, unit: "pack", purchaseUnit: "carton", convFactor: 12, costPrice: 2500, sellingPrice: 3000, leadTimeDays: 2, avgDailySales: 5.0, targetEndStock: 10, mode: "active"},
		{name: "Indomie Chicken", aliases: []string{"indomie", "noodles"}, unit: "pack", purchaseUnit: "carton", convFactor: 40, costPrice: 300, sellingPrice: 400, leadTimeDays: 2, avgDailySales: 14.0, targetEndStock: 25, mode: "active"},
		{name: "Golden Penny Semovita 1kg", aliases: []string{"semo", "semovita"}, unit: "pack", purchaseUnit: "bag", convFactor: 10, costPrice: 1450, sellingPrice: 1700, leadTimeDays: 3, avgDailySales: 3.0, targetEndStock: 28, mode: "active"},
		{name: "Power Oil 750ml", aliases: []string{"power oil", "groundnut oil"}, unit: "bottle", purchaseUnit: "carton", convFactor: 12, costPrice: 2100, sellingPrice: 2500, leadTimeDays: 2, avgDailySales: 4.0, targetEndStock: 7, mode: "active"},
		{name: "Milo Refill 400g", aliases: []string{"milo", "tea"}, unit: "pack", purchaseUnit: "carton", convFactor: 12, costPrice: 3200, sellingPrice: 3800, leadTimeDays: 2, avgDailySales: 2.5, targetEndStock: 24, mode: "active"},
		{name: "Dangote Sugar 500g", aliases: []string{"sugar", "dangote"}, unit: "pack", purchaseUnit: "carton", convFactor: 20, costPrice: 850, sellingPrice: 1050, leadTimeDays: 2, avgDailySales: 6.0, targetEndStock: 50, mode: "active"},
		{name: "Malta Guinness", aliases: []string{"malta", "malt"}, unit: "bottle", purchaseUnit: "crate", convFactor: 24, costPrice: 450, sellingPrice: 600, leadTimeDays: 1, avgDailySales: 9.0, targetEndStock: 12, mode: "active"},
		{name: "Gala Sausage Roll", aliases: []string{"gala"}, unit: "piece", purchaseUnit: "box", convFactor: 12, costPrice: 200, sellingPrice: 300, leadTimeDays: 1, avgDailySales: 8.0, targetEndStock: 36, mode: "active"},
		{name: "Tiger Battery Pack", aliases: []string{"battery", "tiger"}, unit: "pack", purchaseUnit: "box", convFactor: 12, costPrice: 600, sellingPrice: 900, leadTimeDays: 4, avgDailySales: 1.0, targetEndStock: 8, mode: "slow_moving"},
		{name: "Bama Mayonnaise 387g", aliases: []string{"bama", "mayo"}, unit: "jar", purchaseUnit: "carton", convFactor: 12, costPrice: 2800, sellingPrice: 3400, leadTimeDays: 3, avgDailySales: 0, targetEndStock: 12, mode: "needs_more_sales"},
	}

	prodSvc := products.NewService(products.NewRepository(store))
	// Deterministic RNG with global seed 42 (contracts/assumptions.yaml A9).
	rng := rand.New(rand.NewPCG(42, 2026)) // #nosec G404 -- deterministic demo seed per A9
	today := time.Now().UTC()
	today = time.Date(today.Year(), today.Month(), today.Day(), 0, 0, 0, 0, time.UTC)

	const historyDays = 60
	totalTx := 0

	for _, sp := range specs {
		pu := sp.purchaseUnit
		cost := decimal.NewFromInt(sp.costPrice)
		sell := decimal.NewFromInt(sp.sellingPrice)
		lt := sp.leadTimeDays

		var salesByDay []int64
		totalSold := int64(0)
		switch sp.mode {
		case "active":
			salesByDay = make([]int64, historyDays)
			for d := range historyDays {
				// Mild weekly cycle (busier Fri/Sat) around avgDailySales.
				dayDate := today.AddDate(0, 0, -(historyDays - 1 - d))
				mult := 1.0
				if dayDate.Weekday() == time.Friday || dayDate.Weekday() == time.Saturday {
					mult = 1.25
				} else if dayDate.Weekday() == time.Sunday {
					mult = 0.7
				}
				jitter := 0.8 + rng.Float64()*0.4
				qty := max(int64(sp.avgDailySales*mult*jitter+0.5), 0)
				salesByDay[d] = qty
				totalSold += qty
			}
		case "slow_moving":
			salesByDay = make([]int64, historyDays)
			// Only sold 35+ days ago -> triggers slow_moving_product_ids (>= 28 days).
			salesByDay[5] = 2
			salesByDay[15] = 1
			totalSold = 3
		case "needs_more_sales":
			salesByDay = nil
		}

		// Compute opening stock + periodic carton purchases so stock never drops below zero and
		// ends near targetEndStock.
		opening := decimal.NewFromInt(sp.targetEndStock + sp.convFactor)
		if sp.mode == "needs_more_sales" {
			opening = decimal.NewFromInt(sp.targetEndStock)
		}

		var expPtr *decimal.Decimal
		if sp.expectedWeekly != nil {
			v := decimal.NewFromInt(*sp.expectedWeekly)
			expPtr = &v
		}

		created, createErr := prodSvc.Create(ctx, shopID, products.CreateInput{
			Name:                sp.name,
			Aliases:             sp.aliases,
			Unit:                sp.unit,
			PurchaseUnit:        &pu,
			UnitConversions:     map[string]decimal.Decimal{sp.purchaseUnit: decimal.NewFromInt(sp.convFactor)},
			CostPrice:           &cost,
			SellingPrice:        &sell,
			OpeningStock:        &opening,
			LeadTimeDays:        &lt,
			ExpectedWeeklySales: expPtr,
		})
		if createErr != nil {
			logger.Error("create demo product failed", "product", sp.name, "err", createErr)
			os.Exit(1)
		}

		if len(salesByDay) == 0 {
			continue
		}

		// Build ledger entries ensuring stock is replenished via purchases whenever needed,
		// landing cleanly at targetEndStock on the final day.
		pid := created.ProductID
		entries := make([]stock.Entry, 0, historyDays+10)
		runningStock := opening.IntPart()

		// Pre-plan purchases so end stock = targetEndStock:
		// totalPurchasesBase = targetEndStock + totalSold - opening.
		neededBase := sp.targetEndStock + totalSold - runningStock
		if neededBase < 0 {
			neededBase = 0
		}
		totalCartonsToBuy := (neededBase + sp.convFactor - 1) / sp.convFactor
		// If rounding cartons adds extra units, absorb them on the last sale or adjust opening?
		// Better: start by buying cartons on day 0 and mid-period whenever stock would dip below sale.
		cartonsRemaining := totalCartonsToBuy

		for d, saleQty := range salesByDay {
			dayDate := today.AddDate(0, 0, -(historyDays - 1 - d))
			for runningStock < saleQty && cartonsRemaining > 0 {
				buyCartons := min(cartonsRemaining, int64(3))
				cartonPrice := cost.Mul(decimal.NewFromInt(sp.convFactor))
				entries = append(entries, stock.Entry{
					ProductID:       &pid,
					Type:            stock.TypePurchase,
					Quantity:        decimal.NewFromInt(buyCartons),
					Unit:            sp.purchaseUnit,
					UnitPrice:       &cartonPrice,
					Amount:          cartonPrice.Mul(decimal.NewFromInt(buyCartons)),
					TransactionDate: dayDate,
				})
				runningStock += buyCartons * sp.convFactor
				cartonsRemaining -= buyCartons
			}
			if saleQty > 0 && runningStock >= saleQty {
				entries = append(entries, stock.Entry{
					ProductID:       &pid,
					Type:            stock.TypeSale,
					Quantity:        decimal.NewFromInt(saleQty),
					Unit:            sp.unit,
					UnitPrice:       &sell,
					Amount:          sell.Mul(decimal.NewFromInt(saleQty)),
					TransactionDate: dayDate,
				})
				runningStock -= saleQty
			}
		}

		if len(entries) > 0 {
			if txErr := store.WithTx(ctx, shopID, func(txCtx context.Context, tx pgx.Tx, _ *sqlc.Queries, sid int64) error {
				_, aErr := stock.Apply(txCtx, tx, sid, entries)
				return aErr
			}); txErr != nil {
				logger.Error("seed ledger entries failed", "product", sp.name, "err", txErr)
				os.Exit(1)
			}
			totalTx += len(entries)
		}

		// Record a physical adjustment if rounding cartons left stock slightly above targetEndStock.
		if sp.mode == "active" && runningStock != sp.targetEndStock {
			stockSvc := stock.NewService(stock.NewRepository(store))
			counted := decimal.NewFromInt(sp.targetEndStock)
			reason := "Initial demo stock count alignment"
			if _, adjErr := stockSvc.CreateAdjustment(ctx, shopID, stock.AdjustmentInput{
				ProductID:       pid,
				CountedQuantity: &counted,
				Reason:          &reason,
			}); adjErr != nil {
				logger.Error("align demo stock failed", "product", sp.name, "err", adjErr)
				os.Exit(1)
			}
		}
	}

	// 3. Run forecast + restock pass so the dashboard and restock list are immediately populated.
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
	restockSvc := restock.NewService(restock.NewRepository(store))
	fcSvc := forecast.NewService(forecast.NewRepository(store), mlClient, restockSvc, logger)
	summary, err := fcSvc.ForecastShop(ctx, shopID)
	if err != nil {
		logger.Error("demo forecast pass failed", "err", err)
		os.Exit(1)
	}

	out, _ := json.MarshalIndent(map[string]any{
		"shop_id":           shopID,
		"shop_name":         demoShopName,
		"demo_email":        demoEmail,
		"demo_phone":        demoPhone,
		"demo_password":     demoPassword,
		"products_seeded":   len(specs),
		"transactions":      totalTx,
		"forecasts_saved":   summary.ForecastsSaved,
		"recommendations":   summary.RecommendationsNew,
		"used_go_fallback":  summary.UsedFallback,
	}, "", "  ")
	fmt.Println(string(out))
}

func ensureDemoAccount(ctx context.Context, store *db.Store, cfg config.Config) (shopID int64, alreadySeeded bool, err error) {
	existing, lookupErr := store.Queries().FindUserAndShopByIdentifier(ctx, demoEmail)
	if lookupErr == nil {
		prods, pErr := store.Queries().ListProductsByShop(ctx, existing.ShopID)
		if pErr != nil {
			return 0, false, pErr
		}
		return existing.ShopID, len(prods) > 0, nil
	}
	if !errors.Is(lookupErr, pgx.ErrNoRows) {
		return 0, false, lookupErr
	}

	authSvc := auth.NewService(store, cfg)
	email := demoEmail
	phone := demoPhone
	if _, regErr := authSvc.Register(ctx, auth.RegisterInput{
		Name:              "Mama Ngozi",
		Email:             &email,
		Phone:             &phone,
		Password:          demoPassword,
		ShopName:          demoShopName,
		PreferredLanguage: "pcm",
	}); regErr != nil {
		return 0, false, regErr
	}

	row, err := store.Queries().FindUserAndShopByIdentifier(ctx, demoEmail)
	if err != nil {
		return 0, false, err
	}
	return row.ShopID, false, nil
}
