"""The suggested questions: the six tiles on an empty chat, plus four more in the side panel. One list,
served to the front end and used to pre-warm the answer cache."""
from __future__ import annotations

STARTERS = [
    {"mode": "chat", "label": "How is each account performing?", "q": "How is each account performing this quarter: spend, ROAS, impression share and revenue opportunity?"},
    {"mode": "chat", "label": "Campaigns losing most impression share to rank", "q": "Which campaigns lose the most impression share to ad rank?"},
    {"mode": "chat", "label": "Budget-limited campaigns", "q": "Which campaigns are budget-limited and how much impression share do they lose to budget?"},
    {"mode": "agent", "label": "Why isn't the Insurance account spending its budget?", "q": "Why is the Insurance account in Germany not spending its budget, and what should we tell the customer?"},
    {"mode": "agent", "label": "Where is the biggest revenue opportunity?", "q": "Where is the biggest revenue opportunity across the three accounts, and what is the first fix for each?"},
    {"mode": "agent", "label": "What does the market say for each vertical?", "q": "What does the market research say about demand, CPCs and competitor spend for each account's vertical, and how does each account compare?"},
]

MORE_SUGGESTIONS = [
    {"mode": "chat", "label": "High-quality keywords with low impression share", "q": "Which keywords have a quality score of 8 or more but less than 20% impression share?"},
    {"mode": "chat", "label": "Negative keywords blocking our own keywords", "q": "Which negative keywords are blocking the accounts' own keywords, and how many impressions do they block?"},
    {"mode": "agent", "label": "How do we compare with competitors?", "q": "How does each account's auction position compare with its competitors, and what does that mean for bids?"},
    {"mode": "agent", "label": "Which recommendations to lead with", "q": "Which recommendations should the account team lead with in each email, and what market evidence backs them?"},
]

ALL_SUGGESTIONS = STARTERS + MORE_SUGGESTIONS

QUICK_START = [
    {"icon": "brief", "category": "Executive", "title": "Portfolio brief", "desc": "Where the three accounts stand and what to do", "mode": "agent",
     "q": "Write a one-page executive brief on the pilot portfolio: how each account is performing, what limits it, the revenue opportunity and the first action for each."},
    {"icon": "gap", "category": "Diagnostic", "title": "Why accounts are not spending", "desc": "Rank vs budget, campaign by campaign", "mode": "agent",
     "q": "Why are the pilot accounts not spending more, and is the cause ad rank or budget for each one?"},
    {"icon": "alert", "category": "Campaigns", "title": "Campaigns to fix first", "desc": "The campaigns behind most of the missed opportunity", "mode": "chat",
     "q": "Which campaigns have the largest revenue opportunity and what is the recommended action for each?"},
    {"icon": "cash", "category": "Opportunity", "title": "Revenue opportunity", "desc": "What closing the impression-share gap is worth", "mode": "chat",
     "q": "What is the revenue opportunity for each account, and how many additional impressions and clicks does it come from?"},
    {"icon": "shield", "category": "Competition", "title": "Competitor pressure", "desc": "Auction position and competitor-brand queries", "mode": "agent",
     "q": "Which competitors outrank our accounts most often, and where are competitor-brand searches wasting impressions?"},
    {"icon": "promise", "category": "Market", "title": "Why act now", "desc": "Market evidence behind each email", "mode": "agent",
     "q": "Why should each account act now? Summarise the market evidence matched to each account against its own numbers."},
]

LIBRARY = [
    {"category": "Executive", "items": [
        {"q": "What can you help me with?", "tag": "capabilities", "mode": "chat"},
        {"q": "How is each account performing this quarter: spend, ROAS, impression share and revenue opportunity?", "tag": "performance", "mode": "chat"},
        {"q": "What is the total revenue opportunity across the portfolio in EUR?", "tag": "opportunity", "mode": "chat"},
        {"q": "Write a one-page executive brief on the pilot portfolio: how each account is performing, what limits it, the revenue opportunity and the first action for each.", "tag": "brief", "mode": "agent"},
    ]},
    {"category": "Account review", "items": [
        {"q": "Why is the Insurance account in Germany not spending its budget, and what should we tell the customer?", "tag": "insurance", "mode": "agent"},
        {"q": "Why is the Retail account in Greece losing impression share, and what is the fix?", "tag": "retail", "mode": "agent"},
        {"q": "What limits the Travel account in the UK and what are its recommendations?", "tag": "travel", "mode": "agent"},
        {"q": "What is already working well in each account?", "tag": "strengths", "mode": "chat"},
    ]},
    {"category": "Campaigns", "items": [
        {"q": "Which campaigns lose the most impression share to ad rank?", "tag": "rank", "mode": "chat"},
        {"q": "Which campaigns are budget-limited and how much impression share do they lose to budget?", "tag": "budget", "mode": "chat"},
        {"q": "How did spend, impressions and conversions move month by month for each account?", "tag": "trend", "mode": "chat"},
        {"q": "Which campaigns have the best and worst ROAS?", "tag": "roas", "mode": "chat"},
    ]},
    {"category": "Keywords & competition", "items": [
        {"q": "Which keywords have a quality score of 8 or more but less than 20% impression share?", "tag": "keywords", "mode": "chat"},
        {"q": "Which negative keywords are blocking the accounts' own keywords, and how many impressions do they block?", "tag": "negatives", "mode": "chat"},
        {"q": "How does each account's auction position compare with its competitors, and what does that mean for bids?", "tag": "auction", "mode": "agent"},
        {"q": "Which competitor-brand search terms show our ads but get no clicks?", "tag": "competitor terms", "mode": "chat"},
    ]},
    {"category": "Market", "items": [
        {"q": "What does the market research say about demand, CPCs and competitor spend for each account's vertical, and how does each account compare?", "tag": "market", "mode": "agent"},
        {"q": "Which market facts back each account's recommendations?", "tag": "market check", "mode": "chat"},
        {"q": "What is the benchmark impression share for each vertical and how far is each account from it?", "tag": "benchmark", "mode": "chat"},
    ]},
]
