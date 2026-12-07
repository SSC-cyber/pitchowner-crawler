#!/usr/bin/env python3
"""Free route: coaches and consultants who host a podcast.
Apple's public iTunes Search API (no key) finds shows, then each show's public RSS feed
gives the host's website and the contact email they publish on purpose (itunes:email).
Output: podcasts.csv in the PitchOwner business-import format, then pushed to import-businesses."""
import csv, datetime, html, json, os, re, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
from ig_harvest import NICHES, FIT

UA = {"User-Agent": "Mozilla/5.0 (PitchOwnerBot; +https://pitchowner.com)"}
MAX_REQ = int(os.environ.get("REQUESTS", "60"))
OFFSET = int(os.environ.get("OFFSET", "-1"))
COUNTRIES = ["US", "GB", "CA", "AU", "IE", "NZ", "ZA", "NG", "IN", "AE", "SG", "PH"]
NEG = re.compile(r"\b(vocal|singing|chess|football|soccer|basketball|tennis|golf|cricket|baseball|hockey|volleyball|swim|guitar|piano|drum|choir|gymnastics|wrestling|boxing|esports|gaming|kids|children|tuition|exam|sermon|church|bible|news|true crime|comedy)\b", re.I)
HOSTS = re.compile(r"(anchor\.fm|spotify\.com|libsyn|buzzsprout|podbean|megaphone|simplecast|transistor\.fm|acast|omny|captivate|redcircle|spreaker|podcasts\.apple|soundcloud|audioboom|castos|blubrry|podomatic|rss\.com|substack|youtube\.com|youtu\.be|apple\.com|iheart|stitcher|pinecast|fireside\.fm|ausha|zencastr|podtrac)", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
BADMAIL = re.compile(r"\.(png|jpe?g|gif|svg|webp)$|example|noreply|no-reply|donotreply|sentry|wixpress|@anchor|@spotify|@libsyn|@buzzsprout|@podbean|@megaphone|@simplecast|@acast|@omny|@captivate|@redcircle|@spreaker|@apple\.com|@transistor|@podcastmirror|@podtrac", re.I)
SUFFIX = ["", " podcast"]
req_count = 0

def get(url, limit=400000, timeout=25):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            return r.read(limit).decode("utf-8", "ignore")
    except Exception as e:
        return ""

def search(term, country):
    global req_count
    req_count += 1
    q = urllib.parse.urlencode({"term": term, "media": "podcast", "entity": "podcast", "limit": 200, "country": country})
    try:
        return json.loads(get("https://itunes.apple.com/search?" + q, 3_000_000) or "{}").get("results", [])
    except Exception:
        return []

def tag(xml, name):
    m = re.search(r"<" + name + r"[^>]*>(.*?)</" + name + ">", xml, re.S | re.I)
    if not m: return ""
    v = re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1))
    return html.unescape(re.sub(r"<[^>]+>", " ", v)).strip()

def feed_info(show):
    xml = get(show.get("feedUrl", ""), 250000)
    head = xml.split("<item", 1)[0]
    desc = tag(head, "description") or tag(head, "itunes:summary")
    owner = re.search(r"<itunes:owner>(.*?)</itunes:owner>", head, re.S | re.I)
    owner_xml = owner.group(1) if owner else ""
    emails = []
    for src in (tag(owner_xml, "itunes:email"), tag(head, "managingEditor"), tag(head, "webMaster"), head):
        for e in EMAIL.findall(src or ""):
            e = e.strip(".").lower()
            if not BADMAIL.search(e) and e not in emails: emails.append(e)
        if emails: break
    link = tag(head, "link")
    m = re.search(r"<link[^>]*>(https?://[^<\s]+)</link>", head, re.I)
    link = (m.group(1) if m else link).strip()
    if not link.startswith("http") or HOSTS.search(link): link = ""
    return {"desc": re.sub(r"\s+", " ", desc)[:300], "emails": emails[:3], "website": link, "owner": tag(owner_xml, "itunes:name")}

def main():
    cols = [[(n, q) for q in qs] for n, qs in NICHES.items()]
    base = [c[i] for i in range(max(map(len, cols))) for c in cols if i < len(c)]
    combos = [(n, q + s, c) for c in COUNTRIES for s in SUFFIX for n, q in base]
    start = OFFSET if OFFSET >= 0 else (datetime.date.today().toordinal() * MAX_REQ) % len(combos)
    jobs = (combos[start:] + combos[:start])[:MAX_REQ]
    shows = {}
    for n, q, c in jobs:
        for s in search(q, c):
            if not s.get("feedUrl"): continue
            shows.setdefault(s["feedUrl"], (n, s, c))
        time.sleep(3.2)   # stay under Apple's ~20 requests a minute
    print(f"Searches done: {req_count} requests, {len(shows)} shows", flush=True)
    cutoff = (datetime.date.today() - datetime.timedelta(days=365)).isoformat()
    cand = []
    for fu, (n, s, c) in shows.items():
        if (s.get("releaseDate") or "")[:10] < cutoff: continue   # skip dead shows
        txt = (s.get("collectionName", "") + " " + s.get("artistName", ""))
        if NEG.search(txt): continue
        cand.append((n, s, c))
    with ThreadPoolExecutor(8) as ex:
        infos = list(ex.map(lambda t: feed_info(t[1]), cand))
    rows, seen = [], set()
    for (n, s, c), inf in zip(cand, infos):
        txt = s.get("collectionName", "") + " " + s.get("artistName", "") + " " + inf["desc"]
        if not FIT.search(txt) or NEG.search(inf["desc"][:200]): continue
        if not (inf["emails"] or inf["website"]): continue
        key = (inf["website"] or inf["emails"][0]).lower()
        if key in seen: continue
        seen.add(key)
        host = inf["owner"] or s.get("artistName", "")
        rows.append({"name": host or s.get("collectionName", ""), "niche": "coaches_consultants", "category": n,
                     "country": c, "region": "", "city": "", "address": "", "website": inf["website"],
                     "osm_phone": "", "instagram": "", "facebook": "", "emails": "; ".join(inf["emails"]),
                     "phones": "", "followers": "", "source_url": s.get("collectionViewUrl", ""),
                     "podcast": s.get("collectionName", "")})
    with open("podcasts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0].keys()) if rows else ["name"]); w.writeheader(); w.writerows(rows)
    for r in rows[:12]:   # names only, no emails: logs on a public repo are public
        print("  sample:", r["name"][:40], "|", r["category"], "| email" if r["emails"] else "| no email", "| site" if r["website"] else "| no site")
    print(f"RESULT requests={req_count} shows={len(shows)} active_candidates={len(cand)} kept={len(rows)} with_email={sum(1 for r in rows if r['emails'])} with_website={sum(1 for r in rows if r['website'])}")

if __name__ == "__main__":
    main()
