package restock

import (
	"log/slog"
	"net/http"
	"strconv"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/go-chi/chi/v5"
)

// Handler maps HTTP requests for /api/v1/recommendations/{id} to Service (FR10, E10-S2).
type Handler struct {
	svc    *Service
	logger *slog.Logger
}

// NewHandler creates a restock HTTP handler.
func NewHandler(svc *Service, logger *slog.Logger) *Handler {
	return &Handler{svc: svc, logger: logger}
}

// Update handles PATCH /api/v1/recommendations/{id}.
func (h *Handler) Update(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	idStr := chi.URLParam(r, "id")
	recID, err := strconv.ParseInt(idStr, 10, 64)
	if err != nil || recID <= 0 {
		httpx.WriteError(w, h.logger, httpx.BadRequest("invalid_id", "Recommendation id must be a positive integer.", nil))
		return
	}
	var req UpdateInput
	if err := httpx.DecodeJSON(r, &req); err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	updated, err := h.svc.UpdateStatus(r.Context(), shopID, recID, req)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusOK, updated)
}
