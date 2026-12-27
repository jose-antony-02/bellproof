"""Free public job lists. No account, no key, and we ask each one a few times a day at most.

They ask for one thing back: name them, and link to the job on their site.
"""

import html
import json
import re
import urllib.error
import urllib.request

REMOTIVE = "https://remotive.com/api/remote-jobs"
REMOTE_OK = "https://remoteok.com/api"
HN = "https://hn.algolia.com/api/v1"
FREELANCE = re.compile(r"\b(freelanc\w*|contract(or|ors|ing)?(?!\s+(lifecycle|management|manager|administrat\w*))|part[- ]time|fractional|hourly)\b", re.I)
MOST_TEXT = 6000


def plain(text):
    """Web page text as plain lines."""
    text = re.sub(r"(?i)<\s*(br|/p|p|/li|/h\d|/div)\b[^>]*>", "\n", str(text or ""))
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    try:
        text = text.encode("latin-1").decode("utf-8")  # one list sends its letters coded twice
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:MOST_TEXT]


def short(text, most=110):
    text = plain(text)
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0].rstrip(" |,") + "…"


def job(source, url, title, client, text, pay="", where="", freelance=False):
    return {"source": source, "url": str(url), "title": short(title), "client": plain(client)[:80], "text": plain(text),
            "pay": plain(pay)[:80], "where": plain(where)[:120], "freelance": bool(freelance)}


def remotive(get):
    return [job("Remotive", j["url"], j["title"], j.get("company_name"), j.get("description"), j.get("salary"),
                j.get("candidate_required_location"), j.get("job_type") in ("contract", "freelance", "part_time"))
            for j in get(REMOTIVE)["jobs"]]


def remote_ok(get):
    found = []
    for j in get(REMOTE_OK):
        if "position" not in j:
            continue  # the first row is their terms
        low, high = j.get("salary_min") or 0, j.get("salary_max") or 0
        found.append(job("Remote OK", j["url"], j["position"], j.get("company"), j.get("description"),
                         f"${low:,} to ${high:,} a year" if low and high else "", j.get("location"),
                         FREELANCE.search(f"{j['position']} {' '.join(j.get('tags') or [])}")))
    return found


def hacker_news(get):
    """The monthly "Who is hiring?" thread. The first line of a post is its headline."""
    threads = get(f"{HN}/search_by_date?tags=story,author_whoishiring&hitsPerPage=6")["hits"]
    thread = next((t for t in threads if "who is hiring" in t["title"].lower()), None)
    if not thread:
        return []
    found = []
    for post in get(f"{HN}/items/{int(thread['objectID'])}")["children"]:
        text = plain(post.get("text"))
        if text and not re.match(r"\W*seeking work", text, re.I):  # another freelancer, not a client
            head = text.splitlines()[0]
            found.append(job("Hacker News", f"https://news.ycombinator.com/item?id={int(post['id'])}", head,
                             head.split("|")[0].strip() if "|" in head else "", text, freelance=FREELANCE.search(text)))
    return found


SOURCES = {"Remotive": remotive, "Remote OK": remote_ok, "Hacker News": hacker_news}


def get_json(url, opener=urllib.request.urlopen):
    with opener(urllib.request.Request(url, headers={"User-Agent": "Bellproof"}), timeout=25) as reply:
        return json.loads(reply.read(20_000_000))


def fetch(name, get=get_json):
    """One list. A list that is down must not stop the others, so it says so instead."""
    try:
        return SOURCES[name](get)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, TypeError, AttributeError):
        raise RuntimeError(f"{name} did not answer.")


def has(word, text):
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.I) is not None


def matching(jobs, rules):
    """Only your own rules decide what is shown, and in which order: most of your words first."""
    kept = []
    for one in jobs:
        text = f"{one['title']}\n{one['text']}"
        hits = [w for w in rules["skills"] if has(w, text)]
        if not hits or any(has(w, f"{text}\n{one['where']}") for w in rules["avoid"]) or rules["freelance"] and not one["freelance"]:
            continue
        kept.append((sum(has(w, one["title"]) for w in hits) * 2 + len(hits), {**one, "hits": hits}))
    return [one for _, one in sorted(kept, key=lambda pair: -pair[0])]
