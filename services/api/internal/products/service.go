package products

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgtype"
	"github.com/shopspring/decimal"
)

// ProductResponse matches components.schemas.Product in docs/api/openapi.api.yaml.
type ProductResponse struct {
	ProductID           int64              `json:"product_id"`
	Name                string             `json:"name"`
	Aliases             []string           `json:"aliases"`
	Unit                string             `json:"unit"`
	PurchaseUnit        *string            `json:"purchase_unit"`
	UnitConversions     map[string]float64 `json:"unit_conversions"`
	CostPrice           float64            `json:"cost_price"`
	SellingPrice        float64            `json:"selling_price"`
	StockOnHand         float64            `json:"stock_on_hand"`
	LeadTimeDays        int32              `json:"lead_time_days"`
	ExpectedWeeklySales *float64           `json:"expected_weekly_sales"`
}

// CreateInput matches components.schemas.ProductCreate in docs/api/openapi.api.yaml.
type CreateInput struct {
	Name                string                     `json:"name"`
	Aliases             []string                   `json:"aliases,omitempty"`
	Unit                string                     `json:"unit"`
	PurchaseUnit        *string                    `json:"purchase_unit,omitempty"`
	UnitConversions     map[string]decimal.Decimal `json:"unit_conversions,omitempty"`
	CostPrice           *decimal.Decimal           `json:"cost_price"`
	SellingPrice        *decimal.Decimal           `json:"selling_price"`
	OpeningStock        *decimal.Decimal           `json:"opening_stock,omitempty"`
	LeadTimeDays        *int32                     `json:"lead_time_days,omitempty"`
	ExpectedWeeklySales *decimal.Decimal           `json:"expected_weekly_sales,omitempty"`
}

// UpdateInput matches components.schemas.ProductUpdate in docs/api/openapi.api.yaml.
type UpdateInput struct {
	Name                   *string                    `json:"name,omitempty"`
	Aliases                []string                   `json:"aliases,omitempty"`
	Unit                   *string                    `json:"unit,omitempty"`
	PurchaseUnit           *string                    `json:"purchase_unit,omitempty"`
	HasPurchaseUnit        bool                       `json:"-"`
	UnitConversions        map[string]decimal.Decimal `json:"unit_conversions,omitempty"`
	CostPrice              *decimal.Decimal           `json:"cost_price,omitempty"`
	SellingPrice           *decimal.Decimal           `json:"selling_price,omitempty"`
	LeadTimeDays           *int32                     `json:"lead_time_days,omitempty"`
	ExpectedWeeklySales    *decimal.Decimal           `json:"expected_weekly_sales,omitempty"`
	HasExpectedWeeklySales bool                       `json:"-"`
}

// Service implements FR2 product catalogue validation and persistence.
type Service struct {
	repo *Repository
}

// NewService constructs a products Service.
func NewService(repo *Repository) *Service {
	return &Service{repo: repo}
}

// List returns all active products for shopID.
func (s *Service) List(ctx context.Context, shopID int64) ([]ProductResponse, error) {
	rows, err := s.repo.List(ctx, shopID)
	if err != nil {
		return nil, fmt.Errorf("list products: %w", err)
	}
	out := make([]ProductResponse, 0, len(rows))
	for _, row := range rows {
		resp, convErr := ToResponse(row)
		if convErr != nil {
			return nil, convErr
		}
		out = append(out, resp)
	}
	return out, nil
}

// Create validates and creates a product with opening stock (FR2, E03-S1).
func (s *Service) Create(ctx context.Context, shopID int64, in CreateInput) (ProductResponse, error) {
	name := strings.TrimSpace(in.Name)
	unit := strings.ToLower(strings.TrimSpace(in.Unit))
	if name == "" || unit == "" {
		return ProductResponse{}, httpx.Unprocessable("validation_error", "Product name and base unit are required.", nil)
	}
	if hasControlChars(name) || hasControlChars(unit) {
		return ProductResponse{}, httpx.Unprocessable("invalid_characters", "Name and unit must not contain control characters.", nil)
	}
	if in.CostPrice == nil || in.CostPrice.IsNegative() {
		return ProductResponse{}, httpx.Unprocessable("invalid_cost_price", "Cost price must be zero or greater.", map[string]any{"field": "cost_price"})
	}
	if in.SellingPrice == nil || in.SellingPrice.IsNegative() {
		return ProductResponse{}, httpx.Unprocessable("invalid_selling_price", "Selling price must be zero or greater.", map[string]any{"field": "selling_price"})
	}

	opening := decimal.Zero
	if in.OpeningStock != nil {
		if in.OpeningStock.IsNegative() {
			return ProductResponse{}, httpx.Unprocessable("invalid_opening_stock", "Opening stock cannot be negative.", map[string]any{"field": "opening_stock"})
		}
		opening = *in.OpeningStock
	}

	leadTime := int32(2)
	if in.LeadTimeDays != nil {
		if *in.LeadTimeDays < 1 || *in.LeadTimeDays > 60 {
			return ProductResponse{}, httpx.Unprocessable("invalid_lead_time", "Lead time must be between 1 and 60 days.", map[string]any{"field": "lead_time_days"})
		}
		leadTime = *in.LeadTimeDays
	}

	var expWeekly pgtype.Numeric
	if in.ExpectedWeeklySales != nil {
		if in.ExpectedWeeklySales.IsNegative() {
			return ProductResponse{}, httpx.Unprocessable("invalid_expected_weekly_sales", "Expected weekly sales cannot be negative.", map[string]any{"field": "expected_weekly_sales"})
		}
		var err error
		expWeekly, err = decimalToNumeric(*in.ExpectedWeeklySales, 3)
		if err != nil {
			return ProductResponse{}, err
		}
	}

	normConv, convJSON, err := validateUnitConversions(in.UnitConversions)
	if err != nil {
		return ProductResponse{}, err
	}

	var purchaseUnit pgtype.Text
	if in.PurchaseUnit != nil {
		pu := strings.ToLower(strings.TrimSpace(*in.PurchaseUnit))
		if pu != "" {
			if pu != unit {
				if _, ok := normConv[pu]; !ok {
					return ProductResponse{}, httpx.Unprocessable(
						"missing_purchase_unit_conversion",
						"Purchase unit must appear in unit_conversions when different from the base unit.",
						map[string]any{"purchase_unit": pu},
					)
				}
			}
			purchaseUnit = pgtype.Text{String: pu, Valid: true}
		}
	}

	aliases := cleanAliases(in.Aliases)
	costNum, err := decimalToNumeric(*in.CostPrice, 2)
	if err != nil {
		return ProductResponse{}, err
	}
	sellNum, err := decimalToNumeric(*in.SellingPrice, 2)
	if err != nil {
		return ProductResponse{}, err
	}
	openNum, err := decimalToNumeric(opening, 3)
	if err != nil {
		return ProductResponse{}, err
	}

	created, err := s.repo.Create(ctx, shopID, sqlc.CreateProductParams{
		Name:                name,
		Aliases:             aliases,
		Unit:                unit,
		PurchaseUnit:        purchaseUnit,
		UnitConversions:     convJSON,
		CostPrice:           costNum,
		SellingPrice:        sellNum,
		OpeningStock:        openNum,
		LeadTimeDays:        leadTime,
		ExpectedWeeklySales: expWeekly,
	})
	if err != nil {
		if isUniqueViolation(err) {
			return ProductResponse{}, httpx.Conflict("duplicate_product", "A product with that name already exists in your shop.")
		}
		return ProductResponse{}, fmt.Errorf("create product: %w", err)
	}
	return ToResponse(created)
}

// Update validates and applies a partial update to an existing product owned by shopID (FR2, E03-S1).
func (s *Service) Update(ctx context.Context, shopID, productID int64, in UpdateInput) (ProductResponse, error) {
	existing, err := s.repo.Get(ctx, shopID, productID)
	if err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return ProductResponse{}, httpx.NotFound("product_not_found", "Product not found.")
		}
		return ProductResponse{}, fmt.Errorf("get product for update: %w", err)
	}

	params := sqlc.UpdateProductForShopParams{
		ShopID:                 shopID,
		ProductID:              productID,
		SetPurchaseUnit:        in.HasPurchaseUnit,
		SetExpectedWeeklySales: in.HasExpectedWeeklySales,
	}

	effectiveUnit := existing.Unit
	if in.Name != nil {
		name := strings.TrimSpace(*in.Name)
		if name == "" || hasControlChars(name) {
			return ProductResponse{}, httpx.Unprocessable("invalid_name", "Product name must be non-empty and valid.", map[string]any{"field": "name"})
		}
		params.Name = pgtype.Text{String: name, Valid: true}
	}
	if in.Aliases != nil {
		params.Aliases = cleanAliases(in.Aliases)
	}
	if in.Unit != nil {
		u := strings.ToLower(strings.TrimSpace(*in.Unit))
		if u == "" || hasControlChars(u) {
			return ProductResponse{}, httpx.Unprocessable("invalid_unit", "Base unit must be non-empty.", map[string]any{"field": "unit"})
		}
		effectiveUnit = u
		params.Unit = pgtype.Text{String: u, Valid: true}
	}

	// Effective unit_conversions after patch.
	effectiveConv := make(map[string]decimal.Decimal)
	if len(existing.UnitConversions) > 0 {
		_ = json.Unmarshal(existing.UnitConversions, &effectiveConv)
	}
	if in.UnitConversions != nil {
		normConv, convJSON, valErr := validateUnitConversions(in.UnitConversions)
		if valErr != nil {
			return ProductResponse{}, valErr
		}
		effectiveConv = normConv
		params.UnitConversions = convJSON
	}

	effectivePurchaseUnit := ""
	if existing.PurchaseUnit.Valid {
		effectivePurchaseUnit = existing.PurchaseUnit.String
	}
	if in.HasPurchaseUnit {
		if in.PurchaseUnit == nil || strings.TrimSpace(*in.PurchaseUnit) == "" {
			effectivePurchaseUnit = ""
			params.PurchaseUnit = pgtype.Text{Valid: false}
		} else {
			pu := strings.ToLower(strings.TrimSpace(*in.PurchaseUnit))
			effectivePurchaseUnit = pu
			params.PurchaseUnit = pgtype.Text{String: pu, Valid: true}
		}
	}
	if effectivePurchaseUnit != "" && effectivePurchaseUnit != effectiveUnit {
		if _, ok := effectiveConv[effectivePurchaseUnit]; !ok {
			return ProductResponse{}, httpx.Unprocessable(
				"missing_purchase_unit_conversion",
				"Purchase unit must appear in unit_conversions when different from the base unit.",
				map[string]any{"purchase_unit": effectivePurchaseUnit},
			)
		}
	}

	if in.CostPrice != nil {
		if in.CostPrice.IsNegative() {
			return ProductResponse{}, httpx.Unprocessable("invalid_cost_price", "Cost price must be zero or greater.", map[string]any{"field": "cost_price"})
		}
		n, nErr := decimalToNumeric(*in.CostPrice, 2)
		if nErr != nil {
			return ProductResponse{}, nErr
		}
		params.CostPrice = n
	}
	if in.SellingPrice != nil {
		if in.SellingPrice.IsNegative() {
			return ProductResponse{}, httpx.Unprocessable("invalid_selling_price", "Selling price must be zero or greater.", map[string]any{"field": "selling_price"})
		}
		n, nErr := decimalToNumeric(*in.SellingPrice, 2)
		if nErr != nil {
			return ProductResponse{}, nErr
		}
		params.SellingPrice = n
	}
	if in.LeadTimeDays != nil {
		if *in.LeadTimeDays < 1 || *in.LeadTimeDays > 60 {
			return ProductResponse{}, httpx.Unprocessable("invalid_lead_time", "Lead time must be between 1 and 60 days.", map[string]any{"field": "lead_time_days"})
		}
		params.LeadTimeDays = pgtype.Int4{Int32: *in.LeadTimeDays, Valid: true}
	}
	if in.HasExpectedWeeklySales && in.ExpectedWeeklySales != nil {
		if in.ExpectedWeeklySales.IsNegative() {
			return ProductResponse{}, httpx.Unprocessable("invalid_expected_weekly_sales", "Expected weekly sales cannot be negative.", map[string]any{"field": "expected_weekly_sales"})
		}
		n, nErr := decimalToNumeric(*in.ExpectedWeeklySales, 3)
		if nErr != nil {
			return ProductResponse{}, nErr
		}
		params.ExpectedWeeklySales = n
	}

	updated, err := s.repo.Update(ctx, shopID, params)
	if err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return ProductResponse{}, httpx.NotFound("product_not_found", "Product not found.")
		}
		if isUniqueViolation(err) {
			return ProductResponse{}, httpx.Conflict("duplicate_product", "A product with that name already exists in your shop.")
		}
		return ProductResponse{}, fmt.Errorf("update product: %w", err)
	}
	return ToResponse(updated)
}

// ToResponse converts a sqlc.Product row into the OpenAPI Product DTO.
func ToResponse(p sqlc.Product) (ProductResponse, error) {
	costF, err := numericToFloat(p.CostPrice)
	if err != nil {
		return ProductResponse{}, err
	}
	sellF, err := numericToFloat(p.SellingPrice)
	if err != nil {
		return ProductResponse{}, err
	}
	stockF, err := numericToFloat(p.StockOnHand)
	if err != nil {
		return ProductResponse{}, err
	}
	var expWeekly *float64
	if p.ExpectedWeeklySales.Valid {
		v, nErr := numericToFloat(p.ExpectedWeeklySales)
		if nErr != nil {
			return ProductResponse{}, nErr
		}
		expWeekly = &v
	}
	var pu *string
	if p.PurchaseUnit.Valid {
		v := p.PurchaseUnit.String
		pu = &v
	}
	conv := map[string]float64{}
	if len(p.UnitConversions) > 0 {
		rawConv := map[string]decimal.Decimal{}
		if err := json.Unmarshal(p.UnitConversions, &rawConv); err != nil {
			return ProductResponse{}, fmt.Errorf("decode unit_conversions: %w", err)
		}
		for k, v := range rawConv {
			conv[k] = v.InexactFloat64()
		}
	}
	aliases := p.Aliases
	if aliases == nil {
		aliases = []string{}
	}
	return ProductResponse{
		ProductID:           p.ProductID,
		Name:                p.Name,
		Aliases:             aliases,
		Unit:                p.Unit,
		PurchaseUnit:        pu,
		UnitConversions:     conv,
		CostPrice:           costF,
		SellingPrice:        sellF,
		StockOnHand:         stockF,
		LeadTimeDays:        p.LeadTimeDays,
		ExpectedWeeklySales: expWeekly,
	}, nil
}

func validateUnitConversions(raw map[string]decimal.Decimal) (map[string]decimal.Decimal, []byte, error) {
	norm := make(map[string]decimal.Decimal, len(raw))
	jsonNums := make(map[string]json.Number, len(raw))
	for k, v := range raw {
		unitKey := strings.ToLower(strings.TrimSpace(k))
		if unitKey == "" || hasControlChars(unitKey) {
			return nil, nil, httpx.Unprocessable("invalid_unit_conversion", "Unit conversion names must be non-empty.", nil)
		}
		if !v.IsPositive() {
			return nil, nil, httpx.Unprocessable(
				"invalid_unit_conversion",
				"Unit conversion factors must be greater than zero.",
				map[string]any{"unit": unitKey},
			)
		}
		norm[unitKey] = v
		jsonNums[unitKey] = json.Number(v.String())
	}
	b, err := json.Marshal(jsonNums)
	if err != nil {
		return nil, nil, fmt.Errorf("encode unit_conversions: %w", err)
	}
	return norm, b, nil
}

func cleanAliases(raw []string) []string {
	out := make([]string, 0, len(raw))
	seen := make(map[string]struct{}, len(raw))
	for _, a := range raw {
		t := strings.TrimSpace(a)
		if t == "" {
			continue
		}
		key := strings.ToLower(t)
		if _, dup := seen[key]; dup {
			continue
		}
		seen[key] = struct{}{}
		out = append(out, t)
	}
	return out
}

func hasControlChars(s string) bool {
	for _, r := range s {
		if r < 0x20 || r == 0x7f {
			return true
		}
	}
	return false
}

func decimalToNumeric(d decimal.Decimal, places int32) (pgtype.Numeric, error) {
	var n pgtype.Numeric
	if err := n.Scan(d.StringFixed(places)); err != nil {
		return pgtype.Numeric{}, fmt.Errorf("encode numeric: %w", err)
	}
	return n, nil
}

func numericToFloat(n pgtype.Numeric) (float64, error) {
	f, err := n.Float64Value()
	if err != nil || !f.Valid {
		return 0, fmt.Errorf("decode numeric: %w", err)
	}
	return f.Float64, nil
}

func isUniqueViolation(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "23505"
}
