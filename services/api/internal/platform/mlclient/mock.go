package mlclient

import (
	"context"
	"regexp"
	"strings"
)

// MockClient is a deterministic in-process stub activated when ML_MODE=mock so the API and web
// teams can test the full note and forecast flow before E07 model weights exist (E08-S1).
type MockClient struct{}

// NewMockClient returns a MockClient.
func NewMockClient() *MockClient {
	return &MockClient{}
}

var (
	mockQtyRe    = regexp.MustCompile(`(?i)\b(half|quarter|one|two|three|four|five|six|seven|eight|nine|ten|\d+(?:\.\d+)?)\b`)
	mockUnitRe   = regexp.MustCompile(`(?i)\b(cartons?|ctns?|packs?|pkts?|bags?|tins?|bottles?|pcs?|pieces?|satchets?|sachets?|rolls?|crates?|dozens?|kg|litres?|liters?|kegs?|buckets?|paints?|rubbers?|cups?|boxes?|jars?|bars?|loaves?|loaf)\b`)
	mockPriceRe  = regexp.MustCompile(`(?i)(?:₦|ngn|n)?\s*\d[\d,]*(?:\.\d+)?\s*(?:k|naira)?\s*(?:each|per\s+\w+)?`)
	mockLeadVerb = regexp.MustCompile(`(?i)^(?:i\s+don\s+|we\s+don\s+|i\s+|we\s+)?(?:sell|sold|buy|bought|restock(?:ed)?|pay|paid|spend|spent|collect(?:ed)?)\s+(?:on\s+|for\s+)?`)
)

// Extract performs lightweight heuristic span extraction for development/demo when ML_MODE=mock.
func (m *MockClient) Extract(_ context.Context, text string) (ExtractResponse, error) {
	spans := make([]Span, 0, 5)
	clauses := splitClauses(text)
	offset := 0
	for _, clause := range clauses {
		idx := strings.Index(text[offset:], clause)
		if idx < 0 {
			continue
		}
		base := offset + idx
		offset = base + len(clause)
		spans = append(spans, extractClauseSpans(clause, base)...)
	}
	return ExtractResponse{
		Spans:        spans,
		ModelVersion: "mock-v1",
	}, nil
}

func splitClauses(text string) []string {
	// Split multi-item notes on " and " or ";".
	parts := regexp.MustCompile(`(?i)\s+and\s+|\s*;\s*`).Split(text, -1)
	out := make([]string, 0, len(parts))
	for _, p := range parts {
		if strings.TrimSpace(p) != "" {
			out = append(out, p)
		}
	}
	if len(out) == 0 && strings.TrimSpace(text) != "" {
		return []string{text}
	}
	return out
}

func extractClauseSpans(clause string, baseOffset int) []Span {
	spans := make([]Span, 0, 5)

	// 1. Price / Amount match (look for numbers >= 100 or suffixed with k / currency / each).
	priceLocs := mockPriceRe.FindAllStringIndex(clause, -1)
	var priceSpan *Span
	for _, loc := range priceLocs {
		tok := strings.TrimSpace(clause[loc[0]:loc[1]])
		low := strings.ToLower(tok)
		isMoney := strings.ContainsAny(low, "₦,") ||
			strings.HasPrefix(low, "ngn") ||
			strings.HasPrefix(low, "n") ||
			strings.HasSuffix(low, "k") ||
			strings.Contains(low, "naira") ||
			strings.Contains(low, "each") ||
			strings.Contains(low, "per ") ||
			len(strings.TrimLeft(tok, "0123456789")) == 0 && len(tok) >= 3
		if !isMoney {
			continue
		}
		spanType := "AMOUNT"
		if strings.Contains(low, "each") || strings.Contains(low, "per ") || strings.Contains(low, "@") {
			spanType = "PRICE"
		}
		s := Span{Type: spanType, Text: tok, Start: baseOffset + loc[0], End: baseOffset + loc[1]}
		priceSpan = &s
		break
	}

	// 2. Quantity match (first number/word before any price span).
	searchForQty := clause
	if priceSpan != nil {
		relStart := priceSpan.Start - baseOffset
		if relStart > 0 {
			searchForQty = clause[:relStart]
		}
	}
	var qtySpan *Span
	if loc := mockQtyRe.FindStringIndex(searchForQty); loc != nil {
		tok := clause[loc[0]:loc[1]]
		s := Span{Type: "QTY", Text: tok, Start: baseOffset + loc[0], End: baseOffset + loc[1]}
		qtySpan = &s
	}

	// 3. Unit match.
	var unitSpan *Span
	if loc := mockUnitRe.FindStringIndex(searchForQty); loc != nil {
		tok := clause[loc[0]:loc[1]]
		s := Span{Type: "UNIT", Text: tok, Start: baseOffset + loc[0], End: baseOffset + loc[1]}
		unitSpan = &s
	}

	// 4. Item span: supports both "4 pack Peak milk" (unit before item) AND
	// "4 gino satchets" / "5 peak milk tins" (unit after item).
	itemStart := 0
	itemEnd := len(clause)
	if priceSpan != nil && priceSpan.Start-baseOffset > 0 {
		itemEnd = priceSpan.Start - baseOffset
	}

	if qtySpan != nil && unitSpan != nil {
		qtyRelEnd := qtySpan.End - baseOffset
		unitRelStart := unitSpan.Start - baseOffset
		unitRelEnd := unitSpan.End - baseOffset
		between := strings.Trim(clause[qtyRelEnd:max(qtyRelEnd, unitRelStart)], " ,.-:@")
		betweenClean := strings.TrimSpace(strings.TrimPrefix(strings.ToLower(between), "of"))
		after := strings.Trim(clause[min(unitRelEnd, itemEnd):itemEnd], " ,.-:@")
		if unitRelStart > qtyRelEnd && betweenClean != "" && after == "" {
			// Unit came after the product name (e.g. "4 gino satchets", "5 peak milk tins").
			itemStart = qtyRelEnd
			itemEnd = unitRelStart
		} else {
			itemStart = unitRelEnd
		}
	} else if unitSpan != nil {
		unitRelEnd := unitSpan.End - baseOffset
		if strings.Trim(clause[min(unitRelEnd, itemEnd):itemEnd], " ,.-:@") != "" {
			itemStart = unitRelEnd
		} else {
			itemEnd = unitSpan.Start - baseOffset
		}
	} else if qtySpan != nil {
		itemStart = qtySpan.End - baseOffset
	}

	if itemStart < itemEnd {
		rawItem := clause[itemStart:itemEnd]
		trimmed := strings.Trim(rawItem, " ,.-:@")
		if qtySpan == nil && unitSpan == nil {
			trimmed = strings.TrimSpace(mockLeadVerb.ReplaceAllString(trimmed, ""))
		}
		trimmed = strings.TrimPrefix(trimmed, "of ")
		trimmed = strings.TrimPrefix(trimmed, "OF ")
		trimmed = strings.TrimSpace(trimmed)
		if trimmed != "" {
			relIdx := strings.Index(clause[itemStart:itemEnd], trimmed)
			if relIdx >= 0 {
				spans = append(spans, Span{
					Type:  "ITEM",
					Text:  trimmed,
					Start: baseOffset + itemStart + relIdx,
					End:   baseOffset + itemStart + relIdx + len(trimmed),
				})
			}
		}
	}

	if qtySpan != nil {
		spans = append(spans, *qtySpan)
	}
	if unitSpan != nil {
		spans = append(spans, *unitSpan)
	}
	if priceSpan != nil {
		spans = append(spans, *priceSpan)
	}
	return spans
}

// Forecast returns deterministic cold-start or 7-day seasonal-naive forecasts when ML_MODE=mock.
func (m *MockClient) Forecast(_ context.Context, req ForecastRequest) (ForecastResponse, error) {
	forecasts := make([]ProductForecast, 0, len(req.Series))
	for _, s := range req.Series {
		pf := ProductForecast{ProductID: s.ProductID, Values: make([]float64, req.Horizon)}
		switch {
		case len(s.Units) == 0 && (s.ExpectedWeeklySales == nil || *s.ExpectedWeeklySales <= 0):
			pf.Values = []float64{}
			pf.Method = "needs_more_sales"
			pf.LimitedHistory = true
		case len(s.Units) == 0 && s.ExpectedWeeklySales != nil:
			daily := *s.ExpectedWeeklySales / 7.0
			for i := range req.Horizon {
				pf.Values[i] = daily
			}
			pf.Method = "expected_weekly"
			pf.LimitedHistory = true
		case len(s.Units) < 14:
			sum := 0.0
			for _, u := range s.Units {
				sum += u
			}
			avg := 0.0
			if len(s.Units) > 0 {
				avg = sum / float64(len(s.Units))
			} else if s.ExpectedWeeklySales != nil {
				avg = *s.ExpectedWeeklySales / 7.0
			}
			for i := range req.Horizon {
				pf.Values[i] = avg
			}
			pf.Method = "average_to_date"
			pf.LimitedHistory = true
		default:
			n := len(s.Units)
			for i := range req.Horizon {
				idx := n - 7 + (i % 7)
				v := s.Units[idx]
				if v < 0 {
					v = 0
				}
				pf.Values[i] = v
			}
			pf.Method = "seasonal_naive"
			pf.LimitedHistory = false
		}
		forecasts = append(forecasts, pf)
	}
	return ForecastResponse{
		ModelVersion: "mock-v1",
		Forecasts:    forecasts,
	}, nil
}

// Health returns a healthy mock response.
func (m *MockClient) Health(_ context.Context) (HealthResponse, error) {
	return HealthResponse{
		Status: "ok",
		Models: map[string]string{"extract": "mock-v1", "forecast": "mock-v1"},
	}, nil
}
