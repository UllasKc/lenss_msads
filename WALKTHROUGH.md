# Command Center Walkthrough: Every Number, Explained

This guide goes through the Command Center from top to bottom. For every number it covers what it means, how it is calculated and where it comes from. Section 1 is a glossary of advertising terms, so start there if the domain is new to you.

Example figures come from the pilot data (Q3 2026, Jul–Sep, three accounts, 22 campaigns). The app always shows the live values.

**Three rules that hold for every number:**
1. **Numbers come from SQL, not AI.** Every figure is computed in the gold views (`deploy/sql/60_certified_views.sql`, `70_command_center_views.sql`) or in deterministic Python in the pipeline. A model only writes text: email copy, diagnoses and recommendations.
2. **Percentages are weighted.** Impression share and its losses are weighted by **eligible impressions** across campaigns, not simple averages. A big campaign counts more than a small one.
3. **EUR totals convert GBP at 1.17.** The Travel account is in GBP. Portfolio totals convert it with the `fx_gbp_to_eur` rule (1.17); account and campaign pages stay in their own currency.

---

## 1. Glossary: advertising terms in plain English

### How an ad gets shown

| Term | Meaning |
|---|---|
| **Search ad** | A text ad shown above or beside search results when someone searches. The advertiser pays when it's clicked |
| **Auction** | Every search runs an instant auction among advertisers who want to show an ad for it. The winners are shown |
| **Bid** | The most the advertiser will pay for one click |
| **Ad rank** | Who wins the auction: roughly **bid × quality**. A high bid with poor quality can lose to a lower bid with great quality |
| **Quality score (QS)** | A 1–10 rating of how relevant and useful the keyword, ad and landing page are. 8+ is strong, 5 or less is weak |
| **Expected CTR** | The platform's prediction of how likely the ad is to be clicked (Above / Average / Below average). Part of quality score |
| **Ad relevance** | How well the ad matches the search. Part of quality score |
| **Landing page experience** | How useful the page you land on after clicking is. Part of quality score |

### Impressions and share: the core of this app

| Term | Meaning |
|---|---|
| **Impression** | One time an ad was shown |
| **Eligible impressions** | Every time the ad *could* have been shown: searches it qualified for. This is the size of the available demand |
| **Missed impressions** | Eligible − won: searches where the ad could have appeared but didn't |
| **Impression share (IS)** | Won ÷ eligible, in %. "We showed up for 15.7% of the searches we could have" |
| **Lost IS (budget)** | % of eligible impressions lost because the **daily budget ran out**. Fix: more budget |
| **Lost IS (rank)** | % of eligible impressions lost because the **ad rank was too low**: competitors bid more or had better quality. Fix: higher bids or better quality, not more budget |
| **Won + lost to budget + lost to rank ≈ 100%** | Every eligible impression is either won or lost for one of these two reasons. This is the three-part bar on the page |
| **Top / absolute top impression share** | % of impressions shown above the search results / in the very first position |
| **Benchmark impression share** | The typical impression share for that vertical (industry), from market research. Insurance 21%, Retail 35%, Travel 40% |

### Clicks, conversions and money

| Abbreviation | Full name | Formula | Example meaning |
|---|---|---|---|
| **CTR** | Click-through rate | clicks ÷ impressions × 100 | 4% = 4 clicks per 100 ads shown |
| **CPC** | Cost per click | spend ÷ clicks | €1.80 per click |
| **Conversion** | — | A sale, quote request, sign-up or booking that came from an ad | |
| **CVR** | Conversion rate | conversions ÷ clicks × 100 | 3.5% of clickers bought |
| **CPA** / cost per conversion | Cost per acquisition | spend ÷ conversions | €34 to win one customer |
| **AOV** | Average order value | revenue ÷ conversions | €96 per order |
| **ROAS** | Return on ad spend | revenue ÷ spend | 6.93x = €6.93 earned per €1 spent |
| **QoQ** | Quarter on quarter | (this quarter − last quarter) ÷ last quarter | +30% = spend grew 30% vs Q2 |
| **YoY** | Year on year | Same quarter last year | |
| **FX** | Foreign exchange | GBP × 1.17 = EUR | |

### Keywords and searches

| Term | Meaning |
|---|---|
| **Keyword** | A word or phrase the advertiser bids on, e.g. "car insurance quote" |
| **Search term** (search query) | What the person actually typed. One keyword can match many search terms |
| **Match type** | How loosely a keyword matches searches. **Exact**: that query (or very close). **Phrase**: queries containing the phrase. **Broad**: anything related, which brings the widest reach and the most irrelevant searches |
| **Negative keyword** | A word that *stops* the ad showing, e.g. "free" or "jobs". Useful, but a careless one can block the advertiser's own good keywords |
| **Negative-keyword conflict** | A negative keyword that blocks one of the account's own active keywords |
| **Competitor brand term** | A search for a competitor's name. These often show the ad but rarely get clicks |

### Campaign structure and settings

| Term | Meaning |
|---|---|
| **Account** | One advertiser (here: an insurer in Germany, a retailer in Greece, a travel company in the UK) |
| **Campaign** | A group of ads with one budget and one set of settings, e.g. "Car Insurance – Brand" |
| **Ad group** | A sub-group inside a campaign with its own keywords and ads |
| **Vertical** | The industry: Insurance, Retail, Travel |
| **Daily budget** | The most a campaign may spend per day |
| **Monthly budget cap** | The most it may spend per month |
| **Budget utilisation** | How much of the daily budget the campaign actually spends, as the platform reports it |
| **Bid strategy** | How bids are set. **Manual CPC**: the advertiser sets them. **Enhanced CPC**: manual, nudged by the platform. **Maximize conversions / Target CPA / Target ROAS**: the platform bids automatically towards a goal |
| **Network** | Where the ads run: the search engine only, or also partner sites |
| **Delivery method** | Standard (spend evenly through the day) or accelerated (spend as fast as possible) |
| **Ad strength** | Rating of an ad (Excellent / Good / Average / Poor), mainly based on how many distinct headlines and descriptions it has |

### Campaign types

| Type | Meaning |
|---|---|
| **Search** | Text ads on search results, triggered by keywords |
| **Shopping** | Product ads with image and price, from a product feed |
| **Performance Max (PMax)** | One automated campaign that runs across all placements; the platform chooses where |
| **Audience** | Ads shown to defined groups of people (on websites and feeds), not tied to searches |
| **DSA** (Dynamic Search Ads) | Search ads generated automatically from the advertiser's website content |

### Competitor terms (auction insights)

| Term | Meaning |
|---|---|
| **Overlap rate** | How often a competitor's ad showed in the same auction as ours |
| **Position above rate** | When both showed, how often the competitor was placed above us |
| **Top of page rate** | How often an ad appeared above the search results (shown for us and for them) |
| **Outranking share** | How often we ranked above the competitor, or showed when they didn't |

### LensS terms

| Term | Meaning |
|---|---|
| **Constraint (campaign)** | What limits a campaign. **Rank-limited**: loses ≥25% of eligible impressions to rank, and more to rank than to budget. **Budget-limited**: loses ≥10% to budget. **Healthy**: neither. A SQL rule |
| **Primary constraint (account)** | What limits the whole account: rank-constrained, budget-constrained or healthy-demand-surge. **This one is the AI pipeline's diagnosis**, not a SQL rule |
| **Material campaign** | One of the campaigns behind most of the account's problem: the smallest set, ranked by missed impressions, that covers 70% of the account's missed impressions |
| **Revenue opportunity** | Estimated extra revenue this quarter if the gap is closed (see 2.1.4) |
| **Market check / market fact** | A fact from one of 4 market-research reports, always stated against the account's own number |
| **Urgency** | 0–100%: how strongly the market evidence says "act now" (judged by the model) |
| **Confidence** | 0–100%: how sure the model is of its diagnosis |
| **Severity** | 0–100%: how serious the model rates a campaign finding |
| **Anomaly score / statistical outlier** | From IsolationForest, an ML method that flags campaigns behaving unlike the others in the account. Lower score = more unusual |
| **Cluster** | From KMeans, an ML method that groups similar campaigns (0 or 1) |
| **Pipeline** | The job that analyses the data and writes the emails (Python + ML + an LLM) |

---

## 2. Executive persona

### 2.1 Hero: "1 · Are the accounts getting the traffic they could?"

**The sentence:** *"Our 3 pilot accounts showed up for only 15.7% of the searches they were eligible for in Q3 2026: 75.5% went to competitors with a better ad rank and 8.9% was cut off by budget. Winning each vertical's benchmark share is worth about €506K more revenue."*

**The bar** splits all eligible impressions three ways: won 15.7% · lost to budget 8.9% · lost to rank 75.5% (≈ 100%). Beside it: **"1.10M of 7.02M eligible impressions"**.

**The four tiles:**

#### 2.1.1 Spend this quarter: €137K
- **What:** the total amount spent on ads across all 22 campaigns in Q3, in EUR.
- **Calculation:** Σ campaign spend, with GBP × 1.17. Insurance €90.6K + Retail €2.5K + Travel £37.8K (≈ €44.2K) = **€137.3K**.
- **Sub-line:** "€105K last quarter · +30%". QoQ = (137.3 − 105.3) ÷ 105.3 = **+30%**.
- **Source:** `qry_portfolio_kpis.spend_eur`, `spend_prior_period_eur`, `spend_qoq_change_pct`.

#### 2.1.2 Return on ad spend: 6.93x
- **What:** € earned per €1 spent.
- **Calculation:** total revenue ÷ total spend = €952K ÷ €137K = **6.93x**. This is total revenue ÷ total spend, *not* the average of the three accounts' ROAS.
- **Per account:** Insurance 2.36x · Retail 6.49x · Travel 16.34x. Travel lifts the portfolio figure.
- **Source:** `qry_portfolio_kpis.roas` = `SUM(revenue_eur) / SUM(spend_eur)`.

#### 2.1.3 Impression share won: 15.7%
- **What:** of all the searches the ads could have shown on, the share where they did.
- **Calculation:** impressions ÷ eligible impressions, weighted across campaigns: 1.10M ÷ 7.02M = **15.7%**.
- **Why it's low:** the Insurance account has 5.1M of the 7.02M eligible impressions and wins only 9%, so it pulls the total down.
- **Source:** `qry_portfolio_kpis.impression_share_pct` = Σ(share × eligible) ÷ Σ eligible.

#### 2.1.4 Revenue opportunity: €506K
- **What:** an estimate of the extra revenue this quarter if each account closed its gap. It is a sizing, not a forecast.
- **Calculation (per account, in Python in the pipeline, `account_rollup` in `pipeline/ads_pipeline.py`):**

  **opportunity = upside impressions × CTR × CVR × AOV**

  | Account | Upside impressions | CTR | CVR | AOV | Opportunity |
  |---|---|---|---|---|---|
  | Insurance (DE) | 560,000 | 5.49% | 4.48% | €144.17 | **€198.5K** |
  | Retail (GR) | 95,000 | 3.71% | 3.16% | €96.64 | **€10.8K** |
  | Travel (UK) | 290,000 | 4.00% | 3.56% | £615.33 | **£254.0K** (= €297.2K) |
  | **Total (EUR)** | | | | | **€506.5K** |

  The CTR and CVR are the account's own rates, weighted by impressions. The AOV is the account's revenue per conversion. **Upside impressions** is a per-account figure from the vertical market benchmarks (`upside_incremental_impressions_period` in `pipeline/benchmarks.py`): the extra qualified impressions the account could realistically win this quarter.
- **Sub-line:** "+712K impressions · +37K clicks at benchmark share". This is a **separate** estimate: eligible impressions × (benchmark share − current share), with clicks at today's CTR. See the caution box below.
- **Source:** `qry_portfolio_kpis.revenue_opportunity_eur`, from the pipeline output table `pipeline_accounts`.

> **Caution:** the on-screen text ("How the opportunity is worked out", and the KPI definitions) says the opportunity is *"the extra impressions at the vertical's benchmark share × click rate × conversion rate × order value"*. The revenue actually uses the **upside impressions** from the market benchmarks, not the benchmark-share gap shown in the sub-line. For Insurance and Retail the two are close (611K vs 560K, 71K vs 95K). For Travel they differ a lot: 30K by the benchmark gap vs 290K upside, because Travel is already near its 40% benchmark. Explain it as: *"The revenue opportunity uses the market's estimate of how many more qualified impressions each account could win; the impressions and clicks shown are a separate, cautious estimate of reaching the vertical's benchmark share."*

#### 2.1.5 The note under the tiles
*"How the opportunity is worked out: … Insurance €198.5K + Retail €10.8K + Travel £254K = €506K (GBP × 1.17 for the EUR total)."* It just adds the three accounts. "Data refreshed on …" is when the deploy last built the views.

---

### 2.2 "The quarter in 30 seconds"

Five lines, one per chapter. Click a line to jump to its chapter. The big number on the right of each line:

| # | Line | Right-hand number | Comes from |
|---|---|---|---|
| 1 | Where we stand | €506K revenue opportunity | `revenue_opportunity_eur` (2.1.4) |
| 2 | The accounts | Opportunity of the account with the most at stake (Travel, £254K) | Top account by `revenue_opportunity_eur` |
| 3 | What is holding them back | Number of rank-limited campaigns (10) | `qry_portfolio_kpis.rank_limited_campaigns` |
| 4 | What to fix first | The top priority campaign's opportunity | First row of `qry_cc_priority_campaigns` |
| 5 | Why act now | Number of recommendations ready | `qry_portfolio_kpis.recommendations` (sum of cards in the account emails) |

**Bottom line:** if at least half the accounts are rank-constrained (the AI diagnosis), it says the conversation is about bids and ad quality; otherwise, about budget.

---

### 2.3 Chapter 2: "How is each account doing?"

#### The five main tiles

| Tile | Example | Calculation | Sub-line |
|---|---|---|---|
| **Spend** | €137K | See 2.1.1 | Last quarter and QoQ % |
| **Return on ad spend** | 6.93x | See 2.1.2 | "€952K revenue ÷ €137K spend" |
| **Impression share** | 15.7% | See 2.1.3 | "1.10M of 7.02M eligible impressions won" |
| **Lost to rank** | 75.5% | Σ(lost-to-rank % × eligible) ÷ Σ eligible | "10 campaigns lose ≥ 25% to rank": count of campaigns labelled Rank-limited |
| **Lost to budget** | 8.9% | Σ(lost-to-budget % × eligible) ÷ Σ eligible | "11 campaigns lose ≥ 10% to budget": count labelled Budget-limited |

> **Common question:** *"75% is lost to rank but more campaigns are budget-limited (11 vs 10). How?"* The percentages are weighted by eligible impressions; the counts are just campaigns. The Insurance campaigns are large and lose most to rank, so they dominate the %. Many smaller Retail campaigns are budget-limited but carry little volume.

#### "Show 4 more metrics"

| Tile | Example | Calculation |
|---|---|---|
| **Clicks** | 50.6K | Σ clicks (sub-line: from 1.10M impressions) |
| **Conversions** | 2,654 | Σ conversions (sub-line: from 50.6K clicks). Decimals are possible because the platform attributes fractions of conversions |
| **Daily budget** | €60.4K | Σ campaign daily budgets, GBP × 1.17 |
| **Recommendations** | e.g. 13 | Σ recommendation cards across the 3 account emails; "high priority" = cards the pipeline marked high |

#### Account snapshot table (one row per account)

| Column | Meaning | Source |
|---|---|---|
| Account | Vertical · country, account ID, campaign count | `qry_account_summary` |
| What limits it | **Primary constraint, from the AI pipeline's diagnosis** | `pipeline_accounts.primary_constraint` |
| Where its eligible impressions go | Bar: won / lost to budget / lost to rank, eligible-weighted | `impression_share_pct`, `lost_to_budget_pct`, `lost_to_rank_pct` |
| Spend · ROAS | Account currency; ROAS = revenue ÷ spend | Insurance €90.6K · 2.36x, Retail €2.5K · 6.49x, Travel £37.8K · 16.34x |
| Share won (benchmark) | Current IS (vertical benchmark) | e.g. Insurance 9.0% (21%), Retail 21.3% (35%), Travel 37.8% (40%) |
| Opportunity | Revenue opportunity in the account's currency | 2.1.4 |

---

### 2.4 Chapter 3: "What is holding them back?"

Five ranked issue cards. Each has a severity tag, a headline number, an explanation with figures, a likely driver, and buttons.

| # | Card | Headline number | How it is calculated | Source |
|---|---|---|---|---|
| 1 | **The accounts lose auctions on ad rank** (Critical) | 75.5% | Portfolio lost-to-rank %. Body: "of 7.02M eligible, 5.92M were missed" (missed = eligible − won), plus each rank-constrained account's own lost-to-rank % | `qry_portfolio_kpis`, `qry_account_summary` |
| 2 | **[Account] runs out of budget** (High). Appears only if an account is diagnosed budget-constrained | That account's lost-to-budget % | Body adds its daily budget, budget utilisation (weighted by daily budget) and ROAS | `qry_account_summary` |
| 3 | **Strong keywords stuck at low share** (High) | 3 keywords | Keywords with QS ≥ 8 **and** impression share < 20%, out of 20 analysed. A bid problem, not a quality one. Also counts keywords with QS ≤ 5 (9) | `qry_keyword_performance` flags |
| 4 | **The accounts' own negatives block their keywords** (Medium) | 12.5K impressions | 7 negative keywords in 3 accounts; Σ estimated blocked impressions | `qry_negative_keyword_conflicts` |
| 5 | **Competitor-brand searches nobody clicks** (Medium) | 48.4K impressions | 10 competitor-brand search terms with 0 clicks; their impressions, and their % of all 99.5K search-term impressions analysed (49%) | `qry_search_terms.zero_click_competitor_flag` |

Note: keywords and search terms cover a **sample** (the detailed rows in the data), not every keyword in the accounts.

---

### 2.5 Chapter 4: "What should we fix first?"

#### The four numbered steps

| Step | When | Number | Calculation |
|---|---|---|---|
| 1. Raise bids where the accounts lose on rank | Now | € opportunity | Σ `revenue_opportunity_eur` of **priority campaigns** labelled Rank-limited; count = those campaigns |
| 2. Raise budgets where they run out | This week | € opportunity | Same, for priority campaigns labelled Budget-limited |
| 3. Clean up negative keywords | This week | Impressions blocked | Same 12.5K as issue 4 |
| 4. Send the recommendation emails | This week | 3 emails ready | Number of accounts; recommendations and high-priority counts as in chapter 2 |

**Priority campaigns** are campaigns that are **material** (behind 70% of the account's missed impressions) **or** have a pipeline finding.

#### How a campaign's opportunity is calculated
The account's opportunity is split across its **material** campaigns in proportion to their missed impressions:

**campaign opportunity = account opportunity × (campaign missed ÷ Σ missed of material campaigns)**

Non-material campaigns show "—". That doesn't mean they have no upside; they just aren't where most of the account's gap is.

#### Table: "The campaigns to fix first" (top 8 by EUR opportunity)

| Column | Meaning |
|---|---|
| Campaign | Name and type |
| What limits it | Campaign constraint (SQL rule: Rank-limited / Budget-limited / Healthy) |
| Share won | Campaign impression share |
| Lost to rank · budget | The two loss percentages |
| Opportunity | Campaign opportunity, in the account's currency |
| Recommended action | **Text from the AI pipeline's finding** for that campaign |

Source: `qry_cc_priority_campaigns`. Click a row to open the campaign.

---

### 2.6 Chapter 5: "Why should customers act now?"

- **What is at stake, by account:** a bar per account showing its revenue opportunity (bar length in EUR so accounts compare fairly; label in the account's currency). It also shows what limits the account and the **first fix** (the email's recommendation #1).
- **Why now: the market evidence:** up to 2 facts per account from the 4 market-research reports (vendor + the account's number against the market's). These are the facts the AI pipeline matched to each account's "why act now" case (`qry_market_support`, scope `why_now`). The facts come from the reports; the model chose them and phrased the comparison.
- **The take line count** ("N facts from four research reports") is the number of those why-now facts.

---

## 3. Account manager persona

Choose an **account** to see the account page. Choose a **campaign** for the campaign page. The bold line under the pickers always says which account and campaign you're on.

### 3.1 Account page

#### Six tiles (account's own currency)

| Tile | Value | Sub-line |
|---|---|---|
| **Spend** | Σ campaign spend | QoQ % vs prior quarter |
| **Revenue · ROAS** | Σ revenue | ROAS (revenue ÷ spend) · conversions |
| **Impression share** | Eligible-weighted IS | Vertical benchmark %; red if below the benchmark, green if at or above |
| **Lost to rank · budget** | The two loss % | "of eligible impressions" |
| **Revenue opportunity** | 2.1.4 for this account | +impressions · +clicks at benchmark share (see the caution in 2.1.4) |
| **Daily budget** | Σ daily budgets | Utilisation (weighted by daily budget) · number of campaigns under 60% utilisation |

#### "What the analysis found"
- **Constraint chip:** the AI pipeline's account diagnosis.
- **Confidence %:** the model's confidence in that diagnosis.
- **Market urgency %:** from the market evidence step; red at 70% or more.
- **Text and bullets:** the model's diagnosis and the notable patterns it found.

#### "All campaigns" table
Spend, **Budget used** (utilisation %), **Impression share**, **Lost to rank · budget**, **ROAS**, **Opportunity** (material campaigns only), and **Pipeline finding** ("Not material" when the pipeline didn't single the campaign out). ✉ = a campaign email exists.

#### The recommendation email
What the customer would receive. The figures in it:
- **The big stat** (e.g. "Estimated revenue opportunity"): the account opportunity, unrounded.
- **"Where this shows up"**: each material campaign with its share of the opportunity.
- **Recommendation cards**: analysis (the numbers behind the issue), **market check** (vendor fact vs the account's number), steps, what to watch, and a small chart.
- **Bottom strip**: +impressions this quarter, +clicks at today's click rate, impression share target (from current). The target is the vertical benchmark, or the current share if already above it.
- **Charts**: "Your account vs. vertical benchmark" (impression share and lost to rank, account vs benchmark) and "Demand trend" (search demand index by quarter, from the market reports).

#### "The evidence underneath" tabs
- **Keywords:** match type, quality score, impression share, lost to rank, clicks, spend, cost per conversion. Tags: *High quality, low share* (QS ≥ 8, IS < 20%) and *Low quality* (QS ≤ 5).
- **Search terms:** what people typed, the keyword it matched, impressions, clicks, CTR, conversions. Tags: *Competitor brand*, and *Competitor, no clicks*.
- **Negative-keyword conflicts:** the negative, its match type, the keyword and campaign it blocks, and the estimated impressions blocked.
- **Ad strength:** rating, number of headlines and descriptions.
- **Competitors:** their impression share, overlap rate, position above rate, top-of-page rate (us · them), our outranking share.

### 3.2 Campaign page

#### Six tiles

| Tile | Value | Sub-line |
|---|---|---|
| **Spend** | Campaign spend | QoQ % |
| **Revenue · ROAS** | Campaign revenue | ROAS · conversions |
| **Impression share** | Won ÷ eligible | "X of Y eligible" |
| **Lost to rank · budget** | The two loss % | Missed impressions (eligible − won); green if Healthy, red otherwise |
| **Revenue opportunity** | Its share of the account opportunity if material, else "—" | "a material campaign" / "not material" |
| **Clicks · CTR · CPC** | Clicks | CTR % and average CPC |

#### "What the analysis found"
Chips for: constraint (SQL rule), material / not material, **statistical outlier** (IsolationForest), **anomaly score** (lower = more unusual), **cluster** (KMeans group). Then the pipeline's finding, recommended action and **severity %**. Also shown: the campaign's share of the account email's opportunity, and which account-email recommendations name this campaign.

#### "Settings"
Configuration as reported by the platform: type, status, bid strategy, network, devices, locations, delivery, daily budget, monthly cap, **budget utilisation**, average quality score, keyword and ad counts, expected CTR, ad relevance, landing page experience, policy issues (ads with policy problems).

#### Charts
- **Month by month:** spend (bars) and conversions (line) for Jul, Aug, Sep (`qry_monthly_trend`).
- **Device mix:** % of impressions, clicks and spend on mobile, desktop and tablet (`qry_device_mix`).

#### The campaign email
Same layout as the account email, about this campaign only. **Generate email** writes one (about 2–4 minutes, 3 LLM calls); **Regenerate** replaces it, and only the latest is kept. If the campaign isn't material, its email sizes the opportunity for the campaign alone: its eligible impressions × (benchmark − current share) × CTR × CVR × AOV.

---

## 4. Known data caveats (be ready for these)

1. **Budget utilisation doesn't reconcile with spend ÷ daily budget.** It is the platform-reported pacing figure, shown as supplied.
2. **The revenue opportunity text vs calculation:** see the caution box in 2.1.4.
3. **Keyword and search-term figures are a sample** of the detailed rows, not the full account lists.
4. **Market research is synthetic** for the pilot (four fictional vendors). So is all the account data.
5. **Account constraints come from AI; campaign constraints from SQL.** An account can be "rank-constrained" while some of its campaigns are "Budget-limited". The account label describes where most of its volume is lost.

---

## 5. Where each number lives (for follow-up questions)

| Area | View |
|---|---|
| Portfolio totals (hero, chapter 2 tiles) | `qry_portfolio_kpis` |
| Each account | `qry_account_summary` |
| Each campaign, constraint, material, opportunity | `qry_campaign_performance` (and `qry_explorer_base`, the same with EUR columns) |
| Priority campaigns | `qry_cc_priority_campaigns` |
| Keywords / search terms / negatives / ads / competitors | `qry_keyword_performance` / `qry_search_terms` / `qry_negative_keyword_conflicts` / `qry_ad_strength` / `qry_auction_insights` |
| Monthly trend / devices | `qry_monthly_trend` / `qry_device_mix` |
| Recommendations / market facts | `qry_recommendations` / `qry_market_support` |
| Thresholds (25, 10, 60, 8, 5, 20, 0.70, 1.17) | `business_rules_config` / `qry_rules` |
| Opportunity and upside impressions | `pipeline/ads_pipeline.py` (`account_rollup`, `opportunity_sizing`), `pipeline/benchmarks.py` |

Any of these can also be asked in the **Assistant**, e.g. *"How is ROAS calculated for the portfolio?"* or *"Show impression share by account"*, which answers from the same views.
