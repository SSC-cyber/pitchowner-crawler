#!/usr/bin/env python3
"""Collect every Instagram handle we already looked up (kept or rejected) from the results branch CSVs,
so the harvester never spends an API call on the same account twice."""
import csv, glob, sys
out = set()
for f in glob.glob(sys.argv[1] + "/*.csv"):
    try:
        for r in csv.DictReader(open(f, encoding="utf-8")):
            h = (r.get("instagram_handle") or "").strip().lower().lstrip("@")
            if h: out.add(h)
    except Exception as e:
        print("skip", f, e)
open(sys.argv[2], "w").write("\n".join(sorted(out)))
print("known handles:", len(out))
