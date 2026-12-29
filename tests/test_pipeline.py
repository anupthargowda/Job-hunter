"""Offline tests: sample responses shaped like each source's public feed."""
from datetime import datetime, timedelta, timezone

import pytest

from scout import main, notify
from scout.sources import base, company_boards, job_boards

NOW = datetime.now(timezone.utc)
ISO = lambda days: (NOW - timedelta(days=days)).isoformat()

DESC_AI = ("<p>Lead our agentic AI platform. You will own LLM evaluation, human-in-the-loop workflow "
           "automation and enterprise B2B SaaS analytics with SQL. 7+ years of product experience.</p>")

FIXTURES = {
    "boards-api.greenhouse.io": {"jobs": [
        {"title": "Senior Product Manager, AI Platform", "absolute_url": "https://example.com/gh/1",
         "location": {"name": "Remote - India"}, "content": "&lt;p&gt;Lead our agentic AI platform. LLM evaluation, "
         "human-in-the-loop automation, enterprise B2B SaaS, SQL. 6+ years in product.&lt;/p&gt;",
         "first_published": ISO(1)},
        {"title": "Senior Product Manager", "absolute_url": "https://example.com/gh/2",
         "location": {"name": "San Francisco, CA"}, "content": "Must be authorized to work in the United States.",
         "updated_at": ISO(2)},
        {"title": "Product Marketing Manager", "absolute_url": "https://example.com/gh/3",
         "location": {"name": "Remote"}, "content": "Marketing role", "updated_at": ISO(1)},
        {"title": "Senior Product Manager, Payments", "absolute_url": "https://example.com/gh/4",
         "location": {"name": "Remote - India"}, "content": "Payments", "updated_at": ISO(30)},
    ]},
    "api.lever.co": [
        {"text": "Lead Product Manager - Speech AI", "hostedUrl": "https://example.com/lv/1",
         "applyUrl": "https://example.com/lv/1/apply", "categories": {"location": "Stockholm, Sweden"},
         "descriptionPlain": "Speech and computer vision products. We offer visa sponsorship and a relocation package. "
                             "Machine learning evaluation, automation, workflow, data.", "createdAt": int((NOW - timedelta(days=2)).timestamp() * 1000)},
    ],
    "api.ashbyhq.com": {"jobs": [
        {"title": "Forward Deployed Product Manager", "jobUrl": "https://example.com/ab/1",
         "location": "Amsterdam, Netherlands", "isRemote": False, "publishedAt": ISO(3),
         "descriptionPlain": "Work with enterprise customers to deploy generative AI agents. Workflow automation, evaluation."},
    ]},
    "remotive.com": {"jobs": [
        {"title": "Senior Product Manager", "company_name": "RemoteCo", "url": "https://example.com/rm/1",
         "candidate_required_location": "Worldwide", "publication_date": ISO(1).replace("+00:00", ""),
         "description": "<b>B2B SaaS</b> platform, data, analytics, AI features, customer discovery."},
        {"title": "Senior Product Manager", "company_name": "USCo", "url": "https://example.com/rm/2",
         "candidate_required_location": "USA Only", "publication_date": ISO(1), "description": "US only"},
    ]},
    "remoteok.com": [
        {"legal": "notice"},
        {"position": "Product Lead, Generative AI", "company": "OKCo", "url": "https://example.com/ok/1",
         "location": "", "description": "LLM agents, automation", "epoch": int((NOW - timedelta(days=1)).timestamp()),
         "salary_min": 90000, "salary_max": 130000},
    ],
    "himalayas.app": {"jobs": [
        {"title": "Senior Product Manager, AI", "companyName": "HimaCo", "applicationLink": "https://example.com/hm/1",
         "locationRestrictions": ["India", "Singapore"], "description": "Agentic AI, LLM, evaluation",
         "pubDate": int((NOW - timedelta(days=1)).timestamp())},
    ]},
    "jobicy.com": {"jobs": [
        {"jobTitle": "Senior Product Manager &amp; AI", "companyName": "JobiCo", "url": "https://example.com/jb/1",
         "jobGeo": "APAC", "jobDescription": "LLM agents", "pubDate": "2026-12-15 10:00:00"},
    ]},
    "www.workingnomads.com": [
        {"title": "Senior Product Manager", "company_name": "NomadCo", "url": "https://example.com/wn/1",
         "location": "Anywhere", "description": "AI platform", "pub_date": ISO(1)},
    ],
    "www.arbeitnow.com": {"data": [
        {"title": "Senior Product Manager (m/w/d)", "company_name": "BerlinCo", "url": "https://example.com/an/1",
         "location": "Amsterdam", "remote": False, "description": "We offer visa sponsorship. AI.", "created_at": int(NOW.timestamp()) - 3600},
    ]},
    "europa.eu": {"jvs": [
        {"id": "abc123", "title": "Senior Product Owner", "employer": {"name": "EU AB"},
         "locationMap": {"SE": ["Stockholm"]}, "description": "Product role", "creationDate": int(NOW.timestamp() * 1000)},
    ]},
    "jobsearch.api.jobtechdev.se": {"hits": [
        {"headline": "Senior Product Owner AI", "webpage_url": "https://example.com/se/1",
         "employer": {"name": "SvenskAB"}, "workplace_address": {"municipality": "Stockholm", "country": "Sverige"},
         "description": {"text": "Fluent Swedish is required. AI platform."}, "publication_date": ISO(2)},
    ]},
}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    from scout.sources import funded
    monkeypatch.setattr(funded, "_fetch_feed", lambda url: [])
    def fake_get_json(url, params=None, timeout=20):
        host = url.split("/")[2]
        if host == "himalayas.app" and params and (params.get("page", 1) > 1 or params.get("q") != "product manager"):
            return {"jobs": []}
        if host == "www.arbeitnow.com" and params and params.get("page", 1) > 1:
            return {"data": []}
        return FIXTURES[host]
    monkeypatch.setattr(base, "get_json", fake_get_json)
    monkeypatch.setattr(company_boards, "get_json", fake_get_json)
    monkeypatch.setattr(job_boards, "get_json", fake_get_json)
    monkeypatch.setattr(job_boards, "post_json", lambda url, body, timeout=30: FIXTURES[url.split("/")[2]] if body["keywords"][0]["keyword"] == "product manager" else {"jvs": []})
    from scout.sources import rss_boards as rss
    from email.utils import format_datetime
    feed = ("<rss><channel><item><title>FeedCo: Senior Product Manager</title><link>https://example.com/rss/1</link>"
            f"<pubDate>{format_datetime(NOW)}</pubDate><region>Anywhere in the World</region>"
            "<description>Remote AI product role</description></item></channel></rss>")

    class FakeResp:
        text = feed
        def raise_for_status(self):
            pass
    monkeypatch.setattr(rss.requests, "get", lambda url, timeout=30, headers=None: FakeResp())
    monkeypatch.setattr(main, "load_companies", lambda: [
        {"name": "GHCo", "ats": "greenhouse", "slug": "ghco", "size": "1000+"},
        {"name": "LeverCo", "ats": "lever", "slug": "leverco", "size": "1000+"},
        {"name": "AshCo", "ats": "ashby", "slug": "ashco", "size": "500-1000"},
    ])


def run():
    settings = {**main.load_settings(), "remote_only": False}
    settings["min_save_score"] = 0  # keep every eligible sample job so each rule can be checked
    settings["sources"] = {k: True for k in settings["sources"]}  # test every reader, even ones switched off
    errors = []
    raw = main.collect(settings, errors)
    saved, shortlist, checked = main.process(raw, settings, seen=set())
    return raw, saved, shortlist, errors


def by_title(jobs, title):
    return next(j for j in jobs if j.title == title)


def test_collects_every_source():
    raw, *_ , errors = run()
    assert errors == []
    assert {j.source for j in raw} == {"Greenhouse", "Lever", "Ashby", "Remotive", "Remote OK", "Himalayas", "Jobicy",
                                        "Working Nomads", "Arbeitnow", "Arbetsförmedlingen", "EURES",
                                        "We Work Remotely", "Jobspresso", "NoDesk"}


def test_filters_drop_ineligible_wrong_role_and_old_jobs():
    _, saved, _, _ = run()
    urls = {j.url for j in saved}
    assert "https://example.com/gh/2" not in urls      # US work authorisation
    assert "https://example.com/gh/3" not in urls      # product marketing
    assert "https://example.com/gh/4" not in urls      # 30 days old
    assert "https://example.com/rm/2" not in urls      # USA only
    assert "https://example.com/se/1" not in urls      # Swedish required


def test_eligibility_labels():
    _, saved, _, _ = run()
    assert by_title(saved, "Senior Product Manager, AI Platform").eligibility == "Open to India"
    assert by_title(saved, "Lead Product Manager - Speech AI").eligibility == "Visa sponsorship"
    assert by_title(saved, "Forward Deployed Product Manager").eligibility == "Check"
    assert by_title(saved, "Senior Product Manager, AI").eligibility == "Open to India"


def test_scores_and_shortlist():
    _, saved, shortlist, _ = run()
    assert all(0 <= j.score <= 10 for j in saved)
    top = by_title(saved, "Senior Product Manager, AI Platform")
    assert top.score >= 7 and top.status == "Shortlisted"
    assert top.key_requirements and "6+ years" in top.key_requirements[0]
    dates = [j.posted for j in shortlist]
    assert dates == sorted(dates, reverse=True)   # newest first


def test_dedupe_against_sheet():
    settings = main.load_settings()
    raw = main.collect(settings, [])
    first, _, _ = main.process(raw, settings, seen=set())
    second, _, _ = main.process(raw, settings, seen={j.job_id for j in first})
    assert second == []


def test_bad_slug_is_reported_not_fatal(monkeypatch):
    def boom(url, params=None, timeout=20):
        raise base.SourceError("boards-api.greenhouse.io: not found (404) - check the company slug")
    monkeypatch.setattr(company_boards, "get_json", boom)
    settings = main.load_settings()
    errors = []
    raw = main.collect(settings, errors)
    assert any("GHCo" in e for e in errors) and raw  # other sources still worked


def test_digest_message(capsys):
    _, _, shortlist, _ = run()
    notify.send_digest(shortlist, {"date": "2026-12-16", "new": 9, "kept": 5})
    out = capsys.readouterr().out
    assert "Job Scout · 2026-12-16" in out and "Open posting" in out


def test_run_summary_table(tmp_path, monkeypatch):
    raw, saved, _, errors = run()
    out = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(out))
    main.write_run_summary(raw, saved, ["example problem"])
    text = out.read_text()
    assert "Jobs collected per source" in text and "| Greenhouse |" in text
    assert "Senior Product Manager, AI Platform" in text and "example problem" in text


def test_new_sources_labelled():
    _, saved, _, _ = run()
    assert by_title(saved, "Senior Product Manager & AI").eligibility == "Open to India"     # Jobicy, APAC
    assert by_title(saved, "Senior Product Manager (m/w/d)").eligibility == "Visa sponsorship"  # Arbeitnow
    eu = next(j for j in saved if j.source == "EURES")
    assert eu.location == "Sweden" and eu.eligibility == "Check"


def test_rss_feed_parsed():
    raw, *_ = run()
    j = next(j for j in raw if j.source == "We Work Remotely")
    assert (j.company, j.title, j.location) == ("FeedCo", "Senior Product Manager", "Anywhere in the World")
    assert j.posted is not None
