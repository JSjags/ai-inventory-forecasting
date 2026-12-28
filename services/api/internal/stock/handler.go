package stock

import (
	"log/slog"
	"net/http"
	"strconv"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
)

// Handler maps HTTP requests for /api/v1/stock-adjustments and /api/v1/transactions to Service.
type Handler struct {
	svc    *Service
	logger *slog.Logger
}

// NewHandler creates an HTTP handler for stock adjustment and transaction routes.
func NewHandler(svc *Service, logger *slog.Logger) *Handler {
	return &Handler{svc: svc, logger: logger}
}

// CreateAdjustment handles POST /api/v1/stock-adjustments.
func (h *Handler) CreateAdjustment(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	var req AdjustmentInput
	if err := httpx.DecodeJSON(r, &req); err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	updated, err := h.svc.CreateAdjustment(r.Context(), shopID, req)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusCreated, updated)
}

// ListTransactions handles GET /api/v1/transactions?limit=&before=.
func (h *Handler) ListTransactions(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}

	limit := int32(50)
	if rawLimit := r.URL.Query().Get("limit"); rawLimit != "" {
		parsed, err := strconv.ParseInt(rawLimit, 10, 32)
		if err != nil || parsed < 1 || parsed > 200 {
			httpx.WriteError(w, h.logger, httpx.BadRequest("invalid_limit", "limit must be an integer between 1 and 200.", map[string]any{"field": "limit"}))
			return
		}
		limit = int32(parsed)
	}

	var before *time.Time
	if rawBefore := r.URL.Query().Get("before"); rawBefore != "" {
		parsed, err := time.Parse("2006-01-02", rawBefore)
		if err != nil {
			httpx.WriteError(w, h.logger, httpx.BadRequest("invalid_before", "before must be a date in YYYY-MM-DD format.", map[string]any{"field": "before"}))
			return
		}
		before = &parsed
	}

	list, err := h.svc.ListTransactions(r.Context(), shopID, limit, before)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusOK, list)
}
