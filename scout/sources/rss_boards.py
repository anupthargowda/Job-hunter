"""Remote job boards that publish RSS feeds: We Work Remotely, Jobspresso, NoDesk."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import requests

from ..models import Job, clean_text
from .base import SourceError, USER_AGENT, parse_date

FEEDS = {
    "We Work Remotely": "https://weworkremotely.com/categories/remote-product-jobs.rss",
    "Jobspresso": "https://jobspresso.co/feed/?post_type=job_listing",
    "NoDesk": "https://nodesk.co/remote-jobs/product/index.xml",
}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _items(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text.encode("utf-8", "ignore"))
    out = []
    for item in root.iter():
        if _local(item.tag) not in ("item", "entry"):
            continue
        fields: dict[str, str] = {}
        for child in item:
            name = _local(child.tag)
            text = (child.text or "").strip() or child.attrib.get("href", "")
            if name not in fields or not fields[name]:
                fields[name] = text
        out.append(fields)
    return out


def _date(value: str):
    if not value:
        return None
    try:
        return parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            return parse_date(value)
        except Exception:
            return None


def _split_title(source: str, title: str, fields: dict) -> tuple[str, str]:
    company = fields.get("company", "") or fields.get("job_listing:company", "")
    if source == "We Work Remotely" and ":" in title:
        company, title = title.split(":", 1)
    elif not company:
        m = re.match(r"(.+?)\s+(?:at|@)\s+(.+)$", title)
        if m:
            title, company = m.group(1), m.group(2)
    return title.strip(), company.strip()


def rss_boards(settings: dict) -> list[Job]:
    jobs: list[Job] = []
    problems = []
    for source, url in FEEDS.items():
        try:
            r = requests.get(url, timeout=30, headers={"User-Agent": USER_AGENT})
            r.raise_for_status()
            items = _items(r.text)
        except Exception as exc:  # one bad feed shouldn't stop the others
            problems.append(f"{source}: {exc.__class__.__name__}")
            continue
        for f in items:
            title, company = _split_title(source, f.get("title", ""), f)
            link = f.get("link", "") or f.get("guid", "")
            desc = clean_text(f.get("description", "") or f.get("content", "") or f.get("summary", ""))
            jobs.append(Job(
                title=title,
                company=company,
                source=source,
                url=link,
                apply_url=link,
                location=f.get("region", "") or f.get("location", "") or "Remote",
                description=desc,
                posted=_date(f.get("pubdate") or f.get("published") or f.get("updated") or ""),
                remote_flag=True,
            ))
    if problems and not jobs:
        raise SourceError("; ".join(problems))
    return jobs
