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
function renderHero(s) {
  document.getElementById('heroGreeting').textContent = greeting();
  document.getElementById('heroEyebrow').textContent = `Executive · ${s.report_period || ''} pilot portfolio${s.asOf ? ` · data as of ${s.asOf}` : ''}`;
  document.getElementById('heroSub').innerHTML = `Our <b>${count(s.accounts)}</b> pilot accounts spent <b>${money(s.spend_eur)}</b> this quarter ` +
    `(${signed(s.spend_qoq_change_pct, 0)} on the prior quarter) at <b>${roas(s.roas)}</b> ROAS, but showed up for only <b>${pc(s.impression_share_pct)}</b> of the searches they were eligible for. ` +
    `Closing the gap to each vertical's benchmark is worth about <b>${money(s.revenue_opportunity_eur)}</b> of revenue this quarter.`;
  document.getElementById('heroProgress').innerHTML = `${stack(s.impression_share_pct, s.lost_to_budget_pct, s.lost_to_rank_pct)}
    <div class="hp-legend"><span><b>${pc(s.impression_share_pct)}</b> won · <b>${pc(s.lost_to_budget_pct)}</b> lost to budget · <b>${pc(s.lost_to_rank_pct)}</b> lost to rank</span><span>${count(s.campaigns)} campaigns</span></div>`;
  // The portfolio's tiles, the same set as an account's in the account manager view.
  document.getElementById('execKpis').innerHTML = [
    xkpi('Spend', money(s.spend_eur), `${signed(s.spend_qoq_change_pct, 0)} on the prior quarter`, 'cash'),
    xkpi('Revenue · ROAS', money(s.revenue_eur), `${roas(s.roas)} · ${count(s.conversions)} conversions`, 'gap'),
    xkpi('Impression share', pc(s.impression_share_pct), `${compact(s.impressions)} of ${compact(s.eligible_impressions)} eligible`, 'eye', '', 'x-bad'),
    xkpi('Lost to rank · budget', `${pc(s.lost_to_rank_pct, 0)} · ${pc(s.lost_to_budget_pct, 0)}`, 'of eligible impressions', 'alert'),
    xkpi('Revenue opportunity', money(s.revenue_opportunity_eur), `+${compact(s.additional_impressions)} impressions · +${compact(s.additional_clicks)} clicks`, 'target', '', 'x-good'),
    xkpi('Recommendations', count(s.recommendations), `${count(s.high_priority_recommendations)} high priority · ${count(s.accounts)} emails`, 'mail'),
  ].join('');
  const when = (v) => { const d = v ? new Date(String(v).replace(' ', 'T') + 'Z') : null; return d && !isNaN(d) ? d.toLocaleString() : v; };
  document.getElementById('heroNote').innerHTML = `<div>The opportunity is what each account would earn at its vertical's benchmark impression share, worked out from the campaign data (not by AI). Totals in EUR.</div>` +
    (s.data_refreshed_at ? `<div class="hero-refresh">Data refreshed on ${esc(when(s.data_refreshed_at))}</div>` : '');
}

function renderExecSummary(s, o) {
  const accts = o.accounts || [];
  if (!accts.length) return;
  const rank = accts.filter(a => a.primary_constraint === 'rank-constrained').length;
  const bottom = rank >= accts.length / 2
    ? `${rank} of ${accts.length} accounts have budget but lose auctions on bid and quality: the conversation is about bids and ad quality, not more spend.`
    : `Most accounts are capped by budget: the conversation is about raising budgets where the return is proven.`;
  document.getElementById('execSumBottom').innerHTML = `<span class="es-bl">Bottom line</span>${esc(bottom)}`;
  // Words on the left, the figures on the right (each figure once). Each row leads to its place on this page.
  const rows = [['execKpis', 'The portfolio', `Spending more than last quarter, but losing most auctions on ad rank rather than budget.`, [
    [money(s.revenue_opportunity_eur), 'opportunity', 'good'], [pc(s.impression_share_pct), 'share won', 'brand'], [pc(s.lost_to_rank_pct), 'lost to rank', 'bad']]]];
  accts.forEach(a => {
    const budget = a.primary_constraint === 'budget-constrained';
    const reason = budget ? 'Capped by its daily budget before demand runs out' : a.primary_constraint === 'rank-constrained'
      ? 'Has budget but loses auctions to competitors on bid and quality' : 'Healthy and riding a demand surge';
    rows.push([`card-${a.account_id}`, `${a.vertical} · ${a.country}`, `${reason}. First fix: ${String(a.top_recommendation || '—').replace(/\.$/, '')}.`, [
      [money(a.revenue_opportunity, a.currency), 'at stake', budget ? 'warn' : 'bad'], [pc(a.impression_share_pct), 'share won', 'brand'],
      [pc(budget ? a.lost_to_budget_pct : a.lost_to_rank_pct), budget ? 'lost to budget' : 'lost to rank', budget ? 'warn' : 'bad']]]);
  });
  document.getElementById('execSumList').innerHTML = rows.map(([id, label, line, figs], i) => `
    <li><a class="es-row" href="#${id}" data-jump="${esc(id)}">
      <span class="es-n">${i + 1}</span>
      <span class="es-text"><span class="es-label">${esc(label)}</span><span class="es-line">${esc(line)}</span></span>
      <span class="es-figs">${figs.map(([v, l, tone]) => `<span class="es-fig es-${tone}"><b>${v}</b><small>${esc(l)}</small></span>`).join('')}</span></a></li>`).join('');
}
// A summary row scrolls to its place on this page and briefly highlights it.
document.getElementById('execSumList').addEventListener('click', (e) => {
  const a = e.target.closest('[data-jump]');
  const el = a && document.getElementById(a.dataset.jump);
  if (!el) return;
  e.preventDefault();
  el.scrollIntoView({ behavior: 'smooth', block: 'center' });
  el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash');
});

function renderAccountCards(o) {
  const accts = o.accounts || [];
  const why = {};
  (o.whyNow || []).forEach(f => { (why[f.account_id] ||= []).push(f); });
  const top = accts[0];
  setTake('ch2Take', top ? `<b>${esc(top.vertical)}</b> (${esc(top.country)}) has the most at stake: <b>${money(top.revenue_opportunity, top.currency)}</b> this quarter. ` +
    `Each card shows what limits the account, its first fix and the market signal its email leads with.` : '');
  document.getElementById('acctCards').innerHTML = accts.map(a => {
    const f = (why[a.account_id] || [])[0];
    const eur = a.currency !== 'EUR' ? `<span>≈ ${money(a.revenue_opportunity_eur)}</span>` : '';
    return `<div class="acard" id="card-${esc(a.account_id)}" style="--acc:${ACCENT[a.vertical] || '#0B6E99'}">
      <div class="acard-top"><div><div class="acard-v">${esc(a.vertical)} · ${esc(a.country)}</div><div class="acard-id">${esc(a.account_id)} · ${count(a.campaigns)} campaigns</div></div>${consChip(a.primary_constraint)}</div>
      <div class="acard-opp"><b>${money(a.revenue_opportunity, a.currency)}</b><span>revenue opportunity this quarter</span>${eur}</div>
      <div>${stack(a.impression_share_pct, a.lost_to_budget_pct, a.lost_to_rank_pct)}</div>
      <div class="acard-row">
        <div><small>Spend · ROAS</small><b>${money(a.spend, a.currency)}</b><small>${roas(a.roas)} · ${signed(a.spend_qoq_change_pct, 0)}</small></div>
        <div><small>Impression share</small><b>${pc(a.impression_share_pct)}</b><small>benchmark ${pc(a.benchmark_impression_share_pct, 0)}</small></div>
        <div><small>Lost to ${a.primary_constraint === 'budget-constrained' ? 'budget' : 'rank'}</small><b>${pc(a.primary_constraint === 'budget-constrained' ? a.lost_to_budget_pct : a.lost_to_rank_pct)}</b><small>of eligible</small></div>
      </div>
      <div class="acard-fix"><b>First fix:</b> ${esc(a.top_recommendation || '—')} <span class="muted">· ${count(a.recommendation_count)} recommendations, ${count(a.high_priority_recommendations)} high priority</span></div>
      ${f ? `<div class="acard-why"><b>Why now:</b> ${esc(f.account_vs_market)} <span class="muted">(${esc(f.vendor)})</span></div>` : ''}
      <div class="acard-actions"><button class="btn" data-open-account="${esc(a.account_id)}">${icon('mail', 'ico-sm')} Open account &amp; email</button>
        <button class="view-btn" data-list="account" data-value="${esc(a.account_id)}" data-title="${esc(a.vertical)} campaigns">Campaigns</button>
        ${askBtn(`Why is the ${a.vertical} account in ${a.country} (${a.account_id}) ${a.primary_constraint}, and what should we tell the customer?`)}</div>
    </div>`;
  }).join('');
}

function renderShareLoss(s, o) {
  const by = {};
  (o.shareLoss || []).forEach(r => { (by[r.account_id] ||= {})[r.reason] = r.share_pct; by[r.account_id].name = `${r.vertical}`; });
  setTake('ch3Take', `<b>${pc(s.lost_to_rank_pct)}</b> of the portfolio's eligible impressions go to competitors on ad rank and <b>${pc(s.lost_to_budget_pct)}</b> are cut off by budget. ` +
    `${count(s.rank_limited_campaigns)} campaigns are rank-limited and ${count(s.budget_limited_campaigns)} budget-limited, so the fix depends on the account.`);
  panel('pnlShareLoss', 'Where each account\'s impression share goes', 'Won, lost to budget and lost to rank, weighted by eligible impressions.',
    { q: 'For each account, how much impression share is won, lost to budget and lost to rank, and what does that mean for the recommendation?', mode: 'chat' },
    (o.accounts || []).map(a => { const r = by[a.account_id] || {};
      return `<div class="sl-row"><div class="sl-top"><span><b>${esc(a.vertical)}</b> <span class="muted">${esc(a.account_id)}</span></span><span>${pc(r.Won)} won</span></div>${stack(r.Won, r['Lost to budget'], r['Lost to rank'])}</div>`; }).join('') + stackLegend);
}

function renderPriority(o) {
  const rows = o.priority || [];
  const top = rows.slice(0, 5);
  setTake('ch4Take', `Start with these. The top three: ${rows.slice(0, 3).map(r => `<b>${esc(r.campaign_name)}</b> (${esc(r.account_id)})`).join(', ')}.`);
  panel('pnlPriority', 'Campaigns to fix first', 'The biggest share of the revenue opportunity. Click a campaign to open it.',
    { q: 'Which campaigns have the largest revenue opportunity and what is the recommended action for each?', mode: 'chat' },
    `<div class="table-scroll"><table class="nice"><thead><tr><th>Campaign</th><th>Account</th><th>What limits it</th><th>Opportunity</th><th>Recommended action</th></tr></thead><tbody>
    ${top.map(r => `<tr class="click" data-open-campaign="${esc(r.campaign_id)}"><td><b>${esc(r.campaign_name)}</b></td><td class="mono">${esc(r.account_id)}</td>
      <td>${consChip(r.constraint_label)}</td><td><b>${money(r.revenue_opportunity, r.currency)}</b></td><td>${esc(r.finding_action || '—')}</td></tr>`).join('')}</tbody></table></div>
    ${rows.length > top.length ? `<div class="panel-note"><button class="view-btn" data-list="material" data-title="Campaigns to fix">See all ${rows.length} campaigns</button></div>` : ''}`);
}

async function loadExec() {
  summaryReady.then(renderHero).catch(err => {
    console.error(err); document.getElementById('heroSub').textContent = 'Some figures could not be loaded. Please refresh the page.'; });
  ['pnlShareLoss', 'pnlPriority'].forEach(id => { const el = document.getElementById(id); if (el && !el.innerHTML.trim()) el.innerHTML = skel; });
  const [s, o] = await Promise.all([summaryReady, overviewReady]);
  renderExecSummary(s, o);
  renderAccountCards(o);
  renderShareLoss(s, o);
  renderPriority(o);
  fillAccountPicker();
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

function campaignsTable(rows, cur) {
  return `<div class="table-scroll"><table class="nice"><thead><tr><th>Campaign</th><th>Type</th><th>Constraint</th><th>Spend</th><th>Budget used</th><th>Impression share</th><th>Lost to rank · budget</th><th>ROAS</th><th>Opportunity</th><th>Pipeline finding</th></tr></thead><tbody>
  ${rows.map(c => `<tr class="click" data-open-campaign="${esc(c.campaign_id)}"><td><b>${esc(c.campaign_name)}</b>${(AM.campaignEmails || new Set()).has(c.campaign_id) ? ' <span class="xp-tag ok">✉ email</span>' : ''}<div class="muted mono">${esc(c.campaign_id)}</div></td>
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
  html.push(`<section class="am-sec"><h2>All campaigns <span class="sect-note">${(d.campaigns || []).length} campaigns; click one to see it alone</span></h2><div class="card panel">${campaignsTable(d.campaigns || [], cur)}</div></section>`);
  html.push(`<section class="am-sec"><h2>${icon('mail')} The recommendation email <span class="sect-note">ready to send, as the customer will read it${e && e.generated_at ? ` · drafted ${esc(String(e.generated_at).slice(0, 10))} by ${esc((e.models_used || [e.model]).join(', '))}` : ''}</span></h2>
    ${e ? emailHtml(d) : '<div class="card panel"><div class="fail-b">No recommendation email has been generated for this account yet (run the deploy\'s pipeline step).</div></div>'}</section>`);
  html.push(`<section class="am-sec"><h2>The evidence underneath <span class="sect-note">keyword, query, negative-keyword, ad and auction detail</span></h2><div class="card panel">${evidenceTabs(d, cur)}</div></section>`);
  document.getElementById('amBody').innerHTML = html.join('');
  if (e) { drawEmailCharts(e); document.getElementById('amCopy')?.addEventListener('click', (ev) => copyEmail(d, ev.currentTarget)); }
}

// ---------------------------------------------------------------- the email, as a page
function emailHtml(d) {
  const e = d.email, ec = e.email_copy || {}, aa = e.ads_analysis || {}, mm = e.market_mapping || {}, ro = e.rollup || {}, op = e.opportunity_sizing || {};
  const acc = e.account || {};
  const sym = acc.currency_symbol || acc.currency || '';
  const support = {};
  (mm.card_market_support || []).forEach(s => { support[s.card_title] = s.supporting_facts || []; });
  const idByName = {};
  (d.campaigns || []).forEach(c => { idByName[c.campaign_name] = c.campaign_id; });
  const cards = (aa.recommendation_cards || []).map((c, i) => {
    const facts = support[c.title] || [];
    const ch = (e.charts?.cards || [])[i];
    return `<div class="rec"><div class="rec-head"><span class="rec-n">${i + 1}</span><div><div class="rec-title">Recommendation ${i + 1}: ${esc(c.title)}</div>
      <div class="rec-chips"><span class="rec-chip p-${esc(c.priority)}">${esc(c.priority)} priority</span><span class="rec-chip">${esc(String(c.affects).replace(/_/g, ' '))}</span><span class="rec-chip">${esc(c.timeframe)}</span></div></div></div>
      <div class="rec-body"><div>
        <div class="rec-lab">Analysis</div><div>${esc(c.what_data_shows)}</div>
        ${facts.length ? `<div class="rec-lab">Market check</div><div class="rec-check">${facts.map(f => `<div><div class="v">${esc(f.vendor)}</div>${esc(f.account_vs_market)}</div>`).join('')}</div>` : ''}
        <div class="rec-lab">Recommendation</div><ol>${(c.recommended_steps || []).map(s => `<li>${esc(s)}</li>`).join('')}</ol>
        <div class="rec-lab">What to watch</div><div>${esc(c.what_to_watch)}</div>
      </div><div>${ch ? `<div class="rec-lab">${esc(ch.title)}</div><div class="chart-box"><canvas data-card-chart="${i}"></canvas></div>` : '<div class="muted" style="font-size:12px">No graph: the data has no clean series for this recommendation.</div>'}</div></div></div>`;
  }).join('');
  const camps = Object.entries(ro.campaign_revenue || {}).map(([name, rev]) => `<button class="em-camp"${idByName[name] ? ` data-open-campaign="${esc(idByName[name])}"` : ''}>
    <b>${esc(name)}</b>Material contributor to this quarter's missed opportunity.<br>Estimated opportunity here: <em>${moneyFull(rev, sym)}</em></button>`).join('');
  return `<article class="email" style="--acc:${esc(acc.accent || ACCENT[acc.vertical] || '#2E4057')}">
    <div class="em-head"><span>From:</span><b>Seller, Paid Search Advertising</b><span>To:</span><b>Customer contact, ${esc(String(acc.vertical || '').toLowerCase())} advertiser</b><span>Subject:</span><b>${esc(ec.subject)}</b></div>
    <div class="em-banner"><small>${e.scope === 'campaign' ? `Paid Search Campaign Review · ${esc(e.campaign_name)}` : 'Paid Search Account Review'}</small><h2>${esc(ec.banner_headline)}</h2></div>
    <div class="em-body">
      <p>Hi [Customer name],</p><p>${esc(ec.hook)}</p>
      <div class="em-box"><h3>Why now</h3><ul>${(ec.why_now_bullets || []).map(b => `<li>${rich(b)}</li>`).join('')}</ul></div>
      <div class="em-charts">
        <div class="em-chart"><h4>${esc(e.charts?.account_vs_benchmark?.title || 'Your account vs. vertical benchmark')}</h4><div class="chart-box"><canvas id="emChartBench"></canvas></div></div>
        <div class="em-chart"><h4>${esc(e.charts?.demand_trend?.title || 'Demand trend')}</h4><div class="chart-box"><canvas id="emChartDemand"></canvas></div></div>
      </div>
      <div class="em-stat"><div><small>${esc(ec.stat_label)}</small><b>${moneyFull(ro.revenue_opportunity, sym)}</b></div><span>${esc(ec.stat_sub)}</span></div>
      <p>${esc(ec.impact_line)}</p>
      <div class="em-sub">Where this shows up</div><p class="em-cap">${esc(ec.scope_intro)}</p><div class="em-camps">${camps}</div>
      <div class="em-sub">What's holding you back</div><p class="em-cap">${esc(ec.cards_intro)}</p>${cards}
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

function drawEmailCharts(e) {
  const accent = e.account?.accent || ACCENT[e.account?.vertical] || '#2E4057';
  const b = e.charts?.account_vs_benchmark;
  if (b) chart(document.getElementById('emChartBench'), { type: 'bar', data: { labels: b.categories,
    datasets: Object.entries(b.series).map(([k, v], i) => ({ label: k, data: v, backgroundColor: i ? '#B8C4D0' : accent, borderRadius: 6 })) },
    options: { scales: { y: { beginAtZero: true, ticks: { callback: v => v + '%' } } } } });
  const t = e.charts?.demand_trend;
  if (t) chart(document.getElementById('emChartDemand'), { type: 'line', data: { labels: t.categories,
    datasets: Object.entries(t.series).map(([k, v], i) => ({ label: k, data: v, borderColor: i ? '#94A3B8' : accent, backgroundColor: i ? '#94A3B8' : accent, borderDash: i ? [5, 4] : [], tension: 0.25, pointRadius: 3 })) } });
  (e.charts?.cards || []).forEach((c, i) => {
    if (!c) return;
    chart(document.querySelector(`canvas[data-card-chart="${i}"]`), { type: 'bar', data: { labels: c.labels.map(l => (l.length > 34 ? l.slice(0, 33) + '…' : l)),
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
    ? `about this campaign only, ready to send${e.generated_at ? ` · drafted ${esc(when(e.generated_at) || String(e.generated_at).slice(0, 10))} by ${esc((e.models_used || [e.model]).join(', '))}` : ''}${meta && meta.source === 'app' && meta.by ? ` · generated by ${esc(meta.by)}` : ''}`
    : 'not generated yet for this campaign'}</span><span class="gen-slot">${genBtn}</span></h2>${genNote}
    ${e ? emailHtml({ email: e, campaigns: [c] })
      : running ? '' : `<div class="card panel"><p class="diag">No email has been generated for this campaign yet. ${d.canGenerate ? '<b>Generate email</b> writes one now from this campaign\'s own data and the market research (about 2–4 minutes). ' : ''}Until then the account's email covers it${share ? ` (its share: <b>${moneyFull(share, acct.email.account.currency_symbol)}</b>)` : ''}: <button class="ask-link plain" data-open-account="${esc(c.account_id)}">open the account email</button>.</p></div>`}</section>`);
  const hasDetail = (d.keywords || []).length + (d.searchTerms || []).length + (d.negatives || []).length + (d.ads || []).length;
  html.push(`<section class="am-sec"><h2>The evidence underneath</h2><div class="card panel">${hasDetail ? evidenceTabs(d, cur, 'campaign') : '<div class="muted">No keyword, search-term, negative-keyword or ad detail was pulled for this campaign (the detail covers the campaigns analysts dig into).</div>'}</div></section>`);
  document.getElementById('amBody').innerHTML = html.join('');
  if (e) { drawEmailCharts(e); document.getElementById('amCopy')?.addEventListener('click', (ev) => copyEmail(d, ev.currentTarget)); }
  document.getElementById('amGenerate')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    if (e && !confirm('Regenerate this campaign\'s email? The new email replaces the current one (only the latest is kept).')) return;
    btn.disabled = true;
    btn.innerHTML = `${icon('spark')}Starting…`;
    try {
      const r = await fetch(`/api/dashboard/campaign/${encodeURIComponent(c.campaign_id)}/generate`, { method: 'POST' });
      const s = await r.json();
      if (!r.ok) throw new Error(s.error || 'HTTP ' + r.status);
    } catch (err) {
      alert('The email could not be generated: ' + err.message);
      btn.disabled = false;
      btn.innerHTML = `${icon('spark')}${e ? 'Regenerate email' : 'Generate email'}`;
      return;
    }
    selectCampaign(c.campaign_id);   // shows the running state, then follows it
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
document.getElementById('toAccountManager').addEventListener('click', () => setPersona('am'));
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
