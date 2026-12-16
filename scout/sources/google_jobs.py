"""Google job search, through SerpApi's Google Jobs API (free plan: 250 searches a month).

Runs only when the SERPAPI_KEY secret is set. Uses about 8 searches a day.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone

from ..models import Job, clean_text
from .base import SourceError, get_json

_AGO = re.compile(r"(\d+)\+?\s*(minute|hour|day|week|month)s?\s+ago", re.I)


def posted_from_text(text: str):
    """Turn '3 days ago' into a date."""
    m = _AGO.search(text or "")
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2).lower()
    delta = {"minute": timedelta(minutes=n), "hour": timedelta(hours=n), "day": timedelta(days=n),
             "week": timedelta(weeks=n), "month": timedelta(days=30 * n)}[unit]
    return datetime.now(timezone.utc) - delta


def google_jobs(settings: dict) -> list[Job]:
    key = os.environ.get("SERPAPI_KEY", "").strip()
    if not key:
        return []  # not set up yet: skip quietly
    jobs, problems = [], []
    for search in settings.get("google_searches", []):
        try:
            data = get_json("https://serpapi.com/search.json", timeout=90, params={
                "engine": "google_jobs", "q": search["q"], "location": search.get("location", "India"),
                "hl": "en", "api_key": key})
        except SourceError as exc:
            problems.append(f'"{search["q"]}": {exc}')
            continue
        if isinstance(data, dict) and data.get("error") and "hasn't returned any results" not in data["error"]:
            problems.append(f'"{search["q"]}": {data["error"]}')
            continue
        for item in data.get("jobs_results", []) if isinstance(data, dict) else []:
            ext = item.get("detected_extensions") or {}
            options = item.get("apply_options") or []
            apply = options[0].get("link", "") if options else ""
            location = item.get("location", "")
            if ext.get("work_from_home") and "remote" not in location.lower():
                location = (location + " (remote)").strip()
            jobs.append(Job(
                title=item.get("title", ""),
                company=item.get("company_name", ""),
                source=f"Google Jobs ({item.get('via', '').replace('via ', '')})".replace(" ()", ""),
                url=apply or item.get("share_link", ""),
                apply_url=apply,
                location=location,
                description=clean_text(item.get("description")),
                posted=posted_from_text(ext.get("posted_at", "")),
                remote_flag=bool(ext.get("work_from_home")) or None,
            ))
    print(f"Google Jobs: {len(settings.get('google_searches', []))} searches, {len(jobs)} jobs")
    if problems and not jobs:
        raise SourceError("serpapi.com: " + "; ".join(problems[:3]))
    for p in problems:
        print("  Google search problem:", p)
    return jobs
