#!/usr/bin/env python3
"""One-city test. Example:

    pip install -r requirements.txt
    python run_city.py --city Austin --state Texas --niches all --limit 150

Stages: 1 import, 2 crawl, 3 extract, 4 classify, 5 verify, 6 publish, 7 report.
Each stage is re-runnable: the SQLite file keeps what was already done.
"""
import argparse
import glob
import json
import os
import sys
from datetime import datetime, timezone

from pitchowner import osm, sitecrawl, extract, verify, store, report


def load_niches(selected):
    niches = {}
    for path in sorted(glob.glob(os.path.join(os.path.dirname(__file__), "niches", "*.json"))):
        n = json.load(open(path))
        niches[n["key"]] = n
    if selected != ["all"]:
        niches = {k: v for k, v in niches.items() if k in selected}
    return niches


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", required=True)
    ap.add_argument("--state", default=None)
    ap.add_argument("--country", default="US", help="two-letter code: US, GB, CA, AU")
    ap.add_argument("--niches", nargs="+", default=["all"])
    ap.add_argument("--limit", type=int, default=150, help="max websites to crawl per niche")
    ap.add_argument("--db", default="pitchowner.db")
    ap.add_argument("--skip-import", action="store_true")
    args = ap.parse_args()

    db = store.connect(args.db)
    niches = load_niches(args.niches)
    fetcher = sitecrawl.Fetcher()
    paid = verify.PaidVerifier()
    ran = []

    for key, niche in niches.items():
        if niche.get("needs_other_source"):
            print(f"[{key}] skipped: {niche['other_source_note']}")
            continue
        started = datetime.now(timezone.utc).isoformat()
        ran.append(key)

        # 1. import
        if not args.skip_import:
            try:
                rows = osm.import_businesses(args.city, args.state, niche, args.country)
            except Exception as e:  # one busy map server must not kill the other niches
                print(f"[{key}] import failed: {e}")
                continue
            for r in rows:
                store.upsert_business(db, r)
                if r.get("osm_email"):  # an email published in OSM is a public contact too
                    bid = db.execute("select id from businesses where osm_id=?", (r["osm_id"],)).fetchone()["id"]
                    store.add_contact(db, bid, "email", r["osm_email"].lower(), "info", r["source_url"])
            db.commit()
            print(f"[{key}] imported {len(rows)} businesses")

        # 2-4. crawl, extract, classify
        todo = db.execute(
            "select * from businesses where niche=? and website is not null and crawled=0 and removed=0 limit ?",
            (key, args.limit)).fetchall()
        for i, b in enumerate(todo, 1):
            pages = sitecrawl.crawl_site(fetcher, b["website"])
            data = extract.extract_from_pages(pages, b["domain"])
            for addr, label, url in extract.clean_and_label(data["emails"]):
                store.add_contact(db, b["id"], "email", addr, label, url)
            for phone, url in data["phones"].items():
                store.add_contact(db, b["id"], "phone", phone, None, url)
            for person, url in data["people"].items():
                store.add_contact(db, b["id"], "name_title", person, None, url)
            store.set_socials(db, b["id"], data["socials"])
            db.execute("update businesses set crawled=1, last_checked_at=? where id=?", (store.now(), b["id"]))
            if i % 10 == 0:
                db.commit()
                print(f"[{key}] crawled {i}/{len(todo)}")
        db.commit()

        # 5. verify
        pending = [dict(r) for r in db.execute(
            """select c.id, c.value from contacts c join businesses b on b.id=c.business_id
               where b.niche=? and c.type='email' and c.verified_at is null and c.verification_status='unchecked'""", (key,))]
        verify.verify_all(pending, paid)
        for c in pending:
            db.execute("update contacts set verification_status=?, verified_at=? where id=?",
                       (c["verification_status"], c["verified_at"], c["id"]))

        # 6. publish bookkeeping
        biz = db.execute("select count(*) from businesses where niche=?", (key,)).fetchone()[0]
        sites = db.execute("select count(*) from businesses where niche=? and website is not null", (key,)).fetchone()[0]
        em = db.execute("""select count(*) from contacts c join businesses b on b.id=c.business_id
                           where b.niche=? and c.type='email'""", (key,)).fetchone()[0]
        db.execute("insert into crawl_runs (source,niche,city,started_at,finished_at,businesses_found,websites_found,emails_found) "
                   "values ('OpenStreetMap',?,?,?,?,?,?,?)",
                   (key, args.city, started, datetime.now(timezone.utc).isoformat(), biz, sites, em))
        db.commit()

    store.apply_removals(db)
    # 7. report
    report.one_city_report(db, args.city, ran)


if __name__ == "__main__":
    sys.exit(main())
