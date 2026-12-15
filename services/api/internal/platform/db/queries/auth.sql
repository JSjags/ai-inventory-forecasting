-- Auth, refresh tokens, login lockout, and shop settings queries (epic E02, FR1, NFR4, TR5).

-- name: CreateUser :one
INSERT INTO users (name, phone, email, password_hash, preferred_language)
VALUES ($1, $2, $3, $4, $5)
RETURNING user_id, name, phone, email, password_hash, preferred_language, created_at;

-- name: CreateShop :one
INSERT INTO shops (user_id, name)
VALUES ($1, $2)
RETURNING shop_id, user_id, name, location, restock_interval_days, service_level, timezone;

-- name: FindUserAndShopByIdentifier :one
SELECT
    u.user_id,
    u.name,
    u.phone,
    u.email,
    u.password_hash,
    u.preferred_language,
    s.shop_id
FROM users u
JOIN shops s ON s.user_id = u.user_id
WHERE (u.phone IS NOT NULL AND lower(u.phone) = lower($1))
   OR (u.email IS NOT NULL AND lower(u.email) = lower($1))
LIMIT 1;

-- name: FindShopByUserID :one
SELECT shop_id, user_id, name, location, restock_interval_days, service_level, timezone
FROM shops
WHERE user_id = $1;

-- name: InsertRefreshToken :exec
INSERT INTO refresh_tokens (token_id, user_id, token_hash, expires_at)
VALUES ($1, $2, $3, $4);

-- name: GetRefreshTokenByHashForUpdate :one
SELECT token_id, user_id, token_hash, created_at, expires_at, revoked_at
FROM refresh_tokens
WHERE token_hash = $1
FOR UPDATE;

-- name: RevokeRefreshTokenByID :exec
UPDATE refresh_tokens
SET revoked_at = $2
WHERE token_id = $1
  AND revoked_at IS NULL;

-- name: RevokeRefreshTokenByHash :exec
UPDATE refresh_tokens
SET revoked_at = $2
WHERE token_hash = $1
  AND revoked_at IS NULL;

-- name: RevokeAllUserRefreshTokens :exec
UPDATE refresh_tokens
SET revoked_at = $2
WHERE user_id = $1
  AND revoked_at IS NULL;

-- name: InsertLoginAttempt :exec
INSERT INTO login_attempts (identifier, succeeded, attempted_at)
VALUES ($1, $2, $3);

-- name: ListRecentFailedLoginAttempts :many
SELECT attempt_id, attempted_at
FROM login_attempts
WHERE identifier = $1
  AND succeeded = false
  AND attempted_at >= $2
ORDER BY attempted_at DESC;

-- name: UpdateShopSettings :one
UPDATE shops
SET restock_interval_days = COALESCE(sqlc.narg(restock_interval_days), restock_interval_days),
    service_level = COALESCE(sqlc.narg(service_level), service_level)
WHERE shop_id = sqlc.arg(shop_id)
RETURNING shop_id, user_id, name, location, restock_interval_days, service_level, timezone;
