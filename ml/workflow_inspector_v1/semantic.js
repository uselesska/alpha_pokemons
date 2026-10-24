// Reuses Inspector controls and evidence rendering; opening the page never runs inference.
let semanticRun = null;
let semanticSelected = new Set();
function renderSemantic() {
  if (!semanticRun) return;
  const r = semanticRun;
  $('semantic-panel').hidden = false;
  $('semantic-status').textContent = `${r.company_id} / ${r.corpus} · ${r.state} · ${r.progress.completed}/${r.progress.total} · cache hits ${r.progress.cache_hits}`;
  $('semantic-summary').replaceChildren();
  field($('semantic-summary'), 'Охват / без extraction', r.coverage);
  field($('semantic-summary'), 'Baseline / Economic/2 / Semantic/1 cards', [r.comparison.baseline.length, r.comparison['economic/2'].length, r.feed.length]);
  field($('semantic-summary'), 'Настройки', r.settings);
  field($('semantic-summary'), 'Usage / latency / Gateway', r.usage || {attempts:0});
  field($('semantic-summary'), 'Исходные отказы guard / итог после AI-review', {guard_unavailable:r.guard_unavailable || 0, reviewed_decisions:r.decision_counts || {}});
  list($('semantic-summary'), r.errors, 'Ошибок нет');
  const panel = $('semantic-results'); panel.replaceChildren();
  panel.append(el('h3', `Предложенная supported feed · ${r.feed.length} · требуется review`));
  const filter = $('semantic-filter').value;
  for (const card of r.feed) {
    if (filter && filter !== card.decision) continue;
    const item = el('article', undefined, 'card');
    item.append(el('h4', card.news.title), el('p', card.text));
    field(item, 'Статус / модальность', `${card.decision} / ${card.event_modality}`);
    field(item, 'Проверка', card.decision_origin);
    list(item, card.realization_conditions);link(item, card.news.url, 'Исходная публикация');
    item.append(button('Полный trace', () => semanticDetail(card.trace_pair_id)));
    panel.append(item);
  }
  panel.append(el('h3', 'Discovery / Research / Rejected'));
  for (const p of r.pairs) {
    const review = r.reviews[p.pair_id];
    const decision = review?.ai_review?.reviewed_result?.decision || review?.result?.decision || (review ? 'verification_unavailable' : 'unreviewed');
    if (filter && filter !== decision) continue;
    const item = el('article', undefined, 'card');
    const label = el('label'); const check = el('input'); check.type = 'checkbox'; check.checked = semanticSelected.has(p.pair_id);
    check.onchange = () => { if (check.checked) semanticSelected.add(p.pair_id); else semanticSelected.delete(p.pair_id); };
    label.append(check, document.createTextNode(`${r.news[p.news_id].title} · ${decision} · priority ${p.priority}`));
    item.append(label, button('News → Event → Candidate → Decision', () => semanticDetail(p.pair_id)));
    panel.append(item);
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
  technical(d, semanticRun.feed.filter(c => c.trace_pair_id === id), 'Feed card');
}
async function semanticHistory() {
  const runs = await api('/api/semantic/history');
  $('semantic-history').replaceChildren(new Option('Выберите прогон', ''), ...runs.map(r => new Option(`${r.created_at} · ${r.company_id} · ${r.state}`, r.run_id)));
}
$('semantic-discover').onclick = async () => {
  if (busy || !$('corpus').value) {error('Выберите сохранённый Event Corpus.');return;}
  try {setBusy(true); error('');semanticRun = await api('/api/semantic/discover', {name: $('corpus').value, company_id: $('company').value});semanticSelected.clear();renderSemantic();await semanticHistory();}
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
      semanticRun = await api('/api/semantic/run/' + result.run_id);renderSemantic();
      if (semanticRun.state === 'running') await new Promise(resolve => setTimeout(resolve, 900));
    } while (semanticRun.state === 'running');
    await semanticHistory();
  } catch(e) {error(e.message);} finally {setBusy(false);}
}
$('semantic-replay').onclick = () => semanticReview(false);
$('semantic-live').onclick = () => semanticReview(true);
$('semantic-filter').onchange = renderSemantic;
$('semantic-open').onclick = async () => {try {if (!$('semantic-history').value) return;semanticRun = await api('/api/semantic/run/' + $('semantic-history').value);semanticSelected.clear();renderSemantic();} catch(e) {error(e.message);}};
$('semantic-export').onclick = () => {if (!semanticRun) return;const url = URL.createObjectURL(new Blob([JSON.stringify(semanticRun, null, 2)], {type:'application/json'}));const a = el('a');a.href = url;a.download = `semantic-${semanticRun.run_id}.json`;a.click();setTimeout(() => URL.revokeObjectURL(url), 1000);};
semanticHistory().catch(e => error(e.message));
