"""Stage 7: print the numbers for the one-city test."""


def one_city_report(db, city, niches):
    print(f"\n=== One-city test report: {city} ===")
    total = {"biz": 0, "sites": 0, "crawled": 0, "emails": 0, "phones": 0, "ok": 0, "biz_with_email": 0}
    for key in niches:
        q = lambda sql, *a: db.execute(sql, a).fetchone()[0]
        biz = q("select count(*) from businesses where niche=? and removed=0", key)
        sites = q("select count(*) from businesses where niche=? and website is not null and removed=0", key)
        crawled = q("select count(*) from businesses where niche=? and crawled=1", key)
        emails = q("select count(*) from contacts c join businesses b on b.id=c.business_id where b.niche=? and c.type='email' and c.verification_status!='invalid'", key)
        ok = q("select count(*) from contacts c join businesses b on b.id=c.business_id where b.niche=? and c.type='email' and c.verification_status in ('valid','unchecked')", key)
        bwe = q("select count(distinct c.business_id) from contacts c join businesses b on b.id=c.business_id where b.niche=? and c.type='email' and c.verification_status!='invalid'", key)
        phones = q("select count(*) from contacts c join businesses b on b.id=c.business_id where b.niche=? and c.type='phone'", key)
        print(f"{key:22} businesses={biz:5} websites={sites:5} crawled={crawled:5} "
              f"emails={emails:5} (businesses with an email: {bwe}) phones={phones:5}")
        for k, v in zip(total, (biz, sites, crawled, emails, phones, ok, bwe)):
            total[k] += v
    print(f"\nTOTAL businesses={total['biz']} websites={total['sites']} emails={total['emails']} "
          f"businesses_with_email={total['biz_with_email']} phones={total['phones']}")
    if total["biz"]:
        print(f"Email yield: {total['biz_with_email'] / total['biz']:.0%} of businesses have at least one usable email.")
    print("Decision rule from the plan: 100+ clean contacts per niche in one city = scale to more cities.")
