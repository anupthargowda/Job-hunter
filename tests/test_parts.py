"""Unit tests for dates, eligibility edge cases, scoring limits and the CSV store."""
from datetime import datetime, timezone

from scout import main
from scout.filters import eligibility, role_ok
from scout.models import Job, clean_text
from scout.scoring import score
from scout.sources.base import parse_date
from scout.store import COLUMNS, CsvStore

S = {**main.load_settings(), "remote_only": False}  # relocation rules; remote-only has its own test


def job(title="Senior Product Manager", location="", description="", remote=None):
    return Job(title=title, company="X", source="Test", url="https://example.com/x",
               location=location, description=description, remote_flag=remote)


def test_parse_date_formats():
    assert parse_date("2026-12-14T10:00:00Z").year == 2026
    assert parse_date("2026-12-14").day == 14
    assert parse_date(1797000000).year == 2026                 # unix seconds
    assert parse_date(1797000000000).year == 2026              # unix milliseconds
    assert parse_date("not a date") is None and parse_date(None) is None


def test_clean_text_strips_double_escaped_html():
    assert clean_text("&amp;lt;p&amp;gt;Hello&amp;lt;/p&amp;gt;") == "Hello"


def test_role_filter():
    assert role_ok(job("Senior Product Manager, AI"), S) == (True, True)
    assert role_ok(job("Product Manager"), S) == (True, False)
    for bad in ["Director of Product", "Product Marketing Manager", "Associate Product Manager",
                "Forward Deployed Engineer", "Technical Program Manager", "VP Product Management"]:
        assert role_ok(job(bad), S)[0] is False, bad


def test_eligibility_rules():
    assert eligibility(job(location="Bengaluru, India"), S)[0] == "Bangalore hybrid/office"
    assert eligibility(job(location="Remote - India"), S)[0] == "Open to India"
    assert eligibility(job(location="Gurugram, India"), S)[0] == "Not eligible"
    assert eligibility(job(location="", description="Remote role open to candidates in India"), S)[0] == "Open to India"
    assert eligibility(job(location="Remote (APAC)"), S)[0] == "Open to India"
    assert eligibility(job(location="Copenhagen", description="We offer relocation support"), S)[0] == "Visa sponsorship"
    assert eligibility(job(location="Helsinki, Finland"), S)[0] == "Check"
    assert eligibility(job(location="Remote", remote=True), S)[0] == "Check"
    assert eligibility(job(location="New York", description="We are unable to sponsor visas"), S)[0] == "Not eligible"
    assert eligibility(job(location="Amsterdam", description="Dutch is required"), S)[0] == "Not eligible"
    assert eligibility(job(location="London, UK"), S)[0] == "Not eligible"


def test_word_boundaries_avoid_false_matches():
    # "vp" must not match inside other words; "ai" must not match inside "maintain"
    assert role_ok(job("Senior Product Manager, VPN Platform"), S)[0] is True
    j = job(description="maintain the email domain")
    j.eligibility = "Unclear"
    score(j, S, senior=True)
    assert "ai" not in j.fit_reason


def test_score_is_capped_and_gaps_lower_it():
    rich = " ".join(S["strong_keywords"] + S["good_keywords"])
    j = job(description=rich); j.eligibility = "Open to India"
    score(j, S, senior=True)
    assert j.score == 10
    g = job(description=rich + " PhD required. Payroll. Security clearance."); g.eligibility = "Open to India"
    score(g, S, senior=True)
    assert g.score < 10 and "phd" in g.gaps


def test_csv_store_roundtrip(tmp_path):
    db = CsvStore(str(tmp_path / "jobs.csv"))
    j = job(); j.posted = datetime(2026, 12, 14, tzinfo=timezone.utc)
    db.append([j])
    assert db.seen_ids() == {j.job_id}
    header = (tmp_path / "jobs.csv").read_text().splitlines()[0].split(",")
    assert header == COLUMNS


def test_company_list_is_well_formed():
    rows = main.load_companies()
    assert len(rows) >= 40
    assert {r["ats"] for r in rows} <= {"greenhouse", "lever", "ashby", "workable", "recruitee", "smartrecruiters", "teamtailor"}
    slugs = [(r["ats"], r["slug"]) for r in rows]
    assert len(slugs) == len(set(slugs)), "duplicate company rows"


def test_engineering_manager_titles_dropped():
    assert role_ok(job("Manager/Senior Manager, Forward Deployed Engineering"), S)[0] is False


def test_plain_remote_location_is_unclear_not_dropped():
    assert eligibility(job(location="Remote"), S)[0] == "Check"


def test_remote_ranks_above_bangalore_office():
    a = job(location="Remote - India", description="agentic llm"); a.eligibility = "Open to India"
    b = job(location="Bengaluru", description="agentic llm"); b.eligibility = "Bangalore hybrid/office"
    score(a, S, True); score(b, S, True)
    assert a.score > b.score


def test_global_remote_and_local_country_names():
    assert eligibility(job(location="Remote, Global"), S)[0] == "Check"
    assert eligibility(job(location="Solna, Sverige"), S)[0] == "Check"
    assert eligibility(job(location=""), S)[0] == "Check"


def test_strict_rules():
    long_en = "We are a product team and you will work with our customers. " * 5
    # worldwide but US hours -> not eligible
    assert eligibility(job(location="Remote, Worldwide", description=long_en + "Must work US time zones."), S)[0] == "Not eligible"
    # ad written in Swedish -> not eligible
    sv = "Vi söker en produktägare med erfarenhet och du kommer att arbeta med teamet för att utveckla tjänsten och " * 4
    assert eligibility(job(location="Stockholm, Sverige", description=sv), S)[0] == "Not eligible"
    # job site confirmed India
    j = job(location="Remote - worldwide incl. India"); j.verified_region = True
    assert eligibility(j, S)[0] == "Open to India"


def test_check_jobs_never_shortlisted():
    from scout.models import Job as J
    raw = [J(title="Senior Product Manager", company="C", source="T", url="https://e.com/1",
             location="Remote", description="agentic llm ai platform enterprise automation workflow evaluation",
             remote_flag=True)]
    saved, short, _ = main.process(raw, S, set())
    assert saved[0].status == "Check eligibility" and short == []


def test_title_limited_to_another_country():
    j = job(title="Remote Product Manager (Ukraine only)", location="Remote - worldwide incl. India"); j.verified_region = True
    assert eligibility(j, S)[0] == "Not eligible"


def test_salesforce_and_finance_dropped():
    from scout.filters import unwanted
    assert unwanted(job(description="Own our Salesforce CRM roadmap"), S)
    assert unwanted(job(title="Senior Product Manager, Payments"), S)
    assert unwanted(job(description="lending, banking and trading products"), S)
    assert unwanted(job(description="AI agents for customer support"), S) == ""


def test_language_support_keeps_job():
    long_en = "We are a product team and you will work with our customers. " * 5
    assert eligibility(job(location="Amsterdam", description=long_en + "Dutch is required. We offer visa sponsorship."), S)[0] == "Not eligible"
    assert eligibility(job(location="Amsterdam", description=long_en + "Dutch is required, and we pay for Dutch lessons. We offer visa sponsorship."), S)[0] == "Visa sponsorship"


def test_company_names_from_funding_headlines():
    from scout.sources.funded import company_from_headline, _slugs
    assert company_from_headline("Sarvam AI raises $41M to build Indian LLMs") == "Sarvam AI"
    assert company_from_headline("Acme Health secures $12M Series A") == "Acme Health"
    assert company_from_headline("Bengaluru-based Zippee bags $9M") == "Zippee"
    assert company_from_headline("How startups raise money in 2026") == ""
    assert company_from_headline("Lovable Raises $200M Series B") == "Lovable"
    assert _slugs("Sarvam AI") == ["sarvamai", "sarvam-ai"]


def test_description_beats_job_site_location():
    j = job(location="Remote - India", description="This role is US only. Remote across the United States.")
    j.verified_region = True
    assert eligibility(j, S)[0] == "Not eligible"
    k = job(location="Bengaluru, India", description="Must be authorized to work in the United States.")
    assert eligibility(k, S)[0] == "Not eligible"


def test_language_requirement_phrases():
    from scout.filters import language_required
    assert language_required("Fluency in English and good knowledge of Swedish are required.") == "Swedish"
    assert language_required("Dutch language skills are mandatory.") == "Dutch"
    assert language_required("You speak fluent German.") == "German"
    assert language_required("Knowledge of Swedish is an advantage.") == ""
    assert language_required("German is a plus.") == ""
    long_en = "We are a product team and you will work with our customers. " * 5
    d = job(location="Karlskrona, Sverige", description=long_en + "Fluency in English and good knowledge of Swedish are required.")
    assert eligibility(d, S)[0] == "Not eligible"


def test_germany_and_google_jobs(monkeypatch):
    long_en = "We are a product team and you will work with our customers. " * 5
    assert eligibility(job(location="Berlin, Germany", description=long_en), S)[0] == "Check"
    assert eligibility(job(location="Munich", description=long_en + "We offer visa sponsorship."), S)[0] == "Visa sponsorship"
    assert eligibility(job(location="Berlin", description=long_en + "Fluent German is required. We pay for German classes and offer relocation support."), S)[0] == "Visa sponsorship"
    from scout.sources import google_jobs as g
    assert g.posted_from_text("3 days ago").date() <= __import__("datetime").date.today()
    monkeypatch.delenv("SERPAPI_KEY", raising=False)
    assert g.google_jobs(S) == []          # skipped quietly until the key is added
    monkeypatch.setenv("SERPAPI_KEY", "x")
    monkeypatch.setattr(g, "get_json", lambda url, params=None, timeout=20: {"jobs_results": [
        {"title": "Senior Product Manager", "company_name": "GCo", "location": "Bengaluru, Karnataka, India",
         "via": "via LinkedIn", "description": "AI", "detected_extensions": {"posted_at": "2 days ago", "work_from_home": True},
         "apply_options": [{"title": "Apply", "link": "https://example.com/g/1"}]}]})
    out = g.google_jobs(S)
    assert out and out[0].remote_flag and out[0].url == "https://example.com/g/1" and out[0].source == "Google Jobs (LinkedIn)"


def test_remote_only_drops_relocation_and_us_jobs():
    R = {**main.load_settings(), "remote_only": True}
    onsite = Job("Senior Product Manager", "Acme", "X", "u1", location="Berlin, Germany", description="Visa sponsorship available.")
    assert eligibility(onsite, R)[0] == "Not eligible"
    remote_de = Job("Senior Product Manager", "Acme", "X", "u2", location="Remote Germany", description="Fully remote.")
    assert eligibility(remote_de, R)[0] == "Not eligible"
    us = Job("Senior Product Manager", "Acme", "X", "u3", location="Anywhere (remote)",
             description="You must reside in the United States. We hire in California, Texas and New York.")
    assert eligibility(us, R)[0] == "Not eligible"
    india = Job("Senior Product Manager", "Acme", "X", "u4", location="Remote - India", description="Remote role.")
    assert eligibility(india, R)[0] == "Open to India"
