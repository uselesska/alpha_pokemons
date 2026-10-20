// Package auth — пользователь запроса: компания и роль. Главное правило безопасности: company_id и роль
// берутся только из токена и дальше передаются явно; ни параметры, ни текст запроса их не подменяют.
package auth

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"slices"
	"strings"
)

// Roles — роли из contracts/schemas/insight.schema.json (Role).
var Roles = []string{"owner", "ceo", "cfo", "chief_accountant", "treasurer"}

// ValidRole — есть ли такая роль в контракте.
func ValidRole(role string) bool { return slices.Contains(Roles, role) }

// Viewer — кто делает запрос.
type Viewer struct {
	UserID    string
	CompanyID string
	Role      string
}

// ErrUnauthorized — токена нет или он не принят.
var ErrUnauthorized = errors.New("unauthorized")

// Authenticator достаёт пользователя из запроса.
type Authenticator interface {
	Authenticate(r *http.Request) (Viewer, error)
}

type ctxKey struct{}

// WithViewer кладёт пользователя в контекст запроса.
func WithViewer(ctx context.Context, v Viewer) context.Context {
	return context.WithValue(ctx, ctxKey{}, v)
}

// FromContext — пользователь запроса; ok=false — запрос не прошёл авторизацию.
func FromContext(ctx context.Context) (Viewer, bool) {
	v, ok := ctx.Value(ctxKey{}).(Viewer)
	return v, ok
}

// DemoTokens — вход для mock-режима, пока нет POST /auth/login. Без заголовка Authorization — пользователь
// по умолчанию; «Bearer demo:<company_id>:<role>» — любой демо-клиент из фикстур. Когда появится JWT,
// фронт поменяет только значение токена: компания и роль и сейчас приходят из него.
type DemoTokens struct {
	Default Viewer
	Known   func(companyID string) bool // есть ли компания в фикстурах; nil — любая
}

func (d DemoTokens) Authenticate(r *http.Request) (Viewer, error) {
	header := r.Header.Get("Authorization")
	if header == "" {
		return d.Default, nil
	}
	token, ok := strings.CutPrefix(header, "Bearer ")
	if !ok {
		return Viewer{}, fmt.Errorf("%w: ожидается заголовок Authorization: Bearer <токен>", ErrUnauthorized)
	}
	parts := strings.Split(strings.TrimSpace(token), ":")
	if len(parts) != 3 || parts[0] != "demo" {
		return Viewer{}, fmt.Errorf("%w: в mock-режиме токен вида demo:<company_id>:<role>", ErrUnauthorized)
	}
	v := Viewer{UserID: "demo:" + parts[1] + ":" + parts[2], CompanyID: parts[1], Role: parts[2]}
	if !ValidRole(v.Role) {
		return Viewer{}, fmt.Errorf("%w: неизвестная роль %q, есть %s", ErrUnauthorized, v.Role, strings.Join(Roles, ", "))
	}
	if d.Known != nil && !d.Known(v.CompanyID) {
		return Viewer{}, fmt.Errorf("%w: компании %s нет в фикстурах", ErrUnauthorized, v.CompanyID)
	}
	return v, nil
}
