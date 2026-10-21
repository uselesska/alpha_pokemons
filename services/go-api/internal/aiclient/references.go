package aiclient

import (
	"encoding/json"
	"fmt"
)

// checkReferences — ссылочная целостность карточки, которую JSON Schema выразить не может: каждый source_id
// утверждения есть в sources, каждый feature_ref — в relevance.matched_features, id не повторяются.
// То же правило, что Insight._check_references в py-ai: Go не показывает вывод со ссылкой в никуда.
func checkReferences(raw json.RawMessage) error {
	type claim struct {
		SourceIDs   []string `json:"source_ids"`
		FeatureRefs []string `json:"feature_refs"`
	}
	var card struct {
		Event struct {
			Facts []claim `json:"facts"`
		} `json:"event"`
		Relevance struct {
			MatchedFeatures []struct {
				Ref string `json:"ref"`
			} `json:"matched_features"`
		} `json:"relevance"`
		WhyItMatters  []claim `json:"why_it_matters"`
		Risks         []claim `json:"risks"`
		Opportunities []claim `json:"opportunities"`
		Actions       []claim `json:"actions"`
		BankView      []claim `json:"bank_view"`
		Sources       []struct {
			ID string `json:"id"`
		} `json:"sources"`
	}
	if err := json.Unmarshal(raw, &card); err != nil {
		return err
	}
	sources, features := map[string]bool{}, map[string]bool{}
	for _, s := range card.Sources {
		if sources[s.ID] {
			return fmt.Errorf("source %s повторяется", s.ID)
		}
		sources[s.ID] = true
	}
	for _, f := range card.Relevance.MatchedFeatures {
		if features[f.Ref] {
			return fmt.Errorf("feature %s повторяется", f.Ref)
		}
		features[f.Ref] = true
	}
	for _, block := range [][]claim{card.Event.Facts, card.WhyItMatters, card.Risks, card.Opportunities, card.Actions, card.BankView} {
		for _, c := range block {
			for _, id := range c.SourceIDs {
				if !sources[id] {
					return fmt.Errorf("source_id %s без записи в sources", id)
				}
			}
			for _, ref := range c.FeatureRefs {
				if !features[ref] {
					return fmt.Errorf("feature_ref %s без записи в matched_features", ref)
				}
			}
		}
	}
	return nil
}
