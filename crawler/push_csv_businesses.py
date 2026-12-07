#!/usr/bin/env python3
"""Send a business-format CSV (e.g. podcasts.csv) to import-businesses.
Env: BIZ_IMPORT_URL, IMPORT_TOKEN. Usage: push_csv_businesses.py file.csv"""
import csv, json, os, re, sys, urllib.error, urllib.request
URL, TOKEN = os.environ.get("BIZ_IMPORT_URL", "").strip(), os.environ.get("IMPORT_TOKEN", "").strip()
if not URL or not TOKEN: print("BIZ_IMPORT_URL / IMPORT_TOKEN not set"); sys.exit(1)
rows = []
for r in csv.DictReader(open(sys.argv[1], encoding="utf-8")):
    emails = [e.strip() for e in (r.get("emails") or "").split(";") if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", e.strip())]
    if not (r.get("website") or emails): continue
    rows.append({"name": r["name"], "niche": r.get("niche") or "coaches_consultants", "category": r.get("category"),
                 "country": r.get("country"), "region": "", "city": "", "address": "", "website": r.get("website") or None,
                 "emails": emails, "phones": [], "instagram": None, "facebook": None, "source_url": r.get("source_url") or r.get("website")})
print(len(rows), "to send")
tot = {"inserted": 0, "updated": 0, "skipped": 0}
for i in range(0, len(rows), 200):
    req = urllib.request.Request(URL, data=json.dumps({"businesses": rows[i:i+200]}).encode(), method="POST",
          headers={"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp: body = resp.read().decode()
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read()[:300]); sys.exit(1)
    print(" batch", i // 200 + 1, body[:200])
    try:
        for k, v in json.loads(body).items():
            if k in tot: tot[k] += v
    except Exception: pass
print("PUSHED", tot)
