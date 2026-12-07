"""Stage 2: polite website crawl.

Rules (from the build spec): obey robots.txt, 1-2 s between requests per domain,
clear User-Agent, at most 8 pages per site, 10 s timeout, skip a site after repeated errors.
"""
import time
import random
import urllib.robotparser
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from . import USER_AGENT, http

MAX_PAGES = 8
TIMEOUT = 10
MAX_BYTES = 1_500_000
MAX_ERRORS = 3
LINK_HINTS = ("contact", "about", "team", "staff", "our-story", "book", "schedule", "location", "meet")


class Fetcher:
    def __init__(self):
        self.last_hit = {}
        self.errors = {}
        self.robots = {}

    def _allowed(self, url):
        p = urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in self.robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = http.get(origin + "/robots.txt", timeout=TIMEOUT)
                if r.status_code in (404, 410):
                    rp = None                      # no robots.txt: allowed
                elif r.status_code == 200:
                    rp.parse(r.text.splitlines())
                else:
                    rp = False                     # unclear: skip the site
            except http.HttpError:
                rp = False
            self.robots[origin] = rp
        rp = self.robots[origin]
        if rp is None:
            return True
        if rp is False:
            return False
        return rp.can_fetch(USER_AGENT, url)

    def get(self, url):
        host = urlparse(url).netloc
        if self.errors.get(host, 0) >= MAX_ERRORS or not self._allowed(url):
            return None
        wait = 1 + random.random() - (time.time() - self.last_hit.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        self.last_hit[host] = time.time()
        try:
            r = http.get(url, timeout=TIMEOUT, max_bytes=MAX_BYTES)
            if r.status_code != 200 or "text/html" not in r.headers.get("content-type", ""):
                self.errors[host] = self.errors.get(host, 0) + (r.status_code >= 500)
                return None
            return r.text
        except http.HttpError:
            self.errors[host] = self.errors.get(host, 0) + 1
            return None


def _same_site(a, b):
    na = urlparse(a).netloc.lower().removeprefix("www.")
    nb = urlparse(b).netloc.lower().removeprefix("www.")
    return na == nb


def crawl_site(fetcher, site_url):
    """Return a list of (url, html) for the homepage and likely contact pages."""
    pages = []
    home = fetcher.get(site_url)
    if not home:
        return pages
    pages.append((site_url, home))
    soup = BeautifulSoup(home, "html.parser")
    candidates = []
    for a in soup.find_all("a", href=True):
        href = urljoin(site_url, a["href"]).split("#")[0]
        if href.startswith("http") and _same_site(site_url, href) and any(h in href.lower() for h in LINK_HINTS):
            if href not in candidates and href != site_url:
                candidates.append(href)
    for href in candidates[: MAX_PAGES - 1]:
        html = fetcher.get(href)
        if html:
            pages.append((href, html))
    return pages
