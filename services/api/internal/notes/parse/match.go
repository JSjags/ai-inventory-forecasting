package parse

import (
	"math"
	"strings"
	"unicode"

	"github.com/shopspring/decimal"
)

// ProductCandidate is the minimal product snapshot used by fuzzy matching and draft price filling.
type ProductCandidate struct {
	ProductID       int64
	Name            string
	Aliases         []string
	Unit            string
	PurchaseUnit    string
	UnitConversions map[string]decimal.Decimal
	CostPrice       decimal.Decimal
	SellingPrice    decimal.Decimal
}

// MatchProduct fuzzy-matches itemText against each candidate's name and aliases (E08-S3, TC3).
// Returns the best-matching product when score >= threshold, or (nil, bestScore) if none clears threshold.
func MatchProduct(itemText string, products []ProductCandidate, threshold float64) (*ProductCandidate, float64) {
	query := normalizeText(itemText)
	if query == "" || len(products) == 0 {
		return nil, 0
	}

	bestIdx := -1
	bestScore := 0.0

	for i := range products {
		score := similarity(query, normalizeText(products[i].Name))
		for _, alias := range products[i].Aliases {
			if s := similarity(query, normalizeText(alias)); s > score {
				score = s
			}
		}
		if score > bestScore {
			bestScore = score
			bestIdx = i
		}
	}

	if bestIdx >= 0 && bestScore >= threshold {
		p := products[bestIdx]
		return &p, bestScore
	}
	return nil, bestScore
}

func normalizeText(s string) string {
	var b strings.Builder
	b.Grow(len(s))
	lastSpace := true
	for _, r := range strings.ToLower(s) {
		if unicode.IsLetter(r) || unicode.IsDigit(r) {
			b.WriteRune(r)
			lastSpace = false
		} else if !lastSpace {
			b.WriteByte(' ')
			lastSpace = true
		}
	}
	return strings.TrimSpace(b.String())
}

func similarity(a, b string) float64 {
	if a == "" || b == "" {
		return 0
	}
	if a == b {
		return 1.0
	}

	// Character-level normalized Levenshtein similarity.
	ra := []rune(a)
	rb := []rune(b)
	dist := levenshtein(ra, rb)
	maxLen := max(len(ra), len(rb))
	levSim := 1.0 - float64(dist)/float64(maxLen)

	// Token-level Dice/Jaccard similarity (rewards word overlap like "peak milk tin" vs "peak milk").
	tokA := strings.Fields(a)
	tokB := strings.Fields(b)
	setA := make(map[string]struct{}, len(tokA))
	for _, t := range tokA {
		setA[t] = struct{}{}
	}
	setB := make(map[string]struct{}, len(tokB))
	for _, t := range tokB {
		setB[t] = struct{}{}
	}
	inter := 0
	for t := range setA {
		if _, ok := setB[t]; ok {
			inter++
		}
	}
	dice := (2.0 * float64(inter)) / float64(len(setA)+len(setB))

	// Token containment: rewards single-word or short brand shorthands like "gino" -> "gino tomato"
	// or "peak" -> "peak milk" when every query token matches a product token.
	contain := 0.0
	if inter > 0 && inter == len(setA) && len(ra) >= 3 {
		lenRatio := math.Min(1.0, float64(len(ra))/float64(len(rb)))
		contain = 0.80 + 0.15*lenRatio
	}

	return math.Max(math.Max(levSim, dice), contain)
}

func levenshtein(a, b []rune) int {
	la, lb := len(a), len(b)
	if la == 0 {
		return lb
	}
	if lb == 0 {
		return la
	}
	prev := make([]int, lb+1)
	curr := make([]int, lb+1)
	for j := range lb + 1 {
		prev[j] = j
	}
	for i := 1; i <= la; i++ {
		curr[0] = i
		for j := 1; j <= lb; j++ {
			cost := 1
			if a[i-1] == b[j-1] {
				cost = 0
			}
			del := prev[j] + 1
			ins := curr[j-1] + 1
			sub := prev[j-1] + cost
			curr[j] = min(del, min(ins, sub))
		}
		prev, curr = curr, prev
	}
	return prev[lb]
}
