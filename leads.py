"""Client Leads collector.

Collects fresh posts where clients look for web design/development or SEO/AEO help and
appends them to candidates.json. A Claude scheduled task reads that file every
hour, keeps the real client leads and shows them as a table.
"""

import html
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

import config

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
CANDIDATES_FILE = os.path.join(HERE, "candidates.json")
UA = "Mozilla/5.0 (compatible; client-leads-bot/1.0; personal use)"
NOW = datetime.now(timezone.utc)
SINCE = NOW - timedelta(hours=config.LOOKBACK_HOURS)
JOB_BOARD_HOURS = 72
HN_DAYS = 31
KEEP_DAYS = 7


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
    return (any(k in t for k in config.KEYWORDS)
            or any(re.search(rf"\b{re.escape(k)}\b", t) for k in config.WORD_KEYWORDS))


def is_onsite(text):
    t = text.lower()
    return any(k in t for k in config.ONSITE_WORDS)


def is_contract(text):
    t = text.lower()
    return any(k in t for k in config.CONTRACT_WORDS)


def parse_date(value):
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        try:
            d = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def fresh(published, hours=None):
    since = NOW - timedelta(hours=hours) if hours else SINCE
    return published is not None and published >= since


def item(source, title, text, url, published, budget=""):
    return {
        "source": source,
        "title": clean(title, 300),
        "text": clean(text),
        "budget": budget,
        "url": url,
        "published": published.isoformat() if published else None,
    }


# ---------- sources ----------

def src_bluesky():
    out = []
    for q in config.BLUESKY_QUERIES:
        r = get("https://api.bsky.app/xrpc/app.bsky.feed.searchPosts",
                params={"q": q, "sort": "latest", "limit": 25,
                        "since": SINCE.strftime("%Y-%m-%dT%H:%M:%SZ")})
        for p in r.json().get("posts", []):
            rec = p.get("record", {})
            pub = parse_date(rec.get("createdAt"))
            if not fresh(pub):
                continue
            handle = p.get("author", {}).get("handle", "")
            rkey = p.get("uri", "").rsplit("/", 1)[-1]
            text = rec.get("text", "")
            out.append(item("Bluesky", text[:120], text, f"https://bsky.app/profile/{handle}/post/{rkey}", pub))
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
            "hitsPerPage": 300,
        })
        for h in r.json().get("hits", []):
            if h.get("parent_id") != int(sid):
                continue
            text = clean(h.get("comment_text", ""), 3000)
            if kind == "freelancer" and not text.upper().startswith("SEEKING FREELANCER"):
                continue
            if kind == "hiring" and not ("remote" in text.lower() and has_keyword(text) and not is_onsite(text)):
                continue
            out.append(item(f"Hacker News ({kind})", text[:120], text,
                            f"https://news.ycombinator.com/item?id={h['objectID']}", parse_date(h.get("created_at"))))
    return out


def src_freelancer():
    out = []
    for q in config.FREELANCER_QUERIES:
        r = get("https://www.freelancer.com/api/projects/0.1/projects/active/",
                params={"query": q, "limit": 50, "sort_field": "time_updated", "full_description": "true"})
        for p in r.json().get("result", {}).get("projects", []):
            pub = parse_date(p.get("time_submitted") or p.get("submitdate"))
            if not fresh(pub):
                continue
            b = p.get("budget") or {}
            cur = (p.get("currency") or {}).get("code", "")
            desc = p.get("description") or p.get("preview_description", "")
            if not has_keyword(p.get("title", "")):
                continue
            if cur in config.FREELANCER_SKIP_CURRENCIES:
                continue
            if p.get("type") == "hourly":
                if (b.get("maximum") or 0) < config.FREELANCER_MIN_HOURLY:
                    continue
            elif (b.get("maximum") or 0) < config.FREELANCER_MIN_BUDGET:
                continue
            budget = f"{int(b.get('minimum') or 0)}-{int(b.get('maximum') or 0)} {cur}".strip()
            if p.get("type") == "hourly":
                budget += " /hr"
            url = f"https://www.freelancer.com/projects/{p.get('seo_url', p.get('id'))}"
            out.append(item("Freelancer.com", p.get("title", ""), desc, url, pub, budget))
        time.sleep(1)
    return out


def src_remoteok():
    out = []
    for j in get("https://remoteok.com/api").json()[1:]:
        pub = parse_date(j.get("epoch") or j.get("date"))
        blob = " ".join([j.get("position", ""), " ".join(j.get("tags", [])), clean(j.get("description", ""))])
        if fresh(pub, JOB_BOARD_HOURS) and has_keyword(blob) and not is_onsite(blob):
            out.append(item("Remote OK", f"{j.get('position')} - {j.get('company')}",
                            j.get("description", ""), j.get("url"), pub))
    return out


def src_jobicy():
    out = []
    for industry in ["design-multimedia", "dev", "marketing", "seo"]:
        data = get("https://jobicy.com/api/v2/remote-jobs", params={"count": 50, "industry": industry}).json()
        for j in data.get("jobs", []):
            pub = parse_date(j.get("pubDate"))
            jt = j.get("jobType")
            jt = " ".join(jt) if isinstance(jt, list) else str(jt or "")
            blob = " ".join([j.get("jobTitle", ""), jt, j.get("jobExcerpt", "")])
            if fresh(pub, JOB_BOARD_HOURS) and has_keyword(blob) and not is_onsite(blob):
                out.append(item("Jobicy", f"{j.get('jobTitle')} - {j.get('companyName')}",
                                j.get("jobExcerpt", ""), j.get("url"), pub))
    return out


def src_wwr():
    out = []
    for cat in ["remote-design-jobs", "remote-full-stack-programming-jobs", "remote-front-end-programming-jobs",
                "remote-sales-and-marketing-jobs"]:
        root = ET.fromstring(get(f"https://weworkremotely.com/categories/{cat}.rss").content)
        for it in root.iter("item"):
            title = it.findtext("title") or ""
            desc = it.findtext("description") or ""
            pub = parse_date(it.findtext("pubDate"))
            blob = title + " " + clean(desc)
            if fresh(pub, JOB_BOARD_HOURS) and has_keyword(blob) and not is_onsite(blob):
                url = it.findtext("link") or ""
                out.append(item("We Work Remotely", title, desc, url, pub))
    return out


def src_workingnomads():
    out = []
    for j in get("https://www.workingnomads.com/api/exposed_jobs/").json():
        pub = parse_date(j.get("pub_date"))
        blob = " ".join([j.get("title", ""), j.get("category_name", ""), str(j.get("tags", "")), clean(j.get("description", ""), 800)])
        if fresh(pub, JOB_BOARD_HOURS) and has_keyword(j.get("title", "") + " " + str(j.get("tags", ""))) and not is_onsite(blob):
            out.append(item("Working Nomads", f"{j.get('title')} - {j.get('company_name')}",
                            j.get("description", ""), j.get("url"), pub))
    return out


def _ted_text(v):
    if isinstance(v, dict):
        return v.get("eng") or v.get("ENG") or next(iter(v.values()), "")
    if isinstance(v, list):
        return _ted_text(v[0]) if v else ""
    return str(v or "")


def src_ted():
    """EU public tenders (TED). Anonymous Search API, no key."""
    since = (NOW - timedelta(days=3)).strftime("%Y%m%d")
    cpv = " ".join(config.TED_CPV)
    body = {
        "query": f"classification-cpv IN ({cpv}) AND publication-date>={since}",
        "fields": ["publication-number", "notice-title", "buyer-name", "publication-date",
                   "deadline-receipt-tender-date-lot", "buyer-country"],
        "limit": 100, "page": 1, "scope": "ACTIVE", "paginationMode": "PAGE_NUMBER",
    }
    r = requests.post("https://api.ted.europa.eu/v3/notices/search", json=body,
                      headers={"User-Agent": UA}, timeout=40)
    if r.status_code >= 400:
        raise RuntimeError(f"{r.status_code} {r.text[:120]}")
    out = []
    for n in r.json().get("notices", []):
        num = n.get("publication-number", "")
        title = _ted_text(n.get("notice-title"))
        buyer = _ted_text(n.get("buyer-name"))
        country = _ted_text(n.get("buyer-country"))
        deadline = _ted_text(n.get("deadline-receipt-tender-date-lot"))
        pub = parse_date(_ted_text(n.get("publication-date"))[:10]) or NOW
        text = f"Buyer: {buyer} ({country}). Deadline: {deadline}. EU public tender, Horizoners (Poland) can bid directly."
        out.append(item("TED (EU tender)", title, text, f"https://ted.europa.eu/en/notice/-/detail/{num}", pub))
    return out


def src_contracts_finder():
    """UK public tenders (Contracts Finder). Open OCDS API, no key, no keyword search."""
    since = (NOW - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = get("https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search",
            params={"publishedFrom": since, "stages": "tender", "limit": 100})
    out = []
    for rel in r.json().get("releases", []):
        t = rel.get("tender", {}) or {}
        title = t.get("title", "")
        desc = t.get("description", "")
        if not has_keyword(title + " " + desc[:600]):
            continue
        val = (t.get("value") or {})
        budget = f"{int(val['amount'])} {val.get('currency', '')}" if val.get("amount") else ""
        deadline = (t.get("tenderPeriod") or {}).get("endDate", "")
        buyer = (rel.get("buyer") or {}).get("name", "")
        guid = rel.get("ocid", "").split("-")[-5:]
        url = "https://www.contractsfinder.service.gov.uk/Notice/" + "-".join(guid) if len(guid) == 5 else rel.get("ocid", "")
        out.append(item("Contracts Finder (UK tender)", title,
                        f"Buyer: {buyer}. Deadline: {deadline}. {desc}", url, parse_date(rel.get("date")), budget))
    return out


def src_sam(state):
    """US federal RFPs from SAM.gov. Needs a free SAM_API_KEY; runs once a day."""
    key = os.environ.get("SAM_API_KEY")
    today = NOW.strftime("%Y-%m-%d")
    if not key or state.get("sam_last") == today:
        return []
    out = []
    frm = (NOW - timedelta(days=2)).strftime("%m/%d/%Y")
    to = NOW.strftime("%m/%d/%Y")
    for title in config.SAM_TITLES:
        r = get("https://api.sam.gov/opportunities/v2/search",
                params={"api_key": key, "postedFrom": frm, "postedTo": to, "title": title, "limit": 100})
        for o in r.json().get("opportunitiesData", []):
            pub = parse_date(o.get("postedDate"))
            text = f"{o.get('fullParentPathName', '')}. Type: {o.get('type', '')}. Deadline: {o.get('responseDeadLine', '')}"
            out.append(item("SAM.gov (US gov RFP)", o.get("title", ""), text, o.get("uiLink", ""), pub))
    state["sam_last"] = today
    return out


SOURCES = {
    "Bluesky": src_bluesky,
    "Hacker News": src_hn,
    "Freelancer.com": src_freelancer,
    "Remote OK": src_remoteok,
    "Jobicy": src_jobicy,
    "We Work Remotely": src_wwr,
    "Working Nomads": src_workingnomads,
    "TED (EU)": src_ted,
    "Contracts Finder (UK)": src_contracts_finder,
}


# ---------- files ----------

def load(path, default):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return default


def save(path, data):
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


# ---------- main ----------

def main():
    dry_run = os.environ.get("DRY_RUN") == "1"
    state = load(STATE_FILE, {"seen": {}})
    candidates = load(CANDIDATES_FILE, [])

    collected, health = [], {}
    for name, fn in SOURCES.items():
        try:
            got = fn()
            health[name] = len(got)
            collected += got
            log(f"{name}: {len(got)} candidates")
        except Exception as e:  # one broken source must not stop the rest
            health[name] = f"error: {str(e)[:150]}"
            log(f"{name}: ERROR {e}")
    if os.environ.get("SAM_API_KEY"):
        try:
            got = src_sam(state)
            health["SAM.gov"] = len(got)
            collected += got
            log(f"SAM.gov: {len(got)} candidates")
        except Exception as e:
            health["SAM.gov"] = f"error: {str(e)[:150]}"
            log(f"SAM.gov: ERROR {e}")

    new = []
    for c in collected:
        key = c["url"]
        if key and key not in state["seen"]:
            state["seen"][key] = NOW.timestamp()
            c["first_seen"] = NOW.isoformat()
            new.append(c)
    log(f"New posts added: {len(new)}")

    if dry_run:
        for c in new[:30]:
            log(f"- [{c['source']}] {c['budget']} {c['title']} {c['url']}")
        return

    cutoff = (NOW - timedelta(days=KEEP_DAYS)).isoformat()
    candidates = [c for c in candidates if c.get("first_seen", "") >= cutoff] + new
    state["seen"] = {k: v for k, v in state["seen"].items() if v >= NOW.timestamp() - 14 * 86400}
    state["last_run"] = NOW.isoformat()
    state["health"] = health
    save(CANDIDATES_FILE, candidates)
    save(STATE_FILE, state)


if __name__ == "__main__":
    main()
