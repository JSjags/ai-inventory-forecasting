package dashboard

import (
	"log/slog"
	"net/http"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
)

// Handler serves GET /api/v1/dashboard.
type Handler struct {
	svc    *Service
	logger *slog.Logger
}

// NewHandler creates a dashboard HTTP handler.
func NewHandler(svc *Service, logger *slog.Logger) *Handler {
	return &Handler{svc: svc, logger: logger}
}

// Get handles GET /api/v1/dashboard.
func (h *Handler) Get(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	res, err := h.svc.Get(r.Context(), shopID)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusOK, res)
}
