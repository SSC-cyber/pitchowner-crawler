#!/usr/bin/env python3
"""Free route: YouTube Data API v3 (official, free 10,000 units/day).
search.list (100 units, up to 50 channels) -> channels.list (1 unit per 50 channels)
-> pull the Instagram handle coaches put in their channel description."""
import csv, json, os, re, sys, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
from ig_harvest import NICHES, FIT

KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
BUDGET = int(os.environ.get("UNITS", "9500"))
PAGES = int(os.environ.get("PAGES_PER_KEYWORD", "1"))
MIN_SUBS = int(os.environ.get("MIN_SUBS", "1000"))
MAX_SUBS = int(os.environ.get("MAX_SUBS", "250000"))
MODIFIERS = ["", " UK", " USA", " Canada", " Australia", " Dubai", " for women", " for men",
             " South Africa", " Nigeria", " India", " Philippines", " beginners", " 2026"]
API = "https://www.googleapis.com/youtube/v3/"
IG = re.compile(r"(?:instagram\.com/|instagr\.am/)([A-Za-z0-9._]{2,30})|(?:\b(?:IG|Insta(?:gram)?)\s*[:\-–]?\s*@)([A-Za-z0-9._]{2,30})", re.I)
NEG = re.compile(r"\b(vocal|singing|snooker|pool|chess|football|soccer|basketball|tennis|golf|cricket|baseball|hockey|volleyball|swim|driving|car coach|bus|guitar|piano|drum|dance|choir|gymnastics|wrestling|boxing coach|esports|gaming|kids|school|tuition|exam|neet|jee|upsc|ielts|toefl|news|reports|church|sermon)\b", re.I)
SKIP = {"p", "reel", "reels", "explore", "accounts", "stories", "tv", "direct"}
units = 0

def get(path, params, cost):
    global units
    if units + cost > BUDGET: return None
    units += cost
    params["key"] = KEY
    try:
        with urllib.request.urlopen(API + path + "?" + urllib.parse.urlencode(params), timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code}: {e.read()[:200]!r}", flush=True)
        if e.code in (400, 403): sys.exit(1)
    return None

def main():
    if not KEY: print("YOUTUBE_API_KEY secret is missing"); sys.exit(1)
    chans = {}
    cols = [[(n, q) for q in qs] for n, qs in NICHES.items()]
    base = [c[i] for i in range(max(map(len, cols))) for c in cols if i < len(c)]
    allq = [(n, q + m) for m in MODIFIERS for n, q in base]
    # rotate through keyword+modifier combos day by day so each daily run finds new channels
    import datetime
    per_day = max(1, BUDGET // 101)
    start = (datetime.date.today().toordinal() * per_day) % len(allq)
    jobs = (allq[start:] + allq[:start])[:per_day]
    for niche, q in jobs:
        tok = None
        for _ in range(PAGES):
            p = {"part": "snippet", "type": "channel", "q": q, "maxResults": 50}
            if tok: p["pageToken"] = tok
            d = get("search", p, 100)
            if not d: break
            for it in d.get("items", []):
                cid = it["snippet"]["channelId"]
                chans.setdefault(cid, niche)
            tok = d.get("nextPageToken")
            if not tok: break
        if units + 100 > BUDGET: break
    print(f"Searches done: {len(chans)} channels, units={units}", flush=True)

    rows, ids = [], list(chans)
    for i in range(0, len(ids), 50):
        d = get("channels", {"part": "snippet,statistics", "id": ",".join(ids[i:i+50]), "maxResults": 50}, 1)
        for c in (d or {}).get("items", []):
            sn, st = c["snippet"], c.get("statistics", {})
            desc = sn.get("description", "")
            subs = int(st.get("subscriberCount", 0) or 0)
            m = [a or b for a, b in IG.findall(desc)]
            ig = next((h.rstrip(".") for h in m if h.lower() not in SKIP), "")
            if subs < MIN_SUBS or subs > MAX_SUBS or not FIT.search(sn.get("title", "") + " " + desc): continue
            if NEG.search(sn.get("title", "") + " " + desc[:300]): continue
            rows.append({"name": sn.get("title", ""), "instagram_handle": ig,
                         "instagram": f"https://instagram.com/{ig}" if ig else "",
                         "youtube": f"https://youtube.com/channel/{c['id']}", "youtube_subscribers": subs,
                         "category": chans[c["id"]], "country": sn.get("country", ""),
                         "bio": re.sub(r"\S+@\S+\.\S+|\+?\d[\d\s().-]{7,}\d", "", desc.replace("\n", " "))[:300]})
    rows.sort(key=lambda r: (r["category"], -r["youtube_subscribers"]))
    with open("yt_coaches.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0].keys()) if rows else ["name"]); w.writeheader(); w.writerows(rows)
    with_ig = sum(1 for r in rows if r["instagram_handle"])
    by = {}
    for r in rows: by[r["category"]] = by.get(r["category"], 0) + 1
    print(f"RESULT channels={len(chans)} coaches={len(rows)} with_instagram={with_ig} units={units} by_niche={by}")

if __name__ == "__main__":
    main()
