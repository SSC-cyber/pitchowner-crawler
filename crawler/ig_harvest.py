#!/usr/bin/env python3
"""Harvest Instagram coach/creator profiles for PitchOwner (no emails/phones).
Search niche keywords (+ optional related-profiles snowball), look up each profile,
keep public accounts within a follower range whose bio fits the niche."""
import csv, json, os, re, sys, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

HOST = "instagram-looter2.p.rapidapi.com"
KEY = os.environ.get("RAPIDAPI_KEY", "").strip()
MAX_CALLS = int(os.environ.get("MAX_CALLS", "300"))
MIN_F = int(os.environ.get("MIN_FOLLOWERS", "1000"))
MAX_F = int(os.environ.get("MAX_FOLLOWERS", "250000"))
RELATED = os.environ.get("RELATED_PATH", "").strip()   # e.g. /related-profiles?id={id}
WORKERS = int(os.environ.get("WORKERS", "4"))
SEARCH_OFFSET = int(os.environ.get("SEARCH_OFFSET", "0") or 0)  # skip the first N keyword combos (already searched)
MAX_SEARCHES = int(os.environ.get("MAX_SEARCHES", "0") or 0)  # 0 = all keyword+modifier combos
MODIFIERS = ["", " uk", " usa", " canada", " australia", " dubai", " for women", " for men",
             " online", " mentor", " program", " academy", " 1:1", " results",
             # round 2 (new keywords, appended so SEARCH_OFFSET=1456 starts here)
             " ireland", " new zealand", " south africa", " nigeria", " india", " singapore", " london",
             " new york", " florida", " texas", " los angeles", " beginners", " certified", " expert",
             " founder", " transformation", " free training", " masterclass"]

NICHES = {
  "ecommerce": ["ecom coach", "ecommerce mentor", "dropshipping coach", "shopify coach", "amazon fba coach",
                "tiktok shop coach", "ecom mentor", "print on demand coach", "ecom student results"],
  "fitness": ["online fitness coach", "fat loss coach", "online personal trainer", "body transformation coach",
              "nutrition coach", "hybrid coach", "strength coach online", "womens fitness coach"],
  "make_money_online": ["make money online", "digital products coach", "side hustle coach", "affiliate marketing coach",
                        "online income mentor", "passive income coach", "digital marketing mentor", "ai side hustle"],
  "finance_crypto": ["crypto mentor", "trading coach", "forex mentor", "options trading coach", "wealth coach",
                     "financial freedom coach", "investing mentor", "day trading coach"],
  "business_agency": ["business coach", "agency owner", "smma coach", "agency growth coach", "scaling coach",
                      "high ticket coach", "consultant for coaches", "client acquisition coach", "business mentor"],
  "sales": ["high ticket closer", "sales coach", "remote closing coach", "appointment setting coach", "sales mentor"],
  "real_estate": ["real estate coach", "airbnb coach", "real estate investing mentor", "wholesaling coach"],
  "content_personal_brand": ["personal brand coach", "content creator coach", "instagram growth coach",
                             "youtube coach", "linkedin coach", "copywriting coach"],
  "mindset_life": ["mindset coach", "life coach", "confidence coach", "high performance coach", "manifestation coach"],
  "relationships_dating": ["relationship coach", "dating coach", "marriage coach", "dating coach for men", "love coach"],
  "health_nutrition": ["nutrition coach", "gut health coach", "hormone health coach", "holistic health coach", "weight loss coach for women"],
  "marketing_ads": ["facebook ads coach", "seo consultant", "email marketing coach", "funnel builder coach", "lead generation coach"],
  "career_leadership": ["career coach", "leadership coach", "executive coach", "interview coach", "job search coach"],
  "ai_tech": ["ai automation agency", "ai consultant", "no code coach", "coding mentor", "ai business coach"],
  "spirituality_wellness": ["spiritual coach", "yoga teacher online", "breathwork coach", "meditation coach", "energy healer coach"],
  "parenting_family": ["parenting coach", "mom coach", "family coach", "mompreneur coach"],
  "creative_music": ["music business coach", "photography business coach", "artist coach", "voice coach"],
  "speaking_productivity": ["public speaking coach", "productivity coach", "time management coach", "communication coach"],
}
FIT = re.compile(r"coach|mentor|consult|course|program|academy|student|client|1:1|1-1|dm\b|apply|"
                 r"agency|founder|ceo|entrepreneur|helping|i help|scale|trader|closer|trainer|ecom|"
                 r"shopify|dropship|amazon|crypto|forex|wealth|real estate|brand|creator", re.I)
EMAIL_OR_PHONE = re.compile(r"\S+@\S+\.\S+|\+?\d[\d\s().-]{7,}\d")

lock = threading.Lock()
calls = 0
errors = {}
stop = False

KNOWN = set()
if os.environ.get("KNOWN_PATH") and os.path.exists(os.environ["KNOWN_PATH"]):
    KNOWN = set(x.strip().lower() for x in open(os.environ["KNOWN_PATH"]) if x.strip())
    print(f"Known handles loaded (will skip, saves calls): {len(KNOWN)}", flush=True)

def call(path):
    global calls, stop
    with lock:
        if stop or calls >= MAX_CALLS:
            stop = True; return None
        calls += 1
    req = urllib.request.Request("https://" + HOST + path, headers={"x-rapidapi-host": HOST, "x-rapidapi-key": KEY})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            body = e.read()[:200]
            with lock:
                errors[e.code] = errors.get(e.code, 0) + 1
                if errors[e.code] <= 3:
                    print(f"  HTTP {e.code} on {path.split('?')[0]}: {body!r}", flush=True)
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(5 * (attempt + 1)); continue
            if e.code in (401, 403):
                print(f"HTTP {e.code}: key or plan problem, stopping", flush=True); stop = True
            return None
        except Exception as e:
            with lock:
                errors[type(e).__name__] = errors.get(type(e).__name__, 0) + 1
                if errors[type(e).__name__] <= 3:
                    print(f"  ERR {type(e).__name__}: {e}", flush=True)
            time.sleep(2)
    return None

def search(q):
    d = call("/search?query=" + urllib.parse.quote(q)) or {}
    out = []
    for u in d.get("users") or []:
        u = u.get("user", {})
        if u.get("username") and not u.get("is_private"):
            out.append((u["username"], u.get("id") or u.get("pk_id"), u.get("full_name") or ""))
    return out

def related(uid):
    if not RELATED or not uid: return []
    d = call(RELATED.format(id=uid)) or {}
    out = {}
    def walk(o):
        if isinstance(o, dict):
            un = o.get("username")
            if isinstance(un, str) and re.fullmatch(r"[A-Za-z0-9._]{2,30}", un):
                out.setdefault(un, o.get("full_name") or "")
            for v in o.values(): walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(d)
    return list(out.items())

def profile(username):
    d = call("/web-profile?username=" + urllib.parse.quote(username)) or {}
    return ((d.get("data") or {}).get("user")) or None

def clean_bio(b):
    return EMAIL_OR_PHONE.sub("", (b or "").replace("\n", " ")).strip()[:300]

def main():
    if not KEY: print("RAPIDAPI_KEY secret is missing"); sys.exit(1)
    # health check: one search + one profile; stop early if the API is not answering
    test = call("/search?query=" + urllib.parse.quote("business coach")) or {}
    n = len(test.get("users") or [])
    print(f"Health check: search returned {n} users; keys={list(test)[:6]}", flush=True)
    if n == 0:
        print(f"API not returning results (errors so far: {errors}). Stopping to save calls."); sys.exit(1)
    queue = {}  # username -> (niche, id)
    with ThreadPoolExecutor(WORKERS) as ex:
        # round-robin across niches so a small test still covers every niche
        cols = [[(n, q) for q in qs] for n, qs in NICHES.items()]
        base = [c[i] for i in range(max(map(len, cols))) for c in cols if i < len(c)]
        jobs = [(n, q + m) for m in MODIFIERS for n, q in base]
        jobs = jobs[SEARCH_OFFSET:]
        if MAX_SEARCHES: jobs = jobs[:MAX_SEARCHES]
        ok = 0
        for k, ((n, q), res) in enumerate(zip(jobs, ex.map(lambda nq: search(nq[1]), jobs)), 1):
            if res: ok += 1
            for un, uid, fn in res:
                if un.lower() in KNOWN: continue
                queue.setdefault(un, (n, uid, fn))
            if k % 50 == 0:
                print(f"  searches {k}/{len(jobs)}: {ok} answered, {len(queue)} handles, calls {calls}, errors {errors}", flush=True)
                if k >= 50 and ok < k * 0.2:
                    print("Most searches are failing on the API side. Stopping to save calls.", flush=True)
                    stop_now = True
                    break
        else:
            stop_now = False
        if stop_now:
            save({}); print(f"ERRORS {errors}"); sys.exit(1)
    print(f"Search done: {len(queue)} handles from {len(jobs)} searches, calls={calls}", flush=True)

    kept, seen, done = {}, set(), 0
    fetched = [0]
    rejected, others = {}, []
    def handle(item):
        un, (niche, uid, _fn) = item
        u = profile(un)
        if u is None: return None
        with lock: fetched[0] += 1
        if u.get("is_private"): return None
        f = (u.get("edge_followed_by") or {}).get("count") or 0
        bio = u.get("biography") or ""
        name = u.get("full_name") or un
        reason = ""
        if f < MIN_F: reason = "under_min_followers"
        elif f > MAX_F: reason = "over_max_followers"
        elif not FIT.search(bio + " " + name + " " + (u.get("category_name") or "")): reason = "bio_not_coach"
        row = {"name": name, "instagram_handle": un, "instagram": f"https://instagram.com/{un}",
                "followers": f, "niche": "coaches_consultants", "category": niche,
                "ig_category": u.get("category_name") or u.get("business_category_name") or "",
                "bio": clean_bio(bio), "website": u.get("external_url") or "",
                "verified": bool(u.get("is_verified")), "id": u.get("id") or uid,
                "source_url": f"https://instagram.com/{un}"}
        row["reason"] = reason
        return row

    rounds = 0
    while queue and not stop and rounds < 4:
        rounds += 1
        groups = {}
        for k, v in queue.items():
            if k not in seen: groups.setdefault(v[0], []).append((k, v))
        gl = list(groups.values())
        batch = [g[i] for i in range(max(map(len, gl), default=0)) for g in gl if i < len(g)]
        batch.sort(key=lambda kv: 0 if FIT.search((kv[1][2] or "") + " " + kv[0]) else 1)  # likely coaches first
        queue = {}
        for k, _ in batch: seen.add(k)
        with ThreadPoolExecutor(WORKERS) as ex:
            for r in ex.map(handle, batch):
                done += 1
                if r and r["reason"]:
                    rejected[r["reason"]] = rejected.get(r["reason"], 0) + 1
                    others.append(r)
                elif r: kept[r["instagram_handle"]] = r
                if done % 250 == 0:
                    print(f"  queued-processed {done}, actually fetched {fetched[0]}, kept {len(kept)}, calls {calls}", flush=True)
                    save(kept)
        if RELATED and not stop:   # snowball from accounts we kept
            seeds = [r for r in kept.values() if r["instagram_handle"] in dict(batch)]
            with ThreadPoolExecutor(WORKERS) as ex:
                for r, names in zip(seeds, ex.map(lambda r: related(r["id"]), seeds)):
                    for un, fn in names:
                        if un not in seen and un not in kept and un.lower() not in KNOWN:
                            queue.setdefault(un, (r["category"], None, fn))
            print(f"Round {rounds}: kept {len(kept)}, new related {len(queue)}, calls {calls}", flush=True)
        save(kept)
    save(kept)
    by = {}
    for r in kept.values(): by[r["category"]] = by.get(r["category"], 0) + 1
    print(f"ERRORS {errors}")
    print(f"NOT KEPT {rejected}  (saved to ig_others.csv, not sent to PitchOwner)")
    cols = ["name", "instagram_handle", "instagram", "followers", "category", "bio", "website", "verified", "reason"]
    with open("ig_others.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(others)
    print(f"RESULT kept={len(kept)} fetched={fetched[0]} unfetched={done-fetched[0]} calls={calls} by_niche={by}")

def save(kept):
    rows = sorted(kept.values(), key=lambda r: (r["category"], -r["followers"]))
    cols = ["name", "instagram_handle", "instagram", "followers", "niche", "category", "ig_category",
            "bio", "website", "verified", "source_url"]
    with open("ig_coaches.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)

if __name__ == "__main__":
    main()
