"""Stage 3 and 4: extract public contact details, then classify and clean emails."""
import json
import re

import phonenumbers
from bs4 import BeautifulSoup

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
OBFUSCATED_RE = re.compile(r"([A-Za-z0-9._%+\-]+)\s*[\[\(]\s*at\s*[\]\)]\s*([A-Za-z0-9.\-]+)\s*[\[\(]\s*dot\s*[\]\)]\s*([A-Za-z]{2,})", re.I)
SOCIAL_RE = {
    "instagram": re.compile(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9._]{2,30})/?", re.I),
    "facebook": re.compile(r"https?://(?:www\.)?facebook\.com/([A-Za-z0-9.\-]{3,})/?", re.I),
    "linkedin_company": re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/company/([A-Za-z0-9_\-%]+)/?", re.I),
    "youtube": re.compile(r"https?://(?:www\.)?youtube\.com/(?:@|c/|channel/|user/)([A-Za-z0-9_\-]+)", re.I),
    "tiktok": re.compile(r"https?://(?:www\.)?tiktok\.com/@([A-Za-z0-9._]+)", re.I),
}
SOCIAL_SKIP = {"sharer", "share", "tr", "plugins", "dialog", "p", "reel", "explore", "accounts", "login"}
JUNK_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".css", ".js")
JUNK_PARTS = ("example.", "sentry", "wixpress", "domain.com", "email.com", "yourname", "your@", "user@",
              "noreply", "no-reply", "donotreply", "@2x", "godaddy", "squarespace.com", "shopify.com")
DISPOSABLE = {"mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com", "yopmail.com"}
OWNER_LOCAL = {"owner", "founder", "ceo", "president", "director", "principal", "broker"}
SALES_LOCAL = {"sales", "partnerships", "partners", "bizdev", "business"}
INFO_LOCAL = {"info", "contact", "hello", "hi", "office", "admin", "support", "team", "booking", "bookings",
              "reception", "enquiries", "inquiries", "help", "service", "frontdesk", "appointments", "membership"}
TITLE_RE = r"(Owner|Co-?Founder|Founder|Director|General Manager|Studio Manager|Practice Manager|Broker|President|CEO)"
NAME_RE = r"([A-Z][a-z]+(?: [A-Z]\.)? [A-Z][a-z'\-]+)"
NAME_TITLE_A = re.compile(NAME_RE + r"[,\s\-|]+" + TITLE_RE)
NAME_TITLE_B = re.compile(TITLE_RE + r"[:,\s\-|]+" + NAME_RE)


def _emails(html, text):
    found = set(m.group(0).lower() for m in EMAIL_RE.finditer(text))
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        if a["href"].lower().startswith("mailto:"):
            found.add(a["href"][7:].split("?")[0].strip().lower())
    for m in OBFUSCATED_RE.finditer(text):
        found.add(f"{m.group(1)}@{m.group(2)}.{m.group(3)}".lower())
    return found


def _phones(text, region="US"):
    out = set()
    for m in phonenumbers.PhoneNumberMatcher(text, region):
        if phonenumbers.is_valid_number(m.number):
            out.add(phonenumbers.format_number(m.number, phonenumbers.PhoneNumberFormat.E164))
    return out


def _socials(html):
    found = {}
    for kind, rx in SOCIAL_RE.items():
        for m in rx.finditer(html):
            handle = m.group(1)
            if handle.lower() in SOCIAL_SKIP:
                continue
            found.setdefault(kind, m.group(0).rstrip("/"))
    return found


def _jsonld(html):
    emails, phones = set(), set()
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (ValueError, TypeError):
            continue
        for node in (data if isinstance(data, list) else [data]):
            if isinstance(node, dict):
                if node.get("email"):
                    emails.add(str(node["email"]).replace("mailto:", "").lower())
                if node.get("telephone"):
                    phones.add(str(node["telephone"]))
    return emails, phones


def extract_from_pages(pages, business_domain=None):
    emails, phones, socials, people = {}, {}, {}, {}
    for url, html in pages:
        text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
        ld_e, ld_p = _jsonld(html)
        for e in _emails(html, text) | ld_e:
            emails.setdefault(e, url)
        for p in _phones(text) | _phones(" ".join(ld_p)):
            phones.setdefault(p, url)
        for k, v in _socials(html).items():
            socials.setdefault(k, v)
        for rx, name_first in ((NAME_TITLE_A, True), (NAME_TITLE_B, False)):
            for m in rx.finditer(text):
                name, title = (m.group(1), m.group(2)) if name_first else (m.group(2), m.group(1))
                people.setdefault(f"{name} - {title}", url)
    return {"emails": emails, "phones": phones, "socials": socials, "people": people}


def clean_and_label(emails):
    """emails: {address: found_on_url}. Returns list of (address, label, found_on_url)."""
    out = []
    for addr, url in emails.items():
        a = addr.strip(".,;:'\"<>()[] ")
        low = a.lower()
        if low.endswith(JUNK_EXT) or any(j in low for j in JUNK_PARTS) or "@" not in low:
            continue
        local, domain = low.rsplit("@", 1)
        if domain in DISPOSABLE or len(local) > 40:
            continue
        label = ("owner" if local in OWNER_LOCAL else "sales" if local in SALES_LOCAL
                 else "info" if local in INFO_LOCAL else "other")
        out.append((low, label, url))
    return out
