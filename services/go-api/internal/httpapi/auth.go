package httpapi

import (
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"strings"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
)

func (d Deps) login(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	r.Body = http.MaxBytesReader(w, r.Body, 8192)
	var req struct {
		Login    string `json:"login"`
		Password string `json:"password"`
	}
	dec := json.NewDecoder(r.Body)
	dec.DisallowUnknownFields()
	if err := dec.Decode(&req); err != nil {
		var sizeErr *http.MaxBytesError
		if errors.As(err, &sizeErr) {
			writeProblem(w, http.StatusRequestEntityTooLarge, "body_too_large", "тело запроса слишком большое")
		} else {
			writeProblem(w, http.StatusBadRequest, "invalid_request", "ожидается JSON с login и password")
		}
		return
	}
	if err := dec.Decode(new(any)); err != io.EOF {
		var sizeErr *http.MaxBytesError
		if errors.As(err, &sizeErr) {
			writeProblem(w, http.StatusRequestEntityTooLarge, "body_too_large", "тело запроса слишком большое")
		} else {
			writeProblem(w, http.StatusBadRequest, "invalid_request", "ожидается один JSON-объект")
		}
		return
	}
	req.Login = strings.TrimSpace(req.Login)
	if req.Login == "" || len(req.Login) > 128 || req.Password == "" || len(req.Password) > 1024 {
		writeProblem(w, http.StatusBadRequest, "invalid_request", "нужны login (до 128 байт) и password (до 1024 байт)")
		return
	}
	session, err := d.Sessions.Login(r.Context(), req.Login, req.Password)
	switch {
	case errors.Is(err, auth.ErrUnauthorized):
		writeProblem(w, http.StatusUnauthorized, "invalid_credentials", "неверный логин или пароль")
	case err != nil:
		internalError(w, r, err)
	default:
		writeJSON(w, http.StatusOK, session)
	}
}

func (d Deps) logout(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	if err := d.Sessions.Logout(r.Context(), r); err != nil {
		internalError(w, r, err)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

func (d Deps) me(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	v := mustViewer(r)
	var company, role *string
	if v.CompanyID != "" {
		company = &v.CompanyID
	}
	if v.Role != "" {
		role = &v.Role
	}
	writeJSON(w, http.StatusOK, struct {
		UserID       string  `json:"user_id"`
		CompanyID    *string `json:"company_id"`
		BusinessRole *string `json:"business_role"`
		AccessRole   string  `json:"access_role"`
	}{v.UserID, company, role, v.AccessRole})
}
