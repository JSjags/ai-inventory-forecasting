package httpx

import (
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
)

// ErrorBody matches the uniform error contract in docs/api/openapi.api.yaml and thesis 3.4.11.
type ErrorBody struct {
	Code    string         `json:"code"`
	Message string         `json:"message"`
	Details map[string]any `json:"details,omitempty"`
}

// ErrorEnvelope wraps ErrorBody under the top-level "error" key.
type ErrorEnvelope struct {
	Error ErrorBody `json:"error"`
}

// APIError is a domain error mapped cleanly to an HTTP status code without leaking internals.
type APIError struct {
	Status  int
	Code    string
	Message string
	Details map[string]any
	Cause   error
}

func (e *APIError) Error() string {
	if e.Cause != nil {
		return e.Code + ": " + e.Message + ": " + e.Cause.Error()
	}
	return e.Code + ": " + e.Message
}

func (e *APIError) Unwrap() error {
	return e.Cause
}

// Constructors for every status code in thesis Section 3.4.11 (400/401/403/404/409/422/503).
func BadRequest(code, message string, details map[string]any) *APIError {
	return &APIError{Status: http.StatusBadRequest, Code: code, Message: message, Details: details}
}

func Unauthorized(code, message string) *APIError {
	return &APIError{Status: http.StatusUnauthorized, Code: code, Message: message}
}

func Forbidden(code, message string) *APIError {
	return &APIError{Status: http.StatusForbidden, Code: code, Message: message}
}

func NotFound(code, message string) *APIError {
	return &APIError{Status: http.StatusNotFound, Code: code, Message: message}
}

func Conflict(code, message string) *APIError {
	return &APIError{Status: http.StatusConflict, Code: code, Message: message}
}

func Unprocessable(code, message string, details map[string]any) *APIError {
	return &APIError{Status: http.StatusUnprocessableEntity, Code: code, Message: message, Details: details}
}

func ServiceUnavailable(code, message string) *APIError {
	return &APIError{Status: http.StatusServiceUnavailable, Code: code, Message: message}
}

// WriteJSON writes a JSON payload with the given HTTP status code.
func WriteJSON(w http.ResponseWriter, status int, payload any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(payload)
}

// WriteError maps domain errors to the uniform ErrorEnvelope without leaking SQL or stack traces (S9).
func WriteError(w http.ResponseWriter, logger *slog.Logger, err error) {
	var apiErr *APIError
	if errors.As(err, &apiErr) {
		WriteJSON(w, apiErr.Status, ErrorEnvelope{
			Error: ErrorBody{
				Code:    apiErr.Code,
				Message: apiErr.Message,
				Details: apiErr.Details,
			},
		})
		return
	}

	if logger != nil {
		logger.Error("unexpected server error", "err", err)
	}
	WriteJSON(w, http.StatusInternalServerError, ErrorEnvelope{
		Error: ErrorBody{
			Code:    "internal_error",
			Message: "Something went wrong. Please try again.",
		},
	})
}

// DecodeJSON strictly decodes a JSON request body (capped at 1 MiB) into dst.
func DecodeJSON(r *http.Request, dst any) error {
	defer func() { _ = r.Body.Close() }()
	dec := json.NewDecoder(io.LimitReader(r.Body, 1<<20))
	dec.DisallowUnknownFields()
	if err := dec.Decode(dst); err != nil {
		return BadRequest("invalid_json", "Request body must be valid JSON.", nil)
	}
	if err := dec.Decode(&struct{}{}); err != io.EOF {
		return BadRequest("invalid_json", "Request body must contain a single JSON object.", nil)
	}
	return nil
}
