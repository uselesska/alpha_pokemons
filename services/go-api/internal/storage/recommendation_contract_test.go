package storage

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/santhosh-tekuri/jsonschema/v6"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mlinput"
)

func TestRecommendationInputMatchesSharedSchema(t *testing.T) {
	compiler := jsonschema.NewCompiler()
	compiler.AssertFormat()
	for _, name := range []string{"news-fulltext.schema.json", "recommendation-input.schema.json"} {
		raw, err := os.ReadFile(filepath.Join("..", "..", "..", "..", "contracts", "schemas", name))
		if err != nil {
			t.Fatal(err)
		}
		doc, err := jsonschema.UnmarshalJSON(bytes.NewReader(raw))
		if err != nil {
			t.Fatal(err)
		}
		if err := compiler.AddResource("https://radar.local/"+name, doc); err != nil {
			t.Fatal(err)
		}
	}
	schema, err := compiler.Compile("https://radar.local/recommendation-input.schema.json")
	if err != nil {
		t.Fatal(err)
	}
	n := mlinput.News{SchemaVersion: "news-fulltext/1", ID: "test_0123456789ab", SourceID: "test", URL: "https://example.com/news", Title: strings.Repeat("я", 2500), Body: strings.Repeat("Полный текст\n", 20000), PublishedAt: time.Now().UTC(), TextOrigin: "article"}
	news, err := n.JSON()
	if err != nil {
		t.Fatal(err)
	}
	input := RecommendationInput{SchemaVersion: "recommendation-input/1", JobID: 1, CompanyID: "U_1", Role: "cfo", PipelineVersion: "v1", NewsInputVersionID: 1, CompanyProfileVersionID: 1, ProfileSchemaVersion: "ml-profile/1", News: news, CompanyProfile: json.RawMessage(`{"company_id":"U_1"}`)}
	raw, err := json.Marshal(input)
	if err != nil {
		t.Fatal(err)
	}
	doc, err := jsonschema.UnmarshalJSON(bytes.NewReader(raw))
	if err != nil {
		t.Fatal(err)
	}
	if err := schema.Validate(doc); err != nil {
		t.Fatal(err)
	}
	delete(doc.(map[string]any), "role")
	if err := schema.Validate(doc); err == nil {
		t.Fatal("role-free job accepted")
	}
}
