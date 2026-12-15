package auth

import (
	"context"
	"errors"
	"fmt"
	"net/http"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgtype"
	"github.com/shopspring/decimal"
)

// ShopResponse matches components.schemas.Shop in docs/api/openapi.api.yaml.
type ShopResponse struct {
	ShopID              int64   `json:"shop_id"`
	Name                string  `json:"name"`
	Location            *string `json:"location"`
	RestockIntervalDays int32   `json:"restock_interval_days"`
	ServiceLevel        float64 `json:"service_level"`
}

// ShopUpdateInput matches components.schemas.ShopUpdate in docs/api/openapi.api.yaml.
type ShopUpdateInput struct {
	RestockIntervalDays *int32           `json:"restock_interval_days,omitempty"`
	ServiceLevel        *decimal.Decimal `json:"service_level,omitempty"`
}

var allowedServiceLevels = map[string]string{
	"0.900": "0.900",
	"0.950": "0.950",
	"0.975": "0.975",
	"0.990": "0.990",
}

// GetShop returns the authenticated trader's shop settings (E02-S4, SECURITY.md S5).
func (s *Service) GetShop(ctx context.Context, shopID int64) (ShopResponse, error) {
	shop, err := s.store.Queries().GetShopByID(ctx, shopID)
	if err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return ShopResponse{}, httpx.NotFound("shop_not_found", "Shop not found.")
		}
		return ShopResponse{}, fmt.Errorf("get shop: %w", err)
	}
	return toShopResponse(shop)
}

// UpdateShop validates and updates restock_interval_days (1-60) and service_level
// ({0.90, 0.95, 0.975, 0.99}) for shopID (E02-S4, thesis 3.6.3).
func (s *Service) UpdateShop(ctx context.Context, shopID int64, in ShopUpdateInput) (ShopResponse, error) {
	if in.RestockIntervalDays == nil && in.ServiceLevel == nil {
		return ShopResponse{}, httpx.Unprocessable("empty_update", "Provide restock_interval_days or service_level.", nil)
	}

	var interval pgtype.Int4
	if in.RestockIntervalDays != nil {
		v := *in.RestockIntervalDays
		if v < 1 || v > 60 {
			return ShopResponse{}, httpx.Unprocessable(
				"invalid_restock_interval",
				"Restock interval must be between 1 and 60 days.",
				map[string]any{"field": "restock_interval_days"},
			)
		}
		interval = pgtype.Int4{Int32: v, Valid: true}
	}

	var svcLevel pgtype.Numeric
	if in.ServiceLevel != nil {
		canonical, ok := allowedServiceLevels[in.ServiceLevel.StringFixed(3)]
		if !ok {
			return ShopResponse{}, httpx.Unprocessable(
				"invalid_service_level",
				"Service level must be one of 0.90, 0.95, 0.975, or 0.99.",
				map[string]any{"field": "service_level"},
			)
		}
		if err := svcLevel.Scan(canonical); err != nil {
			return ShopResponse{}, fmt.Errorf("encode service level: %w", err)
		}
	}

	var updated sqlc.Shop
	if err := s.store.WithTx(ctx, shopID, func(txCtx context.Context, _ pgx.Tx, q *sqlc.Queries, sid int64) error {
		var updErr error
		updated, updErr = q.UpdateShopSettings(txCtx, sqlc.UpdateShopSettingsParams{
			RestockIntervalDays: interval,
			ServiceLevel:        svcLevel,
			ShopID:              sid,
		})
		return updErr
	}); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return ShopResponse{}, httpx.NotFound("shop_not_found", "Shop not found.")
		}
		return ShopResponse{}, fmt.Errorf("update shop settings: %w", err)
	}

	return toShopResponse(updated)
}

// GetShop handles GET /api/v1/shop.
func (h *Handler) GetShop(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	shop, err := h.svc.GetShop(r.Context(), shopID)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusOK, shop)
}

// UpdateShop handles PATCH /api/v1/shop.
func (h *Handler) UpdateShop(w http.ResponseWriter, r *http.Request) {
	shopID, ok := httpx.ShopIDFromContext(r.Context())
	if !ok {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_token", "Authentication required."))
		return
	}
	var req ShopUpdateInput
	if err := httpx.DecodeJSON(r, &req); err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	shop, err := h.svc.UpdateShop(r.Context(), shopID, req)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	httpx.WriteJSON(w, http.StatusOK, shop)
}

func toShopResponse(s sqlc.Shop) (ShopResponse, error) {
	f8, err := s.ServiceLevel.Float64Value()
	if err != nil || !f8.Valid {
		return ShopResponse{}, fmt.Errorf("decode service level: %w", err)
	}
	var loc *string
	if s.Location.Valid {
		v := s.Location.String
		loc = &v
	}
	return ShopResponse{
		ShopID:              s.ShopID,
		Name:                s.Name,
		Location:            loc,
		RestockIntervalDays: s.RestockIntervalDays,
		ServiceLevel:        f8.Float64,
	}, nil
}
