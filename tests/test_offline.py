"""Offline test: fake every network call and run the full pipeline."""
import json
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import leads  # noqa: E402

NOW = leads.NOW
recent = (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
old = (NOW - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S+00:00")

REDDIT = f"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>t3_a1</id><title>[Hiring] Shopify store redesign, $3000</title><link href="https://reddit.com/r/forhire/a1"/>
<published>{recent}</published><content type="html">&lt;p&gt;Need a designer for our skincare Shopify store&lt;/p&gt;</content></entry>
<entry><id>t3_a2</id><title>[For Hire] Web designer available</title><link href="https://reddit.com/r/forhire/a2"/>
<published>{recent}</published><content>hire me</content></entry>
<entry><id>t3_a3</id><title>[Hiring] Old website job</title><link href="https://reddit.com/r/forhire/a3"/>
<published>{old}</published><content>website</content></entry>
</feed>"""

BSKY = {"posts": [{"uri": "at://did:x/app.bsky.feed.post/abc", "author": {"handle": "dentist.bsky.social"},
                   "record": {"text": "Looking for a web designer for my dental clinic, any recs?", "createdAt": recent}}]}
HN_STORIES = {"hits": [{"title": "Ask HN: Freelancer? Seeking freelancer? (December 2026)", "objectID": "100"},
                       {"title": "Ask HN: Who is hiring? (December 2026)", "objectID": "200"}]}
HN_FREEL = {"hits": [{"objectID": "101", "parent_id": 100, "created_at": recent,
                      "comment_text": "SEEKING FREELANCER | Remote | Webflow designer for SaaS landing page"},
                     {"objectID": "102", "parent_id": 100, "created_at": recent,
                      "comment_text": "SEEKING WORK | designer"}]}
HN_HIRE = {"hits": [{"objectID": "201", "parent_id": 200, "created_at": recent,
                     "comment_text": "Acme | Contract | Remote | Need a web designer for website redesign"}]}
REMOTEOK = [{"legal": "x"}, {"id": "9", "epoch": int(NOW.timestamp()) - 600, "position": "Freelance Webflow Developer",
                             "company": "Co", "tags": ["contract"], "description": "website", "url": "https://remoteok.com/9"}]
JOBICY = {"jobs": [{"id": 5, "jobTitle": "Web Designer", "companyName": "X", "jobType": ["Contract"],
                    "jobExcerpt": "website redesign", "url": "https://jobicy.com/5",
                    "pubDate": recent.replace("+00:00", "")}]}
WWR = f"""<rss><channel><item><title>Co: Contract Web Designer</title><link>https://wwr.com/1</link>
<pubDate>{NOW.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate><description>freelance website project</description></item>
<item><title>Big: Senior Designer</title><link>https://wwr.com/2</link>
<pubDate>{NOW.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate><description>full-time</description></item></channel></rss>"""


class Resp:
    def __init__(self, body):
        self.body = body
        self.content = body.encode() if isinstance(body, str) else json.dumps(body).encode()

    def json(self):
        return self.body

    def raise_for_status(self):
        pass


def fake_get(url, **kw):
    p = kw.get("params", {})
    if "reddit.com" in url:
        return Resp(REDDIT)
    if "bsky" in url:
        return Resp(BSKY)
    if "algolia" in url:
        tags = p.get("tags", "")
        if tags.startswith("story"):
            return Resp(HN_STORIES)
        return Resp(HN_FREEL if "story_100" in tags else HN_HIRE)
    if "remoteok" in url:
        return Resp(REMOTEOK)
    if "jobicy" in url:
        return Resp(JOBICY)
    if "weworkremotely" in url:
        return Resp(WWR)
    raise RuntimeError("unexpected " + url)


sent = []


def fake_classify(batch, key):
    out = {}
    for b in batch:
        good = "For Hire" not in b["title"]
        out[b["id"]] = {"id": b["id"], "lead": good, "score": 8 if good else 2,
                        "service": "Website redesign", "budget": "$3,000", "summary_ru": "Клиенту нужен сайт <test>"}
    return out


leads.get = fake_get
leads.classify = fake_classify
leads.slack = lambda hook, text: sent.append(text)
leads.time.sleep = lambda s: None
leads.STATE_FILE = "/tmp/test_state.json"
if os.path.exists(leads.STATE_FILE):
    os.remove(leads.STATE_FILE)
os.environ.update(ANTHROPIC_API_KEY="x", SLACK_WEBHOOK_URL="x", DRY_RUN="0")

leads.main()
first = len(sent)
print(f"\nFirst run messages: {first}")
for s in sent:
    print("----\n" + s)

sent.clear()
leads.main()
print(f"\nSecond run messages (should be 0 leads, maybe 0 report): {len(sent)}")

# parser robustness
assert leads.parse_verdicts('blah [{"id":"a","lead":true}] blah')["a"]["lead"] is True
assert leads.parse_verdicts("no json") == {}
print("OK")
