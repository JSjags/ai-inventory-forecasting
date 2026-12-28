package parse_test

import (
	"testing"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/notes/parse"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/mlclient"
	"github.com/shopspring/decimal"
	"github.com/stretchr/testify/require"
)

func TestFR4_ParseNumbersPidginAndEnglish(t *testing.T) {
	cases := []struct {
		raw  string
		want string
	}{
		{"2.5k", "2500"},
		{"half", "0.5"},
		{"quarter", "0.25"},
		{"1/2", "0.5"},
		{"two and a half", "2.5"},
		{"two thousand five hundred", "2500"},
		{"N10,000", "10000"},
		{"₦10k", "10000"},
		{"10k naira", "10000"},
		{"2,500 each", "2500"},
		{"NGN 15,000", "15000"},
		{"fifteen thousand", "15000"},
		{"one hundred and fifty", "150"},
		{"half dozen", "6"},
		{"wan", "1"},
		{"tu", "2"},
		{"1.5m", "1500000"},
	}

	for _, tc := range cases {
		t.Run(tc.raw, func(t *testing.T) {
			got, err := parse.ParseNumber(tc.raw)
			require.NoError(t, err)
			want := decimal.RequireFromString(tc.want)
			require.True(t, want.Equal(got), "input %q: want %s, got %s", tc.raw, want, got)
		})
	}
}

func TestFR4_NormalizeUnits(t *testing.T) {
	require.Equal(t, "pack", parse.NormalizeUnit("Packs"))
	require.Equal(t, "pack", parse.NormalizeUnit("pkts."))
	require.Equal(t, "carton", parse.NormalizeUnit("CTNS"))
	require.Equal(t, "bottle", parse.NormalizeUnit("btl"))
	require.Equal(t, "piece", parse.NormalizeUnit("pcs"))
	require.Equal(t, "sachet", parse.NormalizeUnit("satchets"))
	require.Equal(t, "litre", parse.NormalizeUnit("Liters"))
	require.Equal(t, "kongo", parse.NormalizeUnit("Kongo")) // unknown unit preserved lowercase
}

func TestTC3_FuzzyMatchProducts(t *testing.T) {
	catalogue := []parse.ProductCandidate{
		{
			ProductID:       1,
			Name:            "Peak milk",
			Aliases:         []string{"peak", "peak tin"},
			Unit:            "pack",
			UnitConversions: map[string]decimal.Decimal{"carton": decimal.NewFromInt(12)},
			CostPrice:       decimal.NewFromInt(2500),
			SellingPrice:    decimal.NewFromInt(3000),
		},
		{
			ProductID:       2,
			Name:            "Indomie Chicken",
			Aliases:         []string{"indomie", "noodles"},
			Unit:            "pack",
			UnitConversions: map[string]decimal.Decimal{"carton": decimal.NewFromInt(40)},
			CostPrice:       decimal.NewFromInt(300),
			SellingPrice:    decimal.NewFromInt(400),
		},
	}

	// Exact alias match.
	m, score := parse.MatchProduct("indomie", catalogue, 0.72)
	require.NotNil(t, m)
	require.Equal(t, int64(2), m.ProductID)
	require.InDelta(t, 1.0, score, 1e-9)

	// Minor Pidgin/typo spelling ("Pek milk").
	m, score = parse.MatchProduct("Pek milk", catalogue, 0.72)
	require.NotNil(t, m)
	require.Equal(t, int64(1), m.ProductID)
	require.GreaterOrEqual(t, score, 0.72)

	// Unrelated product ("Milo refill") stays below threshold -> nil (TC3).
	m, score = parse.MatchProduct("Milo refill", catalogue, 0.72)
	require.Nil(t, m)
	require.Less(t, score, 0.72)
}

func TestTC1_TC2_TC4_BuildDraftEntries(t *testing.T) {
	catalogue := []parse.ProductCandidate{
		{
			ProductID:       1,
			Name:            "Peak milk",
			Aliases:         []string{"peak"},
			Unit:            "pack",
			UnitConversions: map[string]decimal.Decimal{"carton": decimal.NewFromInt(12)},
			CostPrice:       decimal.NewFromInt(2500),
			SellingPrice:    decimal.NewFromInt(3000),
		},
		{
			ProductID:       2,
			Name:            "Indomie",
			Aliases:         []string{"noodles"},
			Unit:            "pack",
			UnitConversions: map[string]decimal.Decimal{"carton": decimal.NewFromInt(40)},
			CostPrice:       decimal.NewFromInt(300),
			SellingPrice:    decimal.NewFromInt(400),
		},
	}

	t.Run("TC1 Pidgin single-item note derives amount from qty and unit price", func(t *testing.T) {
		spans := []mlclient.Span{
			{Type: "QTY", Text: "4", Start: 11, End: 12},
			{Type: "UNIT", Text: "packs", Start: 13, End: 18},
			{Type: "ITEM", Text: "Peak milk", Start: 19, End: 28},
			{Type: "PRICE", Text: "2,500 each", Start: 30, End: 40},
		}
		entries := parse.BuildDraftEntries("sale", "I don sell 4 packs Peak milk, 2,500 each", spans, catalogue, 0.72)
		require.Len(t, entries, 1)
		require.NotNil(t, entries[0].ProductID)
		require.Equal(t, int64(1), *entries[0].ProductID)
		require.InDelta(t, 4.0, entries[0].Quantity, 1e-6)
		require.Equal(t, "pack", entries[0].Unit)
		require.NotNil(t, entries[0].UnitPrice)
		require.InDelta(t, 2500.0, *entries[0].UnitPrice, 1e-6)
		require.NotNil(t, entries[0].Amount)
		require.InDelta(t, 10000.0, *entries[0].Amount, 1e-6)
		require.Empty(t, entries[0].NeedsCheck)
	})

	t.Run("TC4 missing price fills from selling_price and flags needs_check", func(t *testing.T) {
		spans := []mlclient.Span{
			{Type: "QTY", Text: "3", Start: 5, End: 6},
			{Type: "ITEM", Text: "peak", Start: 7, End: 11},
		}
		entries := parse.BuildDraftEntries("sale", "sold 3 peak", spans, catalogue, 0.72)
		require.Len(t, entries, 1)
		require.NotNil(t, entries[0].ProductID)
		require.Equal(t, int64(1), *entries[0].ProductID)
		require.Equal(t, "pack", entries[0].Unit)
		require.NotNil(t, entries[0].UnitPrice)
		require.InDelta(t, 3000.0, *entries[0].UnitPrice, 1e-6)
		require.NotNil(t, entries[0].Amount)
		require.InDelta(t, 9000.0, *entries[0].Amount, 1e-6)
		require.Contains(t, entries[0].NeedsCheck, "unit")
		require.Contains(t, entries[0].NeedsCheck, "unit_price")
		require.Contains(t, entries[0].NeedsCheck, "amount")
	})

	t.Run("TC2 multi-item note produces two draft entries", func(t *testing.T) {
		spans := []mlclient.Span{
			{Type: "QTY", Text: "2", Start: 5, End: 6},
			{Type: "UNIT", Text: "pack", Start: 7, End: 11},
			{Type: "ITEM", Text: "Peak milk", Start: 12, End: 21},
			{Type: "AMOUNT", Text: "6k", Start: 22, End: 24},
			{Type: "QTY", Text: "1", Start: 29, End: 30},
			{Type: "UNIT", Text: "carton", Start: 31, End: 37},
			{Type: "ITEM", Text: "Indomie", Start: 38, End: 45},
			{Type: "AMOUNT", Text: "N15,000", Start: 46, End: 53},
		}
		entries := parse.BuildDraftEntries("sale", "sold 2 pack Peak milk 6k and 1 carton Indomie N15,000", spans, catalogue, 0.72)
		require.Len(t, entries, 2)
		require.Equal(t, int64(1), *entries[0].ProductID)
		require.InDelta(t, 3000.0, *entries[0].UnitPrice, 1e-6)
		require.Equal(t, int64(2), *entries[1].ProductID)
		require.InDelta(t, 15000.0, *entries[1].Amount, 1e-6)
	})

	t.Run("TC1/TC4 unit-after-item Pidgin note with brand shorthand and satchet spelling", func(t *testing.T) {
		ginoCatalogue := []parse.ProductCandidate{
			{
				ProductID:       45,
				Name:            "Gino Tomato",
				Aliases:         []string{"Gino satchet tomato", "gino tomato"},
				Unit:            "satchet",
				PurchaseUnit:    "carton",
				UnitConversions: map[string]decimal.Decimal{"carton": decimal.NewFromInt(40)},
				CostPrice:       decimal.NewFromInt(120),
				SellingPrice:    decimal.NewFromInt(150),
			},
		}
		mock := mlclient.NewMockClient()
		for _, text := range []string{
			"I don sell 4 gino satchets",
			"I don sell 2 gino tomato satchets",
		} {
			ext, err := mock.Extract(t.Context(), text)
			require.NoError(t, err)
			entries := parse.BuildDraftEntries("sale", text, ext.Spans, ginoCatalogue, 0.72)
			require.Len(t, entries, 1, "note=%q", text)
			require.NotNil(t, entries[0].ProductID, "note=%q should match Gino Tomato", text)
			require.Equal(t, int64(45), *entries[0].ProductID)
			require.Equal(t, "satchet", entries[0].Unit)
			require.NotContains(t, entries[0].NeedsCheck, "product")
			require.NotContains(t, entries[0].NeedsCheck, "unit_conversion")
			require.NotNil(t, entries[0].UnitPrice)
			require.InDelta(t, 150.0, *entries[0].UnitPrice, 1e-6)
			require.NotNil(t, entries[0].Amount)
		}
	})
}
