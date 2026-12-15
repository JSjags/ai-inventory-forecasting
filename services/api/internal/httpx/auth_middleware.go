package httpx

import (
	"context"
	"log/slog"
	"net/http"
	"strings"
	"time"
)

type ctxKey int

const (
	ctxKeyUserID ctxKey = iota + 1
	ctxKeyShopID
)

// WithIdentity attaches authenticated userID and shopID to ctx.
func WithIdentity(ctx context.Context, userID, shopID int64) context.Context {
	ctx = context.WithValue(ctx, ctxKeyUserID, userID)
	return context.WithValue(ctx, ctxKeyShopID, shopID)
}

// UserIDFromContext returns the authenticated user ID from ctx.
func UserIDFromContext(ctx context.Context) (int64, bool) {
	v, ok := ctx.Value(ctxKeyUserID).(int64)
	return v, ok && v > 0
}

// ShopIDFromContext returns the authenticated tenant shop ID from ctx (SECURITY.md S5).
func ShopIDFromContext(ctx context.Context) (int64, bool) {
	v, ok := ctx.Value(ctxKeyShopID).(int64)
	return v, ok && v > 0
}

// TokenParser verifies an access JWT and returns (userID, shopID).
type TokenParser func(token string, now time.Time) (userID int64, shopID int64, err error)

// RequireAuth verifies the Bearer JWT (with 30s leeway in parseFn) and injects shopID/userID
// into the request context. Missing, altered, or expired tokens receive 401 (TC12, S2).
func RequireAuth(parse TokenParser, now func() time.Time, logger *slog.Logger) func(http.Handler) http.Handler {
	if now == nil {
		now = time.Now
	}
	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			hdr := strings.TrimSpace(r.Header.Get("Authorization"))
			if hdr == "" {
				WriteError(w, logger, Unauthorized("missing_token", "Authentication required."))
				return
			}
			parts := strings.SplitN(hdr, " ", 2)
			if len(parts) != 2 || !strings.EqualFold(parts[0], "Bearer") || strings.TrimSpace(parts[1]) == "" {
				WriteError(w, logger, Unauthorized("invalid_token", "Authentication required."))
				return
			}
			userID, shopID, err := parse(strings.TrimSpace(parts[1]), now())
			if err != nil {
				WriteError(w, logger, Unauthorized("invalid_token", "Session expired or invalid token."))
				return
			}
			next.ServeHTTP(w, r.WithContext(WithIdentity(r.Context(), userID, shopID)))
		})
	}
}
