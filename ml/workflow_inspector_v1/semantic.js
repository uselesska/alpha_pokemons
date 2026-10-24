// Reuses Inspector controls and evidence rendering; opening the page never runs inference.
let semanticRun = null;
let semanticSelected = new Set();
let personalizedFeed = null;
let semanticFeedRequest = 0;
async function refreshSemantic() {
  if (!semanticRun) return;
  const requestNumber = ++semanticFeedRequest;
  const runId = semanticRun.run_id, role = $('semantic-role').value, version = $('semantic-layer').value;
  const query = new URLSearchParams({run_id:runId, role, version});
  const response = await api('/api/semantic/feed?' + query);
  if (requestNumber !== semanticFeedRequest || semanticRun?.run_id !== runId || $('semantic-role').value !== role || $('semantic-layer').value !== version) return;
  personalizedFeed = response;
  renderSemantic();
}
function renderSemantic() {
  if (!semanticRun || !personalizedFeed) return;
  const r = semanticRun, feed = personalizedFeed;
  if (feed.run_id !== r.run_id || feed.role !== $('semantic-role').value || feed.decision_version !== $('semantic-layer').value) return;
  $('semantic-panel').hidden = false;
  $('semantic-status').textContent = `${r.company_id} / ${r.corpus} · ${r.state} · ${r.progress.completed}/${r.progress.total} · cache hits ${r.progress.cache_hits} · ${feed.role} / ${feed.decision_version}`;
  $('semantic-summary').replaceChildren();
  field($('semantic-summary'), 'Охват / без extraction', r.coverage);
  field($('semantic-summary'), 'Baseline / Economic/2 / сохранённая legacy Semantic/1 feed', [r.comparison.baseline.length, r.comparison['economic/2'].length, r.feed.length]);
  field($('semantic-summary'), 'Выбранный слой / разделы', [feed.decision_version, feed.counts]);
  field($('semantic-summary'), 'Экономические темы supported / публикации внутри темы', feed.economic_topics);
  field($('semantic-summary'), 'Проверка применимости одинакова для всех ролей', feed.applicability_fingerprint);
  field($('semantic-summary'), 'Статус', 'AI-assisted, не независимая разметка и не опубликованный Insight. Роль меняет порядок чтения и вопросы, а не достоверность связи.');
  field($('semantic-summary'), 'Настройки', r.settings);
  field($('semantic-summary'), 'Usage / latency / Gateway', r.usage || {attempts:0});
  if (feed.empty_reason) field($('semantic-summary'), 'Почему supported-лента пуста', feed.empty_reason);
  list($('semantic-summary'), r.errors, 'Ошибок нет');
  const panel = $('semantic-results'); panel.replaceChildren();
  const filter = $('semantic-filter').value;
  const headings = {supported_relevance:'Supported relevance · AI-assisted pending review', for_investigation:'Для исследования · влияние не подтверждено', rejected_unavailable:'Отклонено / проверка недоступна'};
  for (const [tier, cards] of Object.entries(feed.tiers)) {
    panel.append(el('h3', `${headings[tier]} · ${cards.length}`));
    for (const card of cards) {
      if (filter && filter !== card.decision) continue;
      const item = el('article', undefined, 'card');
      const label = el('label'); const check = el('input'); check.type = 'checkbox'; check.checked = semanticSelected.has(card.trace_pair_id);
      check.onchange = () => { if (check.checked) semanticSelected.add(card.trace_pair_id); else semanticSelected.delete(card.trace_pair_id); };
      label.append(check, document.createTextNode(card.news.title));item.append(label);
      field(item, 'Источник / дата / экономическая категория', [card.news.source_id, card.news.published_at, card.economic_category]);
      field(item, 'Решение / модальность / выбранный слой', [card.decision, card.event_modality, card.provenance.layer]);
      field(item, 'Модель / версия решения / prompt / schema', [card.provenance.model, card.provenance.validation_version || card.provenance.review_version || 'raw · unvalidated', card.provenance.prompt_version, card.provenance.schema_version]);
      field(item, 'Факты события (цитаты)', card.fact_evidence);
      field(item, 'Подтверждённые признаки компании', card.company_evidence);
      field(item, 'Экономический механизм', card.economic_bridge);
      field(item, 'Потенциальное влияние', card.potential_influence);
      list(item, card.realization_conditions, 'Условия реализации не указаны');
      field(item, 'Чего не хватает', card.missing_evidence);
      if (card.unsupported_premises.length) field(item, 'Неподтверждённые предпосылки', card.unsupported_premises);
      field(item, 'Что проверить для роли ' + card.role, card.management_questions);
      field(item, 'Позиция Альфа-Банка', card.bank_position.text);
      field(item, 'Business Analysis', card.business_analysis);
      link(item, card.news.url, 'Исходная публикация');
      item.append(button('Полный trace / Analyst context', () => semanticDetail(card.trace_pair_id)));
      panel.append(item);
    }
  }
  $('semantic-replay').disabled = r.state === 'running';
  $('semantic-live').disabled = r.state === 'running';
  $('semantic-export').disabled = false;
}
function semanticDetail(id) {
  const p = semanticRun.pairs.find(p => p.pair_id === id);
  const d = detail('Semantic/1 · полный trace', id);
  const news = semanticRun.news[p.news_id];
  d.append(el('h3', news.title));link(d, news.url, 'Источник');field(d, 'Дата / источник', [news.published_at, news.source_id]);
  technical(d, news, 'News');technical(d, semanticRun.events[p.news_id], 'Event / modality / quotes');
  technical(d, p, 'Discovery / признаки / provenance');
  technical(d, semanticRun.reviews[id] || {status: 'unreviewed'}, 'Semantic Decision / Evidence Context / cache');
  technical(d, Object.values(personalizedFeed?.tiers || {}).flat().filter(c => c.trace_pair_id === id), 'Selected layer → Feed → existing Analyst context (not dispatched)');
  technical(d, semanticRun.business_analyses?.[personalizedFeed?.decision_version]?.[id] || {}, 'Saved Business Analysis by role / includes blocked original responses, not accepted insights');
  technical(d, semanticRun.feed.filter(c => c.trace_pair_id === id), 'Original stored legacy feed / unchanged');
}
async function semanticHistory() {
  const runs = await api('/api/semantic/history');
  $('semantic-history').replaceChildren(new Option('Выберите прогон', ''), ...runs.map(r => new Option(`${r.created_at} · ${r.company_id} · ${r.state}`, r.run_id)));
}
$('semantic-discover').onclick = async () => {
  if (busy || !$('corpus').value) {error('Выберите сохранённый Event Corpus.');return;}
  try {setBusy(true); error('');semanticRun = await api('/api/semantic/discover', {name: $('corpus').value, company_id: $('company').value});semanticSelected.clear();await refreshSemantic();await semanticHistory();}
  catch(e) {error(e.message);} finally {setBusy(false);}
};
async function semanticReview(live) {
  if (!semanticRun || busy) return;
  try {
    if (live && !liveConsent()) throw Error('Выберите Live и подтвердите запросы в Gateway.');
    if (!semanticSelected.size || semanticSelected.size > 30) throw Error('Выберите от 1 до 30 пар.');
    setBusy(true);error('');
    const result = await api('/api/semantic/review', {run_id: semanticRun.run_id, pair_ids: [...semanticSelected], mode: live ? 'live' : 'replay', confirm_live: live});
    do {
      semanticRun = await api('/api/semantic/run/' + result.run_id);await refreshSemantic();
      if (semanticRun.state === 'running') await new Promise(resolve => setTimeout(resolve, 900));
    } while (semanticRun.state === 'running');
    await semanticHistory();
  } catch(e) {error(e.message);} finally {setBusy(false);}
}
$('semantic-replay').onclick = () => semanticReview(false);
$('semantic-live').onclick = () => semanticReview(true);
$('semantic-filter').onchange = renderSemantic;
$('semantic-layer').onchange = () => refreshSemantic().catch(e => error(e.message));
$('semantic-role').addEventListener('change', () => refreshSemantic().catch(e => error(e.message)));
$('semantic-open').onclick = async () => {try {if (!$('semantic-history').value) return;semanticRun = await api('/api/semantic/run/' + $('semantic-history').value);semanticSelected.clear();await refreshSemantic();} catch(e) {error(e.message);}};
$('semantic-export').onclick = () => {if (!semanticRun) return;const url = URL.createObjectURL(new Blob([JSON.stringify({run:semanticRun, personalized_feed:personalizedFeed}, null, 2)], {type:'application/json'}));const a = el('a');a.href = url;a.download = `semantic-${semanticRun.run_id}.json`;a.click();setTimeout(() => URL.revokeObjectURL(url), 1000);};
semanticHistory().catch(e => error(e.message));
