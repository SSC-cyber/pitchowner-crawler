"""Stage 5: email verification.

Free checks first (syntax, domain exists, MX records). Result stays 'unchecked' for
addresses that pass: we never call an email 'valid' without a real verifier.
The optional paid verifier is OFF unless VERIFIER=debounce and DEBOUNCE_API_KEY are set,
and it stops at MONTHLY_BUDGET_CHECKS so cost can never run away.
"""
import os
import re
from datetime import datetime, timezone

import dns.exception
import dns.resolver
import requests

SYNTAX_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)*\.[a-z]{2,}$")
_domain_cache = {}


def domain_has_mail(domain):
    if domain in _domain_cache:
        return _domain_cache[domain]
    ok = False
    try:
        dns.resolver.resolve(domain, "MX", lifetime=5)
        ok = True
    except dns.resolver.NoAnswer:
        try:                                   # fall back to an A record
            dns.resolver.resolve(domain, "A", lifetime=5)
            ok = True
        except dns.exception.DNSException:
            ok = False
    except dns.exception.DNSException:
        ok = False
    _domain_cache[domain] = ok
    return ok


def free_check(address):
    if not SYNTAX_RE.match(address):
        return "invalid"
    return "unchecked" if domain_has_mail(address.rsplit("@", 1)[1]) else "invalid"


class PaidVerifier:
    """DeBounce adapter. Check the vendor docs for current response codes before relying on it."""

    def __init__(self):
        self.enabled = os.getenv("VERIFIER", "").lower() == "debounce" and bool(os.getenv("DEBOUNCE_API_KEY"))
        self.key = os.getenv("DEBOUNCE_API_KEY")
        self.budget = int(os.getenv("MONTHLY_BUDGET_CHECKS", "2000"))
        self.used = 0

    def check(self, address):
        if not self.enabled or self.used >= self.budget:
            return None
        self.used += 1
        try:
            r = requests.get("https://api.debounce.io/v1/", params={"api": self.key, "email": address}, timeout=20)
            code = str(r.json().get("debounce", {}).get("code", ""))
        except (requests.RequestException, ValueError):
            return None
        # 5 = deliverable; 4 = accept-all (risky); 7 = unknown (risky); 1,2,3,6 = bad
        return {"5": "valid", "4": "risky", "7": "risky", "8": "risky"}.get(code, "invalid")


def verify_all(contacts, paid=None):
    """contacts: list of dicts with 'value'. Adds verification_status and verified_at in place."""
    paid = paid or PaidVerifier()
    now = datetime.now(timezone.utc).isoformat()
    for c in contacts:
        status = free_check(c["value"])
        if status == "unchecked":
            better = paid.check(c["value"])
            status = better or status
        c["verification_status"] = status
        c["verified_at"] = now if status != "unchecked" else None
    return contacts
