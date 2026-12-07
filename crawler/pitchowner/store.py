"""Stage 6: publish. SQLite for the one-city test; the same shape maps to db/migrations/001_init.sql."""
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
create table if not exists businesses (
  id integer primary key autoincrement,
  osm_id text unique, name text, niche text, category text, country text, region text, city text,
  address text, lat real, lng real, website text, domain text, phone text,
  instagram text, facebook text, linkedin_company text, youtube text, tiktok text,
  source_name text, source_licence text, source_url text,
  first_seen_at text, last_checked_at text, removed integer default 0, crawled integer default 0
);
create table if not exists contacts (
  id integer primary key autoincrement,
  business_id integer references businesses(id), type text, value text, label text,
  found_on_url text, found_at text, verification_status text default 'unchecked', verified_at text,
  unique (business_id, type, value)
);
create table if not exists removal_requests (domain_or_email text, status text default 'pending');
create table if not exists crawl_runs (
  id integer primary key autoincrement, source text, niche text, city text,
  started_at text, finished_at text, businesses_found integer, websites_found integer, emails_found integer
);
"""


def now():
    return datetime.now(timezone.utc).isoformat()


def connect(path="pitchowner.db"):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def upsert_business(db, b):
    db.execute(
        """insert into businesses (osm_id,name,niche,category,country,region,city,address,lat,lng,website,domain,phone,
              instagram,facebook,source_name,source_licence,source_url,first_seen_at)
           values (:osm_id,:name,:niche,:category,:country,:region,:city,:address,:lat,:lng,:website,:domain,:phone,
              :instagram,:facebook,:source_name,:source_licence,:source_url,:now)
           on conflict(osm_id) do update set name=excluded.name, website=excluded.website, phone=excluded.phone""",
        {**b, "now": now()},
    )
    return db.execute("select id from businesses where osm_id=?", (b["osm_id"],)).fetchone()["id"]


def add_contact(db, business_id, ctype, value, label, url, status="unchecked", verified_at=None):
    db.execute(
        """insert or ignore into contacts (business_id,type,value,label,found_on_url,found_at,verification_status,verified_at)
           values (?,?,?,?,?,?,?,?)""",
        (business_id, ctype, value, label, url, now(), status, verified_at),
    )


def set_socials(db, business_id, socials):
    for col in ("instagram", "facebook", "linkedin_company", "youtube", "tiktok"):
        if socials.get(col):
            db.execute(f"update businesses set {col}=? where id=? and ({col} is null or {col}='')", (socials[col], business_id))


def apply_removals(db):
    """Honour removal requests everywhere: hide the business and delete matching contacts."""
    for r in db.execute("select domain_or_email from removal_requests").fetchall():
        v = r["domain_or_email"].lower().strip()
        domain = v.split("@")[-1]
        db.execute("update businesses set removed=1 where lower(domain)=?", (domain,))
        db.execute("delete from contacts where lower(value)=? or lower(value) like ?", (v, "%@" + domain))
    db.commit()
