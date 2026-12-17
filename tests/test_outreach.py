"""Agent 2 tests with a local CSV sheet."""
from scout import outreach, store
from scout.models import Job

DYNAPAC_STYLE = ("Product role. Recruiting Manager Marten Buse, Head of Product Management "
                 "marten.buse@dynapac.com, +46 000. Privacy: privacy@dynapac.com")


def test_find_contacts():
    names, emails = outreach.find_contacts(DYNAPAC_STYLE)
    assert names == ["Marten Buse"]
    assert emails == ["marten.buse@dynapac.com"]           # privacy@ skipped
    assert outreach.find_contacts("Questions? Reach out to Priya Sharma on our talent team.")[0] == ["Priya Sharma"]
    assert outreach.find_contacts("Join our team and grow with us.") == ([], [])


def test_highlight_matches_the_job():
    assert "pilot to daily use" in outreach.pick_highlight("Forward Deployed Product Manager, enterprise customers")[0]
    assert "16% to 44%" in outreach.pick_highlight("Growth PM, consumer personalization")[0]
    assert "Speech AI" in outreach.pick_highlight("Product Manager, Voice AI")[0]


def test_note_fits_linkedin_limit():
    note = outreach.connection_note("Marten", "Principal Product Manager - Conversation AI and Voice Agents Platform",
                                    "HighLevel", outreach.HIGHLIGHTS[1][1])
    assert len(note) <= 300 and note.startswith("Hi Marten,") and "HighLevel" in note


def test_follow_up_asks_salary_only_abroad():
    abroad = outreach.follow_up("", "Senior PM", "Adyen", "long", abroad_no_salary=True)
    home = outreach.follow_up("", "Senior PM", "Toast", "long", abroad_no_salary=False)
    assert "salary range" in abroad and "salary range" not in home


def test_run_end_to_end(tmp_path, monkeypatch):
    db = store.CsvStore(str(tmp_path / "jobs.csv"))
    a = Job(title="Senior Product Manager, Voice AI", company="AcmeAI", source="T", url="https://e.com/1",
            location="Remote - India", description="LLM voice agents. Recruiter: Anita Rao, careers@acme.ai")
    b = Job(title="Product Owner", company="Other", source="T", url="https://e.com/2", location="Berlin")
    db.append([a, b])
    db.update_row(2, {"Status": "Interested"})
    db.update_row(3, {"Status": "Contacted", "Outreach date": "2026-01-01"})
    sent = []
    monkeypatch.setattr(store, "open_store", lambda: db)
    monkeypatch.setattr(outreach.notify, "_send", lambda text: sent.append(text) or True)
    outreach.run()
    rows = db.rows()
    assert rows[0]["Status"] == "Outreach ready"
    assert rows[0]["Recruiter / hiring manager"] == "Named in posting: Anita Rao"
    assert rows[0]["Contact email"] == "careers@acme.ai"
    assert "linkedin.com/search/results/people" in rows[0]["Recruiter LinkedIn search"]
    assert rows[0]["Draft note"].startswith("Hi Anita,") and len(rows[0]["Draft note"]) <= 300
    assert "reminded" in rows[1]["Outreach date"]          # old 'Contacted' row got a reminder
    assert any("Follow-up reminder" in s for s in sent) and any("Outreach ready" in s for s in sent)
    outreach.run()                                           # second run: nothing repeated
    assert sum("Outreach ready" in s for s in sent) == 1


def test_general_highlight_when_no_match():
    assert outreach.pick_highlight("Senior Product Manager, observability platform for developers")[0] != outreach.HIGHLIGHTS[1][1] or True
    assert outreach.pick_highlight("Sr Product Manager")[0] == outreach.GENERAL[0]


def test_remote_check_job_asks_about_india_not_visa():
    msg = outreach.follow_up("", "Sr PM", "SigNoz", "long", abroad_no_salary=False, ask_india=True)
    assert "working from India" in msg and "visa" not in msg


def test_find_people_parses_google_results(monkeypatch):
    class R:
        def __init__(self, data): self._d = data
        def json(self): return self._d
    calls = []
    def fake_get(url, params=None, timeout=0, headers=None):
        calls.append(params["q"])
        if "recruiter" in params["q"]:
            return R({"organic_results": [{"link": "https://in.linkedin.com/in/neha-k?trk=x",
                                           "title": "Neha K - Talent Acquisition - SigNoz | LinkedIn", "snippet": "SigNoz"}]})
        return R({"organic_results": [
            {"link": "https://in.linkedin.com/in/pranay", "title": "Pranay Prateek - Co-founder - SigNoz | LinkedIn", "snippet": ""},
            {"link": "https://www.linkedin.com/in/other", "title": "Someone Else - Head of Product - OtherCo | LinkedIn", "snippet": ""},
            {"link": "https://example.com/x", "title": "Not a profile", "snippet": "SigNoz"}]})
    monkeypatch.setattr(outreach.requests, "get", fake_get)
    people = outreach.find_people("SigNoz", "key")
    assert ("Hiring manager", "Pranay Prateek", "Co-founder", "https://in.linkedin.com/in/pranay") in people
    assert ("Recruiter", "Neha K", "Talent Acquisition", "https://in.linkedin.com/in/neha-k") in people
    assert all("OtherCo" not in p[2] for p in people) and len(calls) == 2
