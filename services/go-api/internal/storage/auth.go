package storage

import (
	"context"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
)

type Auth struct{ DB *pgxpool.Pool }

var _ auth.Repository = Auth{}

func (a Auth) FindUser(ctx context.Context, login string) (auth.User, error) {
	var u auth.User
	err := a.DB.QueryRow(ctx, `SELECT id, coalesce(company_id, ''), coalesce(business_role, ''),
		access_role, password_hash, active FROM users WHERE login = $1`, login).
		Scan(&u.UserID, &u.CompanyID, &u.Role, &u.AccessRole, &u.PasswordHash, &u.Active)
	return u, authError(err)
}

func (a Auth) CreateSession(ctx context.Context, userID, hash string, expiresAt time.Time) error {
	_, err := a.DB.Exec(ctx, `INSERT INTO auth_sessions (token_hash, user_id, expires_at) VALUES ($1, $2, $3)`, hash, userID, expiresAt)
	return err
}

func (a Auth) FindSession(ctx context.Context, hash string, now time.Time) (auth.Viewer, error) {
	var v auth.Viewer
	err := a.DB.QueryRow(ctx, `SELECT u.id, coalesce(u.company_id, ''), coalesce(u.business_role, ''), u.access_role
		FROM auth_sessions s JOIN users u ON u.id = s.user_id
		WHERE s.token_hash = $1 AND s.expires_at > $2 AND u.active`, hash, now).
		Scan(&v.UserID, &v.CompanyID, &v.Role, &v.AccessRole)
	return v, authError(err)
}

func (a Auth) DeleteSession(ctx context.Context, hash string) error {
	_, err := a.DB.Exec(ctx, `DELETE FROM auth_sessions WHERE token_hash = $1`, hash)
	return err
}

func authError(err error) error {
	if errors.Is(err, pgx.ErrNoRows) {
		return auth.ErrUnauthorized
	}
	return err
}
