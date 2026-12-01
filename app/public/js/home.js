// ---------------------------------------------------------------- Command Center
// Two personas, picked in the top bar (shown only on this tab; Executive on every visit):
//   Executive        the pilot portfolio: how each account is doing, why it isn't spending more,
//                    which campaigns to fix first and why customers should act now.
//   Account manager  one account (all its campaigns and its recommendation email, laid out as a page)
//                    or, with a campaign picked, that campaign alone.
// Every figure comes from the certified gold views (no AI computes them); the email copy was written by
// the recommendation pipeline's model around those figures. Each panel has an "Ask LensS" link.
(() => {
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
/** The email copy marks figures with <b></b>: keep exactly those tags, escape everything else. */
const rich = s => esc(s).replace(/&lt;(\/?)b&gt;/g, '<$1b>');
const num = v => (v === null || v === undefined || v === '' ? null : Number(v));
const SYM = { EUR: '€', GBP: '£' };
/** €198.5K, £254K, €940; cur is the account's currency (EUR when omitted: portfolio totals). */
function money(v, cur = 'EUR', digits = 1) {
  const n = num(v);
  if (n === null || Number.isNaN(n)) return '—';
  const s = SYM[cur] || (cur ? cur + ' ' : '');
  const a = Math.abs(n);
  if (a >= 1e6) return s + (n / 1e6).toFixed(2) + 'M';
  if (a >= 1e4) return s + (n / 1e3).toFixed(a >= 1e5 ? 0 : digits) + 'K';
  return s + Math.round(n).toLocaleString('en-GB');
}
/** Exactly as the email writes it: "GBP 254,019". */
const moneyFull = (v, sym) => (num(v) === null ? '—' : `${sym} ${Math.round(num(v)).toLocaleString('en-GB')}`);
const pc = (v, d = 1) => (num(v) === null ? '—' : num(v).toFixed(d) + '%');           // values already in percent
const count = v => (num(v) === null ? '—' : Math.round(num(v)).toLocaleString('en-GB'));
const compact = v => { const n = num(v); if (n === null) return '—'; const a = Math.abs(n);
  return a >= 1e6 ? (n / 1e6).toFixed(2) + 'M' : a >= 1e4 ? (n / 1e3).toFixed(0) + 'K' : count(n); };
const roas = v => (num(v) === null ? '—' : num(v).toFixed(1) + 'x');
const signed = (v, d = 1) => (num(v) === null ? '—' : (num(v) >= 0 ? '+' : '') + num(v).toFixed(d) + '%');
const ACCENT = { Insurance: '#2E4057', Retail: '#B0413E', Travel: '#4C7A8C' };
const CONS = { 'rank-constrained': ['rank', 'Rank-constrained'], 'budget-constrained': ['budget', 'Budget-constrained'],
  'healthy-demand-surge': ['healthy', 'Healthy, demand surge'], 'Rank-limited': ['rank', 'Rank-limited'],
  'Budget-limited': ['budget', 'Budget-limited'], Healthy: ['healthy', 'Healthy'] };
const consChip = c => { const [k, l] = CONS[c] || ['healthy', c || '—']; return `<span class="cons ${k}">${esc(l)}</span>`; };

const ICONS = {
  cash: '<path d="M3 7h18v10H3z"/><circle cx="12" cy="12" r="2.5"/><path d="M6 10v4M18 10v4"/>',
  target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="0.8"/>',
  gap: '<path d="M4 18l6-6 4 4 6-8"/><path d="M15 8h5v5"/>',
  pulse: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  check: '<path d="M5 12l5 5L20 7"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  click: '<path d="M9 9l11 4-5 2-2 5z"/><path d="M5 3v3M3 5h3M5.5 9.5 3.5 11.5"/>',
  alert: '<path d="M12 3l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
  spark: '<path d="M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9z"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
  download: '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>',
  back: '<path d="M15 18l-6-6 6-6"/>',
  layers: '<path d="M12 3 3 8l9 5 9-5z"/><path d="m3 13 9 5 9-5"/>',
  slip: '<path d="M4 6l7 7 4-4 5 5"/><path d="M20 10v4h-4"/>',
  users: '<circle cx="9" cy="8" r="3"/><path d="M3 20a6 6 0 0 1 12 0"/><circle cx="17" cy="9" r="2.5"/><path d="M15 20a5 5 0 0 1 6-4.8"/>',
};
const icon = (name, cls = '') => `<svg class="ico ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ''}</svg>`;
const askBtn = (q, mode = 'agent', label = 'Ask LensS') =>
  `<button class="ask-link" data-ask="${esc(q)}" data-mode="${mode}">${icon('spark', 'ico-xs')}${label}</button>`;
function panel(id, title, sub, ask, body) {
  const el = typeof id === 'string' ? document.getElementById(id) : id;
  if (!el) return;
  el.innerHTML = `<div class="panel-head"><div><h3>${esc(title)}</h3>${sub ? `<div class="panel-sub">${sub}</div>` : ''}</div>${ask ? askBtn(ask.q, ask.mode) : ''}</div><div class="panel-body">${body}</div>`;
}
function bar(label, value, scale, shown, t = 'brand', sub = '') {
  const w = Math.max(0, Math.min(100, ((num(value) || 0) / (scale || 1)) * 100));
  return `<div class="hbar"><div class="hbar-top"><span class="hbar-label">${label}</span><span class="hbar-val">${shown}</span></div>
    <div class="hbar-track"><span class="hbar-fill t-${t}" style="width:${w.toFixed(1)}%"></span></div>${sub ? `<div class="hbar-sub">${sub}</div>` : ''}</div>`;
}
const xkpi = (label, value, sub, ic, why = '', toneCls = '') =>
  `<div class="xkpi ${toneCls}"><div class="xkpi-top">${icon(ic, 'ico-sm')}${esc(label)}</div><div class="xkpi-v">${value}</div><div class="xkpi-s">${sub}</div>${why ? `<div class="xkpi-why">${why}</div>` : ''}</div>`;
const stack = (won, budget, rank) => `<div class="stackbar" title="Won ${pc(won)} · lost to budget ${pc(budget)} · lost to rank ${pc(rank)}">
  <span class="sb-won" style="width:${Math.max(0, num(won) || 0)}%"></span><span class="sb-budget" style="width:${Math.max(0, num(budget) || 0)}%"></span><span class="sb-rank" style="width:${Math.max(0, num(rank) || 0)}%"></span></div>`;
const stackLegend = '<div class="sb-legend"><span><i class="sb-won"></i>Won (impression share)</span><span><i class="sb-budget"></i>Lost to budget</span><span><i class="sb-rank"></i>Lost to rank (bid and quality)</span></div>';
const skel = '<div class="skel skel-h"></div><div class="skel"></div><div class="skel"></div><div class="skel short"></div>';

function greeting() {
  const h = new Date().getHours();
  const part = h < 12 ? 'Good Morning' : h < 17 ? 'Good Afternoon' : 'Good Evening';
  return window.userFirstName ? `${part}, ${window.userFirstName}` : part;
}
document.addEventListener('lenss:user', () => { const g = document.getElementById('heroGreeting'); if (g) g.textContent = greeting(); });

// ---------------------------------------------------------------- data
let SUMMARY = null, OVERVIEW = null;
const getJson = async (url) => { const r = await fetch(url); const d = await r.json(); if (!r.ok) throw new Error(d.error || 'HTTP ' + r.status); return d; };
const overviewReady = getJson('/api/dashboard/overview').then(d => (OVERVIEW = d));
const summaryReady = getJson('/api/dashboard/summary').then(d => (SUMMARY = d));
const accountsOf = () => (OVERVIEW?.accounts || []);
const campaignsOf = (aid) => (OVERVIEW?.campaigns || []).filter(c => !aid || c.account_id === aid);
const ruleVal = (name, fallback) => { const v = num((OVERVIEW?.rules || SUMMARY?.rules || {})[name]); return v === null ? fallback : v; };

// ---------------------------------------------------------------- KPI dictionary
const KPI_DICT = () => [
  ['Spend', 'What the account bought this quarter.', 'Sum of campaign spend for the report period, in the account\'s currency. Portfolio totals are in EUR (GBP × ' + ruleVal('fx_gbp_to_eur', 1.17) + ', a fixed rate in the business rules).'],
  ['ROAS', 'Return on ad spend.', 'Revenue ÷ spend.'],
  ['Impression share (won)', 'How much of the demand the account is eligible for it actually shows up for.', 'Impressions ÷ eligible impressions; at account and portfolio level weighted by eligible impressions (never an average of campaign percentages).'],
  ['Lost to budget / lost to rank', 'Why the rest is missed.', 'The platform\'s impression share lost because the daily budget ran out, and lost to ad rank (bid and quality), weighted by eligible impressions.'],
  ['Missed impressions', 'Eligible impressions the ads did not show for.', 'Eligible impressions − impressions.'],
  ['Constraint (campaign)', 'What limits a campaign.', `Rank-limited: ≥ ${ruleVal('rank_limited_lost_pct', 25)}% lost to rank and more than to budget. Budget-limited: ≥ ${ruleVal('budget_limited_lost_pct', 10)}% lost to budget. Otherwise Healthy.`],
  ['Constraint (account)', 'What limits the account as a whole.', 'The recommendation pipeline\'s diagnosis: rank-constrained (has budget, loses auctions), budget-constrained (the daily budget caps it) or healthy with a demand surge.'],
  ['Revenue opportunity', 'What closing the gap is worth this quarter.', 'Additional impressions at the vertical\'s benchmark impression share × the account\'s own click rate × conversion rate × order value. Computed in Python from the campaign data, never by AI; split across the material campaigns.'],
  ['Material campaigns', 'The campaigns behind the missed opportunity.', `The smallest set of the account's campaigns, ranked by missed impressions, that covers ${Math.round(ruleVal('materiality_cutoff', 0.7) * 100)}% of its missed impressions.`],
  ['Budget utilisation', 'How much of the daily budget the campaign uses.', `As reported by the platform; under ${ruleVal('underspend_utilization_pct', 60)}% counts as under-spending. Account level is weighted by daily budget.`],
  ['High-quality, low-share keyword', 'A bid problem, not a quality problem.', `Quality score ≥ ${ruleVal('high_quality_score', 8)} but impression share < ${ruleVal('low_keyword_share_pct', 20)}%.`],
  ['Market check', 'Independent evidence that a fix matters now.', 'A fact from one of four market-research reports, matched to a recommendation by the pipeline (TF-IDF ranking, then the model), always stated against the account\'s own number.'],
];
function openKpiDict() {
  const asOf = OVERVIEW?.asOf || SUMMARY?.asOf || '';
  document.getElementById('kpiDictBody').innerHTML = `<p class="score-reason">Pilot scope: three advertiser accounts and their campaigns for ${esc(SUMMARY?.report_period || 'the report period')}${asOf ? `, data as of ${esc(asOf)}` : ''}. Every figure comes from certified views; no AI computes them. All data is synthetic for the pilot.</p>
    <table class="mini kpi-table"><thead><tr><th>Metric</th><th>Why it matters</th><th>How it is calculated</th></tr></thead><tbody>
    ${KPI_DICT().map(([m, w, c]) => `<tr><td><b>${esc(m)}</b></td><td>${esc(w)}</td><td>${esc(c)}</td></tr>`).join('')}</tbody></table>`;
  document.getElementById('kpiDict').showModal();
}
['kpiDictBtn', 'kpiDictBtn2'].forEach(id => document.getElementById(id)?.addEventListener('click', openKpiDict));
document.getElementById('kpiDictClose').addEventListener('click', () => document.getElementById('kpiDict').close());
document.getElementById('kpiDict').addEventListener('click', (e) => { if (e.target.id === 'kpiDict') e.target.close(); });
const setTake = (id, html) => { const el = document.getElementById(id); if (el) el.innerHTML = html; };

// ================================================================= EXECUTIVE
// The LensS Collections story, for ad-seller outreach: one page, five chapters, each answering one question
// and leading to the next. Every figure says how it is made where it is read ("X of Y", "A ÷ B"), the hero
// note works the headline out with the real numbers, and every card opens the campaigns behind it.
const listBtn = (list, label, value = '', title = '', sm = true) =>
  `<button class="view-btn${sm ? ' sm' : ''}" data-list="${list}" data-value="${esc(value)}" data-title="${esc(title || label)}">${esc(label)}</button>`;
const ofN = (a, b) => (num(a) === null ? '—' : `${compact(a)} of ${compact(b)}`);
const constraintWords = { 'rank-constrained': 'loses auctions on rank', 'budget-constrained': 'runs out of budget', 'healthy-demand-surge': 'healthy, demand surge' };

/** 1. Are the accounts getting the traffic they could? The verdict, the share of searches won, and the opportunity. */
function renderHero(s, o = {}) {
  document.getElementById('heroGreeting').textContent = greeting();
  document.getElementById('heroSub').innerHTML = `Our <b>${count(s.accounts)}</b> pilot accounts showed up for only <b>${pc(s.impression_share_pct)}</b> of the searches they were eligible for in ${esc(s.report_period || 'the quarter')}: ` +
    `<b>${pc(s.lost_to_rank_pct)}</b> went to competitors with a better ad rank and <b>${pc(s.lost_to_budget_pct)}</b> was cut off by budget. ` +
    `Winning each vertical's benchmark share is worth about <b>${money(s.revenue_opportunity_eur)}</b> more revenue.`;
  document.getElementById('heroProgress').innerHTML = `${stack(s.impression_share_pct, s.lost_to_budget_pct, s.lost_to_rank_pct)}
    <div class="hp-legend"><span><b>${pc(s.impression_share_pct)}</b> won · <b>${pc(s.lost_to_budget_pct)}</b> lost to budget · <b>${pc(s.lost_to_rank_pct)}</b> lost to rank</span><span>${ofN(s.impressions, s.eligible_impressions)} eligible impressions</span></div>`;
  document.getElementById('heroStats').innerHTML = [
    ['Spend this quarter', money(s.spend_eur), `${money(s.spend_prior_period_eur)} last quarter · ${signed(s.spend_qoq_change_pct, 0)}`, 'cash'],
    ['Return on ad spend', roas(s.roas), `${money(s.revenue_eur)} revenue ÷ ${money(s.spend_eur)} spend`, 'gap'],
    ['Impression share won', pc(s.impression_share_pct), `${ofN(s.impressions, s.eligible_impressions)} eligible impressions`, 'eye'],
    ['Revenue opportunity', money(s.revenue_opportunity_eur), `+${compact(s.additional_impressions)} impressions · +${compact(s.additional_clicks)} clicks at benchmark share`, 'target'],
  ].map(([l, v, sub, ic]) => `<div class="hs"><div class="hs-ico">${icon(ic)}</div><div><div class="hs-l">${l}</div><div class="hs-v">${v}</div><div class="hs-s">${sub}</div></div></div>`).join('');
  const accts = o.accounts || [];
  const when = (v) => { const d = v ? new Date(String(v).replace(' ', 'T') + 'Z') : null; return d && !isNaN(d) ? d.toLocaleString() : v; };
  document.getElementById('heroNote').innerHTML = (accts.length
    ? `<div><b>How the opportunity is worked out:</b> for each account, the extra impressions it would win at its vertical's benchmark share × its own click rate × conversion rate × average order value. ` +
      `${accts.map(a => `${esc(a.vertical)} ${money(a.revenue_opportunity, a.currency)}`).join(' + ')} = ${money(s.revenue_opportunity_eur)}` +
      `${accts.some(a => a.currency === 'GBP') ? ` (GBP × ${ruleVal('fx_gbp_to_eur', 1.17)} for the EUR total)` : ''}. Computed from the campaign data, not by AI; a sizing, not a forecast.</div>`
    : '') + (s.data_refreshed_at ? `<div class="hero-refresh">Data refreshed on ${esc(when(s.data_refreshed_at))}</div>` : '');
}

/** The five chapters in five plain lines, plus a bottom line. Each line jumps to its chapter. */
function renderExecSummary(s, o) {
  const accts = o.accounts || [];
  if (!accts.length) return;
  const rank = accts.filter(a => a.primary_constraint === 'rank-constrained').length;
  const budgetAcc = accts.find(a => a.primary_constraint === 'budget-constrained');
  const top = accts[0];
  const topCamp = (o.priority || [])[0];
  const kw = (o.issues || {}).keywords || {};
  document.getElementById('execSumBottom').innerHTML = `<span class="es-bl">Bottom line</span>${esc(rank >= accts.length / 2
    ? `${rank} of ${accts.length} accounts have budget but lose auctions on bid and quality: the conversation is about bids and ad quality, not more spend.`
    : 'Most accounts run out of budget: the conversation is about raising budgets where the return is proven.')}`;
  const rows = [
    ['ch1', 'Where we stand', `${pc(s.impression_share_pct)} of eligible searches won; ${pc(s.lost_to_rank_pct)} lost to competitors on rank and ${pc(s.lost_to_budget_pct)} to budget.`,
      money(s.revenue_opportunity_eur), 'revenue opportunity', 'good'],
    ['ch2', 'The accounts', `${money(s.spend_eur)} spent (${signed(s.spend_qoq_change_pct, 0)} on last quarter) at ${roas(s.roas)} ROAS across ${count(s.accounts)} accounts and ${count(s.campaigns)} campaigns; ${top.vertical} has the most at stake.`,
      money(top.revenue_opportunity, top.currency), `at stake in ${top.vertical}`, 'bad'],
    ['ch3', 'What is holding them back', `${rank} of ${accts.length} accounts lose auctions on bid and quality${budgetAcc ? `; ${budgetAcc.vertical} runs out of budget` : ''}. ${count(kw.high_quality_low_share)} strong keywords sit below ${ruleVal('low_keyword_share_pct', 20)}% share.`,
      count(s.rank_limited_campaigns), 'rank-limited campaigns', 'bad'],
    ['ch4', 'What to fix first', `${count((o.priority || []).length)} campaigns carry the opportunity${topCamp ? `, led by ${topCamp.campaign_name} (${topCamp.account_id})` : ''}.`,
      topCamp ? money(topCamp.revenue_opportunity, topCamp.currency) : '—', 'top campaign', 'warn'],
    ['ch5', 'Why act now', `${count((o.whyNow || []).length)} market facts, each set against the account's own number, back the ${count(s.accounts)} emails.`,
      count(s.recommendations), 'recommendations ready', 'good'],
  ];
  document.getElementById('execSumList').innerHTML = rows.map(([id, label, line, fig, figLabel, tone], i) => `
    <li><a class="es-row" href="#${id}">
      <span class="es-n">${i + 1}</span>
      <span class="es-text"><span class="es-label">${esc(label)}</span><span class="es-line">${esc(line)}</span></span>
      <span class="es-fig es-${tone}"><b>${fig}</b><small>${esc(figLabel)}</small></span></a></li>`).join('');
}

/** 2. How is each account doing? The portfolio's vital signs, then each account. */
function renderBookHealth(s, o) {
  const accts = o.accounts || [];
  const budgetAcc = accts.find(a => a.primary_constraint === 'budget-constrained');
  const rankAcc = accts.filter(a => a.primary_constraint === 'rank-constrained');
  setTake('ch2Take', `<b>${money(s.spend_eur)}</b> spent across <b>${count(s.accounts)}</b> accounts and <b>${count(s.campaigns)}</b> campaigns, ${signed(s.spend_qoq_change_pct, 0)} on last quarter, at <b>${roas(s.roas)}</b> ROAS. ` +
    `${rankAcc.map(a => a.vertical).join(' and ')} ${rankAcc.length === 1 ? 'has' : 'have'} budget but lose${rankAcc.length === 1 ? 's' : ''} auctions on rank` +
    `${budgetAcc ? `; ${esc(budgetAcc.vertical)} runs out of budget` : ''}: the same spend problem has a different fix in each account.`);
  const card = (ic, label, value, sub, why, t, view = '') => `
    <div class="xkpi${t ? ' x-' + t : ''}" title="${esc(why)}">
      <div class="xkpi-top">${icon(ic, 'ico-sm')}<span>${label}</span></div>
      <div class="xkpi-v">${value}</div>
      <div class="xkpi-s">${sub}</div>
      <div class="xkpi-why">${esc(why)}</div>${view}
    </div>`;
  document.getElementById('execKpis').innerHTML = [
    card('cash', 'Spend', money(s.spend_eur), `${money(s.spend_prior_period_eur)} last quarter (${signed(s.spend_qoq_change_pct, 0)})`, 'What the accounts bought this quarter'),
    card('gap', 'Return on ad spend', roas(s.roas), `${money(s.revenue_eur)} revenue ÷ ${money(s.spend_eur)} spend`, 'What each euro of spend earned'),
    card('eye', 'Impression share', pc(s.impression_share_pct), `${ofN(s.impressions, s.eligible_impressions)} eligible impressions won`, 'How much of the demand they show up for', 'bad', listBtn('all', 'View campaigns', '', 'All campaigns')),
    card('alert', 'Lost to rank', pc(s.lost_to_rank_pct), `of eligible impressions · ${count(s.rank_limited_campaigns)} campaigns lose ≥ ${ruleVal('rank_limited_lost_pct', 25)}% to rank`, 'Outbid or out-qualified by competitors', 'bad', listBtn('rank_limited', 'View campaigns', '', 'Rank-limited campaigns')),
    card('pulse', 'Lost to budget', pc(s.lost_to_budget_pct), `of eligible impressions · ${count(s.budget_limited_campaigns)} campaigns lose ≥ ${ruleVal('budget_limited_lost_pct', 10)}% to budget`, 'The daily budget ran out', 'warn', listBtn('budget_limited', 'View campaigns', '', 'Budget-limited campaigns')),
  ].join('');
  document.getElementById('execKpis2').innerHTML = [
    card('click', 'Clicks', compact(s.clicks), `from ${compact(s.impressions)} impressions`, 'People who clicked an ad'),
    card('check', 'Conversions', count(s.conversions), `from ${compact(s.clicks)} clicks`, 'Sales and leads the ads brought in'),
    card('cash', 'Daily budget', money(s.daily_budget_eur), `set across ${count(s.campaigns)} campaigns`, 'What the accounts allow per day'),
    card('mail', 'Recommendations', count(s.recommendations), `${count(s.high_priority_recommendations)} high priority, in ${count(s.accounts)} emails`, 'Ready to send to the customers'),
  ].join('');
  // Each account: where its impression share goes, what it earns and what is at stake.
  panel('pnlAccountsSnap', 'Account snapshot', 'Share won, lost to budget and lost to rank, weighted by eligible impressions. Open an account for its campaigns and its email.',
    { q: 'For each account, how much impression share is won, lost to budget and lost to rank, and what does that mean for the recommendation?', mode: 'chat' },
    `<div class="table-scroll flat"><table class="mini risk-table"><thead><tr><th>Account</th><th>What limits it</th><th>Where its eligible impressions go</th><th>Spend · ROAS</th><th>Share won (benchmark)</th><th>Opportunity</th><th></th></tr></thead><tbody>
    ${accts.map(a => `<tr><td><b>${esc(a.vertical)} · ${esc(a.country)}</b><div class="muted mono">${esc(a.account_id)} · ${count(a.campaigns)} campaigns</div></td>
      <td>${consChip(a.primary_constraint)}</td>
      <td style="min-width:180px">${stack(a.impression_share_pct, a.lost_to_budget_pct, a.lost_to_rank_pct)}<div class="muted" style="font-size:11.5px;margin-top:4px">${pc(a.impression_share_pct, 0)} won · ${pc(a.lost_to_budget_pct, 0)} budget · ${pc(a.lost_to_rank_pct, 0)} rank</div></td>
      <td>${money(a.spend, a.currency)} · ${roas(a.roas)}</td><td>${pc(a.impression_share_pct)} <span class="muted">(${pc(a.benchmark_impression_share_pct, 0)})</span></td>
      <td><b>${money(a.revenue_opportunity, a.currency)}</b></td>
      <td class="nowrap">${listBtn('account', 'Campaigns', a.account_id, `${a.vertical} campaigns`)} <button class="view-btn sm" data-open-account="${esc(a.account_id)}">Open account</button></td></tr>`).join('')}
    </tbody></table></div>${stackLegend}`);
}

/** 3. What is holding them back? The issues, ranked by how much traffic or money they cost. */
function renderIssues(s, o) {
  const iss = o.issues || {};
  const kw = iss.keywords || {}, neg = iss.negatives || {}, st = iss.searchTerms || {};
  const accts = o.accounts || [];
  const rankAccts = accts.filter(a => a.primary_constraint === 'rank-constrained');
  const budgetAcc = accts.find(a => a.primary_constraint === 'budget-constrained');
  setTake('ch3Take', `<b>Ad rank, not budget, is the main problem:</b> ${pc(s.lost_to_rank_pct)} of eligible impressions go to competitors with a better ad rank, against ${pc(s.lost_to_budget_pct)} cut off by budget. ` +
    `Under that: <b>${count(kw.high_quality_low_share)}</b> strong keywords stuck at low share, <b>${count(neg.conflicts)}</b> negative keywords blocking the accounts' own, and competitor-brand searches nobody clicks.`);
  const zcShare = num(st.term_impressions) ? (100 * num(st.zero_click_impressions)) / num(st.term_impressions) : null;
  const issues = [
    { sev: 'Critical', ic: 'alert', view: listBtn('rank_limited', `View ${count(s.rank_limited_campaigns)} rank-limited campaigns`, '', 'Rank-limited campaigns', false),
      title: 'The accounts lose auctions on ad rank', metric: pc(s.lost_to_rank_pct),
      body: `Of ${compact(s.eligible_impressions)} eligible impressions, ${compact(s.missed_impressions)} were missed, most to competitors with a higher ad rank (bid × quality). ` +
        `${rankAccts.map(a => `${a.vertical} loses ${pc(a.lost_to_rank_pct, 0)} of its eligible impressions to rank`).join(' and ')}; ${count(s.rank_limited_campaigns)} campaigns lose ${ruleVal('rank_limited_lost_pct', 25)}% or more.`,
      driver: 'Bids below competitors on the best keywords, and below-average expected click rate.',
      q: 'Why are the accounts losing so much impression share to ad rank, and what should change?' },
    budgetAcc && { sev: 'High', ic: 'pulse', view: listBtn('account', `View ${budgetAcc.vertical} campaigns`, budgetAcc.account_id, `${budgetAcc.vertical} campaigns`, false),
      title: `${budgetAcc.vertical} runs out of budget`, metric: pc(budgetAcc.lost_to_budget_pct),
      body: `${budgetAcc.vertical} (${budgetAcc.account_id}) loses ${pc(budgetAcc.lost_to_budget_pct)} of its eligible impressions because its daily budget (${money(budgetAcc.daily_budget, budgetAcc.currency)}) runs out; ` +
        `its campaigns use ${pc(budgetAcc.budget_utilization_pct, 0)} of their budget and earn ${roas(budgetAcc.roas)} ROAS.`,
      driver: 'Daily budget caps set below the demand the campaigns could win.',
      q: `Why is the ${budgetAcc.vertical} account losing impression share to budget, and how much more budget would it need?` },
    { sev: 'High', ic: 'gap', view: `<button class="view-btn" data-tab-jump="explorer">See the keywords in Explorer</button>`,
      title: 'Strong keywords stuck at low share', metric: `${count(kw.high_quality_low_share)} keywords`,
      body: `${ofN(kw.high_quality_low_share, kw.keywords)} keywords analysed have a quality score of ${ruleVal('high_quality_score', 8)} or more but under ${ruleVal('low_keyword_share_pct', 20)}% impression share: a bid problem, not a quality one. ` +
        `${count(kw.low_quality)} more score ${ruleVal('low_quality_score', 5)} or less and cost more per conversion.`,
      driver: 'Manual or capped bids on the keywords that would convert best.',
      q: 'Which keywords have high quality scores but low impression share, and which low-quality keywords waste spend?' },
    { sev: 'Medium', ic: 'slip', view: `<button class="view-btn" data-tab-jump="explorer">See them in Explorer</button>`,
      title: "The accounts' own negatives block their keywords", metric: `${compact(neg.blocked_impressions)} impressions`,
      body: `${count(neg.conflicts)} negative keywords in ${count(neg.accounts)} accounts block the accounts' own active keywords: an estimated ${compact(neg.blocked_impressions)} impressions this quarter.`,
      driver: 'Broad negatives (such as "free" or "jobs") added without checking the keyword list.',
      q: "Which negative keywords are blocking the accounts' own keywords, and how many impressions do they block?" },
    { sev: 'Medium', ic: 'users', view: `<button class="view-btn" data-tab-jump="explorer">See the search terms</button>`,
      title: 'Competitor-brand searches nobody clicks', metric: `${compact(st.zero_click_impressions)} impressions`,
      body: `${count(st.zero_click_terms)} competitor-brand search terms drew ${compact(st.zero_click_impressions)} impressions with no clicks` +
        `${zcShare !== null ? ` (${pc(zcShare, 0)} of the ${compact(st.term_impressions)} search-term impressions analysed)` : ''}.`,
      driver: 'Broad match catching competitor names.',
      q: 'Which competitor-brand search terms show our ads but get no clicks, and what should we do about them?' },
  ].filter(Boolean);
  document.getElementById('issues').innerHTML = issues.map((c, i) => `
    <div class="prio issue sev-${c.sev.toLowerCase()}">
      <div class="prio-top"><span class="prio-rank">${i + 1}</span><span class="sev-tag">${c.sev}</span><span class="prio-metric">${c.metric}</span></div>
      <div class="prio-title">${icon(c.ic, 'ico-sm')} ${esc(c.title)}</div>
      <div class="prio-body">${esc(c.body)}</div>
      <div class="issue-driver"><b>Likely driver:</b> ${esc(c.driver)}</div>
      <div class="card-btns">${c.view}${askBtn(c.q, 'agent', 'Ask LensS why')}</div>
    </div>`).join('');
}

/** 4. What should we fix first? The steps, most valuable first; together they are the plan. */
function renderActionCenter(s, o) {
  const fix = {};
  ((o.issues || {}).fixByConstraint || []).forEach(r => { fix[r.constraint_label] = r; });
  const rk = fix['Rank-limited'] || {}, bd = fix['Budget-limited'] || {};
  const neg = (o.issues || {}).negatives || {};
  setTake('ch4Take', `First the <b>${count(rk.campaigns)}</b> rank-limited campaigns that carry the most opportunity (${money(rk.revenue_opportunity_eur)}), ` +
    `then the <b>${count(bd.campaigns)}</b> budget-limited ones (${money(bd.revenue_opportunity_eur)}), clean up <b>${count(neg.conflicts)}</b> negative-keyword conflicts, and send the <b>${count(s.accounts)}</b> emails.`);
  const cards = [
    { ic: 'alert', when: 'Now', list: ['rank_limited', 'Rank-limited campaigns'], t: 'Raise bids where the accounts lose on rank', v: money(rk.revenue_opportunity_eur), unit: 'opportunity',
      d: `${count(rk.campaigns)} material campaigns lose ${ruleVal('rank_limited_lost_pct', 25)}%+ of their impression share to rank. Raise bids, or move to automated bidding, on the high-quality keywords first.`,
      q: 'Which rank-limited campaigns should raise bids first, and by how much?', tone: 'bad' },
    { ic: 'pulse', when: 'This week', list: ['budget_limited', 'Budget-limited campaigns'], t: 'Raise budgets where they run out', v: money(bd.revenue_opportunity_eur), unit: 'opportunity',
      d: `${count(bd.campaigns)} material campaigns lose ${ruleVal('budget_limited_lost_pct', 10)}%+ to budget. Raise the daily budget where ROAS is already proven.`,
      q: 'Which budget-limited campaigns should get more budget, and what return do they earn today?', tone: 'warn' },
    { ic: 'slip', when: 'This week', jump: true, t: 'Clean up negative keywords', v: compact(neg.blocked_impressions), unit: 'impressions blocked',
      d: `${count(neg.conflicts)} negative keywords block the accounts' own keywords. Remove or narrow them; it costs nothing and wins impressions back at once.`,
      q: "Which negative keywords are blocking the accounts' own keywords, and how many impressions do they block?", tone: 'brand' },
    { ic: 'mail', when: 'This week', email: true, t: 'Send the recommendation emails', v: count(s.accounts), unit: 'emails ready',
      d: `${count(s.recommendations)} recommendations (${count(s.high_priority_recommendations)} high priority), each backed by the account's own data and market research. Review and download them in the account manager view.`,
      q: 'Which recommendations should the account team lead with in each email, and what market evidence backs them?', tone: 'good' },
  ];
  document.getElementById('actionCenter').innerHTML = cards.map((c, i) => `
    <div class="act-card t-${c.tone}">
      <div class="act-step"><span class="prio-rank">${i + 1}</span><span class="act-when">${c.when}</span></div>
      <div class="act-top">${icon(c.ic, 'ico-sm')}<span>${esc(c.t)}</span></div>
      <div class="act-v">${c.v} <small>${esc(c.unit)}</small></div>
      <div class="act-d">${esc(c.d)}</div>
      <div class="card-btns">${c.list ? listBtn(c.list[0], 'View campaigns', '', c.list[1], false) : c.jump ? '<button class="view-btn" data-tab-jump="explorer">Open Explorer</button>'
        : '<button class="view-btn" id="toAccountManager">Open the emails</button>'}${askBtn(c.q, 'agent')}</div>
    </div>`).join('');
  document.getElementById('toAccountManager')?.addEventListener('click', () => setPersona('am'));
}

/** 4. (continued) Who to focus on today: the accounts (with a reason to engage now) or the campaigns, in one section. */
let FOCUS = 'accounts';
function focusAccounts(s, o) {
  const facts = {};
  (o.whyNow || []).forEach(f => { (facts[f.account_id] ||= []).push(f); });
  // Most at stake first (EUR, so accounts compare fairly); the reason pairs the opportunity with the market's signal.
  const rows = [...(o.accounts || [])].sort((a, b) => (num(b.revenue_opportunity_eur) || 0) - (num(a.revenue_opportunity_eur) || 0));
  const total = num(s.revenue_opportunity_eur) || rows.reduce((t, a) => t + (num(a.revenue_opportunity_eur) || 0), 0) || 1;
  return `<div class="focus-list">${rows.map((a, i) => {
    const f = (facts[a.account_id] || [])[0];
    const urg = num(a.urgency);
    const share = Math.round(100 * (num(a.revenue_opportunity_eur) || 0) / total);
    return `<div class="focus-acc" style="--acc:${ACCENT[a.vertical] || '#0B6E99'}">
      <div class="fa-rank">${i + 1}</div>
      <div class="fa-main">
        <div class="fa-top"><b>${esc(a.vertical)} · ${esc(a.country)}</b><span class="muted mono">${esc(a.account_id)} · ${count(a.campaigns)} campaigns</span>
          ${consChip(a.primary_constraint)}${urg !== null ? `<span class="chip ${urg >= 0.7 ? 'bad' : 'warn'}">market urgency ${Math.round(urg * 100)}%</span>` : ''}</div>
        <div class="fa-why"><span class="fa-lab">Why engage now</span><b>${money(a.revenue_opportunity, a.currency)}</b> at stake this quarter (${share}% of the portfolio's opportunity): the account ${esc(constraintWords[a.primary_constraint] || a.primary_constraint || '—')}.
          ${f ? `<span class="fa-signal"><span class="fa-vendor">${esc(f.vendor)}</span>${esc(f.account_vs_market)}</span>` : a.why_now_summary ? `<span class="fa-signal">${esc(a.why_now_summary)}</span>` : ''}</div>
        <div class="fa-fix"><span class="fa-lab">Lead with</span>${esc(a.top_recommendation || '—')}</div>
      </div>
      <div class="fa-side"><div class="fa-opp">${money(a.revenue_opportunity, a.currency)}<small>opportunity</small></div>
        <button class="btn sm" data-open-account="${esc(a.account_id)}">Open account &amp; email</button>
        ${askBtn(`Why should we engage the ${a.vertical} account ${a.account_id} now? Give the opportunity, what limits it and the market signal.`, 'agent', 'Ask LensS')}</div>
    </div>`;
  }).join('')}</div>`;
}
function focusCampaigns(o) {
  const rows = o.priority || [];
  const top = rows.slice(0, 8);
  return `<div class="panel-sub" style="margin:-4px 0 10px">${count(rows.length)} campaigns carry the opportunity (material to their account, or flagged by the analysis). The 8 with the most at stake are shown. ${listBtn('material', `View all ${count(rows.length)}`, '', 'Campaigns to fix')}</div>
    <div class="table-scroll flat"><table class="nice"><thead><tr><th>Campaign</th><th>Account</th><th>What limits it</th><th>Share won</th><th>Lost to rank · budget</th><th>Opportunity</th><th>Recommended action</th></tr></thead><tbody>
    ${top.map(r => `<tr class="click" data-open-campaign="${esc(r.campaign_id)}"><td><b>${esc(r.campaign_name)}</b><div class="muted">${esc(r.campaign_type)}</div></td><td class="mono">${esc(r.account_id)}</td>
      <td>${consChip(r.constraint_label)}</td><td>${pc(r.impression_share_pct)}</td><td>${pc(r.lost_to_rank_pct, 0)} · ${pc(r.lost_to_budget_pct, 0)}</td>
      <td><b>${money(r.revenue_opportunity, r.currency)}</b></td><td>${esc(r.finding_action || '—')}</td></tr>`).join('')}</tbody></table></div>`;
}
function renderFocus(s, o) {
  const el = document.getElementById('pnlPriority');
  if (!el) return;
  const acc = FOCUS === 'accounts';
  el.innerHTML = `<div class="panel-head focus-head"><div><h3>${acc ? 'Accounts to focus today' : 'Campaigns to fix first'}</h3>
      <div class="panel-sub">${acc ? 'The accounts most worth a conversation now, most at stake first: each with its opportunity, what limits it and the market signal behind the email.'
        : 'The campaigns behind the opportunity, most at stake first. Click one to open it.'}</div></div>
    <div class="focus-pick"><label for="focusSel">Show</label><select id="focusSel"><option value="accounts">Accounts to focus today</option><option value="campaigns">Campaigns to fix first</option></select></div></div>
    <div class="panel-body">${acc ? focusAccounts(s, o) : focusCampaigns(o)}</div>`;
  const sel = document.getElementById('focusSel');
  sel.value = FOCUS;
  sel.addEventListener('change', () => { FOCUS = sel.value; renderFocus(s, o); });
}

/** 5. Why should customers act now? What is at stake per account, and the market evidence each email leads with. */
function renderWhyNow(s, o) {
  const accts = o.accounts || [];
  const facts = o.whyNow || [];
  setTake('ch5Take', `Each email pairs the account's own number with independent market research: <b>${count(facts.length)}</b> facts from four research reports make the "why now" case, ` +
    `and every recommendation carries its own market check. Together the three accounts could earn <b>${money(s.revenue_opportunity_eur)}</b> more this quarter.`);
  const max = Math.max(...accts.map(a => num(a.revenue_opportunity_eur) || 0), 1);
  panel('pnlOpportunity', 'What is at stake, by account', 'Revenue opportunity this quarter (EUR), and what limits each account.',
    { q: 'Where is the biggest revenue opportunity across the three accounts, and what is the first fix for each?', mode: 'agent' },
    accts.map(a => bar(`${esc(a.vertical)} · ${esc(a.country)}`, a.revenue_opportunity_eur, max, money(a.revenue_opportunity, a.currency),
      a.primary_constraint === 'budget-constrained' ? 'warn' : 'good',
      `${esc(constraintWords[a.primary_constraint] || a.primary_constraint)} · first fix: ${esc(a.top_recommendation || '—')} <button class="view-btn sm" data-open-account="${esc(a.account_id)}">Open account &amp; email</button>`)).join(''));
  const by = {};
  facts.forEach(f => { (by[f.account_id] ||= []).push(f); });
  panel('pnlMarket', 'Why now: the market evidence', 'The facts each email leads with, stated against the account\'s own number. Synthetic research for the pilot.',
    { q: 'Why should each account act now? Summarise the market evidence matched to each account against its own numbers.', mode: 'agent' },
    accts.map(a => `<div class="rec-lab">${esc(a.vertical)} · ${esc(a.country)}</div>${(by[a.account_id] || []).slice(0, 2).map(f =>
      `<div class="mkt-fact"><div class="mf-v">${esc(f.vendor)}</div><div class="mf-a">${esc(f.account_vs_market)}</div></div>`).join('') || '<div class="muted">No market facts matched.</div>'}`).join(''));
}

document.getElementById('kpiMoreBtn').addEventListener('click', (e) => {
  const sec = document.getElementById('execKpis2');
  sec.hidden = !sec.hidden;
  e.currentTarget.setAttribute('aria-expanded', String(!sec.hidden));
  e.currentTarget.textContent = sec.hidden ? 'Show 4 more metrics' : 'Show fewer metrics';
});

async function loadExec() {
  const run = fn => { try { fn(); } catch (err) { console.error('Command Center panel failed', err); } };
  summaryReady.then(s => run(() => renderHero(s))).catch(err => {
    console.error(err); document.getElementById('heroSub').textContent = 'Some figures could not be loaded. Please refresh the page.'; });
  ['pnlAccountsSnap', 'pnlPriority', 'pnlOpportunity', 'pnlMarket'].forEach(id => { const el = document.getElementById(id); if (el && !el.innerHTML.trim()) el.innerHTML = skel; });
  const [s, o] = await Promise.all([summaryReady, overviewReady]);
  for (const fn of [() => renderHero(s, o), () => renderExecSummary(s, o), () => renderBookHealth(s, o), () => renderIssues(s, o),
    () => renderActionCenter(s, o), () => renderFocus(s, o), () => renderWhyNow(s, o)]) run(fn);
  fillAccountPicker();
}

// The story bar follows the reader: the chapter in view is highlighted.
if (window.IntersectionObserver) {
  const links = [...document.querySelectorAll('.story-nav a')];
  const io = new IntersectionObserver(entries => entries.forEach(e => {
    if (!e.isIntersecting) return;
    const id = e.target.id === 'homeHero' ? 'ch1' : e.target.id;
    links.forEach(l => l.classList.toggle('on', l.getAttribute('href') === '#' + id));
  }), { rootMargin: '-40% 0px -55% 0px' });
  ['homeHero', 'ch2', 'ch3', 'ch4', 'ch5'].forEach(id => { const el = document.getElementById(id); if (el) io.observe(el); });
}

// ================================================================= ACCOUNT MANAGER
const AM = { account: '', campaign: '', data: null, charts: [] };
const amAccount = document.getElementById('amAccount');
const amCampaign = document.getElementById('amCampaign');

function fillAccountPicker() {
  const cur = amAccount.value;
  amAccount.innerHTML = '<option value="">Choose an account…</option>' + accountsOf().map(a =>
    `<option value="${esc(a.account_id)}">${esc(a.account_id)} · ${esc(a.vertical)} (${esc(a.country)})</option>`).join('');
  amAccount.value = cur || AM.account;
}
function fillCampaignPicker() {
  const list = campaignsOf(AM.account);
  amCampaign.disabled = !AM.account;
  const mails = AM.campaignEmails || new Set();
  amCampaign.innerHTML = `<option value="">All campaigns${AM.account ? ` (${list.length})` : ''}</option>` + list.map(c =>
    `<option value="${esc(c.campaign_id)}">${esc(c.campaign_name)} · ${esc(c.campaign_type)}${mails.has(c.campaign_id) ? ' · ✉ email' : ''}</option>`).join('');
  amCampaign.value = AM.campaign;
}
amAccount.addEventListener('change', () => selectAccount(amAccount.value));

// Search: any account or campaign by name, ID, vertical, country or type; Enter opens the first match.
const amSearch = document.getElementById('amSearch');
const amResults = document.getElementById('amResults');
let searchHits = [], searchAt = 0;
function runSearch() {
  const q = amSearch.value.trim().toLowerCase();
  if (!q) { amResults.hidden = true; searchHits = []; return; }
  const words = q.split(/\s+/);
  const hit = text => words.every(w => text.includes(w));
  const accts = accountsOf().filter(a => hit(`${a.account_id} ${a.account_name} ${a.vertical} ${a.country}`.toLowerCase()))
    .map(a => ({ kind: 'account', id: a.account_id, title: `${a.vertical} · ${a.country}`, sub: `${a.account_id} · ${a.account_name || ''}` }));
  const camps = campaignsOf().filter(c => hit(`${c.campaign_id} ${c.campaign_name} ${c.campaign_type} ${c.account_id} ${c.vertical}`.toLowerCase()))
    .map(c => ({ kind: 'campaign', id: c.campaign_id, title: c.campaign_name, sub: `${c.campaign_id} · ${c.campaign_type} · ${c.vertical}` }));
  searchHits = [...accts, ...camps].slice(0, 10);
  searchAt = 0;
  amResults.innerHTML = searchHits.length ? searchHits.map((h, i) => `<button type="button" class="sr${i === searchAt ? ' on' : ''}" data-i="${i}">
      <span class="sr-kind ${h.kind}">${h.kind === 'account' ? 'Account' : 'Campaign'}</span><span><b>${esc(h.title)}</b><small>${esc(h.sub)}</small></span></button>`).join('')
    : '<div class="sr-none">No account or campaign matches.</div>';
  amResults.hidden = false;
}
function pickHit(h) {
  if (!h) return;
  amSearch.value = '';
  amResults.hidden = true;
  if (h.kind === 'account') selectAccount(h.id); else selectCampaign(h.id);
}
if (amSearch) {
  amSearch.addEventListener('input', runSearch);
  amSearch.addEventListener('focus', runSearch);
  amSearch.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { amResults.hidden = true; return; }
    if (!searchHits.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      searchAt = (searchAt + (e.key === 'ArrowDown' ? 1 : searchHits.length - 1)) % searchHits.length;
      amResults.querySelectorAll('.sr').forEach((b, i) => b.classList.toggle('on', i === searchAt));
    } else if (e.key === 'Enter') { e.preventDefault(); pickHit(searchHits[searchAt]); }
  });
  amResults.addEventListener('mousedown', (e) => { const b = e.target.closest('.sr'); if (b) { e.preventDefault(); pickHit(searchHits[Number(b.dataset.i)]); } });
  amSearch.addEventListener('blur', () => setTimeout(() => { amResults.hidden = true; }, 120));
}

// ---------------------------------------------------------------- Generate / Regenerate: the notes dialog
// The account manager may add notes for small tweaks (emphasis, tone, what to lead with). The pipeline keeps
// its rules, figures and format whatever the notes say; with no notes the email is written the standard way.
const genDlg = document.createElement('dialog');
genDlg.className = 'gen-dlg';
genDlg.innerHTML = `<form method="dialog">
  <div class="gd-head">${icon('spark')}<div><h3 id="gdTitle">Generate email</h3><p id="gdWhat"></p></div></div>
  <label for="gdNotes">Notes for this email <span>(optional)</span></label>
  <textarea id="gdNotes" maxlength="800" rows="4" placeholder="e.g. Lead with the budget recommendation. Keep it short. Mention the holiday peak coming up."></textarea>
  <div class="gd-count"><span id="gdCount">0</span> / 800</div>
  <div class="gd-rule">${icon('check', 'ico-xs')}<span>The email always follows the LensS rules and format and uses only the figures in the data and the market research. Notes adjust emphasis, tone and what to lead with. Leave empty to write it the standard way.</span></div>
  <div class="gd-btns"><button value="cancel" class="btn ghost" type="submit">Cancel</button><button value="ok" class="btn" id="gdOk" type="submit">Generate</button></div>
</form>`;
document.body.appendChild(genDlg);
const gdNotes = genDlg.querySelector('#gdNotes');
gdNotes.addEventListener('input', () => { genDlg.querySelector('#gdCount').textContent = gdNotes.value.length; });
genDlg.addEventListener('click', (e) => { if (e.target === genDlg) genDlg.close('cancel'); });
/** Asks for optional notes; resolves to the notes ('' for none), or null when cancelled. */
function askNotes({ title, what, ok }) {
  genDlg.querySelector('#gdTitle').textContent = title;
  genDlg.querySelector('#gdWhat').innerHTML = what;
  genDlg.querySelector('#gdOk').textContent = ok;
  gdNotes.value = '';
  genDlg.querySelector('#gdCount').textContent = '0';
  return new Promise((resolve) => {
    genDlg.addEventListener('close', () => resolve(genDlg.returnValue === 'ok' ? gdNotes.value.trim() : null), { once: true });
    genDlg.showModal();
    gdNotes.focus();
  });
}
const postJson = async (url, body) => {
  const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || 'HTTP ' + r.status);
  return d;
};
/** Starts a campaign email (with notes); resolves true when started. */
async function startCampaignEmail(c, regenerate) {
  const notes = await askNotes({ title: regenerate ? 'Regenerate the campaign email' : 'Generate the campaign email',
    what: `<b>${esc(c.campaign_name)}</b> <span class="muted mono">${esc(c.campaign_id)}</span>. Takes about 2–4 minutes in Databricks.${regenerate ? ' The new email replaces the current one (only the latest is kept).' : ''}`,
    ok: regenerate ? 'Regenerate' : 'Generate' });
  if (notes === null) return false;
  try { await postJson(`/api/dashboard/campaign/${encodeURIComponent(c.campaign_id)}/generate`, { notes }); return true; }
  catch (err) { alert('The email could not be generated: ' + err.message); return false; }
}
amCampaign.addEventListener('change', () => (amCampaign.value ? selectCampaign(amCampaign.value) : selectAccount(AM.account)));

function destroyCharts() { AM.charts.forEach(c => { try { c.destroy(); } catch { /* ignore */ } }); AM.charts = []; }
function chart(canvas, config) {
  if (!canvas || !window.Chart) return;
  config.options = Object.assign({ responsive: true, maintainAspectRatio: false, animation: false,
    plugins: { legend: { position: 'bottom', labels: { boxWidth: 10, font: { size: 11 } } } } }, config.options || {});
  AM.charts.push(new window.Chart(canvas, config));
}

function setActions(html) { document.getElementById('amActions').innerHTML = html; }
function setHeading(title, crumb) { document.getElementById('amHeading').textContent = title; document.getElementById('amCrumb').textContent = crumb; }

async function selectAccount(aid) {
  AM.account = aid; AM.campaign = '';
  await overviewReady.catch(() => null);
  fillAccountPicker(); fillCampaignPicker();
  destroyCharts();
  const body = document.getElementById('amBody');
  if (!aid) { renderAccountChooser(); return; }
  const a = accountsOf().find(x => x.account_id === aid) || {};
  setHeading(`${a.vertical || ''} · ${a.country || ''}`, `${aid} · ${a.account_name || ''} · all ${campaignsOf(aid).length} campaigns`);
  setActions('');
  body.innerHTML = `<div class="card panel">${skel}</div>`;
  let d;
  try { d = await getJson(`/api/dashboard/account/${encodeURIComponent(aid)}`); }
  catch (err) { body.innerHTML = `<div class="card panel"><div class="fail-b">This account could not be loaded: ${esc(err.message)}</div></div>`; return; }
  if (AM.account !== aid || AM.campaign) return;   // the person moved on while it loaded
  AM.data = d;
  AM.campaignEmails = new Set(d.campaignEmails || []);
  fillCampaignPicker();
  renderAccount(d);
}

function renderAccountChooser() {
  setHeading('Account manager', 'Choose an account to see its campaigns and its recommendation email');
  setActions('');
  document.getElementById('amBody').innerHTML = `<div class="am-pick-grid">${accountsOf().map(a => `
    <button class="acard" style="--acc:${ACCENT[a.vertical] || '#0B6E99'};text-align:left;cursor:pointer;font:inherit;color:inherit" data-open-account="${esc(a.account_id)}">
      <div class="acard-top"><div><div class="acard-v">${esc(a.vertical)} · ${esc(a.country)}</div><div class="acard-id">${esc(a.account_id)} · ${count(a.campaigns)} campaigns</div></div>${consChip(a.primary_constraint)}</div>
      <div class="acard-opp"><b>${money(a.revenue_opportunity, a.currency)}</b><span>revenue opportunity</span></div>
      <div class="acard-fix"><b>Email:</b> ${esc(a.email_subject || '—')}</div></button>`).join('') || '<div class="card panel">No accounts loaded.</div>'}</div>`;
}

const sumBy = (rows, k) => rows.reduce((t, r) => t + (num(r[k]) || 0), 0);

function campaignsTable(rows, cur, selectable = false) {
  return `<div class="table-scroll"><table class="nice"><thead><tr>${selectable ? '<th class="sel-cell"><input type="checkbox" id="selAll" aria-label="Select all campaigns"></th>' : ''}<th>Campaign</th><th>Type</th><th>Constraint</th><th>Spend</th><th>Budget used</th><th>Impression share</th><th>Lost to rank · budget</th><th>ROAS</th><th>Opportunity</th><th>Pipeline finding</th></tr></thead><tbody>
  ${rows.map(c => `<tr class="click" data-open-campaign="${esc(c.campaign_id)}">${selectable ? `<td class="sel-cell"><input type="checkbox" class="sel-camp" value="${esc(c.campaign_id)}" aria-label="Select ${esc(c.campaign_name)}"></td>` : ''}<td><b>${esc(c.campaign_name)}</b>${(AM.campaignEmails || new Set()).has(c.campaign_id) ? ' <span class="xp-tag ok">✉ email</span>' : ''}<div class="muted mono">${esc(c.campaign_id)}</div></td>
    <td>${esc(c.campaign_type)}<div class="muted">${esc(c.campaign_subtype || '')}</div></td><td>${consChip(c.constraint_label)}</td>
    <td>${money(c.spend, cur)}</td><td>${pc(c.budget_utilization_pct, 0)}</td><td>${pc(c.impression_share_pct)}</td>
    <td>${pc(c.lost_to_rank_pct, 0)} · ${pc(c.lost_to_budget_pct, 0)}</td><td>${roas(c.roas)}</td>
    <td>${num(c.revenue_opportunity) ? `<b>${money(c.revenue_opportunity, cur)}</b>` : '<span class="muted">—</span>'}</td>
    <td>${String(c.has_finding) === '1' ? esc(c.finding_action) : '<span class="muted">Not material</span>'}</td></tr>`).join('')}</tbody></table></div>`;
}

function evidenceTabs(d, cur, scope = 'account') {
  const tabs = [
    ['keywords', `Keywords (${(d.keywords || []).length})`, () => `<table class="nice"><thead><tr><th>Keyword</th><th>Campaign</th><th>Match</th><th>Quality</th><th>Impression share</th><th>Lost to rank</th><th>Clicks</th><th>Spend</th><th>Cost / conv.</th><th></th></tr></thead><tbody>
      ${(d.keywords || []).map(k => `<tr><td><b>${esc(k.keyword_text)}</b><div class="muted">${esc(k.ad_group_name)}</div></td><td>${esc(k.campaign_name)}</td><td>${esc(k.match_type)}</td><td>${num(k.quality_score) ?? '—'}</td>
        <td>${pc(k.impression_share_pct, 0)}</td><td>${pc(k.impression_share_lost_rank_pct, 0)}</td><td>${count(k.clicks)}</td><td>${money(k.spend, cur)}</td><td>${money(k.cost_per_conversion, cur)}</td>
        <td>${String(k.high_quality_low_share_flag) === '1' ? '<span class="xp-tag warn">High quality, low share</span>' : String(k.low_quality_flag) === '1' ? '<span class="xp-tag bad">Low quality</span>' : ''}</td></tr>`).join('')}</tbody></table>`],
    ['terms', `Search terms (${(d.searchTerms || []).length})`, () => `<table class="nice"><thead><tr><th>Search term</th><th>Matched keyword</th><th>Campaign</th><th>Impressions</th><th>Clicks</th><th>CTR</th><th>Conversions</th><th></th></tr></thead><tbody>
      ${(d.searchTerms || []).map(t => `<tr><td><b>${esc(t.search_term)}</b></td><td>${esc(t.matched_keyword_text)}</td><td>${esc(t.campaign_name)}</td><td>${count(t.impressions)}</td><td>${count(t.clicks)}</td><td>${pc(t.ctr_pct)}</td><td>${num(t.conversions) ?? '—'}</td>
        <td>${String(t.zero_click_competitor_flag) === '1' ? '<span class="xp-tag bad">Competitor, no clicks</span>' : String(t.is_competitor_brand_term) === 'true' ? '<span class="xp-tag warn">Competitor brand</span>' : ''}</td></tr>`).join('')}</tbody></table>`],
    ['negatives', `Negative-keyword conflicts (${(d.negatives || []).length})`, () => `<table class="nice"><thead><tr><th>Negative keyword</th><th>Match</th><th>Blocks the keyword</th><th>In campaign</th><th>Impressions blocked</th></tr></thead><tbody>
      ${(d.negatives || []).map(n => `<tr><td><b>${esc(n.negative_keyword)}</b></td><td>${esc(n.negative_match_type)}</td><td>${esc(n.blocked_keyword_text)}</td><td>${esc(n.blocked_campaign_name)}</td><td>${count(n.estimated_blocked_impressions)}</td></tr>`).join('')}</tbody></table>`],
    ['ads', `Ad strength (${(d.ads || []).length})`, () => `<table class="nice"><thead><tr><th>Ad</th><th>Campaign · ad group</th><th>Strength</th><th>Headlines</th><th>Descriptions</th></tr></thead><tbody>
      ${(d.ads || []).map(x => `<tr><td class="mono">${esc(x.ad_id)}</td><td>${esc(x.campaign_name)}<div class="muted">${esc(x.ad_group_name)}</div></td>
        <td><span class="xp-tag ${/Excellent|Good/.test(x.ad_strength_rating) ? 'ok' : /Poor/.test(x.ad_strength_rating) ? 'bad' : 'warn'}">${esc(x.ad_strength_rating)}</span></td><td>${count(x.headlines_count)}</td><td>${count(x.descriptions_count)}</td></tr>`).join('')}</tbody></table>`],
  ];
  if (scope === 'account') tabs.push(['auction', `Competitors (${(d.auction || []).length})`, () => `<table class="nice"><thead><tr><th>Competitor</th><th>Their impression share</th><th>Overlap</th><th>They rank above us</th><th>Top of page: us · them</th><th>We outrank them</th></tr></thead><tbody>
      ${(d.auction || []).map(x => `<tr><td><b>${esc(x.competitor_name)}</b></td><td>${pc(x.competitor_impression_share_pct)}</td><td>${pc(x.overlap_rate_pct)}</td><td>${pc(x.position_above_rate_pct)}</td>
        <td>${pc(x.top_of_page_rate_pct_self)} · ${pc(x.top_of_page_rate_pct_competitor)}</td><td>${pc(x.outranking_share_pct_self)}</td></tr>`).join('')}</tbody></table>`]);
  const id = 'ev' + Math.random().toString(36).slice(2, 8);
  setTimeout(() => {
    const root = document.getElementById(id);
    if (!root) return;
    const show = (key) => {
      root.querySelectorAll('.ev-tabs button').forEach(b => b.classList.toggle('on', b.dataset.k === key));
      const t = tabs.find(x => x[0] === key);
      root.querySelector('.ev-body').innerHTML = `<div class="table-scroll">${t[2]()}</div>`;
    };
    root.querySelectorAll('.ev-tabs button').forEach(b => b.addEventListener('click', () => show(b.dataset.k)));
    show(tabs[0][0]);
  }, 0);
  return `<div id="${id}"><div class="ev-tabs">${tabs.map(([k, l]) => `<button data-k="${k}">${esc(l)}</button>`).join('')}</div><div class="ev-body"></div></div>`;
}

function renderAccount(d) {
  const a = d.account || {};
  const cur = a.currency;
  const e = d.email;
  const actions = [];
  if (d.pdfAvailable) actions.push(`<a class="btn" href="/api/dashboard/pdf/${encodeURIComponent(a.account_id)}">${icon('download')}Download PDF</a>`);
  if (e) actions.push(`<button class="btn ghost" id="amCopy">${icon('copy')}Copy email</button>`);
  actions.push(`<button class="btn ghost" data-ask="${esc(`Give me a full briefing on the ${a.vertical} account ${a.account_id}: how it is performing, why it is ${a.primary_constraint}, its recommendations and the market evidence behind them.`)}" data-mode="agent">${icon('spark')}Ask LensS</button>`);
  setActions(actions.join(''));
  const conf = num(a.confidence), urg = num(a.urgency);
  const html = [contextBar(a, null)];
  html.push(`<div class="am-kpis">
    ${xkpi('Spend', money(a.spend, cur), `${signed(a.spend_qoq_change_pct, 0)} on the prior quarter`, 'cash')}
    ${xkpi('Revenue · ROAS', money(a.revenue, cur), `${roas(a.roas)} · ${count(a.conversions)} conversions`, 'gap')}
    ${xkpi('Impression share', pc(a.impression_share_pct), `vertical benchmark ${pc(a.benchmark_impression_share_pct, 0)}`, 'eye', '', num(a.impression_share_pct) < num(a.benchmark_impression_share_pct) ? 'x-bad' : 'x-good')}
    ${xkpi('Lost to rank · budget', `${pc(a.lost_to_rank_pct, 0)} · ${pc(a.lost_to_budget_pct, 0)}`, 'of eligible impressions', 'alert')}
    ${xkpi('Revenue opportunity', money(a.revenue_opportunity, cur), `+${compact(a.additional_impressions)} impressions · +${compact(a.additional_clicks)} clicks`, 'target', '', 'x-good')}
    ${xkpi('Daily budget', money(a.daily_budget, cur), `${pc(a.budget_utilization_pct, 0)} utilisation · ${count(a.underspending_campaigns)} under-spending`, 'pulse')}
  </div>`);
  html.push(`<div class="card panel"><div class="panel-head"><div><h3>What the analysis found</h3><div class="panel-sub">The recommendation pipeline's diagnosis of this account (ML evidence, then a Databricks-hosted model's reading of it).</div></div>
      ${askBtn(`Why is ${a.account_id} ${a.primary_constraint}? Show the evidence by campaign.`)}</div>
    <div class="diag"><div class="diag-meta">${consChip(a.primary_constraint)}${conf !== null ? `<span class="chip neutral">confidence ${Math.round(conf * 100)}%</span>` : ''}${urg !== null ? `<span class="chip ${urg >= 0.7 ? 'bad' : 'warn'}">market urgency ${Math.round(urg * 100)}%</span>` : ''}</div>
    <p>${esc(a.diagnosis || (e && e.ads_analysis ? e.ads_analysis.account_level_diagnosis : '') || '—')}</p>
    ${e && e.ads_analysis ? `<ul>${(e.ads_analysis.notable_patterns || []).map(p => `<li>${esc(p)}</li>`).join('')}</ul>` : ''}</div></div>`);
  const selectable = !!d.canGenerate;
  html.push(`<section class="am-sec"><h2>All campaigns <span class="sect-note">${(d.campaigns || []).length} campaigns; click one to see it alone${selectable ? ', or tick several to write one email about them' : ''}</span></h2><div class="card panel">
    ${selectable ? `<div class="sel-bar"><span id="selInfo">Tick campaigns to write one email about only those campaigns.</span><button class="btn sm" id="selGen" disabled>${icon('spark')}Generate email for selected</button></div>` : ''}
    ${campaignsTable(d.campaigns || [], cur, selectable)}</div></section>`);
  html.push(selectionSection(d));
  html.push(`<section class="am-sec"><h2>${icon('mail')} The recommendation email <span class="sect-note">ready to send, as the customer will read it${e && e.generated_at ? ` · drafted ${esc(String(e.generated_at).slice(0, 10))} by ${esc((e.models_used || [e.model]).join(', '))}` : ''}</span></h2>
    ${e ? emailHtml(d) : '<div class="card panel"><div class="fail-b">No recommendation email has been generated for this account yet (run the deploy\'s pipeline step).</div></div>'}</section>`);
  html.push(`<section class="am-sec"><h2>The evidence underneath <span class="sect-note">keyword, query, negative-keyword, ad and auction detail</span></h2><div class="card panel">${evidenceTabs(d, cur)}</div></section>`);
  document.getElementById('amBody').innerHTML = html.join('');
  if (e) { drawEmailCharts(e); document.getElementById('amCopy')?.addEventListener('click', (ev) => copyEmail(d, ev.currentTarget)); }
  if (d.selectionEmail) {
    drawEmailCharts(d.selectionEmail, 'sel');
    document.getElementById('selCopy')?.addEventListener('click', (ev) => copyEmail({ email: d.selectionEmail }, ev.currentTarget));
  }
  wireSelection(d);
}

/** The email for campaigns the account manager chose: its state, the email and Regenerate (same campaigns). */
function selectionSection(d) {
  const a = d.account || {};
  const g = d.selectionGeneration || {};
  const e = d.selectionEmail;
  const running = g.status === 'running';
  if (!e && !running && g.status !== 'failed') return '';
  const meta = d.selectionMeta || {};
  const ids = (running ? g.campaign_ids : meta.campaignIds) || (e && e.campaign_ids) || [];
  const names = ids.map(id => (d.campaigns || []).find(c => c.campaign_id === id)?.campaign_name || id);
  const when = (v) => { const t = v ? new Date(v) : null; return t && !isNaN(t) ? t.toLocaleString() : ''; };
  const note = running
    ? `<div class="gen-note running"><span class="gen-spin" aria-hidden="true"></span><div><b>Writing one email for ${ids.length} campaigns</b> (${esc(names.join(', '))}). The recommendation pipeline is running in Databricks (started ${esc(when(g.requested_at))}${g.requested_by ? ` by ${esc(g.requested_by)}` : ''}). It takes about 3–5 minutes; this page updates by itself.${g.notes ? `<div class="gen-notes-used">Notes: “${esc(g.notes)}”</div>` : ''}${g.run_page_url ? ` <a href="${esc(g.run_page_url)}" target="_blank" rel="noopener">See the run</a>` : ''}</div></div>`
    : g.status === 'failed' ? `<div class="gen-note failed"><b>The last attempt failed</b> (${esc(when(g.finished_at || g.requested_at))}): ${esc(g.error || 'unknown error')}${e ? '. The email below is the latest one that succeeded.' : '.'}</div>` : '';
  const btns = e ? `<span class="gen-slot">
      ${d.canGenerate ? `<button class="btn ghost sm" id="selRegen" ${running ? 'disabled' : ''}>${icon('spark')}Regenerate</button>` : ''}
      <a class="btn ghost sm" href="/api/dashboard/pdf/selection/${encodeURIComponent(a.account_id)}">${icon('download')}PDF</a>
      <button class="btn ghost sm" id="selCopy">${icon('copy')}Copy</button></span>` : '';
  return `<section class="am-sec" id="selSection"><h2>${icon('mail')} Email for selected campaigns <span class="sect-note">${e
    ? `${esc(names.join(' · '))}${e.generated_at ? ` · drafted ${esc(when(e.generated_at))}` : ''}${meta.by ? ` by ${esc(meta.by)}` : ''}${meta.notes ? ` · notes: “${esc(meta.notes)}”` : ''}`
    : 'being written'}</span>${btns}</h2>${note}${e && !running ? emailHtml({ email: e, campaigns: d.campaigns || [] }, 'sel') : ''}</section>`;
}

function wireSelection(d) {
  const a = d.account || {};
  const boxes = [...document.querySelectorAll('.sel-camp')];
  const info = document.getElementById('selInfo'), btn = document.getElementById('selGen'), all = document.getElementById('selAll');
  const chosen = () => boxes.filter(b => b.checked).map(b => b.value);
  const update = () => {
    const n = chosen().length;
    if (!btn) return;
    btn.disabled = n === 0 || (d.selectionGeneration || {}).status === 'running';
    btn.innerHTML = `${icon('spark')}${n === 1 ? 'Generate email for this campaign' : n > 1 ? `Generate one email for ${n} campaigns` : 'Generate email for selected'}`;
    info.textContent = n ? `${n} of ${boxes.length} campaigns selected.` : 'Tick campaigns to write one email about only those campaigns.';
    if (all) { all.checked = n === boxes.length && n > 0; all.indeterminate = n > 0 && n < boxes.length; }
  };
  boxes.forEach(b => b.addEventListener('change', update));
  all?.addEventListener('change', () => { boxes.forEach(b => { b.checked = all.checked; }); update(); });
  const startSelection = async (ids, regenerate) => {
    const names = ids.map(id => (d.campaigns || []).find(c => c.campaign_id === id)?.campaign_name || id);
    const notes = await askNotes({ title: regenerate ? 'Regenerate the email for the selected campaigns' : `One email for ${ids.length} campaigns`,
      what: `<b>${esc(a.account_id)}</b> · ${names.map(esc).join(', ')}. The recommendations cover only these campaigns. Takes about 3–5 minutes in Databricks; the account's latest email for selected campaigns is replaced.`,
      ok: regenerate ? 'Regenerate' : 'Generate' });
    if (notes === null) return;
    try { await postJson(`/api/dashboard/account/${encodeURIComponent(a.account_id)}/generate-selection`, { campaigns: ids, notes }); }
    catch (err) { alert('The email could not be generated: ' + err.message); return; }
    await selectAccount(a.account_id);
    document.getElementById('selSection')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  btn?.addEventListener('click', async () => {
    const ids = chosen();
    if (ids.length === 1) {
      const c = (d.campaigns || []).find(x => x.campaign_id === ids[0]);
      if (c && await startCampaignEmail(c, (AM.campaignEmails || new Set()).has(c.campaign_id))) selectCampaign(c.campaign_id);
    } else if (ids.length > 1) startSelection(ids, false);
  });
  document.getElementById('selRegen')?.addEventListener('click', () => {
    const ids = (d.selectionMeta || {}).campaignIds || (d.selectionEmail || {}).campaign_ids || [];
    if (ids.length > 1) startSelection(ids, true);
  });
  update();
  if ((d.selectionGeneration || {}).status === 'running') watchSelection(a.account_id);
}

let selTimer = null;
function watchSelection(aid) {
  clearTimeout(selTimer);
  selTimer = setTimeout(async () => {
    if (AM.account !== aid || AM.campaign) return;
    let st;
    try { st = await getJson(`/api/dashboard/account/${encodeURIComponent(aid)}/selection-generation`); } catch { watchSelection(aid); return; }
    if (AM.account !== aid || AM.campaign) return;
    if (st.status === 'running') { watchSelection(aid); return; }
    const y = window.scrollY;
    await selectAccount(aid);
    window.scrollTo({ top: y });
  }, 10000);
}

// ---------------------------------------------------------------- the email, as a page
const AFFECTS = { bid: ['gap', 'Bids'], quality_score: ['check', 'Ad quality'], budget_allocation: ['cash', 'Budget'], negative_keywords: ['slip', 'Negative keywords'] };
function emailHtml(d, key = '') {
  const e = d.email, ec = e.email_copy || {}, aa = e.ads_analysis || {}, mm = e.market_mapping || {}, ro = e.rollup || {}, op = e.opportunity_sizing || {};
  const acc = e.account || {};
  const sym = acc.currency_symbol || acc.currency || '';
  const support = {};
  (mm.card_market_support || []).forEach(s => { support[s.card_title] = s.supporting_facts || []; });
  const idByName = {};
  (d.campaigns || []).forEach(c => { idByName[c.campaign_name] = c.campaign_id; });
  const recs = aa.recommendation_cards || [];
  const prio = p => (['high', 'medium', 'low'].includes(String(p).toLowerCase()) ? String(p).toLowerCase() : 'low');
  // At a glance: every recommendation in one line, so the customer sees the whole plan before the detail.
  const glance = recs.length ? `<div class="rglance"><div class="rglance-h"><span>${icon('layers', 'ico-sm')}Your action plan at a glance</span>
      <b>${recs.length} recommendation${recs.length === 1 ? '' : 's'} · ${recs.filter(c => prio(c.priority) === 'high').length} high priority</b></div>
    <ol>${recs.map((c, i) => `<li class="pr-${prio(c.priority)}"><span class="rg-n">${i + 1}</span><span class="rg-t">${esc(c.title)}</span><span class="rg-p">${esc(c.priority)}</span><span class="rg-w">${esc(c.timeframe)}</span></li>`).join('')}</ol></div>` : '';
  const cards = recs.map((c, i) => {
    const facts = support[c.title] || [];
    const ch = (e.charts?.cards || [])[i];
    const [aic, alabel] = AFFECTS[c.affects] || ['target', String(c.affects || '').replace(/_/g, ' ')];
    return `<article class="rcard pr-${prio(c.priority)}">
      <header class="rcard-head"><div class="rcard-num">${String(i + 1).padStart(2, '0')}</div>
        <div class="rcard-titles"><div class="rcard-kicker">Recommendation ${i + 1} of ${recs.length}</div><h4>${esc(c.title)}</h4>
          <div class="rcard-meta"><span class="rpill prio">${esc(c.priority)} priority</span><span class="rpill">${icon(aic, 'ico-xs')}${esc(alabel)}</span><span class="rpill">${icon('pulse', 'ico-xs')}${esc(c.timeframe)}</span></div></div></header>
      <div class="rcard-body"><div class="rcard-main">
        <div class="rblock issue"><div class="rblock-lab">${icon('eye', 'ico-xs')}What we see in your data</div><p>${esc(c.what_data_shows)}</p></div>
        <div class="rblock action"><div class="rblock-lab">${icon('check', 'ico-xs')}What to do</div>
          <ol class="rsteps">${(c.recommended_steps || []).map((st, k) => `<li><span class="rs-n">${k + 1}</span><span>${esc(st)}</span></li>`).join('')}</ol></div>
        ${facts.length ? `<div class="rblock market"><div class="rblock-lab">${icon('gap', 'ico-xs')}Market check</div>${facts.map(f => `<blockquote><span class="mk-v">${esc(f.vendor)}</span>${esc(f.account_vs_market)}</blockquote>`).join('')}</div>` : ''}
      </div><aside class="rcard-side">
        ${ch ? `<div class="rchart"><div class="rblock-lab">${esc(ch.title)}</div><div class="chart-box"><canvas data-card-chart="${key}${i}"></canvas></div></div>` : ''}
        <div class="rblock watch"><div class="rblock-lab">${icon('target', 'ico-xs')}How we'll know it worked</div><p>${esc(c.what_to_watch)}</p></div>
      </aside></div></article>`;
  }).join('');
  const camps = Object.entries(ro.campaign_revenue || {}).map(([name, rev]) => `<button class="em-camp"${idByName[name] ? ` data-open-campaign="${esc(idByName[name])}"` : ''}>
    <b>${esc(name)}</b>Material contributor to this quarter's missed opportunity.<br>Estimated opportunity here: <em>${moneyFull(rev, sym)}</em></button>`).join('');
  return `<article class="email" style="--acc:${esc(acc.accent || ACCENT[acc.vertical] || '#2E4057')}">
    <div class="em-head"><span>From:</span><b>Seller, Paid Search Advertising</b><span>To:</span><b>Customer contact, ${esc(String(acc.vertical || '').toLowerCase())} advertiser</b><span>Subject:</span><b>${esc(ec.subject)}</b></div>
    <div class="em-banner"><small>${e.scope === 'campaign' ? `Paid Search Campaign Review · ${esc(e.campaign_name)}` : e.scope === 'selection' ? `Paid Search Campaign Review · ${esc((e.campaign_names || []).join(' · ') || e.campaign_name)}` : 'Paid Search Account Review'}</small><h2>${esc(ec.banner_headline)}</h2></div>
    <div class="em-body">
      <p>Hi [Customer name],</p><p>${esc(ec.hook)}</p>
      <div class="em-box"><h3>Why now</h3><ul>${(ec.why_now_bullets || []).map(b => `<li>${rich(b)}</li>`).join('')}</ul></div>
      <div class="em-charts">
        <div class="em-chart"><h4>${esc(e.charts?.account_vs_benchmark?.title || 'Your account vs. vertical benchmark')}</h4><div class="chart-box"><canvas id="emChartBench${key}"></canvas></div></div>
        <div class="em-chart"><h4>${esc(e.charts?.demand_trend?.title || 'Demand trend')}</h4><div class="chart-box"><canvas id="emChartDemand${key}"></canvas></div></div>
      </div>
      <div class="em-stat"><div><small>${esc(ec.stat_label)}</small><b>${moneyFull(ro.revenue_opportunity, sym)}</b></div><span>${esc(ec.stat_sub)}</span></div>
      <p>${esc(ec.impact_line)}</p>
      <div class="em-sub">Where this shows up</div><p class="em-cap">${esc(ec.scope_intro)}</p><div class="em-camps">${camps}</div>
      <div class="em-sub em-sub-big">What's holding you back, and what to do</div><p class="em-cap">${esc(ec.cards_intro)}</p>${glance}${cards}
      ${(aa.already_working || []).length ? `<p class="em-cap">${esc(ec.working_intro)}</p><div class="em-box good"><h3>Already working in your favor</h3><ul>${aa.already_working.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div>` : ''}
      <p>${esc(ec.opportunity_intro)}</p>
      <div class="em-strip"><div><b>+${count(op.additional_impressions_estimate)}</b><span>More impressions this quarter</span></div>
        <div><b>+${count(op.additional_clicks_estimate)}</b><span>More clicks at today's click rate</span></div>
        <div><b>${Math.round(num(op.target_impression_share_pct) || 0)}%</b><span>Impression share target (from ${Math.round(num(op.current_impression_share_pct) || 0)}%)</span></div></div>
      <div class="em-box"><h3>${esc(ec.fix_title)}</h3><ul><li>${esc(ec.fix_body)}</li></ul></div>
      <p class="em-sign">Best regards,<br>[Seller name]</p><p class="em-ps">${esc(ec.ps)}</p>
    </div>
    <div class="em-foot">Synthetic data for internal pilot development only · ML + GenAI pipeline output · ${esc(acc.account_name || '')}${e.scope === 'campaign' ? ` · ${esc(e.campaign_name)}` : ''}</div>
  </article>`;
}

function drawEmailCharts(e, key = '') {
  const accent = e.account?.accent || ACCENT[e.account?.vertical] || '#2E4057';
  const b = e.charts?.account_vs_benchmark;
  if (b) chart(document.getElementById('emChartBench' + key), { type: 'bar', data: { labels: b.categories,
    datasets: Object.entries(b.series).map(([k, v], i) => ({ label: k, data: v, backgroundColor: i ? '#B8C4D0' : accent, borderRadius: 6 })) },
    options: { scales: { y: { beginAtZero: true, ticks: { callback: v => v + '%' } } } } });
  const t = e.charts?.demand_trend;
  if (t) chart(document.getElementById('emChartDemand' + key), { type: 'line', data: { labels: t.categories,
    datasets: Object.entries(t.series).map(([k, v], i) => ({ label: k, data: v, borderColor: i ? '#94A3B8' : accent, backgroundColor: i ? '#94A3B8' : accent, borderDash: i ? [5, 4] : [], tension: 0.25, pointRadius: 3 })) } });
  (e.charts?.cards || []).forEach((c, i) => {
    if (!c) return;
    chart(document.querySelector(`canvas[data-card-chart="${key}${i}"]`), { type: 'bar', data: { labels: c.labels.map(l => (l.length > 34 ? l.slice(0, 33) + '…' : l)),
      datasets: [{ label: c.unit, data: c.values, backgroundColor: accent, borderRadius: 5 }] },
      options: { indexAxis: 'y', plugins: { legend: { display: false } }, scales: { x: { beginAtZero: true } } } });
  });
}

function copyEmail(d, btn) {
  const e = d.email, ec = e.email_copy, aa = e.ads_analysis, mm = e.market_mapping, ro = e.rollup, op = e.opportunity_sizing;
  const sym = e.account.currency_symbol;
  const strip = s => String(s || '').replace(/<\/?b>/g, '');
  const support = {};
  (mm.card_market_support || []).forEach(s => { support[s.card_title] = s.supporting_facts || []; });
  const lines = [`Subject: ${ec.subject}`, '', ec.banner_headline, '', 'Hi [Customer name],', '', ec.hook, '', 'WHY NOW', ...ec.why_now_bullets.map(b => `- ${strip(b)}`), '',
    `${ec.stat_label}: ${moneyFull(ro.revenue_opportunity, sym)} (${ec.stat_sub})`, ec.impact_line, '', 'WHERE THIS SHOWS UP', ec.scope_intro,
    ...Object.entries(ro.campaign_revenue || {}).map(([n, v]) => `- ${n}: ${moneyFull(v, sym)}`), '', "WHAT'S HOLDING YOU BACK", ec.cards_intro, ''];
  aa.recommendation_cards.forEach((c, i) => {
    lines.push(`${i + 1}. ${c.title} (${c.priority} priority, ${c.timeframe})`, `   Analysis: ${c.what_data_shows}`);
    (support[c.title] || []).forEach(f => lines.push(`   Market check (${f.vendor}): ${f.account_vs_market}`));
    c.recommended_steps.forEach(s => lines.push(`   - ${s}`));
    lines.push(`   What to watch: ${c.what_to_watch}`, '');
  });
  if (aa.already_working.length) lines.push(ec.working_intro, ...aa.already_working.map(w => `- ${w}`), '');
  lines.push(ec.opportunity_intro, `- +${count(op.additional_impressions_estimate)} more impressions this quarter`, `- +${count(op.additional_clicks_estimate)} more clicks at today's click rate`,
    `- Impression share target ${Math.round(op.target_impression_share_pct)}% (from ${Math.round(op.current_impression_share_pct)}%)`, '', ec.fix_title.toUpperCase(), ec.fix_body, '',
    'Best regards,', '[Seller name]', '', ec.ps);
  const done = () => { const t = btn.innerHTML; btn.innerHTML = `${icon('check')}Copied`; setTimeout(() => { btn.innerHTML = t; }, 1800); };
  navigator.clipboard?.writeText(lines.join('\n')).then(done, () => alert('Copy is not available in this browser.'));
}

// ---------------------------------------------------------------- one campaign
async function selectCampaign(cid) {
  const c0 = (OVERVIEW?.campaigns || []).find(x => x.campaign_id === cid);
  if (c0 && c0.account_id !== AM.account) { AM.account = c0.account_id; fillAccountPicker(); }
  AM.campaign = cid;
  fillCampaignPicker();
  destroyCharts();
  const body = document.getElementById('amBody');
  setHeading(c0 ? c0.campaign_name : 'Campaign', c0 ? `${c0.account_id} · ${c0.vertical} · ${c0.campaign_type}` : cid);
  setActions(`<button class="btn ghost" id="amBack">${icon('back')}All campaigns of ${esc(AM.account)}</button>`);
  document.getElementById('amBack').addEventListener('click', () => selectAccount(AM.account));
  body.innerHTML = `<div class="card panel">${skel}</div>`;
  let d, acct;
  try {
    [d, acct] = await Promise.all([getJson(`/api/dashboard/campaign/${encodeURIComponent(cid)}`), getJson(`/api/dashboard/account/${encodeURIComponent(AM.account)}`).catch(() => null)]);
  } catch (err) { body.innerHTML = `<div class="card panel"><div class="fail-b">This campaign could not be loaded: ${esc(err.message)}</div></div>`; return; }
  if (AM.campaign !== cid) return;
  if (acct) { AM.campaignEmails = new Set(acct.campaignEmails || []); fillCampaignPicker(); }
  renderCampaign(d, acct);
}

function renderCampaign(d, acct) {
  const c = d.campaign || {};
  const cur = c.currency;
  setActions(`<button class="btn ghost" id="amBack">${icon('back')}All campaigns of ${esc(c.account_id)}</button>
    ${d.email && d.pdfAvailable ? `<a class="btn" href="/api/dashboard/pdf/campaign/${encodeURIComponent(c.campaign_id)}">${icon('download')}Download PDF</a>` : ''}
    ${d.email ? `<button class="btn ghost" id="amCopy">${icon('copy')}Copy email</button>` : ''}
    <button class="btn ghost" data-ask="${esc(`What is happening in the campaign "${c.campaign_name}" (${c.campaign_id}) and what should the customer change?`)}" data-mode="agent">${icon('spark')}Ask LensS</button>`);
  document.getElementById('amBack').addEventListener('click', () => selectAccount(c.account_id));
  const finding = String(c.has_finding) === '1';
  const material = String(c.material_flag) === '1';
  const lowerName = String(c.campaign_name || '').toLowerCase();
  const related = (acct?.email?.ads_analysis?.recommendation_cards || []).map((r, i) => ({ ...r, n: i + 1 }))
    .filter(r => `${r.title} ${r.what_data_shows} ${(r.recommended_steps || []).join(' ')}`.toLowerCase().includes(lowerName));
  const share = acct?.email?.rollup?.campaign_revenue?.[c.campaign_name];
  const html = [contextBar(c, c)];
  html.push(`<div class="am-kpis">
    ${xkpi('Spend', money(c.spend, cur), `${signed(c.spend_qoq_change_pct, 0)} on the prior quarter`, 'cash')}
    ${xkpi('Revenue · ROAS', money(c.revenue, cur), `${roas(c.roas)} · ${num(c.conversions) ?? '—'} conversions`, 'gap')}
    ${xkpi('Impression share', pc(c.impression_share_pct), `${compact(c.impressions)} of ${compact(c.eligible_impressions)} eligible`, 'eye')}
    ${xkpi('Lost to rank · budget', `${pc(c.lost_to_rank_pct, 0)} · ${pc(c.lost_to_budget_pct, 0)}`, `${compact(c.missed_impressions)} missed impressions`, 'alert', '', c.constraint_label === 'Healthy' ? 'x-good' : 'x-bad')}
    ${xkpi('Revenue opportunity', num(c.revenue_opportunity) ? money(c.revenue_opportunity, cur) : '—', material ? 'a material campaign: its share of the account\'s opportunity' : 'not material to the account\'s gap', 'target')}
    ${xkpi('Clicks · CTR · CPC', compact(c.clicks), `${pc(c.ctr_pct)} CTR · ${money(c.avg_cpc, cur)} CPC`, 'click')}
  </div>`);
  html.push(`<div class="grid two"><div class="card panel"><div class="panel-head"><div><h3>What the analysis found</h3><div class="panel-sub">The pipeline's finding for this campaign and its ML evidence.</div></div></div>
      <div class="diag"><div class="diag-meta">${consChip(c.constraint_label)}${material ? '<span class="chip warn">material</span>' : '<span class="chip neutral">not material</span>'}${String(c.outlier_flag) === '1' ? '<span class="chip bad">statistical outlier</span>' : ''}${num(c.anomaly_score) !== null ? `<span class="chip neutral">anomaly score ${num(c.anomaly_score).toFixed(2)}</span>` : ''}${c.cluster_label !== null && c.cluster_label !== undefined ? `<span class="chip neutral">cluster ${esc(c.cluster_label)}</span>` : ''}</div>
      ${finding ? `<p>${esc(c.finding_diagnosis)}</p><p><b>Recommended action:</b> ${esc(c.finding_action)}${num(c.finding_severity) !== null ? ` <span class="muted">(severity ${Math.round(num(c.finding_severity) * 100)}%)</span>` : ''}</p>`
        : `<p>${material ? 'This campaign is one of the material campaigns behind the account\'s missed impressions.' : `Not one of the campaigns behind ${Math.round(ruleVal('materiality_cutoff', 0.7) * 100)}% of the account's missed impressions, so the email doesn't single it out.`}</p>`}
      ${share ? `<p>In the email: <b>${moneyFull(share, acct.email.account.currency_symbol)}</b> of the account's revenue opportunity sits here.</p>` : ''}
      ${related.length ? `<div class="rec-lab">Recommendations in the email that name this campaign</div><ul>${related.map(r => `<li><b>${r.n}. ${esc(r.title)}</b> <span class="muted">(${esc(r.priority)})</span></li>`).join('')}</ul>` : ''}</div></div>
    <div class="card panel"><div class="panel-head"><div><h3>Settings</h3><div class="panel-sub">How the campaign is set up.</div></div></div>
      <div class="setting-list">${[['Type', `${c.campaign_type} · ${c.campaign_subtype || ''}`], ['Status', c.campaign_status], ['Bid strategy', c.bid_strategy], ['Network', c.network],
        ['Devices', c.device_targeting], ['Locations', c.location_targeting], ['Delivery', c.delivery_method], ['Daily budget', money(c.daily_budget, cur)],
        ['Monthly cap', money(c.monthly_budget_cap, cur)], ['Budget utilisation', pc(c.budget_utilization_pct, 0)], ['Avg quality score', c.avg_quality_score ?? '—'],
        ['Keywords · ads', `${count(c.keyword_count)} · ${count(c.active_ad_count)}`], ['Expected CTR', c.expected_ctr_rating], ['Ad relevance', c.ad_relevance_rating],
        ['Landing page', c.landing_page_experience_rating], ['Policy issues', count(c.policy_issues_count)]].map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v ?? '—')}</b></div>`).join('')}</div></div></div>`);
  html.push(`<div class="grid two" style="margin-top:14px"><div class="card panel"><div class="panel-head"><div><h3>Month by month</h3><div class="panel-sub">Spend (${esc(cur)}) and conversions in the report period.</div></div></div><div class="chart-box"><canvas id="cpTrend"></canvas></div></div>
    <div class="card panel"><div class="panel-head"><div><h3>Device mix</h3><div class="panel-sub">Share of impressions, clicks and spend by device.</div></div></div><div class="chart-box"><canvas id="cpDevice"></canvas></div></div></div>`);
  const e = d.email;
  const g = d.generation || {};
  const running = g.status === 'running';
  const when = (v) => { const t = v ? new Date(v) : null; return t && !isNaN(t) ? t.toLocaleString() : ''; };
  const meta = d.emailMeta;
  const genBtn = d.canGenerate ? `<button class="btn${e ? ' ghost' : ''} gen-btn" id="amGenerate" ${running ? 'disabled' : ''}>${icon('spark')}${running ? 'Generating…' : e ? 'Regenerate email' : 'Generate email'}</button>` : '';
  const genNote = running
    ? `<div class="gen-note running"><span class="gen-spin" aria-hidden="true"></span><div><b>Writing this campaign's email.</b> The recommendation pipeline is running in Databricks (started ${esc(when(g.requested_at))}${g.requested_by ? ` by ${esc(g.requested_by)}` : ''}). It takes about 2–4 minutes; this page updates by itself.${g.run_page_url ? ` <a href="${esc(g.run_page_url)}" target="_blank" rel="noopener">See the run</a>` : ''}</div></div>`
    : g.status === 'failed' ? `<div class="gen-note failed"><b>The last attempt failed</b> (${esc(when(g.finished_at || g.requested_at))}): ${esc(g.error || 'unknown error')}${e ? '. The email below is the latest one that succeeded.' : '.'}</div>` : '';
  html.push(`<section class="am-sec"><h2>${icon('mail')} The campaign email <span class="sect-note">${e
    ? `about this campaign only, ready to send${e.generated_at ? ` · drafted ${esc(when(e.generated_at) || String(e.generated_at).slice(0, 10))} by ${esc((e.models_used || [e.model]).join(', '))}` : ''}${meta && meta.source === 'app' && meta.by ? ` · generated by ${esc(meta.by)}` : ''}${meta && meta.notes ? ` · notes: “${esc(meta.notes)}”` : ''}`
    : 'not generated yet for this campaign'}</span><span class="gen-slot">${genBtn}</span></h2>${genNote}
    ${e ? emailHtml({ email: e, campaigns: [c] })
      : running ? '' : `<div class="card panel"><p class="diag">No email has been generated for this campaign yet. ${d.canGenerate ? '<b>Generate email</b> writes one now from this campaign\'s own data and the market research (about 2–4 minutes). ' : ''}Until then the account's email covers it${share ? ` (its share: <b>${moneyFull(share, acct.email.account.currency_symbol)}</b>)` : ''}: <button class="ask-link plain" data-open-account="${esc(c.account_id)}">open the account email</button>.</p></div>`}</section>`);
  const hasDetail = (d.keywords || []).length + (d.searchTerms || []).length + (d.negatives || []).length + (d.ads || []).length;
  html.push(`<section class="am-sec"><h2>The evidence underneath</h2><div class="card panel">${hasDetail ? evidenceTabs(d, cur, 'campaign') : '<div class="muted">No keyword, search-term, negative-keyword or ad detail was pulled for this campaign (the detail covers the campaigns analysts dig into).</div>'}</div></section>`);
  document.getElementById('amBody').innerHTML = html.join('');
  if (e) { drawEmailCharts(e); document.getElementById('amCopy')?.addEventListener('click', (ev) => copyEmail(d, ev.currentTarget)); }
  document.getElementById('amGenerate')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    const started = await startCampaignEmail(c, !!e);
    btn.disabled = false;
    if (started) selectCampaign(c.campaign_id);   // shows the running state, then follows it
  });
  if (running) watchGeneration(c.campaign_id);
  const tr = d.trend || [];
  chart(document.getElementById('cpTrend'), { type: 'bar', data: { labels: tr.map(t => t.month_label), datasets: [
    { label: `Spend (${cur})`, data: tr.map(t => num(t.spend)), backgroundColor: '#0B6E99', borderRadius: 6, yAxisID: 'y' },
    { label: 'Conversions', data: tr.map(t => num(t.conversions)), type: 'line', borderColor: '#25E2CC', backgroundColor: '#25E2CC', yAxisID: 'y1', tension: 0.25 }] },
    options: { scales: { y: { beginAtZero: true }, y1: { beginAtZero: true, position: 'right', grid: { drawOnChartArea: false } } } } });
  const dv = d.devices || [];
  chart(document.getElementById('cpDevice'), { type: 'bar', data: { labels: dv.map(x => x.device), datasets: [
    { label: 'Impressions %', data: dv.map(x => num(x.impressions_pct)), backgroundColor: '#003B5C', borderRadius: 5 },
    { label: 'Clicks %', data: dv.map(x => num(x.clicks_pct)), backgroundColor: '#0B6E99', borderRadius: 5 },
    { label: 'Spend %', data: dv.map(x => num(x.spend_pct)), backgroundColor: '#25E2CC', borderRadius: 5 }] },
    options: { scales: { y: { beginAtZero: true, ticks: { callback: v => v + '%' } } } } });
}

/** Follows a running Generate / Regenerate until it finishes, then reloads the campaign (if it is still open). */
let genTimer = null;
function watchGeneration(cid) {
  clearTimeout(genTimer);
  genTimer = setTimeout(async () => {
    if (AM.campaign !== cid) return;
    let s;
    try { s = await getJson(`/api/dashboard/campaign/${encodeURIComponent(cid)}/generation`); } catch { watchGeneration(cid); return; }
    if (AM.campaign !== cid) return;
    if (s.status === 'running') { watchGeneration(cid); return; }
    if (s.status === 'done') AM.campaignEmails = new Set([...(AM.campaignEmails || []), cid]);
    selectCampaign(cid);
  }, 10000);
}

/** Account and campaign, in bold, between the pickers and the figures. */
function contextBar(a, c) {
  return `<div class="am-context"><span class="am-ctx-l">Account</span><b>${esc(a.account_id)} · ${esc(a.vertical)} (${esc(a.country)})</b>
    <span class="am-ctx-sep" aria-hidden="true">›</span><span class="am-ctx-l">Campaign</span>${c
      ? `<b>${esc(c.campaign_name)}</b><span class="muted mono">${esc(c.campaign_id)} · ${esc(c.campaign_type)}</span>`
      : '<b>All campaigns</b>'}</div>`;
}

// ================================================================= persona, navigation, lists
function setPersona(p) {
  const am = p === 'am';
  document.getElementById('execView').hidden = am;
  document.getElementById('amView').hidden = !am;
  document.getElementById('personaSel').value = am ? 'am' : 'exec';
  if (am && !AM.account) selectAccount('');
  window.scrollTo({ top: 0 });
}
document.getElementById('personaSel').addEventListener('change', (e) => setPersona(e.target.value));
const personaPick = document.getElementById('personaSel');
personaPick.hidden = !document.querySelector('.tabs button[data-tab="home"].on');
document.querySelector('.tabs').addEventListener('click', (e) => {
  const b = e.target.closest('button[data-tab]');
  if (b) personaPick.hidden = b.dataset.tab !== 'home';
});

/** Opens an account (or one campaign) in the account manager view, from anywhere in the app. */
function goHome() { if (!document.querySelector('.tabs button[data-tab="home"].on') && window.showTab) window.showTab('home'); }
window.openAccount = (aid) => { goHome(); setPersona('am'); selectAccount(aid); };
window.openCampaign = async (cid) => { goHome(); setPersona('am'); await overviewReady.catch(() => null); selectCampaign(cid); };

const LIST_RULES = {
  all: 'Every campaign in the pilot.', account: 'All campaigns of this account.', vertical: 'All campaigns in this vertical.', type: 'All campaigns of this type.',
  rank_limited: () => `Loses ≥ ${ruleVal('rank_limited_lost_pct', 25)}% of impression share to rank, more than to budget.`,
  budget_limited: () => `Loses ≥ ${ruleVal('budget_limited_lost_pct', 10)}% of impression share to budget.`,
  healthy: 'Below both thresholds.', underspend: () => `Budget utilisation under ${ruleVal('underspend_utilization_pct', 60)}%.`,
  material: () => `The campaigns behind ${Math.round(ruleVal('materiality_cutoff', 0.7) * 100)}% of each account's missed impressions, or with a pipeline finding.`,
  with_finding: 'Campaigns the pipeline found materially worth acting on.',
};
let listRows = [];
/** The campaigns window, shared by the Command Center and the Explorer. */
async function showCampaignList({ url, title, rule, file }) {
  const dlg = document.getElementById('acctDialog');
  document.getElementById('acctTitle').textContent = title || 'Campaigns';
  document.getElementById('acctRule').textContent = typeof rule === 'function' ? rule() : (rule || '');
  document.getElementById('acctSum').textContent = 'Loading campaigns…';
  document.getElementById('acctBody').innerHTML = '<div class="skel"></div><div class="skel"></div><div class="skel short"></div>';
  document.getElementById('acctCsv').disabled = true;
  if (!dlg.open) dlg.showModal();
  let d;
  try { d = await getJson(url); } catch (err) {
    document.getElementById('acctSum').textContent = 'These campaigns could not be loaded. Please try again.';
    document.getElementById('acctBody').innerHTML = ''; return;
  }
  const t = d.totals || {};
  listRows = d.rows || [];
  document.getElementById('acctSum').innerHTML = `<b>${count(t.campaigns)}</b> campaigns · <b>${money(t.spend_eur)}</b> spend · <b>${money(t.revenue_opportunity_eur)}</b> revenue opportunity · <b>${compact(t.missed_impressions)}</b> missed impressions <span class="muted">(EUR)</span>`;
  document.getElementById('acctBody').innerHTML = `<table class="nice"><thead><tr><th>Campaign</th><th>Account</th><th>Type</th><th>Constraint</th><th>Spend</th><th>Impression share</th><th>Lost to rank · budget</th><th>ROAS</th><th>Opportunity</th></tr></thead>
    <tbody>${listRows.map(r => `<tr class="click" data-open-campaign="${esc(r.campaign_id)}"><td><b>${esc(r.campaign_name)}</b><div class="muted mono">${esc(r.campaign_id)}</div></td><td class="mono">${esc(r.account_id)}</td>
      <td>${esc(r.campaign_type)}</td><td>${consChip(r.constraint_label)}</td><td>${money(r.spend, r.currency)}</td><td>${pc(r.impression_share_pct)}</td>
      <td>${pc(r.lost_to_rank_pct, 0)} · ${pc(r.lost_to_budget_pct, 0)}</td><td>${roas(r.roas)}</td><td>${num(r.revenue_opportunity) ? money(r.revenue_opportunity, r.currency) : '—'}</td></tr>`).join('')}</tbody></table>`;
  document.getElementById('acctCsv').disabled = !listRows.length;
  document.getElementById('acctCsv').onclick = () => {
    const cols = Object.keys(listRows[0] || {});
    const cell = v => (v === null || v === undefined ? '' : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
    const csv = [`# ${title}: ${document.getElementById('acctRule').textContent}`, cols.join(','), ...listRows.map(r => cols.map(c => cell(r[c])).join(','))].join('\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
    a.download = `${file || 'lenss-campaigns'}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
}
window.showCampaignList = showCampaignList;
document.getElementById('acctClose').addEventListener('click', () => document.getElementById('acctDialog').close());
document.getElementById('acctDialog').addEventListener('click', (e) => { if (e.target.id === 'acctDialog') e.target.close(); });

document.addEventListener('click', (e) => {
  const oc = e.target.closest('[data-open-campaign]');
  if (oc && e.target.closest('.sel-cell')) return;
  if (oc) { e.preventDefault(); document.getElementById('acctDialog').close?.(); window.openCampaign(oc.dataset.openCampaign); return; }
  const oa = e.target.closest('[data-open-account]');
  if (oa) { e.preventDefault(); window.openAccount(oa.dataset.openAccount); return; }
  const li = e.target.closest('#tab-home [data-list]');
  if (li) {
    const list = li.dataset.list, value = li.dataset.value || '';
    showCampaignList({ url: `/api/dashboard/campaigns?list=${encodeURIComponent(list)}${value ? '&value=' + encodeURIComponent(value) : ''}`,
      title: li.dataset.title || 'Campaigns', rule: LIST_RULES[list] || '', file: `lenss-${list}${value ? '-' + value.replace(/\W+/g, '-').toLowerCase() : ''}` });
  }
});

loadExec().catch(err => {
  console.error('Command Center failed to load', err);
  document.getElementById('heroSub').textContent = 'Some figures could not be loaded. Please refresh the page.';
});
})();
