"""Client Leads: collects fresh client posts, filters them with Claude, posts to Slack."""

import html
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests

import config

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
UA = "Mozilla/5.0 (compatible; client-leads-bot/1.0; personal use)"
ATOM = "{http://www.w3.org/2005/Atom}"
NOW = datetime.now(timezone.utc)
SINCE = NOW - timedelta(hours=config.LOOKBACK_HOURS)
WARSAW = ZoneInfo("Europe/Warsaw")


# ---------- helpers ----------

def log(msg):
    print(msg, flush=True)


def get(url, **kw):
    headers = kw.pop("headers", {})
    headers.setdefault("User-Agent", UA)
    r = requests.get(url, headers=headers, timeout=25, **kw)
    r.raise_for_status()
    return r


def clean(text, limit=1500):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def has_keyword(text):
    t = text.lower()
    return any(k in t for k in config.KEYWORDS)


def is_contract(text):
    t = text.lower()
    return any(k in t for k in config.CONTRACT_WORDS)


def parse_date(value):
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def item(source, uid, title, text, url, published):
    return {
        "source": source,
        "id": f"{source}:{uid}",
        "title": clean(title, 300),
        "text": clean(text),
        "url": url,
        "published": published.isoformat() if published else None,
    }


def fresh(published, hours=None):
    since = NOW - timedelta(hours=hours) if hours else SINCE
    return published is not None and published >= since


JOB_BOARD_HOURS = 72
HN_DAYS = 31


# ---------- sources ----------

def src_reddit():
    out = []
    for sub, mode in config.REDDIT_SUBS.items():
        r = get(f"https://www.reddit.com/r/{sub}/new/.rss?limit=50")
        root = ET.fromstring(r.content)
        for e in root.findall(f"{ATOM}entry"):
            title = e.findtext(f"{ATOM}title") or ""
            body = e.findtext(f"{ATOM}content") or ""
            link_el = e.find(f"{ATOM}link")
            url = link_el.get("href") if link_el is not None else ""
            pub = parse_date(e.findtext(f"{ATOM}published") or e.findtext(f"{ATOM}updated"))
            if not fresh(pub):
                continue
            if mode == "hiring_tag" and "hiring" not in title.lower():
                continue
            if mode == "keywords" and not has_keyword(title + " " + clean(body)):
                continue
            uid = e.findtext(f"{ATOM}id") or url
            out.append(item(f"Reddit r/{sub}", uid, title, body, url, pub))
        time.sleep(2)  # be polite to Reddit
    return out


def bluesky_token():
    handle = os.environ.get("BSKY_HANDLE")
    password = os.environ.get("BSKY_APP_PASSWORD")
    if not handle or not password:
        return None
    r = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": handle, "password": password},
        timeout=25,
    )
    r.raise_for_status()
    return r.json()["accessJwt"]


def src_bluesky():
    token = bluesky_token()
    base = "https://bsky.social" if token else "https://api.bsky.app"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    out = []
    for q in config.BLUESKY_QUERIES:
        r = get(
            f"{base}/xrpc/app.bsky.feed.searchPosts",
            params={"q": q, "sort": "latest", "limit": 25, "since": SINCE.strftime("%Y-%m-%dT%H:%M:%SZ")},
            headers=headers,
        )
        for p in r.json().get("posts", []):
            rec = p.get("record", {})
            pub = parse_date(rec.get("createdAt"))
            if not fresh(pub):
                continue
            handle = p.get("author", {}).get("handle", "")
            rkey = p.get("uri", "").rsplit("/", 1)[-1]
            url = f"https://bsky.app/profile/{handle}/post/{rkey}"
            text = rec.get("text", "")
            out.append(item("Bluesky", p.get("uri"), text[:120], text, url, pub))
    return out


def src_hn():
    """Monthly 'Who is hiring' and 'Freelancer? Seeking freelancer?' threads."""
    r = get("https://hn.algolia.com/api/v1/search_by_date",
            params={"tags": "story,author_whoishiring", "hitsPerPage": 12})
    stories = {}
    for h in r.json().get("hits", []):
        t = h.get("title", "").lower()
        if "seeking freelancer" in t and "freelancer" not in stories:
            stories["freelancer"] = h["objectID"]
        elif "who is hiring" in t and "hiring" not in stories:
            stories["hiring"] = h["objectID"]
    out = []
    for kind, sid in stories.items():
        r = get("https://hn.algolia.com/api/v1/search_by_date", params={
            "tags": f"comment,story_{sid}",
            "numericFilters": f"created_at_i>{int((NOW - timedelta(days=HN_DAYS)).timestamp())}",
            "hitsPerPage": 200,
        })
        for h in r.json().get("hits", []):
            if h.get("parent_id") != int(sid):
                continue  # top-level comments only
            text = clean(h.get("comment_text", ""), 3000)
            if kind == "freelancer" and not text.upper().startswith("SEEKING FREELANCER"):
                continue
            if kind == "hiring" and not (is_contract(text) and has_keyword(text)):
                continue
            pub = parse_date(h.get("created_at"))
            url = f"https://news.ycombinator.com/item?id={h['objectID']}"
            out.append(item(f"Hacker News ({kind})", h["objectID"], text[:120], text, url, pub))
    return out


def src_remoteok():
    data = get("https://remoteok.com/api").json()
    out = []
    for j in data[1:]:
        pub = parse_date(j.get("epoch") or j.get("date"))
        blob = " ".join([j.get("position", ""), " ".join(j.get("tags", [])), clean(j.get("description", ""))])
        if not fresh(pub, JOB_BOARD_HOURS) or not (is_contract(blob) and has_keyword(blob)):
            continue
        out.append(item("Remote OK", j.get("id"), f"{j.get('position')} - {j.get('company')}",
                        j.get("description", ""), j.get("url"), pub))
    return out


def src_jobicy():
    out = []
    for industry in ["design-multimedia", "dev"]:
        data = get("https://jobicy.com/api/v2/remote-jobs", params={"count": 50, "industry": industry}).json()
        for j in data.get("jobs", []):
            pub = parse_date(j.get("pubDate"))
            jt = j.get("jobType")
            jt = " ".join(jt) if isinstance(jt, list) else str(jt or "")
            blob = " ".join([j.get("jobTitle", ""), jt, j.get("jobExcerpt", "")])
            if not fresh(pub, JOB_BOARD_HOURS) or not (is_contract(blob) and has_keyword(blob)):
                continue
            out.append(item("Jobicy", j.get("id"), f"{j.get('jobTitle')} - {j.get('companyName')}",
                            j.get("jobExcerpt", ""), j.get("url"), pub))
    return out


def src_wwr():
    out = []
    for cat in ["remote-design-jobs", "remote-full-stack-programming-jobs", "remote-front-end-programming-jobs"]:
        root = ET.fromstring(get(f"https://weworkremotely.com/categories/{cat}.rss").content)
        for it in root.iter("item"):
            title = it.findtext("title") or ""
            desc = it.findtext("description") or ""
            pub = parse_date(it.findtext("pubDate"))
            blob = title + " " + clean(desc)
            if not fresh(pub, JOB_BOARD_HOURS) or not (is_contract(blob) and has_keyword(blob)):
                continue
            url = it.findtext("link") or ""
            out.append(item("We Work Remotely", url, title, desc, url, pub))
    return out


# Reddit closed free access (no RSS/JSON since Nov 2026), kept here in case it reopens.
SOURCES = {
    "Bluesky": src_bluesky,
    "Hacker News": src_hn,
    "Remote OK": src_remoteok,
    "Jobicy": src_jobicy,
    "We Work Remotely": src_wwr,
}


# ---------- Claude filter ----------

PROMPT = """You screen posts for a web design agency (UI UX design, website design and redesign, WordPress, Webflow, Framer, Shopify, landing pages, branding for websites).

For each post decide: is this a CLIENT looking to hire someone for work the agency can do?
Not leads: freelancers advertising themselves ([For Hire]), full-time employee roles with no contract option, unpaid or "for exposure" requests, spam, jobs unrelated to web/design.

Score 1-10: 10 = clear paid project, decent budget, ready to hire now. Lower for tiny budgets (under $200), vague asks, or poor fit.

Return ONLY a JSON array, one object per post, in this shape:
[{"id": "...", "lead": true, "score": 8, "service": "short, e.g. Shopify store redesign", "budget": "e.g. $2,000 or not stated", "summary_ru": "one short sentence in Russian: who they are and what they need"}]

Posts:
"""


def classify(batch, api_key):
    posts = [{"id": b["id"], "source": b["source"], "title": b["title"], "text": b["text"][:1200]} for b in batch]
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={
            "model": config.MODEL,
            "max_tokens": 4000,
            "messages": [{"role": "user", "content": PROMPT + json.dumps(posts, ensure_ascii=False)}],
        },
        timeout=90,
    )
    r.raise_for_status()
    return parse_verdicts(r.json()["content"][0]["text"])


def parse_verdicts(text):
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return {}
    try:
        arr = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}
    return {v.get("id"): v for v in arr if isinstance(v, dict)}


# ---------- Slack ----------

def slack_escape(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def ago(iso):
    if not iso:
        return ""
    mins = int((NOW - datetime.fromisoformat(iso)).total_seconds() // 60)
    return f"{mins} мин назад" if mins < 90 else f"{mins // 60} ч назад"


def format_lead(lead, v):
    return (
        f"[{v.get('score')}/10] {slack_escape(lead['source'])} - {slack_escape(v.get('service', ''))}\n"
        f"{slack_escape(v.get('summary_ru', ''))}\n"
        f"Бюджет: {slack_escape(v.get('budget', 'не указан'))} | опубликовано {ago(lead['published'])}\n"
        f"<{lead['url']}|Открыть пост>"
    )


def slack(webhook, text):
    r = requests.post(webhook, json={"text": text, "unfurl_links": False}, timeout=25)
    r.raise_for_status()


# ---------- state ----------

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            return json.load(f)
    return {"seen": {}, "last_report": "", "daily": {}}


def save_state(state):
    cutoff = (NOW - timedelta(days=7)).timestamp()
    state["seen"] = {k: v for k, v in state["seen"].items() if v >= cutoff}
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


# ---------- main ----------

def main():
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    webhook = os.environ.get("SLACK_WEBHOOK_URL")
    dry_run = os.environ.get("DRY_RUN") == "1"
    if not dry_run and (not api_key or not webhook):
        sys.exit("Missing ANTHROPIC_API_KEY or SLACK_WEBHOOK_URL secret.")

    state = load_state()
    today = NOW.astimezone(WARSAW).strftime("%Y-%m-%d")
    daily = state["daily"].get(today, {"sources": {}, "errors": {}, "leads": 0})

    collected, run_counts = [], {}
    for name, fn in SOURCES.items():
        try:
            items = fn()
            run_counts[name] = len(items)
            daily["sources"][name] = daily["sources"].get(name, 0) + len(items)
            daily["errors"].pop(name, None)
            collected += items
            log(f"{name}: {len(items)} candidates")
        except Exception as e:  # one broken source must not stop the rest
            run_counts[name] = f"error: {e}"
            daily["errors"][name] = str(e)[:150]
            log(f"{name}: ERROR {e}")

    uniq = {}
    for c in collected:
        c["key"] = c["url"] or c["id"]
        if c["key"] not in state["seen"]:
            uniq.setdefault(c["key"], c)
    new = sorted(uniq.values(), key=lambda c: c["published"] or "", reverse=True)[: config.MAX_TO_CLASSIFY]
    log(f"New candidates to check: {len(new)}")

    if dry_run:
        for c in new[:20]:
            log(f"- [{c['source']}] {c['title']} {c['url']}")
        return

    posted = 0
    for i in range(0, len(new), 15):
        batch = new[i:i + 15]
        try:
            verdicts = classify(batch, api_key)
        except Exception as e:
            log(f"Claude error: {e}")
            daily["errors"]["Claude"] = str(e)[:150]
            continue  # not marked as seen, will retry next run
        for lead in batch:
            v = verdicts.get(lead["id"])
            if v is None:
                continue
            state["seen"][lead["key"]] = NOW.timestamp()
            if v.get("lead") and int(v.get("score") or 0) >= config.MIN_SCORE:
                slack(webhook, format_lead(lead, v))
                posted += 1
                time.sleep(1)
    daily["leads"] += posted
    log(f"Posted to Slack: {posted}")

    # Daily health report
    hour = NOW.astimezone(WARSAW).hour
    y = (NOW.astimezone(WARSAW) - timedelta(days=1)).strftime("%Y-%m-%d")
    if state.get("last_report") != today and hour >= config.REPORT_HOUR_WARSAW and y in state["daily"]:
        prev = state["daily"][y]
        lines = [f"Отчёт Client Leads за {y}: лидов в Slack - {prev['leads']}"]
        for name in SOURCES:
            if name in daily["errors"]:
                lines.append(f"{name}: не работает ({slack_escape(daily['errors'][name])})")
            else:
                lines.append(f"{name}: кандидатов {prev['sources'].get(name, 0)}")
        slack(webhook, "\n".join(lines))
        state["last_report"] = today

    state["daily"][today] = daily
    state["daily"] = {k: v for k, v in state["daily"].items() if k >= (NOW - timedelta(days=14)).strftime("%Y-%m-%d")}
    save_state(state)


if __name__ == "__main__":
    main()
