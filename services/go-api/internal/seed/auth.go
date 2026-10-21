package seed

import (
	"context"
	"fmt"

	"github.com/jackc/pgx/v5"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
)

// DemoUsers — только явный запуск seed -demo-users. Пароль не хранится в исходниках и не печатается.
// Повторный запуск сохраняет существующие пароли, права и привязки пользователей.
func DemoUsers(ctx context.Context, conn *pgx.Conn, password string) error {
	if len(password) < 12 || len(password) > 1024 {
		return fmt.Errorf("DEMO_AUTH_PASSWORD: задайте тестовый пароль от 12 до 1024 байт")
	}
	tx, err := conn.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	accounts := []struct{ login, company, role string }{
		{"demo_cfo_1", "U_9000001", "cfo"},
		{"demo_owner_1", "U_9000001", "owner"},
		{"demo_treasurer_1", "U_9000001", "treasurer"},
		{"demo_cfo_2", "U_9000002", "cfo"},
		{"demo_cfo_3", "U_9000003", "cfo"},
		{"demo_admin", "", ""},
	}
	for _, a := range accounts {
		hash, err := auth.HashPassword(password)
		if err != nil {
			return err
		}
		access := auth.CompanyUser
		if a.company == "" {
			access = auth.Admin
		}
		_, err = tx.Exec(ctx, `INSERT INTO users (id, login, password_hash, access_role, company_id, business_role)
			VALUES ($1, $2, $3, $4, nullif($5, ''), nullif($6, '')) ON CONFLICT (login) DO NOTHING`,
			"usr_"+a.login, a.login, hash, access, a.company, a.role)
		if err != nil {
			return err
		}
	}
	return tx.Commit(ctx)
}
