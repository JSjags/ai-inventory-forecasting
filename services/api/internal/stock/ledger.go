package stock

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"slices"
	"strings"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/notes/parse"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgtype"
	"github.com/shopspring/decimal"
)

const (
	TypeSale     = "sale"
	TypePurchase = "purchase"
	TypeExpense  = "expense"
)

// ErrInsufficientStock is returned when a sale exceeds available stock_on_hand (TR1, TC7).
// Its Unwrap method exposes an *httpx.APIError so httpx.WriteError renders HTTP 422 with
// structured details listing product_id, product_name, unit, requested, and available.
type ErrInsufficientStock struct {
	ProductID   int64
	ProductName string
	Unit        string
	Requested   decimal.Decimal
	Available   decimal.Decimal
}

func (e *ErrInsufficientStock) Error() string {
	return fmt.Sprintf(
		"insufficient stock for %s (id=%d): requested %s %s, available %s %s",
		e.ProductName, e.ProductID, e.Requested.String(), e.Unit, e.Available.String(), e.Unit,
	)
}

// Unwrap allows errors.As(err, &apiErr) inside httpx.WriteError to render 422 with TC7 details.
func (e *ErrInsufficientStock) Unwrap() error {
	return httpx.Unprocessable(
		"insufficient_stock",
		fmt.Sprintf(
			"Not enough %s in stock (requested %s %s, only %s %s available).",
			e.ProductName,
			e.Requested.String(),
			e.Unit,
			e.Available.String(),
			e.Unit,
		),
		map[string]any{
			"product_id":   e.ProductID,
			"product_name": e.ProductName,
			"unit":         e.Unit,
			"requested":    e.Requested.InexactFloat64(),
			"available":    e.Available.InexactFloat64(),
		},
	)
}

// Entry describes one ledger event to persist inside a DB transaction (E03-S2, FR6, TR1, TR11).
type Entry struct {
	ProductID       *int64
	NoteID          *int64
	Type            string
	Quantity        decimal.Decimal
	Unit            string
	UnitPrice       *decimal.Decimal
	Amount          decimal.Decimal
	TransactionDate time.Time
}

// UpdatedStock reports the new base-unit stock_on_hand after Apply succeeds.
type UpdatedStock struct {
	ProductID   int64
	StockOnHand decimal.Decimal
}

// ApplyResult holds the inserted transaction rows and updated product stock balances.
type ApplyResult struct {
	Transactions []sqlc.Transaction
	UpdatedStock []UpdatedStock
}

type lockedProduct struct {
	row         sqlc.LockProductsDetailedForUpdateRow
	conversions map[string]decimal.Decimal
	stock       decimal.Decimal
}

// Apply converts quantities to base units, locks affected products FOR UPDATE in ascending
// product_id order, inserts transaction rows, and updates products.stock_on_hand inside tx
// (thesis 3.4.5, DATA_MODEL invariants 2 & 3, TR1, TR11, TC7).
//
// Callers must run Apply inside db.Store.WithTx so any error rolls back all writes atomically.
func Apply(ctx context.Context, tx pgx.Tx, shopID int64, entries []Entry) (ApplyResult, error) {
	if tx == nil {
		return ApplyResult{}, errors.New("stock.Apply: tx must not be nil")
	}
	if shopID <= 0 {
		return ApplyResult{}, errors.New("stock.Apply: shopID must be positive")
	}
	if len(entries) == 0 {
		return ApplyResult{}, httpx.Unprocessable("empty_entries", "At least one transaction entry is required.", nil)
	}

	// 1. Validate entry shapes and collect distinct product IDs in ascending order for deadlock-free locking.
	seenPIDs := make(map[int64]struct{})
	productIDs := make([]int64, 0, len(entries))
	for i, e := range entries {
		if e.Amount.IsNegative() {
			return ApplyResult{}, httpx.Unprocessable(
				"invalid_amount",
				"Transaction amount cannot be negative.",
				map[string]any{"entry_index": i},
			)
		}
		if e.UnitPrice != nil && e.UnitPrice.IsNegative() {
			return ApplyResult{}, httpx.Unprocessable(
				"invalid_unit_price",
				"Unit price cannot be negative.",
				map[string]any{"entry_index": i},
			)
		}
		switch e.Type {
		case TypeExpense:
			if e.ProductID != nil {
				return ApplyResult{}, httpx.Unprocessable(
					"invalid_expense_entry",
					"Expense entries must not reference a product.",
					map[string]any{"entry_index": i},
				)
			}
		case TypeSale, TypePurchase:
			if e.ProductID == nil || *e.ProductID <= 0 {
				return ApplyResult{}, httpx.Unprocessable(
					"missing_product",
					"Sale and purchase entries require a valid product.",
					map[string]any{"entry_index": i},
				)
			}
			if !e.Quantity.IsPositive() {
				return ApplyResult{}, httpx.Unprocessable(
					"invalid_quantity",
					"Quantity must be greater than zero.",
					map[string]any{"entry_index": i},
				)
			}
			if strings.TrimSpace(e.Unit) == "" {
				return ApplyResult{}, httpx.Unprocessable(
					"missing_unit",
					"Unit is required for sale and purchase entries.",
					map[string]any{"entry_index": i},
				)
			}
			pid := *e.ProductID
			if _, ok := seenPIDs[pid]; !ok {
				seenPIDs[pid] = struct{}{}
				productIDs = append(productIDs, pid)
			}
		default:
			return ApplyResult{}, httpx.Unprocessable(
				"invalid_transaction_type",
				"Transaction type must be sale, purchase, or expense.",
				map[string]any{"entry_index": i, "type": e.Type},
			)
		}
	}
	slices.Sort(productIDs)

	q := sqlc.New(tx)

	// 2. Lock all referenced products in ascending product_id order (DATA_MODEL invariant 3).
	locked := make(map[int64]*lockedProduct, len(productIDs))
	if len(productIDs) > 0 {
		rows, err := q.LockProductsDetailedForUpdate(ctx, sqlc.LockProductsDetailedForUpdateParams{
			ShopID:     shopID,
			ProductIds: productIDs,
		})
		if err != nil {
			return ApplyResult{}, fmt.Errorf("lock products for update: %w", err)
		}
		for _, row := range rows {
			stockDec, decErr := numericToDecimal(row.StockOnHand)
			if decErr != nil {
				return ApplyResult{}, fmt.Errorf("decode stock_on_hand for product %d: %w", row.ProductID, decErr)
			}
			convMap := make(map[string]decimal.Decimal)
			if len(row.UnitConversions) > 0 {
				rawConv := make(map[string]decimal.Decimal)
				if uErr := json.Unmarshal(row.UnitConversions, &rawConv); uErr != nil {
					return ApplyResult{}, fmt.Errorf("decode unit_conversions for product %d: %w", row.ProductID, uErr)
				}
				for k, v := range rawConv {
					convMap[strings.ToLower(strings.TrimSpace(k))] = v
				}
			}
			locked[row.ProductID] = &lockedProduct{
				row:         row,
				conversions: convMap,
				stock:       stockDec,
			}
		}
		for _, pid := range productIDs {
			if _, ok := locked[pid]; !ok {
				return ApplyResult{}, httpx.NotFound("product_not_found", "Product not found.")
			}
		}
	}

	// 3. Apply each entry: convert to base unit, guard against negative stock, and insert transaction row.
	txRows := make([]sqlc.Transaction, 0, len(entries))
	for _, e := range entries {
		txDate := e.TransactionDate
		if txDate.IsZero() {
			txDate = time.Now().UTC()
		}
		datePG := pgtype.Date{Time: txDate, Valid: true}

		var notePG pgtype.Int8
		if e.NoteID != nil {
			notePG = pgtype.Int8{Int64: *e.NoteID, Valid: true}
		}
		var unitPricePG pgtype.Numeric
		if e.UnitPrice != nil {
			var err error
			unitPricePG, err = decimalToNumeric(*e.UnitPrice, 2)
			if err != nil {
				return ApplyResult{}, err
			}
		}
		amountPG, err := decimalToNumeric(e.Amount, 2)
		if err != nil {
			return ApplyResult{}, err
		}

		if e.Type == TypeExpense {
			inserted, insErr := q.InsertTransaction(ctx, sqlc.InsertTransactionParams{
				ShopID:          shopID,
				NoteID:          notePG,
				Type:            TypeExpense,
				UnitPrice:       unitPricePG,
				Amount:          amountPG,
				TransactionDate: datePG,
			})
			if insErr != nil {
				return ApplyResult{}, fmt.Errorf("insert expense transaction: %w", insErr)
			}
			txRows = append(txRows, inserted)
			continue
		}

		pid := *e.ProductID
		lp := locked[pid]
		normUnit := strings.ToLower(strings.TrimSpace(e.Unit))
		qtyBase, convErr := ConvertToBaseUnit(e.Quantity, normUnit, lp.row.Unit, lp.conversions)
		if convErr != nil {
			return ApplyResult{}, convErr
		}

		if e.Type == TypeSale {
			if qtyBase.GreaterThan(lp.stock) {
				return ApplyResult{}, &ErrInsufficientStock{
					ProductID:   pid,
					ProductName: lp.row.Name,
					Unit:        lp.row.Unit,
					Requested:   qtyBase,
					Available:   lp.stock,
				}
			}
			lp.stock = lp.stock.Sub(qtyBase)
		} else {
			lp.stock = lp.stock.Add(qtyBase)
		}

		qtyPG, err := decimalToNumeric(e.Quantity, 3)
		if err != nil {
			return ApplyResult{}, err
		}
		qtyBasePG, err := decimalToNumeric(qtyBase, 3)
		if err != nil {
			return ApplyResult{}, err
		}

		inserted, insErr := q.InsertTransaction(ctx, sqlc.InsertTransactionParams{
			ShopID:          shopID,
			ProductID:       pgtype.Int8{Int64: pid, Valid: true},
			NoteID:          notePG,
			Type:            e.Type,
			Quantity:        qtyPG,
			Unit:            pgtype.Text{String: normUnit, Valid: true},
			QuantityBase:    qtyBasePG,
			UnitPrice:       unitPricePG,
			Amount:          amountPG,
			TransactionDate: datePG,
		})
		if insErr != nil {
			return ApplyResult{}, fmt.Errorf("insert %s transaction: %w", e.Type, insErr)
		}
		txRows = append(txRows, inserted)
	}

	// 4. Persist final stock_on_hand in ascending product_id order.
	updated := make([]UpdatedStock, 0, len(productIDs))
	for _, pid := range productIDs {
		lp := locked[pid]
		stockPG, err := decimalToNumeric(lp.stock, 3)
		if err != nil {
			return ApplyResult{}, err
		}
		if _, err := q.UpdateProductStockOnHand(ctx, sqlc.UpdateProductStockOnHandParams{
			ShopID:      shopID,
			ProductID:   pid,
			StockOnHand: stockPG,
		}); err != nil {
			return ApplyResult{}, fmt.Errorf("update stock_on_hand for product %d: %w", pid, err)
		}
		updated = append(updated, UpdatedStock{
			ProductID:   pid,
			StockOnHand: lp.stock,
		})
	}

	return ApplyResult{
		Transactions: txRows,
		UpdatedStock: updated,
	}, nil
}

// ConvertToBaseUnit converts qty expressed in unit into the product's base unit using
// exact decimal arithmetic (TR11). Spelling/plural aliases (e.g. "sachet" vs "satchet",
// "cartons" vs "carton") are resolved via parse.NormalizeUnit.
func ConvertToBaseUnit(qty decimal.Decimal, unit, baseUnit string, conversions map[string]decimal.Decimal) (decimal.Decimal, error) {
	u := strings.ToLower(strings.TrimSpace(unit))
	b := strings.ToLower(strings.TrimSpace(baseUnit))
	if u == "" || b == "" {
		return decimal.Zero, httpx.Unprocessable("missing_unit", "Unit is required.", nil)
	}
	if !qty.IsPositive() {
		return decimal.Zero, httpx.Unprocessable("invalid_quantity", "Quantity must be greater than zero.", nil)
	}
	normU := parse.NormalizeUnit(u)
	normB := parse.NormalizeUnit(b)
	if u == b || (normU != "" && normU == normB) {
		return qty.Round(3), nil
	}
	factor, ok := conversions[u]
	if !ok && normU != "" {
		if f, exists := conversions[normU]; exists {
			factor, ok = f, true
		} else {
			for k, f := range conversions {
				if parse.NormalizeUnit(k) == normU {
					factor, ok = f, true
					break
				}
			}
		}
	}
	if !ok || !factor.IsPositive() {
		return decimal.Zero, httpx.Unprocessable(
			"missing_unit_conversion",
			fmt.Sprintf("No conversion defined from %q to %q.", u, b),
			map[string]any{"unit": u, "base_unit": b},
		)
	}
	baseQty := qty.Mul(factor).Round(3)
	if !baseQty.IsPositive() {
		return decimal.Zero, httpx.Unprocessable("invalid_quantity", "Converted base quantity must be positive.", nil)
	}
	return baseQty, nil
}

func decimalToNumeric(d decimal.Decimal, places int32) (pgtype.Numeric, error) {
	var n pgtype.Numeric
	if err := n.Scan(d.StringFixed(places)); err != nil {
		return pgtype.Numeric{}, fmt.Errorf("encode numeric: %w", err)
	}
	return n, nil
}

func numericToDecimal(n pgtype.Numeric) (decimal.Decimal, error) {
	if !n.Valid || n.Int == nil {
		return decimal.Zero, errors.New("invalid numeric value")
	}
	return decimal.NewFromBigInt(n.Int, n.Exp), nil
}
