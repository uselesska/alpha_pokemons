package auth

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"net/http"
	"strings"
	"time"
)

const (
	CompanyUser = "company_user"
	GroupUser   = "group_user"
	Admin       = "admin"
)

type User struct {
	Viewer
	PasswordHash string
	Active       bool
}

// Repository хранит пользователей и хеши сессий. Отсутствующий пользователь/сессия — ErrUnauthorized.
type Repository interface {
	FindUser(ctx context.Context, login string) (User, error)
	CreateSession(ctx context.Context, userID, tokenHash string, expiresAt time.Time) error
	FindSession(ctx context.Context, tokenHash string, now time.Time) (Viewer, error)
	DeleteSession(ctx context.Context, tokenHash string) error
}

type Session struct {
	AccessToken string    `json:"access_token"`
	TokenType   string    `json:"token_type"`
	ExpiresAt   time.Time `json:"expires_at"`
}

type Service struct {
	repo Repository
	ttl  time.Duration
	now  func() time.Time
}

func NewService(repo Repository, ttl time.Duration) *Service {
	return &Service{repo: repo, ttl: ttl, now: time.Now}
}

func (s *Service) Login(ctx context.Context, login, password string) (Session, error) {
	u, err := s.repo.FindUser(ctx, login)
	if errors.Is(err, ErrUnauthorized) {
		// Неизвестный логин проходит такую же дорогую проверку, как неверный пароль.
		checkPassword(password, "pbkdf2-sha256$600000$AAAAAAAAAAAAAAAAAAAAAA$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
		return Session{}, ErrUnauthorized
	}
	if err != nil {
		return Session{}, err
	}
	valid := checkPassword(password, u.PasswordHash)
	if !valid || !u.Active {
		return Session{}, ErrUnauthorized
	}
	raw := make([]byte, 32)
	if _, err := rand.Read(raw); err != nil {
		return Session{}, err
	}
	session := Session{
		AccessToken: base64.RawURLEncoding.EncodeToString(raw),
		TokenType:   "Bearer", ExpiresAt: s.now().UTC().Add(s.ttl),
	}
	if err := s.repo.CreateSession(ctx, u.UserID, tokenHash(session.AccessToken), session.ExpiresAt); err != nil {
		return Session{}, err
	}
	return session, nil
}

func (s *Service) Authenticate(r *http.Request) (Viewer, error) {
	token, err := bearerToken(r)
	if err != nil {
		return Viewer{}, err
	}
	hash := tokenHash(token)
	v, err := s.repo.FindSession(r.Context(), hash, s.now())
	if err != nil {
		return Viewer{}, err
	}
	v.SessionID = hash
	return v, nil
}

func (s *Service) Logout(ctx context.Context, r *http.Request) error {
	token, err := bearerToken(r)
	if err != nil {
		return err
	}
	return s.repo.DeleteSession(ctx, tokenHash(token))
}

func bearerToken(r *http.Request) (string, error) {
	parts := strings.Fields(r.Header.Get("Authorization"))
	if len(parts) != 2 || !strings.EqualFold(parts[0], "Bearer") || len(parts[1]) != 43 {
		return "", ErrUnauthorized
	}
	raw, err := base64.RawURLEncoding.DecodeString(parts[1])
	if err != nil || len(raw) != 32 {
		return "", ErrUnauthorized
	}
	return parts[1], nil
}

func tokenHash(token string) string {
	hash := sha256.Sum256([]byte(token))
	return hex.EncodeToString(hash[:])
}
