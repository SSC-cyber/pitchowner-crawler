#!/usr/bin/env python3
"""Send crawled businesses (merged all.db) to PitchOwner's import-businesses link.
Env: BIZ_IMPORT_URL, IMPORT_TOKEN. Usage: push_businesses.py merged/all.db [--probe]"""
import functools, json, os, re, sqlite3, sys, urllib.error, urllib.request
print = functools.partial(print, flush=True)
URL = os.environ.get("BIZ_IMPORT_URL", "").strip()
TOKEN = os.environ.get("IMPORT_TOKEN", "").strip()
if not URL or not TOKEN:
    print("BIZ_IMPORT_URL / IMPORT_TOKEN not set"); sys.exit(1)

def post(payload):
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), method="POST",
          headers={"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, r.read()[:300].decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300].decode("utf-8", "ignore")

if "--probe" in sys.argv:
    code, body = post({"businesses": []})
    print("PROBE", code, body); sys.exit(0 if code < 300 else 1)

def clean_email(e):
    e = re.sub(r"^(%20|\s)+", "", (e or "")).strip().lower()
    return e if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", e) else None

db = sqlite3.connect(sys.argv[1]); db.row_factory = sqlite3.Row
rows = []
for b in db.execute("select * from businesses where removed=0"):
    emails, phones = [], []
    for c in db.execute("select type,value,verification_status from contacts where business_id=?", (b["id"],)):
        if c["type"] == "email" and c["verification_status"] != "invalid":
            e = clean_email(c["value"])
            if e and e not in emails: emails.append(e)
        elif c["type"] == "phone" and c["value"] not in phones:
            phones.append(c["value"])
    if b["phone"] and b["phone"] not in phones: phones.insert(0, b["phone"])
    if not (b["website"] or emails or phones): continue
    keys = b.keys()
    rows.append({"name": b["name"], "niche": b["niche"], "category": b["category"], "country": b["country"],
                 "region": b["region"], "city": b["city"], "address": b["address"], "website": b["website"],
                 "emails": emails[:5], "phones": phones[:3], "instagram": b["instagram"], "facebook": b["facebook"],
                 "source_url": b["website"] or (f"https://www.openstreetmap.org/{b['osm_id']}" if "osm_id" in keys else None)})
print(f"{len(rows)} businesses to send")
tot = {"inserted": 0, "updated": 0, "skipped": 0}
for i in range(0, len(rows), 200):
    code, body = post({"businesses": rows[i:i+200]})
    print(f" batch {i//200+1}: HTTP {code} {body}")
    if code >= 300: sys.exit(1)
    try:
        for k, v in json.loads(body).items():
            if k in tot: tot[k] += v
    except Exception: pass
print("RESULT", tot)
