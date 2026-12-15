package auth

import (
	"log/slog"
	"net/http"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
)

// AuthResponse matches components.schemas.AuthResponse in docs/api/openapi.api.yaml.
type AuthResponse struct {
	AccessToken string `json:"access_token"`
	ExpiresIn   int    `json:"expires_in"`
}

// Handler translates HTTP requests to Service calls and manages the HTTP-only refresh cookie.
type Handler struct {
	svc    *Service
	logger *slog.Logger
}

// NewHandler creates an HTTP handler for /api/v1/auth endpoints.
func NewHandler(svc *Service, logger *slog.Logger) *Handler {
	return &Handler{svc: svc, logger: logger}
}

// Register handles POST /api/v1/auth/register.
func (h *Handler) Register(w http.ResponseWriter, r *http.Request) {
	var req RegisterInput
	if err := httpx.DecodeJSON(r, &req); err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	res, err := h.svc.Register(r.Context(), req)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	setRefreshCookie(w, res.RefreshToken, int(res.RefreshTTL.Seconds()))
	httpx.WriteJSON(w, http.StatusCreated, AuthResponse{
		AccessToken: res.AccessToken,
		ExpiresIn:   res.ExpiresIn,
	})
}

// Login handles POST /api/v1/auth/login.
func (h *Handler) Login(w http.ResponseWriter, r *http.Request) {
	var req LoginInput
	if err := httpx.DecodeJSON(r, &req); err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	res, err := h.svc.Login(r.Context(), req)
	if err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	setRefreshCookie(w, res.RefreshToken, int(res.RefreshTTL.Seconds()))
	httpx.WriteJSON(w, http.StatusOK, AuthResponse{
		AccessToken: res.AccessToken,
		ExpiresIn:   res.ExpiresIn,
	})
}

// Refresh handles POST /api/v1/auth/refresh.
func (h *Handler) Refresh(w http.ResponseWriter, r *http.Request) {
	cookie, err := r.Cookie(RefreshCookieName)
	if err != nil || cookie.Value == "" {
		httpx.WriteError(w, h.logger, httpx.Unauthorized("missing_refresh_token", "Session expired. Please log in again."))
		return
	}
	res, err := h.svc.Refresh(r.Context(), cookie.Value)
	if err != nil {
		clearRefreshCookie(w)
		httpx.WriteError(w, h.logger, err)
		return
	}
	setRefreshCookie(w, res.RefreshToken, int(res.RefreshTTL.Seconds()))
	httpx.WriteJSON(w, http.StatusOK, AuthResponse{
		AccessToken: res.AccessToken,
		ExpiresIn:   res.ExpiresIn,
	})
}

// Logout handles POST /api/v1/auth/logout.
func (h *Handler) Logout(w http.ResponseWriter, r *http.Request) {
	var raw string
	if cookie, err := r.Cookie(RefreshCookieName); err == nil {
		raw = cookie.Value
	}
	if err := h.svc.Logout(r.Context(), raw); err != nil {
		httpx.WriteError(w, h.logger, err)
		return
	}
	clearRefreshCookie(w)
	w.WriteHeader(http.StatusNoContent)
}

func setRefreshCookie(w http.ResponseWriter, value string, maxAgeSeconds int) {
	http.SetCookie(w, &http.Cookie{
		Name:     RefreshCookieName,
		Value:    value,
		Path:     RefreshCookiePath,
		MaxAge:   maxAgeSeconds,
		HttpOnly: true,
		Secure:   true,
		SameSite: http.SameSiteLaxMode,
	})
}

func clearRefreshCookie(w http.ResponseWriter) {
	http.SetCookie(w, &http.Cookie{
		Name:     RefreshCookieName,
		Value:    "",
		Path:     RefreshCookiePath,
		MaxAge:   -1,
		HttpOnly: true,
		Secure:   true,
		SameSite: http.SameSiteLaxMode,
	})
}
