#!/usr/bin/env python3
"""Find online coaches/consultants in the open Common Crawl archive and
extract the contact details they publish on their own pages.

Usage: python crawler/coaches.py --pages 2 --limit 1500 --out coaches.csv
Only reads Common Crawl (open data). Never touches Instagram or any search API.
"""
import argparse, csv, gzip, html, json, random, re, sys, time
import urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "PitchOwnerBot/1.0 (+https://pitchowner.com)"
CDX = "https://index.commoncrawl.org/{crawl}-index"
DATA = "https://data.commoncrawl.org/"

# Link-in-bio pages where coaches publish their contact details. All use
# simple /username paths, so we sample by name prefix (small, fast index queries).
SITES = ["linktr.ee", "beacons.ai", "stan.store", "bio.site", "solo.to", "taplink.cc",
         "linkin.bio", "hoo.be"]

KEYWORD = re.compile(r"\b(coach(?:es|ing)?|consult(?:ant|ants|ing)?|mentor(?:ing|ship)?)\b", re.I)
NICHES = [
    ("fitness", r"fitness|weight ?loss|personal train|workout|strength|bodybuilding|gym|yoga|pilates"),
    ("ecommerce", r"e-?commerce|dropship|amazon fba|shopify|print on demand"),
    ("business", r"business|entrepreneur|agency|startup|marketing|sales|scal(?:e|ing)|revenue|high ticket"),
    ("life_mindset", r"life coach|mindset|confidence|habit|productiv|spiritual|manifest|healing"),
    ("relationships", r"relationship|dating|marriage|love|couples"),
    ("health_nutrition", r"nutrition|health|wellness|gut|hormone|diet|holistic"),
    ("career", r"career|resume|interview|job search|leadership|executive"),
    ("finance_realestate", r"real estate|invest|trading|crypto|wealth|financial|money"),
    ("creator_social", r"content creator|social media|instagram growth|youtube|influencer|personal brand"),
]
SOCIAL_SKIP = {"p", "reel", "reels", "explore", "accounts", "stories", "tv", "direct", "about", "legal"}
BAD_EMAIL = re.compile(r"(\.(png|jpe?g|gif|svg|webp|css|js)$|^(no-?reply|noreply|donotreply|sentry|support@linktr)|@(example|sentry|wixpress|linktr\.ee|beacons\.ai|stan\.store|kajabi|thinkific|teachable|podia|carrd|domain|email|yourdomain|your-domain)\b)", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
IG = re.compile(r"instagram\.com/([A-Za-z0-9._]{2,30})", re.I)
FB = re.compile(r"facebook\.com/([A-Za-z0-9.\-]{3,60})", re.I)
HREF = re.compile(r"https?://[^\s\"'<>\\)]+", re.I)
SOCIAL_HOSTS = ("instagram.com", "facebook.com", "twitter.com", "x.com", "tiktok.com", "youtube.com",
                "youtu.be", "linkedin.com", "wa.me", "t.me", "pinterest.com", "spotify.com", "apple.com",
                "google.com", "w3.org", "schema.org", "cloudflare", "googletagmanager.com", "gstatic.com",
                "fonts.", "cdn.", "linktr.ee", "beacons.ai", "stan.store", "carrd.co", "mykajabi.com")


def get(url, headers=None, tries=4, timeout=60):
    h = {"User-Agent": UA}
    h.update(headers or {})
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            print(f"  HTTP {e.code} for {url[:150]} -> {e.read()[:200]!r}", file=sys.stderr, flush=True)
            if e.code in (400, 403, 404):
                return None
        except Exception as e:
            print(f"  ERR {type(e).__name__}: {e} for {url[:150]}", file=sys.stderr, flush=True)
        time.sleep(2 ** i + random.random())
    return None


def latest_crawl():
    raw = get("https://index.commoncrawl.org/collinfo.json")
    return json.loads(raw)[0]["id"]


def cdx_records(crawl, site, prefixes, limit):
    base = CDX.format(crawl=crawl)
    letters, chars = "abcdefghijklmnopqrstuvwxyz", "abcdefghijklmnopqrstuvwxyz0123456789"
    out, seen_pref = [], set()
    for _ in range(prefixes):
        pref = f"{site}/" + random.choice(letters) + random.choice(chars)
        if pref in seen_pref:
            continue
        seen_pref.add(pref)
        qs = urllib.parse.urlencode({"url": pref, "matchType": "prefix", "output": "json", "limit": limit})
        raw = get(f"{base}?{qs}", tries=2)
        if not raw:
            continue
        for line in raw.decode("utf-8", "ignore").splitlines():
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("status") == "200" and "html" in rec.get("mime", ""):
                out.append(rec)
    print(f"  [{site}] {len(seen_pref)} prefixes, {len(out)} pages")
    return out


def fetch_html(rec):
    off, ln = int(rec["offset"]), int(rec["length"])
    raw = get(DATA + rec["filename"], {"Range": f"bytes={off}-{off + ln - 1}"})
    if not raw:
        return None
    try:
        data = gzip.decompress(raw)
        parts = data.split(b"\r\n\r\n", 2)
        return parts[2].decode("utf-8", "ignore") if len(parts) == 3 else None
    except Exception:
        return None


def clean_name(title, url):
    t = html.unescape(title or "").strip()
    t = re.split(r"\s+[|\-–—·]\s+(linktree|beacons|stan|taplink|carrd|kajabi).*$", t, flags=re.I)[0].strip()
    if not t:
        t = urllib.parse.urlparse(url).path.strip("/").split("/")[0] or urllib.parse.urlparse(url).netloc
    return t[:120]


def parse(page, url):
    title = (re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S) or [None, ""])[1]
    metas = " ".join(re.findall(r'<meta[^>]+(?:description|og:description|og:title)[^>]*content="([^"]*)"', page, re.I))
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page, flags=re.I | re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " ", body))
    jsons = " ".join(re.findall(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', page, re.I | re.S))[:4000]
    blob = f"{title} {metas} {text[:3000]} {jsons}"
    if not KEYWORD.search(blob):
        return None
    allhtml = html.unescape(page.replace("\\u0040", "@").replace("\\u002F", "/").replace("\\/", "/"))
    emails = []
    for e in EMAIL.findall(allhtml):
        e = e.strip(".").lower()
        if not BAD_EMAIL.search(e) and e not in emails:
            emails.append(e)
    ig = next((h for h in IG.findall(allhtml) if h.lower() not in SOCIAL_SKIP), "")
    fb = next((h for h in FB.findall(allhtml) if h.lower() not in {"sharer", "tr", "plugins", "dialog"}), "")
    host = urllib.parse.urlparse(url).netloc.lower()
    site = ""
    for u in HREF.findall(allhtml):
        h = urllib.parse.urlparse(u).netloc.lower()
        if h and h != host and not any(s in h for s in SOCIAL_HOSTS) and "." in h:
            site = u.rstrip(".,;")
            break
    low = (title + " " + metas + " " + text[:3000]).lower()
    cats = [n for n, rx in NICHES if re.search(rx, low)]
    return {
        "name": clean_name(title, url), "niche": "coaches_consultants",
        "category": ",".join(cats[:3]) or "general_coach", "country": "", "region": "", "city": "",
        "address": "", "website": site or url, "osm_phone": "",
        "instagram": f"https://instagram.com/{ig}" if ig else "",
        "facebook": f"https://facebook.com/{fb}" if fb else "",
        "emails": "; ".join(emails[:3]), "phones": "", "source_url": url,
    }


def work(rec):
    page = fetch_html(rec)
    return parse(page, rec["url"]) if page else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=2, help="random name prefixes per site")
    ap.add_argument("--limit", type=int, default=1500, help="records per index page")
    ap.add_argument("--max", type=int, default=0, help="max pages to read (0 = 1500 test size, -1 = no cap)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default="coaches.csv")
    a = ap.parse_args()

    crawl = latest_crawl()
    print("Crawl:", crawl)
    recs = []
    for d in SITES:
        recs += cdx_records(crawl, d, a.pages, a.limit)
    random.shuffle(recs)
    cap = 1500 if a.max == 0 else a.max  # 0 = small test size, -1 = no cap
    if cap > 0:
        recs = recs[:cap]
    print("Pages to read:", len(recs))

    rows, seen, done = [], set(), 0
    with ThreadPoolExecutor(a.workers) as ex:
        for r in ex.map(work, recs):
            done += 1
            if done % 500 == 0:
                print(f"  read {done}/{len(recs)}, coaches so far {len(rows)}", flush=True)
            if not r or not (r["emails"] or r["instagram"]):
                continue
            key = r["emails"].split(";")[0] or r["instagram"]
            if key in seen:
                continue
            seen.add(key)
            rows.append(r)

    cols = ["name", "niche", "category", "country", "region", "city", "address", "website",
            "osm_phone", "instagram", "facebook", "emails", "phones", "source_url"]
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)
    with_email = sum(1 for r in rows if r["emails"])
    print(f"DONE pages={len(recs)} coaches={len(rows)} with_email={with_email} with_instagram={sum(1 for r in rows if r['instagram'])}")


if __name__ == "__main__":
    main()
