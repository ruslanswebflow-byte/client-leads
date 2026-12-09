"""Offline test: fake network calls and run the collector twice."""
import json
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import leads  # noqa: E402

NOW = leads.NOW
recent = (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
old = (NOW - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S+00:00")

BSKY = {"posts": [
    {"uri": "at://x/app.bsky.feed.post/abc", "author": {"handle": "dentist.bsky.social"},
     "record": {"text": "Looking for a web designer for my dental clinic", "createdAt": recent}},
    {"uri": "at://x/app.bsky.feed.post/old", "author": {"handle": "a"}, "record": {"text": "old", "createdAt": old}}]}
HN_STORIES = {"hits": [{"title": "Ask HN: Freelancer? Seeking Freelancer? (December 2026)", "objectID": "100"},
                       {"title": "Ask HN: Who is hiring? (December 2026)", "objectID": "200"}]}
HN_FREEL = {"hits": [{"objectID": "101", "parent_id": 100, "created_at": recent,
                      "comment_text": "SEEKING FREELANCER | Remote | Webflow designer"},
                     {"objectID": "102", "parent_id": 100, "created_at": recent, "comment_text": "SEEKING WORK"}]}
HN_HIRE = {"hits": [{"objectID": "201", "parent_id": 200, "created_at": recent,
                     "comment_text": "Acme | Full-time | REMOTE | web designer for website redesign"}]}
FREEL = {"status": "success", "result": {"projects": [
    {"id": 1, "title": "Shopify Store Redesign", "seo_url": "shopify/redesign-1", "time_submitted": int(NOW.timestamp()) - 600,
     "budget": {"minimum": 250, "maximum": 750}, "currency": {"code": "USD"}, "type": "fixed", "description": "Need redesign"}]}}
REMOTEOK = [{"legal": "x"}, {"id": "9", "epoch": int(NOW.timestamp()) - 600, "position": "Freelance Webflow Developer",
                             "company": "Co", "tags": ["contract"], "description": "website", "url": "https://remoteok.com/9"}]
JOBICY = {"jobs": [{"id": 5, "jobTitle": "Web Designer", "companyName": "X", "jobType": ["Contract"],
                    "jobExcerpt": "website redesign", "url": "https://jobicy.com/5", "pubDate": recent}]}
WWR = f"""<rss><channel><item><title>Co: Contract Web Designer</title><link>https://wwr.com/1</link>
<pubDate>{NOW.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate><description>freelance website</description></item></channel></rss>"""


class Resp:
    def __init__(self, body):
        self.body = body
        self.content = body.encode() if isinstance(body, str) else json.dumps(body).encode()

    def json(self):
        return self.body


def fake_get(url, **kw):
    p = kw.get("params", {})
    if "bsky" in url:
        return Resp(BSKY)
    if "algolia" in url:
        tags = p.get("tags", "")
        if tags.startswith("story"):
            return Resp(HN_STORIES)
        return Resp(HN_FREEL if "story_100" in tags else HN_HIRE)
    if "freelancer.com" in url:
        return Resp(FREEL)
    if "remoteok" in url:
        return Resp(REMOTEOK)
    if "jobicy" in url:
        return Resp(JOBICY)
    if "weworkremotely" in url:
        return Resp(WWR)
    raise RuntimeError("unexpected " + url)


leads.get = fake_get
def _no_post(*a, **k):
    raise RuntimeError("offline")
leads.requests.post = _no_post
leads.time.sleep = lambda s: None
leads.STATE_FILE = "/tmp/t_state.json"
leads.CANDIDATES_FILE = "/tmp/t_cand.json"
for f in (leads.STATE_FILE, leads.CANDIDATES_FILE):
    if os.path.exists(f):
        os.remove(f)
os.environ["DRY_RUN"] = "0"

leads.main()
c1 = json.load(open(leads.CANDIDATES_FILE))
leads.main()
c2 = json.load(open(leads.CANDIDATES_FILE))
srcs = sorted({c["source"] for c in c1})
print("sources:", srcs)
print("first run:", len(c1), "after second run:", len(c2))
assert len(c1) == len(c2) == 6, (len(c1), len(c2))
assert "Freelancer.com" not in srcs  # source disabled
print("OK")
