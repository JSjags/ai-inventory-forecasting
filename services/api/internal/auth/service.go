package auth

import (
	"context"
	"errors"
	"fmt"
	"net/mail"
	"strings"
	"time"

	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/httpx"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/config"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db"
	"github.com/JSjags/ai-inventory-forecasting/services/api/internal/platform/db/sqlc"
	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgtype"
	"golang.org/x/crypto/bcrypt"
)

const genericAuthFailureMsg = "Invalid phone/email or password."

// RegisterInput matches RegisterRequest in docs/api/openapi.api.yaml.
type RegisterInput struct {
	Name              string  `json:"name"`
	Phone             *string `json:"phone,omitempty"`
	Email             *string `json:"email,omitempty"`
	Password          string  `json:"password"`
	ShopName          string  `json:"shop_name"`
	PreferredLanguage string  `json:"preferred_language,omitempty"`
}

// LoginInput matches LoginRequest in docs/api/openapi.api.yaml.
type LoginInput struct {
	Identifier string `json:"identifier"`
	Password   string `json:"password"`
}

// AuthResult contains the JSON AuthResponse fields and the raw refresh token for the HTTP-only cookie.
type AuthResult struct {
	AccessToken  string
	ExpiresIn    int
	RefreshToken string
	RefreshTTL   time.Duration
}

// Service implements trader registration, login, token rotation, logout, and lockout.
type Service struct {
	store *db.Store
	cfg   config.Config
	now   func() time.Time
}

// NewService constructs an auth Service using the supplied store and configuration.
func NewService(store *db.Store, cfg config.Config) *Service {
	return &Service{
		store: store,
		cfg:   cfg,
		now:   time.Now,
	}
}

// WithClock overrides the clock for deterministic testing (.agents/rules/testing.md).
func (s *Service) WithClock(now func() time.Time) *Service {
	s.now = now
	return s
}

// Register creates a trader account and shop in one DB transaction (E02-S1, FR1).
func (s *Service) Register(ctx context.Context, in RegisterInput) (AuthResult, error) {
	name := strings.TrimSpace(in.Name)
	shopName := strings.TrimSpace(in.ShopName)
	phone := normalizeOpt(in.Phone)
	email := normalizeOpt(in.Email)
	if email != "" {
		email = strings.ToLower(email)
		if _, err := mail.ParseAddress(email); err != nil {
			return AuthResult{}, httpx.Unprocessable("invalid_email", "Please provide a valid email address.", nil)
		}
	}
	if name == "" || shopName == "" {
		return AuthResult{}, httpx.Unprocessable("validation_error", "Name and shop name are required.", nil)
	}
	if phone == "" && email == "" {
		return AuthResult{}, httpx.Unprocessable("contact_required", "Provide a phone number or an email address.", nil)
	}
	if len(in.Password) < 8 {
		return AuthResult{}, httpx.Unprocessable("weak_password", "Password must be at least 8 characters.", nil)
	}
	lang := strings.TrimSpace(in.PreferredLanguage)
	if lang == "" {
		lang = "en"
	}
	if lang != "en" && lang != "pcm" {
		return AuthResult{}, httpx.Unprocessable("invalid_language", "Preferred language must be 'en' or 'pcm'.", nil)
	}

	hashBytes, err := bcrypt.GenerateFromPassword([]byte(in.Password), s.cfg.BcryptCost)
	if err != nil {
		return AuthResult{}, fmt.Errorf("hash password: %w", err)
	}

	rawRefresh, refreshHash, err := GenerateOpaqueRefreshToken()
	if err != nil {
		return AuthResult{}, err
	}
	tokenUUID := uuid.New()
	now := s.now()

	tx, err := s.store.Pool().BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.ReadCommitted})
	if err != nil {
		return AuthResult{}, fmt.Errorf("begin register tx: %w", err)
	}
	defer func() { _ = tx.Rollback(ctx) }()

	q := sqlc.New(tx)
	user, err := q.CreateUser(ctx, sqlc.CreateUserParams{
		Name:              name,
		Phone:             toPGText(phone),
		Email:             toPGText(email),
		PasswordHash:      string(hashBytes),
		PreferredLanguage: lang,
	})
	if err != nil {
		if isUniqueViolation(err) {
			return AuthResult{}, httpx.Conflict("account_exists", "An account with that phone or email already exists.")
		}
		return AuthResult{}, fmt.Errorf("create user: %w", err)
	}

	shop, err := q.CreateShop(ctx, sqlc.CreateShopParams{
		UserID: user.UserID,
		Name:   shopName,
	})
	if err != nil {
		return AuthResult{}, fmt.Errorf("create shop: %w", err)
	}

	if err := q.InsertRefreshToken(ctx, sqlc.InsertRefreshTokenParams{
		TokenID:   pgtype.UUID{Bytes: tokenUUID, Valid: true},
		UserID:    user.UserID,
		TokenHash: refreshHash,
		ExpiresAt: pgtype.Timestamptz{Time: now.Add(s.cfg.RefreshTokenTTL), Valid: true},
	}); err != nil {
		return AuthResult{}, fmt.Errorf("insert refresh token: %w", err)
	}

	if err := tx.Commit(ctx); err != nil {
		return AuthResult{}, fmt.Errorf("commit register tx: %w", err)
	}

	accessToken, err := SignAccessToken([]byte(s.cfg.JWTSecret), user.UserID, shop.ShopID, now, s.cfg.AccessTokenTTL)
	if err != nil {
		return AuthResult{}, err
	}

	return AuthResult{
		AccessToken:  accessToken,
		ExpiresIn:    int(s.cfg.AccessTokenTTL.Seconds()),
		RefreshToken: rawRefresh,
		RefreshTTL:   s.cfg.RefreshTokenTTL,
	}, nil
}

// Login verifies credentials, enforces account lockout (E02-S2, TC11, A7), and issues
// a 15-min JWT + 30-day opaque refresh token.
func (s *Service) Login(ctx context.Context, in LoginInput) (AuthResult, error) {
	identifier := strings.ToLower(strings.TrimSpace(in.Identifier))
	if identifier == "" || in.Password == "" {
		return AuthResult{}, httpx.Unauthorized("invalid_credentials", genericAuthFailureMsg)
	}

	now := s.now()
	blocked, err := s.isLockedOut(ctx, identifier, now)
	if err != nil {
		return AuthResult{}, err
	}
	if blocked {
		// Record the blocked attempt without revealing lockout vs bad credentials (TC11, S4).
		return AuthResult{}, httpx.Unauthorized("invalid_credentials", genericAuthFailureMsg)
	}

	row, err := s.store.Queries().FindUserAndShopByIdentifier(ctx, identifier)
	if err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			if recErr := s.recordAttempt(ctx, identifier, false, now); recErr != nil {
				return AuthResult{}, recErr
			}
			return AuthResult{}, httpx.Unauthorized("invalid_credentials", genericAuthFailureMsg)
		}
		return AuthResult{}, fmt.Errorf("lookup user: %w", err)
	}

	if err := bcrypt.CompareHashAndPassword([]byte(row.PasswordHash), []byte(in.Password)); err != nil {
		if recErr := s.recordAttempt(ctx, identifier, false, now); recErr != nil {
			return AuthResult{}, recErr
		}
		return AuthResult{}, httpx.Unauthorized("invalid_credentials", genericAuthFailureMsg)
	}

	// Successful login is recorded for audit but never resets prior failures in the window (E02-S2).
	if err := s.recordAttempt(ctx, identifier, true, now); err != nil {
		return AuthResult{}, err
	}

	rawRefresh, refreshHash, err := GenerateOpaqueRefreshToken()
	if err != nil {
		return AuthResult{}, err
	}
	tokenUUID := uuid.New()

	if err := s.store.Queries().InsertRefreshToken(ctx, sqlc.InsertRefreshTokenParams{
		TokenID:   pgtype.UUID{Bytes: tokenUUID, Valid: true},
		UserID:    row.UserID,
		TokenHash: refreshHash,
		ExpiresAt: pgtype.Timestamptz{Time: now.Add(s.cfg.RefreshTokenTTL), Valid: true},
	}); err != nil {
		return AuthResult{}, fmt.Errorf("store refresh token: %w", err)
	}

	accessToken, err := SignAccessToken([]byte(s.cfg.JWTSecret), row.UserID, row.ShopID, now, s.cfg.AccessTokenTTL)
	if err != nil {
		return AuthResult{}, err
	}

	return AuthResult{
		AccessToken:  accessToken,
		ExpiresIn:    int(s.cfg.AccessTokenTTL.Seconds()),
		RefreshToken: rawRefresh,
		RefreshTTL:   s.cfg.RefreshTokenTTL,
	}, nil
}

func (s *Service) isLockedOut(ctx context.Context, identifier string, now time.Time) (bool, error) {
	maxFailures := s.cfg.LoginMaxFailures
	if maxFailures <= 0 {
		return false, nil
	}
	lookback := s.cfg.LoginWindow + s.cfg.LoginBlockDuration
	attempts, err := s.store.Queries().ListRecentFailedLoginAttempts(ctx, sqlc.ListRecentFailedLoginAttemptsParams{
		Identifier:  identifier,
		AttemptedAt: pgtype.Timestamptz{Time: now.Add(-lookback), Valid: true},
	})
	if err != nil {
		return false, fmt.Errorf("list login attempts: %w", err)
	}
	if len(attempts) < maxFailures {
		return false, nil
	}
	// Attempts are sorted newest first. Find any burst of maxFailures within LoginWindow
	// whose triggering (newest) attempt is still within LoginBlockDuration of now.
	for i := 0; i <= len(attempts)-maxFailures; i++ {
		newest := attempts[i].AttemptedAt.Time
		if !now.Before(newest.Add(s.cfg.LoginBlockDuration)) {
			break
		}
		oldest := attempts[i+maxFailures-1].AttemptedAt.Time
		if newest.Sub(oldest) <= s.cfg.LoginWindow {
			return true, nil
		}
	}
	return false, nil
}

func (s *Service) recordAttempt(ctx context.Context, identifier string, succeeded bool, now time.Time) error {
	if err := s.store.Queries().InsertLoginAttempt(ctx, sqlc.InsertLoginAttemptParams{
		Identifier:  identifier,
		Succeeded:   succeeded,
		AttemptedAt: pgtype.Timestamptz{Time: now, Valid: true},
	}); err != nil {
		return fmt.Errorf("record login attempt: %w", err)
	}
	return nil
}

// Refresh rotates an active refresh token. Reusing a previously revoked token revokes the entire
// user's refresh-token family (E02-S1, SECURITY.md S3 & section 4).
func (s *Service) Refresh(ctx context.Context, rawRefreshToken string) (AuthResult, error) {
	if strings.TrimSpace(rawRefreshToken) == "" {
		return AuthResult{}, httpx.Unauthorized("invalid_refresh_token", "Session expired. Please log in again.")
	}

	now := s.now()
	incomingHash := HashRefreshToken(rawRefreshToken)

	tx, err := s.store.Pool().BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.ReadCommitted})
	if err != nil {
		return AuthResult{}, fmt.Errorf("begin refresh tx: %w", err)
	}
	defer func() { _ = tx.Rollback(ctx) }()

	q := sqlc.New(tx)
	tok, err := q.GetRefreshTokenByHashForUpdate(ctx, incomingHash)
	if err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return AuthResult{}, httpx.Unauthorized("invalid_refresh_token", "Session expired. Please log in again.")
		}
		return AuthResult{}, fmt.Errorf("lookup refresh token: %w", err)
	}

	// Reuse of an already-revoked refresh token revokes the whole token family.
	if tok.RevokedAt.Valid {
		if err := q.RevokeAllUserRefreshTokens(ctx, sqlc.RevokeAllUserRefreshTokensParams{
			UserID:    tok.UserID,
			RevokedAt: pgtype.Timestamptz{Time: now, Valid: true},
		}); err != nil {
			return AuthResult{}, fmt.Errorf("revoke token family: %w", err)
		}
		if err := tx.Commit(ctx); err != nil {
			return AuthResult{}, fmt.Errorf("commit reuse revocation: %w", err)
		}
		return AuthResult{}, httpx.Unauthorized("token_reuse_detected", "Session expired. Please log in again.")
	}

	if !tok.ExpiresAt.Valid || now.After(tok.ExpiresAt.Time) {
		return AuthResult{}, httpx.Unauthorized("refresh_token_expired", "Session expired. Please log in again.")
	}

	if err := q.RevokeRefreshTokenByID(ctx, sqlc.RevokeRefreshTokenByIDParams{
		TokenID:   tok.TokenID,
		RevokedAt: pgtype.Timestamptz{Time: now, Valid: true},
	}); err != nil {
		return AuthResult{}, fmt.Errorf("revoke rotated token: %w", err)
	}

	shop, err := q.FindShopByUserID(ctx, tok.UserID)
	if err != nil {
		return AuthResult{}, fmt.Errorf("lookup user shop: %w", err)
	}

	newRaw, newHash, err := GenerateOpaqueRefreshToken()
	if err != nil {
		return AuthResult{}, err
	}
	newUUID := uuid.New()
	if err := q.InsertRefreshToken(ctx, sqlc.InsertRefreshTokenParams{
		TokenID:   pgtype.UUID{Bytes: newUUID, Valid: true},
		UserID:    tok.UserID,
		TokenHash: newHash,
		ExpiresAt: pgtype.Timestamptz{Time: now.Add(s.cfg.RefreshTokenTTL), Valid: true},
	}); err != nil {
		return AuthResult{}, fmt.Errorf("insert rotated refresh token: %w", err)
	}

	if err := tx.Commit(ctx); err != nil {
		return AuthResult{}, fmt.Errorf("commit refresh tx: %w", err)
	}

	accessToken, err := SignAccessToken([]byte(s.cfg.JWTSecret), tok.UserID, shop.ShopID, now, s.cfg.AccessTokenTTL)
	if err != nil {
		return AuthResult{}, err
	}

	return AuthResult{
		AccessToken:  accessToken,
		ExpiresIn:    int(s.cfg.AccessTokenTTL.Seconds()),
		RefreshToken: newRaw,
		RefreshTTL:   s.cfg.RefreshTokenTTL,
	}, nil
}

// Logout revokes the presented refresh token if present (E02-S1).
func (s *Service) Logout(ctx context.Context, rawRefreshToken string) error {
	if strings.TrimSpace(rawRefreshToken) == "" {
		return nil
	}
	now := s.now()
	return s.store.Queries().RevokeRefreshTokenByHash(ctx, sqlc.RevokeRefreshTokenByHashParams{
		TokenHash: HashRefreshToken(rawRefreshToken),
		RevokedAt: pgtype.Timestamptz{Time: now, Valid: true},
	})
}

func normalizeOpt(v *string) string {
	if v == nil {
		return ""
	}
	return strings.TrimSpace(*v)
}

func toPGText(s string) pgtype.Text {
	if s == "" {
		return pgtype.Text{Valid: false}
	}
	return pgtype.Text{String: s, Valid: true}
}

func isUniqueViolation(err error) bool {
	var pgErr *pgconn.PgError
	return errors.As(err, &pgErr) && pgErr.Code == "23505"
}
