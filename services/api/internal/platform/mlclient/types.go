package mlclient

import (
	"context"
	"fmt"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
)

// Span matches components.schemas.Span in docs/api/openapi.ml.yaml.
type Span struct {
	Type  string `json:"type"`
	Text  string `json:"text"`
	Start int    `json:"start"`
	End   int    `json:"end"`
}

// ExtractRequest matches components.schemas.ExtractRequest in docs/api/openapi.ml.yaml.
type ExtractRequest struct {
	Text string `json:"text"`
}

// ExtractResponse matches components.schemas.ExtractResponse in docs/api/openapi.ml.yaml.
type ExtractResponse struct {
	Spans        []Span `json:"spans"`
	ModelVersion string `json:"model_version"`
}

// SalesSeries matches components.schemas.SalesSeries in docs/api/openapi.ml.yaml.
type SalesSeries struct {
	ProductID           int64     `json:"product_id"`
	Dates               []string  `json:"dates"`
	Units               []float64 `json:"units"`
	ExpectedWeeklySales *float64  `json:"expected_weekly_sales,omitempty"`
}

// ForecastRequest matches components.schemas.ForecastRequest in docs/api/openapi.ml.yaml.
type ForecastRequest struct {
	Horizon int           `json:"horizon"`
	Series  []SalesSeries `json:"series"`
}

// ProductForecast matches components.schemas.ProductForecast in docs/api/openapi.ml.yaml.
type ProductForecast struct {
	ProductID      int64     `json:"product_id"`
	Values         []float64 `json:"values"`
	Method         string    `json:"method"`
	LimitedHistory bool      `json:"limited_history"`
}

// ForecastResponse matches components.schemas.ForecastResponse in docs/api/openapi.ml.yaml.
type ForecastResponse struct {
	ModelVersion string            `json:"model_version"`
	Forecasts    []ProductForecast `json:"forecasts"`
}

// HealthResponse matches components.schemas.Health in docs/api/openapi.ml.yaml.
type HealthResponse struct {
	Status string            `json:"status"`
	Models map[string]string `json:"models"`
}

// Client is the interface used by notes and forecast services to call the internal ML service.
type Client interface {
	Extract(ctx context.Context, text string) (ExtractResponse, error)
	Forecast(ctx context.Context, req ForecastRequest) (ForecastResponse, error)
	Health(ctx context.Context) (HealthResponse, error)
}

// ErrUnavailable indicates the ML service timed out, could not be reached, or returned 5xx.
// Unwrap returns a 503 *httpx.APIError so handlers automatically respond with 503 (TC9).
type ErrUnavailable struct {
	Operation string
	Status    int
	Cause     error
}

func (e *ErrUnavailable) Error() string {
	if e.Cause != nil {
		return fmt.Sprintf("mlclient %s unavailable (status=%d): %v", e.Operation, e.Status, e.Cause)
	}
	return fmt.Sprintf("mlclient %s unavailable (status=%d)", e.Operation, e.Status)
}

func (e *ErrUnavailable) Unwrap() error {
	return httpx.ServiceUnavailable(
		"ml_unavailable",
		"Note extraction is temporarily unavailable. You can enter the details manually.",
	)
}

// ErrUnauthorized indicates the shared X-Internal-Key was rejected (401/403).
type ErrUnauthorized struct {
	Status int
}

func (e *ErrUnauthorized) Error() string {
	return fmt.Sprintf("mlclient unauthorized (status=%d)", e.Status)
}

// ErrInvalidRequest indicates the ML service rejected the payload with 400/422.
type ErrInvalidRequest struct {
	Status int
	Body   string
}

func (e *ErrInvalidRequest) Error() string {
	return fmt.Sprintf("mlclient invalid request (status=%d): %s", e.Status, e.Body)
}
