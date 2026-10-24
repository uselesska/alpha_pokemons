'use strict';
// DOM helpers adapted from the existing Workflow Inspector UX-02; source text is never HTML.
const $ = id => document.getElementById(id);
const el = (tag, text, cls) => {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = String(text);
  if (cls) item.className = cls;
  return item;
};
const LABELS = {success:'Выполнено',replayed:'Replay · загружено',precomputed:'Загружено · precomputed',baseline:'Локальный baseline',partial:'Частично',error:'Ошибка',filtered:'Отфильтровано',unavailable:'Не реализовано',skipped:'Пропущено',pending:'Не запускался',running:'Выполняется',requires_live_inference:'Требуется Live',accept_for_review:'Для review',revise:'Draft отклонён',insufficient_evidence:'Недостаточно данных'};
const EVENT = {key_rate:'Ключевая ставка',labour_market:'Рынок труда',regulation:'Регулирование',sanctions:'Санкции',logistics:'Логистика',currency:'Валютный рынок',inflation:'Инфляция',corporate:'Корпоративное событие',other:'Другое',unknown:'Не определено',commodity_prices:'Сырьевые цены',consumer_demand:'Потребительский спрос'};
const MODALITY = {occurred:'Произошло',forecast:'Прогноз',proposed:'Предложение',announced:'Объявлено',opinion:'Мнение',uncertain:'Неопределённо'};
const VIEW = {feed:'Лента',news:'Новости',events:'События',pairs:'Пары',ranking:'Ranking',companies:'Компании',analysis:'Анализ',run:'Trace',comparison:'Сравнение моделей'};
const NODES = [
  ['raw_company','Raw Company Data',0,0],['news','News Snapshot',1,0],
  ['intelligence','Company Intelligence',0,1],['filter','Filtering / Dedup',1,1],
  ['profiles','CompanyProfile',0,2],['events','NewsEvent Extraction',1,2],
  ['features','EventFeatures',1,3],['candidates','Candidate Generation',0,4],
  ['matching','Economic Matching',0,5],['ranking','Relevance Ranking',0,6],
  ['role','Role Personalization',0,7],['feed','Feed Composition',0,8],
  ['context','Evidence Context',0,9],['analyst','Analyst7',0,10],
  ['gate','Gate4',0,11],['critic','Critic7',0,12],['final','Final News Card',0,13]
];
let catalog, trace, view = 'feed', busy = false, activeStage = 'feed', inspected = null;
let selected = new Set(), profileCache = new Map();
let comparison = [];
let pairPage = 0;
const APPLICABILITY = {direct:'Direct Match',conditional:'Supported Conditional',thematic:'Thematic / Needs Evidence',no_match:'No Match'};
let comparisonSet = '';

function field(parent, key, value) {
  const dl = el('dl');
  dl.append(el('dt', key), el('dd', value === undefined || value === null || value === '' ? 'not available' : typeof value === 'object' ? JSON.stringify(value) : value));
  parent.append(dl);
}
function list(parent, values, empty = 'Нет данных') {
  if (!values?.length) { parent.append(el('p',empty,'muted')); return; }
  const ul = el('ul');
  values.forEach(x => ul.append(el('li',typeof x === 'object' ? JSON.stringify(x) : x)));
  parent.append(ul);
}
function technical(parent, value, label = 'Полный JSON') {
  const d = el('details');
  d.append(el('summary',label));
  const pre = el('pre');
  d.addEventListener('toggle', () => { if(d.open && !pre.textContent) pre.textContent = typeof value === 'string' ? value : JSON.stringify(value,null,2); });
  d.append(pre); parent.append(d); return d;
}
function link(parent, url, label) {
  try {
    const parsed = new URL(url);
    if (!['https:','http:'].includes(parsed.protocol) || parsed.username || parsed.password) return;
    const a = el('a',label); a.href = parsed.href; a.target = '_blank'; a.rel = 'noopener noreferrer'; parent.append(a);
  } catch { parent.append(el('small','Ссылка недоступна')); }
}
function button(label, action, cls) {
  const b = el('button',label,cls); b.type='button'; b.onclick=action; return b;
}
function badge(label, kind) { return el('span',label,`pill ${kind || ''}`); }
function tabs(parent, entries) {
  const bar=el('div',undefined,'tabs'), panel=el('div');
  const choose = index => {
    [...bar.children].forEach((b,i)=> { b.classList.toggle('active',i===index); b.setAttribute('aria-selected',String(i===index)); });
    panel.replaceChildren(); entries[index][1](panel);
  };
  entries.forEach(([title],i)=> { const b=button(title,()=>choose(i)); b.setAttribute('role','tab'); bar.append(b); });
  bar.setAttribute('role','tablist'); parent.append(bar,panel); choose(0);
}
function highlight(parent, source, quotes) {
  let pos=0;
  while (pos < source.length) {
    let first=-1, quote='';
    for(const q of quotes.filter(Boolean)) {
      const at=source.indexOf(q,pos);
      if(at>=0 && (first<0 || at<first)) {first=at;quote=q;}
    }
    if(first<0) {parent.append(document.createTextNode(source.slice(pos)));break;}
    parent.append(document.createTextNode(source.slice(pos,first)),el('mark',quote)); pos=first+quote.length;
  }
}
async function api(path, data) {
  const response=await fetch(path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
  const payload=await response.json();
  if(!response.ok) throw Error(payload.error || `HTTP ${response.status}`);
  return payload;
}
function error(message) { $('error').textContent=message; $('error').hidden=!message; }
function setBusy(value) {
  busy=value;
  ['run','open-recording','recompose'].forEach(id=>$(id).disabled=value);
  $('run').textContent=value?'Обработка…':`Обработать ${$('selection').value==='manual'?selected.size:$('count').value} новостей ↗`;
}
function selectedNews() { return trace ? Object.values(trace.news_by_id) : []; }
function eventRow(id) { return trace?.events.find(e=>e.id===id); }
function pairRow(id) { return trace?.pairs.find(p=>p.id===id); }
async function loadComparison() {
  const selected = $('comparison-set').value;
  const rows = await api('/api/comparison?set='+encodeURIComponent(selected));
  comparison = rows;
  comparisonSet = selected;
}
function byNews(nid) { return ! nid || !$('news-focus').value || nid===$('news-focus').value; }
function queryMatch(value) { return JSON.stringify(value).toLocaleLowerCase().includes($('search').value.toLocaleLowerCase()); }
function decisionMatch(passed, failed=false) {
  const value=$('decision').value;
  return value==='all' || value==='passed' && passed || value==='rejected' && !passed || value==='error' && failed;
}

function graph() {
  const ns='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg'); svg.setAttribute('viewBox','0 0 260 1008'); svg.setAttribute('aria-label','Реальные этапы и количества из trace');
  const positions=new Map(NODES.map(([id,,col,row])=>[id,{x:row<4?col*132:35,y:row*71+5,w:row<4?126:190}]));
  for(const edge of trace?.edges || []) {
    const a=positions.get(edge.from),b=positions.get(edge.to); if(!a||!b) continue;
    const path=document.createElementNS(ns,'path');
    const x=a.x+a.w/2,y=a.y+54,tx=b.x+b.w/2,ty=b.y;
    path.setAttribute('d',`M${x} ${y} C${x} ${(y+ty)/2} ${tx} ${(y+ty)/2} ${tx} ${ty}`);
    const stage=trace.stages.find(s=>s.id===edge.from);
    path.setAttribute('class',`flow-line ${edge.count?'active':''}`);
    const title=document.createElementNS(ns,'title'); title.textContent=`${edge.from} → ${edge.to}: ${edge.count ?? 'not available'} ${edge.unit || ''}`;
    path.append(title); svg.append(path);
  }
  for(const [id,label] of NODES) {
    const p=positions.get(id),stage=trace?.stages.find(s=>s.id===id),status=stage?.status || 'pending';
    const g=document.createElementNS(ns,'g'); g.setAttribute('class',`flow-node ${status} ${id===activeStage?'active':''}`);
    g.setAttribute('transform',`translate(${p.x} ${p.y})`);g.setAttribute('role','button');g.setAttribute('tabindex','0');g.setAttribute('aria-label',`${label}: ${LABELS[status]||status}`);
    const rect=document.createElementNS(ns,'rect'); [['width',p.w],['height',54],['rx',6]].forEach(([k,v])=>rect.setAttribute(k,v));g.append(rect);
    const lines=[[label,14,'node-title'],[stage?`${stage.input_count} → ${stage.output_count} · −${stage.rejected_count}`:'— → —',29,'node-count'],[`${LABELS[status]||status}${stage?.latency_ms!=null?' · '+Math.round(stage.latency_ms)+' ms':''}`,42,'node-status']];
    for(const [text,y,cls] of lines) { const t=document.createElementNS(ns,'text');t.setAttribute('x','9');t.setAttribute('y',y);t.setAttribute('class',cls);t.textContent=text;g.append(t); }
    const open=()=>selectStage(id);
    g.onclick=open;g.onkeydown=e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();open();}};svg.append(g);
  }
  $('graph').replaceChildren(svg);
}
function selectStage(id) {
  activeStage=id;
  const map={raw_company:'companies',intelligence:'companies',profiles:'companies',news:'news',filter:'news',events:'events',features:'events',candidates:'pairs',matching:'pairs',ranking:'ranking',role:'ranking',feed:'feed',final:'feed',context:'analysis',analyst:'analysis',gate:'analysis',critic:'analysis'};
  view=map[id]||'run'; render();
  const stage=trace?.stages.find(s=>s.id===id);
  if(stage) inspectStage(stage);
}
function metrics() {
  const data=[['Новости',trace?.input_news_ids.length],['Events',trace?.events.length],['Пары',trace?.pairs.length],['Matches',trace?.pairs.filter(p=>p.accepted).length],['Карточки',trace?.feed.length]];
  $('metrics').replaceChildren(...data.map(([label,n])=>{const d=el('div',undefined,'metric');d.append(el('strong',n??'—'),el('span',label));return d;}));
}
function render() {
  const pairCompany = $('pair-company').value;
  $('pair-company').replaceChildren(new Option('Все компании',''),...(catalog?.profiles||[]).map(p=>new Option(p.company_id,p.company_id)));
  $('pair-company').value=pairCompany;
  const delta=trace?.matching_comparison;
  $('matching-delta').textContent=delta?`Загружен ${trace.matcher_version||'baseline'} · карточки выбранной компании: baseline ${delta.baseline} → economic/2 ${delta['economic/2']}`:'';
  if(!busy) $('run').textContent=`Обработать ${$('selection').value==='manual'?selected.size:$('count').value} новостей ↗`;
  graph();metrics();$('view-title').textContent=VIEW[view];
  $('views').replaceChildren(...Object.entries(VIEW).map(([id,title])=>button(title,async()=>{try{if(id==='comparison')await loadComparison();view=id;render();}catch(e){error(e.message);}},id===view?'active':'')));
  $('run-id').textContent=trace?`Запись ${trace.mode.toUpperCase()} / ${trace.run_id.slice(0,12)}${trace.events.some(e=>e.origin==='live_llm')?' · Live Events':''}`:'';
  $('export').disabled=!trace;
  $('view-count').textContent=trace?`${trace.mode.toUpperCase()} · ${trace.state}${trace.events.some(e=>e.origin==='live_llm')?' · Live Events':''}`:'Нет прогона';
  const focus=$('news-focus').value;
  $('news-focus').replaceChildren(new Option('Все новости прогона',''),...selectedNews().map(n=>new Option(n.title,n.id)));
  if(selectedNews().some(n=>n.id===focus)) $('news-focus').value=focus;
  const content=$('content'); content.replaceChildren();
  if(view==='companies') return companiesView(content);
  if(view==='news') return newsView(content);
  if(view==='comparison') return comparisonView(content);
  if(!trace) { empty(content,'Сначала запустите маршрут','Выберите новости или откройте реальный сохранённый прогон.');return; }
  if(view==='feed') feedView(content);
  if(view==='events') eventsView(content);
  if(view==='pairs') pairsView(content);
  if(view==='ranking') rankingView(content);
  if(view==='analysis') analysisView(content);
  if(view==='run') runView(content);
}
function empty(parent,title,note) {const d=el('div',undefined,'empty');d.append(el('span','◇'),el('h3',title),el('p',note));parent.append(d);}
function row(title,sub,id,status,action) {
  const d=el('div',undefined,'object-row');d.tabIndex=0;d.setAttribute('role','button');
  const top=el('div',undefined,'row-top');top.append(el('span',sub),status||el('span',''));
  d.append(top,el('h3',title),el('span',id,'tiny-id'));d.onclick=action;d.onkeydown=e=>{if(e.key==='Enter')action();};return d;
}
function table(parent,headers,rows) {
  const t=el('table'),head=el('thead'),tr=el('tr'),body=el('tbody');
  headers.forEach(h=>tr.append(el('th',h)));head.append(tr);
  rows.forEach(({cells,action})=>{const r=el('tr');cells.forEach(c=>{const td=el('td');td.append(typeof c==='object'?c:document.createTextNode(String(c)));r.append(td);});if(action){r.tabIndex=0;r.onclick=action;r.onkeydown=e=>{if(e.key==='Enter')action();};}body.append(r);});
  t.append(head,body);const wrap=el('div',undefined,'table-wrap');wrap.append(t);parent.append(wrap);
}
function newsView(parent) {
  const manual=$('selection').value==='manual';
  if(manual) {
    const count=el('div',undefined,'manual-count');count.append(el('strong',`${selected.size} / ${catalog.news.length} выбрано`),button('Очистить',()=>{selected.clear();render();}));parent.append(count);
    const chips=el('div',undefined,'feature-tags');for(const id of selected) chips.append(button('× '+catalog.news.find(n=>n.id===id).title.slice(0,32),()=>{selected.delete(id);render();}));parent.append(chips);
  }
  const rows=(manual?catalog.news:selectedNews()).filter(n=>byNews(n.id)&&queryMatch(n));
  let shown=0;
  for(const n of rows) {
    const rejection=trace?.rejected_news.find(r=>r.news_id===n.id);
    if(!decisionMatch(!rejection,rejection?.reason==='extraction_failed')) continue;
    const d=row(n.title,`${n.source_id} · ${n.published_at.slice(0,10)}`,n.id,badge(rejection?.reason||'Snapshot',rejection?'warn':''),()=>inspectNews(n));
    if(manual) {
      const wrap=el('div',undefined,'news-select'),input=el('input');input.type='checkbox';input.checked=selected.has(n.id);input.setAttribute('aria-label','Выбрать '+n.title);
      input.onchange=()=>{input.checked?selected.add(n.id):selected.delete(n.id);render();};wrap.append(input,d);parent.append(wrap);
    } else parent.append(d);
    if(++shown>=40) break;
  }
  if(!shown) empty(parent,'Нет новостей для этого фильтра','Измените поиск или решение. Для выбора из 727 новостей включите ручной набор.');
  if(rows.length>40) parent.append(el('p','Показаны первые 40. Уточните поиск по любому из 727 заголовков/ID.','muted'));
}
function eventsView(parent) {
  const rows=trace.events.filter(e=>byNews(e.news_id)&&queryMatch(e)&&decisionMatch(true));
  rows.forEach(e=>parent.append(row(e.event.summary||trace.news_by_id[e.news_id].title,`${EVENT[e.event.event_type]||e.event.event_type} · ${MODALITY[e.event.assertion_status]}`,e.id,badge(e.origin.includes('baseline')?'Baseline':'Live / recorded',e.origin.includes('baseline')?'warn':'success'),()=>inspectEvent(e))));
  const failures=trace.rejected_news.filter(r=>r.reason!=='exact_duplicate'&&byNews(r.news_id)&&queryMatch([r,trace.news_by_id[r.news_id]])&&($('decision').value==='insufficient_data'?r.reason==='insufficient_data':decisionMatch(false,r.reason==='extraction_failed')));
  failures.forEach(r=>parent.append(row(trace.news_by_id[r.news_id].title,r.reason,r.news_id,badge(r.reason,'error'),()=>inspectNews(trace.news_by_id[r.news_id]))));
  if(!rows.length&&!failures.length) empty(parent,'Событий нет','Посмотрите trace extraction: отсутствие записи, отказ модели и ошибка — разные состояния.');
}
function pairsView(parent) {
  const matches=trace.pairs.filter(p=>byNews(p.news_id)&&queryMatch(p)&&decisionMatch(p.accepted)&&(!$('pair-company').value||p.company_id===$('pair-company').value)&&(!$('applicability').value||p.decision?.level===$('applicability').value));
  pairPage=Math.min(pairPage,Math.max(0,Math.ceil(matches.length/150)-1));
  const rows=matches.slice(pairPage*150,(pairPage+1)*150);
  parent.append(el('p','Direct/Conditional допускают персональный review. Thematic остаётся внутри Inspector; No Match означает отсутствие достаточной связи, а не доказанное отсутствие экспозиции.','stage-note'));
  table(parent,['Компания','Событие','Score','Уровень / решение'],rows.map(p=>({cells:[p.company_id,trace.news_by_id[p.news_id].title,p.candidate?.score??'—',APPLICABILITY[p.decision?.level]||'Legacy: требуется новый replay'],action:()=>inspectPair(p)})));
  parent.append(button('← Предыдущие',()=>{pairPage=Math.max(0,pairPage-1);render();}),el('span',` ${pairPage*150+1}–${pairPage*150+rows.length} / ${matches.length} `),button('Следующие →',()=>{if((pairPage+1)*150<matches.length)pairPage++;render();}));
}
function rankingView(parent) {
  parent.append(el('p','Score — реальные relevance points matcher, не вероятность и не эффект. Порядок: score ↓, news ID, event ID. Feed ranking одинаков для ролей.','stage-note'));
  const rows=trace.ranking.filter(r=>byNews(r.news_id)&&queryMatch([r,trace.news_by_id[r.news_id]]));
  table(parent,['Rank','Новость','Score'],rows.map(r=>({cells:[r.rank,trace.news_by_id[r.news_id].title,r.score],action:()=>inspectPair(pairRow(r.pair_id))})));
}
function feedView(parent) {
  if((trace.matcher_version||'baseline')==='baseline')parent.append(el('p','Baseline для сравнения: наличие старой карточки не подтверждает экономическую применимость. Thematic не отправляется на анализ.','notice'));
  const cards=trace.feed.filter(c=>byNews(c.news_id)&&queryMatch(c)&&decisionMatch(true));
  parent.append(el('p',`${trace.selected_company} / ${trace.selected_role.toUpperCase()} · Роль учитывается в Analyst. Базовая лента ранжируется одинаково для всех ролей.`,'stage-note'));
  for(const card of cards) {
    const d=el('article',undefined,'feed-card'),top=el('div',undefined,'card-top');
    top.append(el('b',`#${card.rank}  ${card.source}`),el('span',card.published_at.slice(0,10)),badge(`${card.score} points`));
    d.append(top,el('h3',card.title),el('p',`Для ${card.company_id} · ${card.role.toUpperCase()}`,'base-label'));
    const event=eventRow(card.events[0]);
    d.append(el('p',`${EVENT[event.event.event_type]} · ${MODALITY[event.event.assertion_status]} · ${event.event.summary}`,'why'));
    const tags=el('div',undefined,'feature-tags');card.matched_features.forEach(f=>tags.append(el('span',`${f.path.replace('raw.','')} = ${typeof f.value==='object'?JSON.stringify(f.value):f.value}`)));d.append(tags);
    d.append(el('span','Базовая новость доступна · бизнес-анализ отдельно','base-label'));
    const analysis=trace.analysis.filter(a=>card.pair_ids.includes(a.pair_id)&&a.role===card.role).at(-1);
    if(analysis) {
      const outcome=analysis.trace?.analytical_outcome;
      d.append(el('p',outcome==='insufficient_evidence'?'Анализ: отказ — '+(analysis.trace.final_draft.refusal?.reason||'недостаточно данных'):`Анализ: ${LABELS[analysis.status]||analysis.status}`,'analysis-excerpt'));
      if(analysis.status==='accept_for_review'&&outcome==='substantive_analysis') d.append(el('p',analysis.trace.final_draft.mechanism[0]?.text||'','analysis-excerpt'));
    }
    const bottom=el('div',undefined,'card-bottom');bottom.append(button('Показать происхождение карточки',()=>inspectCard(card)));if(pairRow(card.pair_ids[0])?.decision?.accepted)bottom.append(button('Сформировать бизнес-анализ',()=>analyze(card.pair_ids[0])));link(bottom,card.url,'Источник ↗');d.append(bottom);parent.append(d);
  }
  if(!cards.length) empty(parent,'Нет подтверждённых matcher-совпадений','Это фактический результат выбранной компании. Выберите другую компанию или исследуйте отклонённые пары.');
}
function companiesView(parent) {
  const rows=catalog.profiles.filter(p=>queryMatch(p));
  table(parent,['Компания','Отрасль','Работники / ФТС'],rows.map(p=>({cells:[p.company_id,p.industry||'not available',`${p.workers||'not available'} / ${p.countries.join(', ')||'not available'}`],action:()=>inspectCompany(p.company_id)})));
}
function analysisView(parent) {
  const rows=trace.analysis.filter(a=>byNews(pairRow(a.pair_id)?.news_id)&&queryMatch(a)&&decisionMatch(a.status==='accept_for_review',['error','requires_live_inference'].includes(a.status)));
  rows.forEach(a=>parent.append(row(`${a.company_id} / ${a.role.toUpperCase()} · ${LABELS[a.status]||a.status}`,a.origin,a.id,badge(a.trace?.analytical_outcome||a.status,a.status==='accept_for_review'?'success':'warn'),()=>inspectAnalysis(a))));
  if(!rows.length) empty(parent,'Анализ ещё не запрошен','Откройте карточку или принятую пару и нажмите «Сформировать бизнес-анализ». В Live будут реальные API-вызовы; в Local — только точный replay, иначе requires_live_inference.');
}
function runView(parent) {
  if(trace.corpus) technical(parent,trace.corpus,'Event Corpus: модель / prompt, batch, cache hits / new inference');
  if(trace.corpus_matching) technical(parent,trace.corpus_matching,'Event Type / Feature Coverage / Matching всех компаний');
  table(parent,['Этап','In / Out / Rejected','Статус'],trace.stages.map(s=>({cells:[s.label,`${s.input_count} / ${s.output_count} / ${s.rejected_count}`,LABELS[s.status]||s.status],action:()=>inspectStage(s)})));
  technical(parent,trace.errors,'Ошибки прогона');technical(parent,trace,'Полный сериализуемый trace');
}

function detail(type,title) {
  $('detail-type').textContent=type;const d=$('detail');d.replaceChildren(el('h3',title));inspected={type,title};return d;
}
function inspectStage(stage) {
  const d=detail('Stage',stage.label);d.append(badge(LABELS[stage.status]||stage.status));field(d,'Input → Output / Rejected',`${stage.input_count} → ${stage.output_count} / ${stage.rejected_count}`);field(d,'Задержка',stage.latency_ms==null?'not available':`${stage.latency_ms.toFixed(1)} ms`);d.append(el('p',stage.note,'notice'));technical(d,stage.inputs,'Входные IDs');technical(d,stage.outputs,'Выходные IDs');technical(d,stage.rejected,'Отсеянные элементы и причины');
}
function inspectNews(n) {
  if(trace?.news_by_id[n.id]) {view='events';activeStage='events';$('news-focus').value=n.id;render();}
  const d=detail('NewsSnapshot',n.title),events=trace?.events.filter(e=>e.news_id===n.id)||[];
  const title=el('p');highlight(title,n.title,events.flatMap(e=>e.event.facts.filter(f=>f.field==='title').map(f=>f.quote)));d.append(title);
  const lead=el('p');highlight(lead,n.lead||'Lead отсутствует. Доступен только заголовок.',events.flatMap(e=>e.event.facts.filter(f=>f.field==='lead').map(f=>f.quote)));d.append(lead);
  field(d,'News ID',n.id);field(d,'Источник',n.source_id);field(d,'Опубликовано',n.published_at);link(d,n.url,'Оригинальная публикация ↗');
  events.forEach(e=>d.append(button('Событие: '+e.event.event_type,()=>inspectEvent(e))));
  const rejection=trace?.rejected_news.filter(r=>r.news_id===n.id);if(rejection?.length) technical(d,rejection,'Причины отсутствия Event');technical(d,n,'Исходные метаданные');
}
function inspectEvent(e) {
  const d=detail('NewsEvent',e.event.summary||e.id);d.append(badge(MODALITY[e.event.assertion_status],e.event.assertion_status==='occurred'?'':'warn'));
  field(d,'Event ID',e.id);field(d,'News ID',e.news_id);field(d,'Event type',e.event.event_type);field(d,'Origin',e.origin);
  field(d,'Модель / prompt',`${e.event.processing.model} / ${e.event.processing.prompt_version}`);
  field(d,'Даты события',e.event.facts.flatMap(f=>f.dates));field(d,'Субъекты',e.event.entities);field(d,'Экономические факторы',e.event.macro_factors);field(d,'Товары / страны',e.event.commodities.concat(e.event.countries));
  for(const f of e.event.facts) {const q=el('blockquote',f.quote);q.tabIndex=0;q.setAttribute('role','button');q.onclick=()=>inspectNews(trace.news_by_id[e.news_id]);d.append(q,el('small',`${f.field} · ${MODALITY[f.assertion_status]} · нажмите для исходного фрагмента`));}
  list(d,e.event.information_gaps);technical(d,e.event.tag_evidence,'EventFeatures: точные цитаты');
  tabs(d,[['Request',p=>technical(p,e.diagnostics.request,'Фактический request (null = не было)')],['Raw',p=>technical(p,e.diagnostics.raw_response,'Raw response (null = нет записи)')],['Validation',p=>field(p,'Schema / evidence',e.diagnostics.schema_validation)],['Event JSON',p=>technical(p,e.event)]]);
  d.append(button('Компании для события',()=>{view='pairs';$('news-focus').value=e.news_id;render();}));
}
function inspectPair(p) {
  const e=eventRow(p.event_id),d=detail('Event × Company',`${p.company_id} · ${p.accepted?'Matched':'Rejected'}`);
  d.append(badge(p.accepted?'Принято matcher':'Отклонено',p.accepted?'success':'warn'),el('p',p.diagnostic_warning,'notice'));
  field(d,'Исходный факт',e.event.facts.map(f=>f.quote).join('\n'));field(d,'Фактор',e.event.event_type);field(d,'Rationale / reason',p.decision?.reason_text||p.reason);field(d,'Score',p.candidate?.score);field(d,'Match ID',p.id);
  field(d,'Применимость',APPLICABILITY[p.decision?.level]||'Legacy');field(d,'Экономический канал',p.decision?.economic_bridge);list(d,p.decision?.missing_conditions||[]);
  for(const f of p.candidate?.matched_features||p.decision?.company_evidence||[]) {field(d,f.path,f.value);field(d,'Вес / правило',`${f.weight} / ${f.rule}`);field(d,'Feature ID',f.source_ref);technical(d,f.evidence,'Provenance признака');}
  if(p.candidate) {list(d,p.candidate.limitations);if(p.decision?.accepted)d.append(button('Сформировать бизнес-анализ',()=>analyze(p.id),'primary'));}
  d.append(button('Профиль компании',()=>inspectCompany(p.company_id)),button('Исходное событие',()=>inspectEvent(e)));technical(d,p,'Точное решение matcher');
}
async function inspectCompany(id) {
  try {
    if(!profileCache.has(id)) profileCache.set(id,await api('/api/company/'+encodeURIComponent(id)));
    const p=profileCache.get(id),d=detail('CompanyProfile',id);
    d.append(el('p','Название компании в исходном наборе отсутствует. Продуктовый флаг не доказывает долг или реальную экспозицию.','notice'));
    const raw=p.raw;
    for(const key of ['MAINOKVED_CODE','MAINOKVED_NAME','REVENUE_COMPANY','AMOUNT_WORKERS_FNS_GRADATION','AMOUNT_WORKERS_SPARK_GRADATION','REGION','CITY','FTS_FLAG','FTS_COUNTRY_NAME']) {
      field(d,key,raw[key]);technical(d,p.provenance.raw[key],`Provenance · ${key}`);
    }
    field(d,'Банковские продукты',p.derived.products);list(d,p.data_gaps);technical(d,p,'Весь профиль: raw / derived / provenance');
    d.append(button('Показать ленту этой компании',async()=>{$('company').value=id;await recompose();},'primary'));
  } catch(e) {error(e.message);}
}
function inspectCard(card) {
  const d=detail('Final News Card',card.title);field(d,'Компания / роль',`${card.company_id} / ${card.role}`);field(d,'Rank / relevance points',`${card.rank} / ${card.score}`);
  d.append(el('p','Базовая карточка новостей. Не опубликованный Insight и не готовая бизнес-рекомендация.','notice'));
  for(const id of card.events) d.append(button('NewsEvent → '+eventRow(id).event.event_type,()=>inspectEvent(eventRow(id))));
  for(const id of card.pair_ids) d.append(button('Candidate / Match → '+card.company_id,()=>inspectPair(pairRow(id))));
  d.append(button('News → исходная публикация',()=>inspectNews(trace.news_by_id[card.news_id])));
  for(const id of card.lineage.analysis_ids) {const a=trace.analysis.find(a=>a.id===id);if(a)d.append(button('Analyst / Gate / Critic → '+a.status,()=>inspectAnalysis(a)));}
  field(d,'Причина релевантности',card.reasons.join('; '));list(d,card.limitations);technical(d,card.lineage,'Полная цепочка происхождения');technical(d,card,'Точный JSON карточки');
}
function inspectAnalysis(a) {
  const d=detail('Analyst7 → Gate4 → Critic7',`${a.company_id} / ${a.role}`),t=a.trace;
  const refused=t?.analytical_outcome==='insufficient_evidence';
  d.append(el('p',refused?`Отказ · ${a.status}`:a.status==='accept_for_review'?'Кандидат для человеческого review. Не публикация.':`${LABELS[a.status]||a.status} · диагностический результат`,'analysis-status'));
  field(d,'Origin / fingerprint',`${a.origin} / ${a.fingerprint}`);
  const raw=(p,value)=>{const pre=el('pre',typeof value==='string'?value:JSON.stringify(value??'not available',null,2));p.append(pre);};
  tabs(d,[['Context',p=>raw(p,a.context)],['Request',p=>raw(p,t?.analysis.request||a.calls?.[0]?.request)],['Raw Analyst',p=>raw(p,t?.analysis.response||a.calls?.[0]?.response)],['Draft',p=>raw(p,t?.final_draft)],['Gate4',p=>raw(p,t?.deterministic_findings)],['Critic7',p=>{if(!t?.critic)p.append(el('p','Critic не запускался / запись отсутствует. При блокировке Gate его вызов запрещён.','notice'));raw(p,t?.semantic_review);technical(p,t?.critic,'Request / raw Critic');}],['Final',p=>{field(p,'Verification',a.status);field(p,'Outcome',t?.analytical_outcome);field(p,'Published',false);if(refused)field(p,'Причина отказа',t.final_draft.refusal?.reason);}]]);
  technical(d,a,'Весь анализ и телеметрия');
}

async function poll(runId) {
  for(;;) {
    trace=await api('/api/run/'+runId);render();
    const pending=['pending','running','analyzing'].includes(trace.state);
    $('run-status').textContent=pending?`Выполняется · ${trace.events.length} Event · ${trace.analysis.length} анализов`:`${trace.state==='error'?'Ошибка':'Завершено'} · ${trace.events.length} Event · ${trace.feed.length} cards`;
    if(!pending) break;
    await new Promise(resolve=>setTimeout(resolve,900));
  }
}
function liveConsent() {
  const live=$('mode').value==='live';
  if(live&&!$('confirm-live').checked) throw Error('Для Live отметьте разрешение реальных запросов в Gateway.');
  return live;
}
async function startRun() {
  try {
    if($('selection').value!=='manual'&&!$('count').reportValidity())return;
    const live=liveConsent();error('');setBusy(true);
    const data={mode:$('mode').value,company_id:$('company').value,role:$('role').value,selection:$('selection').value,count:Number($('count').value),seed:Number($('seed').value),news_ids:[...selected],confirm_live:live,matcher_version:$('matcher-version').value};
    const result=await api('/api/run',data);view='feed';activeStage='feed';await poll(result.run_id);await refreshRecordings();
  } catch(e) {error(e.message);} finally {setBusy(false);}
}
async function analyze(pairId) {
  if(busy)return;
  try {
    const live=liveConsent();error('');setBusy(true);
    const result=await api('/api/analyze',{run_id:trace.run_id,pair_id:pairId,mode:live?'live':'replay',confirm_live:live});
    view='analysis';activeStage='analyst';await poll(result.run_id);
    const a=trace.analysis.filter(a=>a.pair_id===pairId).at(-1);if(a)inspectAnalysis(a);
  } catch(e) {error(e.message);} finally {setBusy(false);}
}
async function recompose() {
  if(!trace) {error('Сначала запустите или откройте прогон.');return;}
  try {error('');setBusy(true);trace=await api('/api/compose',{run_id:trace.run_id,company_id:$('company').value,role:$('role').value});view='feed';activeStage='feed';render();await refreshRecordings();}catch(e){error(e.message);}finally{setBusy(false);}
}
async function refreshRecordings() {
  const data=await api('/api/catalog');catalog.recordings=data.recordings;
  updateCorpora(data.corpora||[]);
  const current=$('recording').value;
  $('recording').replaceChildren(new Option('Выберите прогон',''),...data.recordings.map(r=>new Option(`${r.mode.toUpperCase()} · ${r.company_id}/${r.role} · ${r.run_id.slice(0,8)}`,r.run_id)));
  if(data.recordings.some(r=>r.run_id===current))$('recording').value=current;
}
function updateCorpora(data) {
  catalog.corpora=data;
  const corpus=$('corpus').value;
  $('corpus').replaceChildren(new Option('Выберите корпус',''),...catalog.corpora.map(c=>new Option(`${c.name} · ${c.config.model} / ${c.config.prompt_version} · ${c.state} · ${c.total-(c.statuses.needs_reprocessing||0)}/${c.total}`,c.name)));
  if(catalog.corpora.some(c=>c.name===corpus))$('corpus').value=corpus;
  $('corpus').onchange();
}
function comparisonView(parent) {
  parent.append(el('p',comparisonSet==='paired150'?'150 одинаковых источников: Gemma 2000 из кэша; GLM low / 2000. Варианты JSON Schema указаны в config. Семантические метки есть для 36, остальные 114 не размечены. DeepSeek остановлен; частичные результаты сохранены отдельно. Это не human gold.':'Одинаковые входы и настройки extract/3. Метки AI-assisted, три примера подтверждены пользователем. Это не human gold.','notice'));
  const ids=[...new Set(comparison.flatMap(c=>c.rows.map(r=>r.news_id)))];
  table(parent,['Новость',...comparison.map(c=>c.name)],ids.map(id=>{
    const rows=comparison.map(c=>c.rows.find(r=>r.news_id===id));
    return {cells:[rows.find(Boolean)?.source.title||id,...rows.map(r=>r?`${r.status} · ${r.event_type||'—'} / ${r.assertion_status||'—'}`:'Ещё не обработано')],action:()=>{const d=detail('Benchmark',id);rows.forEach((r,i)=>technical(d,{config:comparison[i].config,result:r},comparison[i].name));}};
  }).filter(r=>queryMatch(r.cells)));
}
function modeNote() {
  const live=$('mode').value==='live';$('live-consent').hidden=!live;
  $('mode-note').textContent=live?'Следующий запуск Live: extract/2 на выбранных новостях. Analyst7 запускается отдельно для выбранной пары.':$('mode').value==='replay'?'Следующий запуск Replay: сохранённый run с совпадением входов, dataset и версий. Никаких новых LLM-вызовов.':'Следующий запуск Local: keyword baseline → matcher → лента. Analyst: точный сохранённый ответ либо requires_live_inference.';
}
async function init() {
  try {
    catalog=await api('/api/catalog');$('profile-count').textContent=catalog.profiles.length;$('news-count').textContent=catalog.news.length;
    $('count').max=catalog.news.length;
    $('company').replaceChildren(...catalog.profiles.map(p=>new Option(p.company_id+(p.industry?' · '+p.industry.slice(0,23):''),p.company_id)));
    $('company').value=catalog.curated.company_id;$('role').value=catalog.curated.role;selected=new Set(catalog.curated.news_ids);
    await refreshRecordings();
    $('run-status').textContent='Готов к запуску · API не вызывается автоматически';
    const latest=catalog.recordings.find(r=>r.mode==='live')||catalog.recordings[0];
    if(latest) {$('recording').value=latest.run_id;trace=await api('/api/run/'+latest.run_id);$('company').value=trace.selected_company;$('role').value=trace.selected_role;}
    render();modeNote();setBusy(false);
  } catch(e) {error(e.message);}
}
$('run').onclick=startRun;$('recompose').onclick=recompose;
$('selection').onchange=()=>{$('seed-label').hidden=$('selection').value!=='seed';$('count-label').hidden=$('selection').value==='manual';if($('selection').value==='manual')view='news';render();};
$('count').oninput=()=>setBusy(busy);
$('mode').onchange=modeNote;
$('search').oninput=()=>{pairPage=0;render();};$('decision').onchange=()=>{pairPage=0;render();};$('news-focus').onchange=()=>{pairPage=0;render();};$('pair-company').onchange=()=>{pairPage=0;view='pairs';render();};$('applicability').onchange=()=>{pairPage=0;view='pairs';render();};
$('open-recording').onclick=async()=>{if(!$('recording').value)return;try{trace=await api('/api/run/'+$('recording').value);$('company').value=trace.selected_company;$('role').value=trace.selected_role;view='feed';render();}catch(e){error(e.message);}};
$('export').onclick=()=>{if(!trace)return;const url=URL.createObjectURL(new Blob([JSON.stringify(trace,null,2)],{type:'application/json'}));const a=el('a');a.href=url;a.download=`ml04-${trace.run_id}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
$('corpus').onchange=()=>{const c=catalog.corpora.find(c=>c.name===$('corpus').value);$('corpus-status').textContent=c?`${c.state} · ${JSON.stringify(c.statuses)} · cache ${c.cache_hits} / new inference ${c.new_inference}`:'';};
$('open-corpus').onclick=async()=>{if(busy||!$('corpus').value)return;try{setBusy(true);trace=await api('/api/corpus',{name:$('corpus').value,company_id:$('company').value,role:$('role').value,matcher_version:$('matcher-version').value});view='feed';render();$('run-status').textContent=`Corpus cache · ${trace.events.length} Events · ${trace.feed.length} cards · 0 new inference`;}catch(e){error(e.message);}finally{setBusy(false);}};
$('compare-corpora').onclick=async()=>{try{await loadComparison();view='comparison';render();}catch(e){error(e.message);}};
setInterval(async()=>{if(!catalog)return;try{updateCorpora(await api('/api/corpora'));}catch{}},10000);
init();
