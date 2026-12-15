package auth

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"fmt"
	"strconv"
	"time"

	"github.com/golang-jwt/jwt/v5"
)

const (
	// RefreshCookieName is the HTTP-only cookie storing the opaque refresh token (SECURITY.md S3).
	RefreshCookieName = "refresh_token"
	// RefreshCookiePath scopes the refresh cookie exclusively to auth endpoints.
	RefreshCookiePath = "/api/v1/auth"
	// JWTLeeway allows 30s clock skew per SECURITY.md section 4.
	JWTLeeway = 30 * time.Second
)

// AccessClaims carries the authenticated user and shop identifiers (SECURITY.md S2).
type AccessClaims struct {
	ShopID int64 `json:"shop_id"`
	jwt.RegisteredClaims
}

// SignAccessToken mints an HS256 JWT valid for ttl from now (assumption A5: 15 min).
func SignAccessToken(secret []byte, userID, shopID int64, now time.Time, ttl time.Duration) (string, error) {
	claims := AccessClaims{
		ShopID: shopID,
		RegisteredClaims: jwt.RegisteredClaims{
			Subject:   strconv.FormatInt(userID, 10),
			IssuedAt:  jwt.NewNumericDate(now),
			ExpiresAt: jwt.NewNumericDate(now.Add(ttl)),
		},
	}
	tok := jwt.NewWithClaims(jwt.SigningMethodHS256, claims)
	signed, err := tok.SignedString(secret)
	if err != nil {
		return "", fmt.Errorf("sign access token: %w", err)
	}
	return signed, nil
}

// ParseAccessToken validates an HS256 JWT signature and expiry with 30s leeway.
func ParseAccessToken(secret []byte, tokenStr string, now time.Time) (userID int64, shopID int64, err error) {
	claims := &AccessClaims{}
	parsed, err := jwt.ParseWithClaims(
		tokenStr,
		claims,
		func(t *jwt.Token) (any, error) {
			if t.Method != jwt.SigningMethodHS256 {
				return nil, fmt.Errorf("unexpected signing method %v", t.Header["alg"])
			}
			return secret, nil
		},
		jwt.WithLeeway(JWTLeeway),
		jwt.WithTimeFunc(func() time.Time { return now }),
		jwt.WithValidMethods([]string{jwt.SigningMethodHS256.Alg()}),
	)
	if err != nil || !parsed.Valid {
		return 0, 0, fmt.Errorf("invalid access token: %w", err)
	}
	uid, err := strconv.ParseInt(claims.Subject, 10, 64)
	if err != nil || uid <= 0 || claims.ShopID <= 0 {
		return 0, 0, fmt.Errorf("invalid token claims")
	}
	return uid, claims.ShopID, nil
}

// GenerateOpaqueRefreshToken returns a 256-bit base64url token and its SHA-256 hash (SECURITY.md S3).
func GenerateOpaqueRefreshToken() (raw string, hash []byte, err error) {
	buf := make([]byte, 32)
	if _, err = rand.Read(buf); err != nil {
		return "", nil, fmt.Errorf("generate refresh token: %w", err)
	}
	raw = base64.RawURLEncoding.EncodeToString(buf)
	sum := sha256.Sum256([]byte(raw))
	return raw, sum[:], nil
}

// HashRefreshToken hashes an incoming opaque refresh token with SHA-256.
func HashRefreshToken(raw string) []byte {
	sum := sha256.Sum256([]byte(raw))
	return sum[:]
}
