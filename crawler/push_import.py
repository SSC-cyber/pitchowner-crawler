#!/usr/bin/env python3
"""Send harvested creators to the PitchOwner (Lovable) import function.
Needs IMPORT_URL and IMPORT_TOKEN env vars. Usage: push_import.py file.csv [file2.csv]"""
import csv, json, os, sys, urllib.request
URL, TOKEN = os.environ.get("IMPORT_URL", "").strip(), os.environ.get("IMPORT_TOKEN", "").strip()
if not URL or not TOKEN:
    print("IMPORT_URL / IMPORT_TOKEN not set, skipping push"); sys.exit(0)
def num(v):
    try: return int(float(v))
    except Exception: return None
rows = []
for path in sys.argv[1:]:
    if not os.path.exists(path): continue
    for r in csv.DictReader(open(path, encoding="utf-8")):
        rows.append({"name": r.get("name"), "instagram_handle": r.get("instagram_handle") or None,
                     "followers": num(r.get("followers")), "youtube": r.get("youtube") or None,
                     "youtube_subscribers": num(r.get("youtube_subscribers")), "category": r.get("category"),
                     "country": r.get("country") or None, "bio": r.get("bio"), "website": r.get("website") or None,
                     "verified": str(r.get("verified")).lower() == "true"})
sent = 0
for i in range(0, len(rows), 200):
    req = urllib.request.Request(URL, data=json.dumps({"creators": rows[i:i+200]}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN})
    with urllib.request.urlopen(req, timeout=120) as r:
        print(" batch", i // 200 + 1, r.status, r.read()[:200]); sent += len(rows[i:i+200])
print(f"PUSHED {sent} creators")
