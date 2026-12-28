package config

import (
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"
)

// Config holds runtime settings loaded from the environment.
// Assumed thesis values (contracts/assumptions.yaml A4-A7, A10) are defaults, never hard-coded
// inside domain logic.
type Config struct {
	AppEnv         string
	APIPort        string
	DatabaseURL    string
	JWTSecret      string
	InternalAPIKey string
	MLBaseURL           string
	MLMode              string  // "http" (default) or "mock" for Compose/dev before E07 weights
	FuzzyMatchThreshold float64 // default 0.72 (E08-S3)
	AllowedOrigins      []string

	BcryptCost              int           // A4: default 12
	AccessTokenTTL          time.Duration // A5: default 15m
	RefreshTokenTTL         time.Duration // A6: default 30d
	LoginMaxFailures        int           // A7: default 5
	LoginWindow             time.Duration // A7: default 15m
	LoginBlockDuration      time.Duration // A7: default 15m
	MLExtractTimeout        time.Duration // A10: default 5s
	MLForecastTimeout       time.Duration // A10: default 120s
	SchedulerEnabled        bool
	NightlyCron             string
}

// Load parses configuration from environment variables with thesis-specified defaults.
func Load() (Config, error) {
	bcryptCost, err := envInt("BCRYPT_COST", 12)
	if err != nil {
		return Config{}, err
	}
	accessMins, err := envInt("ACCESS_TOKEN_TTL_MINUTES", 15)
	if err != nil {
		return Config{}, err
	}
	refreshDays, err := envInt("REFRESH_TOKEN_TTL_DAYS", 30)
	if err != nil {
		return Config{}, err
	}
	maxFail, err := envInt("LOGIN_MAX_FAILURES", 5)
	if err != nil {
		return Config{}, err
	}
	winMins, err := envInt("LOGIN_WINDOW_MINUTES", 15)
	if err != nil {
		return Config{}, err
	}
	blockMins, err := envInt("LOGIN_BLOCK_MINUTES", 15)
	if err != nil {
		return Config{}, err
	}
	extractSecs, err := envInt("ML_EXTRACT_TIMEOUT_SECONDS", 5)
	if err != nil {
		return Config{}, err
	}
	forecastSecs, err := envInt("ML_FORECAST_TIMEOUT_SECONDS", 120)
	if err != nil {
		return Config{}, err
	}
	fuzzyThreshold, err := envFloat("FUZZY_MATCH_THRESHOLD", 0.72)
	if err != nil {
		return Config{}, err
	}

	originsRaw := envStr("ALLOWED_ORIGINS", "http://localhost:3000")
	origins := make([]string, 0, 2)
	for _, o := range strings.Split(originsRaw, ",") {
		if trimmed := strings.TrimSpace(o); trimmed != "" {
			origins = append(origins, trimmed)
		}
	}

	return Config{
		AppEnv:             envStr("APP_ENV", "development"),
		APIPort:            envStr("API_PORT", "8080"),
		DatabaseURL:        envStr("DATABASE_URL", ""),
		JWTSecret:          envStr("JWT_SECRET", ""),
		InternalAPIKey:     envStr("INTERNAL_API_KEY", ""),
		MLBaseURL:           envStr("ML_BASE_URL", "http://localhost:8000"),
		MLMode:              strings.ToLower(envStr("ML_MODE", "http")),
		FuzzyMatchThreshold: fuzzyThreshold,
		AllowedOrigins:      origins,
		BcryptCost:         bcryptCost,
		AccessTokenTTL:     time.Duration(accessMins) * time.Minute,
		RefreshTokenTTL:    time.Duration(refreshDays) * 24 * time.Hour,
		LoginMaxFailures:   maxFail,
		LoginWindow:        time.Duration(winMins) * time.Minute,
		LoginBlockDuration: time.Duration(blockMins) * time.Minute,
		MLExtractTimeout:   time.Duration(extractSecs) * time.Second,
		MLForecastTimeout:  time.Duration(forecastSecs) * time.Second,
		SchedulerEnabled:   strings.EqualFold(envStr("SCHEDULER_ENABLED", "true"), "true"),
		NightlyCron:        envStr("NIGHTLY_CRON", "0 2 * * *"),
	}, nil
}

func envStr(key, fallback string) string {
	if v := strings.TrimSpace(os.Getenv(key)); v != "" {
		return v
	}
	return fallback
}

func envInt(key string, fallback int) (int, error) {
	raw := strings.TrimSpace(os.Getenv(key))
	if raw == "" {
		return fallback, nil
	}
	v, err := strconv.Atoi(raw)
	if err != nil {
		return 0, fmt.Errorf("config: invalid integer %s=%q: %w", key, raw, err)
	}
	return v, nil
}

func envFloat(key string, fallback float64) (float64, error) {
	raw := strings.TrimSpace(os.Getenv(key))
	if raw == "" {
		return fallback, nil
	}
	v, err := strconv.ParseFloat(raw, 64)
	if err != nil {
		return 0, fmt.Errorf("config: invalid float %s=%q: %w", key, raw, err)
	}
	return v, nil
}
