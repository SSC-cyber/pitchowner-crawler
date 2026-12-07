#!/usr/bin/env python3
"""Merge many per-city SQLite files into one all.db plus leads.csv.

    python merge_dbs.py out_dir city1.db city2.db ...
"""
import csv, os, sqlite3, sys
from pitchowner import store

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
dst_path = os.path.join(out, "all.db")
if os.path.exists(dst_path):
    os.remove(dst_path)
dst = store.connect(dst_path)
cols = [r[1] for r in dst.execute("pragma table_info(businesses)") if r[1] != "id"]
for path in sys.argv[2:]:
    src = sqlite3.connect(path)
    src.row_factory = sqlite3.Row
    n = 0
    for b in src.execute("select * from businesses where removed=0"):
        vals = [b[c] for c in cols]
        dst.execute(f"insert or ignore into businesses ({','.join(cols)}) values ({','.join('?'*len(cols))})", vals)
        new_id = dst.execute("select id from businesses where osm_id=?", (b["osm_id"],)).fetchone()[0]
        for c in src.execute("select * from contacts where business_id=?", (b["id"],)):
            dst.execute("""insert or ignore into contacts (business_id,type,value,label,found_on_url,found_at,verification_status,verified_at)
                           values (?,?,?,?,?,?,?,?)""",
                        (new_id, c["type"], c["value"], c["label"], c["found_on_url"], c["found_at"],
                         c["verification_status"], c["verified_at"]))
        n += 1
    print(f"{os.path.basename(path)}: {n} businesses")
dst.commit()
rows = dst.execute("""select b.name,b.niche,b.category,b.country,b.region,b.city,b.address,b.website,b.phone,
    b.instagram,b.facebook,
    (select group_concat(value,'; ') from contacts where business_id=b.id and type='email' and verification_status!='invalid') as emails,
    (select group_concat(value,'; ') from contacts where business_id=b.id and type='name_title') as people
    from businesses b where b.removed=0""").fetchall()
with open(os.path.join(out, "leads.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["name","niche","category","country","region","city","address","website","phone","instagram","facebook","emails","people"])
    w.writerows(rows)
print("TOTAL businesses:", len(rows), "| with email:", sum(1 for r in rows if r[11]))
