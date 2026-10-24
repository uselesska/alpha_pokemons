"""Validate the published batch without re-running the million-row calculations."""
import argparse
import json
from pathlib import Path

import pandas as pd

from contracts import validate, LLM_SCHEMA
from integration import llm_context
from pipeline import COMPANIES, PAYMENTS, LINKS, sha256, validate_profile, write_json


def verify(root, data):
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    for name in [COMPANIES, PAYMENTS, LINKS]:
        assert sha256(data / name) == manifest['inputs'][name]['sha256'], f'Input changed: {name}'
    profiles = [json.loads(line) for line in (root / 'company_profiles.jsonl').read_text(encoding='utf-8').splitlines()]
    safe_file = root / 'llm_contexts.jsonl'
    delivered_contexts = [json.loads(line) for line in safe_file.read_text(encoding='utf-8').splitlines()] if safe_file.exists() else None
    assert len(profiles) == len(manifest['target_ids']) == 115
    assert sorted(p['company_id'] for p in profiles) == manifest['target_ids']
    registry = pd.read_csv(root / 'company_registry.csv', keep_default_na=False)
    assert sorted(registry.company_id) == manifest['target_ids']
    assert registry.CL_TYPE.value_counts().to_dict() == {'CLIENT': 102, 'PROSPECT': 7, 'CLOSE_CLIENT': 6}
    raw_companies = pd.read_csv(data / COMPANIES, sep=';', dtype=str, keep_default_na=False)
    edge_types = {key: str for key in ['PAYER', 'BENEFICIARY', 'category', 'payer_division', 'beneficiary_division']}
    edges = pd.read_csv(root / 'payment_graph_all_categories.csv.gz', keep_default_na=False, dtype=edge_types)
    eda = json.loads((root / 'eda/eda.json').read_text(encoding='utf-8'))
    assert int(edges.PAY_AMT.sum()) == eda['graph']['source_amount_total']
    assert int(edges.PAY_CNT.sum()) == eda['graph']['source_count_total']
    assert int(edges.source_rows.sum()) == manifest['inputs'][PAYMENTS]['rows']
    assert not edges.duplicated(['PAYER', 'BENEFICIARY']).any()
    external = pd.read_csv(root / 'payment_graph_external.csv.gz', keep_default_na=False, dtype=edge_types)
    pd.testing.assert_frame_equal(external.reset_index(drop=True), edges[edges.category.eq('external_confirmed')].reset_index(drop=True))
    for p in profiles:
        validate(p)
        validate_profile(p)
        uid = p['company_id']
        assert p == json.loads((root / 'profiles' / (uid + '.json')).read_text(encoding='utf-8'))
        for key, evidence in p['provenance']['raw'].items():
            assert evidence['column'] == key
            assert evidence['sha256'] == manifest['inputs'][COMPANIES]['sha256']
            assert p['raw'][key] == raw_companies.iloc[evidence['source_row'] - 2][key]
        for direction, col, counterparty in [('outgoing', 'PAYER', 'BENEFICIARY'), ('incoming', 'BENEFICIARY', 'PAYER')]:
            subset = edges[edges[col].eq(uid)]
            direction_profile = p['derived']['payments'][direction]
            for category, metrics in direction_profile['categories'].items():
                part = subset[subset.category.eq(category)]
                assert int(part.PAY_AMT.sum()) == metrics['amount']
                assert int(part.PAY_CNT.sum()) == metrics['count']
                assert len(part) == metrics['edges']
            peers = pd.read_csv(root / direction_profile['all_counterparties_file'], keep_default_na=False)
            assert int(peers.amount.sum()) == direction_profile['external_denominators']['amount']
            observed_peers = pd.read_csv(root / direction_profile['all_observed_nonself_counterparties_file'], keep_default_na=False)
            assert int(observed_peers.PAY_AMT.sum()) == int(subset.loc[subset.PAYER.ne(subset.BENEFICIARY), 'PAY_AMT'].sum())
        safe = llm_context(p)
        validate(safe, LLM_SCHEMA)
        assert 'person_ids' not in safe['derived']['person_links']
        assert all('shared_person_ids' not in peer for peer in safe['derived']['person_links']['company_peers'])
    if delivered_contexts is not None:
        assert delivered_contexts == [llm_context(p) for p in profiles]
    report = {'status': 'passed', 'profiles': len(profiles), 'checks': ['input SHA256', 'cohort and registry', 'JSON/JSONL equality', 'published schema', 'category conservation', 'global amount/count/source rows', 'unique directed pairs', 'strict external graph equality', 'all per-company edges and counterparties', 'person data excluded from LLM context'], 'limitations': ['No production services or Postgres executed', 'No official unit or period confirmation', 'Not a general JSON Schema conformance suite']}
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--results', default='results')
    parser.add_argument('--data-dir', default='data')
    parser.add_argument('--report')
    args = parser.parse_args()
    result = verify(Path(args.results), Path(args.data_dir))
    if args.report:
        write_json(args.report, result)
    print(json.dumps(result, ensure_ascii=False))
