"""Public remote job boards and the Swedish public employment service.

Each board asks to be credited: the digest and sheet always keep the original
posting link and the source name.
"""
from __future__ import annotations

from ..models import Job, clean_text
from .base import get_json, parse_date, post_json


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
    """Himalayas search, limited to jobs open to candidates in India (includes worldwide roles).

    Each job states where candidates must live and which time zones are allowed, so
    eligibility comes from facts, not guesses. Covers many small companies.
    """
    jobs, seen = [], set()
    for query in ("product manager", "product lead", "product owner"):
        for page in range(1, 6):
            data = get_json("https://himalayas.app/jobs/api/search",
                            params={"q": query, "country": "IN", "sort": "recent", "page": page})
            items = data.get("jobs", []) if isinstance(data, dict) else []
            if not items:
                break
            for item in items:
                guid = item.get("guid") or item.get("applicationLink")
                if guid in seen:
                    continue
                seen.add(guid)
                places = item.get("locationRestrictions") or []
                places = [str(p.get("name", p)) if isinstance(p, dict) else str(p) for p in places]
                zones = item.get("timezoneRestrictions") or []
                india_ok = (not places) or any(p.lower() in ("india", "in") for p in places)
                zone_ok = (not zones) or any(4.0 <= float(z) <= 7.0 for z in zones if str(z).lstrip("-").replace(".", "").isdigit())
                if india_ok and zone_ok:
                    location = "Remote - India" if places else "Remote - worldwide incl. India (no time-zone limit)"
                elif not india_ok:
                    location = "Remote - " + ", ".join(places)
                else:
                    location = "Remote - time zones UTC" + "/".join(str(z) for z in zones)
                salary = ""
                if item.get("minSalary") and item.get("maxSalary"):
                    salary = f"{item.get('currency', 'USD')} {item['minSalary']:,}-{item['maxSalary']:,}"
                jobs.append(Job(
                    title=item.get("title", ""),
                    company=item.get("companyName", ""),
                    source="Himalayas",
                    url=item.get("applicationLink") or guid or "",
                    apply_url=item.get("applicationLink", ""),
                    location=location,
                    description=clean_text(item.get("description") or item.get("excerpt")),
                    posted=parse_date(item.get("pubDate")),
                    salary=salary,
                    remote_flag=True,
                    verified_region=india_ok and zone_ok,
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


def jobicy(settings: dict) -> list[Job]:
    """Jobicy public remote-jobs API (no key). Asks to be called only a few times a day."""
    items = []
    for geo in ("apac", "anywhere"):
        data = get_json("https://jobicy.com/api/v2/remote-jobs", params={"count": 100, "geo": geo, "tag": "product"})
        items += data.get("jobs", []) if isinstance(data, dict) else []
    jobs = []
    for item in items:
        salary = ""
        if item.get("annualSalaryMin") and item.get("annualSalaryMax"):
            salary = f"{item.get('salaryCurrency', 'USD')} {item['annualSalaryMin']}-{item['annualSalaryMax']}"
        geo = item.get("jobGeo", "")
        jobs.append(Job(
            title=clean_text(item.get("jobTitle")),
            company=item.get("companyName", ""),
            source="Jobicy",
            url=item.get("url", ""),
            apply_url=item.get("url", ""),
            location=geo if isinstance(geo, str) else ", ".join(geo),
            description=clean_text(item.get("jobDescription") or item.get("jobExcerpt")),
            posted=parse_date(str(item.get("pubDate", "")).replace(" ", "T")),
            salary=salary,
            remote_flag=True,
        ))
    return jobs


def working_nomads(settings: dict) -> list[Job]:
    """Working Nomads public job feed (no key)."""
    data = get_json("https://www.workingnomads.com/api/exposed_jobs/")
    jobs = []
    for item in data if isinstance(data, list) else []:
        jobs.append(Job(
            title=item.get("title", ""),
            company=item.get("company_name", ""),
            source="Working Nomads",
            url=item.get("url", ""),
            apply_url=item.get("url", ""),
            location=item.get("location", "") or "Remote",
            description=clean_text(item.get("description")),
            posted=parse_date(item.get("pub_date")),
            remote_flag=True,
        ))
    return jobs


def arbeitnow(settings: dict) -> list[Job]:
    """Arbeitnow public job board API (mostly Europe, no key). Reads 3 pages."""
    jobs = []
    for page in (1, 2, 3):
        data = get_json("https://www.arbeitnow.com/api/job-board-api", params={"page": page})
        for item in data.get("data", []):
            jobs.append(Job(
                title=item.get("title", ""),
                company=item.get("company_name", ""),
                source="Arbeitnow",
                url=item.get("url", ""),
                apply_url=item.get("url", ""),
                location=item.get("location", "") + (" (remote)" if item.get("remote") else ""),
                description=clean_text(item.get("description")),
                posted=parse_date(item.get("created_at")),
                remote_flag=bool(item.get("remote")) or None,
            ))
    return jobs


EURES_URL = "https://europa.eu/eures/api/jv-searchengine/public/jv-search/search"


def eures(settings: dict) -> list[Job]:
    """EURES, the EU's official job mobility portal (public search used by its own website).

    Covers the public employment services of Sweden, Denmark, Finland, the Netherlands and more.
    Source must be credited: every row keeps the EURES link.
    """
    countries = settings.get("eures_countries", ["se", "dk", "fi", "nl"])
    jobs = []
    for keyword in settings.get("eures_keywords", ["product manager"]):
        body = {
            "resultsPerPage": 50, "page": 1, "sortSearch": "MOST_RECENT",
            "keywords": [{"keyword": keyword, "specificSearchCode": "EVERYWHERE"}],
            "publicationPeriod": "LAST_WEEK",
            "occupationUris": [], "skillUris": [], "requiredExperienceCodes": [],
            "positionScheduleCodes": [], "sectorCodes": [], "educationAndQualificationLevelCodes": [],
            "positionOfferingCodes": [], "locationCodes": countries, "euresFlagCodes": [],
            "otherBenefitsCodes": [], "requiredLanguages": [], "minNumberPost": None,
            "sessionId": "job-scout", "requestLanguage": "en",
        }
        data = post_json(EURES_URL, body)
        for item in data.get("jvs", []) if isinstance(data, dict) else []:
            loc_map = item.get("locationMap") or {}
            names = {"SE": "Sweden", "DK": "Denmark", "FI": "Finland", "NL": "Netherlands"}
            location = ", ".join(names.get(str(k).upper(), str(k)) for k in sorted(loc_map)) if isinstance(loc_map, dict) else ""
            jv_id = item.get("id", "")
            jobs.append(Job(
                title=item.get("title", ""),
                company=(item.get("employer") or {}).get("name", "") if isinstance(item.get("employer"), dict) else "",
                source="EURES",
                url=f"https://europa.eu/eures/portal/jv-se/jv-details/{jv_id}?lang=en" if jv_id else "",
                location=location,
                description=clean_text(item.get("description")),
                posted=parse_date(item.get("creationDate") or item.get("lastModificationDate")),
            ))
    return jobs


from .google_jobs import google_jobs  # noqa: E402
from .rss_boards import rss_boards  # noqa: E402

BOARDS = {
    "google_jobs": google_jobs,
    "remotive": remotive,
    "remoteok": remoteok,
    "himalayas": himalayas,
    "jobicy": jobicy,
    "working_nomads": working_nomads,
    "arbeitnow": arbeitnow,
    "rss_boards": rss_boards,
    "jobtech_sweden": jobtech_sweden,
    "eures": eures,
}
