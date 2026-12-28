package mlclient

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

// Options configures an HTTPClient talking to the internal FastAPI ML service (E08-S1, A10).
type Options struct {
	BaseURL         string
	InternalAPIKey  string
	ExtractTimeout  time.Duration // A10: default 5s
	ForecastTimeout time.Duration // A10: default 120s
	RetryWait       time.Duration // default 150ms
	HTTPClient      *http.Client
}

// HTTPClient is a resilient REST client for the internal FastAPI ML service.
type HTTPClient struct {
	baseURL         string
	apiKey          string
	extractTimeout  time.Duration
	forecastTimeout time.Duration
	retryWait       time.Duration
	httpClient      *http.Client
}

// NewHTTPClient creates an HTTPClient with thesis A10 timeout defaults.
func NewHTTPClient(opts Options) *HTTPClient {
	extractTimeout := opts.ExtractTimeout
	if extractTimeout <= 0 {
		extractTimeout = 5 * time.Second
	}
	forecastTimeout := opts.ForecastTimeout
	if forecastTimeout <= 0 {
		forecastTimeout = 120 * time.Second
	}
	retryWait := opts.RetryWait
	if retryWait <= 0 {
		retryWait = 150 * time.Millisecond
	}
	hc := opts.HTTPClient
	if hc == nil {
		hc = &http.Client{}
	}
	return &HTTPClient{
		baseURL:         strings.TrimRight(strings.TrimSpace(opts.BaseURL), "/"),
		apiKey:          opts.InternalAPIKey,
		extractTimeout:  extractTimeout,
		forecastTimeout: forecastTimeout,
		retryWait:       retryWait,
		httpClient:      hc,
	}
}

// Extract calls POST /extract with a 5 s timeout (A10) and one retry after RetryWait on
// transport errors or 5xx responses (E08-S1, TR4, TC9).
func (c *HTTPClient) Extract(ctx context.Context, text string) (ExtractResponse, error) {
	var out ExtractResponse
	err := c.postWithRetry(ctx, "extract", "/extract", ExtractRequest{Text: text}, &out, c.extractTimeout)
	return out, err
}

// Forecast calls POST /forecast with ForecastTimeout and one retry on transport/5xx errors.
func (c *HTTPClient) Forecast(ctx context.Context, req ForecastRequest) (ForecastResponse, error) {
	var out ForecastResponse
	err := c.postWithRetry(ctx, "forecast", "/forecast", req, &out, c.forecastTimeout)
	return out, err
}

// Health calls GET /health without an internal key.
func (c *HTTPClient) Health(ctx context.Context) (HealthResponse, error) {
	reqCtx, cancel := context.WithTimeout(ctx, c.extractTimeout)
	defer cancel()

	req, err := http.NewRequestWithContext(reqCtx, http.MethodGet, c.baseURL+"/health", nil)
	if err != nil {
		return HealthResponse{}, err
	}
	resp, err := c.httpClient.Do(req)
	if err != nil {
		return HealthResponse{}, &ErrUnavailable{Operation: "health", Cause: err}
	}
	defer func() { _ = resp.Body.Close() }()

	if resp.StatusCode != http.StatusOK {
		return HealthResponse{}, &ErrUnavailable{Operation: "health", Status: resp.StatusCode}
	}
	var out HealthResponse
	if err := json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&out); err != nil {
		return HealthResponse{}, fmt.Errorf("decode ml health: %w", err)
	}
	return out, nil
}

func (c *HTTPClient) postWithRetry(
	ctx context.Context,
	op, path string,
	payload any,
	dst any,
	attemptTimeout time.Duration,
) error {
	bodyBytes, err := json.Marshal(payload)
	if err != nil {
		return fmt.Errorf("marshal %s payload: %w", op, err)
	}

	var lastErr error
	for attempt := range 2 {
		if attempt > 0 {
			timer := time.NewTimer(c.retryWait)
			select {
			case <-ctx.Done():
				timer.Stop()
				return &ErrUnavailable{Operation: op, Cause: ctx.Err()}
			case <-timer.C:
			}
		}

		reqErr := c.doPostOnce(ctx, op, path, bodyBytes, dst, attemptTimeout)
		if reqErr == nil {
			return nil
		}
		lastErr = reqErr

		// Only retry on transient ErrUnavailable (5xx, timeout, connection failure).
		var unavail *ErrUnavailable
		if !errors.As(reqErr, &unavail) {
			return reqErr
		}
		if ctx.Err() != nil {
			return reqErr
		}
	}
	return lastErr
}

func (c *HTTPClient) doPostOnce(
	ctx context.Context,
	op, path string,
	bodyBytes []byte,
	dst any,
	timeout time.Duration,
) error {
	attemptCtx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()

	req, err := http.NewRequestWithContext(attemptCtx, http.MethodPost, c.baseURL+path, bytes.NewReader(bodyBytes))
	if err != nil {
		return fmt.Errorf("build %s request: %w", op, err)
	}
	req.Header.Set("Content-Type", "application/json")
	if c.apiKey != "" {
		req.Header.Set("X-Internal-Key", c.apiKey)
	}

	resp, err := c.httpClient.Do(req)
	if err != nil {
		return &ErrUnavailable{Operation: op, Cause: err}
	}
	defer func() { _ = resp.Body.Close() }()

	raw, readErr := io.ReadAll(io.LimitReader(resp.Body, 4<<20))
	if readErr != nil {
		return &ErrUnavailable{Operation: op, Status: resp.StatusCode, Cause: readErr}
	}

	switch resp.StatusCode {
	case http.StatusOK:
		if err := json.Unmarshal(raw, dst); err != nil {
			return &ErrUnavailable{Operation: op, Status: resp.StatusCode, Cause: fmt.Errorf("decode response: %w", err)}
		}
		return nil
	case http.StatusUnauthorized, http.StatusForbidden:
		return &ErrUnauthorized{Status: resp.StatusCode}
	case http.StatusBadRequest, http.StatusUnprocessableEntity:
		return &ErrInvalidRequest{Status: resp.StatusCode, Body: strings.TrimSpace(string(raw))}
	default:
		return &ErrUnavailable{Operation: op, Status: resp.StatusCode}
	}
}
