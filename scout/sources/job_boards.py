"""Public remote job boards and the Swedish public employment service.

Each board asks to be credited: the digest and sheet always keep the original
posting link and the source name.
"""
from __future__ import annotations

from ..models import Job, clean_text
from .base import get_json, parse_date


def remotive(settings: dict) -> list[Job]:
    """Remotive public API. Their terms ask for at most a few calls a day; we make one."""
    data = get_json("https://remotive.com/api/remote-jobs", params={"category": "product"})
    jobs = []
    for item in data.get("jobs", []):
        jobs.append(Job(
            title=item.get("title", ""),
            company=item.get("company_name", ""),
            source="Remotive",
            url=item.get("url", ""),
            apply_url=item.get("url", ""),
            location=item.get("candidate_required_location", ""),
            description=clean_text(item.get("description")),
            posted=parse_date(item.get("publication_date")),
            salary=item.get("salary", "") or "",
            remote_flag=True,
        ))
    return jobs


def remoteok(settings: dict) -> list[Job]:
    """Remote OK public feed. The first element is a legal notice, so it is skipped."""
    data = get_json("https://remoteok.com/api")
    jobs = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict) or "position" not in item:
            continue
        salary = ""
        if item.get("salary_min") and item.get("salary_max"):
            salary = f"USD {item['salary_min']:,}-{item['salary_max']:,}"
        jobs.append(Job(
            title=item.get("position", ""),
            company=item.get("company", ""),
            source="Remote OK",
            url=item.get("url", ""),
            apply_url=item.get("apply_url", "") or item.get("url", ""),
            location=item.get("location", "") or "Remote",
            description=clean_text(item.get("description")),
            posted=parse_date(item.get("epoch") or item.get("date")),
            salary=salary,
            remote_flag=True,
        ))
    return jobs


def himalayas(settings: dict) -> list[Job]:
    """Himalayas public jobs API (newest first). Reads a few pages."""
    jobs = []
    for offset in range(0, 60, 20):
        data = get_json("https://himalayas.app/jobs/api", params={"limit": 20, "offset": offset})
        for item in data.get("jobs", []):
            restrictions = item.get("locationRestrictions") or []
            if isinstance(restrictions, list):
                restrictions = ", ".join(str(r.get("name", r)) if isinstance(r, dict) else str(r) for r in restrictions)
            salary = ""
            if item.get("minSalary") and item.get("maxSalary"):
                salary = f"{item.get('currency', 'USD')} {item['minSalary']:,}-{item['maxSalary']:,}"
            jobs.append(Job(
                title=item.get("title", ""),
                company=item.get("companyName", ""),
                source="Himalayas",
                url=item.get("applicationLink") or item.get("guid", ""),
                apply_url=item.get("applicationLink", ""),
                location=restrictions or "Worldwide",
                description=clean_text(item.get("description") or item.get("excerpt")),
                posted=parse_date(item.get("pubDate")),
                salary=salary,
                remote_flag=True,
            ))
    return jobs


def jobtech_sweden(settings: dict) -> list[Job]:
    """Arbetsförmedlingen JobTech JobSearch API (official Swedish job ads)."""
    jobs = []
    for query in ("product manager", "product owner AI"):
        data = get_json("https://jobsearch.api.jobtechdev.se/search", params={"q": query, "limit": 50})
        for item in data.get("hits", []):
            addr = item.get("workplace_address") or {}
            app = item.get("application_details") or {}
            jobs.append(Job(
                title=item.get("headline", ""),
                company=(item.get("employer") or {}).get("name", ""),
                source="Arbetsförmedlingen",
                url=item.get("webpage_url", ""),
                apply_url=app.get("url", "") or item.get("webpage_url", ""),
                location=", ".join(x for x in [addr.get("municipality"), addr.get("country") or "Sweden"] if x),
                description=clean_text((item.get("description") or {}).get("text")),
                posted=parse_date(item.get("publication_date")),
            ))
    return jobs


BOARDS = {
    "remotive": remotive,
    "remoteok": remoteok,
    "himalayas": himalayas,
    "jobtech_sweden": jobtech_sweden,
}
