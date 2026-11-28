// Command group-demo provisions the two explicitly scoped RADAR demo accounts.
package main

import (
	"context"
	"flag"
	"fmt"
	"log"
	"os"

	"github.com/jackc/pgx/v5"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
)

type account struct {
	login, role, group, label, password string
	companies                           []string
}

func provision(ctx context.Context, tx pgx.Tx, a account) error {
	var matches int
	err := tx.QueryRow(ctx, `SELECT count(*) FROM companies WHERE group_id=$1 AND synthetic_u=ANY($2)`, a.group, a.companies).Scan(&matches)
	if err != nil || matches != len(a.companies) {
		return fmt.Errorf("missing group memberships for %s", a.login)
	}
	hash, err := auth.HashPassword(a.password)
	if err != nil {
		return fmt.Errorf("invalid password for %s", a.login)
	}
	id := "usr_" + a.login
	created, err := tx.Exec(ctx, `INSERT INTO users(id,login,password_hash,access_role,business_role)
		VALUES($1,$2,$3,'group_user',$4) ON CONFLICT (login) DO NOTHING`, id, a.login, hash, a.role)
	if err != nil {
		return err
	}
	if created.RowsAffected() == 1 {
		if _, err = tx.Exec(ctx, `INSERT INTO group_accounts(user_id,group_id,label) VALUES($1,$2,$3)`, id, a.group, a.label); err != nil {
			return err
		}
		for _, company := range a.companies {
			if _, err = tx.Exec(ctx, `INSERT INTO group_account_companies(user_id,company_id) VALUES($1,$2)`, id, company); err != nil {
				return err
			}
		}
		return nil
	}
	var exact bool
	err = tx.QueryRow(ctx, `SELECT EXISTS (
		SELECT 1 FROM users u JOIN group_accounts a ON a.user_id=u.id
		WHERE u.id=$1 AND u.login=$2 AND u.access_role='group_user' AND u.business_role=$3 AND u.active
		  AND a.group_id=$4 AND a.label=$5
		  AND ARRAY(SELECT m.company_id FROM group_account_companies m WHERE m.user_id=u.id ORDER BY m.company_id)
		     = ARRAY(SELECT unnest($6::text[]) AS company_id ORDER BY company_id))`,
		id, a.login, a.role, a.group, a.label, a.companies).Scan(&exact)
	if err != nil {
		return err
	}
	if !exact {
		return fmt.Errorf("existing account conflicts: %s", a.login)
	}
	return nil
}

func run(ctx context.Context, expectedDB string) error {
	ceo := os.Getenv("RADAR_GROUP_CEO_PASSWORD")
	cfo := os.Getenv("RADAR_GROUP_CFO_PASSWORD")
	if expectedDB == "" || len(ceo) < 12 || len(cfo) < 12 || ceo == cfo {
		return fmt.Errorf("set -database and distinct RADAR_GROUP_CEO_PASSWORD / RADAR_GROUP_CFO_PASSWORD (min 12 bytes)")
	}
	conn, err := pgx.Connect(ctx, os.Getenv("DATABASE_URL"))
	if err != nil {
		return fmt.Errorf("database connection failed")
	}
	defer conn.Close(ctx)
	var name string
	if err = conn.QueryRow(ctx, "SELECT current_database()").Scan(&name); err != nil || name != expectedDB {
		return fmt.Errorf("database does not match -database")
	}
	tx, err := conn.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	for _, a := range []account{
		{"radar_group_133117_ceo", "ceo", "group_133117_sb", "Оптовая группа", ceo, []string{"U_102920", "U_212846"}},
		{"radar_group_134460_cfo", "cfo", "group_134460_sb", "Дистрибьюторы напитков", cfo, []string{"U_1465", "U_46045"}},
	} {
		if err = provision(ctx, tx, a); err != nil {
			return err
		}
	}
	return tx.Commit(ctx)
}

func main() {
	database := flag.String("database", "", "expected PostgreSQL database")
	flag.Parse()
	if err := run(context.Background(), *database); err != nil {
		log.Fatal(err)
	}
	fmt.Println("Ready: radar_group_133117_ceo, radar_group_134460_cfo")
}
