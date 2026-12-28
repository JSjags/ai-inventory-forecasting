package stock

import (
	"context"
	"fmt"
	"strings"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/products"
	"github.com/jackc/pgx/v5/pgtype"
	"github.com/shopspring/decimal"
)

// AdjustmentInput matches components.schemas.StockAdjustmentCreate in docs/api/openapi.api.yaml.
type AdjustmentInput struct {
	ProductID       int64            `json:"product_id"`
	CountedQuantity *decimal.Decimal `json:"counted_quantity"`
	Reason          *string          `json:"reason,omitempty"`
}

// TransactionResponse matches components.schemas.Transaction in docs/api/openapi.api.yaml.
type TransactionResponse struct {
	TransactionID   int64    `json:"transaction_id"`
	ProductID       *int64   `json:"product_id"`
	Type            string   `json:"type"`
	Quantity        *float64 `json:"quantity"`
	Unit            *string  `json:"unit"`
	UnitPrice       *float64 `json:"unit_price"`
	Amount          float64  `json:"amount"`
	TransactionDate string   `json:"transaction_date"`
}

// Service handles stock adjustment validation and transaction listing (FR6, E03-S3).
type Service struct {
	repo *Repository
}

// NewService constructs a stock Service.
func NewService(repo *Repository) *Service {
	return &Service{repo: repo}
}

// CreateAdjustment records a physical stock count correction and returns the updated Product.
func (s *Service) CreateAdjustment(ctx context.Context, shopID int64, in AdjustmentInput) (products.ProductResponse, error) {
	if in.ProductID <= 0 {
		return products.ProductResponse{}, httpx.Unprocessable(
			"invalid_product_id",
			"A valid product_id is required.",
			map[string]any{"field": "product_id"},
		)
	}
	if in.CountedQuantity == nil || in.CountedQuantity.IsNegative() {
		return products.ProductResponse{}, httpx.Unprocessable(
			"invalid_counted_quantity",
			"Counted quantity must be zero or greater.",
			map[string]any{"field": "counted_quantity"},
		)
	}

	countedPG, err := decimalToNumeric(*in.CountedQuantity, 3)
	if err != nil {
		return products.ProductResponse{}, err
	}

	var reasonPG pgtype.Text
	if in.Reason != nil {
		trimmed := strings.TrimSpace(*in.Reason)
		if trimmed != "" {
			reasonPG = pgtype.Text{String: trimmed, Valid: true}
		}
	}

	updated, err := s.repo.RecordAdjustment(ctx, shopID, in.ProductID, countedPG, reasonPG)
	if err != nil {
		return products.ProductResponse{}, err
	}
	return products.ToResponse(updated)
}

// ListTransactions returns recent transactions for shopID.
func (s *Service) ListTransactions(ctx context.Context, shopID int64, limit int32, before *time.Time) ([]TransactionResponse, error) {
	if limit < 1 || limit > 200 {
		return nil, httpx.BadRequest("invalid_limit", "limit must be between 1 and 200.", map[string]any{"field": "limit"})
	}
	var beforePG pgtype.Date
	if before != nil {
		beforePG = pgtype.Date{Time: *before, Valid: true}
	}

	rows, err := s.repo.ListTransactions(ctx, shopID, limit, beforePG)
	if err != nil {
		return nil, fmt.Errorf("list transactions: %w", err)
	}

	out := make([]TransactionResponse, 0, len(rows))
	for _, row := range rows {
		dto, convErr := toTransactionResponse(row)
		if convErr != nil {
			return nil, convErr
		}
		out = append(out, dto)
	}
	return out, nil
}

func toTransactionResponse(row sqlc.Transaction) (TransactionResponse, error) {
	amtF, err := numericToFloat(row.Amount)
	if err != nil {
		return TransactionResponse{}, fmt.Errorf("decode amount: %w", err)
	}

	var pid *int64
	if row.ProductID.Valid {
		v := row.ProductID.Int64
		pid = &v
	}
	var qty *float64
	if row.Quantity.Valid {
		v, nErr := numericToFloat(row.Quantity)
		if nErr != nil {
			return TransactionResponse{}, fmt.Errorf("decode quantity: %w", nErr)
		}
		qty = &v
	}
	var unit *string
	if row.Unit.Valid {
		v := row.Unit.String
		unit = &v
	}
	var unitPrice *float64
	if row.UnitPrice.Valid {
		v, nErr := numericToFloat(row.UnitPrice)
		if nErr != nil {
			return TransactionResponse{}, fmt.Errorf("decode unit_price: %w", nErr)
		}
		unitPrice = &v
	}

	dateStr := ""
	if row.TransactionDate.Valid {
		dateStr = row.TransactionDate.Time.Format("2006-01-02")
	}

	return TransactionResponse{
		TransactionID:   row.TransactionID,
		ProductID:       pid,
		Type:            row.Type,
		Quantity:        qty,
		Unit:            unit,
		UnitPrice:       unitPrice,
		Amount:          amtF,
		TransactionDate: dateStr,
	}, nil
}

func numericToFloat(n pgtype.Numeric) (float64, error) {
	f, err := n.Float64Value()
	if err != nil || !f.Valid {
		return 0, fmt.Errorf("invalid numeric: %w", err)
	}
	return f.Float64, nil
}
