"""Stage 1: import businesses from OpenStreetMap (Overpass API).

OSM data is ODbL-licensed: keep attribution ("(c) OpenStreetMap contributors") and
record it in docs/SOURCES.md. Be polite: one query per niche and city.
"""
import re
import time
from urllib.parse import urlparse



from . import USER_AGENT, http

OVERPASSES = ["https://overpass-api.de/api/interpreter",
              "https://overpass.kumi.systems/api/interpreter",
              "https://overpass.private.coffee/api/interpreter"]
OVERPASS = OVERPASSES[0]


def build_query(city, state, tag_filters, timeout=180, country=None):
    if state:
        area = (f'area["name"="{state}"]["boundary"="administrative"]["admin_level"="4"]->.s;\n'
                f'area["name"="{city}"]["boundary"="administrative"](area.s)->.a;')
    elif country:
        area = (f'area["ISO3166-1"="{country}"]->.c;\n'
                f'area["name"="{city}"]["boundary"="administrative"](area.c)->.a;')
    else:
        area = f'area["name"="{city}"]["boundary"="administrative"]->.a;'
    parts = []
    for f in tag_filters:
        k, v = f.split("=", 1)
        parts.append(f'nwr["{k}"="{v}"](area.a);')
    return f"[out:json][timeout:{timeout}];\n{area}\n(\n" + "\n".join(parts) + "\n);\nout center tags;"


def normalise_url(u):
    if not u:
        return None
    u = u.strip()
    if not re.match(r"^https?://", u, re.I):
        u = "https://" + u
    p = urlparse(u)
    if not p.netloc or "." not in p.netloc:
        return None
    return u


def domain_of(u):
    if not u:
        return None
    return urlparse(u).netloc.lower().removeprefix("www.")


def fetch(city, state, niche, country=None):
    q = build_query(city, state, niche["osm_tags"], country=country)
    last = "no response"
    for attempt in range(6):
        try:
            r = http.post_form(OVERPASSES[attempt % len(OVERPASSES)], {"data": q}, timeout=240)
            if r.status_code == 200:
                return r.json().get("elements", [])
            last = f"HTTP {r.status_code}"
        except http.HttpError as e:
            last = str(e)
        time.sleep(15 * (attempt + 1))  # rate limited or busy: back off, then try the next mirror
    raise RuntimeError(f"Overpass failed after 6 tries: {last}")


def to_business(el, niche, city, state, country="US"):
    t = el.get("tags", {})
    name = t.get("name")
    if not name:
        return None
    site = normalise_url(t.get("website") or t.get("contact:website") or t.get("url"))
    lat = el.get("lat") or (el.get("center") or {}).get("lat")
    lng = el.get("lon") or (el.get("center") or {}).get("lon")
    addr = " ".join(x for x in [t.get("addr:housenumber"), t.get("addr:street")] if x)
    category = next((t[k] for k in ("leisure", "craft", "amenity", "shop", "office", "healthcare", "sport") if k in t), None)
    return {
        "osm_id": f'{el["type"]}/{el["id"]}',
        "name": name,
        "niche": niche["key"],
        "category": category,
        "country": t.get("addr:country") or country,
        "region": state,
        "city": t.get("addr:city") or city,
        "address": addr or None,
        "lat": lat, "lng": lng,
        "website": site,
        "domain": domain_of(site),
        "phone": t.get("phone") or t.get("contact:phone"),
        "osm_email": t.get("email") or t.get("contact:email"),
        "instagram": t.get("contact:instagram"),
        "facebook": t.get("contact:facebook"),
        "source_name": "OpenStreetMap",
        "source_licence": "ODbL 1.0",
        "source_url": f'https://www.openstreetmap.org/{el["type"]}/{el["id"]}',
    }


def dedupe(rows):
    seen, out = set(), []
    for r in rows:
        key = r["domain"] or (r["name"].lower(), (r["address"] or "").lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def import_businesses(city, state, niche, country="US"):
    rows = [to_business(e, niche, city, state, country) for e in fetch(city, state, niche, country)]
    return dedupe([r for r in rows if r])
