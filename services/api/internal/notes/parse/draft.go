package parse

import (
	"slices"
	"strings"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/mlclient"
	"github.com/shopspring/decimal"
)

// DraftEntry matches components.schemas.DraftEntry in docs/api/openapi.api.yaml.
type DraftEntry struct {
	ProductID  *int64   `json:"product_id"`
	ItemText   string   `json:"item_text"`
	Quantity   float64  `json:"quantity"`
	Unit       string   `json:"unit"`
	UnitPrice  *float64 `json:"unit_price"`
	Amount     *float64 `json:"amount"`
	NeedsCheck []string `json:"needs_check"`
}

type spanGroup struct {
	item   string
	qty    string
	unit   string
	price  string
	amount string
}

// BuildDraftEntries converts extracted BIO spans into one or more DraftEntry records, deriving
// missing unit_price/amount fields, filling missing prices from the matched product's selling_price
// (or cost_price on purchases) with needs_check flagged (TC4), and fuzzy-matching products (TC3).
func BuildDraftEntries(
	noteType string,
	noteText string,
	spans []mlclient.Span,
	products []ProductCandidate,
	fuzzyThreshold float64,
) []DraftEntry {
	sorted := slices.Clone(spans)
	slices.SortFunc(sorted, func(a, b mlclient.Span) int {
		if a.Start != b.Start {
			return a.Start - b.Start
		}
		return a.End - b.End
	})

	if noteType == "expense" {
		return []DraftEntry{buildExpenseDraft(noteText, sorted)}
	}

	groups := groupSpans(sorted)
	if len(groups) == 0 {
		return []DraftEntry{
			{
				ItemText:   strings.TrimSpace(noteText),
				NeedsCheck: []string{"product", "quantity", "unit", "amount"},
			},
		}
	}

	out := make([]DraftEntry, 0, len(groups))
	for _, g := range groups {
		out = append(out, buildTradeDraft(noteType, g, products, fuzzyThreshold))
	}
	return out
}

func buildExpenseDraft(noteText string, spans []mlclient.Span) DraftEntry {
	var amtRaw, priceRaw, itemRaw string
	for _, s := range spans {
		switch s.Type {
		case "AMOUNT":
			if amtRaw == "" {
				amtRaw = s.Text
			}
		case "PRICE":
			if priceRaw == "" {
				priceRaw = s.Text
			}
		case "ITEM":
			if itemRaw == "" {
				itemRaw = s.Text
			}
		}
	}
	if itemRaw == "" {
		itemRaw = strings.TrimSpace(noteText)
	}
	needs := make([]string, 0, 1)
	var amtPtr *float64
	moneyRaw := amtRaw
	if moneyRaw == "" {
		moneyRaw = priceRaw
	}
	if moneyRaw != "" {
		if d, err := ParseNumber(moneyRaw); err == nil && !d.IsNegative() {
			v := d.Round(2).InexactFloat64()
			amtPtr = &v
		}
	}
	if amtPtr == nil {
		needs = append(needs, "amount")
	}
	return DraftEntry{
		ItemText:   itemRaw,
		Quantity:   1,
		Unit:       "expense",
		Amount:     amtPtr,
		NeedsCheck: needs,
	}
}

func groupSpans(sorted []mlclient.Span) []spanGroup {
	if len(sorted) == 0 {
		return nil
	}
	groups := make([]spanGroup, 0, 2)
	curr := spanGroup{}
	hasAny := false

	flush := func() {
		if hasAny {
			groups = append(groups, curr)
			curr = spanGroup{}
			hasAny = false
		}
	}

	for _, s := range sorted {
		switch s.Type {
		case "ITEM":
			if curr.item != "" {
				flush()
			}
			curr.item = strings.TrimSpace(s.Text)
			hasAny = true
		case "QTY":
			if curr.qty != "" && curr.item != "" {
				flush()
			}
			curr.qty = strings.TrimSpace(s.Text)
			hasAny = true
		case "UNIT":
			if curr.unit != "" && curr.item != "" {
				flush()
			}
			curr.unit = strings.TrimSpace(s.Text)
			hasAny = true
		case "PRICE":
			if curr.price != "" && curr.item != "" {
				flush()
			}
			curr.price = strings.TrimSpace(s.Text)
			hasAny = true
		case "AMOUNT":
			if curr.amount != "" && curr.item != "" {
				flush()
			}
			curr.amount = strings.TrimSpace(s.Text)
			hasAny = true
		}
	}
	flush()
	return groups
}

func buildTradeDraft(noteType string, g spanGroup, products []ProductCandidate, fuzzyThreshold float64) DraftEntry {
	needs := make([]string, 0, 4)
	addCheck := func(flag string) {
		if !slices.Contains(needs, flag) {
			needs = append(needs, flag)
		}
	}

	entry := DraftEntry{
		ItemText: g.item,
	}

	// 1. Match product against trader's catalogue.
	matched, _ := MatchProduct(g.item, products, fuzzyThreshold)
	if matched != nil {
		pid := matched.ProductID
		entry.ProductID = &pid
	} else {
		addCheck("product")
	}

	// 2. Parse quantity.
	var qtyDec decimal.Decimal
	hasQty := false
	if g.qty != "" {
		if d, err := ParseNumber(g.qty); err == nil && d.IsPositive() {
			qtyDec = d.Round(3)
			entry.Quantity = qtyDec.InexactFloat64()
			hasQty = true
		}
	}
	if !hasQty {
		addCheck("quantity")
	}

	// 3. Normalize unit and check conversion availability.
	normUnit := NormalizeUnit(g.unit)
	if normUnit == "" {
		if matched != nil {
			normUnit = matched.Unit
		}
		addCheck("unit")
	}

	unitFactor := decimal.NewFromInt(1)
	if matched != nil && normUnit != "" {
		matchedBaseNorm := NormalizeUnit(matched.Unit)
		if normUnit == strings.ToLower(matched.Unit) || (matchedBaseNorm != "" && normUnit == matchedBaseNorm) {
			// Preserve the shop's exact saved base unit string (e.g. "satchet" matches "sachet").
			normUnit = matched.Unit
		} else if factor, ok := matched.UnitConversions[normUnit]; ok && factor.IsPositive() {
			unitFactor = factor
		} else {
			addCheck("unit_conversion")
		}
	}
	entry.Unit = normUnit

	// 4. Parse unit price and total amount, deriving whichever is missing.
	var priceDec, amtDec decimal.Decimal
	hasPrice, hasAmt := false, false
	if g.price != "" {
		if d, err := ParseNumber(g.price); err == nil && !d.IsNegative() {
			priceDec = d.Round(2)
			hasPrice = true
		}
	}
	if g.amount != "" {
		if d, err := ParseNumber(g.amount); err == nil && !d.IsNegative() {
			amtDec = d.Round(2)
			hasAmt = true
		}
	}

	switch {
	case hasPrice && !hasAmt && hasQty:
		amtDec = priceDec.Mul(qtyDec).Round(2)
		hasAmt = true
	case !hasPrice && hasAmt && hasQty:
		priceDec = amtDec.Div(qtyDec).Round(2)
		hasPrice = true
	case !hasPrice && !hasAmt:
		// TC4: fill missing price from product's selling_price (or cost_price on purchases) and flag needs_check.
		if matched != nil {
			refPrice := matched.SellingPrice
			if noteType == "purchase" {
				refPrice = matched.CostPrice
			}
			priceDec = refPrice.Mul(unitFactor).Round(2)
			hasPrice = true
			addCheck("unit_price")
			if hasQty {
				amtDec = priceDec.Mul(qtyDec).Round(2)
				hasAmt = true
				addCheck("amount")
			}
		} else {
			addCheck("unit_price")
			addCheck("amount")
		}
	}

	if hasPrice {
		v := priceDec.InexactFloat64()
		entry.UnitPrice = &v
	}
	if hasAmt {
		v := amtDec.InexactFloat64()
		entry.Amount = &v
	}
	entry.NeedsCheck = needs
	return entry
}
