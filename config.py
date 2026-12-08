"""Settings you can edit without touching the main script."""

# Minimum score (1-10) for a lead to be posted to Slack.
MIN_SCORE = 6

# Only look at posts published within this many hours.
LOOKBACK_HOURS = 24

# Max posts sent to Claude per run (keeps cost low).
MAX_TO_CLASSIFY = 60

# Claude model used for filtering.
MODEL = "claude-haiku-5-5"

# Daily source health report is posted on the first run after this hour (Warsaw time).
REPORT_HOUR_WARSAW = 9

# Reddit subreddits. "hiring_tag": only posts with [Hiring] in the title.
# "keywords": only posts that mention web/design words.
REDDIT_SUBS = {
    "forhire": "hiring_tag",
    "freelance_forhire": "hiring_tag",
    "hiring": "keywords",
    "DesignJobs": "hiring_tag",
    "startups": "keywords",
    "smallbusiness": "keywords",
    "Entrepreneur": "keywords",
    "shopify": "keywords",
    "webflow": "keywords",
    "Wordpress": "keywords",
}

# Bluesky search phrases (newest posts first).
BLUESKY_QUERIES = [
    '"looking for a web designer"',
    '"looking for a web developer"',
    '"need a website"',
    '"need a new website"',
    '"recommend a web designer"',
    '"hiring a web designer"',
    '"looking for a webflow"',
    '"looking for a framer"',
    '"looking for a shopify"',
    '"website redesign" hiring',
]

# Words that must appear for keyword-filtered sources (case-insensitive).
KEYWORDS = [
    "website", "web site", "web design", "web designer", "web developer",
    "landing page", "redesign", "webflow", "framer", "wordpress", "elementor",
    "shopify", "ui/ux", "ui ux", "ux/ui", "figma", "homepage", "web app",
]

# Words that show a job is contract/freelance (for job boards).
CONTRACT_WORDS = ["contract", "freelance", "part-time", "part time", "project-based", "contractor"]
