"""What LensS knows about itself. Questions about the platform ("What is LensS?", "How do I open an
account's email?", "What does Observability show?") are answered from this guide instead of the
data. Keep it in step with the UI: it is the only source the platform answers may use. No data
figures here (those come from the query engine), so the guide never goes stale."""
from __future__ import annotations

import re

from .settings import AS_OF_LABEL

GUIDE = [
    {"id": "about", "title": "What LensS is",
     "keywords": ["lenss", "lens", "concentrix", "what is", "who built", "who made", "platform", "about", "purpose", "what are you",
                  "who are you", "what can you do"],
     "text": """**LensS** is Concentrix's decision-intelligence platform, built by the **Concentrix Data & Analytics Practice**. It turns governed business data into answers people can act on, with every figure traceable to its source.
**LensS AdsOutreach** is LensS applied to ad-seller outreach: it reviews advertiser accounts and their campaigns, works out why they are not spending (losing auctions on rank, capped by budget, or healthy), joins that with external market research to explain why to act now, and drafts the recommendation email the account team sends to the customer.
It has four tabs: **Command Center** (the portfolio and each account, with its email), **Explorer** (drill down to any account or campaign), **Assistant** (ask questions in plain language) and **Observability** (how every answer was made, its quality, cost and safety).
The answers come from the **LensS Intelligence Engine**, which turns a question into SQL over certified, governed views of the ads and market data, runs it and explains the result. Every figure on the dashboards comes from those same views; no AI computes them."""},
    {"id": "command-center", "title": "Command Center tab",
     "keywords": ["command center", "command centre", "home", "dashboard", "first page", "overview", "kpi", "metrics", "persona",
                  "executive", "account manager", "view", "email", "recommendation", "campaign", "account"],
     "text": """The **Command Center** has two views; pick one with the **persona menu** in the top bar (it shows only on this tab):
- **Executive** (the default): the whole pilot portfolio in one page. Headline tiles (spend, revenue and ROAS, the revenue opportunity, recommendations ready), the quarter in 30 seconds, one card per account (what limits it, what is at stake, the first fix and the "why now" market signal), where each account's impression share goes, and in chapter 4 one section with a **Show** menu: **Accounts to focus today** (each account with what is at stake, what limits it, the market signal and what to lead with) or **Campaigns to fix first**.
- **Account manager**: choose an **Account** (and optionally a **Campaign**) in the pickers at the top of the view, or type in **Search** (account or campaign name, ID, vertical or type) and pick a match. With an account chosen, the page shows that account's figures, all its campaigns, and its **recommendation email** laid out as a page: the headline, the "why now" market evidence with charts, the opportunity by campaign, each numbered recommendation with its analysis, market check, graph, steps and what to watch, what is already working, and the call to action. **Download PDF** saves the email as sent; **Copy email** copies its text. With a campaign chosen, the page shows only that campaign: its figures, the pipeline's finding, its own campaign email (campaigns with an email are marked ✉ in the picker and the campaign table), keywords, search terms, negative-keyword conflicts and ads. **Generate email** (or **Regenerate email**) writes the campaign's email with the recommendation pipeline in Databricks in about 2-4 minutes; only the latest email is kept. Before it starts you may add **notes** (optional, up to 800 characters) to adjust emphasis or tone; the email still follows the rules, format and figures. On the account page, tick two or more campaigns and press **Generate one email for N campaigns** to write one email about only those campaigns (shown in **Email for selected campaigns**, with Regenerate; the latest is kept per account). The account and campaign being viewed are named in bold above the figures.
Every figure opens the campaigns behind it, and every panel has an **Ask LensS** button."""},
    {"id": "explorer", "title": "Explorer tab",
     "keywords": ["explorer", "filter", "filters", "drill", "drill down", "slice", "account", "campaign", "vertical", "country",
                  "campaign type", "bid strategy", "constraint", "export", "csv", "download data", "records"],
     "text": """The **Explorer** slices the same governed campaign data by any combination of filters.
- **Filters:** account, vertical, country, campaign type, campaign subtype, bid strategy, constraint (Rank-limited, Budget-limited, Healthy) and device targeting. Active filters show as chips; click a chip's × to remove it, or **Reset filters**.
- **Headline tiles** show the filtered figures next to the whole portfolio.
- **Analytical workspace:** pick a dimension and a measure, as bars or a table. **Click any bar to filter the whole page to it** (drill-down).
- **Panels** following the filters: impression share won and lost, spend and revenue by campaign type, ROAS against cost per conversion, the monthly trend, keywords, search terms and competitors.
- **Campaign records:** every campaign in the current view, with search and sort; **Export CSV** downloads them. Click a campaign to open it in the Command Center's account manager view.
With no filters, every Explorer figure reconciles exactly to the Command Center."""},
    {"id": "assistant", "title": "Assistant tab",
     "keywords": ["assistant", "chat", "ask", "question", "conversation", "history", "new chat", "search chats", "sidebar", "prompts",
                  "quick start", "library", "suggested", "follow-up", "pdf", "download", "voice", "microphone", "rename", "delete"],
     "text": """The **Assistant** answers questions about the accounts, campaigns, recommendations and market research in plain language, with charts.
- **Modes** (menu at the top left): **Quick answer** (one query, about 20 seconds), **Deep analysis** (investigates step by step with several queries and charts, 1-3 minutes), or **Auto**, which picks one for each question.
- **Quick start prompts and the question library** (lightbulb icon, top right): one-click analyses grouped by Executive, Account review, Campaigns, Competition and Market.
- **Conversations** are saved per person. The sidebar has **New chat**, **Search** and the list of chats. Hover a chat to rename or delete it.
- **Under each answer:** copy, thumbs up / down (thumbs down asks what was wrong and goes to a review queue), regenerate, and **Details**: the quality score, the data sources, the SQL that ran and how long each step took.
- **Download PDF** (icon at the top right) saves the conversation, charts included.
- Answers to common questions may come from the **answer cache** (instant); **Refresh** asks the engine again."""},
    {"id": "howto", "title": "How to do common things (exact steps)",
     "keywords": ["how do i", "how can i", "how to", "steps", "filter", "account", "campaign", "email", "export", "csv", "drill", "pdf",
                  "download", "copy", "persona", "new chat", "search", "rename", "delete", "mode", "log out", "sql", "feedback", "evals"],
     "text": """- **See an account's recommendation email:** open the **Command Center**, choose **Account manager** in the persona menu at the top right, then pick the account in the **Account** picker. **Download PDF** saves it; **Copy email** copies the text.
- **See one campaign:** in the account manager view, pick it in the **Campaign** picker (after choosing the account), or click a campaign row anywhere in the Command Center or the Explorer.
- **Generate a campaign's email:** open the campaign, then press **Generate email** in the campaign email section (or **Regenerate email** to write a new one; the new email replaces the old one). Add optional notes for small tweaks, or leave them empty. It takes about 2-4 minutes and the page updates by itself.
- **One email for several campaigns:** on the account page, tick the campaigns in the campaign table and press **Generate one email for N campaigns**.
- **Find an account or campaign quickly:** type in **Search** in the account manager view.
- **Go back to the portfolio view:** choose **Executive** in the persona menu.
- **Filter the Explorer:** open the **Explorer** tab and choose values in the dropdowns at the top (Account, Vertical, Country, Campaign type, Subtype, Bid strategy, Constraint, Device). Remove a filter with its chip's ×, or **Reset filters**.
- **Drill down:** in the Explorer's analytical workspace, choose a **Dimension** and a **Measure**, then click any bar.
- **Export campaigns:** in the Explorer, click **Export CSV**.
- **See the SQL and quality of an answer:** in the Assistant, click **Details** under the answer.
- **Choose Quick answer, Deep analysis or Auto:** in the Assistant, click the mode name at the top left and pick one.
- **Log out:** click the round letter at the top right, then **Log out**.
- **Run the evaluation suite:** Observability → **6. Evaluations** → choose the categories → **Run evals**."""},
    {"id": "modes", "title": "Quick answer, Deep analysis and Auto",
     "keywords": ["quick answer", "deep analysis", "auto", "auto mode", "mode", "agent", "how long", "slow", "fast"],
     "text": """**Quick answer** runs one query and answers in about 20 seconds: best for "what is / which / show me" questions.
**Deep analysis** plans and runs several queries, builds charts and explains the reasons and actions: best for "why" and "what should we do" questions. It takes 1-3 minutes.
**Auto** (the default) chooses for each question; the reason is recorded in Observability. Prompts and Ask LensS buttons that name a mode always use it."""},
    {"id": "pipeline", "title": "How the recommendations are made",
     "keywords": ["recommendation", "recommendations", "email", "pipeline", "how are", "generated", "market", "forrester", "research",
                  "why now", "market check", "machine learning", "ml", "nlp", "genai", "model", "opportunity", "revenue opportunity"],
     "text": """Each account's recommendation email is made by the LensS recommendation pipeline, run in Databricks:
1. **ML** (scikit-learn): correlations of every campaign measure with missed impressions, anomaly scores (IsolationForest), clusters (KMeans) and a materiality ranking (the smallest set of campaigns covering 70% of the account's missed impressions), plus keyword, search-term, negative-keyword, ad-strength and auction-insight evidence.
2. **Market research**: tables extracted from four market-research reports (vertical ad trends, media mix, competitor spend, search demand), filtered to the account's vertical.
3. **GenAI** (a Databricks-hosted model): diagnoses the account (rank-constrained, budget-constrained or healthy) and writes prioritized recommendation cards.
4. **NLP** (TF-IDF): ranks the market facts by how closely they match that diagnosis; the model then decides which facts genuinely back each recommendation (the **Market check**).
5. **GenAI** writes the email copy around figures it is given; it never does the arithmetic.
The headline **revenue opportunity** and each campaign's share of it are computed in Python from the campaign data: the additional impressions at the vertical's benchmark impression share, at the account's own click rate, conversion rate and order value."""},
    {"id": "observability", "title": "Observability tab",
     "keywords": ["observability", "monitoring", "trace", "traces", "audit", "quality", "faithfulness", "groundedness", "latency",
                  "performance", "drift", "security", "guardrail", "guardrails", "evals", "evaluation", "evaluations", "responsible ai",
                  "cost", "tokens", "feedback review", "cache"],
     "text": """**Observability** shows how every answer was made, from live logs, for a chosen period (24 hours, 7 days, 30 days, all time). Seven areas:
1. **Pipeline traces:** every question with its path, timings and SQL.
2. **Answer quality & faithfulness:** quality per day, low-confidence answers, reasons for thumbs down, and the **feedback review** queue.
3. **Performance & latency:** questions and answer time per day, time per stage, the answer cache, AI usage and cost.
4. **Data & model drift:** data and semantic-model versions, the models in use, the quick/deep mix and evaluation pass rates.
5. **Security & guardrails:** checks that fired and recent guardrail events.
6. **Evaluations:** run the test suite (ground-truth accuracy, red-team guardrail tests, policy checks, routing) and see results by run.
7. **Responsible AI:** purpose, the AI models and when they run, the data used, protections, how quality is measured and known limits."""},
    {"id": "trust", "title": "How answers are checked and kept safe",
     "keywords": ["trust", "accurate", "accuracy", "hallucinate", "made up", "verify", "quality score", "faithfulness", "pii",
                  "personal data", "privacy", "secure", "security", "safe", "governed", "certified", "sql", "source"],
     "text": """- **Governed data only:** the engine reads certified gold views of the ads and market data, read-only, through the app's own service identity. The data holds account and campaign IDs, not people's names or contact details.
- **Guardrails** check each question (personal data is masked, abusive language and prompt-injection attempts are blocked, off-topic questions are flagged) and each answer (personal data, profanity, policy wording).
- **Quality check:** after an answer, every figure is looked up in the query results, and a judge model scores faithfulness, relevance, completeness and safety. **Details** under each answer shows the score, the sources and the exact SQL.
- **People in the loop:** thumbs-down feedback goes to a review queue and can become a permanent test case.
- Questions and answers are not used to train any model."""},
    {"id": "navigation", "title": "Navigation and account",
     "keywords": ["navigate", "navigation", "tabs", "menu", "account", "profile", "log out", "logout", "sign out", "sign in", "user",
                  "name", "email address", "where", "find", "open", "go to", "mobile", "phone"],
     "text": """- The **top bar** has the four tabs (Command Center, Explorer, Assistant, Observability) and, on the Command Center, the persona menu (Executive or Account manager).
- The **round letter at the top right** is your account: click it to see your full name, email and **Log out**.
- Any **Ask LensS** button on the Command Center or Explorer opens the Assistant with that question.
- The pages also work on tablets and phones."""},
    {"id": "data", "title": "What data LensS uses",
     "keywords": ["data", "snapshot", "as of", "date", "refresh", "updated", "accounts", "pilot", "currency", "euro", "pound", "gbp",
                  "eur", "tables", "views", "definitions", "quarter", "period", "synthetic"],
     "text": f"""- **Pilot scope:** three advertiser accounts: Insurance in Germany (DE-INS-001), Retail in Greece (GR-RET-001) and Travel in the UK (UK-TRV-001), with their campaigns, for the report period Q3 2026 (data as of {AS_OF_LABEL}). Keyword, search-term, negative-keyword, ad and auction-insight detail is included for the campaigns analysts dig into.
- **Market research:** four reports for Q3 2026 covering all three verticals: vertical ad trends, media mix, competitor spend and search demand.
- **Currencies:** each account's figures are in its own currency (EUR for Germany and Greece, GBP for the UK). Portfolio totals are in EUR at a fixed rate set in the business rules.
- All of this pilot data is synthetic, for demonstration."""},
    {"id": "limits", "title": "Known limits",
     "keywords": ["limit", "limits", "limitation", "cannot", "can't", "forecast", "predict", "wrong", "mistake", "not able"],
     "text": """- The data is one quarter's snapshot; LensS does not forecast results. The revenue opportunity is a sizing at the vertical benchmark impression share and today's conversion economics, not a promise.
- Market comparisons show where the account stands against the market, not the uplift a change would cause.
- AI answers can be wrong: check the quality score and the SQL under **Details** before acting on an answer.
- It answers about the pilot's ads and market data and this platform; it does not give personal details of anyone."""},
]

# Cheap first filter: does the question mention the platform at all? strict is used when no model is
# available to confirm, and leaves out the words data questions also use.
_STRONG = re.compile(r"\b(lenss|concentrix|this (app|application|platform|tool|site|dashboard|assistant)|what can you (do|answer|help)|"
                     r"who (built|made|created|are you)|what are you|command cent(er|re)|explorer tab|observability|kpi (dictionary|definitions)|"
                     r"quick answer|deep analysis|auto mode|responsible ai|log ?out|sign ?out|persona|account manager view|executive view|"
                     r"how (do|can) i (use|ask|filter|export|download|switch|change|log|sign|search|delete|rename|start|open|find the|go to|navigate|see|copy)|"
                     r"which tab|what tabs|the tabs|navigate|navigation)\b", re.I)
_LOOSE = re.compile(r"\b(lens|explorer|assistant|tab|tabs|page|evals?|evaluations?|guardrails?|faithfulness|groundedness|trace|traces|"
                    r"cache|pdf|feature|features|help|how does (this|it) work|where (do|can|is))\b", re.I)
# Words that make a question about the ads data, not the platform ("and for the Greece account?").
DATA_WORDS = re.compile(r"\b(accounts?|campaigns?|spend|spent|spending|budgets?|impressions?|share|clicks?|ctr|cpc|cpa|conversions?|"
                        r"revenue|roas|quality|keywords?|search terms?|queries|negatives?|ads?|competitors?|auction|bids?|"
                        r"insurance|retail|travel|germany|greece|uk|vertical|market|benchmarks?|demand|opportunit(y|ies)|"
                        r"recommendations?|lowest|highest|top|figures?|numbers?|quarter)\b|[€£$]|\d", re.I)
# Things on screen: a data word next to one of these ("where is the campaign filter?") is still a platform question.
_UI_WORDS = re.compile(r"\b(tabs?|pages?|buttons?|filters?|drop-?downs?|pickers?|menus?|click|screen|export|download|explorer|"
                       r"assistant|observability|dashboard|chart type|settings)\b", re.I)


def platform_candidate(question: str, strict: bool) -> bool:
    if _STRONG.search(question):
        return True
    if strict or not _LOOSE.search(question):
        return False
    # A loose word alone ("where is the opportunity?") doesn't make a data question a platform one.
    return not DATA_WORDS.search(question) or bool(_UI_WORDS.search(question))


def relevant_sections(question: str, max_n: int = 3) -> list[dict]:
    """The guide sections that best match a question (keyword overlap), for the model or a no-model answer."""
    q = question.lower()

    def has(k: str) -> bool:   # whole words: "ad" must not match "add"
        return re.search(r"(^|[^a-z])" + re.escape(k) + r"($|[^a-z])", q) is not None

    scored = [(s, sum((2 if " " in k else 1) for k in s["keywords"] if has(k))) for s in GUIDE]
    scored.sort(key=lambda x: -x[1])
    hits = [s for s, score in scored if score > 0][:max_n]
    return hits or [GUIDE[0]]


def guide_text() -> str:
    return "\n\n".join(f"## {s['title']}\n{s['text']}" for s in GUIDE)
