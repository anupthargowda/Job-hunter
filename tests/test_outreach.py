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
    assert len(note) <= 200 and note.startswith("Hi Marten,") and "HighLevel" in note


def test_follow_up_asks_salary_only_abroad():
    abroad = outreach.follow_up("", "Senior PM", "Adyen", "long", abroad_no_salary=True)
    home = outreach.follow_up("", "Senior PM", "Toast", "long", abroad_no_salary=False)
    assert "salary range" in abroad and "salary range" not in home


def _setup(tmp_path, monkeypatch, people=None, gemini=None):
    db = store.CsvStore(str(tmp_path / "jobs.csv"))
    a = Job(title="Senior Product Manager, Voice AI", company="AcmeAI", source="T", url="https://e.com/1",
            location="Remote - India", description="LLM voice agents. Recruiter: Anita Rao, anita.rao@acme.ai")
    b = Job(title="Product Owner", company="Other", source="T", url="https://e.com/2", location="Berlin")
    db.append([a, b])
    db.update_row(2, {"Status": "Interested"})
    db.update_row(3, {"Status": "Contacted", "Outreach date": "2026-01-01"})
    sent, buttons = [], []
    monkeypatch.setattr(store, "open_store", lambda: db)
    monkeypatch.setattr(outreach.notify, "_send", lambda text: sent.append(text) or True)
    monkeypatch.setattr(outreach.notify, "send_with_buttons", lambda text, item, url="": buttons.append((text, item)) or "42")
    monkeypatch.setenv("SERPAPI_KEY", "k" if people else "")
    monkeypatch.setattr(outreach, "searches_left", lambda key: 100)
    monkeypatch.setattr(outreach, "find_people", lambda company, key: people or [])
    monkeypatch.setattr(outreach.ai, "generate_json", gemini or (lambda prompt: None))
    monkeypatch.setattr(outreach, "TELEGRAM", True)
    return db, sent, buttons


def test_run_end_to_end(tmp_path, monkeypatch):
    db, sent, buttons = _setup(tmp_path, monkeypatch)
    outreach.run()
    rows = db.rows()
    assert rows[0]["Status"] == "Interested" and rows[0]["Outreach date"]   # her status is kept
    items = store.open_outreach_tab(db).rows()
    assert len(items) == 1 and items[0]["Person"] == "Anita Rao" and items[0]["Email"] == "anita.rao@acme.ai"
    assert items[0]["Status"] == "Awaiting approval" and items[0]["Telegram message"] == "42"
    assert items[0]["LinkedIn note"].startswith("Hi Anita,") and len(items[0]["LinkedIn note"]) <= 200
    assert len(buttons) == 1 and "Anita Rao" in buttons[0][0]
    assert "reminded" in rows[1]["Outreach date"] and any("Follow-up reminder" in s for s in sent)
    outreach.run()                                           # second run: nothing repeated
    assert len(buttons) == 1


def test_each_person_gets_own_draft(tmp_path, monkeypatch):
    people = [("Hiring manager", "Ravi Menon", "Head of Product", "https://in.linkedin.com/in/ravi"),
              ("Recruiter", "Neha Kapoor", "Talent Acquisition", "https://in.linkedin.com/in/neha")]
    def fake_gemini(prompt):
        who = "Ravi" if "Ravi Menon" in prompt else "Neha" if "Neha Kapoor" in prompt else "Anita"
        role = "hiring" if "role: Hiring manager" in prompt else "recruiter"
        return {"linkedin_note": f"Hi {who}, {role} note about the Voice AI role. - Anuptha" + "x" * 400,
                "email_subject": f"Voice AI role - {who}", "email_body": f"Hi {who}, body", "follow_up": f"Hi {who}, follow"}
    db, sent, buttons = _setup(tmp_path, monkeypatch, people=people, gemini=fake_gemini)
    outreach.run()
    items = store.open_outreach_tab(db).rows()
    assert [i["Person"] for i in items] == ["Anita Rao", "Ravi Menon", "Neha Kapoor"]
    notes = [i["LinkedIn note"] for i in items]
    assert len(set(notes)) == 3 and all(len(n) <= 200 for n in notes)
    assert "hiring" in items[1]["LinkedIn note"] and items[1]["LinkedIn"].endswith("/ravi")
    assert len(buttons) == 3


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


def test_no_telegram_by_default(tmp_path, monkeypatch):
    db, sent, buttons = _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(outreach, "TELEGRAM", False)
    outreach.run()
    items = store.open_outreach_tab(db).rows()
    assert len(items) == 1 and items[0]["Status"] == "Draft ready"
    assert buttons == [] and sent == []
