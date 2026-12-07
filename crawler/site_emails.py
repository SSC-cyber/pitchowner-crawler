#!/usr/bin/env python3
"""Read ig_test.csv, open each coach's website / link-in-bio page, pull public emails.
Writes coaches_ready.csv in the PitchOwner import format."""
import csv, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
UA = {"User-Agent": "Mozilla/5.0 (PitchOwnerBot; +https://pitchowner.com)"}
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
BAD = re.compile(r"\.(png|jpe?g|gif|svg|webp|css|js)$|example|sentry|wixpress|noreply|no-reply|@linktr|@stan\.|@beacons|domain\.com", re.I)

def fetch(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
            return r.geturl(), r.read(600000).decode("utf-8", "ignore")
    except Exception:
        return url, ""

def emails_of(html):
    html = html.replace("\\u0040", "@").replace("%40", "@").replace("[at]", "@").replace("(at)", "@")
    out = []
    for e in EMAIL.findall(html):
        e = e.strip(".").lower()
        if not BAD.search(e) and e not in out:
            out.append(e)
    return out

def work(row):
    site = (row.get("website") or "").strip()
    found = [e for e in [row.get("business_email"), row.get("bio_email")] if e]
    final = site
    if site and not found:
        final, html = fetch(site)
        found = emails_of(html)
        if not found and html:
            base = urllib.parse.urlparse(final)
            for p in ("/contact", "/contact-us", "/about"):
                _, h2 = fetch(f"{base.scheme}://{base.netloc}{p}")
                found = emails_of(h2)
                if found: break
    return {"name": row.get("name") or row["username"], "niche": "coaches_consultants",
            "category": row.get("search", ""), "country": "", "region": "", "city": "", "address": "",
            "website": final, "osm_phone": "", "instagram": f"https://instagram.com/{row['username']}",
            "facebook": "", "emails": "; ".join(found[:3]), "phones": row.get("business_phone", ""),
            "followers": row.get("followers", ""), "source_url": f"https://instagram.com/{row['username']}"}

rows = list(csv.DictReader(open(sys.argv[1] if len(sys.argv) > 1 else "ig_test.csv", encoding="utf-8")))
with ThreadPoolExecutor(8) as ex:
    out = list(ex.map(work, rows))
with open("coaches_ready.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, list(out[0].keys())); w.writeheader(); w.writerows(out)
n_site = sum(1 for r in rows if r.get("website"))
n_em = sum(1 for r in out if r["emails"])
print(f"RESULT profiles={len(out)} had_website={n_site} with_email_now={n_em}")
for r in out:
    if r["emails"]: print("  ", r["instagram"], "|", r["followers"], "|", r["emails"])
