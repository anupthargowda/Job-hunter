"""Company career pages hosted on Greenhouse, Lever and Ashby (public job-board feeds)."""
from __future__ import annotations

from ..models import Job, clean_text
from .base import SourceError, get_json, parse_date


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


def workable(company: dict) -> list[Job]:
    slug = company["slug"]
    data = get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}", params={"details": "true"})
    jobs = []
    for item in data.get("jobs", []) if isinstance(data, dict) else []:
        loc = ", ".join(x for x in [item.get("city"), item.get("country")] if x)
        jobs.append(Job(
            title=item.get("title", ""),
            company=data.get("name") or company["name"],
            source="Workable",
            url=item.get("url") or item.get("shortlink", ""),
            apply_url=item.get("application_url", "") or item.get("url", ""),
            location=(loc + " (remote)") if item.get("telecommuting") else loc,
            description=clean_text(item.get("description")),
            posted=parse_date(item.get("published_on") or item.get("created_at")),
            company_size=company.get("size", "size unknown"),
            remote_flag=bool(item.get("telecommuting")) or None,
        ))
    return jobs


def recruitee(company: dict) -> list[Job]:
    slug = company["slug"]
    data = get_json(f"https://{slug}.recruitee.com/api/offers/")
    jobs = []
    for item in data.get("offers", []) if isinstance(data, dict) else []:
        jobs.append(Job(
            title=item.get("title", ""),
            company=item.get("company_name") or company["name"],
            source="Recruitee",
            url=item.get("careers_url", ""),
            apply_url=item.get("careers_apply_url", "") or item.get("careers_url", ""),
            location=item.get("location", "") + (" (remote)" if item.get("remote") else ""),
            description=clean_text(item.get("description")),
            posted=parse_date(item.get("published_at") or item.get("created_at")),
            company_size=company.get("size", "size unknown"),
            remote_flag=bool(item.get("remote")) or None,
        ))
    return jobs


def smartrecruiters(company: dict) -> list[Job]:
    slug = company["slug"]
    items: list = []
    for offset in range(0, 1000, 100):   # big employers (H&M, Bosch...) have hundreds of postings
        data = get_json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
                        params={"limit": 100, "offset": offset})
        page = data.get("content", []) if isinstance(data, dict) else []
        items += page
        if len(page) < 100:
            break
    if not items:
        raise SourceError("api.smartrecruiters.com: no postings under this name")
    jobs = []
    for item in items:
        loc = item.get("location") or {}
        place = ", ".join(x for x in [loc.get("city"), loc.get("country")] if x)
        jobs.append(Job(
            title=item.get("name", ""),
            company=(item.get("company") or {}).get("name") or company["name"],
            source="SmartRecruiters",
            url=f"https://jobs.smartrecruiters.com/{slug}/{item.get('id', '')}",
            location=(place + " (remote)") if loc.get("remote") else place,
            description="",
            posted=parse_date(item.get("releasedDate")),
            company_size=company.get("size", "size unknown"),
            remote_flag=bool(loc.get("remote")) or None,
        ))
    return jobs


def teamtailor(company: dict) -> list[Job]:
    """Teamtailor career sites (used by many Swedish companies) publish an RSS feed at /jobs.rss.
    slug = the career site's address, e.g. careers.mentimeter.com or mentimeter.teamtailor.com."""
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime

    import requests

    from .base import USER_AGENT
    host = company["slug"].replace("https://", "").rstrip("/")
    try:
        r = requests.get(f"https://{host}/jobs.rss", timeout=30, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        root = ET.fromstring(r.content)
    except Exception as exc:
        raise SourceError(f"Teamtailor {host}: {exc.__class__.__name__}") from exc
    jobs = []
    for item in root.iter("item"):
        get = lambda tag: (item.findtext(tag) or "").strip()
        locs = [el.text or "" for el in item.iter() if el.tag.rsplit("}", 1)[-1] in ("location", "city", "name") and el.text]
        remote = " ".join(el.text or "" for el in item.iter() if el.tag.rsplit("}", 1)[-1] in ("remoteStatus", "remote-status"))
        try:
            posted = parsedate_to_datetime(get("pubDate"))
        except (TypeError, ValueError):
            posted = None
        jobs.append(Job(
            title=get("title"), company=company["name"], source="Teamtailor",
            url=get("link"), apply_url=get("link"),
            location=", ".join(dict.fromkeys(l.strip() for l in locs if l.strip())) + (f" ({remote})" if remote else ""),
            description=clean_text(get("description")), posted=posted,
            company_website=company.get("website", ""), company_size=company.get("size", "size unknown"),
        ))
    return jobs


BOARD_READERS = {"teamtailor": teamtailor, "greenhouse": greenhouse, "lever": lever, "ashby": ashby,
                 "workable": workable, "recruitee": recruitee, "smartrecruiters": smartrecruiters}
