#!/usr/bin/env python3
"""Build provisional labels for the four observed profile candidates and fixed 64 event refs."""
import json,re
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
ROOT=HERE.parents[2]
profiles_path=ROOT/'ml/company_profiles_v1/results/company_profiles.jsonl'
selected_ids={'U_102920','U_68157','U_49836','U_10529'}
all_profiles={json.loads(x)['company_id']:json.loads(x) for x in profiles_path.read_text().splitlines()}
profiles=[]
for cid in ['U_102920','U_68157','U_49836','U_10529']:
 x=all_profiles[cid]; raw=x['raw']; prov=x['provenance']['raw']
 fields=['MAINOKVED_CODE','MAINOKVED_NAME','CL_PRODUCT_LOA_MARK','FTS_FLAG','FTS_COUNTRY_NAME']
 observed={k:raw.get(k) for k in fields}
 provenance={k:{z:prov[k][z] for z in ['file','sha256','source_row','column']} for k in fields}
 profiles.append({'demo_client_id':cid,'profile_status':'observed_anonymized_profile_candidate','features':{'main_okved_code':observed['MAINOKVED_CODE'],'main_activity':observed['MAINOKVED_NAME'],'loan_product_marker':observed['CL_PRODUCT_LOA_MARK'],'fts_marker':observed['FTS_FLAG'],'fts_country_names':observed['FTS_COUNTRY_NAME'] or None},'provenance':provenance,'interpretation_limits':['Pseudonymous profile ID; no personal names or personal data included.','Loan product marker is a product flag, not a balance, current debt amount, rate type, maturity, or proof of borrowing.','FTS marker/countries do not establish import/export direction, counterparties, activity period, volume, currency, or commercial effect.','Blank/zero markers mean not observed in these fields; they do not prove absence of borrowing or international exposure.']})
(HERE/'observed_demo_clients.json').write_text(json.dumps({'status':'primary preliminary eval clients: 4 selected anonymized observed-profile candidates from company_profiles_v1 (115 rows)','clients':profiles},ensure_ascii=False,indent=2)+'\n')
news=[json.loads(x) for x in (HERE/'news.jsonl').read_text().splitlines()]
labels=[]
for n in news:
 e=n['extracted_event']; subject=(e.get('subject') or '').lower();typ=e['event_type']; mode=e['assertion_status']
 for p in profiles:
  f=p['features'];cid=p['demo_client_id']; reasons=[]
  # A profile signal makes a pair worth monitoring, but not enough to predict a company-specific outcome.
  if typ=='key_rate' and f['loan_product_marker']=='1.0': reasons.append('loan_product_marker')
  if f['fts_marker']=='1.0' and typ in {'currency','sanctions','logistics'}: reasons.append('fts_candidate_trade_or_fx_signal')
  countries=[x.strip().lower() for x in (f['fts_country_names'] or '').split(',') if x.strip()]
  if f['fts_marker']=='1.0' and countries and typ in {'regulation','commodity_prices','consumer_demand'} and any(c in subject for c in countries): reasons.append('fts_country_name_matches_event_subject')
  code=f['main_okved_code'] or ''
  if code.startswith('46.38'):
   if typ=='commodity_prices' and re.search(r'продоволь|продукт|пищ|рыб|зерн|пшениц|картоф|молок|мяс|сельхоз|сахар|икр|сельд|еда',subject): reasons.append('food_wholesale_activity_match')
   if typ=='consumer_demand' and re.search(r'продукт|пищ|рыб|зерн|молок|мяс|магазин|продаж',subject): reasons.append('food_demand_activity_match')
   if typ=='inflation' and re.search(r'росси|потребитель|продоволь|продукт|цен',subject): reasons.append('domestic_inflation_signal_for_food_wholesale')
   if typ=='logistics' and re.search(r'зерн|рыб|продукт|пищ|порт|постав|экспорт',subject): reasons.append('possible_food_supply_or_trade_signal')
  if code.startswith('41.20.9'):
   if typ=='commodity_prices' and re.search(r'топлив|нефт|дизел|сталь|цемент|металл|материал|электр|энерг',subject): reasons.append('possible_construction_input_signal')
   if typ=='consumer_demand' and re.search(r'стро|ремонт|жиль|недвиж|офис|стройматериал',subject): reasons.append('construction_demand_activity_match')
   if typ=='logistics' and re.search(r'строй|порт|груз|перевоз|железнодорож|постав',subject): reasons.append('possible_construction_supply_signal')
   if typ=='regulation' and re.search(r'стро|строй|жиль|земл|недвиж|подряд|капремонт',subject): reasons.append('construction_rule_activity_match')
  # No exposure assumptions are added for pharmacy wholesaling beyond fields above.
  relevant=bool(reasons)
  impact='monitor' if relevant else 'none'
  rationale=('Candidate for monitoring because the listed profile feature(s) overlap this saved event topic: '+', '.join(reasons)+'. The observed fields do not establish the actual transaction, contract, debt terms, or event effect, so direction is unknown.' if relevant else 'No supported overlap between the available profile fields and this event subject/type. Marked not relevant for this preliminary set; this does not prove the company has no unobserved exposure.')
  labels.append({'news_id':n['news_id'],'demo_client_id':cid,'relevant':relevant,'expected_impact':impact,'exposure_features':reasons,'rationale':rationale,'assertion_status':mode,'modality_note':'The source event modality is preserved; proposal/forecast/opinion/uncertain is not treated as completed fact.','label_status':'provisional_agent_label','review_provenance':'rule-assisted author self-review against observed feature limits; not independent or product/domain review','confidence':'low'})
(HERE/'observed_labels.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in labels))
print('actual observed labels:',len(labels),'news',len(news),'clients',len(profiles))
