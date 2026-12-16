"""Company career pages hosted on Greenhouse, Lever and Ashby (public job-board feeds)."""
from __future__ import annotations

from ..models import Job, clean_text
from .base import get_json, parse_date


def greenhouse(company: dict) -> list[Job]:
    slug = company["slug"]
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", params={"content": "true"})
    jobs = []
    for item in data.get("jobs", []):
        jobs.append(Job(
            title=item.get("title", ""),
            company=company["name"],
            source="Greenhouse",
            url=item.get("absolute_url", ""),
            apply_url=item.get("absolute_url", ""),
            location=(item.get("location") or {}).get("name", ""),
            description=clean_text(item.get("content")),
            posted=parse_date(item.get("first_published") or item.get("updated_at")),
            company_website=company.get("website", ""),
            company_size=company.get("size", "size unknown"),
        ))
    return jobs


def lever(company: dict) -> list[Job]:
    slug = company["slug"]
    host = "api.eu.lever.co" if company.get("region") == "eu" else "api.lever.co"
    data = get_json(f"https://{host}/v0/postings/{slug}", params={"mode": "json"})
    jobs = []
    for item in data if isinstance(data, list) else []:
        cats = item.get("categories") or {}
        location = cats.get("location") or ", ".join(cats.get("allLocations") or [])
        jobs.append(Job(
            title=item.get("text", ""),
            company=company["name"],
            source="Lever",
            url=item.get("hostedUrl", ""),
            apply_url=item.get("applyUrl", "") or item.get("hostedUrl", ""),
            location=location,
            description=clean_text(item.get("descriptionPlain") or item.get("description")),
            posted=parse_date(item.get("createdAt")),
            company_website=company.get("website", ""),
            company_size=company.get("size", "size unknown"),
            remote_flag=(str(item.get("workplaceType", "")).lower() == "remote") or None,
        ))
    return jobs


def ashby(company: dict) -> list[Job]:
    slug = company["slug"]
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
                    params={"includeCompensation": "true"})
    jobs = []
    for item in data.get("jobs", []):
        locations = [item.get("location", "")] + [
            (s.get("location") if isinstance(s, dict) else str(s)) for s in item.get("secondaryLocations") or []
        ]
        comp = item.get("compensation") or {}
        jobs.append(Job(
            title=item.get("title", ""),
            company=company["name"],
            source="Ashby",
            url=item.get("jobUrl", ""),
            apply_url=item.get("applyUrl", "") or item.get("jobUrl", ""),
            location=", ".join(l for l in locations if l),
            description=clean_text(item.get("descriptionPlain") or item.get("descriptionHtml")),
            posted=parse_date(item.get("publishedAt")),
            company_website=company.get("website", ""),
            company_size=company.get("size", "size unknown"),
            salary=comp.get("compensationTierSummary", "") if isinstance(comp, dict) else "",
            remote_flag=bool(item.get("isRemote")) or None,
        ))
    return jobs


BOARD_READERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}
