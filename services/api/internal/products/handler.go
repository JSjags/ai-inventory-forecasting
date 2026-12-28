package products

import (
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"strconv"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/go-chi/chi/v5"
)

// Handler maps HTTP requests to the products Service without embedding business logic.
type Handler struct {
	svc    *Service
	logger *slog.Logger
}

// NewHandler creates an HTTP handler for /api/v1/products routes.
func NewHandler(svc *Service, logger *slog.Logger) *Handler {
	return &Handler{svc: svc, logger: logger}
}

// List handles GET /api/v1/products.
func (h *Handler) List(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	list, err := h.svc.List(r.Context(), shopID)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusOK, list)
}

// Create handles POST /api/v1/products.
func (h *Handler) Create(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	var req CreateInput
	if err := httpx.DecodeJSON(r, &req); err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	created, err := h.svc.Create(r.Context(), shopID, req)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusCreated, created)
}

// Update handles PATCH /api/v1/products/{id}.
func (h *Handler) Update(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	idStr := chi.URLParam(r, "id")
	productID, err := strconv.ParseInt(idStr, 10, 64)
	if err != nil || productID <= 0 {
		httpx.WriteError(w, h.logger, httpx.BadRequest("invalid_id", "Product id must be a positive integer.", nil))
		return
	}

	defer func() { _ = r.Body.Close() }()
	rawBytes, err := io.ReadAll(io.LimitReader(r.Body, 1<<20))
	if err != nil {
		httpx.WriteError(w, h.logger, httpx.BadRequest("invalid_json", "Could not read request body.", nil))
		return
	}
	var rawMap map[string]json.RawMessage
	if err := json.Unmarshal(rawBytes, &rawMap); err != nil {
		httpx.WriteError(w, h.logger, httpx.BadRequest("invalid_json", "Request body must be valid JSON.", nil))
		return
	}
	var req UpdateInput
	if err := json.Unmarshal(rawBytes, &req); err != nil {
		httpx.WriteError(w, h.logger, httpx.BadRequest("invalid_json", "Request body fields are invalid.", nil))
		return
	}
	_, req.HasPurchaseUnit = rawMap["purchase_unit"]
	_, req.HasExpectedWeeklySales = rawMap["expected_weekly_sales"]

	updated, err := h.svc.Update(r.Context(), shopID, productID, req)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusOK, updated)
}
