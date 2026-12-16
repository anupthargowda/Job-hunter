"""Recently funded companies.

1. Read startup funding news feeds (headlines like "Acme raises $20M").
2. Pull the company names out of the last 30 days of headlines.
3. Check whether each company has a public job board on Greenhouse, Lever or Ashby.
4. Return their open jobs, tagged "Recently funded".
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

from .base import SourceError, USER_AGENT
from .company_boards import BOARD_READERS

FEEDS = {
    "TechCrunch Venture": "https://techcrunch.com/category/venture/feed/",
    "Crunchbase News": "https://news.crunchbase.com/feed/",
    "Inc42 (India)": "https://inc42.com/feed/",
    "Tech.eu": "https://tech.eu/feed/",
    "TechCrunch Startups": "https://techcrunch.com/category/startups/feed/",
    "TechCrunch AI": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "Crunchbase News Venture": "https://news.crunchbase.com/sections/venture/feed/",
    "YourStory (India)": "https://yourstory.com/feed",
    "VCCircle (India)": "https://www.vccircle.com/rss",
    "Sifted (Europe)": "https://sifted.eu/feed",
}

_RAISE = re.compile(
    r"^(?:[\w-]+-based |exclusive: |[\w ]+ startup )?"
    r"([A-Z][\w.&'-]*(?:\s(?:[A-Z][\w.&'-]*|AI|\.ai|Labs|Health|Pay)){0,3})"
    r"(?:,[^,]{0,60},)?\s+"
    r"(?i:raises|raised|secures|secured|bags|lands|closes|nabs|picks up|gets|grabs|scores|snags|banks|"
    r"announces \$|announces funding|in funding|funding round|series [a-e]|seed round)",
)
_SKIP = {"The", "How", "Why", "What", "This", "These", "Startup", "Startups", "India", "Indian", "European",
         "Report", "Exclusive", "Funding", "Fintech", "AI", "VC", "Who", "Here"}


def _fetch_feed(url: str) -> list[tuple[str, datetime | None]]:
    try:
        resp = requests.get(url, timeout=20, headers={"User-Agent": USER_AGENT})
    except requests.RequestException as exc:
        raise SourceError(f"{url.split('/')[2]}: network error ({exc.__class__.__name__})") from exc
    if resp.status_code >= 400:
        raise SourceError(f"{url.split('/')[2]}: HTTP {resp.status_code}")
    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as exc:
        raise SourceError(f"{url.split('/')[2]}: feed could not be read") from exc
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        date = None
        try:
            date = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            pass
        items.append((title, date))
    return items


def company_from_headline(headline: str) -> str:
    m = _RAISE.search(headline.strip())
    if not m:
        return ""
    name = m.group(1).strip(" ,'’")
    if name.split()[0] in _SKIP or len(name) < 3:
        return ""
    return name


def _slugs(name: str) -> list[str]:
    base = re.sub(r"[^a-z0-9 ]", "", name.lower().replace(".ai", "ai")).strip()
    compact, hyphen = base.replace(" ", ""), base.replace(" ", "-")
    return list(dict.fromkeys([compact, hyphen]))


def recently_funded(settings: dict, errors: list[str]) -> list:
    days = settings.get("funded_days", 30)
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    companies: dict[str, str] = {}
    for feed_name, url in FEEDS.items():
        try:
            for title, date in _fetch_feed(url):
                if date and date < cutoff:
                    continue
                name = company_from_headline(title)
                if name and name not in companies:
                    companies[name] = f"{feed_name}: {title}"
        except SourceError as exc:
            errors.append(f"funding news ({feed_name}): {exc}")

    jobs = []
    found = 0
    for name, headline in list(companies.items())[: settings.get("funded_max_companies", 80)]:
        for slug in _slugs(name):
            hit = False
            for ats, reader in BOARD_READERS.items():
                try:
                    company_jobs = reader({"name": name, "slug": slug, "size": "Recently funded"})
                except SourceError:
                    continue  # no job board under this name: normal, not an error
                for j in company_jobs:
                    j.source = f"{j.source} (recently funded)"
                    j.funding_note = headline
                jobs += company_jobs
                hit = True
                found += 1
                break
            if hit:
                break
    print(f"Recently funded: {len(companies)} companies in the news, {found} with a readable job board, {len(jobs)} jobs")
    print("  companies in the news:", ", ".join(companies))
    return jobs
