package parse

import (
	"errors"
	"fmt"
	"regexp"
	"strings"

	"github.com/shopspring/decimal"
)

var (
	reNumericSuffix = regexp.MustCompile(`^(\d+(?:\.\d+)?)([km])?$`)
	reFraction      = regexp.MustCompile(`^(\d+)\s*/\s*(\d+)$`)
	reNoiseWords    = regexp.MustCompile(`(?i)\b(naira|ngn|each|per|only|for|at|about|roughly|around|a|an)\b`)
)

var smallNumbers = map[string]int64{
	"zero": 0, "one": 1, "wan": 1, "two": 2, "tu": 2, "three": 3, "four": 4,
	"five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
	"eleven": 11, "twelve": 12, "dozen": 12, "thirteen": 13, "fourteen": 14,
	"fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}

var tensNumbers = map[string]int64{
	"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
	"sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}

var scaleNumbers = map[string]int64{
	"hundred":  100,
	"thousand": 1000,
	"million":  1000000,
}

// ParseNumber converts English/Pidgin quantity, price, and amount spans into exact decimals (E08-S3, FR4):
// e.g. "2.5k" -> 2500, "half" -> 0.5, "two thousand five hundred" -> 2500, "N10,000" / "₦10k" / "10k naira" -> 10000.
func ParseNumber(raw string) (decimal.Decimal, error) {
	cleaned := strings.TrimSpace(raw)
	if cleaned == "" {
		return decimal.Zero, errors.New("empty number span")
	}

	// Strip currency symbols (₦, $, etc.) and commas.
	cleaned = strings.ReplaceAll(cleaned, "₦", " ")
	cleaned = strings.ReplaceAll(cleaned, ",", "")
	cleaned = strings.ToLower(cleaned)

	// Remove trailing/inline noise words ("naira", "each", "ngn", etc.).
	cleaned = reNoiseWords.ReplaceAllString(cleaned, " ")
	cleaned = strings.TrimSpace(cleaned)

	// Strip leading 'n' currency prefix when directly followed by a digit (e.g. "n10000", "n2.5k", "n 5000").
	if strings.HasPrefix(cleaned, "n") && len(cleaned) > 1 {
		rest := strings.TrimSpace(cleaned[1:])
		if len(rest) > 0 && rest[0] >= '0' && rest[0] <= '9' {
			cleaned = rest
		}
	}

	// Trim trailing punctuation and collapse whitespace.
	cleaned = strings.Trim(cleaned, " .:-@/")
	cleaned = strings.Join(strings.Fields(cleaned), " ")
	if cleaned == "" {
		return decimal.Zero, fmt.Errorf("could not parse number from %q", raw)
	}

	// 1. Direct fraction ("1/2", "3/4").
	if m := reFraction.FindStringSubmatch(cleaned); m != nil {
		num, err1 := decimal.NewFromString(m[1])
		den, err2 := decimal.NewFromString(m[2])
		if err1 == nil && err2 == nil && den.IsPositive() {
			return num.Div(den).Round(3), nil
		}
	}

	// 2. Direct numeric literal with optional k/m suffix ("2500", "2.5k", "10k", "0.5").
	compact := strings.ReplaceAll(cleaned, " ", "")
	if m := reNumericSuffix.FindStringSubmatch(compact); m != nil {
		base, err := decimal.NewFromString(m[1])
		if err != nil {
			return decimal.Zero, err
		}
		switch m[2] {
		case "k":
			return base.Mul(decimal.NewFromInt(1000)), nil
		case "m":
			return base.Mul(decimal.NewFromInt(1000000)), nil
		default:
			return base, nil
		}
	}

	// 3. Fractional idioms ("half", "quarter", "half dozen", "two and half", "1 and half").
	if cleaned == "half" {
		return decimal.NewFromFloat(0.5), nil
	}
	if cleaned == "quarter" {
		return decimal.NewFromFloat(0.25), nil
	}
	if cleaned == "half dozen" {
		return decimal.NewFromInt(6), nil
	}
	if strings.HasSuffix(cleaned, " and half") {
		prefix := strings.TrimSpace(strings.TrimSuffix(cleaned, " and half"))
		whole, err := ParseNumber(prefix)
		if err == nil {
			return whole.Add(decimal.NewFromFloat(0.5)), nil
		}
	}
	if strings.HasSuffix(cleaned, " and quarter") {
		prefix := strings.TrimSpace(strings.TrimSuffix(cleaned, " and quarter"))
		whole, err := ParseNumber(prefix)
		if err == nil {
			return whole.Add(decimal.NewFromFloat(0.25)), nil
		}
	}

	// 4. Number words ("two thousand five hundred", "fifteen thousand", "twenty five").
	return parseWordNumber(cleaned, raw)
}

func parseWordNumber(cleaned, raw string) (decimal.Decimal, error) {
	tokens := strings.Fields(strings.ReplaceAll(cleaned, "-", " "))
	if len(tokens) == 0 {
		return decimal.Zero, fmt.Errorf("could not parse number from %q", raw)
	}

	var total int64
	var current int64
	matchedAny := false

	for _, tok := range tokens {
		if tok == "and" {
			continue
		}
		if v, ok := smallNumbers[tok]; ok {
			current += v
			matchedAny = true
			continue
		}
		if v, ok := tensNumbers[tok]; ok {
			current += v
			matchedAny = true
			continue
		}
		if scale, ok := scaleNumbers[tok]; ok {
			if current == 0 {
				current = 1
			}
			if scale == 100 {
				current *= scale
			} else {
				total += current * scale
				current = 0
			}
			matchedAny = true
			continue
		}
		// Mixed digit + scale word like "2 thousand" or "5 hundred".
		if d, err := decimal.NewFromString(tok); err == nil && d.Equal(d.Truncate(0)) {
			current += d.IntPart()
			matchedAny = true
			continue
		}
		return decimal.Zero, fmt.Errorf("unrecognised number token %q in %q", tok, raw)
	}

	if !matchedAny {
		return decimal.Zero, fmt.Errorf("could not parse number from %q", raw)
	}
	return decimal.NewFromInt(total + current), nil
}
