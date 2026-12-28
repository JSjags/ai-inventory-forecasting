package parse

import "strings"

var unitAliases = map[string]string{
	"pack":      "pack",
	"packs":     "pack",
	"pkt":       "pack",
	"pkts":      "pack",
	"pk":        "pack",
	"pks":       "pack",
	"packet":    "pack",
	"packets":   "pack",
	"carton":    "carton",
	"cartons":   "carton",
	"ctn":       "carton",
	"ctns":      "carton",
	"crt":       "carton",
	"crts":      "carton",
	"bag":       "bag",
	"bags":      "bag",
	"bg":        "bag",
	"bgs":       "bag",
	"tin":       "tin",
	"tins":      "tin",
	"can":       "tin",
	"cans":      "tin",
	"bottle":    "bottle",
	"bottles":   "bottle",
	"btl":       "bottle",
	"btls":      "bottle",
	"piece":     "piece",
	"pieces":    "piece",
	"pc":        "piece",
	"pcs":       "piece",
	"sachet":    "sachet",
	"sachets":   "sachet",
	"roll":      "roll",
	"rolls":     "roll",
	"crate":     "crate",
	"crates":    "crate",
	"dozen":     "dozen",
	"dozens":    "dozen",
	"doz":       "dozen",
	"kg":        "kg",
	"kilo":      "kg",
	"kilos":     "kg",
	"kilogram":  "kg",
	"kilograms": "kg",
	"g":         "g",
	"gram":      "g",
	"grams":     "g",
	"litre":     "litre",
	"litres":    "litre",
	"liter":     "litre",
	"liters":    "litre",
	"ltr":       "litre",
	"ltrs":      "litre",
	"l":         "litre",
	"bucket":    "bucket",
	"buckets":   "bucket",
	"paint":     "paint",
	"paints":    "paint",
	"rubber":    "rubber",
	"rubbers":   "rubber",
	"cup":       "cup",
	"cups":      "cup",
	"box":       "box",
	"boxes":     "box",
	"jar":       "jar",
	"jars":      "jar",
	"bar":       "bar",
	"bars":      "bar",
	"loaf":      "loaf",
	"loaves":    "loaf",
	"satchet":   "sachet",
	"satchets":  "sachet",
}

// NormalizeUnit maps a raw English or Pidgin unit span to the standard singular unit list (E08-S3).
// Unrecognised units are trimmed and lowercased so the confirmation UI can ask the trader to define a conversion.
func NormalizeUnit(raw string) string {
	cleaned := strings.ToLower(strings.TrimSpace(raw))
	cleaned = strings.Trim(cleaned, ".,:;!?()[]{}")
	if cleaned == "" {
		return ""
	}
	if std, ok := unitAliases[cleaned]; ok {
		return std
	}
	return cleaned
}
