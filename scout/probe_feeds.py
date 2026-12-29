"""Check which job-site feeds can be read: python -m scout.probe_feeds"""
import re
import requests

from scout.sources.base import USER_AGENT

URLS = [
    "https://weworkremotely.com/categories/remote-product-jobs.rss",
    "https://jobspresso.co/feed/?post_type=job_listing",
    "https://www.euremotejobs.com/feed/?post_type=job_listing",
    "https://nodesk.co/remote-jobs/index.xml",
    "https://nodesk.co/remote-jobs/product/index.xml",
    "https://remote.co/remote-jobs/feed/",
    "https://remote.co/feed/",
    "https://remotehabits.com/feed/",
    "https://remoteworkhub.com/feed/",
    "https://goremote.co/feed",
    "https://goremote.co/rss",
    "https://www.crossover.com/jobs",
    "https://wellfound.com/role/r/product-manager",
    "https://www.workingnomads.com/jobsapi/_search",
    "https://remote.co/remote-jobs/product-manager/",
    "https://remoteworkhub.com/remote-jobs/",
    "https://remotehabits.com/remote-jobs/",
    "https://goremote.co/remote-jobs",
    "https://www.flexjobs.com/remote-jobs/product-manager",
    "https://powertofly.com/jobs/",
    "https://www.womenfirstjobs.com/",
]
for u in URLS:
    try:
        r = requests.get(u, timeout=30, headers={"User-Agent": USER_AGENT})
        items = len(re.findall(r"<item[ >]|<entry[ >]", r.text))
        kind = "feed" if items else ("html" if "<html" in r.text[:2000].lower() else r.headers.get("content-type", ""))
        print(f"{r.status_code} | {kind:5} | items {items:4} | {len(r.text):7} bytes | {u}")
    except Exception as exc:
        print(f"ERR  | {exc.__class__.__name__} | {u}")

from scout.sources.rss_boards import rss_boards
for j in rss_boards({})[:400]:
    print("JOB |", j.source, "|", j.company, "|", j.title, "|", j.location, "|", j.posted)
