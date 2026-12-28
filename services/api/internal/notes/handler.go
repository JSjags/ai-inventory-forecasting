package notes

import (
	"log/slog"
	"net/http"
	"strconv"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/go-chi/chi/v5"
)

// Handler maps HTTP requests for /api/v1/notes and /api/v1/notes/{id}/confirm to Service.
type Handler struct {
	svc    *Service
	logger *slog.Logger
}

// NewHandler constructs a notes HTTP handler.
func NewHandler(svc *Service, logger *slog.Logger) *Handler {
	return &Handler{svc: svc, logger: logger}
}

// Submit handles POST /api/v1/notes.
func (h *Handler) Submit(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	var req SubmitInput
	if err := httpx.DecodeJSON(r, &req); err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	draft, err := h.svc.Submit(r.Context(), shopID, req)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusOK, draft)
}

// List handles GET /api/v1/notes?status=&limit=.
func (h *Handler) List(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	limit := int32(50)
	if rawLimit := r.URL.Query().Get("limit"); rawLimit != "" {
		parsed, err := strconv.ParseInt(rawLimit, 10, 32)
		if err != nil || parsed < 1 || parsed > 100 {
			httpx.WriteError(w, h.logger, httpx.BadRequest("invalid_limit", "limit must be between 1 and 100.", map[string]any{"field": "limit"}))
			return
		}
		limit = int32(parsed)
	}
	status := r.URL.Query().Get("status")
	list, err := h.svc.List(r.Context(), shopID, status, limit)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusOK, list)
}

// Confirm handles POST /api/v1/notes/{id}/confirm.
func (h *Handler) Confirm(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	idStr := chi.URLParam(r, "id")
	noteID, err := strconv.ParseInt(idStr, 10, 64)
	if err != nil || noteID <= 0 {
		httpx.WriteError(w, h.logger, httpx.BadRequest("invalid_id", "Note id must be a positive integer.", nil))
		return
	}
	var req ConfirmInput
	if err := httpx.DecodeJSON(r, &req); err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	res, err := h.svc.Confirm(r.Context(), shopID, noteID, req)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusOK, res)
}

// Discard handles DELETE /api/v1/notes/{id}.
func (h *Handler) Discard(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	idStr := chi.URLParam(r, "id")
	noteID, err := strconv.ParseInt(idStr, 10, 64)
	if err != nil || noteID <= 0 {
		httpx.WriteError(w, h.logger, httpx.BadRequest("invalid_id", "Note id must be a positive integer.", nil))
		return
	}
	if err := h.svc.Discard(r.Context(), shopID, noteID); err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}
