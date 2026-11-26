// ---------------------------------------------------------------- Explorer
// Drill down to any account or campaign: filters (account, vertical, country, campaign type and subtype,
// bid strategy, constraint, device), the filtered figures next to the whole portfolio, a dimension ×
// measure workspace (click a bar to filter to it), where impression share goes, what the campaigns earn,
// the keywords, queries and competitors underneath, and every campaign in the view (click to open it in
// the Command Center's account manager view). Same governed formulas as the Command Center, so with no
// filters every figure reconciles to it. Money is in EUR because a view can span currencies.
(() => {
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const num = v => (v === null || v === undefined || v === '' ? null : Number(v));
const eur = (v) => { const n = num(v); if (n === null) return '—'; const a = Math.abs(n);
  return a >= 1e6 ? '€' + (n / 1e6).toFixed(2) + 'M' : a >= 1e4 ? '€' + (n / 1e3).toFixed(a >= 1e5 ? 0 : 1) + 'K' : '€' + Math.round(n).toLocaleString('en-GB'); };
const pc = (v, d = 1) => (num(v) === null ? '—' : num(v).toFixed(d) + '%');
const count = v => (num(v) === null ? '—' : Math.round(num(v)).toLocaleString('en-GB'));
const compact = v => { const n = num(v); if (n === null) return '—'; const a = Math.abs(n); return a >= 1e6 ? (n / 1e6).toFixed(2) + 'M' : a >= 1e4 ? (n / 1e3).toFixed(0) + 'K' : count(n); };
const roas = v => (num(v) === null ? '—' : num(v).toFixed(1) + 'x');
const SYM = { EUR: '€', GBP: '£' };
const native = (v, cur) => { const n = num(v); if (n === null) return '—'; const s = SYM[cur] || ''; const a = Math.abs(n);
  return a >= 1e6 ? s + (n / 1e6).toFixed(2) + 'M' : a >= 1e4 ? s + (n / 1e3).toFixed(1) + 'K' : s + Math.round(n).toLocaleString('en-GB'); };
const spark = '<svg class="ico ico-xs" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9z"/></svg>';
const askBtn = (q, mode = 'agent') => `<button class="ask-link" data-ask="${esc(q)}" data-mode="${mode}">${spark}Ask LensS</button>`;
const CONS = { 'Rank-limited': 'rank', 'Budget-limited': 'budget', Healthy: 'healthy' };
const consChip = c => `<span class="cons ${CONS[c] || 'healthy'}">${esc(c || '—')}</span>`;

const FILTERS = [['account', 'Account'], ['vertical', 'Vertical'], ['country', 'Country'], ['type', 'Campaign type'], ['subtype', 'Subtype'],
  ['bid', 'Bid strategy'], ['constraint', 'Constraint'], ['device', 'Device targeting']];
const DIM_LABEL = Object.fromEntries(FILTERS);
const MEASURES = {
  spend_eur: { label: 'Spend (EUR)', fmt: eur },
  revenue_eur: { label: 'Revenue (EUR)', fmt: eur },
  roas: { label: 'ROAS', fmt: roas, rate: true, good: true },
  impression_share_pct: { label: 'Impression share', fmt: v => pc(v), rate: true, good: true },
  lost_to_rank_pct: { label: 'Lost to rank', fmt: v => pc(v), rate: true, good: false },
  lost_to_budget_pct: { label: 'Lost to budget', fmt: v => pc(v), rate: true, good: false },
  missed_impressions: { label: 'Missed impressions', fmt: compact },
  clicks: { label: 'Clicks', fmt: compact },
  ctr_pct: { label: 'CTR', fmt: v => pc(v, 2), rate: true, good: true },
  cost_per_conversion_eur: { label: 'Cost per conversion (EUR)', fmt: eur, rate: true, good: false },
  avg_quality_score: { label: 'Quality score', fmt: v => (num(v) === null ? '—' : num(v).toFixed(1)), rate: true, good: true },
  revenue_opportunity_eur: { label: 'Revenue opportunity (EUR)', fmt: eur },
};
const state = { filters: {}, dim: 'account', measure: 'spend_eur', view: 'bars', options: null, data: null, search: '', sort: 'revenue_opportunity_eur', chart: null };
const label = (k, v) => {
  if (k === 'account' && state.options) { const a = (state.options.accounts || []).find(x => x.account_id === v); return a ? `${v} · ${a.vertical}` : v; }
  return v;
};
const qs = (extra = {}) => new URLSearchParams(Object.entries({ ...state.filters, ...extra }).filter(([, v]) => v)).toString();
const scoped = (q) => { const f = Object.entries(state.filters).filter(([, v]) => v); return f.length ? `${q} (for ${f.map(([k, v]) => `${DIM_LABEL[k].toLowerCase()} ${label(k, v)}`).join(', ')})` : q; };

function panel(id, title, sub, ask, body) {
  const el = document.getElementById(id);
  if (el) el.innerHTML = `<div class="panel-head"><div><h3>${esc(title)}</h3>${sub ? `<div class="panel-sub">${sub}</div>` : ''}</div>${ask || ''}</div><div class="panel-body">${body}</div>`;
}
const viewCamps = (extra, title) => `<button class="view-btn sm" data-xp-camps="${esc(JSON.stringify(extra))}" data-title="${esc(title)}">Campaigns</button>`;

async function loadOptions() {
  if (state.options) return state.options;
  const r = await fetch('/api/explorer/options');
  state.options = await r.json();
  if (!r.ok) throw new Error(state.options.error || 'HTTP ' + r.status);
  renderSelects();
  return state.options;
}

function renderSelects() {
  const o = state.options || { dims: {} };
  document.getElementById('xpSelects').innerHTML = FILTERS.map(([k, l]) => `<div class="field"><label for="xpf-${k}">${esc(l)}</label>
    <select id="xpf-${k}" data-f="${k}"><option value="">All</option>${(o.dims[k] || []).map(v => `<option value="${esc(v)}"${state.filters[k] === v ? ' selected' : ''}>${esc(label(k, v))}</option>`).join('')}</select></div>`).join('');
  document.querySelectorAll('#xpSelects select').forEach(s => s.addEventListener('change', () => setFilter(s.dataset.f, s.value)));
}
function renderChips() {
  const f = Object.entries(state.filters).filter(([, v]) => v);
  document.getElementById('xpChips').innerHTML = f.map(([k, v]) => `<button class="xp-chip" data-clear="${k}" title="Remove this filter">${esc(DIM_LABEL[k])}: ${esc(label(k, v))} ×</button>`).join('');
  document.querySelectorAll('#xpChips [data-clear]').forEach(b => b.addEventListener('click', () => setFilter(b.dataset.clear, '')));
}
function setFilter(k, v) {
  if (v) state.filters[k] = v; else delete state.filters[k];
  const sel = document.getElementById('xpf-' + k);
  if (sel) sel.value = v || '';
  if (state.filters[state.dim]) state.dim = FILTERS.map(x => x[0]).find(x => !state.filters[x]) || state.dim;
  loadData();
}

async function loadData() {
  renderChips();
  document.getElementById('xpMatch').textContent = 'Loading…';
  let d;
  try {
    const r = await fetch('/api/explorer/data?' + qs());
    d = await r.json();
    if (!r.ok) throw new Error(d.error || 'HTTP ' + r.status);
  } catch (err) {
    document.getElementById('xpMatch').textContent = 'The figures could not be loaded. Please try again.';
    return;
  }
  state.data = d;
  render(d);
}

function render(d) {
  const t = d.totals || {}, p = d.portfolio || {};
  const filtered = Object.keys(d.applied || {}).length > 0;
  document.getElementById('xpMatch').textContent = `${count(t.campaigns)} of ${count(p.campaigns)} campaigns · ${count(t.accounts)} account${num(t.accounts) === 1 ? '' : 's'}`;
  const share = (k) => (filtered && num(p[k]) ? `<div class="xk-d">${pc((num(t[k]) / num(p[k])) * 100, 0)} of the portfolio</div>` : '');
  const vs = (k, good) => { if (!filtered || num(p[k]) === null || num(t[k]) === null) return '';
    const d1 = num(t[k]) - num(p[k]); const up = good ? d1 >= 0 : d1 <= 0;
    return `<div class="xk-d ${Math.abs(d1) < 0.05 ? '' : up ? 'up' : 'down'}">${d1 >= 0 ? '+' : ''}${d1.toFixed(1)} pts vs portfolio</div>`; };
  const tiles = [
    ['Campaigns', count(t.campaigns), `<div class="xk-d">${count(t.rank_limited)} rank · ${count(t.budget_limited)} budget · ${count(t.healthy)} healthy</div>`],
    ['Spend', eur(t.spend_eur), share('spend_eur')],
    ['Revenue · ROAS', eur(t.revenue_eur), `<div class="xk-d">${roas(t.roas)} ROAS</div>`],
    ['Impression share', pc(t.impression_share_pct), vs('impression_share_pct', true)],
    ['Lost to rank', pc(t.lost_to_rank_pct), vs('lost_to_rank_pct', false)],
    ['Lost to budget', pc(t.lost_to_budget_pct), vs('lost_to_budget_pct', false)],
    ['Clicks · CTR', compact(t.clicks), `<div class="xk-d">${pc(t.ctr_pct, 2)} CTR · ${eur(t.avg_cpc_eur)} CPC</div>`],
    ['Conversions', count(t.conversions), `<div class="xk-d">${eur(t.cost_per_conversion_eur)} per conversion</div>`],
    ['Quality score', num(t.avg_quality_score) === null ? '—' : num(t.avg_quality_score).toFixed(1), '<div class="xk-d">impression-weighted</div>'],
    ['Revenue opportunity', eur(t.revenue_opportunity_eur), share('revenue_opportunity_eur')],
  ];
  document.getElementById('xpKpis').innerHTML = tiles.map(([l, v, sub]) => `<div class="xk"><div class="xk-l">${l}</div><div class="xk-v">${v}</div>${sub || ''}</div>`).join('');
  renderSlicer(d);
  renderShare(d);
  renderConstraint(d);
  renderTypes(d);
  renderTrend(d);
  renderKeywords(d);
  renderTerms(d);
  renderAuction(d);
  renderCampaigns(d);
}

function renderSlicer(d) {
  const el = document.getElementById('xpSlicer');
  const rows = (d.by[state.dim] || []).slice();
  const m = MEASURES[state.measure];
  const pv = (d.portfolio || {})[state.measure];
  rows.sort((a, b) => (num(b[state.measure]) || 0) - (num(a[state.measure]) || 0));
  const max = Math.max(...rows.map(r => num(r[state.measure]) || 0), m.rate && num(pv) ? num(pv) : 0, 1e-9);
  const drillable = !state.filters[state.dim];
  const toneOf = (v) => {
    if (!m.rate || num(pv) === null) return 'brand';
    const better = m.good ? v > num(pv) * 1.05 : v < num(pv) * 0.95;
    const worse = m.good ? v < num(pv) * 0.95 : v > num(pv) * 1.05;
    return better ? 'good' : worse ? 'bad' : 'brand';
  };
  const bars = rows.map(r => { const v = num(r[state.measure]) || 0;
    return `<button class="xs-row${drillable ? '' : ' static'}" ${drillable ? `data-drill="${esc(r.k)}" title="Filter to ${esc(label(state.dim, r.k))}"` : ''}>
      <div class="xs-top"><span class="xs-name">${esc(label(state.dim, r.k))}</span>
        <span class="xs-meta">${count(r.campaigns)} campaigns · ${eur(r.spend_eur)} · ${roas(r.roas)} · ${pc(r.impression_share_pct)} share</span>
        <b class="xs-val">${m.fmt(r[state.measure])}</b></div>
      <div class="hbar-track">${m.rate && num(pv) !== null ? `<span class="hbar-marker" style="left:${Math.min(100, (num(pv) / max) * 100).toFixed(1)}%" title="Portfolio: ${m.fmt(pv)}"></span>` : ''}<span class="hbar-fill t-${toneOf(v)}" style="width:${Math.max(0.5, (v / max) * 100).toFixed(1)}%"></span></div></button>`; }).join('');
  const table = `<div class="table-scroll flat"><table class="nice"><thead><tr><th>${esc(DIM_LABEL[state.dim])}</th><th>Campaigns</th><th>Spend</th><th>Revenue</th><th>ROAS</th><th>Impression share</th><th>Lost to rank</th><th>Lost to budget</th><th>CTR</th><th>Cost / conv.</th><th>Opportunity</th><th></th></tr></thead><tbody>
    ${rows.map(r => `<tr><td>${esc(label(state.dim, r.k))}</td><td>${count(r.campaigns)}</td><td>${eur(r.spend_eur)}</td><td>${eur(r.revenue_eur)}</td><td>${roas(r.roas)}</td><td>${pc(r.impression_share_pct)}</td><td>${pc(r.lost_to_rank_pct)}</td><td>${pc(r.lost_to_budget_pct)}</td><td>${pc(r.ctr_pct, 2)}</td><td>${eur(r.cost_per_conversion_eur)}</td><td>${eur(r.revenue_opportunity_eur)}</td><td>${viewCamps({ [state.dim]: r.k }, `${label(state.dim, r.k)}: campaigns`)}</td></tr>`).join('')}</tbody></table></div>`;
  const best = rows[0], worst = rows[rows.length - 1];
  el.innerHTML = `<div class="panel-head"><div><div class="xs-kicker">Dimension &amp; measure</div><h3>Analytical exploration workspace</h3>
      <div class="panel-sub">${best && worst && rows.length > 1 ? `${esc(m.label)}: highest <b>${esc(label(state.dim, best.k))}</b> (${m.fmt(best[state.measure])}), lowest <b>${esc(label(state.dim, worst.k))}</b> (${m.fmt(worst[state.measure])})${m.rate && num(pv) !== null ? ` · portfolio ${m.fmt(pv)} (marker)` : ''}.` : ''}</div></div>
    <div class="xs-ctl">
      <label>Dimension <select id="xsDim">${FILTERS.map(([k]) => `<option value="${k}"${k === state.dim ? ' selected' : ''}>${esc(DIM_LABEL[k])}</option>`).join('')}</select></label>
      <label>Measure <select id="xsMeasure">${Object.entries(MEASURES).map(([k, v]) => `<option value="${k}"${k === state.measure ? ' selected' : ''}>${esc(v.label)}</option>`).join('')}</select></label>
      <div class="seg-ctl xs-view"><button data-v="bars" class="${state.view === 'bars' ? 'on' : ''}">Bars</button><button data-v="table" class="${state.view === 'table' ? 'on' : ''}">Table</button></div>
      ${askBtn(scoped(`Compare ${m.label.toLowerCase()} by ${DIM_LABEL[state.dim].toLowerCase()} and explain what drives the differences`))}
    </div></div>
    <div class="panel-body">${rows.length ? (state.view === 'table' ? table : `<div class="xs-list">${bars}</div>`) : '<div class="empty-note">No campaigns match these filters.</div>'}
    ${drillable && rows.length > 1 && state.view === 'bars' ? '<div class="panel-note">Click a bar to filter everything on this page to it.</div>' : ''}</div>`;
  el.querySelector('#xsDim').addEventListener('change', e => { state.dim = e.target.value; renderSlicer(state.data); });
  el.querySelector('#xsMeasure').addEventListener('change', e => { state.measure = e.target.value; renderSlicer(state.data); });
  el.querySelectorAll('.xs-view button').forEach(b => b.addEventListener('click', () => { state.view = b.dataset.v; renderSlicer(state.data); }));
  el.querySelectorAll('[data-drill]').forEach(b => b.addEventListener('click', () => setFilter(state.dim, b.dataset.drill)));
}

const stack = (won, budget, rank) => `<div class="stackbar"><span class="sb-won" style="width:${Math.max(0, num(won) || 0)}%"></span><span class="sb-budget" style="width:${Math.max(0, num(budget) || 0)}%"></span><span class="sb-rank" style="width:${Math.max(0, num(rank) || 0)}%"></span></div>`;
function renderShare(d) {
  const rows = d.by.account || [];
  panel('xpShare', 'Impression share won and lost, by account', 'Weighted by eligible impressions. Blue: won · amber: lost to budget · red: lost to rank.',
    askBtn(scoped('Where is impression share being lost, to budget or to rank, and what should change?')),
    rows.map(r => `<div class="sl-row"><div class="sl-top"><span><b>${esc(label('account', r.k))}</b></span><span>${pc(r.impression_share_pct)} won · ${pc(r.lost_to_rank_pct, 0)} rank · ${pc(r.lost_to_budget_pct, 0)} budget</span></div>${stack(r.impression_share_pct, r.lost_to_budget_pct, r.lost_to_rank_pct)}</div>`).join('')
      || '<div class="empty-note">No campaigns match these filters.</div>');
}
function renderConstraint(d) {
  const rows = d.by.constraint || [];
  const max = Math.max(...rows.map(r => num(r.campaigns) || 0), 1);
  panel('xpConstraint', 'What limits the campaigns', 'Campaigns by constraint, with their spend and revenue opportunity.',
    askBtn(scoped('Which campaigns are rank-limited or budget-limited, and what is the fix for each group?')),
    rows.map(r => `<div class="hbar"><div class="hbar-top"><span class="hbar-label">${consChip(r.k)} <span class="muted">${count(r.campaigns)} campaigns</span></span><span class="hbar-val">${eur(r.revenue_opportunity_eur)} opportunity</span></div>
      <div class="hbar-track"><span class="hbar-fill t-${r.k === 'Healthy' ? 'good' : r.k === 'Budget-limited' ? 'warn' : 'bad'}" style="width:${((num(r.campaigns) / max) * 100).toFixed(1)}%"></span></div>
      <div class="hbar-sub">${eur(r.spend_eur)} spend · ${roas(r.roas)} ROAS · ${pc(r.impression_share_pct)} share ${viewCamps({ constraint: r.k }, `${r.k} campaigns`)}</div></div>`).join('') || '<div class="empty-note">No campaigns.</div>');
}
function renderTypes(d) {
  const rows = d.by.type || [];
  const max = Math.max(...rows.map(r => num(r.spend_eur) || 0), 1);
  panel('xpTypes', 'Spend, revenue and ROAS by campaign type', 'EUR. Click a type to filter to it.', askBtn(scoped('Which campaign types give the best return, and where should budget move?'), 'chat'),
    rows.map(r => `<button class="xs-row" data-drill-type="${esc(r.k)}"><div class="xs-top"><span class="xs-name">${esc(r.k)}</span><span class="xs-meta">${count(r.campaigns)} campaigns · revenue ${eur(r.revenue_eur)} · ${roas(r.roas)}</span><b class="xs-val">${eur(r.spend_eur)}</b></div>
      <div class="hbar-track"><span class="hbar-fill t-brand" style="width:${((num(r.spend_eur) / max) * 100).toFixed(1)}%"></span></div></button>`).join('') || '<div class="empty-note">No campaigns.</div>');
  document.querySelectorAll('#xpTypes [data-drill-type]').forEach(b => b.addEventListener('click', () => setFilter('type', b.dataset.drillType)));
}
function renderTrend(d) {
  panel('xpTrend', 'Month by month', 'Spend (EUR) and conversions across the report period.', '', '<div class="chart-box"><canvas id="xpTrendChart"></canvas></div>');
  if (state.chart) { try { state.chart.destroy(); } catch { /* ignore */ } }
  const tr = d.trend || [];
  if (!window.Chart || !tr.length) return;
  state.chart = new window.Chart(document.getElementById('xpTrendChart'), { type: 'bar', data: { labels: tr.map(t => t.month_label), datasets: [
    { label: 'Spend (EUR)', data: tr.map(t => num(t.spend_eur)), backgroundColor: '#0B6E99', borderRadius: 6, yAxisID: 'y' },
    { label: 'Conversions', data: tr.map(t => num(t.conversions)), type: 'line', borderColor: '#25E2CC', backgroundColor: '#25E2CC', tension: 0.25, yAxisID: 'y1' }] },
    options: { responsive: true, maintainAspectRatio: false, animation: false, plugins: { legend: { position: 'bottom', labels: { boxWidth: 10 } } },
      scales: { y: { beginAtZero: true }, y1: { beginAtZero: true, position: 'right', grid: { drawOnChartArea: false } } } } });
}
function renderKeywords(d) {
  const rows = (d.keywords || []).slice(0, 14);
  panel('xpKeywords', 'Keywords', `${count((d.keywords || []).length)} keywords in view (detail exists for the campaigns analysts dig into). Flags use the business rules.`,
    askBtn(scoped('Which keywords have high quality scores but low impression share, and which low-quality keywords waste spend?'), 'chat'),
    rows.length ? `<div class="table-scroll flat"><table class="nice"><thead><tr><th>Keyword</th><th>Account</th><th>QS</th><th>Share</th><th>Spend</th><th></th></tr></thead><tbody>
      ${rows.map(k => `<tr><td><b>${esc(k.keyword_text)}</b><div class="muted">${esc(k.campaign_name)}</div></td><td class="mono">${esc(k.account_id)}</td><td>${num(k.quality_score) ?? '—'}</td><td>${pc(k.impression_share_pct, 0)}</td><td>${native(k.spend, k.currency)}</td>
        <td>${String(k.high_quality_low_share_flag) === '1' ? '<span class="xp-tag warn">High QS, low share</span>' : String(k.low_quality_flag) === '1' ? '<span class="xp-tag bad">Low QS</span>' : ''}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty-note">No keyword detail for these campaigns.</div>');
}
function renderTerms(d) {
  const rows = (d.searchTerms || []).slice(0, 14);
  panel('xpTerms', 'Search terms', `${count((d.searchTerms || []).length)} queries in view. Competitor-brand queries with no clicks are wasted impressions.`,
    askBtn(scoped('Which search terms waste impressions, especially competitor-brand terms with no clicks?'), 'chat'),
    rows.length ? `<div class="table-scroll flat"><table class="nice"><thead><tr><th>Search term</th><th>Account</th><th>Impr.</th><th>Clicks</th><th>Conv.</th><th></th></tr></thead><tbody>
      ${rows.map(t => `<tr><td><b>${esc(t.search_term)}</b><div class="muted">${esc(t.campaign_name)}</div></td><td class="mono">${esc(t.account_id)}</td><td>${count(t.impressions)}</td><td>${count(t.clicks)}</td><td>${num(t.conversions) ?? '—'}</td>
        <td>${String(t.zero_click_competitor_flag) === '1' ? '<span class="xp-tag bad">Competitor, 0 clicks</span>' : String(t.is_competitor_brand_term) === 'true' ? '<span class="xp-tag warn">Competitor</span>' : ''}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty-note">No search-term detail for these campaigns.</div>');
}
function renderAuction(d) {
  const rows = d.auction || [];
  panel('xpAuction', 'Competitors in the auction', 'For the accounts in view: who shows up next to us and how often they outrank us.',
    askBtn(scoped('Which competitors outrank our accounts most often, and what does that mean for bids and quality?')),
    rows.length ? `<div class="table-scroll flat"><table class="nice"><thead><tr><th>Account</th><th>Competitor</th><th>Their impression share</th><th>Overlap</th><th>They rank above us</th><th>Top of page: us · them</th><th>We outrank them</th></tr></thead><tbody>
      ${rows.map(x => `<tr><td class="mono">${esc(x.account_id)}</td><td><b>${esc(x.competitor_name)}</b></td><td>${pc(x.competitor_impression_share_pct)}</td><td>${pc(x.overlap_rate_pct)}</td><td>${pc(x.position_above_rate_pct)}</td>
        <td>${pc(x.top_of_page_rate_pct_self)} · ${pc(x.top_of_page_rate_pct_competitor)}</td><td>${pc(x.outranking_share_pct_self)}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty-note">No auction data for these accounts.</div>');
}

const SORTS = { revenue_opportunity_eur: 'Opportunity', spend_eur: 'Spend', roas: 'ROAS', lost_to_rank_pct: 'Lost to rank', lost_to_budget_pct: 'Lost to budget', missed_impressions: 'Missed impressions' };
function renderCampaigns(d) {
  const q = state.search.trim().toLowerCase();
  const rows = (d.campaigns || []).filter(c => !q || `${c.campaign_name} ${c.campaign_id} ${c.account_id} ${c.campaign_type}`.toLowerCase().includes(q))
    .sort((a, b) => (num(b[state.sort]) || 0) - (num(a[state.sort]) || 0));
  const el = document.getElementById('xpCampaigns');
  el.innerHTML = `<div class="panel-head"><div><h3>${count(rows.length)} campaigns</h3><div class="panel-sub">Money in the account's own currency; click a campaign to open it.</div></div>
    <div class="xs-ctl"><input type="search" id="xpSearch" placeholder="Search campaigns" value="${esc(state.search)}">
      <label>Sort <select id="xpSort">${Object.entries(SORTS).map(([k, v]) => `<option value="${k}"${k === state.sort ? ' selected' : ''}>${v}</option>`).join('')}</select></label></div></div>
    <div class="table-scroll"><table class="nice xp-acc"><thead><tr><th>Campaign</th><th>Account</th><th>Type</th><th>Bid strategy</th><th>Constraint</th><th>Spend</th><th>Impression share</th><th>Lost to rank · budget</th><th>ROAS</th><th>Opportunity</th></tr></thead><tbody>
    ${rows.map(c => `<tr class="click" data-open-campaign="${esc(c.campaign_id)}"><td><b>${esc(c.campaign_name)}</b><div class="muted mono">${esc(c.campaign_id)}</div></td><td class="mono">${esc(c.account_id)}</td>
      <td>${esc(c.campaign_type)}<div class="muted">${esc(c.campaign_subtype || '')}</div></td><td>${esc(c.bid_strategy)}</td><td>${consChip(c.constraint_label)}</td><td>${native(c.spend, c.currency)}</td>
      <td>${pc(c.impression_share_pct)}</td><td>${pc(c.lost_to_rank_pct, 0)} · ${pc(c.lost_to_budget_pct, 0)}</td><td>${roas(c.roas)}</td>
      <td>${num(c.revenue_opportunity) ? `<b>${native(c.revenue_opportunity, c.currency)}</b>` : '<span class="muted">—</span>'}</td></tr>`).join('')}</tbody></table></div>`;
  const s = el.querySelector('#xpSearch');
  s.addEventListener('input', () => { state.search = s.value; renderCampaigns(state.data); const n = document.getElementById('xpSearch'); n.focus(); n.setSelectionRange(n.value.length, n.value.length); });
  el.querySelector('#xpSort').addEventListener('change', e => { state.sort = e.target.value; renderCampaigns(state.data); });
}

document.getElementById('xpReset').addEventListener('click', () => { state.filters = {}; state.search = ''; renderSelects(); loadData(); });
document.getElementById('xpExport').addEventListener('click', () => {
  const rows = state.data?.campaigns || [];
  if (!rows.length) return;
  const cols = Object.keys(rows[0]);
  const cell = v => (v === null || v === undefined ? '' : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
  const f = Object.entries(state.filters).map(([k, v]) => `${k}=${v}`).join('; ') || 'no filters';
  const csv = [`# LensS Microsoft Ads campaigns (${f})`, cols.join(','), ...rows.map(r => cols.map(c => cell(r[c])).join(','))].join('\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  a.download = 'lenss-campaigns.csv';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});
document.getElementById('tab-explorer').addEventListener('click', (e) => {
  const b = e.target.closest('[data-xp-camps]');
  if (!b || !window.showCampaignList) return;
  const extra = JSON.parse(b.dataset.xpCamps || '{}');
  window.showCampaignList({ url: '/api/explorer/campaigns?' + qs(extra), title: b.dataset.title || 'Campaigns',
    rule: 'The current Explorer filters plus this item.', file: 'lenss-explorer-campaigns' });
});

let loaded = false;
window.loadExplorer = async () => {
  if (loaded) return;
  loaded = true;
  try { await loadOptions(); await loadData(); } catch (err) {
    loaded = false;
    document.getElementById('xpMatch').textContent = 'The Explorer could not be loaded. Please try again.';
  }
};
})();
