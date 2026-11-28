package httpapi

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

func TestGroupRoleRejectsOrdinaryAndDemoAccounts(t *testing.T) {
	for _, viewer := range []auth.Viewer{
		{UserID: "user", AccessRole: auth.CompanyUser, Role: "cfo"},
		{UserID: "admin", AccessRole: auth.Admin, Role: "cfo"},
		{UserID: "demo", AccessRole: auth.GroupUser, Role: "cfo", Demo: true},
		{UserID: "invalid", AccessRole: auth.GroupUser, Role: ""},
	} {
		d := Deps{Auth: fixedAuth{viewer: viewer}}
		req := httptest.NewRequest("GET", "/group", nil)
		w := httptest.NewRecorder()
		d.groupOnly(func(http.ResponseWriter, *http.Request) { t.Fatal("handler accepted " + viewer.UserID) }).ServeHTTP(w, req)
		if w.Code != http.StatusForbidden {
			t.Fatalf("%s: %d", viewer.UserID, w.Code)
		}
	}
}

func TestGroupBriefRequiresMatchingRoleAndCompanies(t *testing.T) {
	companies := []groupCompany{{ID: "U_102920"}, {ID: "U_212846"}}
	brief := roleBrief("group_133117_sb", "ceo", companies)
	if len(brief) != 3 || len(brief[0].Companies) != 2 {
		t.Fatalf("expected three group stories with one shared story, got %+v", brief)
	}
	if roleBrief("group_133117_sb", "cfo", companies) != nil ||
		roleBrief("group_133117_sb", "ceo", companies[:1]) != nil ||
		roleBrief("group_133117_sb", "ceo", []groupCompany{{ID: "U_102920"}, {ID: "U_46045"}}) != nil {
		t.Fatal("brief exposed with a different role or a different set of companies")
	}
}

func TestGroupAccountsPostgres(t *testing.T) {
	db := testdb.New(t, "0002_company_data.up.sql", "0003_auth.up.sql", "0004_analyses.up.sql",
		"0005_news.up.sql", "0006_agent.up.sql", "0007_audit.up.sql", "0009_recommendations.up.sql",
		"0012_news_and_chat.up.sql", "0013_bank_source_details.up.sql", "0014_bank_excerpt_review.up.sql",
		"0019_group_accounts.up.sql")
	ctx := context.Background()
	_, err := db.Exec(ctx, `INSERT INTO companies(synthetic_u,group_id,mainokved_name)
	    VALUES ('U_9000001','a','first'),('U_9000002','a','second'),('U_9000003','a','ungranted');
	  INSERT INTO users(id,login,password_hash,access_role,business_role) VALUES ('leader','leader','x','group_user','cfo');
	  INSERT INTO group_accounts VALUES ('leader','a','Demo');
	  INSERT INTO group_account_companies VALUES ('leader','U_9000001'),('leader','U_9000002');`)
	if err != nil {
		t.Fatal(err)
	}
	cards := loadFixtureCards(t)
	base := cards["ins_u9000001_key_rate"]
	for _, fixture := range []struct{ id, company, role string }{
		{"ins_group_one", "U_9000001", "cfo"}, {"ins_group_two", "U_9000002", "cfo"},
		{"ins_group_other_role", "U_9000002", "ceo"}, {"ins_group_ungranted", "U_9000003", "cfo"},
	} {
		putCard(t, db, withCard(base, map[string]any{"id": fixture.id, "company_id": fixture.company, "role": fixture.role}), nil)
	}
	st := storage.Insights{DB: db}
	handler := NewRouter(Deps{DB: db, Insights: st, Traces: st, Auth: fixedAuth{viewer: auth.Viewer{UserID: "leader", AccessRole: auth.GroupUser, Role: "cfo"}}})
	get := func(path string, expected int) *httptest.ResponseRecorder {
		t.Helper()
		rec := httptest.NewRecorder()
		handler.ServeHTTP(rec, httptest.NewRequest("GET", path, nil))
		if rec.Code != expected {
			t.Fatalf("%s: got %d want %d (%s)", path, rec.Code, expected, rec.Body.String())
		}
		return rec
	}
	rec := get("/group", http.StatusOK)
	var overview struct {
		Companies []groupCompany
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &overview); err != nil || len(overview.Companies) != 2 {
		t.Fatalf("overview (%v): %s", err, rec.Body)
	}
	get("/feed", http.StatusForbidden)
	feed := get("/group/companies/U_9000002/feed", http.StatusOK)
	if page := decodeFeed(t, response{body: feed.Body.Bytes()}); page.Total != 1 || len(page.Items) != 1 || page.Items[0].ID != "ins_group_two" {
		t.Fatalf("group feed leaked or missed insights: %+v", page)
	}
	get("/group/companies/U_9000003/feed", http.StatusNotFound)
	get("/group/companies/U_9000002/insights/ins_group_two", http.StatusOK)
	get("/group/companies/U_9000002/insights/ins_group_two?role=ceo", http.StatusForbidden)
	get("/group/companies/U_9000002/insights/ins_group_other_role", http.StatusNotFound)
	get("/group/companies/U_9000002/insights/ins_group_ungranted", http.StatusNotFound)
	get("/group/companies/U_9000003/insights/ins_group_ungranted/trace", http.StatusNotFound)
	if _, err = db.Exec(ctx, "UPDATE companies SET group_id='b' WHERE synthetic_u='U_9000002'"); err != nil {
		t.Fatal(err)
	}
	get("/group/companies/U_9000002/insights/ins_group_two", http.StatusNotFound)
}
