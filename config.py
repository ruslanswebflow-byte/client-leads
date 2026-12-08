"""Settings you can edit without touching the main script."""

# Only collect posts published within this many hours (Bluesky, Freelancer.com).
LOOKBACK_HOURS = 24

# Bluesky search phrases (newest posts first).
BLUESKY_QUERIES = [
    '"looking for a web designer"',
    '"looking for a web developer"',
    '"need a web designer"',
    '"need a new website"',
    '"recommend a web designer"',
    '"hiring a web designer"',
    '"looking for a webflow"',
    '"looking for a framer"',
    '"looking for a shopify"',
    '"website redesign" hiring',
    # SEO / AEO / GEO
    '"looking for an seo"',
    '"looking for seo"',
    '"need an seo"',
    '"need seo help"',
    '"need help with seo"',
    '"recommend an seo"',
    '"hiring an seo"',
    '"seo freelancer"',
    '"seo agency" recommend',
    '"answer engine optimization" looking',
    '"generative engine optimization" looking',
    '"aeo agency"',
    '"aeo expert"',
    '"ai search visibility" help',
]

# Freelancer.com project search phrases.
FREELANCER_QUERIES = [
    "website design", "website redesign", "wordpress website", "webflow",
    "framer website", "shopify store design", "landing page design", "ui ux design",
    "seo", "seo audit", "technical seo", "local seo", "shopify seo", "wordpress seo",
    "answer engine optimization", "aeo", "generative engine optimization",
    "ai search optimization",
]

# Freelancer.com: skip projects whose max budget is below this (fixed price),
# and projects in these currencies (usually very low budgets).
FREELANCER_MIN_BUDGET = 300
FREELANCER_MIN_HOURLY = 15
FREELANCER_SKIP_CURRENCIES = ["INR", "PKR", "BDT", "NGN", "PHP", "IDR"]

# TED (EU tenders) CPV codes: website design, web hosting/operation, web page software, internet services.
TED_CPV = ["72413000", "72415000", "72212224", "72400000"]

# SAM.gov (US federal RFPs) title searches. Only used if SAM_API_KEY is set.
SAM_TITLES = ["website", "web design", "search engine optimization"]

# Words that must appear for keyword-filtered sources (case-insensitive).
KEYWORDS = [
    "website", "web site", "web design", "web designer", "web developer",
    "landing page", "redesign", "webflow", "framer", "wordpress", "elementor",
    "shopify", "ui/ux", "ui ux", "ux/ui", "figma", "homepage", "web app",
    "search engine optimi", "answer engine", "generative engine", "ai search",
    "ai overviews", "ai visibility", "llm visibility", "llm optimi", "chatgpt visibility",
    "organic traffic", "google ranking", "link building",
]

# Short keywords matched as whole words only ("seo" must not match "Seoul").
WORD_KEYWORDS = ["seo", "aeo"]

# Job boards and HN "Who is hiring": any job type (full-time, part-time, contract)
# as long as it is remote. Jobs mentioning these words are skipped.
ONSITE_WORDS = ["hybrid", "on-site", "onsite", "in-office", "in office", "in person", "in-person", "relocat"]

# Words that show a job is contract/freelance (kept for reference).
CONTRACT_WORDS = ["contract", "freelance", "part-time", "part time", "project-based", "contractor"]
